"""Colourways and the scalable global stylesheet (liquid glass over a deep, colourful base).

Every colour that changes between colourways lives in module-level names (ACCENT, ACCENT_RGB, ACCENT2_RGB, BASE...).
`set_palette()` swaps them; the custom-painted widgets read them at paint time, so a change shows up at once.
"""
from .scale import scale

# A look is a scene to sit on plus one calm accent. base = three dark colours used for dialogs and fallbacks.
PALETTES: dict[str, dict] = {
    "Cobalt": {"scene": "beams", "tones": [(18, 64, 255), (52, 132, 255), (140, 205, 255)], "seed": 3,
               "a": (120, 178, 255), "b": (150, 200, 255), "base": ((2, 5, 16), (4, 10, 34), (3, 7, 22))},
    "Ember": {"scene": "beams", "tones": [(255, 84, 24), (255, 148, 52), (255, 212, 130)], "seed": 11, "angle": -28,
              "a": (255, 176, 104), "b": (255, 200, 140), "base": ((14, 5, 3), (28, 10, 6), (16, 6, 4))},
    "Graphite": {"scene": "beams", "tones": [(110, 120, 150), (170, 182, 210), (232, 238, 252)], "seed": 5, "angle": -38,
                 "a": (226, 233, 250), "b": (190, 202, 228), "base": ((6, 7, 10), (16, 18, 24), (8, 9, 13))},
    "Meadow": {"scene": "bokeh", "blades": True, "tones": [(12, 48, 26), (62, 112, 48), (140, 184, 98)], "seed": 21,
               "highlight": (225, 240, 200), "lights": [(0.72, 0.3, 0.28, 70), (0.2, 0.7, 0.3, 40)],
               "a": (190, 230, 150), "b": (160, 210, 130), "base": ((20, 44, 24), (44, 82, 44), (24, 52, 30))},
    "Blush": {"scene": "bokeh", "tones": [(110, 44, 52), (214, 128, 122), (255, 218, 206)], "seed": 9,
              "highlight": (255, 236, 228), "lights": [(0.66, 0.34, 0.22, 90), (0.25, 0.8, 0.2, 50)],
              "a": (255, 190, 176), "b": (240, 170, 160), "base": ((26, 10, 12), (52, 22, 26), (30, 12, 14))},
    "Dusk": {"scene": "bokeh", "tones": [(58, 30, 116), (190, 92, 140), (255, 174, 112)], "seed": 14,
             "highlight": (255, 214, 190), "lights": [(0.3, 0.3, 0.26, 70), (0.8, 0.75, 0.24, 60)],
             "a": (255, 192, 146), "b": (230, 160, 190), "base": ((14, 8, 30), (36, 18, 62), (18, 10, 36))},
}
DEFAULT_PALETTE = "Cobalt"

NAME = DEFAULT_PALETTE
ACCENT_RGB = PALETTES[NAME]["a"]
ACCENT2_RGB = PALETTES[NAME]["b"]
BASE = PALETTES[NAME]["base"]
BG = "#06121a"
ACCENT = "#68ffc8"
ACCENT2 = "#54a0ff"
TEXT = "#f4f6fb"
MUTED = "#9aa7b8"
RED = "#ff6b6b"
AMBER = "#ffcf66"


def _hex(rgb) -> str:
    return "#{:02x}{:02x}{:02x}".format(*rgb)


def rgba(rgb, a: int) -> str:
    return f"rgba({rgb[0]},{rgb[1]},{rgb[2]},{a})"


def set_palette(name: str) -> str:
    """Switch colourway; unknown names fall back to the default. Returns the name that is now active."""
    global NAME, ACCENT_RGB, ACCENT2_RGB, BASE, BG, ACCENT, ACCENT2
    if name not in PALETTES:
        name = DEFAULT_PALETTE
    pal = PALETTES[name]
    NAME, ACCENT_RGB, ACCENT2_RGB, BASE = name, pal["a"], pal["b"], pal["base"]
    ACCENT, ACCENT2, BG = _hex(ACCENT_RGB), _hex(ACCENT2_RGB), _hex(BASE[1])
    return name


