@echo off
chcp 65001 > nul
cd /d "%~dp0"
rem Drop a chart image on this, or copy a chart (Win+Shift+S) and double-click. Sends [sim] alert (README 7-1)
python quick_judge.py --send --ask %*
pause
