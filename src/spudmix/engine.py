"""Real-time engine: one software mixing clock, one independent backend per input/output.

Because the mix thread is paced by its own clock and each device is bridged through a DriftRing, adding, removing
or swapping any single input or output only touches that device's stream. Nothing else stops or restarts.
"""
from __future__ import annotations

import copy
import json
import math
import queue
import sys
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass

import numpy as np

from .backends import BITS, Backend, Config, default_factory
from .mixer import Mixer
from .ring import DriftRing

# mode -> (block length in ms, input buffer in blocks, output buffer in blocks, device latency in seconds)
LATENCY = {"low": (5.3, 3.0, 4.0, 0.010), "balanced": (10.7, 3.0, 3.0, 0.030), "safe": (21.3, 2.0, 3.0, 0.100)}
RATES = (44100, 48000, 88200, 96000, 176400, 192000, 352800, 384000)
MAX_EXTRA_MS = 100.0         # the auto-grow safety net never adds more than this on top of the chosen buffer
GROW_STEP_MS = 10.0          # added per second in which a stream glitched
CALM_SECONDS = 5             # glitch-free seconds before handing one step back



def block_for(fs: int, latency: str, fixed: int | None = None) -> int:
    """Frames per mix block: constant duration at any sample rate, so 384 kHz doesn't mean 8x more wake-ups."""
    if fixed:
        return fixed
    ms = LATENCY.get(latency, LATENCY["balanced"])[0]
    return max(64, 1 << round(math.log2(fs * ms / 1000.0)))


@dataclass
class Runtime:
    sig: tuple
    backend: Backend | None = None
    state: str = "starting"
    message: str = ""


