"""DSP: 10-band graphic equaliser built from cascaded peaking biquads."""
from __future__ import annotations

import math

import numpy as np
from scipy.signal import sosfilt, sosfreqz

BANDS = (31.0, 62.0, 125.0, 250.0, 500.0, 1000.0, 2000.0, 4000.0, 8000.0, 16000.0)
BAND_LABELS = ("31", "62", "125", "250", "500", "1k", "2k", "4k", "8k", "16k")
EQ_RANGE_DB = 12.0
_Q = 1.41  # about one octave wide, so neighbouring bands overlap smoothly

PRESETS: dict[str, tuple[float, ...]] = {
    "Flat": (0, 0, 0, 0, 0, 0, 0, 0, 0, 0),
    "Bass boost": (6, 5, 4, 2, 0, 0, 0, 0, 0, 0),
    "Treble boost": (0, 0, 0, 0, 0, 1, 2, 4, 5, 6),
    "Voice clarity": (-4, -3, -2, 0, 1, 3, 4, 3, 1, 0),
    "Warm": (3, 3, 2, 1, 0, -1, -1, -2, -3, -3),
    "Loudness": (5, 4, 2, 0, -1, -1, 0, 2, 4, 5),
    "Rock": (4, 3, 2, 0, -1, 0, 2, 3, 4, 4),
    "Late night": (-3, -2, 0, 1, 2, 2, 1, 0, -2, -4),
}


def peaking_sos(fs: float, f0: float, gain_db: float, q: float = _Q) -> np.ndarray:
    """One RBJ peaking section as a second-order-section row [b0 b1 b2 1 a1 a2]."""
    if abs(gain_db) < 1e-3 or f0 >= fs / 2.2:
        return np.array([1.0, 0.0, 0.0, 1.0, 0.0, 0.0])
    a = 10.0 ** (gain_db / 40.0)
    w0 = 2.0 * math.pi * f0 / fs
    alpha = math.sin(w0) / (2.0 * q)
    cw = math.cos(w0)
    b = np.array([1 + alpha * a, -2 * cw, 1 - alpha * a])
    den = np.array([1 + alpha / a, -2 * cw, 1 - alpha / a])
    return np.concatenate((b / den[0], [1.0], den[1:] / den[0]))


class GraphicEQ:
    """Stateful 10-band equaliser for (frames, channels) float32 blocks."""

    def __init__(self, fs: float, channels: int = 2):
        self.fs, self.channels = float(fs), channels
        self.gains = np.zeros(len(BANDS))
        self._build()
        self._zi = np.zeros((len(BANDS), 2, channels))

    def _build(self) -> None:
        self.sos = np.vstack([peaking_sos(self.fs, f, g) for f, g in zip(BANDS, self.gains, strict=True)])

    @property
    def flat(self) -> bool:
        return bool(np.all(np.abs(self.gains) < 1e-3))

    def set_gains(self, gains) -> None:
        g = np.clip(np.asarray(gains, dtype=float), -EQ_RANGE_DB, EQ_RANGE_DB)
        if not np.array_equal(g, self.gains):
            self.gains = g
            self._build()

    def process(self, x: np.ndarray) -> np.ndarray:
        if self.flat or x.size == 0:
            return x
        y, self._zi = sosfilt(self.sos, x, axis=0, zi=self._zi)
        return y.astype(np.float32, copy=False)

    def response_db(self, freqs: np.ndarray) -> np.ndarray:
        """Magnitude response in dB at the given frequencies (Hz)."""
        _, h = sosfreqz(self.sos, worN=freqs, fs=self.fs)
        return 20.0 * np.log10(np.maximum(np.abs(h), 1e-9))


def response_for(gains, freqs: np.ndarray, fs: float = 48000.0) -> np.ndarray:
    eq = GraphicEQ(fs)
    eq.set_gains(gains)
    return eq.response_db(freqs)


def db_to_lin(db: float) -> float:
    return 10.0 ** (db / 20.0)


def lin_to_db(x: float, floor: float = -120.0) -> float:
    return max(floor, 20.0 * math.log10(x)) if x > 1e-6 else floor
