"""Generate cohesive GTK4 symbolic SVG UI icons for EstiSketch.

Every generated icon uses strictly filled ``#222222`` SVG shapes (zero
``stroke`` attributes and zero ``fill="none"`` elements) so GTK4's symbolic
icon recoloring renders them accurately with high contrast in both Light Mode
and Dark Mode. Subtle secondary fills use ``opacity="0.22"`` on non-overlapping
regions to preserve crisp architectural drafting hierarchy.
"""

from __future__ import annotations

import argparse
import math
from pathlib import Path
from typing import Sequence

ICON_COLOR = "#222222"
TINT_OPACITY = "0.22"
PRIMARY_SW = 1.8
SECONDARY_SW = 1.35
DEFAULT_OUTPUT_DIR = (
    Path(__file__).resolve().parent.parent / "src" / "EstiSketch" / "Icons"
)

Point = tuple[float, float]


def _fmt(val: float) -> str:
    """Format a coordinate concisely with trimmed trailing zeros."""
    text = f"{val:.2f}".rstrip("0").rstrip(".")
    return "0" if text == "-0" else text


def _path(
    d: str,
    *,
    evenodd: bool = False,
    opacity: str | None = None,
) -> str:
    """Build a filled symbolic SVG ``<path>`` element."""
    attrs = [f'fill="{ICON_COLOR}"']
    if evenodd:
        attrs.append('fill-rule="evenodd"')
    if opacity is not None:
        attrs.append(f'opacity="{opacity}"')
    attrs.append(f'd="{d}"')
    return f'  <path {" ".join(attrs)}/>'


def _circle_subpath(cx: float, cy: float, r: float) -> str:
    """Return a closed SVG subpath representing a circle."""
    return (
        f"M {_fmt(cx - r)} {_fmt(cy)} "
        f"A {_fmt(r)} {_fmt(r)} 0 1 0 {_fmt(cx + r)} {_fmt(cy)} "
        f"A {_fmt(r)} {_fmt(r)} 0 1 0 {_fmt(cx - r)} {_fmt(cy)} Z"
    )


def _rounded_rect_subpath(x: float, y: float, w: float, h: float, rx: float) -> str:
    """Return a closed SVG subpath for a rectangle with optional corner radius."""
    r = max(0.0, min(rx, w / 2.0, h / 2.0))
    if r <= 0.01:
        return (
            f"M {_fmt(x)} {_fmt(y)} "
            f"H {_fmt(x + w)} V {_fmt(y + h)} H {_fmt(x)} Z"
        )
    return (
        f"M {_fmt(x + r)} {_fmt(y)} "
        f"H {_fmt(x + w - r)} "
        f"A {_fmt(r)} {_fmt(r)} 0 0 1 {_fmt(x + w)} {_fmt(y + r)} "
        f"V {_fmt(y + h - r)} "
        f"A {_fmt(r)} {_fmt(r)} 0 0 1 {_fmt(x + w - r)} {_fmt(y + h)} "
        f"H {_fmt(x + r)} "
        f"A {_fmt(r)} {_fmt(r)} 0 0 1 {_fmt(x)} {_fmt(y + h - r)} "
        f"V {_fmt(y + r)} "
        f"A {_fmt(r)} {_fmt(r)} 0 0 1 {_fmt(x + r)} {_fmt(y)} Z"
    )


def filled_circle(
    cx: float,
    cy: float,
    r: float,
    *,
    opacity: str | None = None,
) -> str:
    """Return a filled circle element."""
    attrs = [f'fill="{ICON_COLOR}"']
    if opacity is not None:
        attrs.append(f'opacity="{opacity}"')
    return (
        f'  <circle {" ".join(attrs)} cx="{_fmt(cx)}" cy="{_fmt(cy)}" '
        f'r="{_fmt(r)}"/>'
    )


def filled_rect(
    x: float,
    y: float,
    w: float,
    h: float,
    *,
    rx: float = 0.0,
    opacity: str | None = None,
) -> str:
    """Return a filled rectangle element."""
    return _path(_rounded_rect_subpath(x, y, w, h, rx), opacity=opacity)


def tint_rect(x: float, y: float, w: float, h: float, rx: float = 0.0) -> str:
    """Return a subtle translucent fill rectangle."""
    return filled_rect(x, y, w, h, rx=rx, opacity=TINT_OPACITY)


def filled_poly(points: Sequence[Point], *, opacity: str | None = None) -> str:
    """Return a filled polygon element."""
    coords = " ".join(f"{_fmt(px)},{_fmt(py)}" for px, py in points)
    attrs = [f'fill="{ICON_COLOR}"']
    if opacity is not None:
        attrs.append(f'opacity="{opacity}"')
    return f'  <polygon {" ".join(attrs)} points="{coords}"/>'


def tint_poly(points: Sequence[Point]) -> str:
    """Return a subtle translucent fill polygon."""
    return filled_poly(points, opacity=TINT_OPACITY)


def tint_path(d: str) -> str:
    """Return a subtle translucent fill path."""
    return _path(d, opacity=TINT_OPACITY)


