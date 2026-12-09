@echo off
chcp 65001 > nul
cd /d "%~dp0"
rem Run on the host (real) PC. Remote control panel for the alert program inside the VM.
set PYTHONIOENCODING=utf-8
set "PYW="
for /f "delims=" %%p in ('python -c "import sys,os;print(os.path.join(os.path.dirname(sys.executable),'pythonw.exe'))"') do set "PYW=%%p"
if defined PYW if exist "%PYW%" (
  start "" "%PYW%" remote_gui.py
  exit /b
)
python remote_gui.py
if errorlevel 1 pause
