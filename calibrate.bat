@echo off
chcp 65001 > nul
cd /d "%~dp0"
echo 1 = 차트의 종목코드 입력칸 위치 (처음 한 번)
echo 2 = 영웅문 맨 위 '화면번호 입력칸' 위치 (조건검색·차트 창 자동 열기가 안 될 때)
set /p SEL=번호를 고르세요 [1]: 
if "%SEL%"=="2" (
  python calibrate.py screen
) else (
  python calibrate.py
)
pause
