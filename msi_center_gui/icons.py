"""MSI Center for Linux — vector icons, painted from QPainterPath.

No icon fonts, no emoji, no image files: every glyph is a few lines on a 24x24
grid, stroked in whatever colour the caller passes. `draw_icon(p, name, rect,
color)` is the single entry point.
"""

from __future__ import annotations

import math

from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import QColor, QPainter, QPainterPath, QPen, QPolygonF

_ICONS = {}


def _icon(name):
    def deco(fn):
        _ICONS[name] = fn
        return fn
    return deco


def _poly(p, pts, close=False):
    path = QPainterPath(QPointF(*pts[0]))
    for pt in pts[1:]:
        path.lineTo(QPointF(*pt))
    if close:
        path.closeSubpath()
    p.drawPath(path)
    return path


@_icon("gauge")
def _gauge(p, col):
    p.drawArc(QRectF(3, 4, 18, 18), 210 * 16, -240 * 16)
    p.drawLine(QPointF(12, 13), QPointF(16.4, 8.6))
    p.setBrush(col)
    p.drawEllipse(QPointF(12, 13), 1.5, 1.5)


@_icon("chip")
def _chip(p, col):
    p.drawRoundedRect(QRectF(6.5, 6.5, 11, 11), 2, 2)
    p.drawRect(QRectF(9.5, 9.5, 5, 5))
    for k in (9.5, 14.5):
        p.drawLine(QPointF(k, 3), QPointF(k, 6.5))
        p.drawLine(QPointF(k, 17.5), QPointF(k, 21))
        p.drawLine(QPointF(3, k), QPointF(6.5, k))
        p.drawLine(QPointF(17.5, k), QPointF(21, k))


@_icon("battery")
def _battery(p, col):
    p.drawRoundedRect(QRectF(2.5, 7, 16.5, 10), 2.2, 2.2)
    p.drawLine(QPointF(21.3, 10.5), QPointF(21.3, 13.5))
    p.setBrush(col)
    p.drawRoundedRect(QRectF(5, 9.5, 7, 5), 1, 1)


@_icon("keyboard")
def _keyboard(p, col):
    p.drawRoundedRect(QRectF(2, 6, 20, 12), 2.5, 2.5)
    for x in (6, 10, 14, 18):
        p.drawPoint(QPointF(x, 10))
    for x in (8, 12, 16):
        p.drawPoint(QPointF(x, 13.2))
    p.drawLine(QPointF(8.5, 15.6), QPointF(15.5, 15.6))


@_icon("monitor")
def _monitor(p, col):
    p.drawRoundedRect(QRectF(3, 4, 18, 12), 2, 2)
    p.drawLine(QPointF(12, 16), QPointF(12, 20))
    p.drawLine(QPointF(8, 20), QPointF(16, 20))


@_icon("pulse")
def _pulse(p, col):
    _poly(p, [(2, 12.5), (6.5, 12.5), (9, 6), (13, 19), (15.5, 10), (17, 12.5), (22, 12.5)])


@_icon("bolt")
def _bolt(p, col):
    path = _poly(p, [(13.2, 2.5), (5.5, 13.5), (11, 13.5), (10, 21.5), (18.5, 9.5), (13, 9.5)], True)
    return path


@_icon("balance")
def _balance(p, col):
    p.drawLine(QPointF(12, 4), QPointF(12, 20))
    p.drawLine(QPointF(8, 20), QPointF(16, 20))
    p.drawLine(QPointF(4, 7.5), QPointF(20, 7.5))
    for cx in (4, 20):
        p.drawLine(QPointF(cx, 7.5), QPointF(cx - 3, 13))
        p.drawLine(QPointF(cx, 7.5), QPointF(cx + 3, 13))
        p.drawArc(QRectF(cx - 3, 10, 6, 6), 180 * 16, 180 * 16)


