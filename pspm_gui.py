"""PSPM 2.0 Obsidian Carbon-Glass Multi-Tab Hardware Studio UI."""

from __future__ import annotations

import ctypes
import os
import time
import tkinter as tk
from collections import deque
from tkinter import filedialog, messagebox
from typing import Callable, Deque, Dict, List, Optional, Tuple

from pspm_config import APP_TITLE, BASE_DIR, BUNDLE_DIR
from pspm_engine import (
    PSPMEngine,
    is_admin,
    is_tray_elevated_running,
    notify_running_tray_sync,
    run_elevated_self,
)
from pspm_icons import IconCache
from pspm_toast import show_toast_async

# ---------------------------------------------------------------------------
# Design Tokens (Carbon-Obsidian Studio)
# ---------------------------------------------------------------------------
BG_CANVAS = "#070B14"
BG_SIDEBAR = "#0A101E"
BG_CARD = "#0E1525"
BG_ELEVATED = "#131D33"
BG_CONSOLE = "#050810"
BG_TRACK = "#18233A"

BORDER_SUBTLE = "#1E293B"
BORDER_BRIGHT = "#334155"

TEXT_PRIMARY = "#F8FAFC"
TEXT_SECONDARY = "#CBD5E1"
TEXT_MUTED = "#7C8BA1"

ACCENT_CYAN = "#38BDF8"
ACCENT_CYAN_HOVER = "#0EA5E9"
ACCENT_EMERALD = "#10B981"
ACCENT_EMERALD_HOVER = "#059669"
ACCENT_TEAL = "#14B8A6"
ACCENT_TEAL_HOVER = "#0D9488"
ACCENT_VIOLET = "#8B5CF6"
ACCENT_VIOLET_HOVER = "#7C3AED"
ACCENT_AMBER = "#D97706"
ACCENT_AMBER_HOVER = "#B45309"
ACCENT_CORAL = "#EF4444"
BTN_NEUTRAL = "#1A243B"
BTN_NEUTRAL_HOVER = "#263556"


def _apply_windows_chrome(root: tk.Tk) -> None:
    """Apply native Windows 11 dark titlebar, DPI sharpness, and subtle border."""
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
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


