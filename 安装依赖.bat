@echo off
chcp 65001 >nul
cd /d "%~dp0"
title LinkPick - install engines
powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%~dp0setup.ps1"
echo.
pause
