"""Battery page — Cockpit edition.

The charge-limit gauge is the hero: a charge ring with a draggable start/stop
window, synced with two steppers. Writes, validation (start < stop, 0–100),
the 6 s power-profile poll and the read-back check are the previous behaviour.
"""

from __future__ import annotations

import time

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QGridLayout, QHBoxLayout, QVBoxLayout

from msi_center_linux.power import PowerController

from . import fx
from .instruments import ChargeLimitGauge, SegmentBar
from .theme import AMBER, CRIMSON_HI, GREEN
from .widgets import (
    Card, Chip, Label, Page, SegmentedControl, Stepper, Switch, make_button, make_chip,
)

PROFILES = [
    ("power-saver", "Power saver"),
    ("balanced", "Balanced"),
    ("performance", "Performance"),
]
PROFILE_HELP = [
    ("Power saver", "longest battery, slower."),
    ("Balanced", "normal everyday use."),
    ("Performance", "full speed, more heat and battery drain."),
]

PROFILE_POLL_S = 6.0   # powerprofilesctl is a subprocess: don't run it every 2 s tick


class BatteryPage(Page):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.power = PowerController()
        self._profile_checked = 0.0
        self._profile_cache = None

        root = self.scrolled_root(spacing=12)
        head = self.header("Battery", "Charge limit, health and power profile")
        self.status_chip = Chip("—", "neutral", dot=True)
        head.add_right(self.status_chip)
        root.addWidget(head)

        # ── hero: charge-limit gauge + controls ──
        hero = Card("Charge limit", hero=True)
        row = QHBoxLayout()
        row.setSpacing(22)
        self.gauge = ChargeLimitGauge()
        self.gauge.setMinimumHeight(270)
        self.gauge.thresholds_changed.connect(self._gauge_dragged)
        row.addWidget(self.gauge, 5)

        col = QVBoxLayout()
        col.setSpacing(10)
        self.super_sw = Switch("Super Battery — 80% limit")
        self.super_sw.clicked.connect(self.toggle_super_battery)
        col.addWidget(self.super_sw)
        col.addWidget(Label("Stops charging at 80% to protect the battery over months. Best when the "
                            "laptop stays plugged in. Turn off for trips where you need 100%.", "sub", wrap=True))
        col.addSpacing(6)
        col.addWidget(Label("Custom window", "caption"))
        grid = QGridLayout()
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(8)
        self.start_spin = Stepper(0, 99, 70, " %")
        self.stop_spin = Stepper(1, 100, 80, " %")
        grid.addWidget(Label("Start charging below", "body"), 0, 0)
        grid.addWidget(self.start_spin, 0, 1)
        grid.addWidget(Label("Stop charging at", "body"), 1, 0)
        grid.addWidget(self.stop_spin, 1, 1)
        grid.setColumnStretch(2, 1)
        col.addLayout(grid)
        self.thr_help = Label("", "sub", wrap=True)
        col.addWidget(self.thr_help)
        arow = QHBoxLayout()
        self.apply_btn = make_button("Apply window", "primary")
        self.apply_btn.clicked.connect(self.apply_thresholds)
        arow.addWidget(self.apply_btn)
        arow.addStretch(1)
        col.addLayout(arow)
        self.limit_status = Label("", "sub", wrap=True)
        col.addWidget(self.limit_status)
        col.addStretch(1)
        row.addLayout(col, 4)
        hero.body().addLayout(row, 1)
        root.addWidget(hero, 5)
        self.start_spin.valueChanged.connect(self._stepper_changed)
        self.stop_spin.valueChanged.connect(self._stepper_changed)

        # ── row 2: status | power profile ──
        row2 = QHBoxLayout()
        row2.setSpacing(12)

        info = Card("Status")
        top = QHBoxLayout()
        self.pct_label = Label("—", "value")
        self.state_label = Label("", "sub")
        top.addWidget(self.pct_label)
        top.addWidget(self.state_label, 1)
        info.body().addLayout(top)
        info.body().addWidget(Label("Health", "caption"))
        self.health_bar = SegmentBar(28)
        info.body().addWidget(self.health_bar)
        self.health_label = Label("", "sub")
        info.body().addWidget(self.health_label)
        chips = QGridLayout()
        chips.setHorizontalSpacing(8)
        chips.setVerticalSpacing(6)
        self.chip_cycles = make_chip("Cycles —")
        self.chip_volt = make_chip("— mV")
        self.chip_cur = make_chip("— mA")
        self.chip_time = make_chip("Time —")
        for i, c in enumerate((self.chip_cycles, self.chip_volt, self.chip_cur, self.chip_time)):
            chips.addWidget(c, i // 2, i % 2, Qt.AlignmentFlag.AlignLeft)
        chips.setColumnStretch(2, 1)
        info.body().addLayout(chips)
        row2.addWidget(info, 6)

        prof = Card("Power profile")
        self.profile_seg = SegmentedControl(PROFILES)
        self.profile_seg.changed.connect(self.set_profile)
        srow = QHBoxLayout()
        srow.addWidget(self.profile_seg)
        srow.addStretch(1)
        prof.body().addLayout(srow)
        for name, text in PROFILE_HELP:
            prof.body().addWidget(Label(f"{name} — {text}", "sub", wrap=True))
        self.profile_status = Label("", "sub", wrap=True)
        prof.body().addWidget(self.profile_status)
        prof.body().addWidget(Label("Applying a scenario on the Performance page overrides a profile "
                                    "you chose here.", "sub", wrap=True))
        prof.body().addStretch(1)
        row2.addWidget(prof, 5)
        root.addLayout(row2, 3)

        # seed the window once (refresh() must not overwrite edits)
        try:
            thr = self.power.get_charge_thresholds()
            if thr:
                a, b = fx.clamp_thresholds(int(thr[0]), int(thr[1]), "stop")
                self.start_spin.setValue(a)
                self.stop_spin.setValue(b)
                self.gauge.set_thresholds(a, b, animate=False)
                self.gauge.set_applied(a, b)
        except Exception:
            pass
        self._stepper_changed()
        self.refresh()

    # ── threshold editing ──
    def _stepper_changed(self, *_):
        a, b = self.start_spin.value(), self.stop_spin.value()
        if a >= b:
            self.thr_help.setText("Start must be lower than stop.")
            self.apply_btn.setEnabled(False)
        else:
            self.thr_help.setText(f"Charging starts below {a}% and stops at {b}%.")
            self.apply_btn.setEnabled(True)
            self.gauge.set_thresholds(a, b)

    def _gauge_dragged(self, a, b):
        for sp, v in ((self.start_spin, a), (self.stop_spin, b)):
            sp.blockSignals(True)
            sp.setValue(v)
            sp.blockSignals(False)
            sp.update()
        self.thr_help.setText(f"Charging starts below {a}% and stops at {b}%.")
        self.apply_btn.setEnabled(a < b)

    # ── actions (async: pkexec writes must not block the GUI thread) ──
    def toggle_super_battery(self, checked):
        self.async_write(lambda: setattr(self.power, "charge_limit_enabled", checked), self.limit_status)

    def apply_thresholds(self):
        start, stop = self.start_spin.value(), self.stop_spin.value()

        def _done(r):
            self.limit_status.setText(r[1] if isinstance(r, tuple) else str(r))
            if not isinstance(r, tuple) or r[0]:
                self.gauge.set_applied(start, stop)

        self.async_write(lambda: self.power.set_charge_threshold(start, stop), self.limit_status, on_done=_done)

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
            self.gauge.set_charge(info.capacity_percent, str(info.status))
            s = str(info.status).lower()
            self.status_chip.set(str(info.status), "ok" if "charging" in s and "dis" not in s else "neutral")
            self.pct_label.setText(f"{info.capacity_percent}%")
            self.state_label.setText(str(info.status))
            h = float(info.health_percent)
            self.health_bar.set_fraction(h / 100.0, GREEN if h >= 80 else AMBER if h >= 60 else CRIMSON_HI)
            self.health_label.setText(f"{h:.1f}% · full {info.capacity_full_mah} / design "
                                      f"{info.capacity_design_mah} {unit} · now {info.capacity_now_mah} {unit}")
            self.chip_cycles.setText(f"{info.cycle_count} cycles")
            self.chip_volt.setText(f"{info.voltage_mv} mV")
            self.chip_cur.setText(f"{info.current_ma} mA")

            ttf = fx.fmt_minutes(self.power.time_to_full)
            tte = fx.fmt_minutes(self.power.time_to_empty)
            self.chip_time.setText(f"Full in {ttf}" if ttf else f"Empty in {tte}" if tte else "Time —")

            self.super_sw.setChecked(bool(self.power.charge_limit_enabled))
            self.profile_seg.set_value(self._current_profile())
        except Exception as e:
            self.limit_status.setText(f"Battery read error: {e}")
