"""
Power and battery management for MSI laptops.
Provides charge limit control, battery status, and power profile integration.
"""

import subprocess
from pathlib import Path
from typing import Optional, Dict, Any
from dataclasses import dataclass
from .ec import MSIECController


@dataclass
class BatteryInfo:
    """Battery status information."""
    capacity_percent: int
    capacity_now: int      # mWh
    capacity_full: int     # mWh
    capacity_design: int   # mWh
    voltage: int           # mV
    current: int           # mA (negative = discharging)
    status: str            # Charging, Discharging, Full, Unknown
    technology: str
    cycle_count: int
    health_percent: float  # capacity_full / capacity_design * 100


class PowerController:
    """Manages battery charging limits and power profiles."""
    
    BATTERY_PATH = Path("/sys/class/power_supply/BAT1")
    
    def __init__(self, ec: Optional[MSIECController] = None):
        self.ec = ec or MSIECController()
        if not self.BATTERY_PATH.exists():
            raise RuntimeError("Battery BAT1 not found")
    
    def _read_battery(self, attr: str) -> str:
        """Read a battery sysfs attribute."""
        try:
            return (self.BATTERY_PATH / attr).read_text().strip()
        except Exception as e:
            raise RuntimeError(f"Failed to read battery {attr}: {e}")
    
    def get_battery_info(self) -> BatteryInfo:
        """Get comprehensive battery information."""
        try:
            cap_now = int(self._read_battery("energy_now"))
            cap_full = int(self._read_battery("energy_full"))
            cap_design = int(self._read_battery("energy_full_design"))
            voltage = int(self._read_battery("voltage_now"))
            current = int(self._read_battery("current_now"))
            status = self._read_battery("status")
            tech = self._read_battery("technology")
            cycles = int(self._read_battery("cycle_count")) if (self.BATTERY_PATH / "cycle_count").exists() else 0
        except Exception:
            # Fallback for different attribute names
            cap_now = int(self._read_battery("charge_now")) if (self.BATTERY_PATH / "charge_now").exists() else 0
            cap_full = int(self._read_battery("charge_full")) if (self.BATTERY_PATH / "charge_full").exists() else 0
            cap_design = int(self._read_battery("charge_full_design")) if (self.BATTERY_PATH / "charge_full_design").exists() else 0
            voltage = int(self._read_battery("voltage_now")) if (self.BATTERY_PATH / "voltage_now").exists() else 0
            current = int(self._read_battery("current_now")) if (self.BATTERY_PATH / "current_now").exists() else 0
            status = self._read_battery("status")
            tech = self._read_battery("technology") if (self.BATTERY_PATH / "technology").exists() else "Li-ion"
            cycles = int(self._read_battery("cycle_count")) if (self.BATTERY_PATH / "cycle_count").exists() else 0
        
        capacity_pct = int(cap_now * 100 / cap_full) if cap_full > 0 else 0
        health_pct = (cap_full / cap_design * 100) if cap_design > 0 else 100.0
        
        return BatteryInfo(
            capacity_percent=capacity_pct,
            capacity_now=cap_now // 1000,      # Convert µWh to mWh
            capacity_full=cap_full // 1000,
            capacity_design=cap_design // 1000,
            voltage=voltage // 1000,           # Convert µV to mV
            current=current // 1000,           # Convert µA to mA
            status=status,
            technology=tech,
            cycle_count=cycles,
            health_percent=health_pct,
        )
    
    # Charge Limit (Super Battery) via msi-ec
    @property
    def charge_limit_enabled(self) -> bool:
        """Check if charge limit is active (80% limit)."""
        return self.ec.super_battery
    
    @charge_limit_enabled.setter
    def charge_limit_enabled(self, enabled: bool) -> None:
        """Enable/disable 80% charge limit (requires root)."""
        self.ec.super_battery = enabled
    
    def set_charge_threshold(self, start: int, stop: int) -> bool:
        """
        Set battery charge thresholds via TLP or native kernel interface.
        Note: msi-ec only supports 80% limit (super_battery).
        For custom thresholds, TLP or direct kernel write is needed.
        """
        # Try TLP first
        try:
            subprocess.run(
                ["pkexec", "tlp", "setcharge", f"{start} {stop}", "BAT1"],
                check=True, capture_output=True
            )
            return True
        except (subprocess.CalledProcessError, FileNotFoundError):
            pass
        
        # Try direct kernel write (requires kernel support)
        try:
            for attr, val in [("charge_control_start_threshold", str(start)),
                              ("charge_control_end_threshold", str(stop))]:
                path = self.BATTERY_PATH / attr
                if path.exists():
                    subprocess.run(
                        ["pkexec", "tee", str(path)],
                        input=val.encode(),
                        check=True, capture_output=True
                    )
            return True
        except Exception:
            pass
        
        return False
    
    def get_charge_thresholds(self) -> tuple[int, int]:
        """Get current charge start/stop thresholds."""
        try:
            start = int((self.BATTERY_PATH / "charge_control_start_threshold").read_text().strip())
            stop = int((self.BATTERY_PATH / "charge_control_end_threshold").read_text().strip())
            return start, stop
        except Exception:
            # Default MSI values
            return 90, 100
    
    # Power Profile Integration (systemd power-profiles-daemon)
    def set_power_profile(self, profile: str) -> bool:
        """
        Set system power profile.
        Profiles: 'performance', 'balanced', 'power-saver'
        Maps to msi-ec shift modes.
        """
        profile_map = {
            "performance": "turbo",
            "balanced": "comfort",
            "power-saver": "eco",
        }
        if profile not in profile_map:
            return False
        
        # Set via power-profiles-daemon
        try:
            subprocess.run(
                ["powerprofilesctl", "set", profile],
                check=True, capture_output=True
            )
        except (subprocess.CalledProcessError, FileNotFoundError):
            pass  # Continue to set EC directly
        
        # Also set EC shift mode
        from .ec import ShiftMode
        self.ec.shift_mode = ShiftMode(profile_map[profile])
        return True
    
    def get_power_profile(self) -> str:
        """Get current system power profile."""
        try:
            result = subprocess.run(
                ["powerprofilesctl", "get"],
                capture_output=True, text=True, check=True
            )
            return result.stdout.strip()
        except Exception:
            # Fallback to EC shift mode
            shift = self.ec.shift_mode.value
            reverse_map = {"turbo": "performance", "comfort": "balanced", "eco": "power-saver"}
            return reverse_map.get(shift, "balanced")
    
    @property
    def is_charging(self) -> bool:
        """Check if battery is currently charging."""
        return self.get_battery_info().status == "Charging"
    
    @property
    def time_to_full(self) -> Optional[int]:
        """Estimated minutes to full charge (if charging)."""
        info = self.get_battery_info()
        if info.current <= 0:
            return None
        remaining = info.capacity_full - info.capacity_now
        return int(remaining / info.current * 60)
    
    @property
    def time_to_empty(self) -> Optional[int]:
        """Estimated minutes to empty (if discharging)."""
        info = self.get_battery_info()
        if info.current >= 0:
            return None
        return int(info.capacity_now / abs(info.current) * 60)