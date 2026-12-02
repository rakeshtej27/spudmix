"""Palette and the scalable global stylesheet (dark glass, one neon accent)."""
from .scale import scale

BG = "#050607"
TEXT = "#eef2ef"
MUTED = "#8f9a95"
ACCENT = "#5af23c"
ACCENT_RGB = (90, 242, 60)
RED = "#ff5c52"
AMBER = "#f2c14e"


def qss() -> str:
    s = scale.px
    f = scale.factor
    return f"""
* {{ font-family: "Segoe UI Variable Display", "Segoe UI", "Inter", "SF Pro Display", "Helvetica Neue", sans-serif;
    font-size: {max(9, round(12 * f))}px; color: {TEXT}; }}
QMainWindow, QDialog {{ background: {BG}; }}
QLabel {{ background: transparent; }}
QLabel#title {{ font-size: {max(10, round(14 * f))}px; font-weight: 600; }}
QLabel#sub {{ color: {MUTED}; font-size: {max(8, round(10.5 * f))}px; }}
QLabel#section {{ color: {MUTED}; font-size: {max(8, round(10 * f))}px; font-weight: 600; }}
QLabel#readout {{ color: {MUTED}; font-size: {max(9, round(11 * f))}px; }}
QLabel#app {{ font-size: {max(11, round(17 * f))}px; font-weight: 700; }}
QLabel#hint {{ color: {MUTED}; font-size: {max(9, round(11.5 * f))}px; }}
QLabel#big {{ font-size: {max(12, round(18 * f))}px; font-weight: 600; }}
QPushButton[chip="true"] {{ background: rgba(255,255,255,14); border: 1px solid rgba(255,255,255,28); border-radius: {s(11)}px;
    color: {MUTED}; font-size: {max(9, round(11 * f))}px; font-weight: 600; padding: {s(3)}px {s(6)}px; min-height: {s(18)}px; }}
QPushButton[chip="true"]:hover {{ border-color: rgba(255,255,255,80); color: {TEXT}; }}
QPushButton[kind="mute"]:checked {{ background: rgba(255,92,82,60); border-color: {RED}; color: #ffa39c; }}
QPushButton[kind="solo"]:checked {{ background: rgba(242,193,78,60); border-color: {AMBER}; color: #ffdb83; }}
QPushButton[kind="toggle"]:checked {{ background: rgba(255,255,255,46); border-color: rgba(255,255,255,130); color: {TEXT}; }}
QPushButton[kind="route"]:checked {{ background: rgba(90,242,60,50); border-color: {ACCENT}; color: {ACCENT}; }}
QPushButton[kind="tab"] {{ border-radius: {s(15)}px; padding: {s(7)}px {s(16)}px; font-size: {max(10, round(12 * f))}px; }}
QPushButton[kind="tab"]:checked {{ background: rgba(90,242,60,50); border-color: {ACCENT}; color: {ACCENT}; }}
QPushButton#primary {{ background: rgba(90,242,60,60); border: 1px solid {ACCENT}; border-radius: {s(16)}px;
    color: {ACCENT}; font-weight: 700; padding: {s(8)}px {s(22)}px; }}
QPushButton#primary:hover {{ background: rgba(90,242,60,90); }}
QPushButton#primary:disabled {{ background: rgba(255,255,255,10); border-color: rgba(255,255,255,24); color: {MUTED}; }}
QPushButton#ghost {{ background: rgba(255,255,255,12); border: 1px solid rgba(255,255,255,30); border-radius: {s(16)}px;
    padding: {s(8)}px {s(18)}px; }}
QPushButton#ghost:hover {{ border-color: rgba(255,255,255,80); }}
QComboBox {{ background: rgba(255,255,255,14); border: 1px solid rgba(255,255,255,30); border-radius: {s(14)}px;
    padding: {s(5)}px {s(12)}px; min-width: {s(150)}px; }}
QLineEdit, QSpinBox, QDoubleSpinBox {{ min-width: {s(70)}px; background: rgba(255,255,255,14);
    border: 1px solid rgba(255,255,255,30); border-radius: {s(14)}px; padding: {s(5)}px {s(10)}px;
    selection-background-color: rgba(90,242,60,60); }}
QSpinBox::up-button, QSpinBox::down-button, QDoubleSpinBox::up-button, QDoubleSpinBox::down-button {{ width: 0; }}
QPlainTextEdit {{ background: rgba(255,255,255,10); border: 1px solid rgba(255,255,255,24); border-radius: {s(12)}px;
    padding: {s(8)}px; font-family: Consolas, "Cascadia Mono", monospace; }}
QComboBox QAbstractItemView {{ background: #0d100f; border: 1px solid rgba(255,255,255,30);
    selection-background-color: rgba(90,242,60,48); outline: 0; }}
QListWidget {{ background: transparent; border: none; outline: 0; }}
QListWidget::item {{ background: rgba(255,255,255,10); border: 1px solid rgba(255,255,255,18); border-radius: {s(14)}px;
    padding: {s(8)}px {s(10)}px; margin: {s(3)}px 0; }}
QListWidget::item:hover {{ background: rgba(255,255,255,20); }}
QListWidget::item:selected {{ background: rgba(90,242,60,45); border-color: {ACCENT}; color: {TEXT}; }}
QMenu {{ background: #0d100f; border: 1px solid rgba(255,255,255,34); border-radius: {s(12)}px; padding: {s(6)}px; }}
QMenu::item {{ padding: {s(7)}px {s(22)}px {s(7)}px {s(14)}px; border-radius: {s(8)}px; }}
QMenu::item:selected {{ background: rgba(90,242,60,45); }}
QMenu::separator {{ height: 1px; background: rgba(255,255,255,24); margin: {s(5)}px {s(8)}px; }}
QScrollArea {{ border: none; background: transparent; }}
QWidget#host {{ background: transparent; }}
QScrollBar:horizontal {{ height: {s(8)}px; background: transparent; margin: 0 {s(4)}px; }}
QScrollBar::handle:horizontal {{ background: rgba(255,255,255,46); border-radius: {s(4)}px; min-width: {s(40)}px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar:vertical {{ width: {s(8)}px; background: transparent; }}
QScrollBar::handle:vertical {{ background: rgba(255,255,255,46); border-radius: {s(4)}px; min-height: {s(40)}px; }}
QToolTip {{ background: #0d100f; border: 1px solid rgba(255,255,255,34); color: {TEXT}; padding: {s(5)}px; }}
"""
