"""Keyboard backlight page — Cockpit edition (single-zone, 4 levels, 0–3).

A backlit keyboard preview, a glyph-driven level picker and a tick slider.
Same contract as before: hardware writes are async and happen on release /
click, the level is clamped to the EC's max, and the status line is not
overwritten while a write is in flight."""

from __future__ import annotations

from PyQt6.QtWidgets import QVBoxLayout

from msi_center_linux.keyboard import KeyboardBacklight

from .instruments import KeyboardPreview, LevelPicker
from .widgets import Card, Chip, GlowSlider, Label, Page

LEVELS = [("Off", 0), ("Low", 1), ("Medium", 2), ("High", 3)]
LEVEL_NAME = {v: k for k, v in LEVELS}


class KeyboardPage(Page):
    def __init__(self, parent=None):
        super().__init__(parent)
        try:
            self.kb = KeyboardBacklight()
            self.error = None
        except Exception as e:
            self.kb = None
            self.error = str(e)

        root = self.scrolled_root(spacing=12)
        head = self.header("Keyboard", "Single-zone backlight (msiacpi::kbd_backlight)")
        self.level_chip = Chip("—", "neutral", dot=True)
        head.add_right(self.level_chip)
        root.addWidget(head)

        prev = Card("Preview", hero=True)
        self.preview = KeyboardPreview()
        self.preview.setMinimumHeight(200)
        prev.body().addWidget(self.preview, 1)
        root.addWidget(prev, 4)

        card = Card("Backlight level")
        self.picker = LevelPicker(3)
        self.picker.levelChosen.connect(self.set_level)
        card.body().addWidget(self.picker)

        self.slider = GlowSlider(0, 3, 0)
        self.slider.setTicks([(v, k) for k, v in LEVELS])
        self.slider.setFormatter(lambda v: LEVEL_NAME.get(v, str(v)))
        self.slider.sliderReleased.connect(self._on_slider_released)
        self.slider.valueChanged.connect(self._on_slider_moved)
        card.body().addWidget(self.slider)

        self.status = Label("", "sub")
        card.body().addWidget(self.status)
        card.body().addWidget(Label(
            "This model's EC exposes 4 backlight levels (0-3, max_brightness=3 in the msi-ec driver). "
            "There is no 5th level from Linux, and no per-key RGB. Changes go through the whitelisted "
            "helper (no password once installed).", "sub", wrap=True))
        root.addWidget(card, 3)
        root.addStretch(0)
        self.refresh()

    def _on_slider_moved(self, v):
        # live preview + label while dragging; the hardware write waits for release
        self.preview.set_level(v, self.slider.maximum())
        if self.slider.isSliderDown():
            self.level_chip.set(LEVEL_NAME.get(v, str(v)), "accent" if v else "neutral")

    def set_level(self, level):
        if not self.kb:
            self.status.setText(self.error or "keyboard backlight unavailable")
            return
        level = max(0, min(int(level), self.slider.maximum()))     # clamp 0..max
        self.preview.set_level(level, self.slider.maximum())
        self.picker.set_level(level)
        name = LEVEL_NAME.get(level, str(level))
        self.async_write(lambda: self.kb.set_level(level), self.status,
                         on_done=lambda _: self.status.setText(f"Backlight set to {name}"))

    def _on_slider_released(self):
        self.set_level(self.slider.value())

    def refresh(self):
        if not self.kb:
            self.status.setText(self.error or "keyboard backlight unavailable")
            return
        try:
            current = self.kb.current_level
            max_level = self.kb.max_level
            self.picker.set_max(max_level)
            self.picker.set_level(current)
            if not self.slider.isSliderDown():
                self.slider.blockSignals(True)
                self.slider.setMaximum(max_level)
                self.slider.setValue(current)
                self.slider.blockSignals(False)
                self.preview.set_level(current, max_level)
                self.level_chip.set(LEVEL_NAME.get(current, str(current)), "accent" if current else "neutral")
            if not self._workers or all(w.isFinished() for w in self._workers):
                self.status.setText(f"Current: {LEVEL_NAME.get(current, current)} ({current}/{max_level})")
        except Exception as e:
            self.status.setText(f"read failed: {e}")
