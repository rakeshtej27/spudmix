"""The routing screen: for every input (app, mic, system audio) choose which outputs it plays on, how loud it is
on each one, and which side (left, right, both, mono) it uses. This is what decides 'which app plays out of which
speaker'."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QGridLayout, QHBoxLayout, QLabel, QPushButton, QScrollArea, QSlider, QVBoxLayout, QWidget

from ..mixer import ROUTE_CHANNELS, ROUTE_GAIN_MAX_DB, ROUTE_GAIN_MIN_DB, Mixer
from .glass import Badge, GlassCard
from .icons import kind_glyph
from .scale import px
from .widgets import ElidedLabel, chip

SIDE_TEXT = {"both": "Stereo", "left": "Left only", "right": "Right only", "mono": "Mono"}
SIDE_TIP = {"both": "Plays in stereo, as the app sends it", "left": "Only the left speaker of this output",
            "right": "Only the right speaker of this output", "mono": "Both speakers, same signal"}


def _db(v: float) -> str:
    return f"{v:+.1f} dB" if v else "0 dB"


class RouteCell(GlassCard):
    """One input on one output: on/off, level, side."""

    def __init__(self, mixer: Mixer, sid: str, oid: str, changed):
        super().__init__(16)
        self.mixer, self.sid, self.oid, self.changed = mixer, sid, oid, changed
        s = mixer.sources[sid]
        lay = QVBoxLayout(self)
        lay.setContentsMargins(px(10), px(9), px(10), px(9))
        lay.setSpacing(px(6))
        self.play = chip("Playing here" if oid in s.routes else "Off", "route", oid in s.routes)
        self.play.setToolTip(f"Play {s.name} on {mixer.outputs[oid].name}")
        self.play.toggled.connect(self._toggle)
        lay.addWidget(self.play)
        self.side = chip(SIDE_TEXT[s.route_ch.get(oid, "both")], "toggle", False, checkable=False)
        self.side.clicked.connect(self._cycle_side)
        lay.addWidget(self.side)
        row = QHBoxLayout()
        row.setSpacing(px(6))
        self.level = QSlider(Qt.Orientation.Horizontal)
        self.level.setRange(int(ROUTE_GAIN_MIN_DB * 2), int(ROUTE_GAIN_MAX_DB * 2))
        self.level.setValue(int(s.route_gain.get(oid, 0.0) * 2))
        self.level.valueChanged.connect(self._level)
        self.level.setToolTip("Level of this app on this output only (double-click to reset)")
        self.readout = QLabel(_db(s.route_gain.get(oid, 0.0)))
        self.readout.setObjectName("readout")
        self.readout.setMinimumWidth(px(52))
        row.addWidget(self.level, 1)
        row.addWidget(self.readout)
        lay.addLayout(row)
        self.level.mouseDoubleClickEvent = lambda _e: self.level.setValue(0)
        self._enable(oid in s.routes)

    def _enable(self, on: bool) -> None:
        for w in (self.side, self.level, self.readout):
            w.setEnabled(on)

    def _toggle(self, on: bool) -> None:
        self.mixer.set_route(self.sid, self.oid, on)
        self.play.setText("Playing here" if on else "Off")
        self._enable(on)
        self.changed()

    def _cycle_side(self) -> None:
        cur = self.mixer.sources[self.sid].route_ch.get(self.oid, "both")
        nxt = ROUTE_CHANNELS[(ROUTE_CHANNELS.index(cur) + 1) % len(ROUTE_CHANNELS)]
        self.mixer.set_route_channels(self.sid, self.oid, nxt)
        self.side.setText(SIDE_TEXT[nxt])
        self.side.setToolTip(SIDE_TIP[nxt])
        self.changed()

    def _level(self, v: int) -> None:
        self.mixer.set_route_gain(self.sid, self.oid, v / 2)
        self.readout.setText(_db(v / 2))
        self.changed()


class RoutingDialog(QDialog):
    def __init__(self, mixer: Mixer, changed=None, parent=None):
        super().__init__(parent)
        self.mixer, self.on_changed = mixer, changed or (lambda: None)
        self.cells: dict[tuple[str, str], RouteCell] = {}
        self.setWindowTitle("Routing")
        self.setModal(True)
        self.resize(px(980), px(620))
        root = QVBoxLayout(self)
        root.setContentsMargins(px(24), px(22), px(24), px(18))
        root.setSpacing(px(12))
        head = QLabel("Routing")
        head.setObjectName("big")
        root.addWidget(head)
        hint = QLabel("Choose which output each input plays on. Every cell has its own level, and the side button sends "
                      "an app to just the left or right speaker of that output. Changes apply instantly, with no break "
                      "in the sound.")
        hint.setObjectName("hint")
        hint.setWordWrap(True)
        root.addWidget(hint)

        bar = QHBoxLayout()
        bar.setSpacing(px(8))
        for text, fn in (("Send everything everywhere", self._all), ("Clear all", self._none)):
            b = QPushButton(text)
            b.setObjectName("ghost")
            b.clicked.connect(fn)
            bar.addWidget(b)
        bar.addStretch()
        root.addLayout(bar)

        host = QWidget()
        host.setObjectName("host")
        self.grid = QGridLayout(host)
        self.grid.setSpacing(px(10))
        self.grid.setContentsMargins(0, 0, px(6), px(6))
        scroll = QScrollArea()
        scroll.setWidget(host)
        scroll.setWidgetResizable(True)
        scroll.viewport().setAutoFillBackground(False)
        root.addWidget(scroll, 1)
        self._build()

        row = QHBoxLayout()
        row.addStretch()
        done = QPushButton("Done")
        done.setObjectName("primary")
        done.clicked.connect(self.accept)
        row.addWidget(done)
        root.addLayout(row)

    def _head(self, glyph: str, text: str, sub: str) -> QWidget:
        w = QWidget()
        lay = QHBoxLayout(w)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(px(8))
        lay.addWidget(Badge(glyph, 30))
        col = QVBoxLayout()
        col.setSpacing(0)
        col.addWidget(ElidedLabel(text, "title"))
        col.addWidget(ElidedLabel(sub, "sub"))
        lay.addLayout(col, 1)
        w.setMinimumWidth(px(150))
        return w

    def _build(self) -> None:
        outs, srcs = list(self.mixer.outputs.values()), list(self.mixer.sources.values())
        if not outs or not srcs:
            msg = QLabel("Add at least one input and one output to route sound between them.")
            msg.setObjectName("hint")
            self.grid.addWidget(msg, 0, 0)
            return
        for c, o in enumerate(outs, start=1):
            self.grid.addWidget(self._head(kind_glyph("out", o.name + o.device), o.name,
                                           "Surround system" if o.kind == "group" else "Output"), 0, c)
        sub = {"mic": "Microphone", "system": "System audio", "app": "App"}
        for r, s in enumerate(srcs, start=1):
            self.grid.addWidget(self._head(kind_glyph(s.kind), s.name, sub.get(s.kind, "")), r, 0,
                                Qt.AlignmentFlag.AlignVCenter)
            for c, o in enumerate(outs, start=1):
                cell = RouteCell(self.mixer, s.id, o.id, self.on_changed)
                self.cells[(s.id, o.id)] = cell
                self.grid.addWidget(cell, r, c)
        for c in range(1, len(outs) + 1):
            self.grid.setColumnStretch(c, 1)
        self.grid.setColumnMinimumWidth(0, px(170))
        self.grid.setRowStretch(len(srcs) + 1, 1)

    def _all(self) -> None:
        for (sid, oid), cell in self.cells.items():
            cell.play.setChecked(True)

    def _none(self) -> None:
        for cell in self.cells.values():
            cell.play.setChecked(False)
