"""Input and output cards, plus the dashed 'add' card."""
from __future__ import annotations

from PySide6.QtCore import QPoint, Qt, Signal
from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QLabel, QSizePolicy, QVBoxLayout

from ..mixer import GAIN_MAX_DB, GAIN_MIN_DB
from . import theme
from .glass import Badge, GlassCard, IconButton
from .icons import kind_glyph
from .scale import px
from .widgets import ElidedLabel, Fader, Meter, PanSlider, chip


def _db(v: float) -> str:
    return f"{v:+.1f} dB" if v else "0.0 dB"


def _center(label: QLabel) -> QLabel:
    label.setAlignment(Qt.AlignmentFlag.AlignCenter)
    return label


class _Card(GlassCard):
    MIN_W, MAX_W = 164, 240

    def __init__(self):
        super().__init__(22)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.lay = QVBoxLayout(self)
        self.status_state = ""

    def rescale(self) -> None:
        self.setMinimumWidth(px(self.MIN_W))
        self.setMaximumWidth(px(self.MAX_W))
        self.lay.setContentsMargins(px(12), px(14), px(12), px(14))
        self.lay.setSpacing(px(8))

    def header(self, glyph: str, title: str, more_cb) -> tuple[Badge, ElidedLabel, ElidedLabel]:
        row = QHBoxLayout()
        row.setSpacing(px(8))
        badge = Badge(glyph)
        col = QVBoxLayout()
        col.setSpacing(0)
        name, status = ElidedLabel(title, "title"), ElidedLabel("", "sub")
        col.addWidget(name)
        col.addWidget(status)
        more = IconButton("dots", "More", 30)
        more.clicked.connect(lambda: more_cb(more.mapToGlobal(QPoint(0, more.height()))))
        row.addWidget(badge)
        row.addLayout(col, 1)
        row.addWidget(more)
        self.lay.addLayout(row)
        return badge, name, status

    def set_status(self, state: str, text: str, label: ElidedLabel) -> None:
        colour = {"ok": theme.ACCENT, "waiting": theme.AMBER, "error": theme.RED}.get(state, theme.MUTED)
        label.setStyleSheet(f"color: {colour};")
        label.setText(text)


