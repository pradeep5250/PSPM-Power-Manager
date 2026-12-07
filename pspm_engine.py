"""PSPM 2.0 Core Engine: AC detection, Display 60/120Hz, CPU/Overlay, GPU, EcoQoS."""

from __future__ import annotations

import ctypes
import logging
import os
import subprocess
import threading
import time
import winreg
from ctypes import wintypes
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

import psutil

from pspm_config import (
    CONFIG_FILE,
    LOG_FILE,
    NON_GAME_GPU_APPS,
    OVERLAY_BALANCED,
    OVERLAY_BEST_PERFORMANCE,
    OVERLAY_NAMES,
    OVERLAY_POWER_EFFICIENCY,
    PROTECTED_PROCESSES,
    SCHEME_BALANCED,
    PSPMSettings,
    load_initial_backup,
    normalize_temp_control,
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
PROCTHROTTLEMIN_1 = "893dee8e-2bef-41e0-89c6-b55d0929964d"
PROCTHROTTLEMIN_2 = "893dee8e-2bef-41e0-89c6-b55d0929964e"
PROCTHROTTLEMAX = "bc5038f7-23e0-4960-96da-33abaf5935ec"
PROCTHROTTLEMAX_1 = "bc5038f7-23e0-4960-96da-33abaf5935ed"
PROCTHROTTLEMAX_2 = "bc5038f7-23e0-4960-96da-33abaf5935ee"
SUB_ENERGYSAVER = "de830923-a562-41af-a086-e3a2c6bad2da"
ESBATTTHRESHOLD = "e69653ca-cf7f-4f05-aa73-cb833fa90ad4"
SUB_PCIEXPRESS = "501a4d13-42af-4429-9fd1-a8218c268e20"
ASPM = "ee12f906-d277-404b-b6da-e5fa1a576df5"

# Hardware-level anti-lag & 14-core powercfg GUIDs (verified on Dell G15 5530)
CPMINCORES = "0cc5b647-c1df-4637-891a-dec35c318583"
CPMINCORES_P = "0cc5b647-c1df-4637-891a-dec35c318584"
CPMAXCORES = "ea062031-0e34-4ff1-9b6d-eb1059334028"
CPMAXCORES_1 = "ea062031-0e34-4ff1-9b6d-eb1059334029"
PERFINCTHRESH = "06cadf0e-64ed-448a-8927-ce7bf90eb35d"
PERFINCTHRESH_P = "06cadf0e-64ed-448a-8927-ce7bf90eb35e"
PERFINCPOL = "465e1f50-b610-473a-ab58-00d1077dc418"
PERFINCPOL_1 = "465e1f50-b610-473a-ab58-00d1077dc419"
PERFEPP = "36687f9e-e3a5-4dbf-b1dc-15eb381c6863"
PERFEPP_P = "36687f9e-e3a5-4dbf-b1dc-15eb381c6864"
PERFEPP_2 = "36687f9e-e3a5-4dbf-b1dc-15eb381c6865"
PROCFREQMAX = "75b0ae3f-bce0-45a7-8c89-c9611c25e100"
PROCFREQMAX_1 = "75b0ae3f-bce0-45a7-8c89-c9611c25e101"
PROCFREQMAX_2 = "75b0ae3f-bce0-45a7-8c89-c9611c25e102"
PERFBOOSTMODE = "be337238-0d82-4146-a960-4f3749d470c7"
PERFBOOSTPOL = "45bcc044-d885-43e2-8605-ee0ec6e96b59"
ALLOW_THROTTLE = "3b04d4fd-1cc7-4f23-ab1c-d1337819c4bb"
HETEROPOLICY = "7f2f5cfa-f10c-4823-b5e1-e93ae85f46b5"
HETEROCONTAINMENTPOLICY = "60fbe21b-efd9-49f2-b066-8674d8e9f423"
SCHEDPOLICY = "93b8b6dc-0698-4d1c-9ee4-0644e900c85d"
SHORTSCHEDPOLICY = "bae08b81-2d5e-4688-ad6a-13243356654b"
DISTRIBUTEUTIL = "e0007330-f589-42ed-a401-5ddb10e785d3"
CPCONCURRENCY = "2430ab6f-a520-44a2-9601-f7f23b5134b1"
CPHEADROOM = "f735a673-2066-4f80-a0c5-ddee0cf1bf5d"
CPINCREASEPOL = "c7be0679-2817-4d69-9d02-519a537ed0c6"
LATENCYHINTUNPARK = "616cdaa5-695e-4545-97ad-97dc2d1bdd88"
LATENCYHINTUNPARK_1 = "616cdaa5-695e-4545-97ad-97dc2d1bdd89"
LATENCYHINTEPP = "4b70f900-cdd9-4e66-aa26-ae8417f98173"
LATENCYHINTEPP_1 = "4b70f900-cdd9-4e66-aa26-ae8417f98174"
LATENCYHINTEPP_2 = "4b70f900-cdd9-4e66-aa26-ae8417f98175"
LATENCYHINTPERF = "619b7505-003b-4e82-b7a6-4dd29c300971"
LATENCYHINTPERF_1 = "619b7505-003b-4e82-b7a6-4dd29c300972"
LATENCYHINTPERF_2 = "619b7505-003b-4e82-b7a6-4dd29c300973"
SYSCOOLPOL = "94d3a615-a899-4ac5-ae2b-e4d8f634367f"

SUB_WIFI = "19cbb8fa-5279-450e-9fac-8a3d5fedd0c1"
WIFI_POWER_SAVE = "12bbebe6-58d6-4636-95bb-3217ef867c1a"

SUB_GRAPHICS = "5fb4938d-1ee8-4b0f-9a3c-5036b0ab995c"
GPU_PREF_POLICY = "dd848b2a-8a5d-4451-9ae2-39cd41658f6c"

SUB_IE = "02f815b5-a5cf-4c84-bf20-649d1f75d3d8"
JS_TIMER_FREQ = "4c793e7d-a264-42e1-87d3-7a0d2f523ccd"

SUB_MULTIMEDIA = "9596fb26-9850-41fd-ac3e-f7c3c00afd4b"
VIDEO_QUALITY_BIAS = "10778347-1370-4ee0-8bbd-33bdacaade49"
WHEN_PLAYING_VIDEO = "34c7b99f-9a6d-4b3c-8dc7-b6693b78cef4"

SUB_DISK = "0012ee47-9041-4b5d-9b77-535fba8b1442"
NVME_IDLE_TIMEOUT = "d639518a-e56d-4345-8af2-b9f32fb26109"
NVME_LATENCY_TOL = "fc95af4d-40e7-4b6d-835a-56d131dbc80e"
NVME_APST_OP = "7f68c523-7536-4a79-b339-0ba0998f5dc4"
DISK_BURST_IGNORE = "80e3c60e-bb94-4ad8-bbe0-0d3195efc663"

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


class _MAHMHeader(ctypes.Structure):
    _fields_ = [
        ("dwSignature", wintypes.DWORD),
        ("dwVersion", wintypes.DWORD),
        ("dwHeaderSize", wintypes.DWORD),
        ("dwNumEntries", wintypes.DWORD),
        ("dwEntrySize", wintypes.DWORD),
        ("time", ctypes.c_uint32),
        ("dwNumGpuEntries", wintypes.DWORD),
        ("dwGpuEntrySize", wintypes.DWORD),
    ]


class _MAHMEntry(ctypes.Structure):
    _fields_ = [
        ("szSrcName", ctypes.c_char * 260),
        ("szSrcUnits", ctypes.c_char * 260),
        ("szLocalizedSrcName", ctypes.c_char * 260),
        ("szLocalizedSrcUnits", ctypes.c_char * 260),
        ("szRecommendedFormat", ctypes.c_char * 260),
        ("data", ctypes.c_float),
        ("minLimit", ctypes.c_float),
        ("maxLimit", ctypes.c_float),
        ("dwFlags", wintypes.DWORD),
        ("dwGpu", wintypes.DWORD),
        ("dwSrcId", wintypes.DWORD),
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
    cores_summary: str
    ram_percent: float
    ram_used_gb: float
    ram_total_gb: float
    gpu_summary: str
    throttled_count: int
    battery_health_str: str
    battery_time_str: str
    boost_app_name: Optional[str]
    dc_freq_cap_mhz: int
    ac_temp_control: str
    ac_cool_active: bool
    active_game_name: Optional[str]
    ac_temp_status_str: str
    cpu_temp_c: Optional[float]
    cpu_temp_source: str
    gpu_temp_c: Optional[float]
    game_p_freq_mhz: int = 3700
    game_e_freq_mhz: int = 2900
    game_temp_min_c: int = 80
    game_temp_max_c: int = 85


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


class PDH_FMT_COUNTERVALUE_ITEM_W(ctypes.Structure):
    _fields_ = [
        ("szName", wintypes.LPWSTR),
        ("FmtValue", PDH_FMT_COUNTERVALUE_DOUBLE),
    ]


class GPULoadMonitor:
    """Lightweight Windows PDH monitor for peak GPU 3D load and real Task-Manager CPU frequency."""

    def __init__(self) -> None:
        self._pdh = ctypes.windll.pdh
        self._query = wintypes.HANDLE()
        self._counter = wintypes.HANDLE()
        self._cpu_perf = wintypes.HANDLE()
        self._cpu_freq = wintypes.HANDLE()
        self._cpu_park = wintypes.HANDLE()
        self._ready = False
        self._cpu_ready = False
        self._park_ready = False
        try:
            if self._pdh.PdhOpenQueryW(None, 0, ctypes.byref(self._query)) == 0:
                path = r"\GPU Engine(*engtype_3D)\Utilization Percentage"
                if self._pdh.PdhAddEnglishCounterW(self._query, path, 0, ctypes.byref(self._counter)) == 0:
                    self._ready = True
                if (
                    self._pdh.PdhAddEnglishCounterW(
                        self._query, r"\Processor Information(_Total)\% Processor Performance", 0, ctypes.byref(self._cpu_perf)
                    ) == 0
                    and self._pdh.PdhAddEnglishCounterW(
                        self._query, r"\Processor Information(_Total)\Processor Frequency", 0, ctypes.byref(self._cpu_freq)
                    ) == 0
                ):
                    self._cpu_ready = True
                if (
                    self._pdh.PdhAddEnglishCounterW(
                        self._query, r"\Processor Information(*)\Parking Status", 0, ctypes.byref(self._cpu_park)
                    ) == 0
                ):
                    self._park_ready = True
                if self._ready or self._cpu_ready or self._park_ready:
                    self._pdh.PdhCollectQueryData(self._query)
        except Exception:
            self._ready = False
            self._cpu_ready = False
            self._park_ready = False

    def collect(self) -> None:
        if self._ready or self._cpu_ready or self._park_ready:
            try:
                self._pdh.PdhCollectQueryData(self._query)
            except Exception:
                pass

    def get_real_cpu_mhz(self) -> float:
        if not self._cpu_ready:
            return 0.0
        try:
            v_perf = PDH_FMT_COUNTERVALUE_DOUBLE()
            v_freq = PDH_FMT_COUNTERVALUE_DOUBLE()
            if (
                self._pdh.PdhGetFormattedCounterValue(self._cpu_perf, 0x00000200, None, ctypes.byref(v_perf)) == 0
                and self._pdh.PdhGetFormattedCounterValue(self._cpu_freq, 0x00000200, None, ctypes.byref(v_freq)) == 0
            ):
                return round(float(v_freq.doubleValue) * float(v_perf.doubleValue) / 100.0, 0)
        except Exception:
            pass
        return 0.0

    def get_parking_map(self) -> Dict[int, bool]:
        """Return {logical_cpu_index: is_unparked} from live PDH Parking Status."""
        total = psutil.cpu_count(logical=True) or 20
        fallback = {i: True for i in range(total)}
        if not self._park_ready:
            return fallback
        try:
            buf_size = wintypes.DWORD(0)
            item_count = wintypes.DWORD(0)
            self._pdh.PdhGetFormattedCounterArrayW(
                self._cpu_park, 0x00000200, ctypes.byref(buf_size), ctypes.byref(item_count), None
            )
            if buf_size.value == 0:
                return fallback
            buf = (ctypes.c_ubyte * buf_size.value)()
            res = self._pdh.PdhGetFormattedCounterArrayW(
                self._cpu_park, 0x00000200, ctypes.byref(buf_size), ctypes.byref(item_count), ctypes.byref(buf)
            )
            if res != 0 or item_count.value == 0:
                return fallback
            items = ctypes.cast(buf, ctypes.POINTER(PDH_FMT_COUNTERVALUE_ITEM_W))
            result: Dict[int, bool] = {}
            for i in range(item_count.value):
                sz = items[i].szName
                if not sz or "," not in sz or "Total" in sz:
                    continue
                try:
                    idx = int(sz.split(",")[-1])
                    result[idx] = int(items[i].FmtValue.doubleValue) == 0
                except ValueError:
                    continue
            if result:
                return result
        except Exception:
            pass
        return fallback

    def get_unparked_cpus(self) -> Tuple[int, int]:
        """Return (unparked_logical_cpus, total_logical_cpus) from live PDH Parking Status."""
        pmap = self.get_parking_map()
        return sum(1 for v in pmap.values() if v), len(pmap)

    def get_peak_3d_load(self) -> float:
        if not self._ready:
            return 0.0
        try:
            self.collect()
            buf_size = wintypes.DWORD(0)
            item_count = wintypes.DWORD(0)
            # 0x00000200 = PDH_FMT_DOUBLE; first call gets required buffer size
            self._pdh.PdhGetFormattedCounterArrayW(
                self._counter, 0x00000200, ctypes.byref(buf_size), ctypes.byref(item_count), None
            )
            if buf_size.value == 0:
                return 0.0
            buf = (ctypes.c_ubyte * buf_size.value)()
            res = self._pdh.PdhGetFormattedCounterArrayW(
                self._counter, 0x00000200, ctypes.byref(buf_size), ctypes.byref(item_count), ctypes.byref(buf)
            )
            if res != 0 or item_count.value == 0:
                return 0.0
            items = ctypes.cast(buf, ctypes.POINTER(PDH_FMT_COUNTERVALUE_ITEM_W))
            total = 0.0
            for i in range(item_count.value):
                val = items[i].FmtValue.doubleValue
                if val > 0.0:
                    total += val
            return max(0.0, min(100.0, total))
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
        self._powercfg_initialized: bool = False
        self._gpu_pref_initialized: bool = False
        self._battery_freq_band: Optional[int] = None
        self._dc_prochot_until: float = 0.0
        self._dc_prochot_logged: bool = False
        self._ac_prochot_cooled: bool = False
        self._ac_prochot_ts: float = 0.0
        self._last_gpu_poll_ts: float = 0.0
        self._cached_gpu_summary: str = "Intel UHD + RTX 3050 (Auto Hybrid)"
        self._last_bat_poll_ts: float = 0.0
        self._cached_bat_health: str = "Checking battery..."
        self._last_boost_scan_ts: float = 0.0
        self._active_boost_app: Optional[str] = None
        self._last_game_scan_ts: float = 0.0
        self._active_game_app: Optional[str] = None
        self._game_grace_until: float = 0.0
        self._ac_cool_active: bool = False
        self._dynamic_game_p_mhz: Optional[int] = None
        self._dynamic_game_e_mhz: Optional[int] = None
        self._smoothed_cpu_temp: Optional[float] = None
        self._last_adaptive_step_ts: float = 0.0
        self._last_gpu_util: float = 0.0
        self._last_gpu_power: float = 0.0
        self._last_gpu_temp: Optional[float] = None
        self._last_cpu_temp_poll: float = 0.0
        self._cached_cpu_temp: Optional[float] = None
        self._cached_cpu_temp_src: str = "Unavailable"
        self._wmi_temp_retry_after: float = 0.0
        self._dx_game_names: set[str] = set()
        self._last_dx_scan_ts: float = 0.0
        self._settings_mtime: float = self._get_config_mtime()
        self._lock = threading.Lock()
        self._gpu_monitor = GPULoadMonitor()
        self._capture_initial_backup()

    @staticmethod
    def _get_config_mtime() -> float:
        try:
            return CONFIG_FILE.stat().st_mtime if CONFIG_FILE.exists() else 0.0
        except OSError:
            return 0.0

    def _reset_adaptive_game_clocks(self) -> None:
        self._dynamic_game_p_mhz = None
        self._dynamic_game_e_mhz = None
        self._smoothed_cpu_temp = None
        self._last_adaptive_step_ts = 0.0

    def reload_settings_if_changed(self) -> bool:
        """Reload pspm_settings.json if another PSPM process (--gui/--temp/--mode) updated it."""
        mtime = self._get_config_mtime()
        if mtime > 0.0 and mtime != self._settings_mtime:
            self.settings = PSPMSettings.load()
            self._settings_mtime = mtime
            self._gpu_pref_initialized = False
            self._powercfg_initialized = False
            self._reset_adaptive_game_clocks()
            self._log_event(
                f"Settings synced (Mode={self.settings.mode_policy}, Temp={self.settings.ac_temp_control})"
            )
            return True
        return False

    def save_settings(self) -> None:
        """Persist settings and sync internal mtime so this instance does not self-reload."""
        self.settings.ac_temp_control = normalize_temp_control(self.settings.ac_temp_control)
        self.settings.save()
        self._settings_mtime = self._get_config_mtime()
        self._reset_adaptive_game_clocks()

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

    @staticmethod
    def get_battery_time_str() -> str:
        status = SYSTEM_POWER_STATUS()
        if not kernel32.GetSystemPowerStatus(ctypes.byref(status)) or status.ACLineStatus == 1:
            return "Charging / AC"
        secs = int(status.BatteryLifeTime)
        if secs <= 0 or secs == 0xFFFFFFFF:
            return "Estimating..."
        hrs, rem = divmod(secs // 60, 60)
        return f"{hrs}h {rem:02d}m left" if hrs else f"{rem}m left"

    def get_battery_health_str(self) -> str:
        """Read WMI battery capacity, wear, voltage, and discharge wattage (cached 20s)."""
        now = time.monotonic()
        if (now - self._last_bat_poll_ts) < 20.0:
            return self._cached_bat_health
        self._last_bat_poll_ts = now
        try:
            import wmi

            w = wmi.WMI(namespace="root\\wmi")
            design = next(iter(w.BatteryStaticData()), None)
            full = next(iter(w.BatteryFullChargedCapacity()), None)
            stat = next(iter(w.BatteryStatus()), None)
            parts: List[str] = []
            if design and full and design.DesignedCapacity:
                wear_pct = round(100.0 * full.FullChargedCapacity / design.DesignedCapacity, 0)
                parts.append(
                    f"{wear_pct:.0f}% Health ({full.FullChargedCapacity/1000:.1f}/{design.DesignedCapacity/1000:.1f} Wh)"
                )
            if stat:
                rate_w = (stat.DischargeRate or 0) / 1000.0
                volt_v = (stat.Voltage or 0) / 1000.0
                if rate_w > 0:
                    parts.append(f"{rate_w:.1f}W | {volt_v:.2f}V")
                else:
                    parts.append(f"{volt_v:.2f}V")
            if parts:
                self._cached_bat_health = " • ".join(parts)
                return self._cached_bat_health
        except Exception:
            pass
        self._cached_bat_health = "Battery telemetry ready"
        return self._cached_bat_health

    def get_active_boost_app(self) -> Optional[str]:
        """Check if any creative/gaming app from app_boost_list is running (cached 10s)."""
        if not self.settings.auto_boost_apps or not self.settings.app_boost_list:
            self._active_boost_app = None
            return None
        now = time.monotonic()
        if (now - self._last_boost_scan_ts) < 10.0:
            return self._active_boost_app
        self._last_boost_scan_ts = now
        targets = {n.lower() for n in self.settings.app_boost_list}
        found: Optional[str] = None
        for proc in psutil.process_iter(["name"]):
            try:
                nm = (proc.info["name"] or "").lower()
                if nm in targets:
                    found = proc.info["name"]
                    break
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue
        if found != self._active_boost_app:
            if found:
                self._log_event(f"App Boost detected: {found} -> 120Hz smooth mode")
            elif self._active_boost_app:
                self._log_event(f"App Boost ended ({self._active_boost_app} closed)")
        self._active_boost_app = found
        return found

    def _get_registered_dx_games(self) -> set[str]:
        """Collect game executable names registered in DirectX UserGpuPreferences (cached 60s)."""
        now = time.monotonic()
        if (now - self._last_dx_scan_ts) < 60.0 and self._dx_game_names:
            return self._dx_game_names
        self._last_dx_scan_ts = now
        discovered: set[str] = set()
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, DIRECTX_GPU_PREF_KEY, 0, winreg.KEY_READ) as key:
                idx = 0
                while True:
                    try:
                        val_name, _, _ = winreg.EnumValue(key, idx)
                        idx += 1
                    except OSError:
                        break
                    exe_name = os.path.basename(val_name).lower()
                    if exe_name.endswith(".exe") and exe_name not in NON_GAME_GPU_APPS:
                        discovered.add(exe_name)
        except OSError:
            pass
        self._dx_game_names = discovered
        return discovered

    def get_active_game_app(self) -> Optional[str]:
        """Detect running games only (for Auto 80-85C CPU-only Game Mode) using known lists + active RTX 3050 foreground detection."""
        now = time.monotonic()
        if (now - self._last_game_scan_ts) < 5.0:
            return self._active_game_app
        self._last_game_scan_ts = now

        targets = {n.lower() for n in self.settings.game_cool_list} | self._get_registered_dx_games()
        found: Optional[str] = None
        for proc in psutil.process_iter(["name"]):
            try:
                nm = (proc.info["name"] or "").lower()
                if nm in targets:
                    found = proc.info["name"]
                    break
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue

        # Fallback: detect any unknown foreground game actively pushing RTX 3050 >=35% or >=25W
        if not found and (self._last_gpu_util >= 35.0 or self._last_gpu_power >= 25.0):
            fg_pid = self._get_foreground_pid()
            if fg_pid > 0:
                try:
                    proc = psutil.Process(fg_pid)
                    nm = proc.name()
                    nm_low = nm.lower()
                    exe_low = (proc.exe() or "").lower()
                    is_sys = (
                        "\\windows\\" in exe_low
                        or "program files\\windowsapps" in exe_low
                        or nm_low in NON_GAME_GPU_APPS
                        or nm_low in PROTECTED_PROCESSES
                    )
                    if not is_sys and nm_low.endswith(".exe"):
                        found = nm
                except Exception:
                    pass

        if found:
            self._game_grace_until = now + 10.0
            if found != self._active_game_app:
                t_min = self.settings.ac_game_temp_min_c
                t_max = self.settings.ac_game_temp_max_c
                self._log_event(f"Game detected: {found} -> {t_min}–{t_max}°C CPU-only game mode (GPU uncapped)")
            self._active_game_app = found
        elif self._active_game_app and now < self._game_grace_until:
            return self._active_game_app
        else:
            if self._active_game_app:
                self._log_event(f"Game closed ({self._active_game_app}) -> restoring uncapped 14-core AC")
            self._active_game_app = None
        return self._active_game_app

    def is_ac_game_mode_active(self) -> bool:
        policy = normalize_temp_control(self.settings.ac_temp_control)
        if policy == "game":
            return True
        if policy == "uncapped":
            return False
        return self.get_active_game_app() is not None

    def is_ac_75c_active(self) -> bool:
        return self.is_ac_game_mode_active()

    def _get_effective_game_clocks(self) -> Tuple[int, int]:
        p_mhz = self._dynamic_game_p_mhz or int(self.settings.ac_game_p_freq_mhz)
        e_mhz = self._dynamic_game_e_mhz or int(self.settings.ac_game_e_freq_mhz)
        return int(p_mhz), int(e_mhz)

    def get_ac_temp_status_str(self) -> str:
        policy = normalize_temp_control(self.settings.ac_temp_control)
        p_mhz, e_mhz = self._get_effective_game_clocks()
        t_min = int(self.settings.ac_game_temp_min_c)
        t_max = int(self.settings.ac_game_temp_max_c)
        if policy == "game":
            return f"{t_min}–{t_max}°C Game Lock ({p_mhz}/{e_mhz} MHz • CPU Only)"
        if policy == "uncapped":
            return "Uncapped Max Boost"
        game = self.get_active_game_app()
        if game:
            return f"Auto • {t_min}–{t_max}°C Game [{game} @ {p_mhz}/{e_mhz} MHz]"
        return f"Auto • Uncapped ({t_min}–{t_max}°C CPU in Games)"

    # ------------------------------------------------------------------
    # Display Refresh Rate (Zero-flicker check)
    # ------------------------------------------------------------------
    @staticmethod
    def get_current_refresh_hz() -> int:
        dm = DEVMODEW()
        dm.dmSize = ctypes.sizeof(DEVMODEW)
        if user32.EnumDisplaySettingsW(None, ENUM_CURRENT_SETTINGS, ctypes.byref(dm)):
            return int(dm.dmDisplayFrequency)
        return 60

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

    @staticmethod
    def _target_dc_freq_for_battery(pct: int) -> int:
        """Scale DC max CPU clock with remaining battery % to stay cool and prevent 0.40-0.47 GHz PROCHOT."""
        if pct > 55:
            return 2000
        if pct > 25:
            return 1700
        return 1400

    def _apply_dc_freq_cap(self, freq_mhz: int) -> None:
        if self._battery_freq_band == freq_mhz:
            return
        for g in (PROCFREQMAX, PROCFREQMAX_1, PROCFREQMAX_2):
            _run_hidden(["powercfg", "/setdcvalueindex", SCHEME_BALANCED, SUB_PROCESSOR, g, str(freq_mhz)])
        _run_hidden(["powercfg", "/setactive", SCHEME_BALANCED])
        self._battery_freq_band = freq_mhz
        self._log_event(f"Battery voltage guard: CPU DC ceiling -> {freq_mhz} MHz (prevents 0.46 GHz PROCHOT)")

    def _ensure_overlay_settled(self, target_guid: str) -> None:
        """Set Windows overlay and wait briefly when transitioning so UMPO does not overwrite powercfg writes."""
        if self.get_overlay_guid() != target_guid.lower():
            if self.set_overlay_guid(target_guid):
                time.sleep(0.25)

    @staticmethod
    def _read_ac_setting_index(setting_guid: str, subgroup: str = SUB_PROCESSOR) -> Optional[int]:
        key_path = (
            rf"SYSTEM\CurrentControlSet\Control\Power\User\PowerSchemes\{SCHEME_BALANCED}"
            rf"\{subgroup}\{setting_guid}"
        )
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, key_path, 0, winreg.KEY_READ) as key:
                val, _ = winreg.QueryValueEx(key, "ACSettingIndex")
                return int(val)
        except OSError:
            return None

    def _get_game_mode_params(self, max_freq_mhz: int = 0) -> Dict[str, int]:
        """Single source of truth for CPU-only 80-85C Game Mode powercfg targets (never throttles GPU)."""
        base_p, base_e = self._get_effective_game_clocks()
        p_cap = max_freq_mhz if max_freq_mhz > 0 else base_p
        e_cap = min(max_freq_mhz, base_e) if max_freq_mhz > 0 else base_e
        max_pct = max(85, min(100, int(self.settings.ac_game_max_pct)))
        # Keep Turbo Boost enabled (3 = Efficient Enabled) whenever P-core cap exceeds 2600 MHz base
        boost_mode = 3 if (p_cap > 2600 and max_pct == 100) else 0
        return {
            "p_cap": int(p_cap),
            "e_cap": int(e_cap),
            "max_pct": max_pct,
            "min_pct": 80,
            "boost_mode": boost_mode,
            "boost_pol": 85 if boost_mode else 0,
            "epp": 10,
            "latency_epp": 0,
            "inc_thresh": 10,
            "inc_pol": 2,
        }

    def _is_ac_14core_drifted(self, game_mode: Optional[bool] = None) -> bool:
        if game_mode is None:
            game_mode = self.is_ac_game_mode_active()
        if game_mode:
            gp = self._get_game_mode_params()
            expected = (
                (CPMINCORES, 100),
                (PERFBOOSTMODE, gp["boost_mode"]),
                (PROCTHROTTLEMAX, gp["max_pct"]),
                (PERFEPP, gp["epp"]),
                (PERFBOOSTPOL, gp["boost_pol"]),
                (PROCTHROTTLEMIN, gp["min_pct"]),
                (PROCFREQMAX, gp["p_cap"]),
                (HETEROCONTAINMENTPOLICY, 0),
            )
        else:
            expected = (
                (CPMINCORES, 100),
                (PERFBOOSTMODE, 2),
                (PROCTHROTTLEMAX, int(self.settings.performance_cpu_max_pct)),
                (PERFEPP, 0),
                (PERFBOOSTPOL, 100),
                (PROCTHROTTLEMIN, 100),
                (PROCFREQMAX, 0),
                (HETEROCONTAINMENTPOLICY, 0),
            )
        return any(self._read_ac_setting_index(guid) != target for guid, target in expected)

    def _get_dc_settings(self, dc_freq: int, threshold: str) -> List[Tuple[str, str, str]]:
        return [
            # CPU: allow idle cores to sleep coolly on passive battery fans while ramping fast on activity
            (SUB_PROCESSOR, PROCTHROTTLEMIN, str(self.settings.battery_cpu_min_pct)),
            (SUB_PROCESSOR, PROCTHROTTLEMAX, str(self.settings.battery_cpu_max_pct)),
            (SUB_PROCESSOR, CPMINCORES, "4"),
            (SUB_PROCESSOR, CPMINCORES_P, "0"),
            (SUB_PROCESSOR, PERFINCTHRESH, "20"),
            (SUB_PROCESSOR, PERFINCTHRESH_P, "20"),
            (SUB_PROCESSOR, PERFEPP, "20"),
            (SUB_PROCESSOR, PERFEPP_P, "20"),
            (SUB_PROCESSOR, PERFEPP_2, "20"),
            (SUB_PROCESSOR, PROCFREQMAX, str(dc_freq)),
            (SUB_PROCESSOR, PROCFREQMAX_1, str(dc_freq)),
            (SUB_PROCESSOR, PROCFREQMAX_2, str(dc_freq)),
            (SUB_PROCESSOR, PERFBOOSTMODE, "0"),
            (SUB_PROCESSOR, ALLOW_THROTTLE, "2"),
            # PCIe & NVMe: allow cool idle states with low 10ms wake latency (prevents heat buildup & stutters)
            (SUB_PCIEXPRESS, ASPM, "1"),
            (SUB_DISK, NVME_IDLE_TIMEOUT, "400"),
            (SUB_DISK, NVME_LATENCY_TOL, "10"),
            (SUB_DISK, NVME_APST_OP, "200"),
            (SUB_DISK, DISK_BURST_IGNORE, "0"),
            # Wi-Fi & JS Timer: low power saving (1) keeps Wi-Fi cool without stalls
            (SUB_WIFI, WIFI_POWER_SAVE, "1"),
            (SUB_IE, JS_TIMER_FREQ, "1"),
            # Hybrid GPU Policy: Low Power (1) on DC so apps don't wake 18W RTX 3050 unnecessarily
            (SUB_GRAPHICS, GPU_PREF_POLICY, "1"),
            # Multimedia video playback: performance bias (1) & quality (0) so YouTube doesn't throttle
            (SUB_MULTIMEDIA, VIDEO_QUALITY_BIAS, "1"),
            (SUB_MULTIMEDIA, WHEN_PLAYING_VIDEO, "0"),
            # Battery Saver threshold
            (SUB_ENERGYSAVER, ESBATTTHRESHOLD, threshold),
        ]

    def _get_ac_settings(
        self, full_14core: bool, max_freq_mhz: int = 0, game_mode: bool = False
    ) -> List[Tuple[str, str, str]]:
        gp = self._get_game_mode_params(max_freq_mhz=max_freq_mhz) if game_mode else None
        p_cap = str(gp["p_cap"] if gp else max_freq_mhz)
        e_cap = str(gp["e_cap"] if gp else max_freq_mhz)
        if not full_14core and not game_mode:
            return [
                (SUB_PROCESSOR, PROCTHROTTLEMIN, str(self.settings.performance_cpu_min_pct)),
                (SUB_PROCESSOR, PROCTHROTTLEMIN_1, str(self.settings.performance_cpu_min_pct)),
                (SUB_PROCESSOR, PROCTHROTTLEMIN_2, str(self.settings.performance_cpu_min_pct)),
                (SUB_PROCESSOR, PROCTHROTTLEMAX, str(self.settings.performance_cpu_max_pct)),
                (SUB_PROCESSOR, CPMINCORES, "100"),
                (SUB_PROCESSOR, CPMINCORES_P, "100"),
                (SUB_PROCESSOR, PERFINCTHRESH, "15"),
                (SUB_PROCESSOR, PERFINCTHRESH_P, "15"),
                (SUB_PROCESSOR, PERFEPP, "0"),
                (SUB_PROCESSOR, PERFEPP_P, "0"),
                (SUB_PROCESSOR, PERFEPP_2, "0"),
                (SUB_PROCESSOR, PROCFREQMAX, p_cap),
                (SUB_PROCESSOR, PROCFREQMAX_1, p_cap),
                (SUB_PROCESSOR, PROCFREQMAX_2, e_cap),
                (SUB_PROCESSOR, PERFBOOSTMODE, "2"),
                (SUB_PROCESSOR, ALLOW_THROTTLE, "0"),
                (SUB_PCIEXPRESS, ASPM, "0"),
                (SUB_DISK, NVME_LATENCY_TOL, "0"),
                (SUB_WIFI, WIFI_POWER_SAVE, "0"),
                (SUB_IE, JS_TIMER_FREQ, "1"),
                (SUB_GRAPHICS, GPU_PREF_POLICY, "0"),
            ]
        # Shared 14-core (6P + 8E, 20 threads) unparked AC configuration;
        # game_mode controls CPU-only clocks/turbo to hold 80-85C smoothly while keeping GPU unconstrained
        ac_max_pct = str(gp["max_pct"] if gp else self.settings.performance_cpu_max_pct)
        ac_min_pct = str(gp["min_pct"] if gp else 100)
        inc_thresh = str(gp["inc_thresh"] if gp else 10)
        inc_pol = str(gp["inc_pol"] if gp else 2)
        epp = str(gp["epp"] if gp else 0)
        lat_epp = str(gp["latency_epp"] if gp else 0)
        boost_mode = str(gp["boost_mode"] if gp else 2)
        boost_pol = str(gp["boost_pol"] if gp else 100)
        return [
            (SUB_PROCESSOR, PROCTHROTTLEMIN, ac_min_pct),
            (SUB_PROCESSOR, PROCTHROTTLEMIN_1, ac_min_pct),
            (SUB_PROCESSOR, PROCTHROTTLEMIN_2, ac_min_pct),
            (SUB_PROCESSOR, PROCTHROTTLEMAX, ac_max_pct),
            (SUB_PROCESSOR, PROCTHROTTLEMAX_1, ac_max_pct),
            (SUB_PROCESSOR, PROCTHROTTLEMAX_2, ac_max_pct),
            (SUB_PROCESSOR, CPMINCORES, "100"),
            (SUB_PROCESSOR, CPMINCORES_P, "100"),
            (SUB_PROCESSOR, CPMAXCORES, "100"),
            (SUB_PROCESSOR, CPMAXCORES_1, "100"),
            (SUB_PROCESSOR, PERFINCTHRESH, inc_thresh),
            (SUB_PROCESSOR, PERFINCTHRESH_P, inc_thresh),
            (SUB_PROCESSOR, PERFINCPOL, inc_pol),
            (SUB_PROCESSOR, PERFINCPOL_1, inc_pol),
            (SUB_PROCESSOR, PERFEPP, epp),
            (SUB_PROCESSOR, PERFEPP_P, epp),
            (SUB_PROCESSOR, PERFEPP_2, epp),
            (SUB_PROCESSOR, PROCFREQMAX, p_cap),
            (SUB_PROCESSOR, PROCFREQMAX_1, p_cap),
            (SUB_PROCESSOR, PROCFREQMAX_2, e_cap),
            (SUB_PROCESSOR, PERFBOOSTMODE, boost_mode),
            (SUB_PROCESSOR, PERFBOOSTPOL, boost_pol),
            (SUB_PROCESSOR, ALLOW_THROTTLE, "0"),
            (SUB_PROCESSOR, HETEROPOLICY, "4"),
            (SUB_PROCESSOR, HETEROCONTAINMENTPOLICY, "0"),
            (SUB_PROCESSOR, SCHEDPOLICY, "0"),
            (SUB_PROCESSOR, SHORTSCHEDPOLICY, "0"),
            (SUB_PROCESSOR, DISTRIBUTEUTIL, "1"),
            (SUB_PROCESSOR, CPCONCURRENCY, "10"),
            (SUB_PROCESSOR, CPHEADROOM, "0"),
            (SUB_PROCESSOR, CPINCREASEPOL, "2"),
            (SUB_PROCESSOR, LATENCYHINTUNPARK, "100"),
            (SUB_PROCESSOR, LATENCYHINTUNPARK_1, "100"),
            (SUB_PROCESSOR, LATENCYHINTEPP, lat_epp),
            (SUB_PROCESSOR, LATENCYHINTEPP_1, lat_epp),
            (SUB_PROCESSOR, LATENCYHINTEPP_2, lat_epp),
            (SUB_PROCESSOR, LATENCYHINTPERF, "100"),
            (SUB_PROCESSOR, LATENCYHINTPERF_1, "100"),
            (SUB_PROCESSOR, LATENCYHINTPERF_2, "100"),
            (SUB_PROCESSOR, SYSCOOLPOL, "1"),
            (SUB_PCIEXPRESS, ASPM, "0"),
            (SUB_DISK, NVME_LATENCY_TOL, "0"),
            (SUB_WIFI, WIFI_POWER_SAVE, "0"),
            (SUB_IE, JS_TIMER_FREQ, "1"),
            (SUB_GRAPHICS, GPU_PREF_POLICY, "0"),
        ]

    def _apply_ac_powercfg_settings(self, max_freq_mhz: int = 0, game_mode: Optional[bool] = None) -> None:
        if game_mode is None:
            game_mode = self.is_ac_game_mode_active()
        full_14core = self.settings.ac_14core_full_performance or game_mode
        # Best Performance overlay hard-overrides CPMINCORES=4% and PERFEPP=25%, so clear to Balanced/None when full 14-core or Game Mode is active
        target_overlay = OVERLAY_BALANCED if full_14core else OVERLAY_BEST_PERFORMANCE
        self._ensure_overlay_settled(target_overlay)
        _run_hidden(["powercfg", "/setactive", SCHEME_BALANCED])
        for sub, guid, val in self._get_ac_settings(full_14core, max_freq_mhz=max_freq_mhz, game_mode=game_mode):
            _run_hidden(["powercfg", "/setacvalueindex", SCHEME_BALANCED, sub, guid, val])
        _run_hidden(["powercfg", "/setactive", SCHEME_BALANCED])
        self._ac_cool_active = game_mode

    def _apply_game_freq_step(self, p_mhz: int, e_mhz: int) -> None:
        """Fast lightweight frequency ceiling update for CPU-only 80-85C adaptive loop."""
        prev_p, _ = self._get_effective_game_clocks()
        self._dynamic_game_p_mhz = int(p_mhz)
        self._dynamic_game_e_mhz = int(e_mhz)
        _run_hidden(["powercfg", "/setacvalueindex", SCHEME_BALANCED, SUB_PROCESSOR, PROCFREQMAX, str(p_mhz)])
        _run_hidden(["powercfg", "/setacvalueindex", SCHEME_BALANCED, SUB_PROCESSOR, PROCFREQMAX_1, str(p_mhz)])
        _run_hidden(["powercfg", "/setacvalueindex", SCHEME_BALANCED, SUB_PROCESSOR, PROCFREQMAX_2, str(e_mhz)])
        if (prev_p <= 2600) != (p_mhz <= 2600):
            gp = self._get_game_mode_params()
            _run_hidden(["powercfg", "/setacvalueindex", SCHEME_BALANCED, SUB_PROCESSOR, PERFBOOSTMODE, str(gp["boost_mode"])])
            _run_hidden(["powercfg", "/setacvalueindex", SCHEME_BALANCED, SUB_PROCESSOR, PERFBOOSTPOL, str(gp["boost_pol"])])
        _run_hidden(["powercfg", "/setactive", SCHEME_BALANCED])

    def _step_adaptive_cpu_temp(self, now: float) -> None:
        """Closed-loop CPU-only temperature control targeting 80-85C. Never reads or throttles GPU temp."""
        if not self.settings.ac_game_adaptive_cpu:
            return
        cpu_temp_c, _ = self.get_cpu_temperature()
        if cpu_temp_c is None:
            return

        if self._smoothed_cpu_temp is None:
            self._smoothed_cpu_temp = cpu_temp_c
        else:
            self._smoothed_cpu_temp = 0.55 * cpu_temp_c + 0.45 * self._smoothed_cpu_temp

        if self._dynamic_game_p_mhz is None or self._dynamic_game_e_mhz is None:
            self._dynamic_game_p_mhz = int(self.settings.ac_game_p_freq_mhz)
            self._dynamic_game_e_mhz = int(self.settings.ac_game_e_freq_mhz)

        if (now - self._last_adaptive_step_ts) < 10.0:
            return

        t_min = float(self.settings.ac_game_temp_min_c)
        t_max = float(self.settings.ac_game_temp_max_c)
        temp = self._smoothed_cpu_temp
        cur_p, cur_e = self._dynamic_game_p_mhz, self._dynamic_game_e_mhz
        new_p, new_e = cur_p, cur_e

        if temp >= 91.0:
            new_p = max(2700, cur_p - 300)
            new_e = max(2100, cur_e - 200)
        elif temp > t_max:
            step_p = 200 if temp > (t_max + 1.5) else 100
            new_p = max(2900, cur_p - step_p)
            new_e = max(2200, cur_e - 100)
        elif temp < t_min:
            step_p = 200 if temp < (t_min - 1.5) else 100
            new_p = min(4500, cur_p + step_p)
            new_e = min(3400, cur_e + 100)

        if new_p != cur_p or new_e != cur_e:
            self._last_adaptive_step_ts = now
            self._apply_game_freq_step(new_p, new_e)
            self._log_event(
                f"[CPU {int(t_min)}–{int(t_max)}°C] CPU {temp:.1f}°C -> P/E cap {new_p}/{new_e} MHz (GPU uncontrolled)"
            )

    def _configure_powercfg_profile(self, mode: str) -> None:
        """Apply hardware-level zero-lag AC/DC settings once per session (P-cores, E-cores, EPP, NVMe, Wi-Fi, PROCHOT guard)."""
        if self._powercfg_initialized:
            return
        _, pct, _ = self.get_power_status()
        dc_freq = self._target_dc_freq_for_battery(pct)
        threshold = "100" if self.settings.enable_battery_saver_on_dc else "20"
        game_mode = self.is_ac_game_mode_active() if mode == "performance" else False
        full_14core = self.settings.ac_14core_full_performance or game_mode
        if mode == "performance":
            self._ensure_overlay_settled(OVERLAY_BALANCED if full_14core else OVERLAY_BEST_PERFORMANCE)
        _run_hidden(["powercfg", "/setactive", SCHEME_BALANCED])
        for sub, guid, val in self._get_dc_settings(dc_freq, threshold):
            _run_hidden(["powercfg", "/setdcvalueindex", SCHEME_BALANCED, sub, guid, val])
        for sub, guid, val in self._get_ac_settings(full_14core, game_mode=game_mode):
            _run_hidden(["powercfg", "/setacvalueindex", SCHEME_BALANCED, sub, guid, val])
        _run_hidden(["powercfg", "/setactive", SCHEME_BALANCED])
        self._powercfg_initialized = True
        self._battery_freq_band = dc_freq
        self._ac_cool_active = game_mode
        t_min, t_max = self.settings.ac_game_temp_min_c, self.settings.ac_game_temp_max_c
        ac_mode_label = (
            f"{t_min}–{t_max}°C CPU-only game AC"
            if game_mode
            else ("14-core uncapped AC" if full_14core else "standard AC")
        )
        self._log_event(f"Applied hardware-level tuning ({ac_mode_label}; DC cap: {dc_freq} MHz)")

    def get_cores_summary(self) -> str:
        phys = psutil.cpu_count(logical=False) or 14
        unparked, total = self._gpu_monitor.get_unparked_cpus()
        return f"{phys} Cores • {unparked}/{total} CPUs Active"

    def get_core_matrix(self) -> List[Tuple[int, float, bool]]:
        """Return [(logical_id, load_pct, is_unparked), ...] sorted by logical CPU index."""
        self._gpu_monitor.collect()
        pmap = self._gpu_monitor.get_parking_map()
        loads = psutil.cpu_percent(interval=0.0, percpu=True)
        total = max(len(loads), len(pmap))
        out: List[Tuple[int, float, bool]] = []
        for idx in range(total):
            pct = float(loads[idx]) if idx < len(loads) else 0.0
            unparked = bool(pmap.get(idx, True))
            out.append((idx, pct, unparked))
        return out

    # ------------------------------------------------------------------
    # GPU Status & Safe Hybrid Graphics Preference
    # ------------------------------------------------------------------
    def get_gpu_summary(self) -> str:
        """Query RTX 3050 sparingly so polling doesn't wake the dGPU from D3Cold sleep on battery."""
        now = time.monotonic()
        ac, _, _ = self.get_power_status()
        ttl = 5.0 if ac else 25.0
        if (now - self._last_gpu_poll_ts) < ttl:
            return self._cached_gpu_summary

        self._last_gpu_poll_ts = now
        if not ac:
            # Avoid waking dGPU on battery via nvidia-smi unless needed; show live Intel 3D load
            igpu_3d = self._gpu_monitor.get_peak_3d_load()
            self._last_gpu_temp = None
            self._last_gpu_util = 0.0
            self._last_gpu_power = 0.0
            self._cached_gpu_summary = f"Intel UHD ({igpu_3d:.0f}% 3D) | RTX 3050 (Power-Saving D3)"
            return self._cached_gpu_summary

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
                try:
                    self._last_gpu_util = float(parts[1])
                    self._last_gpu_temp = float(parts[2])
                    self._last_gpu_power = float(parts[3])
                except ValueError:
                    pass
                self._cached_gpu_summary = f"{parts[0]} | {parts[1]}% | {parts[2]}°C | {parts[3]}W"
                return self._cached_gpu_summary
        self._cached_gpu_summary = "Intel UHD + RTX 3050 (Auto Hybrid)"
        return self._cached_gpu_summary

    @staticmethod
    def _read_afterburner_cpu_temp() -> Optional[float]:
        """Read CPU Package Temperature (°C) from MSI Afterburner MAHMSharedMemory if running."""
        k32 = ctypes.windll.kernel32
        k32.OpenFileMappingW.restype = wintypes.HANDLE
        k32.MapViewOfFile.restype = ctypes.c_void_p
        k32.UnmapViewOfFile.argtypes = [ctypes.c_void_p]
        k32.CloseHandle.argtypes = [wintypes.HANDLE]

        hmap = k32.OpenFileMappingW(0x0004, False, "MAHMSharedMemory")
        if not hmap:
            return None
        addr = None
        try:
            addr = k32.MapViewOfFile(hmap, 0x0004, 0, 0, 0)
            if not addr:
                return None
            hdr = _MAHMHeader.from_address(addr)
            if hdr.dwSignature == 0xDEAD or hdr.dwVersion < 0x00020000:
                return None
            if hdr.dwNumEntries == 0 or hdr.dwNumEntries > 256 or hdr.dwEntrySize < ctypes.sizeof(_MAHMEntry):
                return None
            best: Optional[float] = None
            for i in range(hdr.dwNumEntries):
                entry = _MAHMEntry.from_address(addr + hdr.dwHeaderSize + i * hdr.dwEntrySize)
                src_name = entry.szSrcName.decode("latin1", errors="ignore").lower()
                if entry.dwSrcId == 0x00000080 or "cpu temperature" in src_name:
                    val = float(entry.data)
                    if 5.0 <= val <= 115.0:
                        if "cpu temperature" == src_name.strip():
                            return round(val, 1)
                        best = val if best is None else max(best, val)
            return round(best, 1) if best is not None else None
        except Exception:
            return None
        finally:
            if addr:
                k32.UnmapViewOfFile(addr)
            k32.CloseHandle(hmap)

    def _read_wmi_cpu_temp(self) -> Tuple[Optional[float], str]:
        now = time.monotonic()
        if now < self._wmi_temp_retry_after:
            return None, ""
        try:
            import win32com.client  # type: ignore

            locator = win32com.client.Dispatch("WbemScripting.SWbemLocator")
            for ns_name, label in (
                (r"root\LibreHardwareMonitor", "LibreHardwareMonitor"),
                (r"root\OpenHardwareMonitor", "OpenHardwareMonitor"),
            ):
                try:
                    svc = locator.ConnectServer(".", ns_name)
                    rows = svc.ExecQuery(
                        "SELECT Name, Value FROM Sensor WHERE SensorType='Temperature'"
                    )
                    pkg_val: Optional[float] = None
                    core_max: Optional[float] = None
                    for row in rows:
                        nm = str(getattr(row, "Name", "") or "").lower()
                        val = float(getattr(row, "Value", 0.0) or 0.0)
                        if not (5.0 <= val <= 115.0):
                            continue
                        if "cpu package" in nm or "tctl" in nm:
                            pkg_val = round(val, 1)
                            break
                        if "cpu core" in nm or "core max" in nm:
                            core_max = val if core_max is None else max(core_max, val)
                    chosen = pkg_val if pkg_val is not None else (round(core_max, 1) if core_max is not None else None)
                    if chosen is not None:
                        return chosen, label
                except Exception:
                    continue
            try:
                svc = locator.ConnectServer(".", r"root\wmi")
                zones = svc.ExecQuery("SELECT CurrentTemperature FROM MSAcpi_ThermalZoneTemperature")
                for z in zones:
                    kelvin_tenths = float(getattr(z, "CurrentTemperature", 0.0) or 0.0)
                    c = (kelvin_tenths - 2732.0) / 10.0
                    if 10.0 <= c <= 115.0:
                        return round(c, 1), "ACPI Thermal"
            except Exception:
                pass
        except Exception:
            pass
        # Back off WMI checks cleanly when no WMI thermal provider is active
        self._wmi_temp_retry_after = now + 15.0
        return None, ""

    def get_cpu_temperature(self) -> Tuple[Optional[float], str]:
        """Return (cpu_temp_c, source_label) from Afterburner, Libre/OpenHardwareMonitor, or ACPI."""
        now = time.monotonic()
        if (now - self._last_cpu_temp_poll) < 1.5 and self._last_cpu_temp_poll > 0:
            return self._cached_cpu_temp, self._cached_cpu_temp_src
        self._last_cpu_temp_poll = now

        ab = self._read_afterburner_cpu_temp()
        if ab is not None:
            self._cached_cpu_temp = ab
            self._cached_cpu_temp_src = "MSI Afterburner"
            return ab, "MSI Afterburner"

        wmi_val, wmi_src = self._read_wmi_cpu_temp()
        if wmi_val is not None:
            self._cached_cpu_temp = wmi_val
            self._cached_cpu_temp_src = wmi_src
            return wmi_val, wmi_src

        self._cached_cpu_temp = None
        self._cached_cpu_temp_src = "Start Afterburner for live °C" if self.get_afterburner_path() else "Sensor Inactive"
        return None, self._cached_cpu_temp_src

    @staticmethod
    def get_afterburner_path() -> Optional[str]:
        p = r"C:\Program Files (x86)\MSI Afterburner\MSIAfterburner.exe"
        return p if os.path.exists(p) else None

    def launch_afterburner_sensor(self) -> Tuple[bool, str]:
        path = self.get_afterburner_path()
        if not path:
            return False, "MSI Afterburner is not installed."
        try:
            res = ctypes.windll.shell32.ShellExecuteW(None, "open", path, "-m", os.path.dirname(path), 7)
            if int(res) > 32:
                self._last_cpu_temp_poll = 0.0
                self._log_event("Started MSI Afterburner (-m) for live CPU package temperature")
                return True, "MSI Afterburner launched minimized. Live CPU °C will appear in ~2 seconds."
            return False, f"Launch declined or failed (code {res})."
        except Exception as exc:
            return False, str(exc)

    def _apply_gpu_preference(self, mode: str) -> None:
        """Assign NVIDIA RTX 3050 (GpuPreference=2) to CapCut, and optionally Chrome/Brave to stop 100% Intel UHD 3D lag."""
        if self._gpu_pref_initialized:
            return
        try:
            browser_exes = (
                r"C:\Program Files\BraveSoftware\Brave-Browser\Application\brave.exe",
                r"C:\Program Files\Google\Chrome\Application\chrome.exe",
            )
            with winreg.CreateKey(winreg.HKEY_CURRENT_USER, DIRECTX_GPU_PREF_KEY) as key:
                for browser_exe in browser_exes:
                    if self.settings.browsers_on_nvidia_gpu and os.path.exists(browser_exe):
                        winreg.SetValueEx(key, browser_exe, 0, winreg.REG_SZ, "GpuPreference=2;")
                    else:
                        try:
                            winreg.DeleteValue(key, browser_exe)
                        except FileNotFoundError:
                            pass

                try:
                    winreg.DeleteValue(key, r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe")
                except FileNotFoundError:
                    pass

                for exe_path in self._discover_nvidia_gpu_apps():
                    winreg.SetValueEx(key, exe_path, 0, winreg.REG_SZ, "GpuPreference=2;")
            self._gpu_pref_initialized = True
        except Exception as exc:
            self._log_event(f"GPU preference update skipped: {exc}", "warning")

    @staticmethod
    def _discover_nvidia_gpu_apps() -> List[str]:
        import os
        from pathlib import Path

        paths: List[str] = []
        capcut_root = Path(os.environ.get("LOCALAPPDATA", "")) / "CapCut" / "Apps"
        if capcut_root.exists():
            for exe in capcut_root.rglob("CapCut.exe"):
                paths.append(str(exe))
        return paths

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
            changed = self.reload_settings_if_changed()
            if changed:
                force = True
            target = self.resolve_target_profile()
            now = time.monotonic()

            if not force:
                if target == self.active_profile:
                    boost_app = self.get_active_boost_app() if target == "battery" else None
                    desired_hz = (
                        self.settings.performance_refresh_hz
                        if (target == "performance" or boost_app)
                        else self.settings.battery_refresh_hz
                    )
                    if self.get_current_refresh_hz() != desired_hz:
                        self.set_refresh_rate(desired_hz)
                    if target == "battery":
                        self._check_anti_lag_boost()
                        if self.settings.manage_background_ecoqos:
                            self.apply_background_policy("battery")
                    else:
                        self._check_ac_prochot_guard()
                    return target
                if (now - self._last_switch_ts) < self.settings.debounce_seconds:
                    return self.active_profile or target

            self._apply_profile(target)
            self._last_switch_ts = now
            return target
        finally:
            self._lock.release()

    def _check_ac_prochot_guard(self) -> None:
        """Keep 14 cores unlocked, apply Auto/80-85C CPU-only Game Mode, and recover safely from EC 0.40 GHz PROCHOT."""
        self._gpu_monitor.collect()
        if normalize_temp_control(self.settings.ac_temp_control) == "auto":
            self.get_gpu_summary()
        real_mhz = self._gpu_monitor.get_real_cpu_mhz()
        cpu_pct = psutil.cpu_percent(interval=0.0)
        now = time.monotonic()
        game_mode = self.is_ac_game_mode_active()
        full_14core = self.settings.ac_14core_full_performance or game_mode
        target_overlay = OVERLAY_BALANCED if full_14core else OVERLAY_BEST_PERFORMANCE

        if not self._ac_prochot_cooled and real_mhz > 0 and real_mhz < 850 and cpu_pct >= 20.0:
            self._ac_prochot_cooled = True
            self._ac_prochot_ts = now
            self._ensure_overlay_settled(target_overlay)
            for g in (PROCFREQMAX, PROCFREQMAX_1, PROCFREQMAX_2):
                _run_hidden(["powercfg", "/setacvalueindex", SCHEME_BALANCED, SUB_PROCESSOR, g, "2600"])
            _run_hidden(["powercfg", "/setactive", SCHEME_BALANCED])
            self._log_event(f"[PROCHOT GUARD] Detected {real_mhz:.0f} MHz on AC -> cooling at 2600 MHz base")
        elif self._ac_prochot_cooled and (now - self._ac_prochot_ts) >= 30.0 and real_mhz >= 1500:
            self._ac_prochot_cooled = False
            self._apply_ac_powercfg_settings(max_freq_mhz=0, game_mode=game_mode)
            self._log_event("[PROCHOT GUARD] Recovered -> restored AC CPU target")
        elif not self._ac_prochot_cooled:
            if game_mode != self._ac_cool_active:
                if game_mode:
                    self._dynamic_game_p_mhz = int(self.settings.ac_game_p_freq_mhz)
                    self._dynamic_game_e_mhz = int(self.settings.ac_game_e_freq_mhz)
                    self._smoothed_cpu_temp = None
                    self._last_adaptive_step_ts = now
                else:
                    self._reset_adaptive_game_clocks()
                self._apply_ac_powercfg_settings(max_freq_mhz=0, game_mode=game_mode)
                t_min, t_max = self.settings.ac_game_temp_min_c, self.settings.ac_game_temp_max_c
                p_mhz, e_mhz = self._get_effective_game_clocks()
                self._log_event(
                    f"CPU Temp Control -> {f'{t_min}–{t_max}°C Game Mode ({p_mhz}/{e_mhz} MHz • GPU Free)' if game_mode else 'Uncapped 14-Core AC'}"
                )
            else:
                if game_mode:
                    self._step_adaptive_cpu_temp(now)
                if full_14core and (self.get_overlay_guid() != OVERLAY_BALANCED or self._is_ac_14core_drifted(game_mode)):
                    self._apply_ac_powercfg_settings(max_freq_mhz=0, game_mode=game_mode)
                    self._log_event("[14-Core Guard] Re-locked all 14 cores")

    def _check_anti_lag_boost(self) -> None:
        """Adjust DC CPU cap with battery % and actively recover from 0.40 GHz PROCHOT."""
        self._gpu_monitor.collect()
        _, pct, _ = self.get_power_status()
        real_mhz = self._gpu_monitor.get_real_cpu_mhz()
        cpu_pct = psutil.cpu_percent(interval=0.0)
        now = time.monotonic()
        target_freq = self._target_dc_freq_for_battery(pct)

        if real_mhz > 0 and real_mhz < 850 and cpu_pct >= 15.0:
            self._dc_prochot_until = now + 120.0
            if target_freq > 1400:
                target_freq = 1400
            if not self._dc_prochot_logged:
                self._dc_prochot_logged = True
                self._log_event(
                    f"[HARDWARE PROCHOT] CPU clamped at {real_mhz:.0f} MHz by Dell EC/Intel DTT! "
                    "Software cannot override BD PROCHOT — do 30s RTC Reset or check AWCC/Intel DTT.",
                    "warning",
                )
        else:
            if real_mhz >= 1100:
                self._dc_prochot_logged = False
            if now < self._dc_prochot_until and target_freq > 1400:
                target_freq = 1400

        if target_freq != self._battery_freq_band:
            self._apply_dc_freq_cap(target_freq)
        if self.get_overlay_guid() != OVERLAY_BALANCED:
            self.set_overlay_guid(OVERLAY_BALANCED)
            self._log_event("Battery Mode -> Balanced (prevents 0.40 GHz throttle)")

    def _apply_profile(self, profile: str) -> None:
        self._log_event(f"Activating {profile.upper()} Mode...")
        self._anti_lag_boosted = False
        if profile == "battery":
            self.restore_background_processes()
            boost_app = self.get_active_boost_app()
            target_hz = self.settings.performance_refresh_hz if boost_app else self.settings.battery_refresh_hz
            self.set_refresh_rate(target_hz)
            self._configure_powercfg_profile("battery")
            self.set_overlay_guid(OVERLAY_BALANCED)
            self._apply_gpu_preference("battery")
            self.apply_background_policy("battery")
        else:
            self.restore_background_processes()
            self.set_refresh_rate(self.settings.performance_refresh_hz)
            if normalize_temp_control(self.settings.ac_temp_control) == "auto":
                self.get_gpu_summary()
            game_mode = self.is_ac_game_mode_active()
            if game_mode:
                if self._dynamic_game_p_mhz is None or self._dynamic_game_e_mhz is None:
                    self._dynamic_game_p_mhz = int(self.settings.ac_game_p_freq_mhz)
                    self._dynamic_game_e_mhz = int(self.settings.ac_game_e_freq_mhz)
                    self._last_adaptive_step_ts = time.monotonic()
            else:
                self._reset_adaptive_game_clocks()
            self._configure_powercfg_profile("performance")
            self._apply_ac_powercfg_settings(
                max_freq_mhz=2600 if self._ac_prochot_cooled else 0,
                game_mode=game_mode,
            )
            self._apply_gpu_preference("performance")
        self.active_profile = profile
        if profile == "performance":
            if self._ac_cool_active:
                t_min, t_max = self.settings.ac_game_temp_min_c, self.settings.ac_game_temp_max_c
                label = f"PERFORMANCE ({t_min}–{t_max}°C CPU Game)"
            elif self.settings.ac_14core_full_performance:
                label = "PERFORMANCE (14-Core Max)"
            else:
                label = "PERFORMANCE"
        else:
            label = "BATTERY"
        self._log_event(f"{label} Mode active.")

    def restore_windows_defaults(self) -> None:
        self._log_event("Restoring Windows default power & display settings...")
        self.restore_background_processes()
        backup = load_initial_backup()
        hz = int(backup.get("refresh_hz", 120))
        overlay = backup.get("overlay_guid", OVERLAY_BALANCED)
        self.set_refresh_rate(hz)
        self.set_overlay_guid(overlay)
        _run_hidden(["powercfg", "/setactive", SCHEME_BALANCED])
        defaults_dc = [
            (SUB_PROCESSOR, PROCTHROTTLEMIN, "5"),
            (SUB_PROCESSOR, PROCTHROTTLEMAX, "100"),
            (SUB_PROCESSOR, CPMINCORES, "4"),
            (SUB_PROCESSOR, CPMINCORES_P, "0"),
            (SUB_PROCESSOR, PERFINCTHRESH, "90"),
            (SUB_PROCESSOR, PERFINCTHRESH_P, "90"),
            (SUB_PROCESSOR, PERFEPP, "50"),
            (SUB_PROCESSOR, PERFEPP_P, "50"),
            (SUB_PROCESSOR, PERFEPP_2, "50"),
            (SUB_PROCESSOR, PROCFREQMAX, "0"),
            (SUB_PROCESSOR, PROCFREQMAX_1, "0"),
            (SUB_PROCESSOR, PROCFREQMAX_2, "0"),
            (SUB_PROCESSOR, PERFBOOSTMODE, "2"),
            (SUB_PROCESSOR, ALLOW_THROTTLE, "2"),
            (SUB_PCIEXPRESS, ASPM, "2"),
            (SUB_DISK, NVME_IDLE_TIMEOUT, "100"),
            (SUB_DISK, NVME_LATENCY_TOL, "50"),
            (SUB_DISK, NVME_APST_OP, "60"),
            (SUB_DISK, DISK_BURST_IGNORE, "30"),
            (SUB_WIFI, WIFI_POWER_SAVE, "2"),
            (SUB_IE, JS_TIMER_FREQ, "0"),
            (SUB_GRAPHICS, GPU_PREF_POLICY, "0"),
            (SUB_MULTIMEDIA, VIDEO_QUALITY_BIAS, "0"),
            (SUB_MULTIMEDIA, WHEN_PLAYING_VIDEO, "1"),
            (SUB_ENERGYSAVER, ESBATTTHRESHOLD, "20"),
        ]
        defaults_ac = [
            (SUB_PROCESSOR, PROCTHROTTLEMIN, "5"),
            (SUB_PROCESSOR, PROCTHROTTLEMIN_1, "5"),
            (SUB_PROCESSOR, PROCTHROTTLEMIN_2, "5"),
            (SUB_PROCESSOR, PROCTHROTTLEMAX, "100"),
            (SUB_PROCESSOR, PROCTHROTTLEMAX_1, "100"),
            (SUB_PROCESSOR, PROCTHROTTLEMAX_2, "100"),
            (SUB_PROCESSOR, CPMINCORES, "4"),
            (SUB_PROCESSOR, CPMINCORES_P, "0"),
            (SUB_PROCESSOR, CPMAXCORES, "100"),
            (SUB_PROCESSOR, CPMAXCORES_1, "100"),
            (SUB_PROCESSOR, PERFINCTHRESH, "60"),
            (SUB_PROCESSOR, PERFINCTHRESH_P, "60"),
            (SUB_PROCESSOR, PERFINCPOL, "0"),
            (SUB_PROCESSOR, PERFINCPOL_1, "3"),
            (SUB_PROCESSOR, PERFEPP, "45"),
            (SUB_PROCESSOR, PERFEPP_P, "45"),
            (SUB_PROCESSOR, PERFEPP_2, "33"),
            (SUB_PROCESSOR, PROCFREQMAX, "0"),
            (SUB_PROCESSOR, PROCFREQMAX_1, "0"),
            (SUB_PROCESSOR, PROCFREQMAX_2, "0"),
            (SUB_PROCESSOR, PERFBOOSTMODE, "2"),
            (SUB_PROCESSOR, PERFBOOSTPOL, "60"),
            (SUB_PROCESSOR, ALLOW_THROTTLE, "2"),
            (SUB_PROCESSOR, HETEROPOLICY, "0"),
            (SUB_PROCESSOR, HETEROCONTAINMENTPOLICY, "1"),
            (SUB_PROCESSOR, SCHEDPOLICY, "5"),
            (SUB_PROCESSOR, SHORTSCHEDPOLICY, "5"),
            (SUB_PROCESSOR, DISTRIBUTEUTIL, "0"),
            (SUB_PROCESSOR, CPCONCURRENCY, "95"),
            (SUB_PROCESSOR, CPHEADROOM, "50"),
            (SUB_PROCESSOR, CPINCREASEPOL, "0"),
            (SUB_PROCESSOR, LATENCYHINTUNPARK, "50"),
            (SUB_PROCESSOR, LATENCYHINTUNPARK_1, "50"),
            (SUB_PROCESSOR, LATENCYHINTEPP, "100"),
            (SUB_PROCESSOR, LATENCYHINTEPP_1, "100"),
            (SUB_PROCESSOR, LATENCYHINTEPP_2, "100"),
            (SUB_PROCESSOR, LATENCYHINTPERF, "99"),
            (SUB_PROCESSOR, LATENCYHINTPERF_1, "99"),
            (SUB_PROCESSOR, LATENCYHINTPERF_2, "50"),
            (SUB_PROCESSOR, SYSCOOLPOL, "1"),
            (SUB_PCIEXPRESS, ASPM, "2"),
            (SUB_DISK, NVME_LATENCY_TOL, "15"),
            (SUB_WIFI, WIFI_POWER_SAVE, "0"),
            (SUB_IE, JS_TIMER_FREQ, "1"),
        ]
        for sub, guid, val in defaults_dc:
            _run_hidden(["powercfg", "/setdcvalueindex", SCHEME_BALANCED, sub, guid, val])
        for sub, guid, val in defaults_ac:
            _run_hidden(["powercfg", "/setacvalueindex", SCHEME_BALANCED, sub, guid, val])
        _run_hidden(["powercfg", "/setactive", SCHEME_BALANCED])
        self._powercfg_initialized = False
        self._apply_gpu_preference("performance")
        self._log_event("Windows defaults restored.")

    def export_diagnostics(self, out_path: Optional[str] = None) -> str:
        """Write a clean hardware, power, GPU, and log diagnostic snapshot to disk."""
        from pspm_config import BASE_DIR

        snap = self.get_snapshot()
        target = out_path or str(BASE_DIR / "pspm_diagnostics.txt")
        cpu_t = f"{snap.cpu_temp_c:.0f}°C ({snap.cpu_temp_source})" if snap.cpu_temp_c is not None else snap.cpu_temp_source
        lines = [
            "=== PSPM 2.0 Diagnostics Report ===",
            f"Timestamp: {time.strftime('%Y-%m-%d %H:%M:%S')}",
            f"Power Source: {'AC Connected' if snap.ac_connected else 'Battery'} ({snap.battery_percent}% | {snap.battery_time_str})",
            f"Battery Health: {snap.battery_health_str}",
            f"Active Profile: {snap.active_profile.upper()} (Policy: {snap.mode_policy.upper()})",
            f"Refresh Rate: {snap.refresh_hz} Hz (Supported: {snap.supported_hz})",
            f"Windows Overlay: {snap.overlay_name} ({snap.overlay_guid})",
            f"CPU: {snap.cpu_percent:.0f}% | Real Clock: {snap.cpu_freq_mhz:.0f} MHz | Temp: {cpu_t} | {snap.cores_summary} | DC Cap: {snap.dc_freq_cap_mhz} MHz",
            f"CPU Temp Control: {snap.ac_temp_status_str}",
            f"Memory (RAM): {snap.ram_used_gb:.1f} / {snap.ram_total_gb:.1f} GB ({snap.ram_percent:.0f}%)",
            f"GPU: {snap.gpu_summary}",
            f"App Boost Active: {snap.boost_app_name or 'None'}",
            f"Browsers -> RTX 3050: {self.settings.browsers_on_nvidia_gpu}",
            "",
            "--- Recent Events ---",
            *self.recent_events[-20:],
        ]
        with open(target, "w", encoding="utf-8") as f:
            f.write("\n".join(lines))
        self._log_event(f"Diagnostics exported to {target}")
        return target

    def get_snapshot(self) -> SystemSnapshot:
        self.reload_settings_if_changed()
        ac, pct, saver = self.get_power_status()
        cur_hz, supported = self.get_display_info()
        overlay = self.get_overlay_guid()
        self._gpu_monitor.collect()
        real_mhz = self._gpu_monitor.get_real_cpu_mhz()
        if real_mhz <= 0:
            freq = psutil.cpu_freq()
            real_mhz = round(freq.current, 0) if freq else 0.0
        vm = psutil.virtual_memory()
        prof = self.active_profile or self.resolve_target_profile()
        game_active = self.is_ac_game_mode_active() if prof == "performance" else False
        game_name = self.get_active_game_app()
        temp_status = self.get_ac_temp_status_str()
        p_mhz, e_mhz = self._get_effective_game_clocks()
        t_min, t_max = int(self.settings.ac_game_temp_min_c), int(self.settings.ac_game_temp_max_c)
        overlay_label = OVERLAY_NAMES.get(overlay, overlay)
        if prof == "performance" and overlay == OVERLAY_BALANCED:
            if game_active:
                overlay_label = f"{t_min}–{t_max}°C Game Mode (CPU Only • 14 Cores Active)"
            elif self.settings.ac_14core_full_performance:
                overlay_label = "14-Core Full Performance (Uncapped)"
        cpu_temp_c, cpu_temp_src = self.get_cpu_temperature()
        gpu_summary = self.get_gpu_summary()
        return SystemSnapshot(
            ac_connected=ac,
            battery_percent=pct,
            battery_saver_active=saver,
            active_profile=prof,
            mode_policy=self.settings.mode_policy,
            refresh_hz=cur_hz,
            supported_hz=supported,
            overlay_guid=overlay,
            overlay_name=overlay_label,
            cpu_percent=psutil.cpu_percent(interval=0.0),
            cpu_freq_mhz=real_mhz,
            cores_summary=self.get_cores_summary(),
            ram_percent=vm.percent,
            ram_used_gb=round(vm.used / (1024 ** 3), 1),
            ram_total_gb=round(vm.total / (1024 ** 3), 1),
            gpu_summary=gpu_summary,
            throttled_count=len(self.throttled_pids),
            battery_health_str=self.get_battery_health_str(),
            battery_time_str=self.get_battery_time_str(),
            boost_app_name=self.get_active_boost_app(),
            dc_freq_cap_mhz=self._battery_freq_band or self._target_dc_freq_for_battery(pct),
            ac_temp_control=normalize_temp_control(self.settings.ac_temp_control),
            ac_cool_active=game_active,
            active_game_name=game_name,
            ac_temp_status_str=temp_status,
            cpu_temp_c=cpu_temp_c,
            cpu_temp_source=cpu_temp_src,
            gpu_temp_c=self._last_gpu_temp,
            game_p_freq_mhz=p_mhz,
            game_e_freq_mhz=e_mhz,
            game_temp_min_c=t_min,
            game_temp_max_c=t_max,
        )
