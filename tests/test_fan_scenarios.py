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
        self.shift_mode = ShiftMode.COMFORT
        self.super_battery = False

    @property
    def cpu_temp(self):
        return self._temp


def governor_at(temp, **kw):
    ec = FakeEC(temp)
    return ThermalGovernor(ec=ec, **kw), ec


@pytest.fixture(autouse=True)
def _isolated_manual_stamp(tmp_path, monkeypatch):
    """Never let the real /tmp stamp leak into governor tests."""
    import msi_center_linux.fan as fan_mod
    monkeypatch.setattr(fan_mod, "MANUAL_STAMP", tmp_path / "stamp")


def test_hot_enables_cooler_boost():
    gov, ec = governor_at(90)
    s = gov.apply_once()
    assert ec.cooler_boost is True
    assert ec.fan_mode == FanMode.ADVANCED
    assert s["target"] == "boost"


def test_hysteresis_holds_boost_above_exit_threshold():
    gov, ec = governor_at(80)  # above boost_off (72), below boost_on (85)
    ec.cooler_boost = True     # currently boosting
    ec.fan_mode = FanMode.ADVANCED
    s = gov.apply_once()
    assert ec.cooler_boost is True
    assert s["target"] == "boost"


def test_drop_below_boost_exit_leaves_boost():
    # confirm_n=1: the plain exit path with no multi-sample confirmation.
    gov, ec = governor_at(70, policy={"cooler_boost_confirm_n": 1})
    ec.cooler_boost = True
    ec.fan_mode = FanMode.ADVANCED
    s = gov.apply_once()
    assert ec.cooler_boost is False
    assert s["target"] == "advanced"  # 70 >= advanced_off(68)


class FakeClock:
    """Controllable monotonic clock so dwell/confirm/cooldown timelines can
    be tested without sleeping."""

    def __init__(self, start=1000.0):
        self.t = start

    def __call__(self):
        return self.t


def test_boost_dwell_holds_boost_despite_cold_samples():
    clock = FakeClock()
    gov, ec = governor_at(90, clock=clock)
    gov.apply_once()                       # t=1000: 90 >= 85 -> boost on
    assert ec.cooler_boost is True
    ec._temp = 60                          # fans crash the temp below exit
    clock.t += 10                          # 10 s later — dwell (60 s) active
    s = gov.apply_once()
    assert ec.cooler_boost is True, "boost dropped inside dwell"
    assert s["target"] == "boost"


def test_boost_exit_needs_consecutive_cold_samples():
    clock = FakeClock()
    gov, ec = governor_at(90, clock=clock, policy={
        "cooler_boost_dwell_s": 0,         # dwell inert; test confirmation only
        "cooler_boost_confirm_n": 3,
    })
    gov.apply_once()                       # t=1000: boost on
    ec._temp = 70                          # < boost_off(72)
    clock.t += 5
    gov.apply_once()                       # below_count=1
    assert ec.cooler_boost is True
    clock.t += 5
    ec._temp = 80                          # hot sample must reset the count
    gov.apply_once()
    assert ec.cooler_boost is True
    ec._temp = 70                          # back to cold for the confirmation run
    clock.t += 5
    gov.apply_once()                       # 1
    assert ec.cooler_boost is True
    clock.t += 5
    gov.apply_once()                       # 2
    assert ec.cooler_boost is True
    clock.t += 5
    gov.apply_once()                       # 3 consecutive -> confirmed off
    assert ec.cooler_boost is False


def test_cooldown_blocks_reengage_after_disengage():
    clock = FakeClock()
    gov, ec = governor_at(90, clock=clock, policy={
        "cooler_boost_dwell_s": 0,
        "cooler_boost_confirm_n": 1,
        "cooler_boost_cooldown_s": 30,
    })
    gov.apply_once()                       # t=1000: boost on
    ec._temp = 70
    clock.t += 5
    gov.apply_once()                       # confirmed off, _boost_off_at=1005
    assert ec.cooler_boost is False
    ec._temp = 90                          # temp spikes back over boost_on
    clock.t += 10                          # t=1015 — cooldown still active
    gov.apply_once()
    assert ec.cooler_boost is False, "re-engaged inside cooldown"
    clock.t += 25                          # t=1040 — cooldown elapsed
    gov.apply_once()
    assert ec.cooler_boost is True


