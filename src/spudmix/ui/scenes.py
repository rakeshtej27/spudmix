"""Procedural backgrounds (drawn in code, no image assets): forest, waves, plain dark."""
from __future__ import annotations

import math
import random

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QImage, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap, QPolygonF, QRadialGradient

SCENES = ("Forest", "Waves", "Dark")


def render_scene(kind: str, w: int, h: int, dpr: float = 1.0) -> QPixmap:
    pw, ph = max(2, int(w * dpr)), max(2, int(h * dpr))
    img = QImage(pw, ph, QImage.Format.Format_RGB32)
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    {"Forest": _forest, "Waves": _waves}.get(kind, _dark)(p, pw, ph)
    _finish(p, pw, ph)
    p.end()
    pix = QPixmap.fromImage(img)
    pix.setDevicePixelRatio(dpr)
    return pix


def _sky(p: QPainter, w: int, h: int, stops) -> None:
    g = QLinearGradient(0, 0, 0, h)
    for pos, rgb in stops:
        g.setColorAt(pos, QColor(*rgb))
    p.fillRect(0, 0, w, h, g)


def _glow(p: QPainter, cx: float, cy: float, r: float, rgb, alpha: int) -> None:
    g = QRadialGradient(cx, cy, r)
    g.setColorAt(0, QColor(*rgb, alpha))
    g.setColorAt(0.4, QColor(*rgb, alpha // 4))
    g.setColorAt(1, QColor(*rgb, 0))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(g)
    p.drawEllipse(QPointF(cx, cy), r, r)


def _finish(p: QPainter, w: int, h: int) -> None:
    """Keep the UI legible: a gentle global darkening plus a vignette."""
    p.fillRect(0, 0, w, h, QColor(0, 0, 0, 70))
    v = QRadialGradient(w / 2, h * 0.45, max(w, h) * 0.78)
    v.setColorAt(0.5, QColor(0, 0, 0, 0))
    v.setColorAt(1, QColor(0, 0, 0, 190))
    p.fillRect(0, 0, w, h, v)


def _dark(p, w, h):
    _sky(p, w, h, ((0, (6, 8, 9)), (0.6, (10, 16, 16)), (1, (4, 6, 6))))
    _glow(p, w * 0.7, h * 0.35, h * 0.7, (40, 90, 70), 40)


# ---- forest ----------------------------------------------------------------------------------------
def _pine(cx: float, base: float, height: float, width: float, rnd: random.Random) -> QPolygonF:
    """One pine as a single zig-zag silhouette polygon (tiers that widen towards the ground)."""
    tiers = rnd.randint(5, 7)
    top = base - height
    right, left = [], []
    for i in range(tiers):
        y0 = top + height * (i / tiers) * 0.92
        y1 = top + height * ((i + 1) / tiers) * 0.95
        half = width * (0.22 + 0.78 * (i + 1) / tiers) / 2 * rnd.uniform(0.88, 1.08)
        right += [QPointF(cx + half * 0.38, y0 + (y1 - y0) * 0.45), QPointF(cx + half, y1)]
        left += [QPointF(cx - half, y1), QPointF(cx - half * 0.38, y0 + (y1 - y0) * 0.45)]
    trunk = width * 0.05
    pts = [QPointF(cx, top), *right, QPointF(cx + trunk, base), QPointF(cx - trunk, base), *reversed(left)]
    return QPolygonF(pts)


def _forest(p, w, h):
    rnd = random.Random(7)
    _sky(p, w, h, ((0, (3, 9, 12)), (0.35, (6, 24, 26)), (0.62, (18, 62, 54)), (0.8, (28, 86, 70)), (1, (8, 26, 22))))
    for _ in range(90):                                                    # stars
        x, y = rnd.random() * w, rnd.random() * h * 0.42
        a = rnd.randint(40, 150)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(220, 245, 235, a))
        r = rnd.choice((0.6, 0.8, 1.1)) * max(1.0, h / 900)
        p.drawEllipse(QPointF(x, y), r, r)
    mx, my, mr = w * 0.76, h * 0.2, h * 0.04                               # moon
    _glow(p, mx, my, h * 0.5, (150, 225, 200), 70)
    p.setBrush(QColor(232, 248, 240, 235))
    p.drawEllipse(QPointF(mx, my), mr, mr)

    layers = (  # (baseline, tree height range, spacing, colour, mist-after alpha)
        (0.60, (0.07, 0.12), 0.012, (22, 62, 56), 70),
        (0.68, (0.11, 0.19), 0.020, (14, 44, 40), 80),
        (0.78, (0.17, 0.28), 0.030, (8, 28, 26), 70),
        (0.90, (0.26, 0.42), 0.050, (3, 13, 12), 0),
    )
    for base_f, (h0, h1), gap, rgb, mist in layers:
        base = h * base_f
        path = QPainterPath()
        path.setFillRule(Qt.FillRule.WindingFill)
        x = -w * 0.02
        while x < w * 1.02:
            th = h * rnd.uniform(h0, h1)
            path.addPolygon(_pine(x, base + h * 0.02, th, th * rnd.uniform(0.38, 0.52), rnd))
            x += w * gap * rnd.uniform(0.7, 1.4)
        path.addRect(QRectF(-5, base, w + 10, h - base + 5))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(*rgb))
        p.drawPath(path)
        if mist:                                                           # low mist drifting between layers
            g = QLinearGradient(0, base - h * 0.08, 0, base + h * 0.1)
            g.setColorAt(0, QColor(150, 220, 195, 0))
            g.setColorAt(0.55, QColor(150, 220, 195, mist))
            g.setColorAt(1, QColor(150, 220, 195, 0))
            p.fillRect(QRectF(0, base - h * 0.08, w, h * 0.18), g)


# ---- waves -----------------------------------------------------------------------------------------
def _waves(p, w, h):
    rnd = random.Random(11)
    _sky(p, w, h, ((0, (3, 8, 14)), (0.4, (5, 28, 38)), (0.58, (16, 82, 84)), (1, (4, 16, 22))))
    _glow(p, w * 0.3, h * 0.46, h * 0.55, (120, 240, 205), 80)             # glow on the horizon
    layers = 7
    for i in range(layers):
        t = i / (layers - 1)
        base = h * (0.46 + 0.5 * t ** 1.15)
        amp = h * (0.010 + 0.022 * t)
        waves = [(rnd.uniform(0.6, 1.0) * amp, 2 * math.pi / (w * rnd.uniform(0.35, 0.8) * (1 - 0.25 * t)),
                  rnd.uniform(0, 6.28)) for _ in range(3)]
        path = QPainterPath(QPointF(-4, h + 4))
        step = max(3, w // 320)
        ys = []
        for x in range(-4, w + step + 4, step):
            y = base + sum(a * math.sin(k * x + ph) for a, k, ph in waves)
            ys.append((x, y))
            path.lineTo(x, y)
        path.lineTo(w + step + 4, h + 4)
        path.closeSubpath()
        g = QLinearGradient(0, base - amp * 2, 0, min(h, base + h * 0.28))
        g.setColorAt(0, QColor(int(26 - 18 * t), int(110 - 62 * t), int(112 - 66 * t), 215))
        g.setColorAt(1, QColor(2, int(20 - 10 * t), int(24 - 12 * t), 245))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(g)
        p.drawPath(path)
        crest = QPainterPath(QPointF(*ys[0]))
        for x, y in ys[1:]:
            crest.lineTo(x, y)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor(140, 245, 215, int(150 - 90 * t)), max(1.0, h / 700)))
        p.drawPath(crest)
