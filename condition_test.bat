@echo off
chcp 65001 > nul
cd /d "%~dp0"
rem Hero runs as admin; clicks into it are blocked unless this also runs as admin (one UAC prompt)
net session >nul 2>&1
if errorlevel 1 (
  if "%~1"=="" (
    powershell -NoProfile -Command "Start-Process -FilePath '%~f0' -Verb RunAs"
  ) else (
    powershell -NoProfile -Command "Start-Process -FilePath '%~f0' -ArgumentList '%*' -Verb RunAs"
  )
  exit /b
)
python condition_list.py %*
pause
