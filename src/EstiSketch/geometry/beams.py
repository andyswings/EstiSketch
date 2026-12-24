"""Headless geometry, snapping, and callout helpers for :class:`Beam` objects."""

from __future__ import annotations

import math
from typing import Iterable, Protocol

from ..measurement_utils import format_length_compact
from .wall_joins import WallJoinSegment, collect_wall_corner_points

Point = tuple[float, float]


class BeamGeometryLike(Protocol):
    """Structural protocol for headless beam geometry helpers."""

    start: Point
    end: Point
    width: float
    depth: float
    elevation: float
    beam_type: str
    material: str
    profile: str
    cantilever_start: float
    cantilever_end: float


class BeamLike(BeamGeometryLike, Protocol):
    """Structural protocol for beams including display metadata."""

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


_BEAM_TYPE_TAGS: dict[str, str] = {
    "load_bearing": "LB",
    "decorative": "DEC",
    "cantilever": "CANT",
    "header": "HDR",
    "ridge": "RIDGE",
}

_BEAM_MAT_TAGS: dict[str, str] = {
    "wood": "WOOD",
    "lvl": "LVL",
    "glulam": "GLULAM",
    "cedar": "CEDAR",
    "painted_wood": "PAINTED",
    "steel": "STEEL",
    "concrete": "CONC",
}


