"""Dashboard and Diagnostics pages (visual overhaul, behavior unchanged)."""

import time

from PyQt6.QtCore import Qt, QTimer, QThread, pyqtSignal
from PyQt6.QtWidgets import (
    QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QPlainTextEdit, QGridLayout,
)

from msi_center_linux.scenarios import create_default_manager
from msi_center_linux.diagnostics import Diagnostics

from .theme import ACCENT, TEXT
from .widgets import (
    Card, Page, TempGauge, RingGauge, Meter, Sparkline, StatusDot, make_chip,
)

# Inline override for a "lit" chip (boost on, super-battery on).
CHIP_ON = (f"background: rgba(228, 0, 43, 0.22); border: 1px solid {ACCENT}; "
           f"border-radius: 11px; padding: 3px 11px; color: {TEXT};")


def _set_chip(chip, text: str, on: bool = False):
    chip.setText(text)
    chip.setStyleSheet(CHIP_ON if on else "")


class DashboardPage(Page):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.mgr = create_default_manager()
        self._last_push = 0.0

        root = QVBoxLayout(self)
        root.setContentsMargins(28, 24, 28, 24)
        root.setSpacing(16)
        root.addLayout(self.header("Dashboard", "Live hardware status — refreshes every 2 seconds"))

        # ── row 1: CPU / GPU gauges, fans, battery ring ──
        top = QHBoxLayout()
        top.setSpacing(14)

        cpu_card = Card("CPU")
        self.cpu_gauge = TempGauge("CPU package", "°C")
        self.cpu_gauge.setMinimumSize(130, 150)
        cpu_card.body().addWidget(self.cpu_gauge, 1)

        gpu_card = Card("GPU")
        self.gpu_gauge = TempGauge("GPU", "°C")
        self.gpu_gauge.setMinimumSize(130, 150)
        gpu_card.body().addWidget(self.gpu_gauge, 1)

        fan_card = Card("Fans")
        self.fan_meter = Meter("CPU fan")
        self.fan_meter2 = Meter("GPU fan")
        fan_card.body().addWidget(self.fan_meter)
        fan_card.body().addWidget(self.fan_meter2)
        fan_card.body().addStretch(1)

        batt_card = Card("Battery")
        self.batt_ring = RingGauge("Charge")
        self.batt_ring.setMinimumSize(130, 150)
        batt_card.body().addWidget(self.batt_ring, 1)

        for card in (cpu_card, gpu_card, fan_card, batt_card):
            top.addWidget(card, 1)
        root.addLayout(top, 3)
        # ── row 2: active-scenario hero + CPU sparkline ──
        bottom = QHBoxLayout()
        bottom.setSpacing(14)

        hero = Card("Active scenario", hero=True)
        self.profile_chip = make_chip("Profile · —")
        hero.add_header_widget(self.profile_chip)
        self.scenario_label = QLabel("—")
        self.scenario_label.setObjectName("bigValue")
        self.scenario_label.setStyleSheet("font-size: 28px;")
        hero.body().addWidget(self.scenario_label)

        chips = QGridLayout()
        chips.setSpacing(8)
        self.chip_shift = make_chip("Shift —")
        self.chip_fan = make_chip("Fan —")
        self.chip_boost = make_chip("Boost —")
        self.chip_super = make_chip("Super battery —")
        chips.addWidget(self.chip_shift, 0, 0)
        chips.addWidget(self.chip_fan, 0, 1)
        chips.addWidget(self.chip_boost, 1, 0)
        chips.addWidget(self.chip_super, 1, 1)
        chips.setColumnStretch(2, 1)
        hero.body().addLayout(chips)

        self.scenario_sub = QLabel("")
        self.scenario_sub.setObjectName("subLabel")
        self.scenario_sub.setWordWrap(True)
        self.scenario_sub.hide()
        hero.body().addWidget(self.scenario_sub)
        hero.body().addStretch(1)
        bottom.addWidget(hero, 4)

        spark_card = Card("CPU temperature")
        spark_card.add_header_widget(make_chip("last 2 min"))
        self.spark = Sparkline(maxlen=60)
        self.spark.setMinimumHeight(80)
        spark_card.body().addWidget(self.spark, 1)
        bottom.addWidget(spark_card, 5)

        root.addLayout(bottom, 2)
        self.refresh()

    def _show_error(self, text: str):
        self.scenario_sub.setText(text)
        self.scenario_sub.setVisible(bool(text))
    def refresh(self):
        try:
            s = self.mgr.monitor.get_summary()
        except Exception as e:
            self._show_error(f"monitor error: {e}")
            return
        self._show_error("")

        cpu = s["cpu"]
        gpu = s["gpu"]
        self.cpu_gauge.set_value(cpu["temp"], f"{len(cpu['core_temps'])} cores")
        nv = (f"NVIDIA {gpu['nvidia_temp']}°C · {gpu['utilization']}%"
              if gpu["nvidia_temp"] is not None else "")
        self.gpu_gauge.set_value(gpu["temp"], nv)
        self.fan_meter.set(cpu["fan_rpm"] / 6000.0, f"{cpu['fan_rpm']}", "RPM")
        self.fan_meter2.set(gpu["fan_rpm"] / 6000.0, f"{gpu['fan_rpm']}", "RPM")

        b = s["battery"]
        self.batt_ring.set_value(b["percent"], f"{b['status']} · health {b['health']:.0f}%")
        self.batt_ring.setToolTip(
            f"{b['status']} · health {b['health']:.0f}% · {b['cycles']} cycles")

        # sparkline: at most one point per ~1.5 s, even if refresh() fires on page switch
        now = time.monotonic()
        if now - self._last_push >= 1.5:
            self._last_push = now
            self.spark.push(cpu["temp"])

        try:
            status_d = self.mgr.get_status()
            active = status_d.get("active")
            if active:
                self.scenario_label.setText(active)
            elif status_d.get("detected"):
                self.scenario_label.setText(
                    f"{status_d['detected'].replace('_', ' ').title()} (detected)")
            else:
                self.scenario_label.setText("Custom / none")
            ec = s["ec"]
            _set_chip(self.chip_shift, f"Shift · {ec['shift_mode']}")
            _set_chip(self.chip_fan, f"Fan · {ec['fan_mode']}")
            _set_chip(self.chip_boost, f"Boost {'on' if ec['cooler_boost'] else 'off'}",
                      bool(ec["cooler_boost"]))
            _set_chip(self.chip_super,
                      f"Super battery {'on' if ec['super_battery'] else 'off'}",
                      bool(ec["super_battery"]))
            self.profile_chip.setText(f"Profile · {status_d.get('power_profile', '—')}")
        except Exception as e:
            self.scenario_label.setText("—")
            self._show_error(f"status error: {e}")
