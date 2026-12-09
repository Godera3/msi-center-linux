"""Performance page: scenarios, fan control, EC toggles."""

import threading

from PyQt6.QtCore import pyqtSignal
from PyQt6.QtWidgets import QVBoxLayout, QLabel, QButtonGroup

from msi_center_linux.ec import FanMode
from msi_center_linux.scenarios import create_default_manager
from msi_center_linux.fan import ThermalGovernor

from .widgets import Card, Page, hrow, make_toggle, make_pill


class PerformancePage(Page):
    governor_update = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.governor_update.connect(self._set_governor_status)
        self.mgr = create_default_manager()
        self.ec = self.mgr.ec
        root = QVBoxLayout(self)
        root.setContentsMargins(28, 24, 28, 24)
        root.setSpacing(14)
        root.addLayout(self.header("Performance", "Scenarios, fan control, and EC toggles"))

        # ── scenario pills ──
        sc_card = Card("User scenario")
        row = hrow()
        self.scenario_buttons = {}
        for key in ("extreme_performance", "balanced", "silent", "super_battery"):
            sc = self.mgr.scenarios[key]
            b = make_pill(sc.name)
            b.setToolTip(sc.description)
            b.clicked.connect(lambda checked=False, k=key: self.apply_scenario(k))
            row.addWidget(b)
            self.scenario_buttons[key] = b
        row.addStretch(1)
        sc_card.body().addLayout(row)
        self.scenario_status = QLabel("")
        self.scenario_status.setObjectName("subLabel")
        sc_card.body().addWidget(self.scenario_status)
        root.addWidget(sc_card)

        # ── fan control ──
        fan_card = Card("Fan control")
        fan_row = hrow()
        self.fan_group = QButtonGroup(self)
        self.fan_group.setExclusive(True)
        self.fan_buttons = {}
        for mode in (FanMode.AUTO, FanMode.SILENT, FanMode.ADVANCED):
            b = make_toggle(mode.value.capitalize())
            self.fan_group.addButton(b)
            self.fan_buttons[mode] = b
            b.clicked.connect(lambda checked=False, m=mode: self.set_fan_mode(m))
            fan_row.addWidget(b)
        fan_row.addStretch(1)
        fan_card.body().addLayout(fan_row)

        boost_row = hrow()
        self.boost_btn = make_toggle("Cooler Boost")
        self.boost_btn.clicked.connect(lambda c: self.toggle_boost(c))
        boost_row.addWidget(self.boost_btn)
        self.governor_btn = make_toggle("Thermal governor")
        self.governor_btn.setToolTip(
            "Poll temperatures and step fan mode + cooler boost automatically. "
            "The msi-center-fan systemd service runs this at boot.")
        self.governor_btn.clicked.connect(lambda c: self.toggle_governor(c))
        self.governor_status = QLabel("off")
        self.governor_status.setObjectName("subLabel")
        boost_row.addWidget(self.governor_btn)
        boost_row.addWidget(self.governor_status)
        boost_row.addStretch(1)
        fan_card.body().addLayout(boost_row)
        root.addWidget(fan_card)
        self._build_ec_card(root)
        root.addStretch(1)
        self._governor = None
        self._governor_thread = None
        self.refresh()

    def _build_ec_card(self, root):
        ec_card = Card("Embedded controller")
        ec_row = hrow()
        self.webcam_btn = make_toggle("Webcam enabled")
        self.webcam_btn.clicked.connect(lambda c: self.toggle_webcam(c))
        self.swap_btn = make_toggle("Swap Fn / Win keys")
        self.swap_btn.clicked.connect(lambda c: self.toggle_swap(c))
        ec_row.addWidget(self.webcam_btn)
        ec_row.addWidget(self.swap_btn)
        ec_row.addStretch(1)
        ec_card.body().addLayout(ec_row)
        self.fw_label = QLabel("")
        self.fw_label.setObjectName("subLabel")
        ec_card.body().addWidget(self.fw_label)
        root.addWidget(ec_card)

    # ── actions: every EC write runs in a worker so pkexec never freezes the UI ──
    def apply_scenario(self, key):
        self.async_write(lambda: self.mgr.apply_scenario(key), self.scenario_status,
                         on_done=lambda r: self._scenario_done(key, r))

    def _scenario_done(self, key, r):
        if r["ok"]:
            self.scenario_status.setText(f"Applied {key.replace('_', ' ')}.")
        else:
            failed = {k: v for k, v in r["steps"].items() if not v.startswith("ok")}
            self.scenario_status.setText(f"Partial failure: {failed}")

    def set_fan_mode(self, mode):
        self.async_write(lambda: setattr(self.ec, "fan_mode", mode), self.scenario_status)

    def toggle_boost(self, checked):
        self.async_write(lambda: setattr(self.ec, "cooler_boost", checked), self.scenario_status)

    def toggle_webcam(self, checked):
        self.async_write(lambda: setattr(self.ec, "webcam_enabled", checked), self.scenario_status)

    def toggle_swap(self, checked):
        self.async_write(lambda: self.ec.swap_fn_win(checked), self.scenario_status)

    def toggle_governor(self, checked):
        if checked:
            self._governor = ThermalGovernor(self.ec, interval=5.0)
            self._governor_thread = threading.Thread(
                target=self._governor.run,
                kwargs={"on_update": self._on_governor}, daemon=True)
            self._governor_thread.start()
            self.governor_status.setText("running (5s poll)")
        else:
            if self._governor:
                self._governor.stop()
                self._governor = None
            self.governor_status.setText("off")

    def _on_governor(self, status):
        if "error" in status:
            self.governor_update.emit(f"error: {status['error']}")
        else:
            self.governor_update.emit(f"{status.get('temp', status['cpu_temp'])}°C → {status['target']}")

    def _set_governor_status(self, text):
        try:
            self.governor_status.setText(text)
        except RuntimeError:
            pass

    def refresh(self):
        try:
            fan = self.ec.fan_mode
            for mode, btn in self.fan_buttons.items():
                btn.setChecked(mode == fan)
            self.boost_btn.setChecked(self.ec.cooler_boost)
            self.webcam_btn.setChecked(self.ec.webcam_enabled)
            self.swap_btn.setChecked(self.ec.fn_win_swapped)
            self.fw_label.setText(f"EC firmware {self.ec.fw_version} · {self.ec.fw_release_date}")
            active = self.mgr._active
            for key, btn in self.scenario_buttons.items():
                btn.setChecked(key == active)
        except Exception as e:
            self.scenario_status.setText(f"EC read error: {e}")
