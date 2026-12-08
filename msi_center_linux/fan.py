"""
Fan curve management for MSI laptops.
Implements custom fan curves using the msi-ec advanced fan mode.
"""

import json
import os
from pathlib import Path
from typing import List, Tuple, Optional
from dataclasses import dataclass, asdict
from .ec import MSIECController, FanMode


@dataclass
class FanCurvePoint:
    """Single point on a fan curve: (temperature, fan_speed_percent)."""
    temp: int      # Celsius
    speed: int     # 0-100 percent
    
    def __post_init__(self):
        if not 0 <= self.temp <= 100:
            raise ValueError(f"Temperature must be 0-100°C, got {self.temp}")
        if not 0 <= self.speed <= 100:
            raise ValueError(f"Fan speed must be 0-100%, got {self.speed}")


@dataclass
class FanCurve:
    """Fan curve definition with multiple points."""
    name: str
    points: List[FanCurvePoint]
    
    def __post_init__(self):
        if len(self.points) < 2:
            raise ValueError("Fan curve requires at least 2 points")
        # Ensure points are sorted by temperature
        self.points.sort(key=lambda p: p.temp)
        # Validate monotonic temperatures
        for i in range(1, len(self.points)):
            if self.points[i].temp <= self.points[i-1].temp:
                raise ValueError("Fan curve temperatures must be strictly increasing")
    
    def get_speed(self, temp: int) -> int:
        """Interpolate fan speed for given temperature."""
        if temp <= self.points[0].temp:
            return self.points[0].speed
        if temp >= self.points[-1].temp:
            return self.points[-1].speed
        
        # Linear interpolation between points
        for i in range(len(self.points) - 1):
            p1, p2 = self.points[i], self.points[i+1]
            if p1.temp <= temp <= p2.temp:
                # Linear interpolation
                ratio = (temp - p1.temp) / (p2.temp - p1.temp)
                return int(p1.speed + ratio * (p2.speed - p1.speed))
        return self.points[-1].speed
    
    def to_dict(self) -> dict:
        return {"name": self.name, "points": [asdict(p) for p in self.points]}
    
    @classmethod
    def from_dict(cls, data: dict) -> "FanCurve":
        return cls(data["name"], [FanCurvePoint(**p) for p in data["points"]])


# Default curves matching MSI Center presets
DEFAULT_CURVES = {
    "silent": FanCurve("Silent", [
        FanCurvePoint(30, 20),
        FanCurvePoint(40, 25),
        FanCurvePoint(50, 30),
        FanCurvePoint(60, 40),
        FanCurvePoint(70, 50),
        FanCurvePoint(80, 65),
        FanCurvePoint(90, 80),
    ]),
    "balanced": FanCurve("Balanced", [
        FanCurvePoint(30, 25),
        FanCurvePoint(40, 35),
        FanCurvePoint(50, 45),
        FanCurvePoint(60, 60),
        FanCurvePoint(70, 75),
        FanCurvePoint(80, 90),
        FanCurvePoint(90, 100),
    ]),
    "performance": FanCurve("Performance", [
        FanCurvePoint(30, 35),
        FanCurvePoint(40, 50),
        FanCurvePoint(50, 65),
        FanCurvePoint(60, 80),
        FanCurvePoint(70, 90),
        FanCurvePoint(80, 100),
        FanCurvePoint(90, 100),
    ]),
    "cooler_boost": FanCurve("Cooler Boost", [
        FanCurvePoint(30, 60),
        FanCurvePoint(40, 75),
        FanCurvePoint(50, 90),
        FanCurvePoint(60, 100),
        FanCurvePoint(70, 100),
        FanCurvePoint(80, 100),
        FanCurvePoint(90, 100),
    ]),
}


