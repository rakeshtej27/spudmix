@echo off
setlocal
cd /d "%~dp0"
title Building SpudMix
echo ==============================================
echo   SpudMix - building dist\SpudMix.exe
echo ==============================================
echo.

REM ---- 1. find a real 64-bit Python 3.10-3.13 (the "py" launcher first; the Microsoft Store "python" shortcut doesn't count)
set "PY="
py -3.12-64 --version >nul 2>&1 && set "PY=py -3.12-64"
if not defined PY py -3.13-64 --version >nul 2>&1 && set "PY=py -3.13-64"
if not defined PY py -3.11-64 --version >nul 2>&1 && set "PY=py -3.11-64"
if not defined PY py -3.10-64 --version >nul 2>&1 && set "PY=py -3.10-64"
if not defined PY python --version >nul 2>&1 && set "PY=python"
if not defined PY goto :nopython

echo Using:
%PY% --version
%PY% -c "import struct,sys; ok = struct.calcsize('P')==8 and (3,10)<=sys.version_info[:2]<=(3,13); print('64-bit' if struct.calcsize('P')==8 else '32-bit'); sys.exit(0 if ok else 1)"
if errorlevel 1 goto :badpython

echo.
echo [1/4] Creating the build environment (first time takes a minute)...
if exist ".venv" if not exist ".venv\Scripts\python.exe" rmdir /s /q ".venv"
if not exist ".venv\Scripts\python.exe" %PY% -m venv .venv
if not exist ".venv\Scripts\python.exe" goto :novenv
set "VPY=%CD%\.venv\Scripts\python.exe"

echo.
echo [2/4] Installing SpudMix and its tools (needs internet)...
"%VPY%" -m pip install --upgrade pip
if errorlevel 1 goto :fail
"%VPY%" -m pip install -e ".[build]"
if errorlevel 1 goto :fail

echo.
echo [3/4] Building the exe (takes a few minutes, be patient)...
"%VPY%" -m PyInstaller --noconfirm --clean spudmix.spec
if errorlevel 1 goto :fail
if not exist "dist\SpudMix.exe" goto :fail

echo.
echo [4/4] Checking that the exe starts...
start "" /wait "dist\SpudMix.exe" --diagnose
if exist "%TEMP%\spudmix-diagnose.txt" type "%TEMP%\spudmix-diagnose.txt"
echo.
echo ==============================================
echo   DONE.  Your app is:  %CD%\dist\SpudMix.exe
echo ==============================================
explorer "%CD%\dist"
pause
exit /b 0

:nopython
echo Python was not found.
echo.
echo   1. Install Python 3.12 (64-bit) from https://www.python.org/downloads/windows/
echo   2. On the first installer screen, tick "Add python.exe to PATH".
echo   3. Run this file again.
echo.
echo (If you only have the Microsoft Store "python" shortcut, that is not enough.)
pause
exit /b 1

:badpython
echo.
echo This Python is not supported. SpudMix needs 64-bit Python 3.10 to 3.13.
echo Install Python 3.12 (64-bit) from python.org and run this again.
pause
exit /b 1

:novenv
echo.
echo Could not create the build environment (.venv). Read the error above.
echo Try: move this folder somewhere short like C:\spudmix (not OneDrive or a zip preview), then run again.
pause
exit /b 1

:fail
echo.
echo ==============================================
echo   BUILD FAILED. Scroll up and read the last red error.
echo   Common fixes: check your internet connection, delete the .venv folder and run again.
echo ==============================================
pause
exit /b 1
