"""Dark theme with MSI-style accent."""

ACCENT = "#e4002b"        # MSI red
ACCENT_HOVER = "#ff2d55"
BG = "#141519"
PANEL = "#1c1e24"
PANEL_HOVER = "#23262e"
BORDER = "#2b2e36"
TEXT = "#e8e9ec"
TEXT_DIM = "#8b8f9a"
OK = "#3ddc84"
WARN = "#f5b942"
BAD = "#ff5a5a"

STYLESHEET = f"""
QMainWindow, QWidget {{
    background: {BG};
    color: {TEXT};
    font-family: "Inter", "Cantarell", "Segoe UI", "Noto Sans", sans-serif;
    font-size: 13px;
}}

#sidebar {{
    background: {PANEL};
    border-right: 1px solid {BORDER};
}}
#appTitle {{
    font-size: 19px;
    font-weight: 800;
    letter-spacing: 0.5px;
    color: {TEXT};
    padding: 18px 18px 0 18px;
}}
#appSubtitle {{
    color: {TEXT_DIM};
    font-size: 10px;
    padding: 0 18px 14px 18px;
    letter-spacing: 2px;
    text-transform: uppercase;
}}

QPushButton#navBtn {{
    text-align: left;
    padding: 11px 18px;
    border: none;
    border-left: 3px solid transparent;
    background: transparent;
    color: {TEXT_DIM};
    font-size: 13px;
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

#card {{
    background: {PANEL};
    border: 1px solid {BORDER};
    border-radius: 12px;
}}
#cardTitle {{
    font-size: 12px;
    font-weight: 700;
    letter-spacing: 1.5px;
    text-transform: uppercase;
    color: {TEXT_DIM};
}}
#bigValue {{
    font-size: 34px;
    font-weight: 800;
    color: {TEXT};
}}
#unit {{
    font-size: 14px;
    color: {TEXT_DIM};
}}
#subLabel {{
    color: {TEXT_DIM};
    font-size: 11px;
}}

QPushButton#action {{
    background: {PANEL_HOVER};
    border: 1px solid {BORDER};
    border-radius: 8px;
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
QPushButton#accent {{
    background: {ACCENT};
    border: none;
    border-radius: 8px;
    padding: 10px 18px;
    color: white;
    font-weight: 700;
}}
QPushButton#accent:hover {{ background: {ACCENT_HOVER}; }}
QPushButton#accent:disabled {{ background: {BORDER}; color: {TEXT_DIM}; }}

QComboBox, QSpinBox, QLineEdit {{
    background: {PANEL_HOVER};
    border: 1px solid {BORDER};
    border-radius: 6px;
    padding: 6px 8px;
    color: {TEXT};
}}
QComboBox:focus, QSpinBox:focus {{ border-color: {ACCENT}; }}

QProgressBar {{
    background: {PANEL_HOVER};
    border: none;
    border-radius: 5px;
    height: 8px;
    text-align: center;
}}
QProgressBar::chunk {{
    background: {ACCENT};
    border-radius: 5px;
}}

QTextEdit, QPlainTextEdit {{
    background: #101116;
    border: 1px solid {BORDER};
    border-radius: 8px;
    color: #c8ccd4;
    font-family: "JetBrains Mono", "Fira Code", monospace;
    font-size: 11px;
}}
QScrollBar:vertical {{
    background: transparent; width: 10px;
}}
QScrollBar::handle:vertical {{
    background: {BORDER}; border-radius: 5px; min-height: 30px;
}}
"""
