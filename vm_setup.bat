@echo off
chcp 65001 > nul
rem 클라우드 PC 처음 한 번 (관리자 권한): 절전·화면 끄기·화면 보호기 끄기 (화면이 꺼지거나 잠기면 캡처가 안 됨)
net session > nul 2>&1
if errorlevel 1 (echo 관리자 권한으로 실행하세요. & pause & exit /b 1)
powercfg /change standby-timeout-ac 0
powercfg /change monitor-timeout-ac 0
powercfg /change hibernate-timeout-ac 0
reg add "HKCU\Control Panel\Desktop" /v ScreenSaveActive /t REG_SZ /d 0 /f > nul
reg add "HKLM\SOFTWARE\Policies\Microsoft\Windows\Personalization" /v NoLockScreen /t REG_DWORD /d 1 /f > nul
rem 클라우드 PC 는 시간대가 UTC(한국보다 9시간 늦음)인 경우가 많아 한국 시간으로 맞춤 (장 시간·예약이 모두 PC 시계 기준)
tzutil /s "Korea Standard Time"
echo 완료: 절전·화면 끄기·화면 보호기·잠금 화면 끔, 시간대 한국(KST).
echo Windows 자동 로그인은 README 13장의 Autologon 안내를 따르세요.
pause
