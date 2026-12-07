@echo off
chcp 65001 > nul
cd /d "%~dp0"
rem 디스코드 연결 시험. 그림 파일을 끌어다 놓으면 그림까지 시험
python discord_notify.py %*
pause
