@echo off
chcp 65001 > nul
cd /d "%~dp0"
rem Whole flow test at any time (README 7-3). Run as administrator.
rem e.g. full_test.bat / --check / --at 16:30 / --max 5 / --no-send
python full_test.py %*
pause
