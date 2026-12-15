@echo off
setlocal
cd /d "%~dp0"
set "PYTHONUTF8=1"
if not exist "backend\.venv\Scripts\python.exe" (
  echo Python environment not found. See docs\WINDOWS-LOCAL-WORKSPACE-FA.md
  pause
  exit /b 1
)
"backend\.venv\Scripts\python.exe" "scripts\local_launch.py" %*
if errorlevel 1 (
  echo Startup failed. See docs\WINDOWS-LOCAL-WORKSPACE-FA.md
  pause
  exit /b 1
)
endlocal
