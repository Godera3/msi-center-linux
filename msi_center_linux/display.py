"""
Display control: screen brightness (sysfs backlight) and output
mode/refresh rate (xrandr on X11).

Brightness writes go to /sys/class/backlight/<dev>/brightness, which is
root-owned. The whitelisted pkexec helper covers that path, so brightness
changes are passwordless once install.sh has run. Before that, a direct
write is tried first (works if the user is in the `video` group).
"""

import re
import shutil
import subprocess
from pathlib import Path
from typing import Dict, List, Optional

from .ec import pkexec_write

BACKLIGHT_ROOT = Path("/sys/class/backlight")


def find_backlight(root: Path = BACKLIGHT_ROOT) -> Optional[Path]:
    """First backlight device with readable brightness/max (prefer intel)."""
    if not root.exists():
        return None
    candidates = sorted(root.iterdir(), key=lambda p: (p.name != "intel_backlight", p.name))
    for dev in candidates:
        if (dev / "brightness").exists() and (dev / "max_brightness").exists():
            return dev
    return None


def _read_int(path: Path) -> int:
    return int(path.read_text().strip())


def parse_xrandr(out: str) -> List[Dict]:
    """Parse `xrandr --query` output into output dicts with mode lists."""
    outputs: List[Dict] = []
    current: Optional[Dict] = None
    for line in out.splitlines():
        if not line.strip():
            continue
        if not line.startswith((" ", "\t")):
            # output line: "HDMI-0 connected primary 1920x1080+0+0 ..."
            #               "HDMI-1 disconnected ..."  (skip "Screen 0: ...")
            parts = line.split()
            if len(parts) < 2 or parts[1] not in ("connected", "disconnected"):
                continue
            name, status = parts[0], parts[1]
            connected = status == "connected"
            current = {
                "name": name,
                "connected": connected,
                "primary": "primary" in parts[2:4],
                "geometry": next((p for p in parts[2:] if re.fullmatch(r"\d+x\d+[+-]\d+[+-]\d+", p)), None),
                "modes": [],
            }
            outputs.append(current)
        elif current is not None and current["connected"]:
            # mode line: "   1920x1080     200.00*+   199.98  ..."
            parts = line.split()
            if not parts or "x" not in parts[0]:
                continue
            w, h = parts[0].split("x", 1)
            try:
                int(w), int(h)
            except ValueError:
                continue
            for tok in parts[1:]:
                rate_str = tok.rstrip("*+")
                try:
                    rate = float(rate_str)
                except ValueError:
                    continue
                current["modes"].append({
                    "mode": f"{w}x{h}",
                    "rate": rate,
                    "current": "*" in tok,
                    "preferred": "+" in tok,
                })
    return outputs


class DisplayController:
    """Brightness + X11 output mode control."""

    def __init__(self, backlight: Optional[Path] = None):
        self.backlight = backlight if backlight is not None else find_backlight()
        self.xrandr = shutil.which("xrandr")

    # ── brightness ─────────────────────────────────────────
    @property
    def brightness_supported(self) -> bool:
        return self.backlight is not None

    @property
    def max_brightness(self) -> int:
        return _read_int(self.backlight / "max_brightness") if self.backlight else 0

    @property
    def brightness(self) -> int:
        return _read_int(self.backlight / "brightness") if self.backlight else 0

    @property
    def brightness_percent(self) -> int:
        mx = self.max_brightness
        return round(self.brightness * 100 / mx) if mx else 0

    def set_brightness_percent(self, percent: int) -> int:
        """Set brightness as 1-100 %. Returns the applied percent."""
        if not self.backlight:
            raise RuntimeError("no sysfs backlight device found")
        percent = max(1, min(100, int(percent)))
        raw = max(1, round(percent / 100 * self.max_brightness))
        try:
            (self.backlight / "brightness").write_text(str(raw))
        except PermissionError:
            pkexec_write(self.backlight / "brightness", str(raw))
        return self.brightness_percent

    # ── outputs / modes (X11) ──────────────────────────────
    def _run_xrandr(self, *args: str) -> subprocess.CompletedProcess:
        if not self.xrandr:
            raise RuntimeError("xrandr not installed")
        return subprocess.run([self.xrandr, *args], capture_output=True, text=True)

    def outputs(self) -> List[Dict]:
        if not self.xrandr:
            return []
        r = self._run_xrandr("--query")
        return parse_xrandr(r.stdout) if r.returncode == 0 else []

    def connected_outputs(self) -> List[Dict]:
        return [o for o in self.outputs() if o["connected"]]

    def set_mode(self, output: str, mode: str, rate: Optional[float] = None) -> None:
        """Apply mode (WxH) and optionally refresh rate on an output."""
        args = ["--output", output, "--mode", mode]
        if rate is not None:
            args += ["--rate", f"{rate:.2f}"]
        r = self._run_xrandr(*args)
        if r.returncode != 0:
            raise RuntimeError(f"xrandr failed: {(r.stderr or r.stdout).strip()}")

    def status(self) -> Dict:
        return {
            "backlight_device": str(self.backlight) if self.backlight else None,
            "brightness": self.brightness if self.backlight else None,
            "max_brightness": self.max_brightness if self.backlight else None,
            "brightness_percent": self.brightness_percent if self.backlight else None,
            "xrandr_available": self.xrandr is not None,
            "outputs": self.outputs(),
        }
