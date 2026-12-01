"""PSPM 2.0 Core Engine: AC detection, Display 60/120Hz, CPU/Overlay, GPU, EcoQoS."""

from __future__ import annotations

import ctypes
import logging
import subprocess
import threading
import time
import winreg
from ctypes import wintypes
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

import psutil

from pspm_config import (
    LOG_FILE,
    OVERLAY_BALANCED,
    OVERLAY_BEST_PERFORMANCE,
    OVERLAY_NAMES,
    OVERLAY_POWER_EFFICIENCY,
    PROTECTED_PROCESSES,
    SCHEME_BALANCED,
    PSPMSettings,
    load_initial_backup,
    save_initial_backup,
)

# ---------------------------------------------------------------------------
# Logging
# ---------------------------------------------------------------------------
logger = logging.getLogger("PSPM")
if not logger.handlers:
    logger.setLevel(logging.INFO)
    fmt = logging.Formatter("%(asctime)s [%(levelname)s] %(message)s", "%H:%M:%S")
    fh = logging.FileHandler(LOG_FILE, encoding="utf-8")
    fh.setFormatter(fmt)
    logger.addHandler(fh)

# ---------------------------------------------------------------------------
# Win32 Structures & Constants
# ---------------------------------------------------------------------------
user32 = ctypes.windll.user32
kernel32 = ctypes.windll.kernel32
powrprof = ctypes.windll.powrprof

DM_DISPLAYFREQUENCY = 0x00400000
ENUM_CURRENT_SETTINGS = -1
CDS_UPDATEREGISTRY = 0x00000001
DISP_CHANGE_SUCCESSFUL = 0

PROCESS_SET_INFORMATION = 0x0200
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
BELOW_NORMAL_PRIORITY_CLASS = 0x00004000
NORMAL_PRIORITY_CLASS = 0x00000020
ProcessPowerThrottling = 4
PROCESS_POWER_THROTTLING_CURRENT_VERSION = 1
PROCESS_POWER_THROTTLING_EXECUTION_SPEED = 0x1

SUB_PROCESSOR = "54533251-82be-4824-96c1-47b60b740d00"
PROCTHROTTLEMIN = "893dee8e-2bef-41e0-89c6-b55d0929964c"
PROCTHROTTLEMAX = "bc5038f7-23e0-4960-96da-33abaf5935ec"
SUB_ENERGYSAVER = "de830923-a562-41af-a086-e3a2c6bad2da"
ESBATTTHRESHOLD = "e69653ca-cf7f-4f05-aa73-cb833fa90ad4"
SUB_PCIEXPRESS = "501a4d13-42af-4429-9fd1-a8218c268e20"
ASPM = "ee12f906-d277-404b-b6da-e5fa1a576df5"

DIRECTX_GPU_PREF_KEY = r"Software\Microsoft\DirectX\UserGpuPreferences"


class SYSTEM_POWER_STATUS(ctypes.Structure):
    _fields_ = [
        ("ACLineStatus", ctypes.c_ubyte),
        ("BatteryFlag", ctypes.c_ubyte),
        ("BatteryLifePercent", ctypes.c_ubyte),
        ("SystemStatusFlag", ctypes.c_ubyte),
        ("BatteryLifeTime", wintypes.DWORD),
        ("BatteryFullLifeTime", wintypes.DWORD),
    ]