def capsule(
    x1: float,
    y1: float,
    x2: float,
    y2: float,
    sw: float = PRIMARY_SW,
) -> str:
    """Return a round-capped straight line segment converted to a filled path."""
    dx = x2 - x1
    dy = y2 - y1
    length = math.hypot(dx, dy)
    r = sw / 2.0
    if length < 1e-5:
        return filled_circle(x1, y1, r)
    nx = -dy / length * r
    ny = dx / length * r
    # In screen coordinates (Y-down), traveling from p2+n to p2-n passes on the
    # far side of p2 in CCW order, so SVG sweep-flag=0 produces outward end caps.
    d = (
        f"M {_fmt(x1 + nx)} {_fmt(y1 + ny)} "
        f"L {_fmt(x2 + nx)} {_fmt(y2 + ny)} "
        f"A {_fmt(r)} {_fmt(r)} 0 0 0 {_fmt(x2 - nx)} {_fmt(y2 - ny)} "
        f"L {_fmt(x1 - nx)} {_fmt(y1 - ny)} "
        f"A {_fmt(r)} {_fmt(r)} 0 0 0 {_fmt(x1 + nx)} {_fmt(y1 + ny)} Z"
    )
    return _path(d)


def polyline(
    points: Sequence[Point],
    sw: float = PRIMARY_SW,
    *,
    closed: bool = False,
) -> list[str]:
    """Return filled capsule segments for a polyline or closed polygon outline."""
    count = len(points)
    if count < 2:
        return []
    limit = count if closed else count - 1
    out: list[str] = []
    for idx in range(limit):
        x1, y1 = points[idx]
        x2, y2 = points[(idx + 1) % count]
        out.append(capsule(x1, y1, x2, y2, sw))
    return out


def rect_outline(
    x: float,
    y: float,
    w: float,
    h: float,
    sw: float = PRIMARY_SW,
    rx: float = 0.0,
) -> str:
    """Return a hollow rectangle whose outer bounds are ``(x, y, w, h)``."""
    outer = _rounded_rect_subpath(x, y, w, h, rx)
    inner_r = max(0.0, rx - sw * 0.75)
    inner = _rounded_rect_subpath(
        x + sw,
        y + sw,
        max(0.1, w - 2.0 * sw),
        max(0.1, h - 2.0 * sw),
        inner_r,
    )
    return _path(f"{outer} {inner}", evenodd=True)


def circle_outline(
    cx: float,
    cy: float,
    r: float,
    sw: float = PRIMARY_SW,
) -> str:
    """Return a hollow circular ring centered at ``(cx, cy)`` with centerline ``r``."""
    ro = r + sw / 2.0
    ri = max(0.1, r - sw / 2.0)
    return _path(
        f"{_circle_subpath(cx, cy, ro)} {_circle_subpath(cx, cy, ri)}",
        evenodd=True,
    )


def arc_stroke(
    cx: float,
    cy: float,
    r: float,
    start_deg: float,
    end_deg: float,
    sw: float = PRIMARY_SW,
) -> str:
    """Return an annular arc with rounded end caps.

    Angles are measured in degrees where 0 points right (+X) and 90 points down (+Y).
    """
    delta = end_deg - start_deg
    if abs(delta) >= 359.5:
        return circle_outline(cx, cy, r, sw)
    if abs(delta) < 1e-3:
        rad = math.radians(start_deg)
        return filled_circle(cx + r * math.cos(rad), cy + r * math.sin(rad), sw / 2.0)

    ro = r + sw / 2.0
    ri = max(0.05, r - sw / 2.0)
    cap_r = (ro - ri) / 2.0

    a0 = math.radians(start_deg)
    a1 = math.radians(end_deg)
    ox0, oy0 = cx + ro * math.cos(a0), cy + ro * math.sin(a0)
    ox1, oy1 = cx + ro * math.cos(a1), cy + ro * math.sin(a1)
    ix0, iy0 = cx + ri * math.cos(a0), cy + ri * math.sin(a0)
    ix1, iy1 = cx + ri * math.cos(a1), cy + ri * math.sin(a1)

    large_arc = 1 if abs(delta) > 180.0 else 0
    sweep_outer = 1 if delta > 0 else 0
    sweep_inner = 0 if delta > 0 else 1
    sweep_cap = 1 if delta > 0 else 0

    d = (
        f"M {_fmt(ox0)} {_fmt(oy0)} "
        f"A {_fmt(ro)} {_fmt(ro)} 0 {large_arc} {sweep_outer} {_fmt(ox1)} {_fmt(oy1)} "
        f"A {_fmt(cap_r)} {_fmt(cap_r)} 0 0 {sweep_cap} {_fmt(ix1)} {_fmt(iy1)} "
        f"A {_fmt(ri)} {_fmt(ri)} 0 {large_arc} {sweep_inner} {_fmt(ix0)} {_fmt(iy0)} "
        f"A {_fmt(cap_r)} {_fmt(cap_r)} 0 0 {sweep_cap} {_fmt(ox0)} {_fmt(oy0)} Z"
    )
    return _path(d)


