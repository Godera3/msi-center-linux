"""
Thermal management for MSI laptops via msi-ec.

msi-ec does NOT expose per-point fan curve programming on this
hardware — only fan_mode (auto/silent/advanced) plus cooler_boost
on/off. Anything claiming to set an arbitrary curve is fiction.

This module therefore implements an honest governor instead: poll
temperatures, and step fan_mode / cooler_boost across configurable
thresholds with hysteresis.
"""

import sys
import time
import threading
from pathlib import Path
from typing import Optional, Callable, Dict, Any
from .ec import MSIECController, FanMode

# (enter_temp, exit_temp) per state, checked from hottest to coolest.
DEFAULT_POLICY = {
    "cooler_boost_on": 85,   # °C — enter cooler boost at/above this
    "cooler_boost_off": 78,  # °C — leave cooler boost below this
    "advanced_on": 75,       # °C — switch to advanced fan mode at/above
    "advanced_off": 68,      # °C — back to auto below this
    "silent_max": 55,        # °C — drop to silent below this when enabled
}


# Written by ScenarioManager.apply_scenario (GUI tile click / CLI) so the
# governor — a separate root process — can tell "a human just picked a
# scenario" apart from "these are the values I wrote myself". Comparing
# fan_mode/cooler_boost alone can't: the scenario often sets the exact
# values the governor last applied, and then it would step the fans down
# on the next in-game temperature dip.
MANUAL_STAMP = Path("/tmp/msi-center-linux-manual-stamp")


def touch_manual_stamp() -> None:
    """Stamp MANUAL_STAMP so the governor can tell a manual scenario pick.

    Root-stamp trap: if a root process (e.g. a `scenario --apply-active`
    run via sudo or at boot) ever rewrites this file, it becomes root-owned
    and the user's GUI can no longer overwrite it — every scenario apply
    would then fail to refresh the stamp, and the governor would treat
    scenario clicks as its own writes. Warn on stderr instead of failing
    silently; this module keeps no log file of its own, so stderr is the
    record (journal for root runs, terminal otherwise).
    """
    try:
        MANUAL_STAMP.write_text(str(time.time()))
    except OSError as e:
        print(f"warning: could not update manual-override stamp {MANUAL_STAMP}: {e} "
              f"— a root process may own it; the governor will ignore "
              f"manual scenario picks until the stamp is writable again",
              file=sys.stderr)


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
        # (fan_mode, cooler_boost, shift_mode) as of our last write. None =
        # adopt the current EC state as baseline on the first run. If the
        # live state ever differs from this, someone else (Fn+arrow hotkey,
        # CLI, GUI scenario click) changed it by hand — we stand by instead
        # of fighting them. shift_mode is part of the fingerprint because a
        # scenario click always changes it even when fan values coincide.
        self._last_applied: Optional[tuple] = None
        # wall-clock time of our last EC write; a manual stamp newer than
        # this means a scenario was applied after our last write
        self._last_apply = 0.0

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
                return "boost"
        elif temp >= p["cooler_boost_on"]:
            return "boost"

        # Advanced fan mode: enter at advanced_on, leave at advanced_off
        if current_mode == FanMode.ADVANCED:
            if temp >= p["advanced_off"]:
                return "advanced"
        elif temp >= p["advanced_on"]:
            return "advanced"

        if temp >= p["silent_max"] or not self.quiet_when_cool:
            return "auto"
        return "silent"

    def apply_once(self) -> Dict[str, Any]:
        """Evaluate once and apply. Returns a status dict."""
        t = self._peak_temp()
        target = self._target_state(t)

        # Manual-override detection: if the live EC state differs from what
        # this governor last wrote, a human set it (Fn+Up hotkey, CLI, GUI).
        # A scenario apply also touches MANUAL_STAMP, which covers the case
        # where the scenario sets the exact fan values we last wrote.
        # Stand by below the cooler-boost safety line instead of fighting.
        current = (self.ec.fan_mode, bool(self.ec.cooler_boost), self.ec.shift_mode)
        if self._last_applied is None:
            self._last_applied = current
        manual_override = current != self._last_applied
        try:
            stamp = float(MANUAL_STAMP.read_text().strip())
        except (OSError, ValueError):
            stamp = 0.0
        if stamp > self._last_apply:
            manual_override = True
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

        self._last_applied = (self.ec.fan_mode, bool(self.ec.cooler_boost),
                              self.ec.shift_mode)
        self._last_apply = time.time()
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
