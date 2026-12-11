"""Regenerate assets/spudmix.ico and assets/icon.png from the code-drawn icon."""
import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtGui import QGuiApplication  # noqa: E402

from spudmix.ui.icon import draw_icon  # noqa: E402

app = QGuiApplication([])
out = Path(__file__).resolve().parent.parent / "assets"
out.mkdir(exist_ok=True)
draw_icon(256).save(str(out / "icon.png"))
assert draw_icon(256).save(str(out / "spudmix.ico")), "ICO writer plugin unavailable"
print("wrote", out)
