"""Audio format and surround dialogs."""
from __future__ import annotations

import os
import sys

from PySide6.QtWidgets import QComboBox, QDialog, QHBoxLayout, QLabel, QPushButton, QVBoxLayout

from .. import devices
from ..dsp import LAYOUT_LABELS, LAYOUTS, UPMIX_MODES
from ..engine import LATENCY, RATES, Engine
from .glass import ToggleSwitch
from .scale import px

BIT_CHOICES = (("int16", "16-bit"), ("int24", "24-bit"), ("int32", "32-bit"), ("float32", "32-bit float"))
BUFFER_CHOICES = (("low", "Low delay (may crackle on busy PCs)"), ("balanced", "Balanced"),
                  ("safe", "Safe (best for Bluetooth, no crackle)"))


def _rate_text(r: int) -> str:
    return f"{r / 1000:g} kHz"


def _note(text: str) -> QLabel:
    lab = QLabel(text)
    lab.setObjectName("hint")
    lab.setWordWrap(True)
    return lab


def _row(label: str, widget) -> QHBoxLayout:
    row = QHBoxLayout()
    t = QLabel(label)
    t.setObjectName("title")
    row.addWidget(t, 1)
    row.addWidget(widget)
    return row


def _combo(items, current) -> QComboBox:
    box = QComboBox()
    for key, text in items:
        box.addItem(text, key)
    box.setCurrentIndex(max(0, box.findData(current)))
    box.setMinimumWidth(px(230))
    return box


class _Base(QDialog):
    def __init__(self, title: str, parent=None):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setModal(True)
        self.root = QVBoxLayout(self)
        self.root.setContentsMargins(px(24), px(22), px(24), px(18))
        self.root.setSpacing(px(14))
        head = QLabel(title)
        head.setObjectName("big")
        self.root.addWidget(head)
        self.setMinimumWidth(px(520))

    def buttons(self, ok_text: str) -> QPushButton:
        row = QHBoxLayout()
        row.addStretch()
        cancel = QPushButton("Cancel")
        cancel.setObjectName("ghost")
        cancel.clicked.connect(self.reject)
        ok = QPushButton(ok_text)
        ok.setObjectName("primary")
        ok.clicked.connect(self.accept)
        row.addWidget(cancel)
        row.addWidget(ok)
        self.root.addLayout(row)
        return ok


class FormatDialog(_Base):
    """Sample rate, bit depth, exclusive mode and buffer size. Applies to the whole mixer."""

    def __init__(self, engine: Engine, parent=None):
        super().__init__("Audio format", parent)
        self.engine = engine
        self.rate = _combo([(r, _rate_text(r)) for r in RATES], engine.mixer.fs)
        self.bits = _combo(BIT_CHOICES, engine.bits)
        self.buffer = _combo(BUFFER_CHOICES, engine.latency)
        self.exclusive = ToggleSwitch()
        self.exclusive.setChecked(engine.exclusive)
        self.root.addLayout(_row("Sample rate", self.rate))
        self.root.addLayout(_row("Bit depth", self.bits))
        self.root.addLayout(_row("Exclusive mode", self.exclusive))
        self.root.addLayout(_row("Buffer", self.buffer))
        self.warn = _note("")
        self.root.addWidget(self.warn)
        self.root.addWidget(_note(
            "SpudMix always mixes in 32-bit float at the sample rate you choose. Windows decides what a device runs "
            "at in normal (shared) mode, so rate and bit depth only reach the hardware unchanged with Exclusive mode "
            "on, which also stops other apps from using that device. If a device refuses the format, SpudMix falls "
            "back to shared mode."))
        for w in (self.rate, self.exclusive):
            sig = w.currentIndexChanged if isinstance(w, QComboBox) else w.toggled
            sig.connect(self._update)
        self._update()
        self.buttons("Apply").clicked.connect(self._apply)

    def _update(self, *_) -> None:
        rate = self.rate.currentData()
        self.bits.setEnabled(self.exclusive.isChecked())
        msg = ""
        if rate >= 176400:
            msg = "High rates use a lot of CPU and need a device that supports them. If it crackles, go back to 48 or 96 kHz."
        self.warn.setText(msg)

    def _apply(self) -> None:
        self.engine.bits = self.bits.currentData()
        self.engine.exclusive = self.exclusive.isChecked()
        self.engine.latency = self.buffer.currentData()
        self.engine.set_format(rate=self.rate.currentData())     # reopens every stream once


class SurroundDialog(_Base):
    """Speaker layout for one output, plus how the stereo mix fills the extra speakers."""

    def __init__(self, state, on_change, parent=None, max_channels: int | None = None):
        super().__init__(f"Surround sound · {state.name}", parent)
        self.state, self.on_change = state, on_change
        if max_channels is None:
            dev = None
            try:
                dev = devices.resolve(state.device, "out")
            except Exception:
                pass
            max_channels = dev.max_out if dev else 8
        self.max = max_channels
        self.layout = _combo([(k, v) for k, v in LAYOUT_LABELS.items()], state.layout)
        for i, key in enumerate(LAYOUTS):                       # grey out what the device doesn't offer
            if LAYOUTS[key] > self.max:
                item = self.layout.model().item(i)
                item.setEnabled(False)
                item.setText(f"{LAYOUT_LABELS[key]} (device offers {self.max} channels)")
        self.upmix = _combo(list(UPMIX_MODES.items()), state.upmix)
        self.root.addLayout(_row("Speakers", self.layout))
        self.root.addLayout(_row("Fill extra speakers", self.upmix))
        self.layout.currentIndexChanged.connect(self._update)
        self._update()
        self.root.addWidget(_note(
            "To get 5.1 or 7.1 out of a PC, the device must be set to that layout in Windows first "
            "(Sound settings > the device > Configure). Inputs are mixed in stereo; SpudMix spreads the mix over "
            "the extra speakers using the option above."))
        atmos = _note(
            "Dolby Atmos and Windows Sonic: SpudMix sends standard PCM surround. To hear it through Dolby Atmos for "
            "Headphones or Windows Sonic, turn spatial sound on for this device in Windows; choose 7.1 here so there "
            "is something to spatialise. Windows skips spatial sound in Exclusive mode. SpudMix cannot create or pass "
            "through native Atmos objects or Dolby bitstreams: that needs a Dolby licence.")
        self.root.addWidget(atmos)
        if sys.platform == "win32":
            open_btn = QPushButton("Open Windows sound settings")
            open_btn.setObjectName("ghost")
            open_btn.clicked.connect(lambda: os.startfile("ms-settings:sound"))  # type: ignore[attr-defined]
            self.root.addWidget(open_btn)
        self.buttons("Apply").clicked.connect(self._apply)

    def _update(self, *_) -> None:
        self.upmix.setEnabled(self.layout.currentData() != "stereo")

    def _apply(self) -> None:
        self.state.layout = self.layout.currentData()
        self.state.upmix = self.upmix.currentData()
        self.on_change()


__all__ = ["BUFFER_CHOICES", "FormatDialog", "LATENCY", "SurroundDialog"]
