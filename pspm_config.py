"""PSPM 2.0 Configuration, Defaults, Backup, and Protected Process Lists."""

from __future__ import annotations

import json
import os
import sys
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Dict, List, Set

APP_NAME = "PSPM 2.0"
APP_TITLE = "PSPM 2.0 — Dell G15 5530 Power & Performance Manager"

if getattr(sys, "frozen", False):
    BASE_DIR = Path(sys.executable).resolve().parent
else:
    BASE_DIR = Path(__file__).resolve().parent
CONFIG_FILE = BASE_DIR / "pspm_settings.json"
BACKUP_FILE = BASE_DIR / "pspm_backup.json"
LOG_FILE = BASE_DIR / "pspm.log"

# Windows 11 Power Mode Overlay GUIDs (used with powrprof.dll PowerSetActiveOverlayScheme)
OVERLAY_POWER_EFFICIENCY = "961cc777-2547-4f9d-8174-7d86181b8a7a"
OVERLAY_BALANCED = "00000000-0000-0000-0000-000000000000"
OVERLAY_BEST_PERFORMANCE = "ded574b5-45a0-4f42-8737-46345c09c238"

OVERLAY_NAMES = {
    OVERLAY_POWER_EFFICIENCY: "Best Power Efficiency",
    OVERLAY_BALANCED: "Balanced",
    OVERLAY_BEST_PERFORMANCE: "Best Performance",
}

# Standard Windows Balanced Power Plan GUID
SCHEME_BALANCED = "381b4222-f694-41f0-9685-ff5bb260df2e"

# Critical Windows / system / UI processes that must NEVER be throttled
PROTECTED_PROCESSES: Set[str] = {
    "system",
    "idle",
    "registry",
    "smss.exe",
    "csrss.exe",
    "wininit.exe",
    "services.exe",
    "lsass.exe",
    "svchost.exe",
    "fontdrvhost.exe",
    "winlogon.exe",
    "dwm.exe",
    "explorer.exe",
    "sihost.exe",
    "taskhostw.exe",
    "ctfmon.exe",
    "runtimebroker.exe",
    "searchhost.exe",
    "searchindexer.exe",
    "startmenuexperiencehost.exe",
    "shellexperiencehost.exe",
    "textinputhost.exe",
    "applicationframehost.exe",
    "systemsettings.exe",
    "audiodg.exe",
    "conhost.exe",
    "dllhost.exe",
    "spoolsv.exe",
    "msmpeng.exe",
    "securityhealthservice.exe",
    "securityhealthsystray.exe",
    "wudfhost.exe",
    "dashost.exe",
    "nvcontainer.exe",
    "nvdisplay.container.exe",
    "igfxem.exe",
    "igfxcuiservice.exe",
    "oneapp.igcc.winservice.exe",
    "dell.techhub.exe",
    "supportassistagent.exe",
    "antigravity.exe",
    "code.exe",
    "chrome.exe",
    "msedge.exe",
    "brave.exe",
    "firefox.exe",
    "capcut.exe",
    "python.exe",
    "pythonw.exe",
}

# Non-essential background apps/updaters that benefit from EcoQoS in Battery Mode
# (only throttled when not in the foreground)
DEFAULT_THROTTLE_CANDIDATES: List[str] = [
    "onedrive.exe",
    "steam.exe",
    "steamwebhelper.exe",
    "epicgameslauncher.exe",
    "epicwebhelper.exe",
    "eaapp.exe",
    "eadesktop.exe",
    "battle.net.exe",
    "ubisoftconnect.exe",
    "adobeupdateservice.exe",
    "creative cloud.exe",
    "ccxprocess.exe",
]


# Heavy creative / gaming apps that automatically trigger 120Hz + boost when running
DEFAULT_APP_BOOST_LIST: List[str] = [
    "capcut.exe",
    "ghostoftsushima.exe",
    "gta5.exe",
    "sp22-cod.exe",
    "speed.exe",
    "blender.exe",
    "obs64.exe",
]


@dataclass
class PSPMSettings:
    mode_policy: str = "auto"  # "auto" | "battery" | "performance"
    battery_refresh_hz: int = 60
    performance_refresh_hz: int = 120
    battery_cpu_min_pct: int = 5
    battery_cpu_max_pct: int = 100
    performance_cpu_min_pct: int = 5
    performance_cpu_max_pct: int = 100
    enable_battery_saver_on_dc: bool = False
    manage_background_ecoqos: bool = False
    manage_gpu_preferences: bool = True
    browsers_on_nvidia_gpu: bool = False
    auto_boost_apps: bool = True
    show_notifications: bool = True
    debounce_seconds: float = 1.5
    poll_interval_seconds: float = 5.0
    throttle_candidates: List[str] = field(
        default_factory=lambda: list(DEFAULT_THROTTLE_CANDIDATES)
    )
    app_boost_list: List[str] = field(
        default_factory=lambda: list(DEFAULT_APP_BOOST_LIST)
    )

    @classmethod
    def load(cls) -> "PSPMSettings":
        if CONFIG_FILE.exists():
            try:
                data = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
                valid_fields = {f for f in cls.__dataclass_fields__}
                filtered = {k: v for k, v in data.items() if k in valid_fields}
                return cls(**filtered)
            except Exception:
                pass
        return cls()

    def save(self) -> None:
        CONFIG_FILE.write_text(
            json.dumps(asdict(self), indent=2), encoding="utf-8"
        )


def save_initial_backup(backup_data: Dict) -> None:
    """Save initial Windows settings once so Restore Defaults can revert cleanly."""
    if not BACKUP_FILE.exists():
        BACKUP_FILE.write_text(
            json.dumps(backup_data, indent=2), encoding="utf-8"
        )


def load_initial_backup() -> Dict:
    if BACKUP_FILE.exists():
        try:
            return json.loads(BACKUP_FILE.read_text(encoding="utf-8"))
        except Exception:
            return {}
    return {}
