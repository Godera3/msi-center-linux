"""Dashboard + Diagnostics pages — Cockpit edition.

Same data flow as before (summary Worker with a non-overlap guard, ≤1 chart
point per 1.5 s, the Diagnostics worker/snapshot/export/log-viewer logic); the
presentation is the instrument wall: temperature rings, rotors, strip charts,
scenario tiles and the governor band.
"""

from __future__ import annotations

import json
import re
import subprocess
import time
from pathlib import Path

from PyQt6.QtCore import QEasingCurve, QPropertyAnimation, QRectF, Qt, QThread, QTimer, pyqtSignal
from PyQt6.QtGui import QBrush, QLinearGradient, QPainter, QPen
from PyQt6.QtWidgets import QGraphicsOpacityEffect, QGridLayout, QHBoxLayout, QSizePolicy, QVBoxLayout, QWidget

from msi_center_linux.diagnostics import Diagnostics
from msi_center_linux.diagnostics_model import build_snapshot, grade
from msi_center_linux.power import PowerController
from msi_center_linux.scenarios import create_default_manager

from . import demo, fx, theme
from .instruments import ChargeDial, FanDial, GovernorBand, Lane, StripChart, TempRing
from .theme import (
    AMBER, CRIMSON_HI, GREEN, HAIR, STEEL, STEEL_DIM, TEXT, TEXT_DIM, TEXT_FAINT, mix, qc,
)
from .widgets import (
    Card, Chip, Label, Page, ScenarioTile, Switch, Worker, make_button, make_chip, rounded,
)
from .widgets_diag import (
    DiagCard, HealthScoreGauge, HorizontalBarChart, MetricRing, MiniBars, Modal, PulseDot,
    ScanLine, copy_to_clipboard,
)

SCENARIO_KEYS = ("extreme_performance", "balanced", "silent", "super_battery")
SCENARIO_ICONS = {"extreme_performance": "bolt", "balanced": "balance", "silent": "moon",
                  "super_battery": "leaf"}
GOVERNOR_THRESHOLDS = (55, 68, 75, 78, 85)
PROFILE_OF_SHIFT = {"eco": "Power saver", "comfort": "Balanced", "turbo": "Performance"}
POINT_EVERY_S = 1.5


def _clear_layout(lay):
    while lay.count():
        item = lay.takeAt(0)
        w = item.widget()
        if w is not None:
            w.deleteLater()
        elif item.layout() is not None:
            _clear_layout(item.layout())


# ═════════════════════════════ Dashboard ═════════════════════════════


