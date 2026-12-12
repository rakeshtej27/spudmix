"""Build a surround system out of several audio outputs, and the performance readout."""
from __future__ import annotations

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from ..dsp import LAYOUT_LABELS, LAYOUT_POSITIONS, MAX_TRIM_DELAY_MS, POSITION_LABELS, UPMIX_MODES
from ..engine import Engine
from .picker import Providers
from .scale import px
from .widgets import PillButton

NONE, DEFAULT = "__none__", ""
CHANNELS = (("both", "Both"), ("L", "Left only"), ("R", "Right only"))
ALL_POSITIONS = ("FL", "FR", "FC", "LFE", "BL", "BR", "SL", "SR")


def _dev_text(d) -> str:
    return f"{d.label} ({d.detail})" if d.detail else d.label


class SurroundSystemDialog(QDialog):
    """Pick a speaker layout, then give every speaker its own output device, delay and level."""

    def __init__(self, providers: Providers, state=None, parent=None, on_save=None, on_test=None):
        super().__init__(parent)
        self.p, self.state, self.on_save, self.on_test = providers, state, on_save, on_test
        self.oid = state.id if state else None
        self.setWindowTitle("Surround system")
        self.setModal(True)
        self.setMinimumWidth(px(940))
        try:
            self.devices = list(providers.outputs())
        except Exception:
            self.devices = []
        root = QVBoxLayout(self)
        root.setContentsMargins(px(24), px(22), px(24), px(18))
        root.setSpacing(px(12))
        head = QLabel("Build a surround system" if state is None else "Edit surround system")
        head.setObjectName("big")
        root.addWidget(head)
        hint = QLabel("Give each speaker its own output: a pair of desk speakers for the front, a USB speaker for the "
                      "centre, a TV for the rear... Use the delay to line up devices that lag behind each other "
                      "(Bluetooth speakers are usually 100-250 ms late).")
        hint.setObjectName("hint")
        hint.setWordWrap(True)
        root.addWidget(hint)

        top = QHBoxLayout()
        self.name = QLineEdit(state.name if state else "Surround system")
        self.layout_box = QComboBox()
        for k, v in LAYOUT_LABELS.items():
            self.layout_box.addItem(v, k)
        start = state.layout if state and state.layout in LAYOUT_POSITIONS else "5.1"
        self.layout_box.setCurrentIndex(self.layout_box.findData(start))
        self.mode = QComboBox()
        for k, v in UPMIX_MODES.items():
            self.mode.addItem(v, k)
        self.mode.setCurrentIndex(max(0, self.mode.findData(state.upmix if state else "matrix")))
        top.setSpacing(px(10))
        for text, w, stretch in (("Name", self.name, 2), ("Layout", self.layout_box, 2), ("Fill speakers", self.mode, 3)):
            lab = QLabel(text)
            lab.setObjectName("sub")
            top.addWidget(lab)
            top.addWidget(w, stretch)
        root.addLayout(top)

        self.grid_host = QWidget()
        self.grid = QGridLayout(self.grid_host)
        self.grid.setContentsMargins(0, px(6), 0, px(6))
        self.grid.setHorizontalSpacing(px(10))
        self.grid.setVerticalSpacing(px(8))
        self.grid.setColumnStretch(1, 1)
        for col, title in enumerate(("Speaker", "Output device", "Channel", "Delay", "Level", "")):
            lab = QLabel(title)
            lab.setObjectName("sub")
            self.grid.addWidget(lab, 0, col)
        self.rows: dict[str, dict] = {}
        saved = state.speakers if state else {}
        for r, pos in enumerate(ALL_POSITIONS, start=1):
            self.rows[pos] = self._make_row(r, pos, saved.get(pos))
        if state is None:                                     # sensible starting point: fronts on the first device
            first = self.devices[0].name if self.devices else DEFAULT
            for pos, ch in (("FL", "L"), ("FR", "R")):
                self._set_device(self.rows[pos]["dev"], first)
                self.rows[pos]["ch"].setCurrentIndex(self.rows[pos]["ch"].findData(ch))
        root.addWidget(self.grid_host)

        self.msg = QLabel("")
        self.msg.setObjectName("hint")
        self.msg.setWordWrap(True)
        root.addWidget(self.msg)
        row = QHBoxLayout()
        row.addStretch()
        cancel = PillButton("Cancel")
        cancel.setObjectName("ghost")
        cancel.clicked.connect(self.reject)
        self.ok = PillButton("Save" if state else "Create")
        self.ok.setObjectName("primary")
        self.ok.clicked.connect(self._accept)
        row.addWidget(cancel)
        row.addWidget(self.ok)
        root.addLayout(row)
        self.layout_box.currentIndexChanged.connect(self._show_rows)
        self._show_rows()

    # ---- rows ---------------------------------------------------------------------------------------
    def _device_combo(self) -> QComboBox:
        box = QComboBox()
        box.addItem("Not used", NONE)
        box.addItem("System default output", DEFAULT)
        for d in self.devices:
            box.addItem(_dev_text(d), d.name)
        box.setMinimumWidth(px(290))
        return box

    def _set_device(self, box: QComboBox, device) -> None:
        key = NONE if device is None else device
        i = box.findData(key)
        if i < 0:                                              # saved device that isn't connected right now
            box.addItem(f"{key} (not connected)", key)
            i = box.count() - 1
        box.setCurrentIndex(i)

    def _make_row(self, r: int, pos: str, saved: dict | None) -> dict:
        saved = saved or {}
        label = QLabel(POSITION_LABELS[pos])
        label.setObjectName("title")
        dev = self._device_combo()
        self._set_device(dev, saved.get("device") if saved else None)
        ch = QComboBox()
        for k, v in CHANNELS:
            ch.addItem(v, k)
        ch.setCurrentIndex(max(0, ch.findData(saved.get("ch", "both"))))
        ch.setMinimumWidth(px(150))
        delay = QSpinBox()
        delay.setRange(0, int(MAX_TRIM_DELAY_MS))
        delay.setSuffix(" ms")
        delay.setMinimumWidth(px(96))
        delay.setValue(int(saved.get("delay_ms", 0)))
        gain = QDoubleSpinBox()
        gain.setRange(-12.0, 12.0)
        gain.setSingleStep(0.5)
        gain.setSuffix(" dB")
        gain.setMinimumWidth(px(104))
        gain.setValue(float(saved.get("gain_db", 0.0)))
        test = PillButton("Test")
        test.setObjectName("ghost")
        test.clicked.connect(lambda _=False, p=pos: self._test(p))
        widgets = (label, dev, ch, delay, gain, test)
        for c, w in enumerate(widgets):
            self.grid.addWidget(w, r, c, alignment=Qt.AlignmentFlag.AlignVCenter)
        return {"widgets": widgets, "dev": dev, "ch": ch, "delay": delay, "gain": gain}

    def _show_rows(self) -> None:
        active = LAYOUT_POSITIONS[self.layout_box.currentData()]
        for pos, row in self.rows.items():
            for w in row["widgets"]:
                w.setVisible(pos in active)
        self.mode.setEnabled(self.layout_box.currentData() != "stereo")
        QTimer.singleShot(0, self.adjustSize)

    # ---- result -------------------------------------------------------------------------------------
    def speakers(self) -> dict:
        out = {}
        for pos in LAYOUT_POSITIONS[self.layout_box.currentData()]:
            r = self.rows[pos]
            dev = r["dev"].currentData()
            out[pos] = {"device": None if dev == NONE else dev, "ch": r["ch"].currentData(),
                        "delay_ms": float(r["delay"].value()), "gain_db": float(r["gain"].value())}
        return out

    def _save(self) -> bool:
        sp = self.speakers()
        if not any(v["device"] is not None for v in sp.values()):
            self.msg.setText("Choose an output device for at least one speaker.")
            return False
        self.msg.setText("")
        if self.on_save:
            self.oid = self.on_save(self.oid, self.name.text().strip() or "Surround system",
                                    self.layout_box.currentData(), self.mode.currentData(), sp)
        return True

    def _accept(self) -> None:
        if self._save():
            self.accept()

    def _test(self, pos: str) -> None:
        if not self._save() or not self.on_test or self.oid is None:
            return
        self.msg.setText(f"Playing a tone from the {POSITION_LABELS[pos].lower()} speaker...")
        QTimer.singleShot(1500, lambda: self.on_test(self.oid, pos))   # give a freshly opened device a moment


