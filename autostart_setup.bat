@echo off
chcp 65001 > nul
cd /d "%~dp0"
python -m pip install keyring pywinauto
python autostart.py setup
pause
