"""MSI Center for Linux — Diagnostics widgets (PyQt6 6.4.2).

Separate from widgets.py so the shared module doesn't keep growing.
Visual layer only: every widget takes plain values and emits signals.

HealthScoreGauge   segmented ring + grade label
HorizontalBarChart animated, staggered bars, hover tooltip, clickable rows
MetricRing         dual concentric ring (RAM + swap, or any two percentages)
PulseDot           small dot with a looping pulse (last scan, failed units)
Modal              in-window overlay: scrim, panel, copy/close, Esc to close
"""

import math

from PyQt6.QtCore import (
    Qt, QTimer, QPropertyAnimation, QEasingCurve, QRectF, QPointF, QSize,
    pyqtSignal, pyqtProperty,
)
from PyQt6.QtGui import (
    QColor, QPainter, QPen, QBrush, QFont, QFontMetrics, QRadialGradient,
)
from PyQt6.QtWidgets import (
    QApplication, QFrame, QGraphicsOpacityEffect, QHBoxLayout, QLabel,
    QPlainTextEdit, QSizePolicy, QToolTip, QVBoxLayout, QWidget,
)

from .theme import (
    ACCENT, BORDER, BORDER_STRONG, PANEL_HOVER, TEXT, TEXT_DIM, TEXT_FAINT,
    OK, WARN, BAD,
)
from .widgets import (
    _AnimatedValue, _draw_caption, make_button, qc, set_tracking, AL_C,
)


# ───────────────────────── helpers ─────────────────────────

def score_color(score: float) -> str:
    """Higher is better: green >= 75, amber >= 50, else red."""
    if score >= 75:
        return OK
    if score >= 50:
        return WARN
    return BAD


def usage_color(pct: float) -> str:
    """Lower is better: green < 70, amber < 85, else red."""
    if pct >= 85:
        return BAD
    if pct >= 70:
        return WARN
    return OK


def fmt_seconds(s: float) -> str:
    return f"{s * 1000:.0f} ms" if s < 1.0 else f"{s:.2f} s"


# ───────────────────────── HealthScoreGauge ─────────────────────────

class HealthScoreGauge(_AnimatedValue):
    """Segmented ring (0..100). The grade word is always drawn, so the state
    never depends on colour alone."""

    SEGMENTS = 48
    PEN = 12

    def __init__(self, caption: str = "Health score", parent=None):
        super().__init__(parent, duration=900)
        self.caption = caption
        self.sub = ""
        self.grade_text = ""
        self.score = 0.0
        self.setMinimumSize(170, 176)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    def set_score(self, score: float, grade: str = "", sub: str = ""):
        self.score = float(score)
        self.grade_text = grade
        self.sub = sub
        self._animate_to(self.score)
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        side = max(80.0, min(w - 24.0, h - 48.0))
        top = 6.0
        pw = self.PEN
        rect = QRectF(w / 2 - side / 2 + pw / 2 + 4, top + pw / 2 + 4,
                      side - pw - 8, side - pw - 8)
        c = rect.center()
        col = QColor(score_color(self._display))
        frac = max(0.0, min(1.0, self._display / 100.0))

        # soft glow behind the number
        g = QRadialGradient(c, rect.width() * 0.5)
        g.setColorAt(0.0, qc(col, 38))
        g.setColorAt(1.0, qc(col, 0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(g))
        p.drawEllipse(c, rect.width() * 0.5, rect.width() * 0.5)

        n = self.SEGMENTS
        step = 360.0 / n
        span = step - 2.6
        for i in range(n):
            lit = (i + 0.5) / n <= frac
            pen = QPen(col if lit else QColor(BORDER))
            pen.setWidthF(pw)
            pen.setCapStyle(Qt.PenCapStyle.FlatCap)
            p.setPen(pen)
            start = 90.0 - i * step - 1.3
            p.drawArc(rect, int(start * 16), int(-span * 16))

        vf = QFont(self.font())
        vf.setPixelSize(max(24, int(side * 0.26)))
        vf.setWeight(QFont.Weight.ExtraBold)
        p.setFont(vf)
        p.setPen(QColor(TEXT))
        p.drawText(QRectF(rect.left(), rect.top(), rect.width(), rect.height() * 0.78),
                   AL_C, f"{self._display:.0f}")
        if self.grade_text:
            gf = QFont(self.font())
            gf.setPixelSize(max(11, int(side * 0.085)))
            gf.setWeight(QFont.Weight.Bold)
            gf.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 1.2)
            p.setFont(gf)
            p.setPen(col)
            p.drawText(QRectF(rect.left(), c.y() + side * 0.10, rect.width(), 20),
                       AL_C, self.grade_text.upper())

        _draw_caption(p, w, top + side + 2, self.caption, self.sub, self.font())


