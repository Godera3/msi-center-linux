"""
MSI EC (Embedded Controller) interface via msi-ec kernel module.
Provides low-level access to shift modes, fan modes, temperatures, and battery controls.
"""

import os
import subprocess
from pathlib import Path
from typing import Optional, List, Dict, Any
from dataclasses import dataclass
from enum import Enum


class ShiftMode(Enum):
    """CPU performance shift modes."""
    TURBO = "turbo"
    ECO = "eco"
    COMFORT = "comfort"


class FanMode(Enum):
    """Fan control modes."""
    AUTO = "auto"
    SILENT = "silent"
    ADVANCED = "advanced"


@dataclass
class ThermalData:
    """Temperature and fan speed readings."""
    cpu_temp: int  # Celsius
    cpu_fan_rpm: int
    gpu_temp: int
    gpu_fan_rpm: int


class MSIECController:
    """Interface to MSI Embedded Controller via msi-ec sysfs."""
    
    BASE_PATH = Path("/sys/devices/platform/msi-ec")
    
    def __init__(self):
        if not self.BASE_PATH.exists():
            raise RuntimeError("msi-ec kernel module not loaded or device not found")
        self._verify_interface()
    
    def _verify_interface(self) -> None:
        """Verify required sysfs entries exist."""
        required = [
            "shift_mode",
            "fan_mode",
            "cooler_boost",
            "super_battery",
            "cpu/realtime_temperature",
            "cpu/realtime_fan_speed",
            "gpu/realtime_temperature",
            "gpu/realtime_fan_speed",
        ]
        for entry in required:
            if not (self.BASE_PATH / entry).exists():
                raise RuntimeError(f"Required sysfs entry missing: {entry}")
    
    def _read(self, path: str) -> str:
        """Read a sysfs file."""
        try:
            return (self.BASE_PATH / path).read_text().strip()
        except Exception as e:
            raise RuntimeError(f"Failed to read {path}: {e}")
    
    def _write(self, path: str, value: str) -> None:
        """Write to a sysfs file (requires root)."""
        full_path = self.BASE_PATH / path
        try:
            # Use pkexec for root writes
            subprocess.run(
                ["pkexec", "tee", str(full_path)],
                input=value.encode(),
                check=True,
                capture_output=True
            )
        except subprocess.CalledProcessError as e:
            raise RuntimeError(f"Failed to write {path}: {e.stderr.decode()}")
    
    # Shift Mode (User Scenario) Control
    @property
    def available_shift_modes(self) -> List[ShiftMode]:
        """Get available shift modes."""
        modes = self._read("available_shift_modes").split()
        return [ShiftMode(m) for m in modes]
    
    @property
    def shift_mode(self) -> ShiftMode:
        """Get current shift mode."""
        return ShiftMode(self._read("shift_mode"))
    
    @shift_mode.setter
    def shift_mode(self, mode: ShiftMode) -> None:
        """Set shift mode (requires root)."""
        self._write("shift_mode", mode.value)
    
    # Fan Mode Control
    @property
    def available_fan_modes(self) -> List[FanMode]:
        """Get available fan modes."""
        modes = self._read("available_fan_modes").split()
        return [FanMode(m) for m in modes]
    
    @property
    def fan_mode(self) -> FanMode:
        """Get current fan mode."""
        return FanMode(self._read("fan_mode"))
    
    @fan_mode.setter
    def fan_mode(self, mode: FanMode) -> None:
        """Set fan mode (requires root)."""
        self._write("fan_mode", mode.value)
    
    # Cooler Boost
    @property
    def cooler_boost(self) -> bool:
        """Get cooler boost status."""
        return self._read("cooler_boost") == "on"
    
    @cooler_boost.setter
    def cooler_boost(self, enabled: bool) -> None:
        """Set cooler boost (requires root)."""
        self._write("cooler_boost", "on" if enabled else "off")
    
    # Super Battery (Charge Limit)
    @property
    def super_battery(self) -> bool:
        """Get super battery (charge limit) status."""
        return self._read("super_battery") == "on"
    
    @super_battery.setter
    def super_battery(self, enabled: bool) -> None:
        """Set super battery charge limit (requires root)."""
        self._write("super_battery", "on" if enabled else "off")
    
    # Thermal Monitoring
    def get_thermal_data(self) -> ThermalData:
        """Get current temperatures and fan speeds."""
        return ThermalData(
            cpu_temp=int(self._read("cpu/realtime_temperature")),
            cpu_fan_rpm=int(self._read("cpu/realtime_fan_speed")),
            gpu_temp=int(self._read("gpu/realtime_temperature")),
            gpu_fan_rpm=int(self._read("gpu/realtime_fan_speed")),
        )
    
    @property
    def cpu_temp(self) -> int:
        """CPU temperature in Celsius."""
        return int(self._read("cpu/realtime_temperature"))
    
    @property
    def cpu_fan_rpm(self) -> int:
        """CPU fan speed in RPM."""
        return int(self._read("cpu/realtime_fan_speed"))
    
    @property
    def gpu_temp(self) -> int:
        """GPU temperature in Celsius."""
        return int(self._read("gpu/realtime_temperature"))
    
    @property
    def gpu_fan_rpm(self) -> int:
        """GPU fan speed in RPM."""
        return int(self._read("gpu/realtime_fan_speed"))
    
    # Firmware Info
    @property
    def fw_version(self) -> str:
        """EC firmware version."""
        return self._read("fw_version")
    
    @property
    def fw_release_date(self) -> str:
        """EC firmware release date."""
        return self._read("fw_release_date")
    
    # Fn Key / Webcam / Win Key
    @property
    def fn_key_locked(self) -> bool:
        """Check if Fn key is locked."""
        return self._read("fn_key") == "on"
    
    @fn_key_locked.setter
    def fn_key_locked(self, locked: bool) -> None:
        """Toggle Fn key lock (requires root)."""
        self._write("fn_key", "on" if locked else "off")
    
    @property
    def webcam_enabled(self) -> bool:
        """Check if webcam is enabled."""
        return self._read("webcam") == "on"
    
    @webcam_enabled.setter
    def webcam_enabled(self, enabled: bool) -> None:
        """Toggle webcam (requires root)."""
        self._write("webcam", "on" if enabled else "off")
    
    @property
    def win_key_locked(self) -> bool:
        """Check if Windows key is locked."""
        return self._read("win_key") == "on"
    
    @win_key_locked.setter
    def win_key_locked(self, locked: bool) -> None:
        """Toggle Windows key lock (requires root)."""
        self._write("win_key", "on" if locked else "off")