"""MSI Center for Linux — Cockpit widget kit (PyQt6 6.4+).

Everything a user can see is painted here from design tokens (theme.py) and
stateless effects (fx.py): Card, Chip, Button, Switch, SegmentedControl,
GlowSlider, Stepper, Dropdown, ScrollArea, Toast, ScenarioTile, plus the
threading helpers (Worker) and the Page base class that every page builds on.

Behaviour kept from the previous GUI: Worker/_interpret/Page.async_write,
SegmentedControl.changed (user clicks only) vs set_value (silent), Switch
.clicked vs .setChecked, Page.refresh/shutdown contract.
"""

from __future__ import annotations

import time

from PyQt6.QtCore import (
    QAbstractAnimation, QEasingCurve, QObject, QPoint, QPointF, QRectF, QSize, Qt,
    QThread, QTimer, QVariantAnimation, pyqtSignal,
)
from PyQt6.QtGui import (
    QBrush, QColor, QFontMetrics, QLinearGradient, QPainter,
    QPainterPath, QPen, QPixmap, QRadialGradient,
)
from PyQt6.QtWidgets import (
    QAbstractButton, QFrame, QHBoxLayout, QLabel, QScrollArea, QSizePolicy,
    QVBoxLayout, QWidget,
)

from . import fx, theme
from .icons import draw_icon
from .theme import (
    BG, CARD, CARD_HOVER, CARD_TOP, CRIMSON, CRIMSON_HI, CRIMSON_LO, DUR,
    DUR_FAST, DUR_SLOW, HAIR, HAIR_STRONG, INSET, RAISED, STEEL_DIM, TEXT, TEXT_DIM,
    TEXT_FAINT, mix, qc,
)

AL_C = Qt.AlignmentFlag.AlignCenter
AL_L = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
AL_R = Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
AL_TL = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop


def draw_text(p: QPainter, rect, text, font, color, align=AL_L):
    p.setFont(font)
    p.setPen(QColor(color))
    p.drawText(QRectF(rect), align, text)


def rounded(rect: QRectF, r: float) -> QPainterPath:
    path = QPainterPath()
    path.addRoundedRect(rect, r, r)
    return path


def repolish(w: QWidget):
    w.update()


# ═════════════════════════════ motion primitives ═════════════════════════════


class Tween(QObject):
    """One animated float. `value` is what to paint; `to()` eases there
    (OutCubic, 150–250 ms), `jump()` snaps, `sweep()` does the gauge self-test
    (up to a peak, then settle on the target)."""

    def __init__(self, owner: QObject, value: float = 0.0, duration: int = DUR,
                 on_change=None):
        super().__init__(owner)
        self._v = float(value)
        self._target = float(value)
        self._duration = duration
        self._a = None
        self._cb = on_change if on_change is not None else getattr(owner, "update", None)

    @property
    def value(self) -> float:
        return self._v

    @property
    def target(self) -> float:
        return self._target

    def running(self) -> bool:
        return self._a is not None and self._a.state() == QAbstractAnimation.State.Running

    def _fresh(self, duration: int) -> QVariantAnimation:
        if self._a is not None:
            self._a.stop()
            self._a.deleteLater()
        a = QVariantAnimation(self)
        a.setDuration(int(duration))
        a.setEasingCurve(QEasingCurve(theme.EASE))
        a.valueChanged.connect(self._on_value)
        self._a = a
        return a

    def _on_value(self, v):
        self._v = float(v)
        if self._cb is not None:
            self._cb()

    def to(self, target: float, duration: int = None):
        target = float(target)
        if abs(target - self._target) < 1e-6 and (abs(self._v - target) < 1e-4 or self.running()):
            return
        self._target = target
        a = self._fresh(self._duration if duration is None else duration)
        a.setStartValue(self._v)
        a.setEndValue(target)
        a.start()

    def jump(self, v: float):
        if self._a is not None:
            self._a.stop()
        self._v = self._target = float(v)
        if self._cb is not None:
            self._cb()

    def sweep(self, peak: float, target: float, duration: int = 1100):
        self._target = float(target)
        a = self._fresh(duration)
        a.setKeyValueAt(0.0, self._v)
        a.setKeyValueAt(0.46, float(peak))
        a.setKeyValueAt(1.0, float(target))
        a.start()

    def run_once(self, duration: int = 600, curve=QEasingCurve.Type.InOutCubic):
        """Animate 0 -> 1 once (for one-shot sweeps and glow pulses)."""
        self._target = 1.0
        a = self._fresh(duration)
        a.setEasingCurve(QEasingCurve(curve))
        a.setStartValue(0.0)
        a.setEndValue(1.0)
        a.start()


class FrameClock(QObject):
    """One shared ~30 fps timer for widgets whose motion IS live telemetry
    (fan rotors) or a bounded busy state. It only runs while someone is
    subscribed; widgets subscribe while visible and unsubscribe on hide."""

    _inst = None

    @classmethod
    def instance(cls) -> "FrameClock":
        if cls._inst is None:
            cls._inst = FrameClock()
        return cls._inst

    def __init__(self):
        super().__init__()
        self._subs = []
        self._timer = QTimer(self)
        self._timer.setInterval(33)
        self._timer.timeout.connect(self._tick)
        self._last = time.monotonic()

    def subscribe(self, fn):
        if fn not in self._subs:
            self._subs.append(fn)
        if not self._timer.isActive():
            self._last = time.monotonic()
            self._timer.start()

    def unsubscribe(self, fn):
        if fn in self._subs:
            self._subs.remove(fn)
        if not self._subs:
            self._timer.stop()

    def _tick(self):
        now = time.monotonic()
        dt = min(now - self._last, 0.1)
        self._last = now
        for fn in list(self._subs):
            try:
                fn(dt)
            except RuntimeError:        # widget already deleted on the C++ side
                self.unsubscribe(fn)


# ═════════════════════════════ text ═════════════════════════════

_LABEL_KINDS = {
    #            role,      px,  weight,       tracking, colour,     upper
    "title":   ("display", 30, theme.W_SEMI, 0.3, TEXT, False),
    "heading": ("display", 20, theme.W_SEMI, 0.2, TEXT, False),
    "value":   ("display", 34, theme.W_BOLD, 0.0, TEXT, False),
    "caption": ("body", 10.5, theme.W_BOLD, 1.6, TEXT_DIM, True),
    "body":    ("body", 13, theme.W_REG, 0.0, TEXT, False),
    "strong":  ("body", 13, theme.W_BOLD, 0.0, TEXT, False),
    "sub":     ("body", 12, theme.W_REG, 0.0, TEXT_DIM, False),
    "mono":    ("mono", 12, theme.W_REG, 0.0, TEXT_DIM, False),
    "micro":   ("mono", 10, theme.W_REG, 0.5, TEXT_FAINT, True),
}


class Label(QLabel):
    """Token-styled text. kind: title | heading | value | caption | body |
    strong | sub | mono | micro."""

    def __init__(self, text: str = "", kind: str = "body", color: str = None,
                 wrap: bool = False, align=None, parent=None):
        super().__init__(parent)
        role, px, weight, tracking, col, upper = _LABEL_KINDS[kind]
        self._upper = upper
        self.setFont(theme.font(role, px, weight, tracking))
        self.set_color(color or col)
        self.setWordWrap(wrap)
        if align is not None:
            self.setAlignment(align)
        self.setText(text)

    def setText(self, text):
        super().setText(str(text).upper() if self._upper else str(text))

    def set_color(self, color):
        pal = self.palette()
        pal.setColor(self.foregroundRole(), QColor(color))
        self.setPalette(pal)


# ═════════════════════════════ containers ═════════════════════════════


