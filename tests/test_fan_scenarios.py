import json
import sys
from pathlib import Path
from unittest import mock

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from msi_center_linux.ec import FanMode, ShiftMode
from msi_center_linux.fan import ThermalGovernor, DEFAULT_POLICY
from msi_center_linux.scenarios import (
    ScenarioManager, ScenarioConfig, DEFAULT_SCENARIOS,
)


class FakeEC:
    def __init__(self, temp=50):
        self._temp = temp
        self.fan_mode = FanMode.AUTO
        self.cooler_boost = False
        # ECO so the quiet-band tests are unaffected by the shift-mode floor
        # (comfort floors to "auto", turbo floors to "boost" — see fan.py)
        self.shift_mode = ShiftMode.ECO
        self.super_battery = False

    @property
    def cpu_temp(self):
        return self._temp


def governor_at(temp, **kw):
    ec = FakeEC(temp)
    return ThermalGovernor(ec=ec, **kw), ec


def test_hot_enables_cooler_boost():
    gov, ec = governor_at(90)
    s = gov.apply_once()
    assert ec.cooler_boost is True
    assert ec.fan_mode == FanMode.ADVANCED
    assert s["target"] == "boost"


def test_hysteresis_holds_boost_above_exit_threshold():
    gov, ec = governor_at(80)  # above boost_off (78), below boost_on (85)
    ec.cooler_boost = True     # currently boosting
    ec.fan_mode = FanMode.ADVANCED
    s = gov.apply_once()
    assert ec.cooler_boost is True
    assert s["target"] == "boost"


def test_drop_below_boost_exit_leaves_boost():
    gov, ec = governor_at(70)
    ec.cooler_boost = True
    ec.fan_mode = FanMode.ADVANCED
    s = gov.apply_once()
    assert ec.cooler_boost is False
    assert s["target"] == "advanced"  # 70 >= advanced_off(68)


def test_quiet_when_cool_drops_to_silent():
    gov, ec = governor_at(45)
    ec.fan_mode = FanMode.AUTO
    s = gov.apply_once()
    assert ec.fan_mode == FanMode.SILENT
    assert s["target"] == "silent"


def test_no_quiet_when_cool_stays_auto():
    gov, ec = governor_at(45, quiet_when_cool=False)
    ec.fan_mode = FanMode.SILENT
    s = gov.apply_once()
    assert ec.fan_mode == FanMode.AUTO


def test_mid_range_is_auto():
    gov, ec = governor_at(60)
    ec.fan_mode = FanMode.SILENT
    gov.apply_once()
    assert ec.fan_mode == FanMode.AUTO


def test_governor_uses_gpu_temp():
    gov, ec = governor_at(40)
    ec.gpu_temp = 90  # GPU hotter than CPU
    s = gov.apply_once()
    assert s["target"] == "boost"
    assert s["gpu_temp"] == 90
    assert s["temp"] == 90


def test_policy_validation_rejects_inverted_bands():
    with pytest.raises(ValueError):
        ThermalGovernor(ec=FakeEC(), policy={"cooler_boost_on": 50, "cooler_boost_off": 90})


def test_policy_validation_rejects_unknown_keys():
    with pytest.raises(ValueError):
        ThermalGovernor(ec=FakeEC(), policy={"turbo_temp": 99})


def _patched_manager(monkeypatch, tmp_path):
    cfg = tmp_path / "cfg"
    cfg.mkdir()
    monkeypatch.setattr(ScenarioManager, "CONFIG_DIR", cfg)
    monkeypatch.setattr(ScenarioManager, "SCENARIOS_FILE", cfg / "scenarios.json")
    monkeypatch.setattr(ScenarioManager, "ACTIVE_FILE", cfg / "active_scenario")
    ec = mock.Mock()
    ec.shift_mode = ShiftMode.ECO
    ec.fan_mode = FanMode.SILENT
    ec.cooler_boost = True
    ec.super_battery = True
    power = mock.Mock()
    power.set_power_profile.return_value = True
    power.get_power_profile.return_value = "power-saver"
    mgr = ScenarioManager(ec=ec, power_ctrl=power, monitor=mock.Mock())
    return mgr, ec, power


