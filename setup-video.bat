@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    py -3.11 -m venv .venv
    if errorlevel 1 goto failed
)
".venv\Scripts\python.exe" -m pip install -r requirements-video.txt
if errorlevel 1 goto failed
type nul > ".venv\intersection-ready-v1"
echo Video dependencies installed. Start with start.bat. YOLO11 weights download on first use.
pause
exit /b 0
:failed
echo Video setup failed. Follow README.md for manual installation.
pause
exit /b 1