class Card(QFrame):
    """Gunmetal panel: top-lit gradient, hairline border, tick-marked title.
    `set_glow(colour)` washes the border + inner edge in a status colour
    (tweened); `hero=True` adds HUD corner brackets."""

    def __init__(self, title: str = "", parent=None, hero: bool = False,
                 pad=(18, 14, 18, 16)):
        super().__init__(parent)
        self._hero = hero
        self._glow = Tween(self, 0.0, DUR_SLOW)
        self._glow_color = QColor(CRIMSON)
        self._dim_tick = True
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(*pad)
        self._layout.setSpacing(10)
        self.title_label = None
        self._head = None
        if title:
            self._head = QHBoxLayout()
            self._head.setSpacing(8)
            self.title_label = Label(title, "caption")
            self.title_label.setContentsMargins(10, 0, 0, 0)
            self._head.addWidget(self.title_label)
            self._head.addStretch(1)
            self._layout.addLayout(self._head)

    def body(self) -> QVBoxLayout:
        return self._layout

    def add_header_widget(self, w: QWidget):
        if self._head is not None:
            self._head.addWidget(w)

    def set_glow(self, color=None, strength: float = 1.0):
        """Status glow on the border; color=None fades it out."""
        if color is None:
            self._glow.to(0.0)
            return
        self._glow_color = QColor(color)
        self._glow.to(strength)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        path = rounded(r, theme.RADIUS_CARD)
        g = QLinearGradient(0, r.top(), 0, r.bottom())
        g.setColorAt(0.0, QColor(CARD_TOP))
        g.setColorAt(1.0, QColor(CARD))
        p.fillPath(path, QBrush(g))
        k = self._glow.value
        if k > 0.01:
            # inner wash from the top edge + stronger border in the status colour
            wash = QLinearGradient(0, r.top(), 0, r.top() + r.height() * 0.7)
            wash.setColorAt(0.0, qc(self._glow_color, int(34 * k)))
            wash.setColorAt(1.0, qc(self._glow_color, 0))
            p.fillPath(path, QBrush(wash))
            halo = QPen(qc(self._glow_color, int(40 * k)), 3.0)
            p.setPen(halo)
            p.drawPath(rounded(r.adjusted(1.5, 1.5, -1.5, -1.5), theme.RADIUS_CARD - 1.5))
        border = mix(HAIR_STRONG if self._hero else HAIR, self._glow_color, 0.75 * k)
        p.setPen(QPen(border, 1.0))
        p.drawPath(path)
        # top-edge highlight
        p.setPen(QPen(qc("#ffffff", 14), 1.0))
        p.drawLine(QPointF(r.left() + 14, r.top() + 1), QPointF(r.right() - 14, r.top() + 1))
        if self.title_label is not None and self.title_label.isVisible():
            tp0 = self.title_label.mapTo(self, QPoint(0, 0))
            tick = QRectF(tp0.x() + 1, tp0.y() + self.title_label.height() / 2 - 5, 2.5, 10)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(mix(HAIR_STRONG, self._glow_color, k) if k > 0.01 else QColor(HAIR_STRONG))
            p.drawRoundedRect(tick, 1.2, 1.2)
        if self._hero:
            p.setPen(QPen(QColor(HAIR_STRONG), 1.2))
            L, o = 9.0, 5.0
            for sx, sy in ((1, 1), (-1, 1), (1, -1), (-1, -1)):
                cx = r.left() + o if sx > 0 else r.right() - o
                cy = r.top() + o if sy > 0 else r.bottom() - o
                p.drawLine(QPointF(cx, cy), QPointF(cx + sx * L, cy))
                p.drawLine(QPointF(cx, cy), QPointF(cx, cy + sy * L))


class PageHeader(QWidget):
    """Display-type title + subtitle, with a slot on the right for chips."""

    def __init__(self, title: str, subtitle: str = "", parent=None):
        super().__init__(parent)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(10)
        col = QVBoxLayout()
        col.setSpacing(0)
        self.title = Label(title, "title")
        self.subtitle = Label(subtitle, "sub")
        col.addWidget(self.title)
        col.addWidget(self.subtitle)
        lay.addLayout(col, 1)
        self._right = QHBoxLayout()
        self._right.setSpacing(8)
        lay.addLayout(self._right)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def add_right(self, w: QWidget):
        self._right.addWidget(w, 0, Qt.AlignmentFlag.AlignVCenter)


# ═════════════════════════════ chip / status ═════════════════════════════


class Chip(QWidget):
    """Pill readout. kind: neutral | ok | warn | bad | accent | info.
    Changing `kind` fires a one-shot halo (glow pulse on state change)."""

    M = 3

    def __init__(self, text: str = "", kind: str = "neutral", dot: bool = False, parent=None):
        super().__init__(parent)
        self._text = text
        self._kind = kind
        self._dot = dot
        self._pulse = Tween(self, 0.0, 520)
        self._font = theme.font("body", 11, theme.W_SEMI, 0.3)
        self.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)

    # API
    def set(self, text: str = None, kind: str = None, dot: bool = None):
        changed_kind = kind is not None and kind != self._kind
        if text is not None:
            self._text = text
        if kind is not None:
            self._kind = kind
        if dot is not None:
            self._dot = dot
        self.updateGeometry()
        if changed_kind and self.isVisible():
            self._pulse.run_once(520, QEasingCurve.Type.OutCubic)
        self.update()

    def setText(self, text: str):
        self.set(text=text)

    def text(self) -> str:
        return self._text

    def kind(self) -> str:
        return self._kind

    def setStyleSheet(self, css):          # legacy no-op: chips are token-painted
        pass

    def sizeHint(self) -> QSize:
        w = QFontMetrics(self._font).horizontalAdvance(self._text) + 22 + (12 if self._dot else 0)
        return QSize(w + 2 * self.M, 22 + 2 * self.M)

    def minimumSizeHint(self) -> QSize:
        return self.sizeHint()

    def _colors(self):
        k = self._kind
        if k == "neutral":
            return QColor(TEXT), QColor(HAIR_STRONG), QColor(INSET), QColor(TEXT_DIM)
        if k == "accent":
            return QColor("#ffffff"), QColor(CRIMSON), qc(CRIMSON, 70), QColor(CRIMSON_HI)
        base = QColor(theme.state_color(k))
        return base, qc(base, 150), qc(base, 26), base

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        txt, border, fill, accent = self._colors()
        r = QRectF(self.rect()).adjusted(self.M, self.M, -self.M, -self.M)
        pk = self._pulse.value
        if self._pulse.running() or 0.0 < pk < 1.0:
            env = fx.pulse(pk)
            grow = 1.0 + 4.0 * pk
            p.setPen(QPen(qc(accent, int(150 * env)), 1.5))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(r.adjusted(-grow, -grow, grow, grow), r.height() / 2 + grow,
                              r.height() / 2 + grow)
        p.setPen(QPen(border, 1.0))
        p.setBrush(fill)
        p.drawRoundedRect(r, r.height() / 2, r.height() / 2)
        x = r.left() + 11
        if self._dot:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(accent)
            p.drawEllipse(QPointF(x + 2.5, r.center().y()), 2.8, 2.8)
            x += 12
        draw_text(p, QRectF(x, r.top(), r.right() - x - 8, r.height()), self._text, self._font, txt, AL_L)


class StatusLight(QWidget):
    """Small status dot; `set_state(colour)` plays one expanding ring when the
    state changes. Never loops."""

    def __init__(self, color: str = TEXT_FAINT, parent=None):
        super().__init__(parent)
        self._color = QColor(color)
        self._ring = Tween(self, 0.0, 700)
        self.setFixedSize(18, 18)

    def set_state(self, color: str, flash: bool = True):
        c = QColor(color)
        if c != self._color:
            self._color = c
            if flash and self.isVisible():
                self._ring.run_once(700, QEasingCurve.Type.OutCubic)
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        c = QPointF(9, 9)
        t = self._ring.value
        if 0.0 < t < 1.0:
            p.setPen(QPen(qc(self._color, int(160 * (1 - t))), 1.4))
            p.setBrush(Qt.BrushStyle.NoBrush)
            r = 4 + 5 * t
            p.drawEllipse(c, r, r)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(qc(self._color, 50))
        p.drawEllipse(c, 6.5, 6.5)
        p.setBrush(self._color)
        p.drawEllipse(c, 3.6, 3.6)


# ═════════════════════════════ buttons + switches ═════════════════════════════


