"""MSI Center for Linux — Cockpit instruments.

The telemetry-wall pieces, all painted from tokens + fx:

  TempRing          270° ring with a needle that self-test-sweeps on first data
  ChargeDial        battery charge ring (no needle)
  FanDial           RPM dial with a live rotor (speed tracks the data)
  BoostRotor        big rotor for Cooler Boost, with a spin-up / spin-down
  StripChart        multi-lane rolling chart (temperature · fan · power)
  GovernorBand      threshold zones + gliding live-position marker
  FanCurveEditor    draggable temperature/RPM control points + live preview
  ChargeLimitGauge  charge ring + draggable start/stop threshold band
  KeyboardPreview   backlit Katana-style keyboard with a ripple on level change
  LevelPicker       glyph-driven backlight stepper (levels 0..max)
  BrightnessCurve   perceived-brightness response curve + live marker
  SegmentBar        segmented health bar
"""

from __future__ import annotations

import math
import time
from collections import deque

from PyQt6.QtCore import QEasingCurve, QPointF, QRectF, QSize, Qt, pyqtSignal
from PyQt6.QtGui import (
    QBrush, QColor, QFont, QFontMetrics, QLinearGradient, QPainter, QPainterPath, QPen,
    QPolygonF, QRadialGradient,
)
from PyQt6.QtWidgets import QSizePolicy, QToolTip, QWidget

from . import fx, theme
from .icons import draw_icon
from .theme import (
    AMBER, BG_DEEP, CARD, CARD_HOVER, CRIMSON, CRIMSON_HI, CRIMSON_LO, DUR, DUR_FAST, GREEN,
    HAIR, HAIR_STRONG, INSET, KEY_LIGHT, RAISED, STEEL, STEEL_DIM, TEXT, TEXT_DIM, TEXT_FAINT,
    mix, qc,
)
from .widgets import AL_C, AL_L, AL_R, FrameClock, Tween, draw_text, rounded


def heat(v, warn, bad, soft=6.0) -> QColor:
    return QColor(fx.heat_color(v, warn, bad, GREEN, AMBER, CRIMSON_HI, soft))


def _arc(p: QPainter, cx, cy, r, f0, f1):
    """Draw the sub-arc of the 270° scale between fractions f0..f1."""
    a0, a1 = fx.arc_angle(f0), fx.arc_angle(f1)
    p.drawArc(QRectF(cx - r, cy - r, 2 * r, 2 * r), int(round(a0 * 16)), int(round((a1 - a0) * 16)))


# ═════════════════════════════ shared dial base ═════════════════════════════


class _Dial(QWidget):
    """Common 270° dial: value tween, first-data self-test sweep, zone-change
    flash. Subclasses supply scale/labels/centre art."""

    def __init__(self, caption: str, max_value: float, parent=None):
        super().__init__(parent)
        self.caption = caption
        self.max_value = float(max_value)
        self.value = None
        self.sub = ""
        self._disp = Tween(self, 0.0, 450)
        self._flash = Tween(self, 1.0, 700)
        self._swept = False
        self._zone = None
        self.setMinimumSize(120, 130)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    def _zone_of(self, v):
        return "idle"

    def set_value(self, value, sub: str = ""):
        self.sub = sub
        if value is None:
            self.value = None
            self._disp.to(0.0)
            self._zone = None
            self.update()
            return
        self.value = float(value)
        z = self._zone_of(self.value)
        if self._zone is not None and z != self._zone and self.isVisible():
            self._flash.run_once(700, QEasingCurve.Type.OutCubic)
        self._zone = z
        if not self._swept:
            if self.isVisible():
                self._start_sweep()
            else:
                self._disp.jump(0.0)
        else:
            self._disp.to(self.value)
        self.update()

    def _start_sweep(self):
        self._swept = True
        self._disp.sweep(self.max_value, self.value, 1150)

    def showEvent(self, e):
        super().showEvent(e)
        if not self._swept and self.value is not None:
            self._start_sweep()

    def set_unavailable(self, sub: str = "no sensor"):
        self.set_value(None, sub)

    CAP_H = 20.0

    # geometry shared by subclasses
    def _geom(self):
        w, h = self.width(), self.height() - (self.CAP_H if self.caption else 0.0)
        side = min(w - 12.0, h - 8.0)
        R = max(34.0, side / 2 - 15)
        return w / 2.0, (self.CAP_H if self.caption else 0.0) + h / 2.0 - 3, R

    def _draw_caption(self, p):
        if self.caption:
            f = theme.font("body", 10, theme.W_BOLD, 1.5)
            draw_text(p, QRectF(0, 2, self.width(), 16), self.caption.upper(), f, TEXT_DIM, AL_C)

    def _draw_numerals(self, p, cx, cy, R, text, unit, color, dy: float = 0.62):
        vf = theme.font("display", R * 0.62, theme.W_BOLD)
        uf = theme.font("body", max(10, R * 0.21), theme.W_SEMI)
        fm, um = QFontMetrics(vf), QFontMetrics(uf)
        tw = fm.horizontalAdvance(text)
        uw = um.horizontalAdvance(unit) + 3 if unit else 0
        self._dropped_unit = ""
        if unit and tw + uw > R * 1.55:        # too wide for the ring: the unit moves to the sub line
            self._dropped_unit, unit, uw = unit, "", 0
        x0 = cx - (tw + uw) / 2
        base = cy + R * dy + (fm.ascent() - fm.descent()) / 2
        p.setFont(vf)
        p.setPen(QColor(color))
        p.drawText(QPointF(x0, base), text)
        if unit:
            p.setFont(uf)
            p.setPen(QColor(TEXT_DIM))
            p.drawText(QPointF(x0 + tw + 3, base - fm.ascent() * 0.42), unit)
        return base

    def _draw_sub(self, p, cx, base, R):
        text = self.sub
        du = getattr(self, "_dropped_unit", "")
        if du:
            text = f"{du} · {text}" if text else du
        if text:
            f = theme.font("mono", 10, theme.W_REG, 0.3)
            fm = QFontMetrics(f)
            t = fm.elidedText(text, Qt.TextElideMode.ElideRight, int(self.width() - 14))
            draw_text(p, QRectF(0, base + 6, self.width(), 14), t, f, TEXT_DIM, AL_C)


# ═════════════════════════════ TempRing ═════════════════════════════


class TempRing(_Dial):
    """Temperature ring: coloured zone rim, lit ticks, tapered needle, big
    numerals (amber/crimson past the thresholds)."""

    def __init__(self, caption: str, unit: str = "°C", max_value: float = 100.0,
                 warn: float = theme.TEMP_WARN, bad: float = theme.TEMP_BAD, parent=None):
        super().__init__(caption, max_value, parent)
        self.unit, self.warn, self.bad = unit, warn, bad

    def _zone_of(self, v):
        return fx.zone(v, self.warn, self.bad)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        cx, cy, R = self._geom()
        W = max(7.0, R * 0.13)
        v = self._disp.value
        self._draw_caption(p)
        avail = self.value is not None
        frac = fx.clamp(v / self.max_value, 0.0, 1.0)
        col = heat(v, self.warn, self.bad) if avail else QColor(TEXT_FAINT)

        # soft glow, brighter for a moment when the zone changes
        fl = 1.0 - self._flash.value
        g = QRadialGradient(QPointF(cx, cy), R * 1.2)
        g.setColorAt(0.0, qc(col, int((26 if avail else 0) + 70 * fl)))
        g.setColorAt(1.0, qc(col, 0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(g))
        p.drawEllipse(QPointF(cx, cy), R * 1.2, R * 1.2)

        # zone rim: where "ok / warn / critical" begin
        rim_r = R + W / 2 + 5
        rim = QPen(Qt.PenStyle.SolidLine)
        rim.setWidthF(2.6)
        rim.setCapStyle(Qt.PenCapStyle.FlatCap)
        for f0, f1, c, a in ((0.0, self.warn / self.max_value, GREEN, 120),
                             (self.warn / self.max_value, self.bad / self.max_value, AMBER, 150),
                             (self.bad / self.max_value, 1.0, CRIMSON_HI, 190)):
            rim.setColor(qc(c, a))
            p.setPen(rim)
            _arc(p, cx, cy, rim_r, f0, f1)

        # track + value arc
        trk = QPen(QColor(HAIR), W)
        trk.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(trk)
        _arc(p, cx, cy, R, 0.0, 1.0)
        if avail and frac > 0.003:
            gl = QPen(qc(col, 52), W + 9)
            gl.setCapStyle(Qt.PenCapStyle.RoundCap)
            p.setPen(gl)
            _arc(p, cx, cy, R, 0.0, frac)
            ar = QPen(col, W)
            ar.setCapStyle(Qt.PenCapStyle.RoundCap)
            p.setPen(ar)
            _arc(p, cx, cy, R, 0.0, frac)

        # ticks + scale labels
        r1 = R - W / 2 - 5
        for f, major in fx.tick_specs(20, 5):
            ang = fx.arc_angle(f)
            r2 = r1 - (7 if major else 3.5)
            lit = avail and f <= frac + 1e-6
            tp = QPen(qc(col, 215) if lit else qc(TEXT_FAINT, 120), 1.8 if major else 1.2)
            tp.setCapStyle(Qt.PenCapStyle.RoundCap)
            p.setPen(tp)
            ax, ay = fx.polar(cx, cy, r1, ang)
            bx, by = fx.polar(cx, cy, r2, ang)
            p.drawLine(QPointF(ax, ay), QPointF(bx, by))
        lf = theme.font("mono", max(8, R * 0.13), theme.W_REG)
        for k in (0.2, 0.4, 0.6, 0.8):
            lx, ly = fx.polar(cx, cy, r1 - 17, fx.arc_angle(k))
            draw_text(p, QRectF(lx - 14, ly - 7, 28, 14), f"{self.max_value * k:g}", lf, TEXT_FAINT, AL_C)
        if R >= 66:
            for k, txt in ((0.0, "0"), (1.0, f"{self.max_value:g}")):
                lx, ly = fx.polar(cx, cy, R, fx.arc_angle(k))
                draw_text(p, QRectF(lx - 16, ly + W / 2 + 2, 32, 14), txt, lf, TEXT_FAINT, AL_C)

        # needle (tapered, with drop shadow) + hub
        if avail:
            ang = fx.arc_angle(frac)
            pts = fx.needle_points(cx, cy, ang, R * 0.10, R - W - 8, max(3.0, R * 0.065), 0.9)
            sh = QPolygonF([QPointF(x + 1.2, y + 1.6) for x, y in pts])
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(qc("#000000", 110))
            p.drawPolygon(sh)
            p.setBrush(QColor(TEXT))
            p.drawPolygon(QPolygonF([QPointF(x, y) for x, y in pts]))
        hub = max(5.0, R * 0.085)
        p.setPen(QPen(QColor(HAIR_STRONG), 1.6))
        p.setBrush(QColor(BG_DEEP))
        p.drawEllipse(QPointF(cx, cy), hub, hub)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(TEXT if avail else TEXT_FAINT))
        p.drawEllipse(QPointF(cx, cy), 1.8, 1.8)

        # numerals
        zone = fx.zone(v, self.warn, self.bad) if avail else "idle"
        ncol = {"ok": TEXT, "warn": AMBER, "bad": CRIMSON_HI, "idle": TEXT_FAINT}[zone]
        base = self._draw_numerals(p, cx, cy, R, f"{v:.0f}" if avail else "—", self.unit if avail else "", ncol)
        self._draw_sub(p, cx, base, R)


