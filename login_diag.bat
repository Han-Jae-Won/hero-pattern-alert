@echo off
chcp 65001 > nul
cd /d "%~dp0"
rem Show login window info (no typing). Result: captures\login_diag.txt
python autostart.py diag
pause
