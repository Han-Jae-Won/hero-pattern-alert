@echo off
chcp 65001 > nul
cd /d "%~dp0"
rem Install Windows OCR language packs (en-US for digits/codes + ko-KR). Administrator needed.
net session >nul 2>&1
if errorlevel 1 (
  python msg.py need_admin
  pause
  exit /b 1
)
python msg.py ocr_start
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0ocr_setup.ps1"
echo.
python msg.py ocr_done
pause
