import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtWidgets")

from PySide6.QtWidgets import QApplication, QPushButton  # noqa: E402

from spudmix.ui import theme  # noqa: E402
from spudmix.ui.widgets import Fader, Knob  # noqa: E402


@pytest.fixture(scope="module")
def app():
    a = QApplication.instance() or QApplication([])
    a.setStyleSheet(theme.QSS)
    return a


def test_fader_clamps_and_resets(app):
    f = Fader(-60, 12, 0, 0)
    seen = []
    f.valueChanged.connect(seen.append)
    f.setValue(99)
    assert f.value() == 12 and seen == [12]
    f.mouseDoubleClickEvent(None)
    assert f.value() == 0


def test_knob_quantises(app):
    k = Knob("Bass", -12, 12, 0, 0, step=0.5)
    k.setValue(3.3)
    assert k.value() == 3.5


def test_window_controls_drive_mixer(app, tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    monkeypatch.delenv("APPDATA", raising=False)
    from spudmix.ui.window import MainWindow

    w = MainWindow()
    w.inputs[0].fader.setValue(-12)
    assert w.mixer.strips[0].gain_db == -12
    w.inputs[1].findChildren(QPushButton)[0].setChecked(True)  # first chip = mute
    assert w.mixer.strips[1].mute is True
    w.buses[0].fader.setValue(-6)
    assert w.mixer.buses[0].gain_db == -6
    w.tick()
    w.close()
    assert (tmp_path / "spudmix" / "settings.json").exists()
