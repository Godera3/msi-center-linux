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
                # An output that is connected but has no geometry (no current
                # mode) is switched OFF, e.g. eDP-1-1 while on external only.
                "enabled": connected and any(
                    re.fullmatch(r"\d+x\d+[+-]\d+[+-]\d+", p) for p in parts[2:]),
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
        except OSError:
            # The direct write fails for more reasons than permissions
            # (EIO, read-only FS, busy device). Any of them should fall back
            # to the whitelisted pkexec helper, not propagate to the caller.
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

    def active_outputs(self) -> List[Dict]:
        """Connected AND currently enabled (has a geometry)."""
        return [o for o in self.outputs() if o["connected"] and o.get("enabled")]

    @staticmethod
    def _is_internal(name: str) -> bool:
        return name.startswith("eDP")

    def arrangement(self, outputs: Optional[List[Dict]] = None) -> str:
        """Classify the current multi-monitor topology.

        Mirrors what Fn+F11 cycles through on this machine:
        external-only -> internal-only -> extended -> mirror -> external-only.
        Pass a pre-fetched outputs() list to avoid a second xrandr query.
        """
        outs = outputs if outputs is not None else self.connected_outputs()
        ext = next((o for o in outs if not self._is_internal(o["name"])), None)
        internal = next((o for o in outs if self._is_internal(o["name"])), None)
        ext_on = bool(ext and ext.get("enabled"))
        int_on = bool(internal and internal.get("enabled"))
        if ext_on and not int_on:
            return "external-only"
        if int_on and not ext_on:
            return "internal-only"
        if ext_on and int_on:
            # same origin => both show the same picture (mirror)
            if ext.get("geometry") and ext["geometry"] == internal.get("geometry"):
                return "mirror"
            return "extended"
        return "none"

    def set_arrangement(self, mode: str) -> str:
        """Apply one of the Fn+F11 topologies via a single xrandr call."""
        outs = self.connected_outputs()
        ext = next((o for o in outs if not self._is_internal(o["name"])), None)
        internal = next((o for o in outs if self._is_internal(o["name"])), None)
        if mode in ("external-only", "mirror", "extended") and not ext:
            raise RuntimeError("no external output connected")
        if mode in ("internal-only", "mirror", "extended") and not internal:
            raise RuntimeError("no internal (eDP) output connected")
        if mode == "external-only":
            args = ["--output", ext["name"], "--auto", "--primary",
                    "--output", internal["name"], "--off"]
        elif mode == "internal-only":
            args = ["--output", internal["name"], "--auto", "--primary",
                    "--output", ext["name"], "--off"]
        elif mode == "extended":
            args = ["--output", ext["name"], "--auto", "--primary",
                    "--output", internal["name"], "--auto", "--right-of", ext["name"]]
        elif mode == "mirror":
            ext_mode = next((m for m in ext["modes"] if m["current"]),
                            ext["modes"][0] if ext["modes"] else None)
            if not ext_mode:
                raise RuntimeError("external output has no modes")
            args = ["--output", ext["name"], "--auto", "--primary",
                    "--output", internal["name"], "--mode", ext_mode["mode"],
                    "--same-as", ext["name"]]
        else:
            raise ValueError(f"unknown arrangement {mode!r} "
                             "(external-only|internal-only|extended|mirror)")
        r = self._run_xrandr(*args)
        if r.returncode != 0:
            raise RuntimeError(f"xrandr failed: {(r.stderr or r.stdout).strip()}")
        return self.arrangement()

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
            "arrangement": self.arrangement() if self.xrandr else None,
            "outputs": self.outputs(),
        }
