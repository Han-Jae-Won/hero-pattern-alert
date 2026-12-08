@echo off
chcp 65001 > nul
cd /d "%~dp0"
rem 전체 흐름 시험 (시간 상관없이): 영웅문 자동 로그인 → 조건검색[0156]·차트[0600] 자동으로 열기 → 차트 전체창
rem  → 멀티 모니터 점검 → 종목마다 캡처·판정 → '[시험]' 알림.   관리자 권한으로 실행하세요.
rem 예) full_test.bat                 지금 바로
rem     full_test.bat --at 16:30      16시 30분에 시작 (창 켜 둔 채 기다림)
rem     full_test.bat --max 5         앞 5종목만
rem     full_test.bat --check         창 열기·모니터 점검만 (알림 판정 없음)
rem     full_test.bat --no-send       알림 없이 판정만
net session >nul 2>&1
if errorlevel 1 (
  echo [주의] 관리자 권한이 아닙니다. 영웅문이 관리자 권한이면 클릭·입력이 막힐 수 있습니다.
  echo        이 파일을 마우스 오른쪽 클릭 ^> 관리자 권한으로 실행 하세요.
  echo.
)
python full_test.py %*
pause
