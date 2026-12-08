import sys
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from msi_center_linux.power import PowerController, find_battery


def make_battery(tmp_path, name="BAT1"):
    bat = tmp_path / name
    bat.mkdir()
    (bat / "charge_now").write_text("2000000")
    (bat / "charge_full").write_text("4000000")
    (bat / "charge_full_design").write_text("4500000")
    (bat / "voltage_now").write_text("12500000")
    (bat / "current_now").write_text("1500000")
    (bat / "status").write_text("Discharging")
    (bat / "technology").write_text("Li-ion")
    (bat / "cycle_count").write_text("42")
    return bat


def test_find_battery_prefers_bat0(tmp_path):
    make_battery(tmp_path, "BAT1")
    make_battery(tmp_path, "BAT0")
    assert find_battery(tmp_path).name == "BAT0"


def test_find_battery_missing(tmp_path):
    import pytest
    with pytest.raises(RuntimeError):
        find_battery(tmp_path)


def test_battery_info_units(tmp_path):
    bat = make_battery(tmp_path)
    ec = mock.Mock()
    ec.super_battery = True
    pc = PowerController(ec=ec, battery_path=bat)
    info = pc.get_battery_info()
    assert info.units == "charge"
    assert info.capacity_now_mah == 2000
    assert info.capacity_full_mah == 4000
    assert info.capacity_percent == 50
    assert round(info.health_percent, 1) == round(4000000 / 4500000 * 100, 1)
    assert info.cycle_count == 42
    assert info.voltage_mv == 12500
    assert info.current_ma == 1500
    assert pc.charge_limit_enabled is True


def test_time_estimates(tmp_path):
    bat = make_battery(tmp_path)
    ec = mock.Mock()
    pc = PowerController(ec=ec, battery_path=bat)
    # Discharging at 1500 mA: 2000 mAh remaining -> ~1.33h
    assert pc.time_to_empty == int(2000 / 1500 * 60)
    assert pc.time_to_full is None
    (bat / "status").write_text("Charging")
    assert pc.time_to_empty is None
    assert pc.time_to_full == int(2000 / 1500 * 60)


def test_invalid_thresholds_rejected(tmp_path):
    bat = make_battery(tmp_path)
    pc = PowerController(ec=mock.Mock(), battery_path=bat)
    ok, _ = pc.set_charge_threshold(80, 80)
    assert ok is False
    ok, _ = pc.set_charge_threshold(90, 10)
    assert ok is False
