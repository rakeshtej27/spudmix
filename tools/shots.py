"""Render offscreen screenshots with fake devices (used for README and visual checks)."""
import math
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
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


def build(scene="Forest"):
    m = Mixer()
    s1 = m.add_source("system", "System audio")
    s2 = m.add_source("app", "Spotify", app="spotify.exe")
    s3 = m.add_source("mic", "Microphone")
    o1 = m.add_output("Speakers", "")
    o2 = m.add_output("WH-1000XM5", "WH-1000XM5")
    m.set_route(s1, o1, True)
    m.set_route(s2, o1, True)
    m.set_route(s2, o2, True)
    m.set_route(s3, o2, True)
    w = MainWindow(m, Engine(m, lambda *a: None), PROV, settings={"scene": scene}, autostart=False)
    return w, m


def main(out="/tmp/shots"):
    os.makedirs(out, exist_ok=True)
    app = QApplication([])
    app.setStyleSheet(theme.qss())
    for scene in ("Forest", "Waves"):
        for (w_, h_) in ((1280, 760), (1920, 1080), (2560, 1440)):
            win, m = build(scene)
            win.resize(w_, h_)
            win.show()
            app.processEvents()
            win.refit()
            app.processEvents()
            for i, k in enumerate(list(m.sources) + list(m.outputs)):
                m.peaks[k] = (0.55 + 0.3 * math.sin(i), 0.5 + 0.25 * math.cos(i))
            win.tick()
            app.processEvents()
            win.grab().save(f"{out}/{scene.lower()}_{w_}x{h_}.png")
            win.timer.stop()
            win.close()
    print("ok")


if __name__ == "__main__":
    main(*sys.argv[1:])
