@echo off
chcp 65001 > nul
cd /d "%~dp0"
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
where pythonw >nul 2>&1
if errorlevel 1 (
  python gui.py
  if errorlevel 1 pause
  exit /b
)
start "" pythonw gui.py
