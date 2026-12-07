@echo off
chcp 65001 > nul
cd /d "%~dp0"
rem 그림을 끌어다 놓으면 종목코드·종목명 글자 인식 과정을 모두 보여 줍니다 (결과는 title_test.txt 에도 저장)
python title_test.py %* > title_test.txt 2>&1
type title_test.txt
pause
