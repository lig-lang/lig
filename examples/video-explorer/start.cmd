@echo off
if not exist "%~dp0window\webview2" (
  powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0window\setup.ps1" || (pause & exit /b 1)
)
start "" powershell.exe -NoProfile -ExecutionPolicy Bypass -STA -WindowStyle Hidden -File "%~dp0window\host.ps1" %*
