@echo off
chcp 65001 > nul
cd /d "%~dp0"
rem 이 봇이 보낸 Slack 메시지 지우기 (1=시뮬 테스트만, 2=전부). 사람이 쓴 메시지는 못 지웁니다.
python slack_clear.py %*
pause