def dashed_line(
    x1: float,
    y1: float,
    x2: float,
    y2: float,
    sw: float = SECONDARY_SW,
    dash: float = 1.9,
    gap: float = 2.0,
) -> list[str]:
    """Return dashed capsule segments between two points."""
    dx = x2 - x1
    dy = y2 - y1
    length = math.hypot(dx, dy)
    if length < 1e-4:
        return []
    ux, uy = dx / length, dy / length
    step = dash + gap
    pos = 0.0
    out: list[str] = []
    while pos < length - 0.15:
        end = min(length, pos + dash)
        out.append(
            capsule(
                x1 + ux * pos,
                y1 + uy * pos,
                x1 + ux * end,
                y1 + uy * end,
                sw,
            )
        )
        pos += step
    return out


def dashed_arc(
    cx: float,
    cy: float,
    r: float,
    start_deg: float,
    end_deg: float,
    sw: float = SECONDARY_SW,
    count: int = 4,
    duty: float = 0.56,
) -> list[str]:
    """Return evenly distributed dashed arc segments."""
    total = end_deg - start_deg
    step = total / max(1, count)
    seg = step * duty
    out: list[str] = []
    for idx in range(count):
        a0 = start_deg + idx * step
        out.append(arc_stroke(cx, cy, r, a0, a0 + seg, sw))
    return out


def arrow_head(
    tip_x: float,
    tip_y: float,
    dir_deg: float,
    length: float = 4.2,
    half_w: float = 2.4,
) -> str:
    """Return a filled directional triangle pointing along ``dir_deg``."""
    rad = math.radians(dir_deg)
    ux, uy = math.cos(rad), math.sin(rad)
    px, py = -uy, ux
    bx = tip_x - ux * length
    by = tip_y - uy * length
    return filled_poly([
        (tip_x, tip_y),
        (bx + px * half_w, by + py * half_w),
        (bx - px * half_w, by - py * half_w),
    ])


def hollow_poly(outer: Sequence[Point], inner: Sequence[Point]) -> str:
    """Return a hollow polygon using ``evenodd`` fill rule."""
    def _sub(pts: Sequence[Point]) -> str:
        first_x, first_y = pts[0]
        rest = " ".join(f"L {_fmt(px)} {_fmt(py)}" for px, py in pts[1:])
        return f"M {_fmt(first_x)} {_fmt(first_y)} {rest} Z"

    return _path(f"{_sub(outer)} {_sub(inner)}", evenodd=True)


def _icon_save() -> list[str]:
    outer = [(3.5, 3.5), (16.5, 3.5), (20.5, 7.5), (20.5, 20.5), (3.5, 20.5)]
    inner = [(5.3, 5.3), (15.7, 5.3), (18.7, 8.3), (18.7, 18.7), (5.3, 18.7)]
    return [
        tint_rect(7.2, 5.3, 7.6, 4.7, rx=0.6),
        hollow_poly(outer, inner),
        rect_outline(7.0, 5.0, 8.0, 5.3, 1.4, rx=0.6),
        filled_rect(12.2, 6.4, 1.3, 2.5, rx=0.3),
        rect_outline(7.0, 12.6, 10.0, 6.8, 1.4, rx=0.7),
    ]


def _icon_open() -> list[str]:
    return [
        tint_poly([(4.2, 18.5), (6.4, 10.8), (20.6, 10.8), (18.6, 18.5)]),
        *polyline(
            [(3.5, 18.2), (3.5, 6.0), (9.2, 6.0), (11.2, 8.2), (18.5, 8.2), (18.5, 10.6)],
            1.7,
        ),
        *polyline(
            [(3.5, 18.5), (6.3, 10.6), (20.8, 10.6), (18.2, 18.5), (3.5, 18.5)],
            1.7,
        ),
    ]


def _icon_export() -> list[str]:
    return [
        tint_rect(4.6, 14.0, 14.8, 5.0, rx=0.6),
        *polyline([(4.0, 13.0), (4.0, 19.6), (20.0, 19.6), (20.0, 13.0)], PRIMARY_SW),
        capsule(12.0, 14.6, 12.0, 4.4, 1.9),
        *polyline([(7.8, 8.6), (12.0, 4.4), (16.2, 8.6)], 1.9),
    ]


def _icon_undo() -> list[str]:
    return [
        arc_stroke(12.5, 14.0, 5.8, -110.0, 82.0, 1.9),
        capsule(5.8, 8.5, 10.6, 8.5, 1.9),
        *polyline([(8.8, 4.7), (4.9, 8.5), (8.8, 12.3)], 1.9),
    ]


def _icon_redo() -> list[str]:
    return [
        arc_stroke(11.5, 14.0, 5.8, -70.0, -262.0, 1.9),
        capsule(18.2, 8.5, 13.4, 8.5, 1.9),
        *polyline([(15.2, 4.7), (19.1, 8.5), (15.2, 12.3)], 1.9),
    ]


