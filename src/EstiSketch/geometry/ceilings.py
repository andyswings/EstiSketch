"""Pure-Python headless ceiling geometry solvers and 2D plan overlay helpers.

All coordinates, widths, drops, and elevations are in EstiSketch **inches**
(2D Y-down plan space). Contains zero ``gi``, ``Gtk``, ``cairo``, or ``bpy`` imports.
"""

from __future__ import annotations

import math
from typing import Any, Sequence

from .room_holes import is_convex_polygon, polygon_area, triangulate_polygon
from .shed_roof import clean_footprint_polygon, offset_polygon_per_edge

Point2D = tuple[float, float]
Point3D = tuple[float, float, float]

CEILING_PATTERNS: tuple[tuple[str, str], ...] = (
    ("none", "Plain Matte White"),
    ("wood_plank", "Wood Plank (Tongue & Groove)"),
    ("shiplap", "Shiplap (White)"),
    ("beadboard", "Beadboard"),
    ("coffered", "Coffered Grid"),
    ("acoustic_tile", "Acoustic Tile (2'x2')"),
    ("popcorn", "Textured / Knockdown"),
    ("tin_tile", "Pressed Tin Tile"),
    ("concrete_stipple", "Exposed Concrete"),
)

VALID_CEILING_PATTERNS: frozenset[str] = frozenset(pid for pid, _ in CEILING_PATTERNS)

VALID_CEILING_TYPES: frozenset[str] = frozenset(
    {"flat", "dropped", "vaulted", "tray", "cathedral", "none"}
)
VALID_VAULT_DIRECTIONS: frozenset[str] = frozenset({"auto", "x", "y", "single_slope"})


def normalize_ceiling_pattern(raw: str | None) -> str:
    """Normalize a raw room ``ceiling_pattern`` string into a supported key."""
    val = str(raw or "none").strip().lower()
    return val if val in VALID_CEILING_PATTERNS else "none"


def normalize_ceiling_type(raw: str | None) -> str:
    """Normalize a raw room ``ceiling_type`` string into a supported key."""
    val = str(raw or "flat").strip().lower()
    return val if val in VALID_CEILING_TYPES else "flat"


def normalize_vault_direction(raw: str | None) -> str:
    """Normalize a raw ``vault_direction`` string into a supported key."""
    val = str(raw or "auto").strip().lower()
    return val if val in VALID_VAULT_DIRECTIONS else "auto"


def effective_dropped_height(room_height: float, ceiling_drop: float) -> float:
    """Return lowered ceiling height in inches (clamped >= 48\" and <= ``room_height``)."""
    h = max(48.0, float(room_height))
    drop = max(0.0, float(ceiling_drop))
    return max(48.0, min(h, h - drop))


def resolve_vault_frame(
    points: Sequence[Point2D],
    direction: str = "auto",
) -> tuple[Point2D, Point2D, float, float]:
    """Return ``(ridge_unit, slope_unit, s_min, s_max)`` in inches for a vaulted room."""
    clean = [(float(p[0]), float(p[1])) for p in points]
    if not clean:
        return ((1.0, 0.0), (0.0, 1.0), 0.0, 0.0)
    xs = [p[0] for p in clean]
    ys = [p[1] for p in clean]
    span_x = max(xs) - min(xs)
    span_y = max(ys) - min(ys)

    dir_norm = normalize_vault_direction(direction)
    if dir_norm == "x":
        ridge_u, slope_u = (1.0, 0.0), (0.0, 1.0)
    elif dir_norm == "y":
        ridge_u, slope_u = (0.0, 1.0), (1.0, 0.0)
    elif span_x >= span_y:
        ridge_u, slope_u = (1.0, 0.0), (0.0, 1.0)
    else:
        ridge_u, slope_u = (0.0, 1.0), (1.0, 0.0)

    projs = [p[0] * slope_u[0] + p[1] * slope_u[1] for p in clean]
    return (ridge_u, slope_u, min(projs), max(projs))


