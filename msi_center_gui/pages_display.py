"""Display page: brightness, output mode/refresh, gamma presets, DDC/CI info."""

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QVBoxLayout, QLabel, QComboBox, QSlider

from msi_center_linux.color import ColorController, GAMMA_PRESETS
from msi_center_linux.display import DisplayController

from .widgets import Card, Page, hrow, make_pill, make_button


class DisplayPage(Page):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.cc = ColorController()
        self.dc = DisplayController()
        root = QVBoxLayout(self)
        root.setContentsMargins(28, 24, 28, 24)
        root.setSpacing(14)
        root.addLayout(self.header("Display", "Brightness, refresh rate, colour temperature"))

        # ── brightness ──
        bl_card = Card("Brightness")
        bl_row = hrow()
        bl_row.addWidget(QLabel("Level"))
        self.brightness_slider = QSlider(Qt.Orientation.Horizontal)
        self.brightness_slider.setRange(1, 100)
        self.brightness_slider.setValue(80)
        self.brightness_slider.sliderReleased.connect(self._apply_brightness)
        bl_row.addWidget(self.brightness_slider, 1)
        self.brightness_label = QLabel("—")
        self.brightness_label.setObjectName("subLabel")
        bl_row.addWidget(self.brightness_label)
        bl_card.body().addLayout(bl_row)
        self.brightness_status = QLabel("")
        self.brightness_status.setObjectName("subLabel")
        bl_card.body().addWidget(self.brightness_status)
        root.addWidget(bl_card)

        # ── output / mode / refresh ──
        out_card = Card("Output mode (X11)")
        out_row = hrow()
        out_row.addWidget(QLabel("Output"))
        self.output_combo = QComboBox()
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
        row = hrow()
        self.preset_buttons = {}
        for name in GAMMA_PRESETS:
            b = make_pill(name.capitalize())
            b.clicked.connect(lambda c=False, p=name: self.apply_preset(p))
            row.addWidget(b)
            self.preset_buttons[name] = b
        reset_btn = make_button("Reset to neutral")
        reset_btn.clicked.connect(self.reset_gamma)
        row.addWidget(reset_btn)
        row.addStretch(1)
        card.body().addLayout(row)
        self.gamma_status = QLabel("")
        self.gamma_status.setObjectName("subLabel")
        self.gamma_status.setWordWrap(True)
        card.body().addWidget(self.gamma_status)
        root.addWidget(card)

    def _build_ddc_card(self, root):
        ddc_card = Card("External monitors (DDC/CI)")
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

    def _fill_modes(self):
        self.mode_combo.blockSignals(True)
        self.mode_combo.clear()
        name = self.output_combo.currentText()
        for o in self.dc.outputs():
            if o["name"] == name and o["connected"]:
                for m in o["modes"]:
                    label = f"{m['mode']} @ {m['rate']:g} Hz" + ("  (current)" if m["current"] else "")
                    self.mode_combo.addItem(label, (m["mode"], m["rate"]))
        self.mode_combo.blockSignals(False)

    def _apply_mode(self):
        name = self.output_combo.currentText()
        data = self.mode_combo.currentData()
        if not name or not data:
            self.mode_status.setText("no output/mode selected")
            return
        mode, rate = data
        self.async_write(lambda: self.dc.set_mode(name, mode, rate), self.mode_status,
                         on_done=lambda _: self.mode_status.setText(
                             f"{name} → {mode} @ {rate:g} Hz"))

    def apply_preset(self, preset):
        self.async_write(lambda: self.cc.apply_preset(preset), self.gamma_status,
                         on_done=lambda r: self.gamma_status.setText(r[1]))

    def reset_gamma(self):
        self.async_write(lambda: self.cc.reset(), self.gamma_status,
                         on_done=lambda r: self.gamma_status.setText(r[1]))

    def refresh(self):
        # brightness
        if self.dc.brightness_supported:
            pct = self.dc.brightness_percent
            self.brightness_slider.blockSignals(True)
            self.brightness_slider.setValue(pct)
            self.brightness_slider.blockSignals(False)
            self.brightness_label.setText(f"{pct}%")
        else:
            self.brightness_label.setText("no backlight device")
            self.brightness_slider.setEnabled(False)
        # outputs
        try:
            outs = self.dc.connected_outputs()
            self.output_combo.blockSignals(True)
            self.output_combo.clear()
            for o in outs:
                self.output_combo.addItem(o["name"])
            self.output_combo.blockSignals(False)
            self._fill_modes()
            cur = next((o for o in outs if o["name"] == self.output_combo.currentText()), None)
            if cur:
                m = next((m for m in cur["modes"] if m["current"]), None)
                self.mode_status.setText(
                    f"{cur['name']}: {m['mode']} @ {m['rate']:g} Hz" if m else f"{cur['name']}: ?")
            elif not outs:
                self.mode_status.setText("no connected X11 outputs (Wayland?)")
        except Exception as e:
            self.mode_status.setText(f"xrandr error: {e}")
        # gamma / ddc info
        st = self.cc.status()
        if st["x11_gamma_available"]:
            self.gamma_status.setText(
                f"X11 gamma on: {', '.join(st['outputs']) or 'no outputs'}. Resets on re-login.")
        else:
            self.gamma_status.setText(f"Gamma presets need X11 (session: {st['session_type']}).")
        if st["ddcutil_available"]:
            displays = st["ddc_displays"]
            self.ddc_info.setText(
                "Detected: " + ", ".join(d.get("monitor", d.get("id", "?")) for d in displays)
                if displays else "ddcutil installed, no DDC/CI displays detected.")
        else:
            self.ddc_info.setText("ddcutil not installed — DDC/CI control unavailable. "
                                  "CLI: msi-center-linux color --ddc-set …")