class DEVMODEW(ctypes.Structure):
    _fields_ = [
        ("dmDeviceName", wintypes.WCHAR * 32),
        ("dmSpecVersion", wintypes.WORD),
        ("dmDriverVersion", wintypes.WORD),
        ("dmSize", wintypes.WORD),
        ("dmDriverExtra", wintypes.WORD),
        ("dmFields", wintypes.DWORD),
        ("dmPositionX", wintypes.LONG),
        ("dmPositionY", wintypes.LONG),
        ("dmDisplayOrientation", wintypes.DWORD),
        ("dmDisplayFixedOutput", wintypes.DWORD),
        ("dmColor", wintypes.SHORT),
        ("dmDuplex", wintypes.SHORT),
        ("dmYResolution", wintypes.SHORT),
        ("dmTTOption", wintypes.SHORT),
        ("dmCollate", wintypes.SHORT),
        ("dmFormName", wintypes.WCHAR * 32),
        ("dmLogPixels", wintypes.WORD),
        ("dmBitsPerPel", wintypes.DWORD),
        ("dmPelsWidth", wintypes.DWORD),
        ("dmPelsHeight", wintypes.DWORD),
        ("dmDisplayFlags", wintypes.DWORD),
        ("dmDisplayFrequency", wintypes.DWORD),
        ("dmICMMethod", wintypes.DWORD),
        ("dmICMIntent", wintypes.DWORD),
        ("dmMediaType", wintypes.DWORD),
        ("dmDitherType", wintypes.DWORD),
        ("dmReserved1", wintypes.DWORD),
        ("dmReserved2", wintypes.DWORD),
        ("dmPanningWidth", wintypes.DWORD),
        ("dmPanningHeight", wintypes.DWORD),
    ]


class GUID(ctypes.Structure):
    _fields_ = [
        ("Data1", wintypes.DWORD),
        ("Data2", wintypes.WORD),
        ("Data3", wintypes.WORD),
        ("Data4", ctypes.c_ubyte * 8),
    ]

    @classmethod
    def from_str(cls, guid_str: str) -> "GUID":
        clean = guid_str.strip("{}").replace("-", "")
        d1 = int(clean[0:8], 16)
        d2 = int(clean[8:12], 16)
        d3 = int(clean[12:16], 16)
        d4 = (ctypes.c_ubyte * 8)(*[int(clean[16 + i * 2 : 18 + i * 2], 16) for i in range(8)])
        return cls(d1, d2, d3, d4)

    def to_str(self) -> str:
        tail = "".join(f"{b:02x}" for b in self.Data4)
        return f"{self.Data1:08x}-{self.Data2:04x}-{self.Data3:04x}-{tail[:4]}-{tail[4:]}"


class PROCESS_POWER_THROTTLING_STATE(ctypes.Structure):
    _fields_ = [
        ("Version", wintypes.ULONG),
        ("ControlMask", wintypes.ULONG),
        ("StateMask", wintypes.ULONG),
    ]


@dataclass
class SystemSnapshot:
    ac_connected: bool
    battery_percent: int
    battery_saver_active: bool
    active_profile: str  # "battery" | "performance"
    mode_policy: str
    refresh_hz: int
    supported_hz: List[int]
    overlay_guid: str
    overlay_name: str
    cpu_percent: float
    cpu_freq_mhz: float
    gpu_summary: str
    throttled_count: int


def _run_hidden(cmd: List[str], timeout: float = 5.0) -> Tuple[int, str]:
    """Run a subprocess without flashing a console window."""
    si = subprocess.STARTUPINFO()
    si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    si.wShowWindow = 0
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout,
            startupinfo=si,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        return proc.returncode, (proc.stdout or "").strip()
    except Exception as exc:
        return -1, str(exc)


class PDH_FMT_COUNTERVALUE_DOUBLE(ctypes.Structure):
    _fields_ = [
        ("CStatus", wintypes.DWORD),
        ("doubleValue", ctypes.c_double),
    ]


class GPULoadMonitor:
    """Lightweight Windows PDH monitor for GPU 3D engine utilization."""

    def __init__(self) -> None:
        self._pdh = ctypes.windll.pdh
        self._query = wintypes.HANDLE()
        self._counter = wintypes.HANDLE()
        self._ready = False
        try:
            if self._pdh.PdhOpenQueryW(None, 0, ctypes.byref(self._query)) == 0:
                path = r"\GPU Engine(*engtype_3D)\Utilization Percentage"
                if self._pdh.PdhAddEnglishCounterW(self._query, path, 0, ctypes.byref(self._counter)) == 0:
                    self._pdh.PdhCollectQueryData(self._query)
                    self._ready = True
        except Exception:
            self._ready = False

    def get_peak_3d_load(self) -> float:
        if not self._ready:
            return 0.0
        try:
            if self._pdh.PdhCollectQueryData(self._query) != 0:
                return 0.0
            val = PDH_FMT_COUNTERVALUE_DOUBLE()
            # 0x00000200 = PDH_FMT_DOUBLE
            if self._pdh.PdhGetFormattedCounterValue(self._counter, 0x00000200, None, ctypes.byref(val)) == 0:
                return max(0.0, min(100.0, float(val.doubleValue)))
        except Exception:
            pass
        return 0.0


