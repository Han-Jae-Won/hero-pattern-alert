@echo off
chcp 65001 > nul
cd /d "%~dp0"
rem Run once as administrator: install libraries, open the firewall port, start the web server at every logon.
net session >nul 2>&1
if errorlevel 1 (
  python msg.py need_admin
  pause
  exit /b 1
)
python -m pip install -r webapp\requirements.txt
set PORT=8770
for /f "delims=" %%p in ('python -m webapp.server --show-port 2^>nul') do set PORT=%%p
netsh advfirewall firewall delete rule name="PullbackFinderWeb" >nul 2>&1
netsh advfirewall firewall add rule name="PullbackFinderWeb" dir=in action=allow protocol=TCP localport=%PORT% profile=any
if errorlevel 1 goto fail
schtasks /Create /TN "PullbackFinderWeb" /TR "\"%~dp0webapp_server.bat\"" /SC ONLOGON /F
if errorlevel 1 goto fail
echo.
echo   OK: port %PORT%, starts at logon (task PullbackFinderWeb)
python -m webapp.server --token
pause
exit /b 0
:fail
python msg.py admin_fail
pause
exit /b 1
