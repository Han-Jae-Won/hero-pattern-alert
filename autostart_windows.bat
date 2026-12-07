@echo off
chcp 65001 > nul
cd /d "%~dp0"
python autostart.py windows
pause
