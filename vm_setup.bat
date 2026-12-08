@echo off
chcp 65001 > nul
cd /d "%~dp0"
rem Cloud PC first time (administrator): turn off sleep, display off, screen saver, lock screen
net session > nul 2>&1
if errorlevel 1 (python msg.py need_admin & pause & exit /b 1)
powercfg /change standby-timeout-ac 0
powercfg /change monitor-timeout-ac 0
powercfg /change hibernate-timeout-ac 0
reg add "HKCU\Control Panel\Desktop" /v ScreenSaveActive /t REG_SZ /d 0 /f > nul
reg add "HKLM\SOFTWARE\Policies\Microsoft\Windows\Personalization" /v NoLockScreen /t REG_DWORD /d 1 /f > nul
python msg.py vm_done
pause
