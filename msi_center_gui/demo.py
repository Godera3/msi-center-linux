"""Demo backend for `msi-center-gui --demo` (no hardware, no root, no EC).

`install()` registers fake `msi_center_linux.*` modules in `sys.modules`
*before* any page is imported, so the pages run completely unmodified against
plausible, time-varying data. The fakes mirror only the API surface the GUI
actually consumes; they never touch the real backend, /sys, pkexec or journalctl.

`configure(frozen=True)` pins every sensor to one deterministic, good-looking
operating point (used by `--screenshot`), and `history()` supplies a matching
back-filled trace for the Dashboard strip chart.
"""

from __future__ import annotations

import enum
import math
import sys
import threading
import time
import types
from types import SimpleNamespace

_ACTIVE = False
_FROZEN = False
_T0 = time.monotonic()
_LOCK = threading.RLock()


def active() -> bool:
    return _ACTIVE


def configure(frozen: bool = False):
    global _FROZEN
    _FROZEN = bool(frozen)


def _wave_t() -> float:
    return time.monotonic() - _T0


def _ss(e0, e1, x):
    t = max(0.0, min(1.0, (x - e0) / (e1 - e0)))
    return t * t * (3 - 2 * t)


# ═════════════════════════════ simulated machine ═════════════════════════════


class _FanMode(enum.Enum):
    AUTO = "auto"
    SILENT = "silent"
    ADVANCED = "advanced"


class _State:
    def __init__(self):
        self.fan_mode = _FanMode.AUTO
        self.cooler_boost = False
        self.webcam = True
        self.fn_win_swapped = False
        self.shift_mode = "comfort"
        self.super_battery = False
        self.active_scenario = "balanced"
        self.kb_level = 2
        self.charge_start, self.charge_stop = 70, 80
        self.charge_limit = True
        self.power_profile = "balanced"
        self.brightness = 72
        self.arrangement = "extended"
        self.mode_current = {"eDP-1": ("1920x1080", 144.0), "HDMI-1": ("2560x1440", 60.0)}
        self.ddc_brightness = 60
        self.curve = [(40.0, 0.0), (50.0, 12.0), (60.0, 28.0), (70.0, 48.0), (80.0, 72.0), (90.0, 100.0)]


S = _State()


def _load() -> float:
    if _FROZEN:
        return 0.62
    t = _wave_t()
    return max(0.05, min(1.0, 0.5 + 0.3 * math.sin(t / 23.0) + 0.13 * math.sin(t / 5.1) + 0.07 * math.sin(t / 1.7)))


def cpu_temp() -> int:
    if _FROZEN:
        base = 66.0
    else:
        base = 41.0 + 36.0 * _load() ** 1.15
    if S.cooler_boost:
        base -= 9.0
    elif S.fan_mode is _FanMode.ADVANCED:
        base -= 3.0
    elif S.fan_mode is _FanMode.SILENT:
        base += 4.0
    if S.shift_mode == "eco":
        base -= 7.0
    elif S.shift_mode == "turbo":
        base += 5.0
    return int(round(max(34.0, min(96.0, base))))


def gpu_temp() -> int:
    base = 51.0 if _FROZEN else 38.0 + 24.0 * _load() ** 1.4
    if S.cooler_boost:
        base -= 6.0
    return int(round(base))


def fan_rpm() -> int:
    if S.cooler_boost:
        return 5850
    t = cpu_temp()
    rpm = max(0.0, 800.0 + (t - 45.0) * 115.0) if t >= 45 else 0.0
    if S.fan_mode is _FanMode.SILENT:
        rpm *= 0.62
    elif S.fan_mode is _FanMode.ADVANCED:
        rpm *= 1.12
    return int(min(6000, rpm))


def history(seconds: float = 200.0, step: float = 1.5):
    """Back-filled trace ending at the frozen operating point:
    [(age_seconds, {cpu, gpu, fan, power})] oldest first."""
    out = []
    n = int(seconds / step)
    for i in range(n, -1, -1):
        a = i * step
        cpu = 66.0 - 17.0 * _ss(8, 95, a) + 2.6 * math.sin(a / 9.3) + 1.4 * math.sin(a / 3.1)
        gpu = 51.0 - 7.0 * _ss(20, 110, a) + 1.5 * math.sin(a / 13.0)
        fan = max(0.0, 800.0 + (cpu - 45.0) * 115.0) if cpu >= 45 else 0.0
        power = 12.0 + (cpu - 45.0) * 1.4 + 1.2 * math.sin(a / 2.3)
        out.append((a, {"cpu": cpu, "gpu": gpu, "fan": fan, "power": max(6.0, power)}))
    return out


