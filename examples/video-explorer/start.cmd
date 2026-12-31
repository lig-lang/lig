@echo off
cd /d "%~dp0"
if not "%~1"=="run" (
  start "" /min cmd /c ""%~f0" run"
  exit /b
)
if exist main.exe (main.exe) else (lig main.lig)
if errorlevel 1 pause
