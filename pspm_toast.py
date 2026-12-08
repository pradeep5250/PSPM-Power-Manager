"""PSPM 2.0 Aesthetic Carbon-Glass Floating Toast HUD Notification for Windows 11."""

from __future__ import annotations

import argparse
import ctypes
import math
import os
import queue
import sys
import threading
import time
import tkinter as tk
from typing import Callable, List, Optional

from pspm_config import DATA_DIR
from pspm_icons import IconCache

TOAST_PID_FILE = DATA_DIR / ".pspm_toast.pid"

ACCENT_THEMES = {
    "perf": {"accent": "#38BDF8", "bgr": 0x00F8BD38, "badge_bg": "#0F2942", "icon": "power"},
    "cool": {"accent": "#2DD4BF", "bgr": 0x00BFD42D, "badge_bg": "#0B2E2B", "icon": "temp"},
    "battery": {"accent": "#34D399", "bgr": 0x0099D334, "badge_bg": "#0A2E22", "icon": "battery"},
    "warn": {"accent": "#FBBF24", "bgr": 0x0024BFFB, "badge_bg": "#33250A", "icon": "profile"},
}

_WORK_AREA_CACHE: Optional[tuple[int, int, int, int]] = None


def _enable_dpi_and_dwm(win: tk.Wm, accent_bgr: int) -> float:
    """Enable high-DPI scaling and apply native Windows 11 rounded corners + accent border."""
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass
    win.update_idletasks()
    try:
        dpi = float(win.winfo_fpixels("1i"))
        scale = max(1.0, dpi / 96.0)
    except Exception:
        scale = 1.0
    try:
        user32 = ctypes.windll.user32
        dwmapi = ctypes.windll.dwmapi
        hwnd = user32.GetAncestor(win.winfo_id(), 2) or win.winfo_id()
        dwmapi.DwmSetWindowAttribute(hwnd, 33, ctypes.byref(ctypes.c_int(2)), 4)
        dwmapi.DwmSetWindowAttribute(hwnd, 34, ctypes.byref(ctypes.c_int(accent_bgr)), 4)
        gwl_exstyle = -20
        ex_style = user32.GetWindowLongW(hwnd, gwl_exstyle)
        user32.SetWindowLongW(hwnd, gwl_exstyle, ex_style | 0x08000000 | 0x00000080)
    except Exception:
        pass
    return scale


def _get_work_area() -> tuple[int, int, int, int]:
    global _WORK_AREA_CACHE
    if _WORK_AREA_CACHE is not None:
        return _WORK_AREA_CACHE

    class RECT(ctypes.Structure):
        _fields_ = [
            ("left", ctypes.c_long),
            ("top", ctypes.c_long),
            ("right", ctypes.c_long),
            ("bottom", ctypes.c_long),
        ]

    rect = RECT()
    try:
        if ctypes.windll.user32.SystemParametersInfoW(48, 0, ctypes.byref(rect), 0):
            _WORK_AREA_CACHE = (int(rect.left), int(rect.top), int(rect.right), int(rect.bottom))
            return _WORK_AREA_CACHE
    except Exception:
        pass
    return 0, 0, 1920, 1040


def _stop_previous_toast() -> None:
    if not TOAST_PID_FILE.exists():
        return
    try:
        old_pid = int(TOAST_PID_FILE.read_text(encoding="utf-8").strip())
        if old_pid > 0 and old_pid != os.getpid():
            handle = ctypes.windll.kernel32.OpenProcess(0x0001, False, old_pid)
            if handle:
                ctypes.windll.kernel32.TerminateProcess(handle, 0)
                ctypes.windll.kernel32.CloseHandle(handle)
    except Exception:
        pass


