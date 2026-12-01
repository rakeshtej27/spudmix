"""Custom-painted controls: Fader, Knob, Meter, chip buttons."""
from __future__ import annotations

import math
from collections.abc import Callable

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPen, QRadialGradient
from PySide6.QtWidgets import QPushButton, QWidget

from . import theme


def chip(text: str, kind: str, checked: bool = False) -> QPushButton:
    b = QPushButton(text)
    b.setCheckable(True)
    b.setChecked(checked)
    b.setProperty("chip", True)
    b.setProperty("kind", kind)
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    return b


class Fader(QWidget):
    valueChanged = Signal(float)
    TICKS = (12, 6, 0, -6, -12, -24, -36, -48, -60)
    LABELLED = (12, 0, -12, -24, -48)

    def __init__(self, lo=-60.0, hi=12.0, value=0.0, default=0.0, parent=None):
        super().__init__(parent)
        self.lo, self.hi, self.default, self._v = lo, hi, default, value
        self.setMinimumHeight(120)
        self.setFixedWidth(52)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip("Drag, scroll, or double-click to reset")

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
        return 14.0, self.height() - 14.0

    def _y(self, v: float) -> float:
        top, bot = self._span()
        return bot - (v - self.lo) / (self.hi - self.lo) * (bot - top)

    def _from_y(self, y: float) -> float:
        top, bot = self._span()
        return self.lo + (bot - y) / (bot - top) * (self.hi - self.lo)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        cx = self.width() * 0.64
        top, bot = self._span()
        ar, ag, ab = theme.ACCENT_RGB
        f = QFont(self.font())
        f.setPixelSize(9)
        p.setFont(f)
        for t in self.TICKS:
            y = self._y(t)
            p.setPen(QPen(QColor(255, 255, 255, 190 if t == 0 else 60), 1))
            p.drawLine(QPointF(cx - 15, y), QPointF(cx - 10, y))
            if t in self.LABELLED:
                p.setPen(QColor(theme.TEXT if t == 0 else theme.MUTED))
                p.drawText(QRectF(0, y - 6, cx - 18, 12), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                           f"{t:+d}" if t > 0 else str(t))
        pen = QPen(QColor(255, 255, 255, 26), 4)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(pen)
        p.drawLine(QPointF(cx, top), QPointF(cx, bot))
        y = self._y(self._v)
        glow = QPen(QColor(ar, ag, ab, 55), 10)
        glow.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(glow)
        p.drawLine(QPointF(cx, bot), QPointF(cx, y))
        line = QPen(QColor(theme.ACCENT), 4)
        line.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(line)
        p.drawLine(QPointF(cx, bot), QPointF(cx, y))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(ar, ag, ab, 45))
        p.drawEllipse(QPointF(cx, y), 14, 14)
        grad = QRadialGradient(cx - 3, y - 4, 14)
        grad.setColorAt(0, QColor("#ffffff"))
        grad.setColorAt(1, QColor("#aab3ae"))
        p.setBrush(grad)
        p.setPen(QPen(QColor(0, 0, 0, 90), 1))
        p.drawEllipse(QPointF(cx, y), 9.5, 9.5)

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
        self.setFixedWidth(20)
        self.setMinimumHeight(120)
        self._lvl = [-90.0, -90.0]
        self._peak = [-90.0, -90.0]
        self._hold = [0, 0]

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
        n = max(8, (self.height() - 4) // 4)
        step = (0 - self.FLOOR) / (n - 1)
        p.setPen(Qt.PenStyle.NoPen)
        for ch in range(2):
            x = 2 + ch * 9
            pk_idx = min(n - 1, max(-1, round((self._peak[ch] - self.FLOOR) / step))) if self._peak[ch] > self.FLOOR else -1
            for k in range(n):
                db = self.FLOOR + k * step
                lit = db <= self._lvl[ch] or k == pk_idx
                c = self._colour(db) if lit else QColor(255, 255, 255, 16)
                p.setBrush(c)
                y = self.height() - 2 - (k + 1) * 4 + 1
                p.drawRoundedRect(QRectF(x, y, 7, 3), 1, 1)


class Knob(QWidget):
    valueChanged = Signal(float)

    def __init__(self, label: str, lo: float, hi: float, value: float, default: float,
                 fmt: Callable[[float], str] | None = None, step: float = 0.5,
                 bipolar: bool = False, parent=None):
        super().__init__(parent)
        self.label, self.lo, self.hi, self.default = label, lo, hi, default
        self.step, self.bipolar = step, bipolar
        self.fmt = fmt or (lambda v: f"{v:.1f}")
        self._v = value
        self._drag = None
        self._hover = False
        self.setFixedSize(50, 60)
        self.setCursor(Qt.CursorShape.SizeVerCursor)
        self.setToolTip("Drag up/down, scroll, or double-click to reset")

    def value(self) -> float:
        return self._v

    def setValue(self, v: float, emit: bool = True) -> None:
        v = max(self.lo, min(self.hi, round(v / self.step) * self.step))
        if v != self._v:
            self._v = v
            self.update()
            if emit:
                self.valueChanged.emit(v)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r, cx, cy = 16.0, self.width() / 2, 22.0
        ar, ag, ab = theme.ACCENT_RGB
        rect = QRectF(cx - r, cy - r, 2 * r, 2 * r)
        f = (self._v - self.lo) / (self.hi - self.lo)
        f0 = (self.default - self.lo) / (self.hi - self.lo) if self.bipolar else 0.0
        pen = QPen(QColor(255, 255, 255, 34), 3)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(pen)
        p.drawArc(rect, 225 * 16, -270 * 16)
        if abs(f - f0) > 1e-4:
            start, span = int((225 - 270 * f0) * 16), int(-270 * (f - f0) * 16)
            pen.setColor(QColor(ar, ag, ab, 60))
            pen.setWidth(8)
            p.setPen(pen)
            p.drawArc(rect, start, span)
            pen.setColor(QColor(theme.ACCENT))
            pen.setWidth(3)
            p.setPen(pen)
            p.drawArc(rect, start, span)
        body = QRadialGradient(cx - 4, cy - 5, r)
        body.setColorAt(0, QColor(78, 86, 83))
        body.setColorAt(1, QColor(20, 23, 22))
        p.setBrush(body)
        p.setPen(QPen(QColor(255, 255, 255, 34), 1))
        p.drawEllipse(QPointF(cx, cy), r - 6, r - 6)
        ang = math.radians(225 - 270 * f)
        p.setPen(QPen(QColor(theme.TEXT), 2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawLine(QPointF(cx + math.cos(ang) * 2, cy - math.sin(ang) * 2),
                   QPointF(cx + math.cos(ang) * (r - 7), cy - math.sin(ang) * (r - 7)))
        font = QFont(self.font())
        font.setPixelSize(10)
        p.setFont(font)
        active = self._hover or self._drag is not None
        p.setPen(QColor(theme.ACCENT if active else theme.MUTED))
        p.drawText(QRectF(0, 41, self.width(), 14), Qt.AlignmentFlag.AlignCenter,
                   self.fmt(self._v) if active else self.label)

    def enterEvent(self, _):
        self._hover = True
        self.update()

    def leaveEvent(self, _):
        self._hover = False
        self.update()

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self._drag = (e.position().y(), self._v)

    def mouseMoveEvent(self, e):
        if self._drag:
            y0, v0 = self._drag
            self.setValue(v0 + (y0 - e.position().y()) * (self.hi - self.lo) / 140.0)

    def mouseReleaseEvent(self, _):
        self._drag = None
        self.update()

    def mouseDoubleClickEvent(self, _):
        self.setValue(self.default)

    def wheelEvent(self, e):
        self.setValue(self._v + self.step * (e.angleDelta().y() / 120.0))
