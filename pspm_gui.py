"""PSPM 2.0 Tkinter Dashboard UI."""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk, messagebox
from typing import Callable, Optional

from pspm_config import APP_TITLE
from pspm_engine import PSPMEngine


class PSPMDashboard:
    """Interactive control and telemetry dashboard for PSPM 2.0."""

    def __init__(
        self,
        engine: PSPMEngine,
        on_mode_change: Optional[Callable[[str], None]] = None,
        on_startup_toggle: Optional[Callable[[bool], Tuple[bool, str]]] = None,
        is_startup_enabled: Optional[Callable[[], bool]] = None,
    ) -> None:
        self.engine = engine
        self.on_mode_change = on_mode_change
        self.on_startup_toggle = on_startup_toggle
        self.is_startup_enabled = is_startup_enabled
        self.root: Optional[tk.Tk] = None
        self._running = False

    def show(self) -> None:
        if self.root is not None and self._running:
            try:
                self.root.deiconify()
                self.root.lift()
                self.root.focus_force()
                return
            except tk.TclError:
                pass

        self.root = tk.Tk()
        self.root.title(APP_TITLE)
        self.root.geometry("760x660")
        self.root.minsize(700, 600)
        self.root.configure(bg="#111827")
        self._running = True

        self._build_ui()
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)
        self._refresh_loop()
        self.root.mainloop()

    def _on_close(self) -> None:
        self._running = False
        if self.root is not None:
            self.root.destroy()
            self.root = None

    def _build_ui(self) -> None:
        assert self.root is not None
        style = ttk.Style(self.root)
        style.theme_use("clam")
        style.configure("TFrame", background="#111827")
        style.configure("Card.TFrame", background="#1F2937")
        style.configure("TLabel", background="#111827", foreground="#F9FAFB", font=("Segoe UI", 10))
        style.configure("Card.TLabel", background="#1F2937", foreground="#F9FAFB", font=("Segoe UI", 10))
        style.configure("Title.TLabel", background="#111827", foreground="#60A5FA", font=("Segoe UI", 15, "bold"))
        style.configure("Sub.TLabel", background="#111827", foreground="#9CA3AF", font=("Segoe UI", 9))
        style.configure("Val.TLabel", background="#1F2937", foreground="#34D399", font=("Segoe UI", 11, "bold"))

        main = ttk.Frame(self.root, padding=16)
        main.pack(fill=tk.BOTH, expand=True)

        # Header
        ttk.Label(main, text="PSPM 2.0 — Power & Performance Manager", style="Title.TLabel").pack(anchor="w")
        ttk.Label(
            main,
            text="Dell G15 5530 (i7 HX • RTX 3050 6GB • 120Hz/60Hz • Windows 11)",
            style="Sub.TLabel",
        ).pack(anchor="w", pady=(2, 12))

        # Status Cards Grid
        grid = ttk.Frame(main)
        grid.pack(fill=tk.X, pady=(0, 12))
        grid.columnconfigure(0, weight=1)
        grid.columnconfigure(1, weight=1)

        self.vars = {
            "power": tk.StringVar(value="--"),
            "profile": tk.StringVar(value="--"),
            "refresh": tk.StringVar(value="--"),
            "overlay": tk.StringVar(value="--"),
            "cpu": tk.StringVar(value="--"),
            "ram": tk.StringVar(value="--"),
            "bat_health": tk.StringVar(value="--"),
            "dc_cap": tk.StringVar(value="--"),
            "gpu": tk.StringVar(value="--"),
            "policy": tk.StringVar(value="--"),
        }

        cards = [
            ("Power Source & Runtime", self.vars["power"], 0, 0),
            ("Active Profile", self.vars["profile"], 0, 1),
            ("Display Refresh Rate", self.vars["refresh"], 1, 0),
            ("Windows Power Mode", self.vars["overlay"], 1, 1),
            ("CPU Usage & Clock", self.vars["cpu"], 2, 0),
            ("Memory (RAM)", self.vars["ram"], 2, 1),
            ("Battery Health & Draw", self.vars["bat_health"], 3, 0),
            ("Battery Ceiling & App Boost", self.vars["dc_cap"], 3, 1),
        ]

        for label_text, var, r, c in cards:
            card = ttk.Frame(grid, style="Card.TFrame", padding=10)
            card.grid(row=r, column=c, sticky="nsew", padx=4, pady=4)
            ttk.Label(card, text=label_text, style="Card.TLabel").pack(anchor="w")
            ttk.Label(card, textvariable=var, style="Val.TLabel").pack(anchor="w", pady=(2, 0))

        gpu_card = ttk.Frame(main, style="Card.TFrame", padding=10)
        gpu_card.pack(fill=tk.X, padx=4, pady=(0, 12))
        ttk.Label(gpu_card, text="GPU Status (Intel Iris Xe + NVIDIA RTX 3050)", style="Card.TLabel").pack(anchor="w")
        ttk.Label(gpu_card, textvariable=self.vars["gpu"], style="Val.TLabel").pack(anchor="w", pady=(2, 0))

        # Mode Controls
        ctrl = ttk.Frame(main)
        ctrl.pack(fill=tk.X, pady=(0, 12))

        tk.Button(
            ctrl, text="Auto Mode (AC/Battery)", bg="#2563EB", fg="white", relief="flat",
            padx=12, pady=7, font=("Segoe UI", 9, "bold"),
            command=lambda: self._set_policy("auto"),
        ).pack(side=tk.LEFT, padx=(0, 6))

        tk.Button(
            ctrl, text="Force Battery (60Hz)", bg="#059669", fg="white", relief="flat",
            padx=12, pady=7, font=("Segoe UI", 9, "bold"),
            command=lambda: self._set_policy("battery"),
        ).pack(side=tk.LEFT, padx=(0, 6))

        tk.Button(
            ctrl, text="Force Performance (120Hz)", bg="#D97706", fg="white", relief="flat",
            padx=12, pady=7, font=("Segoe UI", 9, "bold"),
            command=lambda: self._set_policy("performance"),
        ).pack(side=tk.LEFT, padx=(0, 6))

        tk.Button(
            ctrl, text="Restore Defaults", bg="#4B5563", fg="white", relief="flat",
            padx=12, pady=7, font=("Segoe UI", 9),
            command=self._restore_defaults,
        ).pack(side=tk.RIGHT)

        # Startup Toggle Row
        row2 = ttk.Frame(main)
        row2.pack(fill=tk.X, pady=(0, 10))
        ttk.Label(row2, text="Current Policy:", style="Sub.TLabel").pack(side=tk.LEFT)
        ttk.Label(row2, textvariable=self.vars["policy"], style="TLabel").pack(side=tk.LEFT, padx=(6, 0))

        if self.on_startup_toggle and self.is_startup_enabled:
            self.startup_btn = tk.Button(
                row2,
                text="Disable Auto-Start" if self.is_startup_enabled() else "Enable Auto-Start on Login",
                bg="#374151", fg="white", relief="flat", padx=10, pady=4, font=("Segoe UI", 9),
                command=self._toggle_startup,
            )
            self.startup_btn.pack(side=tk.RIGHT)

        self.browser_gpu_btn = tk.Button(
            row2,
            text=self._browser_gpu_label(),
            bg="#1E40AF" if self.engine.settings.browsers_on_nvidia_gpu else "#374151",
            fg="white", relief="flat", padx=10, pady=4, font=("Segoe UI", 9),
            command=self._toggle_browser_gpu,
        )
        self.browser_gpu_btn.pack(side=tk.RIGHT, padx=(0, 6))

        # Smart Feature Controls Row
        row3 = ttk.Frame(main)
        row3.pack(fill=tk.X, pady=(0, 10))

        self.bat_hz_btn = tk.Button(
            row3,
            text=f"Battery Hz: {self.engine.settings.battery_refresh_hz}Hz",
            bg="#0F766E", fg="white", relief="flat", padx=10, pady=4, font=("Segoe UI", 9),
            command=self._toggle_battery_hz,
        )
        self.bat_hz_btn.pack(side=tk.LEFT, padx=(0, 6))

        self.app_boost_btn = tk.Button(
            row3,
            text=f"App Auto-Boost: {'ON' if self.engine.settings.auto_boost_apps else 'OFF'}",
            bg="#1D4ED8" if self.engine.settings.auto_boost_apps else "#374151",
            fg="white", relief="flat", padx=10, pady=4, font=("Segoe UI", 9),
            command=self._toggle_app_boost,
        )
        self.app_boost_btn.pack(side=tk.LEFT, padx=(0, 6))

        self.notify_btn = tk.Button(
            row3,
            text=f"Tray Alerts: {'ON' if self.engine.settings.show_notifications else 'OFF'}",
            bg="#1D4ED8" if self.engine.settings.show_notifications else "#374151",
            fg="white", relief="flat", padx=10, pady=4, font=("Segoe UI", 9),
            command=self._toggle_notifications,
        )
        self.notify_btn.pack(side=tk.LEFT, padx=(0, 6))

        tk.Button(
            row3,
            text="Export Diagnostics",
            bg="#374151", fg="white", relief="flat", padx=10, pady=4, font=("Segoe UI", 9),
            command=self._export_diag,
        ).pack(side=tk.RIGHT)

        # Activity Log
        ttk.Label(main, text="Recent Activity Log", style="Sub.TLabel").pack(anchor="w", pady=(0, 4))
        self.log_box = tk.Text(
            main, height=8, bg="#0B1120", fg="#D1D5DB", relief="flat",
            font=("Consolas", 9), state=tk.DISABLED,
        )
        self.log_box.pack(fill=tk.BOTH, expand=True)

    def _set_policy(self, policy: str) -> None:
        self.engine.settings.mode_policy = policy
        self.engine.settings.save()
        self.engine.evaluate_and_apply(force=True)
        if self.on_mode_change:
            self.on_mode_change(policy)
        self._update_once()

    def _restore_defaults(self) -> None:
        self.engine.settings.mode_policy = "auto"
        self.engine.settings.save()
        self.engine.restore_windows_defaults()
        self._update_once()
        messagebox.showinfo("PSPM 2.0", "Windows default power, display, and process settings restored.")

    def _browser_gpu_label(self) -> str:
        state = "ON" if self.engine.settings.browsers_on_nvidia_gpu else "OFF"
        return f"Chrome/Brave -> RTX 3050: {state}"

    def _toggle_browser_gpu(self) -> None:
        new_val = not self.engine.settings.browsers_on_nvidia_gpu
        self.engine.settings.browsers_on_nvidia_gpu = new_val
        self.engine.settings.save()
        self.engine._gpu_pref_initialized = False
        self.engine._apply_gpu_preference(self.engine.active_profile or "battery")
        self.browser_gpu_btn.config(
            text=self._browser_gpu_label(),
            bg="#1E40AF" if new_val else "#374151",
        )
        messagebox.showinfo(
            "PSPM 2.0",
            f"Chrome & Brave RTX 3050 assignment is now {'ON' if new_val else 'OFF'}.\n"
            "Restart Chrome/Brave for Windows to apply the GPU change.",
        )

    def _toggle_battery_hz(self) -> None:
        new_hz = 120 if self.engine.settings.battery_refresh_hz == 60 else 60
        self.engine.settings.battery_refresh_hz = new_hz
        self.engine.settings.save()
        self.bat_hz_btn.config(text=f"Battery Hz: {new_hz}Hz")
        self.engine.evaluate_and_apply(force=True)
        if self.on_mode_change:
            self.on_mode_change(self.engine.settings.mode_policy)
        self._update_once()

    def _toggle_app_boost(self) -> None:
        new_val = not self.engine.settings.auto_boost_apps
        self.engine.settings.auto_boost_apps = new_val
        self.engine.settings.save()
        self.app_boost_btn.config(
            text=f"App Auto-Boost: {'ON' if new_val else 'OFF'}",
            bg="#1D4ED8" if new_val else "#374151",
        )
        self.engine.evaluate_and_apply(force=True)
        self._update_once()

    def _toggle_notifications(self) -> None:
        new_val = not self.engine.settings.show_notifications
        self.engine.settings.show_notifications = new_val
        self.engine.settings.save()
        self.notify_btn.config(
            text=f"Tray Alerts: {'ON' if new_val else 'OFF'}",
            bg="#1D4ED8" if new_val else "#374151",
        )

    def _export_diag(self) -> None:
        path = self.engine.export_diagnostics()
        self._update_once()
        messagebox.showinfo("PSPM 2.0", f"Diagnostics saved to:\n{path}")

    def _toggle_startup(self) -> None:
        if not (self.on_startup_toggle and self.is_startup_enabled):
            return
        target = not self.is_startup_enabled()
        ok, msg = self.on_startup_toggle(target)
        if ok:
            self.startup_btn.config(
                text="Disable Auto-Start" if target else "Enable Auto-Start on Login"
            )
            messagebox.showinfo("PSPM 2.0", msg)
        else:
            messagebox.showerror("PSPM 2.0", msg)

    def _update_once(self) -> None:
        snap = self.engine.get_snapshot()
        pwr_str = f"{'AC Connected' if snap.ac_connected else 'On Battery'} ({snap.battery_percent}%) • {snap.battery_time_str}"
        self.vars["power"].set(pwr_str)
        prof_str = f"{snap.active_profile.upper()} MODE"
        if snap.boost_app_name:
            prof_str += f" [Boost: {snap.boost_app_name}]"
        self.vars["profile"].set(prof_str)
        self.vars["refresh"].set(f"{snap.refresh_hz} Hz (Supported: {', '.join(map(str, snap.supported_hz))})")
        self.vars["overlay"].set(snap.overlay_name)
        cpu_str = f"{snap.cpu_percent:.0f}%  |  {snap.cpu_freq_mhz:.0f} MHz"
        if snap.cpu_freq_mhz > 0 and snap.cpu_freq_mhz < 850 and snap.cpu_percent >= 15:
            cpu_str += "  [EC PROCHOT!]"
        self.vars["cpu"].set(cpu_str)
        ram_str = f"{snap.ram_used_gb:.1f} / {snap.ram_total_gb:.1f} GB ({snap.ram_percent:.0f}%)"
        if snap.ram_percent >= 88:
            ram_str += "  [HIGH RAM!]"
        self.vars["ram"].set(ram_str)
        self.vars["bat_health"].set(snap.battery_health_str)
        cap_txt = "Uncapped AC" if snap.ac_connected else f"DC Cap: {snap.dc_freq_cap_mhz} MHz"
        self.vars["dc_cap"].set(f"{cap_txt}  |  Boost: {snap.boost_app_name or 'Idle'}")
        self.vars["gpu"].set(snap.gpu_summary)
        self.vars["policy"].set(snap.mode_policy.upper())

        self.log_box.config(state=tk.NORMAL)
        self.log_box.delete("1.0", tk.END)
        self.log_box.insert(tk.END, "\n".join(self.engine.recent_events[-12:]))
        self.log_box.see(tk.END)
        self.log_box.config(state=tk.DISABLED)

    def _refresh_loop(self) -> None:
        if not self._running or self.root is None:
            return
        try:
            self._update_once()
            self.root.after(2000, self._refresh_loop)
        except tk.TclError:
            self._running = False
