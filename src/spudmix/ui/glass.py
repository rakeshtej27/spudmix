"""Liquid-glass building blocks: animated backdrop, refracting glass cards, toggle switch, round icon button."""
from __future__ import annotations

import weakref

from PySide6.QtCore import QPoint, QPointF, QRectF, QSize, Qt, QTimer, QVariantAnimation, Signal
from PySide6.QtGui import (
    QColor,
    QCursor,
    QFont,
    QFontMetrics,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QRadialGradient,
)
from PySide6.QtWidgets import QFrame, QPushButton, QWidget

from . import theme
from .icons import draw_glyph
from .scale import px, scale
from .scenes import render_look

_backdrop: weakref.ref | None = None


def _bd() -> Backdrop | None:
    return _backdrop() if _backdrop is not None else None


class Backdrop(QWidget):
    """The scene behind everything. The glass panes look through to it (clear, not frosted) and bend it at their edges,
    and it tracks the cursor so the glass can catch the light."""

    def __init__(self, look: str = theme.DEFAULT_PALETTE, parent=None):
        global _backdrop
        super().__init__(parent)
        _backdrop = weakref.ref(self)
        self.look = look if look in theme.PALETTES else theme.DEFAULT_PALETTE
        self.small: QPixmap | None = None
        self._full: QPixmap | None = None
        self.cursor: QPoint | None = None
        self._timer = QTimer(self, singleShot=True, interval=120)
        self._timer.timeout.connect(self._render)
        self._cursor_timer = QTimer(self, interval=33)
        self._cursor_timer.timeout.connect(self._follow_cursor)
        self._cursor_timer.start()

    def set_look(self, name: str) -> None:
        self.look = name if name in theme.PALETTES else theme.DEFAULT_PALETTE
        self._render()

    def resizeEvent(self, e):
        self._timer.start()
        super().resizeEvent(e)

    def _render(self) -> None:
        w, h = self.width(), self.height()
        if w <= 8 or h <= 8:
            return
        self._full = render_look(theme.PALETTES[self.look], w, h, self.devicePixelRatioF())
        self.small = self._full                  # clear glass: the panes look straight through at the real scene
        self.update()
        for card in list(_cards):
            card.update()

    def _follow_cursor(self) -> None:
        """Repaint just the panes near the pointer, so the light on the glass follows it cheaply."""
        win = self.window()
        if not (self.isVisible() and win.isActiveWindow() and not win.isMinimized()):
            return
        cur = self.mapFromGlobal(QCursor.pos())
        if self.cursor is not None and (cur - self.cursor).manhattanLength() <= 2:
            return
        old, self.cursor = self.cursor, cur
        for w in list(_cards):
            if w.isVisible() and w.window() is win:
                box = QRectF(w.mapTo(self, QPoint(0, 0)), w.size()).adjusted(-260, -260, 260, 260)
                if box.contains(QPointF(cur)) or (old is not None and box.contains(QPointF(old))):
                    w.update()

    def paintEvent(self, _):
        if self._full is None:
            self._render()
        if self._full is not None:
            QPainter(self).drawPixmap(self.rect(), self._full)


_cards: weakref.WeakSet = weakref.WeakSet()
_overlay_cache: dict = {}


def _overlay(w: int, h: int, rad: float, dashed: bool, lift: float, dpr: float) -> QPixmap:
    """Everything about the glass that does not depend on the scene behind it, painted once and reused:
    smoky tint, body sheen, top light, colour bloom, rim and inner edge."""
    key = (w, h, round(rad, 1), dashed, round(lift, 1), dpr, theme.NAME)
    pm = _overlay_cache.get(key)
    if pm is not None:
        return pm
    if len(_overlay_cache) > 96:
        _overlay_cache.clear()
    pm = QPixmap(max(1, int(w * dpr)), max(1, int(h * dpr)))
    pm.setDevicePixelRatio(dpr)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    r = QRectF(1.0, 1.0, w - 2.0, h - 2.0)
    path = QPainterPath()
    path.addRoundedRect(r, rad, rad)
    p.setClipPath(path)
    p.fillRect(r, QColor(8, 12, 22, 34))                            # keeps text readable over bright colour
    body = QLinearGradient(r.topLeft(), r.bottomRight())
    body.setColorAt(0, QColor(255, 255, 255, 16 + int(24 * lift)))
    body.setColorAt(1, QColor(255, 255, 255, 2 + int(10 * lift)))
    p.fillRect(r, body)
    top = QLinearGradient(r.topLeft(), QPointF(r.left(), r.top() + r.height() * 0.42))
    top.setColorAt(0, QColor(255, 255, 255, 30))
    top.setColorAt(1, QColor(255, 255, 255, 0))
    p.fillRect(QRectF(r.left(), r.top(), r.width(), r.height() * 0.42), top)
    p.setClipping(False)
    edge = QLinearGradient(r.topLeft(), r.bottomRight())
    if dashed:
        pen = QPen(QColor(255, 255, 255, 96), 1.2)
        pen.setStyle(Qt.PenStyle.DashLine)
    else:
        edge.setColorAt(0, QColor(255, 255, 255, 190))
        edge.setColorAt(0.35, QColor(255, 255, 255, 46))
        edge.setColorAt(0.65, QColor(255, 255, 255, 30))
        edge.setColorAt(1, QColor(255, 255, 255, 110))
        pen = QPen(edge, 1.2)
    p.setPen(pen)
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawRoundedRect(r, rad, rad)
    if not dashed:
        p.setPen(QPen(QColor(255, 255, 255, 22), 1))                 # inner edge gives the pane thickness
        p.drawRoundedRect(r.adjusted(2, 2, -2, -2), max(0.0, rad - 2), max(0.0, rad - 2))
    p.end()
    _overlay_cache[key] = pm
    return pm


