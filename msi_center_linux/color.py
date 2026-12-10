"""
Display colour control — the practical Linux subset of MSI "True Color".

Two paths:
  1. xrandr gamma ramps on any X11 output (built in, no extra deps).
     Gamma presets only shift channel gain; they are NOT an ICC
     color-managed pipeline, but they are the honest equivalent of the
     warm/cool/sRGB presets for the internal panel.
  2. ddcutil DDC/CI for external monitors (brightness, contrast,
     colour preset). Used only if ddcutil is installed and a DDC-capable
     external display is detected. Internal eDP panels don't do DDC/CI.

On Wayland neither xrandr nor most of this works — detect and report
that honestly instead of failing silently.
"""

import os
import re
import shutil
import subprocess
import time
from typing import Dict, List, Optional, Tuple

GAMMA_PRESETS: Dict[str, Tuple[float, float, float]] = {
    "neutral": (1.0, 1.0, 1.0),
    "cool":    (0.92, 0.96, 1.00),
    "warm":    (1.00, 0.92, 0.78),
    "reading": (1.00, 0.85, 0.65),
    "night":   (1.00, 0.78, 0.55),
}


def _run(cmd: List[str], timeout: int = 5) -> Optional[str]:
    try:
        r = subprocess.run(cmd, capture_output=True, text=True,
                           check=True, timeout=timeout)
        return r.stdout
    except Exception:
        return None


def parse_vcp(out: str) -> Optional[Dict[str, object]]:
    """Parse `ddcutil getvcp` output into {code, name, cur, max}.

    Example line:
      VCP code 0x10 (Brightness)  : current value =  50, max value = 100
    """
    if not out:
        return None
    m = re.search(r"VCP code (0x[0-9a-fA-F]+) \(([^)]+)\).*?"
                  r"current value\s*=\s*(\d+),\s*max value\s*=\s*(\d+)", out, re.S)
    if not m:
        return None
    return {"code": m.group(1), "name": m.group(2).strip(),
            "cur": int(m.group(3)), "max": int(m.group(4))}


