#!/usr/bin/env python3
"""
MSI keyboard backlight control (Mystic Light subset) for laptops exposing
/sys/class/leds/msiacpi::kbd_backlight.

This hardware (e.g. MSI Katana 15 B13VFK / MS-1585) provides a single-zone
backlight with brightness levels 0..3, not per-key RGB. Reads are unprivileged;
writes require root, so level changes are applied via pkexec.
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

LED_DIR = Path("/sys/class/leds/msiacpi::kbd_backlight")
BRIGHTNESS_PATH = LED_DIR / "brightness"
MAX_BRIGHTNESS_PATH = LED_DIR / "max_brightness"

LEVEL_LABELS = {
    0: "Off",
    1: "Low",
    2: "Medium",
    3: "High",
}


def is_supported() -> bool:
    return BRIGHTNESS_PATH.exists() and MAX_BRIGHTNESS_PATH.exists()


def read_int(path: Path) -> int:
    return int(path.read_text(encoding="utf-8").strip())


def read_brightness() -> int:
    return read_int(BRIGHTNESS_PATH)


def read_max_brightness() -> int:
    return read_int(MAX_BRIGHTNESS_PATH)


def level_label(level: int, max_level: int) -> str:
    if max_level == 3 and level in LEVEL_LABELS:
        return LEVEL_LABELS[level]
    return f"Level {level}"


def set_brightness(level: int) -> tuple[bool, str]:
    """Apply brightness via pkexec (sysfs is root-writable)."""
    max_level = read_max_brightness()
    if not 0 <= level <= max_level:
        return False, f"Brightness must be between 0 and {max_level}."

    cmd = ["pkexec", "tee", str(BRIGHTNESS_PATH)]
    try:
        proc = subprocess.run(
            cmd,
            input=f"{level}\n",
            text=True,
            capture_output=True,
            timeout=60,
        )
    except FileNotFoundError:
        return False, "pkexec not found; cannot request administrator access."
    except subprocess.TimeoutExpired:
        return False, "Authentication timed out."
    except Exception as exc:  # pragma: no cover - defensive
        return False, str(exc)

    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout or "").strip()
        if proc.returncode == 126:
            return False, "Administrator access was denied."
        if err:
            return False, err
        return False, f"Failed to set brightness (exit {proc.returncode})."

    try:
        current = read_brightness()
    except Exception:
        current = level
    if current != level:
        return False, f"Write completed but brightness reads back as {current}."
    return True, ""


def run_cli(args: argparse.Namespace) -> int:
    if not is_supported():
        print("msiacpi keyboard backlight not found on this system.", file=sys.stderr)
        return 2
    if args.set is None:
        cur = read_brightness()
        mx = read_max_brightness()
        print(f"{cur}/{mx} ({level_label(cur, mx)})")
        return 0
    ok, err = set_brightness(args.set)
    if not ok:
        print(err, file=sys.stderr)
        return 1
    cur = read_brightness()
    mx = read_max_brightness()
    print(f"Set to {cur}/{mx} ({level_label(cur, mx)})")
    return 0


def run_gui() -> int:
    from PyQt6.QtCore import Qt, QTimer
    from PyQt6.QtGui import QFont
    from PyQt6.QtWidgets import (
        QApplication,
        QFrame,
        QHBoxLayout,
        QLabel,
        QMainWindow,
        QMessageBox,
        QPushButton,
        QSlider,
        QVBoxLayout,
        QWidget,
    )

    class MainWindow(QMainWindow):
        def __init__(self) -> None:
            super().__init__()
            self.setWindowTitle("MSI Keyboard Backlight")
            self.setMinimumSize(420, 280)
            self._busy = False
            self._max = 3

            central = QWidget()
            self.setCentralWidget(central)
            root = QVBoxLayout(central)
            root.setContentsMargins(20, 20, 20, 20)
            root.setSpacing(14)

            title = QLabel("Keyboard Backlight")
            title_font = QFont()
            title_font.setPointSize(15)
            title_font.setBold(True)
            title.setFont(title_font)
            root.addWidget(title)

            subtitle = QLabel(
                "MSI laptop single-zone backlight (msiacpi::kbd_backlight).\n"
                "This hardware exposes brightness levels, not per-key RGB effects."
            )
            subtitle.setWordWrap(True)
            subtitle.setStyleSheet("color: #555;")
            root.addWidget(subtitle)

            card = QFrame()
            card.setFrameShape(QFrame.Shape.StyledPanel)
            card_layout = QVBoxLayout(card)
            card_layout.setContentsMargins(16, 16, 16, 16)
            card_layout.setSpacing(12)
            root.addWidget(card)

            self.status_label = QLabel("")
            self.status_label.setStyleSheet("font-size: 13px; font-weight: 600;")
            card_layout.addWidget(self.status_label)

            self.slider = QSlider(Qt.Orientation.Horizontal)
            self.slider.setMinimum(0)
            self.slider.setMaximum(3)
            self.slider.setTickPosition(QSlider.TickPosition.TicksBelow)
            self.slider.setTickInterval(1)
            self.slider.setSingleStep(1)
            self.slider.setPageStep(1)
            self.slider.valueChanged.connect(self._on_slider_changed)
            card_layout.addWidget(self.slider)

            labels_row = QHBoxLayout()
            self.level_labels: list[QLabel] = []
            for i in range(4):
                lbl = QLabel(LEVEL_LABELS.get(i, str(i)))
                lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
                lbl.setStyleSheet("color: #666; font-size: 11px;")
                labels_row.addWidget(lbl, stretch=1)
                self.level_labels.append(lbl)
            card_layout.addLayout(labels_row)

            buttons_row = QHBoxLayout()
            buttons_row.setSpacing(8)
            self.buttons: list[QPushButton] = []
            for i in range(4):
                btn = QPushButton(LEVEL_LABELS.get(i, str(i)))
                btn.clicked.connect(lambda checked=False, v=i: self._apply(v))
                buttons_row.addWidget(btn)
                self.buttons.append(btn)
            card_layout.addLayout(buttons_row)

            hint = QLabel("Changing level may ask for your password (administrator access).")
            hint.setWordWrap(True)
            hint.setStyleSheet("color: #777; font-size: 11px;")
            root.addWidget(hint)
            root.addStretch(1)

            self.refresh()

        def refresh(self) -> None:
            if not is_supported():
                self.status_label.setText("Keyboard backlight device not found.")
                self.slider.setEnabled(False)
                for b in self.buttons:
                    b.setEnabled(False)
                return
            try:
                self._max = read_max_brightness()
                current = read_brightness()
            except Exception as exc:
                self.status_label.setText(f"Could not read backlight state: {exc}")
                return
            self.slider.blockSignals(True)
            self.slider.setMaximum(self._max)
            self.slider.setValue(max(0, min(current, self._max)))
            self.slider.blockSignals(False)
            self.status_label.setText(
                f"Current level: {current}/{self._max} ({level_label(current, self._max)})"
            )
            for i, b in enumerate(self.buttons):
                b.setEnabled(i <= self._max and not self._busy)
            self.slider.setEnabled(not self._busy)

        def _on_slider_changed(self, value: int) -> None:
            # Debounce-free but explicit: apply on release via sliderReleased is nicer;
            # to keep behavior predictable we apply on each change only when not busy.
            self.status_label.setText(
                f"Selected: {value}/{self._max} ({level_label(value, self._max)})"
            )

        def _apply(self, level: int) -> None:
            if self._busy or not is_supported():
                return
            self._busy = True
            self.slider.blockSignals(True)
            self.slider.setValue(level)
            self.slider.blockSignals(False)
            for b in self.buttons:
                b.setEnabled(False)
            self.slider.setEnabled(False)
            self.status_label.setText("Applying…")
            QApplication.processEvents()

            ok, err = set_brightness(level)
            self._busy = False
            self.refresh()
            if not ok:
                QMessageBox.warning(self, "Could not change backlight", err)

        def showEvent(self, event) -> None:  # noqa: N802
            super().showEvent(event)
            # Refresh once after show in case state changed.
            QTimer.singleShot(0, self.refresh)

    app = QApplication(sys.argv)
    if not is_supported():
        QMessageBox.critical(
            None,
            "MSI Keyboard Backlight",
            "msiacpi keyboard backlight not found on this system.\n\n"
            f"Expected: {BRIGHTNESS_PATH}",
        )
        return 2
    win = MainWindow()
    win.show()
    return app.exec()


def main() -> int:
    parser = argparse.ArgumentParser(description="Control MSI laptop keyboard backlight level (0-3).")
    parser.add_argument("--set", type=int, metavar="N", help="Set brightness level (uses pkexec).")
    parser.add_argument("--cli", action="store_true", help="Print current level and exit (no GUI).")
    args = parser.parse_args()

    if args.set is not None or args.cli:
        return run_cli(args)
    return run_gui()


if __name__ == "__main__":
    raise SystemExit(main())
