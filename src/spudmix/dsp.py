"""Small DSP toolbox: biquad EQ, noise gate, compressor, level helpers."""
from __future__ import annotations

import math

import numpy as np
from scipy.signal import lfilter


def db_to_lin(db: float) -> float:
    return 10.0 ** (db / 20.0)


def lin_to_db(x: float, floor: float = -120.0) -> float:
    return max(floor, 20.0 * math.log10(x)) if x > 1e-6 else floor


def _biquad_coeffs(kind: str, fs: float, f0: float, gain_db: float, q: float = 0.707):
    """RBJ Audio-EQ-Cookbook coefficients, normalised so a0 == 1."""
    a_lin = 10.0 ** (gain_db / 40.0)
    w0 = 2.0 * math.pi * f0 / fs
    cw, sw = math.cos(w0), math.sin(w0)
    alpha = sw / (2.0 * q)
    if kind == "peak":
        b = [1 + alpha * a_lin, -2 * cw, 1 - alpha * a_lin]
        a = [1 + alpha / a_lin, -2 * cw, 1 - alpha / a_lin]
    elif kind == "lowshelf":
        s = 2 * math.sqrt(a_lin) * alpha
        b = [a_lin * ((a_lin + 1) - (a_lin - 1) * cw + s),
             2 * a_lin * ((a_lin - 1) - (a_lin + 1) * cw),
             a_lin * ((a_lin + 1) - (a_lin - 1) * cw - s)]
        a = [(a_lin + 1) + (a_lin - 1) * cw + s,
             -2 * ((a_lin - 1) + (a_lin + 1) * cw),
             (a_lin + 1) + (a_lin - 1) * cw - s]
    elif kind == "highshelf":
        s = 2 * math.sqrt(a_lin) * alpha
        b = [a_lin * ((a_lin + 1) + (a_lin - 1) * cw + s),
             -2 * a_lin * ((a_lin - 1) + (a_lin + 1) * cw),
             a_lin * ((a_lin + 1) + (a_lin - 1) * cw - s)]
        a = [(a_lin + 1) - (a_lin - 1) * cw + s,
             2 * ((a_lin - 1) - (a_lin + 1) * cw),
             (a_lin + 1) - (a_lin - 1) * cw - s]
    else:
        raise ValueError(f"unknown biquad kind {kind!r}")
    b = np.array(b) / a[0]
    a = np.array(a) / a[0]
    return b, a


class Biquad:
    """Stateful multichannel biquad (frames x channels float32 arrays)."""

    def __init__(self, kind: str, fs: float, f0: float, gain_db: float = 0.0,
                 q: float = 0.707, channels: int = 2):
        self.kind, self.fs, self.f0, self.q, self.channels = kind, fs, f0, q, channels
        self.gain_db = 0.0
        self.zi = np.zeros((2, channels))
        self.b = np.array([1.0, 0.0, 0.0])
        self.a = np.array([1.0, 0.0, 0.0])
        self.set_gain(gain_db)

    def set_gain(self, gain_db: float) -> None:
        self.gain_db = float(gain_db)
        if abs(gain_db) < 1e-3:
            self.b = np.array([1.0, 0.0, 0.0])
            self.a = np.array([1.0, 0.0, 0.0])
        else:
            self.b, self.a = _biquad_coeffs(self.kind, self.fs, self.f0, gain_db, self.q)

    @property
    def bypassed(self) -> bool:
        return abs(self.gain_db) < 1e-3

    def process(self, x: np.ndarray) -> np.ndarray:
        if self.bypassed:
            return x
        y, self.zi = lfilter(self.b, self.a, x, axis=0, zi=self.zi)
        return y.astype(np.float32, copy=False)


class ThreeBandEQ:
    """Bass (low shelf 120 Hz) / Mid (peak 1 kHz) / Treble (high shelf 8 kHz)."""

    def __init__(self, fs: float, channels: int = 2):
        self.bands = [
            Biquad("lowshelf", fs, 120.0, 0.0, 0.707, channels),
            Biquad("peak", fs, 1000.0, 0.0, 0.9, channels),
            Biquad("highshelf", fs, 8000.0, 0.0, 0.707, channels),
        ]

    def set_gains(self, bass: float, mid: float, treble: float) -> None:
        for band, g in zip(self.bands, (bass, mid, treble)):
            if band.gain_db != g:
                band.set_gain(g)

    def process(self, x: np.ndarray) -> np.ndarray:
        for band in self.bands:
            x = band.process(x)
        return x


class Gate:
    """Simple downward-expander style noise gate with attack/release smoothing."""

    def __init__(self, fs: float):
        self.fs = fs
        self.env = 0.0
        self.gain = 1.0

    def process(self, x: np.ndarray, threshold_db: float) -> np.ndarray:
        if threshold_db <= -100.0:
            return x
        peak = float(np.max(np.abs(x))) if x.size else 0.0
        target = 1.0 if lin_to_db(peak) > threshold_db else 0.0
        frames = x.shape[0]
        coeff = 1.0 - math.exp(-frames / (self.fs * (0.005 if target > self.gain else 0.15)))
        new_gain = self.gain + (target - self.gain) * coeff
        ramp = np.linspace(self.gain, new_gain, frames, dtype=np.float32)[:, None]
        self.gain = new_gain
        return x * ramp


class Compressor:
    """Feed-forward peak compressor with block-rate gain computer."""

    def __init__(self, fs: float):
        self.fs = fs
        self.gain = 1.0

    def process(self, x: np.ndarray, threshold_db: float, ratio: float = 4.0) -> np.ndarray:
        if threshold_db >= 0.0 or x.size == 0:
            return x
        peak_db = lin_to_db(float(np.max(np.abs(x))))
        over = max(0.0, peak_db - threshold_db)
        target = db_to_lin(-over * (1.0 - 1.0 / ratio))
        frames = x.shape[0]
        tc = 0.01 if target < self.gain else 0.2
        coeff = 1.0 - math.exp(-frames / (self.fs * tc))
        new_gain = self.gain + (target - self.gain) * coeff
        ramp = np.linspace(self.gain, new_gain, frames, dtype=np.float32)[:, None]
        self.gain = new_gain
        return x * ramp
