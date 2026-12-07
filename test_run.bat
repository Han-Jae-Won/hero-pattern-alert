@echo off
chcp 65001 > nul
cd /d "%~dp0"
rem 장 마감 뒤에도 실제 영웅문으로 한 바퀴 시험: 조건검색 읽기 → 차트 바꿔 캡처 → 오늘 급락 1~6봉 판정 → '[시험]' 알림
rem 영웅문에 로그인하고 차트([0600])·조건검색([0156]) 창을 연 채로 관리자 권한으로 실행하세요.
rem 예) test_run.bat --max 5      앞 5종목만 /  test_run.bat --codes 006920   이 종목만 /  test_run.bat --no-send   알림 없이 판정만
python test_run.py %*
pause
