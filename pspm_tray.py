"""PSPM 2.0 Native Win32 System Tray Service with Instant WM_POWERBROADCAST."""

from __future__ import annotations

import ctypes
import threading
import win32api
import win32con
import win32gui
from pathlib import Path
from typing import Callable, Optional, Tuple

from PIL import Image, ImageDraw

from pspm_config import APP_NAME, DATA_DIR, normalize_nvidia_gpu_mode, normalize_temp_control
from pspm_engine import PSPMEngine, is_admin, run_elevated_self
from pspm_gui import PSPMDashboard
from pspm_toast import prewarm_toast_host, show_toast_async

WM_TRAYICON = win32con.WM_USER + 20
WM_UPDATE_TRAY = win32con.WM_USER + 21
WM_SYNC_SETTINGS = win32gui.RegisterWindowMessage("PSPM2_SYNC_SETTINGS")
WM_POWERBROADCAST = 0x0218
PBT_APMPOWERSTATUSCHANGE = 0x000A
PBT_APMRESUMESUSPEND = 0x0007
PBT_APMRESUMEAUTOMATIC = 0x0012
TIMER_ID_POLL = 101
TIMER_ID_BOOT_CHECK = 102

ID_OPEN_DASHBOARD = 1001
ID_MODE_AUTO = 1002
ID_MODE_BATTERY = 1003
ID_MODE_PERFORMANCE = 1004
ID_TOGGLE_BAT_HZ = 1007
ID_TOGGLE_ALERTS = 1008
ID_TOGGLE_AC_14CORE = 1009
ID_TEMP_AUTO = 1010
ID_TEMP_GAME = 1011
ID_TEMP_UNCAPPED = 1012
ID_GPU_AUTO = 1013
ID_GPU_ON = 1014
ID_GPU_OFF = 1015
ID_GPU_ADMIN = 1016
ID_RESTORE_DEFAULTS = 1005
ID_EXIT = 1006

ICON_BATTERY_PATH = DATA_DIR / ".pspm_v2_battery.ico"
ICON_PERF_PATH = DATA_DIR / ".pspm_v2_perf.ico"
ICON_COOL_PATH = DATA_DIR / ".pspm_v2_cool.ico"


def _ensure_icons() -> None:
    """Generate crisp supersampled anti-aliased tray icons for Battery, Game Mode, and Performance."""
    if ICON_BATTERY_PATH.exists() and ICON_PERF_PATH.exists() and ICON_COOL_PATH.exists():
        return
    specs = (
        (ICON_BATTERY_PATH, (16, 185, 129), (10, 46, 34)),
        (ICON_PERF_PATH, (56, 189, 248), (15, 41, 66)),
        (ICON_COOL_PATH, (45, 212, 191), (11, 46, 43)),
    )
    for path, ring_rgb, fill_rgb in specs:
        if path.exists():
            continue
        sz = 128
        img = Image.new("RGBA", (sz, sz), (0, 0, 0, 0))
        draw = ImageDraw.Draw(img)
        draw.ellipse((6, 6, sz - 6, sz - 6), fill=fill_rgb + (255,), outline=ring_rgb + (255,), width=10)
        # Sleek crisp lightning glyph
        bolt = [(68, 22), (38, 68), (62, 68), (56, 106), (90, 58), (66, 58)]
        draw.polygon(bolt, fill=(248, 250, 252, 255))
        img.save(path, format="ICO", sizes=[(48, 48), (32, 32), (16, 16)])