def paint_glass(p: QPainter, w: QWidget, r: QRectF, rad: float, dashed: bool = False, lift: float = 0.0) -> None:
    """Paint one pane of liquid glass: the backdrop frosted, bent at the rim, tinted, lit from the top and by the cursor."""
    _cards.add(w)
    path = QPainterPath()
    path.addRoundedRect(r, rad, rad)
    bd = _bd()
    sampled = bd is not None and bd.small is not None and bd.isAncestorOf(w)
    p.save()
    p.setClipPath(path)
    if sampled:
        tl = w.mapTo(bd, QPoint(0, 0))
        k = bd.small.width() / max(1, bd.width())
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        cx, cy = (tl.x() + w.width() / 2) * k, (tl.y() + w.height() / 2) * k
        sw, sh = w.width() * k * 0.965, w.height() * k * 0.965        # thick glass magnifies a touch
        p.drawPixmap(r, bd.small, QRectF(cx - sw / 2, cy - sh / 2, sw, sh))
        rim = max(2.0, min(scale.fpx(15), min(r.width(), r.height()) * 0.3))
        inner = QPainterPath()
        inner.addRoundedRect(r.adjusted(rim, rim, -rim, -rim), max(0.0, rad - rim), max(0.0, rad - rim))
        p.setClipPath(path.subtracted(inner))                      # the lens edge: the scene bends and brightens
        cx, cy = (tl.x() + w.width() / 2) * k, (tl.y() + w.height() / 2) * k
        sw, sh = w.width() * k * 0.78, w.height() * k * 0.78
        p.drawPixmap(r, bd.small, QRectF(cx - sw / 2, cy - sh / 2, sw, sh))
        p.fillRect(r, QColor(255, 255, 255, 22))
        p.setClipPath(path)
    else:
        g = QLinearGradient(r.topLeft(), r.bottomRight())
        g.setColorAt(0, QColor(*theme.BASE[1]))
        g.setColorAt(1, QColor(*theme.BASE[2]))
        p.fillRect(r, g)
    if bd is not None and bd.cursor is not None and bd.isAncestorOf(w):         # light that follows the pointer
        local = w.mapFrom(bd, bd.cursor)
        reach = max(r.width(), r.height()) * 0.75
        if r.adjusted(-reach, -reach, reach, reach).contains(QPointF(local)):
            sheen = QRadialGradient(QPointF(local), reach)
            sheen.setColorAt(0, QColor(255, 255, 255, 40))
            sheen.setColorAt(0.5, QColor(255, 255, 255, 10))
            sheen.setColorAt(1, QColor(255, 255, 255, 0))
            p.fillRect(r, sheen)
    p.restore()
    p.drawPixmap(0, 0, _overlay(w.width(), w.height(), rad, dashed, lift, w.devicePixelRatioF()))


def fit_font(base: QFont, text: str, avail: float, size: float, minimum: float = 7.0, weight=QFont.Weight.DemiBold) -> QFont:
    """A copy of `base` at the largest pixel size (down to `minimum`) at which `text` fits in `avail` pixels."""
    font = QFont(base)
    font.setWeight(weight)
    size = float(size)
    while True:
        font.setPixelSize(max(1, round(size)))
        if size <= minimum or QFontMetrics(font).horizontalAdvance(text) <= avail:
            return font
        size -= 0.5


class GlassCard(QFrame):
    """A pane of liquid glass."""

    def __init__(self, radius: float = 22.0, parent=None):
        super().__init__(parent)
        self.radius = radius
        self.dashed = False

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(1.0, 1.0, -1.0, -1.0)
        paint_glass(p, self, r, min(scale.fpx(self.radius), r.height() / 2), self.dashed)