def _icon_clear_history() -> list[str]:
    return [
        arc_stroke(11.0, 11.5, 6.8, -165.0, 35.0, 1.75),
        *polyline([(3.2, 7.6), (4.5, 11.8), (8.3, 9.9)], 1.65),
        capsule(11.0, 7.8, 11.0, 11.8, 1.55),
        capsule(11.0, 11.8, 13.4, 13.2, 1.55),
        # Clear 'X' badge in bottom-right
        capsule(15.2, 15.2, 20.0, 20.0, 1.75),
        capsule(20.0, 15.2, 15.2, 20.0, 1.75),
    ]


def _icon_pointer() -> list[str]:
    tip = (6.0, 3.5)
    pts = [tip, (6.0, 18.0), (9.8, 14.5), (12.8, 20.4), (15.1, 19.2), (12.2, 13.5), (17.5, 13.5)]
    return [
        tint_poly(pts),
        *polyline(pts, 1.6, closed=True),
    ]


def _icon_panning() -> list[str]:
    return [
        capsule(12.0, 4.8, 12.0, 19.2, 1.7),
        capsule(4.8, 12.0, 19.2, 12.0, 1.7),
        arrow_head(12.0, 2.5, -90.0, 4.2, 2.5),
        arrow_head(12.0, 21.5, 90.0, 4.2, 2.5),
        arrow_head(2.5, 12.0, 180.0, 4.2, 2.5),
        arrow_head(21.5, 12.0, 0.0, 4.2, 2.5),
    ]


def _icon_draw_walls() -> list[str]:
    # Thick plan-view L-shaped architectural wall corner with wall-cavity tint.
    outer = [(3.5, 4.0), (20.5, 4.0), (20.5, 9.2), (8.7, 9.2), (8.7, 20.0), (3.5, 20.0)]
    inner = [(5.1, 5.6), (18.9, 5.6), (18.9, 7.6), (7.1, 7.6), (7.1, 18.4), (5.1, 18.4)]
    return [
        tint_poly(outer),
        hollow_poly(outer, inner),
        # Masonry hatch ticks indicating architectural wall section
        capsule(11.6, 5.6, 13.1, 7.6, 1.05),
        capsule(15.2, 5.6, 16.7, 7.6, 1.05),
        capsule(5.1, 12.0, 7.1, 13.5, 1.05),
        capsule(5.1, 15.6, 7.1, 17.1, 1.05),
    ]


def _icon_draw_rooms() -> list[str]:
    # Closed floor-plan room with floor tint and bottom doorway opening.
    return [
        tint_rect(4.6, 5.1, 14.8, 13.8),
        capsule(4.0, 4.5, 20.0, 4.5, 2.0),
        capsule(20.0, 4.5, 20.0, 19.5, 2.0),
        capsule(4.0, 4.5, 4.0, 19.5, 2.0),
        capsule(4.0, 19.5, 9.0, 19.5, 2.0),
        capsule(15.0, 19.5, 20.0, 19.5, 2.0),
        # Subtle interior room-area crosshair indicator
        capsule(10.0, 12.0, 14.0, 12.0, 1.2),
        capsule(12.0, 10.0, 12.0, 14.0, 1.2),
    ]


def _icon_add_floor_opening() -> list[str]:
    # Tinted solid floor slab surround with a clear hollow void opening.
    return [
        _path(
            f"{_rounded_rect_subpath(4.0, 4.0, 16.0, 16.0, 0.8)} "
            f"{_rounded_rect_subpath(6.8, 6.8, 10.4, 10.4, 0.3)}",
            evenodd=True,
            opacity=TINT_OPACITY,
        ),
        rect_outline(3.2, 3.2, 17.6, 17.6, 1.7, rx=1.0),
        rect_outline(6.6, 6.6, 10.8, 10.8, 1.4, rx=0.4),
        *dashed_line(8.2, 8.2, 15.8, 15.8, 1.35, dash=1.8, gap=1.8),
        *dashed_line(15.8, 8.2, 8.2, 15.8, 1.35, dash=1.8, gap=1.8),
    ]


def _icon_add_doors() -> list[str]:
    # Plan-view wall jambs, open vertical door leaf, and 90-deg swing arc.
    return [
        tint_path("M 6.0 18.0 V 6.0 A 12 12 0 0 1 18.0 18.0 Z"),
        filled_rect(2.5, 17.0, 4.3, 3.0, rx=0.4),
        filled_rect(17.2, 17.0, 4.3, 3.0, rx=0.4),
        capsule(6.0, 18.0, 6.0, 5.8, 2.0),
        *dashed_arc(6.0, 18.0, 12.0, -86.0, -2.0, 1.45, count=4, duty=0.58),
    ]


def _icon_add_windows() -> list[str]:
    return [
        tint_rect(4.7, 5.2, 14.6, 12.0),
        rect_outline(3.2, 3.8, 17.6, 14.8, 1.7, rx=0.8),
        capsule(12.0, 5.3, 12.0, 17.0, 1.45),
        capsule(4.7, 11.2, 19.3, 11.2, 1.45),
        capsule(2.5, 19.6, 21.5, 19.6, 2.0),
    ]


