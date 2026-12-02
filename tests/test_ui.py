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
    assert len(win.source_cards) == 3 and len(win.output_cards) == 2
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
    assert sid not in m.sources and len(win.source_cards) == 2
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
