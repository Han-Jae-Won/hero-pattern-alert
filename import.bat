@echo off
chcp 65001 > nul
cd /d "%~dp0"
if not "%~1"=="" goto args
python msg.py import_ask
set /p SRC=Folder: 
python import_samples.py "%SRC:"=%"
goto end
:args
python import_samples.py %*
:end
pause
