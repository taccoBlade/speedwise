@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    echo Set up the Python environment first. See README.md, section 4.
    pause
    exit /b 1
)
".venv\Scripts\python.exe" run_local.py
if errorlevel 1 pause
