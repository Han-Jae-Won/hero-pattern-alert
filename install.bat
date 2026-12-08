@echo off
chcp 65001 > nul
cd /d "%~dp0"
python -m pip install -r requirements.txt
echo.
python msg.py ocr_pip
python -m pip install winocr
echo.
python msg.py ocr_pack
net session >nul 2>&1
if errorlevel 1 (
  python msg.py ocr_skip
) else (
  powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0ocr_setup.ps1"
)
pause
