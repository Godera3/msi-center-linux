"""Performance page: scenario tiles, fan control, governor band, EC toggles,
manual-override indicator."""

import threading
import time

from PyQt6.QtCore import pyqtSignal
from PyQt6.QtWidgets import QVBoxLayout, QHBoxLayout, QGridLayout, QLabel

from msi_center_linux.ec import FanMode
from msi_center_linux.scenarios import create_default_manager
from msi_center_linux.fan import ThermalGovernor

from .theme import WARN
from .widgets import (
    Card, Page, ScenarioTile, SegmentedControl, Switch, GovernorBand, make_chip,
)

SCENARIO_KEYS = ("extreme_performance", "balanced", "silent", "super_battery")
SCENARIO_GLYPHS = {
    "extreme_performance": "⚡",
    "balanced": "⚖",
    "silent": "☾",
    "super_battery": "▮",
}
GOVERNOR_THRESHOLDS = (55, 68, 75, 78, 85)
STATUS_POLL_S = 4.0   # get_status() also reads the power profile: keep it off every tick

OVERRIDE_CSS = (f"background: rgba(245,185,66,0.12); border: 1px solid {WARN}; "
                f"border-radius: 11px; padding: 3px 11px; color: {WARN}; "
                f"font-weight: 700; font-size: 12px;")


