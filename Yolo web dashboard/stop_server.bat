@echo off
setlocal
title Stop YOLO Dashboard

echo ========================================================
echo    Stopping YOLO Dashboard...
echo ========================================================
echo.

:: Find and kill process on port 5055
set "KILLED=0"
for /f "tokens=5" %%a in ('netstat -aon ^| findstr :5055 ^| findstr LISTENING') do (
    echo Terminating PID: %%a
    taskkill /F /PID %%a >nul 2>&1
    set "KILLED=1"
)

if "%KILLED%"=="1" (
    echo.
    echo [OK] YOLO Dashboard has been stopped successfully.
) else (
    echo [INFO] YOLO Dashboard was not running on port 5055.
)

echo.
pause