def qss() -> str:
    s = scale.px
    f = scale.factor
    glass = "qlineargradient(x1:0,y1:0,x2:0,y2:1,stop:0 rgba(255,255,255,40),stop:1 rgba(255,255,255,14))"
    glass_hi = "qlineargradient(x1:0,y1:0,x2:0,y2:1,stop:0 rgba(255,255,255,62),stop:1 rgba(255,255,255,26))"
    lit = "qlineargradient(x1:0,y1:0,x2:0,y2:1,stop:0 rgba(255,255,255,120),stop:1 rgba(255,255,255,64))"
    lit_hi = "qlineargradient(x1:0,y1:0,x2:0,y2:1,stop:0 rgba(255,255,255,150),stop:1 rgba(255,255,255,90))"
    dialog = (f"qlineargradient(x1:0,y1:0,x2:1,y2:1,stop:0 {_hex(BASE[0])},stop:0.55 {_hex(BASE[1])},"
              f"stop:1 {_hex(BASE[2])})")
    menu_bg = _hex(tuple(int(c * 0.55 + 6) for c in BASE[1]))
    rim = "rgba(255,255,255,70)"
    return f"""
* {{ font-family: "Segoe UI Variable Display", "Segoe UI", "Inter", "SF Pro Display", "Helvetica Neue", sans-serif;
    font-size: {max(9, round(12 * f))}px; color: {TEXT}; }}
QMainWindow {{ background: {_hex(BASE[0])}; }}
QDialog {{ background: {dialog}; }}
QLabel {{ background: transparent; }}
QLabel#title {{ font-size: {max(10, round(14 * f))}px; font-weight: 600; }}
QLabel#sub {{ color: {MUTED}; font-size: {max(8, round(10.5 * f))}px; }}
QLabel#section {{ color: rgba(255,255,255,170); font-size: {max(8, round(10 * f))}px; font-weight: 700; }}
QLabel#readout {{ color: {MUTED}; font-size: {max(9, round(11 * f))}px; }}
QLabel#app {{ font-size: {max(11, round(18 * f))}px; font-weight: 700; }}
QLabel#hint {{ color: {MUTED}; font-size: {max(9, round(11.5 * f))}px; }}
QLabel#big {{ font-size: {max(12, round(19 * f))}px; font-weight: 600; }}
QPushButton[chip="true"] {{ background: {glass}; border: 1px solid rgba(255,255,255,40); border-top-color: {rim};
    border-radius: {s(11)}px; color: {MUTED}; font-size: {max(9, round(11 * f))}px; font-weight: 600;
    padding: {s(3)}px {s(7)}px; min-height: {s(18)}px; }}
QPushButton[chip="true"]:hover {{ background: {glass_hi}; border-color: rgba(255,255,255,110); color: {TEXT}; }}
QPushButton[chip="true"]:pressed {{ background: rgba(255,255,255,24); }}
QPushButton[kind="mute"]:checked {{ background: qlineargradient(x1:0,y1:0,x2:0,y2:1,stop:0 rgba(255,107,107,120),
    stop:1 rgba(255,107,107,50)); border-color: {RED}; color: #ffd0d0; }}
QPushButton[kind="solo"]:checked {{ background: qlineargradient(x1:0,y1:0,x2:0,y2:1,stop:0 rgba(255,207,102,120),
    stop:1 rgba(255,207,102,50)); border-color: {AMBER}; color: #fff0c8; }}
QPushButton[kind="toggle"]:checked {{ background: {glass_hi}; border-color: rgba(255,255,255,150); color: {TEXT}; }}
QPushButton[kind="route"]:checked {{ background: {lit}; border-color: rgba(255,255,255,190); color: #ffffff; }}
QPushButton[kind="route"]:checked:hover {{ background: {lit_hi}; }}
QPushButton[kind="tab"] {{ border-radius: {s(15)}px; padding: {s(7)}px {s(16)}px; font-size: {max(10, round(12 * f))}px; }}
QPushButton[kind="tab"]:checked {{ background: {lit}; border-color: rgba(255,255,255,190); color: #ffffff; }}
QPushButton#primary {{ background: rgba(255,255,255,236); border: 1px solid rgba(255,255,255,255); border-radius: {s(17)}px;
    color: #0b1020; font-weight: 700; padding: {s(8)}px {s(26)}px; }}
QPushButton#primary:hover {{ background: #ffffff; }}
QPushButton#primary:disabled {{ background: rgba(255,255,255,12); border-color: rgba(255,255,255,24); color: {MUTED}; }}
QPushButton#ghost {{ background: {glass}; border: 1px solid rgba(255,255,255,44); border-top-color: {rim};
    border-radius: {s(17)}px; padding: {s(8)}px {s(20)}px; }}
QPushButton#ghost:hover {{ background: {glass_hi}; border-color: rgba(255,255,255,120); }}
QComboBox {{ background: {glass}; border: 1px solid rgba(255,255,255,44); border-top-color: {rim};
    border-radius: {s(14)}px; padding: {s(5)}px {s(12)}px; min-width: {s(150)}px; }}
QComboBox::drop-down {{ border: none; width: {s(22)}px; }}
QLineEdit, QSpinBox, QDoubleSpinBox {{ min-width: {s(70)}px; background: rgba(0,0,0,70);
    border: 1px solid rgba(255,255,255,40); border-radius: {s(14)}px; padding: {s(5)}px {s(10)}px;
    selection-background-color: rgba(255,255,255,70); }}
QSpinBox::up-button, QSpinBox::down-button, QDoubleSpinBox::up-button, QDoubleSpinBox::down-button {{ width: 0; }}
QPlainTextEdit {{ background: rgba(0,0,0,80); border: 1px solid rgba(255,255,255,30); border-radius: {s(12)}px;
    padding: {s(8)}px; font-family: Consolas, "Cascadia Mono", monospace; }}
QComboBox QAbstractItemView {{ background: {menu_bg}; border: 1px solid rgba(255,255,255,50);
    selection-background-color: rgba(255,255,255,40); outline: 0; }}
QListWidget {{ background: transparent; border: none; outline: 0; }}
QListWidget::item {{ background: {glass}; border: 1px solid rgba(255,255,255,26); border-top-color: rgba(255,255,255,56);
    border-radius: {s(16)}px; padding: {s(8)}px {s(10)}px; margin: {s(3)}px 0; }}
QListWidget::item:hover {{ background: {glass_hi}; }}
QListWidget::item:selected {{ background: {lit}; border-color: rgba(255,255,255,190); color: {TEXT}; }}
QMenu {{ background: {menu_bg}; border: 1px solid rgba(255,255,255,56); border-radius: {s(14)}px; padding: {s(6)}px; }}
QMenu::item {{ padding: {s(7)}px {s(22)}px {s(7)}px {s(14)}px; border-radius: {s(9)}px; }}
QMenu::item:selected {{ background: rgba(255,255,255,36); }}
QMenu::separator {{ height: 1px; background: rgba(255,255,255,30); margin: {s(5)}px {s(8)}px; }}
QMenu::section {{ color: {MUTED}; padding: {s(5)}px {s(14)}px; font-size: {max(8, round(10 * f))}px; }}
QScrollArea {{ border: none; background: transparent; }}
QWidget#host {{ background: transparent; }}
QScrollBar:horizontal {{ height: {s(8)}px; background: transparent; margin: 0 {s(4)}px; }}
QScrollBar::handle:horizontal {{ background: rgba(255,255,255,70); border-radius: {s(4)}px; min-width: {s(40)}px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar:vertical {{ width: {s(8)}px; background: transparent; }}
QScrollBar::handle:vertical {{ background: rgba(255,255,255,70); border-radius: {s(4)}px; min-height: {s(40)}px; }}
QSlider::groove:horizontal {{ height: {s(6)}px; background: rgba(0,0,0,90); border: 1px solid rgba(255,255,255,26);
    border-radius: {s(3)}px; }}
QSlider::sub-page:horizontal {{ background: rgba(255,255,255,210); border-radius: {s(3)}px; }}
QSlider::handle:horizontal {{ width: {s(14)}px; height: {s(14)}px; margin: -{s(5)}px 0; border-radius: {s(8)}px;
    background: #ffffff;
    border: 1px solid rgba(255,255,255,200); }}
QToolTip {{ background: {menu_bg}; border: 1px solid rgba(255,255,255,56); color: {TEXT}; padding: {s(5)}px; }}
"""


set_palette(DEFAULT_PALETTE)
