"""
MSI EC (Embedded Controller) interface via the msi-ec kernel module.

Attribute semantics verified against the msi-ec 0.13 source
(/usr/src/msi_ec-0.13/msi-ec.c) on this machine:

- shift_mode:    eco | comfort | turbo (read from available_shift_modes)
- fan_mode:      auto | silent | advanced
- cooler_boost:  on/off (kstrtobool: on/off/1/0/y/n)
- super_battery: on/off (80% charge limit)
- webcam:        on/off (EC webcam toggle)
- fn_key/win_key: NOT locks. They swap the physical Fn and Win key
                  positions ("left"/"right"). One EC bit controls both;
                  fn_key reports the inverse of win_key.
- fw_version / fw_release_date: read-only
"""

import os
import shutil
import subprocess
import threading
from pathlib import Path
from typing import List, Optional
from dataclasses import dataclass
from enum import Enum

from ._ec_write import classify

MSI_EC_BASE = Path("/sys/devices/platform/msi-ec")

# One pkexec at a time per process: concurrent requests make the polkit
# agent dismiss all but one dialog ("Request dismissed"), which surfaced as
# random password prompts / stuck writes when the GUI fired several writes.
_PKEXEC_LOCK = threading.Lock()

# The polkit rule only trusts the system helper paths. ~/.local/bin shadows
# them in PATH, and handing pkexec a user-writable path makes polkit ask for
# a password — so resolve the trusted paths explicitly, never `which` first.
TRUSTED_HELPERS = (
    "/usr/local/bin/msi-center-ec-write",
    "/usr/bin/msi-center-ec-write",
)


def _find_helper() -> Optional[str]:
    for p in TRUSTED_HELPERS:
        if os.path.isfile(p) and os.access(p, os.X_OK):
            return p
    return shutil.which("msi-center-ec-write")


class ShiftMode(Enum):
    ECO = "eco"
    COMFORT = "comfort"
    TURBO = "turbo"


class FanMode(Enum):
    AUTO = "auto"
    SILENT = "silent"
    ADVANCED = "advanced"


@dataclass
class ThermalData:
    cpu_temp: int
    cpu_fan_rpm: int
    gpu_temp: int
    gpu_fan_rpm: int


def pkexec_write(path: Path, value: str, timeout: float = 60.0) -> None:
    """Write a value to a root-owned sysfs file.

    Root (e.g. the systemd fan service) writes directly. Otherwise the
    whitelisted helper (msi-center-ec-write) is used when the target is
    on its whitelist, so the polkit rule grants passwordless access to
    exactly those writes. Anything else falls back to pkexec+tee, which
    will prompt for a password.
    """
    path = Path(path)
    value = str(value)

    if os.geteuid() == 0:
        try:
            path.write_text(value)
        except OSError as e:
            raise RuntimeError(f"Failed to write {path}: {e}") from e
        return

    helper = _find_helper()
    try:
        with _PKEXEC_LOCK:
            if helper and classify(str(path), value) is not None:
                cmd = ["pkexec", helper, str(path), value]
                result = subprocess.run(cmd, capture_output=True, timeout=timeout,
                                        stdin=subprocess.DEVNULL)
            else:
                cmd = ["pkexec", "tee", str(path)]
                # input= supplies stdin; passing stdin=DEVNULL alongside it
                # makes subprocess.run raise ValueError on Python 3.12+.
                result = subprocess.run(cmd, input=value.encode(), capture_output=True,
                                        timeout=timeout)
    except FileNotFoundError:
        raise RuntimeError("pkexec is not installed — cannot elevate sysfs writes")
    except subprocess.TimeoutExpired:
        raise RuntimeError(f"Timed out writing {path} (polkit agent did not answer)")

    if result.returncode != 0:
        detail = (result.stderr.decode(errors="replace").strip()
                  if result.stderr else f"exit {result.returncode}")
        raise RuntimeError(f"Failed to write {path}: {detail}")