# ═════════════════════════════ fake modules ═════════════════════════════


def _slow(sec=0.35):
    """Stand-in for a pkexec round-trip, so busy states are visible."""
    time.sleep(sec)


def _build_ec():
    m = types.ModuleType("msi_center_linux.ec")
    m.FanMode = _FanMode

    class MSIECController:
        fw_version = "16R6EMS1.109"
        fw_release_date = "2023-05-02"

        @property
        def fan_mode(self):
            return S.fan_mode

        @fan_mode.setter
        def fan_mode(self, v):
            _slow()
            S.fan_mode = v if isinstance(v, _FanMode) else _FanMode(str(v).lower())

        @property
        def cooler_boost(self):
            return S.cooler_boost

        @cooler_boost.setter
        def cooler_boost(self, v):
            _slow(0.5)
            S.cooler_boost = bool(v)

        @property
        def webcam_enabled(self):
            return S.webcam

        @webcam_enabled.setter
        def webcam_enabled(self, v):
            _slow()
            S.webcam = bool(v)

        @property
        def fn_win_swapped(self):
            return S.fn_win_swapped

        def swap_fn_win(self, v):
            _slow()
            S.fn_win_swapped = bool(v)

        @property
        def cpu_temp(self):
            return cpu_temp()

        # optional fan-curve surface (capability-probed by the GUI)
        @property
        def fan_curve(self):
            return list(S.curve)

        def set_fan_curve(self, points):
            _slow(0.6)
            S.curve = [(float(t), float(p)) for t, p in points]
            return (True, f"Fan curve written ({len(S.curve)} points)")

    m.MSIECController = MSIECController
    return m


_SCENARIOS = {
    "extreme_performance": ("Extreme Performance", "Maximum power: turbo shift mode, advanced fan curve, Cooler Boost on demand."),
    "balanced": ("Balanced", "Everyday default: comfort shift mode with automatic fan control."),
    "silent": ("Silent", "Eco shift mode and the quiet fan curve for libraries and late nights."),
    "super_battery": ("Super Battery", "Eco shift mode, 80% charge cap and the lowest power profile."),
}


def _build_scenarios(ec_mod):
    m = types.ModuleType("msi_center_linux.scenarios")
    F = ec_mod.FanMode

    class _Monitor:
        def get_summary(self):
            t, g = cpu_temp(), gpu_temp()
            load = _load()
            cores = [t + d for d in (-2, 0, 1, -1, 2, -3, 0, 1)]
            util = [max(2.0, min(99.0, 100 * load * k)) for k in (1.1, 0.7, 0.9, 0.5, 1.0, 0.8, 0.6, 0.9)]
            bat = _battery()
            return {
                "cpu": {"temp": t, "core_temps": cores, "fan_rpm": fan_rpm(), "utilization": util},
                "gpu": {"temp": g, "nvidia_temp": g, "utilization": int(100 * load * 0.45),
                        "fan_pct": int(min(100, fan_rpm() / 60.0 * 0.62))},
                "battery": {"percent": bat.capacity_percent, "status": bat.status,
                            "health": bat.health_percent, "cycles": bat.cycle_count,
                            "time_to_full": _ttf(), "time_to_empty": _tte()},
                "ec": {"shift_mode": S.shift_mode, "fan_mode": S.fan_mode.value,
                       "cooler_boost": S.cooler_boost, "super_battery": S.super_battery},
            }

    class Scenario:
        def __init__(self, key):
            self.name, self.description = _SCENARIOS[key]

    class Manager:
        def __init__(self):
            self.ec = ec_mod.MSIECController()
            self.scenarios = {k: Scenario(k) for k in _SCENARIOS}
            self.monitor = _Monitor()

        @property
        def _active(self):
            return S.active_scenario

        def get_status(self):
            det = {"turbo": "extreme_performance", "comfort": "balanced", "eco": "silent"}.get(S.shift_mode)
            if S.super_battery:
                det = "super_battery"
            return {"active": S.active_scenario, "detected": det,
                    "matches": S.active_scenario is None or det == S.active_scenario}

        def apply_scenario(self, key):
            _slow(0.7)
            cfg = {
                "extreme_performance": ("turbo", F.ADVANCED, False, False),
                "balanced": ("comfort", F.AUTO, False, False),
                "silent": ("eco", F.SILENT, False, False),
                "super_battery": ("eco", F.AUTO, False, True),
            }[key]
            S.shift_mode, S.fan_mode, S.cooler_boost, S.super_battery = cfg
            S.active_scenario = key
            return {"ok": True, "steps": {"shift_mode": "ok", "fan_mode": "ok", "cooler_boost": "ok",
                                          "super_battery": "ok", "power_profile": "ok"}}

    m.create_default_manager = Manager
    return m