class PerformanceDialog(QDialog):
    """Live numbers behind the delay and crackle: buffer fill, device latency, glitches, callback time."""

    def __init__(self, engine: Engine, parent=None):
        super().__init__(parent)
        self.engine = engine
        self._mix = (0.0, 0.0)
        self.setWindowTitle("Performance")
        self.setMinimumSize(px(760), px(520))
        root = QVBoxLayout(self)
        root.setContentsMargins(px(22), px(20), px(22), px(16))
        head = QLabel("Performance")
        head.setObjectName("big")
        root.addWidget(head)
        self.text = QPlainTextEdit()
        self.text.setReadOnly(True)
        root.addWidget(self.text, 1)
        row = QHBoxLayout()
        note = QLabel("Bluetooth headphones add 100-300 ms of their own delay that no app can remove.")
        note.setObjectName("hint")
        note.setWordWrap(True)
        row.addWidget(note, 1)
        copy = PillButton("Copy")
        copy.setObjectName("ghost")
        copy.clicked.connect(lambda: QGuiApplication.clipboard().setText(self.text.toPlainText()))
        close = PillButton("Close")
        close.setObjectName("primary")
        close.clicked.connect(self.accept)
        row.addWidget(copy)
        row.addWidget(close)
        root.addLayout(row)
        self.timer = QTimer(self, interval=700)
        self.timer.timeout.connect(self.refresh)
        self.timer.start()
        self.refresh()

    def render(self) -> str:
        e = self.engine
        glitches, extra = e.stats()
        block_ms = e.block / e.mixer.fs * 1000
        lines = [f"Engine {'running' if e.running else 'stopped'} · {e.format_text()} · block {block_ms:.1f} ms"
                 f" · buffer mode {e.latency}",
                 f"Glitches counted: {glitches}   Extra buffer added automatically: {extra:.0f} ms", ""]
        gap, cost = self._mix
        lines.append(f"Mix thread: longest wait for a turn {gap:.0f} ms · longest block {cost:.1f} ms"
                     + ("   <- something is starving the audio thread" if gap > 40 else ""))
        lines.append("")
        rows = e.stream_stats()
        if not rows:
            lines.append("No streams open." if e.running else "Switch the engine on to see live numbers.")
        for r in rows:
            tag = "OUT" if r["kind"] == "out" else "IN "
            lines.append(f"{tag} {r['name']}  [{r['state']}] {r['message']}")
            detail = (f"      buffer {r['fill_ms']:.0f}/{r['target_ms']:.0f} ms · device {r['device_ms']:.0f} ms · "
                      f"callback {r['callback_ms']:.2f} ms · glitches {r['underruns']}")
            if r["delay_ms"] is not None:
                detail += f" · about {r['delay_ms']:.0f} ms from mix to speaker"
            lines.append(detail)
        return "\n".join(lines)

    def refresh(self) -> None:
        g, c = self.engine.mix_stats()
        self._mix = (max(g, self._mix[0]), max(c, self._mix[1]))        # worst values since the window opened
        bar = self.text.verticalScrollBar().value()
        self.text.setPlainText(self.render())
        self.text.verticalScrollBar().setValue(bar)
