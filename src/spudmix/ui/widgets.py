"""Custom-painted controls: Fader, Meter, PanSlider, BandSlider, chips, elided label. All scale-aware."""
from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPen, QRadialGradient
from PySide6.QtWidgets import QLabel, QPushButton, QWidget

from . import theme
from .scale import px, scale


def chip(text: str, kind: str, checked: bool = False, checkable: bool = True) -> QPushButton:
    b = QPushButton(text)
    b.setCheckable(checkable)
    b.setChecked(checked)
    b.setProperty("chip", True)
    b.setProperty("kind", kind)
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    return b


class ElidedLabel(QLabel):
    """A label that shows an ellipsis instead of forcing its card wider."""

    def __init__(self, text: str = "", object_name: str = "", parent=None):
        super().__init__(text, parent)
        if object_name:
            self.setObjectName(object_name)
        self._full = text
        self.setMinimumWidth(0)

    def setText(self, text: str) -> None:
        self._full = text
        self.setToolTip(text)
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setPen(self.palette().color(self.foregroundRole()))
        p.setFont(self.font())
        shown = self.fontMetrics().elidedText(self._full, Qt.TextElideMode.ElideRight, self.width())
        p.drawText(self.rect(), int(self.alignment()) | Qt.AlignmentFlag.AlignVCenter, shown)

    def sizeHint(self):
        sh = super().sizeHint()
        sh.setWidth(px(40))
        return sh


class Fader(QWidget):
    valueChanged = Signal(float)
    TICKS = (12, 6, 0, -6, -12, -24, -36, -48, -60)
    LABELLED = (12, 0, -12, -24, -48)

    def __init__(self, lo=-60.0, hi=12.0, value=0.0, default=0.0, parent=None):
        super().__init__(parent)
        self.lo, self.hi, self.default, self._v = lo, hi, default, value
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip("Drag, scroll, or double-click to reset")
        self.rescale()

    def rescale(self) -> None:
        self.setFixedWidth(px(54))
        self.setMinimumHeight(px(110))

    def value(self) -> float:
        return self._v

    def setValue(self, v: float, emit: bool = True) -> None:
        v = max(self.lo, min(self.hi, round(v * 2) / 2))
        if v != self._v:
            self._v = v
            self.update()
            if emit:
                self.valueChanged.emit(v)

    def _span(self):
        m = scale.fpx(14)
        return m, self.height() - m

    def _y(self, v: float) -> float:
        top, bot = self._span()
        return bot - (v - self.lo) / (self.hi - self.lo) * (bot - top)

    def _from_y(self, y: float) -> float:
        top, bot = self._span()
        return self.lo + (bot - y) / (bot - top) * (self.hi - self.lo)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        f = scale.factor
        cx = self.width() * 0.64
        top, bot = self._span()
        ar, ag, ab = theme.ACCENT_RGB
        font = QFont(self.font())
        font.setPixelSize(max(8, round(9 * f)))
        p.setFont(font)
        for t in self.TICKS:
            y = self._y(t)
            p.setPen(QPen(QColor(255, 255, 255, 190 if t == 0 else 60), 1))
            p.drawLine(QPointF(cx - 15 * f, y), QPointF(cx - 10 * f, y))
            if t in self.LABELLED:
                p.setPen(QColor(theme.TEXT if t == 0 else theme.MUTED))
                p.drawText(QRectF(0, y - 7 * f, cx - 18 * f, 14 * f),
                           Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, f"{t:+d}" if t > 0 else str(t))
        pen = QPen(QColor(255, 255, 255, 26), 4 * f)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(pen)
        p.drawLine(QPointF(cx, top), QPointF(cx, bot))
        y = self._y(self._v)
        glow = QPen(QColor(ar, ag, ab, 55), 10 * f)
        glow.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(glow)
        p.drawLine(QPointF(cx, bot), QPointF(cx, y))
        line = QPen(QColor(theme.ACCENT), 4 * f)
        line.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(line)
        p.drawLine(QPointF(cx, bot), QPointF(cx, y))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(ar, ag, ab, 45))
        p.drawEllipse(QPointF(cx, y), 14 * f, 14 * f)
        grad = QRadialGradient(cx - 3 * f, y - 4 * f, 14 * f)
        grad.setColorAt(0, QColor("#ffffff"))
        grad.setColorAt(1, QColor("#aab3ae"))
        p.setBrush(grad)
        p.setPen(QPen(QColor(0, 0, 0, 90), 1))
        p.drawEllipse(QPointF(cx, y), 9.5 * f, 9.5 * f)

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self.setValue(self._from_y(e.position().y()))

    def mouseMoveEvent(self, e):
        if e.buttons() & Qt.MouseButton.LeftButton:
            self.setValue(self._from_y(e.position().y()))

    def mouseDoubleClickEvent(self, _):
        self.setValue(self.default)

    def wheelEvent(self, e):
        self.setValue(self._v + e.angleDelta().y() / 120.0)


