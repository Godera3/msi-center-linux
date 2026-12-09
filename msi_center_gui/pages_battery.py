"""Battery page: charge limit, health, power profile."""

from PyQt6.QtWidgets import QVBoxLayout, QLabel, QSpinBox

from msi_center_linux.power import PowerController

from .widgets import Card, Page, Meter, hrow, make_toggle, make_button


class BatteryPage(Page):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.power = PowerController()
        root = QVBoxLayout(self)
        root.setContentsMargins(28, 24, 28, 24)
        root.setSpacing(14)
        root.addLayout(self.header("Battery", "Charge limit, health and power profile"))

        # ── status ──
        info_card = Card("Status")
        self.status_label = QLabel("—")
        self.status_label.setStyleSheet("font-size: 22px; font-weight: 700;")
        self.health_meter = Meter("Health")
        self.detail_label = QLabel("")
        self.detail_label.setObjectName("subLabel")
        self.detail_label.setWordWrap(True)
        info_card.body().addWidget(self.status_label)
        info_card.body().addWidget(self.health_meter)
        info_card.body().addWidget(self.detail_label)
        root.addWidget(info_card)

        # ── charge limit ──
        limit_card = Card("Charge limit")
        super_row = hrow()
        self.super_btn = make_toggle("Super Battery — 80% limit")
        self.super_btn.clicked.connect(lambda c: self.toggle_super_battery(c))
        super_row.addWidget(self.super_btn)
        super_row.addStretch(1)
        limit_card.body().addLayout(super_row)

        thr_row = hrow()
        thr_row.addWidget(QLabel("Custom thresholds: start"))
        self.start_spin = QSpinBox()
        self.start_spin.setRange(0, 99)
        self.start_spin.setValue(70)
        thr_row.addWidget(self.start_spin)
        thr_row.addWidget(QLabel("stop"))
        self.stop_spin = QSpinBox()
        self.stop_spin.setRange(1, 100)
        self.stop_spin.setValue(80)
        thr_row.addWidget(self.stop_spin)
        apply_btn = make_button("Apply")
        apply_btn.clicked.connect(self.apply_thresholds)
        thr_row.addWidget(apply_btn)
        thr_row.addStretch(1)
        limit_card.body().addLayout(thr_row)
        self.limit_status = QLabel("")
        self.limit_status.setObjectName("subLabel")
        self.limit_status.setWordWrap(True)
        limit_card.body().addWidget(self.limit_status)
        root.addWidget(limit_card)
        self._build_profile_card(root)
        root.addStretch(1)
        self.refresh()

    def _build_profile_card(self, root):
        prof_card = Card("Power profile")
        prof_row = hrow()
        self.profile_buttons = {}
        for profile, label in (("performance", "Performance"),
                               ("balanced", "Balanced"),
                               ("power-saver", "Power saver")):
            b = make_toggle(label)
            b.clicked.connect(lambda c=False, p=profile: self.set_profile(p))
            prof_row.addWidget(b)
            self.profile_buttons[profile] = b
        prof_row.addStretch(1)
        prof_card.body().addLayout(prof_row)
        root.addWidget(prof_card)

    # ── actions (async: pkexec writes must not block the GUI thread) ──
    def toggle_super_battery(self, checked):
        self.async_write(lambda: setattr(self.power, "charge_limit_enabled", checked),
                         self.limit_status)

    def apply_thresholds(self):
        start, stop = self.start_spin.value(), self.stop_spin.value()
        self.async_write(lambda: self.power.set_charge_threshold(start, stop),
                         self.limit_status,
                         on_done=lambda r: self.limit_status.setText(
                             r[1] if isinstance(r, tuple) else str(r)))

    def set_profile(self, profile):
        self.async_write(lambda: self.power.set_power_profile(profile), self.limit_status)

    def refresh(self):
        try:
            info = self.power.get_battery_info()
            unit = "mWh" if info.units == "energy" else "mAh"
            self.status_label.setText(f"{info.capacity_percent}% — {info.status}")
            self.health_meter.set(info.health_percent / 100.0,
                                  f"{info.health_percent:.1f}%",
                                  f"{info.cycle_count} cycles · full {info.capacity_full_mah} / "
                                  f"design {info.capacity_design_mah} {unit}")
            self.detail_label.setText(
                f"Voltage {info.voltage_mv} mV · current {info.current_ma} mA · "
                f"{info.capacity_now_mah}/{info.capacity_full_mah} {unit}")
            self.super_btn.setChecked(self.power.charge_limit_enabled)
            current = self.power.get_power_profile()
            for name, btn in self.profile_buttons.items():
                btn.setChecked(name == current)
        except Exception as e:
            self.status_label.setText(f"Battery read error: {e}")
