"""PSPM 2.0 Windows Setup Wizard (creates standard per-user install in C:\\Users\\<User>\\...)."""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import threading
import tkinter as tk
import zipfile
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from typing import Callable, Optional

from PIL import Image, ImageTk

from pspm_win_installer_utils import (
    APP_DISPLAY_NAME,
    APP_PUBLISHER,
    APP_SHORTCUT_NAME,
    APP_SHORT_NAME,
    APP_VERSION,
    UNINSTALL_SHORTCUT_NAME,
    apply_wizard_chrome,
    create_shortcut,
    enable_dpi_awareness,
    get_bundle_root,
    get_default_install_dir,
    get_desktop_dir,
    get_dpi_scale,
    get_start_menu_programs_dir,
    read_installed_location,
    register_uninstall_entry,
    run_elevated_file,
    stop_running_pspm_processes,
)

BG_DARK = "#070B14"
BG_PANEL = "#0B1120"
BG_CARD = "#0E1525"
BG_INPUT = "#050810"
BORDER = "#1E293B"
TEXT_MAIN = "#F8FAFC"
TEXT_SUB = "#CBD5E1"
TEXT_MUTED = "#7C8BA1"
ACCENT = "#38BDF8"
ACCENT_HOV = "#0EA5E9"
EMERALD = "#10B981"
BTN_NEUT = "#1A243B"
BTN_NEUT_HOV = "#263556"

LICENSE_TEXT = f"""{APP_DISPLAY_NAME} (v{APP_VERSION})
End-User Software License & Hardware Safety Agreement

1. License Grant
You are granted a free personal and commercial license to install and use {APP_SHORT_NAME} on Microsoft Windows 11/10 systems.

2. What {APP_SHORT_NAME} Does
- Automatically switches display refresh rate (60Hz on Battery / 120Hz on AC) and Windows power profiles without restarting.
- Automatically manages Smart CPU-only Cooling (4100/3100 MHz ceiling in active games) while leaving NVIDIA RTX 3050 clocks/voltage/power and Dynamic Boost completely free for full FPS.
- Automatically manages Battery Mode (60Hz eco + RTX 3050 Battery Auto-Off) while holding GPU ON & display Hz unchanged during active games so sudden power cuts never crash your game.
- Backs up your initial power and display settings on first run so you can revert anytime via Restore Defaults or Control Panel Uninstall.

3. Safety Guarantee
- Does NOT modify BIOS firmware, hardware fan tables, CPU/GPU voltages, or GPU temperature/power limits.
- Does NOT stop or disable essential Windows services.

4. Warranty Disclaimer
This software is provided "AS IS", without warranty of any kind. You may uninstall it completely at any time from Windows Control Panel -> Programs and Features or Windows Settings -> Installed Apps.
"""