class Meter(QWidget):
    FLOOR = -60.0

    def __init__(self, parent=None):
        super().__init__(parent)
        self._lvl = [-90.0, -90.0]
        self._peak = [-90.0, -90.0]
        self._hold = [0, 0]
        self.rescale()

    def rescale(self) -> None:
        self.setFixedWidth(px(18))
        self.setMinimumHeight(px(110))

    def push(self, left: float, right: float) -> None:
        for i, x in enumerate((left, right)):
            db = 20 * math.log10(x) if x > 1e-5 else -90.0
            self._lvl[i] = db if db > self._lvl[i] else max(db, self._lvl[i] - 3.0)
            if db >= self._peak[i]:
                self._peak[i], self._hold[i] = db, 30
            elif self._hold[i] > 0:
                self._hold[i] -= 1
            else:
                self._peak[i] = max(db, self._peak[i] - 1.0)
        self.update()

    @staticmethod
    def _colour(db: float) -> QColor:
        return QColor(theme.RED if db > -3 else theme.AMBER if db > -12 else theme.ACCENT)

    def paintEvent(self, _):
        p = QPainter(self)
        f = scale.factor
        seg, gap = max(2.0, 3 * f), max(1.0, 1 * f)
        n = max(8, int((self.height() - 4) // (seg + gap)))
        step = (0 - self.FLOOR) / (n - 1)
        bar = (self.width() - 3 * gap) / 2
        p.setPen(Qt.PenStyle.NoPen)
        for ch in range(2):
            x = gap + ch * (bar + gap)
            pk = min(n - 1, max(-1, round((self._peak[ch] - self.FLOOR) / step))) if self._peak[ch] > self.FLOOR else -1
            for k in range(n):
                db = self.FLOOR + k * step
                lit = db <= self._lvl[ch] or k == pk
                p.setBrush(self._colour(db) if lit else QColor(255, 255, 255, 16))
                y = self.height() - 2 - (k + 1) * (seg + gap) + gap
                p.drawRoundedRect(QRectF(x, y, bar, seg), 1, 1)


class PanSlider(QWidget):
    valueChanged = Signal(float)

    def __init__(self, value: float = 0.0, parent=None):
        super().__init__(parent)
        self._v = value
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip("Pan: drag, or double-click to centre")
        self.rescale()

    def rescale(self) -> None:
        self.setFixedHeight(px(22))

    def value(self) -> float:
        return self._v

    def setValue(self, v: float) -> None:
        v = max(-1.0, min(1.0, round(v * 20) / 20))
        if v != self._v:
            self._v = v
            self.update()
            self.valueChanged.emit(v)

    def _from_x(self, x: float) -> float:
        m = self.height() / 2
        return (x - m) / max(1.0, self.width() - 2 * m) * 2 - 1

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        f = scale.factor
        m, cy = self.height() / 2, self.height() / 2
        x0, x1 = m, self.width() - m
        cx, x = (x0 + x1) / 2, x0 + (self._v + 1) / 2 * (x1 - x0)
        pen = QPen(QColor(255, 255, 255, 30), 3 * f)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(pen)
        p.drawLine(QPointF(x0, cy), QPointF(x1, cy))
        pen.setColor(QColor(theme.ACCENT))
        p.setPen(pen)
        p.drawLine(QPointF(cx, cy), QPointF(x, cy))
        p.setPen(QPen(QColor(255, 255, 255, 120), 1))
        p.drawLine(QPointF(cx, cy - 5 * f), QPointF(cx, cy + 5 * f))
        font = QFont(self.font())
        font.setPixelSize(max(8, round(9 * f)))
        p.setFont(font)
        p.setPen(QColor(theme.MUTED))
        p.drawText(QRectF(0, 0, m, self.height()), Qt.AlignmentFlag.AlignCenter, "L")
        p.drawText(QRectF(self.width() - m, 0, m, self.height()), Qt.AlignmentFlag.AlignCenter, "R")
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#eef2ef"))
        p.drawEllipse(QPointF(x, cy), 6 * f, 6 * f)

    def mousePressEvent(self, e):
        self.setValue(self._from_x(e.position().x()))

    def mouseMoveEvent(self, e):
        if e.buttons() & Qt.MouseButton.LeftButton:
            self.setValue(self._from_x(e.position().x()))

    def mouseDoubleClickEvent(self, _):
        self.setValue(0.0)


class BandSlider(QWidget):
    """One vertical +/-12 dB slider of the equaliser."""

    valueChanged = Signal(float)

    def __init__(self, label: str, value: float = 0.0, parent=None):
        super().__init__(parent)
        self.label, self._v, self.rng = label, value, 12.0
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip("Drag, scroll, or double-click to reset")
        self.rescale()

    def rescale(self) -> None:
        self.setMinimumSize(px(40), px(150))

    def value(self) -> float:
        return self._v

    def setValue(self, v: float, emit: bool = True) -> None:
        v = max(-self.rng, min(self.rng, round(v * 2) / 2))
        if v != self._v:
            self._v = v
            self.update()
            if emit:
                self.valueChanged.emit(v)

    def _geo(self):
        f = scale.factor
        return 20 * f, self.height() - 22 * f

    def _y(self, v):
        top, bot = self._geo()
        return bot - (v + self.rng) / (2 * self.rng) * (bot - top)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        f = scale.factor
        top, bot = self._geo()
        cx = self.width() / 2
        ar, ag, ab = theme.ACCENT_RGB
        pen = QPen(QColor(255, 255, 255, 28), 4 * f)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(pen)
        p.drawLine(QPointF(cx, top), QPointF(cx, bot))
        mid, y = self._y(0), self._y(self._v)
        p.setPen(QPen(QColor(255, 255, 255, 90), 1))
        p.drawLine(QPointF(cx - 9 * f, mid), QPointF(cx + 9 * f, mid))
        glow = QPen(QColor(ar, ag, ab, 55), 10 * f)
        glow.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(glow)
        p.drawLine(QPointF(cx, mid), QPointF(cx, y))
        line = QPen(QColor(theme.ACCENT), 4 * f)
        line.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(line)
        p.drawLine(QPointF(cx, mid), QPointF(cx, y))
        p.setPen(Qt.PenStyle.NoPen)
        grad = QRadialGradient(cx - 2 * f, y - 3 * f, 11 * f)
        grad.setColorAt(0, QColor("#ffffff"))
        grad.setColorAt(1, QColor("#aab3ae"))
        p.setBrush(grad)
        p.drawEllipse(QPointF(cx, y), 8 * f, 8 * f)
        font = QFont(self.font())
        font.setPixelSize(max(8, round(10 * f)))
        p.setFont(font)
        p.setPen(QColor(theme.TEXT if self._v else theme.MUTED))
        text = f"{self._v:+.1f}" if self._v else "0"
        p.drawText(QRectF(0, 0, self.width(), top - 2 * f), Qt.AlignmentFlag.AlignCenter, text)
        p.setPen(QColor(theme.MUTED))
        p.drawText(QRectF(0, bot + 4 * f, self.width(), 16 * f), Qt.AlignmentFlag.AlignCenter, self.label)

    def _set_from_y(self, y: float) -> None:
        top, bot = self._geo()
        self.setValue((bot - y) / (bot - top) * 2 * self.rng - self.rng)

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self._set_from_y(e.position().y())

    def mouseMoveEvent(self, e):
        if e.buttons() & Qt.MouseButton.LeftButton:
            self._set_from_y(e.position().y())

    def mouseDoubleClickEvent(self, _):
        self.setValue(0.0)

    def wheelEvent(self, e):
        self.setValue(self._v + 0.5 * e.angleDelta().y() / 120.0)
