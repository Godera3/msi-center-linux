"""MSI Center for Linux — main window ("Cockpit" edition).

    msi-center-gui                         normal run (talks to the real EC)
    msi-center-gui --demo                  fake EC / sensors, no hardware, no root
    msi-center-gui --demo --screenshot out.png [--page dashboard]
    msi-center-gui --demo --screenshot-all DIR      (one PNG per page, offscreen)

Pages are imported *after* the demo backend is installed, so the very same
page code runs against real or fake data.
"""

from __future__ import annotations

import argparse
import importlib
import os
import sys
import time

from PyQt6.QtCore import QRectF, QSize, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QGuiApplication, QKeySequence, QLinearGradient, QPainter, QPen, QPixmap, QShortcut
from PyQt6.QtWidgets import QApplication, QHBoxLayout, QMainWindow, QVBoxLayout, QWidget

from . import __version__, fx, theme
from .icons import draw_icon
from .theme import (
    BG, CRIMSON, CRIMSON_HI, CRIMSON_LO, GREEN, HAIR, SURFACE, TEXT, TEXT_DIM, TEXT_FAINT, mix, qc,
)
from .widgets import AL_C, AL_L, AL_R, Card, Chip, Label, Page, StatusLight, Tween, draw_text, rounded

# (title, icon, module, class)
PAGES = [
    ("Dashboard", "gauge", "pages_monitor", "DashboardPage"),
    ("Performance", "chip", "pages_performance", "PerformancePage"),
    ("Battery", "battery", "pages_battery", "BatteryPage"),
    ("Keyboard", "keyboard", "pages_keyboard", "KeyboardPage"),
    ("Display", "monitor", "pages_display", "DisplayPage"),
    ("Diagnostics", "pulse", "pages_monitor", "DiagnosticsPage"),
]
PAGE_KEYS = [p[0].lower() for p in PAGES]


# ═════════════════════════════ sidebar ═════════════════════════════


