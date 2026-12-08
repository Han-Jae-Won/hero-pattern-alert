@echo off
chcp 65001 > nul
cd /d "%~dp0"
rem 1 = code box in chart, 2 = screen number box at top of Hero (menu is in calibrate.py)
python calibrate.py %*
pause