def _dedup_poly_2d(pts: Sequence[Point2D], tol: float = 0.05) -> list[Point2D]:
    out: list[Point2D] = []
    for x, y in pts:
        if not out or math.hypot(x - out[-1][0], y - out[-1][1]) > tol:
            out.append((float(x), float(y)))
    if len(out) >= 2 and math.hypot(out[0][0] - out[-1][0], out[0][1] - out[-1][1]) <= tol:
        out.pop()
    return out


def _clip_poly_by_linear(
    poly: Sequence[Point2D],
    nx: float,
    ny: float,
    threshold: float,
    *,
    keep_le: bool,
) -> list[Point2D]:
    """Clip a convex 2D polygon against half-space ``nx*x + ny*y <= threshold`` (or >=)."""
    if len(poly) < 3:
        return []
    out: list[Point2D] = []
    prev = poly[-1]
    prev_d = nx * prev[0] + ny * prev[1] - threshold
    prev_in = (prev_d <= 1e-6) if keep_le else (prev_d >= -1e-6)
    for cur in poly:
        cur_d = nx * cur[0] + ny * cur[1] - threshold
        cur_in = (cur_d <= 1e-6) if keep_le else (cur_d >= -1e-6)
        if cur_in != prev_in and abs(prev_d - cur_d) > 1e-9:
            t = max(0.0, min(1.0, prev_d / (prev_d - cur_d)))
            out.append((
                prev[0] + t * (cur[0] - prev[0]),
                prev[1] + t * (cur[1] - prev[1]),
            ))
        if cur_in:
            out.append(cur)
        prev, prev_d, prev_in = cur, cur_d, cur_in
    return _dedup_poly_2d(out, tol=0.05)


def _point_in_poly_2d(px: float, py: float, poly: Sequence[Point2D]) -> bool:
    n = len(poly)
    if n < 3:
        return False
    inside = False
    x1, y1 = poly[-1]
    for x2, y2 in poly:
        if (y1 > py) != (y2 > py):
            denom = y2 - y1
            if abs(denom) > 1e-12 and px < x1 + (py - y1) * (x2 - x1) / denom:
                inside = not inside
        x1, y1 = x2, y2
    return inside


def _signed_area(pts: Sequence[Point2D]) -> float:
    area = 0.0
    for i in range(len(pts)):
        x1, y1 = pts[i]
        x2, y2 = pts[(i + 1) % len(pts)]
        area += x1 * y2 - x2 * y1
    return 0.5 * area


