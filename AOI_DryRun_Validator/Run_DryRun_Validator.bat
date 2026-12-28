@echo off
cd /d "%~dp0"
set PY="%~dp0..\yolo_env\Scripts\python.exe"
if not exist %PY% set PY=python
set OPEN_BROWSER=1
%PY% app.py
pause