class Button(QAbstractButton):
    """kind: ghost | primary | quiet."""

    def __init__(self, text: str = "", kind: str = "ghost", icon: str = None, parent=None):
        super().__init__(parent)
        self.setText(text)
        self._kind = kind
        self._icon = icon
        self._hover = Tween(self, 0.0, DUR_FAST)
        self._press = Tween(self, 0.0, 90)
        self._font = theme.font("body", 12.5, theme.W_SEMI, 0.2)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)

    def sizeHint(self) -> QSize:
        w = QFontMetrics(self._font).horizontalAdvance(self.text()) + 32
        if self._icon:
            w += 22
        return QSize(max(w, 64), 34)

    def minimumSizeHint(self) -> QSize:
        return self.sizeHint()

    def enterEvent(self, e):
        self._hover.to(1.0)
        super().enterEvent(e)

    def leaveEvent(self, e):
        self._hover.to(0.0)
        self._press.to(0.0)
        super().leaveEvent(e)

    def mousePressEvent(self, e):
        self._press.to(1.0)
        super().mousePressEvent(e)

    def mouseReleaseEvent(self, e):
        self._press.to(0.0)
        super().mouseReleaseEvent(e)

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.click()
        else:
            super().keyPressEvent(e)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        h, pr = self._hover.value, self._press.value
        en = self.isEnabled()
        r = QRectF(self.rect()).adjusted(1.5, 1.5, -1.5, -1.5)
        r.translate(0, pr * 0.8)
        rad = theme.RADIUS_CTRL
        if not en:
            p.setOpacity(0.42)
        if self._kind == "primary":
            if h > 0.01 and en:
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(qc(CRIMSON, int(60 * h)))
                p.drawRoundedRect(r.adjusted(-2, -2, 2, 2), rad + 2, rad + 2)
            g = QLinearGradient(0, r.top(), 0, r.bottom())
            g.setColorAt(0.0, mix(CRIMSON_HI, CRIMSON, 0.4 - 0.4 * h))
            g.setColorAt(1.0, mix(CRIMSON, CRIMSON_LO, 0.5 - 0.3 * h))
            p.setPen(QPen(mix(CRIMSON, CRIMSON_HI, h), 1.0))
            p.setBrush(QBrush(g))
            txt = QColor("#ffffff")
        else:
            quiet = self._kind == "quiet"
            fill = mix(INSET if quiet else CARD_HOVER, RAISED, h)
            p.setPen(QPen(mix(HAIR if quiet else HAIR_STRONG, TEXT_DIM, h * 0.7), 1.0))
            p.setBrush(fill)
            txt = mix(TEXT_DIM, TEXT, 0.5 + 0.5 * h)
        p.drawRoundedRect(r, rad, rad)
        if self.hasFocus() and en:
            p.setPen(QPen(qc(CRIMSON_HI, 190), 1.4))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(r.adjusted(-2.5, -2.5, 2.5, 2.5), rad + 2.5, rad + 2.5)
        x = r.left()
        if self._icon:
            draw_icon(p, self._icon, QRectF(r.left() + 12, r.center().y() - 7.5, 15, 15), txt, 1.8)
            x += 20
        draw_text(p, QRectF(x, r.top(), r.right() - x, r.height()), self.text(), self._font, txt, AL_C)


class Switch(QAbstractButton):
    """Toggle switch (ToggleSwitch). `.clicked(bool)` = user, `.setChecked` =
    silent from code. Any state change plays a single glow pulse."""

    TW, TH = 44, 24

    def __init__(self, text: str = "", parent=None):
        super().__init__(parent)
        self.setText(text)
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setSizePolicy(QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed)
        self._knob = Tween(self, 0.0, DUR_FAST)
        self._hover = Tween(self, 0.0, DUR_FAST)
        self._pulse = Tween(self, 0.0, 520)
        self._font = theme.font("body", 13, theme.W_MED)
        self.toggled.connect(self._on_toggled)

    def _on_toggled(self, checked):
        if not self.isVisible():
            self._knob.jump(1.0 if checked else 0.0)
            return
        self._knob.to(1.0 if checked else 0.0)
        self._pulse.run_once(520, QEasingCurve.Type.OutCubic)

    def sizeHint(self) -> QSize:
        w = self.TW + 10
        if self.text():
            w += 12 + QFontMetrics(self._font).horizontalAdvance(self.text())
        return QSize(w, 32)

    def minimumSizeHint(self) -> QSize:
        return self.sizeHint()

    def showEvent(self, e):
        super().showEvent(e)
        self._knob.jump(1.0 if self.isChecked() else 0.0)

    def enterEvent(self, e):
        self._hover.to(1.0)
        super().enterEvent(e)

    def leaveEvent(self, e):
        self._hover.to(0.0)
        super().leaveEvent(e)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        k, h = self._knob.value, self._hover.value
        en = self.isEnabled()
        if not en:
            p.setOpacity(0.42)
        tr = QRectF(5, (self.height() - self.TH) / 2, self.TW, self.TH)
        rad = self.TH / 2
        pk = self._pulse.value
        if 0.0 < pk < 1.0:
            env = fx.pulse(pk)
            grow = 2 + 7 * pk
            p.setPen(QPen(qc(CRIMSON_HI if self.isChecked() else TEXT_DIM, int(170 * env)), 1.5))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(tr.adjusted(-grow, -grow, grow, grow), rad + grow, rad + grow)
        if k > 0.02:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(qc(CRIMSON, int(64 * k)))
            p.drawRoundedRect(tr.adjusted(-3, -3, 3, 3), rad + 3, rad + 3)
        g = QLinearGradient(0, tr.top(), 0, tr.bottom())
        g.setColorAt(0.0, mix(INSET, CRIMSON_HI, k))
        g.setColorAt(1.0, mix(INSET, CRIMSON, k))
        p.setPen(QPen(mix(mix(HAIR_STRONG, TEXT_FAINT, h), CRIMSON_HI, k), 1.0))
        p.setBrush(QBrush(g))
        p.drawRoundedRect(tr, rad, rad)
        kr = (self.TH - 8) / 2
        kx = tr.left() + 4 + kr + k * (self.TW - self.TH)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(qc("#000000", 70))
        p.drawEllipse(QPointF(kx, tr.center().y() + 1.2), kr, kr)
        p.setBrush(mix(TEXT_DIM, "#ffffff", k))
        p.drawEllipse(QPointF(kx, tr.center().y()), kr, kr)
        if self.hasFocus() and en:
            p.setPen(QPen(qc(CRIMSON_HI, 200), 1.4))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(tr.adjusted(-4, -4, 4, 4), rad + 4, rad + 4)
        if self.text():
            x = tr.right() + 12
            draw_text(p, QRectF(x, 0, self.width() - x, self.height()), self.text(), self._font,
                      TEXT if en else TEXT_DIM, AL_L)


ToggleSwitch = Switch


