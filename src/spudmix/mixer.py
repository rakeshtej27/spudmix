"""Pure-numpy mixing model: any number of sources, any number of outputs, many-to-many routing.

No audio I/O and no GUI imports here, so everything in this module is testable headlessly.
"""
from __future__ import annotations

import copy
import threading
from dataclasses import dataclass, field

import numpy as np

from .dsp import BANDS, GraphicEQ, db_to_lin

GAIN_MIN_DB, GAIN_MAX_DB = -60.0, 12.0
KINDS = ("mic", "system", "app")
ROUTE_CHANNELS = ("both", "left", "right", "mono")
ROUTE_GAIN_MIN_DB, ROUTE_GAIN_MAX_DB = -24.0, 6.0


def _flat() -> list[float]:
    return [0.0] * len(BANDS)


@dataclass
class SourceState:
    id: str
    kind: str                       # "mic" | "system" | "app"
    name: str
    device: str = ""               # device name ("" = system default) for mic / system
    app: str = ""                  # executable name for kind == "app"
    gain_db: float = 0.0
    pan: float = 0.0               # -1 (L) .. +1 (R)
    mute: bool = False
    solo: bool = False
    eq_on: bool = True
    eq: list = field(default_factory=_flat)
    routes: list = field(default_factory=list)      # ids of outputs this source feeds
    route_gain: dict = field(default_factory=dict)  # output id -> extra level (dB) for this one route
    route_ch: dict = field(default_factory=dict)    # output id -> "both" | "left" | "right" | "mono" (which speaker side)


@dataclass
class OutputState:
    id: str
    name: str
    device: str = ""               # "" = system default playback device
    gain_db: float = 0.0
    mute: bool = False
    eq_on: bool = True
    eq: list = field(default_factory=_flat)
    layout: str = "stereo"         # speaker layout sent to the device: stereo | quad | 5.1 | 7.1
    upmix: str = "matrix"          # how a stereo mix fills extra speakers: front | mirror | matrix
    kind: str = "device"           # "device" = one audio device, "group" = a custom surround system
    speakers: dict = field(default_factory=dict)   # group only: position -> {device, ch, delay_ms, gain_db}


