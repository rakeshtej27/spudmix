"""Glass-style building blocks: scene backdrop, translucent cards, toggle switch, round icon button."""
from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, QVariantAnimation, Signal
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QFrame, QPushButton, QWidget

from . import theme
from .icons import draw_glyph
from .scale import px, scale
from .scenes import render_scene


class Backdrop(QWidget):
    """Paints the chosen scene. Re-renders (debounced) at the new size so it stays sharp when resized."""

    def __init__(self, scene: str = "Forest", parent=None):
        super().__init__(parent)
        self.scene = scene
        self._pix: QPixmap | None = None
        self._timer = QTimer(self, singleShot=True, interval=120)
        self._timer.timeout.connect(self._render)

    def set_scene(self, scene: str) -> None:
        self.scene = scene
        self._render()

    def resizeEvent(self, e):
        self._timer.start()
        super().resizeEvent(e)

    def _render(self) -> None:
        if self.width() > 8 and self.height() > 8:
            self._pix = render_scene(self.scene, self.width(), self.height(), self.devicePixelRatioF())
            self.update()

    def paintEvent(self, _):
        if self._pix is None:
            self._render()
        p = QPainter(self)
        if self._pix is not None:
            p.drawPixmap(self.rect(), self._pix)


class GlassCard(QFrame):
    """Smoked-glass panel: translucent fill with a lighter top-left edge."""

    def __init__(self, radius: float = 22.0, parent=None):
        super().__init__(parent)
        self.radius = radius
        self.dashed = False

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        rad = min(scale.fpx(self.radius), r.height() / 2)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(6, 9, 9, 135))
        p.drawRoundedRect(r, rad, rad)
        fill = QLinearGradient(r.topLeft(), r.bottomRight())
        fill.setColorAt(0, QColor(255, 255, 255, 30))
        fill.setColorAt(1, QColor(255, 255, 255, 7))
        p.setBrush(fill)
        p.drawRoundedRect(r, rad, rad)
        edge = QLinearGradient(r.topLeft(), r.bottomRight())
        edge.setColorAt(0, QColor(255, 255, 255, 105))
        edge.setColorAt(0.5, QColor(255, 255, 255, 24))
        edge.setColorAt(1, QColor(255, 255, 255, 55))
        pen = QPen(edge, 1)
        if self.dashed:
            pen.setStyle(Qt.PenStyle.DashLine)
            pen.setColor(QColor(255, 255, 255, 70))
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(r, rad, rad)


class ToggleSwitch(QWidget):
    toggled = Signal(bool)

    def __init__(self, checked: bool = False, parent=None):
        super().__init__(parent)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._on, self._t = checked, 1.0 if checked else 0.0
        self._anim = QVariantAnimation(self, duration=160)
        self._anim.valueChanged.connect(self._step)
        self.rescale()

    def rescale(self) -> None:
        self.setFixedSize(px(54), px(30))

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
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        ar, ag, ab = theme.ACCENT_RGB
        if t > 0:
            p.setPen(QPen(QColor(ar, ag, ab, int(60 * t)), scale.fpx(5)))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(r, r.height() / 2, r.height() / 2)
        p.setPen(QPen(QColor(255, 255, 255, 40), 1))
        p.setBrush(QColor(int(255 + (ar - 255) * t), int(255 + (ag - 255) * t), int(255 + (ab - 255) * t),
                          int(30 + 190 * t)))
        p.drawRoundedRect(r, r.height() / 2, r.height() / 2)
        pad = scale.fpx(3)
        d = r.height() - 2 * pad
        x = r.left() + pad + (r.width() - d - 2 * pad) * t
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(238, 242, 239) if t > 0.5 else QColor(150, 158, 154))
        p.drawEllipse(QRectF(x, r.top() + pad, d, d))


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
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(6, 9, 9, 135))
        p.drawEllipse(r)
        fill = QLinearGradient(r.topLeft(), r.bottomRight())
        fill.setColorAt(0, QColor(255, 255, 255, 50 if self._hover else 30))
        fill.setColorAt(1, QColor(255, 255, 255, 12))
        p.setBrush(fill)
        p.drawEllipse(r)
        edge = QLinearGradient(r.topLeft(), r.bottomRight())
        edge.setColorAt(0, QColor(255, 255, 255, 120))
        edge.setColorAt(1, QColor(255, 255, 255, 40))
        p.setPen(QPen(edge, 1))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawEllipse(r)
        inner = r.adjusted(r.width() * 0.27, r.height() * 0.27, -r.width() * 0.27, -r.height() * 0.27)
        draw_glyph(p, self.glyph, inner, QColor(238, 242, 239, 235), 1.8)


class Badge(QWidget):
    """Small round glass badge holding a glyph (mic, speaker, app...)."""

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
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        p.setPen(QPen(QColor(255, 255, 255, 50), 1))
        p.setBrush(QColor(255, 255, 255, 16))
        p.drawEllipse(r)
        inner = r.adjusted(r.width() * 0.26, r.height() * 0.26, -r.width() * 0.26, -r.height() * 0.26)
        draw_glyph(p, self.glyph, inner, QColor(theme.ACCENT), 1.9)


__all__ = ["Backdrop", "Badge", "GlassCard", "IconButton", "ToggleSwitch", "QPointF"]
