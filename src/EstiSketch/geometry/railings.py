"""Headless geometry, post-spacing, snapping, and callout helpers for :class:`Railing`."""

from __future__ import annotations

import math
from typing import Iterable, Protocol, Sequence

from ..measurement_utils import format_metric, is_metric

Point = tuple[float, float]


class RailingLike(Protocol):
    """Structural protocol for headless railing geometry helpers."""

    start: Point
    end: Point
    height: float
    rail_width: float
    post_size: float
    post_spacing: float
    style: str
    material: str
    include_start_post: bool
    include_end_post: bool
    custom_name: str


class SupportColumnLike(Protocol):
    """Structural protocol for column support snapping."""

    x: float
    y: float
    visible: bool


class SupportWallLike(Protocol):
    """Structural protocol for wall endpoint / centerline snapping."""

    start: Point
    end: Point
    visible: bool


class SupportRailingLike(Protocol):
    """Structural protocol for existing railing endpoint snapping."""

    start: Point
    end: Point
    visible: bool


class SupportRoomLike(Protocol):
    """Structural protocol for room / slab edge snapping."""

    @property
    def points(self) -> Sequence[Point]:
        """Ordered polygon vertices in inches."""
        ...

    visible: bool


_RAILING_STYLE_TAGS: dict[str, str] = {
    "baluster": "RAIL",
    "cable": "CABLE",
    "glass": "GLASS GUARD",
    "horizontal_slat": "SLAT",
    "solid_half_wall": "HALF-WALL",
}

_RAILING_MAT_TAGS: dict[str, str] = {
    "wood": "WOOD",
    "cedar": "CEDAR",
    "painted_wood": "PAINTED",
    "metal": "METAL",
    "aluminum": "ALUM",
    "vinyl": "VINYL",
}


def railing_axis_frame(start: Point, end: Point) -> tuple[float, Point, Point]:
    """Return ``(length_in, unit_axis, unit_normal)`` in 2D Y-down model space.

    ``unit_normal`` is rotated +90 degrees in Y-down coordinates ``(-uy, ux)``.
    If ``start`` and ``end`` coincide, returns ``(0.0, (1.0, 0.0), (0.0, 1.0))``.
    """
    dx = float(end[0]) - float(start[0])
    dy = float(end[1]) - float(start[1])
    span = math.hypot(dx, dy)
    if span <= 1e-6:
        return (0.0, (1.0, 0.0), (0.0, 1.0))
    ux = dx / span
    uy = dy / span
    return (span, (ux, uy), (-uy, ux))


def railing_world_corners(railing: RailingLike) -> list[Point]:
    """Return the 4 footprint corners ``(x, y)`` of ``railing`` in inches."""
    _, _, (nx, ny) = railing_axis_frame(railing.start, railing.end)
    hw = max(1.5, float(railing.rail_width), float(railing.post_size)) * 0.5
    sx, sy = float(railing.start[0]), float(railing.start[1])
    ex, ey = float(railing.end[0]), float(railing.end[1])
    return [
        (sx + nx * hw, sy + ny * hw),
        (ex + nx * hw, ey + ny * hw),
        (ex - nx * hw, ey - ny * hw),
        (sx - nx * hw, sy - ny * hw),
    ]


def point_in_railing(railing: RailingLike, px: float, py: float, tolerance: float = 0.0) -> bool:
    """Return True if ``(px, py)`` in inches lies inside ``railing`` within ``tolerance``."""
    span, (ux, uy), (nx, ny) = railing_axis_frame(railing.start, railing.end)
    tol = float(tolerance)
    hw = max(1.5, float(railing.rail_width), float(railing.post_size)) * 0.5 + tol
    if span <= 1e-6:
        return math.hypot(float(px) - float(railing.start[0]),
                          float(py) - float(railing.start[1])) <= hw
    rx = float(px) - float(railing.start[0])
    ry = float(py) - float(railing.start[1])
    u = rx * ux + ry * uy
    v = rx * nx + ry * ny
    return -tol <= u <= span + tol and -hw <= v <= hw


def compute_railing_post_positions(railing: RailingLike) -> list[Point]:
    """Return post center coordinates ``[(x, y), ...]`` in inches along ``railing``.

    Evenly spaces intermediate posts so no clear span exceeds ``railing.post_spacing``,
    and includes start/end posts according to ``include_start_post`` and
    ``include_end_post``.
    """
    sx, sy = float(railing.start[0]), float(railing.start[1])
    ex, ey = float(railing.end[0]), float(railing.end[1])
    span = math.hypot(ex - sx, ey - sy)
    inc_start = bool(getattr(railing, "include_start_post", True))
    inc_end = bool(getattr(railing, "include_end_post", True))
    if span <= 1e-4:
        return [(sx, sy)] if (inc_start or inc_end) else []

    max_step = max(12.0, float(getattr(railing, "post_spacing", 72.0) or 72.0))
    num_bays = max(1, math.ceil(span / max_step))
    positions: list[Point] = []
    for idx in range(num_bays + 1):
        if idx == 0 and not inc_start:
            continue
        if idx == num_bays and not inc_end:
            continue
        t = idx / num_bays
        positions.append((sx + (ex - sx) * t, sy + (ey - sy) * t))
    return positions


