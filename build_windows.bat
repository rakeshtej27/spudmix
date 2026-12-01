@echo off
REM Local Windows build. Requires Python 3.10+ from python.org (includes Tkinter).
python -m venv .venv || exit /b 1
call .venv\Scripts\activate.bat
python -m pip install -U pip || exit /b 1
pip install -e .[dev] pyinstaller || exit /b 1
pyinstaller --noconfirm --clean spudmix.spec || exit /b 1
echo.
echo Built: dist\SpudMix.exe
