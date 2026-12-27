@echo off
chcp 65001 >nul
title LinkPick - stop
powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -Command "$c = Get-NetTCPConnection -LocalPort 17890 -State Listen -ErrorAction SilentlyContinue; if ($c) { $c | Select-Object -ExpandProperty OwningProcess -Unique | ForEach-Object { Stop-Process -Id $_ -Force -ErrorAction SilentlyContinue }; Write-Host 'LinkPick stopped.' } else { Write-Host 'LinkPick is not running on port 17890.' }"
timeout /t 2 >nul