class SegmentedControl(QWidget):
    """Exclusive options with a sliding plate. items: [(key, label), …].
    `changed(key)` fires on user input only; `set_value(key)` is silent and
    safe to call from refresh()."""

    changed = pyqtSignal(object)

    def __init__(self, items, parent=None):
        super().__init__(parent)
        self._items = list(items)
        self._font = theme.font("body", 12.5, theme.W_SEMI, 0.3)
        self._index = -1
        self._plate = Tween(self, 0.0, DUR)       # fractional index of the plate
        self._plate_a = Tween(self, 0.0, DUR)     # plate opacity (0 when nothing selected)
        self._hover = -1
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)

    # ── geometry ──
    def _widths(self):
        fm = QFontMetrics(self._font)
        return [fm.horizontalAdvance(lbl) + 36 for _k, lbl in self._items]

    def _rects(self):
        x = 4.0
        out = []
        for w in self._widths():
            out.append(QRectF(x, 4, w, self.height() - 8))
            x += w
        return out

    def sizeHint(self) -> QSize:
        return QSize(int(sum(self._widths()) + 8), 40)

    def minimumSizeHint(self) -> QSize:
        return self.sizeHint()

    # ── API ──
    def set_value(self, key):
        idx = next((i for i, (k, _l) in enumerate(self._items) if k == key), -1)
        if idx == self._index:
            return
        first = self._index < 0 and self._plate_a.value == 0.0
        self._index = idx
        if idx < 0:
            self._plate_a.to(0.0)
        else:
            self._plate_a.to(1.0)
            if first or not self.isVisible():
                self._plate.jump(idx)
            else:
                self._plate.to(idx)
        self.update()

    def value(self):
        return self._items[self._index][0] if self._index >= 0 else None

    def _choose(self, idx):
        if not (0 <= idx < len(self._items)) or idx == self._index:
            return
        self.set_value(self._items[idx][0])
        self.changed.emit(self._items[idx][0])

    # ── events ──
    def _hit(self, pos):
        for i, r in enumerate(self._rects()):
            if r.adjusted(0, -4, 0, 4).contains(pos):
                return i
        return -1

    def mouseMoveEvent(self, e):
        i = self._hit(e.position())
        if i != self._hover:
            self._hover = i
            self.update()

    def leaveEvent(self, e):
        self._hover = -1
        self.update()

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton and self.isEnabled():
            self._choose(self._hit(e.position()))
            self.setFocus(Qt.FocusReason.MouseFocusReason)

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key.Key_Left, Qt.Key.Key_Up):
            self._choose(max(0, self._index - 1))
        elif e.key() in (Qt.Key.Key_Right, Qt.Key.Key_Down):
            self._choose(min(len(self._items) - 1, self._index + 1))
        else:
            super().keyPressEvent(e)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        if not self.isEnabled():
            p.setOpacity(0.45)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        p.setPen(QPen(QColor(HAIR), 1.0))
        p.setBrush(QColor(INSET))
        p.drawRoundedRect(r, 10, 10)
        rects = self._rects()
        if not rects:
            return
        # sliding plate
        a = self._plate_a.value
        if a > 0.01:
            f = fx.clamp(self._plate.value, 0, len(rects) - 1)
            i0 = int(f)
            i1 = min(i0 + 1, len(rects) - 1)
            t = f - i0
            x = fx.lerp(rects[i0].left(), rects[i1].left(), t)
            w = fx.lerp(rects[i0].width(), rects[i1].width(), t)
            pr = QRectF(x, rects[0].top(), w, rects[0].height())
            g = QLinearGradient(0, pr.top(), 0, pr.bottom())
            g.setColorAt(0.0, qc(RAISED, int(255 * a)))
            g.setColorAt(1.0, qc(CARD_HOVER, int(255 * a)))
            p.setPen(QPen(qc(HAIR_STRONG, int(255 * a)), 1.0))
            p.setBrush(QBrush(g))
            p.drawRoundedRect(pr, 8, 8)
            # crimson underline + glow: the "active" mark
            glow = QRadialGradient(QPointF(pr.center().x(), pr.bottom()), pr.width() * 0.6)
            glow.setColorAt(0.0, qc(CRIMSON, int(70 * a)))
            glow.setColorAt(1.0, qc(CRIMSON, 0))
            p.save()
            p.setClipPath(rounded(pr, 8))
            p.fillRect(pr, QBrush(glow))
            p.restore()
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(qc(CRIMSON_HI, int(255 * a)))
            p.drawRoundedRect(QRectF(pr.left() + 12, pr.bottom() - 3.2, pr.width() - 24, 2.2), 1.1, 1.1)
        for i, (_k, label) in enumerate(self._items):
            rr = rects[i]
            sel_amt = fx.clamp(1.0 - abs(self._plate.value - i), 0.0, 1.0) * self._plate_a.value
            col = mix(TEXT_DIM if i != self._hover else TEXT, "#ffffff", sel_amt)
            draw_text(p, rr, label, self._font, col, AL_C)
        if self.hasFocus():
            p.setPen(QPen(qc(CRIMSON_HI, 150), 1.2))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(r.adjusted(-1, -1, 1, 1), 11, 11)


# ═════════════════════════════ sliders + steppers ═════════════════════════════


class GlowSlider(QWidget):
    """Horizontal slider with crimson fill, glow handle and a live value
    bubble. Same signal contract as QSlider where the pages used it:
    valueChanged(int) while moving, sliderReleased() when the user lets go
    (hardware writes wait for that), isSliderDown(). Keyboard changes commit
    via sliderReleased after a short debounce, which QSlider never did."""

    valueChanged = pyqtSignal(int)
    sliderPressed = pyqtSignal()
    sliderReleased = pyqtSignal()

    PAD = 16

    def __init__(self, minimum: int = 0, maximum: int = 100, value: int = 0, parent=None):
        super().__init__(parent)
        self._min, self._max = int(minimum), int(maximum)
        self._val = int(fx.clamp(value, self._min, self._max))
        self._pos = Tween(self, self._frac(self._val), DUR_FAST)
        self._hover = Tween(self, 0.0, DUR_FAST)
        self._down = False
        self._ticks = []                    # [(value, label)]
        self._fmt = str
        self._bubble_font = theme.font("mono", 11, theme.W_SEMI)
        self._tick_font = theme.font("body", 10.5, theme.W_SEMI, 0.4)
        self._commit = QTimer(self)
        self._commit.setSingleShot(True)
        self._commit.setInterval(350)
        self._commit.timeout.connect(self.sliderReleased.emit)
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self._sync_height()

    # ── QSlider-ish API ──
    def minimum(self):
        return self._min

    def maximum(self):
        return self._max

    def value(self):
        return self._val

    def setMinimum(self, v):
        self.setRange(v, self._max)

    def setMaximum(self, v):
        self.setRange(self._min, v)

    def setRange(self, lo, hi):
        self._min, self._max = int(lo), int(max(hi, lo))
        self._val = int(fx.clamp(self._val, self._min, self._max))
        self._pos.jump(self._frac(self._val))

    def setValue(self, v):
        v = int(fx.clamp(round(v), self._min, self._max))
        if v == self._val:
            return
        self._val = v
        if self._down or not self.isVisible():
            self._pos.jump(self._frac(v))
        else:
            self._pos.to(self._frac(v))
        self.valueChanged.emit(v)
        self.update()

    def isSliderDown(self):
        return self._down

    def setTicks(self, ticks):
        """ticks: [(value, label)] — labelled stops under the track."""
        self._ticks = list(ticks)
        self._sync_height()
        self.update()

    def setFormatter(self, fn):
        self._fmt = fn

    # ── geometry ──
    def _sync_height(self):
        self.setFixedHeight(66 if self._ticks else 52)

    def _frac(self, v):
        return 0.0 if self._max == self._min else (v - self._min) / float(self._max - self._min)

    def _track(self):
        y = 30.0
        return QRectF(self.PAD, y - 3, self.width() - 2 * self.PAD, 6)

    def _value_at(self, x):
        t = self._track()
        f = fx.clamp((x - t.left()) / max(1.0, t.width()), 0.0, 1.0)
        return int(round(self._min + f * (self._max - self._min)))

    # ── events ──
    def enterEvent(self, e):
        self._hover.to(1.0)
        super().enterEvent(e)

    def leaveEvent(self, e):
        if not self._down:
            self._hover.to(0.0)
        super().leaveEvent(e)

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton and self.isEnabled():
            self._commit.stop()
            self._down = True
            self.setFocus(Qt.FocusReason.MouseFocusReason)
            self.sliderPressed.emit()
            self.setValue(self._value_at(e.position().x()))
            self._pos.jump(self._frac(self._val))
            self.update()

    def mouseMoveEvent(self, e):
        if self._down:
            self.setValue(self._value_at(e.position().x()))
            self._pos.jump(self._frac(self._val))

    def mouseReleaseEvent(self, e):
        if self._down and e.button() == Qt.MouseButton.LeftButton:
            self._down = False
            if not self.underMouse():
                self._hover.to(0.0)
            self.update()
            self.sliderReleased.emit()

    def _nudge(self, delta):
        self.setValue(self._val + delta)
        self._commit.start()

    def keyPressEvent(self, e):
        big = max(1, (self._max - self._min) // 10)
        k = e.key()
        if k in (Qt.Key.Key_Left, Qt.Key.Key_Down):
            self._nudge(-1)
        elif k in (Qt.Key.Key_Right, Qt.Key.Key_Up):
            self._nudge(1)
        elif k == Qt.Key.Key_PageDown:
            self._nudge(-big)
        elif k == Qt.Key.Key_PageUp:
            self._nudge(big)
        elif k == Qt.Key.Key_Home:
            self._nudge(self._min - self._val)
        elif k == Qt.Key.Key_End:
            self._nudge(self._max - self._val)
        else:
            super().keyPressEvent(e)

    def wheelEvent(self, e):
        if self.isEnabled():
            self._nudge(1 if e.angleDelta().y() > 0 else -1)
            e.accept()

    # ── paint ──
    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        en = self.isEnabled()
        if not en:
            p.setOpacity(0.45)
        t = self._track()
        h = self._hover.value
        f = self._pos.value
        hx = t.left() + t.width() * f
        cy = t.center().y()
        # ticks first (under the track)
        for v, label in self._ticks:
            tx = t.left() + t.width() * self._frac(v)
            lit = v <= self._val
            p.setPen(QPen(QColor(CRIMSON_HI if lit and en else HAIR_STRONG), 1.4))
            p.drawLine(QPointF(tx, cy + 8), QPointF(tx, cy + 13))
            if label:
                sel = v == self._val
                draw_text(p, QRectF(tx - 36, cy + 16, 72, 16), label, self._tick_font,
                          TEXT if sel else TEXT_FAINT, AL_C)
        p.setPen(QPen(QColor(HAIR), 1.0))
        p.setBrush(QColor(INSET))
        p.drawRoundedRect(t, 3, 3)
        if hx > t.left() + 0.5:
            fill = QRectF(t.left(), t.top(), hx - t.left(), t.height())
            gl = QPen(qc(CRIMSON, int(50 + 40 * h)), 10)
            gl.setCapStyle(Qt.PenCapStyle.RoundCap)
            if en:
                p.setPen(gl)
                p.drawLine(QPointF(t.left() + 3, cy), QPointF(hx, cy))
            g = QLinearGradient(fill.left(), 0, fill.right(), 0)
            g.setColorAt(0.0, QColor(CRIMSON_LO if en else HAIR_STRONG))
            g.setColorAt(1.0, QColor(CRIMSON_HI if en else TEXT_FAINT))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QBrush(g))
            p.drawRoundedRect(fill, 3, 3)
        # handle
        r = 8.5 + 1.5 * h
        if en:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(qc(CRIMSON_HI, int(36 + 70 * h + (50 if self._down else 0))))
            p.drawEllipse(QPointF(hx, cy), r + 5 + 3 * h, r + 5 + 3 * h)
        p.setBrush(qc("#000000", 80))
        p.drawEllipse(QPointF(hx, cy + 1.2), r, r)
        p.setPen(QPen(QColor(CRIMSON_HI if en else TEXT_FAINT), 2.4))
        p.setBrush(mix(TEXT, "#ffffff", h))
        p.drawEllipse(QPointF(hx, cy), r - 1.2, r - 1.2)
        if self.hasFocus() and en and not self._down:
            p.setPen(QPen(qc(CRIMSON_HI, 160), 1.2))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(QPointF(hx, cy), r + 4, r + 4)
        # value bubble while dragging
        if self._down:
            txt = self._fmt(self._val)
            bw = QFontMetrics(self._bubble_font).horizontalAdvance(txt) + 16
            bx = fx.clamp(hx - bw / 2, 1, self.width() - bw - 1)
            bub = QRectF(bx, 0, bw, 20)
            p.setPen(QPen(QColor(HAIR_STRONG), 1.0))
            p.setBrush(QColor(RAISED))
            p.drawRoundedRect(bub, 7, 7)
            draw_text(p, bub, txt, self._bubble_font, TEXT, AL_C)


