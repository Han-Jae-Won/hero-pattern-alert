@echo off
chcp 65001 > nul
cd /d "%~dp0"
rem Discord test. Drop an image file on this to test image upload too.
python discord_notify.py %*
pause
