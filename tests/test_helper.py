import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from msi_center_linux._ec_write import classify


def test_msi_ec_exact_match():
    assert classify("/sys/devices/platform/msi-ec/shift_mode", "turbo") is not None
    assert classify("/sys/devices/platform/msi-ec/shift_mode", "ludicrous") is None
    assert classify("/sys/devices/platform/msi-ec/fw_version", "x") is None  # read-only


def test_dotdot_refused():
    assert classify("/sys/devices/platform/msi-ec/../msi-ec/shift_mode", "turbo") is None
    assert classify("/etc/../etc/passwd", "x") is None


def test_kbd_led_via_class_symlink():
    # /sys/class/leds/... is a symlink into /sys/devices/platform/msi-ec/leds/...
    resolved = classify(
        "/sys/class/leds/msiacpi::kbd_backlight/brightness", "3",
        realpath=lambda s: s.replace("/sys/class/leds/",
                                     "/sys/devices/platform/msi-ec/leds/"))
    assert resolved is not None
    # without symlink resolution the /sys/class alias is refused
    assert classify("/sys/class/leds/msiacpi::kbd_backlight/brightness", "3",
                    realpath=lambda s: s) is None


def test_backlight_brightness_pattern():
    assert classify("/sys/class/backlight/intel_backlight/brightness", "5000") is not None
    assert classify("/sys/devices/pci0000:00/0000:00:02.0/backlight/intel_backlight/brightness",
                    "10") is not None
    assert classify("/sys/class/backlight/intel_backlight/brightness", "abc") is None
    assert classify("/sys/class/backlight/intel_backlight/max_brightness", "5") is None


def test_charge_thresholds():
    base = "/sys/class/power_supply/BAT1/charge_control_"
    assert classify(base + "end_threshold", "80") is not None
    assert classify(base + "start_threshold", "0") is not None
    assert classify(base + "end_threshold", "101") is None
    assert classify(base + "end_threshold", "-5") is None
    assert classify("/sys/class/power_supply/BAT1/status", "80") is None


def test_arbitrary_paths_refused():
    assert classify("/etc/passwd", "x") is None
    assert classify("/home/gabriel/x", "1") is None
    assert classify("/sys/kernel/whatever", "1") is None
