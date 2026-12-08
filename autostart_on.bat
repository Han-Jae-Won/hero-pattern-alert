@echo off
chcp 65001 > nul
cd /d "%~dp0"
rem Run as administrator. Registers: logon -> autostart_run.bat, weekdays 08:30 -> autostart_check.bat (README 9)
schtasks /Create /TN "HeroPatternAlert" /TR "\"%~dp0autostart_run.bat\"" /SC ONLOGON /RL HIGHEST /F
if errorlevel 1 goto fail
schtasks /Create /TN "HeroPatternAlert_Check" /TR "\"%~dp0autostart_check.bat\"" /SC WEEKLY /D MON,TUE,WED,THU,FRI /ST 08:30 /RL HIGHEST /F
if errorlevel 1 goto fail
python msg.py autostart_ok
pause
exit /b 0
:fail
python msg.py admin_fail
pause
