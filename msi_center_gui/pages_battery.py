"""Battery page: charge ring, health, charge limit, power profile (with plain-English help)."""

import time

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
PROFILE_HELP = [
    ("Power saver", "longest battery, slower."),
    ("Balanced", "normal everyday use."),
    ("Performance", "full speed, more heat and battery drain."),
]

PROFILE_POLL_S = 6.0   # powerprofilesctl is a subprocess: don't run it every 2 s tick


def _fmt_minutes(m):
    if m is None:
        return None
    m = int(m)
    if m <= 0:
        return None
    h, mm = divmod(m, 60)
    return f"{h}h {mm:02d}m" if h else f"{mm}m"


def _help(text: str) -> QLabel:
    lbl = QLabel(text)
    lbl.setObjectName("subLabel")
    lbl.setWordWrap(True)
    return lbl


class BatteryPage(Page):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.power = PowerController()
        self._profile_checked = 0.0
        self._profile_cache = None

        root = QVBoxLayout(self)
        root.setContentsMargins(28, 24, 28, 24)
        root.setSpacing(14)
        root.addLayout(self.header("Battery", "Charge limit, health and power profile"))

        # ── row 1: ring | status ──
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

        self.detail_label = _help("")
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
        limit_card.body().addWidget(_help(
            "Stops charging at 80% to protect the battery over months. Best when the "
            "laptop stays plugged in. Turn off for trips where you need 100%."))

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
        self.apply_btn = make_button("Apply")
        self.apply_btn.clicked.connect(self.apply_thresholds)
        thr_row.addWidget(self.apply_btn)
        thr_row.addStretch(1)
        limit_card.body().addLayout(thr_row)

        self.thr_help = _help("")
        limit_card.body().addWidget(self.thr_help)
        self.start_spin.valueChanged.connect(self._thr_changed)
        self.stop_spin.valueChanged.connect(self._thr_changed)

        self.limit_status = _help("")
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
        for name, text in PROFILE_HELP:
            prof_card.body().addWidget(_help(f"<b>{name}</b> — {text}"))
        self.profile_status = _help("")
        prof_card.body().addWidget(self.profile_status)
        prof_card.body().addWidget(_help(
            "Applying a scenario on the Performance page overrides a profile you chose here."))
        prof_card.body().addStretch(1)
        row2.addWidget(prof_card, 5)

        root.addLayout(row2, 2)

        # seed the spinboxes once (refresh() must not overwrite edits)
        try:
            thr = self.power.get_charge_thresholds()
            if thr:
                self.start_spin.setValue(int(thr[0]))
                self.stop_spin.setValue(int(thr[1]))
        except Exception:
            pass
        self._thr_changed()
        self.refresh()

    # ── helpers ──
    def _thr_changed(self, *_):
        a, b = self.start_spin.value(), self.stop_spin.value()
        if a >= b:
            self.thr_help.setText("Start must be lower than stop.")
            self.apply_btn.setEnabled(False)
        else:
            self.thr_help.setText(f"Charging starts below {a}% and stops at {b}%.")
            self.apply_btn.setEnabled(True)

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
            self.power.set_power_profile(profile)
            got = self.power.get_power_profile()      # read back what the daemon says
            if got == profile:
                return (True, f"System accepted: {profile}")
            return (False, f"Requested {profile} — system still reports {got}")

        def _done(r):
            self.profile_status.setText(r[1])
            self._profile_checked = 0.0               # re-read on the next refresh

        self.async_write(_write, self.profile_status, on_done=_done)

    def _current_profile(self):
        now = time.monotonic()
        if self._profile_cache is None or now - self._profile_checked >= PROFILE_POLL_S:
            self._profile_cache = self.power.get_power_profile()
            self._profile_checked = now
        return self._profile_cache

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
            self.chip_time.setText(f"Full in {ttf}" if ttf else f"Empty in {tte}" if tte else "Time —")

            self.detail_label.setText(f"{info.capacity_now_mah}/{info.capacity_full_mah} {unit} now")
            self.super_sw.setChecked(bool(self.power.charge_limit_enabled))
            self.profile_seg.set_value(self._current_profile())
        except Exception as e:
            self.status_label.setText(f"Battery read error: {e}")
