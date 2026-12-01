"""Pure-numpy mixing engine: strips -> routing matrix -> buses. No audio I/O here."""
from __future__ import annotations

import threading
from dataclasses import dataclass, field

import numpy as np

from .dsp import Compressor, Gate, ThreeBandEQ, db_to_lin

HW_INPUTS = 5
VIRTUAL_INPUTS = 3
HW_BUSES = [f"A{i}" for i in range(1, 6)]
VIRTUAL_BUSES = [f"B{i}" for i in range(1, 4)]
ALL_BUSES = HW_BUSES + VIRTUAL_BUSES
STRIP_NAMES = [f"HW{i}" for i in range(1, HW_INPUTS + 1)] + \
              [f"VIRT{i}" for i in range(1, VIRTUAL_INPUTS + 1)]

GAIN_MIN_DB, GAIN_MAX_DB = -60.0, 12.0


@dataclass
class StripState:
    name: str
    gain_db: float = 0.0
    pan: float = 0.0              # -1 (L) .. +1 (R)
    mute: bool = False
    solo: bool = False
    mono: bool = False
    bass: float = 0.0
    mid: float = 0.0
    treble: float = 0.0
    gate_db: float = -100.0       # <= -100 disables
    comp_db: float = 0.0          # >= 0 disables
    routes: dict = field(default_factory=lambda: {b: False for b in ALL_BUSES})


@dataclass
class BusState:
    name: str
    gain_db: float = 0.0
    mute: bool = False
    mono: bool = False


class Mixer:
    """Thread-safe mixer. `process` takes one block per strip and returns one per bus."""

    def __init__(self, sample_rate: int = 48000):
        self.fs = sample_rate
        self.lock = threading.RLock()
        self.strips = [StripState(n) for n in STRIP_NAMES]
        self.strips[0].routes["A1"] = True
        self.buses = [BusState(n) for n in ALL_BUSES]
        self._eq = [ThreeBandEQ(sample_rate) for _ in self.strips]
        self._gate = [Gate(sample_rate) for _ in self.strips]
        self._comp = [Compressor(sample_rate) for _ in self.strips]
        self._prev_gain = [1.0] * len(self.strips)
        self._prev_bus_gain = [1.0] * len(self.buses)
        # peak meters (linear), written by audio thread, read by GUI
        self.strip_peak = np.zeros((len(self.strips), 2), dtype=np.float32)
        self.bus_peak = np.zeros((len(self.buses), 2), dtype=np.float32)

    # ---- control helpers -------------------------------------------------
    def bus_index(self, name: str) -> int:
        return ALL_BUSES.index(name)

    def set_route(self, strip: int, bus: str, enabled: bool) -> None:
        with self.lock:
            self.strips[strip].routes[bus] = bool(enabled)

    def to_dict(self) -> dict:
        with self.lock:
            return {
                "strips": [vars(s).copy() | {"routes": dict(s.routes)} for s in self.strips],
                "buses": [vars(b).copy() for b in self.buses],
            }

    def load_dict(self, data: dict) -> None:
        with self.lock:
            for s, d in zip(self.strips, data.get("strips", [])):
                for k, v in d.items():
                    if k == "routes":
                        s.routes.update({b: bool(v.get(b, False)) for b in ALL_BUSES})
                    elif k != "name" and hasattr(s, k):
                        setattr(s, k, v)
            for b, d in zip(self.buses, data.get("buses", [])):
                for k, v in d.items():
                    if k != "name" and hasattr(b, k):
                        setattr(b, k, v)

    # ---- audio thread ----------------------------------------------------
    def process(self, inputs: list[np.ndarray | None]) -> list[np.ndarray]:
        """inputs: len(strips) arrays shaped (frames, 2) float32 (or None = silence)."""
        frames = next((x.shape[0] for x in inputs if x is not None), 0)
        out = [np.zeros((frames, 2), dtype=np.float32) for _ in self.buses]
        if frames == 0:
            return out
        with self.lock:
            any_solo = any(s.solo for s in self.strips)
            for i, (s, x) in enumerate(zip(self.strips, inputs)):
                if x is None:
                    self.strip_peak[i] = 0
                    continue
                x = np.asarray(x, dtype=np.float32)
                x = self._gate[i].process(x, s.gate_db)
                self._eq[i].set_gains(s.bass, s.mid, s.treble)
                x = self._eq[i].process(x)
                x = self._comp[i].process(x, s.comp_db)
                if s.mono:
                    x = np.repeat(x.mean(axis=1, keepdims=True), 2, axis=1)
                # constant-power pan
                theta = (s.pan + 1.0) * np.pi / 4.0
                x = x * np.array([np.cos(theta), np.sin(theta)], dtype=np.float32) * np.sqrt(2.0)
                silent = s.mute or (any_solo and not s.solo)
                target = 0.0 if silent else db_to_lin(s.gain_db) if s.gain_db > GAIN_MIN_DB else 0.0
                ramp = np.linspace(self._prev_gain[i], target, frames, dtype=np.float32)[:, None]
                self._prev_gain[i] = target
                x = x * ramp
                self.strip_peak[i] = np.abs(x).max(axis=0)
                for bus_name, on in s.routes.items():
                    if on:
                        out[self.bus_index(bus_name)] += x
            for j, b in enumerate(self.buses):
                y = out[j]
                if b.mono:
                    y = np.repeat(y.mean(axis=1, keepdims=True), 2, axis=1)
                target = 0.0 if b.mute else db_to_lin(b.gain_db)
                ramp = np.linspace(self._prev_bus_gain[j], target, frames, dtype=np.float32)[:, None]
                self._prev_bus_gain[j] = target
                y = np.clip(y * ramp, -1.0, 1.0)
                self.bus_peak[j] = np.abs(y).max(axis=0)
                out[j] = y
        return out
