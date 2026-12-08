@echo off
chcp 65001 > nul
cd /d "%~dp0"
rem Discord command bot (closing this window stops it). Autostart: discord_bot_on.bat
python discord_bot.py
pause
