@echo off
chcp 65001 > nul
cd /d "%~dp0"
rem Run as administrator. Starts the Discord command bot at every Windows logon.
schtasks /Create /TN "HeroPatternBot" /TR "\"%~dp0discord_bot.bat\"" /SC ONLOGON /RL HIGHEST /F
if errorlevel 1 (python msg.py admin_fail) else (python msg.py bot_ok)
pause
