"""The audio engine runs in its own process.

Python can only run one thread at a time inside a process, so when the audio engine shared a process with the
interface, anything the interface did (repainting, resizing, opening a dialog) could make the audio thread late
and the speakers crackle. Here the engine lives in a separate process that contains no interface code at all and
runs at high priority. The window just sends it edits and reads back meters and status.
"""
from __future__ import annotations

import importlib
import json
import multiprocessing as mp
import os
import sys
import threading
import time
import traceback

from .engine import Engine, block_for
from .mixer import Mixer

DEFAULT_FACTORY = "spudmix.backends:default_factory"
TICK = 0.04              # how often the engine process reports meters and status
ROWS_EVERY = 0.5         # how often it reports per-stream statistics


def _resolve(path: str):
    module, _, name = path.partition(":")
    return getattr(importlib.import_module(module), name)


def _prioritise() -> None:
    if sys.platform != "win32":
        return
    try:
        import ctypes

        kernel = ctypes.windll.kernel32
        kernel.SetPriorityClass(kernel.GetCurrentProcess(), 0x80)          # HIGH_PRIORITY_CLASS
        # Windows 11 puts windowless processes into "efficiency mode" (slow cores, coarse timers), which starves
        # a real-time mixer. Opt this process out of both.
        class _Throttle(ctypes.Structure):
            _fields_ = [("Version", ctypes.c_ulong), ("ControlMask", ctypes.c_ulong), ("StateMask", ctypes.c_ulong)]

        state = _Throttle(1, 0x1 | 0x4, 0)      # EXECUTION_SPEED | IGNORE_TIMER_RESOLUTION, both switched off
        kernel.SetProcessInformation(kernel.GetCurrentProcess(), 4, ctypes.byref(state), ctypes.sizeof(state))
    except Exception:
        pass


# ---- the engine process ------------------------------------------------------------------------------
def engine_main(conn, factory_path: str, config: dict) -> None:
    _prioritise()
    mixer = Mixer(int(config.get("rate", 48000)))
    engine = Engine(mixer, _resolve(factory_path), latency=config.get("latency", "balanced"),
                    bits=config.get("bits", "float32"), exclusive=bool(config.get("exclusive", False)))
    last_tick = last_rows = 0.0
    rows: list = []
    try:
        while True:
            wait = max(0.0, TICK - (time.perf_counter() - last_tick))
            if conn.poll(wait):
                msg = conn.recv()
                kind = msg[0]
                try:
                    if kind == "quit":
                        break
                    elif kind == "model":
                        mixer.apply_dict(msg[1])
                        engine.sync()
                    elif kind == "format":
                        _, rate, bits, exclusive, latency = msg
                        engine.latency = latency
                        engine.set_format(rate=rate, bits=bits, exclusive=exclusive)
                    elif kind == "start":
                        engine.start()
                    elif kind == "stop":
                        engine.stop()
                    elif kind == "tone":
                        engine.test_tone(msg[1], msg[2])
                    elif kind == "speaker":
                        engine.test_speaker(msg[1], msg[2])
                except Exception:
                    conn.send(("error", traceback.format_exc(limit=4)))
            now = time.perf_counter()
            if now - last_tick >= TICK:
                last_tick = now
                if now - last_rows >= ROWS_EVERY:
                    last_rows = now
                    rows = engine.stream_stats()
                else:
                    rows = None
                with mixer.lock:
                    ids = [*mixer.sources, *mixer.outputs]
                    peaks = {i: (float(p[0]), float(p[1])) for i, p in mixer.peaks.items() if i in ids}
                conn.send(("tick", {"peaks": peaks, "status": {i: engine.status(i) for i in ids},
                                    "stats": engine.stats(), "mix": engine.mix_stats(), "rows": rows}))
    except (EOFError, OSError, KeyboardInterrupt):
        pass
    finally:
        try:
            engine.stop()
        except Exception:
            pass


