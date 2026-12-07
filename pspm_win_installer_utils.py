"""Shared Windows installer, shortcut, process, and Control Panel registry helpers for PSPM 2.0."""

from __future__ import annotations

import ctypes
import os
import shutil
import subprocess
import sys
import time
import winreg
from ctypes import wintypes
from pathlib import Path
from typing import Optional

import psutil

APP_DISPLAY_NAME = "PSPM 2.0 — Power & Game Performance Manager"
APP_SHORT_NAME = "PSPM 2.0"
APP_VERSION = "2.0.0"
APP_PUBLISHER = "PSPM Studio"
UNINSTALL_REG_KEY = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\PSPM2"

APP_SHORTCUT_NAME = "PSPM 2.0.lnk"
UNINSTALL_SHORTCUT_NAME = "Uninstall PSPM 2.0.lnk"
STARTUP_VBS_NAME = "PSPM2_AutoStart.vbs"
TASK_NAME = "PSPM2_AutoStart"


def get_default_install_dir() -> Path:
    """Return standard per-user C:\\Users\\<User>\\AppData\\Local\\Programs\\PSPM 2.0 path."""
    local_app = os.environ.get("LOCALAPPDATA")
    if local_app:
        return Path(local_app) / "Programs" / "PSPM 2.0"
    return Path.home() / "AppData" / "Local" / "Programs" / "PSPM 2.0"


def get_bundle_root() -> Path:
    if getattr(sys, "frozen", False):
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).resolve().parent))
    return Path(__file__).resolve().parent


def _shgetfolderpath(csidl: int) -> Optional[Path]:
    buf = ctypes.create_unicode_buffer(wintypes.MAX_PATH)
    # SHGFP_TYPE_CURRENT = 0
    hr = ctypes.windll.shell32.SHGetFolderPathW(None, csidl, None, 0, buf)
    if hr == 0 and buf.value:
        return Path(buf.value)
    return None


def get_desktop_dir() -> Path:
    """Resolve real active Windows Desktop folder (supports OneDrive Desktop redirection)."""
    return _shgetfolderpath(0x0010) or (Path.home() / "Desktop")


def get_start_menu_programs_dir() -> Path:
    """Resolve user's Windows Start Menu\\Programs folder."""
    return _shgetfolderpath(0x0002) or (
        Path(os.environ.get("APPDATA", str(Path.home() / "AppData" / "Roaming")))
        / "Microsoft"
        / "Windows"
        / "Start Menu"
        / "Programs"
    )


def enable_dpi_awareness() -> None:
    """Call before creating Tk root so Windows DPI metrics are sharp and accurate."""
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("PSPM.Studio.Setup.2")
    except Exception:
        pass
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass


def get_dpi_scale(root) -> float:
    try:
        root.update_idletasks()
        return max(1.0, float(root.winfo_fpixels("1i")) / 96.0)
    except Exception:
        return 1.0


def apply_wizard_chrome(root, icon_path: Optional[Path] = None) -> None:
    """Enable high-DPI scaling, native Win11 dark titlebar, and custom app icon."""
    enable_dpi_awareness()
    try:
        if icon_path and icon_path.exists():
            root.iconbitmap(default=str(icon_path))
    except Exception:
        pass
    try:
        root.update_idletasks()
        user32 = ctypes.windll.user32
        dwmapi = ctypes.windll.dwmapi
        hwnd = user32.GetParent(root.winfo_id()) or user32.GetAncestor(root.winfo_id(), 2) or root.winfo_id()
        dwmapi.DwmSetWindowAttribute(hwnd, 20, ctypes.byref(ctypes.c_int(1)), 4)
        dwmapi.DwmSetWindowAttribute(hwnd, 35, ctypes.byref(ctypes.c_int(0x00140B07)), 4)
        dwmapi.DwmSetWindowAttribute(hwnd, 34, ctypes.byref(ctypes.c_int(0x003B291E)), 4)
    except Exception:
        pass


def create_shortcut(
    lnk_path: Path,
    target_exe: Path,
    arguments: str = "",
    working_dir: Optional[Path] = None,
    icon_path: Optional[Path] = None,
    description: str = "",
) -> None:
    import pythoncom
    import win32com.client

    lnk_path.parent.mkdir(parents=True, exist_ok=True)
    pythoncom.CoInitialize()
    try:
        shell = win32com.client.Dispatch("WScript.Shell")
        sc = shell.CreateShortcut(str(lnk_path))
        sc.TargetPath = str(target_exe)
        if arguments:
            sc.Arguments = arguments
        sc.WorkingDirectory = str(working_dir or target_exe.parent)
        if icon_path and icon_path.exists():
            sc.IconLocation = f"{icon_path},0"
        else:
            sc.IconLocation = f"{target_exe},0"
        if description:
            sc.Description = description
        sc.Save()
    finally:
        pythoncom.CoUninitialize()


