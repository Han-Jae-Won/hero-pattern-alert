@echo off
chcp 65001 > nul
cd /d "%~dp0"
rem Try a login input method 1-4 (close Hero first). Run as administrator.
python autostart.py try %*
pause
