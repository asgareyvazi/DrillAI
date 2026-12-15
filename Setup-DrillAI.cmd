@echo off
setlocal
cd /d "%~dp0"
set "PYTHONUTF8=1"
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\setup_local.ps1"
if errorlevel 1 (
  echo Setup failed. Review the messages above and docs\WINDOWS-LOCAL-WORKSPACE-FA.md.
  if /I not "%~1"=="--no-pause" pause
  exit /b 1
)
echo Setup complete. Start the app with Start-DrillAI.cmd.
if /I not "%~1"=="--no-pause" pause
exit /b 0
