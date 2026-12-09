"""MSI Center for Linux — main window."""

import sys

from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QHBoxLayout, QVBoxLayout,
    QLabel, QPushButton, QButtonGroup, QStackedWidget, QStatusBar,
)

from . import __version__
from .theme import STYLESHEET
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
        side.addWidget(badge)

        title = QLabel("MSI CENTER")
        title.setObjectName("appTitle")
        subtitle = QLabel("FOR LINUX")
        subtitle.setObjectName("appSubtitle")
        side.addWidget(title)
        side.addWidget(subtitle)
        side.addSpacing(10)

        self.nav_group = QButtonGroup(self)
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
        side.addWidget(version)

        layout.addWidget(sidebar)
        layout.addWidget(self.stack, 1)

        self.nav_group.button(0).setChecked(True)

        # ── status bar ──
        self.status = QStatusBar()
        self.setStatusBar(self.status)
        self.ec_label = QLabel("EC: probing…")
        self.status.addWidget(self.ec_label, 1)
        self.status.showMessage("ready")

        self._probe_ec()

        # Live refresh of the visible page
        self._timer = QTimer(self)
        self._timer.timeout.connect(self.refresh_visible)
        self._timer.start(2000)

    def _probe_ec(self):
        try:
            from msi_center_linux.ec import MSIECController
            ec = MSIECController()
            self.ec_label.setText(f"EC: connected · FW {ec.fw_version}")
            self.status.showMessage("ready")
        except Exception as e:
            self.ec_label.setText(f"EC: unavailable ({e})")
            self.status.showMessage("msi-ec not available — read-only mode will fail")

    def switch_to(self, index: int):
        self.stack.setCurrentIndex(index)
        page = self.stack.widget(index)
        refresh = getattr(page, "refresh", None)
        if callable(refresh):
            refresh()

    def refresh_visible(self):
        page = self.stack.currentWidget()
        refresh = getattr(page, "refresh", None)
        if callable(refresh):
            try:
                refresh()
            except Exception:
                pass

    def closeEvent(self, event):
        # Stop page workers (diagnostics collector etc.) or Qt aborts on teardown.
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
