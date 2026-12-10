"""Keyboard backlight page (single-zone msiacpi::kbd_backlight)."""

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QVBoxLayout, QHBoxLayout, QLabel, QSlider

from msi_center_linux.keyboard import KeyboardBacklight

from .widgets import Card, Page, KeyboardGlyph, make_pill, make_chip

# The EC LED max_brightness is 3 on this model: 0=off, 1≈33%, 2≈66%, 3=100%.
# The hardware key cycles 0→3→2→1→0 (on at full, then down, then off).
LEVELS = [("Off", 0), ("33%", 1), ("66%", 2), ("100%", 3)]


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

        # ── preview ──
        prev_card = Card("Preview")
        self.level_chip = make_chip("— / 3")
        prev_card.add_header_widget(self.level_chip)
        self.glyph = KeyboardGlyph()
        self.glyph.setMinimumHeight(170)
        prev_card.body().addWidget(self.glyph, 1)
        root.addWidget(prev_card, 3)

        # ── controls ──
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
        # live preview while dragging (no hardware write until release)
        self.slider.valueChanged.connect(
            lambda v: self.glyph.set_level(v, self.slider.maximum()))
        card.body().addWidget(self.slider)

        self.status = QLabel("")
        self.status.setObjectName("subLabel")
        card.body().addWidget(self.status)
        note = QLabel("Single-zone backlight only — this EC exposes no per-key RGB. "
                      "Changes go through the whitelisted pkexec helper (msi-center-ec-write), "
                      "so no password is prompted once installed.")
        note.setObjectName("subLabel")
        note.setWordWrap(True)
        card.body().addWidget(note)
        root.addWidget(card, 2)
        root.addStretch(1)
        self.refresh()
    def set_level(self, level):
        if not self.kb:
            self.status.setText(self.error or "keyboard backlight unavailable")
            return
        self.glyph.set_level(level, self.slider.maximum())
        self.async_write(lambda: self.kb.set_level(level), self.status,
                         on_done=lambda _: self.status.setText(f"Level set to {level}"))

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
            # don't fight the user while they drag the slider
            if not self.slider.isSliderDown():
                self.slider.blockSignals(True)
                self.slider.setMaximum(max_level)
                self.slider.setValue(current)
                self.slider.blockSignals(False)
                self.glyph.set_level(current, max_level)
            self.level_chip.setText(f"{current} / {max_level}")
            if not self._workers or all(w.isFinished() for w in self._workers):
                self.status.setText(f"Current level: {current}/{max_level}")
        except Exception as e:
            self.status.setText(f"read failed: {e}")