def _build_toast_window(
    win: tk.Misc,
    title: str,
    subtitle: str,
    chips: Optional[List[str]],
    mode: str,
    duration_ms: int,
    icon_cache: Optional[IconCache] = None,
    on_done: Optional[Callable[[], None]] = None,
) -> Callable[[], None]:
    """Populate and animate a Carbon-Glass toast on either Tk root or warm Toplevel."""
    theme = ACCENT_THEMES.get(mode, ACCENT_THEMES["perf"])
    accent = theme["accent"]
    badge_bg = theme["badge_bg"]
    icon_name = theme["icon"]

    win.withdraw()
    win.overrideredirect(True)
    win.attributes("-topmost", True)
    win.attributes("-alpha", 0.0)
    win.configure(bg="#090E1C")

    scale = _enable_dpi_and_dwm(win, int(theme["bgr"]))
    s = lambda v: max(1, int(round(v * scale)))

    width = s(386)
    height = s(108 if chips else 88)
    _, _, work_r, work_b = _get_work_area()
    target_x = work_r - width - s(18)
    target_y = work_b - height - s(16)
    start_y = target_y + s(12)

    win.geometry(f"{width}x{height}+{target_x}+{start_y}")

    shell = tk.Frame(win, bg="#090E1C")
    shell.pack(fill=tk.BOTH, expand=True)

    accent_strip = tk.Frame(shell, bg=accent, width=s(4))
    accent_strip.pack(side=tk.LEFT, fill=tk.Y)

    body = tk.Frame(shell, bg="#090E1C", padx=s(14), pady=s(11))
    body.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

    top_row = tk.Frame(body, bg="#090E1C")
    top_row.pack(fill=tk.X)

    badge_size = s(40)
    icons = icon_cache or IconCache(win)
    badge_photo = icons.get(icon_name, fg=accent, bg=badge_bg, size=badge_size)
    icon_canvas = tk.Label(top_row, image=badge_photo, bg="#090E1C")
    icon_canvas.image = badge_photo
    icon_canvas.pack(side=tk.LEFT, padx=(0, s(12)))

    text_col = tk.Frame(top_row, bg="#090E1C")
    text_col.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

    kicker_row = tk.Frame(text_col, bg="#090E1C")
    kicker_row.pack(fill=tk.X)
    tk.Label(
        kicker_row,
        text="PSPM 2.0  •  DELL G15 5530",
        bg="#090E1C",
        fg=accent,
        font=("Segoe UI", 7, "bold"),
    ).pack(side=tk.LEFT)

    close_lbl = tk.Label(
        kicker_row,
        text="✕",
        bg="#090E1C",
        fg="#64748B",
        font=("Segoe UI", 8, "bold"),
        cursor="hand2",
    )
    close_lbl.pack(side=tk.RIGHT)

    tk.Label(
        text_col,
        text=title,
        bg="#090E1C",
        fg="#F8FAFC",
        font=("Segoe UI", 10, "bold"),
        anchor="w",
    ).pack(fill=tk.X, pady=(s(1), 0))

    tk.Label(
        text_col,
        text=subtitle,
        bg="#090E1C",
        fg="#94A3B8",
        font=("Segoe UI", 8),
        anchor="w",
    ).pack(fill=tk.X)

    if chips:
        chip_row = tk.Frame(body, bg="#090E1C")
        chip_row.pack(fill=tk.X, pady=(s(8), 0))
        for chip in chips[:3]:
            pill = tk.Label(
                chip_row,
                text=chip,
                bg="#121B31",
                fg="#E2E8F0",
                font=("Segoe UI", 8, "bold"),
                padx=s(8),
                pady=s(2),
                highlightbackground="#1E293B",
                highlightthickness=1,
            )
            pill.pack(side=tk.LEFT, padx=(0, s(6)))

    prog_canvas = tk.Canvas(win, height=s(2), bg="#11192E", highlightthickness=0)
    prog_canvas.place(relx=0.0, rely=1.0, anchor="sw", width=width)
    prog_bar = prog_canvas.create_rectangle(0, 0, width, s(2), fill=accent, outline="")

    state = {"closing": False, "destroyed": False}

    def _finish_now() -> None:
        if state["destroyed"]:
            return
        state["destroyed"] = True
        try:
            win.destroy()
        except tk.TclError:
            pass
        if on_done:
            on_done()

    def _fade_out(alpha: float) -> None:
        if state["destroyed"]:
            return
        try:
            if alpha <= 0.06:
                _finish_now()
                return
            alpha = max(0.0, alpha - 0.14)
            win.attributes("-alpha", alpha)
            win.after(14, lambda: _fade_out(alpha))
        except tk.TclError:
            state["destroyed"] = True

    def _dismiss(_event=None) -> None:
        if state["closing"] or state["destroyed"]:
            return
        state["closing"] = True
        _fade_out(0.95)

    for widget in (win, shell, body, top_row, text_col, kicker_row, close_lbl, icon_canvas):
        widget.bind("<Button-1>", _dismiss)

    win.deiconify()
    _enable_dpi_and_dwm(win, int(theme["bgr"]))

    t_start = time.perf_counter()

    def _animate() -> None:
        if state["closing"] or state["destroyed"]:
            return
        try:
            elapsed_ms = (time.perf_counter() - t_start) * 1000.0
            if elapsed_ms < 120.0:
                p = elapsed_ms / 120.0
                eased = 1.0 - math.pow(1.0 - p, 3)
                cur_y = int(round(start_y - (start_y - target_y) * eased))
                win.geometry(f"{width}x{height}+{target_x}+{cur_y}")
                win.attributes("-alpha", min(0.96, 0.96 * eased))
            else:
                win.geometry(f"{width}x{height}+{target_x}+{target_y}")
                win.attributes("-alpha", 0.96)

            remain = max(0.0, 1.0 - (elapsed_ms / float(duration_ms)))
            prog_canvas.coords(prog_bar, 0, 0, int(width * remain), s(2))

            if elapsed_ms >= duration_ms:
                _dismiss()
                return
            win.after(16, _animate)
        except tk.TclError:
            state["destroyed"] = True

    win.after(1, _animate)
    return _finish_now


