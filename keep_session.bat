@echo off
chcp 65001 > nul
rem 클라우드 PC(원격 데스크톱)용: 원격 접속 창을 닫아도 화면이 계속 살아 있게 합니다.
rem 그냥 창을 닫으면 Windows 가 화면 그리기를 멈춰 캡처가 까맣게 되거나 클릭이 안 됩니다.
rem 사용법: 원격 데스크톱 안에서 이 파일을 마우스 오른쪽 - 관리자 권한으로 실행 → 원격 연결이 바로 끊기고 화면은 콘솔로 넘어가 계속 돕니다.
net session > nul 2>&1
if errorlevel 1 (echo 관리자 권한으로 실행하세요. & pause & exit /b 1)
for /f "skip=1 tokens=3" %%s in ('query user %USERNAME%') do (
  %windir%\System32\tscon.exe %%s /dest:console
)
