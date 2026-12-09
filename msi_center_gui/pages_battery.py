"""Battery page: charge ring, health, charge limit, power profile."""

from PyQt6.QtWidgets import QVBoxLayout, QHBoxLayout, QGridLayout, QLabel, QSpinBox

from msi_center_linux.power import PowerController

from .widgets import (
    Card, Page, RingGauge, Meter, Switch, SegmentedControl,
    hrow, make_button, make_chip,
)

PROFILES = [
    ("performance", "Performance"),
    ("balanced", "Balanced"),
    ("power-saver", "Power saver"),
]


def _fmt_minutes(m):
    if m is None:
        return None
    m = int(m)
    if m <= 0:
        return None
    h, mm = divmod(m, 60)
    return f"{h}h {mm:02d}m" if h else f"{mm}m"


class BatteryPage(Page):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.power = PowerController()

        root = QVBoxLayout(self)
        root.setContentsMargins(28, 24, 28, 24)
        root.setSpacing(14)
        root.addLayout(self.header("Battery", "Charge limit, health and power profile"))

        # ── row 1: ring (left) | health + details (right) ──
        row1 = QHBoxLayout()
        row1.setSpacing(14)

        ring_card = Card("Charge")
        self.ring = RingGauge("Battery")
        self.ring.setMinimumSize(170, 180)
        ring_card.body().addWidget(self.ring, 1)
        row1.addWidget(ring_card, 4)

        info_card = Card("Status")
        self.status_chip = make_chip("—")
        info_card.add_header_widget(self.status_chip)
        self.status_label = QLabel("—")
        self.status_label.setObjectName("bigValue")
        self.status_label.setStyleSheet("font-size: 24px;")
        self.health_meter = Meter("Health")
        info_card.body().addWidget(self.status_label)
        info_card.body().addWidget(self.health_meter)

        chips = QGridLayout()
        chips.setSpacing(8)
        self.chip_cycles = make_chip("Cycles —")
        self.chip_volt = make_chip("— mV")
        self.chip_cur = make_chip("— mA")
        self.chip_time = make_chip("Time —")
        chips.addWidget(self.chip_cycles, 0, 0)
        chips.addWidget(self.chip_volt, 0, 1)
        chips.addWidget(self.chip_cur, 1, 0)
        chips.addWidget(self.chip_time, 1, 1)
        chips.setColumnStretch(2, 1)
        info_card.body().addLayout(chips)

        self.detail_label = QLabel("")
        self.detail_label.setObjectName("subLabel")
        self.detail_label.setWordWrap(True)
        info_card.body().addWidget(self.detail_label)
        row1.addWidget(info_card, 6)
        root.addLayout(row1, 3)
        # ── row 2: charge limit | power profile ──
        row2 = QHBoxLayout()
        row2.setSpacing(14)

        limit_card = Card("Charge limit")
        self.super_sw = Switch("Super Battery — 80% limit")
        self.super_sw.clicked.connect(self.toggle_super_battery)
        limit_card.body().addWidget(self.super_sw)

        thr_row = hrow()
        thr_row.addWidget(QLabel("Custom thresholds: start"))
        self.start_spin = QSpinBox()
        self.start_spin.setRange(0, 99)
        self.start_spin.setValue(70)
        self.start_spin.setSuffix(" %")
        thr_row.addWidget(self.start_spin)
        thr_row.addWidget(QLabel("stop"))
        self.stop_spin = QSpinBox()
        self.stop_spin.setRange(1, 100)
        self.stop_spin.setValue(80)
        self.stop_spin.setSuffix(" %")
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
        limit_card.body().addStretch(1)
        row2.addWidget(limit_card, 6)

        prof_card = Card("Power profile")
        self.profile_seg = SegmentedControl(PROFILES)
        self.profile_seg.changed.connect(self.set_profile)
        seg_row = QHBoxLayout()
        seg_row.addWidget(self.profile_seg)
        seg_row.addStretch(1)
        prof_card.body().addLayout(seg_row)
        prof_hint = QLabel("System-wide CPU/GPU power policy.")
        prof_hint.setObjectName("subLabel")
        prof_card.body().addWidget(prof_hint)
        prof_card.body().addStretch(1)
        row2.addWidget(prof_card, 4)

        root.addLayout(row2, 2)

        # seed the spinboxes once from the real thresholds (refresh() must not overwrite edits)
        try:
            thr = self.power.get_charge_thresholds()
            if thr:
                self.start_spin.setValue(int(thr[0]))
                self.stop_spin.setValue(int(thr[1]))
        except Exception:
            pass
        self.refresh()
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
        def _write():
            ok = self.power.set_power_profile(profile)
            return (bool(ok), f"Power profile: {profile}" if ok
                    else f"Could not set power profile {profile}")
        self.async_write(_write, self.limit_status,
                         on_done=lambda r: self.limit_status.setText(r[1]))

    def refresh(self):
        try:
            info = self.power.get_battery_info()
            unit = "mWh" if info.units == "energy" else "mAh"
            self.ring.set_value(info.capacity_percent, info.status)
            self.status_chip.setText(str(info.status))
            self.status_label.setText(f"{info.capacity_percent}% — {info.status}")
            self.health_meter.set(
                info.health_percent / 100.0, f"{info.health_percent:.1f}%",
                f"full {info.capacity_full_mah} / design {info.capacity_design_mah} {unit}")
            self.chip_cycles.setText(f"{info.cycle_count} cycles")
            self.chip_volt.setText(f"{info.voltage_mv} mV")
            self.chip_cur.setText(f"{info.current_ma} mA")

            ttf = _fmt_minutes(self.power.time_to_full)
            tte = _fmt_minutes(self.power.time_to_empty)
            if ttf:
                self.chip_time.setText(f"Full in {ttf}")
            elif tte:
                self.chip_time.setText(f"Empty in {tte}")
            else:
                self.chip_time.setText("Time —")

            self.detail_label.setText(
                f"{info.capacity_now_mah}/{info.capacity_full_mah} {unit} now")
            self.super_sw.setChecked(bool(self.power.charge_limit_enabled))
            self.profile_seg.set_value(self.power.get_power_profile())
        except Exception as e:
            self.status_label.setText(f"Battery read error: {e}")