class ColorController:
    # ddcutil detect scans the whole i2c bus and takes over a second, so it
    # must never run inside the GUI's 2 s refresh loop — cache it.
    DDC_DETECT_TTL = 60.0

    def __init__(self):
        self.session_type = os.environ.get("XDG_SESSION_TYPE", "unknown")
        self.xrandr = shutil.which("xrandr")
        self.ddcutil = shutil.which("ddcutil")
        self._ddc_cache: Optional[Tuple[float, List[Dict[str, str]]]] = None

    # ── session / capabilities ─────────────────────────────
    @property
    def x11_available(self) -> bool:
        return self.session_type == "x11" and self.xrandr is not None

    @property
    def ddcutil_available(self) -> bool:
        return self.ddcutil is not None

    def connected_outputs(self) -> List[str]:
        """Names of connected X11 outputs (empty on Wayland)."""
        out = _run(["xrandr", "--query"]) if self.xrandr else None
        if not out:
            return []
        names = []
        for line in out.splitlines():
            if " connected" in line:
                names.append(line.split()[0])
        return names

    # ── gamma presets ──────────────────────────────────────
    def apply_preset(self, preset: str, output: Optional[str] = None) -> Tuple[bool, str]:
        preset = preset.lower()
        if preset not in GAMMA_PRESETS:
            return False, f"unknown preset '{preset}'. Choose from: {', '.join(GAMMA_PRESETS)}"
        if not self.x11_available:
            return False, f"gamma presets need an X11 session with xrandr (session: {self.session_type})"
        gamma = GAMMA_PRESETS[preset]
        targets = [output] if output else self.connected_outputs()
        if not targets:
            return False, "no connected outputs found"
        spec = ":".join(f"{v:.2f}" for v in gamma)
        ok = True
        detail = []
        for out in targets:
            r = subprocess.run(
                ["xrandr", "--output", out, "--gamma", spec],
                capture_output=True, text=True,
            )
            if r.returncode == 0:
                detail.append(f"{out}={spec}")
            else:
                ok = False
                detail.append(f"{out}=FAILED ({r.stderr.strip()})")
        return ok, ", ".join(detail)

    def reset(self) -> Tuple[bool, str]:
        return self.apply_preset("neutral")

    # ── DDC/CI (external monitors) ─────────────────────────
    def ddcutil_detect(self, force: bool = False) -> List[Dict[str, str]]:
        """Detect DDC/CI displays. Cached for DDC_DETECT_TTL seconds because
        a raw `ddcutil detect` blocks for >1 s on the i2c bus (GUI stutter)."""
        now = time.monotonic()
        if (not force and self._ddc_cache
                and now - self._ddc_cache[0] < self.DDC_DETECT_TTL):
            return self._ddc_cache[1]
        out = _run([self.ddcutil, "detect"], timeout=15) if self.ddcutil else None
        displays = []
        if not out:
            self._ddc_cache = (now, displays)
            return displays
        current: Dict[str, str] = {}
        for line in out.splitlines():
            line = line.strip()
            if line.startswith("Display "):
                if current:
                    displays.append(current)
                # "Display 1:" -> id "1" (strip the colon)
                current = {"id": line.split()[-1].rstrip(":")}
            elif ":" in line and current:
                k, _, v = line.partition(":")
                current[k.strip().lower()] = v.strip()
        if current:
            displays.append(current)
        self._ddc_cache = (now, displays)
        return displays

    def ddcutil_get(self, display: int, feature: str) -> Optional[str]:
        if not self.ddcutil:
            return None
        return _run([self.ddcutil, "getvcp", feature, "-d", str(display)])

    def ddcutil_vcp(self, display: int, feature: str) -> Optional[Dict[str, object]]:
        """Read a VCP feature and parse it into {code, name, cur, max}."""
        return parse_vcp(self.ddcutil_get(display, feature) or "")

    def ddc_summary(self, force: bool = False) -> List[Dict[str, object]]:
        """Detected displays enriched with model/bus/VCP + live brightness
        (0x10) and contrast (0x12) readings. Heavy: call once per page view,
        never from a periodic refresh."""
        summary = []
        for d in self.ddcutil_detect(force=force):
            try:
                disp_id = int(d.get("id", "0") or 0)
            except ValueError:
                disp_id = 0
            entry: Dict[str, object] = {
                "id": d.get("id"),
                "model": d.get("model") or "unknown model",
                "manufacturer": d.get("mfg id") or "?",
                "serial": d.get("serial number") or "?",
                "i2c_bus": d.get("i2c bus"),
                "drm_connector": d.get("drm connector"),
                "vcp_version": d.get("vcp version"),
            }
            if disp_id:
                entry["brightness"] = self.ddcutil_vcp(disp_id, "10")   # 0x10 luminance
                entry["contrast"] = self.ddcutil_vcp(disp_id, "12")     # 0x12 contrast
            summary.append(entry)
        return summary

    def ddc_set_brightness(self, display: int, percent: int) -> Tuple[bool, str]:
        """Set display brightness as 0-100 % via VCP 0x10 (read max first)."""
        vcp = self.ddcutil_vcp(display, "10")
        if not vcp:
            return False, f"could not read VCP 0x10 on display {display}"
        value = max(0, min(100, int(percent))) * int(vcp["max"]) // 100
        return self.ddcutil_set(display, "10", value)

    def ddcutil_set(self, display: int, feature: str, value: int) -> Tuple[bool, str]:
        if not self.ddcutil:
            return False, "ddcutil is not installed (install ddcutil for external-monitor control)"
        r = subprocess.run(
            [self.ddcutil, "setvcp", feature, str(value), "-d", str(display)],
            capture_output=True, text=True,
        )
        if r.returncode == 0:
            return True, f"display {display} VCP {feature} -> {value}"
        return False, (r.stderr or r.stdout).strip()

    def status(self) -> Dict[str, object]:
        return {
            "session_type": self.session_type,
            "x11_gamma_available": self.x11_available,
            "outputs": self.connected_outputs() if self.x11_available else [],
            "presets": list(GAMMA_PRESETS),
            "ddcutil_available": self.ddcutil_available,
            "ddc_displays": self.ddcutil_detect() if self.ddcutil_available else [],
            "note": ("Gamma presets apply to X11 only and reset on relogin/xrandr --auto. "
                     "Full ICC color management needs a color sensor and colord."),
        }
