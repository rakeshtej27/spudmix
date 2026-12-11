"""'Add an input' / 'Add an output' dialog. Plain lists, no jargon, no duplicate device entries."""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

from PySide6.QtCore import QRectF, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import (
    QButtonGroup,
    QDialog,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from .. import devices
from . import theme
from .icons import draw_glyph, kind_glyph
from .scale import px, scale
from .widgets import chip


@dataclass
class Providers:
    """Where the dialog gets its lists from (injectable so tests and screenshots don't need real audio)."""

    inputs: Callable[[], list] = field(default=lambda: devices.list_devices("in"))
    outputs: Callable[[], list] = field(default=lambda: devices.list_devices("out"))
    apps: Callable[[], list] = field(default=devices.list_apps)
    apps_supported: Callable[[], bool] = field(default=devices.apps_supported)


def glyph_icon(name: str, color: str | None = None, size: int = 24) -> QIcon:
    s = px(size)
    color = color or theme.ACCENT
    pm = QPixmap(s * 2, s * 2)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    draw_glyph(p, name, QRectF(0, 0, s * 2, s * 2), QColor(color), 1.9)
    p.end()
    return QIcon(pm)


def _tags(d) -> str:
    bits = [d.detail] if d.detail else []
    if d.bluetooth:
        bits.append("Bluetooth · calls only, lower quality" if d.calls_only else "Bluetooth")
    return " · ".join(bits)


class _Row(QWidget):
    def __init__(self, glyph: str, title: str, sub: str, live: bool = False):
        super().__init__()
        lay = QHBoxLayout(self)
        lay.setContentsMargins(px(4), 0, px(4), 0)
        lay.setSpacing(px(12))
        icon = QLabel()
        icon.setPixmap(glyph_icon(glyph).pixmap(px(24), px(24)))
        lay.addWidget(icon)
        col = QVBoxLayout()
        col.setSpacing(0)
        t = QLabel(title)
        t.setObjectName("title")
        s = QLabel(sub)
        s.setObjectName("sub")
        col.addWidget(t)
        col.addWidget(s)
        lay.addLayout(col, 1)
        if live:
            dot = QLabel("● Playing")
            dot.setStyleSheet(f"color: {theme.ACCENT};")
            lay.addWidget(dot)
        for w in self.findChildren(QLabel):
            w.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)


