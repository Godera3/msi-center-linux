"""MSI Center for Linux — main window (visual overhaul, behavior unchanged)."""

import sys

from PyQt6.QtCore import Qt, QTimer, QPropertyAnimation, QEasingCurve
from PyQt6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QHBoxLayout, QVBoxLayout,
    QLabel, QPushButton, QButtonGroup, QStackedWidget, QStatusBar,
    QGraphicsOpacityEffect,
)

from . import __version__
from .theme import STYLESHEET
from .widgets import StatusDot, set_tracking
from .pages_monitor import DashboardPage, DiagnosticsPage
from .pages_performance import PerformancePage
from .pages_battery import BatteryPage
from .pages_keyboard import KeyboardPage
from .pages_display import DisplayPage

# DejaVu-covered glyphs so icons render without an emoji font.
PAGES = [
    ("⌂", "Dashboard", DashboardPage),
    ("⚙", "Performance", PerformancePage),
    ("▮", "Battery", BatteryPage),
    ("⌨", "Keyboard", KeyboardPage),
    ("☀", "Display", DisplayPage),
    ("✚", "Diagnostics", DiagnosticsPage),
]


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("MSI Center")
        self.setMinimumSize(1000, 640)
        self.resize(1120, 740)
        self.setStyleSheet(STYLESHEET)
        self._fade = None

        central = QWidget()
        self.setCentralWidget(central)
        layout = QHBoxLayout(central)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # ── sidebar ──
        sidebar = QWidget()
        sidebar.setObjectName("sidebar")
        sidebar.setFixedWidth(224)
        side = QVBoxLayout(sidebar)
        side.setContentsMargins(14, 18, 10, 12)
        side.setSpacing(4)

        badge = QLabel("MSI")
        badge.setObjectName("logoBadge")
        badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        set_tracking(badge, 3.0)
        side.addWidget(badge)

        title = QLabel("MSI CENTER")
        title.setObjectName("appTitle")
        subtitle = QLabel("FOR LINUX")
        subtitle.setObjectName("appSubtitle")
        set_tracking(subtitle, 2.6)
        side.addWidget(title)
        side.addWidget(subtitle)
        side.addSpacing(6)

        self.nav_group = QButtonGroup(self)
        self.nav_group.setExclusive(True)
        self.stack = QStackedWidget()
        for i, (icon, name, cls) in enumerate(PAGES):
            btn = QPushButton(f"  {icon}   {name}")
            btn.setObjectName("navBtn")
            btn.setCheckable(True)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda checked=False, idx=i: self.switch_to(idx))
            self.nav_group.addButton(btn, i)
            side.addWidget(btn)
            self.stack.addWidget(cls())

        side.addStretch(1)
        version = QLabel(f"v{__version__} · msi-ec")
        version.setObjectName("subLabel")
        version.setContentsMargins(6, 0, 0, 0)
        side.addWidget(version)

        layout.addWidget(sidebar)
        layout.addWidget(self.stack, 1)

        self.nav_group.button(0).setChecked(True)
        # ── status bar ──
        self.status = QStatusBar()
        self.status.setSizeGripEnabled(False)
        self.setStatusBar(self.status)
        self.ec_dot = StatusDot("EC: probing…", "idle")
        self.status.addPermanentWidget(self.ec_dot)  # right side, permanent
        self.status.showMessage("ready", 2000)  # temporary message on left

        self._probe_ec()

        # Live refresh of the visible page
        self._timer = QTimer(self)
        self._timer.timeout.connect(self.refresh_visible)
        self._timer.start(2000)

    def _probe_ec(self):
        try:
            from msi_center_linux.ec import MSIECController
            ec = MSIECController()
            self.ec_dot.set_state("ok", f"EC connected · FW {ec.fw_version}")
            self.status.showMessage("ready")
        except Exception as e:
            self.ec_dot.set_state("bad", f"EC unavailable ({e})")
            self.status.showMessage("msi-ec not available — read-only mode will fail")
    def switch_to(self, index: int):
        if index == self.stack.currentIndex():
            return
        self.stack.setCurrentIndex(index)
        page = self.stack.widget(index)
        refresh = getattr(page, "refresh", None)
        if callable(refresh):
            refresh()
        self._fade_in()

    def _fade_in(self):
        """Short opacity fade on the page area; the effect is removed afterwards
        so the animated gauges don't render through an offscreen buffer."""
        if self._fade is not None:
            self._fade.stop()
            self._fade = None
        effect = QGraphicsOpacityEffect(self.stack)
        effect.setOpacity(0.0)
        self.stack.setGraphicsEffect(effect)
        anim = QPropertyAnimation(effect, b"opacity", self)
        anim.setDuration(170)
        anim.setStartValue(0.0)
        anim.setEndValue(1.0)
        anim.setEasingCurve(QEasingCurve.Type.OutCubic)

        def _cleanup():
            if self._fade is anim:
                self.stack.setGraphicsEffect(None)
                self._fade = None
            anim.deleteLater()

        anim.finished.connect(_cleanup)
        self._fade = anim
        anim.start()
    def refresh_visible(self):
        page = self.stack.currentWidget()
        refresh = getattr(page, "refresh", None)
        if callable(refresh):
            try:
                refresh()
            except Exception:
                pass

    def closeEvent(self, event):
        self._timer.stop()
        if self._fade is not None:
            self._fade.stop()
        # Stop page workers (diagnostics collector, governor, etc.) or Qt aborts on teardown.
        for i in range(self.stack.count()):
            page = self.stack.widget(i)
            shutdown = getattr(page, "shutdown", None)
            if callable(shutdown):
                shutdown()
        super().closeEvent(event)


def main():
    app = QApplication(sys.argv)
    app.setApplicationName("msi-center-linux")
    app.setDesktopFileName("msi-center-linux")
    from PyQt6.QtGui import QIcon
    icon = QIcon("/usr/share/pixmaps/msi-center-linux.png")
    if not icon.isNull():
        app.setWindowIcon(icon)
    win = MainWindow()
    win.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
