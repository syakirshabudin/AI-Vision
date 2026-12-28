@echo off
setlocal
title YOLO Dashboard Status

echo ========================================================
echo    YOLO Dashboard - Status and Share Links
echo ========================================================
echo.

:: Detect IP before parsing if blocks
for /f "tokens=2 delims=:" %%a in ('ipconfig ^| findstr /i "IPv4"') do (
    for /f "tokens=1" %%b in ("%%a") do set "LOCAL_IP=%%b"
)

netstat -ano | findstr :5055 | findstr LISTENING >nul 2>&1
if %ERRORLEVEL% equ 0 (
    echo [STATUS] Active and Running on Port 5055!
    echo.
    echo Shareable URLs for colleagues on the network:
    echo   [Hostname URL]   http://%COMPUTERNAME%:5055/
    if defined LOCAL_IP (
        echo   [IP Address URL] http://%LOCAL_IP%:5055/
    )
    echo   [Local URL]      http://localhost:5055/
    echo.
    echo In Task Manager: Look for 'pythonw.exe' under Background Processes.
) else (
    echo [STATUS] Not running.
    echo Run run_server.bat to start it.
)
echo.
echo ========================================================
pause
