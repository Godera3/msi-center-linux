"""Reusable widgets for the MSI Center UI: cards, gauges, async writes."""

from PyQt6.QtCore import Qt, QThread, pyqtSignal, QRectF
from PyQt6.QtGui import QColor, QPainter, QPen
from PyQt6.QtWidgets import (
    QFrame, QLabel, QVBoxLayout, QHBoxLayout, QProgressBar, QWidget, QSizePolicy,
)

from .theme import OK, WARN, BAD, TEXT_DIM


class Card(QFrame):
    def __init__(self, title: str = "", parent=None):
        super().__init__(parent)
        self.setObjectName("card")
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(18, 16, 18, 16)
        self._layout.setSpacing(10)
        if title:
            t = QLabel(title)
            t.setObjectName("cardTitle")
            self._layout.addWidget(t)

    def body(self) -> QVBoxLayout:
        return self._layout


class StatBlock(QFrame):
    """Big value + unit + caption."""

    def __init__(self, caption: str, unit: str = "", parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(2)
        self.caption = QLabel(caption.upper())
        self.caption.setObjectName("cardTitle")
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


def temp_color(t: float) -> str:
    if t >= 80:
        return BAD
    if t >= 60:
        return WARN
    return OK


class TempGauge(QWidget):
    """270° arc gauge for temperatures. Color shifts green → amber → red."""

    def __init__(self, caption: str, unit: str = "°C", max_value: float = 100.0, parent=None):
        super().__init__(parent)
        self.caption = caption
        self.unit = unit
        self.max_value = max_value
        self.value = 0.0
        self.sub = ""
        self.setMinimumSize(150, 140)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    def set_value(self, value: float, sub: str = ""):
        self.value = value
        self.sub = sub
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        side = min(w, h - 34)
        rect = QRectF((w - side) / 2, 2, side, side)

        track = QPen(QColor("#262932"))
        track.setWidth(11)
        track.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(track)
        p.drawArc(rect, 135 * 16, 270 * 16)

        frac = max(0.0, min(1.0, self.value / self.max_value))
        col = QPen(QColor(temp_color(self.value)))
        col.setWidth(11)
        col.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(col)
        p.drawArc(rect, 135 * 16, int(frac * 270 * 16))

        p.setPen(QColor("#eceef2"))
        f = p.font()
        f.setPointSize(26)
        f.setWeight(800)
        p.setFont(f)
        p.drawText(rect, Qt.AlignmentFlag.AlignCenter,
                   f"{self.value:.0f}{self.unit}")

        p.setPen(QColor(TEXT_DIM))
        f.setPointSize(10)
        f.setWeight(600)
        p.setFont(f)
        cap_rect = QRectF(0, h - 30, w, 28)
        p.drawText(cap_rect, Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop,
                   self.caption.upper())
        if self.sub:
            p.drawText(cap_rect.adjusted(0, 13, 0, 0),
                       Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop, self.sub)


class Meter(QWidget):
    """Caption + progress bar + value line (fan RPM, battery, …)."""

    def __init__(self, caption: str, parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)
        self.caption = QLabel(caption.upper())
        self.caption.setObjectName("cardTitle")
        self.bar = QProgressBar()
        self.bar.setRange(0, 100)
        self.bar.setTextVisible(False)
        self.value = QLabel("—")
        self.value.setObjectName("bigValue")
        self.value.setStyleSheet("font-size: 24px;")
        self.sub = QLabel("")
        self.sub.setObjectName("subLabel")
        lay.addWidget(self.caption)
        lay.addWidget(self.bar)
        lay.addWidget(self.value)
        lay.addWidget(self.sub)

    def set(self, fraction: float, value_text: str, sub: str = ""):
        self.bar.setValue(int(max(0.0, min(1.0, fraction)) * 100))
        self.value.setText(value_text)
        self.sub.setText(sub)


def hrow(*widgets, spacing=12):
    row = QHBoxLayout()
    row.setSpacing(spacing)
    for w in widgets:
        row.addWidget(w)
    return row


def make_toggle(text: str):
    """Checkable action button (objectName 'action')."""
    from PyQt6.QtWidgets import QPushButton
    b = QPushButton(text)
    b.setObjectName("action")
    b.setCheckable(True)
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    return b


def make_pill(text: str):
    """Checkable rounded pill (objectName 'pill')."""
    from PyQt6.QtWidgets import QPushButton
    b = QPushButton(text)
    b.setObjectName("pill")
    b.setCheckable(True)
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    return b


def make_button(text: str):
    from PyQt6.QtWidgets import QPushButton
    b = QPushButton(text)
    b.setObjectName("action")
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    return b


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


class Page(QWidget):
    """Base page: header helpers + serialized async writes with a status line."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._workers = []

    def header(self, title: str, subtitle: str) -> QVBoxLayout:
        c = QVBoxLayout()
        t = QLabel(title)
        t.setObjectName("pageTitle")
        s = QLabel(subtitle)
        s.setObjectName("subLabel")
        c.addWidget(t)
        c.addWidget(s)
        return c

    def async_write(self, fn, status_label: QLabel, on_done=None, busy_text="Applying…"):
        """Run fn() in a worker; report errors on status_label; refresh after."""
        old = status_label.text()
        status_label.setText(busy_text)

        def _fail(msg):
            status_label.setText(f"failed: {msg}")

        def _done(res):
            if on_done:
                on_done(res)
            self.refresh()

        w = Worker(fn, self)
        w.failed.connect(_fail)
        w.done.connect(_done)
        self._workers.append(w)
        w.start()

    def refresh(self):
        pass

    def shutdown(self):
        """Stop background workers before the window is destroyed."""
        for w in self._workers:
            if w.isRunning():
                w.wait(3000)
                if w.isRunning():
                    w.terminate()
        self._workers.clear()