def _build_fan():
    m = types.ModuleType("msi_center_linux.fan")

    class ThermalGovernor:
        def __init__(self, ec, interval=5.0):
            self.ec, self.interval = ec, interval
            self._stop = threading.Event()

        def run(self, on_update=None):
            while not self._stop.is_set():
                t = self.ec.cpu_temp
                if on_update:
                    on_update({"temp": t, "target": "auto" if t < 68 else "advanced"})
                self._stop.wait(min(self.interval, 1.0))

        def stop(self):
            self._stop.set()

    m.ThermalGovernor = ThermalGovernor
    return m


def _battery():
    discharging = True
    pct = 74
    return SimpleNamespace(
        units="charge", capacity_percent=pct, status="Discharging" if discharging else "Charging",
        health_percent=93.4, capacity_full_mah=4310, capacity_design_mah=4614,
        capacity_now_mah=int(4310 * pct / 100), cycle_count=118,
        voltage_mv=15420, current_ma=2900)


def _tte():
    return 103


def _ttf():
    return None


def _build_power():
    m = types.ModuleType("msi_center_linux.power")

    class PowerController:
        def get_charge_thresholds(self):
            return (S.charge_start, S.charge_stop)

        @property
        def charge_limit_enabled(self):
            return S.charge_limit

        @charge_limit_enabled.setter
        def charge_limit_enabled(self, v):
            _slow()
            S.charge_limit = bool(v)
            S.super_battery = bool(v)

        def set_charge_threshold(self, start, stop):
            _slow(0.5)
            S.charge_start, S.charge_stop = int(start), int(stop)
            return (True, f"Charge window set: start {start}%, stop {stop}%")

        def set_power_profile(self, p):
            _slow(0.4)
            S.power_profile = p

        def get_power_profile(self):
            return S.power_profile

        def get_battery_info(self):
            return _battery()

        @property
        def time_to_full(self):
            return _ttf()

        @property
        def time_to_empty(self):
            return _tte()

    m.PowerController = PowerController
    return m


def _build_keyboard():
    m = types.ModuleType("msi_center_linux.keyboard")

    class KeyboardBacklight:
        max_level = 3

        @property
        def current_level(self):
            return S.kb_level

        def set_level(self, n):
            _slow(0.3)
            S.kb_level = max(0, min(3, int(n)))

    m.KeyboardBacklight = KeyboardBacklight
    return m


def _build_display():
    m = types.ModuleType("msi_center_linux.display")
    MODES = {
        "eDP-1": [("1920x1080", 144.0), ("1920x1080", 60.0), ("1280x720", 60.0)],
        "HDMI-1": [("2560x1440", 60.0), ("1920x1080", 60.0), ("1920x1080", 144.0), ("1280x720", 60.0)],
    }

    class DisplayController:
        brightness_supported = True

        @property
        def brightness_percent(self):
            return S.brightness

        def set_brightness_percent(self, pct):
            _slow(0.2)
            S.brightness = int(pct)
            return S.brightness

        def outputs(self):
            arr = S.arrangement
            outs = []
            for name, modes in MODES.items():
                internal = name == "eDP-1"
                enabled = arr in ("extended", "mirror") or (arr == "internal-only" and internal) \
                    or (arr == "external-only" and not internal)
                cur = S.mode_current[name]
                outs.append({"name": name, "connected": True, "enabled": enabled, "primary": internal,
                             "modes": [{"mode": md, "rate": r, "current": (md, r) == cur} for md, r in modes]})
            return outs

        def arrangement(self, outs):
            return S.arrangement

        def set_arrangement(self, mode):
            _slow(0.5)
            S.arrangement = mode
            return mode

        def set_mode(self, name, mode, rate):
            _slow(0.5)
            S.mode_current[name] = (mode, float(rate))
            return (True, f"{name} → {mode} @ {rate:g} Hz")

    m.DisplayController = DisplayController
    return m


def _build_color():
    m = types.ModuleType("msi_center_linux.color")

    class ColorController:
        def ddc_summary(self, force=False):
            time.sleep(0.2 if _FROZEN else 1.4)
            return [{"id": 1, "manufacturer": "DEMO", "model": "Monitor 27 QHD", "serial": "D3M0-0001",
                     "i2c_bus": 5, "drm_connector": "card1-HDMI-A-1", "vcp_version": "2.2",
                     "brightness": {"cur": S.ddc_brightness, "max": 100},
                     "contrast": {"cur": 50, "max": 100}}]

        def ddc_set_brightness(self, display_id, pct):
            _slow(0.4)
            S.ddc_brightness = int(pct)
            return (True, f"Monitor brightness {pct}%")

    m.ColorController = ColorController
    return m