def test_legacy_keys_dropped_on_load():
    sc = ScenarioConfig.from_dict({
        "name": "Custom", "shift_mode": "eco", "fan_mode": "silent",
        "cooler_boost": False, "super_battery": False,
        "fan_curve": "silent", "charge_limit": 80,
    })
    assert not hasattr(sc, "fan_curve")
    assert not hasattr(sc, "charge_limit")


def test_apply_scenario_sets_ec_and_profile(monkeypatch, tmp_path):
    mgr, ec, power = _patched_manager(monkeypatch, tmp_path)
    result = mgr.apply_scenario("balanced")
    assert result["ok"], result
    assert ec.shift_mode == ShiftMode.COMFORT
    assert ec.fan_mode == FanMode.AUTO
    assert ec.cooler_boost is False
    power.set_power_profile.assert_called_with("balanced")


def test_apply_unknown_scenario(monkeypatch, tmp_path):
    mgr, _, _ = _patched_manager(monkeypatch, tmp_path)
    result = mgr.apply_scenario("does-not-exist")
    assert result["ok"] is False


def test_unknown_keys_ignored_in_from_dict():
    sc = ScenarioConfig.from_dict({
        "name": "X", "shift_mode": "eco", "fan_mode": "auto",
        "cooler_boost": False, "super_battery": False, "bogus_key": 1,
    })
    assert sc.name == "X"


def test_bad_entry_does_not_wipe_custom_scenarios(monkeypatch, tmp_path):
    cfg = tmp_path / "cfg"
    cfg.mkdir()
    (cfg / "scenarios.json").write_text(json.dumps({
        "scenarios": [
            {"name": "Good", "shift_mode": "eco", "fan_mode": "silent",
             "cooler_boost": False, "super_battery": False},
            {"name": "Bad", "shift_mode": "nonsense"},
        ],
        "active": None,
    }))
    monkeypatch.setattr(ScenarioManager, "CONFIG_DIR", cfg)
    monkeypatch.setattr(ScenarioManager, "SCENARIOS_FILE", cfg / "scenarios.json")
    monkeypatch.setattr(ScenarioManager, "ACTIVE_FILE", cfg / "active_scenario")
    mgr = ScenarioManager(ec=mock.Mock(), power_ctrl=mock.Mock(), monitor=mock.Mock())
    assert "good" in mgr.scenarios
    assert "bad" not in mgr.scenarios
    assert mgr._load_errors


def test_manual_override_is_respected_below_safety_line():
    gov, ec = governor_at(50)          # cool: governor alone would pick "silent"
    gov.apply_once()                   # baseline adopted
    ec.fan_mode = FanMode.ADVANCED     # user hits Fn+Up: max fan by hand
    ec.cooler_boost = True
    s = gov.apply_once()
    assert s["manual_override"] is True
    assert s["changed"] is False
    assert ec.cooler_boost is True     # not fought
    assert ec.fan_mode == FanMode.ADVANCED


def test_turbo_shift_floors_boost_even_when_cool():
    gov, ec = governor_at(40)          # bands alone would pick "silent"
    ec.shift_mode = ShiftMode.TURBO
    s = gov.apply_once()
    assert s["target"] == "boost"
    assert ec.fan_mode == FanMode.ADVANCED
    assert ec.cooler_boost is True


def test_comfort_shift_never_drops_below_auto():
    gov, ec = governor_at(40)
    ec.shift_mode = ShiftMode.COMFORT
    s = gov.apply_once()
    assert s["target"] == "auto"
    assert ec.fan_mode == FanMode.AUTO
    assert ec.cooler_boost is False


def test_eco_shift_still_allows_silent_when_cool():
    gov, ec = governor_at(40)
    ec.shift_mode = ShiftMode.ECO
    s = gov.apply_once()
    assert s["target"] == "silent"
    assert ec.fan_mode == FanMode.SILENT


def test_safety_line_still_forces_boost_despite_manual_override():
    gov, ec = governor_at(50)
    gov.apply_once()
    ec.fan_mode = FanMode.SILENT       # manual override…
    ec.cooler_boost = False
    ec._temp = 90                      # …but dangerously hot
    s = gov.apply_once()
    assert s["target"] == "boost"      # safety wins at >= cooler_boost_on
    assert ec.cooler_boost is True
