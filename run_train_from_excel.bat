@echo off
title AOI Batch Model Training Automation from Excel
cd /d "%~dp0"

echo ==============================================================================
echo        AOI BATCH MODEL TRAINING AUTOMATION (YOLO TRAINING.PY WORKFLOW)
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

echo Python Environment: "%PY_EXE%"
echo.
echo Select an option:
echo   [1] Dry Run (Preview & validate models without training)
echo   [2] Test Run (Train first 3 models with Board Qty ^>= 7)
echo   [3] Batch Train ALL Models with Board Qty ^>= 7 (Ready Queue)
echo   [4] Train a Single Model by Name
echo   [5] Train with Custom Epochs (e.g. 50 epochs)
echo   [6] Train from All Untrained Models Queue (Sheet: Untrained_Models_Queue)
echo   [7] Exit
echo.

set /p CHOICE="Enter choice [1-7]: "

if "%CHOICE%"=="1" (
    echo.
    echo Running Dry Run...
    "%PY_EXE%" train_models_from_excel.py --dry-run
    goto END
)

if "%CHOICE%"=="2" (
    echo.
    echo Running Test Run (First 3 models)...
    "%PY_EXE%" train_models_from_excel.py --limit 3
    goto END
)

if "%CHOICE%"=="3" (
    echo.
    echo Starting Full Batch Training for Board Qty ^>= 7 Untrained Models...
    "%PY_EXE%" train_models_from_excel.py
    goto END
)

if "%CHOICE%"=="4" (
    echo.
    set /p MNAME="Enter exact Model Name (e.g. AD-EK050-66420-013-T): "
    if not "%MNAME%"=="" (
        "%PY_EXE%" train_models_from_excel.py --model "%MNAME%"
    )
    goto END
)

if "%CHOICE%"=="5" (
    echo.
    set /p EP="Enter number of epochs (e.g. 50): "
    set /p LIM="Enter max models to train (or press Enter for all): "
    if "%LIM%"=="" (
        "%PY_EXE%" train_models_from_excel.py --epochs %EP%
    ) else (
        "%PY_EXE%" train_models_from_excel.py --epochs %EP% --limit %LIM%
    )
    goto END
)

if "%CHOICE%"=="6" (
    echo.
    echo Training from Untrained_Models_Queue sheet...
    "%PY_EXE%" train_models_from_excel.py --sheet "Untrained_Models_Queue" --min-qty 0
    goto END
)

if "%CHOICE%"=="7" (
    goto EXIT
)

:END
echo.
echo ==============================================================================
echo Batch process complete.
echo ==============================================================================
pause

:EXIT

