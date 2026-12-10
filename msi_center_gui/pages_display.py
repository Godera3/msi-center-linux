"""Display page: brightness, output mode/refresh, gamma presets, DDC/CI info."""

from PyQt6.QtCore import Qt, QSize
from PyQt6.QtGui import QColor, QIcon, QPainter, QPixmap
from PyQt6.QtWidgets import QVBoxLayout, QHBoxLayout, QLabel, QComboBox, QSlider

from msi_center_linux.color import ColorController, GAMMA_PRESETS
from msi_center_linux.display import DisplayController

from .widgets import Card, Page, hrow, make_pill, make_button, make_chip

# Swatch colour per preset (decorative; unknown presets fall back to neutral).
SWATCHES = {
    "neutral": "#f2f4f8",
    "cool": "#8fb8ff",
    "warm": "#ffb066",
    "reading": "#ffd9a0",
    "night": "#ff7a45",
}


def swatch_icon(color: str, size: int = 14) -> QIcon:
    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(QColor(255, 255, 255, 90))
    p.setBrush(QColor(color))
    p.drawEllipse(1, 1, size - 2, size - 2)
    p.end()
    return QIcon(pm)


class DisplayPage(Page):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.cc = ColorController()
        self.dc = DisplayController()
        self._active_preset = None   # local session state: gamma has no read-back API
        self._output_names = []
        self._mode_sig = None

        root = QVBoxLayout(self)
        root.setContentsMargins(28, 24, 28, 24)
        root.setSpacing(14)
        root.addLayout(self.header("Display", "Brightness, refresh rate, colour temperature"))

        # ── brightness ──
        bl_card = Card("Brightness")
        bl_row = hrow()
        sun = QLabel("☀")
        sun.setStyleSheet("font-size: 20px; color: #f5b942;")
        bl_row.addWidget(sun)
        self.brightness_slider = QSlider(Qt.Orientation.Horizontal)
        self.brightness_slider.setRange(1, 100)
        self.brightness_slider.setValue(80)
        self.brightness_slider.sliderReleased.connect(self._apply_brightness)
        self.brightness_slider.valueChanged.connect(
            lambda v: self.brightness_label.setText(f"{v}%")
            if self.brightness_slider.isSliderDown() else None)
        bl_row.addWidget(self.brightness_slider, 1)
        self.brightness_label = QLabel("—")
        self.brightness_label.setObjectName("bigValue")
        self.brightness_label.setStyleSheet("font-size: 22px;")
        self.brightness_label.setMinimumWidth(64)
        self.brightness_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        bl_row.addWidget(self.brightness_label)
        bl_card.body().addLayout(bl_row)
        self.brightness_status = QLabel("Applies when you release the slider.")
        self.brightness_status.setObjectName("subLabel")
        bl_card.body().addWidget(self.brightness_status)
        root.addWidget(bl_card)
        # ── output / mode / refresh ──
        out_card = Card("Output mode (X11)")
        self.mode_chip = make_chip("—")
        out_card.add_header_widget(self.mode_chip)
        out_row = hrow()
        out_row.addWidget(QLabel("Output"))
        self.output_combo = QComboBox()
        self.output_combo.setMinimumWidth(110)
        self.output_combo.currentIndexChanged.connect(self._on_output_changed)
        out_row.addWidget(self.output_combo)
        out_row.addWidget(QLabel("Mode"))
        self.mode_combo = QComboBox()
        out_row.addWidget(self.mode_combo, 1)
        apply_mode = make_button("Apply mode")
        apply_mode.clicked.connect(self._apply_mode)
        out_row.addWidget(apply_mode)
        out_card.body().addLayout(out_row)
        self.mode_status = QLabel("")
        self.mode_status.setObjectName("subLabel")
        out_card.body().addWidget(self.mode_status)
        root.addWidget(out_card)

        self._build_gamma_card(root)
        self._build_ddc_card(root)
        root.addStretch(1)
        self.refresh()

    def _build_gamma_card(self, root):
        card = Card("Colour temperature (gamma, X11)")
        row = QHBoxLayout()
        row.setSpacing(10)
        self.preset_buttons = {}
        for name in GAMMA_PRESETS:
            b = make_pill(name.capitalize())
            b.setIcon(swatch_icon(SWATCHES.get(name, SWATCHES["neutral"])))
            b.setIconSize(QSize(14, 14))
            b.clicked.connect(lambda c=False, p=name: self.apply_preset(p))
            row.addWidget(b)
            self.preset_buttons[name] = b
        row.addSpacing(6)
        reset_btn = make_button("Reset to neutral")
        reset_btn.clicked.connect(self.reset_gamma)
        row.addWidget(reset_btn)
        row.addStretch(1)
        card.body().addLayout(row)
        self.gamma_status = QLabel("")
        self.gamma_status.setObjectName("subLabel")
        self.gamma_status.setWordWrap(True)
        card.body().addWidget(self.gamma_status)
        # Note: xrandr gamma changes may cause a brief display flicker on some systems.
        # This is a known X11 limitation; ICC color management (colord) avoids it.
        note = QLabel("Note: xrandr gamma changes may cause a brief flicker. "
                      "For flicker-free color management, use ICC profiles with colord.")
        note.setObjectName("subLabel")
        note.setWordWrap(True)
        card.body().addWidget(note)
        root.addWidget(card)

    def _build_ddc_card(self, root):
        ddc_card = Card("External monitors (DDC/CI)")
        self.ddc_chip = make_chip("—")
        ddc_card.add_header_widget(self.ddc_chip)
        self.ddc_info = QLabel("")
        self.ddc_info.setWordWrap(True)
        self.ddc_info.setObjectName("subLabel")
        ddc_card.body().addWidget(self.ddc_info)
        root.addWidget(ddc_card)
    # ── actions ──
    def _apply_brightness(self):
        pct = self.brightness_slider.value()
        self.async_write(lambda: self.dc.set_brightness_percent(pct),
                         self.brightness_status,
                         on_done=lambda got: self.brightness_status.setText(
                             f"Brightness {got}% ({self.dc.brightness}/{self.dc.max_brightness})"))

    def _on_output_changed(self, _idx):
        self._fill_modes()

    def _mode_items(self):
        name = self.output_combo.currentText()
        items = []
        for o in self.dc.outputs():
            if o["name"] == name and o["connected"]:
                for m in o["modes"]:
                    label = f"{m['mode']} @ {m['rate']:g} Hz" + ("  (current)" if m["current"] else "")
                    items.append((label, (m["mode"], m["rate"]), bool(m["current"])))
        return name, items

    def _fill_modes(self):
        """Rebuild the mode list only when it changed; keep the user's selection."""
        name, items = self._mode_items()
        sig = (name, tuple(label for label, _d, _c in items))
        if sig == self._mode_sig:
            return
        keep = self.mode_combo.currentData() if self._mode_sig and self._mode_sig[0] == name else None
        self._mode_sig = sig
        self.mode_combo.blockSignals(True)
        self.mode_combo.clear()
        pick = 0
        for i, (label, data, is_cur) in enumerate(items):
            self.mode_combo.addItem(label, data)
            if keep is not None and data == keep:
                pick = i
            elif keep is None and is_cur:
                pick = i
        if items:
            self.mode_combo.setCurrentIndex(pick)
        self.mode_combo.blockSignals(False)

    def _apply_mode(self):
        name = self.output_combo.currentText()
        data = self.mode_combo.currentData()
        if not name or not data:
            self.mode_status.setText("no output/mode selected")
            self.notify("No output/mode selected", "bad")
            return
        mode, rate = data
        self.async_write(lambda: self.dc.set_mode(name, mode, rate), self.mode_status,
                         on_done=lambda _: self.mode_status.setText(
                             f"{name} → {mode} @ {rate:g} Hz"))

    def apply_preset(self, preset):
        def _done(r):
            self.gamma_status.setText(r[1])
            if r[0]:
                self._active_preset = preset
        self.async_write(lambda: self.cc.apply_preset(preset), self.gamma_status, on_done=_done)

    def reset_gamma(self):
        def _done(r):
            self.gamma_status.setText(r[1])
            if r[0]:
                self._active_preset = None
        self.async_write(lambda: self.cc.reset(), self.gamma_status, on_done=_done)
    def refresh(self):
        # brightness
        if self.dc.brightness_supported:
            self.brightness_slider.setEnabled(True)
            if not self.brightness_slider.isSliderDown():
                pct = self.dc.brightness_percent
                self.brightness_slider.blockSignals(True)
                self.brightness_slider.setValue(pct)
                self.brightness_slider.blockSignals(False)
                self.brightness_label.setText(f"{pct}%")
        else:
            self.brightness_label.setText("—")
            self.brightness_status.setText("no backlight device")
            self.brightness_slider.setEnabled(False)

        # outputs (rebuild combos only if the set of outputs changed)
        try:
            outs = self.dc.connected_outputs()
            names = [o["name"] for o in outs]
            if names != self._output_names:
                self._output_names = names
                self.output_combo.blockSignals(True)
                self.output_combo.clear()
                for n in names:
                    self.output_combo.addItem(n)
                self.output_combo.blockSignals(False)
                self._mode_sig = None
            self._fill_modes()
            cur = next((o for o in outs if o["name"] == self.output_combo.currentText()), None)
            if cur:
                m = next((m for m in cur["modes"] if m["current"]), None)
                if m:
                    self.mode_chip.setText(f"{m['mode']} @ {m['rate']:g} Hz")
                    self.mode_status.setText(f"{cur['name']}: {m['mode']} @ {m['rate']:g} Hz")
                else:
                    self.mode_chip.setText("—")
                    self.mode_status.setText(f"{cur['name']}: ?")
            elif not outs:
                self.mode_chip.setText("no output")
                self.mode_status.setText("no connected X11 outputs (Wayland?)")
        except Exception as e:
            self.mode_status.setText(f"xrandr error: {e}")

        # gamma / ddc info
        st = self.cc.status()
        for name, btn in self.preset_buttons.items():
            btn.setChecked(name == self._active_preset)
        if st["x11_gamma_available"]:
            self.gamma_status.setText(
                f"X11 gamma on: {', '.join(st['outputs']) or 'no outputs'}. Resets on re-login.")
        else:
            self.gamma_status.setText(f"Gamma presets need X11 (session: {st['session_type']}).")
        for b in self.preset_buttons.values():
            b.setEnabled(bool(st["x11_gamma_available"]))

        if st["ddcutil_available"]:
            displays = st["ddc_displays"]
            self.ddc_chip.setText(f"{len(displays)} detected")
            self.ddc_info.setText(
                "Detected: " + ", ".join(d.get("monitor", d.get("id", "?")) for d in displays)
                if displays else "ddcutil installed, no DDC/CI displays detected.")
        else:
            self.ddc_chip.setText("ddcutil missing")
            self.ddc_info.setText("ddcutil not installed — DDC/CI control unavailable. "
                                  "CLI: msi-center-linux color --ddc-set …")
