"""
Scenario/Profile management for MSI Center Linux.
Maps MSI Center's User Scenarios to Linux power profiles and EC settings.
"""

import json
from pathlib import Path
from typing import Dict, List, Optional, Any
from dataclasses import dataclass, asdict
from enum import Enum
from .ec import MSIECController, ShiftMode, FanMode
from .fan import FanController, FanCurve, DEFAULT_CURVES
from .power import PowerController
from .monitor import HardwareMonitor


class ScenarioName(Enum):
    """MSI Center User Scenario names."""
    EXTREME_PERFORMANCE = "Extreme Performance"
    BALANCED = "Balanced"
    SILENT = "Silent"
    SUPER_BATTERY = "Super Battery"
    CUSTOM = "Custom"


@dataclass
class ScenarioConfig:
    """Complete configuration for a user scenario."""
    name: str
    shift_mode: ShiftMode
    fan_mode: FanMode
    cooler_boost: bool
    super_battery: bool
    fan_curve: Optional[str] = None  # Name of fan curve to use
    charge_limit: Optional[int] = None  # Custom charge limit %
    description: str = ""
    
    def to_dict(self) -> dict:
        d = asdict(self)
        d["shift_mode"] = self.shift_mode.value
        d["fan_mode"] = self.fan_mode.value
        return d
    
    @classmethod
    def from_dict(cls, data: dict) -> "ScenarioConfig":
        data = data.copy()
        data["shift_mode"] = ShiftMode(data["shift_mode"])
        data["fan_mode"] = FanMode(data["fan_mode"])
        return cls(**data)


# Default scenarios matching MSI Center
DEFAULT_SCENARIOS = {
    "extreme_performance": ScenarioConfig(
        name="Extreme Performance",
        shift_mode=ShiftMode.TURBO,
        fan_mode=FanMode.ADVANCED,
        cooler_boost=True,
        super_battery=False,
        fan_curve="cooler_boost",
        description="Maximum performance for gaming and heavy workloads",
    ),
    "balanced": ScenarioConfig(
        name="Balanced",
        shift_mode=ShiftMode.COMFORT,
        fan_mode=FanMode.AUTO,
        cooler_boost=False,
        super_battery=False,
        fan_curve="balanced",
        description="Balanced performance and acoustics for daily use",
    ),
    "silent": ScenarioConfig(
        name="Silent",
        shift_mode=ShiftMode.ECO,
        fan_mode=FanMode.SILENT,
        cooler_boost=False,
        super_battery=False,
        fan_curve="silent",
        description="Minimum noise for quiet environments",
    ),
    "super_battery": ScenarioConfig(
        name="Super Battery",
        shift_mode=ShiftMode.ECO,
        fan_mode=FanMode.SILENT,
        cooler_boost=False,
        super_battery=True,
        fan_curve="silent",
        charge_limit=80,
        description="Maximize battery lifespan with 80% charge limit",
    ),
}


