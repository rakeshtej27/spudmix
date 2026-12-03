"""Jitter/drift-absorbing audio buffer with built-in sample-rate conversion.

Every stream in SpudMix (microphone, system audio, app, speakers, Bluetooth headset...) runs on its own
hardware clock at its own sample rate. A DriftRing sits between such a stream and the mixer clock. The reader
takes audio at the engine rate; internally a Lanczos fractional resampler converts the rate, and a gentle
proportional controller nudges the ratio (+/-0.5 %) so the buffer level stays near its target. That absorbs both
rate mismatches (44.1 kHz vs 48 kHz, 16 kHz Bluetooth hands-free...) and slow clock drift without clicks.
"""
from __future__ import annotations

import threading

import numpy as np

_A = 4                       # Lanczos lobes
_PHASES = 512
_OFFS = np.arange(-_A + 1, _A + 1)          # taps: i0-3 .. i0+4


def _make_table() -> np.ndarray:
    frac = (np.arange(_PHASES + 1) / _PHASES)[:, None]
    d = frac - _OFFS[None, :]
    w = np.sinc(d) * np.sinc(d / _A)
    w[np.abs(d) >= _A] = 0.0
    return (w / w.sum(axis=1, keepdims=True)).astype(np.float32)


_TABLE = _make_table()
_MAX_ADJ = 0.005


class DriftRing:
    def __init__(self, src_rate: float, dst_rate: float, target_frames: int, max_frames: int | None = None):
        self.src_rate = float(src_rate)
        self.base = float(src_rate) / float(dst_rate)   # source frames consumed per output frame
        self.target = max(64, int(target_frames))
        self.base_target = self.target
        self.holding = False                  # ran dry: stay silent until the safety margin is rebuilt
        self.max = int(max_frames or self.target * 8)
        self.buf = np.zeros((_A - 1, 2), dtype=np.float32)
        self.pos = float(_A - 1)
        self.lock = threading.Lock()
        self.underruns = 0

    @property
    def fill(self) -> int:
        with self.lock:
            return int(len(self.buf) - self.pos)

    def grow(self, frames: int, limit: int) -> bool:
        """Raise the fill target (more safety margin, more delay). Returns False once the limit is reached."""
        with self.lock:
            if self.target >= limit:
                return False
            self.target = min(limit, self.target + int(frames))
            self.max = max(self.max, self.target * 8)
            return True

    def relax(self, frames: int) -> None:
        """Hand back some of the extra safety margin (after a long glitch-free spell)."""
        with self.lock:
            self.target = max(self.base_target, self.target - int(frames))

    def prime(self, frames: int) -> None:
        """Pre-fill with silence so a freshly started consumer has headroom."""
        self.write(np.zeros((int(frames), 2), dtype=np.float32))

    def write(self, x: np.ndarray) -> None:
        if x.size == 0:
            return
        with self.lock:
            self.buf = np.concatenate((self.buf, x.astype(np.float32, copy=False)))
            over = len(self.buf) - self.max
            if over > 0:                      # consumer stalled: drop the oldest audio
                self.buf = self.buf[over:]
                self.pos = max(self.pos - over, float(_A - 1))

    def read(self, n: int) -> np.ndarray:
        out = np.zeros((n, 2), dtype=np.float32)
        with self.lock:
            buf, length = self.buf, len(self.buf)
            if self.holding:                  # after an underrun, rebuild the margin instead of glitching repeatedly
                if length - self.pos < min(self.target, max(1024, self.target // 2)):    # short pause, not a long one
                    return out
                self.holding = False
            err = (length - self.pos - self.target) / self.target
            ratio = self.base * (1.0 + float(np.clip(err * 0.01, -_MAX_ADJ, _MAX_ADJ)))
            p = self.pos + np.arange(n) * ratio
            i0 = np.floor(p).astype(np.int64)
            m = int(np.count_nonzero(i0 + _A < length))
            if m < n:
                self.underruns += 1
                self.holding = True
            if m:
                phase = np.rint((p[:m] - i0[:m]) * _PHASES).astype(np.int64)
                idx = np.clip(i0[:m, None] + _OFFS[None, :], 0, length - 1)
                out[:m] = np.einsum("mt,mtc->mc", _TABLE[phase], buf[idx])
                self.pos = float(p[m - 1] + ratio)
                drop = int(np.floor(self.pos)) - (_A - 1)
                if drop > 0:
                    self.buf = buf[drop:]
                    self.pos -= drop
        return out