class MSIECController:
    """Interface to the MSI Embedded Controller via msi-ec sysfs."""

    def __init__(self, base_path: Path = MSI_EC_BASE):
        self.base = Path(base_path)
        if not self.base.exists():
            raise RuntimeError(
                "msi-ec kernel module not loaded or device not found "
                f"({self.base} missing)"
            )
        self._verify_interface()

    def _verify_interface(self) -> None:
        required = [
            "shift_mode",
            "fan_mode",
            "cooler_boost",
            "super_battery",
            "cpu/realtime_temperature",
            "cpu/realtime_fan_speed",
            "gpu/realtime_temperature",
            "gpu/realtime_fan_speed",
        ]
        missing = [e for e in required if not (self.base / e).exists()]
        if missing:
            raise RuntimeError(f"msi-ec is missing entries: {', '.join(missing)}")

    def _read(self, path: str) -> str:
        try:
            return (self.base / path).read_text().strip()
        except OSError as e:
            raise RuntimeError(f"Failed to read {path}: {e}") from e

    def _write(self, path: str, value: str) -> None:
        pkexec_write(self.base / path, value)

    # ── Shift mode ─────────────────────────────────────────────
    @property
    def available_shift_modes(self) -> List[ShiftMode]:
        return [ShiftMode(m) for m in self._read("available_shift_modes").split()]

    @property
    def shift_mode(self) -> ShiftMode:
        return ShiftMode(self._read("shift_mode"))

    @shift_mode.setter
    def shift_mode(self, mode: ShiftMode) -> None:
        self._write("shift_mode", mode.value)

    # ── Fan mode ───────────────────────────────────────────────
    @property
    def available_fan_modes(self) -> List[FanMode]:
        return [FanMode(m) for m in self._read("available_fan_modes").split()]

    @property
    def fan_mode(self) -> FanMode:
        return FanMode(self._read("fan_mode"))

    @fan_mode.setter
    def fan_mode(self, mode: FanMode) -> None:
        self._write("fan_mode", mode.value)

    # ── Cooler Boost ───────────────────────────────────────────
    @property
    def cooler_boost(self) -> bool:
        return self._read("cooler_boost") == "on"

    @cooler_boost.setter
    def cooler_boost(self, enabled: bool) -> None:
        self._write("cooler_boost", "on" if enabled else "off")

    # ── Super Battery (80% charge limit) ───────────────────────
    @property
    def super_battery(self) -> bool:
        return self._read("super_battery") == "on"

    @super_battery.setter
    def super_battery(self, enabled: bool) -> None:
        self._write("super_battery", "on" if enabled else "off")

    # ── Fn/Win swap ────────────────────────────────────────────
    @property
    def fn_key_side(self) -> str:
        """Where the Fn key physically sits: 'left' or 'right'."""
        return self._read("fn_key")

    @fn_key_side.setter
    def fn_key_side(self, side: str) -> None:
        side = side.lower()
        if side not in ("left", "right"):
            raise ValueError("fn_key side must be 'left' or 'right'")
        self._write("fn_key", side)

    @property
    def win_key_side(self) -> str:
        """Where the Windows key physically sits: 'left' or 'right'."""
        return self._read("win_key")

    @win_key_side.setter
    def win_key_side(self, side: str) -> None:
        side = side.lower()
        if side not in ("left", "right"):
            raise ValueError("win_key side must be 'left' or 'right'")
        self._write("win_key", side)

    @property
    def fn_win_swapped(self) -> bool:
        """True when Fn and Win are swapped relative to factory default."""
        return self.fn_key_side == "left"

    def swap_fn_win(self, swapped: bool) -> None:
        """Swap or unswap the Fn and Windows keys.

        The EC exposes one bit behind both sysfs entries; writing either
        side performs the same swap. Factory default: Fn on the right,
        Win on the left.
        """
        self.fn_key_side = "left" if swapped else "right"

    # ── Webcam ─────────────────────────────────────────────────
    @property
    def webcam_enabled(self) -> bool:
        return self._read("webcam") == "on"

    @webcam_enabled.setter
    def webcam_enabled(self, enabled: bool) -> None:
        self._write("webcam", "on" if enabled else "off")

    @property
    def webcam_blocked(self) -> bool:
        """Hardware/firmware webcam block state (read-only)."""
        try:
            return self._read("webcam_block") == "on"
        except RuntimeError:
            return False

    # ── Thermal monitoring ─────────────────────────────────────
    def get_thermal_data(self) -> ThermalData:
        return ThermalData(
            cpu_temp=int(self._read("cpu/realtime_temperature")),
            cpu_fan_rpm=int(self._read("cpu/realtime_fan_speed")),
            gpu_temp=int(self._read("gpu/realtime_temperature")),
            gpu_fan_rpm=int(self._read("gpu/realtime_fan_speed")),
        )

    @property
    def cpu_temp(self) -> int:
        return int(self._read("cpu/realtime_temperature"))

    @property
    def cpu_fan_rpm(self) -> int:
        return int(self._read("cpu/realtime_fan_speed"))

    @property
    def gpu_temp(self) -> int:
        return int(self._read("gpu/realtime_temperature"))

    @property
    def gpu_fan_rpm(self) -> int:
        return int(self._read("gpu/realtime_fan_speed"))

    # ── Firmware info ──────────────────────────────────────────
    @property
    def fw_version(self) -> str:
        return self._read("fw_version")

    @property
    def fw_release_date(self) -> str:
        return self._read("fw_release_date")
