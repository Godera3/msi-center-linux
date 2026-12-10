"""MSI Center for Linux — reusable widgets (PyQt6 6.4.2).

Visual layer only. Public helpers kept from v2.0.0: Card, StatBlock, TempGauge,
Meter, hrow, make_toggle, make_pill, make_button, Worker, Page (+ async_write).
New: RingGauge, Switch, SegmentedControl, ScenarioTile, Toast, StatusDot,
Sparkline, GovernorBand, KeyboardGlyph, Chip helper.
"""

import math
from collections import deque

from PyQt6.QtCore import (
    Qt, QThread, QTimer, QPropertyAnimation, QAbstractAnimation, QEasingCurve,
    QRectF, QPointF, QSize, pyqtSignal, pyqtProperty,
)
from PyQt6.QtGui import (
    QColor, QPainter, QPen, QBrush, QFont, QFontMetrics, QLinearGradient,
    QRadialGradient, QPainterPath,
)
from PyQt6.QtWidgets import (
    QAbstractButton, QButtonGroup, QFrame, QGraphicsDropShadowEffect,
    QGraphicsOpacityEffect, QHBoxLayout, QLabel, QProgressBar, QPushButton,
    QSizePolicy, QVBoxLayout, QWidget,
)

from .theme import (
    ACCENT, ACCENT_HOVER, BORDER, BORDER_STRONG, RAISED, PANEL_HOVER,
    TEXT, TEXT_DIM, TEXT_FAINT, OK, WARN, BAD, TEMP_WARN, TEMP_BAD,
)

AL_C = Qt.AlignmentFlag.AlignCenter
AL_HC_VC = Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignVCenter


# ───────────────────────── helpers ─────────────────────────

def qc(color, alpha: int = 255) -> QColor:
    c = QColor(color)
    c.setAlpha(alpha)
    return c


def mix(a, b, t: float) -> QColor:
    """Linear blend of two colours (hex strings or QColor), t in 0..1."""
    ca, cb = QColor(a), QColor(b)
    t = max(0.0, min(1.0, t))
    return QColor(
        int(ca.red() + (cb.red() - ca.red()) * t),
        int(ca.green() + (cb.green() - ca.green()) * t),
        int(ca.blue() + (cb.blue() - ca.blue()) * t),
        int(ca.alpha() + (cb.alpha() - ca.alpha()) * t),
    )


def temp_color(t: float) -> str:
    if t >= TEMP_BAD:
        return BAD
    if t >= TEMP_WARN:
        return WARN
    return OK


def battery_color(pct: float) -> str:
    if pct < 20:
        return BAD
    if pct < 50:
        return WARN
    return OK


def set_tracking(label: QLabel, px: float = 1.4):
    """Letter-spacing (Qt stylesheets can't do it)."""
    f = label.font()
    f.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, px)
    label.setFont(f)


def repolish(w: QWidget):
    w.style().unpolish(w)
    w.style().polish(w)
    w.update()


def hrow(*widgets, spacing=12):
    row = QHBoxLayout()
    row.setSpacing(spacing)
    for w in widgets:
        row.addWidget(w)
    return row


def _draw_caption(p: QPainter, w: float, y: float, caption: str, sub: str, base: QFont):
    f = QFont(base)
    f.setPixelSize(11)
    f.setWeight(QFont.Weight.Bold)
    f.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 1.3)
    p.setFont(f)
    p.setPen(QColor(TEXT_DIM))
    p.drawText(QRectF(0, y, w, 16), AL_HC_VC, caption.upper())
    if sub:
        f2 = QFont(base)
        f2.setPixelSize(12)
        f2.setWeight(QFont.Weight.Normal)
        p.setFont(f2)
        text = QFontMetrics(f2).elidedText(sub, Qt.TextElideMode.ElideRight, int(w - 8))
        p.drawText(QRectF(0, y + 17, w, 16), AL_HC_VC, text)

# ───────────────────────── containers ─────────────────────────

class Card(QFrame):
    def __init__(self, title: str = "", parent=None, hero: bool = False):
        super().__init__(parent)
        self.setObjectName("hero" if hero else "card")
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(18, 16, 18, 16)
        self._layout.setSpacing(10)
        self.title_label = None
        self._head = None
        if title:
            self._head = QHBoxLayout()
            self._head.setSpacing(8)
            self.title_label = QLabel(title.upper())
            self.title_label.setObjectName("cardTitle")
            set_tracking(self.title_label, 1.5)
            self._head.addWidget(self.title_label)
            self._head.addStretch(1)
            self._layout.addLayout(self._head)

    def body(self) -> QVBoxLayout:
        return self._layout

    def add_header_widget(self, w: QWidget):
        """Put a chip / status widget at the right end of the title row."""
        if self._head is not None:
            self._head.addWidget(w)


