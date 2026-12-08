"""Reusable card widgets for the MSI Center UI."""

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QFrame, QLabel, QVBoxLayout, QHBoxLayout, QSizePolicy


class Card(QFrame):
    def __init__(self, title: str = "", parent=None):
        super().__init__(parent)
        self.setObjectName("card")
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(18, 16, 18, 16)
        self._layout.setSpacing(8)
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
        if sub:
            self.sub.setText(sub)


def hrow(*widgets, spacing=12):
    row = QHBoxLayout()
    row.setSpacing(spacing)
    for w in widgets:
        row.addWidget(w)
    return row
