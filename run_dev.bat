@echo off
rem Run from source, no packaging. Handy for quick testing.
setlocal
cd /d "%~dp0"
where python >nul 2>nul
if errorlevel 1 (
    echo [ERROR] Python not found in PATH.
    pause
    exit /b 1
)
python -m pip install -r requirements.txt
python app.py
if errorlevel 1 pause
