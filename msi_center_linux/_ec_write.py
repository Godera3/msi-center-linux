"""
msi-center-ec-write — privileged sysfs writer for msi-ec attributes.

This is the ONLY program the polkit rule trusts for passwordless pkexec.
It accepts exactly (path, value) and rejects anything outside the
whitelist below, so the rule cannot be abused to write arbitrary files.

Usage: msi-center-ec-write <sysfs-path> <value>
"""

import re
import sys
from pathlib import Path

MSI_EC = Path("/sys/devices/platform/msi-ec")
KBD_LED = MSI_EC / "leds" / "msiacpi::kbd_backlight" / "brightness"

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


def main() -> int:
    if len(sys.argv) != 3:
        print("usage: msi-center-ec-write <sysfs-path> <value>", file=sys.stderr)
        return 2

    target = Path(sys.argv[1])
    value = sys.argv[2]

    for allowed_path, pattern in ALLOWED:
        if target == allowed_path and pattern.match(value):
            try:
                allowed_path.write_text(value)
            except OSError as e:
                print(f"write failed: {e}", file=sys.stderr)
                return 1
            return 0

    print(f"refused: {target} is not an allowed target or value is invalid", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
