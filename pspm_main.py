"""PSPM 2.0 Entry Point & Windows Startup Management."""

from __future__ import annotations

import argparse
import ctypes
import os
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Tuple
from xml.sax.saxutils import escape as xml_escape

from pspm_config import BASE_DIR, DATA_DIR, normalize_nvidia_gpu_mode, normalize_temp_control
from pspm_engine import PSPMEngine, is_admin, notify_running_tray_sync
from pspm_gui import PSPMDashboard
from pspm_tray import PSPMTrayApp

STARTUP_VBS_NAME = "PSPM2_AutoStart.vbs"
TASK_NAME = "PSPM2_AutoStart"
PID_FILE = DATA_DIR / ".pspm.pid"
ADMIN_PID_FILE = DATA_DIR / ".pspm_tray_admin"


def _is_tray_running() -> bool:
    import psutil

    try:
        if ctypes.windll.user32.FindWindowW("PSPM2TrayWindow", "PSPM 2.0"):
            return True
    except Exception:
        pass

    for pf in (ADMIN_PID_FILE, PID_FILE):
        if not pf.exists():
            continue
        try:
            old_pid = int(pf.read_text(encoding="utf-8").strip())
            if old_pid > 0 and psutil.pid_exists(old_pid):
                proc = psutil.Process(old_pid)
                name = (proc.name() or "").lower()
                if name in ("pspm2.exe", "python.exe", "pythonw.exe", "py.exe"):
                    try:
                        argv_low = [a.lower() for a in proc.cmdline()]
                        if "--tray" in argv_low:
                            return True
                    except psutil.AccessDenied:
                        return True
        except Exception:
            pass

    for proc in psutil.process_iter(["pid", "name", "cmdline"]):
        try:
            name = (proc.info["name"] or "").lower()
            argv_low = [a.lower() for a in (proc.info["cmdline"] or [])]
            is_py = name in ("python.exe", "pythonw.exe", "py.exe")
            has_script = any(Path(a).name == "pspm_main.py" for a in argv_low[1:])
            has_tray = "--tray" in argv_low[1:]
            if (is_py and has_script and has_tray) or (name == "pspm2.exe" and has_tray):
                return True
        except Exception:
            pass
    return False