class Sidebar(QWidget):
    """Brand block + nav. A crimson indicator glides between items; the
    active item is the only crimson thing on the rail."""

    selected = pyqtSignal(int)

    ITEM_H = 42
    GAP = 4
    TOP = 96

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedWidth(theme.SIDEBAR_W)
        self._index = 0
        self._hover = -1
        self._pos = Tween(self, 0.0, 220)
        self._hov = [Tween(self, 0.0, 150) for _ in PAGES]
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    def _rect(self, i, frac=None):
        y = self.TOP + (i if frac is None else frac) * (self.ITEM_H + self.GAP)
        return QRectF(10, y, self.width() - 20, self.ITEM_H)

    def set_index(self, i: int, animate: bool = True):
        if i == self._index:
            return
        self._index = i
        if animate and self.isVisible():
            self._pos.to(float(i))
        else:
            self._pos.jump(float(i))
        self.update()

    def _hit(self, pos):
        for i in range(len(PAGES)):
            if self._rect(i).contains(pos):
                return i
        return -1

    def mouseMoveEvent(self, e):
        i = self._hit(e.position())
        if i != self._hover:
            if self._hover >= 0:
                self._hov[self._hover].to(0.0)
            if i >= 0:
                self._hov[i].to(1.0)
            self._hover = i
            self.setCursor(Qt.CursorShape.PointingHandCursor if i >= 0 else Qt.CursorShape.ArrowCursor)

    def leaveEvent(self, e):
        if self._hover >= 0:
            self._hov[self._hover].to(0.0)
        self._hover = -1

    def mousePressEvent(self, e):
        i = self._hit(e.position())
        if e.button() == Qt.MouseButton.LeftButton and i >= 0:
            self.selected.emit(i)

    def keyPressEvent(self, e):
        d = {Qt.Key.Key_Down: 1, Qt.Key.Key_Up: -1}.get(e.key())
        if d:
            self.selected.emit(max(0, min(len(PAGES) - 1, self._index + d)))
        else:
            super().keyPressEvent(e)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        p.fillRect(self.rect(), QColor(SURFACE))
        p.setPen(QPen(QColor(HAIR), 1.0))
        p.drawLine(w - 1, 0, w - 1, h)

        # ── brand ──
        badge = QRectF(18, 20, 46, 32)
        g = QLinearGradient(0, badge.top(), 0, badge.bottom())
        g.setColorAt(0.0, QColor(CRIMSON_HI))
        g.setColorAt(1.0, QColor(CRIMSON_LO))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(qc(CRIMSON, 60))
        p.drawRoundedRect(badge.adjusted(-3, -3, 3, 3), 9, 9)
        p.setBrush(g)
        p.drawRoundedRect(badge, 7, 7)
        draw_text(p, badge, "MSI", theme.font("display", 20, theme.W_XBOLD, 1.6), "#ffffff", AL_C)
        draw_text(p, QRectF(74, 18, w - 80, 20), "MSI CENTER", theme.font("display", 17, theme.W_BOLD, 1.4), TEXT, AL_L)
        draw_text(p, QRectF(74, 36, w - 80, 16), "FOR LINUX", theme.font("body", 9.5, theme.W_BOLD, 2.6), TEXT_DIM, AL_L)
        p.setPen(QPen(QColor(HAIR), 1.0))
        p.drawLine(18, 70, w - 18, 70)
        draw_text(p, QRectF(20, 76, w - 40, 14), "NAVIGATE", theme.font("body", 9.5, theme.W_BOLD, 2.0), TEXT_FAINT, AL_L)

        # ── active plate + indicator ──
        fr = self._rect(0, self._pos.value)
        p.setPen(Qt.PenStyle.NoPen)
        wash = QLinearGradient(fr.left(), 0, fr.right(), 0)
        wash.setColorAt(0.0, qc(CRIMSON, 46))
        wash.setColorAt(1.0, qc(CRIMSON, 6))
        p.setBrush(wash)
        p.drawRoundedRect(fr, 9, 9)
        p.setBrush(qc(CRIMSON_HI, 70))
        p.drawRoundedRect(QRectF(fr.left() - 4, fr.top() + 9, 8, fr.height() - 18), 4, 4)
        p.setBrush(QColor(CRIMSON_HI))
        p.drawRoundedRect(QRectF(fr.left() - 1, fr.top() + 10, 3.2, fr.height() - 20), 1.6, 1.6)

        # ── items ──
        nf = theme.font("body", 13.5, theme.W_SEMI, 0.2)
        kf = theme.font("mono", 9.5, theme.W_REG)
        for i, (name, icon, _m, _c) in enumerate(PAGES):
            r = self._rect(i)
            near = max(0.0, 1.0 - abs(self._pos.value - i))      # 1 when the plate sits on it
            hov = self._hov[i].value
            if hov > 0.01 and near < 0.99:
                p.setBrush(qc("#ffffff", int(10 * hov)))
                p.drawRoundedRect(r, 9, 9)
            col = mix(mix(TEXT_DIM, TEXT, hov), TEXT, near)
            icol = mix(mix(TEXT_DIM, TEXT, hov), CRIMSON_HI, near)
            draw_icon(p, icon, QRectF(r.left() + 14, r.center().y() - 10, 20, 20), icol, 1.7)
            draw_text(p, QRectF(r.left() + 46, r.top(), r.width() - 80, r.height()), name, nf, col, AL_L)
            draw_text(p, QRectF(r.right() - 36, r.top(), 28, r.height()), f"^{i + 1}", kf, TEXT_FAINT, AL_R)

        if self.hasFocus():
            p.setPen(QPen(qc(CRIMSON_HI, 130), 1.2, Qt.PenStyle.DotLine))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(self._rect(self._index).adjusted(-1, -1, 1, 1), 9, 9)

        draw_text(p, QRectF(20, h - 34, w - 40, 16), (f"v{__version__} · msi-ec" if __version__[:1].isdigit() else f"{__version__} build · msi-ec"),
                  theme.font("mono", 10, theme.W_REG), TEXT_FAINT, AL_L)


# ═════════════════════════════ status strip ═════════════════════════════


