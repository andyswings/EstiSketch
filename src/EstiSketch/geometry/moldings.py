"""Headless catalogs and geometry helpers for architectural moldings and wall tile layouts.

Intentionally free of ``gi``, ``Gtk``, ``cairo``, and ``bpy`` imports so normalization
and room-border wall detection can be unit-tested headlessly.
"""

from __future__ import annotations

from collections.abc import Sequence
import math

from ..measurement_utils import format_length_compact

BASEBOARD_PROFILES: tuple[tuple[str, str], ...] = (
    ("colonial", 'Colonial (4.5")'),
    ("craftsman", 'Craftsman (5.5")'),
    ("modern", 'Modern Flat (3.5")'),
    ("victorian", 'Victorian Tall (7.0")'),
)

CROWN_PROFILES: tuple[tuple[str, str], ...] = (
    ("none", "None"),
    ("cove", 'Cove (3.5")'),
    ("colonial", 'Colonial (4.5")'),
    ("craftsman", 'Craftsman Box (4.0")'),
    ("modern", 'Modern Shadow (2.5")'),
)

CHAIR_RAIL_PROFILES: tuple[tuple[str, str], ...] = (
    ("none", "None"),
    ("traditional", 'Traditional (36")'),
    ("craftsman", 'Craftsman Flat (36")'),
    ("wainscot_cap", 'Wainscot Cap (42")'),
)

CASING_PROFILES: tuple[tuple[str, str], ...] = (
    ("standard", 'Standard (2.5")'),
    ("craftsman", 'Craftsman Header (3.5")'),
    ("colonial", 'Colonial Backband (3.25")'),
    ("modern", 'Modern Slim (1.75")'),
    ("none", "None (Drywall Return)"),
)

WALL_TILE_PATTERNS: tuple[tuple[str, str], ...] = (
    ("none", "None (Standard Finish)"),
    ("subway", "Subway 3×6 (Running Bond)"),
    ("subway_vertical", "Vertical Stack Bond"),
    ("grid_square", "Square Grid"),
    ("herringbone", "Herringbone"),
    ("chevron", "Chevron"),
    ("hex", "Hexagon Mosaic"),
    ("diagonal", "Diagonal Diamond"),
    ("large_format", "Large Format (12×24)"),
)

WALL_TILE_ZONES: tuple[tuple[str, str], ...] = (
    ("full", "Full Wall"),
    ("backsplash", 'Backsplash (36"–54")'),
    ("wainscot", 'Wainscot (0"–42")'),
)

_VALID_BASEBOARDS = {k for k, _ in BASEBOARD_PROFILES}
_VALID_CROWNS = {k for k, _ in CROWN_PROFILES}
_VALID_CHAIR_RAILS = {k for k, _ in CHAIR_RAIL_PROFILES}
_VALID_CASINGS = {k for k, _ in CASING_PROFILES}
_VALID_TILE_PATTERNS = {k for k, _ in WALL_TILE_PATTERNS}
_VALID_TILE_ZONES = {k for k, _ in WALL_TILE_ZONES}


def baseboard_profile_choices(unit_system: str | None = None) -> tuple[tuple[str, str], ...]:
    """Return baseboard profile choices formatted in the active or specified unit system."""
    return (
        ("colonial", f"Colonial ({format_length_compact(4.5, unit_system, imperial_decimals=1)})"),
        ("craftsman", f"Craftsman ({format_length_compact(5.5, unit_system, imperial_decimals=1)})"),
        ("modern", f"Modern Flat ({format_length_compact(3.5, unit_system, imperial_decimals=1)})"),
        ("victorian", f"Victorian Tall ({format_length_compact(7.0, unit_system, imperial_decimals=1)})"),
    )


def crown_profile_choices(unit_system: str | None = None) -> tuple[tuple[str, str], ...]:
    """Return crown molding profile choices formatted in the active or specified unit system."""
    return (
        ("none", "None"),
        ("cove", f"Cove ({format_length_compact(3.5, unit_system, imperial_decimals=1)})"),
        ("colonial", f"Colonial ({format_length_compact(4.5, unit_system, imperial_decimals=1)})"),
        ("craftsman", f"Craftsman Box ({format_length_compact(4.0, unit_system, imperial_decimals=1)})"),
        ("modern", f"Modern Shadow ({format_length_compact(2.5, unit_system, imperial_decimals=1)})"),
    )


