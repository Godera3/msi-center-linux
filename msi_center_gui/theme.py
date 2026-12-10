"""MSI Center for Linux — design tokens + global stylesheet (PyQt6 6.4.2).

Visual-only. Qt stylesheets have no box-shadow / letter-spacing /
text-transform, so glow, tracking and casing are done in widgets.py.
"""

# ── accent ──
ACCENT = "#e4002b"            # MSI red
ACCENT_HOVER = "#ff2d55"
ACCENT_PRESSED = "#b80022"
ACCENT_SOFT = "rgba(228, 0, 43, 0.35)"     # glow / focus ring
ACCENT_TINT = "rgba(228, 0, 43, 0.12)"     # active-state background wash
ACCENT_BORDER = "rgba(228, 0, 43, 0.70)"

# Brand gradient from the Windows MSI Center logo (blue → violet → red)
BRAND_BLUE = "#1f3cff"
BRAND_VIOLET = "#7a2fb0"
BRAND_RED = "#ff2330"

# ── surfaces ──
BG = "#0e0f12"
SIDEBAR = "#15161b"
SIDEBAR_END = "#1a1b21"
PANEL = "#17181d"             # card
PANEL_TOP = "#1b1c22"         # card top-lit gradient start
PANEL_HOVER = "#1f2129"
RAISED = "#23252e"
BORDER = "#262932"
BORDER_STRONG = "#343845"
CONSOLE_BG = "#0b0c0f"

# ── text ──
TEXT = "#eceef2"
TEXT_DIM = "#9aa0ad"
TEXT_FAINT = "#6b7180"        # decorative only (ticks, placeholders)

# ── semantic ──
OK = "#3ddc84"
WARN = "#f5b942"
BAD = "#ff5a5a"

# ── geometry ──
RADIUS_CARD = 14
RADIUS_BTN = 9
RADIUS_PILL = 20
PAGE_MARGIN_X = 28
PAGE_MARGIN_Y = 24
CARD_PAD_X = 18
CARD_PAD_Y = 16
SP_S, SP_M, SP_L = 8, 14, 24

FONT_STACK = '"Inter", "Cantarell", "Noto Sans", "DejaVu Sans", sans-serif'
MONO_STACK = '"JetBrains Mono", "Fira Code", "DejaVu Sans Mono", monospace'

# Thresholds shared with gauges (°C)
TEMP_WARN = 60
TEMP_BAD = 80


