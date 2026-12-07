@echo off
chcp 65001 > nul
cd /d "%~dp0"
rem 관리자 권한으로 실행하세요. 평일 config.yaml cloud.off_time(기본 10:50)에 cloud_off.bat 이 돌도록 등록합니다.
rem 시각을 바꾸면 이 파일을 다시 실행하세요. 해제: python cloud.py unschedule
python cloud.py schedule
pause
