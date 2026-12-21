"""MSI Center for Linux — "Cockpit" design tokens (PyQt6).

Every widget paints from this module: colour, type, motion, geometry. Nothing
else hard-codes a hex value. Fonts are resolved at runtime from the installed
families with fallbacks (call `install(app)` once after QApplication exists).

Palette rule: crimson is *surgical* — active states, critical values, danger.
Amber = warning, green = OK, everything else is carbon / gunmetal / steel.
"""

from __future__ import annotations

from PyQt6.QtCore import QEasingCurve
from PyQt6.QtGui import QColor, QFont, QFontDatabase, QPalette

# ───────────────────────── colour ─────────────────────────
# surfaces — carbon black base, gunmetal cards, hairline borders
BG = "#0b0d12"
BG_DEEP = "#07090d"
SURFACE = "#0f1218"          # sidebar, status strip
CARD = "#141821"
CARD_TOP = "#1a1f2a"         # top-lit gradient start
CARD_HOVER = "#1d2330"
RAISED = "#232a39"
INSET = "#0c0f15"            # recessed tracks, wells
HAIR = "#252b39"             # hairline border
HAIR_STRONG = "#39425a"
GRID = "#1b2030"

# text
TEXT = "#e9ecf2"
TEXT_DIM = "#98a1b3"
TEXT_FAINT = "#5f687b"       # decorative only (ticks, placeholders)

# MSI crimson — reserved
CRIMSON = "#e2231a"
CRIMSON_HI = "#ff3b30"
CRIMSON_LO = "#9c130d"

# semantic
AMBER = "#f4a62a"
GREEN = "#34d17f"

# data-series neutrals (charts never borrow semantic colours for plain series)
STEEL = "#dfe5f2"
STEEL_DIM = "#7f8cab"

# backlit keycap light (the Katana 15 single-zone backlight is red)
KEY_LIGHT = "#ff4d3d"

# ── legacy aliases (names the pre-redesign modules imported) ──
ACCENT, ACCENT_HOVER, ACCENT_PRESSED = CRIMSON, CRIMSON_HI, CRIMSON_LO
PANEL, PANEL_TOP, PANEL_HOVER = CARD, CARD_TOP, CARD_HOVER
BORDER, BORDER_STRONG = HAIR, HAIR_STRONG
OK, WARN, BAD = GREEN, AMBER, CRIMSON_HI
CONSOLE_BG = INSET

# thresholds shared by gauges / charts (°C)
TEMP_WARN = 60
TEMP_BAD = 80
USAGE_WARN = 70
USAGE_BAD = 85
FAN_MAX_RPM = 6000

# ───────────────────────── geometry ─────────────────────────
RADIUS_CARD = 12
RADIUS_CTRL = 8
PAGE_MX = 24
PAGE_MY = 20
GAP = 12
SIDEBAR_W = 204
STATUS_H = 28

# ───────────────────────── motion ─────────────────────────
DUR_FAST = 150
DUR = 200
DUR_SLOW = 250
EASE = QEasingCurve.Type.OutCubic


def easing() -> QEasingCurve:
    return QEasingCurve(EASE)


# ───────────────────────── type ─────────────────────────
_DISPLAY_CANDIDATES = (
    "Barlow Semi Condensed", "Barlow Condensed", "Roboto Condensed",
    "Fira Sans Condensed", "Archivo Narrow", "Oswald", "Liberation Sans Narrow",
    "DejaVu Sans Condensed",
)
_BODY_CANDIDATES = ("Inter", "Cantarell", "Noto Sans", "Roboto", "DejaVu Sans")
_MONO_CANDIDATES = (
    "JetBrains Mono", "Fira Code", "Fira Mono", "Source Code Pro", "Roboto Mono",
    "IBM Plex Mono", "DejaVu Sans Mono", "Liberation Mono",
)

_resolved = {}

W_REG = QFont.Weight.Normal
W_MED = QFont.Weight.Medium
W_SEMI = QFont.Weight.DemiBold
W_BOLD = QFont.Weight.Bold
W_XBOLD = QFont.Weight.ExtraBold


def _pick(candidates, fallback):
    have = set(QFontDatabase.families())
    for name in candidates:
        if name in have:
            return name
    return fallback


def init_fonts():
    """Resolve display / body / mono families from what is installed."""
    body = _pick(_BODY_CANDIDATES, QFont().defaultFamily())
    _resolved["body"] = body
    _resolved["display"] = _pick(_DISPLAY_CANDIDATES, body)
    _resolved["mono"] = _pick(_MONO_CANDIDATES, "monospace")
    return dict(_resolved)


def family(role: str) -> str:
    if not _resolved:
        init_fonts()
    return _resolved.get(role, _resolved["body"])


def font(role: str = "body", px: float = 13, weight=None, tracking: float = 0.0) -> QFont:
    """QFont for a role ('display' | 'body' | 'mono') at a pixel size."""
    f = QFont(family(role))
    f.setPixelSize(max(1, int(round(px))))
    f.setStyleStrategy(QFont.StyleStrategy.PreferAntialias)
    if weight is not None:
        f.setWeight(weight)
    if tracking:
        f.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, tracking)
    return f


# ───────────────────────── helpers ─────────────────────────
def qc(color, alpha: int = 255) -> QColor:
    c = QColor(color)
    c.setAlpha(int(max(0, min(255, alpha))))
    return c


def mix(a, b, t: float) -> QColor:
    """Blend two colours (hex strings or QColor), t in 0..1."""
    ca, cb = QColor(a), QColor(b)
    t = max(0.0, min(1.0, t))
    return QColor(
        int(ca.red() + (cb.red() - ca.red()) * t),
        int(ca.green() + (cb.green() - ca.green()) * t),
        int(ca.blue() + (cb.blue() - ca.blue()) * t),
        int(ca.alpha() + (cb.alpha() - ca.alpha()) * t),
    )


STATE_COLOR = {"ok": GREEN, "warn": AMBER, "bad": CRIMSON_HI, "idle": TEXT_FAINT,
               "neutral": TEXT_DIM, "accent": CRIMSON, "info": STEEL_DIM}


def state_color(state: str) -> str:
    return STATE_COLOR.get(state, TEXT_DIM)


# base stylesheet: only the pieces Qt insists on drawing itself (tooltips)
STYLESHEET = f"""
QToolTip {{
    background: {RAISED};
    color: {TEXT};
    border: 1px solid {HAIR_STRONG};
    padding: 5px 8px;
}}
"""


def install(app) -> dict:
    """Resolve fonts, set the application font + palette. Call once."""
    fams = init_fonts()
    app.setFont(font("body", 13))
    pal = QPalette()
    for role, col in (
        (QPalette.ColorRole.Window, BG), (QPalette.ColorRole.WindowText, TEXT),
        (QPalette.ColorRole.Base, INSET), (QPalette.ColorRole.AlternateBase, CARD),
        (QPalette.ColorRole.Text, TEXT), (QPalette.ColorRole.Button, CARD),
        (QPalette.ColorRole.ButtonText, TEXT), (QPalette.ColorRole.ToolTipBase, RAISED),
        (QPalette.ColorRole.ToolTipText, TEXT), (QPalette.ColorRole.Highlight, CRIMSON),
        (QPalette.ColorRole.HighlightedText, "#ffffff"),
        (QPalette.ColorRole.PlaceholderText, TEXT_FAINT),
    ):
        pal.setColor(role, QColor(col))
    app.setPalette(pal)
    app.setStyleSheet(STYLESHEET)
    return fams
