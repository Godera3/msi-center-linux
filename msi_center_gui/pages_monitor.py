"""Dashboard and Diagnostics pages (visual overhaul)."""

import json
import re
import subprocess
import time
from pathlib import Path

from PyQt6.QtCore import (
    Qt, QTimer, QThread, QPropertyAnimation, QEasingCurve, pyqtSignal,
)
from PyQt6.QtWidgets import (
    QApplication, QFrame, QGraphicsOpacityEffect, QGridLayout, QHBoxLayout,
    QLabel, QPushButton, QScrollArea, QSizePolicy, QVBoxLayout, QWidget,
)

from msi_center_linux.scenarios import create_default_manager
from msi_center_linux.diagnostics import Diagnostics
from msi_center_linux.diagnostics_model import build_snapshot, grade, parse_boot_total
from .theme import ACCENT, TEXT, OK, WARN, BAD, TEXT_DIM
from .widgets import (
    Card, Page, TempGauge, RingGauge, Meter, Sparkline, Worker, make_chip,
    make_button, Switch, set_tracking,
)
from .widgets_diag import (
    HealthScoreGauge, HorizontalBarChart, MetricRing, PulseDot, Modal,
    score_color, usage_color,
)

# Inline override for a "lit" chip (boost on, super-battery on).
CHIP_ON = (f"background: rgba(228, 0, 43, 0.22); border: 1px solid {ACCENT}; "
           f"border-radius: 11px; padding: 3px 11px; color: {TEXT};")


def _set_chip(chip, text: str, on: bool = False):
    chip.setText(text)
    chip.setStyleSheet(CHIP_ON if on else "")


# ═════════════════════════════ Dashboard ═════════════════════════════