class _VSep(QWidget):
    """Hairline divider between instrument dials."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedWidth(1)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Expanding)

    def paintEvent(self, event):
        p = QPainter(self)
        g = QLinearGradient(0, 0, 0, self.height())
        g.setColorAt(0.0, qc(HAIR, 0))
        g.setColorAt(0.5, qc(HAIR, 255))
        g.setColorAt(1.0, qc(HAIR, 0))
        p.fillRect(self.rect(), QBrush(g))


class DashboardPage(Page):
    _summary_ready = pyqtSignal(object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.mgr = create_default_manager()
        try:
            self.power = PowerController()
        except Exception:
            self.power = None
        self._last_push = 0.0
        self._sum_worker = None
        self._seeded = False
        self._summary_ready.connect(self._apply_summary)

        root = self.scrolled_root(my=14, spacing=10)

        # ── header + live status chips ──
        head = self.header("Dashboard", "Live hardware telemetry · refreshes every 2 s")
        self.chip_profile = Chip("Profile —", "neutral")
        self.chip_fan = Chip("Fan —", "neutral")
        self.chip_boost = Chip("Boost —", "neutral", dot=True)
        self.chip_super = Chip("Super battery —", "neutral", dot=True)
        for c in (self.chip_profile, self.chip_fan, self.chip_boost, self.chip_super):
            head.add_right(c)
        root.addWidget(head)

        # ── row 1: the instrument cluster — five dials in one hero card ──
        cluster = Card("Instruments", hero=True, pad=(14, 12, 14, 10))
        self.cluster = cluster
        drow = QHBoxLayout()
        drow.setSpacing(0)
        self.cpu_ring = TempRing("CPU package", "°C")
        self.gpu_ring = TempRing("GPU", "°C")
        self.cpu_fan = FanDial("CPU fan", theme.FAN_MAX_RPM, "RPM", 1000.0, lambda v: f"{v:g}k")
        self.gpu_fan = FanDial("GPU fan", 100.0, "%", 1.0, lambda v: f"{v:g}")
        self.batt_dial = ChargeDial("Battery")
        for i, d in enumerate((self.cpu_ring, self.gpu_ring, self.cpu_fan, self.gpu_fan, self.batt_dial)):
            if i:
                drow.addWidget(_VSep())
            d.setMinimumSize(120, 150)
            drow.addWidget(d, 1)
        cluster.body().addLayout(drow, 1)
        root.addWidget(cluster, 6)

        # ── row 2: strip chart ──
        chart_card = Card("Telemetry")
        chart_card.add_header_widget(make_chip("last 3 min"))
        self.chart = StripChart([
            Lane("temp", "CPU temp", "°C", [("cpu", STEEL, 2.0), ("gpu", STEEL_DIM, 1.5)],
                 min_span=24.0, warn=theme.TEMP_WARN, bad=theme.TEMP_BAD, tag={"gpu": "GPU"}),
            Lane("fan", "CPU fan", "RPM", [("fan", STEEL, 2.0)], lo=0.0, hi=float(theme.FAN_MAX_RPM)),
            Lane("power", "Battery flow", "W", [("power", STEEL, 2.0)], lo=0.0, min_span=40.0),
        ], window_s=180.0)
        self.chart.setMinimumHeight(140)
        chart_card.body().addWidget(self.chart, 1)
        root.addWidget(chart_card, 4)

        # ── row 3: scenario tiles (2×2) beside the governor band ──
        low = QHBoxLayout()
        low.setSpacing(10)
        scen = QVBoxLayout()
        scen.setSpacing(6)
        srow = QHBoxLayout()
        srow.addWidget(Label("Scenario", "caption"))
        srow.addStretch(1)
        self.scenario_status = Label("", "sub")
        srow.addWidget(self.scenario_status)
        scen.addLayout(srow)
        tgrid = QGridLayout()
        tgrid.setSpacing(10)
        self.tiles = {}
        for i, key in enumerate(SCENARIO_KEYS):
            sc = self.mgr.scenarios[key]
            tile = ScenarioTile(SCENARIO_ICONS[key], sc.name, sc.description, compact=True)
            tile.setToolTip(sc.description)
            tile.clicked.connect(lambda k=key: self.apply_scenario(k))
            tgrid.addWidget(tile, i // 2, i % 2)
            self.tiles[key] = tile
        scen.addLayout(tgrid, 1)
        low.addLayout(scen, 5)

        gov = Card("Thermal governor", pad=(16, 12, 16, 12))
        self.gov_chip = make_chip("CPU —")
        gov.add_header_widget(self.gov_chip)
        self.band = GovernorBand(GOVERNOR_THRESHOLDS)
        gov.body().addWidget(self.band, 1)
        low.addWidget(gov, 4)
        root.addLayout(low)

        self._active_key = None
        self.refresh()

    # ── scenario apply ──
    def apply_scenario(self, key):
        tile = self.tiles[key]
        tile.set_busy(True)

        def _done(r):
            tile.set_busy(False)
            if r["ok"]:
                tile.flash_applied()
                self.scenario_status.setText(f"Applied {key.replace('_', ' ')}")
            else:
                failed = {k: v for k, v in r["steps"].items() if not str(v).startswith("ok")}
                self.scenario_status.setText(f"Partial failure: {failed}")

        w = self.async_write(lambda: self.mgr.apply_scenario(key), self.scenario_status,
                             on_done=_done, busy_text=f"Applying {key.replace('_', ' ')}…")
        w.failed.connect(lambda _m: tile.set_busy(False))

    def _show_error(self, text: str):
        if text:
            self.scenario_status.setText(text)

    # ── polling ──
    def _fetch(self):
        summary = self.mgr.monitor.get_summary()
        watts = None
        if self.power is not None:
            try:
                info = self.power.get_battery_info()
                watts = abs(float(info.voltage_mv) * float(info.current_ma)) / 1e6
            except Exception:
                watts = None
        return summary, watts

    def refresh(self):
        # Heavy reads (nvidia-smi, /proc/stat sampling) run in a worker so the
        # 2 s poll never blocks the GUI thread.
        if self._sum_worker is not None and self._sum_worker.isRunning():
            return
        self._workers = [x for x in self._workers if not x.isFinished()]
        w = Worker(self._fetch, self)
        w.done.connect(self._summary_ready.emit)
        w.failed.connect(lambda m: self._show_error(f"monitor error: {m}"))
        self._workers.append(w)
        self._sum_worker = w
        w.start()

    def _seed_demo_history(self):
        now = time.monotonic()
        for age, vals in demo.history(170.0, POINT_EVERY_S):
            self.chart.push(vals, t=now - age)

    def _apply_summary(self, res):
        s, watts = res
        cpu, gpu, b, ec = s["cpu"], s["gpu"], s["battery"], s["ec"]

        # ── rings / dials ──
        cores = cpu.get("core_temps") or []
        self.cpu_ring.set_value(cpu["temp"], f"{len(cores)} cores · hottest {max(cores):.0f}°" if cores else "")
        nv = (f"NVIDIA {gpu['nvidia_temp']}° · load {gpu['utilization']}%"
              if gpu.get("nvidia_temp") is not None else "")
        self.gpu_ring.set_value(gpu["temp"], nv)
        temps = [t for t in (cpu["temp"], gpu["temp"]) if t is not None]
        hot = max(temps) if temps else None
        if hot is None or hot < theme.TEMP_WARN:
            self.cluster.set_glow(None)
        elif hot >= theme.TEMP_BAD:
            self.cluster.set_glow(CRIMSON_HI, 1.0)
        else:
            self.cluster.set_glow(AMBER, 0.45)

        cu = cpu.get("utilization") or [0.0]
        avg = sum(cu) / len(cu)
        self.cpu_fan.set_value(cpu["fan_rpm"], f"load {avg:.0f}%")
        gp = gpu.get("fan_pct")
        if gp is None:
            self.gpu_fan.set_unavailable("no sensor")
        else:
            gu = gpu.get("utilization")
            self.gpu_fan.set_value(gp, f"load {gu}%" if gu is not None else "")

        ttf, tte = b.get("time_to_full"), b.get("time_to_empty")
        if ttf:
            eta_txt = f"{fx.fmt_minutes(ttf)} to full"
        elif tte:
            eta_txt = f"{fx.fmt_minutes(tte)} left"
        else:
            eta_txt = None
        if b["percent"] is None:
            self.batt_dial.set_unavailable("no battery")
        else:
            self.batt_dial.set_charge(b["percent"], b["status"], eta_txt or str(b["status"]))
        self.batt_dial.setToolTip(f"{b['status']} · health {b['health']:.0f}% · {b['cycles']} cycles")

        # ── chart: at most one point per ~1.5 s ──
        if demo.active() and not self._seeded:
            self._seeded = True
            self._seed_demo_history()
        now = time.monotonic()
        if now - self._last_push >= POINT_EVERY_S:
            self._last_push = now
            self.chart.push({"cpu": cpu["temp"], "gpu": gpu["temp"], "fan": cpu["fan_rpm"],
                             "power": watts})

        self.band.set_temp(cpu["temp"])
        self.gov_chip.setText(f"CPU {cpu['temp']}°C" if cpu["temp"] is not None else "CPU —")

        # ── EC state chips ──
        shift = PROFILE_OF_SHIFT.get(ec["shift_mode"], "—")
        self.chip_profile.set(f"Profile · {shift}", "neutral")
        self.chip_fan.set(f"Fan · {ec['fan_mode']}", "neutral")
        self.chip_boost.set(f"Boost {'on' if ec['cooler_boost'] else 'off'}",
                            "accent" if ec["cooler_boost"] else "neutral")
        self.chip_super.set(f"Super battery {'on' if ec['super_battery'] else 'off'}",
                            "accent" if ec["super_battery"] else "neutral")

        # ── scenario ──
        try:
            st = self.mgr.get_status()
            active = st.get("active")
            for key, tile in self.tiles.items():
                tile.set_active(key == active)
            busy = any(w.isRunning() for w in self._workers if w is not self._sum_worker)
            if not busy:
                if active:
                    name = self.mgr.scenarios[active].name if active in self.mgr.scenarios else active
                    self.scenario_status.setText(f"Active · {name}" + ("" if st.get("matches", True)
                                                                         else " · manual override detected"))
                elif st.get("detected"):
                    self.scenario_status.setText(f"{st['detected'].replace('_', ' ').title()} (detected)")
                else:
                    self.scenario_status.setText("Custom / none")
        except Exception as e:
            self._show_error(f"status error: {e}")


# ═════════════════════════════ Diagnostics ═════════════════════════════

_UNIT_RE = re.compile(r"^[\w:.@\-]+$")


def _read_uptime() -> float:
    try:
        with open("/proc/uptime") as f:
            return float(f.read().split()[0])
    except (OSError, ValueError, IndexError):
        return 0.0


class _ClickCard(Card):
    clicked = pyqtSignal()

    def __init__(self, title: str, parent=None, hero: bool = False):
        super().__init__(title, parent, hero=hero)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton and self.rect().contains(e.position().toPoint()):
            self.clicked.emit()
        super().mouseReleaseEvent(e)


class _UnitRow(QWidget):
    """One failed unit: tinted crimson row with name, state and actions."""

    def __init__(self, unit, user: bool, on_logs, on_copy, parent=None):
        super().__init__(parent)
        from .widgets import StatusLight
        root = QVBoxLayout(self)
        root.setContentsMargins(14, 9, 10, 9)
        root.setSpacing(6)
        dot = StatusLight(CRIMSON_HI)
        name = Label(unit.name, "strong")
        state = Label(f"{unit.active or 'failed'} / {unit.sub or '—'}" + ("  ·  user" if user else ""), "mono")
        desc = Label(unit.description, "sub")
        desc.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        logs = make_button("View logs")
        logs.clicked.connect(lambda _c=False: on_logs(unit.name, user))
        cp = make_button("Copy name", "quiet")
        cp.clicked.connect(lambda _c=False: on_copy(unit.name))
        # two lines so the row stays usable in a half-width column
        top = QHBoxLayout()
        top.setSpacing(10)
        top.addWidget(dot)
        top.addWidget(name)
        top.addStretch(1)
        top.addWidget(state)
        bottom = QHBoxLayout()
        bottom.setSpacing(8)
        bottom.addWidget(desc, 1)
        bottom.addWidget(logs)
        bottom.addWidget(cp)
        root.addLayout(top)
        root.addLayout(bottom)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        path = rounded(r, 9)
        p.fillPath(path, qc(CRIMSON_HI, 20))
        p.setPen(QPen(qc(CRIMSON_HI, 90), 1.0))
        p.drawPath(path)


class _StatusRow(QWidget):
    """Label row with a status light: name, text."""

    def __init__(self, ok: bool, name: str, text: str, parent=None):
        super().__init__(parent)
        from .widgets import StatusLight
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 2, 0, 2)
        lay.setSpacing(10)
        lay.addWidget(StatusLight(GREEN if ok else CRIMSON_HI))
        lay.addWidget(Label(name, "strong"))
        t = Label(text, "sub", wrap=True)
        lay.addWidget(t, 1)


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

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        # ── top bar (fixed above the scroll area) ──
        bar = QWidget()
        top = QHBoxLayout(bar)
        top.setContentsMargins(24, 20, 24, 10)
        top.setSpacing(12)
        top.addWidget(self.header(
            "Diagnostics", "Boot, units, SMART, memory, disk · read-only"), 1)
        self.auto_sw = Switch("Auto re-scan (60 s)")
        self.auto_sw.clicked.connect(self._toggle_auto)
        top.addWidget(self.auto_sw)
        self.json_btn = make_button("Export JSON")
        self.json_btn.clicked.connect(lambda: self.export("json"))
        self.md_btn = make_button("Export Markdown")
        self.md_btn.clicked.connect(lambda: self.export("md"))
        top.addWidget(self.json_btn)
        top.addWidget(self.md_btn)
        self.run_btn = make_button("Re-scan", "primary", "pulse")
        self.run_btn.clicked.connect(self.run_diagnostics)
        top.addWidget(self.run_btn)
        outer.addWidget(bar)
        self.scanline = ScanLine()
        lw = QWidget()
        ll = QHBoxLayout(lw)
        ll.setContentsMargins(24, 0, 24, 0)
        ll.addWidget(self.scanline)
        outer.addWidget(lw)

        from .widgets import ScrollArea
        self.scroll = ScrollArea(self)
        outer.addWidget(self.scroll, 1)
        inner = QWidget()
        self.scroll.setWidget(inner)
        self._inner_lay = QVBoxLayout(inner)
        self._inner_lay.setContentsMargins(24, 14, 24, 20)
        self._inner_lay.setSpacing(12)
        self.toast.raise_()

        self._build_hero(self._inner_lay)
        self.grid = QGridLayout()
        self.grid.setSpacing(12)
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
        self._tick()

    # ───────────── build ─────────────

    def _build_hero(self, host):
        row = QHBoxLayout()
        row.setSpacing(12)

        self.boot_card = _ClickCard("Boot time")
        self.boot_val = Label("—", "value")
        self.boot_val.setFont(theme.font("display", 44, theme.W_BOLD))
        self.boot_verdict = Label("Not scanned", "sub")
        self.boot_card.body().addWidget(self.boot_val)
        self.boot_card.body().addWidget(self.boot_verdict)
        self.boot_card.body().addStretch(1)
        self.boot_card.clicked.connect(
            lambda: self._copy(self.boot_val.text(), "boot time") if self._snap else None)
        row.addWidget(self.boot_card, 1)

        self.health_card = _ClickCard("Health score", hero=True)
        self.gauge = HealthScoreGauge()
        self.health_card.body().addWidget(self.gauge, 1)
        self.health_card.clicked.connect(
            lambda: self._copy(f"Health score {self._snap.score}/100", "health score") if self._snap else None)
        row.addWidget(self.health_card, 1)

        up_card = Card("System uptime")
        self.up_val = Label("—", "value")
        self.up_val.setFont(theme.font("display", 34, theme.W_BOLD))
        self.up_sub = Label("", "sub")
        up_card.body().addWidget(self.up_val)
        up_card.body().addWidget(self.up_sub)
        up_card.body().addStretch(1)
        row.addWidget(up_card, 1)

        scan_card = Card("Last scan")
        srow = QHBoxLayout()
        self.scan_dot = PulseDot(TEXT_FAINT)
        self.scan_val = Label("Not yet", "value")
        self.scan_val.setFont(theme.font("display", 28, theme.W_BOLD))
        srow.addWidget(self.scan_dot)
        srow.addWidget(self.scan_val)
        srow.addStretch(1)
        scan_card.body().addLayout(srow)
        self.scan_sub = Label("", "sub", wrap=True)
        scan_card.body().addWidget(self.scan_sub)
        scan_card.body().addStretch(1)
        row.addWidget(scan_card, 1)

        self._hero_cards = [self.boot_card, self.health_card, up_card, scan_card]
        host.addLayout(row)

    def _build_cards(self):
        self.c_boot = DiagCard("Boot performance")
        self.boot_phases = Label("", "mono", wrap=True)
        self.boot_chart = HorizontalBarChart(warn=1.0, bad=2.0)
        self.boot_chart.row_clicked.connect(
            lambda unit: self._copy(f"systemctl status {unit}", f"systemctl status {unit}"))
        hist_lbl = Label("Last boots (s)", "caption")
        self.boot_hist = MiniBars(" s")
        for w in (self.boot_phases, self.boot_chart, hist_lbl, self.boot_hist):
            self.c_boot.body().addWidget(w)

        self.c_failed = DiagCard("Failed units")
        self.failed_box = QVBoxLayout()
        self.failed_box.setSpacing(6)
        self.c_failed.body().addLayout(self.failed_box)

        self.c_smart = DiagCard("SMART health")
        self.smart_box = QVBoxLayout()
        self.smart_box.setSpacing(4)
        self.c_smart.body().addLayout(self.smart_box)

        self.c_mem = DiagCard("Memory & swap")
        self.mem_ring = MetricRing("RAM · swap")
        self.mem_ring.setMinimumHeight(220)
        self.swap_chip = make_chip("")
        self.c_mem.body().addWidget(self.mem_ring)
        srow = QHBoxLayout()
        srow.addStretch(1)
        srow.addWidget(self.swap_chip)
        srow.addStretch(1)
        self.c_mem.body().addLayout(srow)

        self.c_top = DiagCard("Top memory consumers")
        self.top_chart = HorizontalBarChart(warn=1024.0, bad=2048.0)
        self.top_chart.fmt = fx.fmt_mem
        self.top_chart.tip_fmt = lambda v: f"{v:.0f} MB ({fx.fmt_mem(v)})"
        self.top_chart.row_clicked.connect(lambda c: self._copy(c, c))
        self.c_top.body().addWidget(self.top_chart)

        self.c_disk = DiagCard("Disk /")
        self.disk_ring = MetricRing("Root filesystem")
        self.disk_ring.setMinimumHeight(190)
        self.journal_lbl = Label("", "sub", wrap=True)
        self.c_disk.body().addWidget(self.disk_ring)
        self.c_disk.body().addWidget(self.journal_lbl)

        self._cards = [self.c_boot, self.c_failed, self.c_smart, self.c_mem, self.c_top, self.c_disk]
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
        cols = 2 if self.width() >= 880 else 1
        if cols != self._cols:
            self._reflow(cols)

    # ───────────── lifecycle ─────────────

    def refresh(self):
        if not self._ran_once:         # auto-run once when the page is first shown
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
        for t in (self._tick_timer, self._auto_timer):
            t.stop()
        self.scanline.set_active(False)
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
        self.run_btn.setText("Scanning…")
        self.scanline.set_active(True)
        self._worker = _DiagWorker(self)
        self._worker.done.connect(self._on_done)
        self._worker.failed.connect(self._on_failed)
        self._start(self._worker)

    def _scan_finished(self):
        self.scanline.set_active(False)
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
        bt = s.boot_total
        if bt is None:
            self.boot_val.setText("—")
            self.boot_val.set_color(TEXT)
            self.boot_verdict.setText("Boot time unavailable")
        else:
            col, word = (GREEN, "Fast") if bt < 15 else (AMBER, "Normal") if bt < 30 else (CRIMSON_HI, "Slow")
            self.boot_val.setText(f"{bt:.1f}s")
            self.boot_val.set_color(col)
            self.boot_verdict.setText(f"{word} · click to copy")
        self.boot_card.set_glow(CRIMSON_HI if bt is not None and bt >= 30 else None, 0.6)

        n = len(s.penalties)
        self.gauge.set_score(s.score, grade(s.score), f"{n} issue{'s' if n != 1 else ''}" if n else "No issues")
        self.health_card.setToolTip(
            "\n".join(f"−{p}  {r}" for r, p in s.penalties) if s.penalties else "No deductions")

        self.scan_dot.set_state(GREEN)
        self._tick()

        self._apply_boot(s)
        self._apply_failed(s)
        self._apply_smart(s)
        self._apply_memory(raw)
        self._apply_top(s)
        self._apply_disk(raw)

    def _apply_boot(self, s):
        if s.phases:
            self.boot_phases.setText("  ·  ".join(f"{n} {v:.1f}s" for n, v in s.phases))
        self.boot_phases.setVisible(bool(s.phases))
        self.boot_chart.set_items(s.blame)
        self.boot_hist.set_values([e["boot_s"] for e in s.history])
        if s.boot_total is not None:
            kind = "ok" if s.boot_total < 15 else "warn" if s.boot_total < 30 else "bad"
            self.c_boot.set_summary(f"{s.boot_total:.1f} s", kind)
        else:
            self.c_boot.set_summary("")

    def _apply_failed(self, s):
        _clear_layout(self.failed_box)
        units = [(u, False) for u in s.failed_system] + [(u, True) for u in s.failed_user]
        if not units:
            self.failed_box.addWidget(_StatusRow(True, "No failed units", "system or user"))
            self.c_failed.set_summary("All OK", "ok")
            return
        self.c_failed.set_summary(f"{len(units)} failed", "bad")
        for u, user in units:
            self.failed_box.addWidget(_UnitRow(u, user, self._view_logs, lambda n: self._copy(n, n)))

    def _apply_smart(self, s):
        _clear_layout(self.smart_box)
        if not s.smart:
            self.smart_box.addWidget(_StatusRow(False, "SMART unavailable", s.smart_note or "No drives reported."))
            self.c_smart.set_summary("unavailable", "warn")
            return
        bad = 0
        for dev, health in s.smart.items():
            ok = "PASSED" in health.upper() or health.strip().upper() == "OK"
            bad += 0 if ok else 1
            self.smart_box.addWidget(_StatusRow(ok, dev, health))
        n = len(s.smart)
        self.c_smart.set_summary(f"{bad} of {n} not passed" if bad else f"{n} passed", "bad" if bad else "ok")

    def _apply_memory(self, raw):
        m = raw.get("memory")
        if not m or m.get("used_percent") is None:
            self.mem_ring.set_values(None, None, "RAM unavailable", "", "—")
            self.swap_chip.hide()
            self.c_mem.set_summary("")
            return
        ram = float(m["used_percent"])
        total = m["total_mb"]
        used = total - m["available_mb"]
        st = m.get("swap_total_mb", 0)
        if st > 0:
            swap = 100.0 * (st - m["swap_free_mb"]) / st
            swap_txt = f"Swap {swap:.0f}% · {fx.fmt_mem(st - m['swap_free_mb'])} / {fx.fmt_mem(st)}"
        else:
            swap, swap_txt = None, "No swap"
        self.mem_ring.set_values(ram, swap, f"RAM {ram:.0f}% · {fx.fmt_mem(used)} / {fx.fmt_mem(total)}",
                                 swap_txt, f"{ram:.0f}%")
        if swap is None:
            self.swap_chip.hide()
        else:
            word = "low" if swap < 70 else "moderate" if swap < 85 else "high"
            self.swap_chip.set(f"Swap pressure: {word}", "ok" if swap < 70 else "warn" if swap < 85 else "bad")
            self.swap_chip.show()
        self.c_mem.set_summary(f"RAM {ram:.0f}%", "ok" if ram < 70 else "warn" if ram < 85 else "bad")

    def _apply_top(self, s):
        items = [(cmd, kb / 1024.0) for kb, cmd in s.top_memory]
        self.top_chart.set_items(items)
        self.c_top.set_summary(" · ".join(f"{c} {fx.fmt_mem(v)}" for c, v in items[:2]) if items else "")

    def _apply_disk(self, raw):
        d = raw.get("disk_root") or {}
        pct = d.get("used_percent")
        if pct is None:
            self.disk_ring.set_values(None, None, "Disk unavailable", "", "—")
            self.c_disk.set_summary("")
        else:
            self.disk_ring.set_values(pct, None, f"/ · {d['free_gb']} GB free of {d['total_gb']} GB", "", f"{pct:.0f}%")
            self.c_disk.set_summary(f"{pct:.0f}% used", "ok" if pct < 70 else "warn" if pct < 85 else "bad")
        self.journal_lbl.setText(raw.get("journal") or "")
        self.journal_lbl.setVisible(bool(raw.get("journal")))

    # ───────────── live ticks ─────────────

    def _tick(self):
        up = _read_uptime()
        if up > 0:
            self.up_val.setText(fx.fmt_uptime(up))
            self.up_sub.setText("since " + time.strftime("%a %H:%M", time.localtime(time.time() - up)))
        if self._snap is not None:
            self.scan_val.setText(fx.fmt_ago(self._snap.scanned_at, time.time()))
            self.scan_sub.setText(time.strftime("%H:%M:%S", time.localtime(self._snap.scanned_at)))

    # ───────────── actions ─────────────

    def _copy(self, text: str, label: str = ""):
        copy_to_clipboard(text)
        self.notify(f"Copied: {label or text}", "ok")

    def _view_logs(self, unit: str, user: bool):
        if not _UNIT_RE.match(unit):
            self.notify("Refusing odd unit name", "bad")
            return
        self.modal.show_modal("Loading…", f"Logs · {unit}")

        def _run():
            if demo.active():
                return demo.fake_journal(unit)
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
            eff = QGraphicsOpacityEffect(w)
            eff.setOpacity(0.0)
            w.setGraphicsEffect(eff)
            anim = QPropertyAnimation(eff, b"opacity", w)
            anim.setDuration(320)
            anim.setStartValue(0.0)
            anim.setEndValue(1.0)
            anim.setEasingCurve(QEasingCurve.Type.OutCubic)
            anim.finished.connect(lambda w=w: w.setGraphicsEffect(None))
            QTimer.singleShot(i * 50, anim.start)
