# msi-center-linux

Native Linux implementation of MSI Center functionality for MSI laptops.

Replaces the Windows MSI Center app with a lightweight Python CLI and PyQt6 GUI using the `msi-ec` kernel module.

## Features

| # | Feature | Implementation |
|---|---------|----------------|
| 1 | **User Scenarios / Profiles** | 4 scenarios: Extreme Performance, Balanced, Silent, Super Battery |
| 2 | **Fan / Cooling** | Auto/Silent/Advanced modes, Cooler Boost, threshold-based thermal governor (`fan --watch`). msi-ec exposes no per-point fan curves on this hardware — the governor steps fan mode + cooler boost with hysteresis instead |
| 3 | **Hardware Monitoring** | CPU/GPU temps, NVIDIA metrics, battery, fan RPM, watch mode |
| 4 | **Battery / Charging** | 80% limit (Super Battery), custom thresholds via TLP, power profiles |
| 5 | **Keyboard Backlight** | Single-zone `msiacpi::kbd_backlight` levels 0-3 |
| 7 | **Display / Color** | Brightness via `intel_backlight`, output mode + refresh rate via `xrandr`, X11 gamma presets (cool/warm/reading/night), DDC/CI via `ddcutil` (optional) |
| 9 | **EC Extras** | Fn/Win key swap, webcam toggle |
| — | **GUI** | `msi-center-gui` — PyQt6 control panel (Dashboard, Performance, Battery, Keyboard, Display, Diagnostics) |
| — | **Diagnostics** | Boot timing, failed systemd units, SMART health, memory, disk, journal usage (read-only) |

EC writes go through a whitelisted polkit helper (`msi-center-ec-write`), so the
apps run as the user and elevate only the specific sysfs writes.

**Optional (Deferred):**
- #6 Gaming Gear (HID peripherals: keyboards, mice, headsets)
- #8 System Tools beyond read-only diagnostics

## Hardware Support

| Laptop | EC Firmware | msi-ec Support | Status |
|--------|-------------|----------------|--------|
| Katana 15 B13VFK (MS-1585) | 1585EMS1.115 | ✅ Native | ✅ Full |
| Other MSI laptops | Various | ✅ Native (kernel 6.6+) | ✅ Likely |

**Requires:** `msi-ec` kernel module (included in Linux 6.6+)

## Installation

```bash
git clone https://github.com/Godera3/msi-center-linux.git
cd msi-center-linux
sudo ./install.sh   # system-wide install, polkit rule, desktop entry, fan service
```

`install.sh` installs the package system-wide (so the root fan service runs
root-owned code), removes any user-site install that would shadow it,
installs the polkit rule that lets `msi-center-ec-write` run passwordless for
whitelisted sysfs attributes (exact binary paths only — no suffix matching),
installs the GUI desktop entry + icon, and enables `msi-center-fan.service`
(thermal governor + re-applies the saved scenario at boot, running as root so
EC writes need no pkexec).

For development, an editable user-site install also works:

```bash
pip install --user --break-system-packages -e .
```

Re-run `sudo ./install.sh` after pulling if you want the system-wide copy refreshed.

The PyQt6 GUI needs the `gui` extra: `pip install --user --break-system-packages -e '.[gui]'`

## Usage

```bash
# EC control (shift/fan modes, cooler boost, super battery)
msi-center-linux ec --shift-mode turbo
msi-center-linux ec --fan-mode advanced
msi-center-linux ec --cooler-boost true
msi-center-linux ec --super-battery true

# Thermal monitoring
msi-center-linux thermal
msi-center-linux thermal --json

# Battery
msi-center-linux battery
msi-center-linux battery --super-battery true
msi-center-linux battery --profile balanced

# Fan / thermal governor (thresholds with hysteresis)
msi-center-linux fan --once          # evaluate once and apply
msi-center-linux fan --watch         # governor loop (or systemd service, see install.sh)
msi-center-linux fan --no-quiet      # never drop to silent at low temps

# Keyboard backlight (0=Off, 1=Low, 2=Medium, 3=High)
msi-center-linux keyboard --level 2
msi-center-linux keyboard --increase
msi-center-linux keyboard --decrease
msi-center-linux keyboard --toggle

# User scenarios (applies all settings at once)
msi-center-linux scenario --list
msi-center-linux scenario --apply "extreme performance"
msi-center-linux scenario --apply balanced
msi-center-linux scenario --apply silent
msi-center-linux scenario --apply "super battery"
msi-center-linux scenario --status

# Full system monitoring
msi-center-linux monitor
msi-center-linux monitor --watch --interval 2
msi-center-linux monitor --json

# Display colour (X11 gamma presets, DDC/CI for external monitors)
msi-center-linux color --status
msi-center-linux color --preset warm
msi-center-linux color --reset

# Display brightness + output mode/refresh
msi-center-linux display                  # status
msi-center-linux display --brightness 60  # percent 1-100
msi-center-linux display --list           # outputs and modes
msi-center-linux display --set-mode --output HDMI-0 --mode 1920x1080 --rate 200

# Read-only diagnostics (boot, failed units, SMART, memory, disk)
msi-center-linux diagnostics

# GUI
msi-center-gui
```

