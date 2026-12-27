@echo off
chcp 65001 >nul
cd /d "%~dp0"
title LinkPick - local media extractor
if not exist "runtime\python.exe" (
  echo [LinkPick] Bundled runtime is missing. Please extract the complete release package.
  pause
  exit /b 1
)
"runtime\python.exe" run.py %*
if errorlevel 1 pause