class PSPMDashboard:
    """User-friendly, advanced Carbon-Glass Hardware Studio UI for PSPM 2.0."""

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
        self._icons: Optional[IconCache] = None
        self._current_tab = "overview"

        self.vars: Dict[str, tk.StringVar] = {}
        self.temp_btns: Dict[str, tk.Button] = {}
        self.temp_btns_tuning: Dict[str, tk.Button] = {}
        self.gpu_mode_btns: Dict[str, tk.Button] = {}
        self.mode_btns: Dict[str, tk.Button] = {}
        self._nav_btns: Dict[str, Tuple[tk.Frame, tk.Button, tk.Frame]] = {}
        self._pages: Dict[str, tk.Frame] = {}
        self._meters: Dict[str, Tuple[tk.Canvas, int, float, str]] = {}
        self._hover_colors: Dict[tk.Widget, Tuple[str, str]] = {}
        self._core_tiles: List[Tuple[tk.Frame, tk.Label, tk.Label]] = []
        self._cpu_history: Deque[float] = deque([0.0] * 48, maxlen=48)
        self._clk_history: Deque[float] = deque([0.0] * 48, maxlen=48)

    def show(self) -> None:
        if self.root is not None and self._running:
            try:
                self.root.deiconify()
                self.root.lift()
                self.root.focus_force()
                return
            except tk.TclError:
                pass

        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("PSPM.Studio.PowerManager.2")
        except Exception:
            pass

        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            pass

        self.root = tk.Tk()
        self.root.title(APP_TITLE)
        self.root.geometry("960x665")
        self.root.minsize(880, 610)
        self.root.configure(bg=BG_CANVAS)
        self._running = True

        self._build_ui()
        _apply_windows_chrome(self.root)
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)
        self._refresh_loop()
        self.root.mainloop()

    def _on_close(self) -> None:
        self._running = False
        if self.root is not None:
            self.root.destroy()
            self.root = None

    # ------------------------------------------------------------------
    # Reusable Styling & Widget Factories
    # ------------------------------------------------------------------
    def _bind_hover(self, btn: tk.Button, base_bg: str, hover_bg: str) -> None:
        self._hover_colors[btn] = (base_bg, hover_bg)
        btn.bind("<Enter>", lambda _e, b=btn: b.config(bg=self._hover_colors[b][1]))
        btn.bind("<Leave>", lambda _e, b=btn: b.config(bg=self._hover_colors[b][0]))

    def _set_btn_theme(self, btn: tk.Button, base_bg: str, hover_bg: str, text: Optional[str] = None) -> None:
        self._hover_colors[btn] = (base_bg, hover_bg)
        cfg: Dict = {"bg": base_bg, "activebackground": hover_bg}
        if text is not None:
            cfg["text"] = text
        btn.config(**cfg)

    def _make_btn(
        self,
        parent: tk.Misc,
        text: str,
        bg: str,
        hover_bg: str,
        command: Callable[[], None],
        padx: int = 11,
        pady: int = 5,
        font: Tuple = ("Segoe UI", 9, "bold"),
        border_color: str = BORDER_SUBTLE,
    ) -> tk.Button:
        btn = tk.Button(
            parent,
            text=text,
            bg=bg,
            fg=TEXT_PRIMARY,
            activebackground=hover_bg,
            activeforeground=TEXT_PRIMARY,
            relief="flat",
            bd=0,
            highlightbackground=border_color,
            highlightthickness=1,
            cursor="hand2",
            padx=padx,
            pady=pady,
            font=font,
            command=command,
        )
        self._bind_hover(btn, bg, hover_bg)
        return btn

    def _create_card(
        self,
        parent: tk.Misc,
        title: str,
        accent: str,
        icon_name: Optional[str] = None,
        row: Optional[int] = None,
        col: Optional[int] = None,
        columnspan: int = 1,
        pack_pady: Tuple[int, int] = (0, 8),
        expand: bool = False,
    ) -> tk.Frame:
        outer = tk.Frame(parent, bg=BG_CARD, highlightbackground=BORDER_SUBTLE, highlightthickness=1)
        if row is not None and col is not None:
            outer.grid(row=row, column=col, columnspan=columnspan, sticky="nsew", padx=5, pady=5)
        else:
            outer.pack(fill=tk.BOTH if expand else tk.X, expand=expand, padx=5, pady=pack_pady)

        tk.Frame(outer, bg=accent, width=3).pack(side=tk.LEFT, fill=tk.Y)
        inner = tk.Frame(outer, bg=BG_CARD, padx=12, pady=9)
        inner.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        hdr = tk.Frame(inner, bg=BG_CARD)
        hdr.pack(fill=tk.X)
        if icon_name and self._icons:
            tk.Label(
                hdr,
                image=self._icons.get(icon_name, accent, size=15),
                bg=BG_CARD,
            ).pack(side=tk.LEFT, padx=(0, 6))
        tk.Label(
            hdr,
            text=title.upper(),
            bg=BG_CARD,
            fg=TEXT_MUTED,
            font=("Segoe UI", 8, "bold"),
            anchor="w",
        ).pack(side=tk.LEFT, fill=tk.X)
        return inner

    def _add_meter(self, parent: tk.Frame, key: str, accent: str) -> None:
        canvas = tk.Canvas(parent, height=4, bg=BG_TRACK, highlightthickness=0)
        canvas.pack(fill=tk.X, pady=(6, 0))
        rect = canvas.create_rectangle(0, 0, 0, 4, fill=accent, outline="")
        self._meters[key] = (canvas, rect, 0.0, accent)
        canvas.bind("<Configure>", lambda _e, k=key: self._redraw_meter(k))

    def _redraw_meter(self, key: str) -> None:
        entry = self._meters.get(key)
        if not entry:
            return
        canvas, rect, pct, color = entry
        w = canvas.winfo_width()
        if w <= 2:
            return
        fill_w = int(round((w * max(0.0, min(100.0, pct))) / 100.0))
        canvas.coords(rect, 0, 0, fill_w, 4)
        canvas.itemconfig(rect, fill=color)

    def _update_meter(self, key: str, pct: float, color: str) -> None:
        entry = self._meters.get(key)
        if not entry:
            return
        canvas, rect, _, _ = entry
        self._meters[key] = (canvas, rect, pct, color)
        self._redraw_meter(key)

    # ------------------------------------------------------------------
    # Window Icon & Full Studio Build
    # ------------------------------------------------------------------
    def _apply_window_icon(self) -> None:
        assert self.root is not None
        ico_path = BASE_DIR / "pspm_app.ico"
        if not ico_path.exists():
            ico_path = BUNDLE_DIR / "pspm_app.ico"
        try:
            if ico_path.exists():
                self.root.iconbitmap(default=str(ico_path))
        except Exception:
            pass
        try:
            if self._icons:
                app_img = self._icons.get("app", ACCENT_CYAN, size=32)
                self.root.iconphoto(True, app_img)
        except Exception:
            pass

    def _build_ui(self) -> None:
        assert self.root is not None
        self._icons = IconCache(self.root)
        self._apply_window_icon()

        self.temp_btns.clear()
        self.temp_btns_tuning.clear()
        self.gpu_mode_btns.clear()
        self.mode_btns.clear()
        self._nav_btns.clear()
        self._pages.clear()
        self._meters.clear()
        self._hover_colors.clear()
        self._core_tiles.clear()

        self.vars = {
            "page_title": tk.StringVar(value="System Overview"),
            "page_sub": tk.StringVar(value="Real-time telemetry, power automation & live clock history"),
            "hero_badge": tk.StringVar(value="● INITIALIZING"),
            "side_src": tk.StringVar(value="--"),
            "side_hz": tk.StringVar(value="--"),
            "side_cpus": tk.StringVar(value="--"),
            "side_temp": tk.StringVar(value="--"),
            "power": tk.StringVar(value="--"),
            "profile": tk.StringVar(value="--"),
            "refresh": tk.StringVar(value="--"),
            "overlay": tk.StringVar(value="--"),
            "cpu": tk.StringVar(value="--"),
            "cpu_temp": tk.StringVar(value="--"),
            "cpu_temp_badge": tk.StringVar(value="--°C"),
            "gpu_temp_badge": tk.StringVar(value="--°C"),
            "ram": tk.StringVar(value="--"),
            "ram_sub": tk.StringVar(value="--"),
            "bat_health": tk.StringVar(value="--"),
            "dc_cap": tk.StringVar(value="--"),
            "app_sub": tk.StringVar(value="--"),
            "gpu": tk.StringVar(value="--"),
            "gpu_sub": tk.StringVar(value="--"),
            "gpu_ctrl_status": tk.StringVar(value="--"),
            "policy": tk.StringVar(value="--"),
            "chart_info": tk.StringVar(value="Live History"),
            "matrix_hdr": tk.StringVar(value="14 Cores (6 P-Cores + 8 E-Cores) • 20 Threads"),
            "game_banner": tk.StringVar(value="Scanning active games..."),
        }

        shell = tk.Frame(self.root, bg=BG_CANVAS)
        shell.pack(fill=tk.BOTH, expand=True)

        # ------------------------------------------------------------------
        # Left Sidebar Navigation Rail
        # ------------------------------------------------------------------
        sidebar = tk.Frame(shell, bg=BG_SIDEBAR, width=220)
        sidebar.pack(side=tk.LEFT, fill=tk.Y)
        sidebar.pack_propagate(False)
        tk.Frame(shell, bg=BORDER_SUBTLE, width=1).pack(side=tk.LEFT, fill=tk.Y)

        brand = tk.Frame(sidebar, bg=BG_SIDEBAR, padx=14, pady=16)
        brand.pack(fill=tk.X)
        tk.Label(brand, image=self._icons.get("app", ACCENT_CYAN, size=34), bg=BG_SIDEBAR).pack(side=tk.LEFT, padx=(0, 10))
        b_col = tk.Frame(brand, bg=BG_SIDEBAR)
        b_col.pack(side=tk.LEFT)
        tk.Label(b_col, text="PSPM 2.0", bg=BG_SIDEBAR, fg=TEXT_PRIMARY, font=("Segoe UI", 12, "bold")).pack(anchor="w")
        tk.Label(b_col, text="G15 5530 STUDIO", bg=BG_SIDEBAR, fg=ACCENT_CYAN, font=("Segoe UI", 7, "bold")).pack(anchor="w")

        tk.Frame(sidebar, bg=BORDER_SUBTLE, height=1).pack(fill=tk.X, padx=12, pady=(0, 10))

        nav_box = tk.Frame(sidebar, bg=BG_SIDEBAR, padx=10)
        nav_box.pack(fill=tk.X)

        nav_items = [
            ("overview", "Overview", "nav_overview"),
            ("tuning", "CPU & Game Tuning", "nav_cpu"),
            ("games", "Games & Apps", "nav_games"),
            ("system", "System & Logs", "nav_system"),
        ]
        for key, label, icon_key in nav_items:
            row = tk.Frame(nav_box, bg=BG_SIDEBAR)
            row.pack(fill=tk.X, pady=3)
            bar = tk.Frame(row, bg=BG_SIDEBAR, width=3)
            bar.pack(side=tk.LEFT, fill=tk.Y)
            btn = tk.Button(
                row,
                text=f"  {label}",
                image=self._icons.get(icon_key, TEXT_MUTED, size=17),
                compound=tk.LEFT,
                anchor="w",
                bg=BG_SIDEBAR,
                fg=TEXT_SECONDARY,
                activebackground=BG_ELEVATED,
                activeforeground=TEXT_PRIMARY,
                relief="flat",
                bd=0,
                padx=10,
                pady=9,
                cursor="hand2",
                font=("Segoe UI", 9, "bold"),
                command=lambda k=key: self._select_tab(k),
            )
            btn.pack(side=tk.LEFT, fill=tk.X, expand=True)
            self._nav_btns[key] = (row, btn, bar)

        # Bottom Live Hardware Pulse Summary inside Sidebar
        pulse = tk.Frame(sidebar, bg=BG_CARD, highlightbackground=BORDER_SUBTLE, highlightthickness=1, padx=11, pady=10)
        pulse.pack(side=tk.BOTTOM, fill=tk.X, padx=12, pady=14)
        tk.Label(pulse, text="LIVE HARDWARE PULSE", bg=BG_CARD, fg=TEXT_MUTED, font=("Segoe UI", 7, "bold")).pack(anchor="w", pady=(0, 4))
        for var_key, fg in (
            ("side_src", ACCENT_EMERALD),
            ("side_hz", TEXT_PRIMARY),
            ("side_cpus", ACCENT_CYAN),
            ("side_temp", ACCENT_TEAL),
        ):
            tk.Label(pulse, textvariable=self.vars[var_key], bg=BG_CARD, fg=fg, font=("Segoe UI", 8, "bold"), anchor="w").pack(fill=tk.X, pady=1)

        # ------------------------------------------------------------------
        # Right Main Content Area (Top Header + Multi-Page Container)
        # ------------------------------------------------------------------
        right = tk.Frame(shell, bg=BG_CANVAS, padx=16, pady=12)
        right.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        top_bar = tk.Frame(right, bg=BG_CANVAS)
        top_bar.pack(fill=tk.X, padx=5, pady=(0, 10))

        t_left = tk.Frame(top_bar, bg=BG_CANVAS)
        t_left.pack(side=tk.LEFT)
        tk.Label(t_left, textvariable=self.vars["page_title"], bg=BG_CANVAS, fg=TEXT_PRIMARY, font=("Segoe UI", 14, "bold")).pack(anchor="w")
        tk.Label(t_left, textvariable=self.vars["page_sub"], bg=BG_CANVAS, fg=TEXT_MUTED, font=("Segoe UI", 8)).pack(anchor="w")

        t_right = tk.Frame(top_bar, bg=BG_CANVAS)
        t_right.pack(side=tk.RIGHT, anchor="e")

        self.hero_pill = tk.Label(
            t_right,
            textvariable=self.vars["hero_badge"],
            bg="#0F2942",
            fg=ACCENT_CYAN,
            font=("Segoe UI", 8, "bold"),
            padx=10,
            pady=4,
            highlightbackground=ACCENT_CYAN,
            highlightthickness=1,
        )
        self.hero_pill.pack(anchor="e", pady=(0, 5))

        quick_mode = tk.Frame(t_right, bg=BG_CANVAS)
        quick_mode.pack(anchor="e")
        for m_key, m_lbl in (("auto", "Auto"), ("battery", "Battery 60Hz"), ("performance", "Perf 120Hz")):
            b = self._make_btn(
                quick_mode,
                m_lbl,
                BTN_NEUTRAL,
                BTN_NEUTRAL_HOVER,
                command=lambda p=m_key: self._set_policy(p),
                padx=9,
                pady=3,
                font=("Segoe UI", 8, "bold"),
            )
            b.pack(side=tk.LEFT, padx=(4, 0))
            self.mode_btns[m_key] = b

        self.page_host = tk.Frame(right, bg=BG_CANVAS)
        self.page_host.pack(fill=tk.BOTH, expand=True)

        self._build_overview_page()
        self._build_tuning_page()
        self._build_games_page()
        self._build_system_page()

        self._select_tab("overview")

    # ------------------------------------------------------------------
    # Tab Pages
    # ------------------------------------------------------------------
    def _build_overview_page(self) -> None:
        page = tk.Frame(self.page_host, bg=BG_CANVAS)
        self._pages["overview"] = page

        # Tier 1: Two Calm Hero Cards (CPU + Temperature | Graphics + Display)
        hero_grid = tk.Frame(page, bg=BG_CANVAS)
        hero_grid.pack(fill=tk.X)
        hero_grid.columnconfigure(0, weight=1, uniform="hcol")
        hero_grid.columnconfigure(1, weight=1, uniform="hcol")

        # Hero Card 1: CPU, Live Temp °C & 80-85°C CPU-Only Gaming Control
        c_cpu = self._create_card(hero_grid, "CPU & 80–85°C Game Control", ACCENT_CYAN, icon_name="cpu", row=0, col=0)
        cpu_top = tk.Frame(c_cpu, bg=BG_CARD)
        cpu_top.pack(fill=tk.X, pady=(4, 2))
        cpu_left = tk.Frame(cpu_top, bg=BG_CARD)
        cpu_left.pack(side=tk.LEFT, fill=tk.X, expand=True)
        self.cpu_val_lbl = tk.Label(cpu_left, textvariable=self.vars["cpu"], bg=BG_CARD, fg=TEXT_PRIMARY, font=("Segoe UI", 12, "bold"), anchor="w")
        self.cpu_val_lbl.pack(fill=tk.X)
        tk.Label(cpu_left, textvariable=self.vars["overlay"], bg=BG_CARD, fg=TEXT_MUTED, font=("Segoe UI", 8), anchor="w").pack(fill=tk.X, pady=(1, 0))

        self.cpu_temp_pill = tk.Label(
            cpu_top,
            textvariable=self.vars["cpu_temp_badge"],
            bg=BG_ELEVATED,
            fg=ACCENT_CYAN,
            font=("Segoe UI", 15, "bold"),
            padx=10,
            pady=3,
            highlightbackground=BORDER_BRIGHT,
            highlightthickness=1,
        )
        self.cpu_temp_pill.pack(side=tk.RIGHT, padx=(8, 0))

        self._add_meter(c_cpu, "cpu", ACCENT_CYAN)

        t_meta = tk.Frame(c_cpu, bg=BG_CARD)
        t_meta.pack(fill=tk.X, pady=(7, 4))
        tk.Label(t_meta, textvariable=self.vars["cpu_temp"], bg=BG_CARD, fg=ACCENT_TEAL, font=("Segoe UI", 8, "bold"), anchor="w").pack(side=tk.LEFT)
        self.sensor_btn = self._make_btn(
            t_meta, "Enable Live °C", "#0F2942", "#1E3A5F",
            command=self._enable_live_cpu_temp, padx=7, pady=2, font=("Segoe UI", 7, "bold"), border_color=ACCENT_CYAN,
        )
        if self.engine.get_afterburner_path():
            self.sensor_btn.pack(side=tk.RIGHT)

        cpu_ctrl = tk.Frame(c_cpu, bg=BG_CARD)
        cpu_ctrl.pack(anchor="w", pady=(1, 0))
        for key, lbl in (("auto", "Smart Cool (Games)"), ("game", "Always Cool Cap"), ("uncapped", "Uncapped Max")):
            btn = self._make_btn(
                cpu_ctrl, lbl, BTN_NEUTRAL, BTN_NEUTRAL_HOVER,
                command=lambda k=key: self._set_temp_control(k),
                padx=9, pady=3, font=("Segoe UI", 8, "bold"),
            )
            btn.pack(side=tk.LEFT, padx=(0, 5))
            self.temp_btns[key] = btn

        # Hero Card 2: Graphics & Display Panel
        c_gpu = self._create_card(hero_grid, "Graphics & Display Panel", ACCENT_EMERALD, icon_name="gpu", row=0, col=1)
        gpu_top = tk.Frame(c_gpu, bg=BG_CARD)
        gpu_top.pack(fill=tk.X, pady=(4, 2))
        gpu_left = tk.Frame(gpu_top, bg=BG_CARD)
        gpu_left.pack(side=tk.LEFT, fill=tk.X, expand=True)
        tk.Label(gpu_left, textvariable=self.vars["gpu"], bg=BG_CARD, fg=TEXT_PRIMARY, font=("Segoe UI", 12, "bold"), anchor="w").pack(fill=tk.X)
        tk.Label(gpu_left, textvariable=self.vars["gpu_sub"], bg=BG_CARD, fg=TEXT_MUTED, font=("Segoe UI", 8), anchor="w").pack(fill=tk.X, pady=(1, 0))

        self.gpu_temp_pill = tk.Label(
            gpu_top,
            textvariable=self.vars["gpu_temp_badge"],
            bg=BG_ELEVATED,
            fg=ACCENT_EMERALD,
            font=("Segoe UI", 15, "bold"),
            padx=10,
            pady=3,
            highlightbackground=BORDER_BRIGHT,
            highlightthickness=1,
        )
        self.gpu_temp_pill.pack(side=tk.RIGHT, padx=(8, 0))

        self._add_meter(c_gpu, "gpu", ACCENT_EMERALD)
        tk.Label(c_gpu, textvariable=self.vars["refresh"], bg=BG_CARD, fg=TEXT_SECONDARY, font=("Segoe UI", 8, "bold"), anchor="w").pack(fill=tk.X, pady=(7, 2))
        tk.Label(c_gpu, textvariable=self.vars["profile"], bg=BG_CARD, fg=ACCENT_CYAN, font=("Segoe UI", 8, "bold"), anchor="w").pack(fill=tk.X)

        gpu_meta = tk.Frame(c_gpu, bg=BG_CARD)
        gpu_meta.pack(fill=tk.X, pady=(6, 4))
        tk.Label(gpu_meta, textvariable=self.vars["gpu_ctrl_status"], bg=BG_CARD, fg=ACCENT_EMERALD, font=("Segoe UI", 8, "bold"), anchor="w").pack(side=tk.LEFT)
        self.gpu_admin_btn = self._make_btn(
            gpu_meta, "Grant Admin Auto-Off", "#0F2942", "#1E3A5F",
            command=self._enable_silent_gpu_admin, padx=7, pady=2, font=("Segoe UI", 7, "bold"), border_color=ACCENT_CYAN,
        )

        gpu_ctrl = tk.Frame(c_gpu, bg=BG_CARD)
        gpu_ctrl.pack(anchor="w", pady=(1, 0))
        for key, lbl in (("auto", "Auto (Bat OFF)"), ("on", "GPU ON"), ("off", "GPU OFF")):
            btn = self._make_btn(
                gpu_ctrl, lbl, BTN_NEUTRAL, BTN_NEUTRAL_HOVER,
                command=lambda k=key: self._set_gpu_mode(k),
                padx=9, pady=3, font=("Segoe UI", 8, "bold"),
            )
            btn.pack(side=tk.LEFT, padx=(0, 5))
            self.gpu_mode_btns[key] = btn

        # Tier 2: Three Balanced Single-Glance Cards (Power | RAM | Game Boost)
        stat_grid = tk.Frame(page, bg=BG_CANVAS)
        stat_grid.pack(fill=tk.X, pady=(2, 4))
        for c_i in range(3):
            stat_grid.columnconfigure(c_i, weight=1, uniform="scol")

        c_power = self._create_card(stat_grid, "Power & Battery", ACCENT_EMERALD, icon_name="battery", row=0, col=0)
        tk.Label(c_power, textvariable=self.vars["power"], bg=BG_CARD, fg=TEXT_PRIMARY, font=("Segoe UI", 10, "bold"), anchor="w").pack(fill=tk.X, pady=(3, 0))
        self._add_meter(c_power, "battery", ACCENT_EMERALD)
        tk.Label(c_power, textvariable=self.vars["bat_health"], bg=BG_CARD, fg=TEXT_MUTED, font=("Segoe UI", 8), anchor="w").pack(fill=tk.X, pady=(5, 0))

        c_ram = self._create_card(stat_grid, "System Memory (RAM)", ACCENT_VIOLET, icon_name="ram", row=0, col=1)
        self.ram_val_lbl = tk.Label(c_ram, textvariable=self.vars["ram"], bg=BG_CARD, fg=TEXT_PRIMARY, font=("Segoe UI", 10, "bold"), anchor="w")
        self.ram_val_lbl.pack(fill=tk.X, pady=(3, 0))
        self._add_meter(c_ram, "ram", ACCENT_VIOLET)
        tk.Label(c_ram, textvariable=self.vars["ram_sub"], bg=BG_CARD, fg=TEXT_MUTED, font=("Segoe UI", 8), anchor="w").pack(fill=tk.X, pady=(5, 0))

        c_app = self._create_card(stat_grid, "Game / App Boost", ACCENT_TEAL, icon_name="game", row=0, col=2)
        tk.Label(c_app, textvariable=self.vars["dc_cap"], bg=BG_CARD, fg=TEXT_PRIMARY, font=("Segoe UI", 10, "bold"), anchor="w").pack(fill=tk.X, pady=(3, 0))
        tk.Label(c_app, textvariable=self.vars["app_sub"], bg=BG_CARD, fg=TEXT_MUTED, font=("Segoe UI", 8), anchor="w").pack(fill=tk.X, pady=(9, 0))

        # Tier 3: Live CPU & Temp Timeline + Clean Quick Actions
        c_chart = self._create_card(page, "Live CPU Load & Clock Timeline", ACCENT_CYAN, icon_name="profile", pack_pady=(0, 2), expand=True)
        chart_hdr = tk.Frame(c_chart, bg=BG_CARD)
        chart_hdr.pack(fill=tk.X, pady=(2, 4))
        tk.Label(chart_hdr, textvariable=self.vars["chart_info"], bg=BG_CARD, fg=TEXT_SECONDARY, font=("Segoe UI", 8), anchor="w").pack(side=tk.LEFT)
        self._make_btn(chart_hdr, "Test Alert", "#0F2942", "#1E3A5F", command=lambda: self._preview_toast(), padx=8, pady=2, font=("Segoe UI", 8), border_color=ACCENT_CYAN).pack(side=tk.RIGHT)
        self._make_btn(chart_hdr, "CPU Sliders", BTN_NEUTRAL, BTN_NEUTRAL_HOVER, command=lambda: self._select_tab("tuning"), padx=8, pady=2, font=("Segoe UI", 8)).pack(side=tk.RIGHT, padx=(0, 5))
        self._make_btn(chart_hdr, "Add Game (.exe)", BTN_NEUTRAL, BTN_NEUTRAL_HOVER, command=lambda: self._select_tab("games"), padx=8, pady=2, font=("Segoe UI", 8)).pack(side=tk.RIGHT, padx=(0, 5))

        self.chart_canvas = tk.Canvas(c_chart, height=115, bg=BG_CONSOLE, highlightbackground=BORDER_SUBTLE, highlightthickness=1)
        self.chart_canvas.pack(fill=tk.BOTH, expand=True)
        self.chart_canvas.bind("<Configure>", lambda _e: self._draw_chart())

    def _build_tuning_page(self) -> None:
        page = tk.Frame(self.page_host, bg=BG_CANVAS)
        self._pages["tuning"] = page

        # 14-Core Live Matrix
        c_mat = self._create_card(page, "Live 14-Core / 20-Thread Hardware Matrix", ACCENT_CYAN, icon_name="cores", pack_pady=(0, 8))
        tk.Label(c_mat, textvariable=self.vars["matrix_hdr"], bg=BG_CARD, fg=TEXT_SECONDARY, font=("Segoe UI", 8), anchor="w").pack(fill=tk.X, pady=(2, 6))
        mat_grid = tk.Frame(c_mat, bg=BG_CARD)
        mat_grid.pack(fill=tk.X)
        for c in range(10):
            mat_grid.columnconfigure(c, weight=1, uniform="mx")
        for idx in range(20):
            r, c = divmod(idx, 10)
            tile = tk.Frame(mat_grid, bg=BG_ELEVATED, highlightbackground=BORDER_SUBTLE, highlightthickness=1, padx=4, pady=4)
            tile.grid(row=r, column=c, sticky="nsew", padx=2, pady=2)
            kind = f"P{idx // 2}.{idx % 2}" if idx < 12 else f"E{idx - 12}"
            lbl_id = tk.Label(tile, text=kind, bg=BG_ELEVATED, fg=TEXT_MUTED, font=("Segoe UI", 7, "bold"))
            lbl_id.pack()
            lbl_val = tk.Label(tile, text="0%", bg=BG_ELEVATED, fg=TEXT_PRIMARY, font=("Segoe UI", 8, "bold"))
            lbl_val.pack()
            self._core_tiles.append((tile, lbl_id, lbl_val))

        # AC 80-85°C CPU-Only Game & 14-Core Sliders Card
        c_ac = self._create_card(page, "AC Game Mode (80–85°C CPU-Only) & Clock Controls", ACCENT_TEAL, icon_name="temp", pack_pady=(0, 8))

        t_row = tk.Frame(c_ac, bg=BG_CARD)
        t_row.pack(fill=tk.X, pady=(4, 4))
        tk.Label(t_row, text="CPU Thermal Mode:", bg=BG_CARD, fg=TEXT_SECONDARY, font=("Segoe UI", 9, "bold")).pack(side=tk.LEFT, padx=(0, 8))
        for key, lbl in (("auto", "Smart Cool (Games Only)"), ("game", "Always 80–85°C Cap"), ("uncapped", "Uncapped Max")):
            btn = self._make_btn(
                t_row, lbl, BTN_NEUTRAL, BTN_NEUTRAL_HOVER,
                command=lambda k=key: self._set_temp_control(k),
                padx=9, pady=4, font=("Segoe UI", 8, "bold"),
            )
            btn.pack(side=tk.LEFT, padx=(0, 5))
            self.temp_btns_tuning[key] = btn

        self.ac14_tune_btn = self._make_btn(
            t_row,
            f"AC 14-Core Max: {'ON' if self.engine.settings.ac_14core_full_performance else 'OFF'}",
            ACCENT_VIOLET if self.engine.settings.ac_14core_full_performance else BTN_NEUTRAL,
            ACCENT_VIOLET_HOVER if self.engine.settings.ac_14core_full_performance else BTN_NEUTRAL_HOVER,
            command=self._toggle_ac_14core,
            padx=9, pady=4, font=("Segoe UI", 8, "bold"),
        )
        self.ac14_tune_btn.pack(side=tk.RIGHT)

        note_row = tk.Frame(c_ac, bg=BG_CARD)
        note_row.pack(fill=tk.X, pady=(0, 6))
        tk.Label(
            note_row,
            text="Controls CPU temperature ONLY (80–85°C target). RTX 3050 GPU clocks & temp are never capped.",
            bg=BG_CARD,
            fg=ACCENT_TEAL,
            font=("Segoe UI", 8),
            anchor="w",
        ).pack(side=tk.LEFT)
        adapt_on = self.engine.settings.ac_game_adaptive_cpu
        self.adaptive_cpu_btn = self._make_btn(
            note_row,
            f"Adaptive Live CPU °C: {'ON' if adapt_on else 'OFF'}",
            "#0D4F4A" if adapt_on else BTN_NEUTRAL,
            ACCENT_TEAL_HOVER if adapt_on else BTN_NEUTRAL_HOVER,
            command=self._toggle_adaptive_cpu,
            padx=8, pady=2, font=("Segoe UI", 7, "bold"),
        )
        self.adaptive_cpu_btn.pack(side=tk.RIGHT)

        sliders = tk.Frame(c_ac, bg=BG_CARD)
        sliders.pack(fill=tk.X)
        sliders.columnconfigure(0, weight=1)
        sliders.columnconfigure(1, weight=1)
        sliders.columnconfigure(2, weight=1)

        self.var_p_mhz = tk.IntVar(value=self.engine.settings.ac_game_p_freq_mhz)
        self.var_e_mhz = tk.IntVar(value=self.engine.settings.ac_game_e_freq_mhz)
        self.var_cool_pct = tk.IntVar(value=self.engine.settings.ac_game_max_pct)

        for col_i, (lbl, var, frm, to_, res) in enumerate((
            ("Game P-Core Cap (MHz)", self.var_p_mhz, 2600, 4500, 100),
            ("Game E-Core Cap (MHz)", self.var_e_mhz, 2000, 3500, 100),
            ("Game Max CPU Ceiling (%)", self.var_cool_pct, 85, 100, 1),
        )):
            box = tk.Frame(sliders, bg=BG_ELEVATED, padx=10, pady=8, highlightbackground=BORDER_SUBTLE, highlightthickness=1)
            box.grid(row=0, column=col_i, sticky="nsew", padx=4, pady=2)
            tk.Label(box, text=lbl, bg=BG_ELEVATED, fg=TEXT_MUTED, font=("Segoe UI", 8, "bold")).pack(anchor="w")
            tk.Scale(
                box,
                from_=frm,
                to=to_,
                resolution=res,
                orient=tk.HORIZONTAL,
                variable=var,
                bg=BG_ELEVATED,
                fg=ACCENT_CYAN,
                troughcolor=BG_TRACK,
                highlightthickness=0,
                activebackground=ACCENT_TEAL,
                sliderrelief="flat",
                length=180,
            ).pack(fill=tk.X, pady=(2, 0))

        # Battery & Save Row
        c_dc = self._create_card(page, "Battery Mode & Display Refresh Options", ACCENT_EMERALD, icon_name="battery", pack_pady=(0, 8))
        dc_row = tk.Frame(c_dc, bg=BG_CARD)
        dc_row.pack(fill=tk.X, pady=(4, 4))

        self.bat_hz_btn = self._make_btn(
            dc_row,
            f"Battery Refresh Rate: {self.engine.settings.battery_refresh_hz}Hz",
            "#0D4F4A", ACCENT_TEAL_HOVER,
            command=self._toggle_battery_hz,
            padx=10, pady=5, font=("Segoe UI", 8, "bold"),
        )
        self.bat_hz_btn.pack(side=tk.LEFT, padx=(0, 6))

        saver_on = self.engine.settings.enable_battery_saver_on_dc
        self.dc_saver_btn = self._make_btn(
            dc_row,
            f"Auto Battery Saver: {'ON' if saver_on else 'OFF'}",
            ACCENT_EMERALD_HOVER if saver_on else BTN_NEUTRAL,
            ACCENT_EMERALD if saver_on else BTN_NEUTRAL_HOVER,
            command=self._toggle_dc_saver,
            padx=10, pady=5, font=("Segoe UI", 8, "bold"),
        )
        self.dc_saver_btn.pack(side=tk.LEFT, padx=(0, 6))

        eco_on = self.engine.settings.manage_background_ecoqos
        self.ecoqos_btn = self._make_btn(
            dc_row,
            f"Background EcoQoS: {'ON' if eco_on else 'OFF'}",
            "#1E40AF" if eco_on else BTN_NEUTRAL,
            "#2563EB" if eco_on else BTN_NEUTRAL_HOVER,
            command=self._toggle_ecoqos,
            padx=10, pady=5, font=("Segoe UI", 8, "bold"),
        )
        self.ecoqos_btn.pack(side=tk.LEFT, padx=(0, 6))

        self._make_btn(
            dc_row,
            "Save & Apply CPU Tuning",
            ACCENT_CYAN_HOVER, ACCENT_CYAN,
            command=self._apply_custom_tuning,
            padx=12, pady=5, font=("Segoe UI", 8, "bold"), border_color=ACCENT_CYAN,
        ).pack(side=tk.RIGHT)

    def _build_games_page(self) -> None:
        page = tk.Frame(self.page_host, bg=BG_CANVAS)
        self._pages["games"] = page

        c_ban = self._create_card(page, "Live Game & GPU Detection Status", ACCENT_VIOLET, icon_name="game", pack_pady=(0, 8))
        tk.Label(c_ban, textvariable=self.vars["game_banner"], bg=BG_CARD, fg=TEXT_PRIMARY, font=("Segoe UI", 10, "bold"), anchor="w").pack(fill=tk.X, pady=(3, 4))
        toggles = tk.Frame(c_ban, bg=BG_CARD)
        toggles.pack(anchor="w")

        boost_on = self.engine.settings.auto_boost_apps
        self.app_boost_btn = self._make_btn(
            toggles,
            f"App 120Hz Auto-Boost: {'ON' if boost_on else 'OFF'}",
            "#1E40AF" if boost_on else BTN_NEUTRAL,
            "#2563EB" if boost_on else BTN_NEUTRAL_HOVER,
            command=self._toggle_app_boost,
            padx=10, pady=4, font=("Segoe UI", 8, "bold"),
        )
        self.app_boost_btn.pack(side=tk.LEFT, padx=(0, 6))

        b_gpu_on = self.engine.settings.browsers_on_nvidia_gpu
        self.browser_gpu_btn = self._make_btn(
            toggles,
            self._browser_gpu_label(),
            "#1E3A8A" if b_gpu_on else BTN_NEUTRAL,
            "#1D4ED8" if b_gpu_on else BTN_NEUTRAL_HOVER,
            command=self._toggle_browser_gpu,
            padx=10, pady=4, font=("Segoe UI", 8, "bold"),
        )
        self.browser_gpu_btn.pack(side=tk.LEFT)

        lists = tk.Frame(page, bg=BG_CANVAS)
        lists.pack(fill=tk.BOTH, expand=True)
        lists.columnconfigure(0, weight=1, uniform="gl")
        lists.columnconfigure(1, weight=1, uniform="gl")
        lists.rowconfigure(0, weight=1)

        # Left List: Games -> Auto 80-85°C CPU Mode
        c_g = self._create_card(lists, "Games -> Auto 80–85°C Mode List", ACCENT_TEAL, icon_name="temp", row=0, col=0)
        self.game_listbox = tk.Listbox(
            c_g, bg=BG_CONSOLE, fg=TEXT_PRIMARY, selectbackground="#1D4ED8",
            relief="flat", highlightbackground=BORDER_SUBTLE, highlightthickness=1,
            font=("Consolas", 9),
        )
        self.game_listbox.pack(fill=tk.BOTH, expand=True, pady=(6, 6))
        g_btns = tk.Frame(c_g, bg=BG_CARD)
        g_btns.pack(fill=tk.X)
        self._make_btn(g_btns, "Browse Game .exe...", ACCENT_TEAL_HOVER, ACCENT_TEAL, command=self._browse_add_game, padx=9, pady=4, font=("Segoe UI", 8, "bold")).pack(side=tk.LEFT, padx=(0, 5))
        self._make_btn(g_btns, "Remove", BTN_NEUTRAL, "#991B1B", command=lambda: self._remove_list_item("game"), padx=9, pady=4, font=("Segoe UI", 8)).pack(side=tk.LEFT)

        # Right List: Creative/Game 120Hz Auto-Boost
        c_a = self._create_card(lists, "120Hz App Auto-Boost List", ACCENT_CYAN, icon_name="display", row=0, col=1)
        self.boost_listbox = tk.Listbox(
            c_a, bg=BG_CONSOLE, fg=TEXT_PRIMARY, selectbackground="#1D4ED8",
            relief="flat", highlightbackground=BORDER_SUBTLE, highlightthickness=1,
            font=("Consolas", 9),
        )
        self.boost_listbox.pack(fill=tk.BOTH, expand=True, pady=(6, 6))
        a_btns = tk.Frame(c_a, bg=BG_CARD)
        a_btns.pack(fill=tk.X)
        self._make_btn(a_btns, "Browse App .exe...", "#1D4ED8", "#2563EB", command=self._browse_add_boost, padx=9, pady=4, font=("Segoe UI", 8, "bold")).pack(side=tk.LEFT, padx=(0, 5))
        self._make_btn(a_btns, "Remove", BTN_NEUTRAL, "#991B1B", command=lambda: self._remove_list_item("boost"), padx=9, pady=4, font=("Segoe UI", 8)).pack(side=tk.LEFT)

        self._reload_listboxes()

    def _build_system_page(self) -> None:
        page = tk.Frame(self.page_host, bg=BG_CANVAS)
        self._pages["system"] = page

        c_sys = self._create_card(page, "Notifications, Startup & Maintenance", ACCENT_CYAN, icon_name="settings", pack_pady=(0, 8))
        row_a = tk.Frame(c_sys, bg=BG_CARD)
        row_a.pack(fill=tk.X, pady=(4, 6))

        notif_on = self.engine.settings.show_notifications
        self.notify_btn = self._make_btn(
            row_a,
            f"HUD Toast Alerts: {'ON' if notif_on else 'OFF'}",
            "#1E40AF" if notif_on else BTN_NEUTRAL,
            "#2563EB" if notif_on else BTN_NEUTRAL_HOVER,
            command=self._toggle_notifications,
            padx=10, pady=5, font=("Segoe UI", 8, "bold"),
        )
        self.notify_btn.pack(side=tk.LEFT, padx=(0, 6))

        if self.on_startup_toggle and self.is_startup_enabled:
            self.startup_btn = self._make_btn(
                row_a,
                "Disable Auto-Start" if self.is_startup_enabled() else "Enable Auto-Start on Login",
                BTN_NEUTRAL, BTN_NEUTRAL_HOVER,
                command=self._toggle_startup,
                padx=10, pady=5, font=("Segoe UI", 8, "bold"),
            )
            self.startup_btn.pack(side=tk.LEFT, padx=(0, 6))

        if self.engine.get_afterburner_path():
            self._make_btn(row_a, "Start Live °C Sensor", "#0F2942", "#1E3A5F", command=self._enable_live_cpu_temp, padx=10, pady=5, font=("Segoe UI", 8, "bold"), border_color=ACCENT_CYAN).pack(side=tk.LEFT, padx=(0, 6))

        self._make_btn(row_a, "Export Diagnostics", BTN_NEUTRAL, BTN_NEUTRAL_HOVER, command=self._export_diag, padx=10, pady=5, font=("Segoe UI", 8, "bold")).pack(side=tk.RIGHT)
        self._make_btn(row_a, "Restore Windows Defaults", "#7F1D1D", "#991B1B", command=self._restore_defaults, padx=10, pady=5, font=("Segoe UI", 8, "bold")).pack(side=tk.RIGHT, padx=(0, 6))

        row_b = tk.Frame(c_sys, bg=BG_CARD)
        row_b.pack(fill=tk.X)
        tk.Label(row_b, text="Preview Floating HUD Toast:", bg=BG_CARD, fg=TEXT_MUTED, font=("Segoe UI", 8, "bold")).pack(side=tk.LEFT, padx=(0, 8))
        self._make_btn(row_b, "Preview Performance", "#0F2942", "#1E3A5F", command=lambda: self._preview_toast("perf"), padx=8, pady=3, font=("Segoe UI", 8), border_color=ACCENT_CYAN).pack(side=tk.LEFT, padx=(0, 5))
        self._make_btn(row_b, "Preview 80–85°C Game", "#0B2E2B", "#114641", command=lambda: self._preview_toast("cool"), padx=8, pady=3, font=("Segoe UI", 8), border_color=ACCENT_TEAL).pack(side=tk.LEFT, padx=(0, 5))
        self._make_btn(row_b, "Preview Battery", "#0A2E22", "#114633", command=lambda: self._preview_toast("battery"), padx=8, pady=3, font=("Segoe UI", 8), border_color=ACCENT_EMERALD).pack(side=tk.LEFT)

        c_log = self._create_card(page, "Live Hardware & Event Telemetry Console", ACCENT_TEAL, icon_name="profile", pack_pady=(0, 2), expand=True)
        self.log_box = tk.Text(
            c_log,
            bg=BG_CONSOLE,
            fg=TEXT_SECONDARY,
            relief="flat",
            bd=8,
            highlightbackground=BORDER_SUBTLE,
            highlightthickness=1,
            font=("Consolas", 9),
            state=tk.DISABLED,
        )
        self.log_box.pack(fill=tk.BOTH, expand=True, pady=(6, 0))
        self.log_box.tag_config("ts", foreground=TEXT_MUTED)
        self.log_box.tag_config("warn", foreground="#FBBF24")
        self.log_box.tag_config("cool", foreground="#2DD4BF")
        self.log_box.tag_config("perf", foreground=ACCENT_CYAN)
        self.log_box.tag_config("bat", foreground="#34D399")

    # ------------------------------------------------------------------
    # Tab Selection & Visualization Helpers
    # ------------------------------------------------------------------
    def _select_tab(self, tab_key: str) -> None:
        self._current_tab = tab_key
        titles = {
            "overview": ("System Overview", "Real-time telemetry, power automation & live clock timeline"),
            "tuning": ("CPU & Game Tuning", "14-core matrix, 80–85°C CPU-only game caps & battery optimization"),
            "games": ("Games & Apps", "Manage games that auto-trigger 80–85°C CPU Game Mode & 120Hz boost"),
            "system": ("System & Logs", "Startup, floating HUD toast notifications, diagnostics & console"),
        }
        title, sub = titles[tab_key]
        self.vars["page_title"].set(title)
        self.vars["page_sub"].set(sub)

        for key, frame in self._pages.items():
            if key == tab_key:
                frame.pack(fill=tk.BOTH, expand=True)
            else:
                frame.pack_forget()

        icon_map = {"overview": "nav_overview", "tuning": "nav_cpu", "games": "nav_games", "system": "nav_system"}
        accent_map = {"overview": ACCENT_CYAN, "tuning": ACCENT_TEAL, "games": ACCENT_VIOLET, "system": ACCENT_CYAN}
        for key, (_row, btn, bar) in self._nav_btns.items():
            active = key == tab_key
            ac = accent_map[key]
            bar.config(bg=ac if active else BG_SIDEBAR)
            btn.config(
                bg=BG_ELEVATED if active else BG_SIDEBAR,
                fg=TEXT_PRIMARY if active else TEXT_MUTED,
                image=self._icons.get(icon_map[key], ac if active else TEXT_MUTED, size=17) if self._icons else "",
            )

    def _draw_chart(self) -> None:
        if not hasattr(self, "chart_canvas"):
            return
        cv = self.chart_canvas
        w, h = cv.winfo_width(), cv.winfo_height()
        if w < 40 or h < 30:
            return
        cv.delete("all")

        # Subtle gridlines
        for frac in (0.25, 0.50, 0.75):
            y = int(round(h * frac))
            cv.create_line(0, y, w, y, fill="#111A2E", dash=(3, 4))

        n = len(self._cpu_history)
        if n < 2:
            return
        pad_y = 6
        usable_h = max(10, h - 2 * pad_y)
        pts_cpu: List[float] = []
        pts_clk: List[float] = []
        for i, (cpu_v, clk_v) in enumerate(zip(self._cpu_history, self._clk_history)):
            x = (i / float(n - 1)) * (w - 4) + 2
            y_cpu = h - pad_y - (max(0.0, min(100.0, cpu_v)) / 100.0) * usable_h
            # Scale 0..5200 MHz onto chart
            y_clk = h - pad_y - (max(0.0, min(5200.0, clk_v)) / 5200.0) * usable_h
            pts_cpu.extend((x, y_cpu))
            pts_clk.extend((x, y_clk))

        poly_cpu = [2, h - 2] + pts_cpu + [w - 2, h - 2]
        cv.create_polygon(poly_cpu, fill="#0D253E", outline="")
        cv.create_line(pts_cpu, fill=ACCENT_CYAN, width=2, smooth=True)
        cv.create_line(pts_clk, fill=ACCENT_TEAL, width=1.6, dash=(4, 2), smooth=True)

    # ------------------------------------------------------------------
    # Settings & Action Callbacks
    # ------------------------------------------------------------------
    def _save_and_apply(self, reinit_powercfg: bool = False) -> None:
        if reinit_powercfg:
            self.engine._powercfg_initialized = False
        self.engine.save_settings()
        tray_handled = (not is_admin()) and is_tray_elevated_running() and notify_running_tray_sync()
        if tray_handled:
            time.sleep(0.25)
            self.engine.reload_settings_if_changed()
            self.engine.active_profile = self.engine.resolve_target_profile()
        else:
            notify_running_tray_sync()
            self.engine.evaluate_and_apply(force=True)
        if self.on_mode_change:
            self.on_mode_change(self.engine.settings.mode_policy)
        self._update_once()

    def _set_policy(self, policy: str) -> None:
        self.engine.settings.mode_policy = policy
        self._save_and_apply()

    def _set_temp_control(self, temp_mode: str) -> None:
        self.engine.settings.ac_temp_control = temp_mode
        self._save_and_apply()

    def _set_gpu_mode(self, gpu_mode: str) -> None:
        ok, msg = self.engine.apply_nvidia_gpu_mode(gpu_mode, allow_uac=True)
        if self.on_mode_change:
            self.on_mode_change(self.engine.settings.mode_policy)
        self._update_once()
        if not ok:
            messagebox.showwarning("PSPM 2.0 — NVIDIA GPU", msg)

    def _enable_silent_gpu_admin(self) -> None:
        launched, rc = run_elevated_self("--authorize-admin-tray", wait_ms=15000)
        if launched and rc == 0:
            self.engine.evaluate_and_apply(force=True)
            self._update_once()
            messagebox.showinfo(
                "PSPM 2.0",
                "Silent Auto-Off enabled!\nPSPM 2.0 Tray now runs with Administrator approval to automatically turn NVIDIA GPU OFF on Battery and ON on AC.",
            )
        elif not launched:
            messagebox.showwarning("PSPM 2.0", "Administrator approval (UAC) was cancelled.")

    def _apply_custom_tuning(self) -> None:
        self.engine.settings.ac_game_p_freq_mhz = int(self.var_p_mhz.get())
        self.engine.settings.ac_game_e_freq_mhz = int(self.var_e_mhz.get())
        self.engine.settings.ac_game_max_pct = int(self.var_cool_pct.get())
        self._save_and_apply(reinit_powercfg=True)
        messagebox.showinfo(
            "PSPM 2.0",
            f"Saved CPU-only Game tuning (80–85°C target):\n"
            f"P/E Cap = {self.engine.settings.ac_game_p_freq_mhz} / "
            f"{self.engine.settings.ac_game_e_freq_mhz} MHz ({self.engine.settings.ac_game_max_pct}% max).\n"
            "RTX 3050 GPU remains completely unthrottled.",
        )

    def _toggle_adaptive_cpu(self) -> None:
        nv = not self.engine.settings.ac_game_adaptive_cpu
        self.engine.settings.ac_game_adaptive_cpu = nv
        self._set_btn_theme(
            self.adaptive_cpu_btn,
            "#0D4F4A" if nv else BTN_NEUTRAL,
            ACCENT_TEAL_HOVER if nv else BTN_NEUTRAL_HOVER,
            text=f"Adaptive Live CPU °C: {'ON' if nv else 'OFF'}",
        )
        self._save_and_apply()

    def _toggle_battery_hz(self) -> None:
        new_hz = 120 if self.engine.settings.battery_refresh_hz == 60 else 60
        self.engine.settings.battery_refresh_hz = new_hz
        self.bat_hz_btn.config(text=f"Battery Refresh Rate: {new_hz}Hz")
        self._save_and_apply()

    def _toggle_dc_saver(self) -> None:
        nv = not self.engine.settings.enable_battery_saver_on_dc
        self.engine.settings.enable_battery_saver_on_dc = nv
        self._set_btn_theme(
            self.dc_saver_btn,
            ACCENT_EMERALD_HOVER if nv else BTN_NEUTRAL,
            ACCENT_EMERALD if nv else BTN_NEUTRAL_HOVER,
            text=f"Auto Battery Saver: {'ON' if nv else 'OFF'}",
        )
        self._save_and_apply(reinit_powercfg=True)

    def _toggle_ecoqos(self) -> None:
        nv = not self.engine.settings.manage_background_ecoqos
        self.engine.settings.manage_background_ecoqos = nv
        self._set_btn_theme(
            self.ecoqos_btn,
            "#1E40AF" if nv else BTN_NEUTRAL,
            "#2563EB" if nv else BTN_NEUTRAL_HOVER,
            text=f"Background EcoQoS: {'ON' if nv else 'OFF'}",
        )
        self._save_and_apply()

    def _toggle_ac_14core(self) -> None:
        nv = not self.engine.settings.ac_14core_full_performance
        self.engine.settings.ac_14core_full_performance = nv
        self._set_btn_theme(
            self.ac14_tune_btn,
            ACCENT_VIOLET if nv else BTN_NEUTRAL,
            ACCENT_VIOLET_HOVER if nv else BTN_NEUTRAL_HOVER,
            text=f"AC 14-Core Max: {'ON' if nv else 'OFF'}",
        )
        self._save_and_apply(reinit_powercfg=True)

    def _toggle_app_boost(self) -> None:
        nv = not self.engine.settings.auto_boost_apps
        self.engine.settings.auto_boost_apps = nv
        self._set_btn_theme(
            self.app_boost_btn,
            "#1E40AF" if nv else BTN_NEUTRAL,
            "#2563EB" if nv else BTN_NEUTRAL_HOVER,
            text=f"App 120Hz Auto-Boost: {'ON' if nv else 'OFF'}",
        )
        self._save_and_apply()

    def _browser_gpu_label(self) -> str:
        return f"Chrome/Brave -> RTX 3050: {'ON' if self.engine.settings.browsers_on_nvidia_gpu else 'OFF'}"

    def _toggle_browser_gpu(self) -> None:
        nv = not self.engine.settings.browsers_on_nvidia_gpu
        self.engine.settings.browsers_on_nvidia_gpu = nv
        self.engine.save_settings()
        self.engine._gpu_pref_initialized = False
        self.engine._apply_gpu_preference(self.engine.active_profile or "battery")
        self._set_btn_theme(
            self.browser_gpu_btn,
            "#1E3A8A" if nv else BTN_NEUTRAL,
            "#1D4ED8" if nv else BTN_NEUTRAL_HOVER,
            text=self._browser_gpu_label(),
        )
        messagebox.showinfo("PSPM 2.0", f"Chrome/Brave -> RTX 3050 is now {'ON' if nv else 'OFF'}.\nRestart browsers to apply.")

    def _toggle_notifications(self) -> None:
        nv = not self.engine.settings.show_notifications
        self.engine.settings.show_notifications = nv
        self.engine.save_settings()
        self._set_btn_theme(
            self.notify_btn,
            "#1E40AF" if nv else BTN_NEUTRAL,
            "#2563EB" if nv else BTN_NEUTRAL_HOVER,
            text=f"HUD Toast Alerts: {'ON' if nv else 'OFF'}",
        )

    def _toggle_startup(self) -> None:
        if not (self.on_startup_toggle and self.is_startup_enabled):
            return
        target = not self.is_startup_enabled()
        ok, msg = self.on_startup_toggle(target)
        if ok:
            self.startup_btn.config(text="Disable Auto-Start" if target else "Enable Auto-Start on Login")
            messagebox.showinfo("PSPM 2.0", msg)
        else:
            messagebox.showerror("PSPM 2.0", msg)

    def _reload_listboxes(self) -> None:
        self.game_listbox.delete(0, tk.END)
        for item in sorted(self.engine.settings.game_cool_list):
            self.game_listbox.insert(tk.END, item)
        self.boost_listbox.delete(0, tk.END)
        for item in sorted(self.engine.settings.app_boost_list):
            self.boost_listbox.insert(tk.END, item)

    def _browse_add_game(self) -> None:
        path = filedialog.askopenfilename(title="Select Game Executable", filetypes=[("Executable", "*.exe")])
        if not path:
            return
        exe = os.path.basename(path).lower()
        if exe not in [g.lower() for g in self.engine.settings.game_cool_list]:
            self.engine.settings.game_cool_list.append(exe)
        if exe not in [a.lower() for a in self.engine.settings.app_boost_list]:
            self.engine.settings.app_boost_list.append(exe)
        self._reload_listboxes()
        self._save_and_apply()

    def _browse_add_boost(self) -> None:
        path = filedialog.askopenfilename(title="Select App Executable", filetypes=[("Executable", "*.exe")])
        if not path:
            return
        exe = os.path.basename(path).lower()
        if exe not in [a.lower() for a in self.engine.settings.app_boost_list]:
            self.engine.settings.app_boost_list.append(exe)
        self._reload_listboxes()
        self._save_and_apply()

    def _remove_list_item(self, which: str) -> None:
        lb = self.game_listbox if which == "game" else self.boost_listbox
        sel = lb.curselection()
        if not sel:
            return
        val = lb.get(sel[0]).lower()
        target_list = self.engine.settings.game_cool_list if which == "game" else self.engine.settings.app_boost_list
        target_list[:] = [x for x in target_list if x.lower() != val]
        self._reload_listboxes()
        self._save_and_apply()

    def _restore_defaults(self) -> None:
        self.engine.settings.mode_policy = "auto"
        self.engine.save_settings()
        self.engine.restore_windows_defaults()
        self._update_once()
        messagebox.showinfo("PSPM 2.0", "Windows default power, display, and process settings restored.")

    def _enable_live_cpu_temp(self) -> None:
        ok, msg = self.engine.launch_afterburner_sensor()
        self._update_once()
        if ok and self.root is not None:
            self.root.after(2200, self._update_once)
        else:
            messagebox.showwarning("PSPM 2.0", msg)

    def _export_diag(self) -> None:
        path = self.engine.export_diagnostics()
        self._update_once()
        messagebox.showinfo("PSPM 2.0", f"Diagnostics saved to:\n{path}")

    def _preview_toast(self, force_mode: Optional[str] = None) -> None:
        snap = self.engine.get_snapshot()
        mode = force_mode or ("battery" if snap.active_profile == "battery" else ("cool" if snap.ac_cool_active else "perf"))
        cool_chip = f"{snap.game_p_freq_mhz / 1000:.1f} / {snap.game_e_freq_mhz / 1000:.1f} GHz"
        if mode == "battery":
            show_toast_async(
                "Battery Eco Mode",
                f"{snap.battery_percent}% • {snap.battery_time_str}",
                chips=[f"{snap.refresh_hz}Hz", "Balanced Guard", f"Cap {snap.dc_freq_cap_mhz}MHz"],
                mode="battery",
            )
        elif mode == "cool":
            target_lbl = snap.active_game_name or f"{snap.game_temp_min_c}–{snap.game_temp_max_c}°C CPU Lock"
            show_toast_async(
                f"Game Mode ({snap.game_temp_min_c}–{snap.game_temp_max_c}°C CPU)",
                f"Active for {target_lbl} • GPU Uncapped ({cool_chip})",
                chips=[f"{snap.refresh_hz}Hz", f"CPU {snap.game_temp_min_c}–{snap.game_temp_max_c}°C", "GPU Free"],
                mode="cool",
            )
        else:
            show_toast_async(
                "14-Core Full Performance",
                f"AC Connected • {snap.cores_summary}",
                chips=[f"{snap.refresh_hz}Hz", "14 Cores Active", f"{snap.cpu_freq_mhz:.0f} MHz"],
                mode="perf",
            )

    def _refresh_button_states(self, active_temp: str, active_policy: str, active_gpu: str = "auto") -> None:
        t_pal = {"auto": ("#1D4ED8", "#2563EB"), "game": (ACCENT_EMERALD_HOVER, ACCENT_EMERALD), "uncapped": (ACCENT_AMBER, ACCENT_AMBER_HOVER)}
        for btn_map in (self.temp_btns, self.temp_btns_tuning):
            for key, btn in btn_map.items():
                bg, hov = t_pal[key] if key == active_temp else (BTN_NEUTRAL, BTN_NEUTRAL_HOVER)
                self._set_btn_theme(btn, bg, hov)

        m_pal = {"auto": ("#1D4ED8", "#2563EB"), "battery": (ACCENT_EMERALD_HOVER, ACCENT_EMERALD), "performance": (ACCENT_AMBER, ACCENT_AMBER_HOVER)}
        for key, btn in self.mode_btns.items():
            bg, hov = m_pal[key] if key == active_policy else (BTN_NEUTRAL, BTN_NEUTRAL_HOVER)
            self._set_btn_theme(btn, bg, hov)

        g_pal = {"auto": ("#1D4ED8", "#2563EB"), "on": (ACCENT_EMERALD_HOVER, ACCENT_EMERALD), "off": ("#991B1B", "#B91C1C")}
        for key, btn in self.gpu_mode_btns.items():
            bg, hov = g_pal[key] if key == active_gpu else (BTN_NEUTRAL, BTN_NEUTRAL_HOVER)
            self._set_btn_theme(btn, bg, hov)

    # ------------------------------------------------------------------
    # Live Refresh Loop
    # ------------------------------------------------------------------
    def _update_once(self) -> None:
        snap = self.engine.get_snapshot()

        if snap.active_profile == "battery":
            self.vars["hero_badge"].set(f"⚡ BATTERY ECO  •  {snap.refresh_hz}Hz")
            self.hero_pill.config(bg="#0A2E22", fg="#34D399", highlightbackground="#34D399")
        elif snap.ac_cool_active:
            self.vars["hero_badge"].set(f"◆ {snap.game_temp_min_c}–{snap.game_temp_max_c}°C SMART COOL  •  {snap.refresh_hz}Hz")
            self.hero_pill.config(bg="#0B2E2B", fg="#2DD4BF", highlightbackground="#2DD4BF")
        else:
            self.vars["hero_badge"].set(f"● PLUGGED-IN NATIVE  •  {snap.refresh_hz}Hz")
            self.hero_pill.config(bg="#0F2942", fg=ACCENT_CYAN, highlightbackground=ACCENT_CYAN)

        self.vars["side_src"].set(f"{'AC' if snap.ac_connected else 'BAT'} ({snap.battery_percent}%) • {snap.refresh_hz}Hz")
        self.vars["side_hz"].set(
            f"CPU Temp: {snap.cpu_temp_c:.0f}°C" if snap.cpu_temp_c is not None else "CPU Temp: --°C"
        )
        self.vars["side_cpus"].set(snap.cores_summary)
        self.vars["side_temp"].set(
            f"{snap.game_temp_min_c}–{snap.game_temp_max_c}°C CPU Game"
            if snap.ac_cool_active
            else ("Uncapped Max" if snap.ac_connected else f"DC Cap {snap.dc_freq_cap_mhz}MHz")
        )

        self.vars["power"].set(f"{'AC Connected' if snap.ac_connected else 'Battery'} ({snap.battery_percent}%)  •  {snap.battery_time_str}")
        self._update_meter("battery", snap.battery_percent, ACCENT_CORAL if snap.battery_percent <= 20 else (ACCENT_AMBER if snap.battery_percent <= 45 else ACCENT_EMERALD))

        prof_str = f"Profile: {snap.active_profile.upper()}"
        if snap.active_game_name:
            prof_str += f"  [Game: {snap.active_game_name}]"
        self.vars["profile"].set(prof_str)
        self.vars["overlay"].set(snap.overlay_name)
        self.vars["refresh"].set(f"Panel: {snap.refresh_hz} Hz  •  Mode: {snap.mode_policy.upper()}")

        prochot = snap.cpu_freq_mhz > 0 and snap.cpu_freq_mhz < 850 and snap.cpu_percent >= 15
        cpu_str = f"{snap.cpu_percent:.0f}% Load  •  {snap.cpu_freq_mhz:.0f} MHz  •  {snap.cores_summary}"
        if prochot:
            cpu_str += "  [PROCHOT!]"
        self.vars["cpu"].set(cpu_str)
        self.cpu_val_lbl.config(fg="#FBBF24" if prochot else TEXT_PRIMARY)
        self._update_meter("cpu", snap.cpu_percent, "#FBBF24" if prochot else (ACCENT_TEAL if snap.ac_cool_active else ACCENT_CYAN))
        self.vars["cpu_temp"].set(f"Target: {snap.ac_temp_status_str}")

        if snap.cpu_temp_c is not None:
            t_c = snap.cpu_temp_c
            self.vars["cpu_temp_badge"].set(f"{t_c:.0f}°C")
            t_col = ACCENT_CORAL if t_c >= 90 else ("#FBBF24" if t_c > snap.game_temp_max_c else ACCENT_EMERALD)
            t_bg = "#3A1319" if t_c >= 90 else ("#33250A" if t_c > snap.game_temp_max_c else "#0A2E22")
            self.cpu_temp_pill.config(fg=t_col, bg=t_bg, highlightbackground=t_col)
            if hasattr(self, "sensor_btn") and self.sensor_btn.winfo_ismapped():
                self.sensor_btn.pack_forget()
        else:
            self.vars["cpu_temp_badge"].set("--°C")
            self.cpu_temp_pill.config(fg=TEXT_MUTED, bg=BG_ELEVATED, highlightbackground=BORDER_BRIGHT)
            if hasattr(self, "sensor_btn") and self.engine.get_afterburner_path() and not self.sensor_btn.winfo_ismapped():
                self.sensor_btn.pack(side=tk.RIGHT)

        ram_str = f"{snap.ram_used_gb:.1f} / {snap.ram_total_gb:.1f} GB"
        self.vars["ram"].set(ram_str)
        ram_sub = f"{snap.ram_percent:.0f}% Used" + ("  •  [HIGH RAM!]" if snap.ram_percent >= 88 else "")
        self.vars["ram_sub"].set(ram_sub)
        ram_col = ACCENT_CORAL if snap.ram_percent >= 88 else ("#F59E0B" if snap.ram_percent >= 75 else ACCENT_VIOLET)
        self.ram_val_lbl.config(fg=ACCENT_CORAL if snap.ram_percent >= 88 else TEXT_PRIMARY)
        self._update_meter("ram", snap.ram_percent, ram_col)

        self.vars["bat_health"].set(snap.battery_health_str)
        active_app = snap.active_game_name or snap.boost_app_name or "Idle (No Game)"
        self.vars["dc_cap"].set(active_app)
        t_rng = f"{snap.game_temp_min_c}–{snap.game_temp_max_c}°C"
        self.vars["app_sub"].set(
            "Game Protected on Battery • Hz & RTX Held" if (snap.active_game_name and not snap.ac_connected) else (
                (f"{t_rng} Smart CPU Cool + RTX Free" if snap.ac_cool_active else "AC Uncapped (RTX Free)") if snap.active_game_name else (
                    "120Hz Boost Active" if snap.boost_app_name else (
                        f"{t_rng} Cool Active" if snap.ac_cool_active else (f"Smart Cool Ready in Games • 120Hz" if snap.ac_connected else f"DC Cap: {snap.dc_freq_cap_mhz} MHz")
                    )
                )
            )
        )

        gpu_pct = 0.0
        for part in snap.gpu_summary.split("|"):
            sp = part.strip()
            if sp.endswith("%"):
                try:
                    gpu_pct = float(sp[:-1])
                    break
                except ValueError:
                    pass
            elif "% 3D)" in sp:
                try:
                    gpu_pct = float(sp.split("(")[-1].split("%")[0])
                    break
                except ValueError:
                    pass
        has_pnp_err = snap.nvidia_gpu_present and (snap.nvidia_gpu_problem_code not in (0, 22))
        if snap.nvidia_gpu_present and snap.nvidia_gpu_problem_code == 22 and not snap.nvidia_gpu_enabled:
            self.vars["gpu"].set("Intel UHD Only  •  RTX 3050 OFF")
            self.vars["gpu_sub"].set("NVIDIA GPU completely turned OFF (0W Battery Eco)")
            self.vars["gpu_temp_badge"].set("GPU OFF")
            self.gpu_temp_pill.config(fg=ACCENT_TEAL, bg="#0B2E2B", highlightbackground=ACCENT_TEAL)
        elif has_pnp_err:
            self.vars["gpu"].set(f"Intel UHD + RTX 3050 (Error {snap.nvidia_gpu_problem_code})")
            self.vars["gpu_sub"].set("Driver recovering — click GPU ON (or restart Windows if it persists)")
            self.vars["gpu_temp_badge"].set(f"ERR {snap.nvidia_gpu_problem_code}")
            self.gpu_temp_pill.config(fg="#FBBF24", bg="#33250A", highlightbackground="#FBBF24")
        elif snap.nvidia_gpu_present and not snap.nvidia_gpu_enabled:
            self.vars["gpu"].set("Intel UHD Only  •  RTX 3050 OFF")
            self.vars["gpu_sub"].set("NVIDIA GPU completely turned OFF (0W Battery Eco)")
            self.vars["gpu_temp_badge"].set("GPU OFF")
            self.gpu_temp_pill.config(fg=ACCENT_TEAL, bg="#0B2E2B", highlightbackground=ACCENT_TEAL)
        elif snap.gpu_temp_c is not None:
            self.vars["gpu"].set(f"NVIDIA RTX 3050  •  {gpu_pct:.0f}% Load")
            g_rest = snap.gpu_summary.split("|", 1)[-1].strip() if "|" in snap.gpu_summary else snap.gpu_summary
            self.vars["gpu_sub"].set(f"{g_rest}  •  Uncontrolled (Monitor Only)")
            gt = snap.gpu_temp_c
            g_col = ACCENT_CORAL if gt >= 92 else ("#FBBF24" if gt >= 87 else ACCENT_EMERALD)
            g_bg = "#3A1319" if gt >= 92 else ("#33250A" if gt >= 87 else "#0A2E22")
            self.vars["gpu_temp_badge"].set(f"{gt:.0f}°C")
            self.gpu_temp_pill.config(fg=g_col, bg=g_bg, highlightbackground=g_col)
        else:
            self.vars["gpu"].set("Intel UHD + RTX 3050")
            self.vars["gpu_sub"].set(snap.gpu_summary)
            self.vars["gpu_temp_badge"].set("D3 Eco")
            self.gpu_temp_pill.config(fg=ACCENT_EMERALD, bg="#0A2E22", highlightbackground=ACCENT_EMERALD)
        self._update_meter("gpu", gpu_pct, ACCENT_AMBER if gpu_pct >= 80 else ACCENT_EMERALD)

        if not snap.nvidia_gpu_present:
            self.vars["gpu_ctrl_status"].set("NVIDIA GPU: Not Detected")
        elif has_pnp_err:
            self.vars["gpu_ctrl_status"].set(f"RTX 3050 Error {snap.nvidia_gpu_problem_code} (Click GPU ON)")
        elif snap.nvidia_gpu_mode == "off":
            self.vars["gpu_ctrl_status"].set("RTX 3050 OFF (Manual Lock)" if not snap.nvidia_gpu_enabled else "RTX 3050: Pending OFF (Needs Admin)")
        elif snap.nvidia_gpu_mode == "on":
            self.vars["gpu_ctrl_status"].set("RTX 3050 ON (Manual Override)")
        else:
            if not snap.nvidia_gpu_enabled:
                self.vars["gpu_ctrl_status"].set("RTX 3050 OFF (Battery Auto-Off)")
            elif not snap.ac_connected or snap.active_profile == "battery":
                if snap.gpu_protected_app:
                    self.vars["gpu_ctrl_status"].set(f"RTX 3050 Held ON (Game Protected: {snap.gpu_protected_app})")
                else:
                    self.vars["gpu_ctrl_status"].set("Auto-Off Waiting for Admin" if not snap.is_admin else "RTX 3050 Turning OFF...")
            else:
                self.vars["gpu_ctrl_status"].set("RTX 3050 Auto (Turns OFF on Battery)")

        if hasattr(self, "gpu_admin_btn"):
            if not snap.is_admin and snap.nvidia_gpu_present:
                if not self.gpu_admin_btn.winfo_ismapped():
                    self.gpu_admin_btn.pack(side=tk.RIGHT)
            elif self.gpu_admin_btn.winfo_ismapped():
                self.gpu_admin_btn.pack_forget()

        self._cpu_history.append(snap.cpu_percent)
        self._clk_history.append(snap.cpu_freq_mhz)
        t_txt = f"{snap.cpu_temp_c:.0f}°C ({snap.cpu_temp_source})" if snap.cpu_temp_c is not None else snap.cpu_temp_source
        self.vars["chart_info"].set(f"Load: {snap.cpu_percent:.0f}%  •  Clock: {snap.cpu_freq_mhz:.0f} MHz  •  CPU Temp: {t_txt}")
        self._draw_chart()

        if self._current_tab == "tuning" and self._core_tiles:
            matrix = self.engine.get_core_matrix()
            for idx, pct, unparked in matrix[: len(self._core_tiles)]:
                tile, lbl_id, lbl_val = self._core_tiles[idx]
                if not unparked:
                    bg, fg_id, fg_v = "#090D16", "#475569", "#475569"
                elif pct >= 55:
                    bg, fg_id, fg_v = "#0F2942", ACCENT_CYAN, TEXT_PRIMARY
                elif snap.ac_cool_active:
                    bg, fg_id, fg_v = "#0B2E2B", ACCENT_TEAL, TEXT_PRIMARY
                else:
                    bg, fg_id, fg_v = BG_ELEVATED, TEXT_MUTED, ACCENT_EMERALD
                tile.config(bg=bg)
                lbl_id.config(bg=bg, fg=fg_id)
                lbl_val.config(bg=bg, fg=fg_v, text=f"{pct:.0f}%" if unparked else "PARK")
            t_lbl = f"{snap.cpu_temp_c:.0f}°C" if snap.cpu_temp_c is not None else "--°C"
            self.vars["matrix_hdr"].set(f"CPU Temp: {t_lbl}  •  {snap.cores_summary}  •  Clock: {snap.cpu_freq_mhz:.0f} MHz")

        self.vars["game_banner"].set(
            f"Running Game ({snap.game_temp_min_c}–{snap.game_temp_max_c}°C CPU-Only): {snap.active_game_name or 'None'}   |   120Hz Boost App: {snap.boost_app_name or 'None'}"
        )

        self._refresh_button_states(snap.ac_temp_control, snap.mode_policy, snap.nvidia_gpu_mode)

        if hasattr(self, "log_box"):
            self.log_box.config(state=tk.NORMAL)
            self.log_box.delete("1.0", tk.END)
            for line in self.engine.recent_events[-35:]:
                tag = ""
                low = line.lower()
                if "prochot" in low or "warning" in low:
                    tag = "warn"
                elif "80–85" in low or "80-85" in low or "75°c" in low or "game" in low:
                    tag = "cool"
                elif "performance" in low or "14-core" in low or "120hz" in low:
                    tag = "perf"
                elif "battery" in low or "60hz" in low:
                    tag = "bat"
                if line.startswith("[") and "]" in line:
                    idx = line.index("]") + 1
                    self.log_box.insert(tk.END, line[:idx], "ts")
                    self.log_box.insert(tk.END, line[idx:] + "\n", tag)
                else:
                    self.log_box.insert(tk.END, line + "\n", tag)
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