# ═════════════════════════════ ChargeDial ═════════════════════════════


class ChargeDial(_Dial):
    """Battery charge as a 270° ring (no needle: charge is a quantity, not a
    reading). Green normally, amber under 30 %, crimson under 15 %. A bolt
    sits in the open bottom gap while charging."""

    def __init__(self, caption: str = "Charge", parent=None):
        super().__init__(caption, 100.0, parent)
        self._flow = 0

    def _zone_of(self, v):
        return "bad" if v < 15 else "warn" if v < 30 else "ok"

    def set_charge(self, percent, status: str = "", sub: str = ""):
        s = (status or "").lower()
        self._flow = 1 if ("charging" in s and "dis" not in s) else (-1 if "discharging" in s else 0)
        self.set_value(percent, sub)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        cx, cy, R = self._geom()
        W = max(7.0, R * 0.13)
        v = self._disp.value
        self._draw_caption(p)
        avail = self.value is not None
        frac = fx.clamp(v / self.max_value, 0.0, 1.0)
        z = self._zone_of(v)
        col = QColor({"ok": GREEN, "warn": AMBER, "bad": CRIMSON_HI}[z]) if avail else QColor(TEXT_FAINT)

        fl = 1.0 - self._flash.value
        g = QRadialGradient(QPointF(cx, cy), R * 1.2)
        g.setColorAt(0.0, qc(col, int((22 if avail else 0) + 70 * fl)))
        g.setColorAt(1.0, qc(col, 0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(g))
        p.drawEllipse(QPointF(cx, cy), R * 1.2, R * 1.2)

        trk = QPen(QColor(HAIR), W)
        trk.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(trk)
        _arc(p, cx, cy, R, 0.0, 1.0)
        if avail and frac > 0.003:
            gl = QPen(qc(col, 52), W + 9)
            gl.setCapStyle(Qt.PenCapStyle.RoundCap)
            p.setPen(gl)
            _arc(p, cx, cy, R, 0.0, frac)
            ar = QPen(col, W)
            ar.setCapStyle(Qt.PenCapStyle.RoundCap)
            p.setPen(ar)
            _arc(p, cx, cy, R, 0.0, frac)

        r1 = R - W / 2 - 5
        for f, major in fx.tick_specs(20, 5):
            ang = fx.arc_angle(f)
            r2 = r1 - (7 if major else 3.5)
            lit = avail and f <= frac + 1e-6
            tp = QPen(qc(col, 215) if lit else qc(TEXT_FAINT, 120), 1.8 if major else 1.2)
            tp.setCapStyle(Qt.PenCapStyle.RoundCap)
            p.setPen(tp)
            ax, ay = fx.polar(cx, cy, r1, ang)
            bx, by = fx.polar(cx, cy, r2, ang)
            p.drawLine(QPointF(ax, ay), QPointF(bx, by))

        # glyph above the numerals: bolt while charging, battery otherwise
        gs = max(14.0, R * 0.30)
        gy = cy - R * 0.36
        if self._flow > 0:
            draw_icon(p, "bolt", QRectF(cx - gs / 2, gy - gs / 2, gs, gs), col, 1.7)
        else:
            draw_icon(p, "battery", QRectF(cx - gs / 2, gy - gs / 2, gs, gs),
                      TEXT_FAINT if not avail else TEXT_DIM, 1.5)

        base = self._draw_numerals(p, cx, cy, R, f"{v:.0f}" if avail else "—", "%" if avail else "",
                                   TEXT if z == "ok" or not avail else col, dy=0.30)
        self._draw_sub(p, cx, base, R)


# ═════════════════════════════ rotor ═════════════════════════════


def draw_rotor(p: QPainter, cx, cy, r, angle_deg, color, blades=7, blur=0.0):
    """Seven-blade rotor; `blur` (0..1) adds a translucent swept disc."""
    p.save()
    p.translate(cx, cy)
    if blur > 0.02:
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(qc(color, int(34 * blur)))
        p.drawEllipse(QPointF(0, 0), r, r)
    blade = QPainterPath()
    blade.moveTo(r * 0.24, -r * 0.10)
    blade.cubicTo(r * 0.55, -r * 0.46, r * 0.92, -r * 0.34, r, -r * 0.04)
    blade.cubicTo(r * 0.92, r * 0.16, r * 0.56, r * 0.22, r * 0.22, r * 0.14)
    blade.closeSubpath()
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(color))
    p.rotate(angle_deg)
    step = 360.0 / blades
    for _ in range(blades):
        p.drawPath(blade)
        p.rotate(step)
    p.restore()
    p.setPen(QPen(QColor(HAIR_STRONG), 1.4))
    p.setBrush(QColor(BG_DEEP))
    p.drawEllipse(QPointF(cx, cy), r * 0.26, r * 0.26)


# ═════════════════════════════ FanDial ═════════════════════════════


