@echo off
rem Starts the DataX API and web app, each in its own window, then opens the browser.
rem Parts that are already running are left alone.
setlocal
title DataX launcher
set "ROOT=%~dp0"
rem Full path, so that another curl on the PATH is not picked up.
set "CURL=%SystemRoot%\System32\curl.exe"
set "API=http://127.0.0.1:8000/api/health"
set "WEB=http://localhost:5173/"

if not exist "%ROOT%backend\.venv\Scripts\python.exe" goto :notinstalled
if not exist "%ROOT%frontend\node_modules\vite" goto :notinstalled

"%CURL%" -sf -m 5 -o nul "%API%"
if errorlevel 1 (
  echo Starting the API...
  start "DataX API - keep open" /D "%ROOT%backend" cmd /k .venv\Scripts\python.exe -m uvicorn app.main:app --port 8000
) else echo The API is already running.

"%CURL%" -sf -m 5 -o nul "%WEB%"
if errorlevel 1 (
  echo Starting the web app...
  start "DataX web - keep open" /D "%ROOT%frontend" cmd /k npm run dev
) else echo The web app is already running.

echo Waiting for DataX to be ready...
set /a TRIES=0
:wait
"%CURL%" -sf -m 5 -o nul "%API%" && "%CURL%" -sf -m 5 -o nul "%WEB%" && goto :ready
set /a TRIES+=1
if %TRIES% geq 60 goto :failed
ping -n 2 127.0.0.1 >nul
goto :wait

:ready
echo DataX is ready: %WEB%
start "" "%WEB%"
exit /b 0

:failed
echo.
echo DataX did not start. Look for an error in the two DataX windows.
pause
exit /b 1

:notinstalled
echo DataX is not installed yet. Follow "Quick start" in README.md first.
pause
exit /b 1
