import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from msi_center_linux.display import parse_xrandr, DisplayController

XRANDR_SAMPLE = """Screen 0: minimum 8 x 8, current 1920 x 1080, maximum 16384 x 16384
HDMI-0 connected primary 1920x1080+0+0 (normal left inverted right x axis y axis) 527mm x 296mm
   1920x1080     200.00*+  199.98    144.00    120.00
   1920x1080      60.00
   1280x720       60.00
eDP-1-1 connected (normal left inverted right x axis y axis)
   1920x1200      60.00
DP-1 disconnected (normal left inverted right x axis y axis)
"""


def test_parse_outputs():
    outs = parse_xrandr(XRANDR_SAMPLE)
    assert [o["name"] for o in outs] == ["HDMI-0", "eDP-1-1", "DP-1"]
    hdmi = outs[0]
    assert hdmi["connected"] is True and hdmi["primary"] is True
    assert hdmi["geometry"] == "1920x1080+0+0"
    modes = {(m["mode"], m["rate"]): m["current"] for m in hdmi["modes"]}
    assert modes[("1920x1080", 200.0)] is True
    assert modes[("1920x1080", 60.0)] is False
    assert modes[("1280x720", 60.0)] is False
    assert outs[2]["connected"] is False
    assert outs[2]["modes"] == []


def test_brightness_scaling(tmp_path):
    bl = tmp_path / "intel_backlight"
    bl.mkdir()
    (bl / "max_brightness").write_text("96000")
    (bl / "brightness").write_text("48000")
    dc = DisplayController(backlight=bl)
    assert dc.max_brightness == 96000
    assert dc.brightness_percent == 50
    assert dc.set_brightness_percent(80) == 80
    assert (bl / "brightness").read_text() == str(round(0.8 * 96000))
    # clamped to 1-100
    assert dc.set_brightness_percent(500) == 100
    assert dc.set_brightness_percent(0) == 1


def test_set_brightness_falls_back_to_pkexec_on_any_oserror(tmp_path, monkeypatch):
    # intel_backlight is root-owned, so PermissionError is the common case —
    # but EIO / read-only FS must reach the whitelisted helper too, not die.
    import msi_center_linux.display as display_module
    from pathlib import Path as _Path

    bl = tmp_path / "intel_backlight"
    bl.mkdir()
    (bl / "max_brightness").write_text("100")
    (bl / "brightness").write_text("50")
    dc = DisplayController(backlight=bl)

    calls = []
    monkeypatch.setattr(display_module, "pkexec_write",
                        lambda path, value: calls.append((str(path), value)))
    real_write = _Path.write_text

    def fail_eio(self, *args, **kwargs):
        if str(self).endswith("brightness"):
            raise OSError(5, "Input/output error")
        return real_write(self, *args, **kwargs)

    monkeypatch.setattr(_Path, "write_text", fail_eio)
    dc.set_brightness_percent(80)
    assert calls == [(str(bl / "brightness"), "80")]


def test_status_shape(tmp_path):
    bl = tmp_path / "intel_backlight"
    bl.mkdir()
    (bl / "max_brightness").write_text("100")
    (bl / "brightness").write_text("25")
    dc = DisplayController(backlight=bl)
    dc.xrandr = None  # no X in tests
    st = dc.status()
    assert st["brightness_percent"] == 25
    assert st["outputs"] == []
    assert st["xrandr_available"] is False


XRANDR_EXTENDED = XRANDR_SAMPLE.replace(
    "eDP-1-1 connected (normal",
    "eDP-1-1 connected 1920x1080+1920+0 (normal")
XRANDR_MIRROR = XRANDR_SAMPLE.replace(
    "eDP-1-1 connected (normal",
    "eDP-1-1 connected 1920x1080+0+0 (normal")
XRANDR_INTERNAL_ONLY = XRANDR_SAMPLE.replace(
    "HDMI-0 connected primary 1920x1080+0+0 (normal",
    "HDMI-0 connected (normal").replace(
    "eDP-1-1 connected (normal",
    "eDP-1-1 connected primary 1920x1200+0+0 (normal")


def _dc_with(monkeypatch, sample):
    import subprocess
    dc = DisplayController(backlight=None)
    calls = []

    def fake_run(*args):
        calls.append(args)
        if args and args[0] == "--query":
            return subprocess.CompletedProcess(args, 0, stdout=sample, stderr="")
        return subprocess.CompletedProcess(args, 0, stdout="", stderr="")

    monkeypatch.setattr(dc, "_run_xrandr", fake_run)
    return dc, calls


def test_enabled_flag_marks_off_output():
    outs = parse_xrandr(XRANDR_SAMPLE)
    hdmi, edp = outs[0], outs[1]
    assert hdmi["enabled"] is True
    assert edp["connected"] is True
    assert edp["enabled"] is False


def test_arrangement_detection(monkeypatch):
    for sample, expected in [
        (XRANDR_SAMPLE, "external-only"),
        (XRANDR_EXTENDED, "extended"),
        (XRANDR_MIRROR, "mirror"),
        (XRANDR_INTERNAL_ONLY, "internal-only"),
    ]:
        dc, _ = _dc_with(monkeypatch, sample)
        assert dc.arrangement() == expected, sample[:60]


def _apply_call(calls):
    # set_arrangement ends with a --query (arrangement read-back); the apply
    # call is the last non-query invocation
    return next(c for c in reversed(calls) if c[0] == "--output")


def test_set_arrangement_external_only(monkeypatch):
    dc, calls = _dc_with(monkeypatch, XRANDR_EXTENDED)
    dc.set_arrangement("external-only")
    args = _apply_call(calls)
    assert args[:6] == ("--output", "HDMI-0", "--auto", "--primary",
                        "--output", "eDP-1-1")
    assert args[-1] == "--off"


def test_set_arrangement_mirror_uses_ext_mode(monkeypatch):
    dc, calls = _dc_with(monkeypatch, XRANDR_EXTENDED)
    dc.set_arrangement("mirror")
    args = _apply_call(calls)
    assert "--same-as" in args and "HDMI-0" in args
    mode_idx = args.index("--mode")
    assert args[mode_idx + 1] == "1920x1080"


def test_set_arrangement_rejects_unknown(monkeypatch):
    import pytest
    dc, _ = _dc_with(monkeypatch, XRANDR_SAMPLE)
    with pytest.raises(ValueError):
        dc.set_arrangement("bogus")