# ───────────────────────── HorizontalBarChart ─────────────────────────

class HorizontalBarChart(_AnimatedValue):
    """Rows of (label, seconds). Bars sweep in with a stagger. Hover shows the
    exact value; clicking a row emits `row_clicked(label)`. Values are always
    printed, so colour is never the only signal.

    Colour: green < warn, amber < bad, red >= bad (defaults 1 s / 2 s)."""

    row_clicked = pyqtSignal(str)

    ROW_H = 28
    BAR_H = 10
    VALUE_W = 74

    def __init__(self, warn: float = 1.0, bad: float = 2.0, parent=None):
        super().__init__(parent, duration=800)
        self.warn = warn
        self.bad = bad
        self.fmt = fmt_seconds
        self.tip_fmt = lambda v: f"{v * 1000:.0f} ms ({v:.3f} s)"
        self.items = []
        self.max_value = 1.0
        self._hover = -1
        self.setMouseTracking(True)
        self.setMinimumHeight(self.ROW_H + 8)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)

    def set_items(self, items, animate: bool = True):
        """items: [(label, seconds)], assumed already sorted."""
        self.items = [(str(l), float(v)) for l, v in items]
        self.max_value = max([v for _l, v in self.items] + [0.001])
        self._hover = -1
        self.setMinimumHeight(max(1, len(self.items)) * self.ROW_H + 8)
        self.updateGeometry()
        if animate:
            self._jump_to(0.0)
            self._animate_to(1.0)
        else:
            self._jump_to(1.0)
        self.update()

    def sizeHint(self):
        return QSize(320, max(1, len(self.items)) * self.ROW_H + 8)

    def _color(self, v: float) -> QColor:
        if v >= self.bad:
            return QColor(BAD)
        if v >= self.warn:
            return QColor(WARN)
        return QColor(OK)

    def _label_width(self) -> int:
        fm = QFontMetrics(self.font())
        widest = max([fm.horizontalAdvance(l) for l, _v in self.items] + [60])
        return int(min(widest + 6, self.width() * 0.40))

    def _row_at(self, y: float) -> int:
        i = int((y - 4) // self.ROW_H)
        return i if 0 <= i < len(self.items) else -1

    def mouseMoveEvent(self, e):
        i = self._row_at(e.position().y())
        if i != self._hover:
            self._hover = i
            self.setCursor(Qt.CursorShape.PointingHandCursor if i >= 0
                           else Qt.CursorShape.ArrowCursor)
            self.update()
        if i >= 0:
            label, v = self.items[i]
            QToolTip.showText(e.globalPosition().toPoint(),
                              f"{label}\n{self.tip_fmt(v)}", self)
        else:
            QToolTip.hideText()
        super().mouseMoveEvent(e)

    def leaveEvent(self, e):
        self._hover = -1
        self.unsetCursor()
        self.update()
        super().leaveEvent(e)

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            i = self._row_at(e.position().y())
            if i >= 0:
                self.row_clicked.emit(self.items[i][0])
        super().mouseReleaseEvent(e)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w = self.width()
        if not self.items:
            p.setPen(QColor(TEXT_FAINT))
            p.drawText(QRectF(0, 0, w, self.height()), AL_C, "no data")
            return
        lw = self._label_width()
        bar_x = lw + 14.0
        bar_w = max(20.0, w - bar_x - self.VALUE_W - 8)
        n = len(self.items)
        stagger = 0.4 / n
        fm = QFontMetrics(self.font())
        vf = QFont(self.font())
        vf.setWeight(QFont.Weight.Bold)
        for i, (label, v) in enumerate(self.items):
            y = 4 + i * self.ROW_H
            if i == self._hover:
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor(PANEL_HOVER))
                p.drawRoundedRect(QRectF(0, y, w, self.ROW_H), 7, 7)
            p.setFont(self.font())
            p.setPen(QColor(TEXT if i == self._hover else TEXT_DIM))
            p.drawText(QRectF(8, y, lw, self.ROW_H), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                       fm.elidedText(label, Qt.TextElideMode.ElideRight, lw))
            cy = y + self.ROW_H / 2
            track = QRectF(bar_x, cy - self.BAR_H / 2, bar_w, self.BAR_H)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(BORDER))
            p.drawRoundedRect(track, 5, 5)
            local = max(0.0, min(1.0, (self._display - i * stagger) / 0.6))
            if v > 0 and local > 0:
                fw = max(4.0, bar_w * (v / self.max_value) * local)
                col = self._color(v)
                p.setBrush(qc(col, 55))
                p.drawRoundedRect(QRectF(track.left() - 1, track.top() - 2, fw + 2, track.height() + 4), 6, 6)
                p.setBrush(col)
                p.drawRoundedRect(QRectF(track.left(), track.top(), fw, track.height()), 5, 5)
            p.setFont(vf)
            p.setPen(QColor(TEXT))
            p.drawText(QRectF(w - self.VALUE_W - 6, y, self.VALUE_W, self.ROW_H),
                       Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight,
                       self.fmt(v))


