@echo off
chcp 65001 > nul
cd /d "%~dp0"
python -m pip install -r requirements.txt
echo.
echo [현재가 읽기용 Windows 글자 인식 설치 - 실패해도 알림은 동작합니다]
python -m pip install winocr
pause
