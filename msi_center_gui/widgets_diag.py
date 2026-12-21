"""Diagnostics widgets — Cockpit edition.

HealthScoreGauge, MetricRing, HorizontalBarChart, DiagCard (collapsible), Modal
with a painted LogView, and PulseDot (now a one-shot StatusLight: it flashes
when its state changes and then rests — nothing loops forever).
"""

from __future__ import annotations

from PyQt6.QtCore import QPointF, QRectF, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QBrush, QColor, QFontMetrics, QGuiApplication, QPainter, QPen, QRadialGradient
from PyQt6.QtWidgets import QHBoxLayout, QSizePolicy, QToolTip, QVBoxLayout, QWidget

from . import fx, theme
from .icons import draw_icon
from .theme import (
    AMBER, BG_DEEP, CRIMSON_HI, GREEN, HAIR, HAIR_STRONG, INSET, RAISED, STEEL_DIM,
    TEXT, TEXT_DIM, TEXT_FAINT, mix, qc,
)
from .widgets import (
    AL_C, AL_L, AL_R, Button, Card, Chip, Label, StatusLight, Tween, draw_text, rounded,
)

QWIDGETSIZE_MAX = 16777215


# ═════════════════════════════ colour rules ═════════════════════════════


def score_color(score) -> str:
    if score is None:
        return TEXT_FAINT
    return GREEN if score >= 75 else AMBER if score >= 50 else CRIMSON_HI


def usage_color(pct) -> str:
    if pct is None:
        return TEXT_FAINT
    return GREEN if pct < 70 else AMBER if pct < 85 else CRIMSON_HI


def _arc(p: QPainter, cx, cy, r, f0, f1):
    a0, a1 = fx.arc_angle(f0), fx.arc_angle(f1)
    p.drawArc(QRectF(cx - r, cy - r, 2 * r, 2 * r), int(round(a0 * 16)), int(round((a1 - a0) * 16)))


# ═════════════════════════════ PulseDot ═════════════════════════════


class PulseDot(StatusLight):
    """Status dot. Kept for API compatibility; flashes once on change."""

    def __init__(self, color: str = TEXT_FAINT, parent=None):
        super().__init__(color, parent)

    def set_color(self, color: str):
        self.set_state(color)


# ═════════════════════════════ HealthScoreGauge ═════════════════════════════