# ───────────────────────── MetricRing ─────────────────────────

class MetricRing(_AnimatedValue):
    """Two concentric rings (outer = first value, inner = second), percentages.
    Colour: green < 70, amber < 85, red >= 85. Legend lines carry the numbers."""

    PEN_OUT = 11
    PEN_IN = 9

    def __init__(self, caption: str = "", parent=None):
        super().__init__(parent, duration=600)
        self.caption = caption
        self.center_text = ""
        self.legend = []                 # [(pct_or_None, text)]
        self._inner = 0.0
        self._inner_target = 0.0
        self._has_inner = False
        self._anim_in = QPropertyAnimation(self, b"innerValue", self)
        self._anim_in.setDuration(600)
        self._anim_in.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.setMinimumSize(150, 170)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    def _get_inner(self):
        return self._inner

    def _set_inner(self, v):
        self._inner = float(v)
        self.update()

    innerValue = pyqtProperty(float, _get_inner, _set_inner)

    def set_values(self, outer_pct, inner_pct=None, outer_text="", inner_text="", center=""):
        self.center_text = center
        self.legend = [(outer_pct, outer_text), (inner_pct, inner_text)]
        self._animate_to(float(outer_pct or 0.0))
        self._has_inner = inner_pct is not None
        target = float(inner_pct or 0.0)
        if abs(target - self._inner_target) > 0.01 or abs(target - self._inner) > 0.05:
            self._inner_target = target
            self._anim_in.stop()
            self._anim_in.setStartValue(self._inner)
            self._anim_in.setEndValue(target)
            self._anim_in.start()
        self.update()

    def _ring(self, p, rect, value, pen_w, col):
        track = QPen(QColor(BORDER))
        track.setWidthF(pen_w)
        p.setPen(track)
        p.drawEllipse(rect)
        frac = max(0.0, min(1.0, value / 100.0))
        if frac > 0:
            span = int(-frac * 360 * 16)
            glow = QPen(qc(col, 40))
            glow.setWidthF(pen_w + 8)
            glow.setCapStyle(Qt.PenCapStyle.RoundCap)
            p.setPen(glow)
            p.drawArc(rect, 90 * 16, span)
            arc = QPen(col)
            arc.setWidthF(pen_w)
            arc.setCapStyle(Qt.PenCapStyle.RoundCap)
            p.setPen(arc)
            p.drawArc(rect, 90 * 16, span)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        side = max(80.0, min(w - 20.0, h - 50.0))
        top = 4.0
        po = self.PEN_OUT
        outer = QRectF(w / 2 - side / 2 + po / 2 + 4, top + po / 2 + 4, side - po - 8, side - po - 8)
        gap = po / 2 + self.PEN_IN / 2 + 5
        inner = outer.adjusted(gap, gap, -gap, -gap)

        self._ring(p, outer, self._display, po, QColor(usage_color(self._display)))
        if inner.width() > 24:
            if self._has_inner or self._inner > 0:
                self._ring(p, inner, self._inner, self.PEN_IN, QColor(usage_color(self._inner)))
            else:
                t = QPen(qc(BORDER, 120))
                t.setWidthF(self.PEN_IN)
                p.setPen(t)
                p.drawEllipse(inner)

        vf = QFont(self.font())
        vf.setPixelSize(max(16, int(side * 0.17)))
        vf.setWeight(QFont.Weight.ExtraBold)
        p.setFont(vf)
        p.setPen(QColor(TEXT))
        p.drawText(inner if inner.width() > 24 else outer, AL_C,
                   self.center_text or f"{self._display:.0f}%")

        # legend: one line per ring (dot + text), caption above
        y = top + side + 2
        cf = QFont(self.font())
        cf.setPixelSize(11)
        cf.setWeight(QFont.Weight.Bold)
        cf.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 1.3)
        p.setFont(cf)
        p.setPen(QColor(TEXT_DIM))
        p.drawText(QRectF(0, y, w, 15), Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignVCenter,
                   self.caption.upper())
        lf = QFont(self.font())
        lf.setPixelSize(12)
        p.setFont(lf)
        fm = QFontMetrics(lf)
        for k, (pct, text) in enumerate(self.legend):
            if not text:
                continue
            col = QColor(usage_color(pct)) if pct is not None else QColor(TEXT_FAINT)
            tw = fm.horizontalAdvance(text)
            x0 = (w - (tw + 14)) / 2
            ly = y + 16 + k * 15
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(col)
            p.drawEllipse(QPointF(x0 + 4, ly + 7.5), 3.5, 3.5)
            p.setPen(QColor(TEXT_DIM))
            p.drawText(QRectF(x0 + 14, ly, tw + 4, 15), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, text)