@_icon("moon")
def _moon(p, col):
    a = QPainterPath()
    a.addEllipse(QPointF(12, 12), 8.5, 8.5)
    b = QPainterPath()
    b.addEllipse(QPointF(16.4, 8.6), 7.4, 7.4)
    p.drawPath(a.subtracted(b))


@_icon("leaf")
def _leaf(p, col):
    path = QPainterPath(QPointF(5, 19))
    path.cubicTo(QPointF(4, 10), QPointF(10, 4), QPointF(20, 4))
    path.cubicTo(QPointF(20, 14), QPointF(14, 20), QPointF(5, 19))
    p.drawPath(path)
    p.drawLine(QPointF(5, 19), QPointF(14, 10))


@_icon("sun")
def _sun(p, col):
    p.drawEllipse(QPointF(12, 12), 4, 4)
    for k in range(8):
        a = math.radians(k * 45)
        p.drawLine(QPointF(12 + 7 * math.cos(a), 12 + 7 * math.sin(a)),
                   QPointF(12 + 9.6 * math.cos(a), 12 + 9.6 * math.sin(a)))


@_icon("check")
def _check(p, col):
    _poly(p, [(5, 12.5), (10, 17.5), (19, 7)])


@_icon("plus")
def _plus(p, col):
    p.drawLine(QPointF(12, 5), QPointF(12, 19))
    p.drawLine(QPointF(5, 12), QPointF(19, 12))


@_icon("minus")
def _minus(p, col):
    p.drawLine(QPointF(5, 12), QPointF(19, 12))


@_icon("chevron_down")
def _chev_d(p, col):
    _poly(p, [(6, 9.5), (12, 15.5), (18, 9.5)])


@_icon("chevron_right")
def _chev_r(p, col):
    _poly(p, [(9.5, 6), (15.5, 12), (9.5, 18)])


@_icon("close")
def _close(p, col):
    p.drawLine(QPointF(6, 6), QPointF(18, 18))
    p.drawLine(QPointF(18, 6), QPointF(6, 18))


@_icon("lock")
def _lock(p, col):
    p.drawRoundedRect(QRectF(5.5, 11, 13, 9), 2, 2)
    p.drawArc(QRectF(8, 4, 8, 10), 0, 180 * 16)
    p.drawPoint(QPointF(12, 15.5))


@_icon("thermo")
def _thermo(p, col):
    p.drawLine(QPointF(12, 4), QPointF(12, 14))
    p.drawArc(QRectF(9, 9, 6, 6), 40 * 16, 260 * 16)
    p.drawArc(QRectF(10, 3, 4, 4), 0, 180 * 16)
    p.drawLine(QPointF(10, 5), QPointF(10, 14))
    p.drawLine(QPointF(14, 5), QPointF(14, 14))
    p.setBrush(col)
    p.drawEllipse(QPointF(12, 17.2), 2, 2)


@_icon("plug")
def _plug(p, col):
    p.drawLine(QPointF(9, 3), QPointF(9, 8))
    p.drawLine(QPointF(15, 3), QPointF(15, 8))
    p.drawRoundedRect(QRectF(6, 8, 12, 6), 2, 2)
    p.drawArc(QRectF(8, 9, 8, 9), 180 * 16, 180 * 16)
    p.drawLine(QPointF(12, 18), QPointF(12, 21))


def draw_icon(p: QPainter, name: str, rect: QRectF, color, width: float = 1.7, fill=None):
    """Stroke icon `name` into `rect` (square-fit, centred). `fill` optionally
    fills closed shapes (bolt) with a translucent colour."""
    fn = _ICONS.get(name)
    if fn is None:
        return
    col = QColor(color)
    p.save()
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    side = min(rect.width(), rect.height())
    s = side / 24.0
    p.translate(rect.center().x() - side / 2.0, rect.center().y() - side / 2.0)
    p.scale(s, s)
    pen = QPen(col, width)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)
    p.setBrush(QColor(fill) if fill is not None else Qt.BrushStyle.NoBrush)
    fn(p, col)
    p.restore()


def has_icon(name: str) -> bool:
    return name in _ICONS
