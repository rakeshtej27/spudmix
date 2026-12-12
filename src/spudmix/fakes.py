"""Stand-in devices: used by the tests and by `--demo`, so the whole app can run with no audio hardware."""
from __future__ import annotations

import threading
import time

import numpy as np

from .backends import Backend, Config
from .ring import DriftRing


class FakeIn(Backend):
    """Does nothing by itself; tests write into `.ring`."""

    def __init__(self, spec: dict, cfg: Config):
        self.cfg, self.spec = cfg, spec
        self.ring = DriftRing(cfg.fs, cfg.fs, 1024)
        self.state, self.message = "ok", "fake"
        self.stopped = False

    def start(self) -> None:
        self.ring.prime(1024)

    def stop(self) -> None:
        self.stopped = True


class FakeOut(FakeIn):
    pass


def factory(slot: str, spec: dict, cfg: Config) -> Backend:
    return (FakeOut if slot == "out" else FakeIn)(spec, cfg)


class DemoIn(Backend):
    """A 'microphone' that plays a quiet two-tone chord in real time."""

    def __init__(self, spec: dict, cfg: Config):
        self.cfg = cfg
        self.ring = DriftRing(cfg.fs, cfg.fs, int(cfg.block * cfg.in_blocks))
        self.state, self.message = "ok", "demo tone"
        self._stop = threading.Event()

    def start(self) -> None:
        self.ring.prime(self.ring.target)
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self) -> None:
        fs, n, phase = self.cfg.fs, 480, 0
        nxt = time.perf_counter()
        while not self._stop.is_set():
            t = (np.arange(n) + phase) / fs
            x = 0.25 * np.sin(2 * np.pi * 220 * t) + 0.15 * np.sin(2 * np.pi * 330 * t)
            self.ring.write(np.stack([x, x], axis=1).astype(np.float32))
            phase += n
            nxt += n / fs
            time.sleep(max(0.0, nxt - time.perf_counter()))

    def stop(self) -> None:
        self._stop.set()
        self.state = "stopped"


class DemoOut(Backend):
    """A 'sound card' that drains its buffer in real time, like a device would."""

    def __init__(self, spec: dict, cfg: Config):
        self.cfg = cfg
        self.ring = DriftRing(cfg.fs, cfg.fs, int(cfg.block * cfg.out_blocks))
        self.state, self.message = "ok", f"{cfg.fs / 1000:g} kHz · demo"
        self.dev_latency_ms = 10.0
        self.cb_max = 0.0
        self._stop = threading.Event()

    def start(self) -> None:
        self.ring.prime(self.ring.target)
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self) -> None:
        n, per = 480, 480 / self.cfg.fs
        nxt = time.perf_counter()
        while not self._stop.is_set():
            t0 = time.perf_counter()
            self.ring.read(n)
            self.cb_max = max(self.cb_max, time.perf_counter() - t0)
            nxt += per
            time.sleep(max(0.0, nxt - time.perf_counter()))

    def stop(self) -> None:
        self._stop.set()
        self.state = "stopped"


def demo_factory(slot: str, spec: dict, cfg: Config) -> Backend:
    return (DemoOut if slot == "out" else DemoIn)(spec, cfg)
