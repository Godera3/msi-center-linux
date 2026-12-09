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