# ───────────────────────── PulseDot ─────────────────────────

class PulseDot(QWidget):
    """Status dot with a slow expanding ring. Only animates while visible."""

    def __init__(self, color: str = OK, period_ms: int = 2000, pulsing: bool = True, parent=None):
        super().__init__(parent)
        self._color = QColor(color)
        self._phase = 0.0
        self._pulsing = pulsing
        self.setFixedSize(18, 18)
        self._anim = QPropertyAnimation(self, b"phase", self)
        self._anim.setDuration(period_ms)
        self._anim.setStartValue(0.0)
        self._anim.setEndValue(1.0)
        self._anim.setLoopCount(-1)
        self._anim.setEasingCurve(QEasingCurve.Type.OutQuad)

    def _get_phase(self):
        return self._phase

    def _set_phase(self, v):
        self._phase = float(v)
        self.update()

    phase = pyqtProperty(float, _get_phase, _set_phase)

    def set_state(self, color: str, pulsing: bool = True):
        self._color = QColor(color)
        self._pulsing = pulsing
        self._sync()
        self.update()

    def _sync(self):
        run = self._pulsing and self.isVisible()
        if run and self._anim.state() != QPropertyAnimation.State.Running:
            self._anim.start()
        elif not run:
            self._anim.stop()
            self._phase = 0.0

    def showEvent(self, e):
        super().showEvent(e)
        self._sync()

    def hideEvent(self, e):
        super().hideEvent(e)
        self._sync()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        c = QPointF(9, 9)
        if self._pulsing:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(qc(self._color, int(110 * (1.0 - self._phase))))
            r = 4 + 5 * self._phase
            p.drawEllipse(c, r, r)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(self._color)
        p.drawEllipse(c, 4, 4)


# ───────────────────────── Modal ─────────────────────────

