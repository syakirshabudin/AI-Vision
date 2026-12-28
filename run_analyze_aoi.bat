@echo off
title AOI Machine PLX Analysis Tool
cd /d "%~dp0"

echo ======================================================================
echo                AOI MACHINE PLX FILE USAGE ANALYZER
echo ======================================================================
echo.
echo Running analysis for 6 AOI machines...
echo Template: \\^<hostname^>\cpi\cad
echo.

set "PY_EXE="
if exist "%~dp0yolo_env\Scripts\python.exe" (
    set "PY_EXE=%~dp0yolo_env\Scripts\python.exe"
) else if exist "%~dp0yolo\yolo_env\Scripts\python.exe" (
    set "PY_EXE=%~dp0yolo\yolo_env\Scripts\python.exe"
) else if exist "%~dp0..\yolo_env\Scripts\python.exe" (
    set "PY_EXE=%~dp0..\yolo_env\Scripts\python.exe"
) else (
    set "PY_EXE=python"
)

"%PY_EXE%" analyze_aoi_plx.py --open

echo.
echo ======================================================================
echo Process complete. Press any key to exit.
echo ======================================================================
pause >nul
