@echo off
chcp 65001 > nul
cd /d "%~dp0"
rem Delete messages this bot sent to Slack (1=sim/test only, 2=all). README 10
python slack_clear.py %*
pause