class DashboardPage(Page):
    _summary_ready = pyqtSignal(object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.mgr = create_default_manager()
        self._last_push = 0.0
        self._sum_worker = None
        self._summary_ready.connect(self._apply_summary)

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

        fan_card = Card("Fans & load")
        self.fan_meter = Meter("CPU fan")
        self.fan_meter2 = Meter("GPU fan")
        self.cpu_load = Meter("CPU load")
        self.gpu_load = Meter("GPU load")
        fan_card.body().addWidget(self.fan_meter)
        fan_card.body().addWidget(self.fan_meter2)
        fan_card.body().addWidget(self.cpu_load)
        fan_card.body().addWidget(self.gpu_load)
        fan_card.body().addStretch(1)

        batt_card = Card("Battery")
        self.batt_ring = RingGauge("Charge")
        self.batt_ring.setMinimumSize(130, 150)
        batt_card.body().addWidget(self.batt_ring, 1)
        self.batt_sub = QLabel("")
        self.batt_sub.setObjectName("subLabel")
        self.batt_sub.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        batt_card.body().addWidget(self.batt_sub)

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
        # Heavy reads (nvidia-smi, /proc/stat sampling) run in a worker so
        # the 2 s poll never blocks the GUI thread and stutters the desktop.
        if self._sum_worker is not None and self._sum_worker.isRunning():
            return
        # prune finished workers, otherwise this list grows forever (one per poll)
        self._workers = [x for x in self._workers if not x.isFinished()]
        w = Worker(lambda: self.mgr.monitor.get_summary(), self)
        w.done.connect(self._summary_ready.emit)
        w.failed.connect(lambda m: self._show_error(f"monitor error: {m}"))
        self._workers.append(w)
        self._sum_worker = w
        w.start()

    def _apply_summary(self, s):
        self._show_error("")

        cpu = s["cpu"]
        gpu = s["gpu"]
        self.cpu_gauge.set_value(cpu["temp"], f"{len(cpu['core_temps'])} cores")
        nv = (f"NVIDIA {gpu['nvidia_temp']}°C · {gpu['utilization']}%"
              if gpu["nvidia_temp"] is not None else "")
        self.gpu_gauge.set_value(gpu["temp"], nv)
        self.fan_meter.set(min(cpu["fan_rpm"] / 6000.0, 1.0), f"{cpu['fan_rpm']}", "RPM")
        gpct = gpu.get("fan_pct")
        self.fan_meter2.set((gpct or 0) / 100.0, f"{gpct}%" if gpct is not None else "—", "fan")
        cu = cpu.get("utilization") or [0.0]
        self.cpu_load.set(sum(cu) / len(cu) / 100.0, f"{sum(cu)/len(cu):.0f}%", "across cores")
        gu = gpu.get("utilization")
        self.gpu_load.set((gu or 0) / 100.0, f"{gu}%" if gu is not None else "—", "")

        b = s["battery"]
        self.batt_ring.set_value(b["percent"], f"{b['status']} · health {b['health']:.0f}%")
        self.batt_ring.setToolTip(
            f"{b['status']} · health {b['health']:.0f}% · {b['cycles']} cycles")
        eta = b.get("time_to_full") or b.get("time_to_empty")
        self.batt_sub.setText(f"{b['cycles']} cycles" + (f" · eta {eta} min" if eta else ""))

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
            # Profile chip follows the EC shift mode (hardware truth).
            shift_profile = {"eco": "Power saver", "comfort": "Balanced",
                             "turbo": "Performance"}.get(ec["shift_mode"], "—")
            self.profile_chip.setText(f"Profile · {shift_profile}")
        except Exception as e:
            self.scenario_label.setText("—")
            self._show_error(f"status error: {e}")


# ═════════════════════════════ Diagnostics ═════════════════════════════

_UNIT_RE = re.compile(r"^[\w:.@\-]+$")
_SPIN = "◜◝◞◟"


def _chip_css(kind: str) -> str:
    col = {"ok": OK, "warn": WARN, "bad": BAD}.get(kind)
    if not col:
        return ""
    return (f"background: rgba(255,255,255,0.04); border: 1px solid {col}; "
            f"border-radius: 11px; padding: 3px 11px; color: {col}; "
            f"font-weight: 700; font-size: 12px;")


def _read_uptime() -> float:
    try:
        with open("/proc/uptime") as f:
            return float(f.read().split()[0])
    except (OSError, ValueError, IndexError):
        return 0.0


def _fmt_uptime(s: float) -> str:
    s = int(s)
    d, rem = divmod(s, 86400)
    h, rem = divmod(rem, 3600)
    m, sec = divmod(rem, 60)
    return (f"{d}d " if d else "") + f"{h:02d}:{m:02d}:{sec:02d}"


def _ago(ts: float) -> str:
    n = int(time.time() - ts)
    if n < 10:
        return "just now"
    if n < 60:
        return f"{n}s ago"
    if n < 3600:
        return f"{n // 60} min ago"
    return f"{n // 3600} h ago"


def _fmt_mem(mb: float) -> str:
    return f"{mb / 1024:.1f} GB" if mb >= 1024 else f"{mb:.0f} MB"


def _clear_layout(lay):
    while lay.count():
        item = lay.takeAt(0)
        w = item.widget()
        if w is not None:
            w.deleteLater()
        elif item.layout() is not None:
            _clear_layout(item.layout())


class _Head(QPushButton):
    """Focusable card header: Space (native) and Enter both toggle."""

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.click()
        else:
            super().keyPressEvent(e)


class DiagCard(QFrame):
    """Collapsible card: keyboard-focusable header, summary chip, animated height."""

    def __init__(self, title: str, expanded: bool = True, parent=None):
        super().__init__(parent)
        self.setObjectName("card")
        self._expanded = expanded
        self._anim = None
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)

        self.head = _Head()
        self.head.setObjectName("diagHead")
        self.head.setCursor(Qt.CursorShape.PointingHandCursor)
        self.head.setStyleSheet(
            "QPushButton#diagHead { background: transparent; border: 1px solid transparent; "
            "border-radius: 12px; padding: 0; }"
            f"QPushButton#diagHead:hover {{ background: rgba(255,255,255,0.03); }}"
            f"QPushButton#diagHead:focus {{ border: 1px solid {ACCENT}; }}")
        hl = QHBoxLayout(self.head)
        hl.setContentsMargins(18, 14, 18, 14)
        hl.setSpacing(10)
        self.title_label = QLabel(title.upper())
        self.title_label.setObjectName("cardTitle")
        set_tracking(self.title_label, 1.5)
        self.summary = make_chip("")
        self.summary.hide()
        self.chevron = QLabel("▼")
        self.chevron.setObjectName("subLabel")
        hl.addWidget(self.title_label)
        hl.addStretch(1)
        hl.addWidget(self.summary)
        hl.addWidget(self.chevron)
        for child in (self.title_label, self.summary, self.chevron):
            child.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.head.clicked.connect(lambda: self.set_expanded(not self._expanded))
        lay.addWidget(self.head)

        self.content = QWidget()
        self.content.setStyleSheet("background: transparent;")
        self._body = QVBoxLayout(self.content)
        self._body.setContentsMargins(18, 0, 18, 16)
        self._body.setSpacing(10)
        lay.addWidget(self.content)
        self.content.setVisible(expanded)
        self._sync_chevron()

    def body(self) -> QVBoxLayout:
        return self._body

    def is_expanded(self) -> bool:
        return self._expanded

    def set_summary(self, text: str, kind: str = "neutral"):
        self.summary.setText(text)
        self.summary.setStyleSheet(_chip_css(kind))
        self.summary.setVisible(bool(text))

    def _sync_chevron(self):
        self.chevron.setText("▼" if self._expanded else "▶")

    def set_expanded(self, expanded: bool, animate: bool = True):
        if expanded == self._expanded:
            return
        self._expanded = expanded
        self._sync_chevron()
        if self._anim is not None:
            self._anim.stop()
            self._anim = None
        full = 16777215
        if not animate:
            self.content.setMaximumHeight(full)
            self.content.setVisible(expanded)
            return
        anim = QPropertyAnimation(self.content, b"maximumHeight", self)
        anim.setDuration(300)
        anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        if expanded:
            end = max(1, self.content.sizeHint().height())
            self.content.setMaximumHeight(0)
            self.content.show()
            anim.setStartValue(0)
            anim.setEndValue(end)
        else:
            anim.setStartValue(max(1, self.content.height()))
            anim.setEndValue(0)

        def _done():
            self.content.setMaximumHeight(full)
            if not self._expanded:
                self.content.hide()
            self._anim = None

        anim.finished.connect(_done)
        self._anim = anim
        anim.start()


