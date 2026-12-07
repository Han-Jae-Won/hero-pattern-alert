@echo off
chcp 65001 > nul
cd /d "%~dp0"
python condition_list.py %*
pause
