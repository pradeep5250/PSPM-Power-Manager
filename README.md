# PSPM 2.0 — Intelligent Laptop Power & Performance Management System

An automatic, zero-restart Windows 11 power and performance manager built specifically for the **Dell G15 5530** (Intel Core i7 HX, NVIDIA RTX 3050 6GB + Intel Iris Xe / UHD Graphics, 120Hz/60Hz display).

PSPM 2.0 continuously monitors AC charger status via Windows `WM_POWERBROADCAST` events and automatically balances **battery efficiency** on battery with **maximum permitted performance** on AC power—without sacrificing everyday Windows responsiveness.

---

## Target Hardware & OS

| Component | Specification |
|---|---|
| **Laptop** | Dell G15 5530 |
| **Processor** | Intel Core i7 HX Series |
| **Graphics** | NVIDIA RTX 3050 6GB + Intel Integrated Graphics |
| **Memory** | 16 GB RAM |
| **Display** | 1920×1080 @ 120Hz / 60Hz |
| **Battery** | 56 Wh |
| **OS** | Windows 11 |

---

## Automatic Switching Behavior

| Feature | Battery Mode (Charger Disconnected) | Performance Mode (Charger Connected) |
|---|---|---|
| **Trigger** | Automatic (`WM_POWERBROADCAST` DC) | Automatic (`WM_POWERBROADCAST` AC) |
| **Display Refresh Rate** | **60Hz** (zero-flicker skip if already 60Hz) | **120Hz** (zero-flicker skip if already 120Hz) |
| **Windows Power Mode** | **Balanced** (drops to *Best Power Efficiency* only at `<= 25%` & idle) | **Best Performance** |
| **CPU Scaling** | `5% – 100%` (snappy everyday UI & multitasking) | `5% – 100%` (maximum manufacturer-permitted) |
| **Hybrid GPU** | Native Windows Hybrid Graphics (no forced iGPU lock) | NVIDIA RTX 3050 freely available for demanding apps |
| **Background Apps** | Windows 11 **EcoQoS** on non-essential updaters/launchers | Normal priority restored for all apps |

---

## Key Features

- **Instant Charger Detection**: Uses a native Win32 message loop (`WM_POWERBROADCAST` / `PBT_APMPOWERSTATUSCHANGE`) with 1.5s debounce—no Windows restart required.
- **Zero-Flicker Display Switching**: Uses `win32api.ChangeDisplaySettingsEx` with full `DEVMODE` fields and driver-transition retries, skipping calls when already at the target refresh rate.
- **Anti-Lag Everyday Responsiveness**: Keeps Windows animations, File Explorer, browser tab switching, and active foreground apps completely unthrottled.
- **Safe Background EcoQoS**: Throttles only non-essential background apps (e.g., OneDrive, Discord, game launchers) via `SetProcessInformation` (`ProcessPowerThrottling`) while strictly protecting system, audio, security, and display services.
- **System Tray & Dashboard UI**: Native Win32 tray icon with profile-switch Windows balloon alerts + Tkinter live telemetry dashboard featuring manual mode overrides (`Auto`, `Force Battery`, `Force Performance`), **Battery Health & Discharge Telemetry**, **RAM Usage & High-Usage Alerts**, **Smart App/Game Auto-Boost (120Hz)**, **Battery 60Hz/120Hz toggle**, **Tray Alerts toggle**, **Export Diagnostics**, **Restore Windows Defaults**, and **Auto-Start on Login**.

---

## Project Structure

- `pspm_main.py` — CLI entry point, startup installer (`PSPM2_AutoStart.vbs`), and mode runner
- `pspm_engine.py` — Core AC/DC monitor, 60Hz/120Hz display switcher, Windows 11 overlay & `powercfg` manager, PDH GPU monitor, and EcoQoS controller
- `pspm_tray.py` — Native Win32 system tray icon & `WM_POWERBROADCAST` listener
- `pspm_gui.py` — Dark-mode Tkinter status dashboard and controls
- `pspm_config.py` — Configuration, Windows GUIDs, backup/restore, and protected process list
- `Start_PSPM.bat` — One-click silent tray launcher
- `Install_PSPM2.bat` / `Uninstall_PSPM2.bat` — Windows installer & uninstaller scripts

---

## Quick Start

### Option 1: Run Directly with Python
1. **Start in System Tray**: Double-click `Start_PSPM.bat` or run:
   ```powershell
   pythonw pspm_main.py --tray
   ```
2. **Open Dashboard**:
   ```powershell
   python pspm_main.py --gui
   ```
3. **Enable Auto-Start on Windows Login**:
   ```powershell
   python pspm_main.py --install-startup
   ```

### Option 2: CLI Telemetry, Mode Control & Restore
```powershell
python pspm_main.py --status
python pspm_main.py --diag
python pspm_main.py --once
python pspm_main.py --mode battery --once
python pspm_main.py --mode performance --once
python pspm_main.py --restore
```

---

## Safety & Reversibility

- Does **not** modify BIOS settings, fan curves, voltages, or unsupported CPU/GPU power limits.
- Does **not** stop or disable essential Windows services.
- Initial display and power settings are backed up on first run; you can revert everything anytime via **Restore Windows Defaults** in the tray/dashboard or `python pspm_main.py --restore`.
