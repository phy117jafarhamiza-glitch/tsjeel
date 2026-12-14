@echo off
rem Attendance System - local launcher (double-click).
rem Uses relative paths, so the folder can live anywhere.
setlocal
title Attendance System - keep this window open
cd /d "%~dp0backend"

set "PY=.venv\Scripts\python.exe"

rem Recreate the virtual environment if it is missing or broken (needs internet once).
if exist "%PY%" "%PY%" -c "import uvicorn, fastapi" >nul 2>&1 && goto ready
echo Preparing Python environment (first run only, needs internet)...
if exist ".venv" rmdir /s /q ".venv"
py -3 -m venv .venv 2>nul || python -m venv .venv
if not exist "%PY%" (
  echo Python 3.10+ was not found. Install it from python.org and try again.
  pause
  exit /b 1
)
"%PY%" -m pip install --upgrade pip >nul
"%PY%" -m pip install -r requirements.txt || (pause & exit /b 1)

:ready
if not exist "..\frontend\dist\index.html" (
  echo The built frontend frontend\dist is missing. See README.md.
  pause
  exit /b 1
)
set "STATIC_DIR=%~dp0frontend\dist"

rem First run: create the demo data.
if not exist "attendance.db" (
  echo Creating demo data...
  "%PY%" -m app.seed
)

echo.
echo  Server: http://localhost:8000
echo  New account: http://localhost:8000/register
echo  Close this window to stop the server.
echo.
start "" cmd /c "timeout /t 4 >nul & start http://localhost:8000/api/refresh-app"
"%PY%" -m uvicorn app.main:app --host 127.0.0.1 --port 8000
pause