def make_chip(text: str = "") -> QLabel:
    c = QLabel(text)
    c.setObjectName("chip")
    c.setAlignment(AL_C)
    return c


class ExpandableCard(QFrame):
    """Card with a collapsible content area."""
    
    def __init__(self, title: str = "", expanded: bool = True, parent=None):
        super().__init__(parent)
        self.setObjectName("card")
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(0)
        self._expanded = expanded
        
        # Header
        self.header = QWidget()
        self.header.setObjectName("expandableHeader")
        self.header.setCursor(Qt.CursorShape.PointingHandCursor)
        hlay = QHBoxLayout(self.header)
        hlay.setContentsMargins(18, 14, 18, 14)
        hlay.setSpacing(8)
        self.title_label = QLabel(title.upper())
        self.title_label.setObjectName("cardTitle")
        set_tracking(self.title_label, 1.5)
        self.chevron = QLabel("▼")
        self.chevron.setObjectName("chevron")
        hlay.addWidget(self.title_label)
        hlay.addStretch(1)
        hlay.addWidget(self.chevron)
        self._layout.addWidget(self.header)
        
        # Content
        self.content = QWidget()
        self.content_layout = QVBoxLayout(self.content)
        self.content_layout.setContentsMargins(18, 0, 18, 16)
        self.content_layout.setSpacing(10)
        self._layout.addWidget(self.content)
        
        self.header.mousePressEvent = self._on_header_click
        self._update_chevron()
        
    def _on_header_click(self, event):
        self._expanded = not self._expanded
        self.content.setVisible(self._expanded)
        self._update_chevron()
        
    def _update_chevron(self):
        self.chevron.setText("▼" if self._expanded else "▶")
        
    def body(self) -> QVBoxLayout:
        return self.content_layout
    
    def add_header_widget(self, w: QWidget):
        """Add a widget to the header row (before chevron)."""
        hlay = self.header.layout()
        hlay.insertWidget(hlay.count() - 1, w)


class StatBlock(QFrame):
    """Big value + unit + caption."""

    def __init__(self, caption: str, unit: str = "", parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(2)
        self.caption = QLabel(caption.upper())
        self.caption.setObjectName("cardTitle")
        set_tracking(self.caption, 1.5)
        self.value_row = QHBoxLayout()
        self.value_row.setSpacing(4)
        self.value = QLabel("—")
        self.value.setObjectName("bigValue")
        self.unit = QLabel(unit)
        self.unit.setObjectName("unit")
        self.unit.setAlignment(Qt.AlignmentFlag.AlignBottom)
        self.value_row.addWidget(self.value)
        self.value_row.addWidget(self.unit)
        self.value_row.addStretch(1)
        self.sub = QLabel("")
        self.sub.setObjectName("subLabel")
        lay.addWidget(self.caption)
        lay.addLayout(self.value_row)
        lay.addWidget(self.sub)

    def set(self, value: str, sub: str = ""):
        self.value.setText(value)
        self.sub.setText(sub)

# ───────────────────────── animated gauges ─────────────────────────

class _AnimatedValue(QWidget):
    """Base: a float `displayValue` that eases toward a target (~400 ms)."""

    def __init__(self, parent=None, duration: int = 400):
        super().__init__(parent)
        self._display = 0.0
        self._target = 0.0
        self._anim = QPropertyAnimation(self, b"displayValue", self)
        self._anim.setDuration(duration)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)

    def _get_display(self):
        return self._display

    def _set_display(self, v):
        self._display = float(v)
        self.update()

    displayValue = pyqtProperty(float, _get_display, _set_display)

    def _animate_to(self, target: float):
        target = float(target)
        if abs(target - self._target) < 0.01 and abs(target - self._display) < 0.05:
            return
        self._target = target
        self._anim.stop()
        self._anim.setStartValue(self._display)
        self._anim.setEndValue(target)
        self._anim.start()

    def _jump_to(self, target: float):
        self._anim.stop()
        self._target = float(target)
        self._display = float(target)
        self.update()


