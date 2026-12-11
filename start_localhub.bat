@echo off
REM LocalHub ordering system launcher. Double-click to start, then the browser opens.
REM Keep this file ASCII-only with CRLF line endings (cmd.exe breaks on UTF-8 + LF).
setlocal
cd /d "%~dp0"
title LocalHub

if not exist "backend\.venv\Scripts\python.exe" (
  echo [first run] Setting up Python environment...
  py -3.14 -m venv backend\.venv
  if errorlevel 1 ( echo Python 3.14 is required. & pause & exit /b 1 )
  "backend\.venv\Scripts\python.exe" -m pip install -r backend\requirements.txt
)

if not exist "data\localhub.db" (
  echo [first run] Creating database and learning from Oct/Nov samples...
  pushd backend
  ".venv\Scripts\python.exe" -m app.seed --learn
  popd
)

echo.
echo  LocalHub is starting: http://localhost:8000
echo  Keep this window open while you work. Close it to stop.
echo.
start "" /min powershell -NoProfile -WindowStyle Hidden -Command "Start-Sleep 4; Start-Process http://localhost:8000"
cd backend
".venv\Scripts\python.exe" -m uvicorn app.main:app --host 127.0.0.1 --port 8000
echo.
echo  The server stopped. If you see an error above, send a screenshot.
pause
