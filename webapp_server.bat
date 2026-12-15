@echo off
chcp 65001 > nul
cd /d "%~dp0"
rem Pullback finder web server for the phone app. Shows the address and token to enter in the app.
set PYTHONIOENCODING=utf-8
python -c "import fastapi, uvicorn" >nul 2>&1
if errorlevel 1 python -m pip install -r webapp\requirements.txt
python -m webapp.server %*
if errorlevel 1 pause
