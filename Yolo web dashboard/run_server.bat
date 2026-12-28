@echo off
setlocal
cd /d "%~dp0"
title YOLO Dashboard Launcher

echo ========================================================
echo       YOLO Dashboard - Launcher
echo ========================================================
echo.

if exist "%~dp0..\yolo_env\Scripts\pythonw.exe" (
    set "PYTHON_EXE=%~dp0..\yolo_env\Scripts\pythonw.exe"
) else if exist "%LOCALAPPDATA%\Programs\Python\Python310\pythonw.exe" (
    set "PYTHON_EXE=%LOCALAPPDATA%\Programs\Python\Python310\pythonw.exe"
) else if exist "C:\Program Files\Python310\pythonw.exe" (
    set "PYTHON_EXE=C:\Program Files\Python310\pythonw.exe"
) else (
    set "PYTHON_EXE=pythonw"
)

:: Check if already running on port 5055
netstat -ano | findstr :5055 | findstr LISTENING >nul 2>&1
if %ERRORLEVEL% equ 0 (
    echo [INFO] YOLO Dashboard is ALREADY running on port 5055!
) else (
    echo [INFO] Starting YOLO Dashboard in the background...
    if exist "%PYTHON_EXE%" (
        start "" "%PYTHON_EXE%" app.py
    ) else (
        start "" pythonw app.py
    )
    ping 127.0.0.1 -n 6 >nul
)

:: Get Local IPv4 Address
for /f "tokens=2 delims=:" %%a in ('ipconfig ^| findstr /i "IPv4"') do (
    for /f "tokens=1" %%b in ("%%a") do set "LOCAL_IP=%%b"
)

echo.
echo ========================================================
echo    Shareable Links:
echo    - Hostname Link:   http://%COMPUTERNAME%:5055/
if defined LOCAL_IP (
    echo    - IP Address Link: http://%LOCAL_IP%:5055/
)
echo    - Localhost Link:   http://localhost:5055/
echo ========================================================
echo.
echo Note: Running in background (visible in Task Manager as pythonw.exe).
echo Press any key to open the dashboard in your default browser...
pause >nul
start http://localhost:5055/
