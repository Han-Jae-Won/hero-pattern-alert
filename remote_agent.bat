@echo off
chcp 65001 > nul
cd /d "%~dp0"
rem Run inside the VM. Remote agent for remote_gui.py on the host PC. Needs admin (Hero runs as admin).
net session >nul 2>&1
if not errorlevel 1 goto run
schtasks /Query /TN "HeroPatternRemote" >nul 2>&1
if errorlevel 1 goto uac
schtasks /Run /TN "HeroPatternRemote" >nul 2>&1
if errorlevel 1 goto uac
exit /b
:uac
powershell -NoProfile -Command "Start-Process -FilePath '%~f0' -Verb RunAs"
exit /b
:run
set PYTHONIOENCODING=utf-8
title HeroPatternRemote
python remote_agent.py %*
pause