class Stepper(QWidget):
    """[ − ]  value  [ + ] with hold-to-repeat, wheel, arrow keys. Always
    clamped to [minimum, maximum]."""

    valueChanged = pyqtSignal(int)

    BW = 36

    def __init__(self, minimum: int = 0, maximum: int = 100, value: int = 0,
                 suffix: str = "", parent=None):
        super().__init__(parent)
        self._min, self._max = int(minimum), int(maximum)
        self._val = int(fx.clamp(value, self._min, self._max))
        self._suffix = suffix
        self._hover = [Tween(self, 0.0, DUR_FAST), Tween(self, 0.0, DUR_FAST)]
        self._hover_i = -1
        self._flash = Tween(self, 0.0, 380)
        self._dir = 0
        self._rep = QTimer(self)
        self._rep.timeout.connect(self._repeat)
        self._vfont = theme.font("display", 22, theme.W_BOLD)
        self._sfont = theme.font("body", 12, theme.W_SEMI)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.setFixedHeight(40)

    def sizeHint(self) -> QSize:
        return QSize(2 * self.BW + 92, 40)

    def minimumSizeHint(self) -> QSize:
        return self.sizeHint()

    def value(self):
        return self._val

    def minimum(self):
        return self._min

    def maximum(self):
        return self._max

    def setSuffix(self, s):
        self._suffix = s
        self.update()

    def setRange(self, lo, hi):
        self._min, self._max = int(lo), int(max(hi, lo))
        self._val = int(fx.clamp(self._val, self._min, self._max))
        self.update()

    def setValue(self, v):
        v = int(fx.clamp(round(v), self._min, self._max))
        if v == self._val:
            return
        self._val = v
        if self.isVisible():
            self._flash.run_once(380, QEasingCurve.Type.OutCubic)
        self.valueChanged.emit(v)
        self.update()

    def _step(self, d):
        self.setValue(self._val + d)

    def _repeat(self):
        self._rep.setInterval(70)
        self._step(self._dir)

    def _zone(self, x):
        if x < self.BW:
            return 0
        if x > self.width() - self.BW:
            return 1
        return -1

    def mouseMoveEvent(self, e):
        z = self._zone(e.position().x())
        if z != self._hover_i:
            self._hover_i = z
            for i in (0, 1):
                self._hover[i].to(1.0 if i == z else 0.0)

    def leaveEvent(self, e):
        self._hover_i = -1
        for t in self._hover:
            t.to(0.0)

    def mousePressEvent(self, e):
        if e.button() != Qt.MouseButton.LeftButton or not self.isEnabled():
            return
        self.setFocus(Qt.FocusReason.MouseFocusReason)
        z = self._zone(e.position().x())
        if z < 0:
            return
        self._dir = -1 if z == 0 else 1
        self._step(self._dir)
        self._rep.start(380)

    def mouseReleaseEvent(self, e):
        self._rep.stop()

    def wheelEvent(self, e):
        if self.isEnabled():
            self._step(1 if e.angleDelta().y() > 0 else -1)
            e.accept()

    def keyPressEvent(self, e):
        k = e.key()
        if k in (Qt.Key.Key_Up, Qt.Key.Key_Right, Qt.Key.Key_Plus):
            self._step(1)
        elif k in (Qt.Key.Key_Down, Qt.Key.Key_Left, Qt.Key.Key_Minus):
            self._step(-1)
        elif k == Qt.Key.Key_PageUp:
            self._step(10)
        elif k == Qt.Key.Key_PageDown:
            self._step(-10)
        else:
            super().keyPressEvent(e)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        if not self.isEnabled():
            p.setOpacity(0.45)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        p.setPen(QPen(QColor(HAIR_STRONG if self.hasFocus() else HAIR), 1.0))
        p.setBrush(QColor(INSET))
        p.drawRoundedRect(r, theme.RADIUS_CTRL, theme.RADIUS_CTRL)
        for i, icon in enumerate(("minus", "plus")):
            h = self._hover[i].value
            br = QRectF(r.left() + 3 if i == 0 else r.right() - self.BW + 1, r.top() + 3,
                        self.BW - 4, r.height() - 6)
            at_limit = (self._val <= self._min) if i == 0 else (self._val >= self._max)
            if h > 0.01 and not at_limit:
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(qc(RAISED, int(255 * h)))
                p.drawRoundedRect(br, 6, 6)
            draw_icon(p, icon, QRectF(br.center().x() - 7, br.center().y() - 7, 14, 14),
                      TEXT_FAINT if at_limit else mix(TEXT_DIM, "#ffffff", h), 2.0)
        fl = self._flash.value
        vc = mix(TEXT, CRIMSON_HI, fx.pulse(fl) * 0.9) if fl < 1.0 else QColor(TEXT)
        fm = QFontMetrics(self._vfont)
        sm = QFontMetrics(self._sfont)
        vs = str(self._val)
        total = fm.horizontalAdvance(vs) + (4 + sm.horizontalAdvance(self._suffix) if self._suffix else 0)
        x = r.center().x() - total / 2
        base = r.center().y() + (fm.ascent() - fm.descent()) / 2
        p.setFont(self._vfont)
        p.setPen(vc)
        p.drawText(QPointF(x, base), vs)
        if self._suffix:
            p.setFont(self._sfont)
            p.setPen(QColor(TEXT_DIM))
            p.drawText(QPointF(x + fm.horizontalAdvance(vs) + 4, base - 1), self._suffix)


# ═════════════════════════════ dropdown ═════════════════════════════


