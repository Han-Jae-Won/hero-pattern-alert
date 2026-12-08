@echo off
chcp 65001 > nul
cd /d "%~dp0"
rem Alert DB viewer. e.g. db_view.bat 2026-12-07 / db_view.bat --csv
python alert_db.py %*
pause