class StatusStrip(QWidget):
    def __init__(self, demo_mode: bool, parent=None):
        super().__init__(parent)
        self.setFixedHeight(theme.STATUS_H)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(14, 0, 14, 0)
        lay.setSpacing(8)
        self.light = StatusLight(TEXT_FAINT)
        self.ec_text = Label("EC: probing…", "mono")
        lay.addWidget(self.light)
        lay.addWidget(self.ec_text)
        lay.addStretch(1)
        self.msg = Label("", "mono")
        lay.addWidget(self.msg)
        if demo_mode:
            lay.addWidget(Chip("DEMO DATA", "accent"))
        self._msg_timer = QTimer(self)
        self._msg_timer.setSingleShot(True)
        self._msg_timer.timeout.connect(lambda: self.msg.setText(""))

    def set_ec(self, ok: bool, text: str):
        self.light.set_state(GREEN if ok else CRIMSON_HI)
        self.ec_text.setText(text)

    def flash(self, text: str, ms: int = 2500):
        self.msg.setText(text)
        self._msg_timer.start(ms)

    def paintEvent(self, event):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(SURFACE))
        p.setPen(QPen(QColor(HAIR), 1.0))
        p.drawLine(0, 0, self.width(), 0)


# ═════════════════════════════ page host with crossfade ═════════════════════════════


class _Ghost(QWidget):
    """Snapshot of the outgoing page, fading away on top of the new one."""

    def __init__(self, host: QWidget, pm: QPixmap):
        super().__init__(host)
        self._pm = pm
        self._t = Tween(self, 1.0, 200, on_change=self.update)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setGeometry(host.rect())
        self.raise_()
        self.show()
        self._t.to(0.0)
        QTimer.singleShot(230, self._done)

    def _done(self):
        self.hide()
        self.deleteLater()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setOpacity(max(0.0, self._t.value))
        p.drawPixmap(0, 0, self._pm)