def _icon_stairs() -> list[str]:
    steps = [
        (3.5, 19.5), (3.5, 15.8), (7.5, 15.8), (7.5, 12.2),
        (11.5, 12.2), (11.5, 8.6), (15.5, 8.6), (15.5, 5.0),
        (20.5, 5.0), (20.5, 19.5),
    ]
    return [
        tint_poly(steps),
        *polyline(steps[:9], 1.8),
        capsule(3.5, 19.5, 20.5, 19.5, 1.7),
        capsule(20.5, 5.0, 20.5, 19.5, 1.7),
        # Ascending direction arrow above risers
        capsule(4.5, 10.6, 10.8, 4.3, 1.4),
        arrow_head(11.6, 3.5, -45.0, 3.5, 2.1),
    ]


def _icon_add_column() -> list[str]:
    return [
        tint_rect(8.5, 6.2, 7.0, 11.6),
        filled_rect(5.0, 3.2, 14.0, 2.6, rx=0.6),
        filled_rect(6.5, 5.3, 11.0, 1.6, rx=0.4),
        capsule(8.3, 6.8, 8.3, 17.4, 1.6),
        capsule(15.7, 6.8, 15.7, 17.4, 1.6),
        capsule(11.0, 7.2, 11.0, 17.0, 1.05),
        capsule(13.0, 7.2, 13.0, 17.0, 1.05),
        filled_rect(6.5, 17.1, 11.0, 1.6, rx=0.4),
        filled_rect(5.0, 18.2, 14.0, 2.6, rx=0.6),
    ]


def _icon_add_column_array() -> list[str]:
    # Clean row of 3 evenly spaced plan-view piers aligned along a guide edge.
    return [
        tint_rect(3.0, 12.2, 18.0, 3.8, rx=0.4),
        capsule(2.8, 16.0, 21.2, 16.0, 1.7),
        filled_rect(3.2, 8.6, 4.4, 5.4, rx=0.6),
        filled_rect(9.8, 8.6, 4.4, 5.4, rx=0.6),
        filled_rect(16.4, 8.6, 4.4, 5.4, rx=0.6),
        capsule(3.2, 5.2, 20.8, 5.2, 1.35),
        capsule(3.2, 3.8, 3.2, 6.6, 1.35),
        capsule(20.8, 3.8, 20.8, 6.6, 1.35),
    ]


def _icon_add_beam() -> list[str]:
    # Bold structural wide-flange I-beam elevation / cross-section silhouette.
    return [
        filled_rect(3.0, 4.0, 18.0, 3.2, rx=0.7),
        filled_rect(10.0, 7.0, 4.0, 10.0),
        filled_rect(3.0, 16.8, 18.0, 3.2, rx=0.7),
        tint_rect(4.2, 7.2, 5.8, 9.6),
        tint_rect(14.0, 7.2, 5.8, 9.6),
    ]


def _icon_add_railing() -> list[str]:
    return [
        capsule(2.8, 6.5, 21.2, 6.5, 2.0),
        capsule(3.8, 18.5, 20.2, 18.5, 1.7),
        capsule(4.0, 6.5, 4.0, 20.2, 1.9),
        capsule(20.0, 6.5, 20.0, 20.2, 1.9),
        capsule(8.0, 7.3, 8.0, 18.0, 1.45),
        capsule(12.0, 7.3, 12.0, 18.0, 1.45),
        capsule(16.0, 7.3, 16.0, 18.0, 1.45),
    ]


def _icon_add_fixture() -> list[str]:
    # Plan-view architectural vanity sink with basin tint, faucet spout, and drain.
    return [
        tint_rect(5.4, 7.6, 13.2, 10.2, rx=3.5),
        rect_outline(3.0, 4.0, 18.0, 16.0, 1.65, rx=2.2),
        rect_outline(5.4, 7.6, 13.2, 10.2, 1.35, rx=3.5),
        filled_circle(12.0, 13.2, 1.45),
        capsule(12.0, 4.4, 12.0, 9.0, 1.7),
        filled_circle(8.9, 5.9, 0.85),
        filled_circle(15.1, 5.9, 0.85),
    ]


def _icon_draw_cabinet_run() -> list[str]:
    return [
        filled_rect(2.4, 4.6, 19.2, 2.0, rx=0.5),
        rect_outline(3.0, 6.6, 18.0, 11.4, 1.5, rx=0.4),
        capsule(9.0, 7.4, 9.0, 17.2, 1.35),
        capsule(15.0, 7.4, 15.0, 17.2, 1.35),
        tint_rect(4.5, 8.1, 4.5, 8.4),
        tint_rect(9.7, 8.1, 4.6, 8.4),
        tint_rect(15.7, 8.1, 3.8, 8.4),
        # Cabinet door pulls
        capsule(7.3, 10.0, 7.3, 12.8, 1.2),
        capsule(10.7, 10.0, 10.7, 12.8, 1.2),
        capsule(16.7, 10.0, 16.7, 12.8, 1.2),
        # Toe-kick base
        filled_rect(4.2, 18.0, 15.6, 1.8, rx=0.3),
    ]


