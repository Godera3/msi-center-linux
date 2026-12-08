"""Dashboard and Diagnostics pages."""

from PyQt6.QtCore import Qt, QThread, pyqtSignal
from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QPlainTextEdit,
    QProgressBar, QGridLayout,
)

from .widgets import Card, StatBlock
from msi_center_linux.scenarios import create_default_manager
from msi_center_linux.diagnostics import Diagnostics


class DashboardPage(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.mgr = create_default_manager()
        root = QVBoxLayout(self)
        root.setContentsMargins(28, 24, 28, 24)
        root.setSpacing(16)

        header = QLabel("Dashboard")
        header.setObjectName("appTitle")
        header.setStyleSheet("padding: 0;")
        sub = QLabel("Live hardware status — refreshes every 2 seconds")
        sub.setObjectName("subLabel")
        root.addWidget(header)
        root.addWidget(sub)

        grid = QGridLayout()
        grid.setSpacing(14)
        self.cpu = StatBlock("CPU Package", "°C")
        self.gpu = StatBlock("GPU", "°C")
        self.fan = StatBlock("CPU Fan", "RPM")
        self.battery = StatBlock("Battery", "%")
        for i, w in enumerate((self.cpu, self.gpu, self.fan, self.battery)):
            card = Card()
            card.body().addWidget(w)
            grid.addWidget(card, 0, i)
        root.addLayout(grid)

        scenario_card = Card("Active scenario")
        self.scenario_label = QLabel("—")
        self.scenario_label.setObjectName("bigValue")
        self.scenario_label.setStyleSheet("font-size: 24px;")
        self.scenario_sub = QLabel("")
        self.scenario_sub.setObjectName("subLabel")
        scenario_card.body().addWidget(self.scenario_label)
        scenario_card.body().addWidget(self.scenario_sub)
        root.addWidget(scenario_card)

        self.battery_bar = QProgressBar()
        self.battery_bar.setRange(0, 100)
        self.battery_bar.setTextVisible(False)
        batt_card = Card("Battery level")
        batt_card.body().addWidget(self.battery_bar)
        self.battery_detail = QLabel("")
        self.battery_detail.setObjectName("subLabel")
        batt_card.body().addWidget(self.battery_detail)
        root.addWidget(batt_card)

        root.addStretch(1)

    def refresh(self):
        try:
            summary = self.mgr.monitor.get_summary()
        except Exception as e:
            self.scenario_sub.setText(f"monitor error: {e}")
            return
        s = summary
        self.cpu.set(str(s["cpu"]["temp"]), f"fan {s['cpu']['fan_rpm']} RPM")
        gpu_sub = []
        if s["gpu"]["nvidia_temp"] is not None:
            gpu_sub.append(f"NV {s['gpu']['nvidia_temp']}°C · {s['gpu']['utilization']}%")
        if s["gpu"]["memory_used"] is not None:
            gpu_sub.append(f"{s['gpu']['memory_used']}/{s['gpu']['memory_total']} MB VRAM")
        self.gpu.set(str(s["gpu"]["temp"]), " · ".join(gpu_sub))
        self.fan.set(str(s["cpu"]["fan_rpm"]), f"GPU fan {s['gpu']['fan_rpm']} RPM")
        b = s["battery"]
        self.battery.set(str(b["percent"]), f"{b['status']} · health {b['health']:.0f}% · {b['cycles']} cycles")
        self.battery_bar.setValue(int(b["percent"]))
        self.battery_detail.setText(
            f"{b['status']} — {b['capacity_now']}/{b['capacity_full']} mAh"
        )
        try:
            status = self.mgr.get_status()
            active = status.get("active")
            if active:
                self.scenario_label.setText(active)
            elif status.get("detected"):
                self.scenario_label.setText(f"{status['detected'].replace('_', ' ').title()} (detected)")
            else:
                self.scenario_label.setText("Custom / none")
            self.scenario_sub.setText(
                f"EC: {s['ec']['shift_mode']} · fan {s['ec']['fan_mode']} · "
                f"boost {'on' if s['ec']['cooler_boost'] else 'off'} · "
                f"super-battery {'on' if s['ec']['super_battery'] else 'off'}"
            )
        except Exception as e:
            self.scenario_label.setText("—")
            self.scenario_sub.setText(f"status error: {e}")


class _DiagWorker(QThread):
    done = pyqtSignal(str)

    def run(self):
        diag = Diagnostics()
        self.done.emit(diag.format_text(diag.collect()))


class DiagnosticsPage(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        root = QVBoxLayout(self)
        root.setContentsMargins(28, 24, 28, 24)
        root.setSpacing(12)

        header = QLabel("Diagnostics")
        header.setObjectName("appTitle")
        header.setStyleSheet("padding: 0;")
        root.addWidget(header)
        sub = QLabel("Boot timing, failed units, SMART health, memory, disk, journal usage. Read-only.")
        sub.setObjectName("subLabel")
        root.addWidget(sub)

        row = QHBoxLayout()
        self.run_btn = QPushButton("Run diagnostics")
        self.run_btn.setObjectName("accent")
        self.run_btn.clicked.connect(self.run_diagnostics)
        row.addWidget(self.run_btn)
        row.addStretch(1)
        root.addLayout(row)

        self.output = QPlainTextEdit()
        self.output.setReadOnly(True)
        self.output.setPlaceholderText("Press “Run diagnostics”…")
        root.addWidget(self.output, 1)
        self._worker = None

    def run_diagnostics(self):
        self.run_btn.setEnabled(False)
        self.output.setPlainText("Collecting… (SMART may take a few seconds)")
        self._worker = _DiagWorker()
        self._worker.done.connect(self._on_done)
        self._worker.start()

    def _on_done(self, text: str):
        self.output.setPlainText(text)
        self.run_btn.setEnabled(True)