class PageHost(QWidget):
    """Holds every page; shows one. Switching crossfades via a ghost snapshot
    (no QGraphicsEffect, so animated gauges never go through an offscreen buffer)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.pages = []
        self._index = -1

    def add(self, page: QWidget):
        page.setParent(self)
        page.setGeometry(self.rect())
        page.hide()
        self.pages.append(page)

    def current(self):
        return self.pages[self._index] if 0 <= self._index < len(self.pages) else None

    def set_index(self, i: int, animate: bool = True):
        if i == self._index:
            return
        old = self.current()
        pm = old.grab() if (old is not None and animate and self.isVisible()) else None
        if old is not None:
            old.hide()
        self._index = i
        new = self.pages[i]
        new.setGeometry(self.rect())
        new.show()
        if pm is not None:
            _Ghost(self, pm)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        for pg in self.pages:
            pg.setGeometry(self.rect())


class _Unavailable(Page):
    """Stand-in when a page fails to construct: the app still opens."""

    def __init__(self, name: str, error: str, parent=None):
        super().__init__(parent)
        lay = self.scrolled_root()
        lay.addWidget(self.header(name, "This page could not be loaded"))
        card = Card("Unavailable", hero=True)
        card.body().addWidget(Label(error, "mono", wrap=True))
        lay.addWidget(card)
        lay.addStretch(1)


# ═════════════════════════════ main window ═════════════════════════════


class MainWindow(QMainWindow):
    def __init__(self, demo_mode: bool = False):
        super().__init__()
        self.setWindowTitle("MSI Center")
        self.setMinimumSize(1000, 640)
        self.resize(1120, 740)
        self._demo = demo_mode

        central = QWidget()
        central.setAutoFillBackground(True)
        pal = central.palette()
        pal.setColor(central.backgroundRole(), QColor(BG))
        central.setPalette(pal)
        self.setCentralWidget(central)
        outer = QVBoxLayout(central)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        body = QHBoxLayout()
        body.setSpacing(0)
        outer.addLayout(body, 1)

        self.sidebar = Sidebar()
        self.sidebar.selected.connect(self.switch_to)
        body.addWidget(self.sidebar)
        self.host = PageHost()
        body.addWidget(self.host, 1)
        self.strip = StatusStrip(demo_mode)
        outer.addWidget(self.strip)

        for name, _icon, mod, cls in PAGES:
            try:
                module = importlib.import_module(f".{mod}", __package__)
                page = getattr(module, cls)()
            except Exception as e:        # a broken page must not take the app down
                page = _Unavailable(name, f"{type(e).__name__}: {e}")
            self.host.add(page)
        self.host.set_index(0, animate=False)

        for i in range(len(PAGES)):
            sc = QShortcut(QKeySequence(f"Ctrl+{i + 1}"), self)
            sc.activated.connect(lambda i=i: self.switch_to(i))

        self._probe_ec()
        self._timer = QTimer(self)
        self._timer.timeout.connect(self.refresh_visible)
        self._timer.start(2000)

    def _probe_ec(self):
        try:
            from msi_center_linux.ec import MSIECController
            ec = MSIECController()
            self.strip.set_ec(True, f"EC connected · FW {ec.fw_version}")
            self.strip.flash("ready")
        except Exception as e:
            self.strip.set_ec(False, f"EC unavailable ({e})")
            self.strip.flash("msi-ec not available — read-only mode will fail", 6000)

    def switch_to(self, index: int, animate: bool = True):
        if index == self.host._index:
            return
        self.sidebar.set_index(index, animate)
        self.host.set_index(index, animate)
        page = self.host.current()
        refresh = getattr(page, "refresh", None)
        if callable(refresh):
            try:
                refresh()
            except Exception:
                pass

    def refresh_visible(self):
        page = self.host.current()
        refresh = getattr(page, "refresh", None)
        if callable(refresh):
            try:
                refresh()
            except Exception:
                pass

    def closeEvent(self, event):
        self._timer.stop()
        # Stop page workers (diagnostics collector, governor, etc.) or Qt aborts on teardown.
        for page in self.host.pages:
            shutdown = getattr(page, "shutdown", None)
            if callable(shutdown):
                shutdown()
        super().closeEvent(event)


# ═════════════════════════════ entry point ═════════════════════════════


def _pump(app: QApplication, ms: int):
    end = time.monotonic() + ms / 1000.0
    while time.monotonic() < end:
        app.processEvents()
        time.sleep(0.008)


def _shoot(app, win: MainWindow, index: int, path: str, settle_ms: int):
    win.switch_to(index, animate=False)
    _pump(app, settle_ms)
    win.refresh_visible()
    _pump(app, 500)
    pm = win.grab()
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    if not pm.save(path):
        raise SystemExit(f"could not write {path}")
    print(f"screenshot: {path}  ({pm.width()}x{pm.height()})", flush=True)


def _parse(argv):
    ap = argparse.ArgumentParser(prog="msi-center-gui", description="MSI Center for Linux")
    ap.add_argument("--demo", action="store_true", help="fake EC / sensor data; no hardware needed")
    ap.add_argument("--screenshot", metavar="PNG", help="render one page offscreen to PNG and exit")
    ap.add_argument("--screenshot-all", metavar="DIR", help="render every page to DIR/NN-name.png and exit")
    ap.add_argument("--page", default="dashboard", choices=PAGE_KEYS, help="page for --screenshot")
    ap.add_argument("--size", default="1120x740", help="window size for screenshots (WxH)")
    ap.add_argument("--settle", type=int, default=2600, help="ms to let animations settle before a screenshot")
    return ap.parse_known_args(argv)


def main(argv=None):
    args, qt_args = _parse(sys.argv[1:] if argv is None else argv)
    shooting = bool(args.screenshot or args.screenshot_all)
    if shooting:
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    if args.demo:
        from . import demo
        demo.install(frozen=shooting)

    app = QApplication([sys.argv[0]] + qt_args)
    app.setApplicationName("msi-center-linux")
    app.setDesktopFileName("msi-center-linux")
    theme.install(app)
    from PyQt6.QtGui import QIcon
    icon = QIcon("/usr/share/pixmaps/msi-center-linux.png")
    if not icon.isNull():
        app.setWindowIcon(icon)

    win = MainWindow(demo_mode=args.demo)
    try:
        w, h = (int(x) for x in args.size.lower().split("x"))
        win.resize(w, h)
    except ValueError:
        pass
    win.show()

    if shooting:
        if args.screenshot_all:
            for i, (name, *_rest) in enumerate(PAGES):
                _shoot(app, win, i, os.path.join(args.screenshot_all, f"{i + 1:02d}-{name.lower()}.png"),
                       args.settle)
        else:
            _shoot(app, win, PAGE_KEYS.index(args.page), args.screenshot, args.settle)
        win.close()
        return 0
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
