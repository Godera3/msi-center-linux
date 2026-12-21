"""Display page — Cockpit edition: arrangement, outputs/modes, internal
brightness, external DDC/CI.

refresh() stays light: sysfs reads + one xrandr query only. DDC detection
(slow) runs in a Worker, once at build and on the Re-scan button. No gamma UI
by design. Logic is the previous page's; only the surface is new."""

from __future__ import annotations

import shutil

from PyQt6.QtCore import QRectF, Qt
from PyQt6.QtGui import QPainter, QPen
from PyQt6.QtWidgets import QGridLayout, QHBoxLayout, QVBoxLayout, QWidget

from msi_center_linux.color import ColorController
from msi_center_linux.display import DisplayController

from . import demo
from .instruments import BrightnessCurve
from .theme import GREEN, HAIR, INSET, TEXT_FAINT, qc
from .widgets import (
    Button, Card, Chip, Dropdown, GlowSlider, Label, Page, SegmentedControl, StatusLight, Worker,
    make_button, make_chip, rounded,
)

ARRANGEMENTS = [
    ("external-only", "External only"),
    ("internal-only", "Internal only"),
    ("extended", "Extended"),
    ("mirror", "Mirror"),
]
ARR_LABEL = dict(ARRANGEMENTS)


def _clear(lay):
    while lay.count():
        item = lay.takeAt(0)
        if item.widget() is not None:
            item.widget().deleteLater()
        elif item.layout() is not None:
            _clear(item.layout())


def _pair(d, key):
    """(cur, max) from a {cur,max} dict, or (None, None)."""
    v = d.get(key) if isinstance(d, dict) else None
    if isinstance(v, dict):
        return v.get("cur"), v.get("max")
    return None, None


DDC_HINT = "Brightness is sent to the monitor when you release the slider."


class _Well(QWidget):
    """Inset tile used for an external monitor."""

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        path = rounded(r, 10)
        p.fillPath(path, qc(INSET, 255))
        p.setPen(QPen(qc(HAIR, 255), 1.0))
        p.drawPath(path)