class PSPMEngine:
    """Manages automatic and manual power/performance switching for Dell G15 5530."""

    def __init__(self, settings: Optional[PSPMSettings] = None) -> None:
        self.settings = settings or PSPMSettings.load()
        self.active_profile: Optional[str] = None
        self.throttled_pids: Dict[int, str] = {}
        self.recent_events: List[str] = []
        self._last_switch_ts: float = 0.0
        self._anti_lag_boosted: bool = False
        self._anti_lag_ts: float = 0.0
        self._lock = threading.Lock()
        self._gpu_monitor = GPULoadMonitor()
        self._capture_initial_backup()

    def _log_event(self, msg: str, level: str = "info") -> None:
        getattr(logger, level)(msg)
        stamp = time.strftime("%H:%M:%S")
        self.recent_events.append(f"[{stamp}] {msg}")
        if len(self.recent_events) > 80:
            self.recent_events = self.recent_events[-80:]

    # ------------------------------------------------------------------
    # Power & Battery Status
    # ------------------------------------------------------------------
    @staticmethod
    def get_power_status() -> Tuple[bool, int, bool]:
        status = SYSTEM_POWER_STATUS()
        if not kernel32.GetSystemPowerStatus(ctypes.byref(status)):
            return True, 100, False
        ac = status.ACLineStatus == 1
        pct = min(int(status.BatteryLifePercent), 100) if status.BatteryLifePercent <= 100 else 100
        saver = bool(status.SystemStatusFlag & 1)
        return ac, pct, saver

    # ------------------------------------------------------------------
    # Display Refresh Rate (Zero-flicker check)
    # ------------------------------------------------------------------
    @staticmethod
    def get_display_info() -> Tuple[int, List[int]]:
        dm = DEVMODEW()
        dm.dmSize = ctypes.sizeof(DEVMODEW)
        if not user32.EnumDisplaySettingsW(None, ENUM_CURRENT_SETTINGS, ctypes.byref(dm)):
            return 60, [60]
        cur_w, cur_h, cur_bpp, cur_hz = (
            dm.dmPelsWidth,
            dm.dmPelsHeight,
            dm.dmBitsPerPel,
            dm.dmDisplayFrequency,
        )
        freqs = set()
        idx = 0
        probe = DEVMODEW()
        probe.dmSize = ctypes.sizeof(DEVMODEW)
        while user32.EnumDisplaySettingsW(None, idx, ctypes.byref(probe)):
            if (
                probe.dmPelsWidth == cur_w
                and probe.dmPelsHeight == cur_h
                and probe.dmBitsPerPel == cur_bpp
            ):
                freqs.add(int(probe.dmDisplayFrequency))
            idx += 1
        return int(cur_hz), sorted(freqs)

    def set_refresh_rate(self, target_hz: int) -> bool:
        import win32api
        import win32con

        cur_hz, supported = self.get_display_info()
        if cur_hz == target_hz:
            return True  # Already at target; skip to avoid flicker

        if target_hz not in supported:
            if not supported:
                return False
            target_hz = min(supported, key=lambda f: abs(f - target_hz))
            if cur_hz == target_hz:
                return True

        try:
            # Find primary active display device
            dev_name = None
            i = 0
            while True:
                try:
                    dd = win32api.EnumDisplayDevices(None, i)
                    if dd.StateFlags & win32con.DISPLAY_DEVICE_PRIMARY_DEVICE:
                        dev_name = dd.DeviceName
                        break
                    i += 1
                except Exception:
                    break

            dm = win32api.EnumDisplaySettings(dev_name, win32con.ENUM_CURRENT_SETTINGS)
            dm.DisplayFrequency = target_hz
            dm.Fields = (
                win32con.DM_PELSWIDTH
                | win32con.DM_PELSHEIGHT
                | win32con.DM_BITSPERPEL
                | win32con.DM_DISPLAYFREQUENCY
            )

            res = -1
            for attempt in range(3):
                for target_dev, flags in (
                    (dev_name, win32con.CDS_UPDATEREGISTRY),
                    (dev_name, 0),
                    (None, 0),
                ):
                    res = win32api.ChangeDisplaySettingsEx(target_dev, dm, flags)
                    if res == win32con.DISP_CHANGE_SUCCESSFUL:
                        break
                if res == win32con.DISP_CHANGE_SUCCESSFUL:
                    break
                time.sleep(0.6)

            if res == win32con.DISP_CHANGE_SUCCESSFUL:
                self._log_event(f"Display refresh rate switched: {cur_hz}Hz -> {target_hz}Hz")
                return True
            self._log_event(
                f"Display refresh switch to {target_hz}Hz returned code {res} "
                "(requires active interactive desktop session)",
                "warning",
            )
        except Exception as exc:
            self._log_event(f"Display refresh switch error: {exc}", "warning")
        return False

    # ------------------------------------------------------------------
    # Windows 11 Power Overlay & CPU Power Limits
    # ------------------------------------------------------------------
    @staticmethod
    def get_overlay_guid() -> str:
        g = GUID()
        try:
            res = powrprof.PowerGetActualOverlayScheme(ctypes.byref(g))
            if res == 0:
                return g.to_str().lower()
        except Exception:
            pass
        return OVERLAY_BALANCED

    def set_overlay_guid(self, guid_str: str) -> bool:
        current = self.get_overlay_guid()
        if current == guid_str.lower():
            return True
        try:
            g = GUID.from_str(guid_str)
            res = powrprof.PowerSetActiveOverlayScheme(ctypes.byref(g))
            if res == 0:
                name = OVERLAY_NAMES.get(guid_str.lower(), guid_str)
                self._log_event(f"Windows Power Mode set to: {name}")
                return True
            self._log_event(f"PowerSetActiveOverlayScheme failed (code {res})", "warning")
        except Exception as exc:
            self._log_event(f"Overlay switch error: {exc}", "warning")
        return False

    def _configure_powercfg_profile(self, mode: str) -> None:
        """Apply safe, manufacturer-permitted CPU & Battery Saver settings on Balanced plan."""
        _run_hidden(["powercfg", "/setactive", SCHEME_BALANCED])
        if mode == "battery":
            _run_hidden([
                "powercfg", "/setdcvalueindex", SCHEME_BALANCED,
                SUB_PROCESSOR, PROCTHROTTLEMIN, str(self.settings.battery_cpu_min_pct),
            ])
            _run_hidden([
                "powercfg", "/setdcvalueindex", SCHEME_BALANCED,
                SUB_PROCESSOR, PROCTHROTTLEMAX, str(self.settings.battery_cpu_max_pct),
            ])
            threshold = "100" if self.settings.enable_battery_saver_on_dc else "20"
            _run_hidden([
                "powercfg", "/setdcvalueindex", SCHEME_BALANCED,
                SUB_ENERGYSAVER, ESBATTTHRESHOLD, threshold,
            ])
            # Moderate PCIe power savings (1) instead of Maximum (2) to prevent NVMe/GPU wake stutters
            _run_hidden([
                "powercfg", "/setdcvalueindex", SCHEME_BALANCED,
                SUB_PCIEXPRESS, ASPM, "1",
            ])
        else:
            _run_hidden([
                "powercfg", "/setacvalueindex", SCHEME_BALANCED,
                SUB_PROCESSOR, PROCTHROTTLEMIN, str(self.settings.performance_cpu_min_pct),
            ])
            _run_hidden([
                "powercfg", "/setacvalueindex", SCHEME_BALANCED,
                SUB_PROCESSOR, PROCTHROTTLEMAX, str(self.settings.performance_cpu_max_pct),
            ])
            _run_hidden([
                "powercfg", "/setdcvalueindex", SCHEME_BALANCED,
                SUB_ENERGYSAVER, ESBATTTHRESHOLD, "20",
            ])
            _run_hidden([
                "powercfg", "/setacvalueindex", SCHEME_BALANCED,
                SUB_PCIEXPRESS, ASPM, "0",
            ])
        _run_hidden(["powercfg", "/setactive", SCHEME_BALANCED])

    # ------------------------------------------------------------------
    # GPU Status & Safe Hybrid Graphics Preference
    # ------------------------------------------------------------------
    @staticmethod
    def get_gpu_summary() -> str:
        rc, out = _run_hidden(
            [
                "nvidia-smi",
                "--query-gpu=name,utilization.gpu,temperature.gpu,power.draw",
                "--format=csv,noheader,nounits",
            ],
            timeout=2.5,
        )
        if rc == 0 and out:
            parts = [p.strip() for p in out.splitlines()[0].split(",")]
            if len(parts) >= 4:
                return f"{parts[0]} | {parts[1]}% | {parts[2]}°C | {parts[3]}W"
        return "Intel Iris Xe + RTX 3050 (Idle / D3Cold)"

    def _apply_gpu_preference(self, mode: str) -> None:
        """Keep Hybrid Graphics responsive without trapping apps on Intel iGPU."""
        everyday_apps = self._discover_everyday_browser_paths()
        if not everyday_apps:
            return
        try:
            with winreg.CreateKey(winreg.HKEY_CURRENT_USER, DIRECTX_GPU_PREF_KEY) as key:
                for exe_path in everyday_apps:
                    try:
                        winreg.DeleteValue(key, exe_path)
                    except FileNotFoundError:
                        pass
        except Exception as exc:
            self._log_event(f"GPU preference cleanup skipped: {exc}", "warning")

    @staticmethod
    def _discover_everyday_browser_paths() -> List[str]:
        candidates = [
            r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
            r"C:\Program Files\Google\Chrome\Application\chrome.exe",
            r"C:\Program Files\Mozilla Firefox\firefox.exe",
            r"C:\Users\DELL\AppData\Local\Programs\Microsoft VS Code\Code.exe",
        ]
        import os
        return [p for p in candidates if os.path.exists(p)]

    # ------------------------------------------------------------------
    # Background Activity Management (Windows 11 EcoQoS)
    # ------------------------------------------------------------------
    @staticmethod
    def _get_foreground_pid() -> int:
        hwnd = user32.GetForegroundWindow()
        if not hwnd:
            return -1
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        return int(pid.value)

    @staticmethod
    def _set_process_ecoqos(pid: int, enable: bool) -> bool:
        handle = kernel32.OpenProcess(
            PROCESS_SET_INFORMATION | PROCESS_QUERY_LIMITED_INFORMATION, False, pid
        )
        if not handle:
            return False
        try:
            state = PROCESS_POWER_THROTTLING_STATE()
            state.Version = PROCESS_POWER_THROTTLING_CURRENT_VERSION
            state.ControlMask = PROCESS_POWER_THROTTLING_EXECUTION_SPEED
            state.StateMask = PROCESS_POWER_THROTTLING_EXECUTION_SPEED if enable else 0
            ok = kernel32.SetProcessInformation(
                handle,
                ProcessPowerThrottling,
                ctypes.byref(state),
                ctypes.sizeof(state),
            )
            kernel32.SetPriorityClass(
                handle, BELOW_NORMAL_PRIORITY_CLASS if enable else NORMAL_PRIORITY_CLASS
            )
            return bool(ok)
        finally:
            kernel32.CloseHandle(handle)

    def apply_background_policy(self, mode: str) -> None:
        if mode == "performance" or not self.settings.manage_background_ecoqos:
            self.restore_background_processes()
            return

        fg_pid = self._get_foreground_pid()
        targets = {name.lower() for name in self.settings.throttle_candidates}
        newly_throttled = 0

        for proc in psutil.process_iter(["pid", "name"]):
            try:
                pid = proc.info["pid"]
                name = (proc.info["name"] or "").lower()
                if not name or pid <= 4 or pid == fg_pid:
                    continue
                if name in PROTECTED_PROCESSES:
                    continue
                if name in targets and pid not in self.throttled_pids:
                    if self._set_process_ecoqos(pid, True):
                        self.throttled_pids[pid] = name
                        newly_throttled += 1
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue

        # Prune exited PIDs
        for pid in list(self.throttled_pids.keys()):
            if not psutil.pid_exists(pid):
                self.throttled_pids.pop(pid, None)

        if newly_throttled:
            self._log_event(f"Applied EcoQoS to {newly_throttled} background app(s)")

    def restore_background_processes(self) -> None:
        if not self.throttled_pids:
            return
        restored = 0
        for pid in list(self.throttled_pids.keys()):
            if psutil.pid_exists(pid) and self._set_process_ecoqos(pid, False):
                restored += 1
            self.throttled_pids.pop(pid, None)
        if restored:
            self._log_event(f"Restored normal priority for {restored} background app(s)")

    # ------------------------------------------------------------------
    # Profile Switching & Backup / Restore
    # ------------------------------------------------------------------
    def _capture_initial_backup(self) -> None:
        cur_hz, _ = self.get_display_info()
        backup = {
            "refresh_hz": cur_hz,
            "overlay_guid": self.get_overlay_guid(),
            "power_scheme": SCHEME_BALANCED,
        }
        save_initial_backup(backup)

    def resolve_target_profile(self) -> str:
        if self.settings.mode_policy == "battery":
            return "battery"
        if self.settings.mode_policy == "performance":
            return "performance"
        ac, _, _ = self.get_power_status()
        return "performance" if ac else "battery"

    def evaluate_and_apply(self, force: bool = False) -> str:
        if not self._lock.acquire(blocking=False):
            return self.active_profile or self.resolve_target_profile()
        try:
            target = self.resolve_target_profile()
            now = time.monotonic()

            if not force:
                if target == self.active_profile:
                    desired_hz = (
                        self.settings.battery_refresh_hz
                        if target == "battery"
                        else self.settings.performance_refresh_hz
                    )
                    cur_hz, _ = self.get_display_info()
                    if cur_hz != desired_hz:
                        self.set_refresh_rate(desired_hz)
                    if target == "battery":
                        self._check_anti_lag_boost()
                        self.apply_background_policy("battery")
                    return target
                if (now - self._last_switch_ts) < self.settings.debounce_seconds:
                    return self.active_profile or target

            self._apply_profile(target)
            self._last_switch_ts = now
            return target
        finally:
            self._lock.release()

    def _check_anti_lag_boost(self) -> None:
        """Boost to Best Performance on battery when Intel iGPU (>=70%) or CPU (>=80%) spikes to prevent UI/IDE lag."""
        _, pct, _ = self.get_power_status()
        gpu_load = self._gpu_monitor.get_peak_3d_load()
        cpu_load = psutil.cpu_percent(interval=0.0)
        now = time.monotonic()

        if gpu_load >= 70.0 or cpu_load >= 80.0:
            if not self._anti_lag_boosted:
                self._anti_lag_boosted = True
                self.set_overlay_guid(OVERLAY_BEST_PERFORMANCE)
                self._log_event(f"Anti-Lag Boost ON (GPU {gpu_load:.0f}% / CPU {cpu_load:.0f}%) -> Best Performance")
            self._anti_lag_ts = now
        elif self._anti_lag_boosted:
            if (now - self._anti_lag_ts) >= 15.0 and gpu_load < 45.0 and cpu_load < 55.0:
                self._anti_lag_boosted = False
                target_ov = OVERLAY_POWER_EFFICIENCY if pct <= 25 else OVERLAY_BALANCED
                self.set_overlay_guid(target_ov)
                self._log_event("Anti-Lag Boost OFF -> Balanced Power Mode")
        elif pct <= 25 and gpu_load < 35.0 and cpu_load < 45.0:
            if self.get_overlay_guid() != OVERLAY_POWER_EFFICIENCY:
                self.set_overlay_guid(OVERLAY_POWER_EFFICIENCY)
        else:
            if self.get_overlay_guid() == OVERLAY_POWER_EFFICIENCY:
                self.set_overlay_guid(OVERLAY_BALANCED)

    def _apply_profile(self, profile: str) -> None:
        self._log_event(f"Activating {profile.upper()} Mode...")
        self._anti_lag_boosted = False
        if profile == "battery":
            self.set_refresh_rate(self.settings.battery_refresh_hz)
            _, pct, _ = self.get_power_status()
            self.set_overlay_guid(OVERLAY_POWER_EFFICIENCY if pct <= 25 else OVERLAY_BALANCED)
            self._configure_powercfg_profile("battery")
            self._apply_gpu_preference("battery")
            self.apply_background_policy("battery")
        else:
            self.restore_background_processes()
            self.set_refresh_rate(self.settings.performance_refresh_hz)
            self.set_overlay_guid(OVERLAY_BEST_PERFORMANCE)
            self._configure_powercfg_profile("performance")
            self._apply_gpu_preference("performance")
        self.active_profile = profile
        self._log_event(f"{profile.upper()} Mode active.")

    def restore_windows_defaults(self) -> None:
        self._log_event("Restoring Windows default power & display settings...")
        self.restore_background_processes()
        backup = load_initial_backup()
        hz = int(backup.get("refresh_hz", 120))
        overlay = backup.get("overlay_guid", OVERLAY_BALANCED)
        self.set_refresh_rate(hz)
        self.set_overlay_guid(overlay)
        _run_hidden(["powercfg", "/setactive", SCHEME_BALANCED])
        _run_hidden(["powercfg", "/setdcvalueindex", SCHEME_BALANCED, SUB_PROCESSOR, PROCTHROTTLEMIN, "5"])
        _run_hidden(["powercfg", "/setdcvalueindex", SCHEME_BALANCED, SUB_PROCESSOR, PROCTHROTTLEMAX, "100"])
        _run_hidden(["powercfg", "/setacvalueindex", SCHEME_BALANCED, SUB_PROCESSOR, PROCTHROTTLEMIN, "5"])
        _run_hidden(["powercfg", "/setacvalueindex", SCHEME_BALANCED, SUB_PROCESSOR, PROCTHROTTLEMAX, "100"])
        _run_hidden(["powercfg", "/setdcvalueindex", SCHEME_BALANCED, SUB_ENERGYSAVER, ESBATTTHRESHOLD, "20"])
        _run_hidden(["powercfg", "/setactive", SCHEME_BALANCED])
        self._apply_gpu_preference("performance")
        self._log_event("Windows defaults restored.")

    def get_snapshot(self) -> SystemSnapshot:
        ac, pct, saver = self.get_power_status()
        cur_hz, supported = self.get_display_info()
        overlay = self.get_overlay_guid()
        freq = psutil.cpu_freq()
        return SystemSnapshot(
            ac_connected=ac,
            battery_percent=pct,
            battery_saver_active=saver,
            active_profile=self.active_profile or self.resolve_target_profile(),
            mode_policy=self.settings.mode_policy,
            refresh_hz=cur_hz,
            supported_hz=supported,
            overlay_guid=overlay,
            overlay_name=OVERLAY_NAMES.get(overlay, overlay),
            cpu_percent=psutil.cpu_percent(interval=0.0),
            cpu_freq_mhz=round(freq.current, 0) if freq else 0.0,
            gpu_summary=self.get_gpu_summary(),
            throttled_count=len(self.throttled_pids),
        )
