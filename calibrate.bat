@echo off
chcp 65001 > nul
cd /d "%~dp0"
rem Hero runs as admin, so run calibrate as admin too (one UAC prompt). Menu is in calibrate.py
net session >nul 2>&1
if errorlevel 1 (
  if "%~1"=="" (
    powershell -NoProfile -Command "Start-Process -FilePath '%~f0' -Verb RunAs"
  ) else (
    powershell -NoProfile -Command "Start-Process -FilePath '%~f0' -ArgumentList '%*' -Verb RunAs"
  )
  exit /b
)
python calibrate.py %*
pause