class HealthScoreGauge(QWidget):
    """Big 270° score dial 0..100 with the letter grade under the numerals.
    The arc sweeps from 0 to the score on first data, then tweens."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._score = None
        self._grade = ""
        self._sub = ""
        self._v = Tween(self, 0.0, 900)
        self._first = True
        self.setMinimumSize(170, 150)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    def set_score(self, score, grade: str = "", sub: str = ""):
        self._grade = grade or ""
        self._sub = sub or ""
        if score is None:
            self._score = None
            self._v.to(0.0)
        else:
            self._score = float(score)
            if self._first and self.isVisible():
                self._v.jump(0.0)
            self._first = False
            self._v.to(self._score, 1100)
        self.update()

    def showEvent(self, e):
        super().showEvent(e)
        if self._score is not None and self._v.value < 0.5:
            self._v.to(self._score, 1100)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        cx, cy = w / 2.0, h / 2.0 + 4
        R = max(40.0, min(w - 24.0, h - 20.0) / 2 - 8)
        W = max(9.0, R * 0.14)
        v = self._v.value
        frac = fx.clamp(v / 100.0, 0, 1)
        col = QColor(score_color(self._score if self._score is not None else None))
        if self._score is not None:
            col = QColor(score_color(v if v > 1 else self._score))

        g = QRadialGradient(QPointF(cx, cy), R * 1.25)
        g.setColorAt(0.0, qc(col, 30))
        g.setColorAt(1.0, qc(col, 0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(g))
        p.drawEllipse(QPointF(cx, cy), R * 1.25, R * 1.25)

        trk = QPen(QColor(HAIR), W)
        trk.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(trk)
        _arc(p, cx, cy, R, 0.0, 1.0)
        # grade bands behind the value: <50 / 50-75 / 75+
        band = QPen(Qt.PenStyle.SolidLine)
        band.setWidthF(2.4)
        for f0, f1, c in ((0.0, 0.5, CRIMSON_HI), (0.5, 0.75, AMBER), (0.75, 1.0, GREEN)):
            band.setColor(qc(c, 120))
            p.setPen(band)
            _arc(p, cx, cy, R + W / 2 + 5, f0, f1)
        if self._score is not None and frac > 0.003:
            gl = QPen(qc(col, 50), W + 9)
            gl.setCapStyle(Qt.PenCapStyle.RoundCap)
            p.setPen(gl)
            _arc(p, cx, cy, R, 0.0, frac)
            ar = QPen(col, W)
            ar.setCapStyle(Qt.PenCapStyle.RoundCap)
            p.setPen(ar)
            _arc(p, cx, cy, R, 0.0, frac)

        # ticks
        r1 = R - W / 2 - 5
        for f, major in fx.tick_specs(20, 5):
            ang = fx.arc_angle(f)
            r2 = r1 - (6 if major else 3)
            lit = self._score is not None and f <= frac + 1e-6
            tp = QPen(qc(col, 200) if lit else qc(TEXT_FAINT, 110), 1.6 if major else 1.1)
            tp.setCapStyle(Qt.PenCapStyle.RoundCap)
            p.setPen(tp)
            ax, ay = fx.polar(cx, cy, r1, ang)
            bx, by = fx.polar(cx, cy, r2, ang)
            p.drawLine(QPointF(ax, ay), QPointF(bx, by))

        num = f"{v:.0f}" if self._score is not None else "—"
        vf = theme.font("display", R * 0.70, theme.W_BOLD)
        fm = QFontMetrics(vf)
        draw_text(p, QRectF(cx - R, cy - R * 0.50, 2 * R, fm.height()), num, vf,
                  TEXT if self._score is not None else TEXT_FAINT, AL_C)
        if self._grade:
            gf = theme.font("display", R * 0.30, theme.W_SEMI, 1.5)
            draw_text(p, QRectF(cx - R, cy + R * 0.30, 2 * R, R * 0.4), f"GRADE {self._grade}", gf, col, AL_C)
        lf = theme.font("mono", 10, theme.W_REG)
        draw_text(p, QRectF(cx - R, cy + R * 0.82, 2 * R, 14), self._sub or "HEALTH SCORE", lf, TEXT_FAINT, AL_C)


# ═════════════════════════════ MetricRing ═════════════════════════════


class MetricRing(QWidget):
    """Two concentric rings (outer = first value, inner = second), percentages,
    coloured by usage (green < 70, amber < 85, crimson ≥ 85). Legend lines carry
    the numbers, so colour is never the only signal."""

    def __init__(self, caption: str = "", parent=None):
        super().__init__(parent)
        self._caption = caption
        self._outer = Tween(self, 0.0, 600)
        self._inner = Tween(self, 0.0, 600)
        self._have_outer = False
        self._have_inner = False
        self._center = ""
        self._legend = []
        self.setMinimumSize(150, 170)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    def set_values(self, outer_pct, inner_pct=None, outer_text="", inner_text="", center=""):
        self._center = center
        self._legend = [(outer_pct if outer_text else None, outer_text), (inner_pct, inner_text)]
        self._have_outer = outer_pct is not None
        self._have_inner = inner_pct is not None
        self._outer.to(float(outer_pct or 0.0))
        self._inner.to(float(inner_pct or 0.0))
        self.update()

    def _ring(self, p, rect, value, pen_w, col):
        p.setPen(QPen(QColor(HAIR), pen_w))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawEllipse(rect)
        frac = fx.clamp(value / 100.0, 0.0, 1.0)
        if frac > 0.004:
            span = int(-frac * 360 * 16)
            for wid, a in ((pen_w + 8, 44), (pen_w, 255)):
                pen = QPen(qc(col, a), wid)
                pen.setCapStyle(Qt.PenCapStyle.RoundCap)
                p.setPen(pen)
                p.drawArc(rect, 90 * 16, span)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        side = max(80.0, min(w - 20.0, h - 56.0))
        po, pi = 11.0, 9.0
        outer = QRectF(w / 2 - side / 2 + po / 2 + 4, 4 + po / 2 + 4, side - po - 8, side - po - 8)
        gap = po / 2 + pi / 2 + 5
        inner = outer.adjusted(gap, gap, -gap, -gap)
        ov, iv = self._outer.value, self._inner.value
        self._ring(p, outer, ov, po, QColor(usage_color(ov if self._have_outer else None)))
        if inner.width() > 24:
            if self._have_inner or iv > 0.5:
                self._ring(p, inner, iv, pi, QColor(usage_color(iv)))
            else:
                p.setPen(QPen(qc(HAIR, 120), pi))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawEllipse(inner)
        tgt = inner if inner.width() > 24 else outer
        nf = theme.font("display", max(16, side * 0.19), theme.W_BOLD)
        draw_text(p, tgt, self._center or (f"{ov:.0f}%" if self._have_outer else "—"), nf,
                  TEXT if self._have_outer else TEXT_FAINT, AL_C)

        y = 4 + side + 4
        cf = theme.font("body", 10, theme.W_BOLD, 1.4)
        draw_text(p, QRectF(0, y, w, 15), self._caption.upper(), cf, TEXT_DIM, AL_C)
        lf = theme.font("mono", 11, theme.W_REG)
        fm = QFontMetrics(lf)
        for k, (pct, text) in enumerate(self._legend):
            if not text:
                continue
            col = QColor(usage_color(pct)) if pct is not None else QColor(TEXT_FAINT)
            tw = min(fm.horizontalAdvance(text), w - 30)
            x0 = (w - (tw + 14)) / 2
            ly = y + 16 + k * 16
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(col)
            p.drawEllipse(QPointF(x0 + 4, ly + 8), 3.5, 3.5)
            draw_text(p, QRectF(x0 + 14, ly, tw + 4, 16),
                      fm.elidedText(text, Qt.TextElideMode.ElideRight, int(w - 30)), lf, TEXT_DIM, AL_L)


# ═════════════════════════════ HorizontalBarChart ═════════════════════════════


class HorizontalBarChart(QWidget):
    """Rows of (label, value). Bars grow in with a stagger; hover shows the
    exact value; clicking a row emits `row_clicked(label)`. Values are always
    printed. Neutral steel below `warn`, amber from `warn`, crimson from `bad`."""

    row_clicked = pyqtSignal(str)
    ROW_H = 28
    VALUE_W = 74

    def __init__(self, warn: float = 1.0, bad: float = 2.0, parent=None):
        super().__init__(parent)
        self.warn, self.bad = warn, bad
        self.fmt = fx.fmt_seconds
        self.tip_fmt = lambda v: f"{v * 1000:.0f} ms ({v:.3f} s)"
        self.items = []
        self._grow = Tween(self, 0.0, 900)
        self._hover = -1
        self.setMouseTracking(True)
        self.setMinimumHeight(self.ROW_H + 8)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)

    def set_items(self, items, animate=True):
        """items: [(label, value)], already ranked by the caller."""
        self.items = [(str(a), float(b)) for a, b in items]
        self._hover = -1
        self.setMinimumHeight(max(1, len(self.items)) * self.ROW_H + 8)
        self.updateGeometry()
        if animate and self.isVisible():
            self._grow.jump(0.0)
            self._grow.to(1.0)
        else:
            self._grow.jump(1.0)
        self.update()

    def sizeHint(self):
        from PyQt6.QtCore import QSize
        return QSize(320, max(1, len(self.items)) * self.ROW_H + 8)

    def _color(self, v):
        return CRIMSON_HI if v >= self.bad else AMBER if v >= self.warn else STEEL_DIM

    def _row_at(self, y):
        i = int((y - 4) // self.ROW_H)
        return i if 0 <= i < len(self.items) else -1

    def mouseMoveEvent(self, e):
        i = self._row_at(e.position().y())
        if i != self._hover:
            self._hover = i
            self.setCursor(Qt.CursorShape.PointingHandCursor if i >= 0 else Qt.CursorShape.ArrowCursor)
            if i >= 0:
                QToolTip.showText(e.globalPosition().toPoint(),
                                  f"{self.items[i][0]}\n{self.tip_fmt(self.items[i][1])}\nclick to copy", self)
            else:
                QToolTip.hideText()
            self.update()

    def leaveEvent(self, e):
        self._hover = -1
        self.update()

    def mouseReleaseEvent(self, e):
        i = self._row_at(e.position().y())
        if e.button() == Qt.MouseButton.LeftButton and i >= 0:
            self.row_clicked.emit(self.items[i][0])

    def showEvent(self, e):
        super().showEvent(e)
        if self._grow.value < 0.01 and self.items:
            self._grow.to(1.0)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        if not self.items:
            return
        mx = max([v for _l, v in self.items] + [0.001])
        lf = theme.font("mono", 11, theme.W_REG)
        vf = theme.font("mono", 11, theme.W_BOLD)
        fm = QFontMetrics(lf)
        widest = max([fm.horizontalAdvance(l) for l, _v in self.items] + [60])
        lab_w = int(min(widest + 6, self.width() * 0.40))
        track_x = lab_w + 10
        track_w = max(20.0, self.width() - track_x - self.VALUE_W - 8)
        n = len(self.items)
        for i, (label, val) in enumerate(self.items):
            y = 4 + i * self.ROW_H
            k = fx.out_cubic(fx.clamp((self._grow.value * (n + 2) - i) / 3.0, 0, 1))
            col = QColor(self._color(val))
            hov = i == self._hover
            draw_text(p, QRectF(0, y, lab_w, self.ROW_H),
                      fm.elidedText(label, Qt.TextElideMode.ElideMiddle, lab_w), lf, TEXT if hov else TEXT_DIM, AL_L)
            tr = QRectF(track_x, y + (self.ROW_H - 10) / 2, track_w, 10)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(INSET))
            p.drawRoundedRect(tr, 3, 3)
            bar = QRectF(tr.left(), tr.top(), max(2.0, tr.width() * (val / mx) * k), tr.height())
            if val >= self.warn or hov:
                p.setBrush(qc(col, 56))
                p.drawRoundedRect(bar.adjusted(-2, -2, 2, 2), 4, 4)
            p.setBrush(col)
            p.drawRoundedRect(bar, 3, 3)
            draw_text(p, QRectF(self.width() - self.VALUE_W, y, self.VALUE_W, self.ROW_H), self.fmt(val), vf,
                      TEXT if (hov or val >= self.warn) else TEXT_DIM, AL_R)


# ═════════════════════════════ DiagCard ═════════════════════════════


class _DiagHeader(QWidget):
    clicked = pyqtSignal()

    def __init__(self, title: str, parent=None):
        super().__init__(parent)
        self._open = Tween(self, 0.0, 200)
        self._hover = Tween(self, 0.0, 150)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(24, 0, 0, 0)
        lay.setSpacing(10)
        self.title = Label(title, "caption")
        self.title.setContentsMargins(10, 0, 0, 0)     # room for the card's title tick
        self.chip = Chip("", "neutral")
        self.chip.hide()
        lay.addWidget(self.title)
        lay.addStretch(1)
        lay.addWidget(self.chip)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedHeight(32)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    def set_open(self, on: bool, animate=True):
        if animate and self.isVisible():
            self._open.to(1.0 if on else 0.0)
        else:
            self._open.jump(1.0 if on else 0.0)

    def enterEvent(self, e):
        self._hover.to(1.0)

    def leaveEvent(self, e):
        self._hover.to(0.0)

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key.Key_Space, Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.clicked.emit()
        else:
            super().keyPressEvent(e)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        c = mix(TEXT_DIM, TEXT, self._hover.value)
        p.save()
        p.translate(12, self.height() / 2)
        p.rotate(90 * self._open.value)
        draw_icon(p, "chevron_right", QRectF(-8, -8, 16, 16), c, 1.8)
        p.restore()
        if self.hasFocus():
            p.setPen(QPen(qc(CRIMSON_HI, 150), 1.2))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(QRectF(self.rect()).adjusted(1, 1, -1, -1), 6, 6)


class DiagCard(Card):
    """Collapsible diagnostic card: tick-marked caption header with a summary
    chip and a turning chevron; the body slides open (height tween)."""

    toggled = pyqtSignal(bool)

    def __init__(self, title: str, expanded: bool = True, parent=None):
        super().__init__("", parent, pad=(16, 8, 16, 12))
        self._head = None
        self.head = _DiagHeader(title)
        self.head.clicked.connect(lambda: self.set_expanded(not self._expanded))
        self.title_label = self.head.title
        self.summary = self.head.chip
        self._layout.addWidget(self.head)
        self._body = QWidget()
        self._body_lay = QVBoxLayout(self._body)
        self._body_lay.setContentsMargins(0, 4, 0, 0)
        self._body_lay.setSpacing(8)
        self._layout.addWidget(self._body)
        self._k = Tween(self, 1.0 if expanded else 0.0, 240, on_change=self._apply)
        self._expanded = expanded
        self.head.set_open(expanded, False)
        self._body.setVisible(expanded)

    def body(self) -> QVBoxLayout:          # body of the *collapsible* part
        return self._body_lay

    def insert_header_widget(self, w: QWidget, index: int = 1):
        self.head.layout().insertWidget(index, w)

    def set_summary(self, text: str, kind: str = "neutral"):
        self.summary.set(text, kind)
        self.summary.setVisible(bool(text))
        self.set_glow({"bad": CRIMSON_HI, "warn": AMBER}.get(kind), 0.55)

    def is_expanded(self) -> bool:
        return self._expanded

    def set_expanded(self, on: bool, animate: bool = True):
        if on == self._expanded:
            return
        self._expanded = on
        self.head.set_open(on, animate)
        if on:
            self._body.setVisible(True)
        if animate and self.isVisible():
            self._k.to(1.0 if on else 0.0)
        else:
            self._k.jump(1.0 if on else 0.0)
        self._apply()
        self.toggled.emit(on)

    def _apply(self):
        k = self._k.value
        if k >= 0.999:
            self._body.setMaximumHeight(QWIDGETSIZE_MAX)
            self._body.setVisible(self._expanded)
        elif k <= 0.001 and not self._expanded:
            self._body.setVisible(False)
        else:
            self._body.setVisible(True)
            self._body.setMaximumHeight(int(self._body.sizeHint().height() * k))
        self.update()


# ═════════════════════════════ LogView + Modal ═════════════════════════════


class LogView(QWidget):
    """Painted monospace log viewer: wheel / drag-thumb scrolling, severity
    tinting for journal priorities, no stock text widget."""

    LINE_H = 17

    def __init__(self, parent=None):
        super().__init__(parent)
        self._lines = []
        self._off = 0.0
        self._drag = None
        self.setMinimumSize(420, 220)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    def set_text(self, text: str):
        self._lines = text.splitlines() or [""]
        self._off = max(0.0, self._max_off())   # journal: newest at the bottom
        self.update()

    def text(self) -> str:
        return "\n".join(self._lines)

    def _max_off(self):
        return max(0.0, len(self._lines) * self.LINE_H + 16 - self.height())

    def wheelEvent(self, e):
        self._off = fx.clamp(self._off - e.angleDelta().y() / 120.0 * self.LINE_H * 3, 0, self._max_off())
        self.update()

    def keyPressEvent(self, e):
        page = self.height() - 2 * self.LINE_H
        d = {Qt.Key.Key_Down: self.LINE_H, Qt.Key.Key_Up: -self.LINE_H, Qt.Key.Key_PageDown: page,
             Qt.Key.Key_PageUp: -page}.get(e.key())
        if e.key() == Qt.Key.Key_Home:
            self._off = 0.0
        elif e.key() == Qt.Key.Key_End:
            self._off = self._max_off()
        elif d is not None:
            self._off = fx.clamp(self._off + d, 0, self._max_off())
        else:
            return super().keyPressEvent(e)
        self.update()

    def _thumb(self):
        mo = self._max_off()
        if mo <= 0:
            return None
        h = self.height() - 8
        th = max(28.0, h * self.height() / (self.height() + mo))
        y = 4 + (h - th) * (self._off / mo)
        return QRectF(self.width() - 9, y, 5, th)

    def mousePressEvent(self, e):
        t = self._thumb()
        if t is not None and t.adjusted(-6, 0, 6, 0).contains(e.position()):
            self._drag = (e.position().y(), self._off)

    def mouseMoveEvent(self, e):
        if self._drag is not None:
            h = self.height() - 8
            mo = self._max_off()
            th = max(28.0, h * self.height() / (self.height() + mo))
            dy = e.position().y() - self._drag[0]
            self._off = fx.clamp(self._drag[1] + dy / max(1.0, h - th) * mo, 0, mo)
            self.update()

    def mouseReleaseEvent(self, e):
        self._drag = None

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._off = fx.clamp(self._off, 0, self._max_off())

    @staticmethod
    def _tint(line: str) -> str:
        low = line.lower()
        if any(k in low for k in ("error", "failed", "fatal", "panic", "critical")):
            return CRIMSON_HI
        if any(k in low for k in ("warn", "timeout", "denied")):
            return AMBER
        return TEXT_DIM

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(QPen(QColor(HAIR), 1))
        p.setBrush(QColor(BG_DEEP))
        p.drawRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), 8, 8)
        f = theme.font("mono", 11.5, theme.W_REG)
        p.setFont(f)
        p.setClipRect(QRectF(self.rect()).adjusted(1, 1, -1, -1))
        first = int(self._off // self.LINE_H)
        y = 8 - (self._off - first * self.LINE_H)
        i = first
        while i < len(self._lines) and y < self.height():
            line = self._lines[i]
            p.setPen(QColor(self._tint(line)))
            p.drawText(QRectF(12, y, self.width() - 28, self.LINE_H), AL_L, line)
            y += self.LINE_H
            i += 1
        t = self._thumb()
        if t is not None:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(qc(STEEL_DIM, 150))
            p.drawRoundedRect(t, 2.5, 2.5)


class Modal(QWidget):
    """In-window overlay: scrim, panel with a painted log view, Copy / Close.
    Reusable — `show_modal(text, title)` fades it in, Esc / scrim click / Close
    fades it out. Parented to the host page's window so it covers everything."""

    closed = pyqtSignal()
    copied = pyqtSignal()

    def __init__(self, host: QWidget, title: str = ""):
        super().__init__(host)
        self._host = host
        self._fade = Tween(self, 0.0, 200, on_change=self._on_fade)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._panel = Card("", self, hero=True, pad=(22, 18, 22, 18))
        lay = self._panel.body()
        head = QHBoxLayout()
        self._title = Label(title, "heading")
        head.addWidget(self._title, 1)
        self.copy_btn = Button("Copy", "ghost")
        self.copy_btn.clicked.connect(self._copy)
        self.close_btn = Button("Close", "quiet", "close")
        self.close_btn.clicked.connect(self.close_modal)
        head.addWidget(self.copy_btn)
        head.addWidget(self.close_btn)
        lay.addLayout(head)
        self.view = LogView()
        lay.addWidget(self.view, 1)
        host.installEventFilter(self)
        self.hide()

    def body(self) -> QVBoxLayout:
        return self._panel.body()

    def set_title(self, title: str):
        self._title.setText(title)

    def set_text(self, text: str):
        self.view.set_text(text)

    def _copy(self):
        copy_to_clipboard(self.view.text())
        self.copied.emit()

    def eventFilter(self, obj, ev):
        if obj is self._host and ev.type() == ev.Type.Resize and self.isVisible():
            self._relayout()
        return False

    def _relayout(self):
        self.setGeometry(self._host.rect())
        w = int(min(self.width() - 80, 880))
        h = int(min(self.height() - 80, 560))
        off = int((1.0 - fx.out_cubic(self._fade.value)) * 12)
        self._panel.setGeometry((self.width() - w) // 2, (self.height() - h) // 2 + off, w, h)

    def _on_fade(self):
        if self.isVisible():
            self._relayout()
        self.update()
        if self._fade.value <= 0.001 and self._fade.target <= 0.001:
            self.hide()

    def show_modal(self, text: str = None, title: str = None):
        if title is not None:
            self.set_title(title)
        if text is not None:
            self.set_text(text)
        self.setGeometry(self._host.rect())
        self.raise_()
        self.show()
        self._relayout()
        self.setFocus()
        self._fade.to(1.0)

    def close_modal(self):
        if self.isVisible():
            self._fade.to(0.0, 160)
            QTimer.singleShot(180, self._finish)

    def _finish(self):
        if self._fade.target <= 0.001:
            self.hide()
            self.closed.emit()

    def keyPressEvent(self, e):
        if e.key() == Qt.Key.Key_Escape:
            self.close_modal()
        else:
            super().keyPressEvent(e)

    def mousePressEvent(self, e):
        if not self._panel.geometry().contains(e.position().toPoint()):
            self.close_modal()

    def paintEvent(self, event):
        p = QPainter(self)
        p.fillRect(self.rect(), qc("#04060a", int(190 * self._fade.value)))


def copy_to_clipboard(text: str):
    cb = QGuiApplication.clipboard()
    if cb is not None:
        cb.setText(text)


# ═════════════════════════════ MiniBars + ScanLine ═════════════════════════════


class MiniBars(QWidget):
    """Tiny per-boot bar history: one bar per boot, the latest highlighted,
    a dotted line at the mean. Hover shows the value."""

    def __init__(self, unit: str = " s", parent=None):
        super().__init__(parent)
        self._vals = []
        self._unit = unit
        self._hover = -1
        self._grow = Tween(self, 0.0, 700)
        self.setMouseTracking(True)
        self.setMinimumHeight(64)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def set_values(self, vals):
        self._vals = [float(v) for v in vals]
        self._grow.jump(0.0)
        self._grow.to(1.0)
        self.update()

    def _geom(self):
        n = max(1, len(self._vals))
        gap = 6.0
        bw = max(6.0, (self.width() - gap * (n - 1)) / n)
        return n, gap, bw

    def mouseMoveEvent(self, e):
        n, gap, bw = self._geom()
        i = int(e.position().x() // (bw + gap))
        i = i if 0 <= i < len(self._vals) else -1
        if i != self._hover:
            self._hover = i
            if i >= 0:
                QToolTip.showText(e.globalPosition().toPoint(), f"boot {i + 1 - len(self._vals)}: "
                                  f"{self._vals[i]:.1f}{self._unit}".replace("boot 0:", "latest:"), self)
            self.update()

    def leaveEvent(self, e):
        self._hover = -1
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        if not self._vals:
            return
        n, gap, bw = self._geom()
        mx = max(self._vals) * 1.08
        top, bot = 4.0, self.height() - 4.0
        avg = sum(self._vals) / len(self._vals)
        k = fx.out_cubic(self._grow.value)
        p.setPen(Qt.PenStyle.NoPen)
        for i, v in enumerate(self._vals):
            h = (bot - top) * (v / mx) * k
            x = i * (bw + gap)
            last = i == n - 1
            col = QColor(TEXT if (last or i == self._hover) else HAIR_STRONG)
            if last:
                p.setBrush(qc(col, 40))
                p.drawRoundedRect(QRectF(x - 2, bot - h - 2, bw + 4, h + 4), 4, 4)
            p.setBrush(col)
            p.drawRoundedRect(QRectF(x, bot - h, bw, h), 3, 3)
        ay = bot - (bot - top) * (avg / mx)
        p.setPen(QPen(qc(STEEL_DIM, 150), 1.0, Qt.PenStyle.DotLine))
        p.drawLine(QPointF(0, ay), QPointF(self.width(), ay))


class ScanLine(QWidget):
    """2 px hairline under the page header. While a scan runs, a lit segment
    travels along it (bounded busy state: it only ticks while active)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._on = False
        self._x = 0.0
        self._k = Tween(self, 0.0, 200)
        self.setFixedHeight(2)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def set_active(self, on: bool):
        from .widgets import FrameClock
        if on == self._on:
            return
        self._on = on
        self._k.to(1.0 if on else 0.0)
        clock = FrameClock.instance()
        if on:
            clock.subscribe(self._frame)
        else:
            clock.unsubscribe(self._frame)
        self.update()

    def _frame(self, dt):
        self._x = (self._x + dt * 0.55) % 1.0
        self.update()

    def hideEvent(self, e):
        super().hideEvent(e)
        if self._on:
            self.set_active(False)

    def paintEvent(self, event):
        p = QPainter(self)
        w = self.width()
        p.fillRect(self.rect(), qc(HAIR, 200))
        k = self._k.value
        if k > 0.01:
            seg = max(80.0, w * 0.22)
            x0 = -seg + (w + seg) * self._x
            from PyQt6.QtGui import QLinearGradient
            g = QLinearGradient(x0, 0, x0 + seg, 0)
            g.setColorAt(0.0, qc(CRIMSON_HI, 0))
            g.setColorAt(0.7, qc(CRIMSON_HI, int(255 * k)))
            g.setColorAt(1.0, qc(CRIMSON_HI, 0))
            p.fillRect(self.rect(), QBrush(g))
