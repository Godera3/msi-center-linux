"""
msi-center-ec-write — privileged sysfs writer for whitelisted attributes.

This is the ONLY program the polkit rule trusts for passwordless pkexec.
It accepts exactly (path, value) and rejects anything outside the
whitelist below, so the rule cannot be abused to write arbitrary files.

Usage: msi-center-ec-write <sysfs-path> <value>
"""

import os
import re
import sys
from pathlib import Path
from typing import Optional

MSI_EC = Path("/sys/devices/platform/msi-ec")
KBD_LED = MSI_EC / "leds" / "msiacpi::kbd_backlight" / "brightness"

# Exact paths with a fixed value pattern.
ALLOWED = [
    (MSI_EC / "shift_mode", re.compile(r"^(eco|comfort|turbo)$")),
    (MSI_EC / "fan_mode", re.compile(r"^(auto|silent|advanced)$")),
    (MSI_EC / "cooler_boost", re.compile(r"^(on|off|1|0|y|n|yes|no|true|false)$", re.I)),
    (MSI_EC / "super_battery", re.compile(r"^(on|off|1|0|y|n|yes|no|true|false)$", re.I)),
    (MSI_EC / "webcam", re.compile(r"^(on|off|1|0|y|n|yes|no|true|false)$", re.I)),
    (MSI_EC / "fn_key", re.compile(r"^(left|right)$")),
    (MSI_EC / "win_key", re.compile(r"^(left|right)$")),
    (KBD_LED, re.compile(r"^[0-9]+$")),
]

# Path patterns (matched against the raw and the symlink-resolved path).
# /sys/class/... entries are symlinks into /sys/devices/..., so both forms
# must be accepted or the /sys/class aliases would be refused.
BACKLIGHT_BRIGHTNESS_RE = re.compile(
    r"^/sys/(class/backlight|devices/.*/backlight)/[^/]+/brightness$")
CHARGE_THRESHOLD_RE = re.compile(
    r"^/sys/class/power_supply/BAT[^/]+/charge_control_(start|end)_threshold$")
BOOLISH_RE = re.compile(r"^(on|off|1|0|y|n|yes|no|true|false)$", re.I)


def classify(raw_target: str, value: str,
             realpath=os.path.realpath) -> Optional[Path]:
    """Return the canonical whitelisted path for (target, value), else None."""
    if ".." in Path(raw_target).parts:
        return None
    target = Path(raw_target)
    candidates = {target, Path(realpath(raw_target))}
    for cand in candidates:
        for allowed_path, pattern in ALLOWED:
            if cand == allowed_path and pattern.match(value):
                return cand
        s = str(cand)
        if BACKLIGHT_BRIGHTNESS_RE.match(s) and value.isdigit():
            return cand
        if CHARGE_THRESHOLD_RE.match(s) and re.fullmatch(r"(100|[0-9]{1,2})", value):
            return cand
    return None


def main() -> int:
    if len(sys.argv) != 3:
        print("usage: msi-center-ec-write <sysfs-path> <value>", file=sys.stderr)
        return 2

    target = classify(sys.argv[1], sys.argv[2])
    if target is None:
        print(f"refused: {sys.argv[1]} is not an allowed target or value is invalid",
              file=sys.stderr)
        return 2

    value = sys.argv[2]
    # Clamp numeric LED/backlight writes to the hardware maximum so a huge
    # argv integer cannot be passed through verbatim.
    if BACKLIGHT_BRIGHTNESS_RE.match(str(target)) or target == KBD_LED:
        try:
            max_b = int((target.parent / "max_brightness").read_text().strip())
        except OSError:
            print("refused: cannot read max_brightness", file=sys.stderr)
            return 2
        value = str(min(int(value), max_b))

    try:
        target.write_text(value)
    except OSError as e:
        print(f"write failed: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
