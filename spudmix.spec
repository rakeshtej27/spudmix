# PyInstaller spec: pyinstaller spudmix.spec
from PyInstaller.utils.hooks import collect_all

# proc-tap and PyAudioWPatch load their Windows parts lazily, so PyInstaller can't see them: bundle them whole.
_datas, _bins, _hidden = [], [], []
for _pkg in ("proctap", "pyaudiowpatch", "sounddevice", "_sounddevice_data"):
    try:
        d, b, h = collect_all(_pkg)
        _datas += d
        _bins += b
        _hidden += h
    except Exception as _e:  # not installed on this machine: the CI smoke test will catch it
        print(f"WARNING: could not collect {_pkg}: {_e}")
# The per-app capture library ships its Windows code as a compiled .pyd that only exists for the Python it was
# installed for. Add it explicitly and refuse to build an exe that lacks it.
import glob
import importlib.util
import os
import sys

_spec = importlib.util.find_spec("proctap")
if sys.platform == "win32":
    _pyd = glob.glob(os.path.join(os.path.dirname(_spec.origin), "_native*.pyd")) if _spec else []
    if not _pyd:
        raise SystemExit(
            "\nproc-tap has no compiled Windows part for this Python (%s, %d-bit).\n"
            "Use 64-bit Python 3.10-3.13 from python.org, delete the .venv folder and build again.\n"
            % (sys.version.split()[0], 64 if sys.maxsize > 2**32 else 32))
    _bins += [(f, "proctap") for f in _pyd]

a = Analysis(
    ["run_spudmix.py"],
    pathex=["src"],
    binaries=_bins,
    datas=_datas,
    hiddenimports=["sounddevice", "_sounddevice_data", "pyaudiowpatch", "proctap", "pycaw", "pycaw.pycaw", "comtypes",
                   "comtypes.client", "psutil", "spudmix.remote", "spudmix.fakes", "spudmix.backends",
                   "spudmix.engine", "proctap.backends.windows", "proctap._native", "scipy.signal"] + _hidden,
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