class ToggleSwitch(QWidget):
    toggled = Signal(bool)

    def __init__(self, checked: bool = False, parent=None):
        super().__init__(parent)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._on, self._t = checked, 1.0 if checked else 0.0
        self._anim = QVariantAnimation(self, duration=200)
        self._anim.valueChanged.connect(self._step)
        self.rescale()

    def rescale(self) -> None:
        self.setFixedSize(px(58), px(32))

    def isChecked(self) -> bool:
        return self._on

    def setChecked(self, on: bool) -> None:
        if on == self._on:
            return
        self._on = on
        self._anim.stop()
        self._anim.setStartValue(self._t)
        self._anim.setEndValue(1.0 if on else 0.0)
        self._anim.start()
        self.toggled.emit(on)

    def _step(self, v):
        self._t = float(v)
        self.update()

    def mouseReleaseEvent(self, e):
        if self.rect().contains(e.position().toPoint()):
            self.setChecked(not self._on)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        t = self._t
        r = QRectF(self.rect()).adjusted(2, 2, -2, -2)
        ar, ag, ab = theme.ACCENT_RGB
        rad = r.height() / 2
        p.setPen(QPen(QColor(255, 255, 255, int(70 + 60 * t)), 1))
        p.setBrush(QColor(int(255 + (ar - 255) * t), int(255 + (ag - 255) * t), int(255 + (ab - 255) * t), int(46 + 170 * t)))
        p.drawRoundedRect(r, rad, rad)
        pad = scale.fpx(3)
        d = r.height() - 2 * pad
        x = r.left() + pad + (r.width() - d - 2 * pad) * t
        knob = QRectF(x, r.top() + pad, d, d)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(0, 0, 0, 46))
        p.drawEllipse(knob.translated(0, scale.fpx(1.2)))
        p.setBrush(QColor(255, 255, 255, 250))
        p.drawEllipse(knob)


class IconButton(QPushButton):
    def __init__(self, glyph: str, tooltip: str = "", size: int = 44, parent=None):
        super().__init__(parent)
        self.glyph, self.base = glyph, size
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip(tooltip)
        self.setFlat(True)
        self._hover = False
        self.rescale()

    def rescale(self) -> None:
        self.setFixedSize(px(self.base), px(self.base))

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
        paint_glass(p, self, r, r.height() / 2, lift=1.0 if self._hover else 0.0)
        inner = r.adjusted(r.width() * 0.27, r.height() * 0.27, -r.width() * 0.27, -r.height() * 0.27)
        draw_glyph(p, self.glyph, inner, QColor(244, 247, 252, 245), 1.8)


class GlassButton(QPushButton):
    """A pill of liquid glass with an optional glyph and a label."""

    def __init__(self, text: str, glyph: str = "", tooltip: str = "", parent=None):
        super().__init__(text, parent)
        self.glyph = glyph
        self.setToolTip(tooltip)
        self.setFlat(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._hover = False
        self.rescale()

    def _text_width(self) -> int:
        font = QFont(self.font())
        font.setPixelSize(max(9, round(12 * scale.factor)))
        font.setWeight(QFont.Weight.DemiBold)
        return QFontMetrics(font).horizontalAdvance(self.text())

    def rescale(self) -> None:
        self.setFixedHeight(px(46))
        self.setMinimumWidth(self._text_width() + px(78 if self.glyph else 44))

    def sizeHint(self):
        return QSize(self._text_width() + px(78 if self.glyph else 44), px(46))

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
        paint_glass(p, self, r, r.height() / 2, lift=1.0 if self._hover else 0.0)
        pad = scale.fpx(16)
        if self.glyph:
            side = r.height() * 0.46
            icon = QRectF(r.left() + pad, r.center().y() - side / 2, side, side)
            draw_glyph(p, self.glyph, icon, QColor(255, 255, 255, 240), 1.8)
            pad += side + scale.fpx(8)
        p.setPen(QColor(theme.TEXT))
        avail = r.width() - pad - scale.fpx(14)
        font = fit_font(self.font(), self.text(), avail, 12 * scale.factor, 8)
        p.setFont(font)
        text = QFontMetrics(font).elidedText(self.text(), Qt.TextElideMode.ElideRight, int(avail))
        p.drawText(QRectF(r.left() + pad, r.top(), avail, r.height()),
                   int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft), text)


class Badge(QWidget):
    """Small round glass badge holding a glyph (mic, speaker, app...), tinted with the colourway."""

    def __init__(self, glyph: str, size: int = 34, parent=None):
        super().__init__(parent)
        self.glyph, self.base = glyph, size
        self.rescale()

    def rescale(self) -> None:
        self.setFixedSize(px(self.base), px(self.base))

    def set_glyph(self, glyph: str) -> None:
        self.glyph = glyph
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        g = QLinearGradient(r.topLeft(), r.bottomLeft())
        g.setColorAt(0, QColor(255, 255, 255, 62))
        g.setColorAt(1, QColor(255, 255, 255, 22))
        p.setPen(QPen(QColor(255, 255, 255, 96), 1))
        p.setBrush(g)
        p.drawEllipse(r)
        inner = r.adjusted(r.width() * 0.27, r.height() * 0.27, -r.width() * 0.27, -r.height() * 0.27)
        draw_glyph(p, self.glyph, inner, QColor(255, 255, 255, 240), 1.8)


__all__ = ["Backdrop", "Badge", "GlassButton", "GlassCard", "IconButton", "ToggleSwitch", "fit_font", "paint_glass"]
