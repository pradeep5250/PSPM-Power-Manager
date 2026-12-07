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
| **Windows Power Mode** | **Balanced** (drops to *Best Power Efficiency* only at `<= 25%` & idle) | **14-Core Full Performance** (zero-EPP, scheme-managed without parking overlay) |
| **CPU Scaling** | `5% – 100%` (snappy everyday UI & multitasking) | **100% Unparked across all 14 Cores (6P + 8E / 20 Threads)**, `100%` Turbo Boost Policy |
| **Hybrid GPU** | Native Windows Hybrid Graphics (no forced iGPU lock) | NVIDIA RTX 3050 freely available for demanding apps |
| **Background Apps** | Windows 11 **EcoQoS** on non-essential updaters/launchers | Normal priority restored for all apps |

---

## Key Features

- **Instant Charger Detection**: Uses a native Win32 message loop (`WM_POWERBROADCAST` / `PBT_APMPOWERSTATUSCHANGE`) with 1.5s debounce—no Windows restart required.
- **Zero-Flicker Display Switching**: Uses `win32api.ChangeDisplaySettingsEx` with full `DEVMODE` fields and driver-transition retries, skipping calls when already at the target refresh rate.
- **Anti-Lag Everyday Responsiveness**: Keeps Windows animations, File Explorer, browser tab switching, and active foreground apps completely unthrottled.
- **Safe Background EcoQoS**: Throttles only non-essential background apps (e.g., OneDrive, Discord, game launchers) via `SetProcessInformation` (`ProcessPowerThrottling`) while strictly protecting system, audio, security, and display services.
- **14-Core Full Performance AC Mode**: Unparks 100% of both P-cores and E-cores (all 14 cores / 20 threads), clears Windows' throttled Best Performance overlay overrides, disables hetero containment, sets zero-EPP (`0%`) and `100%` Boost Policy across all processor classes, and auto-recovers if OEM/Windows services attempt to re-park cores.
- **Auto 80–85°C CPU-Only Game Mode**: In **CPU Temp Control (`Auto` / `Game 80–85°C` / `Uncapped`)**, `Auto` keeps desktop/dev workloads uncapped across all 14 cores and automatically engages the smooth **80–85°C CPU-Only Game Mode** (keeps Turbo Boost enabled with `3700 MHz` P-core / `2900 MHz` E-core base caps, `100%` ceiling, all 14 cores/20 threads unparked, and optional closed-loop adaptive live CPU °C tuning) when a game runs, then restores uncapped turbo when the game closes. **Never throttles or controls GPU temperature** — the NVIDIA RTX 3050 runs unconstrained. Also supports hot-reloading `pspm_settings.json` across tray/GUI/CLI processes.
- **Carbon Studio Multi-Tab UI & Floating HUD Notifications**: Sidebar-navigated Obsidian UI (`Overview`, `CPU & Game Tuning`, `Games & Apps`, `System & Logs`) with custom vector PIL icons (`pspm_icons.py`), live 60s CPU activity sparkline, 20-thread 14-core hardware matrix, interactive P/E-core MHz & battery sliders, browse-and-add Game `.exe` manager, Windows 11 dark titlebar + custom app icon, and non-focus-stealing Carbon-Glass floating toast HUD notifications (`pspm_toast.py`).

---

## Project Structure

- `pspm_main.py` — CLI entry point, startup installer (`PSPM2_AutoStart.vbs`), and mode runner
- `pspm_engine.py` — Core AC/DC monitor, 60Hz/120Hz display switcher, Windows 11 overlay & `powercfg` manager, PDH GPU monitor, and EcoQoS controller
- `pspm_tray.py` — Native Win32 system tray icon & `WM_POWERBROADCAST` listener
- `pspm_gui.py` — Multi-tab Carbon Studio dashboard, live sparkline, core matrix, and advanced settings
- `pspm_icons.py` — High-DPI 4x supersampled anti-aliased vector icon renderer
- `pspm_toast.py` — Borderless Windows 11 Carbon-Glass floating HUD notification overlay
- `pspm_config.py` — Configuration, Windows GUIDs, backup/restore, and protected process list
- `pspm_setup.py` — Graphical Windows Setup Wizard (`PSPM2_Setup.exe`) installing into `C:\Users\<User>\AppData\Local\Programs\PSPM 2.0`
- `pspm_uninstaller.py` — Graphical Windows Control Panel / Installed Apps Uninstaller (`PSPM2_Uninstall.exe`)
- `pspm_win_installer_utils.py` — Shared Windows shortcut, process, and Control Panel registry helpers
- `Start_PSPM.bat` — One-click silent tray launcher
- `Build_Setup.bat` — One-click PyInstaller builder for `PSPM2.exe`, `PSPM2_Uninstall.exe`, and `PSPM2_Setup.exe`
- `Install_PSPM2.bat` / `Uninstall_PSPM2.bat` — Batch installer & uninstaller scripts

---

## Quick Start

### Option 1: Windows App Installer (`PSPM2_Setup.exe`)
1. Run `Build_Setup.bat` if `PSPM2_Setup.exe` is not yet built locally (requires `pyinstaller`, `psutil`, `pillow`, `pywin32`, `wmi`).
2. Double-click `PSPM2_Setup.exe` (in the project folder or `dist\PSPM2_Setup.exe`).
3. Accept the License Agreement, keep or browse the user folder (`C:\Users\<Username>\AppData\Local\Programs\PSPM 2.0`), and click **Next -> Install**.
4. Launch **PSPM 2.0** from your **Desktop** icon or **Windows Start Menu**, or uninstall anytime from **Control Panel -> Programs and Features** / **Windows Settings -> Installed Apps**.

### Option 2: Run Directly with Python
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

### Option 3: CLI Telemetry, Mode Control & Restore
```powershell
python pspm_main.py --status
python pspm_main.py --diag
python pspm_main.py --once
python pspm_main.py --temp auto --once
python pspm_main.py --temp game --once
python pspm_main.py --mode battery --once
python pspm_main.py --mode performance --once
python pspm_main.py --restore
```

---

## Safety & Reversibility

- Does **not** modify BIOS settings, fan curves, voltages, or unsupported CPU/GPU power limits.
- Does **not** stop or disable essential Windows services.
- Initial display and power settings are backed up on first run; you can revert everything anytime via **Restore Windows Defaults** in the tray/dashboard or `python pspm_main.py --restore`.