class _InlineToastHost:
    """Persistent background Tk host so mode-switch HUD toasts render in <30ms without spawning a child EXE."""

    def __init__(self) -> None:
        self._queue: "queue.Queue[tuple[str, str, Optional[List[str]], str, int]]" = queue.Queue()
        self._lock = threading.Lock()
        self._started = False
        self._ready = threading.Event()

    def ensure_started(self) -> None:
        with self._lock:
            if self._started:
                return
            self._started = True
            t = threading.Thread(target=self._run_loop, name="PSPMToastHost", daemon=True)
            t.start()

    def enqueue(
        self,
        title: str,
        subtitle: str,
        chips: Optional[List[str]] = None,
        mode: str = "perf",
        duration_ms: int = 3000,
    ) -> None:
        self.ensure_started()
        # Drop any stale unrendered toast so rapid switches always display the latest state immediately
        while not self._queue.empty():
            try:
                self._queue.get_nowait()
            except queue.Empty:
                break
        self._queue.put((title, subtitle, chips, mode, duration_ms))

    def _run_loop(self) -> None:
        root = tk.Tk()
        root.withdraw()
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            pass
        icons = IconCache(root)
        # Pre-warm badge icons in memory right at startup so first toast appears instantly
        try:
            scale = max(1.0, float(root.winfo_fpixels("1i")) / 96.0)
            sz = max(1, int(round(40 * scale)))
            for theme in ACCENT_THEMES.values():
                icons.get(theme["icon"], fg=theme["accent"], bg=theme["badge_bg"], size=sz)
        except Exception:
            pass
        self._ready.set()

        active = {"cancel": None}

        def _poll() -> None:
            latest = None
            while not self._queue.empty():
                try:
                    latest = self._queue.get_nowait()
                except queue.Empty:
                    break
            if latest is not None:
                title, subtitle, chips, mode, duration_ms = latest
                if active["cancel"] is not None:
                    try:
                        active["cancel"]()
                    except Exception:
                        pass
                    active["cancel"] = None
                win = tk.Toplevel(root)
                active["cancel"] = _build_toast_window(
                    win,
                    title=title,
                    subtitle=subtitle,
                    chips=chips,
                    mode=mode,
                    duration_ms=duration_ms,
                    icon_cache=icons,
                    on_done=lambda: active.__setitem__("cancel", None),
                )
            root.after(20, _poll)

        root.after(20, _poll)
        try:
            root.mainloop()
        except Exception:
            pass


_TOAST_HOST = _InlineToastHost()


def prewarm_toast_host() -> None:
    """Warm the background toast host and badge cache right after tray starts."""
    try:
        _TOAST_HOST.ensure_started()
    except Exception:
        pass


def render_toast(
    title: str,
    subtitle: str,
    chips: Optional[List[str]] = None,
    mode: str = "perf",
    duration_ms: int = 3000,
) -> None:
    _stop_previous_toast()
    try:
        TOAST_PID_FILE.write_text(str(os.getpid()), encoding="utf-8")
    except Exception:
        pass

    root = tk.Tk()
    _build_toast_window(
        root,
        title=title,
        subtitle=subtitle,
        chips=chips,
        mode=mode,
        duration_ms=duration_ms,
    )
    try:
        root.mainloop()
    finally:
        try:
            if TOAST_PID_FILE.exists() and TOAST_PID_FILE.read_text(encoding="utf-8").strip() == str(os.getpid()):
                TOAST_PID_FILE.unlink()
        except Exception:
            pass


def show_toast_async(
    title: str,
    subtitle: str,
    chips: Optional[List[str]] = None,
    mode: str = "perf",
) -> bool:
    """Display the Carbon-Glass HUD toast in <30ms without blocking or stealing focus."""
    try:
        _TOAST_HOST.enqueue(title=title, subtitle=subtitle, chips=chips, mode=mode, duration_ms=3000)
        return True
    except Exception:
        return False


def main() -> int:
    parser = argparse.ArgumentParser(description="PSPM 2.0 Aesthetic Toast HUD")
    parser.add_argument("--title", required=True)
    parser.add_argument("--subtitle", required=True)
    parser.add_argument("--chips", default="")
    parser.add_argument("--mode", default="perf", choices=list(ACCENT_THEMES.keys()))
    parser.add_argument("--duration", type=int, default=3000)
    args = parser.parse_args()
    chips = [c.strip() for c in args.chips.split("|") if c.strip()] if args.chips else []
    render_toast(
        title=args.title,
        subtitle=args.subtitle,
        chips=chips,
        mode=args.mode,
        duration_ms=args.duration,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
