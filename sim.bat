@echo off
chcp 65001 > nul
cd /d "%~dp0"
rem 그림을 이 파일 위로 끌어다 놓거나, 차트를 복사(Win+Shift+S)한 뒤 더블클릭
rem 패턴이면 '[시뮬 테스트]' 알림을 실제 Slack(카카오)으로 보냅니다. 장중 알림 기록(sent.json)에는 남지 않습니다.
python quick_judge.py --send --ask %*
pause
