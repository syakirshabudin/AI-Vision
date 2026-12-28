@echo off
title AOI Model Training Comparison (Board Qty >= 7)
cd /d "%~dp0"

echo ==============================================================================
echo         AOI MODEL TRAINING COMPARISON (BOARD QUANTITY ^>= 7 ONLY)
echo ==============================================================================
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

"%PY_EXE%" compare_trained_models_qty7.py --open

echo.
echo ==============================================================================
echo Process complete. Press any key to exit.
echo ==============================================================================
pause >nul

