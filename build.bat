@echo off
setlocal
cd /d "%~dp0"

echo ============================================
echo  Invoice Printer - build Windows exe
echo ============================================

where python >nul 2>nul
if errorlevel 1 (
    echo [ERROR] Python not found in PATH.
    echo Install Python 3.10+ from https://www.python.org/downloads/windows/
    echo Remember to tick "Add python.exe to PATH" during setup.
    pause
    exit /b 1
)

echo [1/3] Installing dependencies...
python -m pip install --upgrade pip >nul
python -m pip install -r requirements.txt
if errorlevel 1 goto :fail

echo [2/3] Building exe with PyInstaller...
python -m PyInstaller --noconfirm --clean app.spec
if errorlevel 1 goto :fail

echo [3/3] Build finished.
echo.
echo Output: dist\*.exe   (single file, no console window)
echo You can copy that exe anywhere, Python is NOT required on the target PC.
start "" "dist"
pause
exit /b 0

:fail
echo.
echo [FAILED] See the messages above.
pause
exit /b 1
