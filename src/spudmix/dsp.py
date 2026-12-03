"""DSP: 10-band graphic equaliser built from cascaded peaking biquads."""
from __future__ import annotations

import math

import numpy as np
from scipy import signal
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


# ---- surround ---------------------------------------------------------------------------------------
# Channel order follows the Windows default speaker masks:
#   4 = FL FR BL BR, 6 = FL FR FC LFE BL BR, 8 = FL FR FC LFE BL BR SL SR
LAYOUTS = {"stereo": 2, "quad": 4, "5.1": 6, "7.1": 8}
LAYOUT_LABELS = {"stereo": "Stereo", "quad": "Quadraphonic (4.0)", "5.1": "Surround 5.1", "7.1": "Surround 7.1"}
UPMIX_MODES = {
    "front": "Front speakers only",
    "mirror": "Fill every speaker (copy the stereo mix)",
    "matrix": "Surround matrix (centre, bass and rear ambience)",
}


def layout_for_channels(n: int) -> str:
    return {2: "stereo", 4: "quad", 6: "5.1", 8: "7.1"}.get(n, "stereo")


class Upmixer:
    """Turns a stereo mix into 4, 6 or 8 speaker channels. Stateful (bass filter, rear delay): keep one per stream."""

    def __init__(self, channels: int, mode: str, fs: float):
        self.n = max(2, int(channels))
        self.mode = mode if mode in UPMIX_MODES else "mirror"
        self.fs = float(fs)
        self._delay = max(1, int(0.012 * fs))
        self._tail = np.zeros(self._delay, dtype=np.float32)
        fc = min(120.0, fs / 2 * 0.45)
        self._sos = signal.butter(2, fc, btype="low", fs=fs, output="sos")
        self._zi = np.zeros((self._sos.shape[0], 2))

    def _bass(self, mid: np.ndarray) -> np.ndarray:
        y, self._zi = signal.sosfilt(self._sos, mid.astype(np.float64), zi=self._zi)
        return y.astype(np.float32)

    def _rear(self, side: np.ndarray) -> np.ndarray:
        joined = np.concatenate((self._tail, side))
        self._tail = joined[len(joined) - self._delay:].copy()
        return joined[: len(side)]

    def process(self, x: np.ndarray) -> np.ndarray:
        n_frames = len(x)
        left, right = x[:, 0], x[:, 1]
        out = np.zeros((n_frames, self.n), dtype=np.float32)
        out[:, 0], out[:, 1] = left, right
        if self.n == 2:
            return out
        mid = 0.5 * (left + right)
        side = 0.5 * (left - right)
        has_c = self.n >= 6
        if self.mode == "front":
            if has_c:                                     # keep the bass line alive on 5.1 / 7.1
                out[:, 3] = self._bass(mid)
            return out
        if self.mode == "mirror":
            if has_c:
                out[:, 2] = 0.707 * mid
                out[:, 3] = self._bass(mid)
            rear = 2 if self.n == 4 else 4
            out[:, rear], out[:, rear + 1] = left, right
            if self.n == 8:
                out[:, 6], out[:, 7] = left, right
            return out
        # matrix: centre carries the mid, rears carry delayed opposite-phase ambience
        rear_sig = self._rear(side)
        if has_c:
            out[:, 2] = 0.707 * mid
            out[:, 3] = self._bass(mid)
        rear = 2 if self.n == 4 else 4
        out[:, rear], out[:, rear + 1] = rear_sig, -rear_sig
        if self.n == 8:
            out[:, 6], out[:, 7] = 0.7 * side, -0.7 * side
        return out


# ---- custom surround systems (each speaker can live on a different device) ---------------------------
LAYOUT_POSITIONS = {
    "stereo": ("FL", "FR"),
    "quad": ("FL", "FR", "BL", "BR"),
    "5.1": ("FL", "FR", "FC", "LFE", "BL", "BR"),
    "7.1": ("FL", "FR", "FC", "LFE", "BL", "BR", "SL", "SR"),
}
POSITION_LABELS = {"FL": "Front left", "FR": "Front right", "FC": "Centre", "LFE": "Subwoofer",
                   "BL": "Rear left", "BR": "Rear right", "SL": "Side left", "SR": "Side right"}
MAX_TRIM_DELAY_MS = 250.0


class SpeakerBus:
    """Stereo mix -> one signal per speaker position, with a level trim and a delay for each speaker.

    The delay lines are what let speakers on different devices line up (a Bluetooth speaker may lag a wired one
    by 150 ms, so the wired one gets that much delay).
    """

    def __init__(self, layout: str, mode: str, fs: float, trims: dict | None = None):
        self.positions = LAYOUT_POSITIONS.get(layout, LAYOUT_POSITIONS["stereo"])
        self.up = Upmixer(len(self.positions), mode, fs)
        trims = trims or {}
        n = len(self.positions)
        self.gain = np.ones(n, dtype=np.float32)
        self.delay = np.zeros(n, dtype=np.int64)
        for i, pos in enumerate(self.positions):
            t = trims.get(pos) or {}
            self.gain[i] = db_to_lin(float(t.get("gain_db", 0.0)))
            ms = max(0.0, min(MAX_TRIM_DELAY_MS, float(t.get("delay_ms", 0.0))))
            self.delay[i] = int(round(ms / 1000.0 * fs))
        self._tails = [np.zeros(int(d), dtype=np.float32) for d in self.delay]

    def process(self, x: np.ndarray) -> np.ndarray:
        y = self.up.process(x) * self.gain[None, :]
        for i, d in enumerate(self.delay):
            if d > 0:
                joined = np.concatenate((self._tails[i], y[:, i]))
                self._tails[i] = joined[len(joined) - d:].copy()
                y[:, i] = joined[: len(y)]
        return y