def install_application(
    install_dir: Path,
    create_desktop: bool = True,
    create_start_menu: bool = True,
    enable_autostart: bool = True,
    enable_gpu_admin: bool = True,
    progress_cb: Optional[Callable[[int, str], None]] = None,
) -> None:
    def _report(pct: int, msg: str) -> None:
        if progress_cb:
            progress_cb(pct, msg)

    bundle = get_bundle_root()
    payload_dir = bundle / "payload"
    if not payload_dir.exists():
        payload_dir = bundle

    src_zip = payload_dir / "PSPM2_payload.zip"
    src_app = payload_dir / "PSPM2.exe"
    src_internal = payload_dir / "_internal"
    src_uninst = payload_dir / "PSPM2_Uninstall.exe"
    src_icon = payload_dir / "pspm_app.ico"
    src_settings = payload_dir / "pspm_settings.json"

    if not src_zip.exists() and not src_app.exists():
        raise FileNotFoundError(f"Bundled application payload missing: {src_zip}")

    _report(10, "Stopping any running PSPM 2.0 instances...")
    stop_running_pspm_processes(exclude_self=True)

    _report(25, f"Creating install folder: {install_dir}")
    install_dir.mkdir(parents=True, exist_ok=True)

    dst_app = install_dir / "PSPM2.exe"
    dst_internal = install_dir / "_internal"
    dst_uninst = install_dir / "PSPM2_Uninstall.exe"
    dst_icon = install_dir / "pspm_app.ico"
    dst_settings = install_dir / "pspm_settings.json"

    _report(45, "Installing PSPM2.exe (fast direct-launch runtime)...")
    if src_zip.exists():
        if dst_internal.exists():
            shutil.rmtree(dst_internal, ignore_errors=True)
        if dst_app.exists():
            try:
                dst_app.unlink()
            except Exception:
                pass
        root_resolved = install_dir.resolve()
        with zipfile.ZipFile(src_zip, "r") as zf:
            members = [m for m in zf.infolist() if not (m.filename == "pspm_settings.json" and dst_settings.exists())]
            total = max(1, len(members))
            for idx, member in enumerate(members, 1):
                target = (install_dir / member.filename).resolve()
                try:
                    target.relative_to(root_resolved)
                except ValueError as exc:
                    raise ValueError(f"Unsafe zip entry path: {member.filename}") from exc
                if member.is_dir():
                    target.mkdir(parents=True, exist_ok=True)
                else:
                    target.parent.mkdir(parents=True, exist_ok=True)
                    with zf.open(member, "r") as src_f, open(target, "wb") as dst_f:
                        shutil.copyfileobj(src_f, dst_f)
                if idx % 25 == 0 or idx == total:
                    _report(45 + int(15 * (idx / total)), "Unpacking PSPM 2.0 runtime...")
    else:
        shutil.copy2(src_app, dst_app)
        if src_internal.exists():
            if dst_internal.exists():
                shutil.rmtree(dst_internal, ignore_errors=True)
            shutil.copytree(src_internal, dst_internal)

    _report(60, "Installing PSPM2_Uninstall.exe and application icon...")
    if src_uninst.exists():
        shutil.copy2(src_uninst, dst_uninst)
    if src_icon.exists():
        shutil.copy2(src_icon, dst_icon)
    if src_settings.exists() and not dst_settings.exists():
        shutil.copy2(src_settings, dst_settings)

    _report(75, "Creating Windows shortcuts...")
    if create_desktop:
        create_shortcut(
            get_desktop_dir() / APP_SHORTCUT_NAME,
            dst_app,
            working_dir=install_dir,
            icon_path=dst_icon,
            description=APP_DISPLAY_NAME,
        )

    if create_start_menu:
        programs_dir = get_start_menu_programs_dir()
        # Top-level Start Menu entry so it appears directly in Windows Apps with its icon
        create_shortcut(
            programs_dir / APP_SHORTCUT_NAME,
            dst_app,
            working_dir=install_dir,
            icon_path=dst_icon,
            description=APP_DISPLAY_NAME,
        )
        # Also create Start Menu group with Uninstall shortcut
        group_dir = programs_dir / APP_SHORT_NAME
        create_shortcut(
            group_dir / APP_SHORTCUT_NAME,
            dst_app,
            working_dir=install_dir,
            icon_path=dst_icon,
            description=APP_DISPLAY_NAME,
        )
        if dst_uninst.exists():
            create_shortcut(
                group_dir / UNINSTALL_SHORTCUT_NAME,
                dst_uninst,
                working_dir=install_dir,
                icon_path=dst_icon,
                description=f"Uninstall {APP_SHORT_NAME}",
            )

    _report(88, "Registering in Windows Control Panel & Installed Apps...")
    register_uninstall_entry(
        install_dir=install_dir,
        exe_path=dst_app,
        uninstall_exe=dst_uninst if dst_uninst.exists() else dst_app,
        icon_path=dst_icon,
    )

    if enable_gpu_admin:
        _report(94, "Requesting 1-time Admin approval for silent NVIDIA GPU Auto-Off...")
        if not run_elevated_file(dst_app, "--authorize-admin-tray --no-relaunch"):
            _report(96, "Admin approval skipped; enabling standard user auto-start...")
            if enable_autostart:
                subprocess.run(
                    [str(dst_app), "--install-startup"],
                    capture_output=True,
                    timeout=10,
                    creationflags=subprocess.CREATE_NO_WINDOW,
                )
    elif enable_autostart:
        _report(95, "Enabling Windows login auto-start...")
        subprocess.run(
            [str(dst_app), "--install-startup"],
            capture_output=True,
            timeout=10,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )

    _report(100, "Installation completed successfully!")