class FanController:
    """Manages fan curves and automatic fan control."""
    
    CONFIG_DIR = Path.home() / ".config" / "msi-center-linux"
    CURVES_FILE = CONFIG_DIR / "fan_curves.json"
    
    def __init__(self, ec: Optional[MSIECController] = None):
        self.ec = ec or MSIECController()
        self._curves: dict[str, FanCurve] = {}
        self._active_curve: Optional[str] = None
        self._running = False
        self._load_curves()
    
    def _load_curves(self) -> None:
        """Load custom curves from config file."""
        self._curves = DEFAULT_CURVES.copy()
        if self.CURVES_FILE.exists():
            try:
                with open(self.CURVES_FILE) as f:
                    data = json.load(f)
                for curve_data in data.get("curves", []):
                    curve = FanCurve.from_dict(curve_data)
                    self._curves[curve.name.lower()] = curve
                self._active_curve = data.get("active")
            except Exception:
                pass  # Fall back to defaults
    
    def _save_curves(self) -> None:
        """Save custom curves to config file."""
        self.CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        data = {
            "curves": [c.to_dict() for c in self._curves.values() 
                       if c.name.lower() not in DEFAULT_CURVES],
            "active": self._active_curve,
        }
        with open(self.CURVES_FILE, "w") as f:
            json.dump(data, f, indent=2)
    
    @property
    def curves(self) -> dict[str, FanCurve]:
        """Get all available fan curves."""
        return self._curves.copy()
    
    def add_curve(self, curve: FanCurve) -> None:
        """Add or update a custom fan curve."""
        self._curves[curve.name.lower()] = curve
        self._save_curves()
    
    def remove_curve(self, name: str) -> bool:
        """Remove a custom curve (not defaults)."""
        key = name.lower()
        if key in DEFAULT_CURVES:
            return False
        if key in self._curves:
            del self._curves[key]
            if self._active_curve == key:
                self._active_curve = None
            self._save_curves()
            return True
        return False
    
    def set_active_curve(self, name: str) -> bool:
        """Set the active fan curve for automatic control."""
        key = name.lower()
        if key not in self._curves:
            return False
        self._active_curve = key
        self._save_curves()
        return True
    
    @property
    def active_curve(self) -> Optional[FanCurve]:
        """Get the currently active curve."""
        if self._active_curve and self._active_curve in self._curves:
            return self._curves[self._active_curve]
        return None
    
    def apply_curve(self, curve: FanCurve, temp: Optional[int] = None) -> int:
        """Apply a curve point for current temperature (requires root via ec)."""
        if temp is None:
            temp = self.ec.cpu_temp
        speed = curve.get_speed(temp)
        # Note: msi-ec doesn't expose direct fan speed control in advanced mode
        # This would require writing to the EC directly via HID or a kernel interface
        # For now, we return the target speed; actual implementation needs EC cmd
        return speed
    
    def get_target_speed(self, temp: Optional[int] = None) -> int:
        """Get target fan speed for current temperature using active curve."""
        curve = self.active_curve or DEFAULT_CURVES["balanced"]
        return self.apply_curve(curve, temp)


class AdvancedFanController:
    """
    Advanced fan control using msi-ec 'advanced' mode.
    Note: The msi-ec kernel module currently only exposes mode selection,
    not per-point curve programming. Full curve support requires:
    1. Kernel module enhancement, OR
    2. Direct EC command via HID (reverse-engineered from MSI Center)
    """
    
    def __init__(self, ec: Optional[MSIECController] = None):
        self.ec = ec or MSIECController()
        self._curves = DEFAULT_CURVES.copy()
    
    def enable_advanced_mode(self) -> None:
        """Switch to advanced fan mode for manual control."""
        self.ec.fan_mode = FanMode.ADVANCED
    
    def disable_advanced_mode(self) -> None:
        """Return to automatic fan mode."""
        self.ec.fan_mode = FanMode.AUTO
    
    @property
    def is_advanced_mode(self) -> bool:
        return self.ec.fan_mode == FanMode.ADVANCED