class _DropPopup(QWidget):
    ROW = 30

    def __init__(self, owner: "Dropdown"):
        super().__init__(None, Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint
                         | Qt.WindowType.NoDropShadowWindowHint)
        self._owner = owner
        self._hover = -1
        self._scroll = 0
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_NoMouseReplay)
        self.setMouseTracking(True)
        self._font = theme.font("body", 12.5, theme.W_MED)

    def _visible_rows(self):
        return min(len(self._owner._items), 8)

    def open(self):
        n = self._visible_rows()
        w = max(self._owner.width(), 180)
        self.resize(w, n * self.ROW + 12)
        pos = self._owner.mapToGlobal(QPoint(0, self._owner.height() + 4))
        scr = self._owner.screen()
        if scr is not None:
            avail = scr.availableGeometry()
            if pos.y() + self.height() > avail.bottom():
                pos = self._owner.mapToGlobal(QPoint(0, -self.height() - 4))
            pos.setX(min(pos.x(), avail.right() - self.width()))
        self.move(pos)
        self._scroll = max(0, min(self._owner._index - n + 1, len(self._owner._items) - n)) \
            if self._owner._index >= n else 0
        self.show()

    def _row_at(self, y):
        i = int((y - 6) // self.ROW) + self._scroll
        return i if 0 <= i < len(self._owner._items) and i < self._scroll + self._visible_rows() else -1

    def mouseMoveEvent(self, e):
        i = self._row_at(e.position().y())
        if i != self._hover:
            self._hover = i
            self.update()

    def mouseReleaseEvent(self, e):
        i = self._row_at(e.position().y())
        if i >= 0:
            self.hide()
            self._owner._choose(i)

    def wheelEvent(self, e):
        mx = max(0, len(self._owner._items) - self._visible_rows())
        self._scroll = int(fx.clamp(self._scroll + (-1 if e.angleDelta().y() > 0 else 1), 0, mx))
        self.update()

    def hideEvent(self, e):
        super().hideEvent(e)
        self._owner._popup_closed()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        p.setPen(QPen(QColor(HAIR_STRONG), 1.0))
        p.setBrush(QColor(RAISED))
        p.drawRoundedRect(r, 9, 9)
        n = self._visible_rows()
        for k in range(n):
            i = self._scroll + k
            text = self._owner._items[i][0]
            rr = QRectF(6, 6 + k * self.ROW, self.width() - 12, self.ROW)
            sel = i == self._owner._index
            if i == self._hover:
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor(CARD_HOVER))
                p.drawRoundedRect(rr, 6, 6)
            if sel:
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor(CRIMSON_HI))
                p.drawRoundedRect(QRectF(rr.left() + 2, rr.center().y() - 7, 2.5, 14), 1.2, 1.2)
            el = QFontMetrics(self._font).elidedText(text, Qt.TextElideMode.ElideRight, int(rr.width() - 24))
            draw_text(p, QRectF(rr.left() + 14, rr.top(), rr.width() - 20, rr.height()), el, self._font,
                      TEXT if (sel or i == self._hover) else TEXT_DIM, AL_L)


class Dropdown(QWidget):
    """Custom combo: painted field + painted popup list."""

    currentIndexChanged = pyqtSignal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._items = []          # [(text, data)]
        self._index = -1
        self._hover = Tween(self, 0.0, DUR_FAST)
        self._open = Tween(self, 0.0, DUR_FAST)
        self._popup = None
        self._font = theme.font("body", 12.5, theme.W_MED)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        self.setFixedHeight(36)
        self.setMinimumWidth(110)

    # QComboBox-compatible bits the pages use
    def addItem(self, text, data=None):
        self._items.append((str(text), data))
        if self._index < 0:
            self._index = 0
            self.currentIndexChanged.emit(0)
        self.update()

    def clear(self):
        self._items.clear()
        self._index = -1
        self.update()

    def count(self):
        return len(self._items)

    def currentIndex(self):
        return self._index

    def currentText(self):
        return self._items[self._index][0] if 0 <= self._index < len(self._items) else ""

    def currentData(self):
        return self._items[self._index][1] if 0 <= self._index < len(self._items) else None

    def setCurrentIndex(self, i):
        i = int(i)
        if not (0 <= i < len(self._items)) or i == self._index:
            return
        self._index = i
        self.currentIndexChanged.emit(i)
        self.update()

    def sizeHint(self) -> QSize:
        fm = QFontMetrics(self._font)
        w = max([fm.horizontalAdvance(t) for t, _d in self._items] + [60]) + 52
        return QSize(w, 36)

    def _choose(self, i):
        self.setCurrentIndex(i)

    def _popup_closed(self):
        self._open.to(0.0)

    def _open_popup(self):
        if not (self.isEnabled() and self._items):
            return
        if self._popup is None:
            self._popup = _DropPopup(self)
        self._open.to(1.0)
        self._popup.open()

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self.setFocus(Qt.FocusReason.MouseFocusReason)
            self._open_popup()

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key.Key_Space, Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Down):
            self._open_popup()
        elif e.key() == Qt.Key.Key_Up and self._index > 0:
            self.setCurrentIndex(self._index - 1)
        else:
            super().keyPressEvent(e)

    def enterEvent(self, e):
        self._hover.to(1.0)

    def leaveEvent(self, e):
        self._hover.to(0.0)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        if not self.isEnabled():
            p.setOpacity(0.45)
        h, o = self._hover.value, self._open.value
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        p.setPen(QPen(mix(mix(HAIR, HAIR_STRONG, h), CRIMSON, o * 0.9), 1.0))
        p.setBrush(mix(INSET, CARD_HOVER, h * 0.6))
        p.drawRoundedRect(r, theme.RADIUS_CTRL, theme.RADIUS_CTRL)
        txt = self.currentText() or "—"
        el = QFontMetrics(self._font).elidedText(txt, Qt.TextElideMode.ElideRight, int(r.width() - 44))
        draw_text(p, QRectF(r.left() + 12, r.top(), r.width() - 40, r.height()), el, self._font, TEXT, AL_L)
        p.save()
        c = QPointF(r.right() - 18, r.center().y())
        p.translate(c)
        p.rotate(180 * o)
        draw_icon(p, "chevron_down", QRectF(-7, -7, 14, 14), mix(TEXT_DIM, TEXT, h), 2.0)
        p.restore()
        if self.hasFocus():
            p.setPen(QPen(qc(CRIMSON_HI, 160), 1.2))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(r.adjusted(-1, -1, 1, 1), 9, 9)


# ═════════════════════════════ scrolling ═════════════════════════════


class _ScrollThumb(QWidget):
    W = 8

    def __init__(self, area: "ScrollArea"):
        super().__init__(area)
        self._area = area
        self._alpha = Tween(self, 0.0, DUR)
        self._hover = False
        self._grab = None
        self._hide = QTimer(self)
        self._hide.setSingleShot(True)
        self._hide.setInterval(900)
        self._hide.timeout.connect(self._fade_out)
        self.setFixedWidth(self.W + 4)
        self.setMouseTracking(True)
        self.hide()

    def _fade_out(self):
        if not self._hover and self._grab is None:
            self._alpha.to(0.0)

    def poke(self):
        self._alpha.to(1.0)
        self._hide.start()

    def _handle(self):
        sb = self._area.verticalScrollBar()
        rng = sb.maximum() - sb.minimum()
        if rng <= 0:
            return None
        page = sb.pageStep()
        total = rng + page
        hh = max(36.0, self.height() * page / total)
        y = (self.height() - hh) * (sb.value() - sb.minimum()) / rng
        return QRectF(2, y, self.W, hh)

    def paintEvent(self, event):
        h = self._handle()
        if h is None or self._alpha.value < 0.01:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        a = self._alpha.value
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(qc(HAIR_STRONG if not (self._hover or self._grab is not None) else TEXT_FAINT, int(220 * a)))
        p.drawRoundedRect(h, 4, 4)

    def enterEvent(self, e):
        self._hover = True
        self._alpha.to(1.0)

    def leaveEvent(self, e):
        self._hover = False
        self._hide.start()

    def mousePressEvent(self, e):
        h = self._handle()
        if h is None:
            return
        y = e.position().y()
        if h.top() <= y <= h.bottom():
            self._grab = y - h.top()
        else:
            self._grab = h.height() / 2
            self._drag_to(y)
        self.update()

    def mouseMoveEvent(self, e):
        if self._grab is not None:
            self._drag_to(e.position().y())

    def mouseReleaseEvent(self, e):
        self._grab = None
        self._hide.start()
        self.update()

    def _drag_to(self, y):
        sb = self._area.verticalScrollBar()
        h = self._handle()
        if h is None:
            return
        span = max(1.0, self.height() - h.height())
        f = fx.clamp((y - self._grab) / span, 0.0, 1.0)
        sb.setValue(int(sb.minimum() + f * (sb.maximum() - sb.minimum())))