def launch_installed_app(install_dir: Path) -> None:
    exe_path = install_dir / "PSPM2.exe"
    if exe_path.exists():
        # If elevated Task Scheduler tray exists, start elevated tray first so GPU Auto-Off works immediately
        q = subprocess.run(
            ["schtasks", "/Query", "/TN", "PSPM2_AutoStart"],
            capture_output=True,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        if q.returncode == 0:
            subprocess.run(
                ["schtasks", "/Run", "/TN", "PSPM2_AutoStart"],
                capture_output=True,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
            subprocess.Popen(
                [str(exe_path), "--gui"],
                cwd=str(install_dir),
                creationflags=subprocess.DETACHED_PROCESS,
            )
        else:
            subprocess.Popen(
                [str(exe_path)],
                cwd=str(install_dir),
                creationflags=subprocess.DETACHED_PROCESS,
            )


class SetupWizardApp:
    """Standard multi-step Windows Setup Wizard UI."""

    def __init__(self) -> None:
        enable_dpi_awareness()
        self.root = tk.Tk()
        self.root.title(f"{APP_SHORT_NAME} Setup")
        scale = get_dpi_scale(self.root)
        w = int(round(680 * scale))
        h = int(round(520 * scale))
        self.root.geometry(f"{w}x{h}")
        self.root.minsize(w, h)
        self.root.configure(bg=BG_DARK)
        self._scale = scale

        bundle = get_bundle_root()
        icon_path = bundle / "payload" / "pspm_app.ico"
        if not icon_path.exists():
            icon_path = bundle / "pspm_app.ico"
        self.icon_path = icon_path
        apply_wizard_chrome(self.root, icon_path)

        existing = read_installed_location()
        default_dir = existing if existing else get_default_install_dir()

        self.step = 0
        self.agree_var = tk.BooleanVar(value=False)
        self.dir_var = tk.StringVar(value=str(default_dir))
        self.desktop_var = tk.BooleanVar(value=True)
        self.startmenu_var = tk.BooleanVar(value=True)
        self.autostart_var = tk.BooleanVar(value=True)
        self.gpu_admin_var = tk.BooleanVar(value=True)
        self.launch_var = tk.BooleanVar(value=True)
        self.space_var = tk.StringVar(value="")
        self.prog_status_var = tk.StringVar(value="Preparing installation...")
        self.prog_pct = tk.IntVar(value=0)
        self._installing = False
        self._icon_photo: Optional[ImageTk.PhotoImage] = None

        self._build_layout()
        self._update_space_info()
        self._show_step(0)

    def _build_layout(self) -> None:
        s = lambda v: max(1, int(round(v * self._scale)))
        # Top Header Banner
        hdr = tk.Frame(self.root, bg=BG_PANEL, padx=s(20), pady=s(14))
        hdr.pack(side=tk.TOP, fill=tk.X)
        tk.Frame(self.root, bg=BORDER, height=1).pack(side=tk.TOP, fill=tk.X)

        if self.icon_path.exists():
            try:
                ico_sz = s(42)
                pil_img = Image.open(self.icon_path).resize((ico_sz, ico_sz), Image.LANCZOS)
                self._icon_photo = ImageTk.PhotoImage(pil_img, master=self.root)
                tk.Label(hdr, image=self._icon_photo, bg=BG_PANEL).pack(side=tk.LEFT, padx=(0, s(14)))
            except Exception:
                pass

        h_col = tk.Frame(hdr, bg=BG_PANEL)
        h_col.pack(side=tk.LEFT, fill=tk.X, expand=True)
        self.hdr_title = tk.Label(h_col, text=f"{APP_SHORT_NAME} Setup Wizard", bg=BG_PANEL, fg=TEXT_MAIN, font=("Segoe UI", 13, "bold"), anchor="w")
        self.hdr_title.pack(fill=tk.X)
        self.hdr_sub = tk.Label(h_col, text="", bg=BG_PANEL, fg=ACCENT, font=("Segoe UI", 9), anchor="w")
        self.hdr_sub.pack(fill=tk.X)

        # Bottom Navigation Bar MUST be packed BEFORE expanding body so buttons never clip
        footer = tk.Frame(self.root, bg=BG_PANEL, padx=s(20), pady=s(12))
        footer.pack(side=tk.BOTTOM, fill=tk.X)
        tk.Frame(self.root, bg=BORDER, height=1).pack(side=tk.BOTTOM, fill=tk.X)

        tk.Label(footer, text=f"v{APP_VERSION} • {APP_PUBLISHER}", bg=BG_PANEL, fg=TEXT_MUTED, font=("Segoe UI", 8)).pack(side=tk.LEFT)

        self.cancel_btn = self._btn(footer, "Cancel", BTN_NEUT, BTN_NEUT_HOV, self._on_cancel)
        self.cancel_btn.pack(side=tk.RIGHT)

        self.next_btn = self._btn(footer, "Next >", "#0284C7", ACCENT_HOV, self._on_next)
        self.next_btn.pack(side=tk.RIGHT, padx=(0, s(8)))

        self.back_btn = self._btn(footer, "< Back", BTN_NEUT, BTN_NEUT_HOV, self._on_back)
        self.back_btn.pack(side=tk.RIGHT, padx=(0, s(8)))

        # Center Body Container
        self.body = tk.Frame(self.root, bg=BG_DARK, padx=s(24), pady=s(16))
        self.body.pack(side=tk.TOP, fill=tk.BOTH, expand=True)

        self.pages = [
            self._build_welcome_page(),
            self._build_license_page(),
            self._build_location_page(),
            self._build_tasks_page(),
            self._build_progress_page(),
            self._build_finish_page(),
        ]

    @staticmethod
    def _btn(parent, text: str, bg: str, hov: str, cmd) -> tk.Button:
        return tk.Button(
            parent,
            text=text,
            bg=bg,
            fg=TEXT_MAIN,
            activebackground=hov,
            activeforeground=TEXT_MAIN,
            relief="flat",
            bd=0,
            padx=18,
            pady=6,
            font=("Segoe UI", 9, "bold"),
            cursor="hand2",
            command=cmd,
        )

    def _build_welcome_page(self) -> tk.Frame:
        f = tk.Frame(self.body, bg=BG_DARK)
        tk.Label(
            f,
            text=f"Welcome to the {APP_SHORT_NAME} Setup Wizard",
            bg=BG_DARK,
            fg=TEXT_MAIN,
            font=("Segoe UI", 14, "bold"),
            anchor="w",
        ).pack(fill=tk.X, pady=(4, 10))
        tk.Label(
            f,
            text=(
                f"This wizard will install {APP_DISPLAY_NAME} onto your Windows PC.\n\n"
                "Included features:\n"
                "  • Automatic Battery (60Hz) & AC Performance (120Hz) switching\n"
                "  • Automatic NVIDIA GPU turn-OFF on Battery (with ON / OFF / Auto modes)\n"
                "  • 80–85°C CPU-only Game Mode (lag-free gaming; RTX 3050 GPU untouched)\n"
                "  • 14-Core unparking & Dell EC PROCHOT voltage guard\n"
                "  • Desktop icon, Windows Start Menu app entry & Control Panel uninstaller\n\n"
                "Click Next to continue."
            ),
            bg=BG_DARK,
            fg=TEXT_SUB,
            font=("Segoe UI", 9),
            justify="left",
            anchor="nw",
        ).pack(fill=tk.BOTH, expand=True)
        return f

    def _build_license_page(self) -> tk.Frame:
        f = tk.Frame(self.body, bg=BG_DARK)
        tk.Label(
            f,
            text="Please review the License & Safety Agreement before installing:",
            bg=BG_DARK,
            fg=TEXT_SUB,
            font=("Segoe UI", 9),
            anchor="w",
        ).pack(side=tk.TOP, fill=tk.X, pady=(0, 8))

        # Pack Agree checkbox at bottom BEFORE the scrollable Text so it is never pushed out of view
        tk.Checkbutton(
            f,
            text="I accept the terms of the License Agreement (Agree)",
            variable=self.agree_var,
            bg=BG_DARK,
            fg=TEXT_MAIN,
            selectcolor=BG_INPUT,
            activebackground=BG_DARK,
            activeforeground=TEXT_MAIN,
            font=("Segoe UI", 9, "bold"),
            anchor="w",
            command=self._refresh_nav_buttons,
        ).pack(side=tk.BOTTOM, fill=tk.X, pady=(8, 0))

        box = tk.Frame(f, bg=BG_INPUT, highlightbackground=BORDER, highlightthickness=1)
        box.pack(side=tk.TOP, fill=tk.BOTH, expand=True)
        sb = tk.Scrollbar(box)
        sb.pack(side=tk.RIGHT, fill=tk.Y)
        txt = tk.Text(
            box,
            height=9,
            bg=BG_INPUT,
            fg=TEXT_SUB,
            font=("Segoe UI", 9),
            wrap=tk.WORD,
            bd=8,
            relief="flat",
            yscrollcommand=sb.set,
        )
        txt.insert("1.0", LICENSE_TEXT)
        txt.config(state=tk.DISABLED)
        txt.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        sb.config(command=txt.yview)
        return f

    def _build_location_page(self) -> tk.Frame:
        f = tk.Frame(self.body, bg=BG_DARK)
        tk.Label(
            f,
            text=(
                f"Setup will install {APP_SHORT_NAME} in the user folder below on your C: drive.\n"
                "To install in a different folder, click Browse. Click Next to continue."
            ),
            bg=BG_DARK,
            fg=TEXT_SUB,
            font=("Segoe UI", 9),
            justify="left",
            anchor="w",
        ).pack(fill=tk.X, pady=(0, 14))

        card = tk.Frame(f, bg=BG_CARD, highlightbackground=BORDER, highlightthickness=1, padx=14, pady=14)
        card.pack(fill=tk.X)
        tk.Label(card, text="Destination Folder (C:\\Users\\...):", bg=BG_CARD, fg=ACCENT, font=("Segoe UI", 8, "bold"), anchor="w").pack(fill=tk.X, pady=(0, 6))

        row = tk.Frame(card, bg=BG_CARD)
        row.pack(fill=tk.X)
        entry = tk.Entry(
            row,
            textvariable=self.dir_var,
            bg=BG_INPUT,
            fg=TEXT_MAIN,
            insertbackground=TEXT_MAIN,
            relief="flat",
            highlightbackground=BORDER,
            highlightthickness=1,
            font=("Consolas", 9),
        )
        entry.pack(side=tk.LEFT, fill=tk.X, expand=True, ipady=5, padx=(0, 8))
        entry.bind("<KeyRelease>", lambda _e: self._update_space_info())

        self._btn(row, "Browse...", BTN_NEUT, BTN_NEUT_HOV, self._browse_dir).pack(side=tk.LEFT)

        tk.Label(f, textvariable=self.space_var, bg=BG_DARK, fg=TEXT_MUTED, font=("Segoe UI", 8), anchor="w").pack(fill=tk.X, pady=(12, 0))
        return f

    def _build_tasks_page(self) -> tk.Frame:
        f = tk.Frame(self.body, bg=BG_DARK)
        tk.Label(
            f,
            text=f"Select additional tasks for {APP_SHORT_NAME}, then click Install:",
            bg=BG_DARK,
            fg=TEXT_SUB,
            font=("Segoe UI", 9),
            anchor="w",
        ).pack(fill=tk.X, pady=(0, 12))

        card = tk.Frame(f, bg=BG_CARD, highlightbackground=BORDER, highlightthickness=1, padx=16, pady=14)
        card.pack(fill=tk.X)

        for var, label in (
            (self.desktop_var, "Create a Desktop shortcut (App icon on Desktop)"),
            (self.startmenu_var, "Create Windows Start Menu shortcuts (Windows Apps list)"),
            (self.autostart_var, "Automatically start PSPM 2.0 in System Tray on Windows login"),
            (self.gpu_admin_var, "Auto-turn OFF NVIDIA GPU on Battery (1-time Admin approval)"),
        ):
            tk.Checkbutton(
                card,
                text=label,
                variable=var,
                bg=BG_CARD,
                fg=TEXT_MAIN,
                selectcolor=BG_INPUT,
                activebackground=BG_CARD,
                activeforeground=TEXT_MAIN,
                font=("Segoe UI", 9),
                anchor="w",
                pady=5,
            ).pack(fill=tk.X)

        tk.Label(
            f,
            text="Control Panel -> Programs & Features uninstaller registration is automatically included.",
            bg=BG_DARK,
            fg=EMERALD,
            font=("Segoe UI", 8),
            anchor="w",
        ).pack(fill=tk.X, pady=(12, 0))
        return f

    def _build_progress_page(self) -> tk.Frame:
        f = tk.Frame(self.body, bg=BG_DARK)
        tk.Label(
            f,
            text=f"Installing {APP_SHORT_NAME}...",
            bg=BG_DARK,
            fg=TEXT_MAIN,
            font=("Segoe UI", 12, "bold"),
            anchor="w",
        ).pack(fill=tk.X, pady=(16, 10))
        tk.Label(f, textvariable=self.prog_status_var, bg=BG_DARK, fg=ACCENT, font=("Segoe UI", 9), anchor="w").pack(fill=tk.X, pady=(0, 10))
        self.pb = ttk.Progressbar(f, maximum=100, variable=self.prog_pct)
        self.pb.pack(fill=tk.X, pady=(0, 14))
        self.install_log = tk.Text(
            f,
            height=6,
            bg=BG_INPUT,
            fg=TEXT_SUB,
            font=("Consolas", 8),
            relief="flat",
            highlightbackground=BORDER,
            highlightthickness=1,
            state=tk.DISABLED,
        )
        self.install_log.pack(fill=tk.BOTH, expand=True)
        return f

    def _build_finish_page(self) -> tk.Frame:
        f = tk.Frame(self.body, bg=BG_DARK)
        tk.Label(
            f,
            text=f"Completing the {APP_SHORT_NAME} Setup Wizard",
            bg=BG_DARK,
            fg=EMERALD,
            font=("Segoe UI", 14, "bold"),
            anchor="w",
        ).pack(fill=tk.X, pady=(8, 10))
        self.finish_summary = tk.Label(
            f,
            text="",
            bg=BG_DARK,
            fg=TEXT_SUB,
            font=("Segoe UI", 9),
            justify="left",
            anchor="w",
        )
        self.finish_summary.pack(fill=tk.X, pady=(0, 16))

        tk.Checkbutton(
            f,
            text=f"Launch {APP_SHORT_NAME} now",
            variable=self.launch_var,
            bg=BG_DARK,
            fg=TEXT_MAIN,
            selectcolor=BG_INPUT,
            activebackground=BG_DARK,
            activeforeground=TEXT_MAIN,
            font=("Segoe UI", 9, "bold"),
            anchor="w",
        ).pack(fill=tk.X)
        return f

    def _browse_dir(self) -> None:
        chosen = filedialog.askdirectory(initialdir=str(Path.home()), title=f"Choose Install Folder for {APP_SHORT_NAME}")
        if chosen:
            p = Path(chosen)
            if p.name.lower() != "pspm 2.0":
                p = p / "PSPM 2.0"
            self.dir_var.set(str(p))
            self._update_space_info()

    def _update_space_info(self) -> None:
        try:
            target = Path(self.dir_var.get() or str(get_default_install_dir()))
            probe = target
            while not probe.exists() and probe.parent != probe:
                probe = probe.parent
            import shutil as _sh
            free_gb = _sh.disk_usage(probe).free / (1024 ** 3)
            self.space_var.set(f"Required space: ~35 MB   •   Available space on drive: {free_gb:.1f} GB")
        except Exception:
            self.space_var.set("Required space: ~35 MB")

    def _show_step(self, step_idx: int) -> None:
        self.step = step_idx
        for idx, page in enumerate(self.pages):
            if idx == step_idx:
                page.pack(fill=tk.BOTH, expand=True)
            else:
                page.pack_forget()

        subtitles = (
            "Step 1 of 5 — Welcome",
            "Step 2 of 5 — License Agreement",
            "Step 3 of 5 — Install Location (C:\\Users\\...)",
            "Step 4 of 5 — Shortcuts & Auto-Start",
            "Installing PSPM 2.0...",
            "Installation Complete",
        )
        self.hdr_sub.set(subtitles[step_idx]) if hasattr(self.hdr_sub, "set") else self.hdr_sub.config(text=subtitles[step_idx])
        self._refresh_nav_buttons()

    def _refresh_nav_buttons(self) -> None:
        if self.step == 0:
            self.back_btn.config(state=tk.DISABLED)
            self.next_btn.config(state=tk.NORMAL, text="Next >")
            self.cancel_btn.config(state=tk.NORMAL)
        elif self.step == 1:
            self.back_btn.config(state=tk.NORMAL)
            self.next_btn.config(state=tk.NORMAL if self.agree_var.get() else tk.DISABLED, text="Next >")
            self.cancel_btn.config(state=tk.NORMAL)
        elif self.step == 2:
            self.back_btn.config(state=tk.NORMAL)
            self.next_btn.config(state=tk.NORMAL, text="Next >")
            self.cancel_btn.config(state=tk.NORMAL)
        elif self.step == 3:
            self.back_btn.config(state=tk.NORMAL)
            self.next_btn.config(state=tk.NORMAL, text="Install")
            self.cancel_btn.config(state=tk.NORMAL)
        elif self.step == 4:
            self.back_btn.config(state=tk.DISABLED)
            self.next_btn.config(state=tk.DISABLED, text="Installing...")
            self.cancel_btn.config(state=tk.DISABLED)
        elif self.step == 5:
            self.back_btn.config(state=tk.DISABLED)
            self.next_btn.config(state=tk.NORMAL, text="Finish")
            self.cancel_btn.config(state=tk.DISABLED)

    def _on_back(self) -> None:
        if self.step > 0 and not self._installing:
            self._show_step(self.step - 1)

    def _on_cancel(self) -> None:
        if not self._installing:
            if messagebox.askyesno(f"{APP_SHORT_NAME} Setup", "Exit PSPM 2.0 Setup?", parent=self.root):
                self.root.destroy()

    def _on_next(self) -> None:
        if self.step == 1 and not self.agree_var.get():
            return
        if self.step == 2:
            raw = self.dir_var.get().strip()
            if not raw:
                messagebox.showwarning(f"{APP_SHORT_NAME} Setup", "Please choose an installation folder.", parent=self.root)
                return
        if self.step == 3:
            self._start_install()
            return
        if self.step == 5:
            if self.launch_var.get():
                launch_installed_app(Path(self.dir_var.get().strip()))
            self.root.destroy()
            return
        self._show_step(self.step + 1)

    def _append_log(self, msg: str) -> None:
        self.install_log.config(state=tk.NORMAL)
        self.install_log.insert(tk.END, f"• {msg}\n")
        self.install_log.see(tk.END)
        self.install_log.config(state=tk.DISABLED)

    def _start_install(self) -> None:
        self._installing = True
        self._show_step(4)
        install_dir = Path(self.dir_var.get().strip())

        def _worker() -> None:
            try:
                def _cb(pct: int, msg: str) -> None:
                    self.root.after(0, lambda p=pct, m=msg: (
                        self.prog_pct.set(p),
                        self.prog_status_var.set(m),
                        self._append_log(m),
                    ))

                install_application(
                    install_dir=install_dir,
                    create_desktop=bool(self.desktop_var.get()),
                    create_start_menu=bool(self.startmenu_var.get()),
                    enable_autostart=bool(self.autostart_var.get()),
                    enable_gpu_admin=bool(self.gpu_admin_var.get()),
                    progress_cb=_cb,
                )

                def _done() -> None:
                    self._installing = False
                    self.finish_summary.config(
                        text=(
                            f"{APP_SHORT_NAME} has been installed on your computer:\n"
                            f"  • Location: {install_dir}\n"
                            "  • Shortcuts: Desktop & Windows Start Menu\n"
                            "  • Uninstall: Available in Control Panel -> Programs & Features\n\n"
                            "Click Finish to exit Setup."
                        )
                    )
                    self._show_step(5)

                self.root.after(250, _done)
            except Exception as exc:
                def _err() -> None:
                    self._installing = False
                    messagebox.showerror(f"{APP_SHORT_NAME} Setup Error", f"Installation failed:\n{exc}", parent=self.root)
                    self._show_step(3)

                self.root.after(0, _err)

        threading.Thread(target=_worker, daemon=True).start()

    def run(self) -> int:
        self.root.mainloop()
        return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="PSPM 2.0 Windows Setup Installer")
    parser.add_argument("--silent", action="store_true", help="Install silently without UI")
    parser.add_argument("--dir", help="Target install folder")
    parser.add_argument("--no-desktop", action="store_true", help="Skip desktop shortcut")
    parser.add_argument("--no-startmenu", action="store_true", help="Skip start menu shortcut")
    parser.add_argument("--no-autostart", action="store_true", help="Skip Windows login auto-start")
    parser.add_argument("--gpu-admin", action="store_true", help="Request Admin approval for silent GPU Auto-Off during silent install")
    parser.add_argument("--launch", action="store_true", help="Launch app after silent install")
    args = parser.parse_args()

    if args.silent:
        target = Path(args.dir) if args.dir else get_default_install_dir()
        install_application(
            install_dir=target,
            create_desktop=not args.no_desktop,
            create_start_menu=not args.no_startmenu,
            enable_autostart=not args.no_autostart,
            enable_gpu_admin=bool(args.gpu_admin),
        )
        if args.launch:
            launch_installed_app(target)
        return 0

    return SetupWizardApp().run()


if __name__ == "__main__":
    raise SystemExit(main())
