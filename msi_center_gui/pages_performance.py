"""Performance page — Cockpit edition.

Scenario tiles, a real fan-curve editor, Cooler Boost rotor, EC toggles and the
thermal governor band. Every EC call is the same one the previous GUI made
(`apply_scenario`, `fan_mode`, `cooler_boost`, `webcam_enabled`, `swap_fn_win`,
`ThermalGovernor`); writes stay asynchronous and the manual-override chip logic
(`get_status()["matches"]`) is unchanged.

The fan-curve write is the one genuinely new hardware surface, so it lives
behind a single seam — `FanCurveAdapter` — that probes the controller for
`fan_curve` / `set_fan_curve`. If the backend has neither, the editor still
works as a labelled PREVIEW and Apply stays disabled; nothing is guessed.
"""

from __future__ import annotations

import threading
import time

from PyQt6.QtCore import pyqtSignal
from PyQt6.QtWidgets import QHBoxLayout, QSizePolicy, QVBoxLayout

from msi_center_linux.ec import FanMode
from msi_center_linux.fan import ThermalGovernor
from msi_center_linux.scenarios import create_default_manager

from . import fx, theme
from .instruments import BoostRotor, FanCurveEditor, GovernorBand
from .widgets import (
    Card, Chip, Label, Page, ScenarioTile, SegmentedControl, Switch, make_button, make_chip,
)

SCENARIO_KEYS = ("extreme_performance", "balanced", "silent", "super_battery")
SCENARIO_ICONS = {"extreme_performance": "bolt", "balanced": "balance", "silent": "moon",
                  "super_battery": "leaf"}
GOVERNOR_THRESHOLDS = (55, 68, 75, 78, 85)
STATUS_POLL_S = 4.0   # get_status() also reads the power profile: keep it off every tick
MAX_RPM = float(theme.FAN_MAX_RPM)


class FanCurveAdapter:
    """The only place that knows how a fan curve reaches the EC.

    Contract it probes for on the controller (all optional):
        ec.fan_curve                      -> [(temp_c, speed_pct), …]
        ec.set_fan_curve([(temp_c, pct)]) -> (ok, message) | anything truthy

    The editor works in (°C, RPM); `pct = rpm / MAX_RPM * 100` is the one
    conversion, here. Nothing is written unless the controller exposes it."""

    def __init__(self, ec):
        self.ec = ec

    @property
    def can_read(self) -> bool:
        return getattr(self.ec, "fan_curve", None) is not None

    @property
    def can_write(self) -> bool:
        return callable(getattr(self.ec, "set_fan_curve", None))

    def read(self):
        raw = getattr(self.ec, "fan_curve", None)
        if raw is None:
            return None
        return [(float(t), float(p) / 100.0 * MAX_RPM) for t, p in raw]

    def write(self, points):
        pct = [(round(t), round(max(0.0, min(100.0, r / MAX_RPM * 100.0)))) for t, r in points]
        res = self.ec.set_fan_curve(pct)
        if isinstance(res, tuple) and len(res) >= 2 and isinstance(res[0], bool):
            return res
        return (True, f"Fan curve applied ({len(pct)} points)")


