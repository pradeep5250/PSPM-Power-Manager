@echo off
setlocal
title PSPM 2.0 Installer
echo ====================================================
echo   PSPM 2.0 - Dell G15 5530 Power Manager Installer
echo ====================================================
echo.

set "SRC_EXE=%~dp0dist\PSPM2.exe"
if not exist "%SRC_EXE%" (
    set "SRC_EXE=%~dp0PSPM2.exe"
)
if not exist "%SRC_EXE%" (
    echo [ERROR] PSPM2.exe not found in "%~dp0dist\" or "%~dp0".
    pause
    exit /b 1
)

set "INSTALL_DIR=%LOCALAPPDATA%\PSPM2"
if not exist "%INSTALL_DIR%" mkdir "%INSTALL_DIR%"

echo Stopping any running PSPM2 instance...
taskkill /F /IM PSPM2.exe >nul 2>&1

echo Installing PSPM2.exe to "%INSTALL_DIR%"...
copy /Y "%SRC_EXE%" "%INSTALL_DIR%\PSPM2.exe" >nul
if errorlevel 1 (
    echo [ERROR] Failed to copy PSPM2.exe.
    pause
    exit /b 1
)

if exist "%~dp0Uninstall_PSPM2.bat" (
    copy /Y "%~dp0Uninstall_PSPM2.bat" "%INSTALL_DIR%\Uninstall_PSPM2.bat" >nul
)

echo Creating Start Menu and Desktop shortcuts...
powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "$ws = New-Object -ComObject WScript.Shell; ^
   $sm = [Environment]::GetFolderPath('Programs'); ^
   $s1 = $ws.CreateShortcut((Join-Path $sm 'PSPM 2.0.lnk')); ^
   $s1.TargetPath = '%INSTALL_DIR%\PSPM2.exe'; ^
   $s1.Arguments = '--gui'; ^
   $s1.WorkingDirectory = '%INSTALL_DIR%'; ^
   $s1.Save(); ^
   $dt = [Environment]::GetFolderPath('Desktop'); ^
   $s2 = $ws.CreateShortcut((Join-Path $dt 'PSPM 2.0.lnk')); ^
   $s2.TargetPath = '%INSTALL_DIR%\PSPM2.exe'; ^
   $s2.Arguments = '--gui'; ^
   $s2.WorkingDirectory = '%INSTALL_DIR%'; ^
   $s2.Save()"

echo Enabling automatic start on Windows login...
"%INSTALL_DIR%\PSPM2.exe" --install-startup

echo Starting PSPM 2.0 in System Tray...
start "" "%INSTALL_DIR%\PSPM2.exe" --tray

echo.
echo ====================================================
echo   Installation Complete!
echo   - Installed to: %INSTALL_DIR%
echo   - Auto-start on Windows login: ENABLED
echo   - Desktop & Start Menu shortcuts created
echo ====================================================
pause
