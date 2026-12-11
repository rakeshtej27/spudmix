"""Custom-painted controls: Fader, Meter, PanSlider, BandSlider, chips, elided label. All scale-aware."""
from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QLinearGradient, QPainter, QPen
from PySide6.QtWidgets import QLabel, QPushButton, QSizePolicy, QWidget

from . import theme
from .glass import fit_font
from .scale import px, scale


class PillButton(QPushButton):
    """The one button shape: a full pill. Chips, dialog buttons and tabs are all this, differing only in height and
    colour, and the label always shrinks to fit rather than being cut off."""

    CHIP_H, TAB_H, BTN_H = 28, 34, 38

    def __init__(self, text: str = "", parent=None):
        super().__init__(text, parent)
        self.setFlat(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self._hover = False
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        self.rescale()

    # what sort of pill this is
    def _role(self) -> str:
        if self.property("chip"):
            return str(self.property("kind") or "toggle")
        return "primary" if self.objectName() == "primary" else "ghost"

    def _base_px(self) -> float:
        return (11.5 if self.property("chip") and self._role() != "tab" else 12.5) * scale.factor

    def _height(self) -> int:
        role = self._role()
        return px(self.TAB_H if role == "tab" else self.CHIP_H if self.property("chip") else self.BTN_H)

    def _pad(self) -> float:
        return scale.fpx(5 if self.property("chip") and self._role() != "tab" else 20)

    def rescale(self) -> None:
        self.setFixedHeight(self._height())
        self.updateGeometry()

    def sizeHint(self) -> QSize:
        self.ensurePolished()                                          # measure with the stylesheet's font, not the default
        weight = QFont.Weight.Bold if self._role() == "primary" else QFont.Weight.DemiBold
        font = fit_font(self.font(), self.text(), 10_000, self._base_px(), weight=weight)
        width = QFontMetrics(font).horizontalAdvance(self.text()) * 1.06 + 2 * self._pad()
        return QSize(int(width) + 2, self._height())

    def minimumSizeHint(self) -> QSize:
        if self.property("chip") and self._role() != "tab":
            return QSize(px(30), self._height())                       # chips may squeeze: their text shrinks to fit
        return self.sizeHint()                                         # real buttons always keep their whole label

    def enterEvent(self, _):
        self._hover = True
        self.update()

    def leaveEvent(self, _):
        self._hover = False
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        rad = r.height() / 2
        role, on = self._role(), self.isChecked()
        down, hover, live = self.isDown(), self._hover, self.isEnabled()
        text_col = QColor(theme.MUTED if role in ("mute", "solo", "toggle", "route", "tab") else theme.TEXT)
        W = QColor
        top, bottom, rim = W(255, 255, 255, 30), W(255, 255, 255, 12), W(255, 255, 255, 70)
        ar, ag, ab = theme.ACCENT_RGB
        if role == "primary":
            top, bottom, rim, text_col = W(255, 255, 255, 246), W(226, 232, 244, 238), W(255, 255, 255, 255), W("#0b1020")
        elif on and role == "mute":
            top, bottom, rim, text_col = W(255, 107, 107, 130), W(255, 107, 107, 56), W(theme.RED), W("#ffd6d6")
        elif on and role == "solo":
            top, bottom, rim, text_col = W(255, 207, 102, 130), W(255, 207, 102, 56), W(theme.AMBER), W("#fff0c8")
        elif on and role in ("route", "tab"):
            top, bottom, rim, text_col = W(ar, ag, ab, 150), W(ar, ag, ab, 70), W(255, 255, 255, 200), W("#ffffff")
        elif on:
            top, bottom, rim, text_col = W(255, 255, 255, 80), W(255, 255, 255, 36), W(255, 255, 255, 160), W(theme.TEXT)
        elif hover:
            top, bottom, rim, text_col = W(255, 255, 255, 56), W(255, 255, 255, 26), W(255, 255, 255, 130), W(theme.TEXT)
        if down and role != "primary":
            top, bottom = W(255, 255, 255, 70), W(255, 255, 255, 40)
        if hover and role == "primary":
            top, bottom = W(255, 255, 255, 255), W(240, 244, 252, 255)
        if not live:
            top.setAlpha(top.alpha() // 3)
            bottom.setAlpha(bottom.alpha() // 3)
            rim.setAlpha(rim.alpha() // 3)
            text_col = W(theme.MUTED)
            text_col.setAlpha(120)
        fill = QLinearGradient(r.topLeft(), r.bottomLeft())
        fill.setColorAt(0, top)
        fill.setColorAt(1, bottom)
        p.setBrush(fill)
        p.setPen(QPen(rim, 1))
        p.drawRoundedRect(r, rad, rad)
        avail = r.width() - 2 * self._pad()
        font = fit_font(self.font(), self.text(), avail, self._base_px(), 7,
                        QFont.Weight.Bold if role == "primary" else QFont.Weight.DemiBold)
        p.setFont(font)
        p.setPen(text_col)
        text = QFontMetrics(font).elidedText(self.text(), Qt.TextElideMode.ElideRight, int(avail))
        p.drawText(r, int(Qt.AlignmentFlag.AlignCenter), text)


def chip(text: str, kind: str, checked: bool = False, checkable: bool = True) -> PillButton:
    b = PillButton(text)
    b.setProperty("chip", True)
    b.setProperty("kind", kind)
    b.setCheckable(checkable)
    b.setChecked(checked)
    b.setToolTip(text)
    b.rescale()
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
        base = self.font()
        size = base.pixelSize() if base.pixelSize() > 0 else round(base.pointSizeF() * 96 / 72)
        font = fit_font(base, self._full, self.width(), size, size * 0.5, base.weight())   # shrink a little before cutting
        p.setFont(font)
        shown = QFontMetrics(font).elidedText(self._full, Qt.TextElideMode.ElideRight, self.width())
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
        br, bg_, bb = theme.ACCENT2_RGB
        font = QFont(self.font())
        font.setPixelSize(max(8, round(9 * f)))
        p.setFont(font)
        for t in self.TICKS:
            y = self._y(t)
            p.setPen(QPen(QColor(255, 255, 255, 200 if t == 0 else 56), 1))
            p.drawLine(QPointF(cx - 17 * f, y), QPointF(cx - 12 * f, y))
            if t in self.LABELLED:
                p.setPen(QColor(theme.TEXT if t == 0 else theme.MUTED))
                p.drawText(QRectF(0, y - 7 * f, cx - 20 * f, 14 * f),
                           Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, f"{t:+d}" if t > 0 else str(t))
        w = 4 * f
        slot = QRectF(cx - w / 2, top, w, bot - top)                 # thin recessed track
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(0, 0, 0, 80))
        p.drawRoundedRect(slot.adjusted(-1, -1, 1, 1), w / 2 + 1, w / 2 + 1)
        p.setBrush(QColor(255, 255, 255, 36))
        p.drawRoundedRect(slot, w / 2, w / 2)
        y = self._y(self._v)
        p.setBrush(QColor(255, 255, 255, 235))
        p.drawRoundedRect(QRectF(cx - w / 2, y, w, bot - y), w / 2, w / 2)
        r = 10.5 * f                                                 # glass bead
        c = QPointF(cx, y)
        p.setBrush(QColor(0, 0, 0, 60))
        p.drawEllipse(c + QPointF(0, 2 * f), r, r)
        bead = QLinearGradient(0, y - r, 0, y + r)
        bead.setColorAt(0, QColor(255, 255, 255, 255))
        bead.setColorAt(1, QColor(214, 222, 238, 250))
        p.setBrush(bead)
        p.setPen(QPen(QColor(255, 255, 255, 255), 1))
        p.drawEllipse(c, r, r)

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
    def _colour(db: float, level: float = 1.0) -> QColor:
        if db > -3:
            return QColor(theme.RED)
        if db > -9:
            return QColor(theme.AMBER)
        return QColor(255, 255, 255, int(120 + 110 * level))

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        f = scale.factor
        gap = max(2.0, 3 * f)
        bar = (self.width() - gap * 3) / 2
        top, bot = 2.0, self.height() - 2.0
        span = bot - top

        def y_of(db: float) -> float:
            return bot - span * max(0.0, min(1.0, (db - self.FLOOR) / (0 - self.FLOOR)))

        fill = QLinearGradient(0, bot, 0, top)                       # white, warming only near the top of the range
        fill.setColorAt(0, QColor(255, 255, 255, 140))
        fill.setColorAt(0.78, QColor(255, 255, 255, 240))
        fill.setColorAt(0.86, QColor(theme.AMBER))
        fill.setColorAt(1, QColor(theme.RED))
        p.setPen(Qt.PenStyle.NoPen)
        for ch in range(2):
            x = gap + ch * (bar + gap)
            p.setBrush(QColor(255, 255, 255, 24))
            p.drawRoundedRect(QRectF(x, top, bar, span), bar / 2, bar / 2)
            yy = y_of(self._lvl[ch])
            if yy < bot - 0.5:
                p.setBrush(fill)
                p.drawRoundedRect(QRectF(x, yy, bar, bot - yy), bar / 2, bar / 2)
            if self._peak[ch] > self.FLOOR:
                p.setBrush(QColor(255, 255, 255, 235))
                p.drawRoundedRect(QRectF(x, y_of(self._peak[ch]) - 1.2 * f, bar, 2.4 * f), 1, 1)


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
        track = QRectF(x0, cy - 3 * f, x1 - x0, 6 * f)
        p.setPen(QPen(QColor(255, 255, 255, 40), 1))
        p.setBrush(QColor(0, 0, 0, 90))
        p.drawRoundedRect(track, 3 * f, 3 * f)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(255, 255, 255, 220))
        p.drawRoundedRect(QRectF(min(cx, x), cy - 2.4 * f, abs(x - cx), 4.8 * f), 2.4 * f, 2.4 * f)
        p.setPen(QPen(QColor(255, 255, 255, 120), 1))
        p.drawLine(QPointF(cx, cy - 6 * f), QPointF(cx, cy + 6 * f))
        font = QFont(self.font())
        font.setPixelSize(max(8, round(9 * f)))
        p.setFont(font)
        p.setPen(QColor(theme.MUTED))
        p.drawText(QRectF(0, 0, m, self.height()), Qt.AlignmentFlag.AlignCenter, "L")
        p.drawText(QRectF(self.width() - m, 0, m, self.height()), Qt.AlignmentFlag.AlignCenter, "R")
        p.setPen(QPen(QColor(255, 255, 255, 230), 1))
        p.setBrush(QColor(255, 255, 255, 250))
        p.drawEllipse(QPointF(x, cy), 6.5 * f, 6.5 * f)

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
        w = 4 * f
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(255, 255, 255, 36))
        p.drawRoundedRect(QRectF(cx - w / 2, top, w, bot - top), w / 2, w / 2)
        mid, y = self._y(0), self._y(self._v)
        p.setPen(QPen(QColor(255, 255, 255, 110), 1))
        p.drawLine(QPointF(cx - 10 * f, mid), QPointF(cx + 10 * f, mid))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(255, 255, 255, 230))
        p.drawRoundedRect(QRectF(cx - w / 2, min(mid, y), w, abs(y - mid)), w / 2, w / 2)
        p.setBrush(QColor(0, 0, 0, 60))
        p.drawEllipse(QPointF(cx, y + 1.6 * f), 8 * f, 8 * f)
        p.setBrush(QColor(255, 255, 255, 252))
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