class Engine:
    def __init__(self, mixer: Mixer, factory: Callable[[str, dict, Config], Backend] = default_factory,
                 block: int | None = None, latency: str = "balanced", bits: str = "float32", exclusive: bool = False):
        self.mixer, self.factory = mixer, factory
        self._fixed_block = block
        self.latency, self.bits, self.exclusive = latency, bits, exclusive
        self.glitches = 0
        self._phase = 0
        self._gap_max = self._cost_max = 0.0
        self._src: dict[str, Runtime] = {}
        self._out: dict[str, Runtime] = {}
        self._lock = threading.RLock()
        self._tasks: queue.Queue = queue.Queue()
        self._tones: dict[str, int] = {}
        self._running = False
        self._mix_thread: threading.Thread | None = None
        self._worker: threading.Thread | None = None

    # ---- lifecycle --------------------------------------------------------------------------------
    @property
    def running(self) -> bool:
        return self._running

    @property
    def block(self) -> int:
        return block_for(self.mixer.fs, self.latency, self._fixed_block)

    def _cfg(self) -> Config:
        _, i, o, dev = LATENCY.get(self.latency, LATENCY["balanced"])
        return Config(self.mixer.fs, self.block, i, o, dev, self.bits, self.exclusive)

    def format_text(self) -> str:
        bits = BITS.get(self.bits, "32-bit float")
        return f"{self.mixer.fs / 1000:g} kHz · {bits}" + (" · exclusive" if self.exclusive else "")

    def start(self) -> None:
        if self._running:
            return
        self._running = True
        self._old_switch = sys.getswitchinterval()
        sys.setswitchinterval(0.0005)            # let the audio threads win the GIL back quickly from the UI thread
        if sys.platform == "win32":
            try:
                import ctypes
                ctypes.windll.winmm.timeBeginPeriod(1)       # 1 ms timer resolution for steady mixing
            except Exception:
                pass
        self._worker = threading.Thread(target=self._work, daemon=True, name="spudmix-devices")
        self._worker.start()
        self._mix_thread = threading.Thread(target=self._mix_loop, daemon=True, name="spudmix-mix")
        self._mix_thread.start()
        self.sync()

    def stop(self) -> None:
        if not self._running:
            return
        self._running = False
        self._tasks.put(None)
        for t in (self._mix_thread, self._worker):
            if t:
                t.join(timeout=3)
        with self._lock:
            runtimes = [*self._src.values(), *self._out.values()]
            self._src.clear()
            self._out.clear()
        for rt in runtimes:
            self._stop_backend(rt)
        sys.setswitchinterval(getattr(self, "_old_switch", 0.005))
        if sys.platform == "win32":
            try:
                import ctypes
                ctypes.windll.winmm.timeEndPeriod(1)
            except Exception:
                pass

    def set_latency(self, mode: str) -> None:
        if mode in LATENCY and mode != self.latency:
            self.latency = mode
            self._restart_all()                              # every stream reopens with the new buffers

    def set_format(self, rate: int | None = None, bits: str | None = None, exclusive: bool | None = None) -> None:
        """Change sample rate / bit depth / exclusive mode. Every stream is reopened (they all depend on the rate)."""
        if rate is not None:
            self.mixer.set_rate(int(rate))
        if bits is not None:
            self.bits = bits
        if exclusive is not None:
            self.exclusive = bool(exclusive)
        self._restart_all()

    def _restart_all(self) -> None:
        with self._lock:
            for rt in (*self._src.values(), *self._out.values()):
                rt.sig = ("restart", time.time())
        self.sync()

    # ---- keeping streams in step with the mixer model ----------------------------------------------
    @staticmethod
    def _src_sig(s) -> tuple:
        return (s.kind, s.device, s.app)

    def sync(self) -> None:
        """Start/stop/replace only the streams whose settings changed."""
        if not self._running:
            return
        with self.mixer.lock:
            want_src = {i: (self._src_sig(s), {"kind": s.kind, "device": s.device, "app": s.app})
                        for i, s in self.mixer.sources.items()}
            want_out = {}
            for i, o in self.mixer.outputs.items():
                if o.kind == "group":
                    sig = ("group", o.layout, o.upmix, json.dumps(o.speakers, sort_keys=True))
                    want_out[i] = (sig, {"kind": "group", "layout": o.layout, "upmix": o.upmix,
                                         "speakers": copy.deepcopy(o.speakers)})
                else:
                    want_out[i] = (("out", o.device, o.layout, o.upmix),
                                   {"kind": "device", "device": o.device, "layout": o.layout, "upmix": o.upmix})
        for slot, store, want in (("src", self._src, want_src), ("out", self._out, want_out)):
            with self._lock:
                stale = [i for i in store if i not in want]
                changed = [i for i, (sig, _) in want.items() if i not in store or store[i].sig != sig]
                old = {i: store.pop(i) for i in stale}
                for i in changed:
                    if i in store:
                        old[i] = store.pop(i)
                    store[i] = Runtime(want[i][0])
                    self._tasks.put(("start", slot, i, want[i][1], store[i]))
            for rt in old.values():
                self._tasks.put(("stop", rt))

    def _work(self) -> None:
        while True:
            task = self._tasks.get()
            if task is None:
                return
            try:
                if task[0] == "stop":
                    self._stop_backend(task[1])
                else:
                    _, slot, ident, spec, rt = task
                    be = self.factory("out" if slot == "out" else "src", spec, self._cfg())
                    be.start()
                    with self._lock:
                        current = (self._out if slot == "out" else self._src).get(ident)
                    if current is not rt:                    # replaced or removed while we were opening
                        self._stop_backend(Runtime(rt.sig, be))
                        continue
                    rt.backend, rt.state, rt.message = be, be.state, be.message
            except Exception as e:                            # never let one device kill the worker
                rt = task[-1] if task[0] == "start" else None
                if rt is not None:
                    rt.state, rt.message = "error", str(e).splitlines()[0][:140] if str(e) else "Unexpected error"

    @staticmethod
    def _stop_backend(rt: Runtime) -> None:
        if rt.backend is not None:
            try:
                rt.backend.stop()
            except Exception:
                pass

    def status(self, ident: str) -> tuple[str, str]:
        with self._lock:
            rt = self._src.get(ident) or self._out.get(ident)
        if rt is None:
            return "stopped", ""
        if rt.backend is not None:                           # backends update state themselves (apps attach later)
            return rt.backend.state, rt.backend.message
        return rt.state, rt.message

    def test_speaker(self, output_id: str, position: str) -> None:
        """Play a tone from one speaker of a custom surround system."""
        with self._lock:
            rt = self._out.get(output_id)
        be = rt.backend if rt else None
        if be is not None and hasattr(be, "test"):
            be.test(position)

    def stream_stats(self) -> list[dict]:
        """One row per stream, for the performance window."""
        rows = []
        block_ms = self.block / self.mixer.fs * 1000.0
        with self._lock:
            items = [("in", i, rt) for i, rt in self._src.items()] + [("out", i, rt) for i, rt in self._out.items()]
        for kind, ident, rt in items:
            be = rt.backend
            st = self.mixer.sources.get(ident) or self.mixer.outputs.get(ident)
            if st is None:
                continue
            subs = list(getattr(be, "subs", {}).values()) or [be]
            for sub in subs:
                if sub is None:
                    continue
                ring = getattr(sub, "ring", None)
                rate = getattr(ring, "src_rate", self.mixer.fs) or self.mixer.fs
                fill = ring.fill / rate * 1000.0 if hasattr(ring, "fill") else 0.0
                target = ring.target / rate * 1000.0 if hasattr(ring, "target") else 0.0
                dev = getattr(sub, "dev_latency_ms", 0.0)
                cb = getattr(sub, "cb_max", 0.0) * 1000.0
                if hasattr(sub, "cb_max"):
                    sub.cb_max = 0.0
                name = st.name if sub is be else f"{st.name} · {getattr(sub, 'device', '') or 'default'}"
                rows.append({"kind": kind, "name": name, "state": sub.state, "message": sub.message, "fill_ms": fill,
                             "target_ms": target, "underruns": getattr(ring, "underruns", 0), "device_ms": dev,
                             "callback_ms": cb, "delay_ms": (block_ms + target + dev) if kind == "out" else None})
        return rows

    def test_tone(self, output_id: str, seconds: float = 1.2) -> None:
        self._tones[output_id] = int(seconds * self.mixer.fs)

    # ---- the mix clock -----------------------------------------------------------------------------
    @staticmethod
    def _boost_thread() -> None:
        """Ask Windows to treat the mixing thread as real-time audio work (MMCSS "Pro Audio", high priority)."""
        if sys.platform != "win32":
            return
        try:
            import ctypes

            ctypes.windll.avrt.AvSetMmThreadCharacteristicsW("Pro Audio", ctypes.byref(ctypes.c_ulong(0)))
            ctypes.windll.kernel32.SetThreadPriority(ctypes.windll.kernel32.GetCurrentThread(), 2)   # HIGHEST
        except Exception:
            pass

    def _watchdog(self, backends: list, block: int) -> None:
        """Once a second: a device stream that keeps running dry gets more buffer (and gives it back when calm).

        Only streams that deliver audio continuously are judged. System-audio and per-app capture legitimately
        go quiet while nothing plays, which is not a glitch and must not grow the delay.
        """
        step = int(self.mixer.fs * GROW_STEP_MS / 1000.0)
        for be in backends:
            if not getattr(be, "continuous", True):
                continue
            for ring in be.rings():
                seen = getattr(ring, "_seen", 0)
                if ring.underruns > seen:
                    self.glitches += ring.underruns - seen
                    ring._seen, ring._calm = ring.underruns, 0
                    ring.grow(step, ring.base_target + int(self.mixer.fs * MAX_EXTRA_MS / 1000.0))
                else:
                    ring._calm = getattr(ring, "_calm", 0) + 1
                    if ring._calm >= CALM_SECONDS and ring.target > ring.base_target:   # a calm spell: hand some back
                        ring.relax(step)
                        ring._calm = 0

    def _make_block(self, srcs: list, outs: list, block: int, fs: int) -> None:
        t0 = time.perf_counter()
        inputs = {}
        for sid, be in srcs:
            ring = getattr(be, "ring", None)
            inputs[sid] = ring.read(block) if ring is not None else None
        mixed = self.mixer.process(inputs, block)
        t = (np.arange(block) + self._phase) / fs
        for oid, be in outs:
            ring, blk = getattr(be, "ring", None), mixed.get(oid)
            if ring is None or blk is None:
                continue
            left = self._tones.get(oid, 0)
            if left > 0:
                n = min(left, block)
                fade = int(0.1 * fs)
                env = np.minimum(1.0, np.minimum(left, fade) / fade)
                blk = blk.copy()
                blk[:n] += (0.25 * env * np.sin(2 * np.pi * 440.0 * t[:n]))[:, None].astype(np.float32)
                self._tones[oid] = left - n
            ring.write(blk)
        self._phase += block
        self._cost_max = max(self._cost_max, time.perf_counter() - t0)

    def _mix_loop(self) -> None:
        """Make audio whenever the first output device is about to run low (so the sound card's own clock paces us).

        Without any such device it falls back to a wall-clock timer. If the device stops asking for data, a block is
        still made every few periods so other outputs keep playing.
        """
        self._boost_thread()
        self._phase = 0
        now = time.perf_counter()
        nxt = last_watch = last_iter = last_made = now
        while self._running:
            now = time.perf_counter()
            self._gap_max = max(self._gap_max, now - last_iter)
            last_iter = now
            block, fs = self.block, self.mixer.fs
            period = block / fs
            with self._lock:
                srcs = [(i, rt.backend) for i, rt in self._src.items()]
                outs = [(i, rt.backend) for i, rt in self._out.items()]
            master = next((be.ring for _, be in outs if isinstance(getattr(be, "ring", None), DriftRing)), None)
            if master is None:
                if now >= nxt:
                    self._make_block(srcs, outs, block, fs)
                    nxt += period
                    if nxt < now - 2.0:
                        nxt = now
                else:
                    time.sleep(min(nxt - now, 0.002))
            else:
                nxt = now + period
                made = 0
                while made < 8 and self._running and master.fill <= master.target - block // 2:
                    self._make_block(srcs, outs, block, fs)
                    made += 1
                    last_made = time.perf_counter()
                if made == 0:
                    if now - last_made > 3 * period:
                        self._make_block(srcs, outs, block, fs)
                        last_made = now
                    else:
                        time.sleep(0.002)
            if now - last_watch >= 1.0:
                last_watch = now
                self._watchdog([be for _, be in (*srcs, *outs) if be is not None], block)

    def mix_stats(self) -> tuple[float, float]:
        """(longest wait for the mix thread to get a turn, longest time to mix one block), in ms, since last asked."""
        gap, cost = self._gap_max * 1000.0, self._cost_max * 1000.0
        self._gap_max = self._cost_max = 0.0
        return gap, cost

    def stats(self) -> tuple[int, float]:
        """(glitches counted so far, extra buffer in ms the safety net is currently adding)."""
        extra = 0.0
        with self._lock:
            for rt in (*self._src.values(), *self._out.values()):
                for ring in (rt.backend.rings() if rt.backend is not None else []):
                    if getattr(rt.backend, "continuous", True):
                        extra = max(extra, (ring.target - ring.base_target) / self.mixer.fs * 1000.0)
        return self.glitches, extra