def compute_vaulted_ceiling_facets_3d(
    points: Sequence[Point2D],
    base_z: float,
    pitch_rise: float = 4.0,
    direction: str = "auto",
    flat_peak_width: float = 0.0,
    pitch_run: float = 12.0,
) -> tuple[list[list[Point3D]], list[list[Point3D]]]:
    """Build sloped vaulted ceiling facets and gable closure walls (all in inches).

    Returns ``(facets_3d, gable_closures_3d)`` where each facet is an ordered list
    of 3D vertices ``(x, y, z)`` in inches.
    """
    pts = clean_footprint_polygon(points)
    if len(pts) < 3:
        return ([], [])

    slope = max(0.0, float(pitch_rise)) / max(1.0, float(pitch_run or 12.0))
    if slope <= 1e-6:
        return ([], [])

    dir_norm = normalize_vault_direction(direction)
    _, (sx, sy), s_min, s_max = resolve_vault_frame(pts, dir_norm)
    span = s_max - s_min
    if span <= 1.0:
        return ([], [])

    convex_pieces: list[list[Point2D]] = (
        [pts] if is_convex_polygon(pts) else triangulate_polygon(pts)
    )
    if not convex_pieces:
        return ([], [])

    facets_3d: list[list[Point3D]] = []
    if dir_norm == "single_slope":
        def z_at(x: float, y: float) -> float:
            s = x * sx + y * sy
            return base_z + slope * max(0.0, s - s_min)

        for piece in convex_pieces:
            if polygon_area(piece) > 1.0:
                facets_3d.append([(x, y, z_at(x, y)) for x, y in piece])
        thresholds: list[float] = []
    else:
        s_mid = 0.5 * (s_min + s_max)
        half_span = 0.5 * span
        half_flat = min(max(0.0, float(flat_peak_width)) * 0.5, max(0.0, half_span - 2.0))
        s_lo = s_mid - half_flat
        s_hi = s_mid + half_flat
        rise_run = max(0.5, half_span - half_flat)
        z_peak = base_z + slope * rise_run

        def z_at(x: float, y: float) -> float:
            s = x * sx + y * sy
            if s <= s_lo:
                return base_z + slope * max(0.0, s - s_min)
            if s >= s_hi:
                return base_z + slope * max(0.0, s_max - s)
            return z_peak

        thresholds = [s_lo, s_hi] if half_flat > 0.25 else [s_mid]

        for piece in convex_pieces:
            lo_poly = _clip_poly_by_linear(piece, sx, sy, s_lo, keep_le=True)
            if len(lo_poly) >= 3 and polygon_area(lo_poly) > 1.0:
                facets_3d.append([
                    (x, y, base_z + slope * max(0.0, (x * sx + y * sy) - s_min))
                    for x, y in lo_poly
                ])
            if half_flat > 0.25:
                mid_poly = _clip_poly_by_linear(piece, sx, sy, s_lo, keep_le=False)
                mid_poly = _clip_poly_by_linear(mid_poly, sx, sy, s_hi, keep_le=True)
                if len(mid_poly) >= 3 and polygon_area(mid_poly) > 1.0:
                    facets_3d.append([(x, y, z_peak) for x, y in mid_poly])
            hi_poly = _clip_poly_by_linear(piece, sx, sy, s_hi, keep_le=False)
            if len(hi_poly) >= 3 and polygon_area(hi_poly) > 1.0:
                facets_3d.append([
                    (x, y, base_z + slope * max(0.0, s_max - (x * sx + y * sy)))
                    for x, y in hi_poly
                ])

    gable_closures_3d: list[list[Point3D]] = []
    n_pts = len(pts)
    for i in range(n_pts):
        ax, ay = pts[i]
        bx, by = pts[(i + 1) % n_pts]
        sa = ax * sx + ay * sy
        sb = bx * sx + by * sy
        ts = [0.0, 1.0]
        denom = sb - sa
        if abs(denom) > 1e-6:
            for thresh in thresholds:
                t = (thresh - sa) / denom
                if 1e-4 < t < 1.0 - 1e-4:
                    ts.append(t)
        ts.sort()
        seg_pts = [(ax + t * (bx - ax), ay + t * (by - ay)) for t in ts]
        for j in range(len(seg_pts) - 1):
            p0 = seg_pts[j]
            p1 = seg_pts[j + 1]
            z0 = z_at(p0[0], p0[1])
            z1 = z_at(p1[0], p1[1])
            if max(z0, z1) <= base_z + 0.25:
                continue
            if abs(z0 - base_z) <= 0.25:
                gable_closures_3d.append([
                    (p0[0], p0[1], base_z),
                    (p1[0], p1[1], base_z),
                    (p1[0], p1[1], z1),
                ])
            elif abs(z1 - base_z) <= 0.25:
                gable_closures_3d.append([
                    (p0[0], p0[1], base_z),
                    (p1[0], p1[1], base_z),
                    (p0[0], p0[1], z0),
                ])
            else:
                gable_closures_3d.append([
                    (p0[0], p0[1], base_z),
                    (p1[0], p1[1], base_z),
                    (p1[0], p1[1], z1),
                    (p0[0], p0[1], z0),
                ])

    return (facets_3d, gable_closures_3d)


