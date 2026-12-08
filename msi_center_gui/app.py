"""MSI Center for Linux — main window."""

import sys

from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QHBoxLayout, QVBoxLayout,
    QLabel, QPushButton, QButtonGroup, QStackedWidget,
)

from . import __version__
from .theme import STYLESHEET
from .pages_monitor import DashboardPage, DiagnosticsPage
from .pages_control import PerformancePage, BatteryPage, KeyboardPage, DisplayPage

PAGES = [
    ("Dashboard", DashboardPage),
    ("Performance", PerformancePage),
    ("Battery", BatteryPage),
    ("Keyboard", KeyboardPage),
    ("Display", DisplayPage),
    ("Diagnostics", DiagnosticsPage),
]


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("MSI Center")
        self.setMinimumSize(920, 600)
        self.resize(1060, 700)
        self.setStyleSheet(STYLESHEET)

        central = QWidget()
        self.setCentralWidget(central)
        layout = QHBoxLayout(central)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # Sidebar
        sidebar = QWidget()
        sidebar.setObjectName("sidebar")
        sidebar.setFixedWidth(218)
        side = QVBoxLayout(sidebar)
        side.setContentsMargins(0, 0, 0, 0)
        side.setSpacing(2)

        title = QLabel("MSI CENTER")
        title.setObjectName("appTitle")
        subtitle = QLabel("FOR LINUX")
        subtitle.setObjectName("appSubtitle")
        side.addWidget(title)
        side.addWidget(subtitle)

        self.nav_group = QButtonGroup(self)
        self.stack = QStackedWidget()
        for i, (name, cls) in enumerate(PAGES):
            btn = QPushButton(name)
            btn.setObjectName("navBtn")
            btn.setCheckable(True)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda checked=False, idx=i: self.switch_to(idx))
            self.nav_group.addButton(btn, i)
            side.addWidget(btn)
            self.stack.addWidget(cls())

        side.addStretch(1)
        version = QLabel(f"v{__version__}")
        version.setObjectName("subLabel")
        version.setContentsMargins(18, 0, 0, 14)
        side.addWidget(version)

        layout.addWidget(sidebar)
        layout.addWidget(self.stack, 1)

        self.nav_group.button(0).setChecked(True)

        # Live refresh: dashboard + battery page
        self._timer = QTimer(self)
        self._timer.timeout.connect(self.refresh_visible)
        self._timer.start(2000)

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


def main():
    app = QApplication(sys.argv)
    app.setApplicationName("msi-center-linux")
    app.setDesktopFileName("msi-center-linux")
    win = MainWindow()
    win.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
