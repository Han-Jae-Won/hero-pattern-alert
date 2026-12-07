@echo off
chcp 65001 > nul
cd /d "%~dp0"
rem Windows 글자 인식(OCR) 언어팩 설치: 영어(숫자·종목코드 인식용) + 한국어. 관리자 권한 필요.
net session >nul 2>&1
if errorlevel 1 (
  echo [관리자 권한이 필요합니다] 이 파일을 마우스 오른쪽 버튼 - "관리자 권한으로 실행" 으로 다시 실행하세요.
  pause
  exit /b 1
)
echo 글자 인식 언어팩을 확인/설치합니다. 인터넷 연결이 필요하고 몇 분 걸릴 수 있습니다...
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0ocr_setup.ps1"
echo.
echo 끝났습니다. sim.bat / alert.bat 을 다시 실행하세요.
pause
