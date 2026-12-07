@echo off
chcp 65001 > nul
cd /d "%~dp0"
rem 알림 기록 DB 보기. 날짜를 주면 그날(예: db_view.bat 2026-12-07), --csv 는 엑셀용 파일로
python alert_db.py %*
pause