class TempGauge(_AnimatedValue):
    """270° arc gauge: animated, tick marks every 10 units, glow.
    Colour: green < 60, amber < 80, red >= 80."""

    PEN = 12

    def __init__(self, caption: str, unit: str = "°C", max_value: float = 100.0, parent=None):
        super().__init__(parent)
        self.caption = caption
        self.unit = unit
        self.max_value = max_value
        self.value = 0.0
        self.sub = ""
        self.setMinimumSize(170, 176)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    def set_value(self, value: float, sub: str = ""):
        self.value = float(value)
        self.sub = sub
        self._animate_to(self.value)
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        text_h = 40
        side = max(80.0, min(w - 24.0, h - text_h - 8.0))
        top = 6.0
        pw = self.PEN
        rect = QRectF(w / 2 - side / 2 + pw / 2 + 4, top + pw / 2 + 4,
                      side - pw - 8, side - pw - 8)
        r = rect.width() / 2
        c = rect.center()
        frac = max(0.0, min(1.0, self._display / self.max_value))
        col = QColor(temp_color(self._display))

        # track
        track = QPen(QColor(BORDER))
        track.setWidthF(pw)
        track.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(track)
        p.drawArc(rect, 225 * 16, -270 * 16)

        if frac > 0.0:
            span = -int(frac * 270 * 16)
            glow = QPen(qc(col, 45))
            glow.setWidthF(pw + 10)
            glow.setCapStyle(Qt.PenCapStyle.RoundCap)
            p.setPen(glow)
            p.drawArc(rect, 225 * 16, span)
            arc = QPen(col)
            arc.setWidthF(pw)
            arc.setCapStyle(Qt.PenCapStyle.RoundCap)
            p.setPen(arc)
            p.drawArc(rect, 225 * 16, span)

        # ticks every 10 units (inside the arc)
        n = max(1, int(self.max_value // 10))
        for i in range(n + 1):
            ang = math.radians(225 - 270 * i / n)
            r1 = r - pw / 2 - 7
            r2 = r1 - (7 if i % 5 == 0 else 4)
            lit = (i / n) <= frac + 1e-6
            tp = QPen(qc(col, 210) if lit else qc(TEXT_FAINT, 150))
            tp.setWidthF(2.0 if i % 5 == 0 else 1.4)
            tp.setCapStyle(Qt.PenCapStyle.RoundCap)
            p.setPen(tp)
            p.drawLine(QPointF(c.x() + r1 * math.cos(ang), c.y() - r1 * math.sin(ang)),
                       QPointF(c.x() + r2 * math.cos(ang), c.y() - r2 * math.sin(ang)))
        # centre value + unit
        vf = QFont(self.font())
        vf.setPixelSize(max(22, int(side * 0.21)))
        vf.setWeight(QFont.Weight.ExtraBold)
        uf = QFont(self.font())
        uf.setPixelSize(max(12, int(side * 0.095)))
        uf.setWeight(QFont.Weight.DemiBold)
        vs = f"{self._display:.0f}"
        fmv, fmu = QFontMetrics(vf), QFontMetrics(uf)
        total = fmv.horizontalAdvance(vs) + 3 + fmu.horizontalAdvance(self.unit)
        x0 = c.x() - total / 2
        base = c.y() + (fmv.ascent() - fmv.descent()) / 2
        p.setFont(vf)
        p.setPen(QColor(TEXT))
        p.drawText(QPointF(x0, base), vs)
        p.setFont(uf)
        p.setPen(QColor(TEXT_DIM))
        p.drawText(QPointF(x0 + fmv.horizontalAdvance(vs) + 3, base - fmv.ascent() * 0.38), self.unit)

        _draw_caption(p, w, top + side + 2, self.caption, self.sub, self.font())


class RingGauge(_AnimatedValue):
    """Full ring for percentages (battery). Red < 20, amber < 50, else green."""

    PEN = 12

    def __init__(self, caption: str = "", max_value: float = 100.0, parent=None):
        super().__init__(parent)
        self.caption = caption
        self.max_value = max_value
        self.sub = ""
        self.center_text = None
        self.value = 0.0
        self.setMinimumSize(170, 176)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    def set_value(self, value: float, sub: str = "", center=None):
        self.value = float(value)
        self.sub = sub
        self.center_text = center
        self._animate_to(self.value)
        self.update()
    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        text_h = 40
        side = max(80.0, min(w - 24.0, h - text_h - 8.0))
        top = 6.0
        pw = self.PEN
        rect = QRectF(w / 2 - side / 2 + pw / 2 + 4, top + pw / 2 + 4,
                      side - pw - 8, side - pw - 8)
        c = rect.center()
        frac = max(0.0, min(1.0, self._display / self.max_value))
        col = QColor(battery_color(self._display / self.max_value * 100.0))

        track = QPen(QColor(BORDER))
        track.setWidthF(pw)
        p.setPen(track)
        p.drawEllipse(rect)

        if frac > 0.0:
            span = -int(frac * 360 * 16)
            glow = QPen(qc(col, 45))
            glow.setWidthF(pw + 10)
            glow.setCapStyle(Qt.PenCapStyle.RoundCap)
            p.setPen(glow)
            p.drawArc(rect, 90 * 16, span)
            arc = QPen(col)
            arc.setWidthF(pw)
            arc.setCapStyle(Qt.PenCapStyle.RoundCap)
            p.setPen(arc)
            p.drawArc(rect, 90 * 16, span)

        vf = QFont(self.font())
        vf.setPixelSize(max(22, int(side * 0.23)))
        vf.setWeight(QFont.Weight.ExtraBold)
        p.setFont(vf)
        p.setPen(QColor(TEXT))
        text = self.center_text if self.center_text is not None else f"{self._display:.0f}%"
        p.drawText(rect, AL_C, text)

        _draw_caption(p, w, top + side + 2, self.caption, self.sub, self.font())


class Meter(QWidget):
    """Caption + slim animated bar + big value + sub line (fan RPM, charge…)."""

    def __init__(self, caption: str, parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)
        self.caption = QLabel(caption.upper())
        self.caption.setObjectName("cardTitle")
        set_tracking(self.caption, 1.5)
        self.bar = QProgressBar()
        self.bar.setRange(0, 1000)
        self.bar.setTextVisible(False)
        self.value = QLabel("—")
        self.value.setObjectName("bigValue")
        self.value.setStyleSheet("font-size: 24px;")
        self.sub = QLabel("")
        self.sub.setObjectName("subLabel")
        self.sub.setWordWrap(True)
        lay.addWidget(self.caption)
        lay.addWidget(self.bar)
        lay.addWidget(self.value)
        lay.addWidget(self.sub)
        self._anim = QPropertyAnimation(self.bar, b"value", self)
        self._anim.setDuration(400)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)

    def set(self, fraction: float, value_text: str, sub: str = ""):
        target = int(max(0.0, min(1.0, fraction)) * 1000)
        if target != self.bar.value():
            self._anim.stop()
            self._anim.setStartValue(self.bar.value())
            self._anim.setEndValue(target)
            self._anim.start()
        self.value.setText(value_text)
        self.sub.setText(sub)
# ───────────────────────── controls ─────────────────────────

class Switch(QAbstractButton):
    """Toggle switch with sliding knob. Use like a checkable button:
    .clicked(bool), .toggled(bool), .setChecked(bool), .isChecked()."""

    TW, TH = 42, 24

    def __init__(self, text: str = "", parent=None):
        super().__init__(parent)
        self.setText(text)
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setSizePolicy(QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed)
        self._knob = 0.0
        self._anim = QPropertyAnimation(self, b"knob", self)
        self._anim.setDuration(170)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.toggled.connect(self._on_toggled)

    def _get_knob(self):
        return self._knob

    def _set_knob(self, v):
        self._knob = float(v)
        self.update()

    knob = pyqtProperty(float, _get_knob, _set_knob)

    def _on_toggled(self, checked):
        self._anim.stop()
        self._anim.setStartValue(self._knob)
        self._anim.setEndValue(1.0 if checked else 0.0)
        self._anim.start()

    def sizeHint(self):
        fm = self.fontMetrics()
        w = self.TW + 6
        if self.text():
            w += 12 + fm.horizontalAdvance(self.text())
        return QSize(w, max(self.TH, fm.height()) + 8)

    def minimumSizeHint(self):
        return self.sizeHint()

    def enterEvent(self, e):
        self.update()
        super().enterEvent(e)

    def leaveEvent(self, e):
        self.update()
        super().leaveEvent(e)
    def paintEvent(self, event):
        if self._anim.state() != QAbstractAnimation.State.Running:
            self._knob = 1.0 if self.isChecked() else 0.0
        k = self._knob
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        h = self.height()
        enabled = self.isEnabled()
        if not enabled:
            p.setOpacity(0.45)

        track = QRectF(3, (h - self.TH) / 2, self.TW, self.TH)
        if k > 0.02:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(qc(ACCENT, int(70 * k)))
            p.drawRoundedRect(track.adjusted(-3, -3, 3, 3), self.TH / 2 + 3, self.TH / 2 + 3)
        base = mix(BORDER_STRONG, ACCENT, k)
        if self.underMouse() and enabled:
            base = mix(base, "#ffffff", 0.10)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(base)
        p.drawRoundedRect(track, self.TH / 2, self.TH / 2)

        kr = (self.TH - 6) / 2
        kx = track.left() + 3 + kr + k * (self.TW - self.TH)
        p.setBrush(QColor("#ffffff") if k > 0.5 else QColor(TEXT))
        p.drawEllipse(QPointF(kx, track.center().y()), kr, kr)

        if self.hasFocus():
            fp = QPen(QColor(ACCENT_HOVER))
            fp.setWidthF(1.6)
            p.setPen(fp)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(track.adjusted(-4, -4, 4, 4), self.TH / 2 + 4, self.TH / 2 + 4)

        if self.text():
            p.setPen(QColor(TEXT) if enabled else QColor(TEXT_FAINT))
            p.setOpacity(1.0)
            p.drawText(QRectF(self.TW + 15, 0, self.width() - self.TW - 15, h),
                       Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, self.text())


class SegmentedControl(QFrame):
    """Exclusive buttons in a rounded container.
    items: [(key, label), …]. `changed(key)` fires on user clicks only;
    `set_value(key)` updates silently (safe to call from refresh())."""

    changed = pyqtSignal(object)

    def __init__(self, items, parent=None):
        super().__init__(parent)
        self.setObjectName("seg")
        self.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(3, 3, 3, 3)
        lay.setSpacing(2)
        self._group = QButtonGroup(self)
        self._group.setExclusive(True)
        self._buttons = {}
        for key, label in items:
            b = QPushButton(label)
            b.setObjectName("segBtn")
            b.setCheckable(True)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(lambda _c=False, k=key: self.changed.emit(k))
            self._group.addButton(b)
            lay.addWidget(b)
            self._buttons[key] = b

    def set_value(self, key):
        btn = self._buttons.get(key)
        if btn is not None:
            btn.setChecked(True)
        else:
            self._group.setExclusive(False)
            for b in self._buttons.values():
                b.setChecked(False)
            self._group.setExclusive(True)

    def value(self):
        for k, b in self._buttons.items():
            if b.isChecked():
                return k
        return None
class ScenarioTile(QFrame):
    """Scenario card: glyph, name, one-line description; red border + glow when active."""

    clicked = pyqtSignal()

    def __init__(self, glyph: str, name: str, description: str = "", parent=None):
        super().__init__(parent)
        self.setObjectName("tile")
        self.setProperty("active", False)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMinimumHeight(96)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self._pressed = False
        self._active = False

        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 14, 16, 14)
        lay.setSpacing(4)
        top = QHBoxLayout()
        top.setSpacing(10)
        self.glyph = QLabel(glyph)
        self.name = QLabel(name)
        self.name.setStyleSheet("font-size: 15px; font-weight: 800;")
        top.addWidget(self.glyph)
        top.addWidget(self.name, 1)
        lay.addLayout(top)
        self.desc = QLabel(description)
        self.desc.setObjectName("subLabel")
        self.desc.setWordWrap(True)
        lay.addWidget(self.desc)
        lay.addStretch(1)
        for child in (self.glyph, self.name, self.desc):
            child.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)

        self._glow = QGraphicsDropShadowEffect(self)
        self._glow.setBlurRadius(30)
        self._glow.setOffset(0, 0)
        self._glow.setColor(QColor(228, 0, 43, 150))
        self._glow.setEnabled(False)
        self.setGraphicsEffect(self._glow)
        self._style_glyph()

    def _style_glyph(self):
        col = ACCENT_HOVER if self._active else TEXT_DIM
        self.glyph.setStyleSheet(f"font-size: 24px; color: {col};")
    def set_active(self, active: bool):
        active = bool(active)
        if active == self._active:
            return
        self._active = active
        self.setProperty("active", active)
        self._glow.setEnabled(active)
        self._style_glyph()
        repolish(self)

    setChecked = set_active

    def isChecked(self) -> bool:
        return self._active

    def mousePressEvent(self, e):
        self._pressed = e.button() == Qt.MouseButton.LeftButton
        super().mousePressEvent(e)

    def mouseReleaseEvent(self, e):
        if self._pressed and self.rect().contains(e.position().toPoint()):
            self.clicked.emit()
        self._pressed = False
        super().mouseReleaseEvent(e)

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self.clicked.emit()
        else:
            super().keyPressEvent(e)

    def paintEvent(self, event):
        super().paintEvent(event)
        if self.hasFocus():
            p = QPainter(self)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            pen = QPen(qc(ACCENT_HOVER, 210))
            pen.setWidthF(1.5)
            p.setPen(pen)
            p.drawRoundedRect(QRectF(self.rect()).adjusted(4, 4, -4, -4), 11, 11)


