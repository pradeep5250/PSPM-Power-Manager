"""PSPM 2.0 Windows Control Panel / Installed Apps Uninstaller."""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tkinter as tk
from pathlib import Path
from tkinter import messagebox, ttk

from pspm_win_installer_utils import (
    APP_DISPLAY_NAME,
    APP_SHORT_NAME,
    apply_wizard_chrome,
    enable_dpi_awareness,
    get_bundle_root,
    get_default_install_dir,
    get_dpi_scale,
    read_installed_location,
    remove_shortcuts_and_startup,
    remove_uninstall_entry,
    run_elevated_file,
    stop_running_pspm_processes,
)

BG_DARK = "#070B14"
BG_CARD = "#0E1525"
TEXT_MAIN = "#F8FAFC"
TEXT_SUB = "#94A3B8"
ACCENT = "#38BDF8"
DANGER = "#DC2626"
DANGER_HOV = "#EF4444"
BTN_NEUT = "#1A243B"
BTN_NEUT_HOV = "#263556"


def _resolve_install_dir() -> Path:
    if getattr(sys, "frozen", False):
        exe_dir = Path(sys.executable).resolve().parent
        if (exe_dir / "PSPM2.exe").exists():
            return exe_dir
    reg_dir = read_installed_location()
    if reg_dir and reg_dir.exists():
        return reg_dir
    return get_default_install_dir()


def _schedule_self_delete(install_dir: Path) -> None:
    """Delete remaining files and install_dir after this uninstaller process exits."""
    if not install_dir.exists():
        return
    try:
        running_inside = getattr(sys, "frozen", False) and (
            Path(sys.executable).resolve().parent == install_dir.resolve()
        )
    except Exception:
        running_inside = False

    if not running_inside:
        shutil.rmtree(install_dir, ignore_errors=True)
        return

    import tempfile

    bat_path = Path(tempfile.gettempdir()) / f"pspm_uninst_cleanup_{os.getpid()}.cmd"
    target = str(install_dir.resolve())
    bat_content = (
        "@echo off\r\n"
        "for /L %%i in (1,1,12) do (\r\n"
        f'    if not exist "{target}" goto done\r\n'
        f'    rmdir /S /Q "{target}" >nul 2>&1\r\n'
        "    ping -n 2 127.0.0.1 >nul\r\n"
        ")\r\n"
        ":done\r\n"
        'del /F /Q "%~f0" >nul 2>&1\r\n'
    )
    bat_path.write_text(bat_content, encoding="utf-8")

    si = subprocess.STARTUPINFO()
    si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    si.wShowWindow = 0
    subprocess.Popen(
        ["cmd.exe", "/C", str(bat_path)],
        cwd=os.environ.get("TEMP", str(Path.home())),
        startupinfo=si,
        creationflags=subprocess.CREATE_NO_WINDOW | subprocess.DETACHED_PROCESS,
    )


