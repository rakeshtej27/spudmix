"""Backdrops: calm, photographic scenes for the glass to sit on.

`beams` is a dark scene cut by diagonal shafts of light; `bokeh` is a soft, out-of-focus scene. Both are drawn once per
size (they do not animate), which keeps the interface light on the processor."""
from __future__ import annotations

import math
import random

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QImage, QImageReader, QLinearGradient, QPainter, QPen, QPixmap, QRadialGradient


def render_look(look: dict, w: int, h: int, dpr: float = 1.0) -> QPixmap:
    """Paint the scene of a look (see theme.LOOKS) at w x h logical pixels."""
    pw, ph = max(2, int(w * dpr)), max(2, int(h * dpr))
    if look.get("image"):
        pm = _photo(look["image"], pw, ph, int(look.get("scrim", 100)))
        if pm is not None:
            pm.setDevicePixelRatio(dpr)
            return pm
    pm = QPixmap(pw, ph)
    pm.setDevicePixelRatio(1.0)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    rng = random.Random(look.get("seed", 7))
    if look["scene"] == "beams":
        _beams(p, pw, ph, look, rng)
    else:
        p.end()
        pm = _bokeh(pw, ph, look, rng)
        p = QPainter(pm)
    _vignette(p, pw, ph)
    p.end()
    pm.setDevicePixelRatio(dpr)
    return pm


def _photo(path: str, w: int, h: int, scrim: int) -> QPixmap | None:
    """The user's own picture, cropped to fill the window, under a dark veil so text and glass stay readable."""
    reader = QImageReader(path)
    reader.setAutoTransform(True)
    size = reader.size()
    if size.isValid() and max(size.width(), size.height()) > 3000:      # do not hold a huge photo in memory
        size.scale(3000, 3000, Qt.AspectRatioMode.KeepAspectRatio)
        reader.setScaledSize(size)
    img = reader.read()
    if img.isNull():
        return None
    img = img.scaled(w, h, Qt.AspectRatioMode.KeepAspectRatioByExpanding, Qt.TransformationMode.SmoothTransformation)
    img = img.copy((img.width() - w) // 2, (img.height() - h) // 2, w, h).convertToFormat(QImage.Format.Format_RGB32)
    pm = QPixmap.fromImage(img)
    p = QPainter(pm)
    p.fillRect(0, 0, w, h, QColor(2, 4, 14, max(0, min(220, scrim))))
    _vignette(p, w, h)
    p.end()
    return pm


def _vignette(p: QPainter, w: int, h: int) -> None:
    v = QRadialGradient(w * 0.5, h * 0.48, max(w, h) * 0.78)
    v.setColorAt(0.5, QColor(0, 0, 0, 0))
    v.setColorAt(1, QColor(0, 0, 0, 120))
    p.fillRect(0, 0, w, h, v)


def _beams(p: QPainter, w: int, h: int, look: dict, rng: random.Random) -> None:
    """Dark base, wide soft shafts of coloured light and a few hairlines, all on one diagonal."""
    base = look["base"]
    g = QLinearGradient(0, 0, w, h)
    g.setColorAt(0, QColor(*base[0]))
    g.setColorAt(0.55, QColor(*base[1]))
    g.setColorAt(1, QColor(*base[2]))
    p.fillRect(0, 0, w, h, g)
    tones = look["tones"]
    diag = math.hypot(w, h)
    p.save()
    p.translate(w * 0.5, h * 0.5)
    p.rotate(look.get("angle", -34))
    p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Plus)
    p.setPen(Qt.PenStyle.NoPen)
    y = -diag * 0.5
    while y < diag * 0.5:
        bw = diag * rng.uniform(0.008, 0.05)
        tone = tones[rng.randrange(len(tones))]
        # brighter towards one side so the light has a direction, like a lamp off the edge of the frame
        side = 0.35 + 0.65 * (1 - abs((y / diag) + 0.1) * 1.6)
        alpha = int(max(10, min(210, rng.uniform(40, 190) * max(0.12, side ** 2))))
        grad = QLinearGradient(0, y, 0, y + bw)
        grad.setColorAt(0, QColor(*tone, 0))
        grad.setColorAt(0.5, QColor(*tone, alpha))
        grad.setColorAt(1, QColor(*tone, 0))
        p.fillRect(QRectF(-diag, y, diag * 2, bw), grad)
        y += bw * rng.uniform(0.6, 2.2)
    for _ in range(8):                                          # hairlines
        yy = rng.uniform(-diag * 0.5, diag * 0.5)
        pen = QPen(QColor(235, 242, 255, rng.randint(60, 200)), max(1.0, w / 1100) * rng.uniform(0.8, 1.8))
        p.setPen(pen)
        p.drawLine(QPointF(-diag, yy), QPointF(diag, yy))
    p.restore()
    p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Plus)
    core = look["tones"][-1]
    for cx, cy, r, a in ((0.1, 0.12, 0.45, 80), (0.95, 0.95, 0.4, 45)):    # a bloom where the light enters
        rg = QRadialGradient(w * cx, h * cy, max(w, h) * r)
        rg.setColorAt(0, QColor(*core, a))
        rg.setColorAt(1, QColor(*core, 0))
        p.fillRect(0, 0, w, h, rg)
    p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)


