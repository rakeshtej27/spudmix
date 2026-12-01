"""Real-time audio I/O via sounddevice (PortAudio).

Design: every selected input device gets its own InputStream that pushes into a
ring buffer. The first enabled output device acts as the master clock: its
callback pulls one block from each input ring, runs the Mixer, and pushes the
resulting bus blocks into per-output ring buffers drained by the other output
streams. Virtual inputs/buses (VIRT*/B*) map to any device you choose, e.g. a
virtual audio cable installed on your OS.
"""
from __future__ import annotations

import threading

import numpy as np

from .mixer import ALL_BUSES, STRIP_NAMES, Mixer


class Ring:
    """Lock-protected float32 stereo ring buffer."""

    def __init__(self, capacity: int):
        self.buf = np.zeros((capacity, 2), dtype=np.float32)
        self.cap = capacity
        self.r = self.w = self.count = 0
        self.lock = threading.Lock()

    def write(self, x: np.ndarray) -> None:
        n = len(x)
        with self.lock:
            if n > self.cap:
                x, n = x[-self.cap:], self.cap
            first = min(n, self.cap - self.w)
            self.buf[self.w:self.w + first] = x[:first]
            self.buf[:n - first] = x[first:]
            self.w = (self.w + n) % self.cap
            self.count += n
            if self.count > self.cap:            # overrun: drop oldest
                self.r = self.w
                self.count = self.cap

    def read(self, n: int) -> np.ndarray:
        out = np.zeros((n, 2), dtype=np.float32)
        with self.lock:
            m = min(n, self.count)
            first = min(m, self.cap - self.r)
            out[:first] = self.buf[self.r:self.r + first]
            out[first:m] = self.buf[:m - first]
            self.r = (self.r + m) % self.cap
            self.count -= m
        return out


def _to_stereo(indata: np.ndarray) -> np.ndarray:
    if indata.shape[1] == 1:
        return np.repeat(indata, 2, axis=1)
    return indata[:, :2].astype(np.float32, copy=True)


def _sd():
    import sounddevice as sd  # lazy: keeps Ring/Engine importable without PortAudio
    return sd


def list_devices() -> dict:
    """Return {"inputs": [(index, label)], "outputs": [(index, label)]}; label includes the host API."""
    sd = _sd()
    apis = [a["name"] for a in sd.query_hostapis()]
    devs = sd.query_devices()

    def label(d):
        return f"{d['name']} ({apis[d['hostapi']]})"

    return {
        "inputs": [(i, label(d)) for i, d in enumerate(devs) if d["max_input_channels"] > 0],
        "outputs": [(i, label(d)) for i, d in enumerate(devs) if d["max_output_channels"] > 0],
    }


class Engine:
    def __init__(self, mixer: Mixer, blocksize: int = 512):
        self.mixer, self.block = mixer, blocksize
        self.in_dev: dict[int, int] = {}       # strip index -> device index
        self.out_dev: dict[str, int] = {}      # bus name   -> device index
        self._in_rings: dict[int, Ring] = {}
        self._out_rings: dict[str, Ring] = {}
        self._streams: list = []
        self._master: str | None = None
        self.running = False

    def configure(self, in_dev: dict[int, int], out_dev: dict[str, int]) -> None:
        self.in_dev, self.out_dev = dict(in_dev), dict(out_dev)

    def start(self) -> None:
        sd = _sd()
        self.stop()
        fs = self.mixer.fs
        for strip, dev in self.in_dev.items():
            ring = self._in_rings[strip] = Ring(fs)
            ch = min(2, sd.query_devices(dev)["max_input_channels"])
            s = sd.InputStream(device=dev, channels=ch, samplerate=fs, blocksize=self.block,
                               dtype="float32", callback=self._make_in_cb(ring))
            self._streams.append(s)
        buses = sorted(self.out_dev, key=ALL_BUSES.index)
        self._master = buses[0] if buses else None
        for bus in buses:
            self._out_rings[bus] = Ring(fs)
            s = sd.OutputStream(device=self.out_dev[bus], channels=2, samplerate=fs,
                                blocksize=self.block, dtype="float32",
                                callback=self._make_out_cb(bus))
            self._streams.append(s)
        for s in self._streams:
            s.start()
        self.running = True

    def stop(self) -> None:
        for s in self._streams:
            try:
                s.stop()
                s.close()
            except Exception:
                pass
        self._streams.clear()
        self._in_rings.clear()
        self._out_rings.clear()
        self.running = False

    def _make_in_cb(self, ring: Ring):
        def cb(indata, frames, time, status):
            ring.write(_to_stereo(indata))
        return cb

    def _make_out_cb(self, bus: str):
        def cb(outdata, frames, time, status):
            if bus == self._master:
                inputs = [self._in_rings[i].read(frames) if i in self._in_rings else None
                          for i in range(len(STRIP_NAMES))]
                outs = self.mixer.process(inputs)
                for name, ring in self._out_rings.items():
                    if name != bus:
                        ring.write(outs[ALL_BUSES.index(name)])
                outdata[:] = outs[ALL_BUSES.index(bus)]
            else:
                outdata[:] = self._out_rings[bus].read(frames)
        return cb
