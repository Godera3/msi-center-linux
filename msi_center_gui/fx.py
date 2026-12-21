"""MSI Center for Linux — fx: stateless, deterministic helpers.

Pure functions of position + time + parameters. Nothing here touches Qt, the
clock or the filesystem, so every function can be unit-tested headless and the
widgets that call them stay trivially reproducible (same inputs -> same pixels).

Sections: scalar/easing · colour · gauge geometry · fan-curve model ·
          light/dash effects · formatting
"""

from __future__ import annotations

import math

# ═════════════════════════════ scalar + easing ═════════════════════════════


def clamp(v, lo, hi):
    return lo if v < lo else hi if v > hi else v


def lerp(a, b, t):
    return a + (b - a) * t


def remap(x, a0, a1, b0, b1, clip=True):
    if a1 == a0:
        return b0
    t = (x - a0) / (a1 - a0)
    if clip:
        t = clamp(t, 0.0, 1.0)
    return b0 + (b1 - b0) * t


def smoothstep(e0, e1, x):
    if e1 == e0:
        return 1.0 if x >= e1 else 0.0
    t = clamp((x - e0) / (e1 - e0), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def out_cubic(t):
    t = clamp(t, 0.0, 1.0)
    return 1.0 - (1.0 - t) ** 3


def in_out_cubic(t):
    t = clamp(t, 0.0, 1.0)
    return 4 * t * t * t if t < 0.5 else 1 - ((-2 * t + 2) ** 3) / 2


def nice_range(lo, hi, min_span):
    """Widen [lo, hi] to at least min_span, keeping it centred."""
    span = hi - lo
    if span >= min_span:
        pad = span * 0.08
        return lo - pad, hi + pad
    mid = (hi + lo) / 2.0
    return mid - min_span / 2.0, mid + min_span / 2.0


# ═════════════════════════════ colour (hex strings) ═════════════════════════════


def hex_rgb(h: str):
    h = h.lstrip("#")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def rgb_hex(r, g, b) -> str:
    return "#{:02x}{:02x}{:02x}".format(
        int(clamp(round(r), 0, 255)), int(clamp(round(g), 0, 255)), int(clamp(round(b), 0, 255)))


def mix_hex(a: str, b: str, t: float) -> str:
    t = clamp(t, 0.0, 1.0)
    ra, ga, ba = hex_rgb(a)
    rb, gb, bb = hex_rgb(b)
    return rgb_hex(ra + (rb - ra) * t, ga + (gb - ga) * t, ba + (bb - ba) * t)


def zone(v, warn, bad) -> str:
    """'ok' | 'warn' | 'bad' for a higher-is-worse quantity."""
    if v is None:
        return "idle"
    if v >= bad:
        return "bad"
    if v >= warn:
        return "warn"
    return "ok"


def heat_color(v, warn, bad, c_ok, c_warn, c_bad, soft=6.0) -> str:
    """Zone colour with a short blend either side of each threshold, so a
    gauge shifts colour smoothly instead of snapping."""
    if v <= warn - soft:
        return c_ok
    if v < warn:
        return mix_hex(c_ok, c_warn, (v - (warn - soft)) / soft)
    if v <= bad - soft:
        return c_warn
    if v < bad:
        return mix_hex(c_warn, c_bad, (v - (bad - soft)) / soft)
    return c_bad


def ramp_hex(t: float, stops) -> str:
    """Piecewise colour ramp. stops: [(pos 0..1, '#rrggbb'), ...] ascending."""
    t = clamp(t, 0.0, 1.0)
    if t <= stops[0][0]:
        return stops[0][1]
    for (p0, c0), (p1, c1) in zip(stops, stops[1:]):
        if t <= p1:
            return mix_hex(c0, c1, (t - p0) / (p1 - p0) if p1 != p0 else 1.0)
    return stops[-1][1]


# ═════════════════════════════ gauge geometry ═════════════════════════════
# 270° gauge: starts lower-left (225°), sweeps clockwise to lower-right (-45°).
# Angles are "math" angles in degrees: 0° = 3 o'clock, counter-clockwise positive.

ARC_START_DEG = 225.0
ARC_SWEEP_DEG = 270.0


def arc_angle(frac: float) -> float:
    return ARC_START_DEG - ARC_SWEEP_DEG * clamp(frac, 0.0, 1.0)


def polar(cx, cy, r, deg):
    rad = math.radians(deg)
    return cx + r * math.cos(rad), cy - r * math.sin(rad)


def frac_from_xy(cx, cy, x, y) -> float:
    """Inverse of arc_angle for a point; points in the dead gap snap to the nearer end."""
    ang = math.degrees(math.atan2(cy - y, x - cx))
    d = (ARC_START_DEG - ang) % 360.0
    if d <= ARC_SWEEP_DEG:
        return d / ARC_SWEEP_DEG
    return 1.0 if d < ARC_SWEEP_DEG + (360.0 - ARC_SWEEP_DEG) / 2.0 else 0.0


def needle_points(cx, cy, deg, r_in, r_out, base_w, tip_w=0.8):
    """Tapered needle quad (4 points) from r_in to r_out along `deg`."""
    rad = math.radians(deg)
    ux, uy = math.cos(rad), -math.sin(rad)
    px, py = -uy, ux
    ax, ay = cx + ux * r_in, cy + uy * r_in
    bx, by = cx + ux * r_out, cy + uy * r_out
    hb, ht = base_w / 2.0, tip_w / 2.0
    return [(ax + px * hb, ay + py * hb), (bx + px * ht, by + py * ht),
            (bx - px * ht, by - py * ht), (ax - px * hb, ay - py * hb)]


def tick_specs(n_minor=20, major_every=5):
    """[(frac, is_major)] for n_minor+1 ticks."""
    return [(i / n_minor, i % major_every == 0) for i in range(n_minor + 1)]


def rotor_speed_dps(frac: float, max_dps=640.0, exponent=0.7) -> float:
    """Display speed of a fan rotor, deg/s. Capped below the point where a
    7-blade rotor aliases backwards at 30 fps (blade pitch / 2 per frame)."""
    f = clamp(frac, 0.0, 1.0)
    return 0.0 if f <= 0.0 else max_dps * (f ** exponent)


def clamp_thresholds(start, stop, moved="stop", lo=0, hi=100, min_gap=1):
    """Keep charge thresholds in [lo, hi] with start + min_gap <= stop.
    `moved` says which handle the user touched; the other yields."""
    start = int(clamp(round(start), lo, hi))
    stop = int(clamp(round(stop), lo, hi))
    if start + min_gap > stop:
        if moved == "start":
            start = stop - min_gap
            if start < lo:
                start, stop = lo, lo + min_gap
        else:
            stop = start + min_gap
            if stop > hi:
                stop, start = hi, hi - min_gap
    return start, stop


def perceived_brightness(pct: float) -> float:
    """Approx. perceived lightness (CIE L*, 0..1) for a backlight that is
    linear in luminance. Drives the Display page's response curve."""
    y = clamp(pct, 0.0, 100.0) / 100.0
    lstar = 903.3 * y if y <= 0.008856 else 116.0 * (y ** (1.0 / 3.0)) - 16.0
    return clamp(lstar / 100.0, 0.0, 1.0)


# ═════════════════════════════ fan-curve model ═════════════════════════════
# A curve is a list of (temp_c, rpm). Piecewise-linear between points, flat
# outside — the same shape an EC curve table has.

CURVE_T_MIN, CURVE_T_MAX = 30.0, 100.0
CURVE_MIN_POINTS, CURVE_MAX_POINTS = 3, 8
CURVE_MIN_GAP_C = 2.0

# GUI-side guard (NOT a substitute for the EC's own thermal protection):
# at a given temperature the fan may not be commanded below this fraction of
# max RPM. Drawn as the hatched "no-go" zone in the editor.
SAFE_FLOOR_FRAC = [(60.0, 0.0), (70.0, 0.25), (80.0, 0.47), (90.0, 0.70), (100.0, 0.70)]


def curve_eval(points, x):
    pts = sorted(points)
    if not pts:
        return 0.0
    if x <= pts[0][0]:
        return float(pts[0][1])
    if x >= pts[-1][0]:
        return float(pts[-1][1])
    for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
        if x0 <= x <= x1:
            return float(y0) if x1 == x0 else y0 + (y1 - y0) * (x - x0) / (x1 - x0)
    return float(pts[-1][1])


def safe_floor(temp, max_rpm):
    return curve_eval(SAFE_FLOOR_FRAC, temp) * max_rpm


def move_point(points, i, x, y, max_rpm, t_lo=CURVE_T_MIN, t_hi=CURVE_T_MAX,
               gap=CURVE_MIN_GAP_C):
    """Move point i to (x, y) under the editor's rules and return the new list:
    order is preserved (min gap to neighbours), speed never falls below the
    safety floor, and speed stays non-decreasing with temperature — neighbours
    are pushed along rather than blocking the drag."""
    pts = [[float(a), float(b)] for a, b in points]
    n = len(pts)
    lo_x = pts[i - 1][0] + gap if i > 0 else t_lo
    hi_x = pts[i + 1][0] - gap if i < n - 1 else t_hi
    x = clamp(x, lo_x, hi_x)
    y = clamp(y, safe_floor(x, max_rpm), max_rpm)
    pts[i] = [x, y]
    for j in range(i + 1, n):
        pts[j][1] = max(pts[j][1], y)
    for j in range(i - 1, -1, -1):
        pts[j][1] = max(safe_floor(pts[j][0], max_rpm), min(pts[j][1], y))
    return [(a, b) for a, b in pts]


def normalize_curve(points, max_rpm, t_lo=CURVE_T_MIN, t_hi=CURVE_T_MAX, gap=CURVE_MIN_GAP_C):
    """Sort, bound, de-duplicate and make a loaded curve obey the editor's rules."""
    pts = sorted((clamp(float(t), t_lo, t_hi), clamp(float(r), 0.0, max_rpm)) for t, r in points)
    out = []
    for t, r in pts:
        if out and t - out[-1][0] < gap:
            t = out[-1][0] + gap
            if t > t_hi:
                break
        out.append((t, r))
    run = 0.0
    fixed = []
    for t, r in out:
        run = max(run, r, safe_floor(t, max_rpm))
        fixed.append((t, run))
    return fixed[:CURVE_MAX_POINTS]


def insert_point(points, x, max_rpm):
    """Add a point at temperature x lying on the current curve."""
    pts = sorted(points)
    if len(pts) >= CURVE_MAX_POINTS:
        return pts
    x = clamp(x, CURVE_T_MIN, CURVE_T_MAX)
    if any(abs(px - x) < CURVE_MIN_GAP_C for px, _ in pts):
        return pts
    y = max(curve_eval(pts, x), safe_floor(x, max_rpm))
    pts.append((x, y))
    return normalize_curve(pts, max_rpm)


def remove_point(points, i):
    pts = sorted(points)
    if len(pts) <= CURVE_MIN_POINTS or not (0 <= i < len(pts)):
        return pts
    del pts[i]
    return pts


_PRESET_TEMPS = (40.0, 50.0, 60.0, 70.0, 80.0, 90.0)
_PRESETS = {
    "silent": (0.10, 0.15, 0.22, 0.38, 0.62, 0.85),
    "balanced": (0.18, 0.25, 0.36, 0.52, 0.74, 0.92),
    "performance": (0.30, 0.40, 0.55, 0.72, 0.90, 1.00),
}


def preset_curve(name, max_rpm):
    fr = _PRESETS.get(name, _PRESETS["balanced"])
    return normalize_curve([(t, f * max_rpm) for t, f in zip(_PRESET_TEMPS, fr)], max_rpm)


def curves_equal(a, b, tol=0.5):
    if len(a) != len(b):
        return False
    return all(abs(p[0] - q[0]) <= tol and abs(p[1] - q[1]) <= tol * 10
               for p, q in zip(sorted(a), sorted(b)))


# ═════════════════════════════ light + dash effects ═════════════════════════════


def ripple(x_norm: float, t: float, spread: float = 0.55) -> float:
    """Wave front 0->1 travelling in +x: x_norm=0 switches first. t in 0..1."""
    e0 = clamp(x_norm, 0.0, 1.0) * spread
    return smoothstep(e0, e0 + (1.0 - spread), t)


def sweep_dash(perimeter: float, pen_w: float, t: float, seg_frac: float = 0.24):
    """(pattern, offset) for a QPen so ONE bright segment travels once around a
    closed path of length `perimeter` as t goes 0 -> 1 (pattern/offset are in
    pen-width units, as Qt wants them)."""
    seg = perimeter * seg_frac
    start = clamp(t, 0.0, 1.0) * (perimeter + seg) - seg
    return [seg / pen_w, (perimeter * 2.0) / pen_w], -start / pen_w


def pulse(t: float) -> float:
    """One-shot glow envelope: 0 -> 1 -> 0 over t in 0..1 (peaks at 0.25)."""
    t = clamp(t, 0.0, 1.0)
    return smoothstep(0.0, 0.25, t) * (1.0 - smoothstep(0.25, 1.0, t))


# ═════════════════════════════ formatting ═════════════════════════════


def fmt_minutes(m):
    if m is None:
        return None
    m = int(m)
    if m <= 0:
        return None
    h, mm = divmod(m, 60)
    return f"{h}h {mm:02d}m" if h else f"{mm}m"


def fmt_uptime(s: float) -> str:
    s = int(s)
    d, rem = divmod(s, 86400)
    h, rem = divmod(rem, 3600)
    m, sec = divmod(rem, 60)
    return (f"{d}d " if d else "") + f"{h:02d}:{m:02d}:{sec:02d}"


def fmt_ago(ts: float, now: float) -> str:
    n = int(now - ts)
    if n < 10:
        return "just now"
    if n < 60:
        return f"{n}s ago"
    if n < 3600:
        return f"{n // 60} min ago"
    return f"{n // 3600} h ago"


def fmt_mem(mb: float) -> str:
    return f"{mb / 1024:.1f} GB" if mb >= 1024 else f"{mb:.0f} MB"


def fmt_rpm(v) -> str:
    return "—" if v is None else f"{int(round(v)):,}"


def fmt_seconds(s: float) -> str:
    return f"{s * 1000:.0f} ms" if s < 1.0 else f"{s:.2f} s"
