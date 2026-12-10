@echo off
chcp 65001 > nul
cd /d "%~dp0"
rem "gui.bat start" (alert_start.sh / alert_start.bat): the panel starts the alert right away (same as F5).
if /i "%~1"=="start" echo start> "%~dp0gui_start.flag"
rem Control panel (GUI) for start/stop, tests, settings and logs. Runs as administrator:
rem uses task HeroPatternGUI when registered (no UAC prompt), otherwise one UAC prompt.
net session >nul 2>&1
if not errorlevel 1 goto run
schtasks /Query /TN "HeroPatternGUI" >nul 2>&1
if errorlevel 1 goto uac
schtasks /Run /TN "HeroPatternGUI" >nul 2>&1
if errorlevel 1 goto uac
exit /b
:uac
powershell -NoProfile -WindowStyle Hidden -Command "Start-Process -FilePath '%~f0' -Verb RunAs"
exit /b
:run
rem Use the same python as install.bat (python on PATH) so the libraries are there.
set HERO_GUI_BAT=1
set PYTHONIOENCODING=utf-8
set "PYW="
for /f "delims=" %%p in ('python -c "import sys,os;print(os.path.join(os.path.dirname(sys.executable),'pythonw.exe'))"') do set "PYW=%%p"
if defined PYW if exist "%PYW%" (
  start "" "%PYW%" gui.py
  exit /b
)
python gui.py
if errorlevel 1 pause
