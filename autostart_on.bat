@echo off
chcp 65001 > nul
cd /d "%~dp0"
rem 관리자 권한으로 실행하세요. Windows 로그인할 때마다 autostart_run.bat 을 관리자 권한으로 실행하도록 등록합니다.
schtasks /Create /TN "HeroPatternAlert" /TR "\"%~dp0autostart_run.bat\"" /SC ONLOGON /RL HIGHEST /F
if errorlevel 1 (echo 등록 실패: 이 파일을 마우스 오른쪽 버튼 - 관리자 권한으로 실행 하세요.) else (echo 등록 완료. 다음 Windows 로그인부터 자동 시작됩니다.)
pause