# ───────────────────────── feedback ─────────────────────────

class Toast(QLabel):
    """Floating status line, bottom-right of its parent page. Fades in/out."""

    def __init__(self, parent: QWidget):
        super().__init__(parent)
        self.setObjectName("toast")
        self.setProperty("kind", "info")
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self._fx = QGraphicsOpacityEffect(self)
        self._fx.setOpacity(0.0)
        self.setGraphicsEffect(self._fx)
        self._anim = QPropertyAnimation(self._fx, b"opacity", self)
        self._anim.finished.connect(self._on_anim_done)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(lambda: self._fade(0.0, 450))
        self.hide()
    def show_message(self, text: str, kind: str = "info", ms: int = 3200):
        if len(text) > 110:
            text = text[:107] + "…"
        self.setText(text)
        self.setProperty("kind", kind)
        repolish(self)
        self.adjustSize()
        self.reposition()
        self.raise_()
        self.show()
        self._fade(1.0, 180)
        self._timer.start(ms)

    def _fade(self, target: float, duration: int):
        self._anim.stop()
        self._anim.setDuration(duration)
        self._anim.setStartValue(self._fx.opacity())
        self._anim.setEndValue(target)
        self._anim.start()

    def _on_anim_done(self):
        if self._fx.opacity() <= 0.01:
            self.hide()

    def reposition(self):
        par = self.parentWidget()
        if par is not None:
            self.move(max(8, par.width() - self.width() - 28),
                      max(8, par.height() - self.height() - 22))