class PickerDialog(QDialog):
    TABS = (("apps", "Apps"), ("mic", "Microphones"), ("system", "System audio"))

    def __init__(self, mode: str, providers: Providers | None = None, parent=None, replace: bool = False,
                 used: dict | None = None):
        super().__init__(parent)
        self.mode, self.p = mode, providers or Providers()
        self.used = used or {}                  # things already on the mixer are not offered a second time
        self.spec: dict | None = None
        self.setWindowTitle("Add an input" if mode == "input" else "Choose an output")
        self.setModal(True)
        self.resize(px(540), px(560))
        root = QVBoxLayout(self)
        root.setContentsMargins(px(22), px(20), px(22), px(18))
        root.setSpacing(px(12))
        title = QLabel(self.windowTitle() if not replace else "Choose a different device")
        title.setObjectName("big")
        root.addWidget(title)
        self.hint = QLabel()
        self.hint.setObjectName("hint")
        self.hint.setWordWrap(True)
        root.addWidget(self.hint)

        self.tab = "apps" if mode == "input" else "out"
        if mode == "input":
            bar = QHBoxLayout()
            bar.setSpacing(px(8))
            group = QButtonGroup(self)
            self.buttons = {}
            for key, text in self.TABS:
                b = chip(text, "tab", key == self.tab)
                group.addButton(b)
                b.clicked.connect(lambda _=False, k=key: self._switch(k))
                bar.addWidget(b)
                self.buttons[key] = b
            bar.addStretch()
            root.addLayout(bar)
        self.list = QListWidget()
        self.list.setSpacing(0)
        self.list.itemDoubleClicked.connect(lambda _: self.accept())
        self.list.itemSelectionChanged.connect(self._selection)
        root.addWidget(self.list, 1)

        row = QHBoxLayout()
        row.addStretch()
        cancel = QPushButton("Cancel")
        cancel.setObjectName("ghost")
        cancel.clicked.connect(self.reject)
        self.ok = QPushButton("Add input" if mode == "input" else "Use this device")
        self.ok.setObjectName("primary")
        self.ok.setEnabled(False)
        self.ok.clicked.connect(self.accept)
        row.addWidget(cancel)
        row.addWidget(self.ok)
        root.addLayout(row)

        self.timer = QTimer(self, interval=1500)
        self.timer.timeout.connect(self._poll)
        self._switch(self.tab)

    # ---- content ----------------------------------------------------------------------------------
    def _switch(self, key: str) -> None:
        self.tab = key
        self.timer.stop()
        self._fill()
        if key == "apps":
            self.timer.start()

    def _poll(self) -> None:
        if self.tab == "apps":
            self._fill(keep=True)

    def _add(self, glyph: str, title: str, sub: str, data: dict, live: bool = False) -> None:
        item = QListWidgetItem()
        item.setData(Qt.ItemDataRole.UserRole, data)
        row = _Row(glyph, title, sub, live)
        item.setSizeHint(row.sizeHint() + QSize(0, px(22)))
        self.list.addItem(item)
        self.list.setItemWidget(item, row)

    def _fill(self, keep: bool = False) -> None:
        current = self._current_key() if keep else None
        self.list.blockSignals(True)
        self.list.clear()
        try:
            if self.tab == "apps":
                self._fill_apps()
            elif self.tab == "mic":
                self.hint.setText("Pick a microphone or any other recording device.")
                devs = self.p.inputs()
                names = devices.display_labels(devs)
                for d in devs:
                    if d.name in self.used.get("mic", ()):
                        continue
                    self._add("mic", names[d.name], _tags(d), {"kind": "mic", "name": names[d.name], "device": d.name})
            elif self.tab == "system":
                self.hint.setText("Capture everything your PC plays through a device: music, games, video calls.")
                devs = self.p.outputs()
                names = devices.display_labels(devs)
                for d in devs:
                    if d.name in self.used.get("system", ()):
                        continue
                    self._add(kind_glyph("system", d.label), f"Everything on {names[d.name]}", _tags(d),
                              {"kind": "system", "name": names[d.name], "device": d.name})
            else:
                self.hint.setText("Pick where the sound should play. Bluetooth speakers and headphones are listed too.")
                devs = self.p.outputs()
                names = devices.display_labels(devs)
                for d in devs:
                    if d.name in self.used.get("out", ()):
                        continue
                    self._add(kind_glyph("out", d.label), names[d.name], _tags(d),
                              {"name": names[d.name], "device": d.name})
        except Exception as e:
            self.hint.setText(f"Couldn't read your audio devices: {e}")
        self.list.blockSignals(False)
        if self.list.count() == 0 and not self.hint.text().startswith("Couldn't"):
            self.hint.setText(self.hint.text() + "  (nothing found)")
        self._restore(current)
        self._selection()

    def _fill_apps(self) -> None:
        if not self.p.apps_supported():
            self.hint.setText("Capturing a single app needs Windows 10 (version 2004 or newer) or Windows 11.")
            return
        apps = self.p.apps()
        self.hint.setText("Apps that are playing sound right now are at the top. Silent apps can be added too.")
        if not apps:
            self.hint.setText("No app is using audio yet. Start playing something and it will appear here.")
        for a in apps:
            if a.exe.lower() in self.used.get("app", ()):
                continue
            self._add("app", a.label, "Playing now" if a.playing else "Open, silent",
                      {"kind": "app", "name": a.label, "app": a.exe}, live=a.playing)

    def _current_key(self):
        it = self.list.currentItem()
        return it.data(Qt.ItemDataRole.UserRole) if it else None

    def _restore(self, data) -> None:
        if not data:
            return
        for i in range(self.list.count()):
            if self.list.item(i).data(Qt.ItemDataRole.UserRole) == data:
                self.list.setCurrentRow(i)
                return

    def _selection(self) -> None:
        self.ok.setEnabled(self.list.currentItem() is not None)

    def accept(self) -> None:
        it = self.list.currentItem()
        if it is None:
            return
        self.spec = dict(it.data(Qt.ItemDataRole.UserRole))
        self.timer.stop()
        super().accept()

    def done(self, r: int) -> None:
        self.timer.stop()
        super().done(r)


__all__ = ["PickerDialog", "Providers", "glyph_icon", "scale"]
