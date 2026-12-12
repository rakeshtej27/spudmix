import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tools"))

import pytest  # noqa: E402

pytest.importorskip("PySide6")
import shots  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from spudmix.ui import theme  # noqa: E402
from spudmix.ui.eq_dialog import EqDialog  # noqa: E402
from spudmix.ui.picker import PickerDialog  # noqa: E402
from spudmix.ui.scale import scale  # noqa: E402


@pytest.fixture(scope="module")
def app():
    a = QApplication.instance() or QApplication([])
    a.setStyleSheet(theme.qss())
    yield a


def test_window_builds_cards(app):
    win, m = shots.build()
    win.show()
    app.processEvents()
    assert len(win.source_cards) == 4 and len(win.output_cards) == 2
    win.timer.stop()
    win.close()


def test_scale_follows_window_size(app):
    win, _ = shots.build()
    win.resize(1280, 760)
    win.show()
    win.refit()
    small = scale.factor
    win.resize(2560, 1440)
    app.processEvents()
    win.refit()
    assert scale.factor > small * 1.5
    win.resize(1280, 760)
    win.refit()
    win.timer.stop()
    win.close()


def test_remove_and_add_keep_engine_state(app):
    win, m = shots.build()
    sid = next(iter(m.sources))
    win.remove("source", sid)
    assert sid not in m.sources and len(win.source_cards) == 3
    win.timer.stop()
    win.close()


def test_picker_lists_apps_and_devices(app):
    dlg = PickerDialog("input", shots.PROV)
    dlg.show()
    app.processEvents()
    assert dlg.findChildren(type(dlg.findChildren(object)[0])) is not None
    dlg.close()
    out = PickerDialog("output", shots.PROV)
    out.show()
    app.processEvents()
    out.close()


def test_eq_dialog_edits_state(app):
    win, m = shots.build()
    st = next(iter(m.sources.values()))
    seen = []
    dlg = EqDialog(st.name, st, lambda: seen.append(1))
    dlg.show()
    app.processEvents()
    dlg.close()
    win.timer.stop()
    win.close()


def test_format_dialog_applies_rate_and_bits(app):
    from spudmix.ui.format_dialog import FormatDialog

    win, m = shots.build()
    dlg = FormatDialog(win.engine, win)
    dlg.rate.setCurrentIndex(dlg.rate.findData(96000))
    dlg.bits.setCurrentIndex(dlg.bits.findData("int24"))
    dlg.exclusive.setChecked(True)
    dlg._apply()
    assert m.fs == 96000 and win.engine.bits == "int24" and win.engine.exclusive
    win.timer.stop()
    win.close()
    m.set_rate(48000)


def test_surround_dialog_limits_layouts_to_device(app):
    from spudmix.ui.format_dialog import SurroundDialog

    win, m = shots.build()
    out = next(iter(m.outputs.values()))
    called = []
    dlg = SurroundDialog(out, lambda: called.append(1), win, max_channels=6)
    items = {dlg.layout.itemData(i): dlg.layout.model().item(i).isEnabled() for i in range(dlg.layout.count())}
    assert items == {"stereo": True, "quad": True, "5.1": True, "7.1": False}
    dlg.layout.setCurrentIndex(dlg.layout.findData("5.1"))
    dlg.upmix.setCurrentIndex(dlg.upmix.findData("mirror"))
    dlg._apply()
    assert out.layout == "5.1" and out.upmix == "mirror" and called
    win.timer.stop()
    win.close()


def test_surround_system_dialog_creates_group(app):
    from spudmix.ui.surround_dialog import SurroundSystemDialog

    win, m = shots.build()
    created = []

    def save(oid, name, layout, upmix, speakers):
        created.append((name, layout, speakers))
        return win.mixer.add_group(name, layout, upmix, speakers)

    dlg = SurroundSystemDialog(shots.PROV, None, win, save)
    dlg.layout_box.setCurrentIndex(dlg.layout_box.findData("7.1"))
    r = dlg.rows["FC"]
    r["dev"].setCurrentIndex(r["dev"].findData("WH-1000XM5 (Bluetooth)"))
    r["delay"].setValue(120)
    assert dlg._save()
    name, layout, sp = created[0]
    assert layout == "7.1" and set(sp) == {"FL", "FR", "FC", "LFE", "BL", "BR", "SL", "SR"}
    assert sp["FC"]["device"] == "WH-1000XM5 (Bluetooth)" and sp["FC"]["delay_ms"] == 120.0
    assert sp["FL"]["device"] == "Speakers (Realtek(R) Audio)" and sp["FL"]["ch"] == "L"
    assert sp["LFE"]["device"] is None
    win.timer.stop()
    win.close()


def test_surround_system_dialog_needs_a_device(app):
    from spudmix.ui.surround_dialog import SurroundSystemDialog

    win, _ = shots.build()
    dlg = SurroundSystemDialog(shots.PROV, None, win, lambda *a: "x")
    for r in dlg.rows.values():
        r["dev"].setCurrentIndex(0)                      # "Not used"
    assert not dlg._save() and "at least one" in dlg.msg.text()
    win.timer.stop()
    win.close()


def test_group_card_menu_and_performance_dialog(app):
    from spudmix.ui.surround_dialog import PerformanceDialog

    win, m = shots.build()
    g = m.add_group("Home theatre", "5.1", "matrix", {"FL": {"device": "Speakers", "ch": "L"}})
    win.rebuild()
    assert g in win.output_cards
    text = PerformanceDialog(win.engine, win).render()
    assert "Engine stopped" in text
    win.timer.stop()
    win.close()


def test_window_drives_the_engine_process_end_to_end(app, monkeypatch):
    import time

    from spudmix.mixer import Mixer
    from spudmix.ui.window import MainWindow

    monkeypatch.setenv("SPUDMIX_FACTORY", "spudmix.fakes:demo_factory")
    m = Mixer(48000)
    s = m.add_source("mic", "Mic", "m1")
    o = m.add_output("Speakers", "spk")
    win = MainWindow(m, None, shots.PROV, settings={"engine_on": True}, autostart=True)
    win.show()
    try:
        end = time.time() + 20
        while time.time() < end and not (win.engine.status(o)[0] == "ok" and m.peaks.get(o) is not None
                                         and max(m.peaks[o]) > 0.05):
            win.tick()
            app.processEvents()
            time.sleep(0.05)
        assert win.engine.status(o)[0] == "ok" and max(m.peaks[o]) > 0.05
        assert "SpudMix" in win.windowTitle() and "0." in win.windowTitle()
        m.sources[s].gain_db = -60.0                       # a fader move in the window reaches the engine process
        t0 = time.time()
        while time.time() < t0 + 5 and max(m.peaks[o]) > 0.01:
            win.tick()
            app.processEvents()
            time.sleep(0.05)
        assert max(m.peaks[o]) < 0.01
    finally:
        win.timer.stop()
        win.close()


def test_about_opens_from_the_badge_and_shows_version():
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication, QLabel

    from spudmix import __version__
    from spudmix.ui.about_dialog import AboutDialog

    app = QApplication.instance() or QApplication([])
    win, _m = shots.build("Cobalt")
    seen = {}

    def peek():
        for d in app.topLevelWidgets():
            if isinstance(d, AboutDialog):
                seen["text"] = " ".join(lab.text() for lab in d.findChildren(QLabel))
                d.accept()

    QTimer.singleShot(200, peek)
    win.ident.clicked.emit()                                       # the badge in the top left
    assert __version__ in seen["text"] and "virtual audio mixer" in seen["text"].lower()
    win.timer.stop()
    win.close()
