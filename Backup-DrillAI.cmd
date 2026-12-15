@echo off
setlocal
cd /d "%~dp0"
set "PYTHONUTF8=1"
if not exist "backend\.venv\Scripts\python.exe" (
  echo Python environment not found. Run Setup-DrillAI.cmd first.
  pause
  exit /b 1
)
"backend\.venv\Scripts\python.exe" "scripts\local_backup.py"
set "RESULT=%ERRORLEVEL%"
pause
exit /b %RESULT%