# ─────────── diagnostics ───────────


def _raw():
    return {
        "memory": {"used_percent": 58.1, "total_mb": 15870, "available_mb": 6650,
                   "swap_total_mb": 4096, "swap_free_mb": 3100},
        "disk_root": {"used_percent": 63.0, "free_gb": 172, "total_gb": 468},
        "journal": "Journal: 312 MB on disk · 4 errors since boot",
    }


def fake_journal(unit: str) -> str:
    t0 = time.strftime("%b %d")
    return "\n".join([
        f"{t0} 08:12:03 demo systemd[1]: Starting {unit}...",
        f"{t0} 08:12:03 demo {unit.split('.')[0]}[912]: NVIDIA driver not loaded, retrying",
        f"{t0} 08:12:04 demo {unit.split('.')[0]}[912]: warning: device node /dev/nvidiactl missing",
        f"{t0} 08:12:07 demo {unit.split('.')[0]}[912]: failed to open persistence mode: timeout",
        f"{t0} 08:12:07 demo systemd[1]: {unit}: Main process exited, code=exited, status=1/FAILURE",
        f"{t0} 08:12:07 demo systemd[1]: {unit}: Failed with result 'exit-code'.",
        f"{t0} 08:12:07 demo systemd[1]: Failed to start {unit}.",
    ])


def _build_diag():
    d = types.ModuleType("msi_center_linux.diagnostics")
    dm = types.ModuleType("msi_center_linux.diagnostics_model")

    class Diagnostics:
        def collect(self):
            time.sleep(0.1 if _FROZEN else 1.2)
            return _raw()

        def format_text(self, raw):
            return "\n".join(f"{k}: {v}" for k, v in raw.items())

    def grade(score):
        return "A" if score >= 90 else "B" if score >= 80 else "C" if score >= 70 else "D" if score >= 60 else "F"

    def parse_boot_total(_txt):
        return 21.4

    def build_snapshot(raw):
        unit = SimpleNamespace(name="nvidia-persistenced.service", active="failed", sub="failed",
                               description="NVIDIA Persistence Daemon")
        return SimpleNamespace(
            raw=raw, boot_total=21.4,
            phases=[("firmware", 4.2), ("loader", 1.1), ("kernel", 3.0), ("userspace", 13.1)],
            blame=[("NetworkManager-wait-online.service", 3.1), ("plymouth-quit-wait.service", 2.4),
                   ("snapd.seeded.service", 1.6), ("apt-daily.service", 1.1),
                   ("dev-nvme0n1p2.device", 0.84), ("udisks2.service", 0.62), ("fwupd.service", 0.41)],
            history=[{"boot_s": v} for v in (19.8, 22.1, 20.4, 24.9, 21.0, 19.5, 23.2, 21.4)],
            failed_system=[unit], failed_user=[],
            smart={"/dev/nvme0n1": "PASSED", "/dev/sda": "PASSED"}, smart_note="",
            top_memory=[(2_150_000, "firefox"), (1_240_000, "code"), (890_000, "cinnamon"),
                        (610_000, "Xorg"), (420_000, "python3")],
            score=82, penalties=[("1 failed systemd unit", 10), ("Swap in use (24%)", 8)],
            scanned_at=time.time() - 14)

    d.Diagnostics = Diagnostics
    dm.build_snapshot, dm.grade, dm.parse_boot_total = build_snapshot, grade, parse_boot_total
    return d, dm


# ═════════════════════════════ install ═════════════════════════════


def install(frozen: bool = False):
    """Register the fake backend. Idempotent; must run before the pages import."""
    global _ACTIVE
    configure(frozen)
    if _ACTIVE:
        return
    _ACTIVE = True
    pkg = types.ModuleType("msi_center_linux")
    pkg.__path__ = []           # behave like a package
    pkg.__version__ = "demo"
    ec = _build_ec()
    mods = {
        "msi_center_linux": pkg,
        "msi_center_linux.ec": ec,
        "msi_center_linux.scenarios": _build_scenarios(ec),
        "msi_center_linux.fan": _build_fan(),
        "msi_center_linux.power": _build_power(),
        "msi_center_linux.keyboard": _build_keyboard(),
        "msi_center_linux.display": _build_display(),
        "msi_center_linux.color": _build_color(),
    }
    d, dm = _build_diag()
    mods["msi_center_linux.diagnostics"] = d
    mods["msi_center_linux.diagnostics_model"] = dm
    for name, mod in mods.items():
        sys.modules[name] = mod
        if name != "msi_center_linux":
            setattr(pkg, name.rsplit(".", 1)[1], mod)
