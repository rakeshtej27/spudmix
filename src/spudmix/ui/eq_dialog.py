"""Full 10-band equaliser editor with a live response curve and presets."""
from __future__ import annotations

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QLinearGradient, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QComboBox, QDialog, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from ..dsp import BAND_LABELS, BANDS, PRESETS, response_for
from . import theme
from .glass import ToggleSwitch
from .scale import px, scale
from .widgets import BandSlider

_FREQS = np.logspace(np.log10(20), np.log10(20000), 240)


class EqCurve(QWidget):
    def __init__(self, gains_fn, parent=None):
        super().__init__(parent)
        self.gains_fn = gains_fn
        self.enabled = True
        self.setMinimumHeight(px(130))

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        f = scale.factor
        r = QRectF(self.rect()).adjusted(px(30), px(8), -px(8), -px(8))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(255, 255, 255, 12))
        p.drawRoundedRect(QRectF(self.rect()).adjusted(0, 0, 0, 0), 14 * f, 14 * f)
        font = QFont(self.font())
        font.setPixelSize(max(8, round(9 * f)))
        p.setFont(font)

        def xf(hz):
            return r.left() + (np.log10(hz) - np.log10(20)) / (np.log10(20000) - np.log10(20)) * r.width()

        def yd(db):
            return r.center().y() - db / 14.0 * (r.height() / 2)

        for db in (-12, -6, 0, 6, 12):
            p.setPen(QPen(QColor(255, 255, 255, 70 if db == 0 else 22), 1))
            p.drawLine(QPointF(r.left(), yd(db)), QPointF(r.right(), yd(db)))
            p.setPen(QColor(theme.MUTED))
            label = f"{db:+d}" if db else "0"
            p.drawText(QRectF(0, yd(db) - 7 * f, r.left() - 5 * f, 14 * f), Qt.AlignmentFlag.AlignRight, label)
        for hz in (100, 1000, 10000):
            p.setPen(QPen(QColor(255, 255, 255, 22), 1))
            p.drawLine(QPointF(xf(hz), r.top()), QPointF(xf(hz), r.bottom()))
        gains = self.gains_fn()
        resp = response_for(gains, _FREQS) if self.enabled else np.zeros_like(_FREQS)
        path = QPainterPath(QPointF(xf(_FREQS[0]), yd(float(resp[0]))))
        for hz, db in zip(_FREQS[1:], resp[1:], strict=True):
            path.lineTo(xf(hz), yd(float(np.clip(db, -14, 14))))
        fill = QPainterPath(path)
        fill.lineTo(r.right(), yd(0))
        fill.lineTo(r.left(), yd(0))
        grad = QLinearGradient(0, r.top(), 0, r.bottom())
        grad.setColorAt(0, QColor(*theme.ACCENT_RGB, 80))
        grad.setColorAt(0.5, QColor(*theme.ACCENT_RGB, 8))
        grad.setColorAt(1, QColor(*theme.ACCENT_RGB, 80))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(grad)
        p.drawPath(fill)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor(*theme.ACCENT_RGB, 70 if self.enabled else 30), 6 * f))
        p.drawPath(path)
        p.setPen(QPen(QColor(theme.ACCENT if self.enabled else theme.MUTED), 2 * f))
        p.drawPath(path)
        p.setPen(QColor(theme.MUTED))
        for hz, label in ((100, "100"), (1000, "1k"), (10000, "10k")):
            p.drawText(QRectF(xf(hz) - 20 * f, r.bottom() - 13 * f, 40 * f, 12 * f), Qt.AlignmentFlag.AlignCenter, label)


class EqDialog(QDialog):
    """`state` is a SourceState/OutputState: it must have `.eq` (list of 10 floats) and `.eq_on`."""

    def __init__(self, title: str, state, on_change=lambda: None, parent=None):
        super().__init__(parent)
        self.setWindowTitle(f"Equalizer · {title}")
        self.setWindowFlag(Qt.WindowType.Tool, True)
        self.state, self.on_change = state, on_change
        self.resize(px(700), px(460))
        root = QVBoxLayout(self)
        root.setContentsMargins(px(22), px(18), px(22), px(18))
        root.setSpacing(px(12))

        top = QHBoxLayout()
        top.setSpacing(px(10))
        heading = QLabel(f"Equalizer · {title}")
        heading.setObjectName("big")
        top.addWidget(heading)
        top.addStretch()
        top.addWidget(QLabel("Preset"))
        self.preset = QComboBox()
        self.preset.addItems([*PRESETS, "Custom"])
        self.preset.activated.connect(self._preset_chosen)
        top.addWidget(self.preset)
        reset = QPushButton("Reset")
        reset.setObjectName("ghost")
        reset.clicked.connect(lambda: self._apply(PRESETS["Flat"]))
        top.addWidget(reset)
        self.switch = ToggleSwitch(state.eq_on)
        self.switch.toggled.connect(self._toggled)
        top.addWidget(self.switch)
        root.addLayout(top)

        self.curve = EqCurve(lambda: state.eq)
        self.curve.enabled = state.eq_on
        root.addWidget(self.curve, 2)

        row = QHBoxLayout()
        row.setSpacing(px(2))
        self.sliders = []
        for i, label in enumerate(BAND_LABELS):
            s = BandSlider(label, state.eq[i])
            s.valueChanged.connect(lambda v, i=i: self._band(i, v))
            self.sliders.append(s)
            row.addWidget(s)
        holder = QWidget()
        holder.setLayout(row)
        root.addWidget(holder, 3)
        hint = QLabel("Drag a band, scroll over it, or double-click to reset it.")
        hint.setObjectName("hint")
        root.addWidget(hint)
        self._sync_preset()

    def _band(self, i: int, v: float) -> None:
        self.state.eq[i] = v
        self.curve.update()
        self._sync_preset()
        self.on_change()

    def _apply(self, gains) -> None:
        for i, g in enumerate(gains):
            self.state.eq[i] = float(g)
            self.sliders[i].setValue(float(g), emit=False)
        self.curve.update()
        self._sync_preset()
        self.on_change()

    def _preset_chosen(self, _index: int) -> None:
        name = self.preset.currentText()
        if name in PRESETS:
            self._apply(PRESETS[name])

    def _sync_preset(self) -> None:
        cur = tuple(round(g, 1) for g in self.state.eq)
        match = next((n for n, g in PRESETS.items() if tuple(float(x) for x in g) == cur), "Custom")
        self.preset.setCurrentText(match)

    def _toggled(self, on: bool) -> None:
        self.state.eq_on = on
        self.curve.enabled = on
        self.curve.update()
        self.on_change()


__all__ = ["EqDialog", "BANDS"]
