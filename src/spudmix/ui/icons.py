"""Line icons drawn with QPainter (24x24 design grid)."""
from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPen, QPolygonF


def draw_glyph(p: QPainter, name: str, rect: QRectF, color: QColor, width: float = 1.8) -> None:
    p.save()
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    side = min(rect.width(), rect.height())
    p.translate(rect.center().x() - side / 2, rect.center().y() - side / 2)
    p.scale(side / 24.0, side / 24.0)
    pen = QPen(color, width)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.BrushStyle.NoBrush)
    pt = QPointF
    if name == "mic":
        p.drawRoundedRect(QRectF(9, 3, 6, 11), 3, 3)
        p.drawArc(QRectF(6, 6, 12, 12), 180 * 16, 180 * 16)
        p.drawLine(pt(12, 18), pt(12, 21))
        p.drawLine(pt(9, 21), pt(15, 21))
    elif name == "speaker":
        p.drawPolygon(QPolygonF([pt(4, 9), pt(8, 9), pt(13, 5), pt(13, 19), pt(8, 15), pt(4, 15)]))
        p.drawArc(QRectF(10, 8, 8, 8), -55 * 16, 110 * 16)
        p.drawArc(QRectF(8, 5, 13, 14), -55 * 16, 110 * 16)
    elif name == "headphones":
        p.drawArc(QRectF(4, 3, 16, 16), 0, 180 * 16)
        p.drawRoundedRect(QRectF(3.5, 12, 4, 7), 1.8, 1.8)
        p.drawRoundedRect(QRectF(16.5, 12, 4, 7), 1.8, 1.8)
    elif name == "app":
        for x, y in ((4, 4), (14, 4), (4, 14), (14, 14)):
            p.drawRoundedRect(QRectF(x, y, 6, 6), 1.8, 1.8)
    elif name == "plus":
        p.drawLine(pt(12, 5), pt(12, 19))
        p.drawLine(pt(5, 12), pt(19, 12))
    elif name == "dots":
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(color)
        for x in (5.5, 12, 18.5):
            p.drawEllipse(pt(x, 12), 1.7, 1.7)
    elif name == "eq":
        for x, y in ((6, 15), (12, 8), (18, 13)):
            p.drawLine(pt(x, 4), pt(x, 20))
            p.setBrush(QColor(20, 24, 23))
            p.drawEllipse(pt(x, y), 2.6, 2.6)
            p.setBrush(Qt.BrushStyle.NoBrush)
    elif name == "play":
        p.setBrush(color)
        p.drawPolygon(QPolygonF([pt(8, 5.5), pt(8, 18.5), pt(19, 12)]))
    elif name == "route":
        for y in (6, 18):
            p.drawEllipse(pt(5, y), 1.9, 1.9)
            p.drawEllipse(pt(19, y), 1.9, 1.9)
        p.drawLine(pt(7, 6), pt(17, 6))
        p.drawLine(pt(7, 18), pt(17, 18))
        p.drawLine(pt(6.4, 7.4), pt(17.6, 16.6))
        p.drawLine(pt(6.4, 16.6), pt(17.6, 7.4))
    elif name == "gear":
        p.drawEllipse(pt(12, 12), 3.2, 3.2)
        p.drawEllipse(pt(12, 12), 7.6, 7.6)
        for i in range(8):
            p.save()
            p.translate(12, 12)
            p.rotate(i * 45)
            p.drawLine(pt(0, -7.6), pt(0, -10))
            p.restore()
    p.restore()


def kind_glyph(kind: str, name: str = "") -> str:
    if kind == "mic":
        return "mic"
    if kind == "app":
        return "app"
    low = name.lower()
    if any(k in low for k in ("headphone", "headset", "airpods", "buds", "earphone")):
        return "headphones"
    return "speaker"
