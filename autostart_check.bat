@echo off
chcp 65001 > nul
cd /d "%~dp0"
rem 영웅문 접속 점검: 안 떠 있거나 끊겼으면 다시 실행·로그인, 알림이 안 돌고 있으면 시작
python autostart.py check