class ScenarioManager:
    """Manages user scenarios and applies them to the system."""
    
    CONFIG_DIR = Path.home() / ".config" / "msi-center-linux"
    SCENARIOS_FILE = CONFIG_DIR / "scenarios.json"
    ACTIVE_FILE = CONFIG_DIR / "active_scenario"
    
    def __init__(self, 
                 ec: Optional[MSIECController] = None,
                 fan_ctrl: Optional[FanController] = None,
                 power_ctrl: Optional[PowerController] = None,
                 monitor: Optional[HardwareMonitor] = None):
        self.ec = ec or MSIECController()
        self.fan_ctrl = fan_ctrl or FanController(self.ec)
        self.power_ctrl = power_ctrl or PowerController(self.ec)
        self.monitor = monitor or HardwareMonitor(self.ec, self.power_ctrl)
        
        self._scenarios: Dict[str, ScenarioConfig] = {}
        self._active: Optional[str] = None
        self._load_scenarios()
    
    def _load_scenarios(self) -> None:
        """Load scenarios from config file."""
        self._scenarios = DEFAULT_SCENARIOS.copy()
        
        if self.SCENARIOS_FILE.exists():
            try:
                with open(self.SCENARIOS_FILE) as f:
                    data = json.load(f)
                for sc_data in data.get("scenarios", []):
                    sc = ScenarioConfig.from_dict(sc_data)
                    self._scenarios[sc.name.lower().replace(" ", "_")] = sc
                self._active = data.get("active")
            except Exception:
                pass
        
        if self.ACTIVE_FILE.exists():
            try:
                self._active = self.ACTIVE_FILE.read_text().strip()
            except Exception:
                pass
    
    def _save_scenarios(self) -> None:
        """Save custom scenarios to config file."""
        self.CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        custom = [s for s in self._scenarios.values() 
                  if s.name.lower().replace(" ", "_") not in DEFAULT_SCENARIOS]
        data = {
            "scenarios": [s.to_dict() for s in custom],
            "active": self._active,
        }
        with open(self.SCENARIOS_FILE, "w") as f:
            json.dump(data, f, indent=2)
        
        if self._active:
            self.ACTIVE_FILE.write_text(self._active)
    
    @property
    def scenarios(self) -> Dict[str, ScenarioConfig]:
        return self._scenarios.copy()
    
    @property
    def active_scenario(self) -> Optional[ScenarioConfig]:
        if self._active and self._active in self._scenarios:
            return self._scenarios[self._active]
        return None
    
    def get_scenario(self, name: str) -> Optional[ScenarioConfig]:
        key = name.lower().replace(" ", "_")
        return self._scenarios.get(key)
    
    def add_scenario(self, scenario: ScenarioConfig) -> None:
        key = scenario.name.lower().replace(" ", "_")
        self._scenarios[key] = scenario
        self._save_scenarios()
    
    def remove_scenario(self, name: str) -> bool:
        key = name.lower().replace(" ", "_")
        if key in DEFAULT_SCENARIOS:
            return False
        if key in self._scenarios:
            del self._scenarios[key]
            if self._active == key:
                self._active = None
            self._save_scenarios()
            return True
        return False
    
    def apply_scenario(self, name: str) -> bool:
        """Apply a scenario to the system."""
        scenario = self.get_scenario(name)
        if not scenario:
            return False
        
        # Apply EC settings
        self.ec.shift_mode = scenario.shift_mode
        self.ec.fan_mode = scenario.fan_mode
        self.ec.cooler_boost = scenario.cooler_boost
        self.ec.super_battery = scenario.super_battery
        
        # Apply fan curve
        if scenario.fan_curve:
            self.fan_ctrl.set_active_curve(scenario.fan_curve)
        
        # Apply charge limit
        if scenario.charge_limit:
            self.power_ctrl.set_charge_threshold(90, scenario.charge_limit)
        elif scenario.super_battery:
            self.power_ctrl.charge_limit_enabled = True
        else:
            self.power_ctrl.charge_limit_enabled = False
        
        # Apply system power profile
        profile_map = {
            ShiftMode.TURBO: "performance",
            ShiftMode.COMFORT: "balanced",
            ShiftMode.ECO: "power-saver",
        }
        self.power_ctrl.set_power_profile(profile_map[scenario.shift_mode])
        
        # Update active
        self._active = name.lower().replace(" ", "_")
        self._save_scenarios()
        return True
    
    def apply_active(self) -> bool:
        """Re-apply the currently active scenario."""
        if self._active:
            return self.apply_scenario(self._active)
        return False
    
    def detect_current_scenario(self) -> Optional[str]:
        """Detect which scenario matches current system state."""
        current_shift = self.ec.shift_mode
        current_fan = self.ec.fan_mode
        current_cooler = self.ec.cooler_boost
        current_super = self.ec.super_battery
        
        for key, sc in self._scenarios.items():
            if (sc.shift_mode == current_shift and
                sc.fan_mode == current_fan and
                sc.cooler_boost == current_cooler and
                sc.super_battery == current_super):
                return key
        return None
    
    def get_status(self) -> Dict[str, Any]:
        """Get complete status for UI display."""
        active = self.active_scenario
        detected = self.detect_current_scenario()
        
        return {
            "active": active.name if active else None,
            "active_key": self._active,
            "detected": detected,
            "matches": detected == self._active,
            "scenarios": {k: v.to_dict() for k, v in self._scenarios.items()},
            "ec": {
                "shift_mode": self.ec.shift_mode.value,
                "fan_mode": self.ec.fan_mode.value,
                "cooler_boost": self.ec.cooler_boost,
                "super_battery": self.ec.super_battery,
            },
            "fan_curve": self.fan_ctrl.active_curve.name if self.fan_ctrl.active_curve else None,
            "power_profile": self.power_ctrl.get_power_profile(),
        }


def create_default_manager() -> ScenarioManager:
    """Create a fully initialized ScenarioManager with all sub-components."""
    ec = MSIECController()
    fan_ctrl = FanController(ec)
    power_ctrl = PowerController(ec)
    monitor = HardwareMonitor(ec, power_ctrl)
    return ScenarioManager(ec, fan_ctrl, power_ctrl, monitor)