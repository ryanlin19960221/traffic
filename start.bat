@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    py -3.11 -m venv .venv
    if errorlevel 1 goto failed
)
set "APP_PY=.venv\Scripts\python.exe"
if not exist ".venv\intersection-ready-v1" (
    "%APP_PY%" -m pip install -r requirements.txt
    if errorlevel 1 goto failed
    type nul > ".venv\intersection-ready-v1"
)
"%APP_PY%" -m streamlit run app.py --server.address 127.0.0.1 --browser.gatherUsageStats false
if errorlevel 1 goto failed
exit /b 0
:failed
echo Setup or launch failed. Install Python 3.11 and the Python launcher, then follow README.md.
pause
exit /b 1

