"""Keyboard backlight page (single-zone msiacpi::kbd_backlight, 4 levels)."""

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QVBoxLayout, QHBoxLayout, QLabel, QSlider

from msi_center_linux.keyboard import KeyboardBacklight

from .widgets import Card, Page, KeyboardGlyph, make_pill, make_chip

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

        root = QVBoxLayout(self)
        root.setContentsMargins(28, 24, 28, 24)
        root.setSpacing(14)
        root.addLayout(self.header("Keyboard", "Single-zone backlight (msiacpi::kbd_backlight)"))

        prev_card = Card("Preview")
        self.level_chip = make_chip("—")
        prev_card.add_header_widget(self.level_chip)
        self.glyph = KeyboardGlyph()
        self.glyph.setMinimumHeight(170)
        prev_card.body().addWidget(self.glyph, 1)
        root.addWidget(prev_card, 3)

        card = Card("Backlight level")
        row = QHBoxLayout()
        row.setSpacing(12)
        self.buttons = {}
        for label, level in LEVELS:
            b = make_pill(label)
            b.clicked.connect(lambda c=False, l=level: self.set_level(l))
            row.addWidget(b)
            self.buttons[level] = b
        row.addStretch(1)
        card.body().addLayout(row)

        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.setMinimum(0)
        self.slider.setMaximum(3)
        self.slider.setSingleStep(1)
        self.slider.setPageStep(1)
        self.slider.setTickPosition(QSlider.TickPosition.TicksBelow)
        self.slider.setTickInterval(1)
        self.slider.sliderReleased.connect(self._on_slider_released)
        self.slider.valueChanged.connect(self._on_slider_moved)
        card.body().addWidget(self.slider)

        self.status = QLabel("")
        self.status.setObjectName("subLabel")
        card.body().addWidget(self.status)
        note = QLabel("This model's EC exposes 4 backlight levels (0-3, max_brightness=3 in the "
                      "msi-ec driver). There is no 5th level from Linux, and no per-key RGB. "
                      "Changes go through the whitelisted helper (no password once installed).")
        note.setObjectName("subLabel")
        note.setWordWrap(True)
        card.body().addWidget(note)
        root.addWidget(card, 2)
        root.addStretch(1)
        self.refresh()

    def _on_slider_moved(self, v):
        # live preview + label while dragging; the hardware write waits for release
        self.glyph.set_level(v, self.slider.maximum())
        if self.slider.isSliderDown():
            self.level_chip.setText(LEVEL_NAME.get(v, str(v)))

    def set_level(self, level):
        if not self.kb:
            self.status.setText(self.error or "keyboard backlight unavailable")
            return
        self.glyph.set_level(level, self.slider.maximum())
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
            for level, btn in self.buttons.items():
                btn.setChecked(level == current)
            if not self.slider.isSliderDown():
                self.slider.blockSignals(True)
                self.slider.setMaximum(max_level)
                self.slider.setValue(current)
                self.slider.blockSignals(False)
                self.glyph.set_level(current, max_level)
                self.level_chip.setText(LEVEL_NAME.get(current, str(current)))
            if not self._workers or all(w.isFinished() for w in self._workers):
                self.status.setText(f"Current: {LEVEL_NAME.get(current, current)} ({current}/{max_level})")
        except Exception as e:
            self.status.setText(f"read failed: {e}")