## Scenarios

| Scenario | Shift Mode | Fan Mode | Cooler Boost | Super Battery | Power Profile |
|----------|------------|----------|--------------|---------------|---------------|
| Extreme Performance | Turbo | Advanced | ON | OFF | Performance |
| Balanced | Comfort | Auto | OFF | OFF | Balanced |
| Silent | Eco | Silent | OFF | OFF | Power Saver |
| Super Battery | Eco | Silent | OFF | ON (80%) | Power Saver |

## Configuration

Stored in `~/.config/msi-center-linux/`:
- `scenarios.json` — Custom scenarios
- `active_scenario` — Last applied scenario

## Requirements

- Linux kernel 6.6+ with `msi-ec` module
- `python3` (3.10+)
- `PyQt6` (GUI only — `pip install '.[gui]'`)
- `pkexec` + polkit (privileged EC writes via the whitelisted helper)
- `xrandr` (X11 gamma presets)
- `nvidia-smi` (optional, GPU metrics)
- `powerprofilesctl` (optional, system power profiles)
- `tlp` (optional, custom charge thresholds)
- `ddcutil` (optional, external-monitor VCP control)

## Architecture

```
msi_center_linux/
├── cli.py          # Main CLI entry point (ec/thermal/battery/fan/keyboard/scenario/monitor/color/display/diagnostics)
├── ec.py           # Low-level msi-ec sysfs interface (root writes directly, else whitelisted pkexec helper)
├── _ec_write.py    # Whitelisted root helper for polkit (exact paths only; polkit rule matches exact binary paths)
├── fan.py          # Thermal governor (hysteresis on max(CPU,GPU) temp; msi-ec has no per-point curves)
├── power.py        # Battery, charge limits (TLP or kernel sysfs), power profiles
├── monitor.py      # Aggregated hardware monitoring
├── keyboard.py     # Single-zone keyboard backlight
├── scenarios.py    # User scenario/profile management
├── color.py        # X11 gamma presets + DDC/CI (ddcutil)
├── display.py      # Brightness (sysfs backlight) + output mode/refresh (xrandr)
├── diagnostics.py  # Read-only system diagnostics
└── backlight_gui.py

msi_center_gui/     # PyQt6 control panel (msi-center-gui)
├── app.py              # Main window, sidebar navigation, status bar
├── pages_monitor.py    # Dashboard (temp gauges, meters) + Diagnostics
├── pages_performance.py# Scenarios, fan control, governor, EC toggles
├── pages_battery.py    # Charge limit, health, power profile
├── pages_keyboard.py   # Backlight levels
├── pages_display.py    # Brightness, mode/refresh, gamma, DDC/CI
└── theme.py, widgets.py   # Design tokens + stylesheet; animated gauges/rings/switches,
                           # scenario tiles, governor band, toasts, async-write workers

data/               # polkit rule + example systemd unit for the fan governor
tests/              # pytest suite (ec, fan/scenarios, power)
```

## Reverse Engineering Notes

- Static extraction: Inno Setup 5.4.2.1 → MSIX Bundle → AppX → 227 files (769 MB)
- 52 `UC_*` feature modules catalogued (User Scenario, Cooling Wizard, Monitor, etc.)
- Mystic Light subsystem identified (86 MB UC_Mystic Light.dll + device profiles)
- Linux implementation uses `msi-ec` kernel module — no Windows binary RE required for core features
- Optional features (#6 Gaming Gear, #8 System Tools) need Windows HID/USB capture

## License

MIT