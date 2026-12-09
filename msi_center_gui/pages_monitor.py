"""Dashboard and Diagnostics pages."""

from PyQt6.QtCore import Qt, QTimer, QThread, pyqtSignal
from PyQt6.QtWidgets import (
    QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QPlainTextEdit, QGridLayout,
)

from .widgets import Card, TempGauge, Meter, Worker, Page, hrow
from msi_center_linux.scenarios import create_default_manager
from msi_center_linux.diagnostics import Diagnostics


class DashboardPage(Page):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.mgr = create_default_manager()
        root = QVBoxLayout(self)
        root.setContentsMargins(28, 24, 28, 24)
        root.setSpacing(16)
        root.addLayout(self.header("Dashboard", "Live hardware status — refreshes every 2 seconds"))

        grid = QGridLayout()
        grid.setSpacing(14)

        cpu_card = Card("CPU")
        self.cpu_gauge = TempGauge("CPU package", "°C")
        cpu_card.body().addWidget(self.cpu_gauge)
        gpu_card = Card("GPU")
        self.gpu_gauge = TempGauge("GPU", "°C")
        gpu_card.body().addWidget(self.gpu_gauge)
        fan_card = Card("Fans")
        self.fan_meter = Meter("CPU fan")
        self.fan_meter2 = Meter("GPU fan")
        fan_card.body().addWidget(self.fan_meter)
        fan_card.body().addWidget(self.fan_meter2)
        batt_card = Card("Battery")
        self.batt_meter = Meter("Charge")
        batt_card.body().addWidget(self.batt_meter)

        for i, card in enumerate((cpu_card, gpu_card, fan_card, batt_card)):
            grid.addWidget(card, 0, i)
        root.addLayout(grid)

        sc_card = Card("Active scenario")
        self.scenario_label = QLabel("—")
        self.scenario_label.setObjectName("bigValue")
        self.scenario_label.setStyleSheet("font-size: 24px;")
        self.scenario_sub = QLabel("")
        self.scenario_sub.setObjectName("subLabel")
        self.scenario_sub.setWordWrap(True)
        sc_card.body().addWidget(self.scenario_label)
        sc_card.body().addWidget(self.scenario_sub)
        root.addWidget(sc_card)

        root.addStretch(1)
        self.refresh()

    def refresh(self):
        try:
            s = self.mgr.monitor.get_summary()
        except Exception as e:
            self.scenario_sub.setText(f"monitor error: {e}")
            return

        cpu = s["cpu"]
        gpu = s["gpu"]
        self.cpu_gauge.set_value(cpu["temp"],
                                  f"fan {cpu['fan_rpm']} RPM · {len(cpu['core_temps'])} cores")
        nv = f" · NVIDIA {gpu['nvidia_temp']}°C {gpu['utilization']}%" if gpu["nvidia_temp"] is not None else ""
        self.gpu_gauge.set_value(gpu["temp"], f"fan {gpu['fan_rpm']} RPM{nv}")
        self.fan_meter.set(cpu["fan_rpm"] / 6000.0, f"{cpu['fan_rpm']}", "RPM")
        self.fan_meter2.set(gpu["fan_rpm"] / 6000.0, f"{gpu['fan_rpm']}", "RPM")

        b = s["battery"]
        status = b["status"]
        self.batt_meter.set(b["percent"] / 100.0, f"{b['percent']}%",
                            f"{status} · health {b['health']:.0f}% · {b['cycles']} cycles")

        try:
            status_d = self.mgr.get_status()
            active = status_d.get("active")
            if active:
                self.scenario_label.setText(active)
            elif status_d.get("detected"):
                self.scenario_label.setText(f"{status_d['detected'].replace('_', ' ').title()} (detected)")
            else:
                self.scenario_label.setText("Custom / none")
            ec = s["ec"]
            self.scenario_sub.setText(
                f"EC: {ec['shift_mode']} · fan {ec['fan_mode']} · "
                f"boost {'on' if ec['cooler_boost'] else 'off'} · "
                f"super-battery {'on' if ec['super_battery'] else 'off'} · "
                f"profile {status_d['power_profile']}"
            )
        except Exception as e:
            self.scenario_label.setText("—")
            self.scenario_sub.setText(f"status error: {e}")


class _DiagWorker(QThread):
    done = pyqtSignal(str)

    def run(self):
        diag = Diagnostics()
        self.done.emit(diag.format_text(diag.collect()))


class DiagnosticsPage(Page):
    def __init__(self, parent=None):
        super().__init__(parent)
        root = QVBoxLayout(self)
        root.setContentsMargins(28, 24, 28, 24)
        root.setSpacing(12)
        root.addLayout(self.header(
            "Diagnostics",
            "Boot timing, failed units, SMART health, memory, disk, journal usage. Read-only."))

        row = QHBoxLayout()
        self.run_btn = QPushButton("Run diagnostics")
        self.run_btn.setObjectName("accent")
        self.run_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.run_btn.clicked.connect(self.run_diagnostics)
        row.addWidget(self.run_btn)
        row.addStretch(1)
        root.addLayout(row)

        self.output = QPlainTextEdit()
        self.output.setReadOnly(True)
        self.output.setPlaceholderText("Press “Run diagnostics”…")
        root.addWidget(self.output, 1)
        self._worker = None
        self._ran_once = False

    def refresh(self):
        # Auto-run once when the page is first shown.
        if not self._ran_once:
            self._ran_once = True
            QTimer.singleShot(0, self.run_diagnostics)

    def run_diagnostics(self):
        self.run_btn.setEnabled(False)
        self.output.setPlainText("Collecting… (SMART may take a few seconds)")
        self._worker = _DiagWorker(self)
        self._worker.done.connect(self._on_done)
        self._workers.append(self._worker)  # so Page.shutdown() can stop it
        self._worker.start()

    def _on_done(self, text: str):
        self.output.setPlainText(text)
        self.run_btn.setEnabled(True)
