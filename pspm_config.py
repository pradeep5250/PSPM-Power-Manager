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
APP_VERSION = "2.0.0"
APP_PUBLISHER = "PSPM Studio"

if getattr(sys, "frozen", False):
    BASE_DIR = Path(sys.executable).resolve().parent
    BUNDLE_DIR = Path(getattr(sys, "_MEIPASS", BASE_DIR))
else:
    BASE_DIR = Path(__file__).resolve().parent
    BUNDLE_DIR = BASE_DIR


def _resolve_data_dir() -> Path:
    if getattr(sys, "frozen", False):
        try:
            probe = BASE_DIR / ".pspm_write_probe"
            probe.write_text("", encoding="utf-8")
            probe.unlink()
            return BASE_DIR
        except OSError:
            fallback = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "PSPM 2.0"
            fallback.mkdir(parents=True, exist_ok=True)
            return fallback
    return BASE_DIR


DATA_DIR = _resolve_data_dir()
CONFIG_FILE = DATA_DIR / "pspm_settings.json"
BACKUP_FILE = DATA_DIR / "pspm_backup.json"
LOG_FILE = DATA_DIR / "pspm.log"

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
    "pspm2.exe",
    "pspm2_setup.exe",
    "pspm2_uninstall.exe",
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
    "gta5_enhanced.exe",
    "sp22-cod.exe",
    "speed.exe",
    "re9.exe",
    "god of war iii.exe",
    "spartanport.exe",
    "blender.exe",
    "obs64.exe",
]

# Games only (used when CPU Thermal Control is "auto" to hold 80-85C CPU-only while gaming)
DEFAULT_GAME_LIST: List[str] = [
    "ghostoftsushima.exe",
    "gta5.exe",
    "gta5_enhanced.exe",
    "playgtav.exe",
    "sp22-cod.exe",
    "cod.exe",
    "speed.exe",
    "nfsmw.exe",
    "re9.exe",
    "re4.exe",
    "re2.exe",
    "re3.exe",
    "re7.exe",
    "re8.exe",
    "god of war iii.exe",
    "spartanport.exe",
    "gow.exe",
    "gowr.exe",
    "shadps4.exe",
    "rpcs3.exe",
    "rdr2.exe",
    "cyberpunk2077.exe",
    "eldenring.exe",
    "valorant-win64-shipping.exe",
    "cs2.exe",
    "fortniteclient-win64-shipping.exe",
    "witcher3.exe",
    "fc24.exe",
    "fc25.exe",
]

# Apps/utilities that must never trigger Game 80-85C mode even when using RTX 3050
NON_GAME_GPU_APPS: Set[str] = {
    "pspm2.exe",
    "pspm2_setup.exe",
    "pspm2_uninstall.exe",
    "capcut.exe",
    "blender.exe",
    "obs64.exe",
    "obs32.exe",
    "premiere pro.exe",
    "adobe premiere pro.exe",
    "afterfx.exe",
    "davinci resolve.exe",
    "resolve.exe",
    "brave.exe",
    "chrome.exe",
    "msedge.exe",
    "firefox.exe",
    "code.exe",
    "antigravity.exe",
    "dwm.exe",
    "explorer.exe",
    "shellexperiencehost.exe",
    "startmenuexperiencehost.exe",
    "applicationframehost.exe",
    "searchhost.exe",
    "textinputhost.exe",
    "taskmgr.exe",
    "lockapp.exe",
    "snippingtool.exe",
    "systemsettings.exe",
    "windowsterminal.exe",
    "powershell.exe",
    "pwsh.exe",
    "cmd.exe",
    "conhost.exe",
    "msiexec.exe",
    "awcc.exe",
    "awccoverlay.exe",
    "msiafterburner.exe",
    "rtss.exe",
    "rtsshooksloader64.exe",
    "hwinfo64.exe",
    "nvidia app.exe",
    "nvidia overlay.exe",
    "nvcontainer.exe",
    "nvdisplay.container.exe",
    "discord.exe",
    "vlc.exe",
    "potplayermini64.exe",
    "spotify.exe",
    "telegram.exe",
    "whatsapp.exe",
    "onedrive.exe",
    "steam.exe",
    "steamwebhelper.exe",
    "epicgameslauncher.exe",
    "epicwebhelper.exe",
    "eadesktop.exe",
    "eaapp.exe",
    "ubisoftconnect.exe",
    "python.exe",
    "pythonw.exe",
}


