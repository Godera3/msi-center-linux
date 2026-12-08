"""Performance, Battery, Keyboard, Display pages."""

from PyQt6.QtCore import Qt, QThread, pyqtSignal
from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QButtonGroup,
    QSpinBox, QCheckBox, QScrollArea,
)

from msi_center_linux.ec import MSIECController, FanMode
from msi_center_linux.scenarios import create_default_manager
from msi_center_linux.power import PowerController
from msi_center_linux.keyboard import KeyboardBacklight, BacklightLevel
from msi_center_linux.fan import ThermalGovernor
from msi_center_linux.color import ColorController, GAMMA_PRESETS

from .widgets import Card


def page_header(title, subtitle):
    c = QVBoxLayout()
    t = QLabel(title)
    t.setObjectName("appTitle")
    t.setStyleSheet("padding: 0;")
    s = QLabel(subtitle)
    s.setObjectName("subLabel")
    c.addWidget(t)
    c.addWidget(s)
    return c


def make_toggle(text):
    b = QPushButton(text)
    b.setObjectName("action")
    b.setCheckable(True)
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    return b


def make_button(text):
    b = QPushButton(text)
    b.setObjectName("action")
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    return b


class PerformancePage(QWidget):
    governor_update = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.governor_update.connect(self._set_governor_status)
        self.mgr = create_default_manager()
        self.ec = self.mgr.ec
        root = QVBoxLayout(self)
        root.setContentsMargins(28, 24, 28, 24)
        root.setSpacing(14)
        root.addLayout(page_header("Performance", "Scenarios, fan control, and EC toggles"))

        # Scenario buttons
        sc_card = Card("User scenario")
        row = QHBoxLayout()
        self.scenario_buttons = {}
        for key in ("extreme_performance", "balanced", "silent", "super_battery"):
            sc = self.mgr.scenarios[key]
            b = make_button(sc.name)
            b.setToolTip(sc.description)
            b.clicked.connect(lambda checked=False, k=key: self.apply_scenario(k))
            row.addWidget(b)
            self.scenario_buttons[key] = b
        sc_card.body().addLayout(row)
        self.scenario_status = QLabel("")
        self.scenario_status.setObjectName("subLabel")
        sc_card.body().addWidget(self.scenario_status)
        root.addWidget(sc_card)

        # Fan mode + boost
        fan_card = Card("Fan control")
        fan_row = QHBoxLayout()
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

        boost_row = QHBoxLayout()
        self.boost_btn = make_toggle("Cooler Boost")
        self.boost_btn.clicked.connect(self.toggle_boost)
        boost_row.addWidget(self.boost_btn)
        boost_row.addStretch(1)
        fan_card.body().addLayout(boost_row)

        self.governor_btn = make_toggle("Thermal governor (this session)")
        self.governor_btn.setToolTip(
            "Polls CPU temperature and switches fan modes automatically. "
            "For a persistent service: sudo systemctl enable --now msi-center-fan")
        self.governor_btn.clicked.connect(self.toggle_governor)
        self.governor_status = QLabel("off")
        self.governor_status.setObjectName("subLabel")
        gov_row = QHBoxLayout()
        gov_row.addWidget(self.governor_btn)
        gov_row.addWidget(self.governor_status)
        gov_row.addStretch(1)
        fan_card.body().addLayout(gov_row)
        root.addWidget(fan_card)

        # EC toggles
        ec_card = Card("Embedded controller")
        ec_row = QHBoxLayout()
        self.webcam_btn = make_toggle("Webcam enabled")
        self.webcam_btn.clicked.connect(self.toggle_webcam)
        self.swap_btn = make_toggle("Swap Fn / Win keys")
        self.swap_btn.clicked.connect(self.toggle_swap)
        ec_row.addWidget(self.webcam_btn)
        ec_row.addWidget(self.swap_btn)
        ec_row.addStretch(1)
        ec_card.body().addLayout(ec_row)
        self.fw_label = QLabel("")
        self.fw_label.setObjectName("subLabel")
        ec_card.body().addWidget(self.fw_label)
        root.addWidget(ec_card)

        root.addStretch(1)
        self._governor = None
        self.refresh()

    # ── actions ─────────────────────────────────────────────
    def apply_scenario(self, key):
        result = self.mgr.apply_scenario(key)
        if result["ok"]:
            self.scenario_status.setText(f"Applied {key.replace('_', ' ')}.")
        else:
            failed = {k: v for k, v in result["steps"].items() if not v.startswith("ok")}
            self.scenario_status.setText(f"Partial failure: {failed}")
        self.refresh()

    def set_fan_mode(self, mode):
        try:
            self.ec.fan_mode = mode
        except Exception as e:
            self.scenario_status.setText(f"fan mode failed: {e}")
        self.refresh()

    def toggle_boost(self, checked):
        try:
            self.ec.cooler_boost = checked
        except Exception as e:
            self.scenario_status.setText(f"boost failed: {e}")
        self.refresh()

    def toggle_webcam(self, checked):
        try:
            self.ec.webcam_enabled = checked
        except Exception as e:
            self.scenario_status.setText(f"webcam toggle failed: {e}")
        self.refresh()

    def toggle_swap(self, checked):
        try:
            self.ec.swap_fn_win(checked)
        except Exception as e:
            self.scenario_status.setText(f"fn/win swap failed: {e}")
        self.refresh()

    def toggle_governor(self, checked):
        if checked:
            self._governor = ThermalGovernor(self.ec, interval=5.0)
            import threading
            self._governor_thread = threading.Thread(
                target=self._governor.run, kwargs={"on_update": self._on_governor}, daemon=True)
            self._governor_thread.start()
            self.governor_status.setText("running (5s poll)")
        else:
            if self._governor:
                self._governor.stop()
                self._governor = None
            self.governor_status.setText("off")

    def _on_governor(self, status):
        # Called from the governor thread; hand off to the GUI thread via signal
        if "error" in status:
            self.governor_update.emit(f"error: {status['error']}")
        else:
            self.governor_update.emit(f"{status['cpu_temp']}°C → {status['target']}")

    def _set_governor_status(self, text):
        try:
            self.governor_status.setText(text)
        except RuntimeError:
            pass

    # ── state sync ─────────────────────────────────────────
    def refresh(self):
        try:
            fan = self.ec.fan_mode
            for mode, btn in self.fan_buttons.items():
                btn.setChecked(mode == fan)
            self.boost_btn.setChecked(self.ec.cooler_boost)
            self.webcam_btn.setChecked(self.ec.webcam_enabled)
            self.swap_btn.setChecked(self.ec.fn_win_swapped)
            self.fw_label.setText(f"EC firmware {self.ec.fw_version} · {self.ec.fw_release_date}")
        except Exception as e:
            self.scenario_status.setText(f"EC read error: {e}")


