"""
Thermal management for MSI laptops via msi-ec.

msi-ec does NOT expose per-point fan curve programming on this
hardware — only fan_mode (auto/silent/advanced) plus cooler_boost
on/off. Anything claiming to set an arbitrary curve is fiction.

This module therefore implements an honest governor instead: poll
temperatures, and step fan_mode / cooler_boost across configurable
thresholds with hysteresis.
"""

import time
import threading
from typing import Optional, Callable, Dict, Any
from .ec import MSIECController, FanMode, ShiftMode

# (enter_temp, exit_temp) per state, checked from hottest to coolest.
DEFAULT_POLICY = {
    "cooler_boost_on": 85,   # °C — enter cooler boost at/above this
    "cooler_boost_off": 78,  # °C — leave cooler boost below this
    "advanced_on": 75,       # °C — switch to advanced fan mode at/above
    "advanced_off": 68,      # °C — back to auto below this
    "silent_max": 55,        # °C — drop to silent below this when enabled
}

# Cooling floor per EC shift mode, matching MSI's own semantics:
# eco = quietest, comfort = balanced, turbo = max cooling. Without this,
# the temperature bands alone would drop the fans to silent/auto mid-game
# whenever the load (and temp) dips for a minute — e.g. in a CS2 menu.
STATE_ORDER = ["silent", "auto", "advanced", "boost"]
FLOOR_BY_SHIFT = {
    ShiftMode.ECO: "silent",
    ShiftMode.COMFORT: "auto",
    ShiftMode.TURBO: "boost",
}


class ThermalGovernor:
    """Threshold-based fan governor with hysteresis.

    States, hot to cold:
        temp >= cooler_boost_on  -> cooler_boost on  (any fan_mode)
        temp >= advanced_on      -> fan_mode = advanced, boost off
        temp >= silent_max       -> fan_mode = auto,     boost off
        temp <  silent_max       -> fan_mode = silent,   boost off   (only if quiet_when_cool)
    Bands are chosen with enter/exit hysteresis so the EC is not
    hammered at a boundary.
    """

    def __init__(self, ec: Optional[MSIECController] = None,
                 policy: Optional[Dict[str, int]] = None,
                 quiet_when_cool: bool = True,
                 interval: float = 5.0):
        self.ec = ec or MSIECController()
        self.policy = dict(DEFAULT_POLICY)
        if policy:
            self.policy.update(policy)
        unknown = set(self.policy) - set(DEFAULT_POLICY)
        if unknown:
            raise ValueError(f"unknown policy keys: {', '.join(sorted(unknown))}")
        p = self.policy
        if not (p["silent_max"] <= p["advanced_off"] <= p["advanced_on"]
                <= p["cooler_boost_off"] <= p["cooler_boost_on"]):
            raise ValueError(
                "policy bands must satisfy silent_max <= advanced_off <= advanced_on "
                f"<= cooler_boost_off <= cooler_boost_on, got {p}")
        self.quiet_when_cool = quiet_when_cool
        self.interval = interval
        self._stop = threading.Event()
        # (fan_mode, cooler_boost) as of our last write. None = adopt the
        # current EC state as baseline on the first run. If the live state
        # ever differs from this, someone else (Fn+arrow hotkey, CLI, GUI)
        # changed it by hand — we stand by instead of fighting them.
        self._last_applied: Optional[tuple] = None

    def _peak_temp(self) -> int:
        """Hottest of CPU and GPU — the GPU often leads on this hardware."""
        t = self.ec.cpu_temp
        gpu = getattr(self.ec, "gpu_temp", None)
        return max(t, gpu) if gpu is not None else t

    def _target_state(self, temp: int) -> str:
        p = self.policy
        currently_boost = self.ec.cooler_boost
        current_mode = self.ec.fan_mode

        # Cooler boost: enter at cooler_boost_on, leave at cooler_boost_off
        if currently_boost:
            if temp >= p["cooler_boost_off"]:
                target = "boost"
            else:
                target = None
        elif temp >= p["cooler_boost_on"]:
            target = "boost"
        else:
            target = None

        if target is None:
            # Advanced fan mode: enter at advanced_on, leave at advanced_off
            if current_mode == FanMode.ADVANCED:
                if temp >= p["advanced_off"]:
                    target = "advanced"
            elif temp >= p["advanced_on"]:
                target = "advanced"

        if target is None:
            if temp >= p["silent_max"] or not self.quiet_when_cool:
                target = "auto"
            else:
                target = "silent"

        # Shift-mode floor: turbo never drops below boost, comfort never
        # below auto. Otherwise a temp dip mid-game would silence the fans.
        floor = FLOOR_BY_SHIFT.get(self.ec.shift_mode, "silent")
        if STATE_ORDER.index(target) < STATE_ORDER.index(floor):
            return floor
        return target

    def apply_once(self) -> Dict[str, Any]:
        """Evaluate once and apply. Returns a status dict."""
        t = self._peak_temp()
        target = self._target_state(t)

        # Manual-override detection: if the live EC state differs from what
        # this governor last wrote, a human set it (Fn+Up hotkey, CLI, GUI).
        # Stand by below the cooler-boost safety line instead of fighting.
        current = (self.ec.fan_mode, bool(self.ec.cooler_boost))
        if self._last_applied is None:
            self._last_applied = current
        manual_override = current != self._last_applied
        if manual_override and t < self.policy["cooler_boost_on"]:
            return {
                "cpu_temp": self.ec.cpu_temp,
                "gpu_temp": getattr(self.ec, "gpu_temp", None),
                "temp": t,
                "target": "manual",
                "changed": False,
                "manual_override": True,
                "fan_mode": current[0].value,
                "cooler_boost": current[1],
            }

        applied = False
        if target == "boost":
            if not self.ec.cooler_boost:
                self.ec.cooler_boost = True
                applied = True
            if self.ec.fan_mode != FanMode.ADVANCED:
                self.ec.fan_mode = FanMode.ADVANCED
                applied = True
        elif target == "advanced":
            if self.ec.cooler_boost:
                self.ec.cooler_boost = False
                applied = True
            if self.ec.fan_mode != FanMode.ADVANCED:
                self.ec.fan_mode = FanMode.ADVANCED
                applied = True
        elif target == "auto":
            if self.ec.cooler_boost:
                self.ec.cooler_boost = False
                applied = True
            if self.ec.fan_mode != FanMode.AUTO:
                self.ec.fan_mode = FanMode.AUTO
                applied = True
        elif target == "silent":
            if self.ec.cooler_boost:
                self.ec.cooler_boost = False
                applied = True
            if self.ec.fan_mode != FanMode.SILENT:
                self.ec.fan_mode = FanMode.SILENT
                applied = True

        self._last_applied = (self.ec.fan_mode, bool(self.ec.cooler_boost))
        return {
            "cpu_temp": self.ec.cpu_temp,
            "gpu_temp": getattr(self.ec, "gpu_temp", None),
            "temp": t,
            "target": target,
            "changed": applied,
            "manual_override": False,
            "fan_mode": self.ec.fan_mode.value,
            "cooler_boost": self.ec.cooler_boost,
        }

    def run(self, on_update: Optional[Callable[[Dict[str, Any]], None]] = None) -> None:
        """Blocking loop until stop() is called (or KeyboardInterrupt)."""
        self._stop.clear()
        while not self._stop.is_set():
            try:
                status = self.apply_once()
                if on_update:
                    on_update(status)
            except Exception as e:
                if on_update:
                    on_update({"error": str(e)})
            self._stop.wait(self.interval)

    def stop(self) -> None:
        self._stop.set()