def chair_rail_profile_choices(unit_system: str | None = None) -> tuple[tuple[str, str], ...]:
    """Return chair rail profile choices formatted in the active or specified unit system."""
    h36 = format_length_compact(36.0, unit_system, imperial_decimals=0)
    h42 = format_length_compact(42.0, unit_system, imperial_decimals=0)
    return (
        ("none", "None"),
        ("traditional", f"Traditional ({h36})"),
        ("craftsman", f"Craftsman Flat ({h36})"),
        ("wainscot_cap", f"Wainscot Cap ({h42})"),
    )


def casing_profile_choices(unit_system: str | None = None) -> tuple[tuple[str, str], ...]:
    """Return door/window casing choices formatted in the active or specified unit system."""
    return (
        ("standard", f"Standard ({format_length_compact(2.5, unit_system)})"),
        ("craftsman", f"Craftsman Header ({format_length_compact(3.5, unit_system)})"),
        ("colonial", f"Colonial Backband ({format_length_compact(3.25, unit_system)})"),
        ("modern", f"Modern Slim ({format_length_compact(1.75, unit_system)})"),
        ("none", "None (Drywall Return)"),
    )


def wall_tile_zone_choices(unit_system: str | None = None) -> tuple[tuple[str, str], ...]:
    """Return wall tile vertical zone choices formatted in the active or specified unit system."""
    z0 = format_length_compact(0.0, unit_system, imperial_decimals=0)
    z36 = format_length_compact(36.0, unit_system, imperial_decimals=0)
    z42 = format_length_compact(42.0, unit_system, imperial_decimals=0)
    z54 = format_length_compact(54.0, unit_system, imperial_decimals=0)
    return (
        ("full", "Full Wall"),
        ("backsplash", f"Backsplash ({z36}–{z54})"),
        ("wainscot", f"Wainscot ({z0}–{z42})"),
    )


def _normalize_choice(value: object, valid: set[str], default: str) -> str:
    raw = str(value or default).strip().lower()
    return raw if raw in valid else default


def normalize_baseboard_profile(value: object) -> str:
    """Normalize a baseboard profile ID to a supported value (default ``colonial``)."""
    return _normalize_choice(value, _VALID_BASEBOARDS, "colonial")


def normalize_crown_profile(value: object) -> str:
    """Normalize a crown molding profile ID (default ``none``)."""
    return _normalize_choice(value, _VALID_CROWNS, "none")


def normalize_chair_rail_profile(value: object) -> str:
    """Normalize a chair rail profile ID (default ``none``)."""
    return _normalize_choice(value, _VALID_CHAIR_RAILS, "none")


def normalize_casing_profile(value: object) -> str:
    """Normalize a door/window casing profile ID (default ``standard``)."""
    return _normalize_choice(value, _VALID_CASINGS, "standard")


def normalize_wall_tile_pattern(value: object) -> str:
    """Normalize a wall tile / backsplash pattern ID (default ``none``)."""
    return _normalize_choice(value, _VALID_TILE_PATTERNS, "none")


def normalize_wall_tile_zone(value: object) -> str:
    """Normalize a wall tile vertical zone (``full``, ``backsplash``, ``wainscot``)."""
    return _normalize_choice(value, _VALID_TILE_ZONES, "full")


def _point_to_segment_dist(
    px: float,
    py: float,
    x0: float,
    y0: float,
    x1: float,
    y1: float,
) -> float:
    dx, dy = x1 - x0, y1 - y0
    len_sq = dx * dx + dy * dy
    if len_sq < 1e-8:
        return math.hypot(px - x0, py - y0)
    t = max(0.0, min(1.0, ((px - x0) * dx + (py - y0) * dy) / len_sq))
    return math.hypot(px - (x0 + t * dx), py - (y0 + t * dy))