def _bokeh(w: int, h: int, look: dict, rng: random.Random) -> QPixmap:
    """Soft, out-of-focus colour: big blurred blobs (and optionally blades of grass) that are blurred once more."""
    k = 6                                                       # work small: it is going to be blurry anyway
    sw, sh = max(2, w // k), max(2, h // k)
    pm = QPixmap(sw, sh)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    base = look["base"]
    g = QLinearGradient(0, 0, sw * 0.3, sh)
    g.setColorAt(0, QColor(*base[0]))
    g.setColorAt(0.6, QColor(*base[1]))
    g.setColorAt(1, QColor(*base[2]))
    p.fillRect(0, 0, sw, sh, g)
    big = max(sw, sh)
    tones = look["tones"]
    p.setPen(Qt.PenStyle.NoPen)
    if look.get("blades"):
        for _ in range(260):                                    # grass, leaning one way
            x = rng.uniform(-0.1, 1.1) * sw
            ln = rng.uniform(0.25, 0.8) * sh
            lean = rng.uniform(0.05, 0.35)
            tone = tones[rng.randrange(len(tones))]
            pen = QPen(QColor(*tone, rng.randint(20, 80)), rng.uniform(1.0, 4.5))
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            p.setPen(pen)
            p.drawLine(QPointF(x, sh * 1.05), QPointF(x + lean * ln, sh * 1.05 - ln))
        p.setPen(Qt.PenStyle.NoPen)
    p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Plus)
    for i in range(34):
        tone = tones[rng.randrange(len(tones))]
        r = big * rng.uniform(0.04, 0.2) * (1.8 if i < 5 else 1.0)
        cx, cy = rng.uniform(0, sw), rng.uniform(0, sh)
        a = rng.randint(26, 80)
        rg = QRadialGradient(cx, cy, r)
        rg.setColorAt(0, QColor(*tone, a))
        rg.setColorAt(0.7, QColor(*tone, int(a * 0.55)))
        rg.setColorAt(1, QColor(*tone, 0))
        p.setBrush(rg)
        p.drawEllipse(QPointF(cx, cy), r, r)
    hi = look.get("highlight")
    if hi:                                                      # one bright, close-up shape, like the flower
        for cx, cy, r, a in look.get("lights", ()):
            rg = QRadialGradient(sw * cx, sh * cy, big * r)
            rg.setColorAt(0, QColor(*hi, a))
            rg.setColorAt(1, QColor(*hi, 0))
            p.setBrush(rg)
            p.drawEllipse(QPointF(sw * cx, sh * cy), big * r, big * r)
    p.end()
    # blur: shrink, then enlarge smoothly twice
    pm = pm.scaled(max(2, sw // 3), max(2, sh // 3), Qt.AspectRatioMode.IgnoreAspectRatio,
                   Qt.TransformationMode.SmoothTransformation)
    return pm.scaled(w, h, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
