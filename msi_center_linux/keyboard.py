"""
Keyboard backlight control for MSI laptops.
Uses the msiacpi::kbd_backlight LED interface (levels 0-3).
"""

import subprocess
from pathlib import Path
from typing import Optional
from enum import IntEnum
from .ec import MSIECController


class BacklightLevel(IntEnum):
    """Keyboard backlight levels."""
    OFF = 0
    LOW = 1
    MEDIUM = 2
    HIGH = 3


class KeyboardBacklight:
    """Controls single-zone keyboard backlight via msiacpi LED interface."""
    
    LED_PATH = Path("/sys/devices/platform/msi-ec/leds/msiacpi::kbd_backlight")
    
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
    def current_level(self) -> BacklightLevel:
        """Get current backlight level."""
        level = int((self.LED_PATH / "brightness").read_text().strip())
        return BacklightLevel(level)
    
    def set_level(self, level: BacklightLevel) -> bool:
        """
        Set keyboard backlight level (requires root).
        Uses pkexec to write to sysfs.
        """
        if not 0 <= level <= self._max_brightness:
            raise ValueError(f"Level must be 0-{self._max_brightness}, got {level}")
        
        try:
            subprocess.run(
                ["pkexec", "tee", str(self.LED_PATH / "brightness")],
                input=str(level).encode(),
                check=True,
                capture_output=True
            )
            return True
        except subprocess.CalledProcessError as e:
            raise RuntimeError(f"Failed to set backlight: {e.stderr.decode()}")
    
    def increase(self) -> BacklightLevel:
        """Increase backlight by one level."""
        new_level = min(self.current_level + 1, BacklightLevel(self._max_brightness))
        self.set_level(new_level)
        return new_level
    
    def decrease(self) -> BacklightLevel:
        """Decrease backlight by one level."""
        new_level = max(self.current_level - 1, BacklightLevel.OFF)
        self.set_level(new_level)
        return new_level
    
    def toggle(self) -> BacklightLevel:
        """Toggle between off and last non-zero level."""
        if self.current_level == BacklightLevel.OFF:
            self.set_level(BacklightLevel.MEDIUM)
            return BacklightLevel.MEDIUM
        else:
            self.set_level(BacklightLevel.OFF)
            return BacklightLevel.OFF
    
    @property
    def is_on(self) -> bool:
        return self.current_level != BacklightLevel.OFF
    
    def __str__(self) -> str:
        level_names = {0: "Off", 1: "Low", 2: "Medium", 3: "High"}
        return f"Keyboard Backlight: {level_names.get(self.current_level, 'Unknown')} ({self.current_level}/{self._max_brightness})"