class ScrollArea(QScrollArea):
    """Scroll area with no native scrollbars: a slim painted thumb floats over
    the right edge, fades in on scroll/hover and is draggable."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.viewport().setAutoFillBackground(False)
        self._thumb = _ScrollThumb(self)
        sb = self.verticalScrollBar()
        sb.valueChanged.connect(self._on_scroll)
        sb.rangeChanged.connect(lambda *_: self._layout_thumb())

    def setWidget(self, w):
        super().setWidget(w)
        w.setAutoFillBackground(False)

    def _on_scroll(self, *_):
        self._layout_thumb()
        self._thumb.poke()
        self._thumb.update()

    def _layout_thumb(self):
        sb = self.verticalScrollBar()
        has = sb.maximum() > sb.minimum()
        self._thumb.setVisible(has)
        self._thumb.setGeometry(self.width() - self._thumb.width() - 1, 4,
                                self._thumb.width(), max(0, self.height() - 8))
        if has:
            self._thumb.raise_()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._layout_thumb()


# ═════════════════════════════ toasts ═════════════════════════════


class ToastHost(QWidget):
    """Stacked toasts, bottom-right of its page. Painted in one pass; the
    16 ms timer only runs while a toast is on screen."""

    IN, OUT = 0.18, 0.45

    def __init__(self, page: QWidget):
        super().__init__(page)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self._items = []            # dicts: text, kind, t0, ttl
        self._font = theme.font("body", 12.5, theme.W_SEMI)
        self._timer = QTimer(self)
        self._timer.setInterval(16)
        self._timer.timeout.connect(self._tick)
        self.hide()

    def reposition(self):
        par = self.parentWidget()
        if par is not None:
            self.setGeometry(par.rect())
            self.raise_()

    def show_message(self, text: str, kind: str = "info", ms: int = 3200):
        if len(text) > 110:
            text = text[:107] + "…"
        self._items.append({"text": text, "kind": kind, "t0": time.monotonic(), "ttl": ms / 1000.0})
        self._items = self._items[-3:]
        self.reposition()
        self.show()
        self.raise_()
        if not self._timer.isActive():
            self._timer.start()

    def _tick(self):
        now = time.monotonic()
        self._items = [i for i in self._items if now - i["t0"] < i["ttl"] + self.OUT]
        if not self._items:
            self._timer.stop()
            self.hide()
        self.update()

    def paintEvent(self, event):
        if not self._items:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        fm = QFontMetrics(self._font)
        now = time.monotonic()
        y = self.height() - 22
        for it in reversed(self._items):
            age = now - it["t0"]
            a_in = fx.out_cubic(age / self.IN)
            a_out = 1.0 - fx.clamp((age - it["ttl"]) / self.OUT, 0.0, 1.0)
            a = a_in * a_out
            text = fm.elidedText(it["text"], Qt.TextElideMode.ElideRight, 520)
            w = fm.horizontalAdvance(text) + 40
            h = 34
            x = self.width() - w - 28
            yy = y - h + (1 - a_in) * 10
            r = QRectF(x, yy, w, h)
            col = QColor(theme.state_color(it["kind"] if it["kind"] != "info" else "neutral"))
            p.setOpacity(a)
            p.setPen(QPen(qc(col, 130 if it["kind"] in ("ok", "bad", "warn") else 255), 1.0))
            if it["kind"] == "info":
                p.setPen(QPen(QColor(HAIR_STRONG), 1.0))
            p.setBrush(QColor(RAISED))
            p.drawRoundedRect(r, 10, 10)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(col if it["kind"] != "info" else QColor(HAIR_STRONG))
            p.drawRoundedRect(QRectF(r.left() + 8, r.top() + 9, 3, h - 18), 1.5, 1.5)
            draw_text(p, QRectF(r.left() + 20, r.top(), w - 26, h), text, self._font, TEXT, AL_L)
            y -= h + 8


# ═════════════════════════════ scenario tile ═════════════════════════════


class ScenarioTile(QWidget):
    """Scenario card: vector icon, name, one-line description. Hover = a
    spotlight that follows the cursor; active = crimson edge + wash;
    becoming active (or finishing an apply) plays ONE light sweep around the
    border; while a write is in flight a sweep loops until it returns."""

    clicked = pyqtSignal()

    def __init__(self, icon: str, name: str, description: str = "", compact: bool = False,
                 parent=None):
        super().__init__(parent)
        self._icon, self._name, self._desc = icon, name, description
        self._compact = compact
        self._active = False
        self._seen = False
        self._busy = False
        self._busy_t = 0.0
        self._pressed = False
        self._spot = QPointF(-1, -1)
        self._act = Tween(self, 0.0, DUR)
        self._hover = Tween(self, 0.0, DUR_FAST)
        self._sweep = Tween(self, 1.0, 750)
        self._nfont = theme.font("display", 17 if not compact else 15, theme.W_SEMI, 0.2)
        self._dfont = theme.font("body", 11.5, theme.W_REG)
        self._bfont = theme.font("mono", 9.5, theme.W_BOLD, 0.8)
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMinimumHeight(66 if compact else 92)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)

    # ── state ──
    def set_active(self, active: bool, animate: bool = True):
        active = bool(active)
        if active == self._active and self._seen:
            return
        was = self._active
        self._active = active
        first = not self._seen
        self._seen = True
        if first or not animate or not self.isVisible():
            self._act.jump(1.0 if active else 0.0)
            return
        self._act.to(1.0 if active else 0.0)
        if active and not was:
            self._sweep.run_once(750, QEasingCurve.Type.InOutCubic)

    setChecked = set_active

    def isChecked(self) -> bool:
        return self._active

    def flash_applied(self):
        if self.isVisible():
            self._sweep.run_once(750, QEasingCurve.Type.InOutCubic)

    def set_busy(self, busy: bool):
        busy = bool(busy)
        if busy == self._busy:
            return
        self._busy = busy
        clock = FrameClock.instance()
        if busy:
            self._busy_t = 0.0
            clock.subscribe(self._frame)
        else:
            clock.unsubscribe(self._frame)
        self.update()

    def _frame(self, dt):
        self._busy_t = (self._busy_t + dt / 1.1) % 1.0
        self.update()

    def hideEvent(self, e):
        FrameClock.instance().unsubscribe(self._frame)
        super().hideEvent(e)

    def showEvent(self, e):
        if self._busy:
            FrameClock.instance().subscribe(self._frame)
        super().showEvent(e)

    # ── events ──
    def enterEvent(self, e):
        self._hover.to(1.0)

    def leaveEvent(self, e):
        self._hover.to(0.0)
        self._spot = QPointF(-1, -1)
        self.update()

    def mouseMoveEvent(self, e):
        self._spot = e.position()
        self.update()

    def mousePressEvent(self, e):
        self._pressed = e.button() == Qt.MouseButton.LeftButton
        self.setFocus(Qt.FocusReason.MouseFocusReason)

    def mouseReleaseEvent(self, e):
        if self._pressed and self.rect().contains(e.position().toPoint()) and not self._busy:
            self.clicked.emit()
        self._pressed = False

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            if not self._busy:
                self.clicked.emit()
        else:
            super().keyPressEvent(e)

    # ── paint ──
    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        a, h = self._act.value, self._hover.value
        r = QRectF(self.rect()).adjusted(1.5, 1.5, -1.5, -1.5)
        rad = 11
        path = rounded(r, rad)
        g = QLinearGradient(0, r.top(), 0, r.bottom())
        g.setColorAt(0.0, mix(CARD_HOVER, "#2a2230", a * 0.5))
        g.setColorAt(1.0, mix(CARD, "#1d151b", a * 0.5))
        p.fillPath(path, QBrush(g))
        if a > 0.01:
            wash = QLinearGradient(r.left(), r.top(), r.right(), r.bottom())
            wash.setColorAt(0.0, qc(CRIMSON, int(46 * a)))
            wash.setColorAt(1.0, qc(CRIMSON, int(8 * a)))
            p.fillPath(path, QBrush(wash))
        sw = self._sweep.value
        if 0.0 < sw < 1.0:
            p.fillPath(path, qc(CRIMSON_HI, int(34 * fx.pulse(sw))))
        if h > 0.01 and self._spot.x() >= 0:
            sp = QRadialGradient(self._spot, r.width() * 0.55)
            sp.setColorAt(0.0, qc("#ffffff", int(22 * h)))
            sp.setColorAt(1.0, qc("#ffffff", 0))
            p.save()
            p.setClipPath(path)
            p.fillRect(r, QBrush(sp))
            p.restore()
        border = mix(mix(HAIR, HAIR_STRONG, h), CRIMSON, a)
        p.setPen(QPen(border, 1.0 + 0.7 * a))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(path)
        # travelling light: once on apply, looping while busy
        t = None
        if self._busy:
            t = self._busy_t
        elif 0.0 < sw < 1.0:
            t = sw
        if t is not None:
            per = path.length()
            pen = QPen(QColor(CRIMSON_HI), 2.4)
            pen.setCapStyle(Qt.PenCapStyle.FlatCap)
            pat, off = fx.sweep_dash(per, 2.4, t)
            pen.setDashPattern(pat)
            pen.setDashOffset(off)
            p.setPen(pen)
            p.drawPath(path)
        if self.hasFocus():
            p.setPen(QPen(qc(CRIMSON_HI, 150), 1.2))
            p.drawRoundedRect(r.adjusted(3, 3, -3, -3), rad - 3, rad - 3)
        # icon well
        ws = 38 if not self._compact else 30
        well = QRectF(r.left() + (14 if not self._compact else 11), r.center().y() - ws / 2, ws, ws)
        p.setPen(QPen(mix(HAIR, CRIMSON, a * 0.85), 1.0))
        p.setBrush(mix(INSET, "#2a1214", a))
        p.drawRoundedRect(well, 9, 9)
        pad = 8 if not self._compact else 6
        draw_icon(p, self._icon, well.adjusted(pad, pad, -pad, -pad), mix(TEXT_DIM, CRIMSON_HI, a) if a > 0.01 else TEXT_DIM,
                  1.9, fill=qc(CRIMSON_HI, int(40 * a)) if a > 0.05 else None)
        # text
        tx = well.right() + (14 if not self._compact else 10)
        tw = r.right() - tx - 12
        fm = QFontMetrics(self._nfont)
        ny = r.center().y() - (14 if self._desc else 10)
        name_w = tw - 12
        draw_text(p, QRectF(tx, ny, name_w, 22), fm.elidedText(self._name, Qt.TextElideMode.ElideRight, int(name_w)),
                  self._nfont, mix(TEXT, "#ffffff", a), AL_L)
        if self._desc:
            el = QFontMetrics(self._dfont).elidedText(self._desc, Qt.TextElideMode.ElideRight, int(tw))
            draw_text(p, QRectF(tx, ny + 22, tw, 18), el, self._dfont, TEXT_DIM, AL_L)
        if a > 0.02 and self._compact:
            p.setOpacity(a)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(qc(CRIMSON_HI, 90))
            p.drawEllipse(QPointF(r.right() - 11, r.top() + 11), 6.0, 6.0)
            p.setBrush(QColor(CRIMSON_HI))
            p.drawEllipse(QPointF(r.right() - 11, r.top() + 11), 2.8, 2.8)
            p.setOpacity(1.0)
        elif a > 0.02:
            p.setOpacity(a)
            bw = 52
            br = QRectF(r.right() - bw - 10, r.top() + 10, bw, 16)
            p.setPen(QPen(qc(CRIMSON_HI, 150), 1.0))
            p.setBrush(qc(CRIMSON, 50))
            p.drawRoundedRect(br, 8, 8)
            draw_text(p, br, "ACTIVE", self._bfont, "#ffd9d6", AL_C)
            p.setOpacity(1.0)


# ═════════════════════════════ threading + page base ═════════════════════════════


class Worker(QThread):
    """Runs a blocking callable (e.g. a pkexec EC write) off the GUI thread."""

    done = pyqtSignal(object)
    failed = pyqtSignal(str)

    def __init__(self, fn, parent=None):
        super().__init__(parent)
        self._fn = fn

    def run(self):
        try:
            self.done.emit(self._fn())
        except Exception as e:  # never let an exception escape a QThread
            self.failed.emit(str(e))


def _interpret(res):
    """(ok, message) from whatever a library write returned."""
    if isinstance(res, (tuple, list)) and len(res) >= 2 and isinstance(res[0], bool):
        return res[0], (str(res[1]) or "Applied")
    if isinstance(res, dict) and "ok" in res:
        return bool(res["ok"]), ("Applied" if res["ok"] else "Partial failure")
    return True, "Applied"


_BG_TILE = None


def _bg_tile() -> QPixmap:
    global _BG_TILE
    if _BG_TILE is None:
        pm = QPixmap(24, 24)
        pm.fill(Qt.GlobalColor.transparent)
        q = QPainter(pm)
        q.setRenderHint(QPainter.RenderHint.Antialiasing)
        q.setPen(Qt.PenStyle.NoPen)
        q.setBrush(qc(STEEL_DIM, 30))
        q.drawEllipse(QPointF(12, 12), 0.9, 0.9)
        q.end()
        _BG_TILE = pm
    return _BG_TILE


class Page(QWidget):
    """Base page: HUD-grid backdrop, header helper, toasts, async writes with
    a status line. Subclasses override refresh()/shutdown()."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._workers = []
        self.toast = ToastHost(self)

    def paintEvent(self, event):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(BG))
        p.fillRect(self.rect(), QBrush(_bg_tile()))
        g = QRadialGradient(QPointF(0, 0), max(self.width(), self.height()) * 0.9)
        g.setColorAt(0.0, qc("#243049", 60))
        g.setColorAt(1.0, qc("#243049", 0))
        p.fillRect(self.rect(), QBrush(g))

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.toast.reposition()

    def notify(self, text: str, kind: str = "info"):
        self.toast.show_message(text, kind)

    def scrolled_root(self, mx: int = 24, my: int = 20, spacing: int = 12) -> QVBoxLayout:
        """Page body inside the painted-thumb ScrollArea. Pages lay out to
        their content's size hints; when the window is taller the stretch
        factors fill it, when it is shorter the page scrolls instead of
        clipping."""
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        self.scroll = ScrollArea(self)
        outer.addWidget(self.scroll)
        inner = QWidget()
        self.scroll.setWidget(inner)
        lay = QVBoxLayout(inner)
        lay.setContentsMargins(mx, my, mx, my)
        lay.setSpacing(spacing)
        self.toast.raise_()
        return lay

    def header(self, title: str, subtitle: str) -> PageHeader:
        return PageHeader(title, subtitle)

    def async_write(self, fn, status_label, on_done=None, busy_text="Applying…"):
        """Run fn() in a worker; report on status_label + toast; refresh after."""
        self._workers = [w for w in self._workers if not w.isFinished()]
        if status_label is not None:
            status_label.setText(busy_text)

        def _fail(msg):
            if status_label is not None:
                status_label.setText(f"failed: {msg}")
            self.notify(f"Failed: {msg}", "bad")

        def _done(res):
            ok, msg = _interpret(res)
            if on_done:
                on_done(res)
            elif status_label is not None:
                status_label.setText("Applied" if ok else msg)
            self.notify(msg, "ok" if ok else "bad")
            self.refresh()

        w = Worker(fn, self)
        w.failed.connect(_fail)
        w.done.connect(_done)
        self._workers.append(w)
        w.start()
        return w

    def refresh(self):
        pass

    def shutdown(self):
        """Stop background workers before the window is destroyed.

        Waits long enough for a slow call (a ddcutil scan can take ~4 s) and
        never calls terminate(): killing a QThread mid-subprocess crashes the
        process at exit. If a worker somehow outlives the wait, it is left to
        die with the process instead of being terminated."""
        for w in self._workers:
            if w.isRunning():
                w.wait(8000)
        self._workers.clear()


# ── small layout helpers ──

def hrow(*widgets, spacing=12) -> QHBoxLayout:
    row = QHBoxLayout()
    row.setSpacing(spacing)
    for w in widgets:
        row.addWidget(w)
    return row


def make_button(text: str, kind: str = "ghost", icon: str = None) -> Button:
    return Button(text, kind, icon)


def make_chip(text: str = "", kind: str = "neutral") -> Chip:
    return Chip(text, kind)
