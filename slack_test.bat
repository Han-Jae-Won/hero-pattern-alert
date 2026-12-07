@echo off
chcp 65001 > nul
cd /d "%~dp0"
python slack_notify.py %*
pause
