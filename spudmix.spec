# PyInstaller spec: pyinstaller spudmix.spec
a = Analysis(
    ["run_spudmix.py"],
    pathex=["src"],
    hiddenimports=["sounddevice", "_sounddevice_data", "pyaudiowpatch", "proctap", "pycaw", "pycaw.pycaw", "comtypes",
                   "comtypes.client", "psutil"],
    excludes=["tkinter", "PySide6.QtWebEngineCore", "PySide6.QtQml", "PySide6.QtQuick"],
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz, a.scripts, a.binaries, a.datas, [],
    name="SpudMix",
    icon="assets/spudmix.ico",
    console=False,
    upx=False,
)