class BatteryPage(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.power = PowerController()
        root = QVBoxLayout(self)
        root.setContentsMargins(28, 24, 28, 24)
        root.setSpacing(14)
        root.addLayout(page_header("Battery", "Charge limit, health and power profile"))

        info_card = Card("Status")
        self.status_label = QLabel("—")
        self.status_label.setStyleSheet("font-size: 15px;")
        self.health_label = QLabel("")
        self.health_label.setObjectName("subLabel")
        self.detail_label = QLabel("")
        self.detail_label.setObjectName("subLabel")
        info_card.body().addWidget(self.status_label)
        info_card.body().addWidget(self.health_label)
        info_card.body().addWidget(self.detail_label)
        root.addWidget(info_card)

        limit_card = Card("Charge limit")
        super_row = QHBoxLayout()
        self.super_btn = make_toggle("Super Battery — 80% limit")
        self.super_btn.clicked.connect(self.toggle_super_battery)
        super_row.addWidget(self.super_btn)
        super_row.addStretch(1)
        limit_card.body().addLayout(super_row)
        thr_row = QHBoxLayout()
        thr_row.addWidget(QLabel("Custom threshold (TLP): start"))
        self.start_spin = QSpinBox(); self.start_spin.setRange(0, 99); self.start_spin.setValue(70)
        thr_row.addWidget(self.start_spin)
        thr_row.addWidget(QLabel("stop"))
        self.stop_spin = QSpinBox(); self.stop_spin.setRange(1, 100); self.stop_spin.setValue(80)
        thr_row.addWidget(self.stop_spin)
        apply_btn = make_button("Apply")
        apply_btn.clicked.connect(self.apply_thresholds)
        thr_row.addWidget(apply_btn)
        thr_row.addStretch(1)
        limit_card.body().addLayout(thr_row)
        self.limit_status = QLabel("")
        self.limit_status.setObjectName("subLabel")
        limit_card.body().addWidget(self.limit_status)
        root.addWidget(limit_card)

        prof_card = Card("Power profile")
        prof_row = QHBoxLayout()
        self.profile_buttons = {}
        for profile, label in (("performance", "Performance"), ("balanced", "Balanced"), ("power-saver", "Power saver")):
            b = make_toggle(label)
            b.clicked.connect(lambda checked=False, p=profile: self.set_profile(p))
            prof_row.addWidget(b)
            self.profile_buttons[profile] = b
        prof_row.addStretch(1)
        prof_card.body().addLayout(prof_row)
        root.addWidget(prof_card)
        root.addStretch(1)
        self.refresh()

    def toggle_super_battery(self, checked):
        self.power.charge_limit_enabled = checked
        self.refresh()

    def apply_thresholds(self):
        ok, detail = self.power.set_charge_threshold(self.start_spin.value(), self.stop_spin.value())
        self.limit_status.setText(detail)

    def set_profile(self, profile):
        self.power.set_power_profile(profile)
        self.refresh()

    def refresh(self):
        try:
            info = self.power.get_battery_info()
            unit = "mWh" if info.units == "energy" else "mAh"
            self.status_label.setText(f"{info.capacity_percent}% — {info.status}")
            self.health_label.setText(
                f"Health {info.health_percent:.1f}%  ·  {info.cycle_count} cycles  ·  "
                f"{info.capacity_full_mah}/{info.capacity_design_mah} {unit} full/design")
            self.detail_label.setText(
                f"Voltage {info.voltage_mv} mV  ·  Current {info.current_ma} mA")
            self.super_btn.setChecked(self.power.charge_limit_enabled)
            current = self.power.get_power_profile()
            for name, btn in self.profile_buttons.items():
                btn.setChecked(name == current)
        except Exception as e:
            self.status_label.setText(f"Battery read error: {e}")


class KeyboardPage(QWidget):
    LEVELS = [("Off", 0), ("Low", 1), ("Medium", 2), ("High", 3)]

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
        root.addLayout(page_header("Keyboard", "Single-zone backlight (msiacpi::kbd_backlight)"))

        card = Card("Backlight level")
        row = QHBoxLayout()
        self.buttons = {}
        for label, level in self.LEVELS:
            b = make_toggle(label)
            b.clicked.connect(lambda checked=False, l=level: self.set_level(l))
            row.addWidget(b)
            self.buttons[level] = b
        row.addStretch(1)
        card.body().addLayout(row)
        self.status = QLabel("")
        self.status.setObjectName("subLabel")
        card.body().addWidget(self.status)
        note = QLabel("Per-key RGB is not exposed by this machine's EC — only these four levels.")
        note.setObjectName("subLabel")
        note.setWordWrap(True)
        card.body().addWidget(note)
        root.addWidget(card)
        root.addStretch(1)
        self.refresh()

    def set_level(self, level):
        if not self.kb:
            self.status.setText(self.error or "keyboard backlight unavailable")
            return
        try:
            self.kb.set_level(BacklightLevel(level))
        except Exception as e:
            self.status.setText(f"failed: {e}")
        self.refresh()

    def refresh(self):
        if not self.kb:
            self.status.setText(self.error or "keyboard backlight unavailable")
            return
        try:
            current = int(self.kb.current_level)
            for level, btn in self.buttons.items():
                btn.setChecked(level == current)
            self.status.setText(f"Current level: {current}")
        except Exception as e:
            self.status.setText(f"read failed: {e}")


class DisplayPage(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.cc = ColorController()
        root = QVBoxLayout(self)
        root.setContentsMargins(28, 24, 28, 24)
        root.setSpacing(14)
        root.addLayout(page_header("Display", "Colour temperature (gamma presets) and DDC/CI"))

        card = Card("Gamma presets (X11)")
        row = QHBoxLayout()
        self.preset_buttons = {}
        for name in GAMMA_PRESETS:
            b = make_button(name.capitalize())
            b.clicked.connect(lambda checked=False, p=name: self.apply_preset(p))
            row.addWidget(b)
            self.preset_buttons[name] = b
        row.addStretch(1)
        card.body().addLayout(row)
        self.gamma_status = QLabel("")
        self.gamma_status.setObjectName("subLabel")
        card.body().addWidget(self.gamma_status)
        reset_btn = make_button("Reset to neutral")
        reset_btn.clicked.connect(self.reset_gamma)
        reset_row = QHBoxLayout()
        reset_row.addWidget(reset_btn)
        reset_row.addStretch(1)
        card.body().addLayout(reset_row)
        root.addWidget(card)

        ddc_card = Card("External monitors (DDC/CI)")
        self.ddc_info = QLabel("")
        self.ddc_info.setWordWrap(True)
        ddc_card.body().addWidget(self.ddc_info)
        root.addWidget(ddc_card)
        root.addStretch(1)
        self.refresh()

    def apply_preset(self, preset):
        ok, detail = self.cc.apply_preset(preset)
        self.gamma_status.setText(detail)

    def reset_gamma(self):
        ok, detail = self.cc.reset()
        self.gamma_status.setText(detail)

    def refresh(self):
        st = self.cc.status()
        if st["x11_gamma_available"]:
            self.gamma_status.setText(
                f"X11 gamma available on: {', '.join(st['outputs']) or 'no connected outputs'}. "
                "Resets on re-login.")
        else:
            self.gamma_status.setText(f"Gamma presets need X11 (session: {st['session_type']}).")
        if st["ddcutil_available"]:
            displays = st["ddc_displays"]
            if displays:
                self.ddc_info.setText("Detected: " + ", ".join(
                    d.get("monitor", d.get("id", "?")) for d in displays) +
                    "\nUse the CLI for VCP control: msi-center-linux color --ddc-set 1 10 50")
            else:
                self.ddc_info.setText("ddcutil installed, no DDC/CI displays detected.")
        else:
            self.ddc_info.setText("ddcutil not installed — DDC/CI control unavailable. "
                                  "Install ddcutil to control external monitors.")
