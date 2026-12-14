@echo off
wsl.exe -d Ubuntu --cd ~/workspace/embodied-firewall --exec bash deployment/dashboard.sh
if errorlevel 1 pause