class _DiagWorker(QThread):
    done = pyqtSignal(str)
    failed = pyqtSignal(str)

    def run(self):
        try:
            diag = Diagnostics()
            self.done.emit(diag.format_text(diag.collect()))
        except Exception as e:  # never let an exception escape a QThread
            self.failed.emit(str(e))


class DiagnosticsPage(Page):
    def __init__(self, parent=None):
        super().__init__(parent)
        root = QVBoxLayout(self)
        root.setContentsMargins(28, 24, 28, 24)
        root.setSpacing(14)

        top = QHBoxLayout()
        top.setSpacing(14)
        top.addLayout(self.header(
            "Diagnostics",
            "Boot timing, failed units, SMART health, memory, disk, journal usage. Read-only."), 1)
        self.run_btn = QPushButton("Run diagnostics")
        self.run_btn.setObjectName("accent")
        self.run_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.run_btn.clicked.connect(self.run_diagnostics)
        top.addWidget(self.run_btn, 0, Qt.AlignmentFlag.AlignTop)
        root.addLayout(top)

        card = Card("Report")
        self.status_dot = StatusDot("Not run yet", "idle")
        card.add_header_widget(self.status_dot)
        self.output = QPlainTextEdit()
        self.output.setReadOnly(True)
        self.output.setPlaceholderText("Press “Run diagnostics”…")
        card.body().addWidget(self.output, 1)
        root.addWidget(card, 1)

        self._worker = None
        self._ran_once = False
    def refresh(self):
        # Auto-run once when the page is first shown.
        if not self._ran_once:
            self._ran_once = True
            QTimer.singleShot(0, self.run_diagnostics)

    def run_diagnostics(self):
        self.run_btn.setEnabled(False)
        self.status_dot.set_state("warn", "Collecting…")
        self.output.setPlainText("Collecting… (SMART may take a few seconds)")
        self._worker = _DiagWorker(self)
        self._worker.done.connect(self._on_done)
        self._worker.failed.connect(self._on_failed)
        self._workers.append(self._worker)  # so Page.shutdown() can stop it
        self._worker.start()

    def _on_done(self, text: str):
        self.output.setPlainText(text)
        self.run_btn.setEnabled(True)
        self.status_dot.set_state("ok", "Complete")
        self.notify("Diagnostics complete", "ok")

    def _on_failed(self, msg: str):
        self.output.setPlainText(f"Diagnostics failed: {msg}")
        self.run_btn.setEnabled(True)
        self.status_dot.set_state("bad", "Failed")
        self.notify(f"Diagnostics failed: {msg}", "bad")
