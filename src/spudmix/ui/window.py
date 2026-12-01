"""Main window: input strips, bus strips, engine controls."""
from __future__ import annotations

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from .. import config
from ..audio_io import Engine, list_devices
from ..mixer import ALL_BUSES, GAIN_MAX_DB, GAIN_MIN_DB, HW_BUSES, Mixer
from . import theme
from .devices import DeviceDialog
from .glass import Backdrop, GlassCard, IconButton, ToggleSwitch
from .icon import app_icon
from .widgets import Fader, Knob, Meter, chip


def _db(v: float) -> str:
    return f"{v:+.1f} dB" if v else "0.0 dB"


def _pan(v: float) -> str:
    return "C" if abs(v) < 0.025 else f"L{round(-v * 100)}" if v < 0 else f"R{round(v * 100)}"


def _gate(v: float) -> str:
    return "Off" if v <= -100 else f"{v:.0f} dB"


def _comp(v: float) -> str:
    return "Off" if v >= 0 else f"{v:.0f} dB"


def _label(text: str, name: str) -> QLabel:
    lab = QLabel(text)
    lab.setObjectName(name)
    return lab


class InputStrip(GlassCard):
    def __init__(self, mixer: Mixer, index: int):
        super().__init__()
        self.setFixedWidth(124)
        self.mixer, self.s = mixer, mixer.strips[index]
        s = self.s
        lay = QVBoxLayout(self)
        lay.setContentsMargins(10, 14, 10, 14)
        lay.setSpacing(8)
        title = _label(s.name, "title")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        sub = _label("Hardware" if s.name.startswith("HW") else "Virtual", "sub")
        sub.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(title)
        lay.addWidget(sub)
        lay.setSpacing(6)

        row = QHBoxLayout()
        row.setSpacing(4)
        row.addStretch()
        self.meter = Meter()
        self.fader = Fader(GAIN_MIN_DB, GAIN_MAX_DB, s.gain_db, 0.0)
        row.addWidget(self.meter)
        row.addWidget(self.fader)
        row.addStretch()
        lay.addLayout(row, 1)
        self.readout = _label(_db(s.gain_db), "readout")
        self.readout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(self.readout)
        self.fader.valueChanged.connect(self._gain)

        grid = QGridLayout()
        grid.setSpacing(0)
        specs = [("Bass", -12, 12, "bass", _db, True), ("Mid", -12, 12, "mid", _db, True),
                 ("Treble", -12, 12, "treble", _db, True), ("Pan", -1, 1, "pan", _pan, True),
                 ("Gate", -100, -20, "gate_db", _gate, False), ("Comp", -30, 0, "comp_db", _comp, True)]
        for n, (name, lo, hi, attr, fmt, bip) in enumerate(specs):
            default = -100.0 if attr == "gate_db" else 0.0
            step = 0.05 if attr == "pan" else 1.0 if attr in ("gate_db", "comp_db") else 0.5
            k = Knob(name, lo, hi, getattr(s, attr), default, fmt, step, bip)
            k.valueChanged.connect(lambda v, a=attr: setattr(s, a, v))
            grid.addWidget(k, n // 2, n % 2, Qt.AlignmentFlag.AlignCenter)
        lay.addLayout(grid)

        flags = QHBoxLayout()
        flags.setSpacing(4)
        for attr, text, kind in (("mute", "M", "mute"), ("solo", "S", "solo"), ("mono", "Mono", "mono")):
            b = chip(text, kind, getattr(s, attr))
            b.toggled.connect(lambda on, a=attr: setattr(s, a, on))
            flags.addWidget(b)
        lay.addLayout(flags)

        routes = QGridLayout()
        routes.setSpacing(4)
        for n, bus in enumerate(ALL_BUSES):
            b = chip(bus, "route", s.routes[bus])
            b.toggled.connect(lambda on, bus=bus, i=index: mixer.set_route(i, bus, on))
            routes.addWidget(b, n // 4, n % 4)
        lay.addLayout(routes)

    def _gain(self, v: float):
        self.s.gain_db = v
        self.readout.setText(_db(v))


class BusStrip(GlassCard):
    def __init__(self, mixer: Mixer, index: int):
        super().__init__()
        self.setFixedWidth(96)
        b = mixer.buses[index]
        lay = QVBoxLayout(self)
        lay.setContentsMargins(8, 14, 8, 14)
        lay.setSpacing(8)
        title = _label(b.name, "title")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(title)
        row = QHBoxLayout()
        row.setSpacing(2)
        self.meter = Meter()
        self.fader = Fader(GAIN_MIN_DB, GAIN_MAX_DB, b.gain_db, 0.0)
        self.meter.setFixedWidth(20)
        row.addWidget(self.meter)
        row.addWidget(self.fader)
        lay.addLayout(row, 1)
        self.readout = _label(_db(b.gain_db), "readout")
        self.readout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(self.readout)

        def gain(v):
            b.gain_db = v
            self.readout.setText(_db(v))

        self.fader.valueChanged.connect(gain)
        for attr, text, kind in (("mute", "M", "mute"), ("mono", "Mono", "mono")):
            c = chip(text, kind, getattr(b, attr))
            c.toggled.connect(lambda on, a=attr: setattr(b, a, on))
            lay.addWidget(c)


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("SpudMix")
        self.setWindowIcon(app_icon())
        self.mixer = Mixer()
        self.engine = Engine(self.mixer)
        saved = config.load()
        if saved.get("mixer"):
            self.mixer.load_dict(saved["mixer"])
        self.sel_in = saved.get("in", {})
        self.sel_out = saved.get("out", {})
        self.block = saved.get("block", 512)
        self._build()
        self.timer = QTimer(self, interval=33)
        self.timer.timeout.connect(self.tick)
        self.timer.start()
        screen = self.screen().availableGeometry() if self.screen() else None
        self.resize(min(1720, screen.width() - 40) if screen else 1720, min(860, screen.height() - 60) if screen else 860)

    # ---- layout -----------------------------------------------------------
    def _build(self):
        root = Backdrop()
        self.setCentralWidget(root)
        outer = QVBoxLayout(root)
        outer.setContentsMargins(26, 22, 26, 22)
        outer.setSpacing(16)

        head = QHBoxLayout()
        head.setSpacing(12)
        ident = GlassCard(26)
        il = QHBoxLayout(ident)
        il.setContentsMargins(10, 8, 22, 8)
        il.setSpacing(12)
        logo = QLabel()
        logo.setPixmap(app_icon().pixmap(34, 34))
        il.addWidget(logo)
        col = QVBoxLayout()
        col.setSpacing(0)
        col.addWidget(_label("Virtual mixer", "sub"))
        col.addWidget(_label("SpudMix", "app"))
        il.addLayout(col)
        head.addWidget(ident)
        head.addStretch()

        engine = GlassCard(26)
        el = QHBoxLayout(engine)
        el.setContentsMargins(22, 8, 12, 8)
        el.setSpacing(16)
        ecol = QVBoxLayout()
        ecol.setSpacing(0)
        ecol.addWidget(_label("Engine", "title"))
        self.status = _label("Stopped", "status")
        self.status.setProperty("running", False)
        ecol.addWidget(self.status)
        el.addLayout(ecol)
        self.engine_switch = ToggleSwitch()
        self.engine_switch.toggled.connect(self.toggle_engine)
        el.addWidget(self.engine_switch)
        head.addWidget(engine)
        devices = IconButton("sliders", "Audio devices")
        devices.clicked.connect(self.open_devices)
        head.addWidget(devices)
        outer.addLayout(head)

        content = QWidget()
        content.setObjectName("host")
        body = QHBoxLayout(content)
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(22)
        left = QVBoxLayout()
        left.setSpacing(8)
        left.addWidget(_label("INPUT STRIPS", "section"))
        strips = QHBoxLayout()
        strips.setSpacing(10)
        self.inputs = [InputStrip(self.mixer, i) for i in range(len(self.mixer.strips))]
        for w in self.inputs:
            strips.addWidget(w)
        left.addLayout(strips, 1)
        body.addLayout(left)

        right = QVBoxLayout()
        right.setSpacing(8)
        self.buses = [BusStrip(self.mixer, j) for j in range(len(self.mixer.buses))]
        groups = (("HARDWARE OUTPUTS", self.buses[:len(HW_BUSES)]), ("VIRTUAL OUTPUTS", self.buses[len(HW_BUSES):]))
        for title, group in groups:
            right.addWidget(_label(title, "section"))
            row = QHBoxLayout()
            row.setSpacing(10)
            for w in group:
                row.addWidget(w)
            row.addStretch()
            right.addLayout(row, 1)
        body.addLayout(right)

        scroll = QScrollArea()
        scroll.setWidget(content)
        scroll.setWidgetResizable(True)
        scroll.viewport().setAutoFillBackground(False)
        outer.addWidget(scroll, 1)

    # ---- engine -----------------------------------------------------------
    def open_devices(self):
        try:
            devs = list_devices()
        except Exception as e:  # PortAudio missing / no backend
            QMessageBox.critical(self, "Audio", f"Could not list audio devices:\n{e}")
            return
        dlg = DeviceDialog(devs, self.sel_in, self.sel_out, self.block, self)
        if dlg.exec():
            self.sel_in, self.sel_out, self.block = dlg.result_selection()
            if self.engine.running:
                self.engine_switch.setChecked(False)

    def toggle_engine(self, on: bool):
        if not on:
            self.engine.stop()
            self._set_status(False)
            return
        try:
            devs = list_devices()
        except Exception as e:
            QMessageBox.critical(self, "Audio", f"Could not list audio devices:\n{e}")
            self.engine_switch.setChecked(False)
            return
        ins = {lbl: i for i, lbl in devs["inputs"]}
        outs = {lbl: i for i, lbl in devs["outputs"]}
        names = [s.name for s in self.mixer.strips]
        in_map = {names.index(n): ins[v] for n, v in self.sel_in.items() if n in names and v in ins}
        out_map = {n: outs[v] for n, v in self.sel_out.items() if v in outs}
        if not out_map:
            QMessageBox.information(self, "SpudMix", "Choose at least one output device first.")
            self.engine_switch.setChecked(False)
            self.open_devices()
            return
        self.engine.configure(in_map, out_map)
        self.engine.block = self.block
        try:
            self.engine.start()
        except Exception as e:
            QMessageBox.critical(self, "Audio error", str(e))
            self.engine_switch.setChecked(False)
            return
        self._set_status(True)

    def _set_status(self, running: bool):
        self.engine_switch.blockSignals(True)
        self.engine_switch.setChecked(running)
        self.engine_switch.blockSignals(False)
        self.status.setText(f"Running · {self.mixer.fs // 1000} kHz · {self.block} frames" if running else "Stopped")
        self.status.setProperty("running", running)
        self.status.style().unpolish(self.status)
        self.status.style().polish(self.status)

    def tick(self):
        for w, p in zip(self.inputs, self.mixer.strip_peak, strict=True):
            w.meter.push(float(p[0]), float(p[1]))
        for w, p in zip(self.buses, self.mixer.bus_peak, strict=True):
            w.meter.push(float(p[0]), float(p[1]))

    def closeEvent(self, e):
        self.engine.stop()
        config.save({"mixer": self.mixer.to_dict(), "in": self.sel_in, "out": self.sel_out, "block": self.block})
        super().closeEvent(e)


def main() -> None:
    import sys

    from PySide6.QtWidgets import QApplication

    app = QApplication(sys.argv)
    app.setStyleSheet(theme.QSS)
    app.setApplicationName("SpudMix")
    win = MainWindow()
    win.show()
    sys.exit(app.exec())
