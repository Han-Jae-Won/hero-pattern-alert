@echo off
chcp 65001 > nul
cd /d "%~dp0"
rem 관리자 권한으로 실행하세요.
rem 1) Windows 로그인할 때마다 autostart_run.bat (영웅문 실행·로그인 → 알림 시작)
rem 2) 평일 08:30 마다 autostart_check.bat (영웅문 접속 확인, 끊겼으면 다시 로그인, 알림이 안 돌면 시작)
schtasks /Create /TN "HeroPatternAlert" /TR "\"%~dp0autostart_run.bat\"" /SC ONLOGON /RL HIGHEST /F
if errorlevel 1 goto fail
schtasks /Create /TN "HeroPatternAlert_Check" /TR "\"%~dp0autostart_check.bat\"" /SC WEEKLY /D MON,TUE,WED,THU,FRI /ST 08:30 /RL HIGHEST /F
if errorlevel 1 goto fail
echo 등록 완료. 다음 Windows 로그인부터 자동 시작, 평일 08:30 마다 영웅문 접속 점검.
pause
exit /b 0
:fail
echo 등록 실패: 이 파일을 마우스 오른쪽 버튼 - 관리자 권한으로 실행 하세요.
pause
