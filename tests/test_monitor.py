import sys
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import msi_center_linux.monitor as monitor_module
from msi_center_linux.monitor import HardwareMonitor
from msi_center_linux.ec import ThermalData


def _fake_ec():
    """Minimal EC surface get_summary()/get_gpu_metrics() consume."""
    class _Ev:
        def __init__(self, v):
            self.value = v
    ec = SimpleNamespace(
        cpu_temp=66, cpu_fan_rpm=1200, gpu_temp=60, gpu_fan_rpm=900,
        shift_mode=_Ev("comfort"), fan_mode=_Ev("auto"),
        cooler_boost=False, super_battery=False,
        fn_key_side="right", fn_win_swapped=False, webcam_enabled=True,
    )
    ec.get_thermal_data = lambda: ThermalData(66, 1200, 60, 900)
    return ec


def _monitor(monkeypatch, csv_line):
    """HardwareMonitor whose nvidia-smi answers exactly `csv_line`."""
    monkeypatch.setattr(HardwareMonitor, "_check_nvidia", lambda self: True)
    monkeypatch.setattr(HardwareMonitor, "_find_hwmon", lambda self: {})

    def fake_run(cmd, **kwargs):
        assert cmd[0] == "nvidia-smi"
        return mock.Mock(returncode=0, stdout=csv_line + "\n", stderr="")

    monkeypatch.setattr(monitor_module.subprocess, "run", fake_run)
    power = SimpleNamespace(
        get_battery_info=lambda: SimpleNamespace(
            capacity_percent=74, status="Discharging", capacity_now_mah=3100,
            capacity_full_mah=4310, units="charge", health_percent=93.4,
            cycle_count=118),
        time_to_full=None, time_to_empty=None)
    return HardwareMonitor(ec=_fake_ec(), power=power)


def test_gpu_fan_na_surfaces_as_none(monkeypatch):
    # This GPU answers fan.speed with "[N/A]" (verified live). It must reach
    # the dashboard as None -> "no sensor", not as a fake 0%.
    mon = _monitor(monkeypatch, "66, 45, 4000, 8192, 40.0, 100.0, 2400, 8000, [N/A]")
    m = mon.get_gpu_metrics()
    assert m is not None
    assert m.fan_speed is None
    assert mon.get_summary()["gpu"]["fan_pct"] is None


def test_gpu_fan_real_value_still_parses(monkeypatch):
    mon = _monitor(monkeypatch, "66, 45, 4000, 8192, 40.0, 100.0, 2400, 8000, 35%")
    assert mon.get_gpu_metrics().fan_speed == 35


def test_gpu_fan_unparseable_surfaces_as_none(monkeypatch):
    mon = _monitor(monkeypatch, "66, 45, 4000, 8192, 40.0, 100.0, 2400, 8000, ???")
    assert mon.get_gpu_metrics().fan_speed is None