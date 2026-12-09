@echo off
chcp 65001 > nul
cd /d "%~dp0"
rem Run once inside the VM as administrator: open the firewall port and start the agent at every logon.
net session >nul 2>&1
if errorlevel 1 (
  python msg.py need_admin
  pause
  exit /b 1
)
set PORT=8765
for /f "delims=" %%p in ('python -c "from gui import load_cfg,get_val;print(get_val(load_cfg(),'remote.port') or 8765)" 2^>nul') do set PORT=%%p
netsh advfirewall firewall delete rule name="HeroPatternRemote" >nul 2>&1
netsh advfirewall firewall add rule name="HeroPatternRemote" dir=in action=allow protocol=TCP localport=%PORT% profile=any
if errorlevel 1 goto fail
schtasks /Create /TN "HeroPatternRemote" /TR "\"%~dp0remote_agent.bat\"" /SC ONLOGON /RL HIGHEST /F
if errorlevel 1 goto fail
python msg.py remote_ok
echo   port %PORT%
pause
exit /b 0
:fail
python msg.py admin_fail
pause
exit /b 1
