"""PSPM 2.0 Entry Point & Windows Startup Management."""

from __future__ import annotations

import argparse
import os
import signal
import subprocess
import sys
from pathlib import Path
from typing import Tuple

from pspm_config import BASE_DIR
from pspm_engine import PSPMEngine
from pspm_gui import PSPMDashboard
from pspm_tray import PSPMTrayApp

STARTUP_VBS_NAME = "PSPM2_AutoStart.vbs"
TASK_NAME = "PSPM2_AutoStart"
PID_FILE = BASE_DIR / ".pspm.pid"


def _stop_previous_tray_instance() -> None:
    """Terminate ALL older PSPM 2.0 tray processes so two instances never fight over power modes."""
    import psutil

    my_pid = os.getpid()
    killed_pids = set()

    if PID_FILE.exists():
        try:
            old_pid = int(PID_FILE.read_text(encoding="utf-8").strip())
            if old_pid > 0 and old_pid != my_pid and psutil.pid_exists(old_pid):
                psutil.Process(old_pid).terminate()
                killed_pids.add(old_pid)
        except Exception:
            pass

    for proc in psutil.process_iter(["pid", "name", "cmdline"]):
        try:
            pid = proc.info["pid"]
            if pid == my_pid or pid in killed_pids:
                continue
            name = (proc.info["name"] or "").lower()
            cmd = " ".join(proc.info["cmdline"] or []).lower()
            if ("pspm_main.py" in cmd and "--tray" in cmd) or (name == "pspm2.exe" and "--tray" in cmd):
                proc.terminate()
        except Exception:
            pass


def _write_tray_pid() -> None:
    try:
        PID_FILE.write_text(str(os.getpid()), encoding="utf-8")
    except Exception:
        pass


def _get_startup_vbs_path() -> Path:
    appdata = os.environ.get("APPDATA", "")
    return Path(appdata) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup" / STARTUP_VBS_NAME


def is_startup_enabled() -> bool:
    return _get_startup_vbs_path().exists()


def set_startup_enabled(enable: bool) -> Tuple[bool, str]:
    vbs_path = _get_startup_vbs_path()
    try:
        if enable:
            if getattr(sys, "frozen", False):
                cmd_line = f'"""{sys.executable}"" --tray"'
                task_tr = f'"{sys.executable}" --tray'
            else:
                pythonw = Path(sys.executable).with_name("pythonw.exe")
                exe = str(pythonw if pythonw.exists() else Path(sys.executable))
                main_py = str(BASE_DIR / "pspm_main.py")
                cmd_line = f'"""{exe}"" ""{main_py}"" --tray"'
                task_tr = f'"{exe}" "{main_py}" --tray'
            vbs_content = (
                "WScript.Sleep 3000\n"
                'Set WshShell = CreateObject("WScript.Shell")\n'
                f'WshShell.Run {cmd_line}, 0, False\n'
            )
            vbs_path.parent.mkdir(parents=True, exist_ok=True)
            vbs_path.write_text(vbs_content, encoding="utf-8")

            # Also register Windows Task Scheduler OnLogon task for reliable boot/restart launch
            subprocess.run(
                [
                    "schtasks", "/Create", "/F",
                    "/TN", TASK_NAME,
                    "/SC", "ONLOGON",
                    "/TR", task_tr,
                ],
                capture_output=True,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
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
    parser = argparse.ArgumentParser(description="PSPM 2.0 — Dell G15 5530 Power & Performance Manager")
    parser.add_argument("--tray", action="store_true", help="Run background system tray service (default)")
    parser.add_argument("--gui", action="store_true", help="Open the interactive dashboard window")
    parser.add_argument("--once", action="store_true", help="Evaluate AC/battery state once, apply, and exit")
    parser.add_argument("--status", action="store_true", help="Print detailed hardware, battery, CPU, RAM, and GPU status")
    parser.add_argument("--diag", action="store_true", help="Export diagnostics report to pspm_diagnostics.txt")
    parser.add_argument("--mode", choices=["auto", "battery", "performance"], help="Set mode policy and apply")
    parser.add_argument("--restore", action="store_true", help="Restore original Windows defaults and exit")
    parser.add_argument("--install-startup", action="store_true", help="Enable auto-start on Windows login")
    parser.add_argument("--uninstall-startup", action="store_true", help="Disable auto-start on Windows login")
    args = parser.parse_args()

    if args.install_startup:
        ok, msg = set_startup_enabled(True)
        print(msg)
        return 0 if ok else 1

    if args.uninstall_startup:
        ok, msg = set_startup_enabled(False)
        print(msg)
        return 0 if ok else 1

    engine = PSPMEngine()

    if args.restore:
        engine.settings.mode_policy = "auto"
        engine.settings.save()
        engine.restore_windows_defaults()
        print("Windows defaults restored.")
        return 0

    if args.mode:
        engine.settings.mode_policy = args.mode
        engine.settings.save()

    if args.status:
        import time
        time.sleep(0.25)
        snap = engine.get_snapshot()
        print(
            f"Power: {'AC' if snap.ac_connected else 'Battery'} ({snap.battery_percent}% | {snap.battery_time_str})\n"
            f"Battery Health: {snap.battery_health_str}\n"
            f"Profile: {snap.active_profile.upper()} (Policy: {snap.mode_policy.upper()})\n"
            f"Display: {snap.refresh_hz}Hz (Supported: {snap.supported_hz})\n"
            f"Overlay: {snap.overlay_name}\n"
            f"CPU: {snap.cpu_percent:.0f}% @ {snap.cpu_freq_mhz:.0f} MHz | DC Cap: {snap.dc_freq_cap_mhz} MHz\n"
            f"RAM: {snap.ram_used_gb:.1f} / {snap.ram_total_gb:.1f} GB ({snap.ram_percent:.0f}%)\n"
            f"GPU: {snap.gpu_summary}\n"
            f"App Boost: {snap.boost_app_name or 'None'}"
        )
        return 0

    if args.diag:
        path = engine.export_diagnostics()
        print(f"Diagnostics exported to: {path}")
        return 0

    if args.once:
        profile = engine.evaluate_and_apply(force=True)
        snap = engine.get_snapshot()
        print(
            f"Profile={profile} | AC={snap.ac_connected} ({snap.battery_percent}%) | "
            f"Refresh={snap.refresh_hz}Hz | Overlay={snap.overlay_name}"
        )
        return 0

    if args.gui:
        dash = PSPMDashboard(
            engine=engine,
            on_startup_toggle=set_startup_enabled,
            is_startup_enabled=is_startup_enabled,
        )
        engine.evaluate_and_apply(force=True)
        dash.show()
        return 0

    # Default: System Tray service
    _stop_previous_tray_instance()
    _write_tray_pid()
    tray = PSPMTrayApp(
        engine=engine,
        on_startup_toggle=set_startup_enabled,
        is_startup_enabled=is_startup_enabled,
    )
    tray.run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