class PerformancePage(Page):
    governor_update = pyqtSignal(str)
    governor_temp = pyqtSignal(float)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.governor_update.connect(self._set_governor_status)
        self.governor_temp.connect(self._on_governor_temp)
        self.mgr = create_default_manager()
        self.ec = self.mgr.ec
        self._governor = None
        self._governor_thread = None
        self._status_checked = 0.0
        self._matches = True

        root = QVBoxLayout(self)
        root.setContentsMargins(28, 24, 28, 24)
        root.setSpacing(14)
        root.addLayout(self.header("Performance", "Scenarios, fan control, and EC toggles"))

        row1 = QHBoxLayout()
        row1.setSpacing(14)

        sc_card = Card("User scenario")
        self.override_chip = make_chip("manual override (Fn key / CLI) — live state differs from active scenario")
        self.override_chip.setStyleSheet(OVERRIDE_CSS)
        self.override_chip.hide()
        sc_card.add_header_widget(self.override_chip)
        grid = QGridLayout()
        grid.setSpacing(12)
        self.scenario_tiles = {}
        for i, key in enumerate(SCENARIO_KEYS):
            sc = self.mgr.scenarios[key]
            tile = ScenarioTile(SCENARIO_GLYPHS.get(key, "●"), sc.name, sc.description)
            tile.setToolTip(sc.description)
            tile.clicked.connect(lambda k=key: self.apply_scenario(k))
            grid.addWidget(tile, i // 2, i % 2)
            self.scenario_tiles[key] = tile
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        sc_card.body().addLayout(grid, 1)
        self.scenario_status = QLabel("")
        self.scenario_status.setObjectName("subLabel")
        self.scenario_status.setWordWrap(True)
        sc_card.body().addWidget(self.scenario_status)
        row1.addWidget(sc_card, 5)

        right = QVBoxLayout()
        right.setSpacing(14)

        fan_card = Card("Fan control")
        self.fan_seg = SegmentedControl([
            (FanMode.AUTO, "Auto"),
            (FanMode.SILENT, "Silent"),
            (FanMode.ADVANCED, "Advanced"),
        ])
        self.fan_seg.changed.connect(self.set_fan_mode)
        seg_row = QHBoxLayout()
        seg_row.addWidget(self.fan_seg)
        seg_row.addStretch(1)
        fan_card.body().addLayout(seg_row)
        self.boost_sw = Switch("Cooler Boost")
        self.boost_sw.clicked.connect(self.toggle_boost)
        fan_card.body().addWidget(self.boost_sw)
        right.addWidget(fan_card)

        ec_card = Card("Embedded controller")
        self.fw_chip = make_chip("FW —")
        ec_card.add_header_widget(self.fw_chip)
        self.webcam_sw = Switch("Webcam enabled")
        self.webcam_sw.clicked.connect(self.toggle_webcam)
        self.swap_sw = Switch("Swap Fn / Win keys")
        self.swap_sw.clicked.connect(self.toggle_swap)
        ec_card.body().addWidget(self.webcam_sw)
        ec_card.body().addWidget(self.swap_sw)
        right.addWidget(ec_card)
        right.addStretch(1)
        row1.addLayout(right, 4)
        root.addLayout(row1)

        gov_card = Card("Thermal governor")
        self.governor_status = QLabel("off")
        self.governor_status.setObjectName("subLabel")
        gov_card.add_header_widget(self.governor_status)
        self.governor_sw = Switch("Auto")
        self.governor_sw.setToolTip(
            "Poll temperatures and step fan mode + cooler boost automatically. "
            "The msi-center-fan systemd service runs this at boot.")
        self.governor_sw.clicked.connect(self.toggle_governor)
        gov_card.add_header_widget(self.governor_sw)
        self.band = GovernorBand(GOVERNOR_THRESHOLDS)
        gov_card.body().addWidget(self.band)
        root.addWidget(gov_card)

        root.addStretch(1)
        self.refresh()

    # ── actions ──
    def apply_scenario(self, key):
        self.async_write(lambda: self.mgr.apply_scenario(key), self.scenario_status,
                         on_done=lambda r: self._scenario_done(key, r))

    def _scenario_done(self, key, r):
        self._status_checked = 0.0     # re-evaluate the override chip right away
        if r["ok"]:
            self.scenario_status.setText(f"Applied {key.replace('_', ' ')}.")
        else:
            failed = {k: v for k, v in r["steps"].items() if not v.startswith("ok")}
            self.scenario_status.setText(f"Partial failure: {failed}")

    def set_fan_mode(self, mode):
        self._status_checked = 0.0
        self.async_write(lambda: setattr(self.ec, "fan_mode", mode), self.scenario_status)

    def toggle_boost(self, checked):
        self._status_checked = 0.0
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

    # governor thread: emit signals only, never touch widgets
    def _on_governor(self, status):
        if "error" in status:
            self.governor_update.emit(f"error: {status['error']}")
            return
        temp = status.get("temp")
        if temp is None:
            return
        self.governor_update.emit(f"{temp}°C → {status.get('target', '?')}")
        self.governor_temp.emit(float(temp))

    def _set_governor_status(self, text):
        try:
            self.governor_status.setText(text)
        except RuntimeError:
            pass

    def _on_governor_temp(self, temp):
        try:
            self.band.set_temp(temp)
        except RuntimeError:
            pass

    def _update_override(self):
        """Throttled: get_status() also reads the power profile (a subprocess)."""
        now = time.monotonic()
        if now - self._status_checked < STATUS_POLL_S:
            return
        self._status_checked = now
        try:
            st = self.mgr.get_status()
            # only meaningful when a scenario is active
            self._matches = bool(st.get("matches", True)) or not st.get("active")
        except Exception:
            self._matches = True
        self.override_chip.setVisible(not self._matches)

    def refresh(self):
        try:
            self.fan_seg.set_value(self.ec.fan_mode)
            self.boost_sw.setChecked(self.ec.cooler_boost)
            self.webcam_sw.setChecked(self.ec.webcam_enabled)
            self.swap_sw.setChecked(self.ec.fn_win_swapped)
            self.fw_chip.setText(f"FW {self.ec.fw_version}")
            self.fw_chip.setToolTip(f"EC firmware released {self.ec.fw_release_date}")
            active = self.mgr._active
            for key, tile in self.scenario_tiles.items():
                tile.set_active(key == active)
            self.band.set_temp(self.ec.cpu_temp)
            self._update_override()
        except Exception as e:
            self.scenario_status.setText(f"EC read error: {e}")

    def shutdown(self):
        if self._governor:
            self._governor.stop()
            self._governor = None
        super().shutdown()