def _closest_point_on_segment(px: float, py: float, a: Point, b: Point) -> Point:
    ax, ay = float(a[0]), float(a[1])
    bx, by = float(b[0]), float(b[1])
    abx = bx - ax
    aby = by - ay
    denom = abx * abx + aby * aby
    if denom <= 1e-9:
        return (ax, ay)
    t = max(0.0, min(1.0, ((px - ax) * abx + (py - ay) * aby) / denom))
    return (ax + abx * t, ay + aby * t)


def snap_railing_endpoint(
    px: float,
    py: float,
    *,
    columns: Iterable[SupportColumnLike] = (),
    walls: Iterable[SupportWallLike] = (),
    railings: Iterable[SupportRailingLike] = (),
    rooms: Iterable[SupportRoomLike] = (),
    tolerance: float = 10.0,
) -> tuple[Point, str | None]:
    """Snap a railing endpoint in inches to nearby railings, columns, walls, or deck/slab edges.

    Priority inside ``tolerance`` inches:
    1. Existing visible railing endpoint (``"Railing End"``)
    2. Visible column center (``"Column"``)
    3. Visible wall endpoint (``"Wall End"``)
    4. Visible room/slab polygon corner or edge (``"Deck/Slab Edge"``)
    5. Nearest projection on wall centerline (``"Wall"``)
    """
    tol = max(0.5, float(tolerance))
    fx, fy = float(px), float(py)

    def _best_pt(candidates: Iterable[Point]) -> Point | None:
        best_d = tol
        best: Point | None = None
        for cx, cy in candidates:
            d = math.hypot(fx - cx, fy - cy)
            if d <= best_d:
                best_d = d
                best = (cx, cy)
        return best

    rail_pts: list[Point] = []
    for r in railings:
        if getattr(r, "visible", True):
            rail_pts.append((float(r.start[0]), float(r.start[1])))
            rail_pts.append((float(r.end[0]), float(r.end[1])))
    hit = _best_pt(rail_pts)
    if hit is not None:
        return (hit, "Railing End")

    col_pts = [
        (float(c.x), float(c.y))
        for c in columns
        if getattr(c, "visible", True)
    ]
    hit = _best_pt(col_pts)
    if hit is not None:
        return (hit, "Column")

    wall_end_pts: list[Point] = []
    wall_seg_pts: list[Point] = []
    for w in walls:
        if not getattr(w, "visible", True):
            continue
        p0 = (float(w.start[0]), float(w.start[1]))
        p1 = (float(w.end[0]), float(w.end[1]))
        wall_end_pts.extend((p0, p1))
        wall_seg_pts.append(_closest_point_on_segment(fx, fy, p0, p1))
    hit = _best_pt(wall_end_pts)
    if hit is not None:
        return (hit, "Wall End")

    room_corners: list[Point] = []
    room_edges: list[Point] = []
    for room in rooms:
        if not getattr(room, "visible", True):
            continue
        pts = list(getattr(room, "points", ()) or ())
        if len(pts) < 2:
            continue
        for idx, pt in enumerate(pts):
            p0 = (float(pt[0]), float(pt[1]))
            p1_raw = pts[(idx + 1) % len(pts)]
            p1 = (float(p1_raw[0]), float(p1_raw[1]))
            room_corners.append(p0)
            room_edges.append(_closest_point_on_segment(fx, fy, p0, p1))
    hit = _best_pt(room_corners) or _best_pt(room_edges)
    if hit is not None:
        return (hit, "Deck/Slab Edge")

    hit = _best_pt(wall_seg_pts)
    if hit is not None:
        return (hit, "Wall")

    return ((fx, fy), None)


def format_railing_callout(railing: RailingLike) -> str:
    """Return a concise architectural callout (e.g. ``36\" WOOD RAIL``)."""
    custom = str(getattr(railing, "custom_name", "") or "").strip()
    if custom:
        return custom
    h = float(getattr(railing, "height", 36.0) or 36.0)
    if is_metric():
        h_str = format_metric(h)
    else:
        h_str = f'{h:.0f}"' if abs(h - round(h)) < 0.05 else f'{h:.1f}"'
    mat = str(getattr(railing, "material", "wood") or "wood").lower()
    mat_tag = _RAILING_MAT_TAGS.get(mat, mat.upper())
    style = str(getattr(railing, "style", "baluster") or "baluster").lower()
    style_tag = _RAILING_STYLE_TAGS.get(style, "RAIL")
    return f"{h_str} {mat_tag} {style_tag}"
