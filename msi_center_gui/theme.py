"""Dark theme with MSI-red accent, tuned for card/gauge layouts."""

ACCENT = "#e4002b"        # MSI red
ACCENT_HOVER = "#ff2d55"
BG = "#101114"
PANEL = "#17181d"
PANEL_HOVER = "#1f2129"
BORDER = "#262932"
TEXT = "#eceef2"
TEXT_DIM = "#9aa0ad"
OK = "#3ddc84"
WARN = "#f5b942"
BAD = "#ff5a5a"

STYLESHEET = f"""
QMainWindow, QWidget {{
    background: {BG};
    color: {TEXT};
    font-family: "Inter", "Cantarell", "Noto Sans", "DejaVu Sans", sans-serif;
    font-size: 13px;
}}
QToolTip {{
    background: {PANEL_HOVER};
    color: {TEXT};
    border: 1px solid {BORDER};
    border-radius: 6px;
    padding: 6px 8px;
}}

/* ── sidebar ── */
#sidebar {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
        stop:0 #1a1b21, stop:1 {PANEL});
    border-right: 1px solid {BORDER};
}}
#logoBadge {{
    background: {ACCENT};
    color: white;
    border-radius: 8px;
    font-size: 15px;
    font-weight: 800;
    padding: 6px 0;
}}
#appTitle {{
    font-size: 19px;
    font-weight: 800;
    letter-spacing: 0.5px;
    color: {TEXT};
    padding: 16px 18px 0 18px;
}}
#appSubtitle {{
    color: {TEXT_DIM};
    font-size: 10px;
    padding: 0 18px 14px 18px;
    letter-spacing: 2.5px;
    text-transform: uppercase;
}}
QPushButton#navBtn {{
    text-align: left;
    padding: 11px 18px;
    border: none;
    border-left: 3px solid transparent;
    background: transparent;
    color: {TEXT_DIM};
    font-size: 13.5px;
    font-weight: 600;
    border-radius: 0px;
}}
QPushButton#navBtn:hover {{
    background: {PANEL_HOVER};
    color: {TEXT};
}}
QPushButton#navBtn:checked {{
    background: {PANEL_HOVER};
    color: {TEXT};
    border-left: 3px solid {ACCENT};
}}

/* ── cards & text ── */
#card {{
    background: {PANEL};
    border: 1px solid {BORDER};
    border-radius: 14px;
}}
#cardTitle {{
    font-size: 11.5px;
    font-weight: 700;
    letter-spacing: 1.6px;
    text-transform: uppercase;
    color: {TEXT_DIM};
}}
#bigValue {{
    font-size: 32px;
    font-weight: 800;
    color: {TEXT};
}}
#unit {{
    font-size: 14px;
    color: {TEXT_DIM};
}}
#subLabel {{
    color: {TEXT_DIM};
    font-size: 11.5px;
}}
#pageTitle {{
    font-size: 22px;
    font-weight: 800;
    color: {TEXT};
    padding: 0;
}}
#okLabel {{ color: {OK}; }}
#warnLabel {{ color: {WARN}; }}
#badLabel {{ color: {BAD}; }}

/* ── buttons ── */
QPushButton#action {{
    background: {PANEL_HOVER};
    border: 1px solid {BORDER};
    border-radius: 9px;
    padding: 9px 16px;
    color: {TEXT};
    font-weight: 600;
}}
QPushButton#action:hover {{ border-color: {ACCENT}; }}
QPushButton#action:checked {{
    background: {ACCENT};
    border-color: {ACCENT};
    color: white;
}}
QPushButton#action:disabled {{ background: {PANEL}; color: {TEXT_DIM}; border-color: {BORDER}; }}

QPushButton#pill {{
    background: {PANEL_HOVER};
    border: 1px solid {BORDER};
    border-radius: 20px;
    padding: 9px 18px;
    color: {TEXT};
    font-weight: 700;
}}
QPushButton#pill:hover {{ border-color: {ACCENT_HOVER}; }}
QPushButton#pill:checked {{
    background: {ACCENT};
    border-color: {ACCENT};
    color: white;
}}
QPushButton#pill:disabled {{ background: {PANEL}; color: {TEXT_DIM}; }}

QPushButton#accent {{
    background: {ACCENT};
    border: none;
    border-radius: 9px;
    padding: 10px 20px;
    color: white;
    font-weight: 700;
}}
QPushButton#accent:hover {{ background: {ACCENT_HOVER}; }}
QPushButton#accent:disabled {{ background: {BORDER}; color: {TEXT_DIM}; }}

/* ── inputs ── */
QComboBox, QSpinBox, QLineEdit {{
    background: {PANEL_HOVER};
    border: 1px solid {BORDER};
    border-radius: 7px;
    padding: 7px 10px;
    color: {TEXT};
}}
QComboBox:focus, QSpinBox:focus, QLineEdit:focus {{ border-color: {ACCENT}; }}
QComboBox::drop-down {{ border: none; width: 22px; }}
QComboBox QAbstractItemView {{
    background: {PANEL_HOVER};
    border: 1px solid {BORDER};
    border-radius: 7px;
    selection-background-color: {ACCENT};
    color: {TEXT};
    outline: none;
}}
QCheckBox {{ spacing: 8px; color: {TEXT}; }}
QCheckBox::indicator {{
    width: 16px; height: 16px;
    border: 1px solid {BORDER};
    border-radius: 4px;
    background: {PANEL_HOVER};
}}
QCheckBox::indicator:checked {{ background: {ACCENT}; border-color: {ACCENT}; }}

QSlider::groove:horizontal {{
    height: 6px;
    background: {BORDER};
    border-radius: 3px;
}}
QSlider::sub-page:horizontal {{
    background: {ACCENT};
    border-radius: 3px;
}}
QSlider::handle:horizontal {{
    background: {TEXT};
    border: 2px solid {ACCENT};
    width: 14px; height: 14px;
    margin: -6px 0;
    border-radius: 9px;
}}
QSlider::handle:horizontal:hover {{ background: {ACCENT_HOVER}; }}

QProgressBar {{
    background: {PANEL_HOVER};
    border: none;
    border-radius: 6px;
    height: 10px;
    text-align: center;
}}
QProgressBar::chunk {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
        stop:0 {ACCENT}, stop:1 {ACCENT_HOVER});
    border-radius: 6px;
}}

QTextEdit, QPlainTextEdit {{
    background: #0c0d10;
    border: 1px solid {BORDER};
    border-radius: 10px;
    color: #c8ccd4;
    font-family: "JetBrains Mono", "Fira Code", "DejaVu Sans Mono", monospace;
    font-size: 11.5px;
}}
QScrollBar:vertical {{
    background: transparent; width: 10px;
}}
QScrollBar::handle:vertical {{
    background: {BORDER}; border-radius: 5px; min-height: 30px;
}}
QScrollBar::handle:vertical:hover {{ background: {TEXT_DIM}; }}
QStatusBar {{
    background: {PANEL};
    border-top: 1px solid {BORDER};
    color: {TEXT_DIM};
    font-size: 11.5px;
}}
"""
