"""Glass-style building blocks: backdrop, translucent cards, toggle switch, round icon button."""
from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt, QVariantAnimation, Signal
from PySide6.QtGui import QColor, QImage, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap, QRadialGradient
from PySide6.QtWidgets import QFrame, QPushButton, QWidget

from . import theme

_RIBBONS = (
    ((-0.10, 0.95), (0.25, 0.05), (0.50, 1.15), (1.10, 0.20)),
    ((0.20, 1.10), (0.45, 0.55), (0.70, 0.90), (1.05, 0.70)),
    ((-0.05, 0.35), (0.30, 0.70), (0.55, 0.00), (0.95, 0.45)),
)
_LAYERS = ((0.30, (16, 18, 18, 255)), (0.21, (34, 38, 38, 255)), (0.13, (66, 72, 71, 230)),
           (0.065, (112, 120, 118, 200)), (0.022, (190, 198, 196, 170)))


def make_backdrop(w: int, h: int) -> QPixmap:
    """Procedural dark, glossy ribbon backdrop. Drawn small, then smooth-scaled for a soft focus."""
    s = 6
    sw, sh = max(8, w // s), max(8, h // s)
    img = QImage(sw, sh, QImage.Format.Format_RGB32)
    img.fill(QColor(theme.BG))
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    glow = QRadialGradient(sw * 0.62, sh * 0.45, sw * 0.38)
    glow.setColorAt(0, QColor(60, 66, 64, 140))
    glow.setColorAt(1, QColor(0, 0, 0, 0))
    p.fillRect(img.rect(), glow)
    for pts in _RIBBONS:
        path = QPainterPath(QPointF(pts[0][0] * sw, pts[0][1] * sh))
        path.cubicTo(*(QPointF(x * sw, y * sh) for x, y in pts[1:]))
        for width, (r, g, b, a) in _LAYERS:
            pen = QPen(QColor(r, g, b, a), width * sh)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            p.setPen(pen)
            p.drawPath(path)
    p.setPen(Qt.PenStyle.NoPen)
    p.fillRect(img.rect(), QColor(0, 0, 0, 95))
    vig = QRadialGradient(sw / 2, sh / 2, max(sw, sh) * 0.75)
    vig.setColorAt(0.45, QColor(0, 0, 0, 0))
    vig.setColorAt(1, QColor(0, 0, 0, 215))
    p.fillRect(img.rect(), vig)
    p.end()
    return QPixmap.fromImage(img.scaled(w, h, Qt.AspectRatioMode.IgnoreAspectRatio,
                                        Qt.TransformationMode.SmoothTransformation))


class Backdrop(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._pix: QPixmap | None = None

    def paintEvent(self, _):
        if self._pix is None or self._pix.size() != self.size():
            self._pix = make_backdrop(max(1, self.width()), max(1, self.height()))
        QPainter(self).drawPixmap(0, 0, self._pix)


class GlassCard(QFrame):
    """Smoked-glass panel: translucent fill, lighter top-left edge."""

    def __init__(self, radius: float = 22.0, parent=None):
        super().__init__(parent)
        self.radius = radius

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        rad = min(self.radius, r.height() / 2)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(6, 8, 8, 120))
        p.drawRoundedRect(r, rad, rad)
        fill = QLinearGradient(r.topLeft(), r.bottomRight())
        fill.setColorAt(0, QColor(255, 255, 255, 30))
        fill.setColorAt(1, QColor(255, 255, 255, 7))
        p.setBrush(fill)
        p.drawRoundedRect(r, rad, rad)
        edge = QLinearGradient(r.topLeft(), r.bottomRight())
        edge.setColorAt(0, QColor(255, 255, 255, 105))
        edge.setColorAt(0.5, QColor(255, 255, 255, 22))
        edge.setColorAt(1, QColor(255, 255, 255, 55))
        p.setPen(QPen(edge, 1))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(r, rad, rad)


class ToggleSwitch(QWidget):
    toggled = Signal(bool)

    def __init__(self, checked: bool = False, parent=None):
        super().__init__(parent)
        self.setFixedSize(54, 30)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._on, self._t = checked, 1.0 if checked else 0.0
        self._anim = QVariantAnimation(self, duration=160)
        self._anim.valueChanged.connect(self._step)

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
            glow = QColor(ar, ag, ab, int(60 * t))
            p.setPen(QPen(glow, 5))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(r, r.height() / 2, r.height() / 2)
        p.setPen(QPen(QColor(255, 255, 255, 40), 1))
        fill = QColor(int(255 + (ar - 255) * t), int(255 + (ag - 255) * t), int(255 + (ab - 255) * t),
                      int(30 + 190 * t))
        p.setBrush(fill)
        p.drawRoundedRect(r, r.height() / 2, r.height() / 2)
        d = r.height() - 6
        x = r.left() + 3 + (r.width() - d - 6) * t
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(238, 242, 239) if t > 0.5 else QColor(150, 158, 154))
        p.drawEllipse(QRectF(x, r.top() + 3, d, d))


class IconButton(QPushButton):
    def __init__(self, glyph: str, tooltip: str = "", parent=None):
        super().__init__(parent)
        self.glyph = glyph
        self.setFixedSize(44, 44)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip(tooltip)
        self._hover = False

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
        p.setBrush(QColor(6, 8, 8, 120))
        p.drawEllipse(r)
        fill = QLinearGradient(r.topLeft(), r.bottomRight())
        fill.setColorAt(0, QColor(255, 255, 255, 46 if self._hover else 30))
        fill.setColorAt(1, QColor(255, 255, 255, 12))
        p.setBrush(fill)
        p.drawEllipse(r)
        edge = QLinearGradient(r.topLeft(), r.bottomRight())
        edge.setColorAt(0, QColor(255, 255, 255, 120))
        edge.setColorAt(1, QColor(255, 255, 255, 40))
        p.setPen(QPen(edge, 1))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawEllipse(r)
        c = r.center()
        pen = QPen(QColor(238, 242, 239, 230), 1.8)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(pen)
        if self.glyph == "sliders":
            for dy, dx in ((-6, -3), (0, 4), (6, -1)):
                p.drawLine(QPointF(c.x() - 8, c.y() + dy), QPointF(c.x() + 8, c.y() + dy))
                p.setBrush(QColor(20, 24, 23))
                p.drawEllipse(QPointF(c.x() + dx, c.y() + dy), 2.6, 2.6)
        elif self.glyph == "reset":
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawArc(QRectF(c.x() - 8, c.y() - 8, 16, 16), 60 * 16, 270 * 16)
            p.drawLine(QPointF(c.x() + 4, c.y() - 8), QPointF(c.x() + 8, c.y() - 7))
            p.drawLine(QPointF(c.x() + 8, c.y() - 7), QPointF(c.x() + 7, c.y() - 3))
