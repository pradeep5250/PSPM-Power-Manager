"""High-DPI anti-aliased vector icon renderer for PSPM 2.0 Studio UI."""

from __future__ import annotations

import tkinter as tk
from typing import Dict, Tuple

from PIL import Image, ImageDraw, ImageTk


def _hex_to_rgba(hex_color: str, alpha: int = 255) -> Tuple[int, int, int, int]:
    h = hex_color.lstrip("#")
    if len(h) != 6:
        return (56, 189, 248, alpha)
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), alpha)


def _draw_glyph(name: str, fg: str, bg: str = "", size: int = 20) -> Image.Image:
    """Render an anti-aliased geometric icon using 4x supersampling + LANCZOS downscale."""
    scale = 4
    s = max(size * scale, 80)
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    col = _hex_to_rgba(fg, 255)
    soft = _hex_to_rgba(fg, 44)
    w = max(5, s // 11)

    if bg:
        d.ellipse((s * 0.04, s * 0.04, s * 0.96, s * 0.96), fill=_hex_to_rgba(bg, 255), outline=col, width=w)

    if name in ("app", "power"):
        if name == "app" and not bg:
            d.rounded_rectangle((s * 0.06, s * 0.06, s * 0.94, s * 0.94), radius=s * 0.24, fill=(13, 37, 62, 255), outline=col, width=w)
        bolt = [
            (s * 0.56, s * 0.16),
            (s * 0.27, s * 0.55),
            (s * 0.49, s * 0.55),
            (s * 0.43, s * 0.85),
            (s * 0.74, s * 0.45),
            (s * 0.52, s * 0.45),
        ]
        d.polygon(bolt, fill=col)

    elif name == "nav_overview":
        gap = s * 0.08
        box = s * 0.34
        m = s * 0.12
        d.rounded_rectangle((m, m, m + box, m + box), radius=s * 0.07, fill=col)
        d.rounded_rectangle((m + box + gap, m, m + 2 * box + gap, m + box), radius=s * 0.07, outline=col, width=w)
        d.rounded_rectangle((m, m + box + gap, m + box, m + 2 * box + gap), radius=s * 0.07, outline=col, width=w)
        d.rounded_rectangle((m + box + gap, m + box + gap, m + 2 * box + gap, m + 2 * box + gap), radius=s * 0.07, fill=soft, outline=col, width=w)

    elif name in ("nav_cpu", "cpu", "cores"):
        # Processor die with symmetric pins
        d.rounded_rectangle((s * 0.24, s * 0.24, s * 0.76, s * 0.76), radius=s * 0.1, fill=soft, outline=col, width=w)
        d.rounded_rectangle((s * 0.39, s * 0.39, s * 0.61, s * 0.61), radius=s * 0.05, fill=col)
        for pos in (0.36, 0.50, 0.64):
            d.line((s * pos, s * 0.10, s * pos, s * 0.22), fill=col, width=w)
            d.line((s * pos, s * 0.78, s * pos, s * 0.90), fill=col, width=w)
            d.line((s * 0.10, s * pos, s * 0.22, s * pos), fill=col, width=w)
            d.line((s * 0.78, s * pos, s * 0.90, s * pos), fill=col, width=w)

    elif name in ("nav_games", "game"):
        # Sleek game controller silhouette
        d.rounded_rectangle((s * 0.12, s * 0.28, s * 0.88, s * 0.72), radius=s * 0.2, fill=soft, outline=col, width=w)
        # D-pad left
        d.line((s * 0.28, s * 0.42, s * 0.28, s * 0.58), fill=col, width=w)
        d.line((s * 0.20, s * 0.50, s * 0.36, s * 0.50), fill=col, width=w)
        # Buttons right
        r = max(3, s * 0.05)
        d.ellipse((s * 0.70 - r, s * 0.42 - r, s * 0.70 + r, s * 0.42 + r), fill=col)
        d.ellipse((s * 0.62 - r, s * 0.52 - r, s * 0.62 + r, s * 0.52 + r), fill=col)

    elif name in ("nav_system", "settings"):
        # Three crisp horizontal sliders
        for y, knob in ((0.28, 0.34), (0.50, 0.66), (0.72, 0.44)):
            d.line((s * 0.14, s * y, s * 0.86, s * y), fill=col, width=w)
            r = s * 0.085
            d.ellipse((s * knob - r, s * y - r, s * knob + r, s * y + r), fill=(14, 21, 37, 255), outline=col, width=w)

    elif name == "profile":
        # Speedometer gauge arc
        d.arc((s * 0.14, s * 0.20, s * 0.86, s * 0.92), start=180, end=360, fill=col, width=w)
        d.line((s * 0.50, s * 0.58, s * 0.70, s * 0.36), fill=col, width=w)
        r = s * 0.06
        d.ellipse((s * 0.50 - r, s * 0.58 - r, s * 0.50 + r, s * 0.58 + r), fill=col)

    elif name == "display":
        d.rounded_rectangle((s * 0.12, s * 0.18, s * 0.88, s * 0.68), radius=s * 0.08, fill=soft, outline=col, width=w)
        d.line((s * 0.50, s * 0.68, s * 0.50, s * 0.82), fill=col, width=w)
        d.line((s * 0.30, s * 0.82, s * 0.70, s * 0.82), fill=col, width=w)

    elif name == "ram":
        d.rounded_rectangle((s * 0.12, s * 0.30, s * 0.88, s * 0.68), radius=s * 0.06, fill=soft, outline=col, width=w)
        for x in (0.28, 0.45, 0.62, 0.76):
            d.rounded_rectangle((s * (x - 0.045), s * 0.39, s * (x + 0.045), s * 0.57), radius=s * 0.02, fill=col)
            d.line((s * x, s * 0.68, s * x, s * 0.80), fill=col, width=w)

    elif name == "battery":
        d.rounded_rectangle((s * 0.12, s * 0.28, s * 0.80, s * 0.72), radius=s * 0.08, fill=soft, outline=col, width=w)
        d.rounded_rectangle((s * 0.80, s * 0.40, s * 0.90, s * 0.60), radius=s * 0.03, fill=col)
        d.rounded_rectangle((s * 0.22, s * 0.38, s * 0.58, s * 0.62), radius=s * 0.03, fill=col)

    elif name == "temp":
        # Snowflake / Thermal node ring
        c = s * 0.50
        for dx, dy in ((0, -0.34), (0.30, -0.17), (0.30, 0.17)):
            d.line((c - s * dx, c - s * dy, c + s * dx, c + s * dy), fill=col, width=w)
        r = s * 0.14
        d.ellipse((c - r, c - r, c + r, c + r), fill=(14, 21, 37, 255), outline=col, width=w)

    elif name == "gpu":
        # Dual-fan GPU shroud
        d.rounded_rectangle((s * 0.10, s * 0.24, s * 0.90, s * 0.76), radius=s * 0.10, fill=soft, outline=col, width=w)
        for cx in (0.34, 0.66):
            r = s * 0.14
            d.ellipse((s * cx - r, s * 0.50 - r, s * cx + r, s * 0.50 + r), outline=col, width=max(4, w - 1))
            ir = s * 0.04
            d.ellipse((s * cx - ir, s * 0.50 - ir, s * cx + ir, s * 0.50 + ir), fill=col)

    return img.resize((size, size), Image.LANCZOS)


class IconCache:
    """Keeps Tk ImageTk.PhotoImage instances strongly referenced per root window."""

    def __init__(self, master: tk.Misc) -> None:
        self.master = master
        self._cache: Dict[Tuple[str, str, str, int], ImageTk.PhotoImage] = {}

    def get(self, name: str, fg: str, size: int = 18, bg: str = "") -> ImageTk.PhotoImage:
        key = (name, fg, bg, size)
        cached = self._cache.get(key)
        if cached is None:
            pil_img = _draw_glyph(name, fg=fg, bg=bg, size=size)
            cached = ImageTk.PhotoImage(pil_img, master=self.master)
            self._cache[key] = cached
        return cached
