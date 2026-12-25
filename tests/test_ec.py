import sys
from pathlib import Path
from unittest import mock

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from msi_center_linux import ec as ec_module
from msi_center_linux.ec import MSIECController, ShiftMode, FanMode, pkexec_write


def make_fake_sysfs(tmp_path, **overrides):
    files = {
        "shift_mode": "eco\n",
        "available_shift_modes": "eco\ncomfort\nturbo\n",
        "fan_mode": "silent\n",
        "available_fan_modes": "auto\nsilent\nadvanced\n",
        "cooler_boost": "off\n",
        "super_battery": "on\n",
        "fn_key": "right\n",
        "win_key": "left\n",
        "webcam": "on\n",
        "webcam_block": "off\n",
        "fw_version": "1585EMS1.115\n",
        "fw_release_date": "2024-08-22\n",
        "cpu/realtime_temperature": "50\n",
        "cpu/realtime_fan_speed": "1200\n",
        "gpu/realtime_temperature": "45\n",
        "gpu/realtime_fan_speed": "900\n",
    }
    files.update(overrides)
    for rel, content in files.items():
        p = tmp_path / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content)
    return tmp_path


def test_reads_and_enums(tmp_path):
    root = make_fake_sysfs(tmp_path)
    ec = MSIECController(base_path=root)
    assert ec.shift_mode is ShiftMode.ECO
    assert ec.fan_mode is FanMode.SILENT
    assert ec.cooler_boost is False
    assert ec.super_battery is True
    assert ec.webcam_enabled is True
    assert ec.fn_key_side == "right"
    assert ec.fn_win_swapped is False
    assert ec.get_thermal_data().cpu_temp == 50
    assert ec.available_shift_modes == [ShiftMode.ECO, ShiftMode.COMFORT, ShiftMode.TURBO]


def test_missing_base_raises(tmp_path):
    with pytest.raises(RuntimeError):
        MSIECController(base_path=tmp_path / "nonexistent")


def test_setter_uses_pkexec(tmp_path):
    root = make_fake_sysfs(tmp_path)
    ec = MSIECController(base_path=root)
    with mock.patch.object(ec_module, "pkexec_write") as w:
        ec.shift_mode = ShiftMode.TURBO
        w.assert_called_once_with(root / "shift_mode", "turbo")
        ec.fn_key_side = "left"
        w.assert_called_with(root / "fn_key", "left")


def test_fn_key_validation(tmp_path):
    root = make_fake_sysfs(tmp_path)
    ec = MSIECController(base_path=root)
    with pytest.raises(ValueError):
        ec.fn_key_side = "on"


def test_swap_fn_win(tmp_path):
    root = make_fake_sysfs(tmp_path)
    ec = MSIECController(base_path=root)
    with mock.patch.object(ec_module, "pkexec_write") as w:
        ec.swap_fn_win(True)
        w.assert_called_with(root / "fn_key", "left")
        ec.swap_fn_win(False)
        w.assert_called_with(root / "fn_key", "right")


def test_pkexec_prefers_helper():
    with mock.patch.object(ec_module.shutil, "which", return_value="/usr/local/bin/msi-center-ec-write"), \
         mock.patch.object(ec_module.subprocess, "run") as run:
        run.return_value = mock.Mock(returncode=0, stderr=b"")
        pkexec_write(Path("/sys/devices/platform/msi-ec/shift_mode"), "turbo")
        args = run.call_args[0][0]
        assert args[0] == "pkexec"
        assert args[1].endswith("msi-center-ec-write")


def test_find_helper_prefers_trusted_path_over_path_shadow():
    # ~/.local/bin/msi-center-ec-write shadows /usr/local/bin in PATH but is
    # NOT on the polkit whitelist — using it would force a password prompt.
    with mock.patch.object(ec_module.shutil, "which",
                           return_value="/home/user/.local/bin/msi-center-ec-write"), \
         mock.patch.object(ec_module.os.path, "isfile", return_value=True), \
         mock.patch.object(ec_module.os, "access", return_value=True):
        assert ec_module._find_helper() == "/usr/local/bin/msi-center-ec-write"


def test_find_helper_falls_back_to_which_when_no_trusted_path():
    with mock.patch.object(ec_module.os.path, "isfile", return_value=False), \
         mock.patch.object(ec_module.shutil, "which",
                           return_value="/some/bin/msi-center-ec-write"):
        assert ec_module._find_helper() == "/some/bin/msi-center-ec-write"


def test_pkexec_falls_back_to_tee():
    with mock.patch.object(ec_module.shutil, "which", return_value=None), \
         mock.patch.object(ec_module.subprocess, "run") as run:
        run.return_value = mock.Mock(returncode=0, stderr=b"")
        pkexec_write(Path("/sys/example"), "on")
        args = run.call_args[0][0]
        assert args == ["pkexec", "tee", "/sys/example"]


def test_pkexec_tee_fallback_never_mixes_stdin_and_input():
    # Regression: subprocess.run raises ValueError when stdin and input are
    # passed together (reproduced live on Python 3.12). Every off-whitelist
    # write crashed instead of showing the password prompt. The value must
    # reach tee through input= alone. The plain Mock above hides this; this
    # test captures the real kwargs.
    calls = []

    def fake_run(cmd, **kwargs):
        calls.append((cmd, kwargs))
        return mock.Mock(returncode=0, stderr=b"")

    with mock.patch.object(ec_module.shutil, "which", return_value=None), \
         mock.patch.object(ec_module.subprocess, "run", fake_run):
        pkexec_write(Path("/sys/example"), "on")

    assert calls, "subprocess.run was never called"
    for cmd, kwargs in calls:
        assert not ("stdin" in kwargs and "input" in kwargs), \
            f"stdin and input passed together: {sorted(kwargs)}"
        assert kwargs.get("input") == b"on"


def test_pkexec_failure_raises():
    with mock.patch.object(ec_module.shutil, "which", return_value=None), \
         mock.patch.object(ec_module.subprocess, "run") as run:
        run.return_value = mock.Mock(returncode=1, stderr=b"denied")
        with pytest.raises(RuntimeError):
            pkexec_write(Path("/sys/example"), "on")
