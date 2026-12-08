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
| **Display Refresh Rate** | **60Hz** (held unchanged if a game is active on battery) | **120Hz** (zero-flicker skip if already 120Hz) |
| **Windows Power Mode** | **Balanced** (DC clock guard `1400–1700 MHz` prevents EC BD PROCHOT lag) | **Native AC Balanced** (desktop uncapped; Smart CPU Cool `4100/3100 MHz` during games) |
| **CPU Scaling** | `5% – 100%` (snappy everyday UI & multitasking) | Native Thread Director (`CPMINCORES=4`, `PERFBOOSTMODE=2`) keeping NVIDIA Dynamic Boost free for full FPS |
| **Hybrid GPU** | **Auto-OFF**: NVIDIA RTX 3050 turned OFF in normal Battery use (**held ON mid-game** on sudden power cut to prevent crashes) | NVIDIA RTX 3050 automatically turned ON & completely uncontrolled (0 throttling) |
| **Background Apps** | Windows 11 **EcoQoS** on non-essential updaters/launchers | Normal priority restored for all apps |

---

## Key Features

- **Instant Charger Detection & Sub-50ms Switching**: Uses a native Win32 message loop (`WM_POWERBROADCAST` / `PBT_APMPOWERSTATUSCHANGE`) with `0.35s` debounce, `1.5s` poll loop, direct `powrprof.dll` C API profile updates (~45 ms), and Priority 4 Task Scheduler direct-launch `--onedir` boot—zero Windows restart or single-file temp extraction required.
- **Zero-Flicker Display Switching**: Uses `win32api.ChangeDisplaySettingsEx` with full `DEVMODE` fields and driver-transition retries, skipping calls when already at the target refresh rate.
- **Anti-Lag Everyday Responsiveness**: Keeps Windows animations, File Explorer, browser tab switching, and active foreground apps completely unthrottled.
- **Safe Background EcoQoS**: Throttles only non-essential background apps (e.g., OneDrive, Discord, game launchers) via `SetProcessInformation` (`ProcessPowerThrottling`) while strictly protecting system, audio, security, and display services.
- **FPS-Safe Smart CPU Cool Guard (`Smart Cool` / `Always Cool` / `Uncapped`)**: Keeps AC desktop workloads uncapped and automatically engages a smooth CPU-only frequency ceiling (`4100 MHz` P-core / `3100 MHz` E-core, `PERFBOOSTMODE=2` Aggressive, adaptive `3800–4400 MHz` via MSI Afterburner shared memory targeting `80–85°C`) when a game runs—preserving native Thread Director scheduling (`CPMINCORES=4`, `PROCTHROTTLEMIN=5`, `SCHEDPOLICY=5`) so NVIDIA Dynamic Boost and RTX 3050 run completely unconstrained for full gaming FPS.
- **Auto Battery NVIDIA GPU Turn-OFF + Active-Game Anti-Crash Guard (`Auto` / `GPU ON` / `GPU OFF`)**: In `Auto` mode, PSPM turns OFF the physical NVIDIA RTX 3050 (`pnputil /disable-device`, after confirming Intel UHD is active) on normal Battery use and re-enables it on AC (recovering cleanly from Windows 11 Error 43 / code 50 via `/restart-device` + cross-process Mutex). If power suddenly cuts out while a game is actively running, PSPM **holds RTX 3050 ON and keeps Display Hz unchanged** until the game exits safely (+ 15s grace), and filters invalid D3 wake wattage spikes (`>160W`) plus PSPM/utility self-exclusions.
- **Note on External Monitors (`Dell G15 5530`)**: The built-in HDMI 2.1 port is hardwired directly to the NVIDIA RTX 3050 (so it requires GPU ON); the USB-C DisplayPort 1.4 output routes via Intel UHD Graphics.
- **Carbon Studio Multi-Tab UI & Floating HUD Notifications**: Sidebar-navigated Obsidian UI (`Overview`, `CPU & Game Tuning`, `Games & Apps`, `System & Logs`) with custom vector PIL icons (`pspm_icons.py`), live 60s CPU activity sparkline, 20-thread 14-core hardware matrix, interactive P/E-core MHz & battery sliders, browse-and-add Game `.exe` manager, Windows 11 dark titlebar + custom app icon, and non-focus-stealing Carbon-Glass floating toast HUD notifications (`pspm_toast.py`).

---

## Project Structure

- `pspm_main.py` — CLI entry point, startup installer (`PSPM2_AutoStart.vbs`), and mode runner
- `pspm_engine.py` — Core AC/DC monitor, 60Hz/120Hz display switcher, Windows 11 overlay & `powercfg` manager, PDH GPU monitor, and EcoQoS controller
- `pspm_tray.py` — Native Win32 system tray icon & `WM_POWERBROADCAST` listener
- `pspm_gui.py` — Multi-tab Carbon Studio dashboard, live sparkline, core matrix, and advanced settings
- `pspm_icons.py` — High-DPI 4x supersampled anti-aliased vector icon renderer
- `pspm_toast.py` — Pre-warmed in-process Windows 11 Carbon-Glass floating HUD notification overlay (zero subprocess spawn latency)
- `pspm_config.py` — Configuration, Windows GUIDs, backup/restore, and protected process list
- `pspm_setup.py` — Graphical Windows Setup Wizard (`PSPM2_Setup.exe`) installing direct-launch `--onedir` runtime into `C:\Users\<User>\AppData\Local\Programs\PSPM 2.0`
- `pspm_uninstaller.py` — Graphical Windows Control Panel / Installed Apps Uninstaller (`PSPM2_Uninstall.exe`)
- `pspm_win_installer_utils.py` — Shared Windows shortcut, process, and Control Panel registry helpers
- `PSPM2.spec` / `PSPM2_Setup.spec` / `PSPM2_Uninstall.spec` — PyInstaller build specifications
- `Start_PSPM.bat` — One-click silent tray launcher
- `Build_Setup.bat` — One-click PyInstaller builder for `--onedir` `PSPM2`, `PSPM2_Uninstall.exe`, and `PSPM2_Setup.exe`
- `Install_PSPM2.bat` / `Uninstall_PSPM2.bat` — Batch installer & uninstaller scripts

---

## Quick Start

### Option 1: Windows App Installer (`PSPM2_Setup.exe`)
1. Download `PSPM2_Setup.exe` directly from the repository root (or run `Build_Setup.bat` locally with `pyinstaller`, `psutil`, `pillow`, `pywin32`, `wmi`).
2. Double-click `PSPM2_Setup.exe`.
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
python pspm_main.py --gpu auto --once
python pspm_main.py --gpu off --once
python pspm_main.py --gpu on --once
python pspm_main.py --mode battery --once
python pspm_main.py --mode performance --once
python pspm_main.py --restore
```

---

## Safety & Reversibility

- Does **not** modify BIOS settings, fan curves, voltages, or unsupported CPU/GPU power limits.
- Does **not** stop or disable essential Windows services.
- Initial display and power settings are backed up on first run; you can revert everything anytime via **Restore Windows Defaults** in the tray/dashboard or `python pspm_main.py --restore`.