def _icon_add_kitchen_layout() -> list[str]:
    # Plan-view L-shaped counter with sink, cooktop burners, and island.
    l_pts = [(3.0, 3.5), (21.0, 3.5), (21.0, 20.5), (14.5, 20.5), (14.5, 10.0), (3.0, 10.0)]
    return [
        tint_poly(l_pts),
        *polyline(l_pts, 1.45, closed=True),
        # Sink basin on top run
        rect_outline(5.0, 5.1, 5.2, 3.4, 1.15, rx=0.6),
        # 4 cooktop burners on right run
        filled_circle(16.6, 13.0, 1.05),
        filled_circle(19.0, 13.0, 0.85),
        filled_circle(16.6, 16.0, 0.85),
        filled_circle(19.0, 16.0, 1.05),
        # Island rectangle
        tint_rect(3.8, 14.0, 7.8, 5.6, rx=0.6),
        rect_outline(3.3, 13.5, 8.8, 6.6, 1.4, rx=0.8),
    ]


def _icon_roof() -> list[str]:
    # Overhanging gable roof + chimney + compact house walls.
    return [
        tint_poly([(12.0, 5.0), (19.5, 11.4), (4.5, 11.4)]),
        filled_rect(15.6, 5.2, 2.3, 4.4, rx=0.3),
        *polyline([(2.5, 12.2), (12.0, 4.3), (21.5, 12.2)], 2.1),
        *polyline([(5.2, 11.6), (5.2, 19.6), (18.8, 19.6), (18.8, 11.6)], 1.75),
        rect_outline(10.0, 13.8, 4.0, 5.8, 1.35, rx=0.3),
    ]


def _icon_add_roof_line() -> list[str]:
    # Plan-view hip roof polygon with ridge, hip lines, and corner vertices.
    outer = [(3.5, 6.0), (20.5, 6.0), (20.5, 18.0), (3.5, 18.0)]
    return [
        tint_rect(4.9, 7.4, 14.2, 9.2),
        *polyline(outer, 1.6, closed=True),
        capsule(8.3, 12.0, 15.7, 12.0, 1.85),
        capsule(3.5, 6.0, 8.3, 12.0, 1.3),
        capsule(3.5, 18.0, 8.3, 12.0, 1.3),
        capsule(20.5, 6.0, 15.7, 12.0, 1.3),
        capsule(20.5, 18.0, 15.7, 12.0, 1.3),
        filled_circle(3.5, 6.0, 1.6),
        filled_circle(20.5, 6.0, 1.6),
        filled_circle(20.5, 18.0, 1.6),
        filled_circle(3.5, 18.0, 1.6),
    ]


def _icon_add_dimension() -> list[str]:
    return [
        capsule(3.6, 5.6, 3.6, 18.4, 1.75),
        capsule(20.4, 5.6, 20.4, 18.4, 1.75),
        capsule(7.0, 12.0, 17.0, 12.0, 1.75),
        arrow_head(4.9, 12.0, 180.0, 4.2, 2.7),
        arrow_head(19.1, 12.0, 0.0, 4.2, 2.7),
    ]


def _icon_add_dimension_chain() -> list[str]:
    # 3 vertical witness lines crossed by a continuous dim line with 45-deg ticks.
    return [
        capsule(4.2, 6.0, 4.2, 18.0, 1.55),
        capsule(12.0, 6.0, 12.0, 18.0, 1.55),
        capsule(19.8, 6.0, 19.8, 18.0, 1.55),
        capsule(2.6, 12.0, 21.4, 12.0, 1.65),
        capsule(2.5, 13.7, 5.9, 10.3, 1.75),
        capsule(10.3, 13.7, 13.7, 10.3, 1.75),
        capsule(18.1, 13.7, 21.5, 10.3, 1.75),
    ]


def _icon_add_radial_dimension() -> list[str]:
    # Circle arc with center crosshair and outward radial arrow.
    return [
        circle_outline(10.5, 13.5, 6.8, 1.65),
        filled_circle(10.5, 13.5, 1.35),
        capsule(10.5, 13.5, 15.8, 8.2, 1.6),
        arrow_head(17.1, 6.9, -45.0, 3.8, 2.3),
        capsule(17.5, 5.2, 21.2, 5.2, 1.45),
    ]


def _icon_add_leader() -> list[str]:
    # Arrow points bottom-left, rises to a horizontal landing shoulder + note line.
    return [
        arrow_head(3.2, 19.4, 135.0, 4.6, 2.6),
        capsule(4.8, 17.8, 11.4, 8.6, 1.75),
        capsule(11.4, 8.6, 20.8, 8.6, 1.75),
        capsule(13.8, 12.6, 20.6, 12.6, 1.5),
        capsule(13.8, 16.0, 18.6, 16.0, 1.5),
    ]


def _icon_add_text() -> list[str]:
    return [
        filled_rect(4.2, 4.0, 15.6, 2.7, rx=0.6),
        filled_rect(4.2, 4.0, 2.1, 4.2, rx=0.5),
        filled_rect(17.7, 4.0, 2.1, 4.2, rx=0.5),
        filled_rect(10.6, 6.2, 2.8, 13.2, rx=0.5),
        filled_rect(7.6, 17.8, 8.8, 2.2, rx=0.6),
    ]


