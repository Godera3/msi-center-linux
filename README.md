# msi-center-linux

Native Linux implementation of MSI Center functionality for MSI laptops.

Replaces the Windows MSI Center app with a lightweight Python CLI using the `msi-ec` kernel module.

## Features (All Mandatory Scope Items Working)

| # | Feature | Implementation |
|---|---------|----------------|
| 1 | **User Scenarios / Profiles** | 4 scenarios: Extreme Performance, Balanced, Silent, Super Battery |
| 2 | **Fan / Cooling** | Auto/Silent/Advanced modes, Cooler Boost, 4 fan curves + custom |
| 3 | **Hardware Monitoring** | CPU/GPU temps, NVIDIA metrics, battery, fan RPM, watch mode |
| 4 | **Battery / Charging** | 80% limit (Super Battery), custom thresholds via TLP, power profiles |
| 5 | **Keyboard Backlight** | Single-zone `msiacpi::kbd_backlight` levels 0-3 |
| 7 | **Display / Color** | Brightness via intel_backlight, framework for ICC/ddcutil |
| 9 | **EC Extras** | Fn key lock, webcam toggle, Windows key lock |

**Optional (Deferred):**
- #6 Gaming Gear (HID peripherals: keyboards, mice, headsets)
- #8 System Tools (diagnosis, recovery, etc.)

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

# Install as editable package
pip install --break-system-packages -e .

# Or install to user site
pip install --user -e .
```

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

# Fan curves
msi-center-linux fan --list
msi-center-linux fan --set-active balanced
msi-center-linux fan --show-active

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
```

## Scenarios

| Scenario | Shift Mode | Fan Mode | Cooler Boost | Super Battery | Fan Curve | Power Profile |
|----------|------------|----------|--------------|---------------|-----------|---------------|
| Extreme Performance | Turbo | Advanced | ON | OFF | Cooler Boost | Performance |
| Balanced | Comfort | Auto | OFF | OFF | Balanced | Balanced |
| Silent | Eco | Silent | OFF | OFF | Silent | Power Saver |
| Super Battery | Eco | Silent | OFF | ON (80%) | Silent | Power Saver |

## Configuration

Stored in `~/.config/msi-center-linux/`:
- `fan_curves.json` — Custom fan curves
- `scenarios.json` — Custom scenarios
- `active_scenario` — Last applied scenario

## Requirements

- Linux kernel 6.6+ with `msi-ec` module
- `python3` (3.10+)
- `psutil` (system metrics)
- `pkexec` (root sysfs writes)
- `nvidia-smi` (optional, GPU metrics)
- `powerprofilesctl` (optional, system power profiles)
- `tlp` (optional, custom charge thresholds)

## Architecture

```
msi_center_linux/
├── cli.py          # Main CLI entry point
├── ec.py           # Low-level msi-ec sysfs interface
├── fan.py          # Fan curves + advanced mode
├── power.py        # Battery, charge limits, power profiles
├── monitor.py      # Aggregated hardware monitoring
├── keyboard.py     # Single-zone keyboard backlight
└── scenarios.py    # User scenario/profile management
```

## Reverse Engineering Notes

- Static extraction: Inno Setup 5.4.2.1 → MSIX Bundle → AppX → 227 files (769 MB)
- 52 `UC_*` feature modules catalogued (User Scenario, Cooling Wizard, Monitor, etc.)
- Mystic Light subsystem identified (86 MB UC_Mystic Light.dll + device profiles)
- Linux implementation uses `msi-ec` kernel module — no Windows binary RE required for core features
- Optional features (#6 Gaming Gear, #8 System Tools) need Windows HID/USB capture

## License

MIT