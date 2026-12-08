# -*- mode: python ; coding: utf-8 -*-

a = Analysis(
    ['pspm_setup.py'],
    pathex=[],
    binaries=[],
    datas=[
        ('dist/PSPM2_payload.zip', 'payload'),
        ('dist/PSPM2_Uninstall.exe', 'payload'),
        ('pspm_app.ico', 'payload'),
        ('pspm_settings.json', 'payload'),
    ],
    hiddenimports=['win32com', 'win32com.client', 'pythoncom', 'pywintypes', 'PIL._tkinter_finder'],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=['numpy', 'pygame', 'matplotlib', 'scipy', 'pandas', 'unittest', 'IPython', 'pytest'],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name='PSPM2_Setup',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=['pspm_app.ico'],
)
