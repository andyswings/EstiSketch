"""Pure geometry helpers for single-pitch (shed / porch) roofs.

All coordinates and dimensions are in inches; areas are in square inches or
square feet as documented per function. This module intentionally has no GTK,
Cairo, or Blender dependencies so it can be unit-tested headlessly.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Callable, Sequence

Point2D = tuple[float, float]
Line2D = tuple[Point2D, Point2D]


@dataclass
class ShedRoofGeometry:
    """Solved 2D/plan metadata for a single-pitch shed roof."""

    outline_points: list[Point2D]
    eave_lines: list[Line2D]
    rake_lines: list[Line2D]
    tie_in_lines: list[Line2D]
    eave_edge_index: int
    inward_normal: Point2D
    roof_plane: dict[str, object]


def polygon_signed_area(points: Sequence[Point2D]) -> float:
    """Return signed 2D shoelace area of ``points`` in square inches."""
    n = len(points)
    if n < 3:
        return 0.0
    area2 = 0.0
    for i in range(n):
        ax, ay = points[i]
        bx, by = points[(i + 1) % n]
        area2 += ax * by - bx * ay
    return 0.5 * area2


def clean_footprint_polygon(
    points: Sequence[Point2D],
    tol: float = 0.25,
) -> list[Point2D]:
    """Deduplicate consecutive and closing vertices (inches) of a polygon."""
    cleaned: list[Point2D] = []
    for raw in points:
        pt = (float(raw[0]), float(raw[1]))
        if not cleaned or math.hypot(pt[0] - cleaned[-1][0], pt[1] - cleaned[-1][1]) > tol:
            cleaned.append(pt)
    if len(cleaned) >= 2:
        first, last = cleaned[0], cleaned[-1]
        if math.hypot(last[0] - first[0], last[1] - first[1]) <= tol:
            cleaned.pop()
    if len(cleaned) < 3 or abs(polygon_signed_area(cleaned)) < 1.0:
        return []
    return cleaned


def polygon_edge_outward_normals(points: Sequence[Point2D]) -> list[Point2D]:
    """Return unit outward normal vector for each edge ``i -> (i + 1) % n``."""
    n = len(points)
    if n < 3:
        return []
    signed_area = polygon_signed_area(points)
    ccw = signed_area >= 0.0
    normals: list[Point2D] = []
    for i in range(n):
        ax, ay = points[i]
        bx, by = points[(i + 1) % n]
        dx = bx - ax
        dy = by - ay
        elen = math.hypot(dx, dy)
        if elen <= 1e-6:
            normals.append((0.0, 0.0))
            continue
        ux = dx / elen
        uy = dy / elen
        # In standard Y-up CCW, right-hand normal (uy, -ux) points outward.
        normals.append((uy, -ux) if ccw else (-uy, ux))
    return normals


def detect_abutting_footprint_edges(
    points: Sequence[Point2D],
    walls: Sequence[object],
    level_id: str | None = None,
    wall_level_lookup: Callable[[object], str] | None = None,
) -> set[int]:
    """Return 0-based edge indices of ``points`` that abut an existing wall.

    Matching edges can represent house walls where the shed roof ties in and
    should default to zero overhang.

    Args:
        points: Clean closed footprint polygon vertices in inches.
        walls: Candidate project walls to check against each polygon edge.
        level_id: Optional level identifier used to filter walls on the same level.
        wall_level_lookup: Optional callable returning a wall's ``level_id``.

    Returns:
        Set of 0-based edge indices along ``points`` that abut a wall.
    """
    n = len(points)
    abutting: set[int] = set()
    if n < 3 or not walls:
        return abutting

    for i in range(n):
        ax, ay = points[i]
        bx, by = points[(i + 1) % n]
        edx = bx - ax
        edy = by - ay
        elen = math.hypot(edx, edy)
        if elen < 1.0:
            continue
        eux = edx / elen
        euy = edy / elen

        for wall in walls:
            if getattr(wall, "is_curved", False) or getattr(wall, "symbolic", False):
                continue
            if level_id and wall_level_lookup is not None:
                w_lvl = wall_level_lookup(wall)
                if w_lvl and w_lvl != level_id:
                    continue
            ws = getattr(wall, "start", None)
            we = getattr(wall, "end", None)
            if ws is None or we is None:
                continue
            wdx = float(we[0]) - float(ws[0])
            wdy = float(we[1]) - float(ws[1])
            wlen = math.hypot(wdx, wdy)
            if wlen < 1.0:
                continue
            if abs((wdx / wlen) * eux + (wdy / wlen) * euy) < 0.96:
                continue
            w_width = float(getattr(wall, "width", 6.0) or 6.0)
            perp = abs((float(ws[0]) - ax) * (-euy) + (float(ws[1]) - ay) * eux)
            if perp > max(w_width, 6.0) + 6.0:
                continue
            p0 = (float(ws[0]) - ax) * eux + (float(ws[1]) - ay) * euy
            p1 = (float(we[0]) - ax) * eux + (float(we[1]) - ay) * euy
            overlap = min(elen, max(p0, p1)) - max(0.0, min(p0, p1))
            if overlap >= min(12.0, 0.3 * elen):
                abutting.add(i)
                break
    return abutting


def detect_blocking_footprint_edges(
    points: Sequence[Point2D],
    walls: Sequence[object],
    eave_edge_index: int,
    z_eave: float,
    pitch_rise: float = 3.0,
    pitch_run: float = 12.0,
    overhang: float = 12.0,
    wall_base_lookup: Callable[[object], float] | None = None,
    wall_top_lookup: Callable[[object], float] | None = None,
) -> set[int]:
    """Return 0-based edge indices blocked by a wall extending above the shed roof plane.

    Unlike :func:`detect_abutting_footprint_edges`, this function ignores level
    boundaries and checks 3D wall elevations against the sloped shed plane
    anchored at ``z_eave`` along the overhung eave edge. Walls that stop at or
    below the shed roof plane do not block the overhang. All coordinates,
    widths, overhangs, and elevations are in inches.

    Args:
        points: Clean closed footprint polygon vertices in inches.
        walls: Candidate project walls (across all levels) in inches.
        eave_edge_index: 0-based edge index serving as the low bearing eave.
        z_eave: Roof bearing elevation along the overhung eave line in inches.
        pitch_rise: Shed roof rise per ``pitch_run`` in inches.
        pitch_run: Horizontal pitch run reference in inches.
        overhang: Nominal roof overhang distance in inches.
        wall_base_lookup: Optional callable returning a wall's base Z in inches.
        wall_top_lookup: Optional callable returning a wall's max top Z in inches.

    Returns:
        Set of 0-based non-eave edge indices blocked by walls rising above the
        shed roof plane.
    """
    n = len(points)
    blocking: set[int] = set()
    if n < 3 or not walls:
        return blocking

    out_normals = polygon_edge_outward_normals(points)
    eave_idx = int(eave_edge_index) % n
    eave_nx, eave_ny = out_normals[eave_idx]
    in_x, in_y = -eave_nx, -eave_ny

    eff_oh = max(0.0, float(overhang))
    ea = points[eave_idx]
    eave_oh_x = float(ea[0]) + eave_nx * eff_oh
    eave_oh_y = float(ea[1]) + eave_ny * eff_oh

    run = float(pitch_run) if pitch_run and pitch_run > 0 else 12.0
    slope = float(pitch_rise) / run
    z0_eave = float(z_eave)

    def _roof_z(px: float, py: float) -> float:
        upslope_d = (px - eave_oh_x) * in_x + (py - eave_oh_y) * in_y
        return z0_eave + slope * upslope_d

    for i in range(n):
        if i == eave_idx:
            continue
        ax = float(points[i][0])
        ay = float(points[i][1])
        bx = float(points[(i + 1) % n][0])
        by = float(points[(i + 1) % n][1])
        edx = bx - ax
        edy = by - ay
        elen = math.hypot(edx, edy)
        if elen < 1.0:
            continue
        eux = edx / elen
        euy = edy / elen
        out_nx, out_ny = out_normals[i]

        for wall in walls:
            if getattr(wall, "is_curved", False) or getattr(wall, "symbolic", False):
                continue
            ws = getattr(wall, "start", None)
            we = getattr(wall, "end", None)
            if ws is None or we is None:
                continue
            wsx, wsy = float(ws[0]), float(ws[1])
            wex, wey = float(we[0]), float(we[1])
            wdx = wex - wsx
            wdy = wey - wsy
            wlen = math.hypot(wdx, wdy)
            if wlen < 1.0:
                continue
            if abs((wdx / wlen) * eux + (wdy / wlen) * euy) < 0.96:
                continue

            p0 = (wsx - ax) * eux + (wsy - ay) * euy
            p1 = (wex - ax) * eux + (wey - ay) * euy
            ov0 = max(0.0, min(p0, p1))
            ov1 = min(elen, max(p0, p1))
            if ov1 - ov0 < min(12.0, 0.3 * elen):
                continue

            w_width = float(getattr(wall, "width", 6.0) or 6.0)
            signed_out = (wsx - ax) * out_nx + (wsy - ay) * out_ny
            min_out = -(max(w_width, 6.0) * 0.5 + 3.0)
            max_out = max(max(w_width, 6.0) + 6.0, eff_oh + w_width * 0.5)
            if signed_out < min_out or signed_out > max_out:
                continue

            o_base = float(wall_base_lookup(wall)) if wall_base_lookup is not None else 0.0
            if wall_top_lookup is not None:
                o_top = float(wall_top_lookup(wall))
            else:
                wh0 = float(getattr(wall, "height", 96.0) or 96.0)
                wh1 = float(getattr(wall, "height_at_end", wh0) or wh0)
                o_top = max(wh0, wh1)

            z_ov0 = _roof_z(ax + ov0 * eux, ay + ov0 * euy)
            z_ov1 = _roof_z(ax + ov1 * eux, ay + ov1 * euy)
            z_low = min(z_ov0, z_ov1)
            z_high = max(z_ov0, z_ov1)
            if o_top > z_low + 2.0 and o_base <= z_high + 12.0:
                blocking.add(i)
                break
    return blocking


def choose_default_shed_eave_edge(
    points: Sequence[Point2D],
    abutting_indices: set[int],
) -> int:
    """Choose the default low-eave edge index for a shed roof footprint.

    When one or more edges abut a building wall, picks the candidate edge facing
    away from the longest abutting wall. Otherwise picks the front-most edge
    (+Y in canvas space) for predictable orientation on freestanding roofs.
    """
    n = len(points)
    if n < 3:
        return 0
    out_normals = polygon_edge_outward_normals(points)

    def _edge_len(idx: int) -> float:
        a = points[idx]
        b = points[(idx + 1) % n]
        return math.hypot(b[0] - a[0], b[1] - a[1])

    def _edge_mid(idx: int) -> Point2D:
        a = points[idx]
        b = points[(idx + 1) % n]
        return (0.5 * (a[0] + b[0]), 0.5 * (a[1] + b[1]))

    if abutting_indices:
        tie_idx = max(abutting_indices, key=_edge_len)
        tie_inward = (-out_normals[tie_idx][0], -out_normals[tie_idx][1])
        tie_mid = _edge_mid(tie_idx)
        candidates = [i for i in range(n) if i not in abutting_indices] or list(range(n))

        def _score(idx: int) -> tuple[float, float]:
            nx, ny = out_normals[idx]
            mx, my = _edge_mid(idx)
            align = nx * tie_inward[0] + ny * tie_inward[1]
            proj = (mx - tie_mid[0]) * tie_inward[0] + (my - tie_mid[1]) * tie_inward[1]
            return (align * 1000.0 + proj, _edge_len(idx))

        return max(candidates, key=_score)

    return max(range(n), key=lambda i: (_edge_mid(i)[1], _edge_len(i)))


def offset_polygon_per_edge(
    points: Sequence[Point2D],
    edge_offsets: Sequence[float],
) -> list[Point2D]:
    """Offset a closed polygon outward by an independent distance (inches) per edge."""
    n = len(points)
    if n < 3 or len(edge_offsets) != n:
        return [tuple(p) for p in points]

    normals = polygon_edge_outward_normals(points)
    shifted_edges: list[tuple[Point2D, Point2D]] = []
    for i in range(n):
        off = float(edge_offsets[i])
        nx, ny = normals[i]
        ax, ay = points[i]
        bx, by = points[(i + 1) % n]
        shifted_edges.append(((ax + nx * off, ay + ny * off), (bx + nx * off, by + ny * off)))

    result: list[Point2D] = []
    for i in range(n):
        p1, p2 = shifted_edges[(i - 1) % n]
        p3, p4 = shifted_edges[i]
        x1, y1 = p1
        x2, y2 = p2
        x3, y3 = p3
        x4, y4 = p4
        dx1 = x2 - x1
        dy1 = y2 - y1
        dx2 = x4 - x3
        dy2 = y4 - y3
        denom = dx1 * dy2 - dy1 * dx2
        if abs(denom) > 1e-6:
            t = ((x3 - x1) * dy2 - (y3 - y1) * dx2) / denom
            result.append((x1 + t * dx1, y1 + t * dy1))
        else:
            result.append((0.5 * (p2[0] + p3[0]), 0.5 * (p2[1] + p3[1])))
    return result


def compute_shed_roof_geometry(
    footprint: Sequence[Point2D],
    eave_edge_index: int = 0,
    pitch_rise: float = 3.0,
    pitch_run: float = 12.0,
    overhang: float = 12.0,
    zero_overhang_edges: set[int] | None = None,
) -> ShedRoofGeometry:
    """Build single-pitch shed roof outline, edge lines, and takeoff plane data.

    Args:
        footprint: Closed footprint vertices in inches (e.g. porch floor polygon).
        eave_edge_index: 0-based edge index serving as the low bearing eave.
        pitch_rise: Roof rise per ``pitch_run`` (inches per 12 inches by default).
        pitch_run: Horizontal run reference in inches (typically 12.0).
        overhang: Default overhang in inches for non-tie-in edges.
        zero_overhang_edges: Optional set of edge indices clamped to 0.0 in overhang
            (e.g. edges abutting a taller house wall).

    Returns:
        Populated ``ShedRoofGeometry`` in inches (and sq ft plane area).

    Raises:
        ValueError: If ``footprint`` has fewer than 3 valid vertices.
    """
    pts = clean_footprint_polygon(footprint)
    if len(pts) < 3:
        raise ValueError("Shed roof footprint must contain at least 3 valid vertices")

    n = len(pts)
    eave_idx = int(eave_edge_index) % n
    out_normals = polygon_edge_outward_normals(pts)
    eave_nx, eave_ny = out_normals[eave_idx]
    inward_normal = (-eave_nx, -eave_ny)

    zero_set = set(zero_overhang_edges or ())
    edge_offsets = [
        0.0 if i in zero_set else max(0.0, float(overhang))
        for i in range(n)
    ]
    outline = offset_polygon_per_edge(pts, edge_offsets)

    eave_lines: list[Line2D] = []
    rake_lines: list[Line2D] = []
    tie_in_lines: list[Line2D] = []
    for i in range(n):
        seg: Line2D = (outline[i], outline[(i + 1) % n])
        if i == eave_idx:
            eave_lines.append(seg)
        else:
            dot_in = out_normals[i][0] * inward_normal[0] + out_normals[i][1] * inward_normal[1]
            if dot_in > 0.5:
                tie_in_lines.append(seg)
            else:
                rake_lines.append(seg)

    area_2d_sqft = abs(polygon_signed_area(outline)) / 144.0
    run = float(pitch_run) if pitch_run and pitch_run > 0 else 12.0
    rise = float(pitch_rise)
    sec = math.hypot(1.0, rise / run)
    area_3d_sqft = area_2d_sqft * sec

    roof_plane: dict[str, object] = {
        "name": f"Shed Roof Slope (Pitch {rise:g}/{run:g})",
        "pitch": rise,
        "polygon_2d": list(outline),
        "area_2d_sqft": area_2d_sqft,
        "area_3d_sqft": area_3d_sqft,
    }
    return ShedRoofGeometry(
        outline_points=outline,
        eave_lines=eave_lines,
        rake_lines=rake_lines,
        tie_in_lines=tie_in_lines,
        eave_edge_index=eave_idx,
        inward_normal=inward_normal,
        roof_plane=roof_plane,
    )


def compute_shed_slope_arrow(
    outline_points: Sequence[Point2D],
    eave_lines: Sequence[Line2D],
) -> tuple[Point2D, Point2D] | None:
    """Return ``(tail, head)`` points (inches) showing downslope direction toward the eave.

    The arrow is centered at the outline centroid and points downslope perpendicular
    to the low eave segment.
    """
    if len(outline_points) < 3 or not eave_lines:
        return None
    es, ee = eave_lines[0]
    edx = ee[0] - es[0]
    edy = ee[1] - es[1]
    elen = math.hypot(edx, edy)
    if elen <= 1e-6:
        return None

    cx = sum(p[0] for p in outline_points) / len(outline_points)
    cy = sum(p[1] for p in outline_points) / len(outline_points)
    emx = 0.5 * (es[0] + ee[0])
    emy = 0.5 * (es[1] + ee[1])

    nx = -edy / elen
    ny = edx / elen
    if (emx - cx) * nx + (emy - cy) * ny < 0.0:
        nx, ny = -nx, -ny

    projs = [p[0] * nx + p[1] * ny for p in outline_points]
    span = max(projs) - min(projs)
    arrow_len = min(48.0, max(16.0, span * 0.45))
    half = 0.5 * arrow_len
    tail = (cx - nx * half, cy - ny * half)
    head = (cx + nx * half, cy + ny * half)
    return (tail, head)