class FanDial(_Dial):
    """RPM (or %) dial. The hub is a real rotor whose angular speed follows the
    displayed value, so it spins exactly as fast as the data says — and only
    while it's visible and the fan is turning."""

    def __init__(self, caption: str, max_value: float = theme.FAN_MAX_RPM, unit: str = "RPM",
                 label_div: float = 1000.0, label_fmt=lambda v: f"{v:g}", parent=None):
        super().__init__(caption, max_value, parent)
        self.unit = unit
        self.label_div = label_div
        self.label_fmt = label_fmt
        self._angle = 0.0
        self._clock_on = False

    def _zone_of(self, v):
        return "ok"

    # rotor clock only while visible and the fan is turning
    def _sync_clock(self):
        want = self.isVisible() and self._disp.value > 1.0
        clock = FrameClock.instance()
        if want and not self._clock_on:
            clock.subscribe(self._frame)
            self._clock_on = True
        elif not want and self._clock_on:
            clock.unsubscribe(self._frame)
            self._clock_on = False

    def _frame(self, dt):
        frac = fx.clamp(self._disp.value / self.max_value, 0, 1)
        self._angle = (self._angle + fx.rotor_speed_dps(frac) * dt) % 360.0
        if self._disp.value <= 1.0:
            self._sync_clock()
        self.update()

    def set_value(self, value, sub: str = ""):
        super().set_value(value, sub)
        self._sync_clock()

    def showEvent(self, e):
        super().showEvent(e)
        self._sync_clock()

    def hideEvent(self, e):
        super().hideEvent(e)
        self._sync_clock()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        cx, cy, R = self._geom()
        W = max(7.0, R * 0.13)
        v = self._disp.value
        self._draw_caption(p)
        avail = self.value is not None
        frac = fx.clamp(v / self.max_value, 0.0, 1.0)
        col = QColor(STEEL) if avail else QColor(TEXT_FAINT)

        g = QRadialGradient(QPointF(cx, cy), R * 1.15)
        g.setColorAt(0.0, qc(col, 20 if avail else 0))
        g.setColorAt(1.0, qc(col, 0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(g))
        p.drawEllipse(QPointF(cx, cy), R * 1.15, R * 1.15)

        trk = QPen(QColor(HAIR), W)
        trk.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(trk)
        _arc(p, cx, cy, R, 0.0, 1.0)
        if avail and frac > 0.003:
            gl = QPen(qc(col, 34), W + 8)
            gl.setCapStyle(Qt.PenCapStyle.RoundCap)
            p.setPen(gl)
            _arc(p, cx, cy, R, 0.0, frac)
            grad = QLinearGradient(cx - R, cy, cx + R, cy)
            grad.setColorAt(0.0, QColor(STEEL_DIM))
            grad.setColorAt(1.0, QColor(STEEL))
            ar = QPen(QBrush(grad), W)
            ar.setCapStyle(Qt.PenCapStyle.RoundCap)
            p.setPen(ar)
            _arc(p, cx, cy, R, 0.0, frac)

        n_minor = max(2, int(round(self.max_value / self.label_div)) * 2)
        r1 = R - W / 2 - 5
        for f, major in fx.tick_specs(n_minor, 2):
            ang = fx.arc_angle(f)
            r2 = r1 - (7 if major else 3.5)
            lit = avail and f <= frac + 1e-6
            tp = QPen(qc(STEEL, 200) if lit else qc(TEXT_FAINT, 120), 1.8 if major else 1.2)
            tp.setCapStyle(Qt.PenCapStyle.RoundCap)
            p.setPen(tp)
            ax, ay = fx.polar(cx, cy, r1, ang)
            bx, by = fx.polar(cx, cy, r2, ang)
            p.drawLine(QPointF(ax, ay), QPointF(bx, by))
        lf = theme.font("mono", max(8, R * 0.13), theme.W_REG)
        n_lab = int(round(self.max_value / self.label_div))
        if R >= 64:
            for i in range(1, n_lab):
                lx, ly = fx.polar(cx, cy, r1 - 17, fx.arc_angle(i / n_lab))
                draw_text(p, QRectF(lx - 14, ly - 7, 28, 14), self.label_fmt(i * self.label_div / (1000.0 if self.unit == "RPM" else 1.0)), lf, TEXT_FAINT, AL_C)
            for k, txt in ((0.0, "0"), (1.0, self.label_fmt(self.max_value / (1000.0 if self.unit == "RPM" else 1.0)))):
                lx, ly = fx.polar(cx, cy, R, fx.arc_angle(k))
                draw_text(p, QRectF(lx - 16, ly + W / 2 + 2, 32, 14), txt, lf, TEXT_FAINT, AL_C)

        # needle starts outside the rotor
        rot_r = max(10.0, R * 0.20)
        if avail:
            ang = fx.arc_angle(frac)
            pts = fx.needle_points(cx, cy, ang, rot_r + 3, R - W - 8, max(2.6, R * 0.055), 0.8)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(qc("#000000", 110))
            p.drawPolygon(QPolygonF([QPointF(x + 1.2, y + 1.6) for x, y in pts]))
            p.setBrush(QColor(TEXT))
            p.drawPolygon(QPolygonF([QPointF(x, y) for x, y in pts]))
        draw_rotor(p, cx, cy, rot_r, self._angle, mix(TEXT_FAINT, STEEL, 0.35 + 0.65 * frac) if avail else TEXT_FAINT,
                   blur=frac if avail else 0.0)

        txt = f"{v:,.0f}" if (avail and self.unit == "RPM") else (f"{v:.0f}" if avail else "—")
        base = self._draw_numerals(p, cx, cy, R, txt, self.unit if avail else "", TEXT if avail else TEXT_FAINT)
        self._draw_sub(p, cx, base, R)


# ═════════════════════════════ BoostRotor ═════════════════════════════


class BoostRotor(QWidget):
    """Large rotor for Cooler Boost. `set_on()` spins it UP over ~1.4 s (and
    down slower); a ring flashes once on the change; while on, a crimson
    halo says 'active'. Speed is the state, so nothing loops while off."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._speed = Tween(self, 0.0, 1400)
        self._flash = Tween(self, 1.0, 700)
        self._on = False
        self._angle = 0.0
        self._clock = False
        self.setMinimumSize(150, 150)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    def set_on(self, on: bool, animate: bool = True):
        on = bool(on)
        if on == self._on:
            return
        self._on = on
        if not (animate and self.isVisible()):
            self._speed.jump(1.0 if on else 0.0)
        else:
            self._speed.to(1.0 if on else 0.0, 1400 if on else 1900)
            self._flash.run_once(700, QEasingCurve.Type.OutCubic)
        self._sync()

    def _sync(self):
        want = self.isVisible() and (self._on or self._speed.value > 0.002)
        clock = FrameClock.instance()
        if want and not self._clock:
            clock.subscribe(self._frame)
            self._clock = True
        elif not want and self._clock:
            clock.unsubscribe(self._frame)
            self._clock = False

    def _frame(self, dt):
        self._angle = (self._angle + fx.rotor_speed_dps(self._speed.value, 640.0, 0.9) * dt) % 360.0
        if not self._on and self._speed.value <= 0.002:
            self._sync()
        self.update()

    def showEvent(self, e):
        super().showEvent(e)
        self._sync()

    def hideEvent(self, e):
        super().hideEvent(e)
        self._sync()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        cx, cy = w / 2, h / 2
        R = max(40.0, min(w, h) / 2 - 8)
        s = self._speed.value
        # halo
        g = QRadialGradient(QPointF(cx, cy), R * 1.1)
        g.setColorAt(0.0, qc(CRIMSON, int(60 * s)))
        g.setColorAt(1.0, qc(CRIMSON, 0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(g))
        p.drawEllipse(QPointF(cx, cy), R * 1.1, R * 1.1)
        # bezel ring
        p.setPen(QPen(mix(HAIR, CRIMSON_HI, s), 2.2))
        p.setBrush(QColor(INSET))
        p.drawEllipse(QPointF(cx, cy), R * 0.86, R * 0.86)
        # speed arc (fills during spin-up)
        arc = QPen(mix(HAIR_STRONG, CRIMSON_HI, s), 3.0)
        arc.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(arc)
        p.drawArc(QRectF(cx - R * 0.95, cy - R * 0.95, R * 1.9, R * 1.9), 90 * 16, int(-s * 360 * 16))
        fl = self._flash.value
        if 0.0 < fl < 1.0:
            p.setPen(QPen(qc(CRIMSON_HI, int(180 * (1 - fl))), 2.0))
            p.setBrush(Qt.BrushStyle.NoBrush)
            rr = R * (0.9 + 0.35 * fl)
            p.drawEllipse(QPointF(cx, cy), rr, rr)
        draw_rotor(p, cx, cy, R * 0.66, self._angle, mix(STEEL_DIM, "#ffffff", 0.25 + 0.5 * s), blur=s)
        f = theme.font("mono", 10.5, theme.W_BOLD, 1.2)
        draw_text(p, QRectF(0, cy + R * 0.9 - 4, w, 16), "MAX" if s > 0.5 else "IDLE", f,
                  CRIMSON_HI if s > 0.5 else TEXT_FAINT, AL_C)


# ═════════════════════════════ StripChart ═════════════════════════════


class Lane:
    """One strip-chart lane. series: [(key, colour, width)]; the first series
    carries the area fill and the big readout."""

    def __init__(self, key, label, unit, series, lo=None, hi=None, min_span=20.0, fmt=None,
                 warn=None, bad=None, tag=None):
        self.key, self.label, self.unit = key, label, unit
        self.series = series
        self.lo, self.hi, self.min_span = lo, hi, min_span
        self.fmt = fmt or (lambda v: f"{v:.0f}")
        self.warn, self.bad = warn, bad
        self.tag = tag or {}


class StripChart(QWidget):
    """Rolling multi-lane chart on a shared time axis. Lines break where data
    is missing (page was hidden / sensor gap); hover shows a crosshair and the
    values at that instant. Repaints on push, not on a timer."""

    LABEL_W = 112
    AXIS_H = 16

    def __init__(self, lanes, window_s: float = 240.0, parent=None):
        super().__init__(parent)
        self.lanes = lanes
        self.window_s = window_s
        self._data = deque(maxlen=int(window_s / 0.9) + 20)
        self._hover_x = None
        self.setMouseTracking(True)
        self.setMinimumHeight(110)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    def push(self, values: dict, t: float = None):
        self._data.append((time.monotonic() if t is None else t, dict(values)))
        self.update()

    def clear(self):
        self._data.clear()
        self.update()

    def __len__(self):
        return len(self._data)

    # ── geometry ──
    def _plot(self):
        return QRectF(self.LABEL_W, 2, max(10, self.width() - self.LABEL_W - 40), self.height() - self.AXIS_H - 2)

    def _lane_rect(self, i, plot):
        lh = plot.height() / len(self.lanes)
        return QRectF(plot.left(), plot.top() + i * lh, plot.width(), lh)

    def mouseMoveEvent(self, e):
        self._hover_x = e.position().x()
        self.update()

    def leaveEvent(self, e):
        self._hover_x = None
        self.update()

    def _now(self):
        return max(time.monotonic(), self._data[-1][0]) if self._data else time.monotonic()

    def _range(self, lane, vals):
        if lane.lo is not None and lane.hi is not None:
            return lane.lo, lane.hi
        if not vals:
            return 0.0, 1.0
        lo, hi = min(vals), max(vals)
        if lane.lo is not None:
            return lane.lo, max(hi * 1.1, lane.lo + lane.min_span)
        return fx.nice_range(lo, hi, lane.min_span)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        plot = self._plot()
        now = self._now()
        t0 = now - self.window_s
        samples = [(t, v) for t, v in self._data if t >= t0 - 4]
        n = len(self.lanes)
        mono = theme.font("mono", 10, theme.W_REG, 0.4)

        def x_of(t):
            return plot.right() - (now - t) / self.window_s * plot.width()

        # vertical time grid
        for k in range(0, int(self.window_s // 60) + 1):
            gx = x_of(now - k * 60)
            p.setPen(QPen(qc(HAIR, 190), 1.0))
            p.drawLine(QPointF(gx, plot.top()), QPointF(gx, plot.bottom()))
            lbl = "now" if k == 0 else f"−{k}m"
            draw_text(p, QRectF(gx - 20, plot.bottom() + 2, 40, 13), lbl, mono, TEXT_FAINT, AL_C)

        hover_t = None
        hov_sample = None
        if self._hover_x is not None and samples and plot.left() <= self._hover_x <= plot.right():
            ht = now - (plot.right() - self._hover_x) / plot.width() * self.window_s
            hov_sample = min(samples, key=lambda s: abs(s[0] - ht))
            if abs(hov_sample[0] - ht) < 6.0:
                hover_t = hov_sample[0]
            else:
                hov_sample = None

        for i, lane in enumerate(self.lanes):
            lr = self._lane_rect(i, plot)
            if i:
                p.setPen(QPen(QColor(HAIR), 1.0))
                p.drawLine(QPointF(0, lr.top()), QPointF(plot.right() + 36, lr.top()))
            # data for this lane
            pts_by_series = []
            all_vals = []
            for key, color, wid in lane.series:
                pts = [(t, v[key]) for t, v in samples if v.get(key) is not None]
                pts_by_series.append((key, color, wid, pts))
                all_vals += [y for _t, y in pts if t0 <= _t]
            lo, hi = self._range(lane, all_vals)
            inner = lr.adjusted(0, 7, 0, -6)

            def y_of(val, lo=lo, hi=hi, inner=inner):
                return inner.bottom() - (val - lo) / (hi - lo) * inner.height()

            p.setPen(QPen(qc(HAIR, 120), 1.0, Qt.PenStyle.DotLine))
            p.drawLine(QPointF(plot.left(), inner.center().y()), QPointF(plot.right(), inner.center().y()))
            draw_text(p, QRectF(plot.right() + 4, inner.top() - 7, 36, 12), lane.fmt(hi), mono, TEXT_FAINT, AL_L)
            draw_text(p, QRectF(plot.right() + 4, inner.bottom() - 6, 36, 12), lane.fmt(lo), mono, TEXT_FAINT, AL_L)

            # lines (first series gets the fill)
            for si, (key, color, wid, pts) in enumerate(pts_by_series):
                path = QPainterPath()
                started = False
                last_t = None
                fill_runs = []
                run = []
                for t, v in pts:
                    if t < t0 - 2:
                        continue
                    x, y = x_of(t), y_of(v)
                    if last_t is None or t - last_t > 5.5:
                        if run:
                            fill_runs.append(run)
                        run = []
                        path.moveTo(x, y)
                    else:
                        path.lineTo(x, y)
                    run.append((x, y))
                    last_t = t
                if run:
                    fill_runs.append(run)
                if not fill_runs:
                    continue
                if si == 0:
                    for r_ in fill_runs:
                        if len(r_) < 2:
                            continue
                        ap = QPainterPath(QPointF(*r_[0]))
                        for pt in r_[1:]:
                            ap.lineTo(QPointF(*pt))
                        ap.lineTo(QPointF(r_[-1][0], inner.bottom()))
                        ap.lineTo(QPointF(r_[0][0], inner.bottom()))
                        ap.closeSubpath()
                        fg = QLinearGradient(0, inner.top(), 0, inner.bottom())
                        fg.setColorAt(0.0, qc(color, 62))
                        fg.setColorAt(1.0, qc(color, 0))
                        p.setPen(Qt.PenStyle.NoPen)
                        p.setBrush(QBrush(fg))
                        p.drawPath(ap)
                lp = QPen(QColor(color), wid)
                lp.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
                lp.setCapStyle(Qt.PenCapStyle.RoundCap)
                p.setPen(lp)
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawPath(path)
                # live head
                if si == 0 and pts and now - pts[-1][0] < 5.0:
                    hx, hy = x_of(pts[-1][0]), y_of(pts[-1][1])
                    hc = heat(pts[-1][1], lane.warn, lane.bad) if lane.warn is not None else QColor("#ffffff")
                    p.setPen(Qt.PenStyle.NoPen)
                    p.setBrush(qc(hc, 70))
                    p.drawEllipse(QPointF(hx, hy), 6.5, 6.5)
                    p.setBrush(hc)
                    p.drawEllipse(QPointF(hx, hy), 2.8, 2.8)

            # label column
            cur = {}
            src = hov_sample[1] if hov_sample else (samples[-1][1] if samples else {})
            for key, _c, _w in lane.series:
                cur[key] = src.get(key)
            cap = theme.font("body", 10, theme.W_BOLD, 1.3)
            draw_text(p, QRectF(0, lr.top() + 6, self.LABEL_W - 8, 13), lane.label.upper(), cap, TEXT_DIM, AL_L)
            k0 = lane.series[0][0]
            v0 = cur.get(k0)
            vtxt = lane.fmt(v0) if v0 is not None else "—"
            vcol = TEXT
            if v0 is not None and lane.warn is not None:
                z = fx.zone(v0, lane.warn, lane.bad)
                vcol = {"ok": TEXT, "warn": AMBER, "bad": CRIMSON_HI}[z]
            vf = theme.font("display", min(24, max(15, lr.height() * 0.36)), theme.W_BOLD)
            vw = QFontMetrics(vf).horizontalAdvance(vtxt)
            draw_text(p, QRectF(0, lr.top() + 18, vw + 4, lr.height() - 20), vtxt, vf, vcol, AL_L)
            uf = theme.font("body", 11, theme.W_SEMI)
            draw_text(p, QRectF(vw + 4, lr.top() + 18, 50, lr.height() * 0.5), lane.unit, uf, TEXT_DIM, AL_TL_FIX)
            if len(lane.series) > 1:
                key2, c2, _w2 = lane.series[1]
                v2 = cur.get(key2)
                tag = lane.tag.get(key2, key2.upper())
                t2 = f"{tag} {lane.fmt(v2) if v2 is not None else '—'}"
                if lr.height() < 58:           # compact lane: second series sits beside the readout
                    x2 = vw + 4 + QFontMetrics(uf).horizontalAdvance(lane.unit) + 8
                    draw_text(p, QRectF(x2, lr.top() + 18, self.LABEL_W - x2, lr.height() * 0.5), t2, mono, c2, AL_L)
                else:
                    draw_text(p, QRectF(0, lr.bottom() - 16, self.LABEL_W - 8, 13), t2, mono, c2, AL_L)

        if hover_t is not None:
            hx = x_of(hover_t)
            p.setPen(QPen(qc("#ffffff", 70), 1.0))
            p.drawLine(QPointF(hx, plot.top()), QPointF(hx, plot.bottom()))
            ago = now - hover_t
            txt = "now" if ago < 2 else (f"−{int(ago)}s" if ago < 60 else f"−{int(ago // 60)}m {int(ago % 60):02d}s")
            bw = QFontMetrics(mono).horizontalAdvance(txt) + 12
            br = QRectF(fx.clamp(hx - bw / 2, plot.left(), plot.right() - bw), plot.bottom() - 1, bw, 14)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(RAISED))
            p.drawRoundedRect(br, 5, 5)
            draw_text(p, br, txt, mono, TEXT, AL_C)

        if not samples:
            draw_text(p, plot, "collecting…", theme.font("body", 12), TEXT_FAINT, AL_C)


AL_TL_FIX = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop


# ═════════════════════════════ GovernorBand ═════════════════════════════


class GovernorBand(QWidget):
    """Temperature zones between the governor's real thresholds, with a
    marker gliding to the live temperature. No invented per-zone labels."""

    def __init__(self, thresholds=(55, 68, 75, 78, 85), lo: float = 40.0, hi: float = 95.0, parent=None):
        super().__init__(parent)
        self.thresholds = list(thresholds)
        self.lo, self.hi = float(lo), float(hi)
        self._t = Tween(self, self.lo, 500)
        self._have = False
        self.setMinimumHeight(76)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)

    def set_temp(self, temp):
        if temp is None:
            self._have = False
            self.update()
            return
        temp = fx.clamp(float(temp), self.lo, self.hi)
        if not self._have:
            self._have = True
            self._t.jump(temp)
        else:
            self._t.to(temp)

    def _x(self, v, x0, x1):
        return x0 + (x1 - x0) * (v - self.lo) / (self.hi - self.lo)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        x0, x1 = 14.0, w - 14.0
        bar_h = 12.0
        by = 26.0 if h < 80 else 30.0
        bar = QRectF(x0, by, x1 - x0, bar_h)
        bounds = [self.lo] + self.thresholds + [self.hi]
        nz = len(bounds) - 1
        stops = [(0.0, GREEN), (0.5, AMBER), (1.0, CRIMSON_HI)]
        cur = self._t.value
        clip = rounded(bar, 6)
        p.save()
        p.setClipPath(clip)
        p.setPen(Qt.PenStyle.NoPen)
        for i in range(nz):
            a, b = bounds[i], bounds[i + 1]
            on = self._have and a <= cur < b
            c = QColor(fx.ramp_hex(i / max(1, nz - 1), stops))
            p.setBrush(qc(c, 235 if on else 70))
            xa, xb = self._x(a, x0, x1), self._x(b, x0, x1)
            p.drawRect(QRectF(xa, bar.top(), xb - xa + 0.6, bar.height()))
        p.restore()
        p.setPen(QPen(QColor(HAIR), 1.0))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(clip)

        f = theme.font("mono", 10.5, theme.W_REG)
        fmm = QFontMetrics(f)
        last_right = -1e9
        for t in self.thresholds:
            x = self._x(t, x0, x1)
            lw = fmm.horizontalAdvance(f"{t:g}°")
            row = 1 if x - lw / 2 < last_right + 4 else 0      # neighbours too close: drop to a second row
            if row == 0:
                last_right = x + lw / 2
            drop = 13 * row
            p.setPen(QPen(qc(TEXT_FAINT, 220), 1.2))
            p.drawLine(QPointF(x, bar.bottom() + 2), QPointF(x, bar.bottom() + 7 + drop))
            draw_text(p, QRectF(x - 24, bar.bottom() + 8 + drop, 48, 14), f"{t:g}°", f, TEXT_DIM, AL_C)
        for v, al in ((self.lo, AL_L), (self.hi, AL_R)):
            x = self._x(v, x0, x1)
            draw_text(p, QRectF(x - (0 if al is AL_L else 48), bar.bottom() + 8, 48, 14), f"{v:g}°", f,
                      TEXT_FAINT, al)

        if not self._have:
            return
        mx = self._x(cur, x0, x1)
        col = heat(cur, theme.TEMP_WARN, theme.TEMP_BAD)
        p.setPen(QPen(QColor("#ffffff"), 2.4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawLine(QPointF(mx, bar.top() - 4), QPointF(mx, bar.bottom() + 4))
        bf = theme.font("mono", 11, theme.W_BOLD)
        txt = f"{cur:.0f}°C"
        bw = QFontMetrics(bf).horizontalAdvance(txt) + 16
        bx = fx.clamp(mx - bw / 2, 1.0, w - bw - 1.0)
        bub = QRectF(bx, by - 25, bw, 19)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(col)
        p.drawRoundedRect(bub, 7, 7)
        tri = QPainterPath(QPointF(mx - 4.5, bub.bottom()))
        tri.lineTo(QPointF(mx + 4.5, bub.bottom()))
        tri.lineTo(QPointF(mx, bub.bottom() + 5.5))
        tri.closeSubpath()
        p.drawPath(tri)
        draw_text(p, bub, txt, bf, "#0b0d12", AL_C)


# ═════════════════════════════ FanCurveEditor ═════════════════════════════


class FanCurveEditor(QWidget):
    """Temperature (°C) vs fan speed (RPM). Drag control points; double-click
    empty space to add one, double-click / right-click a point (or Delete) to
    remove it; arrow keys nudge the selected point. The curve you are shaping
    is drawn live (piecewise-linear, like an EC table), the dashed ghost is
    what is currently applied, and the cursor shows where the live CPU
    temperature lands on it. Every edit obeys fx.move_point: ordered points,
    non-decreasing speed, and a GUI-side safety floor (hatched no-go zone)."""

    editing = pyqtSignal(object)      # live while dragging
    changed = pyqtSignal()            # an edit finished (release / key / add / remove)

    PAD_L, PAD_R, PAD_T, PAD_B = 50, 18, 20, 30

    def __init__(self, max_rpm: float = theme.FAN_MAX_RPM, parent=None):
        super().__init__(parent)
        self.max_rpm = float(max_rpm)
        self._pts = fx.preset_curve("balanced", self.max_rpm)
        self._applied = list(self._pts)
        self._locked = False
        self._lock_reason = ""
        self._live_t = None
        self._live_rpm = None
        self._drag = -1
        self._sel = -1
        self._hover = -1
        self._lock = Tween(self, 0.0, DUR)
        self._grab = Tween(self, 0.0, DUR_FAST)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMinimumSize(360, 220)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    # ── model ──
    def points(self):
        return list(self._pts)

    def set_points(self, pts, applied: bool = False):
        self._pts = fx.normalize_curve(pts, self.max_rpm)
        if applied:
            self._applied = list(self._pts)
        self._sel = -1
        self.update()
        self.editing.emit(self.points())

    def set_applied(self, pts):
        self._applied = fx.normalize_curve(pts, self.max_rpm)
        self.update()

    def mark_applied(self):
        self._applied = list(self._pts)
        self.update()

    def is_dirty(self) -> bool:
        return not fx.curves_equal(self._pts, self._applied)

    def set_locked(self, locked: bool, reason: str = ""):
        self._locked = bool(locked)
        self._lock_reason = reason
        self._lock.to(1.0 if locked else 0.0)
        if locked:
            self._drag = -1
        self.setCursor(Qt.CursorShape.ArrowCursor)
        self.update()

    def set_live(self, temp, rpm=None):
        self._live_t = None if temp is None else float(temp)
        self._live_rpm = rpm
        self.update()

    def predicted_rpm(self, temp):
        return fx.curve_eval(self._pts, temp)

    # ── mapping ──
    def _plot(self) -> QRectF:
        return QRectF(self.PAD_L, self.PAD_T, max(40, self.width() - self.PAD_L - self.PAD_R),
                      max(40, self.height() - self.PAD_T - self.PAD_B))

    def _px(self, t):
        pl = self._plot()
        return pl.left() + (t - fx.CURVE_T_MIN) / (fx.CURVE_T_MAX - fx.CURVE_T_MIN) * pl.width()

    def _py(self, rpm):
        pl = self._plot()
        return pl.bottom() - rpm / self.max_rpm * pl.height()

    def _tx(self, x):
        pl = self._plot()
        return fx.CURVE_T_MIN + (x - pl.left()) / pl.width() * (fx.CURVE_T_MAX - fx.CURVE_T_MIN)

    def _ry(self, y):
        pl = self._plot()
        return (pl.bottom() - y) / pl.height() * self.max_rpm

    def _hit(self, pos):
        best, bd = -1, 13.0
        for i, (t, r) in enumerate(self._pts):
            d = math.hypot(self._px(t) - pos.x(), self._py(r) - pos.y())
            if d < bd:
                best, bd = i, d
        return best

    # ── events ──
    def mousePressEvent(self, e):
        self.setFocus(Qt.FocusReason.MouseFocusReason)
        if self._locked:
            return
        i = self._hit(e.position())
        if e.button() == Qt.MouseButton.RightButton:
            if i >= 0:
                self._remove(i)
            return
        if e.button() == Qt.MouseButton.LeftButton and i >= 0:
            self._drag = self._sel = i
            self._grab.to(1.0)
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
            self.update()

    def mouseMoveEvent(self, e):
        if self._locked:
            return
        if self._drag >= 0:
            t, r = self._tx(e.position().x()), self._ry(e.position().y())
            self._pts = fx.move_point(self._pts, self._drag, t, r, self.max_rpm)
            self.editing.emit(self.points())
            self.update()
            return
        i = self._hit(e.position())
        if i != self._hover:
            self._hover = i
            self.setCursor(Qt.CursorShape.OpenHandCursor if i >= 0 else Qt.CursorShape.ArrowCursor)
            self.update()

    def mouseReleaseEvent(self, e):
        if self._drag >= 0:
            self._drag = -1
            self._grab.to(0.0)
            self.setCursor(Qt.CursorShape.OpenHandCursor if self._hover >= 0 else Qt.CursorShape.ArrowCursor)
            self.changed.emit()
            self.update()

    def mouseDoubleClickEvent(self, e):
        if self._locked or e.button() != Qt.MouseButton.LeftButton:
            return
        i = self._hit(e.position())
        if i >= 0:
            self._remove(i)
        elif self._plot().contains(e.position()):
            new = fx.insert_point(self._pts, self._tx(e.position().x()), self.max_rpm)
            if len(new) != len(self._pts):
                self._pts = new
                self._sel = min(range(len(new)), key=lambda k: abs(self._px(new[k][0]) - e.position().x()))
                self.editing.emit(self.points())
                self.changed.emit()
                self.update()

    def leaveEvent(self, e):
        self._hover = -1
        self.update()

    def _remove(self, i):
        new = fx.remove_point(self._pts, i)
        if len(new) != len(self._pts):
            self._pts = new
            self._sel = -1
            self._hover = -1
            self.editing.emit(self.points())
            self.changed.emit()
            self.update()

    def keyPressEvent(self, e):
        if self._locked or self._sel < 0:
            return super().keyPressEvent(e)
        k = e.key()
        big = 5 if e.modifiers() & Qt.KeyboardModifier.ShiftModifier else 1
        t, r = self._pts[self._sel]
        if k in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace):
            self._remove(self._sel)
            return
        if k == Qt.Key.Key_Left:
            t -= 1 * big
        elif k == Qt.Key.Key_Right:
            t += 1 * big
        elif k == Qt.Key.Key_Up:
            r += 100 * big
        elif k == Qt.Key.Key_Down:
            r -= 100 * big
        elif k == Qt.Key.Key_Escape:
            self._sel = -1
            self.update()
            return
        else:
            return super().keyPressEvent(e)
        self._pts = fx.move_point(self._pts, self._sel, t, r, self.max_rpm)
        self.editing.emit(self.points())
        self.changed.emit()
        self.update()

    # ── paint ──
    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        pl = self._plot()
        lk = self._lock.value
        mono = theme.font("mono", 10, theme.W_REG, 0.3)
        p.setPen(QPen(QColor(HAIR), 1.0))
        p.setBrush(QColor(INSET))
        p.drawRoundedRect(pl.adjusted(-0.5, -0.5, 0.5, 0.5), 8, 8)
        p.save()
        p.setClipPath(rounded(pl, 8))

        # grid
        for t in range(40, 101, 10):
            x = self._px(t)
            p.setPen(QPen(qc(HAIR, 200), 1.0))
            p.drawLine(QPointF(x, pl.top()), QPointF(x, pl.bottom()))
        step = 1000.0 if self.max_rpm <= 7000 else 2000.0
        k = 0.0
        while k <= self.max_rpm + 1:
            y = self._py(k)
            p.setPen(QPen(qc(HAIR, 200 if k else 0), 1.0))
            p.drawLine(QPointF(pl.left(), y), QPointF(pl.right(), y))
            k += step

        # no-go zone under the safety floor
        floor_pts = [(t, fx.safe_floor(t, self.max_rpm)) for t, _ in fx.SAFE_FLOOR_FRAC]
        nz = QPainterPath(QPointF(self._px(floor_pts[0][0]), pl.bottom()))
        for t, r in floor_pts:
            nz.lineTo(QPointF(self._px(t), self._py(r)))
        nz.lineTo(QPointF(self._px(floor_pts[-1][0]), pl.bottom()))
        nz.closeSubpath()
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(qc(CRIMSON, 16))
        p.drawPath(nz)
        p.setBrush(QBrush(qc(CRIMSON_HI, 52), Qt.BrushStyle.BDiagPattern))
        p.drawPath(nz)
        fp = QPen(qc(CRIMSON_HI, 120), 1.2, Qt.PenStyle.DashLine)
        p.setPen(fp)
        p.setBrush(Qt.BrushStyle.NoBrush)
        fl = QPainterPath(QPointF(self._px(floor_pts[0][0]), self._py(floor_pts[0][1])))
        for t, r in floor_pts[1:]:
            fl.lineTo(QPointF(self._px(t), self._py(r)))
        p.drawPath(fl)
        draw_text(p, QRectF(self._px(83), self._py(0) - 18, 80, 14), "NO-GO", theme.font("mono", 9.5, theme.W_BOLD, 1.2),
                  qc(CRIMSON_HI, 170), AL_L)

        # ghost: what is applied right now
        if self.is_dirty():
            gp = self._curve_path(self._applied)
            p.setPen(QPen(qc(STEEL_DIM, 150), 1.6, Qt.PenStyle.DashLine))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPath(gp)

        # live curve: fill + line
        path = self._curve_path(self._pts)
        fillp = QPainterPath(path)
        fillp.lineTo(QPointF(pl.right(), pl.bottom()))
        fillp.lineTo(QPointF(pl.left(), pl.bottom()))
        fillp.closeSubpath()
        fg = QLinearGradient(0, pl.top(), 0, pl.bottom())
        fg.setColorAt(0.0, qc(STEEL, int(50 * (1 - 0.6 * lk))))
        fg.setColorAt(1.0, qc(STEEL, 0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(fg))
        p.drawPath(fillp)
        lc = mix(TEXT, TEXT_FAINT, lk * 0.65)
        p.setPen(QPen(qc(lc, 40), 7))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(path)
        lp = QPen(lc, 2.4)
        lp.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        lp.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(lp)
        p.drawPath(path)

        # live operating point
        if self._live_t is not None and fx.CURVE_T_MIN <= self._live_t <= fx.CURVE_T_MAX:
            lx = self._px(self._live_t)
            pred = fx.curve_eval(self._pts, self._live_t)
            hc = heat(self._live_t, theme.TEMP_WARN, theme.TEMP_BAD)
            p.setPen(QPen(qc(hc, 150), 1.2, Qt.PenStyle.DashLine))
            p.drawLine(QPointF(lx, pl.top()), QPointF(lx, pl.bottom()))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(qc(hc, 60))
            p.drawEllipse(QPointF(lx, self._py(pred)), 9, 9)
            p.setPen(QPen(hc, 2.0))
            p.setBrush(QColor(BG_DEEP))
            p.drawEllipse(QPointF(lx, self._py(pred)), 4.2, 4.2)
            if self._live_rpm is not None:
                p.setPen(QPen(QColor("#ffffff"), 1.6))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawEllipse(QPointF(lx, self._py(self._live_rpm)), 3.4, 3.4)
        p.restore()

        # axis labels
        for t in range(40, 101, 10):
            draw_text(p, QRectF(self._px(t) - 18, pl.bottom() + 4, 36, 14), f"{t}°", mono, TEXT_FAINT, AL_C)
        k = 0.0
        while k <= self.max_rpm + 1:
            lbl = "0" if k == 0 else f"{k / 1000:g}k"
            draw_text(p, QRectF(0, self._py(k) - 7, self.PAD_L - 8, 14), lbl, mono, TEXT_FAINT, AL_R)
            k += step
        draw_text(p, QRectF(pl.left() + 6, pl.top() + 3, 80, 12), "RPM", theme.font("mono", 9, theme.W_BOLD, 1.2),
                  TEXT_FAINT, AL_L)

        # handles
        grab = self._grab.value
        for i, (t, r) in enumerate(self._pts):
            x, y = self._px(t), self._py(r)
            active = (i == self._drag) or (i == self._sel and not self._locked)
            hov = i == self._hover and not self._locked
            rad = 6.0 + (1.6 if (hov or active) else 0.0)
            if active and not self._locked:
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(qc(CRIMSON, int(70 + 50 * grab)))
                p.drawEllipse(QPointF(x, y), rad + 7, rad + 7)
            p.setPen(QPen(QColor(CRIMSON_HI) if active and not self._locked else mix(TEXT, TEXT_FAINT, lk * 0.8), 2.2))
            p.setBrush(QColor(BG_DEEP))
            p.drawEllipse(QPointF(x, y), rad, rad)

        # readout bubble for the point being dragged / hovered
        ri = self._drag if self._drag >= 0 else (self._hover if self._hover >= 0 else -1)
        if ri >= 0 and not self._locked:
            t, r = self._pts[ri]
            txt = f"{t:.0f}°C · {r:,.0f} RPM · {r / self.max_rpm * 100:.0f}%"
            bf = theme.font("mono", 11, theme.W_SEMI)
            bw = QFontMetrics(bf).horizontalAdvance(txt) + 16
            x, y = self._px(t), self._py(r)
            bx = fx.clamp(x - bw / 2, pl.left() + 2, pl.right() - bw - 2)
            by = y - 36 if y - 36 > pl.top() + 2 else y + 16
            br = QRectF(bx, by, bw, 21)
            p.setPen(QPen(QColor(HAIR_STRONG), 1.0))
            p.setBrush(QColor(RAISED))
            p.drawRoundedRect(br, 7, 7)
            draw_text(p, br, txt, bf, TEXT, AL_C)

        # locked overlay hint
        if lk > 0.02 and self._lock_reason:
            p.setOpacity(lk)
            bf = theme.font("body", 11.5, theme.W_SEMI)
            txt = self._lock_reason
            bw = QFontMetrics(bf).horizontalAdvance(txt) + 46
            br = QRectF(pl.center().x() - bw / 2, pl.top() + 12, bw, 28)
            p.setPen(QPen(QColor(HAIR_STRONG), 1.0))
            p.setBrush(qc(RAISED, 235))
            p.drawRoundedRect(br, 9, 9)
            draw_icon(p, "lock", QRectF(br.left() + 10, br.center().y() - 7, 14, 14), TEXT_DIM, 1.9)
            draw_text(p, QRectF(br.left() + 30, br.top(), bw - 34, br.height()), txt, bf, TEXT, AL_L)
            p.setOpacity(1.0)
        if self.hasFocus() and not self._locked:
            p.setPen(QPen(qc(CRIMSON_HI, 120), 1.2))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(pl.adjusted(-2, -2, 2, 2), 9, 9)

    def _curve_path(self, pts) -> QPainterPath:
        pts = sorted(pts)
        pl = self._plot()
        path = QPainterPath(QPointF(pl.left(), self._py(pts[0][1])))
        path.lineTo(QPointF(self._px(pts[0][0]), self._py(pts[0][1])))
        for t, r in pts[1:]:
            path.lineTo(QPointF(self._px(t), self._py(r)))
        path.lineTo(QPointF(pl.right(), self._py(pts[-1][1])))
        return path


# ═════════════════════════════ ChargeLimitGauge ═════════════════════════════


class ChargeLimitGauge(QWidget):
    """Charge ring (inner) + threshold band (outer). The band is the charge
    window: below START charging begins, at STOP it ends. Drag either handle
    (or use the steppers) — the band animates; the faint outline is what is
    currently applied on the EC. While charging/discharging, light particles
    flow along the fill in the direction of the current."""

    thresholds_changed = pyqtSignal(int, int)      # user drag only

    def __init__(self, parent=None):
        super().__init__(parent)
        self._level = Tween(self, 0.0, 600)
        self._start = Tween(self, 0.0, DUR)
        self._stop = Tween(self, 1.0, DUR)
        self._applied = None
        self._status = ""
        self._editable = True
        self._drag = None
        self._hover = None
        self._phase = 0.0
        self._clock = False
        self._have_level = False
        self._flow = 0         # +1 charging, -1 discharging, 0 idle
        self.setMouseTracking(True)
        self.setMinimumSize(260, 250)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self._start.jump(0.0)
        self._stop.jump(1.0)

    # ── API ──
    def set_charge(self, percent, status: str = ""):
        self._status = status or ""
        s = self._status.lower()
        self._flow = 1 if "charging" in s and "dis" not in s else (-1 if "discharging" in s else 0)
        if percent is None:
            return
        if not self._have_level:
            self._have_level = True
            self._level.to(float(percent), 1000)
        else:
            self._level.to(float(percent))
        self._sync()
        self.update()

    def set_thresholds(self, start, stop, animate=True):
        s, e = fx.clamp_thresholds(start, stop, "stop")
        if animate and self.isVisible() and self._drag is None:
            self._start.to(s)
            self._stop.to(e)
        else:
            self._start.jump(s)
            self._stop.jump(e)

    def thresholds(self):
        return int(round(self._start.target)), int(round(self._stop.target))

    def set_applied(self, start, stop):
        self._applied = None if start is None else (int(start), int(stop))
        self.update()

    def set_editable(self, on: bool):
        self._editable = bool(on)
        self.update()

    # ── flow animation ──
    def _sync(self):
        want = self.isVisible() and self._flow != 0 and self._have_level
        clock = FrameClock.instance()
        if want and not self._clock:
            clock.subscribe(self._frame)
            self._clock = True
        elif not want and self._clock:
            clock.unsubscribe(self._frame)
            self._clock = False

    def _frame(self, dt):
        self._phase = (self._phase + dt * 0.30 * (1 if self._flow >= 0 else -1)) % 1.0
        self.update()

    def showEvent(self, e):
        super().showEvent(e)
        self._sync()

    def hideEvent(self, e):
        super().hideEvent(e)
        self._sync()

    # ── geometry ──
    def _geom(self):
        w, h = self.width(), self.height()
        side = min(w - 24.0, h - 18.0)
        R = max(60.0, side / 2 - 30)
        return w / 2.0, h / 2.0 - 2, R

    def _handle_pos(self, which):
        cx, cy, R = self._geom()
        frac = (self._start.value if which == "start" else self._stop.value) / 100.0
        return fx.polar(cx, cy, R + 22, fx.arc_angle(frac))

    def _hit(self, pos):
        for which in ("start", "stop"):
            x, y = self._handle_pos(which)
            if math.hypot(x - pos.x(), y - pos.y()) <= 14:
                return which
        return None

    def mousePressEvent(self, e):
        if self._editable and e.button() == Qt.MouseButton.LeftButton:
            self._drag = self._hit(e.position())
            if self._drag:
                self.setCursor(Qt.CursorShape.ClosedHandCursor)
                self.update()

    def mouseMoveEvent(self, e):
        if self._drag:
            cx, cy, _R = self._geom()
            val = fx.frac_from_xy(cx, cy, e.position().x(), e.position().y()) * 100.0
            s, t = self._start.value, self._stop.value
            if self._drag == "start":
                s, t = fx.clamp_thresholds(val, t, "start")
            else:
                s, t = fx.clamp_thresholds(s, val, "stop")
            self._start.jump(s)
            self._stop.jump(t)
            self.thresholds_changed.emit(int(s), int(t))
            return
        h = self._hit(e.position()) if self._editable else None
        if h != self._hover:
            self._hover = h
            self.setCursor(Qt.CursorShape.OpenHandCursor if h else Qt.CursorShape.ArrowCursor)
            self.update()

    def mouseReleaseEvent(self, e):
        if self._drag:
            self._drag = None
            self.setCursor(Qt.CursorShape.OpenHandCursor if self._hover else Qt.CursorShape.ArrowCursor)
            self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        cx, cy, R = self._geom()
        W = max(12.0, R * 0.15)
        lvl = self._level.value
        frac = fx.clamp(lvl / 100.0, 0.0, 1.0)
        col = QColor(GREEN if lvl >= 50 else AMBER if lvl >= 20 else CRIMSON_HI)
        s_f, e_f = self._start.value / 100.0, self._stop.value / 100.0

        g = QRadialGradient(QPointF(cx, cy), R * 1.2)
        g.setColorAt(0.0, qc(col, 24))
        g.setColorAt(1.0, qc(col, 0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(g))
        p.drawEllipse(QPointF(cx, cy), R * 1.2, R * 1.2)

        # threshold band (outer)
        BR = R + 22
        bw = 8.0
        if self._applied is not None:
            ap = QPen(qc(TEXT_DIM, 120), 1.4, Qt.PenStyle.DashLine)
            ap.setCapStyle(Qt.PenCapStyle.FlatCap)
            p.setPen(ap)
            _arc(p, cx, cy, BR + bw / 2 + 3, self._applied[0] / 100.0, self._applied[1] / 100.0)
        trk = QPen(QColor(HAIR), bw)
        trk.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(trk)
        _arc(p, cx, cy, BR, 0.0, 1.0)
        if e_f > s_f:
            gl = QPen(qc(CRIMSON, 60), bw + 8)
            gl.setCapStyle(Qt.PenCapStyle.RoundCap)
            p.setPen(gl)
            _arc(p, cx, cy, BR, s_f, e_f)
            bp = QPen(QColor(CRIMSON_HI), bw)
            bp.setCapStyle(Qt.PenCapStyle.RoundCap)
            p.setPen(bp)
            _arc(p, cx, cy, BR, s_f, e_f)

        # charge ring (inner)
        trk2 = QPen(QColor(HAIR), W)
        trk2.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(trk2)
        _arc(p, cx, cy, R, 0.0, 1.0)
        if frac > 0.004:
            gl = QPen(qc(col, 48), W + 9)
            gl.setCapStyle(Qt.PenCapStyle.RoundCap)
            p.setPen(gl)
            _arc(p, cx, cy, R, 0.0, frac)
            ar = QPen(col, W)
            ar.setCapStyle(Qt.PenCapStyle.RoundCap)
            p.setPen(ar)
            _arc(p, cx, cy, R, 0.0, frac)
            if self._flow != 0 and self._clock:
                for k in range(4):
                    pf = (self._phase + k / 4.0) % 1.0
                    ang = fx.arc_angle(pf * frac)
                    px_, py_ = fx.polar(cx, cy, R, ang)
                    a = int(220 * math.sin(math.pi * pf))
                    p.setPen(Qt.PenStyle.NoPen)
                    p.setBrush(qc("#ffffff", a))
                    p.drawEllipse(QPointF(px_, py_), W * 0.28, W * 0.28)
        # ticks
        r1 = R - W / 2 - 5
        for f, major in fx.tick_specs(20, 5):
            ang = fx.arc_angle(f)
            r2 = r1 - (6 if major else 3)
            lit = f <= frac + 1e-6
            tp = QPen(qc(col, 200) if lit else qc(TEXT_FAINT, 110), 1.6 if major else 1.1)
            p.setPen(tp)
            ax, ay = fx.polar(cx, cy, r1, ang)
            bx, by = fx.polar(cx, cy, r2, ang)
            p.drawLine(QPointF(ax, ay), QPointF(bx, by))
        lf = theme.font("mono", 9.5, theme.W_REG)
        for k, txt in ((0.0, "0"), (1.0, "100")):
            lx, ly = fx.polar(cx, cy, R, fx.arc_angle(k))
            draw_text(p, QRectF(lx - 16, ly + W / 2 + 2, 32, 14), txt, lf, TEXT_FAINT, AL_C)

        # handles
        for which, v in (("start", self._start.value), ("stop", self._stop.value)):
            hx, hy = self._handle_pos(which)
            active = self._drag == which or (self._hover == which)
            if self._editable:
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(qc(CRIMSON, 90 if active else 40))
                p.drawEllipse(QPointF(hx, hy), 13 if active else 11, 13 if active else 11)
            p.setPen(QPen(QColor(CRIMSON_HI), 2.2))
            p.setBrush(QColor(BG_DEEP))
            p.drawEllipse(QPointF(hx, hy), 6.5, 6.5)
            # value label pushed outward from the ring
            ang = fx.arc_angle(v / 100.0)
            lx, ly = fx.polar(cx, cy, BR + 26, ang)
            tag = ("▼ " if which == "start" else "■ ") if False else ""
            draw_text(p, QRectF(lx - 22, ly - 8, 44, 16), f"{v:.0f}%", theme.font("mono", 10.5, theme.W_BOLD),
                      TEXT if active else TEXT_DIM, AL_C)

        # centre: percent, status
        vf = theme.font("display", R * 0.56, theme.W_BOLD)
        uf = theme.font("body", R * 0.2, theme.W_SEMI)
        txt = f"{lvl:.0f}"
        fm, um = QFontMetrics(vf), QFontMetrics(uf)
        tw = fm.horizontalAdvance(txt)
        x0 = cx - (tw + um.horizontalAdvance("%") + 3) / 2
        base = cy + (fm.ascent() - fm.descent()) / 2 - R * 0.04
        p.setFont(vf)
        p.setPen(QColor(TEXT))
        p.drawText(QPointF(x0, base), txt)
        p.setFont(uf)
        p.setPen(QColor(TEXT_DIM))
        p.drawText(QPointF(x0 + tw + 3, base - fm.ascent() * 0.42), "%")
        sf = theme.font("mono", 10.5, theme.W_BOLD, 1.4)
        stxt = (self._status or "—").upper()
        scol = {1: GREEN, -1: AMBER, 0: TEXT_DIM}[self._flow]
        if self._flow:
            draw_icon(p, "bolt" if self._flow > 0 else "battery",
                      QRectF(cx - QFontMetrics(sf).horizontalAdvance(stxt) / 2 - 20, base + 12, 14, 14), scol, 1.8)
        draw_text(p, QRectF(0, base + 8, self.width(), 20), stxt, sf, scol, AL_C)


# ═════════════════════════════ KeyboardPreview ═════════════════════════════

_K = lambda label, w=1.0, h=1.0: (label, w, h)   # noqa: E731

_KB_ROWS = [
    # y offset (units), height, keys
    (0.0, 0.72, [_K("Esc")] + [_K(f"F{i}") for i in range(1, 13)] + [_K("Ins"), _K("Del")]),
    (0.95, 1.0, [_K(c) for c in "`1234567890-="] + [_K("⌫", 2.0)]),
    (1.95, 1.0, [_K("Tab", 1.5)] + [_K(c) for c in "QWERTYUIOP[]"] + [_K("\\", 1.5)]),
    (2.95, 1.0, [_K("Caps", 1.75)] + [_K(c) for c in "ASDFGHJKL;'"] + [_K("Enter", 2.25)]),
    (3.95, 1.0, [_K("Shift", 2.25)] + [_K(c) for c in "ZXCVBNM,./"] + [_K("Shift", 2.75)]),
    (4.95, 1.0, [_K("Ctrl", 1.25), _K("Win", 1.25), _K("Alt", 1.25), _K("", 6.25), _K("Alt"), _K("Fn"),
                 _K("◂"), _K("▾"), _K("▸")]),
]
_NUMPAD = [  # (label, col, row, w, h)  rows are relative to the digit row
    ("Num", 0, 0, 1, 1), ("/", 1, 0, 1, 1), ("*", 2, 0, 1, 1), ("−", 3, 0, 1, 1),
    ("7", 0, 1, 1, 1), ("8", 1, 1, 1, 1), ("9", 2, 1, 1, 1), ("+", 3, 1, 1, 2),
    ("4", 0, 2, 1, 1), ("5", 1, 2, 1, 1), ("6", 2, 2, 1, 1),
    ("1", 0, 3, 1, 1), ("2", 1, 3, 1, 1), ("3", 2, 3, 1, 1), ("⏎", 3, 3, 1, 2),
    ("0", 0, 4, 2, 1), (".", 2, 4, 1, 1),
]
_MAIN_UNITS, _GAP_UNITS, _PAD_UNITS = 15.0, 0.55, 4.0


def _kb_keys():
    keys = []
    for y, h, row in _KB_ROWS:
        x = 0.0
        for label, w, _h in row:
            keys.append((label, x, y, w, h))
            x += w
    nx = _MAIN_UNITS + _GAP_UNITS
    for label, c, r, w, h in _NUMPAD:
        keys.append((label, nx + c, 0.95 + r, w, h))
    return keys


_KB_KEYS = _kb_keys()
_KB_W = _MAIN_UNITS + _GAP_UNITS + _PAD_UNITS
_KB_H = 5.95 + 1.0


class KeyboardPreview(QWidget):
    """Single-zone backlit keyboard. `set_level(level, max)` plays a ripple —
    keys at the left change first, the wave travels right."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._from = 0.0
        self._to = 0.0
        self._t = Tween(self, 1.0, 750)
        self.setMinimumHeight(190)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    def level_frac(self):
        return self._to

    def set_level(self, level, max_level=3, animate=True):
        to = fx.clamp(level / float(max(1, max_level)), 0.0, 1.0)
        if abs(to - self._to) < 1e-6 and not self._t.running():
            return
        if animate and self.isVisible():
            self._from = fx.lerp(self._from, self._to, fx.out_cubic(self._t.value)) if self._t.value < 1 else self._to
            self._to = to
            self._t.run_once(750, QEasingCurve.Type.OutCubic)
        else:
            self._from = self._to = to
            self._t.jump(1.0)
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        t = self._t.value
        glob = fx.lerp(self._from, self._to, fx.out_cubic(t))
        # chassis
        unit = min((w - 44) / _KB_W, (h - 44) / _KB_H)
        kw, kh = unit * _KB_W, unit * _KB_H
        ox, oy = (w - kw) / 2, (h - kh) / 2
        plate = QRectF(ox - 14, oy - 12, kw + 28, kh + 24)
        # backlight halo
        hg = QRadialGradient(plate.center(), max(plate.width(), plate.height()) * 0.62)
        hg.setColorAt(0.0, qc(KEY_LIGHT, int(78 * glob)))
        hg.setColorAt(1.0, qc(KEY_LIGHT, 0))
        p.fillRect(self.rect(), QBrush(hg))
        pg = QLinearGradient(0, plate.top(), 0, plate.bottom())
        pg.setColorAt(0.0, QColor("#12151c"))
        pg.setColorAt(1.0, QColor("#0d1016"))
        p.setPen(QPen(mix(HAIR, KEY_LIGHT, glob * 0.35), 1.2))
        p.setBrush(QBrush(pg))
        p.drawRoundedRect(plate, 14, 14)
        gap = unit * 0.09
        f = theme.font("mono", max(8, unit * 0.27), theme.W_SEMI)
        fsm = theme.font("mono", max(7, unit * 0.2), theme.W_SEMI)
        for label, kx, ky, kwid, khei in _KB_KEYS:
            xn = fx.clamp(kx / _KB_W, 0, 1)
            b = fx.lerp(self._from, self._to, fx.ripple(xn, t)) if t < 1.0 else self._to
            r = QRectF(ox + kx * unit + gap / 2, oy + ky * unit + gap / 2, kwid * unit - gap, khei * unit - gap)
            if b > 0.02:
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(qc(KEY_LIGHT, int(34 * b)))
                p.drawRoundedRect(r.adjusted(-2.5, -2.5, 2.5, 2.5), unit * 0.2, unit * 0.2)
            kg = QLinearGradient(0, r.top(), 0, r.bottom())
            kg.setColorAt(0.0, mix("#1d212b", "#3a1c1c", b * 0.9))
            kg.setColorAt(1.0, mix("#161922", "#2a1414", b * 0.9))
            p.setPen(QPen(mix(HAIR_STRONG, KEY_LIGHT, b * 0.75), 1.0))
            p.setBrush(QBrush(kg))
            p.drawRoundedRect(r, unit * 0.16, unit * 0.16)
            if label:
                small = len(label) > 2
                p.setFont(fsm if small else f)
                p.setPen(mix(TEXT_FAINT, "#ffe3dd", b))
                p.drawText(r, AL_C, label)


# ═════════════════════════════ LevelPicker ═════════════════════════════


class LevelPicker(QWidget):
    """Glyph-driven backlight stepper: one tile per level, each showing a
    keycap with that many light rays. Clamped to 0..max_level."""

    levelChosen = pyqtSignal(int)
    NAMES = {0: "Off", 1: "Low", 2: "Medium", 3: "High"}

    def __init__(self, max_level: int = 3, parent=None):
        super().__init__(parent)
        self._max = int(max_level)
        self._level = -1
        self._sel = [Tween(self, 0.0, DUR) for _ in range(8)]
        self._hover = -1
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMinimumHeight(104)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def set_max(self, m):
        self._max = int(fx.clamp(m, 1, 7))
        self.update()

    def set_level(self, level):
        level = int(fx.clamp(level, 0, self._max))
        if level == self._level:
            return
        first = self._level < 0
        self._level = level
        for i in range(self._max + 1):
            if first or not self.isVisible():
                self._sel[i].jump(1.0 if i == level else 0.0)
            else:
                self._sel[i].to(1.0 if i == level else 0.0)

    def _rects(self):
        n = self._max + 1
        gap = 12.0
        tw = (self.width() - gap * (n - 1)) / n
        return [QRectF(i * (tw + gap), 0, tw, self.height()) for i in range(n)]

    def _at(self, pos):
        for i, r in enumerate(self._rects()):
            if r.contains(pos):
                return i
        return -1

    def mouseMoveEvent(self, e):
        i = self._at(e.position())
        if i != self._hover:
            self._hover = i
            self.update()

    def leaveEvent(self, e):
        self._hover = -1
        self.update()

    def mousePressEvent(self, e):
        i = self._at(e.position())
        if i >= 0 and e.button() == Qt.MouseButton.LeftButton:
            self.setFocus(Qt.FocusReason.MouseFocusReason)
            self.levelChosen.emit(i)

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key.Key_Left, Qt.Key.Key_Down):
            self.levelChosen.emit(int(fx.clamp(self._level - 1, 0, self._max)))
        elif e.key() in (Qt.Key.Key_Right, Qt.Key.Key_Up):
            self.levelChosen.emit(int(fx.clamp(self._level + 1, 0, self._max)))
        else:
            super().keyPressEvent(e)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        nf = theme.font("display", 16, theme.W_SEMI, 0.4)
        mf = theme.font("mono", 9.5, theme.W_BOLD, 1.0)
        for i, r in enumerate(self._rects()):
            a = self._sel[i].value
            hv = 1.0 if i == self._hover else 0.0
            rr = r.adjusted(0.5, 0.5, -0.5, -0.5)
            g = QLinearGradient(0, rr.top(), 0, rr.bottom())
            g.setColorAt(0.0, mix(CARD_HOVER, "#2a1618", a * 0.7))
            g.setColorAt(1.0, mix(CARD, "#1a1012", a * 0.7))
            p.setPen(QPen(mix(mix(HAIR, HAIR_STRONG, hv), CRIMSON, a), 1.0 + 0.6 * a))
            p.setBrush(QBrush(g))
            p.drawRoundedRect(rr, 11, 11)
            # glyph: keycap + i rays
            gc = QPointF(rr.center().x(), rr.top() + 44)
            cap = QRectF(gc.x() - 16, gc.y() - 4, 32, 22)
            lit = mix(TEXT_FAINT, KEY_LIGHT, a if i > 0 else 0.0)
            p.setPen(QPen(mix(HAIR_STRONG, lit, 0.9 if i > 0 else 0.0), 1.8))
            p.setBrush(QColor(INSET))
            p.drawRoundedRect(cap, 5, 5)
            p.setPen(QPen(lit if i > 0 else QColor(TEXT_FAINT), 1.6))
            p.drawLine(QPointF(cap.left() + 8, cap.center().y() + 2), QPointF(cap.right() - 8, cap.center().y() + 2))
            if i == 0:
                p.setPen(QPen(qc(TEXT_FAINT, 200), 1.8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
                p.drawLine(QPointF(gc.x() - 6, gc.y() - 16), QPointF(gc.x() + 6, gc.y() - 8))
            for k in range(i):
                ang = math.radians(90 + (k - (i - 1) / 2.0) * 34)
                r1, r2 = 20, 27 + 0
                ax, ay = gc.x() + 0 + r1 * math.cos(ang) * 1.0, gc.y() + 4 - r1 * math.sin(ang)
                bx, by = gc.x() + r2 * math.cos(ang), gc.y() + 4 - r2 * math.sin(ang)
                pen = QPen(mix(TEXT_DIM, KEY_LIGHT, a), 2.2)
                pen.setCapStyle(Qt.PenCapStyle.RoundCap)
                p.setPen(pen)
                p.drawLine(QPointF(ax, ay), QPointF(bx, by))
            name = self.NAMES.get(i, f"Level {i}")
            draw_text(p, QRectF(rr.left(), rr.bottom() - 44, rr.width(), 22), name, nf, mix(TEXT_DIM, "#ffffff", max(a, hv * 0.6)), AL_C)
            draw_text(p, QRectF(rr.left(), rr.bottom() - 24, rr.width(), 14), f"LEVEL {i}", mf,
                      mix(TEXT_FAINT, CRIMSON_HI, a), AL_C)
        if self.hasFocus():
            p.setPen(QPen(qc(CRIMSON_HI, 140), 1.2))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(QRectF(self.rect()).adjusted(-2, -2, 2, 2), 13, 13)


# ═════════════════════════════ BrightnessCurve ═════════════════════════════


class BrightnessCurve(QWidget):
    """Perceived-brightness response (CIE L*, approximate) against the
    backlight setting, with a live marker. Display-only."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._pct = Tween(self, 50.0, DUR)
        self._enabled = True
        self.setMinimumSize(190, 110)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    def set_value(self, pct, animate=True):
        if pct is None:
            self._enabled = False
            self.update()
            return
        self._enabled = True
        if animate and self.isVisible():
            self._pct.to(float(pct))
        else:
            self._pct.jump(float(pct))

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        pl = QRectF(30, 10, self.width() - 44, self.height() - 30)
        mono = theme.font("mono", 9.5, theme.W_REG, 0.3)
        p.setPen(QPen(QColor(HAIR), 1.0))
        p.setBrush(QColor(INSET))
        p.drawRoundedRect(pl, 8, 8)
        p.setPen(QPen(qc(HAIR, 170), 1.0))
        for k in (0.25, 0.5, 0.75):
            p.drawLine(QPointF(pl.left() + k * pl.width(), pl.top()), QPointF(pl.left() + k * pl.width(), pl.bottom()))
            p.drawLine(QPointF(pl.left(), pl.top() + k * pl.height()), QPointF(pl.right(), pl.top() + k * pl.height()))

        def pt(pct):
            return QPointF(pl.left() + pct / 100.0 * pl.width(),
                           pl.bottom() - fx.perceived_brightness(pct) * pl.height())

        path = QPainterPath(pt(0))
        for i in range(1, 101):
            path.lineTo(pt(i))
        cur = self._pct.value if self._enabled else 0
        if self._enabled:
            area = QPainterPath(QPointF(pl.left(), pl.bottom()))
            for i in range(0, int(cur) + 1):
                area.lineTo(pt(i))
            area.lineTo(pt(cur))
            area.lineTo(QPointF(pt(cur).x(), pl.bottom()))
            area.closeSubpath()
            ag = QLinearGradient(0, pl.top(), 0, pl.bottom())
            ag.setColorAt(0.0, qc(AMBER, 70))
            ag.setColorAt(1.0, qc(AMBER, 0))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QBrush(ag))
            p.drawPath(area)
        p.setPen(QPen(QColor(TEXT_FAINT if not self._enabled else STEEL_DIM), 1.8))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(path)
        if self._enabled:
            m = pt(cur)
            p.setPen(QPen(qc(AMBER, 130), 1.0, Qt.PenStyle.DashLine))
            p.drawLine(QPointF(m.x(), m.y()), QPointF(m.x(), pl.bottom()))
            p.drawLine(QPointF(pl.left(), m.y()), QPointF(m.x(), m.y()))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(qc(AMBER, 70))
            p.drawEllipse(m, 8, 8)
            p.setBrush(QColor(AMBER))
            p.drawEllipse(m, 3.6, 3.6)
        draw_text(p, QRectF(0, pl.bottom() - 7, 26, 14), "0", mono, TEXT_FAINT, AL_R)
        draw_text(p, QRectF(0, pl.top() - 7, 26, 14), "L*", mono, TEXT_FAINT, AL_R)
        draw_text(p, QRectF(pl.left() - 10, pl.bottom() + 3, 20, 14), "0", mono, TEXT_FAINT, AL_C)
        draw_text(p, QRectF(pl.right() - 30, pl.bottom() + 3, 40, 14), "100%", mono, TEXT_FAINT, AL_C)


# ═════════════════════════════ SegmentBar ═════════════════════════════


class SegmentBar(QWidget):
    """Segmented horizontal bar (battery health etc.), lit up to `frac`."""

    def __init__(self, segments: int = 24, parent=None):
        super().__init__(parent)
        self._n = segments
        self._f = Tween(self, 0.0, 500)
        self._color = GREEN
        self.setFixedHeight(14)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def set_fraction(self, frac, color=GREEN):
        self._color = color
        self._f.to(fx.clamp(frac, 0, 1))
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        n = self._n
        gap = 3.0
        sw = (self.width() - gap * (n - 1)) / n
        f = self._f.value
        col = QColor(self._color)
        for i in range(n):
            on = (i + 0.5) / n <= f
            r = QRectF(i * (sw + gap), 0, sw, self.height())
            p.setPen(Qt.PenStyle.NoPen)
            if on:
                p.setBrush(qc(col, 50))
                p.drawRoundedRect(r.adjusted(-1, -1, 1, 1), 2.5, 2.5)
            p.setBrush(col if on else QColor(HAIR))
            p.drawRoundedRect(r, 2, 2)