class PerformancePage(Page):
    governor_update = pyqtSignal(str)
    governor_temp = pyqtSignal(float)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.governor_update.connect(self._set_governor_status)
        self.governor_temp.connect(self._on_governor_temp)
        self.mgr = create_default_manager()
        self.ec = self.mgr.ec
        self.curve_io = FanCurveAdapter(self.ec)
        self._governor = None
        self._governor_thread = None
        self._status_checked = 0.0
        self._matches = True
        self._curve_seeded = False

        root = self.scrolled_root(my=14, spacing=10)

        head = self.header("Performance", "Scenarios, fan curve and EC toggles")
        self.override_chip = Chip("manual override", "warn", dot=True)
        self.override_chip.setToolTip("Manual override (Fn key / CLI) — the live EC state differs "
                                      "from the active scenario.")
        self.override_chip.hide()
        self.fw_chip = make_chip("FW —")
        head.add_right(self.override_chip)
        head.add_right(self.fw_chip)
        root.addWidget(head)

        # ── scenarios ──
        sc_card = Card("User scenario", pad=(16, 12, 16, 14))
        self.scenario_status = Label("", "sub")
        sc_card.add_header_widget(self.scenario_status)
        grid = QHBoxLayout()
        grid.setSpacing(12)
        self.scenario_tiles = {}
        for key in SCENARIO_KEYS:
            sc = self.mgr.scenarios[key]
            tile = ScenarioTile(SCENARIO_ICONS[key], sc.name, sc.description, compact=True)
            tile.setToolTip(sc.description)
            tile.clicked.connect(lambda k=key: self.apply_scenario(k))
            grid.addWidget(tile, 1)
            self.scenario_tiles[key] = tile
        sc_card.body().addLayout(grid)
        root.addWidget(sc_card)

        # ── fan curve + right column ──
        mid = QHBoxLayout()
        mid.setSpacing(12)

        fan_card = Card("Fan curve", hero=True)
        self.curve_chip = Chip("", "neutral")
        self.curve_chip.hide()
        self.readout = Label("", "mono")
        self.fan_seg = SegmentedControl([
            (FanMode.AUTO, "Auto"),
            (FanMode.SILENT, "Silent"),
            (FanMode.ADVANCED, "Advanced"),
        ])
        self.fan_seg.changed.connect(self.set_fan_mode)
        fan_card.add_header_widget(self.fan_seg)

        self.editor = FanCurveEditor(MAX_RPM)
        self.editor.setMinimumHeight(170)
        self.editor.editing.connect(self._curve_edited)
        self.editor.changed.connect(self._curve_edited)
        fan_card.body().addWidget(self.editor, 1)

        pre = QHBoxLayout()
        pre.setSpacing(8)
        for name, label in (("silent", "Silent"), ("balanced", "Balanced"), ("performance", "Performance")):
            b = make_button(label, "quiet")
            b.clicked.connect(lambda _c=False, n=name: self._preset(n))
            pre.addWidget(b)
        pre.addStretch(1)
        pre.addWidget(self.curve_chip)
        fan_card.body().addLayout(pre)

        ctl = QHBoxLayout()
        ctl.setSpacing(8)
        self.readout.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        ctl.addWidget(self.readout, 1)
        self.revert_btn = make_button("Revert")
        self.revert_btn.clicked.connect(self._revert)
        self.apply_btn = make_button("Apply curve", "primary")
        self.apply_btn.clicked.connect(self.apply_curve)
        ctl.addWidget(self.revert_btn)
        ctl.addWidget(self.apply_btn)
        fan_card.body().addLayout(ctl)
        self.editor.setToolTip("Drag points · double-click to add or remove · arrow keys nudge.\n"
                               "The hatched no-go zone is a GUI-side guard that keeps the curve above a safe "
                               "minimum fan speed;\nit does not replace the EC's own thermal protection.")
        mid.addWidget(fan_card, 5)

        right = QVBoxLayout()
        right.setSpacing(12)

        boost_card = Card("Cooler Boost")
        self.rotor = BoostRotor()
        self.rotor.setMinimumHeight(104)
        boost_card.body().addWidget(self.rotor, 1)
        self.boost_sw = Switch("Cooler Boost")
        self.boost_sw.clicked.connect(self.toggle_boost)
        boost_card.body().addWidget(self.boost_sw)
        self.boost_sw.setToolTip("Runs the fans at full speed until you turn it off.")
        right.addWidget(boost_card, 3)

        ec_card = Card("Embedded controller")
        self.webcam_sw = Switch("Webcam enabled")
        self.webcam_sw.clicked.connect(self.toggle_webcam)
        self.swap_sw = Switch("Swap Fn / Win keys")
        self.swap_sw.clicked.connect(self.toggle_swap)
        ec_card.body().addWidget(self.webcam_sw)
        ec_card.body().addWidget(self.swap_sw)
        right.addWidget(ec_card, 2)
        mid.addLayout(right, 2)
        root.addLayout(mid, 1)

        # ── governor ──
        gov_card = Card("Thermal governor")
        self.governor_status = Label("off — firmware controls fans", "mono")
        gov_card.add_header_widget(self.governor_status)
        self.governor_sw = Switch("Auto")
        self.governor_sw.setToolTip(
            "Poll temperatures and step fan mode + cooler boost automatically. "
            "Runs in-process while this window is open; with the governor off "
            "the laptop firmware controls the fans.")
        self.governor_sw.clicked.connect(self.toggle_governor)
        gov_card.add_header_widget(self.governor_sw)
        self.band = GovernorBand(GOVERNOR_THRESHOLDS)
        gov_card.body().addWidget(self.band)
        root.addWidget(gov_card)

        self._setup_curve()
        self.refresh()

    # ── fan curve ──
    def _setup_curve(self):
        if self.curve_io.can_read:
            try:
                pts = self.curve_io.read()
                if pts:
                    self.editor.set_points(pts, applied=True)
                    self._curve_seeded = True
            except Exception as e:
                self.curve_note.setText(f"Could not read the EC fan curve: {e}")
        if not self.curve_io.can_write:
            self.curve_chip.set("preview only", "info")
            self.curve_chip.show()
            self.curve_chip.setToolTip("This backend exposes no fan-curve write, so edits can be previewed "
                                       "but not applied.")
        self._curve_edited()

    def _curve_edited(self, *_):
        dirty = self.editor.is_dirty()
        self.apply_btn.setEnabled(dirty and self.curve_io.can_write)
        self.revert_btn.setEnabled(dirty)
        if self.curve_io.can_write:
            if dirty:
                self.curve_chip.set("unsaved", "warn")
                self.curve_chip.show()
            else:
                self.curve_chip.hide()
        self._update_readout()

    def _update_readout(self):
        t = self._cpu_temp
        if t is None:
            self.readout.setText("")
            return
        self.readout.setText(f"CPU {t:.0f}°C → {fx.fmt_rpm(self.editor.predicted_rpm(t))} RPM on this curve")

    _cpu_temp = None

    def _preset(self, name):
        self.editor.set_points(fx.preset_curve(name, MAX_RPM))
        self._curve_edited()

    def _revert(self):
        self.editor.set_points(self.editor._applied)
        self._curve_edited()

    def apply_curve(self):
        pts = self.editor.points()

        def _done(r):
            ok, msg = r if isinstance(r, tuple) else (True, "Applied")
            if ok:
                self.editor.mark_applied()
            self.scenario_status.setText(msg)
            self._curve_edited()

        self.async_write(lambda: self.curve_io.write(pts), self.scenario_status, on_done=_done)

    # ── actions ──
    def apply_scenario(self, key):
        tile = self.scenario_tiles[key]
        tile.set_busy(True)
        w = self.async_write(lambda: self.mgr.apply_scenario(key), self.scenario_status,
                             on_done=lambda r: self._scenario_done(key, r))
        w.failed.connect(lambda _m: tile.set_busy(False))

    def _scenario_done(self, key, r):
        self._status_checked = 0.0     # re-evaluate the override chip right away
        tile = self.scenario_tiles[key]
        tile.set_busy(False)
        if r["ok"]:
            tile.flash_applied()
            self.scenario_status.setText(f"Applied {key.replace('_', ' ')}.")
        else:
            failed = {k: v for k, v in r["steps"].items() if not str(v).startswith("ok")}
            self.scenario_status.setText(f"Partial failure: {failed}")

    def set_fan_mode(self, mode):
        self._status_checked = 0.0
        self.async_write(lambda: setattr(self.ec, "fan_mode", mode), self.scenario_status)

    def toggle_boost(self, checked):
        self._status_checked = 0.0
        self.rotor.set_on(checked)            # optimistic; refresh() restores the truth after the write
        self.editor.set_locked(checked, "Cooler Boost is on — fans run at maximum" if checked else "")
        self.async_write(lambda: setattr(self.ec, "cooler_boost", checked), self.scenario_status)

    def toggle_webcam(self, checked):
        self.async_write(lambda: setattr(self.ec, "webcam_enabled", checked), self.scenario_status)

    def toggle_swap(self, checked):
        self.async_write(lambda: self.ec.swap_fn_win(checked), self.scenario_status)

    def toggle_governor(self, checked):
        # Design note: the governor runs in-process, so it lives and dies
        # with this window — closing the GUI hands fan control back to the
        # laptop firmware. That is a deliberate trade: no privileged daemon,
        # no boot-time writes, but no fan policy while the GUI is closed.
        # External writers (Fn+arrow hotkeys, a scenario pick from the CLI)
        # are detected via the EC fingerprint and the manual-override stamp
        # (fan.touch_manual_stamp); on detection the governor stands by
        # instead of fighting the user.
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
            self.governor_status.setText("off — firmware controls fans")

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
            boost = bool(self.ec.cooler_boost)
            self.boost_sw.setChecked(boost)
            self.rotor.set_on(boost)
            self.editor.set_locked(boost, "Cooler Boost is on — fans run at maximum" if boost else "")
            self.webcam_sw.setChecked(self.ec.webcam_enabled)
            self.swap_sw.setChecked(self.ec.fn_win_swapped)
            self.fw_chip.setText(f"FW {self.ec.fw_version}")
            self.fw_chip.setToolTip(f"EC firmware released {self.ec.fw_release_date}")
            active = self.mgr._active
            for key, tile in self.scenario_tiles.items():
                tile.set_active(key == active)
            t = self.ec.cpu_temp
            self._cpu_temp = None if t is None else float(t)
            self.band.set_temp(t)
            self.editor.set_live(t)
            self._update_readout()
            self._update_override()
        except Exception as e:
            self.scenario_status.setText(f"EC read error: {e}")

    def shutdown(self):
        if self._governor:
            self._governor.stop()
            self._governor = None
        super().shutdown()
