@echo off
setlocal
cd /d "%~dp0"
title PSPM 2.0 - Build Windows Setup Installer

echo ====================================================
echo   Building PSPM 2.0 Windows App ^& Setup Installer
echo ====================================================
echo.

echo [1/3] Building PSPM2.exe...
python -m PyInstaller --noconfirm --onefile --windowed --name PSPM2 --icon pspm_app.ico ^
  --add-data "pspm_app.ico;." ^
  --hidden-import wmi --hidden-import win32com --hidden-import win32com.client ^
  --hidden-import win32timezone --hidden-import pythoncom --hidden-import pywintypes ^
  --hidden-import PIL._tkinter_finder ^
  pspm_main.py
if errorlevel 1 goto :err

echo [2/3] Building PSPM2_Uninstall.exe...
python -m PyInstaller --noconfirm --onefile --windowed --name PSPM2_Uninstall --icon pspm_app.ico ^
  --add-data "pspm_app.ico;." ^
  --hidden-import win32com --hidden-import win32com.client ^
  --hidden-import pythoncom --hidden-import pywintypes ^
  --exclude-module numpy --exclude-module pygame --exclude-module matplotlib ^
  --exclude-module scipy --exclude-module pandas --exclude-module PIL ^
  pspm_uninstaller.py
if errorlevel 1 goto :err

if not exist "pspm_settings.json" (
    python -c "from pspm_config import PSPMSettings; PSPMSettings().save()"
)

echo [3/3] Building PSPM2_Setup.exe...
python -m PyInstaller --noconfirm --onefile --windowed --noupx --name PSPM2_Setup --icon pspm_app.ico ^
  --add-data "dist\PSPM2.exe;payload" ^
  --add-data "dist\PSPM2_Uninstall.exe;payload" ^
  --add-data "pspm_app.ico;payload" ^
  --add-data "pspm_settings.json;payload" ^
  --hidden-import win32com --hidden-import win32com.client ^
  --hidden-import pythoncom --hidden-import pywintypes ^
  --hidden-import PIL._tkinter_finder ^
  --exclude-module numpy --exclude-module pygame --exclude-module matplotlib ^
  --exclude-module scipy --exclude-module pandas ^
  pspm_setup.py
if errorlevel 1 goto :err

copy /Y "dist\PSPM2_Setup.exe" "PSPM2_Setup.exe" >nul
echo.
echo [DONE] Created PSPM2_Setup.exe and dist\PSPM2_Setup.exe
pause
exit /b 0

:err
echo.
echo [ERROR] Build failed. Ensure PyInstaller, pywin32, pillow, psutil, and wmi are installed.
pause
exit /b 1
