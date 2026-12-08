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
import shutil
import subprocess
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


class ColorController:
    def __init__(self):
        self.session_type = os.environ.get("XDG_SESSION_TYPE", "unknown")
        self.xrandr = shutil.which("xrandr")
        self.ddcutil = shutil.which("ddcutil")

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
    def ddcutil_detect(self) -> List[Dict[str, str]]:
        out = _run([self.ddcutil, "detect"]) if self.ddcutil else None
        displays = []
        if not out:
            return displays
        current: Dict[str, str] = {}
        for line in out.splitlines():
            line = line.strip()
            if line.startswith("Display "):
                if current:
                    displays.append(current)
                current = {"id": line.split()[-1]}
            elif ":" in line and current:
                k, _, v = line.partition(":")
                current[k.strip().lower()] = v.strip()
        if current:
            displays.append(current)
        return displays

    def ddcutil_get(self, display: int, feature: str) -> Optional[str]:
        if not self.ddcutil:
            return None
        return _run([self.ddcutil, "getvcp", feature, "-d", str(display)])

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
