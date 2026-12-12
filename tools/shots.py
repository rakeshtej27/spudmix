"""Render offscreen screenshots with fake devices (used for README and visual checks)."""
import math
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tests"))
from spudmix.devices import AppInfo, Device  # noqa: E402
from spudmix.engine import Engine  # noqa: E402
from spudmix.mixer import Mixer  # noqa: E402
from spudmix.ui import theme  # noqa: E402
from spudmix.ui.picker import Providers  # noqa: E402
from spudmix.ui.window import MainWindow  # noqa: E402


def dev(label, detail="", bt=False, calls=False, i=0, out=True):
    return Device(f"{label} ({detail})" if detail else label, label, detail, "Windows WASAPI", 0 if out else 2,
                  2 if out else 0, 48000.0, i, bt, calls)


PROV = Providers(
    inputs=lambda: [dev("Microphone", "Realtek(R) Audio", out=False), dev("Headset Mic", "Bluetooth", True, out=False)],
    outputs=lambda: [dev("Speakers", "Realtek(R) Audio"), dev("WH-1000XM5", "Bluetooth", True, i=1)],
    apps=lambda: [AppInfo("spotify.exe", "Spotify", True, 1), AppInfo("chrome.exe", "Chrome", True, 2),
                  AppInfo("discord.exe", "Discord", False, 3)],
    apps_supported=lambda: True)


def build(palette="Cobalt"):
    m = Mixer()
    s1 = m.add_source("system", "Speakers")
    s2 = m.add_source("app", "Spotify", app="spotify.exe")
    s3 = m.add_source("app", "Opera", app="opera.exe")
    s4 = m.add_source("mic", "Microphone")
    o1 = m.add_output("Speakers", "")
    o2 = m.add_output("WH-1000XM5", "WH-1000XM5")
    for sid, oid in ((s1, o1), (s2, o1), (s2, o2), (s3, o2), (s4, o2)):
        m.set_route(sid, oid, True)
    m.set_route_channels(s3, o2, "left")
    m.set_route_gain(s2, o2, -6)
    w = MainWindow(m, Engine(m, lambda *a: None), PROV,
                   settings={"look": {"palette": palette}}, autostart=False)
    return w, m


def shoot(app, win, m, path, w_, h_, routing=False):
    win.resize(w_, h_)
    win.show()
    app.processEvents()
    win.refit()
    app.processEvents()
    for i, k in enumerate(list(m.sources) + list(m.outputs)):
        m.peaks[k] = (0.55 + 0.3 * math.sin(i), 0.5 + 0.25 * math.cos(i))
    win.tick()
    win.root._render()
    app.processEvents()
    if routing:
        from spudmix.ui.routing_dialog import RoutingDialog

        dlg = RoutingDialog(m, win.sync_routes, win)
        dlg.show()
        app.processEvents()
        dlg.grab().save(path)
        dlg.close()
    else:
        win.grab().save(path)


def main(out="/tmp/shots"):
    os.makedirs(out, exist_ok=True)
    app = QApplication([])
    for palette in theme.PALETTES:
        win, m = build(palette)
        shoot(app, win, m, f"{out}/{palette.lower()}_1280x760.png", 1280, 760)
        win.timer.stop()
        win.close()
    win, m = build("Cobalt")
    shoot(app, win, m, f"{out}/cobalt_1920x1080.png", 1920, 1080)
    win.timer.stop()
    win.close()
    win, m = build("Blush")
    shoot(app, win, m, f"{out}/routing.png", 1280, 760, routing=True)
    win.timer.stop()
    win.close()
    photo = make_photo(f"{out}/sample_background.png")
    win, m = build("Cobalt")
    from PySide6.QtGui import QImage

    spec = theme.extract_colors(QImage(photo))
    spec["image"] = photo
    theme.set_custom(spec)
    win.set_palette(theme.CUSTOM)
    shoot(app, win, m, f"{out}/custom_1280x760.png", 1280, 760)
    from spudmix.ui.about_dialog import AboutDialog

    about = AboutDialog(win)
    about.show()
    app.processEvents()
    about.grab().save(f"{out}/about.png")
    about.close()
    win.timer.stop()
    win.close()
    theme.PALETTES.pop(theme.CUSTOM, None)
    print("ok")


def make_photo(path):
    """A stand-in for a user's wallpaper: a dusk sky with a sun glow and soft hills."""
    from PySide6.QtCore import QPointF
    from PySide6.QtGui import QColor, QImage, QLinearGradient, QPainter, QRadialGradient

    img = QImage(1920, 1080, QImage.Format.Format_RGB32)
    p = QPainter(img)
    sky = QLinearGradient(0, 0, 0, 1080)
    sky.setColorAt(0, QColor(40, 30, 96))
    sky.setColorAt(0.55, QColor(206, 92, 118))
    sky.setColorAt(1, QColor(255, 176, 110))
    p.fillRect(img.rect(), sky)
    sun = QRadialGradient(QPointF(1300, 640), 420)
    sun.setColorAt(0, QColor(255, 236, 190, 255))
    sun.setColorAt(1, QColor(255, 180, 120, 0))
    p.fillRect(img.rect(), sun)
    for i, (y, c) in enumerate(((760, (74, 36, 96)), (860, (42, 22, 70)), (960, (22, 12, 44)))):
        p.setBrush(QColor(*c))
        p.setPen(Qt.PenStyle.NoPen)
        p.drawEllipse(QPointF(400 + i * 520, y + 420), 1100, 520)
    p.end()
    img.save(path)
    return path


if __name__ == "__main__":
    main(*sys.argv[1:])