def test_journal_oscillation_no_longer_limit_cycles():
    """Replay of the live Dec-25 journal sequence (5 s polls) that made the
    old 85/78 band hammer boost on/off every sample. With the guards, boost
    engages once and holds for the whole observed window."""
    clock = FakeClock()
    gov, ec = governor_at(86, clock=clock)
    gov.apply_once()                       # 86 >= 85 -> boost on
    assert ec.cooler_boost is True
    for t in (77, 90, 76, 86, 75):
        ec._temp = t
        clock.t += 5
        gov.apply_once()
        assert ec.cooler_boost is True, f"boost dropped at temp {t}"


def test_policy_validation_rejects_negative_timers():
    with pytest.raises(ValueError):
        ThermalGovernor(ec=FakeEC(), policy={"cooler_boost_dwell_s": -1})
    with pytest.raises(ValueError):
        ThermalGovernor(ec=FakeEC(), policy={"cooler_boost_cooldown_s": -0.5})


def test_policy_validation_rejects_zero_confirm_count():
    with pytest.raises(ValueError):
        ThermalGovernor(ec=FakeEC(), policy={"cooler_boost_confirm_n": 0})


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


def test_removing_active_scenario_clears_active_file(monkeypatch, tmp_path):
    # remove_scenario() clears _active, but a stale ACTIVE_FILE left behind
    # is re-imported by _load_scenarios on the next start — and then
    # apply_active() fails with "scenario not found". The file must go too.
    mgr, ec, power = _patched_manager(monkeypatch, tmp_path)
    mgr.add_scenario(ScenarioConfig(
        name="My Scenario", shift_mode=ShiftMode.TURBO, fan_mode=FanMode.ADVANCED,
        cooler_boost=True, super_battery=False))
    result = mgr.apply_scenario("my scenario")
    assert result["ok"], result
    assert mgr._active == "my_scenario"
    assert mgr.ACTIVE_FILE.exists()

    assert mgr.remove_scenario("my scenario") is True
    assert not mgr.ACTIVE_FILE.exists(), "stale active_scenario file survived removal"

    # A fresh manager must not resurrect the deleted key.
    mgr2 = ScenarioManager(ec=mock.Mock(), power_ctrl=mock.Mock(), monitor=mock.Mock())
    assert mgr2._active is None
    assert mgr2.active_scenario is None
    assert "my_scenario" not in mgr2.scenarios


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


def test_shift_mode_change_alone_counts_as_manual():
    gov, ec = governor_at(50)
    gov.apply_once()                        # baseline adopted
    ec.shift_mode = ShiftMode.TURBO         # e.g. profile change from the battery page
    s = gov.apply_once()
    assert s["manual_override"] is True
    assert s["changed"] is False


def test_scenario_stamp_stands_by_even_when_fan_values_match():
    import msi_center_linux.fan as fan_mod
    gov, ec = governor_at(90)               # governor applies boost itself
    s1 = gov.apply_once()
    assert s1["target"] == "boost"
    # user clicks "Extreme Performance": scenario sets the SAME fan values
    # the governor just wrote (advanced+boost) but touches the stamp
    ec.shift_mode = ShiftMode.TURBO
    fan_mod.touch_manual_stamp()
    ec._temp = 54                           # in-game menu dip
    s2 = gov.apply_once()
    assert s2["manual_override"] is True
    assert s2["changed"] is False
    assert ec.fan_mode == FanMode.ADVANCED
    assert ec.cooler_boost is True          # fans NOT turned off


def test_no_stamp_governor_manages_normally():
    gov, ec = governor_at(40)
    s = gov.apply_once()                    # no stamp file -> stamp=0 -> manages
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
