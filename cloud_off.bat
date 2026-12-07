@echo off
chcp 65001 > nul
cd /d "%~dp0"
rem 클라우드 PC 안전하게 끄기: 알림 중지 → 영웅문 종료 → 1분 뒤 Windows 종료 (취소: 명령 프롬프트에서 shutdown /a)
python cloud.py off
