@echo off
chcp 65001 > nul
cd /d "%~dp0"
rem 디스코드 명령봇 실행 (창을 닫으면 봇도 꺼집니다). 자동 시작 등록은 discord_bot_on.bat
python discord_bot.py
pause
