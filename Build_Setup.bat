@echo off
setlocal
cd /d "%~dp0"
title PSPM 2.0 - Build Windows Setup Installer

echo ====================================================
echo   Building PSPM 2.0 Windows App ^& Setup Installer
echo ====================================================
echo.

if not exist "pspm_settings.json" (
    python -c "from pspm_config import PSPMSettings; PSPMSettings().save()"
)

echo [1/4] Building fast direct-launch PSPM2 runtime (onedir)...
python -m PyInstaller --noconfirm PSPM2.spec
if errorlevel 1 goto :err

echo [2/4] Packing PSPM2 runtime payload archive...
python -c "import pathlib, zipfile; root = pathlib.Path('dist/PSPM2'); out = pathlib.Path('dist/PSPM2_payload.zip'); out.unlink(missing_ok=True); zf = zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED, compresslevel=6); [zf.write(p, p.relative_to(root).as_posix()) for p in sorted(root.rglob('*')) if p.is_file()]; zf.close()"
if errorlevel 1 goto :err

echo [3/4] Building PSPM2_Uninstall.exe...
python -m PyInstaller --noconfirm PSPM2_Uninstall.spec
if errorlevel 1 goto :err

echo [4/4] Building PSPM2_Setup.exe...
python -m PyInstaller --noconfirm PSPM2_Setup.spec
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
