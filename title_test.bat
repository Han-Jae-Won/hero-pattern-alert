@echo off
chcp 65001 > nul
cd /d "%~dp0"
rem Drop an image: shows code/name OCR steps (also saved to title_test.txt)
python title_test.py %* > title_test.txt 2>&1
type title_test.txt
pause
