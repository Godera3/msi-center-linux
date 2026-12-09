"""
Keyboard backlight control for MSI laptops.
Uses the msiacpi::kbd_backlight LED interface (levels 0-3).
"""

from pathlib import Path
from typing import Optional
from enum import IntEnum
from .ec import MSIECController, pkexec_write


class BacklightLevel(IntEnum):
    """Keyboard backlight levels."""
    OFF = 0
    LOW = 1
    MEDIUM = 2
    HIGH = 3


class KeyboardBacklight:
    """Controls single-zone keyboard backlight via msiacpi LED interface."""
    
    LED_PATH = Path("/sys/class/leds/msiacpi::kbd_backlight")

    def __init__(self, ec: Optional[MSIECController] = None):
        self.ec = ec or MSIECController()
        if not self.LED_PATH.exists():
            raise RuntimeError("Keyboard backlight LED interface not found")
        self._max_brightness = int((self.LED_PATH / "max_brightness").read_text().strip())

    @property
    def max_level(self) -> int:
        """Maximum brightness level (typically 3)."""
        return self._max_brightness

    @property
    def current_level(self) -> int:
        """Get current backlight level, clamped to the hardware range."""
        level = int((self.LED_PATH / "brightness").read_text().strip())
        return max(0, min(level, self._max_brightness))

    def set_level(self, level) -> bool:
        """
        Set keyboard backlight level (requires root).
        Uses the whitelisted pkexec helper to write to sysfs.
        """
        level = int(level)
        if not 0 <= level <= self._max_brightness:
            raise ValueError(f"Level must be 0-{self._max_brightness}, got {level}")

        pkexec_write(self.LED_PATH / "brightness", str(level))
        return True

    def increase(self) -> int:
        """Increase backlight by one level."""
        new_level = min(self.current_level + 1, self._max_brightness)
        self.set_level(new_level)
        return new_level

    def decrease(self) -> int:
        """Decrease backlight by one level."""
        new_level = max(self.current_level - 1, 0)
        self.set_level(new_level)
        return new_level

    def toggle(self) -> int:
        """Toggle between off and medium."""
        if self.current_level == 0:
            new_level = min(2, self._max_brightness)
        else:
            new_level = 0
        self.set_level(new_level)
        return new_level

    @property
    def is_on(self) -> bool:
        return self.current_level != 0

    def __str__(self) -> str:
        level_names = {0: "Off", 1: "Low", 2: "Medium", 3: "High"}
        cur = self.current_level
        return f"Keyboard Backlight: {level_names.get(cur, 'Level %d' % cur)} ({cur}/{self._max_brightness})"