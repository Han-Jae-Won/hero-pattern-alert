@echo off
chcp 65001 > nul
cd /d "%~dp0"
rem Morning check: relogin Hero if needed, start alert (see README 9-2)
python autostart.py check
