"""The About window: what SpudMix is, what it does and how to use it."""
from __future__ import annotations

import os
import tempfile
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QFrame, QHBoxLayout, QLabel, QScrollArea, QVBoxLayout, QWidget

from .. import __version__, config
from .icon import app_icon
from .scale import px
from .widgets import PillButton

WHAT = ("SpudMix is a free, open-source virtual audio mixer for Windows. It sits between your apps and your speakers: "
        "you decide which sound plays where, how loud, and with what EQ, all live and without breaking the audio.")

DOES = (
    ("Mix everything", "Microphones, whole-system audio, and individual apps such as Spotify, Discord or a browser, "
                       "each on its own channel strip with fader, pan, mute, solo and a 10-band EQ."),
    ("Route anywhere", "Send any input to any speakers, headphones or Bluetooth device, as many at once as you like. "
                       "Routing gives every app its own level and left/right choice per output."),
    ("Only what you allow", "While the engine runs, the original Windows sound is silenced and your output devices "
                            "are held at 100%, so only the mix you build is heard and faders mean what they say."),
    ("Surround and quality", "Up to 384 kHz and 32-bit float, stereo to 7.1, and custom surround systems built "
                             "from several separate speakers, each with its own delay and level."),
    ("Stays smooth", "The audio engine runs in its own process, so nothing in the window can cause crackle or delay."),
)

START = ("Press Add input and pick a microphone, system audio or an app.",
         "Press Add output and pick where it should play.",
         "Turn the Engine switch on. Use Routing to decide which app plays on which output.")

GOOD = ("Streaming on Discord or OBS: share a single window (with its audio) rather than your whole screen, "
        "otherwise the stream can hear the app and SpudMix's copy of it. The Windows sound option "
        "\"Keep streams from hearing the original app too\" helps when that is not possible.",
        "To silence the original sound completely, set your Windows default device to one SpudMix does not "
        "play to (a monitor's HDMI output works well), and send SpudMix's outputs to your real speakers.",
        "Your own background and colours: gear menu, Look.")


def _section(title: str) -> QLabel:
    lab = QLabel(title.upper())
    lab.setObjectName("sub")
    return lab


def _text(text: str, muted: bool = True) -> QLabel:
    lab = QLabel(text)
    lab.setWordWrap(True)
    lab.setTextFormat(Qt.TextFormat.PlainText)
    if muted:
        lab.setObjectName("hint")
    return lab


class AboutDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("About SpudMix")
        self.setModal(True)
        self.setMinimumSize(px(560), px(520))
        self.resize(px(640), px(720))
        root = QVBoxLayout(self)
        root.setContentsMargins(px(26), px(24), px(26), px(20))
        root.setSpacing(px(14))

        head = QHBoxLayout()
        head.setSpacing(px(14))
        logo = QLabel()
        logo.setPixmap(app_icon().pixmap(px(64), px(64)))
        head.addWidget(logo)
        names = QVBoxLayout()
        names.setSpacing(0)
        title = QLabel("SpudMix")
        title.setObjectName("title")
        title.setStyleSheet(f"font-size: {px(26)}px; font-weight: 700;")
        names.addWidget(title)
        names.addWidget(_text(f"Virtual audio mixer  ·  version {__version__}"))
        head.addLayout(names)
        head.addStretch()
        root.addLayout(head)
        root.addWidget(_text(WHAT, muted=False))

        body = QWidget()
        col = QVBoxLayout(body)
        col.setContentsMargins(0, 0, px(8), 0)
        col.setSpacing(px(8))
        col.addWidget(_section("What it does"))
        for head_text, detail in DOES:
            row = QLabel(f"<b>{head_text}</b><br><span style='color:#9aa7b8'>{detail}</span>")
            row.setWordWrap(True)
            row.setTextFormat(Qt.TextFormat.RichText)
            col.addWidget(row)
        col.addSpacing(px(6))
        col.addWidget(_section("Quick start"))
        for i, step in enumerate(START, 1):
            col.addWidget(_text(f"{i}.  {step}", muted=False))
        col.addSpacing(px(6))
        col.addWidget(_section("Good to know"))
        for note in GOOD:
            col.addWidget(_text(note))
        col.addSpacing(px(6))
        col.addWidget(_section("Your files"))
        col.addWidget(_text(f"Settings: {config.config_path()}\nCrash log: {crash_log_path()}"))
        col.addStretch()

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidget(body)
        scroll.setStyleSheet("QScrollArea, QScrollArea > QWidget > QWidget { background: transparent; }")
        scroll.viewport().setAutoFillBackground(False)
        body.setAutoFillBackground(False)
        root.addWidget(scroll, 1)

        row = QHBoxLayout()
        row.addWidget(_text("Free and open source (MIT licence). Made by one person who wanted a better mixer."))
        row.addStretch()
        done = PillButton("Done")
        done.setObjectName("primary")
        done.clicked.connect(self.accept)
        done.setDefault(True)
        row.addWidget(done)
        root.addLayout(row)


def crash_log_path() -> Path:
    return Path(os.environ.get("LOCALAPPDATA") or tempfile.gettempdir()) / "SpudMix" / "crash.log"
