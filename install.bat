@echo off
chcp 65001 > nul
cd /d "%~dp0"
python -m pip install -r requirements.txt
echo.
echo [현재가 읽기용 Windows 글자 인식 설치 - 실패해도 알림은 동작합니다]
python -m pip install winocr
echo.
echo [글자 인식 언어팩(영어·한국어) - 관리자 권한으로 실행했을 때만 설치]
net session >nul 2>&1
if errorlevel 1 (
  echo  관리자 권한이 아니라 건너뜁니다. 나중에 ocr_setup.bat 을 관리자 권한으로 실행하세요.
) else (
  powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0ocr_setup.ps1"
)
pause
