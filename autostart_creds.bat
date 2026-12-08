@echo off
chcp 65001 > nul
cd /d "%~dp0"
rem Show whether Hero login info is saved (lengths only)
python autostart.py creds
pause