def beam_axis_frame(start: Point, end: Point) -> tuple[float, Point, Point]:
    """Return ``(span_in, unit_axis, unit_normal)`` in 2D Y-down model space.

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


def beam_effective_endpoints(beam: BeamGeometryLike) -> tuple[Point, Point]:
    """Return ``(eff_start, eff_end)`` in inches including cantilevers."""
    span, (ux, uy), _ = beam_axis_frame(beam.start, beam.end)
    if span <= 1e-6:
        s0 = (float(beam.start[0]), float(beam.start[1]))
        e0 = (float(beam.end[0]), float(beam.end[1]))
        return (s0, e0)
    cs = max(0.0, float(beam.cantilever_start))
    ce = max(0.0, float(beam.cantilever_end))
    return (
        (float(beam.start[0]) - ux * cs, float(beam.start[1]) - uy * cs),
        (float(beam.end[0]) + ux * ce, float(beam.end[1]) + uy * ce),
    )


def beam_world_corners(beam: BeamGeometryLike) -> list[Point]:
    """Return the 4 footprint corners ``(x, y)`` of ``beam`` in inches."""
    eff_start, eff_end = beam_effective_endpoints(beam)
    _, _, (nx, ny) = beam_axis_frame(beam.start, beam.end)
    hw = max(0.5, float(beam.width) * 0.5)
    return [
        (eff_start[0] + nx * hw, eff_start[1] + ny * hw),
        (eff_end[0] + nx * hw, eff_end[1] + ny * hw),
        (eff_end[0] - nx * hw, eff_end[1] - ny * hw),
        (eff_start[0] - nx * hw, eff_start[1] - ny * hw),
    ]


def point_in_beam(beam: BeamGeometryLike, px: float, py: float, tolerance: float = 0.0) -> bool:
    """Return True if ``(px, py)`` in inches lies inside ``beam`` within ``tolerance``."""
    span, (ux, uy), (nx, ny) = beam_axis_frame(beam.start, beam.end)
    tol = float(tolerance)
    hw = max(0.5, float(beam.width) * 0.5) + tol
    if span <= 1e-6:
        return math.hypot(float(px) - float(beam.start[0]), float(py) - float(beam.start[1])) <= hw
    rx = float(px) - float(beam.start[0])
    ry = float(py) - float(beam.start[1])
    u = rx * ux + ry * uy
    v = rx * nx + ry * ny
    u_min = -max(0.0, float(beam.cantilever_start)) - tol
    u_max = span + max(0.0, float(beam.cantilever_end)) + tol
    return u_min <= u <= u_max and -hw <= v <= hw


def _column_snap_candidates(col: SupportColumnLike) -> list[tuple[Point, str, int]]:
    """Return ``(point, label, tie_rank)`` snap targets for ``col`` in inches."""
    cx = float(col.x)
    cy = float(col.y)
    candidates: list[tuple[Point, str, int]] = [((cx, cy), "Column", 0)]
    w = float(getattr(col, "width", 0.0) or 0.0)
    if w <= 1e-4:
        return candidates

    shape = str(getattr(col, "shape", "square") or "square").strip().lower()
    if shape == "round":
        rad = 0.5 * w
        for idx in range(8):
            theta = idx * (math.pi / 4.0)
            pt = (cx + rad * math.cos(theta), cy + rad * math.sin(theta))
            candidates.append((pt, "Column Edge", 1 if idx % 2 == 0 else 2))
        return candidates

    d = w if shape == "square" else max(0.5, float(getattr(col, "depth", w) or w))
    hw = 0.5 * w
    hd = 0.5 * d
    ang = math.radians(float(getattr(col, "rotation", 0.0) or 0.0))
    ca = math.cos(ang)
    sa = math.sin(ang)

    def _xf(lx: float, ly: float) -> Point:
        return (cx + lx * ca - ly * sa, cy + lx * sa + ly * ca)

    for lx, ly in ((-hw, 0.0), (hw, 0.0), (0.0, -hd), (0.0, hd)):
        candidates.append((_xf(lx, ly), "Column Edge", 1))
    for lx, ly in ((-hw, -hd), (hw, -hd), (hw, hd), (-hw, hd)):
        candidates.append((_xf(lx, ly), "Column Corner", 2))
    return candidates


def _closest_point_on_segment(px: float, py: float, a: Point, b: Point) -> tuple[Point, float]:
    """Return ``(closest_pt, distance)`` from ``(px, py)`` to finite segment ``a -> b``."""
    dx = b[0] - a[0]
    dy = b[1] - a[1]
    len_sq = dx * dx + dy * dy
    if len_sq <= 1e-6:
        return (a, math.hypot(px - a[0], py - a[1]))
    t = max(0.0, min(1.0, ((px - a[0]) * dx + (py - a[1]) * dy) / len_sq))
    qx = a[0] + t * dx
    qy = a[1] + t * dy
    return ((qx, qy), math.hypot(px - qx, py - qy))


def _is_better_snap(
    dist: float,
    rank: int,
    tol: float,
    best_pt: Point | None,
    best_dist: float,
    best_rank: int,
) -> bool:
    """Return True if ``(dist, rank)`` beats the current best snap inside ``tol``."""
    if dist > tol:
        return False
    if best_pt is None or dist < best_dist - 1e-6:
        return True
    return abs(dist - best_dist) <= 1e-6 and rank < best_rank


def snap_beam_endpoint_to_supports(
    px: float,
    py: float,
    columns: Iterable[SupportColumnLike],
    walls: Iterable[SupportWallLike],
    tolerance: float = 12.0,
) -> tuple[Point, str | None]:
    """Snap a beam endpoint in inches to nearby visible columns or walls.

    Priority order inside ``tolerance`` inches (tie-breaking on equal distance by rank):
    1. Column center, edge midpoint, or corner (``"Column"``, ``"Column Edge"``,
       ``"Column Corner"``)
    2. Wall endpoint center, outer corner, or mitered wall corner (``"Wall End"``,
       ``"Wall Corner"``)
    3. Nearest projection on a wall centerline or outer face (``"Wall"``, ``"Wall Face"``)
    """
    tol = max(0.5, float(tolerance))
    px_f = float(px)
    py_f = float(py)

    best_col_dist = tol
    best_col_rank = 99
    best_col_pt: Point | None = None
    best_col_lbl: str | None = None
    for col in columns:
        if not getattr(col, "visible", True):
            continue
        for pt, lbl, rank in _column_snap_candidates(col):
            dist = math.hypot(px_f - pt[0], py_f - pt[1])
            if _is_better_snap(dist, rank, tol, best_col_pt, best_col_dist, best_col_rank):
                best_col_dist = dist
                best_col_rank = rank
                best_col_pt = pt
                best_col_lbl = lbl
    if best_col_pt is not None:
        return (best_col_pt, best_col_lbl)

    best_pt_dist = tol
    best_pt_rank = 99
    best_wall_pt: Point | None = None
    best_wall_pt_lbl: str | None = None

    best_line_dist = tol
    best_line_rank = 99
    best_line_pt: Point | None = None
    best_line_lbl: str | None = None

    segments: list[WallJoinSegment] = []

    def _consider_wall_point(pt: Point, lbl: str, rank: int) -> None:
        nonlocal best_pt_dist, best_pt_rank, best_wall_pt, best_wall_pt_lbl
        dist = math.hypot(px_f - pt[0], py_f - pt[1])
        if _is_better_snap(dist, rank, tol, best_wall_pt, best_pt_dist, best_pt_rank):
            best_pt_dist = dist
            best_pt_rank = rank
            best_wall_pt = pt
            best_wall_pt_lbl = lbl

    def _consider_wall_line(a: Point, b: Point, lbl: str, rank: int) -> None:
        nonlocal best_line_dist, best_line_rank, best_line_pt, best_line_lbl
        q_pt, dist = _closest_point_on_segment(px_f, py_f, a, b)
        if _is_better_snap(dist, rank, tol, best_line_pt, best_line_dist, best_line_rank):
            best_line_dist = dist
            best_line_rank = rank
            best_line_pt = q_pt
            best_line_lbl = lbl

    for wall in walls:
        if not getattr(wall, "visible", True):
            continue
        if getattr(wall, "symbolic", False) or getattr(wall, "is_curved", False):
            continue
        sx, sy = float(wall.start[0]), float(wall.start[1])
        ex, ey = float(wall.end[0]), float(wall.end[1])
        for wpt in ((sx, sy), (ex, ey)):
            _consider_wall_point(wpt, "Wall End", 0)

        w_width = float(getattr(wall, "width", 0.0) or 0.0)
        dx = ex - sx
        dy = ey - sy
        wlen = math.hypot(dx, dy)
        if wlen > 1e-4 and w_width > 1e-4:
            hw = 0.5 * w_width
            nx = -dy / wlen
            ny = dx / wlen
            for sgn in (1.0, -1.0):
                ox = sgn * nx * hw
                oy = sgn * ny * hw
                s_face = (sx + ox, sy + oy)
                e_face = (ex + ox, ey + oy)
                _consider_wall_point(s_face, "Wall Corner", 1)
                _consider_wall_point(e_face, "Wall Corner", 1)
                _consider_wall_line(s_face, e_face, "Wall Face", 1)
            segments.append(
                WallJoinSegment(
                    wall_id=id(wall),
                    start=(sx, sy),
                    end=(ex, ey),
                    width=w_width,
                    level_id=str(getattr(wall, "level_id", "") or ""),
                )
            )

        _consider_wall_line((sx, sy), (ex, ey), "Wall", 0)

    if len(segments) >= 2:
        for cx, cy in collect_wall_corner_points(segments):
            _consider_wall_point((cx, cy), "Wall Corner", 1)

    if best_wall_pt is not None:
        return (best_wall_pt, best_wall_pt_lbl)
    if best_line_pt is not None:
        return (best_line_pt, best_line_lbl)
    return ((px_f, py_f), None)


def _fmt_dim(value_in: float) -> str:
    """Format a compact dimension using ``\"`` (imperial) or the active metric unit."""
    return format_length_compact(value_in)


def format_beam_callout(beam: BeamLike) -> str:
    """Return concise architectural 2D callout text for ``beam``."""
    custom = str(getattr(beam, "custom_name", "") or "").strip()
    if custom:
        return custom
    dim_text = f"{_fmt_dim(beam.width)}×{_fmt_dim(beam.depth)}"
    mat_key = str(getattr(beam, "material", "wood") or "wood").lower()
    mat_tag = _BEAM_MAT_TAGS.get(mat_key, mat_key.upper())
    if getattr(beam, "profile", "rectangular") == "i_beam" and mat_key == "steel":
        mat_tag = "STEEL W-BEAM"
    type_key = str(getattr(beam, "beam_type", "load_bearing") or "load_bearing").lower()
    type_tag = _BEAM_TYPE_TAGS.get(type_key, type_key.upper())
    return f"{dim_text} {mat_tag} ({type_tag})"
