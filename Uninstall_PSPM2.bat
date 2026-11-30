@echo off
setlocal
title PSPM 2.0 Uninstaller
echo ====================================================
echo   PSPM 2.0 - Uninstaller
echo ====================================================
echo.

set "INSTALL_DIR=%LOCALAPPDATA%\PSPM2"

if exist "%INSTALL_DIR%\PSPM2.exe" (
    echo Restoring Windows default power and display settings...
    "%INSTALL_DIR%\PSPM2.exe" --restore >nul 2>&1
    "%INSTALL_DIR%\PSPM2.exe" --uninstall-startup >nul 2>&1
)

echo Stopping PSPM2.exe...
taskkill /F /IM PSPM2.exe >nul 2>&1

echo Removing shortcuts...
del /F /Q "%APPDATA%\Microsoft\Windows\Start Menu\Programs\PSPM 2.0.lnk" >nul 2>&1
del /F /Q "%USERPROFILE%\Desktop\PSPM 2.0.lnk" >nul 2>&1
del /F /Q "%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup\PSPM2_AutoStart.vbs" >nul 2>&1

echo Removing "%INSTALL_DIR%"...
if exist "%INSTALL_DIR%" (
    rmdir /S /Q "%INSTALL_DIR%" >nul 2>&1
)

echo.
echo PSPM 2.0 has been cleanly uninstalled and Windows defaults restored.
pause