def _icon_add_polyline() -> list[str]:
    pts = [(4.0, 17.5), (9.0, 7.0), (15.0, 15.8), (20.0, 6.0)]
    return [
        *polyline(pts, 1.75),
        filled_circle(pts[0][0], pts[0][1], 2.2),
        filled_circle(pts[1][0], pts[1][1], 2.2),
        filled_circle(pts[2][0], pts[2][1], 2.2),
        filled_circle(pts[3][0], pts[3][1], 2.2),
    ]


def _icon_add_circle() -> list[str]:
    return [
        circle_outline(12.0, 12.0, 8.0, 1.8),
        capsule(8.8, 12.0, 15.2, 12.0, 1.3),
        capsule(12.0, 8.8, 12.0, 15.2, 1.3),
        filled_circle(12.0, 12.0, 1.45),
    ]


def _icon_add_arc() -> list[str]:
    cx, cy, r = 12.0, 17.0, 10.4
    a0 = -142.0
    a1 = -38.0
    p0 = (cx + r * math.cos(math.radians(a0)), cy + r * math.sin(math.radians(a0)))
    p1 = (cx + r * math.cos(math.radians(a1)), cy + r * math.sin(math.radians(a1)))
    return [
        arc_stroke(cx, cy, r, a0, a1, 1.95),
        *dashed_line(cx, cy, p0[0], p0[1], 1.25, dash=1.7, gap=1.7),
        *dashed_line(cx, cy, p1[0], p1[1], 1.25, dash=1.7, gap=1.7),
        filled_circle(p0[0], p0[1], 2.05),
        filled_circle(p1[0], p1[1], 2.05),
        filled_circle(cx, cy, 1.85),
    ]


def _icon_zoom_in() -> list[str]:
    return [
        filled_circle(10.5, 10.5, 5.6, opacity=TINT_OPACITY),
        circle_outline(10.5, 10.5, 6.4, 1.9),
        capsule(15.2, 15.2, 20.4, 20.4, 2.3),
        capsule(7.4, 10.5, 13.6, 10.5, 1.75),
        capsule(10.5, 7.4, 10.5, 13.6, 1.75),
    ]


def _icon_zoom_out() -> list[str]:
    return [
        filled_circle(10.5, 10.5, 5.6, opacity=TINT_OPACITY),
        circle_outline(10.5, 10.5, 6.4, 1.9),
        capsule(15.2, 15.2, 20.4, 20.4, 2.3),
        capsule(7.4, 10.5, 13.6, 10.5, 1.75),
    ]


def _icon_zoom_reset() -> list[str]:
    return [
        *polyline([(4.0, 9.0), (4.0, 4.0), (9.0, 4.0)], 1.9),
        *polyline([(15.0, 4.0), (20.0, 4.0), (20.0, 9.0)], 1.9),
        *polyline([(20.0, 15.0), (20.0, 20.0), (15.0, 20.0)], 1.9),
        *polyline([(9.0, 20.0), (4.0, 20.0), (4.0, 15.0)], 1.9),
        tint_rect(9.0, 9.0, 6.0, 6.0, rx=0.8),
        rect_outline(8.4, 8.4, 7.2, 7.2, 1.5, rx=1.0),
    ]


def _icon_settings() -> list[str]:
    # Smooth 8-tooth gear with hollow center bore using evenodd fill.
    cx, cy = 12.0, 12.0
    outer_pts: list[Point] = []
    teeth = 8
    r_outer = 9.4
    r_inner = 6.9
    step = 360.0 / teeth
    for idx in range(teeth):
        base = idx * step
        for offset, radius in (
            (-11.0, r_outer),
            (11.0, r_outer),
            (17.5, r_inner),
            (step - 17.5, r_inner),
        ):
            rad = math.radians(base + offset)
            outer_pts.append((cx + radius * math.cos(rad), cy + radius * math.sin(rad)))
    first_x, first_y = outer_pts[0]
    rest = " ".join(f"L {_fmt(px)} {_fmt(py)}" for px, py in outer_pts[1:])
    gear_sub = f"M {_fmt(first_x)} {_fmt(first_y)} {rest} Z"
    bore_sub = _circle_subpath(cx, cy, 3.2)
    return [_path(f"{gear_sub} {bore_sub}", evenodd=True)]


def _icon_help() -> list[str]:
    return [
        circle_outline(12.0, 12.0, 8.6, 1.75),
        arc_stroke(12.0, 9.1, 2.7, -155.0, 58.0, 1.75),
        capsule(13.2, 11.4, 12.0, 13.7, 1.75),
        filled_circle(12.0, 16.8, 1.25),
    ]


def _icon_layers() -> list[str]:
    top = [(12.0, 3.8), (20.8, 8.3), (12.0, 12.8), (3.2, 8.3)]
    mid = [(3.4, 12.5), (12.0, 16.9), (20.6, 12.5)]
    bot = [(3.4, 16.3), (12.0, 20.7), (20.6, 16.3)]
    return [
        filled_poly(top, opacity=TINT_OPACITY),
        *polyline(top, 1.65, closed=True),
        *polyline(mid, 1.65),
        *polyline(bot, 1.65),
    ]