class _ClickCard(Card):
    clicked = pyqtSignal()

    def __init__(self, title: str, parent=None):
        super().__init__(title, parent)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton and self.rect().contains(e.position().toPoint()):
            self.clicked.emit()
        super().mouseReleaseEvent(e)


class _DiagWorker(QThread):
    done = pyqtSignal(object)
    failed = pyqtSignal(str)

    def run(self):
        try:
            raw = Diagnostics().collect()
            self.done.emit(build_snapshot(raw))   # parsing + history file: off the GUI thread
        except Exception as e:  # never let an exception escape a QThread
            self.failed.emit(str(e))


class DiagnosticsPage(Page):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._snap = None
        self._worker = None
        self._ran_once = False
        self._first_scan = True
        self._cols = 0
        self._spin_i = 0

        root = QVBoxLayout(self)
        root.setContentsMargins(28, 24, 28, 24)
        root.setSpacing(14)

        # ── top bar ──
        top = QHBoxLayout()
        top.setSpacing(12)
        top.addLayout(self.header(
            "Diagnostics",
            "Boot, failed units, SMART, memory, disk, top consumers. Read-only."), 1)
        self.auto_sw = Switch("Auto re-scan (60 s)")
        self.auto_sw.clicked.connect(self._toggle_auto)
        top.addWidget(self.auto_sw)
        self.json_btn = make_button("Export JSON")
        self.json_btn.clicked.connect(lambda: self.export("json"))
        self.md_btn = make_button("Export Markdown")
        self.md_btn.clicked.connect(lambda: self.export("md"))
        top.addWidget(self.json_btn)
        top.addWidget(self.md_btn)
        self.run_btn = QPushButton("Re-scan")
        self.run_btn.setObjectName("accent")
        self.run_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.run_btn.clicked.connect(self.run_diagnostics)
        top.addWidget(self.run_btn)
        root.addLayout(top)

        # ── scroll area (hero + cards) ──
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        inner = QWidget()
        self._inner_lay = QVBoxLayout(inner)
        self._inner_lay.setContentsMargins(0, 0, 8, 0)
        self._inner_lay.setSpacing(14)
        scroll.setWidget(inner)
        root.addWidget(scroll, 1)

        self._build_hero(self._inner_lay)

        self.grid = QGridLayout()
        self.grid.setSpacing(14)
        self._inner_lay.addLayout(self.grid)
        self._inner_lay.addStretch(1)
        self._build_cards()
        self._reflow(1)

        self.modal = Modal(self)

        self._tick_timer = QTimer(self)
        self._tick_timer.timeout.connect(self._tick)
        self._auto_timer = QTimer(self)
        self._auto_timer.setInterval(60_000)
        self._auto_timer.timeout.connect(self._auto_tick)
        self._spin_timer = QTimer(self)
        self._spin_timer.setInterval(110)
        self._spin_timer.timeout.connect(self._spin)
        self._tick()

    # ───────────── build ─────────────

    def _build_hero(self, host):
        row = QHBoxLayout()
        row.setSpacing(14)

        self.boot_card = _ClickCard("Boot time")
        self.boot_val = QLabel("—")
        self.boot_val.setStyleSheet("font-size: 40px; font-weight: 800;")
        self.boot_verdict = QLabel("Not scanned")
        self.boot_verdict.setObjectName("subLabel")
        self.boot_card.body().addWidget(self.boot_val)
        self.boot_card.body().addWidget(self.boot_verdict)
        self.boot_card.body().addStretch(1)
        self.boot_card.clicked.connect(
            lambda: self._copy(self.boot_val.text(), "boot time") if self._snap else None)
        row.addWidget(self.boot_card, 1)

        self.health_card = _ClickCard("Health score")
        self.gauge = HealthScoreGauge("")
        self.gauge.setMinimumSize(150, 150)
        self.health_card.body().addWidget(self.gauge, 1)
        self.health_card.clicked.connect(
            lambda: self._copy(f"Health score {self._snap.score}/100", "health score")
            if self._snap else None)
        row.addWidget(self.health_card, 1)

        up_card = Card("System uptime")
        self.up_val = QLabel("—")
        self.up_val.setStyleSheet("font-size: 30px; font-weight: 800;")
        self.up_sub = QLabel("")
        self.up_sub.setObjectName("subLabel")
        up_card.body().addWidget(self.up_val)
        up_card.body().addWidget(self.up_sub)
        up_card.body().addStretch(1)
        row.addWidget(up_card, 1)

        scan_card = Card("Last scan")
        srow = QHBoxLayout()
        self.scan_dot = PulseDot(TEXT_DIM, pulsing=False)
        self.scan_val = QLabel("Not yet")
        self.scan_val.setStyleSheet("font-size: 24px; font-weight: 800;")
        srow.addWidget(self.scan_dot)
        srow.addWidget(self.scan_val)
        srow.addStretch(1)
        scan_card.body().addLayout(srow)
        self.scan_sub = QLabel("")
        self.scan_sub.setObjectName("subLabel")
        self.scan_sub.setWordWrap(True)
        scan_card.body().addWidget(self.scan_sub)
        scan_card.body().addStretch(1)
        row.addWidget(scan_card, 1)

        self._hero_cards = [self.boot_card, self.health_card, up_card, scan_card]
        host.addLayout(row)

    def _build_cards(self):
        # Boot
        self.c_boot = DiagCard("Boot performance", expanded=True)
        self.boot_phases = QLabel("")
        self.boot_phases.setObjectName("subLabel")
        self.boot_phases.setWordWrap(True)
        self.boot_chart = HorizontalBarChart(warn=1.0, bad=2.0)
        self.boot_chart.row_clicked.connect(
            lambda unit: self._copy(f"systemctl status {unit}", f"systemctl status {unit}"))
        hist_lbl = QLabel("LAST BOOTS (s)")
        hist_lbl.setObjectName("cardTitle")
        set_tracking(hist_lbl, 1.3)
        self.boot_spark = Sparkline(maxlen=10, unit=" s")
        self.boot_spark.setMinimumHeight(64)
        for w in (self.boot_phases, self.boot_chart, hist_lbl, self.boot_spark):
            self.c_boot.body().addWidget(w)

        # Failed units
        self.c_failed = DiagCard("Failed units", expanded=True)
        self.failed_pulse = PulseDot(BAD, pulsing=False)
        self.c_failed.head.layout().insertWidget(1, self.failed_pulse)
        self.failed_pulse.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.failed_box = QVBoxLayout()
        self.failed_box.setSpacing(6)
        self.c_failed.body().addLayout(self.failed_box)

        # SMART
        self.c_smart = DiagCard("SMART health", expanded=True)
        self.smart_box = QVBoxLayout()
        self.smart_box.setSpacing(6)
        self.c_smart.body().addLayout(self.smart_box)

        # Memory
        self.c_mem = DiagCard("Memory & swap", expanded=True)
        self.mem_ring = MetricRing("RAM · swap")
        self.mem_ring.setMinimumHeight(210)
        self.swap_chip = make_chip("")
        self.c_mem.body().addWidget(self.mem_ring)
        srow = QHBoxLayout()
        srow.addStretch(1)
        srow.addWidget(self.swap_chip)
        srow.addStretch(1)
        self.c_mem.body().addLayout(srow)

        # Top memory consumers
        self.c_top = DiagCard("Top memory consumers", expanded=True)
        self.top_chart = HorizontalBarChart(warn=1024.0, bad=2048.0)
        self.top_chart.fmt = _fmt_mem
        self.top_chart.tip_fmt = lambda v: f"{v:.0f} MB ({_fmt_mem(v)})"
        self.top_chart.row_clicked.connect(lambda c: self._copy(c, c))
        self.c_top.body().addWidget(self.top_chart)

        # Disk
        self.c_disk = DiagCard("Disk /", expanded=True)
        self.disk_ring = MetricRing("Root filesystem")
        self.disk_ring.setMinimumHeight(190)
        self.journal_lbl = QLabel("")
        self.journal_lbl.setObjectName("subLabel")
        self.journal_lbl.setWordWrap(True)
        self.c_disk.body().addWidget(self.disk_ring)
        self.c_disk.body().addWidget(self.journal_lbl)

        self._cards = [self.c_boot, self.c_failed, self.c_smart,
                       self.c_mem, self.c_top, self.c_disk]
        for c in self._cards:
            c.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum)

    def _reflow(self, cols: int):
        self._cols = cols
        for c in self._cards:
            self.grid.removeWidget(c)
        for i, c in enumerate(self._cards):
            self.grid.addWidget(c, i // cols, i % cols, Qt.AlignmentFlag.AlignTop)
        for k in range(2):
            self.grid.setColumnStretch(k, 1 if k < cols else 0)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        cols = 2 if self.width() >= 1180 else 1
        if cols != self._cols:
            self._reflow(cols)

    # ───────────── lifecycle ─────────────

    def refresh(self):
        # Auto-run once when the page is first shown.
        if not self._ran_once:
            self._ran_once = True
            QTimer.singleShot(0, self.run_diagnostics)

    def showEvent(self, e):
        super().showEvent(e)
        self._tick_timer.start(1000)
        self._tick()

    def hideEvent(self, e):
        super().hideEvent(e)
        self._tick_timer.stop()

    def shutdown(self):
        for t in (self._tick_timer, self._auto_timer, self._spin_timer):
            t.stop()
        super().shutdown()

    def keyPressEvent(self, e):
        if e.key() == Qt.Key.Key_Escape:
            for c in self._cards:
                c.set_expanded(False)
        else:
            super().keyPressEvent(e)

    # ───────────── scanning ─────────────

    def _start(self, w: QThread):
        self._workers = [x for x in self._workers if not x.isFinished()]
        self._workers.append(w)
        w.start()
        return w

    def run_diagnostics(self):
        if self._worker is not None and self._worker.isRunning():
            return
        self.run_btn.setEnabled(False)
        self._spin_i = 0
        self._spin()
        self._spin_timer.start()
        self._worker = _DiagWorker(self)
        self._worker.done.connect(self._on_done)
        self._worker.failed.connect(self._on_failed)
        self._start(self._worker)

    def _spin(self):
        self.run_btn.setText(f"{_SPIN[self._spin_i % 4]}  Scanning…")
        self._spin_i += 1

    def _scan_finished(self):
        self._spin_timer.stop()
        self.run_btn.setText("Re-scan")
        self.run_btn.setEnabled(True)

    def _toggle_auto(self, on: bool):
        if on:
            self._auto_timer.start()
        else:
            self._auto_timer.stop()

    def _auto_tick(self):
        if self.isVisible():     # never poke the drives while the page is hidden
            self.run_diagnostics()

    def _on_failed(self, msg: str):
        self._scan_finished()
        self.notify(f"Diagnostics failed: {msg}", "bad")

    def _on_done(self, snap):
        self._scan_finished()
        self._snap = snap
        try:
            self._apply(snap)
        except Exception as e:
            self.notify(f"Could not display results: {e}", "bad")
            return
        self.notify(f"Scan complete · health {snap.score}/100", "ok")
        if self._first_scan:
            self._first_scan = False
            self._stagger_in(self._hero_cards + self._cards)

    # ───────────── render ─────────────

    def _apply(self, s):
        raw = s.raw

        # hero: boot
        bt = s.boot_total
        if bt is None:
            self.boot_val.setText("—")
            self.boot_val.setStyleSheet("font-size: 40px; font-weight: 800;")
            self.boot_verdict.setText("Boot time unavailable")
        else:
            col, word = (OK, "Fast") if bt < 15 else (WARN, "Normal") if bt < 30 else (BAD, "Slow")
            self.boot_val.setText(f"{bt:.1f}s")
            self.boot_val.setStyleSheet(f"font-size: 40px; font-weight: 800; color: {col};")
            self.boot_verdict.setText(f"{word} · click to copy")

        # hero: health
        n = len(s.penalties)
        self.gauge.set_score(s.score, grade(s.score),
                             f"{n} issue{'s' if n != 1 else ''}" if n else "No issues")
        self.health_card.setToolTip(
            "\n".join(f"−{p}  {r}" for r, p in s.penalties) if s.penalties
            else "No deductions")

        # hero: last scan
        self.scan_dot.set_state(OK, pulsing=True)
        self._tick()

        self._apply_boot(s)
        self._apply_failed(s)
        self._apply_smart(s)
        self._apply_memory(raw)
        self._apply_top(s)
        self._apply_disk(raw)

    def _apply_boot(self, s):
        if s.phases:
            self.boot_phases.setText(" · ".join(f"{n} {v:.1f} s" for n, v in s.phases))
        else:
            self.boot_phases.setText("")
        self.boot_phases.setVisible(bool(s.phases))
        self.boot_chart.set_items(s.blame)
        self.boot_spark.data.clear()
        for e in s.history:
            self.boot_spark.push(e["boot_s"])
        if s.boot_total is not None:
            kind = "ok" if s.boot_total < 15 else "warn" if s.boot_total < 30 else "bad"
            self.c_boot.set_summary(f"{s.boot_total:.1f} s", kind)
        else:
            self.c_boot.set_summary("")

    def _apply_failed(self, s):
        _clear_layout(self.failed_box)
        units = [(u, False) for u in s.failed_system] + [(u, True) for u in s.failed_user]
        if not units:
            ok = QLabel("✔  No failed units (system or user)")
            ok.setStyleSheet(f"color: {OK}; font-weight: 600;")
            self.failed_box.addWidget(ok)
            self.c_failed.set_summary("✔ All OK", "ok")
            self.failed_pulse.set_state(OK, pulsing=False)
            self.failed_pulse.hide()
            return
        self.failed_pulse.show()
        self.failed_pulse.set_state(BAD, pulsing=True)
        self.c_failed.set_summary(f"✖ {len(units)} failed", "bad")
        for u, user in units:
            self.failed_box.addWidget(self._unit_row(u, user))

    def _unit_row(self, u, user: bool) -> QWidget:
        row = QFrame()
        row.setStyleSheet("QFrame { background: rgba(255,90,90,0.07); border-radius: 8px; }")
        lay = QHBoxLayout(row)
        lay.setContentsMargins(10, 8, 10, 8)
        lay.setSpacing(10)
        icon = QLabel("✖")
        icon.setStyleSheet(f"color: {BAD}; font-weight: 800;")
        name = QLabel(u.name)
        name.setStyleSheet("font-weight: 700;")
        state = QLabel(f"{u.active or 'failed'} / {u.sub or '—'}" + ("  ·  user" if user else ""))
        state.setObjectName("subLabel")
        desc = QLabel(u.description)
        desc.setObjectName("subLabel")
        desc.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        logs = make_button("View logs")
        logs.clicked.connect(lambda _c=False, n=u.name, us=user: self._view_logs(n, us))
        cp = make_button("Copy name")
        cp.clicked.connect(lambda _c=False, n=u.name: self._copy(n, n))
        for w in (icon, name, state):
            lay.addWidget(w)
        lay.addWidget(desc, 1)
        lay.addWidget(logs)
        lay.addWidget(cp)
        return row

    def _apply_smart(self, s):
        _clear_layout(self.smart_box)
        if not s.smart:
            note = s.smart_note or "No drives reported."
            lbl = QLabel(f"⚠  {note}")
            lbl.setWordWrap(True)
            lbl.setStyleSheet(f"color: {WARN};")
            self.smart_box.addWidget(lbl)
            self.c_smart.set_summary("⚠ unavailable", "warn")
            return
        bad = 0
        for dev, health in s.smart.items():
            ok = "PASSED" in health.upper() or health.strip().upper() == "OK"
            bad += 0 if ok else 1
            row = QHBoxLayout()
            row.setSpacing(10)
            icon = QLabel("✔" if ok else "✖")
            icon.setStyleSheet(f"color: {OK if ok else BAD}; font-weight: 800;")
            name = QLabel(dev)
            name.setStyleSheet("font-weight: 700;")
            txt = QLabel(health)
            txt.setObjectName("subLabel")
            txt.setWordWrap(True)
            row.addWidget(icon)
            row.addWidget(name)
            row.addWidget(txt, 1)
            self.smart_box.addLayout(row)
        n = len(s.smart)
        if bad:
            self.c_smart.set_summary(f"✖ {bad} of {n} not passed", "bad")
        else:
            self.c_smart.set_summary(f"✔ {n} passed", "ok")

    def _apply_memory(self, raw):
        m = raw.get("memory")
        if not m or m.get("used_percent") is None:
            self.mem_ring.set_values(0, None, "RAM unavailable", "", "—")
            self.swap_chip.hide()
            self.c_mem.set_summary("")
            return
        ram = float(m["used_percent"])
        total = m["total_mb"]
        used = total - m["available_mb"]
        st = m.get("swap_total_mb", 0)
        if st > 0:
            swap = 100.0 * (st - m["swap_free_mb"]) / st
            swap_txt = f"Swap {swap:.0f}% · {_fmt_mem(st - m['swap_free_mb'])} / {_fmt_mem(st)}"
        else:
            swap, swap_txt = None, "No swap"
        self.mem_ring.set_values(ram, swap, f"RAM {ram:.0f}% · {_fmt_mem(used)} / {_fmt_mem(total)}",
                                 swap_txt, f"{ram:.0f}%")
        if swap is None:
            self.swap_chip.hide()
        else:
            word = "low" if swap < 70 else "moderate" if swap < 85 else "high"
            icon = "✔" if swap < 70 else "⚠" if swap < 85 else "✖"
            self.swap_chip.setText(f"{icon} Swap pressure: {word}")
            self.swap_chip.setStyleSheet(_chip_css(
                "ok" if swap < 70 else "warn" if swap < 85 else "bad"))
            self.swap_chip.show()
        kind = "ok" if ram < 70 else "warn" if ram < 85 else "bad"
        self.c_mem.set_summary(f"RAM {ram:.0f}%", kind)

    def _apply_top(self, s):
        items = [(cmd, kb / 1024.0) for kb, cmd in s.top_memory]
        self.top_chart.set_items(items)
        if items:
            self.c_top.set_summary(" · ".join(f"{c} {_fmt_mem(v)}" for c, v in items[:2]), "neutral")
        else:
            self.c_top.set_summary("")

    def _apply_disk(self, raw):
        d = raw.get("disk_root") or {}
        pct = d.get("used_percent")
        if pct is None:
            self.disk_ring.set_values(0, None, "Disk unavailable", "", "—")
            self.c_disk.set_summary("")
        else:
            self.disk_ring.set_values(
                pct, None, f"/ · {d['free_gb']} GB free of {d['total_gb']} GB", "", f"{pct:.0f}%")
            self.c_disk.set_summary(f"{pct:.0f}% used",
                                    "ok" if pct < 70 else "warn" if pct < 85 else "bad")
        self.journal_lbl.setText(raw.get("journal") or "")
        self.journal_lbl.setVisible(bool(raw.get("journal")))

    # ───────────── live ticks ─────────────

    def _tick(self):
        up = _read_uptime()
        if up > 0:
            self.up_val.setText(_fmt_uptime(up))
            self.up_sub.setText("since " + time.strftime("%a %H:%M", time.localtime(time.time() - up)))
        if self._snap is not None:
            self.scan_val.setText(_ago(self._snap.scanned_at))
            self.scan_sub.setText(time.strftime("%H:%M:%S", time.localtime(self._snap.scanned_at)))

    # ───────────── actions ─────────────

    def _copy(self, text: str, label: str = ""):
        QApplication.clipboard().setText(text)
        self.notify(f"Copied: {label or text}", "ok")

    def _view_logs(self, unit: str, user: bool):
        if not _UNIT_RE.match(unit):
            self.notify("Refusing odd unit name", "bad")
            return
        self.modal.show_modal("Loading…", f"Logs · {unit}")

        def _run():
            cmd = ["journalctl"] + (["--user"] if user else []) + ["-u", unit, "-n", "50", "--no-pager"]
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=15, check=False)
            return r.stdout or r.stderr or "(no output)"

        w = Worker(_run, self)
        w.done.connect(lambda t: self.modal.set_text(str(t)))
        w.failed.connect(lambda m: self.modal.set_text(f"Failed: {m}"))
        self._start(w)

    def export(self, fmt: str):
        snap = self._snap
        if snap is None:
            self.notify("Nothing to export yet — run a scan first", "bad")
            return
        stamp = time.strftime("%Y%m%d-%H%M%S")
        path = Path.home() / f"msi-diagnostics-{stamp}.{'json' if fmt == 'json' else 'md'}"

        def _write():
            if fmt == "json":
                payload = {
                    "scanned_at": snap.scanned_at,
                    "health_score": snap.score,
                    "deductions": [{"reason": r, "points": p} for r, p in snap.penalties],
                    "raw": snap.raw,
                }
                path.write_text(json.dumps(payload, indent=2, default=str))
            else:
                lines = ["# MSI Center diagnostics", "",
                         f"- Scanned: {time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(snap.scanned_at))}",
                         f"- Health score: {snap.score}/100 ({grade(snap.score)})", ""]
                if snap.penalties:
                    lines += ["## Deductions"] + [f"- −{p}  {r}" for r, p in snap.penalties] + [""]
                lines += ["## Details", "```", Diagnostics().format_text(snap.raw), "```", ""]
                path.write_text("\n".join(lines))
            return (True, f"Exported to {path}")

        self.async_write(_write, None, busy_text="Exporting…")

    def _stagger_in(self, widgets):
        """Fade each card in, 50 ms apart; the effect is removed afterwards."""
        for i, w in enumerate(widgets):
            fx = QGraphicsOpacityEffect(w)
            fx.setOpacity(0.0)
            w.setGraphicsEffect(fx)
            anim = QPropertyAnimation(fx, b"opacity", w)
            anim.setDuration(320)
            anim.setStartValue(0.0)
            anim.setEndValue(1.0)
            anim.setEasingCurve(QEasingCurve.Type.OutCubic)
            anim.finished.connect(lambda w=w: w.setGraphicsEffect(None))
            QTimer.singleShot(50 * i, anim.start)