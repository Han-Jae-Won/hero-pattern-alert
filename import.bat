@echo off
chcp 65001 > nul
cd /d "%~dp0"
if not "%~1"=="" goto args
echo 스크린샷 폴더를 이 파일 위에 끌어다 놓거나, 아래에 폴더 경로를 붙여넣으세요.
set /p SRC=폴더 경로: 
python import_samples.py "%SRC:"=%"
goto end
:args
python import_samples.py %*
:end
pause
