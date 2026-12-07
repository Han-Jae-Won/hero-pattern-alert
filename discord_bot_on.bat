@echo off
chcp 65001 > nul
cd /d "%~dp0"
rem 관리자 권한으로 실행하세요. Windows 로그인할 때마다 디스코드 명령봇을 자동 실행하도록 등록합니다.
schtasks /Create /TN "HeroPatternBot" /TR "\"%~dp0discord_bot.bat\"" /SC ONLOGON /RL HIGHEST /F
if errorlevel 1 (echo 등록 실패: 마우스 오른쪽 버튼 - 관리자 권한으로 실행 하세요.) else (echo 등록 완료. 다음 Windows 로그인부터 명령봇이 자동 시작됩니다. 끄기: schtasks /Delete /TN HeroPatternBot /F)
pause
