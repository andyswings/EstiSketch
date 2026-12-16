"""Headless geometry, snapping, and callout helpers for :class:`Beam` objects."""

from __future__ import annotations

import math
from typing import Iterable, Protocol

Point = tuple[float, float]


class BeamLike(Protocol):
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


def beam_effective_endpoints(beam: BeamLike) -> tuple[Point, Point]:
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


def beam_world_corners(beam: BeamLike) -> list[Point]:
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


def point_in_beam(beam: BeamLike, px: float, py: float, tolerance: float = 0.0) -> bool:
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


def snap_beam_endpoint_to_supports(
    px: float,
    py: float,
    columns: Iterable[SupportColumnLike],
    walls: Iterable[SupportWallLike],
    tolerance: float = 12.0,
) -> tuple[Point, str | None]:
    """Snap a beam endpoint in inches to nearby visible columns or walls.

    Priority order inside ``tolerance`` inches:
    1. Column center (``"Column"``)
    2. Wall start/end point (``"Wall End"``)
    3. Nearest projection on a wall centerline (``"Wall"``)
    """
    tol = max(0.5, float(tolerance))
    best_col_dist = tol
    best_col_pt: Point | None = None
    for col in columns:
        if not getattr(col, "visible", True):
            continue
        cx = float(col.x)
        cy = float(col.y)
        dist = math.hypot(float(px) - cx, float(py) - cy)
        if dist <= best_col_dist:
            best_col_dist = dist
            best_col_pt = (cx, cy)
    if best_col_pt is not None:
        return (best_col_pt, "Column")

    best_end_dist = tol
    best_end_pt: Point | None = None
    best_line_dist = tol
    best_line_pt: Point | None = None
    for wall in walls:
        if not getattr(wall, "visible", True):
            continue
        sx, sy = float(wall.start[0]), float(wall.start[1])
        ex, ey = float(wall.end[0]), float(wall.end[1])
        for wx, wy in ((sx, sy), (ex, ey)):
            dist = math.hypot(float(px) - wx, float(py) - wy)
            if dist <= best_end_dist:
                best_end_dist = dist
                best_end_pt = (wx, wy)

        dx = ex - sx
        dy = ey - sy
        len_sq = dx * dx + dy * dy
        if len_sq > 1e-6:
            t = max(0.0, min(1.0, ((float(px) - sx) * dx + (float(py) - sy) * dy) / len_sq))
            qx = sx + t * dx
            qy = sy + t * dy
            dist = math.hypot(float(px) - qx, float(py) - qy)
            if dist <= best_line_dist:
                best_line_dist = dist
                best_line_pt = (qx, qy)

    if best_end_pt is not None:
        return (best_end_pt, "Wall End")
    if best_line_pt is not None:
        return (best_line_pt, "Wall")
    return ((float(px), float(py)), None)


def _fmt_dim(value_in: float) -> str:
    """Format a compact inch dimension removing trailing zeroes."""
    rounded = round(float(value_in), 2)
    if abs(rounded - round(rounded)) < 1e-3:
        return f'{int(round(rounded))}"'
    return f'{rounded:g}"'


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