def compute_tray_inner_polygon(
    points: Sequence[Point2D],
    border_width: float,
) -> list[Point2D]:
    """Return validated inset polygon in inches for a recessed tray ceiling center."""
    pts = clean_footprint_polygon(points)
    bw = max(1.0, float(border_width))
    if len(pts) < 3:
        return []
    outer_area = abs(_signed_area(pts))
    if outer_area < 288.0:
        return []
    inset = _dedup_poly_2d(offset_polygon_per_edge(pts, [-bw] * len(pts)), tol=0.25)
    if len(inset) < 3:
        return []
    outer_sign = _signed_area(pts) >= 0.0
    inset_signed = _signed_area(inset)
    if (inset_signed >= 0.0) != outer_sign:
        return []
    inset_area = abs(inset_signed)
    if inset_area < 144.0 or inset_area >= 0.96 * outer_area:
        return []
    if not all(_point_in_poly_2d(x, y, pts) for x, y in inset):
        return []
    return inset


def _clip_line_to_polygon(
    pts: Sequence[Point2D],
    px: float,
    py: float,
    dx: float,
    dy: float,
) -> list[tuple[Point2D, Point2D]]:
    """Intersect infinite line ``(px, py) + t*(dx, dy)`` with closed polygon ``pts``."""
    n = len(pts)
    ts: list[float] = []
    for i in range(n):
        ax, ay = pts[i]
        bx, by = pts[(i + 1) % n]
        ex, ey = bx - ax, by - ay
        denom = dx * ey - dy * ex
        if abs(denom) <= 1e-9:
            continue
        qax, qay = ax - px, ay - py
        t = (qax * ey - qay * ex) / denom
        u = (qax * dy - qay * dx) / denom
        if -1e-6 <= u <= 1.0 + 1e-6:
            ts.append(t)
    ts.sort()
    dedup_ts: list[float] = []
    for t in ts:
        if not dedup_ts or abs(t - dedup_ts[-1]) > 0.05:
            dedup_ts.append(t)
    segs: list[tuple[Point2D, Point2D]] = []
    for k in range(0, len(dedup_ts) - 1, 2):
        ta, tb = dedup_ts[k], dedup_ts[k + 1]
        if tb - ta <= 0.5:
            continue
        mid_t = 0.5 * (ta + tb)
        if _point_in_poly_2d(px + mid_t * dx, py + mid_t * dy, pts):
            segs.append((
                (px + ta * dx, py + ta * dy),
                (px + tb * dx, py + tb * dy),
            ))
    return segs


def compute_2d_ceiling_overlay(
    room: Any,
) -> tuple[list[tuple[Point2D, Point2D]], list[Point2D]]:
    """Return ``(dashed_segments, dashed_polygon)`` in inches for 2D ceiling plan marks."""
    pts = clean_footprint_polygon(getattr(room, "points", ()) or ())
    if len(pts) < 3:
        return ([], [])
    ctype = normalize_ceiling_type(getattr(room, "ceiling_type", "flat"))
    if ctype == "vaulted":
        vdir = normalize_vault_direction(getattr(room, "vault_direction", "auto"))
        if vdir == "single_slope":
            return ([], [])
        (rx, ry), (sx, sy), s_min, s_max = resolve_vault_frame(pts, vdir)
        span = s_max - s_min
        if span <= 4.0:
            return ([], [])
        s_mid = 0.5 * (s_min + s_max)
        half_span = 0.5 * span
        flat_w = float(getattr(room, "vault_flat_peak", 0.0) or 0.0)
        half_flat = min(max(0.0, flat_w) * 0.5, max(0.0, half_span - 2.0))
        r_projs = [x * rx + y * ry for x, y in pts]
        r_mid = 0.5 * (min(r_projs) + max(r_projs))
        targets = [s_mid - half_flat, s_mid + half_flat] if half_flat > 0.5 else [s_mid]
        segs: list[tuple[Point2D, Point2D]] = []
        for st in targets:
            ox = rx * r_mid + sx * st
            oy = ry * r_mid + sy * st
            segs.extend(_clip_line_to_polygon(pts, ox, oy, rx, ry))
        return (segs, [])

    if ctype == "tray":
        bw = float(getattr(room, "tray_border_width", 24.0) or 24.0)
        return ([], compute_tray_inner_polygon(pts, bw))

    if ctype == "dropped":
        return ([], compute_tray_inner_polygon(pts, 4.0))

    return ([], [])
