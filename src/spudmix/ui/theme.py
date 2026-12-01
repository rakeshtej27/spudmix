"""Colour palette and global stylesheet (dark glass look, single neon accent)."""
BG = "#050607"
TEXT = "#eef2ef"
MUTED = "#8a938f"
ACCENT = "#5af23c"
ACCENT_RGB = (90, 242, 60)
RED = "#ff5c52"
AMBER = "#f2c14e"

QSS = f"""
* {{ font-family: "Segoe UI Variable Display", "Segoe UI", "Inter", "SF Pro Display", "Helvetica Neue", sans-serif;
    font-size: 12px; color: {TEXT}; }}
QMainWindow, QDialog {{ background: {BG}; }}
QLabel {{ background: transparent; }}
QLabel#title {{ font-size: 14px; font-weight: 600; }}
QLabel#sub {{ color: {MUTED}; font-size: 10px; }}
QLabel#section {{ color: {MUTED}; font-size: 10px; font-weight: 600; }}
QLabel#readout {{ color: {MUTED}; font-size: 11px; }}
QLabel#app {{ font-size: 16px; font-weight: 700; }}
QLabel#status {{ color: {MUTED}; font-size: 11px; }}
QLabel#status[running="true"] {{ color: {ACCENT}; }}
QPushButton[chip="true"] {{ background: rgba(255,255,255,14); border: 1px solid rgba(255,255,255,26); border-radius: 10px;
    color: {MUTED}; font-size: 11px; font-weight: 600; padding: 3px 0; min-height: 20px; }}
QPushButton[chip="true"]:hover {{ border-color: rgba(255,255,255,70); color: {TEXT}; }}
QPushButton[kind="mute"]:checked {{ background: rgba(255,92,82,55); border-color: {RED}; color: #ff9d96; }}
QPushButton[kind="solo"]:checked {{ background: rgba(242,193,78,55); border-color: {AMBER}; color: #ffd978; }}
QPushButton[kind="mono"]:checked {{ background: rgba(255,255,255,45); border-color: rgba(255,255,255,120); color: {TEXT}; }}
QPushButton[kind="route"]:checked {{ background: rgba(90,242,60,48); border-color: {ACCENT}; color: {ACCENT}; }}
QComboBox {{ background: rgba(255,255,255,14); border: 1px solid rgba(255,255,255,30); border-radius: 14px;
    padding: 6px 12px; min-width: 260px; }}
QComboBox QAbstractItemView {{ background: #0d100f; border: 1px solid rgba(255,255,255,30);
    selection-background-color: rgba(90,242,60,48); outline: 0; }}
QDialogButtonBox QPushButton {{ background: rgba(255,255,255,14); border: 1px solid rgba(255,255,255,30);
    border-radius: 15px; padding: 8px 22px; min-width: 64px; }}
QDialogButtonBox QPushButton:hover {{ border-color: rgba(255,255,255,80); }}
QDialogButtonBox QPushButton:default {{ background: rgba(90,242,60,48); border-color: {ACCENT}; color: {ACCENT};
    font-weight: 700; }}
QScrollArea {{ border: none; background: transparent; }}
QWidget#host {{ background: transparent; }}
QScrollBar:horizontal {{ height: 8px; background: transparent; }}
QScrollBar::handle:horizontal {{ background: rgba(255,255,255,40); border-radius: 4px; min-width: 40px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QToolTip {{ background: #0d100f; border: 1px solid rgba(255,255,255,30); color: {TEXT}; padding: 4px; }}
"""