# ---- the window's handle on it -----------------------------------------------------------------------
class RemoteEngine:
    """Same surface as Engine, but the real work happens in the engine process."""

    def __init__(self, mixer: Mixer, factory: str = DEFAULT_FACTORY, latency: str = "balanced",
                 bits: str = "float32", exclusive: bool = False):
        self.mixer, self.factory = mixer, factory
        self.latency, self.bits, self.exclusive = latency, bits, exclusive
        self.notice = ""                       # shown next to the engine switch, e.g. after an automatic restart
        self.last_error = ""
        self._wanted = False
        self._proc = None
        self._conn = None
        self._dead = False
        self._sent = ""
        self._status: dict = {}
        self._rows: list = []
        self._stats = (0, 0.0)
        self._mix = (0.0, 0.0)
        self._restarts: list[float] = []
        self._send_lock = threading.Lock()

    # ---- process management
    def _spawn(self) -> None:
        ctx = mp.get_context("spawn")
        parent, child = ctx.Pipe()
        cfg = {"rate": self.mixer.fs, "latency": self.latency, "bits": self.bits, "exclusive": self.exclusive}
        self._proc = ctx.Process(target=engine_main, args=(child, self.factory, cfg), daemon=True, name="spudmix-engine")
        self._proc.start()
        child.close()
        self._conn, self._dead, self._sent = parent, False, ""
        threading.Thread(target=self._read, args=(parent,), daemon=True, name="spudmix-engine-reader").start()
        self.push(force=True)

    def _read(self, conn) -> None:
        try:
            while True:
                msg = conn.recv()
                if msg[0] == "tick":
                    d = msg[1]
                    self.mixer.peaks.update(d["peaks"])
                    self._status = d["status"]
                    self._stats = d["stats"]
                    self._mix = (max(self._mix[0], d["mix"][0]), max(self._mix[1], d["mix"][1]))
                    if d["rows"] is not None:
                        self._rows = d["rows"]
                elif msg[0] == "error":
                    self.last_error = msg[1]
        except (EOFError, OSError):
            pass
        if conn is self._conn:
            self._dead = True

    def _send(self, msg) -> None:
        if self._conn is None:
            return
        try:
            with self._send_lock:
                self._conn.send(msg)
        except (OSError, ValueError):
            self._dead = True

    def _ensure(self) -> None:
        if self._proc is None or self._dead or not self._proc.is_alive():
            if self._proc is not None:
                now = time.time()
                self._restarts = [t for t in self._restarts if now - t < 60] + [now]
                if len(self._restarts) > 5:
                    self.notice = "Audio engine keeps stopping"
                    return
                self.notice = "audio engine restarted"
                self._cleanup()
            self._spawn()
            if self._wanted:
                self._send(("start",))

    def _cleanup(self) -> None:
        proc, conn = self._proc, self._conn
        self._proc = self._conn = None
        for closer in (getattr(conn, "close", None), getattr(proc, "kill", None)):
            try:
                if closer:
                    closer()
            except Exception:
                pass

    # ---- Engine surface
    @property
    def running(self) -> bool:
        return self._wanted

    @property
    def block(self) -> int:
        return block_for(self.mixer.fs, self.latency)

    def format_text(self) -> str:
        from .backends import BITS

        return f"{self.mixer.fs / 1000:g} kHz · {BITS.get(self.bits, '32-bit float')}" + (
            " · exclusive" if self.exclusive else "")

    def start(self) -> None:
        self._wanted = True
        self._ensure()
        self._send(("start",))

    def stop(self) -> None:
        self._wanted = False
        self._send(("stop",))
        self._status = {}

    def close(self) -> None:
        self._wanted = False
        self._send(("quit",))
        proc = self._proc
        if proc is not None:
            proc.join(timeout=2.0)
        self._cleanup()

    def push(self, force: bool = False) -> None:
        data = self.mixer.to_dict()
        text = json.dumps(data, sort_keys=True)
        if force or text != self._sent:
            self._sent = text
            self._send(("model", data))

    def sync(self) -> None:
        self.push(force=True)

    def pump(self) -> None:
        """Called by the window several times a second: send edits, and bring the engine back if it died."""
        if self._wanted:
            self._ensure()
        self.push()

    def _send_format(self) -> None:
        self._send(("format", self.mixer.fs, self.bits, self.exclusive, self.latency))

    def set_latency(self, mode: str) -> None:
        self.latency = mode
        self._send_format()

    def set_format(self, rate: int | None = None, bits: str | None = None, exclusive: bool | None = None) -> None:
        if rate is not None:
            self.mixer.set_rate(int(rate))
        if bits is not None:
            self.bits = bits
        if exclusive is not None:
            self.exclusive = bool(exclusive)
        self._send_format()

    def status(self, ident: str) -> tuple[str, str]:
        if not self._wanted:
            return "stopped", ""
        return tuple(self._status.get(ident, ("starting", "")))        # type: ignore[return-value]

    def test_tone(self, output_id: str, seconds: float = 1.2) -> None:
        self._send(("tone", output_id, seconds))

    def test_speaker(self, output_id: str, position: str) -> None:
        self._send(("speaker", output_id, position))

    def stream_stats(self) -> list[dict]:
        return list(self._rows)

    def stats(self) -> tuple[int, float]:
        return self._stats

    def mix_stats(self) -> tuple[float, float]:
        out, self._mix = self._mix, (0.0, 0.0)
        return out


def make_engine(mixer: Mixer, **kw):
    """The engine the app uses: a separate process, unless SPUDMIX_INPROC is set (then it runs inside the app)."""
    if os.environ.get("SPUDMIX_INPROC"):
        return Engine(mixer, _resolve(os.environ.get("SPUDMIX_FACTORY", DEFAULT_FACTORY)), **kw)
    return RemoteEngine(mixer, factory=os.environ.get("SPUDMIX_FACTORY", DEFAULT_FACTORY), **kw)
