"""
Power and battery management for MSI laptops.

Battery auto-detection covers BAT0/BAT1 and both unit conventions
(energy_* in uWh or charge_* in uAh). Charge limiting: native msi-ec
Super Battery (80%) is the supported path on this hardware; arbitrary
thresholds go through TLP if installed, otherwise via sysfs
charge_control_* if the platform exposes them (MSI usually does not).
"""

import subprocess
from pathlib import Path
from typing import Optional, Tuple
from dataclasses import dataclass
from .ec import MSIECController

BATTERY_ROOT = Path("/sys/class/power_supply")


def find_battery(root: Path = BATTERY_ROOT) -> Path:
    for name in ("BAT0", "BAT1"):
        p = root / name
        if p.exists():
            return p
    for p in root.glob("BAT*"):
        return p
    raise RuntimeError(f"No battery found under {root}")


@dataclass
class BatteryInfo:
    capacity_percent: int
    capacity_now_mah: int      # mAh (or mWh if reported in energy units)
    capacity_full_mah: int
    capacity_design_mah: int
    voltage_mv: int
    current_ma: int            # sign as reported by the kernel
    status: str
    technology: str
    cycle_count: int
    health_percent: float
    units: str                 # "charge" (uAh) or "energy" (uWh)


def _read(path: Path) -> str:
    return path.read_text().strip()


class PowerController:
    def __init__(self, ec: Optional[MSIECController] = None,
                 battery_path: Optional[Path] = None):
        self.ec = ec or MSIECController()
        self.battery = Path(battery_path) if battery_path else find_battery()

    def _attr(self, name: str) -> Optional[str]:
        p = self.battery / name
        return _read(p) if p.exists() else None

    def get_battery_info(self) -> BatteryInfo:
        energy = (self.battery / "energy_now").exists()
        units = "energy" if energy else "charge"
        prefix = "energy" if energy else "charge"

        def num(attr, default=0):
            try:
                return int(self._attr(attr) or default)
            except ValueError:
                return default

        cap_now = num(f"{prefix}_now")
        cap_full = num(f"{prefix}_full")
        cap_design = num(f"{prefix}_full_design")
        voltage_uv = num("voltage_now")
        current_ua = num("current_now")
        status = self._attr("status") or "Unknown"
        tech = self._attr("technology") or "Li-ion"
        cycles = num("cycle_count")

        capacity_pct = int(cap_now * 100 / cap_full) if cap_full > 0 else 0
        health = (cap_full / cap_design * 100) if cap_design > 0 else 100.0

        return BatteryInfo(
            capacity_percent=capacity_pct,
            capacity_now_mah=cap_now // 1000,
            capacity_full_mah=cap_full // 1000,
            capacity_design_mah=cap_design // 1000,
            voltage_mv=voltage_uv // 1000,
            current_ma=current_ua // 1000,
            status=status,
            technology=tech,
            cycle_count=cycles,
            health_percent=health,
            units=units,
        )

    # ── Charge limit ─────────────────────────────────────
    @property
    def charge_limit_enabled(self) -> bool:
        """True when the EC 80% Super Battery limit is active."""
        return self.ec.super_battery

    @charge_limit_enabled.setter
    def charge_limit_enabled(self, enabled: bool) -> None:
        self.ec.super_battery = enabled

    def set_charge_threshold(self, start: int, stop: int) -> Tuple[bool, str]:
        """Try to set arbitrary charge thresholds.

        Returns (ok, detail). Tries TLP first, then kernel
        charge_control_* if the platform exposes them. MSI hardware
        generally only offers the 80% EC toggle, in which case the
        caller should fall back to super_battery.
        """
        if not (0 <= start < stop <= 100):
            return False, f"invalid thresholds start={start} stop={stop} (need 0 <= start < stop <= 100)"
        tlp_err: Optional[str] = None
        try:
            subprocess.run(
                ["pkexec", "tlp", "setcharge", str(start), str(stop), self.battery.name],
                check=True, capture_output=True,
            )
            return True, f"TLP set {start}-{stop}% on {self.battery.name}"
        except FileNotFoundError:
            pass
        except subprocess.CalledProcessError as e:
            # TLP present but refused (e.g. no MSI support) — fall through
            tlp_err = e.stderr.decode(errors='replace').strip() if e.stderr else str(e)
        start_p = self.battery / "charge_control_start_threshold"
        stop_p = self.battery / "charge_control_end_threshold"
        if start_p.exists() and stop_p.exists():
            try:
                from .ec import pkexec_write
                # Write in an order that keeps start < end at every step,
                # otherwise the kernel rejects the intermediate state.
                cur_start = int(start_p.read_text().strip())
                cur_stop = int(stop_p.read_text().strip())
                if stop < cur_start:
                    pkexec_write(stop_p, str(stop))
                    pkexec_write(start_p, str(start))
                else:
                    pkexec_write(start_p, str(start))
                    pkexec_write(stop_p, str(stop))
                return True, f"kernel thresholds set to {start}-{stop}% on {self.battery.name}"
            except (RuntimeError, ValueError) as e:
                return False, str(e)
        return False, tlp_err or "platform exposes no arbitrary charge threshold (use super_battery for 80%)"

    def get_charge_thresholds(self) -> Optional[Tuple[int, int]]:
        try:
            start = int((self.battery / "charge_control_start_threshold").read_text().strip())
            stop = int((self.battery / "charge_control_end_threshold").read_text().strip())
            return start, stop
        except Exception:
            return None

    # ── Power profiles ─────────────────────────────────────
    PROFILE_MAP = {
        "performance": "turbo",
        "balanced": "comfort",
        "power-saver": "eco",
    }

    def set_power_profile(self, profile: str) -> bool:
        if profile not in self.PROFILE_MAP:
            return False
        try:
            subprocess.run(
                ["powerprofilesctl", "set", profile],
                check=True, capture_output=True,
            )
        except (subprocess.CalledProcessError, FileNotFoundError):
            pass  # power-profiles-daemon missing; EC shift mode still applies
        from .ec import ShiftMode
        self.ec.shift_mode = ShiftMode(self.PROFILE_MAP[profile])
        return True

    def get_power_profile(self) -> str:
        try:
            result = subprocess.run(
                ["powerprofilesctl", "get"],
                capture_output=True, text=True, check=True,
            )
            return result.stdout.strip()
        except Exception:
            reverse = {v: k for k, v in self.PROFILE_MAP.items()}
            return reverse.get(self.ec.shift_mode.value, "balanced")

    @property
    def is_charging(self) -> bool:
        return self.get_battery_info().status == "Charging"

    @property
    def time_to_full(self) -> Optional[int]:
        """Minutes to full charge, or None if not discharging current draw is usable."""
        info = self.get_battery_info()
        remaining = info.capacity_full_mah - info.capacity_now_mah
        rate = abs(info.current_ma)
        if info.status != "Charging" or rate <= 0 or remaining <= 0:
            return None
        return int(remaining / rate * 60)

    @property
    def time_to_empty(self) -> Optional[int]:
        info = self.get_battery_info()
        rate = abs(info.current_ma)
        if info.status != "Discharging" or rate <= 0:
            return None
        return int(info.capacity_now_mah / rate * 60)
