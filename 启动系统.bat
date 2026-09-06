@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"

rem ASCII only. Avoid batch encoding issues on Windows cmd.
set "PY=C:\Users\l\.workbuddy\binaries\python\envs\default\Scripts\python.exe"

if not exist "%PY%" (
  echo Python runtime not found:
  echo %PY%
  echo Please update the PY path in this file.
  pause
  exit /b 1
)

if not exist "requirements.txt" (
  echo requirements.txt not found in project directory.
  pause
  exit /b 1
)

echo Starting ReqManage...
"%PY%" launch.py
set "EC=%ERRORLEVEL%"
if not "%EC%"=="0" (
  echo.
  echo Startup failed. Exit code: %EC%
)
pause
exit /b %EC%
