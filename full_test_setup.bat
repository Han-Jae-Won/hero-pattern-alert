@echo off
chcp 65001 > nul
cd /d "%~dp0"
rem Run ONCE as administrator. Registers task HeroPatternFullTest (highest privileges)
rem so full_test_run.bat can start the whole-flow test without the UAC prompt.
schtasks /Create /TN "HeroPatternFullTest" /TR "\"%~dp0full_test.bat\" @task" /SC ONCE /ST 00:00 /RL HIGHEST /IT /F
if errorlevel 1 (python msg.py admin_fail) else (python msg.py fulltest_ok)
pause