class Mixer:
    def __init__(self, sample_rate: int = 48000):
        self.fs = sample_rate
        self.lock = threading.RLock()
        self.sources: dict[str, SourceState] = {}
        self.outputs: dict[str, OutputState] = {}
        self._counter = 0
        self._eq: dict[str, GraphicEQ] = {}
        self._gain: dict[str, float] = {}
        self.peaks: dict[str, np.ndarray] = {}      # id -> [left, right] linear peak of the last block

    def set_rate(self, fs: int) -> None:
        """Change the mixing sample rate (filters are rebuilt lazily)."""
        with self.lock:
            if int(fs) != self.fs:
                self.fs = int(fs)
                self._eq.clear()

    # ---- model edits (UI thread) ------------------------------------------------------------------
    def _next_id(self, prefix: str) -> str:
        self._counter += 1
        return f"{prefix}{self._counter}"

    def _unique(self, name: str, taken) -> str:
        """Two cards never share a name: a second 'Speakers' becomes 'Speakers 2'."""
        names = {t.lower() for t in taken}
        if name.lower() not in names:
            return name
        n = 2
        while f"{name} {n}".lower() in names:
            n += 1
        return f"{name} {n}"

    def add_output(self, name: str, device: str = "") -> str:
        with self.lock:
            name = self._unique(name, (o.name for o in self.outputs.values()))
            oid = self._next_id("o")
            self.outputs[oid] = OutputState(oid, name, device)
            if not any(s.routes for s in self.sources.values()):     # nothing routed yet: make it audible
                for s in self.sources.values():
                    s.routes.append(oid)
            return oid

    def add_group(self, name: str, layout: str, upmix: str, speakers: dict) -> str:
        """A custom surround system: each speaker position can be sent to a different audio device."""
        with self.lock:
            oid = self.add_output(name, "")
            o = self.outputs[oid]
            o.kind, o.layout, o.upmix, o.speakers = "group", layout, upmix, copy.deepcopy(speakers)
            return oid

    def add_source(self, kind: str, name: str, device: str = "", app: str = "") -> str:
        if kind not in KINDS:
            raise ValueError(kind)
        with self.lock:
            name = self._unique(name, (x.name for x in self.sources.values()))
            sid = self._next_id("s")
            first = next(iter(self.outputs), None)
            self.sources[sid] = SourceState(sid, kind, name, device, app, routes=[first] if first else [])
            return sid

    def remove_source(self, sid: str) -> None:
        with self.lock:
            self.sources.pop(sid, None)
            for d in (self._eq, self._gain, self.peaks):
                d.pop(sid, None)
            for k in [k for k in self._gain if k.startswith(f"{sid}>")]:
                self._gain.pop(k, None)

    def remove_output(self, oid: str) -> None:
        with self.lock:
            self.outputs.pop(oid, None)
            for s in self.sources.values():
                if oid in s.routes:
                    s.routes.remove(oid)
                s.route_gain.pop(oid, None)
                s.route_ch.pop(oid, None)
                self._gain.pop(f"{s.id}>{oid}", None)
            for d in (self._eq, self._gain, self.peaks):
                d.pop(oid, None)

    def set_route_gain(self, sid: str, oid: str, db: float) -> None:
        """Level of one input on one output only (the input's own fader still applies on top)."""
        with self.lock:
            s = self.sources.get(sid)
            if s is not None and oid in self.outputs:
                db = max(ROUTE_GAIN_MIN_DB, min(ROUTE_GAIN_MAX_DB, round(float(db) * 2) / 2))
                if db:
                    s.route_gain[oid] = db
                else:
                    s.route_gain.pop(oid, None)

    def set_route_channels(self, sid: str, oid: str, mode: str) -> None:
        """Which side of the output the input plays on: both (stereo as is), left only, right only, or mono."""
        if mode not in ROUTE_CHANNELS:
            raise ValueError(mode)
        with self.lock:
            s = self.sources.get(sid)
            if s is not None and oid in self.outputs:
                if mode == "both":
                    s.route_ch.pop(oid, None)
                else:
                    s.route_ch[oid] = mode

    def set_route(self, sid: str, oid: str, on: bool) -> None:
        with self.lock:
            s = self.sources.get(sid)
            if s is None or oid not in self.outputs:
                return
            if on and oid not in s.routes:
                s.routes.append(oid)
            elif not on and oid in s.routes:
                s.routes.remove(oid)
                self._gain.pop(f"{sid}>{oid}", None)

    # ---- persistence ------------------------------------------------------------------------------
    def to_dict(self) -> dict:
        with self.lock:
            return {
                "counter": self._counter,
                "sources": [vars(s).copy() | {"eq": list(s.eq), "routes": list(s.routes), "route_gain": dict(s.route_gain),
                                              "route_ch": dict(s.route_ch)} for s in self.sources.values()],
                "outputs": [vars(o).copy() | {"eq": list(o.eq), "speakers": copy.deepcopy(o.speakers)}
                            for o in self.outputs.values()],
            }

    def load_dict(self, data: dict) -> None:
        def build(cls, d):
            allowed = cls.__dataclass_fields__.keys()
            obj = cls(**{k: v for k, v in d.items() if k in allowed})
            if len(obj.eq) != len(BANDS):
                obj.eq = _flat()
            return obj

        with self.lock:
            self.sources.clear()
            self.outputs.clear()
            self._eq.clear()
            for d in data.get("outputs", []):
                o = build(OutputState, d)
                self.outputs[o.id] = o
            for d in data.get("sources", []):
                s = build(SourceState, d)
                s.routes = [r for r in s.routes if r in self.outputs]
                s.route_gain = {k: v for k, v in s.route_gain.items() if k in self.outputs}
                s.route_ch = {k: v for k, v in s.route_ch.items() if k in self.outputs}
                self.sources[s.id] = s
            ids = [int("".join(c for c in k if c.isdigit()) or 0) for k in (*self.sources, *self.outputs)]
            self._counter = max([data.get("counter", 0), *ids])

    def apply_dict(self, data: dict) -> None:
        """Bring the model in line with a snapshot, in place: anything that still exists keeps its filter and gain
        state, so editing a fader or an EQ band never clicks. Used by the engine process."""
        def fields(cls, d):
            allowed = cls.__dataclass_fields__.keys()
            f = {k: v for k, v in d.items() if k in allowed}
            if len(f.get("eq", [])) != len(BANDS):
                f["eq"] = _flat()
            return f

        with self.lock:
            for store, items, cls in ((self.outputs, data.get("outputs", []), OutputState),
                                      (self.sources, data.get("sources", []), SourceState)):
                keep = {d["id"] for d in items}
                for ident in [i for i in store if i not in keep]:
                    store.pop(ident)
                    for cache in (self._eq, self._gain, self.peaks):
                        cache.pop(ident, None)
                ordered = {}
                for d in items:
                    f = fields(cls, d)
                    cur = store.get(d["id"])
                    if cur is None:
                        cur = cls(**f)
                    else:
                        for k, v in f.items():
                            setattr(cur, k, v)
                    ordered[d["id"]] = cur
                store.clear()
                store.update(ordered)
            for s in self.sources.values():
                s.routes = [r for r in s.routes if r in self.outputs]
                s.route_gain = {k: v for k, v in s.route_gain.items() if k in self.outputs}
                s.route_ch = {k: v for k, v in s.route_ch.items() if k in self.outputs}
            self._counter = max(self._counter, int(data.get("counter", 0)))

    # ---- audio thread -----------------------------------------------------------------------------
    def _ramp(self, key: str, target: float, frames: int) -> np.ndarray:
        prev = self._gain.get(key, target)
        self._gain[key] = target
        return np.linspace(prev, target, frames, dtype=np.float32)[:, None]

    def _eq_for(self, key: str) -> GraphicEQ:
        eq = self._eq.get(key)
        if eq is None:
            eq = self._eq[key] = GraphicEQ(self.fs)
        return eq

    def _route_signal(self, s: SourceState, oid: str, x: np.ndarray, frames: int) -> np.ndarray:
        mode = s.route_ch.get(oid, "both")
        if mode != "both":
            mono = (x[:, 0] + x[:, 1]) * 0.7071
            y = np.zeros_like(x)
            if mode == "mono":
                y[:, 0] = y[:, 1] = mono * 0.7071
            else:
                y[:, 0 if mode == "left" else 1] = mono
            x = y
        db = s.route_gain.get(oid, 0.0)
        key = f"{s.id}>{oid}"
        if db or key in self._gain:
            self._gain.setdefault(key, 1.0)         # a new route level fades in from unity instead of clicking
            x = x * self._ramp(key, db_to_lin(db), frames)
            if not db and abs(self._gain[key] - 1.0) < 1e-6:
                self._gain.pop(key, None)          # back at unity: stop doing the extra multiply
        return x

    def process(self, inputs: dict[str, np.ndarray | None], frames: int) -> dict[str, np.ndarray]:
        """inputs: one (frames, 2) block per source id (missing/None = silence). Returns one block per output id."""
        with self.lock:
            out = {oid: np.zeros((frames, 2), dtype=np.float32) for oid in self.outputs}
            any_solo = any(s.solo for s in self.sources.values())
            for sid, s in self.sources.items():
                x = inputs.get(sid)
                if x is None or not s.routes:
                    self.peaks[sid] = np.zeros(2, dtype=np.float32)
                    continue
                eq = self._eq_for(sid)
                eq.set_gains(s.eq if s.eq_on else _flat())
                x = eq.process(np.asarray(x, dtype=np.float32))
                theta = (s.pan + 1.0) * np.pi / 4.0                         # constant-power pan
                x = x * (np.array([np.cos(theta), np.sin(theta)], dtype=np.float32) * np.sqrt(2.0))
                silent = s.mute or (any_solo and not s.solo) or s.gain_db <= GAIN_MIN_DB
                x = x * self._ramp(sid, 0.0 if silent else db_to_lin(s.gain_db), frames)
                self.peaks[sid] = np.abs(x).max(axis=0)
                for oid in s.routes:
                    if oid in out:
                        out[oid] += self._route_signal(s, oid, x, frames)
            for oid, o in self.outputs.items():
                eq = self._eq_for(oid)
                eq.set_gains(o.eq if o.eq_on else _flat())
                y = eq.process(out[oid])
                silent = o.mute or o.gain_db <= GAIN_MIN_DB
                y = np.clip(y * self._ramp(oid, 0.0 if silent else db_to_lin(o.gain_db), frames), -1.0, 1.0)
                self.peaks[oid] = np.abs(y).max(axis=0)
                out[oid] = y
        return out
