@echo off
chcp 65001 > nul
schtasks /Delete /TN "HeroPatternAlert" /F
schtasks /Delete /TN "HeroPatternAlert_Check" /F
schtasks /Delete /TN "HeroPatternBot" /F 2> nul
pause
