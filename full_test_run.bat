@echo off
chcp 65001 > nul
cd /d "%~dp0"
rem Start full_test without UAC prompt (needs full_test_setup.bat once). Options work: full_test_run.bat --check
if not exist captures mkdir captures
echo.%*> captures\full_test_args.txt
schtasks /Run /TN "HeroPatternFullTest"
if errorlevel 1 python msg.py fulltest_missing