class _Dot(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.color = QColor(TEXT_FAINT)
        self.setFixedSize(16, 16)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(qc(self.color, 60))
        p.drawEllipse(QPointF(8, 8), 7, 7)
        p.setBrush(self.color)
        p.drawEllipse(QPointF(8, 8), 4, 4)


class StatusDot(QWidget):
    """Coloured dot + text (e.g. status bar: ● EC connected · FW …)."""

    COLORS = {"ok": OK, "warn": WARN, "bad": BAD, "idle": TEXT_FAINT}

    def __init__(self, text: str = "", state: str = "idle", parent=None):
        super().__init__(parent)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(6, 0, 6, 0)
        lay.setSpacing(4)
        self._dot = _Dot(self)
        self._label = QLabel(text)
        lay.addWidget(self._dot)
        lay.addWidget(self._label)
        self.set_state(state, text)

    def set_state(self, state: str, text: str = None):
        self._dot.color = QColor(self.COLORS.get(state, TEXT_FAINT))
        self._dot.update()
        if text is not None:
            self._label.setText(text)
# ───────────────────────── dashboard / performance extras ─────────────────────────

class Sparkline(QWidget):
    """Rolling line chart (e.g. CPU temp). push(value) every refresh."""

    def __init__(self, maxlen: int = 60, color: str = ACCENT_HOVER, unit: str = "°C", parent=None):
        super().__init__(parent)
        self.data = deque(maxlen=maxlen)
        self.color = color
        self.unit = unit
        self.setMinimumHeight(70)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)

    def push(self, value: float):
        self.data.append(float(value))
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        pad = 8.0
        # faint guides
        gp = QPen(qc(BORDER, 200))
        gp.setWidthF(1.0)
        p.setPen(gp)
        for i in range(1, 4):
            y = h * i / 4
            p.drawLine(QPointF(0, y), QPointF(w, y))
        n = len(self.data)
        if n < 2:
            p.setPen(QColor(TEXT_FAINT))
            p.drawText(QRectF(0, 0, w, h), AL_C, "collecting…")
            return
        lo, hi = min(self.data), max(self.data)
        span = max(hi - lo, 20.0)
        mid = (hi + lo) / 2
        lo = mid - span / 2
        dx = (w - 2 * pad) / (n - 1)
        pts = [QPointF(pad + i * dx,
                       pad + (h - 2 * pad) * (1 - (v - lo) / span))
               for i, v in enumerate(self.data)]
        line = QPainterPath(pts[0])
        for pt in pts[1:]:
            line.lineTo(pt)
        area = QPainterPath(line)
        area.lineTo(QPointF(pts[-1].x(), h))
        area.lineTo(QPointF(pts[0].x(), h))
        area.closeSubpath()
        grad = QLinearGradient(0, 0, 0, h)
        grad.setColorAt(0.0, qc(self.color, 90))
        grad.setColorAt(1.0, qc(self.color, 0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(grad))
        p.drawPath(area)
        lp = QPen(QColor(self.color))
        lp.setWidthF(2.0)
        lp.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        lp.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(lp)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(line)
        last = pts[-1]
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(qc(self.color, 70))
        p.drawEllipse(last, 7, 7)
        p.setBrush(QColor("#ffffff"))
        p.drawEllipse(last, 3.2, 3.2)
        f = QFont(self.font())
        f.setPixelSize(12)
        f.setWeight(QFont.Weight.Bold)
        p.setFont(f)
        p.setPen(QColor(TEXT_DIM))
        p.drawText(QRectF(0, 2, w - 8, 16),
                   Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                   f"{self.data[-1]:.0f}{self.unit}")


class GovernorBand(_AnimatedValue):
    """Horizontal temperature zones with a gliding marker at the current temp.
    Draws only the real threshold values — no invented per-zone labels."""

    ZONES = ["#2f7d5b", OK, "#a4d65e", WARN, "#ff8a4a", BAD]

    def __init__(self, thresholds=(55, 68, 75, 78, 85), lo: float = 40.0, hi: float = 95.0, parent=None):
        super().__init__(parent, duration=500)
        self.thresholds = list(thresholds)
        self.lo = float(lo)
        self.hi = float(hi)
        self._display = self.lo
        self._have_value = False
        self.setMinimumHeight(86)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def set_temp(self, temp: float):
        temp = max(self.lo, min(self.hi, float(temp)))
        if not self._have_value:
            self._have_value = True
            self._jump_to(temp)
        else:
            self._animate_to(temp)

    def _x(self, v: float, x0: float, x1: float) -> float:
        return x0 + (x1 - x0) * (v - self.lo) / (self.hi - self.lo)
    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w = self.width()
        x0, x1 = 16.0, w - 16.0
        bar = QRectF(x0, 30, x1 - x0, 12)
        bounds = [self.lo] + self.thresholds + [self.hi]

        clip = QPainterPath()
        clip.addRoundedRect(bar, 6, 6)
        p.save()
        p.setClipPath(clip)
        p.setPen(Qt.PenStyle.NoPen)
        for i in range(len(bounds) - 1):
            a, b = bounds[i], bounds[i + 1]
            current = self._have_value and a <= self._display < b
            p.setBrush(qc(self.ZONES[i % len(self.ZONES)], 235 if current else 105))
            p.drawRect(QRectF(self._x(a, x0, x1), bar.top(),
                              self._x(b, x0, x1) - self._x(a, x0, x1) + 0.5, bar.height()))
        p.restore()

        # threshold ticks + labels
        f = QFont(self.font())
        f.setPixelSize(11)
        f.setWeight(QFont.Weight.DemiBold)
        p.setFont(f)
        for t in self.thresholds:
            x = self._x(t, x0, x1)
            p.setPen(QPen(qc(TEXT_FAINT, 200), 1.2))
            p.drawLine(QPointF(x, bar.bottom() + 2), QPointF(x, bar.bottom() + 7))
            p.setPen(QColor(TEXT_DIM))
            p.drawText(QRectF(x - 24, bar.bottom() + 9, 48, 16), AL_HC_VC, f"{t:g}°")

        if not self._have_value:
            return
        mx = self._x(self._display, x0, x1)
        col = QColor(temp_color(self._display))
        # marker line through bar
        mp = QPen(QColor("#ffffff"))
        mp.setWidthF(2.4)
        mp.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(mp)
        p.drawLine(QPointF(mx, bar.top() - 3), QPointF(mx, bar.bottom() + 3))
        # bubble with value
        bf = QFont(self.font())
        bf.setPixelSize(12)
        bf.setWeight(QFont.Weight.ExtraBold)
        p.setFont(bf)
        txt = f"{self._display:.0f}°C"
        bw = QFontMetrics(bf).horizontalAdvance(txt) + 16
        bx = max(2.0, min(w - bw - 2.0, mx - bw / 2))
        bubble = QRectF(bx, 0, bw, 20)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(col)
        p.drawRoundedRect(bubble, 8, 8)
        tri = QPainterPath(QPointF(mx - 5, 20))
        tri.lineTo(QPointF(mx + 5, 20))
        tri.lineTo(QPointF(mx, 26))
        tri.closeSubpath()
        p.drawPath(tri)
        p.setPen(QColor("#0e0f12"))
        p.drawText(bubble, AL_C, txt)


class KeyboardGlyph(_AnimatedValue):
    """Keyboard preview whose backlight glow follows the level (0..max)."""

    ROWS = [
        [1] * 15,
        [1.5] + [1] * 12 + [1.5],
        [1.8] + [1] * 11 + [2.2],
        [2.2] + [1] * 10 + [2.8],
        [1.3, 1.3, 1.3, 6.0, 1.3, 1.3, 1.3],
    ]

    def __init__(self, parent=None):
        super().__init__(parent, duration=350)
        self.setMinimumHeight(150)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)

    def set_level(self, level: int, max_level: int = 3):
        self._animate_to(max(0.0, min(1.0, level / float(max(1, max_level)))))
    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        b = self._display
        # backlight halo
        g = QRadialGradient(QPointF(w / 2, h / 2), max(w, h) * 0.55)
        g.setColorAt(0.0, qc("#ff3b5c", int(85 * b)))
        g.setColorAt(1.0, qc("#ff3b5c", 0))
        p.fillRect(self.rect(), QBrush(g))
        # chassis
        plate = QRectF(self.rect()).adjusted(8, 8, -8, -8)
        p.setPen(QPen(QColor(BORDER), 1.2))
        p.setBrush(QColor("#111216"))
        p.drawRoundedRect(plate, 12, 12)
        inner = plate.adjusted(14, 14, -14, -14)
        unit = inner.width() / 15.0
        kh = inner.height() / len(self.ROWS)
        gap = 4.0
        key_fill = mix("#1c1e26", "#ffd0d8", b * 0.85)
        key_edge = mix(BORDER_STRONG, "#ff3b5c", b)
        p.setPen(QPen(key_edge, 1.0))
        p.setBrush(key_fill)
        for ri, row in enumerate(self.ROWS):
            total = sum(row) * unit
            x = inner.left() + (inner.width() - total) / 2
            y = inner.top() + ri * kh
            for rel in row:
                kw = rel * unit
                p.drawRoundedRect(QRectF(x + gap / 2, y + gap / 2, kw - gap, kh - gap), 4, 4)
                x += kw