def normalize_temp_control(value: str | None) -> str:
    """Normalize AC CPU thermal policy to 'auto' (Smart 80-85C in Games), 'game', or 'uncapped'."""
    raw = (value or "auto").strip().lower()
    if raw == "uncapped":
        return "uncapped"
    if raw in ("game", "85c", "80-85c", "80_85c", "75c", "cool"):
        return "game"
    return "auto"


def normalize_nvidia_gpu_mode(value: str | None) -> str:
    """Normalize NVIDIA dGPU mode to 'auto' (OFF on battery, ON on AC), 'on', or 'off'."""
    raw = (value or "auto").strip().lower()
    if raw in ("on", "enable", "enabled"):
        return "on"
    if raw in ("off", "disable", "disabled"):
        return "off"
    return "auto"


@dataclass
class PSPMSettings:
    mode_policy: str = "auto"  # "auto" | "battery" | "performance"
    battery_refresh_hz: int = 60
    performance_refresh_hz: int = 120
    battery_cpu_min_pct: int = 5
    battery_cpu_max_pct: int = 100
    performance_cpu_min_pct: int = 5
    performance_cpu_max_pct: int = 100
    ac_14core_full_performance: bool = False
    ac_temp_control: str = "auto"  # "auto" (4100/3100 MHz CPU-only in games, RTX & FPS free) | "game" | "uncapped"
    ac_native_passthrough: bool = True
    ac_smart_cool_v3: bool = True
    ac_game_temp_min_c: int = 80
    ac_game_temp_max_c: int = 85
    ac_game_p_freq_mhz: int = 4100
    ac_game_e_freq_mhz: int = 3100
    ac_game_max_pct: int = 100
    ac_game_adaptive_cpu: bool = True
    enable_battery_saver_on_dc: bool = False
    manage_background_ecoqos: bool = False
    manage_gpu_preferences: bool = True
    nvidia_gpu_mode: str = "auto"  # "auto" (OFF on Battery / ON on AC) | "on" | "off"
    browsers_on_nvidia_gpu: bool = False
    auto_boost_apps: bool = True
    show_notifications: bool = True
    debounce_seconds: float = 0.35
    poll_interval_seconds: float = 1.5
    ac_fast_engine_v4: bool = True
    throttle_candidates: List[str] = field(
        default_factory=lambda: list(DEFAULT_THROTTLE_CANDIDATES)
    )
    app_boost_list: List[str] = field(
        default_factory=lambda: list(DEFAULT_APP_BOOST_LIST)
    )
    game_cool_list: List[str] = field(
        default_factory=lambda: list(DEFAULT_GAME_LIST)
    )

    @classmethod
    def load(cls) -> "PSPMSettings":
        if CONFIG_FILE.exists():
            try:
                data = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
                valid_fields = {f for f in cls.__dataclass_fields__}
                filtered = {k: v for k, v in data.items() if k in valid_fields}
                obj = cls(**filtered)
                # Upgrade migration: ensure native Dynamic Boost scheduling & smooth 4100/3100 MHz CPU-only game cap
                if not data.get("ac_smart_cool_v3", False):
                    obj.ac_temp_control = "auto"
                    obj.ac_14core_full_performance = False
                    obj.performance_cpu_min_pct = 5
                    obj.ac_game_p_freq_mhz = 4100
                    obj.ac_game_e_freq_mhz = 3100
                    obj.ac_game_max_pct = 100
                    obj.ac_native_passthrough = True
                    obj.ac_smart_cool_v3 = True
                if not data.get("ac_fast_engine_v4", False):
                    obj.debounce_seconds = 0.35
                    obj.poll_interval_seconds = 1.5
                    obj.ac_fast_engine_v4 = True
                obj.ac_temp_control = normalize_temp_control(obj.ac_temp_control)
                obj.nvidia_gpu_mode = normalize_nvidia_gpu_mode(obj.nvidia_gpu_mode)
                obj.ac_game_temp_min_c = max(70, min(90, int(obj.ac_game_temp_min_c)))
                obj.ac_game_temp_max_c = max(obj.ac_game_temp_min_c, min(95, int(obj.ac_game_temp_max_c)))
                obj.ac_game_p_freq_mhz = max(2400, min(4600, int(obj.ac_game_p_freq_mhz)))
                obj.ac_game_e_freq_mhz = max(1800, min(3600, int(obj.ac_game_e_freq_mhz)))
                obj.ac_game_max_pct = max(85, min(100, int(obj.ac_game_max_pct)))
                return obj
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