class Modal(QWidget):
    """Overlay inside `host` (usually a Page): dim scrim + centred card.
    Click the scrim or press Esc to close. `output` is a read-only monospace
    view; `body()` returns the panel layout if you need extra widgets.

    No blur: QGraphicsBlurEffect on the page would re-render every animated
    gauge through an offscreen buffer on each frame."""

    closed = pyqtSignal()
    copied = pyqtSignal()

    def __init__(self, host: QWidget, title: str = ""):
        super().__init__(host)
        self._host = host
        self._closing = False
        self._anim = None
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        host.installEventFilter(self)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.panel = QFrame()
        self.panel.setObjectName("card")
        pl = QVBoxLayout(self.panel)
        pl.setContentsMargins(18, 16, 18, 16)
        pl.setSpacing(10)
        self._panel_layout = pl

        head = QHBoxLayout()
        self.title_label = QLabel(title.upper())
        self.title_label.setObjectName("cardTitle")
        set_tracking(self.title_label, 1.5)
        head.addWidget(self.title_label)
        head.addStretch(1)
        self.status_label = QLabel("")
        self.status_label.setObjectName("subLabel")
        head.addWidget(self.status_label)
        pl.addLayout(head)

        self.output = QPlainTextEdit()
        self.output.setReadOnly(True)
        pl.addWidget(self.output, 1)

        foot = QHBoxLayout()
        foot.addStretch(1)
        self.copy_btn = make_button("Copy")
        self.copy_btn.clicked.connect(self._copy)
        self.close_btn = make_button("Close")
        self.close_btn.clicked.connect(self.close_modal)
        foot.addWidget(self.copy_btn)
        foot.addWidget(self.close_btn)
        pl.addLayout(foot)

        lay.addStretch(1)
        lay.addWidget(self.panel, 0, Qt.AlignmentFlag.AlignHCenter)
        lay.addStretch(1)

        self._status_timer = QTimer(self)
        self._status_timer.setSingleShot(True)
        self._status_timer.timeout.connect(lambda: self.status_label.setText(""))
        self.hide()

    # ── content ──
    def body(self) -> QVBoxLayout:
        return self._panel_layout

    def set_title(self, title: str):
        self.title_label.setText(title.upper())

    def set_text(self, text: str):
        self.output.setPlainText(text)

    def _copy(self):
        QApplication.clipboard().setText(self.output.toPlainText())
        self.status_label.setText("Copied to clipboard")
        self._status_timer.start(2000)
        self.copied.emit()

    # ── layout / events ──
    def _relayout(self):
        r = self._host.rect()
        self.setGeometry(r)
        self.panel.setFixedSize(max(300, min(760, r.width() - 80)),
                                max(240, min(520, r.height() - 80)))

    def eventFilter(self, obj, ev):
        if obj is self._host and ev.type() == ev.Type.Resize and self.isVisible():
            self._relayout()
        return super().eventFilter(obj, ev)

    def paintEvent(self, event):
        p = QPainter(self)
        p.fillRect(self.rect(), qc("#000000", 165))

    def mousePressEvent(self, e):
        if not self.panel.geometry().contains(e.position().toPoint()):
            self.close_modal()
        else:
            super().mousePressEvent(e)

    def keyPressEvent(self, e):
        if e.key() == Qt.Key.Key_Escape:
            self.close_modal()
        else:
            super().keyPressEvent(e)

    # ── show / hide with a short fade ──
    def _fade(self, start: float, end: float, on_done=None):
        if self._anim is not None:
            self._anim.stop()
        fx = QGraphicsOpacityEffect(self)
        fx.setOpacity(start)
        self.setGraphicsEffect(fx)
        anim = QPropertyAnimation(fx, b"opacity", self)
        anim.setDuration(160)
        anim.setStartValue(start)
        anim.setEndValue(end)
        anim.setEasingCurve(QEasingCurve.Type.OutCubic)

        def _finished():
            if self._anim is anim:
                self.setGraphicsEffect(None)   # drop the offscreen buffer
                self._anim = None
            anim.deleteLater()
            if on_done:
                on_done()

        anim.finished.connect(_finished)
        self._anim = anim
        anim.start()

    def show_modal(self, text: str = None, title: str = None):
        if title is not None:
            self.set_title(title)
        if text is not None:
            self.set_text(text)
        self._closing = False
        self._relayout()
        self.raise_()
        self.show()
        self.setFocus()
        self._fade(0.0, 1.0)

    def close_modal(self):
        if self._closing or not self.isVisible():
            return
        self._closing = True

        def _hide():
            self.hide()
            self._closing = False
            self.closed.emit()

        self._fade(1.0, 0.0, _hide)