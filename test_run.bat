@echo off
chcp 65001 > nul
cd /d "%~dp0"
rem One test round after market close (README 7-2). e.g. test_run.bat --max 5 / --codes 006920 / --no-send
python test_run.py %*
pause