def stop_running_pspm_processes(exclude_self: bool = True) -> None:
    """Stop any running PSPM2.exe or pspm_main.py instances cleanly before file operations."""
    my_pid = os.getpid()
    parent_pid = os.getppid()
    targets = []
    for proc in psutil.process_iter(["pid", "name", "cmdline"]):
        try:
            pid = proc.info["pid"]
            if exclude_self and pid in (my_pid, parent_pid):
                continue
            name = (proc.info["name"] or "").lower()
            argv_low = [a.lower() for a in (proc.info["cmdline"] or [])]
            is_pspm_exe = name == "pspm2.exe"
            is_py_pspm = name in ("python.exe", "pythonw.exe", "py.exe") and any(
                Path(a).name in ("pspm_main.py", "pspm_toast.py") for a in argv_low[1:]
            )
            if is_pspm_exe or is_py_pspm:
                proc.terminate()
                targets.append(proc)
        except Exception:
            continue
    if targets:
        _, alive = psutil.wait_procs(targets, timeout=2.5)
        for proc in alive:
            try:
                proc.kill()
            except Exception:
                pass


def calculate_folder_kb(folder: Path) -> int:
    total_bytes = 0
    if folder.exists():
        for p in folder.rglob("*"):
            if p.is_file():
                try:
                    total_bytes += p.stat().st_size
                except OSError:
                    pass
    return max(1024, int(total_bytes // 1024))


def register_uninstall_entry(
    install_dir: Path,
    exe_path: Path,
    uninstall_exe: Path,
    icon_path: Path,
) -> None:
    """Register app in Control Panel -> Programs & Features and Windows Settings -> Installed Apps."""
    size_kb = calculate_folder_kb(install_dir)
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, UNINSTALL_REG_KEY) as key:
        winreg.SetValueEx(key, "DisplayName", 0, winreg.REG_SZ, APP_DISPLAY_NAME)
        winreg.SetValueEx(key, "DisplayVersion", 0, winreg.REG_SZ, APP_VERSION)
        winreg.SetValueEx(key, "Publisher", 0, winreg.REG_SZ, APP_PUBLISHER)
        winreg.SetValueEx(key, "DisplayIcon", 0, winreg.REG_SZ, str(icon_path if icon_path.exists() else exe_path))
        winreg.SetValueEx(key, "InstallLocation", 0, winreg.REG_SZ, str(install_dir))
        winreg.SetValueEx(key, "UninstallString", 0, winreg.REG_SZ, f'"{uninstall_exe}"')
        winreg.SetValueEx(key, "QuietUninstallString", 0, winreg.REG_SZ, f'"{uninstall_exe}" --quiet')
        winreg.SetValueEx(key, "InstallDate", 0, winreg.REG_SZ, time.strftime("%Y%m%d"))
        winreg.SetValueEx(key, "EstimatedSize", 0, winreg.REG_DWORD, size_kb)
        winreg.SetValueEx(key, "NoModify", 0, winreg.REG_DWORD, 1)
        winreg.SetValueEx(key, "NoRepair", 0, winreg.REG_DWORD, 1)


def read_installed_location() -> Optional[Path]:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, UNINSTALL_REG_KEY, 0, winreg.KEY_READ) as key:
            val, _ = winreg.QueryValueEx(key, "InstallLocation")
            if val:
                return Path(str(val))
    except OSError:
        pass
    return None


def remove_uninstall_entry() -> None:
    try:
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, UNINSTALL_REG_KEY)
    except OSError:
        pass


def remove_shortcuts_and_startup() -> None:
    desktop_lnk = get_desktop_dir() / APP_SHORTCUT_NAME
    if desktop_lnk.exists():
        try:
            desktop_lnk.unlink()
        except OSError:
            pass

    programs_dir = get_start_menu_programs_dir()
    for p in (programs_dir / APP_SHORTCUT_NAME, programs_dir / APP_SHORT_NAME / APP_SHORTCUT_NAME):
        if p.exists():
            try:
                p.unlink()
            except OSError:
                pass
    folder = programs_dir / APP_SHORT_NAME
    if folder.exists():
        shutil.rmtree(folder, ignore_errors=True)

    startup_vbs = programs_dir / "Startup" / STARTUP_VBS_NAME
    if startup_vbs.exists():
        try:
            startup_vbs.unlink()
        except OSError:
            pass

    subprocess.run(
        ["schtasks", "/Delete", "/F", "/TN", TASK_NAME],
        capture_output=True,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )

