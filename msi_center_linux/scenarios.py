"""
Scenario/profile management — MSI Center "User Scenarios" mapped onto
msi-ec shift modes, fan modes, cooler boost, super battery and the
system power profile.
"""

import json
from pathlib import Path
from typing import Dict, Optional, Any
from dataclasses import dataclass, asdict
from .ec import MSIECController, ShiftMode, FanMode
from .power import PowerController
from .monitor import HardwareMonitor


@dataclass
class ScenarioConfig:
    name: str
    shift_mode: ShiftMode
    fan_mode: FanMode
    cooler_boost: bool
    super_battery: bool
    description: str = ""

    def to_dict(self) -> dict:
        d = asdict(self)
        d["shift_mode"] = self.shift_mode.value
        d["fan_mode"] = self.fan_mode.value
        return d

    @classmethod
    def from_dict(cls, data: dict) -> "ScenarioConfig":
        data = data.copy()
        data.pop("fan_curve", None)      # legacy key, curves are gone
        data.pop("charge_limit", None)   # super_battery covers the 80% limit
        known = {f.name for f in cls.__dataclass_fields__.values()}
        data = {k: v for k, v in data.items() if k in known}  # ignore unknown keys
        data["shift_mode"] = ShiftMode(data["shift_mode"])
        data["fan_mode"] = FanMode(data["fan_mode"])
        return cls(**data)


DEFAULT_SCENARIOS = {
    "extreme_performance": ScenarioConfig(
        name="Extreme Performance",
        shift_mode=ShiftMode.TURBO,
        fan_mode=FanMode.ADVANCED,
        cooler_boost=True,
        super_battery=False,
        description="Maximum performance for gaming and heavy workloads",
    ),
    "balanced": ScenarioConfig(
        name="Balanced",
        shift_mode=ShiftMode.COMFORT,
        fan_mode=FanMode.AUTO,
        cooler_boost=False,
        super_battery=False,
        description="Balanced performance and acoustics for daily use",
    ),
    "silent": ScenarioConfig(
        name="Silent",
        shift_mode=ShiftMode.ECO,
        fan_mode=FanMode.SILENT,
        cooler_boost=False,
        super_battery=False,
        description="Minimum noise for quiet environments",
    ),
    "super_battery": ScenarioConfig(
        name="Super Battery",
        shift_mode=ShiftMode.ECO,
        fan_mode=FanMode.SILENT,
        cooler_boost=False,
        super_battery=True,
        description="80% charge limit to maximize battery lifespan",
    ),
}

PROFILE_BY_SHIFT = {
    ShiftMode.TURBO: "performance",
    ShiftMode.COMFORT: "balanced",
    ShiftMode.ECO: "power-saver",
}


class ScenarioManager:
    """Manages user scenarios and applies them to the system."""

    CONFIG_DIR = Path.home() / ".config" / "msi-center-linux"
    SCENARIOS_FILE = CONFIG_DIR / "scenarios.json"
    ACTIVE_FILE = CONFIG_DIR / "active_scenario"

    def __init__(self,
                 ec: Optional[MSIECController] = None,
                 power_ctrl: Optional[PowerController] = None,
                 monitor: Optional[HardwareMonitor] = None):
        self.ec = ec or MSIECController()
        self.power_ctrl = power_ctrl or PowerController(self.ec)
        self.monitor = monitor or HardwareMonitor(self.ec, self.power_ctrl)
        self._scenarios: Dict[str, ScenarioConfig] = {}
        self._active: Optional[str] = None
        self._load_scenarios()

    def _load_scenarios(self) -> None:
        self._scenarios = DEFAULT_SCENARIOS.copy()
        self._load_errors: list = []
        if self.SCENARIOS_FILE.exists():
            try:
                with open(self.SCENARIOS_FILE) as f:
                    data = json.load(f)
            except Exception as e:
                self._load_errors.append(f"scenarios.json unreadable: {e}")
                data = {}
            # One malformed entry must not drop every custom scenario.
            for sc_data in data.get("scenarios", []):
                try:
                    sc = ScenarioConfig.from_dict(sc_data)
                    self._scenarios[sc.name.lower().replace(" ", "_")] = sc
                except Exception as e:
                    self._load_errors.append(f"skipped scenario entry: {e}")
            self._active = data.get("active")
        if self.ACTIVE_FILE.exists():
            try:
                self._active = self.ACTIVE_FILE.read_text().strip()
            except Exception:
                pass

    def _save_scenarios(self) -> None:
        self.CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        # Persist every scenario that is not a stock default, including
        # user overrides of a default scenario (config differs).
        custom = [s for key, s in self._scenarios.items()
                  if key not in DEFAULT_SCENARIOS
                  or s.to_dict() != DEFAULT_SCENARIOS[key].to_dict()]
        data = {
            "scenarios": [s.to_dict() for s in custom],
            "active": self._active,
        }
        with open(self.SCENARIOS_FILE, "w") as f:
            json.dump(data, f, indent=2)
        if self._active:
            self.ACTIVE_FILE.write_text(self._active)
        else:
            # remove_scenario() clears _active; a stale file here would be
            # re-imported by _load_scenarios on the next start and make
            # apply_active fail with "scenario not found".
            self.ACTIVE_FILE.unlink(missing_ok=True)

    @property
    def scenarios(self) -> Dict[str, ScenarioConfig]:
        return self._scenarios.copy()

    @property
    def active_scenario(self) -> Optional[ScenarioConfig]:
        if self._active and self._active in self._scenarios:
            return self._scenarios[self._active]
        return None

    def get_scenario(self, name: str) -> Optional[ScenarioConfig]:
        return self._scenarios.get(name.lower().replace(" ", "_"))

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

    def apply_scenario(self, name: str) -> Dict[str, Any]:
        """Apply a scenario. Returns {"ok": bool, "steps": {...}, "error": str|None}."""
        scenario = self.get_scenario(name)
        if not scenario:
            return {"ok": False, "steps": {}, "error": f"scenario not found: {name}"}

        steps: Dict[str, str] = {}
        ok = True

        def step(name_: str, fn):
            nonlocal ok
            try:
                fn()
                steps[name_] = "ok"
            except Exception as e:
                steps[name_] = f"failed: {e}"
                ok = False

        step("shift_mode", lambda: setattr(self.ec, "shift_mode", scenario.shift_mode))
        step("fan_mode", lambda: setattr(self.ec, "fan_mode", scenario.fan_mode))
        step("cooler_boost", lambda: setattr(self.ec, "cooler_boost", scenario.cooler_boost))
        step("super_battery", lambda: setattr(self.ec, "super_battery", scenario.super_battery))
        step("power_profile", lambda: self.power_ctrl.set_power_profile(
            PROFILE_BY_SHIFT[scenario.shift_mode]))

        if ok:
            self._active = name.lower().replace(" ", "_")
            try:
                self._save_scenarios()
            except Exception as e:
                steps["persist"] = f"failed: {e}"
            # Tell the root governor service (separate process) that a human
            # just picked a scenario, so it stands by instead of stepping the
            # fans down on the next in-game temperature dip.
            from .fan import touch_manual_stamp
            touch_manual_stamp()

        return {"ok": ok, "steps": steps, "error": None if ok else "one or more steps failed"}

    def apply_active(self) -> Dict[str, Any]:
        if self._active:
            return self.apply_scenario(self._active)
        return {"ok": False, "steps": {}, "error": "no active scenario"}

    def detect_current_scenario(self) -> Optional[str]:
        # super_battery is firmware-controlled and cannot be reliably set by
        # software on this hardware, so it's excluded from scenario detection
        # entirely. Detection matches on shift_mode, fan_mode, and cooler_boost
        # only. When multiple scenarios share those settings (e.g., Silent and
        # Super Battery both use eco/silent/off), the first one in iteration
        # order wins — this is intentional to avoid false "manual override"
        # warnings when the firmware overrides the super_battery write.
        current_shift = self.ec.shift_mode
        current_fan = self.ec.fan_mode
        current_cooler = self.ec.cooler_boost
        for key, sc in self._scenarios.items():
            if (sc.shift_mode == current_shift and sc.fan_mode == current_fan
                    and sc.cooler_boost == current_cooler):
                return key
        return None

    def get_status(self) -> Dict[str, Any]:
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
            "power_profile": self.power_ctrl.get_power_profile(),
        }


def create_default_manager() -> ScenarioManager:
    ec = MSIECController()
    power_ctrl = PowerController(ec)
    monitor = HardwareMonitor(ec, power_ctrl)
    return ScenarioManager(ec, power_ctrl, monitor)