STYLESHEET = f"""
/* ───────────── base ───────────── */
QMainWindow, QWidget {{
    background: {BG};
    color: {TEXT};
    font-family: {FONT_STACK};
    font-size: 13px;
}}
QLabel {{ background: transparent; }}
QSlider, QCheckBox {{ background: transparent; }}
QToolTip {{
    background: {RAISED};
    color: {TEXT};
    border: 1px solid {BORDER_STRONG};
    border-radius: 6px;
    padding: 6px 9px;
}}
QMenu {{
    background: {RAISED};
    border: 1px solid {BORDER_STRONG};
    border-radius: 8px;
    padding: 5px;
}}
QMenu::item {{ padding: 7px 18px; border-radius: 5px; }}
QMenu::item:selected {{ background: {ACCENT}; color: white; }}
/* ───────────── sidebar ───────────── */
#sidebar {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {SIDEBAR_END}, stop:1 {SIDEBAR});
    border-right: 1px solid {BORDER};
}}
#logoBadge {{
    background: qlineargradient(x1:0, y1:1, x2:1, y2:0,
        stop:0 {BRAND_BLUE}, stop:0.5 {BRAND_VIOLET}, stop:1 {BRAND_RED});
    color: white;
    border-radius: 10px;
    font-size: 16px;
    font-weight: 800;
    padding: 8px 0;
}}
#appTitle {{
    font-size: 19px;
    font-weight: 800;
    color: {TEXT};
    padding: 14px 4px 0 4px;
}}
#appSubtitle {{
    color: {TEXT_DIM};
    font-size: 11px;
    font-weight: 600;
    padding: 0 4px 12px 4px;
}}
QPushButton#navBtn {{
    text-align: left;
    padding: 11px 16px;
    min-height: 20px;
    border: 1px solid transparent;
    border-left: 3px solid transparent;
    background: transparent;
    color: {TEXT_DIM};
    font-size: 14px;
    font-weight: 600;
    border-radius: 10px;
}}
QPushButton#navBtn:hover {{
    background: {PANEL_HOVER};
    color: {TEXT};
}}
QPushButton#navBtn:pressed {{ background: {RAISED}; }}
QPushButton#navBtn:focus {{ border: 1px solid {BORDER_STRONG}; border-left: 3px solid transparent; }}
QPushButton#navBtn:checked {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
        stop:0 {ACCENT_TINT}, stop:1 rgba(228,0,43,0.02));
    color: {TEXT};
    border: 1px solid rgba(228,0,43,0.25);
    border-left: 3px solid {ACCENT};
}}
/* ───────────── cards ───────────── */
#card {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {PANEL_TOP}, stop:1 {PANEL});
    border: 1px solid {BORDER};
    border-radius: {RADIUS_CARD}px;
}}
#hero {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
        stop:0 rgba(31,60,255,0.16), stop:0.55 {PANEL}, stop:1 rgba(228,0,43,0.20));
    border: 1px solid {BORDER_STRONG};
    border-radius: {RADIUS_CARD}px;
}}

#expandableHeader {{
    background: transparent;
    border-bottom: 1px solid {BORDER};
    border-radius: {RADIUS_CARD}px;
}}
#expandableHeader:hover {{
    background: {PANEL_HOVER};
}}
#chevron {{
    color: {TEXT_DIM};
    font-size: 12px;
    font-weight: 700;
}}
#cardTitle {{
    font-size: 11.5px;
    font-weight: 700;
    color: {TEXT_DIM};
    background: transparent;
}}
#bigValue {{
    font-size: 32px;
    font-weight: 800;
    color: {TEXT};
    background: transparent;
}}
#unit {{
    font-size: 14px;
    color: {TEXT_DIM};
    background: transparent;
}}
#subLabel {{
    color: {TEXT_DIM};
    font-size: 12px;
    background: transparent;
}}
#pageTitle {{
    font-size: 24px;
    font-weight: 800;
    color: {TEXT};
    padding: 0;
}}
#chip {{
    background: {RAISED};
    border: 1px solid {BORDER_STRONG};
    border-radius: 11px;
    padding: 3px 11px;
    color: {TEXT};
    font-size: 12px;
    font-weight: 700;
}}
#okLabel {{ color: {OK}; }}
#warnLabel {{ color: {WARN}; }}
#badLabel {{ color: {BAD}; }}
/* ───────────── scenario tiles ───────────── */
QFrame#tile {{
    background: {PANEL_HOVER};
    border: 1px solid {BORDER};
    border-radius: {RADIUS_CARD}px;
}}
QFrame#tile:hover {{
    background: {RAISED};
    border: 1px solid {BORDER_STRONG};
}}
QFrame#tile[active="true"] {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
        stop:0 rgba(228,0,43,0.22), stop:1 rgba(228,0,43,0.06));
    border: 2px solid {ACCENT};
}}

/* ───────────── buttons ───────────── */
QPushButton {{ min-height: 20px; }}
QPushButton#action {{
    background: {PANEL_HOVER};
    border: 1px solid {BORDER};
    border-radius: {RADIUS_BTN}px;
    padding: 8px 16px;
    color: {TEXT};
    font-weight: 600;
}}
QPushButton#action:hover {{ border-color: {ACCENT_HOVER}; background: {RAISED}; }}
QPushButton#action:pressed {{ background: {ACCENT_TINT}; border-color: {ACCENT}; }}
QPushButton#action:focus {{ border: 1px solid {ACCENT}; }}
QPushButton#action:checked {{
    background: {ACCENT};
    border-color: {ACCENT_HOVER};
    color: white;
}}
QPushButton#action:checked:hover {{ background: {ACCENT_HOVER}; }}
QPushButton#action:disabled {{ background: {PANEL}; color: {TEXT_FAINT}; border-color: {BORDER}; }}
QPushButton#pill {{
    background: {PANEL_HOVER};
    border: 1px solid {BORDER};
    border-radius: {RADIUS_PILL}px;
    padding: 8px 18px;
    color: {TEXT};
    font-weight: 700;
}}
QPushButton#pill:hover {{ border-color: {ACCENT_HOVER}; background: {RAISED}; }}
QPushButton#pill:pressed {{ background: {ACCENT_TINT}; }}
QPushButton#pill:focus {{ border: 1px solid {ACCENT}; }}
QPushButton#pill:checked {{
    background: {ACCENT};
    border-color: {ACCENT_HOVER};
    color: white;
}}
QPushButton#pill:checked:hover {{ background: {ACCENT_HOVER}; }}
QPushButton#pill:disabled {{ background: {PANEL}; color: {TEXT_FAINT}; }}

QPushButton#accent {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
        stop:0 {ACCENT}, stop:1 {ACCENT_HOVER});
    border: none;
    border-radius: {RADIUS_BTN}px;
    padding: 10px 22px;
    color: white;
    font-weight: 700;
}}
QPushButton#accent:hover {{ background: {ACCENT_HOVER}; }}
QPushButton#accent:pressed {{ background: {ACCENT_PRESSED}; }}
QPushButton#accent:focus {{ border: 2px solid white; }}
QPushButton#accent:disabled {{ background: {BORDER}; color: {TEXT_FAINT}; }}
/* ───────────── segmented control ───────────── */
QFrame#seg {{
    background: {CONSOLE_BG};
    border: 1px solid {BORDER};
    border-radius: 11px;
}}
QPushButton#segBtn {{
    background: transparent;
    border: none;
    border-radius: 8px;
    padding: 7px 18px;
    color: {TEXT_DIM};
    font-weight: 700;
}}
QPushButton#segBtn:hover {{ color: {TEXT}; background: {PANEL_HOVER}; }}
QPushButton#segBtn:pressed {{ background: {RAISED}; }}
QPushButton#segBtn:focus {{ border: 1px solid {BORDER_STRONG}; }}
QPushButton#segBtn:checked {{
    background: {ACCENT};
    color: white;
}}
QPushButton#segBtn:checked:hover {{ background: {ACCENT_HOVER}; }}
QPushButton#segBtn:disabled {{ color: {TEXT_FAINT}; }}

/* ───────────── toast ───────────── */
QLabel#toast {{
    background: {RAISED};
    border: 1px solid {BORDER_STRONG};
    border-radius: 10px;
    padding: 7px 14px;
    color: {TEXT};
    font-weight: 600;
}}
QLabel#toast[kind="ok"] {{ border-color: rgba(61,220,132,0.55); color: {OK}; }}
QLabel#toast[kind="bad"] {{ border-color: rgba(255,90,90,0.60); color: {BAD}; }}
/* ───────────── inputs ───────────── */
QComboBox, QSpinBox, QLineEdit {{
    background: {PANEL_HOVER};
    border: 1px solid {BORDER};
    border-radius: 8px;
    padding: 6px 10px;
    min-height: 20px;
    color: {TEXT};
    selection-background-color: {ACCENT};
}}
QComboBox:hover, QSpinBox:hover, QLineEdit:hover {{ border-color: {BORDER_STRONG}; }}
QComboBox:focus, QSpinBox:focus, QLineEdit:focus {{ border: 1px solid {ACCENT}; }}
QComboBox:disabled, QSpinBox:disabled {{ color: {TEXT_FAINT}; background: {PANEL}; }}

QComboBox::drop-down {{
    border: none;
    width: 26px;
    subcontrol-origin: padding;
    subcontrol-position: center right;
}}
QComboBox::down-arrow {{
    image: none;
    width: 0; height: 0;
    border-left: 5px solid transparent;
    border-right: 5px solid transparent;
    border-top: 6px solid {TEXT_DIM};
    margin-right: 8px;
}}
QComboBox::down-arrow:on {{ border-top-color: {ACCENT_HOVER}; }}
QComboBox QAbstractItemView {{
    background: {RAISED};
    border: 1px solid {BORDER_STRONG};
    border-radius: 8px;
    padding: 4px;
    selection-background-color: {ACCENT};
    selection-color: white;
    color: {TEXT};
    outline: none;
}}
QComboBox QAbstractItemView::item {{ min-height: 26px; padding: 2px 8px; border-radius: 5px; }}
QSpinBox {{ padding-right: 22px; }}
QSpinBox::up-button, QSpinBox::down-button {{
    subcontrol-origin: border;
    width: 20px;
    border: none;
    background: transparent;
}}
QSpinBox::up-button {{ subcontrol-position: top right; }}
QSpinBox::down-button {{ subcontrol-position: bottom right; }}
QSpinBox::up-button:hover, QSpinBox::down-button:hover {{ background: {RAISED}; }}
QSpinBox::up-button:pressed, QSpinBox::down-button:pressed {{ background: {ACCENT_TINT}; }}
QSpinBox::up-arrow {{
    image: none; width: 0; height: 0;
    border-left: 4px solid transparent;
    border-right: 4px solid transparent;
    border-bottom: 5px solid {TEXT_DIM};
}}
QSpinBox::down-arrow {{
    image: none; width: 0; height: 0;
    border-left: 4px solid transparent;
    border-right: 4px solid transparent;
    border-top: 5px solid {TEXT_DIM};
}}
QSpinBox::up-arrow:hover {{ border-bottom-color: {ACCENT_HOVER}; }}
QSpinBox::down-arrow:hover {{ border-top-color: {ACCENT_HOVER}; }}

QCheckBox {{ spacing: 9px; color: {TEXT}; }}
QCheckBox:focus {{ color: white; }}
QCheckBox::indicator {{
    width: 18px; height: 18px;
    border: 1px solid {BORDER_STRONG};
    border-radius: 5px;
    background: {PANEL_HOVER};
}}
QCheckBox::indicator:hover {{ border-color: {ACCENT_HOVER}; }}
QCheckBox::indicator:checked {{ background: {ACCENT}; border-color: {ACCENT_HOVER}; }}
/* ───────────── sliders ───────────── */
QSlider {{ min-height: 24px; }}
QSlider::groove:horizontal {{
    height: 6px;
    background: {BORDER};
    border-radius: 3px;
}}
QSlider::sub-page:horizontal {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
        stop:0 {ACCENT_PRESSED}, stop:1 {ACCENT_HOVER});
    border-radius: 3px;
}}
QSlider::add-page:horizontal {{ background: {BORDER}; border-radius: 3px; }}
QSlider::handle:horizontal {{
    background: {TEXT};
    border: 3px solid {ACCENT};
    width: 12px; height: 12px;
    margin: -8px 0;
    border-radius: 10px;
}}
QSlider::handle:horizontal:hover {{ background: white; border-color: {ACCENT_HOVER}; }}
QSlider::handle:horizontal:pressed {{ background: {ACCENT_HOVER}; border-color: white; }}
QSlider:focus::handle:horizontal {{ border-color: {ACCENT_HOVER}; }}
QSlider::groove:horizontal:disabled {{ background: {PANEL_HOVER}; }}
QSlider::handle:horizontal:disabled {{ background: {BORDER}; border-color: {BORDER_STRONG}; }}

/* ───────────── progress ───────────── */
QProgressBar {{
    background: {CONSOLE_BG};
    border: 1px solid {BORDER};
    border-radius: 5px;
    min-height: 8px; max-height: 8px;
    text-align: center;
}}
QProgressBar::chunk {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
        stop:0 {ACCENT_PRESSED}, stop:1 {ACCENT_HOVER});
    border-radius: 4px;
}}
/* ───────────── text areas ───────────── */
QTextEdit, QPlainTextEdit {{
    background: {CONSOLE_BG};
    border: 1px solid {BORDER};
    border-radius: 10px;
    padding: 8px;
    color: #c8ccd4;
    font-family: {MONO_STACK};
    font-size: 12px;
    selection-background-color: {ACCENT};
}}
QTextEdit:focus, QPlainTextEdit:focus {{ border: 1px solid {BORDER_STRONG}; }}

/* ───────────── scrollbars ───────────── */
QScrollBar:vertical {{ background: transparent; width: 12px; margin: 2px; }}
QScrollBar::handle:vertical {{
    background: {BORDER_STRONG}; border-radius: 4px; min-height: 32px; margin: 0 2px;
}}
QScrollBar::handle:vertical:hover {{ background: {TEXT_DIM}; }}
QScrollBar::handle:vertical:pressed {{ background: {ACCENT}; }}
QScrollBar:horizontal {{ background: transparent; height: 12px; margin: 2px; }}
QScrollBar::handle:horizontal {{
    background: {BORDER_STRONG}; border-radius: 4px; min-width: 32px; margin: 2px 0;
}}
QScrollBar::handle:horizontal:hover {{ background: {TEXT_DIM}; }}
QScrollBar::handle:horizontal:pressed {{ background: {ACCENT}; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; background: none; border: none; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}

/* ───────────── status bar ───────────── */
QStatusBar {{
    background: {SIDEBAR};
    border-top: 1px solid {BORDER};
    color: {TEXT_DIM};
    font-size: 12px;
}}
QStatusBar::item {{ border: none; }}
QStatusBar QLabel {{ background: transparent; color: {TEXT_DIM}; padding: 0 6px; }}
"""
