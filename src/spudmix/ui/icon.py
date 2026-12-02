"""App icon, drawn in code so there are no binary assets to maintain."""
from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QImage, QLinearGradient, QPainter, QPen, QPixmap

from . import theme


def draw_icon(size: int = 256) -> QImage:
    img = QImage(size, size, QImage.Format.Format_ARGB32)
    img.fill(Qt.GlobalColor.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    s = size / 256
    body = QRectF(8 * s, 8 * s, 240 * s, 240 * s)
    bg = QLinearGradient(body.topLeft(), body.bottomRight())
    bg.setColorAt(0, QColor(46, 52, 50))
    bg.setColorAt(1, QColor(10, 12, 12))
    p.setPen(QPen(QColor(255, 255, 255, 70), 2 * s))
    p.setBrush(bg)
    p.drawRoundedRect(body, 56 * s, 56 * s)
    for i, pos in enumerate((0.60, 0.28, 0.46)):
        x = (66 + i * 62) * s
        top, bottom = 56 * s, 200 * s
        y = top + (bottom - top) * pos
        track = QPen(QColor(255, 255, 255, 45), 10 * s)
        track.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(track)
        p.drawLine(x, top, x, bottom)
        fill = QPen(QColor(theme.ACCENT), 10 * s)
        fill.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(fill)
        p.drawLine(x, y, x, bottom)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(*theme.ACCENT_RGB, 70))
        p.drawEllipse(x - 24 * s, y - 24 * s, 48 * s, 48 * s)
        p.setBrush(QColor("#f2f5f3"))
        p.drawEllipse(x - 15 * s, y - 15 * s, 30 * s, 30 * s)
    p.end()
    return img


def app_icon() -> QIcon:
    return QIcon(QPixmap.fromImage(draw_icon(256)))