class SourceCard(_Card):
    def __init__(self, win, sid: str):
        super().__init__()
        self.win, self.sid = win, sid
        s = win.mixer.sources[sid]
        self.badge, self.name, self.status = self.header(
            kind_glyph(s.kind), s.name, lambda pos: win.card_menu("source", sid, pos))

        row = QHBoxLayout()
        row.setSpacing(px(4))
        row.addStretch()
        self.meter = Meter()
        self.fader = Fader(GAIN_MIN_DB, GAIN_MAX_DB, s.gain_db, 0.0)
        row.addWidget(self.meter)
        row.addWidget(self.fader)
        row.addStretch()
        self.lay.addLayout(row, 1)
        self.readout = _center(QLabel(_db(s.gain_db)))
        self.readout.setObjectName("readout")
        self.lay.addWidget(self.readout)
        self.fader.valueChanged.connect(self._gain)

        self.pan = PanSlider(s.pan)
        self.pan.valueChanged.connect(lambda v: setattr(s, "pan", v))
        self.lay.addWidget(self.pan)

        flags = QHBoxLayout()
        flags.setSpacing(px(5))
        for attr, text, kind in (("mute", "Mute", "mute"), ("solo", "Solo", "solo")):
            b = chip(text, kind, getattr(s, attr))
            b.toggled.connect(lambda on, a=attr: setattr(s, a, on))
            flags.addWidget(b)
        eq = chip("EQ", "toggle", False, checkable=False)
        eq.setToolTip("Open the equalizer")
        eq.clicked.connect(lambda: win.open_eq("source", sid))
        flags.addWidget(eq)
        self.eq_chip = eq
        self.lay.addLayout(flags)

        self.lay.addWidget(self._section("SEND TO"))
        routes = QGridLayout()
        routes.setSpacing(px(5))
        outs = list(win.mixer.outputs.values())
        self.route_chips = {}
        for n, o in enumerate(outs):
            b = chip(o.name, "route", o.id in s.routes)
            b.setToolTip(f"Play this input on {o.name}  (more options under Routing)")
            b.toggled.connect(lambda on, oid=o.id: win.mixer.set_route(sid, oid, on))
            routes.addWidget(b, n // 2, n % 2)
            self.route_chips[o.id] = b
        if not outs:
            hint = QLabel("Add an output to hear this")
            hint.setObjectName("hint")
            hint.setWordWrap(True)
            routes.addWidget(hint, 0, 0, 1, 2)
        self.lay.addLayout(routes)
        self.rescale()
        self.refresh_eq()

    @staticmethod
    def _section(text: str) -> QLabel:
        lab = QLabel(text)
        lab.setObjectName("section")
        return lab

    def _gain(self, v: float) -> None:
        self.win.mixer.sources[self.sid].gain_db = v
        self.readout.setText(_db(v))

    def sync_routes(self) -> None:
        """Follow changes made in the Routing window."""
        routes = self.win.mixer.sources[self.sid].routes
        for oid, b in self.route_chips.items():
            b.blockSignals(True)
            b.setChecked(oid in routes)
            b.blockSignals(False)

    def refresh_eq(self) -> None:
        s = self.win.mixer.sources[self.sid]
        active = s.eq_on and any(abs(g) > 0.04 for g in s.eq)
        self.eq_chip.setText("EQ ●" if active else "EQ")

    def refresh_status(self) -> None:
        state, msg = self.win.engine.status(self.sid)
        s = self.win.mixer.sources[self.sid]
        if not self.win.engine.running:
            state, msg = "off", "Off"
        elif state == "ok":
            msg = {"mic": "Microphone", "system": "System audio", "app": "App audio"}[s.kind]
        self.set_status(state, msg or state.title(), self.status)
        self.status.setToolTip(msg)


class OutputCard(_Card):
    def __init__(self, win, oid: str):
        super().__init__()
        self.win, self.oid = win, oid
        o = win.mixer.outputs[oid]
        self.badge, self.name, self.status = self.header(kind_glyph("out", o.name + o.device), o.name,
                                                         lambda pos: win.card_menu("output", oid, pos))
        row = QHBoxLayout()
        row.setSpacing(px(4))
        row.addStretch()
        self.meter = Meter()
        self.fader = Fader(GAIN_MIN_DB, GAIN_MAX_DB, o.gain_db, 0.0)
        row.addWidget(self.meter)
        row.addWidget(self.fader)
        row.addStretch()
        self.lay.addLayout(row, 1)
        self.readout = _center(QLabel(_db(o.gain_db)))
        self.readout.setObjectName("readout")
        self.lay.addWidget(self.readout)
        self.fader.valueChanged.connect(self._gain)

        flags = QHBoxLayout()
        flags.setSpacing(px(5))
        mute = chip("Mute", "mute", o.mute)
        mute.toggled.connect(lambda on: setattr(o, "mute", on))
        eq = chip("EQ", "toggle", False, checkable=False)
        eq.clicked.connect(lambda: win.open_eq("output", oid))
        self.eq_chip = eq
        test = chip("Test", "toggle", False, checkable=False)
        test.setToolTip("Play a short tone to check this device")
        test.clicked.connect(lambda: win.engine.test_tone(oid))
        for b in (mute, eq, test):
            flags.addWidget(b)
        self.lay.addLayout(flags)
        self.rescale()
        self.refresh_eq()

    def _gain(self, v: float) -> None:
        self.win.mixer.outputs[self.oid].gain_db = v
        self.readout.setText(_db(v))

    def refresh_eq(self) -> None:
        o = self.win.mixer.outputs[self.oid]
        self.eq_chip.setText("EQ ●" if o.eq_on and any(abs(g) > 0.04 for g in o.eq) else "EQ")

    def refresh_status(self) -> None:
        state, msg = self.win.engine.status(self.oid)
        if not self.win.engine.running:
            state, msg = "off", "Off"
        elif state == "ok":
            msg = "Playing"
        self.set_status(state, msg or state.title(), self.status)
        self.status.setToolTip(msg)


class AddCard(GlassCard):
    clicked = Signal()

    def __init__(self, title: str, hint: str, compact: bool = False):
        super().__init__(22)
        self.dashed = True
        self.compact = compact
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Expanding)
        lay = QVBoxLayout(self)
        lay.addStretch()
        self.plus = IconButton("plus", title, 52)
        self.plus.clicked.connect(self.clicked)
        lay.addWidget(self.plus, 0, Qt.AlignmentFlag.AlignCenter)
        t = _center(QLabel(title))
        t.setObjectName("title")
        t.setWordWrap(True)
        h = _center(QLabel(hint))
        h.setObjectName("hint")
        h.setWordWrap(True)
        lay.addWidget(t)
        lay.addWidget(h)
        lay.addStretch()
        self.lay = lay
        self.rescale()

    def rescale(self) -> None:
        self.setMinimumWidth(px(150 if not self.compact else 112))
        self.setMaximumWidth(px(260))
        self.lay.setContentsMargins(px(14), px(14), px(14), px(14))
        self.lay.setSpacing(px(8))

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()
