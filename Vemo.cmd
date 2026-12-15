@echo off
setlocal
cd /d "%~dp0"
set "PY=.venv\Scripts\python.exe"
if not exist "%PY%" (
    py -3.11 -m venv .venv
    if errorlevel 1 goto failed
)
"%PY%" -c "import struct,sys; assert sys.version_info[:2]==(3,11) and struct.calcsize('P')==8"
if errorlevel 1 goto failed
fc /b requirements-windows.lock .venv\installed.lock >nul 2>nul
if errorlevel 1 (
    "%PY%" -m pip install --only-binary=:all: --require-hashes -r requirements-windows.lock
    if errorlevel 1 goto failed
    "%PY%" -m pip check
    if errorlevel 1 goto failed
    copy /y requirements-windows.lock .venv\installed.lock >nul
)
"%PY%" app.py
if errorlevel 1 goto failed
exit /b 0
:failed
echo Setup or launch failed. Check Python 3.11 x64 and the messages above.
pause
exit /b 1