class PSPMTrayApp:
    """Runs a hidden Win32 window for instant power events + system tray UI."""

    def __init__(
        self,
        engine: PSPMEngine,
        on_startup_toggle: Optional[Callable[[bool], Tuple[bool, str]]] = None,
        is_startup_enabled: Optional[Callable[[], bool]] = None,
    ) -> None:
        self.engine = engine
        self.dashboard = PSPMDashboard(
            engine=engine,
            on_mode_change=lambda _: self._update_tray_icon(),
            on_startup_toggle=on_startup_toggle,
            is_startup_enabled=is_startup_enabled,
        )
        self.hwnd: Optional[int] = None
        self._hicon_battery: Optional[int] = None
        self._hicon_perf: Optional[int] = None
        self._hicon_cool: Optional[int] = None
        self._tray_added: bool = False
        self._tray_warned: bool = False
        self._last_tooltip: str = ""
        self._last_icon_key: str = ""
        self._last_notified_profile: Optional[str] = self.engine.active_profile
        self._last_cool_state: Optional[bool] = self.engine.is_ac_game_mode_active() if self.engine.active_profile == "performance" else None
        self._msg_taskbar_created: int = win32gui.RegisterWindowMessage("TaskbarCreated")

    def _load_hicon(self, path: Path) -> int:
        return win32gui.LoadImage(
            0, str(path), win32con.IMAGE_ICON, 0, 0,
            win32con.LR_LOADFROMFILE | win32con.LR_DEFAULTSIZE,
        )

    def _get_current_icon_key(self) -> str:
        if self.engine.active_profile == "battery":
            return "battery"
        if self.engine.is_ac_game_mode_active():
            return "cool"
        return "perf"

    def _get_current_hicon(self) -> int:
        key = self._get_current_icon_key()
        if key == "battery":
            return self._hicon_battery or 0
        if key == "cool":
            return self._hicon_cool or self._hicon_perf or 0
        return self._hicon_perf or 0

    def _get_tooltip(self) -> str:
        ac, pct, _ = self.engine.get_power_status()
        hz = self.engine.get_current_refresh_hz()
        prof = (self.engine.active_profile or "auto").title()
        if self.engine.active_profile == "performance" and self.engine.is_ac_game_mode_active():
            t_min = self.engine.settings.ac_game_temp_min_c
            t_max = self.engine.settings.ac_game_temp_max_c
            prof = f"{t_min}–{t_max}°C Game"
        src = "AC" if ac else "Battery"
        tip = f"{APP_NAME}: {prof} ({src} {pct}% | {hz}Hz)"
        return tip[:127]

    def _add_tray_icon(self) -> None:
        if not self.hwnd or self._tray_added:
            return
        tip = self._get_tooltip()
        nid = (
            self.hwnd,
            0,
            win32gui.NIF_ICON | win32gui.NIF_MESSAGE | win32gui.NIF_TIP,
            WM_TRAYICON,
            self._get_current_hicon(),
            tip,
        )
        try:
            win32gui.Shell_NotifyIcon(win32gui.NIM_ADD, nid)
            self._tray_added = True
            self._tray_warned = False
            self._last_tooltip = tip
        except Exception as exc:
            if not self._tray_warned:
                self._tray_warned = True
                self.engine._log_event(f"Tray icon unavailable in current session: {exc}", "warning")

    def _show_balloon(
        self, title: str, msg: str, chips: Optional[list[str]] = None, mode: str = "perf"
    ) -> None:
        if not self.engine.settings.show_notifications:
            return
        if show_toast_async(title=title, subtitle=msg, chips=chips, mode=mode):
            return
        if not self.hwnd or not self._tray_added:
            return
        nid = (
            self.hwnd,
            0,
            win32gui.NIF_INFO,
            WM_TRAYICON,
            self._get_current_hicon(),
            self._get_tooltip(),
            msg[:255],
            3000,
            title[:63],
            win32gui.NIIF_INFO,
        )
        try:
            win32gui.Shell_NotifyIcon(win32gui.NIM_MODIFY, nid)
        except Exception:
            pass

    def _update_tray_icon(self) -> None:
        if not self.hwnd:
            return
        if not self._tray_added:
            self._add_tray_icon()
            return
        cur_prof = self.engine.active_profile
        cool_now = self.engine.is_ac_game_mode_active() if cur_prof == "performance" else None
        hz = self.engine.get_current_refresh_hz()
        t_min = self.engine.settings.ac_game_temp_min_c
        t_max = self.engine.settings.ac_game_temp_max_c
        p_mhz, e_mhz = self.engine._get_effective_game_clocks()
        cool_chip = f"{p_mhz / 1000:.1f} / {e_mhz / 1000:.1f} GHz"
        if cur_prof and cur_prof != self._last_notified_profile:
            self._last_notified_profile = cur_prof
            self._last_cool_state = cool_now
            if cur_prof == "battery":
                _, pct, _ = self.engine.get_power_status()
                self._show_balloon(
                    "Battery Eco Mode",
                    f"Switched to {hz}Hz • Balanced CPU voltage guard",
                    chips=[f"{pct}% Battery", f"{hz}Hz", "PROCHOT Guard"],
                    mode="battery",
                )
            elif cool_now:
                game = self.engine.get_active_game_app()
                sub = (
                    f"Game detected ({game}) • CPU {t_min}–{t_max}°C (GPU Uncapped)"
                    if game
                    else f"Manual {t_min}–{t_max}°C CPU Lock (GPU Uncapped)"
                )
                self._show_balloon(
                    f"Game Mode ({t_min}–{t_max}°C CPU)",
                    sub,
                    chips=[f"{hz}Hz", f"CPU {t_min}–{t_max}°C", cool_chip],
                    mode="cool",
                )
            else:
                mode_tag = "14-Core Uncapped" if self.engine.settings.ac_14core_full_performance else "Plugged-In Native"
                core_chip = "14 Cores Active" if self.engine.settings.ac_14core_full_performance else "GPU & Turbo Free"
                self._show_balloon(
                    "Performance Mode Active",
                    f"AC Connected • {mode_tag} across all cores",
                    chips=[f"{hz}Hz", core_chip, mode_tag],
                    mode="perf",
                )
        elif cur_prof == "performance" and cool_now != self._last_cool_state:
            self._last_cool_state = cool_now
            game = self.engine.get_active_game_app()
            if cool_now:
                sub = (
                    f"Game detected ({game}) • CPU {t_min}–{t_max}°C (GPU Uncapped)"
                    if game
                    else f"Manual {t_min}–{t_max}°C CPU Lock (GPU Uncapped)"
                )
                self._show_balloon(
                    f"Smart Cool ({t_min}–{t_max}°C CPU)",
                    sub,
                    chips=[f"{hz}Hz", "GPU Free", cool_chip],
                    mode="cool",
                )
            else:
                full_14core = self.engine.settings.ac_14core_full_performance
                restore_title = "14-Core Full Boost Restored" if full_14core else "Plugged-In Native Boost"
                restore_chip = "14 Cores Uncapped" if full_14core else "Native Boost"
                self._show_balloon(
                    restore_title,
                    "Game closed • Returned to uncapped AC turbo",
                    chips=[f"{hz}Hz", restore_chip, "GPU Free"],
                    mode="perf",
                )
        tip = self._get_tooltip()
        icon_key = self._get_current_icon_key()
        if tip == self._last_tooltip and icon_key == self._last_icon_key:
            return
        nid = (
            self.hwnd,
            0,
            win32gui.NIF_ICON | win32gui.NIF_TIP,
            WM_TRAYICON,
            self._get_current_hicon(),
            tip,
        )
        try:
            win32gui.Shell_NotifyIcon(win32gui.NIM_MODIFY, nid)
            self._last_tooltip = tip
            self._last_icon_key = icon_key
        except Exception:
            self._tray_added = False

    def _show_menu(self) -> None:
        menu = win32gui.CreatePopupMenu()
        policy = self.engine.settings.mode_policy

        win32gui.AppendMenu(menu, win32con.MF_STRING, ID_OPEN_DASHBOARD, "Open PSPM 2.0 Dashboard")
        win32gui.AppendMenu(menu, win32con.MF_SEPARATOR, 0, "")
        win32gui.AppendMenu(
            menu,
            win32con.MF_STRING | (win32con.MF_CHECKED if policy == "auto" else 0),
            ID_MODE_AUTO,
            "Auto Mode (Charger Detection)",
        )
        win32gui.AppendMenu(
            menu,
            win32con.MF_STRING | (win32con.MF_CHECKED if policy == "battery" else 0),
            ID_MODE_BATTERY,
            "Force Battery Mode (60Hz)",
        )
        win32gui.AppendMenu(
            menu,
            win32con.MF_STRING | (win32con.MF_CHECKED if policy == "performance" else 0),
            ID_MODE_PERFORMANCE,
            "Force Performance Mode (120Hz)",
        )
        win32gui.AppendMenu(menu, win32con.MF_SEPARATOR, 0, "")
        win32gui.AppendMenu(
            menu,
            win32con.MF_STRING | (win32con.MF_CHECKED if self.engine.settings.ac_14core_full_performance else 0),
            ID_TOGGLE_AC_14CORE,
            "AC 14-Core Full Performance",
        )
        t_mode = normalize_temp_control(self.engine.settings.ac_temp_control)
        t_min = self.engine.settings.ac_game_temp_min_c
        t_max = self.engine.settings.ac_game_temp_max_c
        win32gui.AppendMenu(menu, win32con.MF_SEPARATOR, 0, "")
        win32gui.AppendMenu(
            menu,
            win32con.MF_STRING | (win32con.MF_CHECKED if t_mode == "auto" else 0),
            ID_TEMP_AUTO,
            f"CPU Temp: Smart Cool ({t_min}–{t_max}°C in Games)",
        )
        win32gui.AppendMenu(
            menu,
            win32con.MF_STRING | (win32con.MF_CHECKED if t_mode == "game" else 0),
            ID_TEMP_GAME,
            f"CPU Temp: Always {t_min}–{t_max}°C Cap",
        )
        win32gui.AppendMenu(
            menu,
            win32con.MF_STRING | (win32con.MF_CHECKED if t_mode == "uncapped" else 0),
            ID_TEMP_UNCAPPED,
            "CPU Temp: Uncapped Max Boost",
        )
        g_mode = normalize_nvidia_gpu_mode(self.engine.settings.nvidia_gpu_mode)
        win32gui.AppendMenu(menu, win32con.MF_SEPARATOR, 0, "")
        win32gui.AppendMenu(
            menu,
            win32con.MF_STRING | (win32con.MF_CHECKED if g_mode == "auto" else 0),
            ID_GPU_AUTO,
            "NVIDIA GPU: Auto (OFF on Battery)",
        )
        win32gui.AppendMenu(
            menu,
            win32con.MF_STRING | (win32con.MF_CHECKED if g_mode == "on" else 0),
            ID_GPU_ON,
            "NVIDIA GPU: Force ON",
        )
        win32gui.AppendMenu(
            menu,
            win32con.MF_STRING | (win32con.MF_CHECKED if g_mode == "off" else 0),
            ID_GPU_OFF,
            "NVIDIA GPU: Force OFF",
        )
        if not is_admin():
            win32gui.AppendMenu(
                menu,
                win32con.MF_STRING,
                ID_GPU_ADMIN,
                "Enable Silent GPU Auto-Off (Admin)",
            )
        win32gui.AppendMenu(menu, win32con.MF_SEPARATOR, 0, "")
        win32gui.AppendMenu(
            menu,
            win32con.MF_STRING,
            ID_TOGGLE_BAT_HZ,
            f"Battery Refresh Rate: {self.engine.settings.battery_refresh_hz}Hz (Toggle 60/120)",
        )
        win32gui.AppendMenu(
            menu,
            win32con.MF_STRING | (win32con.MF_CHECKED if self.engine.settings.show_notifications else 0),
            ID_TOGGLE_ALERTS,
            "Tray Mode-Switch Alerts",
        )
        win32gui.AppendMenu(menu, win32con.MF_SEPARATOR, 0, "")
        win32gui.AppendMenu(menu, win32con.MF_STRING, ID_RESTORE_DEFAULTS, "Restore Windows Defaults")
        win32gui.AppendMenu(menu, win32con.MF_STRING, ID_EXIT, "Exit PSPM 2.0")

        pos = win32gui.GetCursorPos()
        win32gui.SetForegroundWindow(self.hwnd)
        win32gui.TrackPopupMenu(
            menu,
            win32con.TPM_LEFTALIGN | win32con.TPM_BOTTOMALIGN,
            pos[0],
            pos[1],
            0,
            self.hwnd,
            None,
        )
        win32gui.PostMessage(self.hwnd, win32con.WM_NULL, 0, 0)
        win32gui.DestroyMenu(menu)

    def _open_dashboard_async(self) -> None:
        threading.Thread(target=self.dashboard.show, daemon=True).start()

    def _post_tray_update(self) -> None:
        if self.hwnd:
            try:
                win32gui.PostMessage(self.hwnd, WM_UPDATE_TRAY, 0, 0)
            except Exception:
                pass

    def _evaluate_async(self, force: bool = False) -> None:
        def _worker() -> None:
            self.engine.evaluate_and_apply(force=force)
            self._post_tray_update()

        threading.Thread(target=_worker, daemon=True).start()

    def _wnd_proc(self, hwnd: int, msg: int, wparam: int, lparam: int) -> int:
        if msg == WM_UPDATE_TRAY:
            self._update_tray_icon()
            return 0

        if msg == WM_SYNC_SETTINGS:
            self._evaluate_async(force=True)
            return 0

        if msg == self._msg_taskbar_created:
            self._tray_added = False
            self._add_tray_icon()
            return 0

        if msg == WM_POWERBROADCAST and wparam in (
            PBT_APMPOWERSTATUSCHANGE,
            PBT_APMRESUMESUSPEND,
            PBT_APMRESUMEAUTOMATIC,
        ):
            self.engine.reset_gpu_retry_backoff()
            self._evaluate_async(force=True)
            return 1

        if msg == win32con.WM_TIMER and wparam == TIMER_ID_BOOT_CHECK:
            ctypes.windll.user32.KillTimer(hwnd, TIMER_ID_BOOT_CHECK)
            self._evaluate_async(force=True)
            return 0

        if msg == win32con.WM_TIMER and wparam == TIMER_ID_POLL:
            self._evaluate_async()
            return 0

        if msg == WM_TRAYICON:
            if lparam == win32con.WM_RBUTTONUP:
                self._show_menu()
            elif lparam == win32con.WM_LBUTTONDBLCLK:
                self._open_dashboard_async()
            return 0

        if msg == win32con.WM_COMMAND:
            cmd = win32api.LOWORD(wparam)
            if cmd == ID_OPEN_DASHBOARD:
                self._open_dashboard_async()
            elif cmd == ID_MODE_AUTO:
                self.engine.settings.mode_policy = "auto"
                self.engine.save_settings()
                self._evaluate_async(force=True)
            elif cmd == ID_MODE_BATTERY:
                self.engine.settings.mode_policy = "battery"
                self.engine.save_settings()
                self._evaluate_async(force=True)
            elif cmd == ID_MODE_PERFORMANCE:
                self.engine.settings.mode_policy = "performance"
                self.engine.save_settings()
                self._evaluate_async(force=True)
            elif cmd == ID_TOGGLE_BAT_HZ:
                self.engine.settings.battery_refresh_hz = (
                    120 if self.engine.settings.battery_refresh_hz == 60 else 60
                )
                self.engine.save_settings()
                self._evaluate_async(force=True)
            elif cmd == ID_TOGGLE_AC_14CORE:
                self.engine.settings.ac_14core_full_performance = not self.engine.settings.ac_14core_full_performance
                self.engine.save_settings()
                self._evaluate_async(force=True)
            elif cmd in (ID_TEMP_AUTO, ID_TEMP_GAME, ID_TEMP_UNCAPPED):
                mode_map = {
                    ID_TEMP_AUTO: "auto",
                    ID_TEMP_GAME: "game",
                    ID_TEMP_UNCAPPED: "uncapped",
                }
                self.engine.settings.ac_temp_control = mode_map[cmd]
                self.engine.save_settings()
                self._evaluate_async(force=True)
            elif cmd in (ID_GPU_AUTO, ID_GPU_ON, ID_GPU_OFF):
                g_map = {
                    ID_GPU_AUTO: "auto",
                    ID_GPU_ON: "on",
                    ID_GPU_OFF: "off",
                }
                chosen = g_map[cmd]

                def _apply_gpu_async() -> None:
                    self.engine.apply_nvidia_gpu_mode(chosen, allow_uac=True)
                    if self.hwnd:
                        try:
                            win32gui.PostMessage(self.hwnd, WM_UPDATE_TRAY, 0, 0)
                        except Exception:
                            pass

                threading.Thread(target=_apply_gpu_async, daemon=True).start()
            elif cmd == ID_GPU_ADMIN:
                run_elevated_self("--authorize-admin-tray", wait_ms=0)
            elif cmd == ID_TOGGLE_ALERTS:
                self.engine.settings.show_notifications = not self.engine.settings.show_notifications
                self.engine.save_settings()
            elif cmd == ID_RESTORE_DEFAULTS:
                self.engine.settings.mode_policy = "auto"
                self.engine.settings.nvidia_gpu_mode = "auto"
                self.engine.save_settings()
                self.engine.restore_windows_defaults()
                self._update_tray_icon()
            elif cmd == ID_EXIT:
                win32gui.DestroyWindow(hwnd)
            return 0

        if msg == win32con.WM_DESTROY:
            ctypes.windll.user32.KillTimer(hwnd, TIMER_ID_POLL)
            ctypes.windll.user32.KillTimer(hwnd, TIMER_ID_BOOT_CHECK)
            try:
                win32gui.Shell_NotifyIcon(win32gui.NIM_DELETE, (hwnd, 0))
            except Exception:
                pass
            if is_admin():
                try:
                    admin_pid = DATA_DIR / ".pspm_tray_admin"
                    if admin_pid.exists():
                        admin_pid.unlink()
                except Exception:
                    pass
            self.engine.restore_background_processes()
            win32gui.PostQuitMessage(0)
            return 0

        return win32gui.DefWindowProc(hwnd, msg, wparam, lparam)

    def run(self) -> None:
        _ensure_icons()
        self._hicon_battery = self._load_hicon(ICON_BATTERY_PATH)
        self._hicon_perf = self._load_hicon(ICON_PERF_PATH)
        self._hicon_cool = self._load_hicon(ICON_COOL_PATH)

        wc = win32gui.WNDCLASS()
        wc.hInstance = win32api.GetModuleHandle(None)
        wc.lpszClassName = "PSPM2TrayWindow"
        wc.lpfnWndProc = self._wnd_proc
        class_atom = win32gui.RegisterClass(wc)

        self.hwnd = win32gui.CreateWindow(
            class_atom,
            "PSPM 2.0",
            0,
            0, 0, 0, 0,
            0, 0, wc.hInstance, None,
        )
        try:
            # Allow medium-integrity Dashboard UI to trigger instant sync on elevated tray
            ctypes.windll.user32.ChangeWindowMessageFilterEx(self.hwnd, WM_SYNC_SETTINGS, 1, None)
        except Exception:
            pass

        # Show tray icon immediately on boot while profile & warm toast host start asynchronously
        self._add_tray_icon()
        self.engine.on_fast_profile_applied = self._post_tray_update
        prewarm_toast_host()
        self._evaluate_async(force=True)

        poll_ms = int(max(1.0, self.engine.settings.poll_interval_seconds) * 1000)
        ctypes.windll.user32.SetTimer(self.hwnd, TIMER_ID_POLL, poll_ms, None)
        ctypes.windll.user32.SetTimer(self.hwnd, TIMER_ID_BOOT_CHECK, 900, None)

        win32gui.PumpMessages()