class DisplayPage(Page):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.cc = ColorController()
        self.dc = DisplayController()
        self._outs = []
        self._rows_sig = None
        self._combo_sig = None
        self._mode_sig = None
        self._ddc_worker = None
        self._ddc_loaded = False
        # no status() call in refresh; demo mode pretends ddcutil is installed
        self._ddc_ok = demo.active() or shutil.which("ddcutil") is not None

        root = self.scrolled_root(my=14, spacing=10)
        root.addWidget(self.header("Display", "Screen arrangement, modes, and brightness"))

        self._cards_host = root
        # ── 1. arrangement ──
        arr_card = Card("Screen arrangement")
        self.arr_chip = make_chip("—")
        arr_card.add_header_widget(self.arr_chip)
        self.arr_seg = SegmentedControl(ARRANGEMENTS)
        self.arr_seg.changed.connect(self._set_arrangement)
        seg_row = QHBoxLayout()
        seg_row.setSpacing(16)
        seg_row.addWidget(self.arr_seg)
        self.arr_status = Label("Same cycle as the Fn+F11 key.", "sub", wrap=True)
        seg_row.addWidget(self.arr_status, 1)
        arr_card.body().addLayout(seg_row)
        root.addWidget(arr_card)
        mid = QHBoxLayout()
        mid.setSpacing(12)
        root.addLayout(mid)

        # ── 2. outputs ──
        out_card = Card("Outputs (X11)")
        self.mode_chip = make_chip("—")
        out_card.add_header_widget(self.mode_chip)
        self.rows_box = QVBoxLayout()
        self.rows_box.setSpacing(6)
        out_card.body().addLayout(self.rows_box)
        out_grid = QGridLayout()
        out_grid.setHorizontalSpacing(12)
        out_grid.setVerticalSpacing(8)
        self.output_combo = Dropdown()
        self.output_combo.setMinimumWidth(110)
        self.output_combo.currentIndexChanged.connect(lambda _i: self._fill_modes())
        self.mode_combo = Dropdown()
        self.mode_combo.setMinimumWidth(120)
        out_grid.addWidget(Label("Output", "sub"), 0, 0)
        out_grid.addWidget(self.output_combo, 0, 1)
        out_grid.addWidget(Label("Mode", "sub"), 1, 0)
        out_grid.addWidget(self.mode_combo, 1, 1)
        out_grid.setColumnStretch(1, 1)
        out_card.body().addLayout(out_grid)
        arow = QHBoxLayout()
        arow.setSpacing(12)
        self.apply_btn = make_button("Apply mode", "primary")
        self.apply_btn.clicked.connect(self._apply_mode)
        arow.addWidget(self.apply_btn)
        self.mode_status = Label("", "sub", wrap=True)
        arow.addWidget(self.mode_status, 1)
        out_card.body().addLayout(arow)
        mid.addWidget(out_card, 1)

        # ── 3. internal brightness ──
        bl_card = Card("Internal panel brightness")
        self.brightness_label = Chip("—", "neutral")
        bl_card.add_header_widget(self.brightness_label)
        self.brightness_slider = GlowSlider(1, 100, 80)
        self.brightness_slider.setTicks([(1, "1%"), (25, "25"), (50, "50"), (75, "75"), (100, "100")])
        self.brightness_slider.sliderReleased.connect(self._apply_brightness)
        self.brightness_slider.valueChanged.connect(self._brightness_moved)
        bl_card.body().addWidget(self.brightness_slider)
        self.curve = BrightnessCurve()
        self.curve.setMinimumHeight(78)
        bl_card.body().addWidget(self.curve)
        self.brightness_status = Label("Applies when you release the slider.", "sub", wrap=True)
        bl_card.body().addWidget(self.brightness_status)
        mid.addWidget(bl_card, 1)

        # ── 4. external monitors (DDC/CI) ──
        ddc_card = Card("External monitors (DDC/CI)")
        self.ddc_chip = make_chip("—")
        ddc_card.add_header_widget(self.ddc_chip)
        self.rescan_btn = make_button("Re-scan", "ghost")
        self.rescan_btn.clicked.connect(self._scan_ddc)
        ddc_card.add_header_widget(self.rescan_btn)
        self.ddc_box = QVBoxLayout()
        self.ddc_box.setSpacing(10)
        ddc_card.body().addLayout(self.ddc_box)
        self.ddc_info = Label("", "sub", wrap=True)
        ddc_card.body().addWidget(self.ddc_info)
        root.addWidget(ddc_card)
        root.addStretch(1)

        self.refresh()
        self._scan_ddc()

    # ───────────── arrangement ─────────────
    def _set_arrangement(self, mode):
        def _write():
            new = self.dc.set_arrangement(mode)
            return (True, f"Arrangement: {ARR_LABEL.get(new, new)}")
        self.async_write(_write, self.arr_status, on_done=lambda r: self.arr_status.setText(r[1]))

    # ───────────── modes ─────────────
    def _active_outputs(self):
        return [o for o in self._outs if o.get("connected") and o.get("enabled", True)]

    def _fill_modes(self):
        """Rebuild the mode list only when it changed; keep the user's pick."""
        name = self.output_combo.currentText()
        items = []
        for o in self._outs:
            if o["name"] == name and o.get("connected"):
                for m in o["modes"]:
                    label = f"{m['mode']} @ {m['rate']:g} Hz" + ("  (current)" if m["current"] else "")
                    items.append((label, (m["mode"], m["rate"]), bool(m["current"])))
        sig = (name, tuple(l for l, _d, _c in items))
        if sig == self._mode_sig:
            return
        keep = self.mode_combo.currentData() if self._mode_sig and self._mode_sig[0] == name else None
        self._mode_sig = sig
        self.mode_combo.blockSignals(True)
        self.mode_combo.clear()
        pick = 0
        for i, (label, data, is_cur) in enumerate(items):
            self.mode_combo.addItem(label, data)
            if (keep is not None and data == keep) or (keep is None and is_cur):
                pick = i
        if items:
            self.mode_combo.setCurrentIndex(pick)
        self.mode_combo.blockSignals(False)
        self.mode_combo.update()
        self.apply_btn.setEnabled(bool(items))

    def _apply_mode(self):
        name = self.output_combo.currentText()
        data = self.mode_combo.currentData()
        if not name or not data:
            self.mode_status.setText("No active output/mode selected")
            self.notify("No active output/mode selected", "bad")
            return
        mode, rate = data
        self.async_write(lambda: self.dc.set_mode(name, mode, rate), self.mode_status,
                         on_done=lambda _: self.mode_status.setText(f"{name} → {mode} @ {rate:g} Hz"))

    # ───────────── internal brightness ─────────────
    def _brightness_moved(self, v):
        self.curve.set_value(v, animate=False)
        if self.brightness_slider.isSliderDown():
            self.brightness_label.setText(f"{v}%")

    def _apply_brightness(self):
        pct = self.brightness_slider.value()
        self.async_write(lambda: self.dc.set_brightness_percent(pct), self.brightness_status,
                         on_done=lambda got: self.brightness_status.setText(f"Brightness {got}%"))

    # ───────────── DDC/CI (heavy: Worker only) ─────────────
    def _info(self, text: str):
        self.ddc_info.setText(text)
        self.ddc_info.setVisible(bool(text))

    def _scan_ddc(self):
        if not self._ddc_ok:
            self._show_ddc(None)
            return
        if self._ddc_worker is not None and self._ddc_worker.isRunning():
            return
        self.rescan_btn.setEnabled(False)
        self.ddc_chip.setText("scanning…")
        self._info("Querying monitors over the i2c bus (takes a few seconds)…")
        w = Worker(lambda: self.cc.ddc_summary(force=True), self)
        w.done.connect(self._show_ddc)
        w.failed.connect(lambda m: self._ddc_failed(m))
        self._workers = [x for x in self._workers if not x.isFinished()]
        self._workers.append(w)
        self._ddc_worker = w
        w.start()

    def _ddc_failed(self, msg):
        self.rescan_btn.setEnabled(True)
        self.ddc_chip.set("error", "bad")
        self._info(f"DDC/CI scan failed: {msg}")
        self.notify(f"DDC/CI scan failed: {msg}", "bad")

    def _show_ddc(self, result):
        self.rescan_btn.setEnabled(self._ddc_ok)
        _clear(self.ddc_box)
        if not self._ddc_ok:
            self.ddc_chip.set("ddcutil missing", "warn")
            self._info("ddcutil is not installed, so external monitors can't be "
                                  "controlled. Install it with: sudo apt install ddcutil")
            return
        if isinstance(result, dict):
            result = result.get("displays", [])
        displays = list(result or [])
        self._ddc_loaded = True
        if not displays:
            self.ddc_chip.set("none", "neutral")
            self._info("No DDC/CI-capable external monitor detected. "
                                  "Some monitors, docks and HDMI cables don't pass DDC/CI.")
            return
        self.ddc_chip.set(f"{len(displays)} detected", "ok")
        self._info("")
        for d in displays:
            self.ddc_box.addWidget(self._ddc_panel(d))

    def _ddc_panel(self, d) -> QWidget:
        panel = _Well()
        lay = QVBoxLayout(panel)
        lay.setContentsMargins(14, 10, 14, 8)
        lay.setSpacing(6)

        name = " ".join(x for x in (d.get("manufacturer"), d.get("model")) if x) or "Unknown monitor"
        bc, bm = _pair(d, "brightness")
        cc_, cm = _pair(d, "contrast")
        head = QHBoxLayout()
        head.setSpacing(6)
        head.addWidget(Label(name, "heading"))
        head.addStretch(1)
        head.addWidget(make_chip(f"Brightness · {bc}/{bm}" if bc is not None else "Brightness · —"))
        head.addWidget(make_chip(f"Contrast · {cc_}/{cm}" if cc_ is not None else "Contrast · —"))
        lay.addLayout(head)
        facts = [
            ("Serial", d.get("serial") or "—"),
            ("i2c bus", d.get("i2c_bus", "—")),
            ("Connector", d.get("drm_connector") or "—"),
            ("VCP", d.get("vcp_version") or "—"),
        ]
        chips = QHBoxLayout()
        chips.setSpacing(6)
        for k, v in facts:
            chips.addWidget(make_chip(f"{k} · {v}"))
        chips.addStretch(1)
        lay.addLayout(chips)

        slider = GlowSlider(0, 100, 50)
        slider.setTicks([(0, "0"), (50, "50"), (100, "100")])
        if bc is not None and bm:
            slider.setValue(int(round(100.0 * bc / bm)))
        else:
            slider.setEnabled(False)
        lay.addWidget(slider)
        status = Label(DDC_HINT, "sub", wrap=True)
        lay.addWidget(status)

        did = d.get("id")
        slider.sliderReleased.connect(lambda s=slider, st=status, i=did: self._ddc_brightness(i, s.value(), st))
        return panel

    def _ddc_brightness(self, display_id, pct, status_label):
        self.async_write(lambda: self.cc.ddc_set_brightness(display_id, pct), status_label,
                         on_done=lambda r: status_label.setText(
                             r[1] if isinstance(r, tuple) else f"Brightness {pct}%"))

    # ───────────── light refresh (2 s) ─────────────
    def refresh(self):
        # internal brightness (sysfs)
        if self.dc.brightness_supported:
            self.brightness_slider.setEnabled(True)
            if not self.brightness_slider.isSliderDown():
                pct = self.dc.brightness_percent
                self.brightness_slider.blockSignals(True)
                self.brightness_slider.setValue(pct)
                self.brightness_slider.blockSignals(False)
                self.brightness_label.setText(f"{pct}%")
                self.curve.set_value(pct)
        else:
            self.brightness_label.setText("—")
            self.curve.set_value(None)
            self.brightness_status.setText("No internal backlight device (internal panel off or not exposed).")
            self.brightness_slider.setEnabled(False)

        # outputs + arrangement (one xrandr query per tick)
        try:
            self._outs = self.dc.outputs()
            arr = self.dc.arrangement(self._outs)
        except Exception as e:
            self.mode_status.setText(f"xrandr error: {e}")
            return
        self.arr_chip.setText(ARR_LABEL.get(arr, "No output"))
        self.arr_seg.set_value(arr if arr in ARR_LABEL else None)

        connected = [o for o in self._outs if o.get("connected")]
        active = self._active_outputs()

        def cur_mode(o):
            return next((m for m in o["modes"] if m["current"]), None)

        sig = tuple((o["name"], bool(o.get("enabled", True)), bool(o.get("primary")),
                     (cur_mode(o) or {}).get("mode"), (cur_mode(o) or {}).get("rate"))
                    for o in connected)
        if sig != self._rows_sig:
            self._rows_sig = sig
            _clear(self.rows_box)
            if not connected:
                self.rows_box.addWidget(Label("No connected outputs (Wayland session?)", "sub"))
            for o in connected:
                self.rows_box.addLayout(self._output_row(o, cur_mode(o)))

        names = [o["name"] for o in active]
        if names != self._combo_sig:
            self._combo_sig = names
            self.output_combo.blockSignals(True)
            self.output_combo.clear()
            for n in names:
                self.output_combo.addItem(n)
            self.output_combo.blockSignals(False)
            self.output_combo.update()
            self._mode_sig = None
        self._fill_modes()

        cur = next((o for o in active if o["name"] == self.output_combo.currentText()), None)
        m = cur_mode(cur) if cur else None
        self.mode_chip.setText(f"{m['mode']} @ {m['rate']:g} Hz" if m else "—")
        if not active:
            self.mode_status.setText("No active output.")
        elif m and not any(w.isRunning() for w in self._workers):
            self.mode_status.setText(f"{cur['name']}: {m['mode']} @ {m['rate']:g} Hz")

    def _output_row(self, o, m):
        row = QHBoxLayout()
        row.setSpacing(10)
        on = bool(o.get("enabled", True))
        row.addWidget(StatusLight(GREEN if on else TEXT_FAINT))
        if on:
            text = f"{o['name']} · active"
            if m:
                text += f" · {m['mode']} @ {m['rate']:g} Hz"
            if o.get("primary"):
                text += " · primary"
        else:
            text = f"{o['name']} · OFF"
        row.addWidget(Label(text, "strong" if on else "sub"), 1)
        return row