def perform_uninstall(install_dir: Path, restore_defaults: bool = True) -> None:
    stop_running_pspm_processes(exclude_self=True, allow_uac_stop=False)

    app_exe = install_dir / "PSPM2.exe"
    if app_exe.exists():
        # Check if elevated PSPM2 processes, scheduled task, or disabled GPU require one single UAC call
        q = subprocess.run(
            ["schtasks", "/Query", "/TN", "PSPM2_AutoStart"],
            capture_output=True,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        still_running = False
        import psutil
        for proc in psutil.process_iter(["pid", "name"]):
            try:
                if (proc.info["name"] or "").lower() == "pspm2.exe" and proc.info["pid"] not in (os.getpid(), os.getppid()):
                    still_running = True
                    break
            except Exception:
                continue

        if q.returncode == 0 or still_running:
            params = "--restore --uninstall-startup" if restore_defaults else "--uninstall-startup"
            if not run_elevated_file(app_exe, params, wait_ms=35000):
                # User declined or UAC unavailable: attempt best-effort non-admin cleanup
                subprocess.run(
                    [str(app_exe), "--uninstall-startup"],
                    capture_output=True,
                    timeout=10,
                    creationflags=subprocess.CREATE_NO_WINDOW,
                )
        else:
            if restore_defaults:
                subprocess.run(
                    [str(app_exe), "--restore"],
                    capture_output=True,
                    timeout=40,
                    creationflags=subprocess.CREATE_NO_WINDOW,
                )
            subprocess.run(
                [str(app_exe), "--uninstall-startup"],
                capture_output=True,
                timeout=10,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )

    stop_running_pspm_processes(exclude_self=True, allow_uac_stop=False)
    remove_shortcuts_and_startup()
    remove_uninstall_entry()

    # Remove files except our own locked exe (which _schedule_self_delete cleans up cleanly)
    self_exe = Path(sys.executable).resolve() if getattr(sys, "frozen", False) else None
    if install_dir.exists():
        for item in list(install_dir.iterdir()):
            if self_exe and item.resolve() == self_exe:
                continue
            try:
                if item.is_dir():
                    shutil.rmtree(item, ignore_errors=True)
                else:
                    item.unlink(missing_ok=True)
            except Exception:
                pass
    _schedule_self_delete(install_dir)


def run_gui_uninstall(install_dir: Path) -> int:
    enable_dpi_awareness()
    root = tk.Tk()
    root.title(f"Uninstall {APP_SHORT_NAME}")
    scale = get_dpi_scale(root)
    uw, uh = int(round(520 * scale)), int(round(320 * scale))
    root.geometry(f"{uw}x{uh}")
    root.minsize(uw, uh)
    root.configure(bg=BG_DARK)

    icon_path = install_dir / "pspm_app.ico"
    if not icon_path.exists():
        icon_path = get_bundle_root() / "pspm_app.ico"
    apply_wizard_chrome(root, icon_path)

    s = lambda v: max(1, int(round(v * scale)))
    card = tk.Frame(root, bg=BG_CARD, highlightbackground="#1E293B", highlightthickness=1, padx=s(22), pady=s(18))
    card.pack(fill=tk.BOTH, expand=True, padx=s(16), pady=s(16))

    btn_row = tk.Frame(card, bg=BG_CARD)
    btn_row.pack(fill=tk.X, side=tk.BOTTOM, pady=(s(8), 0))

    tk.Label(
        card,
        text=f"Uninstall {APP_SHORT_NAME}",
        bg=BG_CARD,
        fg=TEXT_MAIN,
        font=("Segoe UI", 14, "bold"),
        anchor="w",
    ).pack(fill=tk.X)

    tk.Label(
        card,
        text=f"{APP_DISPLAY_NAME}\nInstalled in: {install_dir}",
        bg=BG_CARD,
        fg=TEXT_SUB,
        font=("Segoe UI", 9),
        justify="left",
        anchor="w",
    ).pack(fill=tk.X, pady=(s(6), s(12)))

    restore_var = tk.BooleanVar(value=True)
    chk = tk.Checkbutton(
        card,
        text="Restore Windows default power & display settings before removing",
        variable=restore_var,
        bg=BG_CARD,
        fg=TEXT_MAIN,
        selectcolor=BG_DARK,
        activebackground=BG_CARD,
        activeforeground=TEXT_MAIN,
        font=("Segoe UI", 9),
        anchor="w",
    )
    chk.pack(fill=tk.X, pady=(0, s(10)))

    status_var = tk.StringVar(value="Click Uninstall to remove shortcuts, startup entries, and app files.")
    tk.Label(card, textvariable=status_var, bg=BG_CARD, fg=ACCENT, font=("Segoe UI", 8), anchor="w").pack(fill=tk.X)

    pb = ttk.Progressbar(card, mode="indeterminate")
    pb.pack(fill=tk.X, pady=(s(8), s(10)))

    state = {"done": False}

    def _on_uninstall() -> None:
        if state["done"]:
            root.destroy()
            return
        uninst_btn.config(state=tk.DISABLED)
        cancel_btn.config(state=tk.DISABLED)
        chk.config(state=tk.DISABLED)
        status_var.set("Restoring Windows defaults and removing PSPM 2.0...")
        pb.start(12)
        root.update()
        try:
            perform_uninstall(install_dir, restore_defaults=bool(restore_var.get()))
            pb.stop()
            pb.config(mode="determinate", value=100)
            status_var.set("PSPM 2.0 has been completely uninstalled.")
            state["done"] = True
            messagebox.showinfo(
                f"{APP_SHORT_NAME} Uninstaller",
                "PSPM 2.0 was cleanly uninstalled from Windows.",
                parent=root,
            )
            root.destroy()
        except Exception as exc:
            pb.stop()
            uninst_btn.config(state=tk.NORMAL)
            cancel_btn.config(state=tk.NORMAL)
            chk.config(state=tk.NORMAL)
            messagebox.showerror(f"{APP_SHORT_NAME} Uninstaller", f"Uninstall error:\n{exc}", parent=root)

    cancel_btn = tk.Button(
        btn_row,
        text="Cancel",
        bg=BTN_NEUT,
        fg=TEXT_MAIN,
        activebackground=BTN_NEUT_HOV,
        activeforeground=TEXT_MAIN,
        relief="flat",
        bd=0,
        padx=18,
        pady=7,
        font=("Segoe UI", 9, "bold"),
        cursor="hand2",
        command=root.destroy,
    )
    cancel_btn.pack(side=tk.RIGHT)

    uninst_btn = tk.Button(
        btn_row,
        text="Uninstall",
        bg=DANGER,
        fg=TEXT_MAIN,
        activebackground=DANGER_HOV,
        activeforeground=TEXT_MAIN,
        relief="flat",
        bd=0,
        padx=18,
        pady=7,
        font=("Segoe UI", 9, "bold"),
        cursor="hand2",
        command=_on_uninstall,
    )
    uninst_btn.pack(side=tk.RIGHT, padx=(0, 8))

    root.mainloop()
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="PSPM 2.0 Uninstaller")
    parser.add_argument("--quiet", action="store_true", help="Uninstall silently without UI")
    parser.add_argument("--no-restore", action="store_true", help="Skip restoring Windows defaults")
    parser.add_argument("--dir", help="Override target install directory")
    args = parser.parse_args()

    install_dir = Path(args.dir) if args.dir else _resolve_install_dir()
    if args.quiet:
        perform_uninstall(install_dir, restore_defaults=not args.no_restore)
        return 0
    return run_gui_uninstall(install_dir)


if __name__ == "__main__":
    raise SystemExit(main())