def _point_in_polygon(px: float, py: float, poly: Sequence[Sequence[float]]) -> bool:
    """Return True when ``(px, py)`` lies strictly inside ``poly`` using ray casting."""
    inside = False
    n = len(poly)
    if n < 3:
        return False
    j = n - 1
    for i in range(n):
        xi, yi = float(poly[i][0]), float(poly[i][1])
        xj, yj = float(poly[j][0]), float(poly[j][1])
        if ((yi > py) != (yj > py)) and (
            px < (xj - xi) * (py - yi) / (yj - yi + 1e-12) + xi
        ):
            inside = not inside
        j = i
    return inside


def find_walls_bordering_room(
    room: object,
    wall_sets: Sequence[Sequence[object]],
    tolerance_in: float = 12.0,
) -> list[tuple[object, str]]:
    """Return ``(wall, side)`` pairs for walls bordering ``room`` and their interior face.

    Coordinate convention: 2D canvas coordinates are **inches** (Y-down), whereas 3D world
    coordinates are **meters** (Y-up, Z-up). In ``mesher.rs``, ``d_3d = (dx, -dy) / L`` and
    ``n_3d = (-d_3d.y, d_3d.x) = (dy, dx) / L`` points to the ``"right"`` face (``+n_3d``),
    while ``-n_3d = (-dy, -dx) / L`` points to the ``"left"`` face. Converting back to 2D
    Y-down inches, the ``"left"`` outward normal is ``(-uy, +ux)`` and the ``"right"``
    outward normal is ``(+uy, -ux)`` (matching ``View3D/editor.py::_room_wall_interior_side``).
    """
    pts = getattr(room, "points", None) or ()
    if len(pts) < 3:
        return []
    cx = sum(float(p[0]) for p in pts) / len(pts)
    cy = sum(float(p[1]) for p in pts) / len(pts)

    edges: list[tuple[float, float, float, float]] = []
    for idx in range(len(pts)):
        p0 = pts[idx]
        p1 = pts[(idx + 1) % len(pts)]
        edges.append((float(p0[0]), float(p0[1]), float(p1[0]), float(p1[1])))

    matched: list[tuple[object, str]] = []
    seen_ids: set[int] = set()
    for wall_set in wall_sets:
        for wall in wall_set:
            if id(wall) in seen_ids:
                continue
            start = getattr(wall, "start", None)
            end = getattr(wall, "end", None)
            if start is None or end is None:
                continue
            x0, y0 = float(start[0]), float(start[1])
            x1, y1 = float(end[0]), float(end[1])
            dx, dy = x1 - x0, y1 - y0
            wlen = math.hypot(dx, dy)
            if wlen < 1e-4:
                continue
            mx, my = 0.5 * (x0 + x1), 0.5 * (y0 + y1)
            ux, uy = dx / wlen, dy / wlen
            half_w = float(getattr(wall, "width", 5.5) or 5.5) * 0.5

            # Match when wall midpoint is near an edge and mostly collinear with that edge.
            is_border = False
            for ex0, ey0, ex1, ey1 in edges:
                edx, edy = ex1 - ex0, ey1 - ey0
                elen = math.hypot(edx, edy)
                if elen < 1e-4:
                    continue
                dot = abs(ux * (edx / elen) + uy * (edy / elen))
                if dot < 0.85:
                    continue
                if _point_to_segment_dist(mx, my, ex0, ey0, ex1, ey1) <= tolerance_in + half_w:
                    is_border = True
                    break
            if not is_border:
                continue

            # In 2D Y-down inches, left normal = (-uy, +ux) and right normal = (+uy, -ux).
            lx, ly = -uy, ux
            offset = max(4.0, half_w * 1.3)
            left_in = _point_in_polygon(mx + lx * offset, my + ly * offset, pts)
            right_in = _point_in_polygon(mx - lx * offset, my - ly * offset, pts)
            if left_in and not right_in:
                side = "left"
            elif right_in and not left_in:
                side = "right"
            else:
                side_dot = (cx - mx) * lx + (cy - my) * ly
                side = "left" if side_dot >= 0.0 else "right"
            matched.append((wall, side))
            seen_ids.add(id(wall))

    return matched