# ───────────────────────── button factories ─────────────────────────

def make_toggle(text: str):
    """Checkable action button (objectName 'action')."""
    b = QPushButton(text)
    b.setObjectName("action")
    b.setCheckable(True)
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    return b


def make_pill(text: str):
    """Checkable rounded pill (objectName 'pill')."""
    b = QPushButton(text)
    b.setObjectName("pill")
    b.setCheckable(True)
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    return b
def make_button(text: str):
    b = QPushButton(text)
    b.setObjectName("action")
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    return b


def make_switch(text: str = ""):
    return Switch(text)


def make_segmented(items):
    return SegmentedControl(items)


# ───────────────────────── threading + page base ─────────────────────────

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
        except Exception as e:
            self.failed.emit(str(e))


def _interpret(res):
    """(ok, message) from whatever a library write returned."""
    if isinstance(res, (tuple, list)) and len(res) >= 2 and isinstance(res[0], bool):
        return res[0], (str(res[1]) or "Applied")
    if isinstance(res, dict) and "ok" in res:
        return bool(res["ok"]), ("Applied" if res["ok"] else "Partial failure")
    return True, "Applied"
class Page(QWidget):
    """Base page: header helper, toast, serialized async writes with a status line."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._workers = []
        self.toast = Toast(self)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.toast.reposition()

    def notify(self, text: str, kind: str = "info"):
        self.toast.show_message(text, kind)

    def header(self, title: str, subtitle: str) -> QVBoxLayout:
        c = QVBoxLayout()
        c.setSpacing(2)
        t = QLabel(title)
        t.setObjectName("pageTitle")
        s = QLabel(subtitle)
        s.setObjectName("subLabel")
        c.addWidget(t)
        c.addWidget(s)
        return c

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