def _icon_wall_properties() -> list[str]:
    # Horizontal architectural wall cross-section with inward thickness arrows.
    return [
        tint_rect(3.0, 9.3, 18.0, 5.4),
        capsule(2.6, 8.6, 21.4, 8.6, 1.9),
        capsule(2.6, 15.4, 21.4, 15.4, 1.9),
        capsule(5.5, 9.3, 8.6, 14.7, 1.15),
        capsule(10.5, 9.3, 13.6, 14.7, 1.15),
        capsule(15.5, 9.3, 18.6, 14.7, 1.15),
        # Opposing arrowheads measuring wall thickness
        capsule(12.0, 2.4, 12.0, 5.4, 1.35),
        arrow_head(12.0, 7.6, 90.0, 3.1, 2.2),
        capsule(12.0, 18.6, 12.0, 21.6, 1.35),
        arrow_head(12.0, 16.4, -90.0, 3.1, 2.2),
    ]


def _icon_right_panel_open() -> list[str]:
    # Shown when sidebar IS visible: tinted open right pane + collapse chevron '>'.
    return [
        tint_rect(13.8, 4.8, 6.1, 14.4),
        rect_outline(2.6, 3.4, 18.8, 17.2, 1.7, rx=2.2),
        capsule(13.8, 4.5, 13.8, 19.5, 1.6),
        *polyline([(7.4, 9.2), (10.3, 12.0), (7.4, 14.8)], 1.7),
    ]


def _icon_right_panel_close() -> list[str]:
    # Shown when sidebar IS hidden: narrow collapsed edge + expand chevron '<'.
    return [
        rect_outline(2.6, 3.4, 18.8, 17.2, 1.7, rx=2.2),
        capsule(17.2, 4.5, 17.2, 19.5, 1.6),
        *polyline([(12.5, 9.2), (9.6, 12.0), (12.5, 14.8)], 1.7),
    ]


ICON_BUILDERS = {
    "save": _icon_save,
    "open": _icon_open,
    "export": _icon_export,
    "undo": _icon_undo,
    "redo": _icon_redo,
    "clear_history": _icon_clear_history,
    "pointer": _icon_pointer,
    "panning": _icon_panning,
    "draw_walls": _icon_draw_walls,
    "draw_rooms": _icon_draw_rooms,
    "add_floor_opening": _icon_add_floor_opening,
    "add_doors": _icon_add_doors,
    "add_windows": _icon_add_windows,
    "stairs": _icon_stairs,
    "add_column": _icon_add_column,
    "add_column_array": _icon_add_column_array,
    "add_beam": _icon_add_beam,
    "add_railing": _icon_add_railing,
    "add_fixture": _icon_add_fixture,
    "draw_cabinet_run": _icon_draw_cabinet_run,
    "add_kitchen_layout": _icon_add_kitchen_layout,
    "roof": _icon_roof,
    "add_roof_line": _icon_add_roof_line,
    "add_dimension": _icon_add_dimension,
    "add_dimension_chain": _icon_add_dimension_chain,
    "add_radial_dimension": _icon_add_radial_dimension,
    "add_leader": _icon_add_leader,
    "add_text": _icon_add_text,
    "add_polyline": _icon_add_polyline,
    "add_circle": _icon_add_circle,
    "add_arc": _icon_add_arc,
    "zoom_in": _icon_zoom_in,
    "zoom_out": _icon_zoom_out,
    "zoom_reset": _icon_zoom_reset,
    "settings": _icon_settings,
    "help": _icon_help,
    "layers": _icon_layers,
    "wall_properties": _icon_wall_properties,
    "right_panel_open": _icon_right_panel_open,
    "right_panel_close": _icon_right_panel_close,
}


def render_svg(elements: Sequence[str]) -> str:
    """Wrap filled SVG elements in a clean ``24x24`` symbolic SVG document."""
    lines = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24">',
        *elements,
        "</svg>",
        "",
    ]
    return "\n".join(lines)


def generate_all_icons(output_dir: Path = DEFAULT_OUTPUT_DIR) -> list[Path]:
    """Generate all EstiSketch UI symbolic SVG icons into ``output_dir``.

    Args:
        output_dir: Target directory for ``estisketch-<slug>-symbolic.svg`` files.

    Returns:
        List of written SVG file paths in deterministic order.
    """
    output_dir.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    for key in sorted(ICON_BUILDERS):
        slug = key.replace("_", "-")
        out_path = output_dir / f"estisketch-{slug}-symbolic.svg"
        svg_text = render_svg(ICON_BUILDERS[key]())
        out_path.write_text(svg_text, encoding="utf-8", newline="\n")
        written.append(out_path)
    return written


def main() -> None:
    """CLI entry point for regenerating EstiSketch symbolic UI icons."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=DEFAULT_OUTPUT_DIR,
        help="Directory where estisketch-*-symbolic.svg files will be written.",
    )
    args = parser.parse_args()
    written = generate_all_icons(args.output_dir)
    print(f"Generated {len(written)} symbolic SVG icons in {args.output_dir}")


if __name__ == "__main__":
    main()
