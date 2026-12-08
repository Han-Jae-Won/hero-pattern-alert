@echo off
chcp 65001 > nul
cd /d "%~dp0"
rem Cloud PC (Remote Desktop): keep the screen alive after closing the remote window (README 13-2).
rem Run as administrator inside the remote session: the connection drops and the session moves to the console.
net session > nul 2>&1
if errorlevel 1 (python msg.py need_admin & pause & exit /b 1)
for /f "skip=1 tokens=3" %%s in ('query user %USERNAME%') do (
  %windir%\System32\tscon.exe %%s /dest:console
)