def _ensure_tray_running_in_background() -> None:
    """Start the background tray service automatically (preferring elevated Task Scheduler task if present)."""
    if _is_tray_running():
        return
    try:
        q = subprocess.run(
            ["schtasks", "/Query", "/TN", TASK_NAME],
            capture_output=True,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        if q.returncode == 0:
            r = subprocess.run(
                ["schtasks", "/Run", "/TN", TASK_NAME],
                capture_output=True,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
            if r.returncode == 0:
                for _ in range(15):
                    time.sleep(0.15)
                    if _is_tray_running():
                        return
    except Exception:
        pass

    try:
        if getattr(sys, "frozen", False):
            cmd = [str(Path(sys.executable).resolve()), "--tray"]
            cwd = str(BASE_DIR)
        else:
            pythonw = Path(sys.executable).with_name("pythonw.exe")
            exe = str(pythonw if pythonw.exists() else Path(sys.executable))
            cmd = [exe, str(BASE_DIR / "pspm_main.py"), "--tray"]
            cwd = str(BASE_DIR)
        si = subprocess.STARTUPINFO()
        si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        si.wShowWindow = 0
        subprocess.Popen(
            cmd,
            cwd=cwd,
            startupinfo=si,
            creationflags=subprocess.CREATE_NO_WINDOW | subprocess.DETACHED_PROCESS,
        )
    except Exception:
        pass


def _stop_previous_tray_instance() -> bool:
    """Terminate older tray processes. Returns False if an elevated tray cannot be stopped by a non-admin caller."""
    import psutil

    my_pid = os.getpid()
    parent_pid = os.getppid()
    killed_pids = set()

    for pf in (ADMIN_PID_FILE, PID_FILE):
        if not pf.exists():
            continue
        try:
            old_pid = int(pf.read_text(encoding="utf-8").strip())
            if old_pid > 0 and old_pid != my_pid and psutil.pid_exists(old_pid):
                proc = psutil.Process(old_pid)
                try:
                    proc.terminate()
                    proc.wait(timeout=2.0)
                    killed_pids.add(old_pid)
                except psutil.AccessDenied:
                    if not is_admin():
                        return False
        except Exception:
            pass

    for proc in psutil.process_iter(["pid", "name", "cmdline"]):
        try:
            pid = proc.info["pid"]
            if pid in (my_pid, parent_pid) or pid in killed_pids:
                continue
            name = (proc.info["name"] or "").lower()
            argv = proc.info["cmdline"] or []
            argv_low = [a.lower() for a in argv]
            is_py = name in ("python.exe", "pythonw.exe", "py.exe")
            has_script = any(Path(a).name == "pspm_main.py" for a in argv_low[1:])
            has_tray = "--tray" in argv_low[1:]
            if (is_py and has_script and has_tray) or (name == "pspm2.exe" and has_tray):
                try:
                    proc.terminate()
                except psutil.AccessDenied:
                    if not is_admin():
                        return False
        except Exception:
            pass
    return True


def _write_tray_pid() -> None:
    try:
        PID_FILE.write_text(str(os.getpid()), encoding="utf-8")
        if is_admin():
            ADMIN_PID_FILE.write_text(str(os.getpid()), encoding="utf-8")
        elif ADMIN_PID_FILE.exists():
            ADMIN_PID_FILE.unlink()
    except Exception:
        pass


def _get_startup_vbs_path() -> Path:
    appdata = os.environ.get("APPDATA", "")
    return Path(appdata) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup" / STARTUP_VBS_NAME


def is_startup_enabled() -> bool:
    if _get_startup_vbs_path().exists():
        return True
    try:
        res = subprocess.run(
            ["schtasks", "/Query", "/TN", TASK_NAME],
            capture_output=True,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        return res.returncode == 0
    except Exception:
        return False


def _build_task_xml(exe_cmd: str, args: str, work_dir: str, elevated: bool) -> str:
    domain = os.environ.get("USERDOMAIN", "")
    user = os.environ.get("USERNAME", "")
    user_id = f"{domain}\\{user}" if domain and user else user
    run_level = "HighestAvailable" if elevated else "LeastPrivilege"
    arg_tag = f"      <Arguments>{xml_escape(args)}</Arguments>\r\n" if args else ""
    return (
        '<?xml version="1.0" encoding="UTF-16"?>\r\n'
        '<Task version="1.3" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">\r\n'
        "  <Triggers>\r\n"
        "    <LogonTrigger>\r\n"
        "      <Enabled>true</Enabled>\r\n"
        f"      <UserId>{xml_escape(user_id)}</UserId>\r\n"
        "    </LogonTrigger>\r\n"
        "  </Triggers>\r\n"
        "  <Principals>\r\n"
        '    <Principal id="Author">\r\n'
        f"      <UserId>{xml_escape(user_id)}</UserId>\r\n"
        "      <LogonType>InteractiveToken</LogonType>\r\n"
        f"      <RunLevel>{run_level}</RunLevel>\r\n"
        "    </Principal>\r\n"
        "  </Principals>\r\n"
        "  <Settings>\r\n"
        "    <MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>\r\n"
        "    <DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>\r\n"
        "    <StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>\r\n"
        "    <AllowHardTerminate>false</AllowHardTerminate>\r\n"
        "    <StartWhenAvailable>true</StartWhenAvailable>\r\n"
        "    <RunOnlyIfNetworkAvailable>false</RunOnlyIfNetworkAvailable>\r\n"
        "    <AllowStartOnDemand>true</AllowStartOnDemand>\r\n"
        "    <Enabled>true</Enabled>\r\n"
        "    <Hidden>false</Hidden>\r\n"
        "    <ExecutionTimeLimit>PT0S</ExecutionTimeLimit>\r\n"
        "    <Priority>7</Priority>\r\n"
        "  </Settings>\r\n"
        "  <Actions Context=\"Author\">\r\n"
        "    <Exec>\r\n"
        f"      <Command>{xml_escape(exe_cmd)}</Command>\r\n"
        f"{arg_tag}"
        f"      <WorkingDirectory>{xml_escape(work_dir)}</WorkingDirectory>\r\n"
        "    </Exec>\r\n"
        "  </Actions>\r\n"
        "</Task>\r\n"
    )


def set_startup_enabled(enable: bool, elevated: bool = False) -> Tuple[bool, str]:
    vbs_path = _get_startup_vbs_path()
    try:
        if enable:
            if getattr(sys, "frozen", False):
                exe = str(Path(sys.executable).resolve())
                task_args = "--tray"
                cmd_line = f'"""{exe}"" --tray"'
            else:
                pythonw = Path(sys.executable).with_name("pythonw.exe")
                exe = str(pythonw if pythonw.exists() else Path(sys.executable))
                main_py = str(BASE_DIR / "pspm_main.py")
                task_args = f'"{main_py}" --tray'
                cmd_line = f'"""{exe}"" ""{main_py}"" --tray"'

            use_highest = elevated or is_admin()
            xml_text = _build_task_xml(exe, task_args, str(BASE_DIR), elevated=use_highest)
            xml_path = Path(tempfile.gettempdir()) / f"pspm_task_{os.getpid()}.xml"
            xml_path.write_text(xml_text, encoding="utf-16")
            try:
                sch_res = subprocess.run(
                    ["schtasks", "/Create", "/F", "/TN", TASK_NAME, "/XML", str(xml_path)],
                    capture_output=True,
                    creationflags=subprocess.CREATE_NO_WINDOW,
                )
            finally:
                xml_path.unlink(missing_ok=True)

            if use_highest and sch_res.returncode == 0:
                if vbs_path.exists():
                    vbs_path.unlink()
                return True, f"Elevated Auto-start enabled via Task Scheduler ({TASK_NAME}, runs on AC & Battery)."

            vbs_content = (
                "WScript.Sleep 3000\n"
                'Set WshShell = CreateObject("WScript.Shell")\n'
                f'WshShell.Run {cmd_line}, 0, False\n'
            )
            vbs_path.parent.mkdir(parents=True, exist_ok=True)
            vbs_path.write_text(vbs_content, encoding="utf-8")
            return True, f"Auto-start enabled at:\n{vbs_path}"
        else:
            if vbs_path.exists():
                vbs_path.unlink()
            subprocess.run(
                ["schtasks", "/Delete", "/F", "/TN", TASK_NAME],
                capture_output=True,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
            return True, "Auto-start disabled."
    except Exception as exc:
        return False, f"Failed to update startup setting: {exc}"


def main() -> int:
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("PSPM.Studio.PowerManager.2")
    except Exception:
        pass

    parser = argparse.ArgumentParser(description="PSPM 2.0 — Dell G15 5530 Power & Performance Manager")
    parser.add_argument("--tray", action="store_true", help="Run background system tray service")
    parser.add_argument("--gui", action="store_true", help="Open the interactive dashboard window (default)")
    parser.add_argument("--once", action="store_true", help="Evaluate AC/battery state once, apply, and exit")
    parser.add_argument("--status", action="store_true", help="Print detailed hardware, battery, CPU, RAM, and GPU status")
    parser.add_argument("--diag", action="store_true", help="Export diagnostics report to pspm_diagnostics.txt")
    parser.add_argument("--mode", help="Set mode policy (auto, battery, performance)")
    parser.add_argument("--temp", choices=["auto", "game", "85c", "75c", "uncapped"], help="Set AC CPU thermal mode (auto=80-85C CPU-only on games)")
    parser.add_argument("--gpu", choices=["auto", "on", "off"], help="Set NVIDIA GPU policy (auto=OFF on Battery, on, off)")
    parser.add_argument("--gpu-apply", choices=["on", "off"], help=argparse.SUPPRESS)
    parser.add_argument("--authorize-admin-tray", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--no-relaunch", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--test-notify", action="store_true", help="Preview the aesthetic floating notification HUD")
    parser.add_argument("--toast-hud", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--title", default="", help=argparse.SUPPRESS)
    parser.add_argument("--subtitle", default="", help=argparse.SUPPRESS)
    parser.add_argument("--chips", default="", help=argparse.SUPPRESS)
    parser.add_argument("--toast-mode", default="perf", help=argparse.SUPPRESS)
    parser.add_argument("--duration", type=int, default=3400, help=argparse.SUPPRESS)
    parser.add_argument("--restore", action="store_true", help="Restore original Windows defaults and exit")
    parser.add_argument("--install-startup", action="store_true", help="Enable auto-start on Windows login")
    parser.add_argument("--uninstall-startup", action="store_true", help="Disable auto-start on Windows login")
    args, unknown = parser.parse_known_args()

    if args.toast_hud:
        from pspm_toast import render_toast

        t_mode = args.mode or args.toast_mode or "perf"
        if t_mode not in ("perf", "cool", "battery", "warn"):
            t_mode = "perf"
        chips = [c.strip() for c in args.chips.split("|") if c.strip()] if args.chips else []
        render_toast(
            title=args.title or "PSPM 2.0",
            subtitle=args.subtitle or "",
            chips=chips,
            mode=t_mode,
            duration_ms=args.duration,
        )
        return 0

    if args.mode and args.mode not in ("auto", "battery", "performance"):
        parser.error(f"invalid --mode value: {args.mode!r} (choose from 'auto', 'battery', 'performance')")

    if args.restore:
        from pspm_win_installer_utils import stop_running_pspm_processes

        stop_running_pspm_processes(exclude_self=True, allow_uac_stop=False)
        engine = PSPMEngine()
        engine.settings.mode_policy = "auto"
        engine.settings.nvidia_gpu_mode = "auto"
        engine.save_settings()
        engine.restore_windows_defaults()
        if args.uninstall_startup:
            set_startup_enabled(False)
        print("Windows defaults restored.")
        return 0

    if args.install_startup:
        ok, msg = set_startup_enabled(True)
        print(msg)
        return 0 if ok else 1

    if args.uninstall_startup:
        from pspm_win_installer_utils import stop_running_pspm_processes

        stop_running_pspm_processes(exclude_self=True, allow_uac_stop=False)
        ok, msg = set_startup_enabled(False)
        print(msg)
        return 0 if ok else 1

    engine = PSPMEngine()

    if args.gpu_apply:
        ok, msg = engine.set_nvidia_gpu_hardware_state(args.gpu_apply == "on", allow_uac=False)
        print(msg)
        return 0 if ok else 1

    if args.authorize_admin_tray:
        ok, msg = set_startup_enabled(True, elevated=True)
        print(msg)
        if ok and not args.no_relaunch:
            _stop_previous_tray_instance()
            time.sleep(0.4)
            r = subprocess.run(
                ["schtasks", "/Run", "/TN", TASK_NAME],
                capture_output=True,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
            if r.returncode != 0:
                if getattr(sys, "frozen", False):
                    cmd = [str(Path(sys.executable).resolve()), "--tray"]
                else:
                    pythonw = Path(sys.executable).with_name("pythonw.exe")
                    exe = str(pythonw if pythonw.exists() else Path(sys.executable))
                    cmd = [exe, str(BASE_DIR / "pspm_main.py"), "--tray"]
                si = subprocess.STARTUPINFO()
                si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
                si.wShowWindow = 0
                subprocess.Popen(
                    cmd,
                    cwd=str(BASE_DIR),
                    startupinfo=si,
                    creationflags=subprocess.CREATE_NO_WINDOW | subprocess.DETACHED_PROCESS,
                )
        return 0 if ok else 1

    if args.mode:
        engine.settings.mode_policy = args.mode
        engine.save_settings()

    if args.temp:
        engine.settings.ac_temp_control = normalize_temp_control(args.temp)
        engine.save_settings()

    if args.gpu:
        ok, msg = engine.apply_nvidia_gpu_mode(args.gpu, allow_uac=True)
        if not ok:
            print(msg)

    if args.status:
        import time
        time.sleep(0.25)
        snap = engine.get_snapshot()
        cpu_temp_line = (
            f"{snap.cpu_temp_c:.0f}°C ({snap.cpu_temp_source})"
            if snap.cpu_temp_c is not None
            else snap.cpu_temp_source
        )
        print(
            f"Power: {'AC' if snap.ac_connected else 'Battery'} ({snap.battery_percent}% | {snap.battery_time_str})\n"
            f"Battery Health: {snap.battery_health_str}\n"
            f"Profile: {snap.active_profile.upper()} (Policy: {snap.mode_policy.upper()})\n"
            f"Display: {snap.refresh_hz}Hz (Supported: {snap.supported_hz})\n"
            f"Overlay: {snap.overlay_name}\n"
            f"CPU: {snap.cpu_percent:.0f}% @ {snap.cpu_freq_mhz:.0f} MHz | Temp: {cpu_temp_line} | {snap.cores_summary} | DC Cap: {snap.dc_freq_cap_mhz} MHz\n"
            f"CPU Temp Control: {snap.ac_temp_status_str}\n"
            f"RAM: {snap.ram_used_gb:.1f} / {snap.ram_total_gb:.1f} GB ({snap.ram_percent:.0f}%)\n"
            f"GPU: {snap.gpu_summary}\n"
            f"NVIDIA GPU Policy: {snap.nvidia_gpu_mode.upper()} (Enabled: {snap.nvidia_gpu_enabled} | Admin: {snap.is_admin})\n"
            f"App Boost: {snap.boost_app_name or 'None'}"
        )
        return 0

    if args.diag:
        path = engine.export_diagnostics()
        print(f"Diagnostics exported to: {path}")
        return 0

    if args.test_notify:
        from pspm_toast import show_toast_async

        snap = engine.get_snapshot()
        mode = "battery" if snap.active_profile == "battery" else ("cool" if snap.ac_cool_active else "perf")
        ok = show_toast_async(
            "PSPM 2.0 HUD Alert",
            f"{snap.active_profile.title()} Mode • {snap.cores_summary}",
            chips=[f"{snap.refresh_hz}Hz", snap.ac_temp_status_str],
            mode=mode,
        )
        print("Aesthetic HUD toast triggered:" , ok)
        return 0

    if args.once:
        profile = engine.evaluate_and_apply(force=True)
        snap = engine.get_snapshot()
        print(
            f"Profile={profile} | AC={snap.ac_connected} ({snap.battery_percent}%) | "
            f"Refresh={snap.refresh_hz}Hz | {snap.cores_summary} | Temp={snap.ac_temp_status_str} | Overlay={snap.overlay_name}"
        )
        return 0

    if args.tray:
        # System Tray service: never let a non-elevated duplicate replace an already-running elevated tray
        if not _stop_previous_tray_instance():
            notify_running_tray_sync()
            return 0
        mutex_handle = ctypes.windll.kernel32.CreateMutexW(None, False, "Local\\PSPM2_Tray_SingleInstance")
        if mutex_handle and ctypes.windll.kernel32.GetLastError() == 183:  # ERROR_ALREADY_EXISTS
            ctypes.windll.kernel32.CloseHandle(mutex_handle)
            return 0
        _write_tray_pid()
        tray = PSPMTrayApp(
            engine=engine,
            on_startup_toggle=set_startup_enabled,
            is_startup_enabled=is_startup_enabled,
        )
        try:
            tray.run()
        finally:
            if mutex_handle:
                ctypes.windll.kernel32.CloseHandle(mutex_handle)
        return 0

    # Default (double-clicking PSPM2.exe) or --gui: ensure background tray is running AND open Dashboard
    _ensure_tray_running_in_background()
    dash = PSPMDashboard(
        engine=engine,
        on_startup_toggle=set_startup_enabled,
        is_startup_enabled=is_startup_enabled,
    )
    if _is_tray_running():
        notify_running_tray_sync()
    else:
        engine.evaluate_and_apply(force=True)
    dash.show()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
