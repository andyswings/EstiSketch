"""Headless geometry helpers for linear, radial, diameter, and associative dimensions.

Kept strictly free of ``gi``, ``Gtk``, ``cairo``, and ``bpy`` imports so radial/diameter
targeting, formatting, and live associative synchronization can be unit-tested headlessly.
"""

from __future__ import annotations

import math

from .arc_wall import angle_in_arc, arc_wall_params

Point = tuple[float, float]
DIMENSION_TYPES: tuple[str, ...] = ("linear", "radial", "diameter")
RADIUS_PREFIX = "R "
DIAMETER_PREFIX = "\u00d8 "


def normalize_dimension_type(value: object) -> str:
    """Normalize a dimension type string to ``linear``, ``radial``, or ``diameter``."""
    raw = str(value or "linear").strip().lower()
    if raw in DIMENSION_TYPES:
        return raw
    if raw in ("radius", "r"):
        return "radial"
    if raw in ("diam", "dia", "d"):
        return "diameter"
    return "linear"


def dimension_radius_inches(dimension: object) -> float:
    """Return the effective radius (inches) for a radial or diameter dimension."""
    stored = float(getattr(dimension, "radius", 0.0) or 0.0)
    if stored > 1e-6:
        return stored
    start = getattr(dimension, "start", (0.0, 0.0))
    end = getattr(dimension, "end", (0.0, 0.0))
    return math.hypot(float(end[0]) - float(start[0]), float(end[1]) - float(start[1]))


def dimension_value_inches(dimension: object) -> float:
    """Return the measured value in **inches** for linear, radial, or diameter dimensions."""
    dim_type = normalize_dimension_type(getattr(dimension, "dimension_type", "linear"))
    if dim_type == "radial":
        return dimension_radius_inches(dimension)
    if dim_type == "diameter":
        return 2.0 * dimension_radius_inches(dimension)
    start = getattr(dimension, "start", (0.0, 0.0))
    end = getattr(dimension, "end", (0.0, 0.0))
    return math.hypot(float(end[0]) - float(start[0]), float(end[1]) - float(start[1]))


def format_dimension_label(dimension: object, converter: object) -> str:
    """Format a dimension label using the active unit ``converter``.

    Prefixes radial dimensions with ``"R "`` and diameter dimensions with ``"Ø "``.
    """
    dim_type = normalize_dimension_type(getattr(dimension, "dimension_type", "linear"))
    val_in = dimension_value_inches(dimension)
    fmt_fn = getattr(converter, "format_measurement", None)
    if callable(fmt_fn):
        text = str(fmt_fn(val_in, use_fraction=False))
    else:
        text = f'{val_in:.2f}"'
    if dim_type == "radial":
        return f"{RADIUS_PREFIX}{text}"
    if dim_type == "diameter":
        return f"{DIAMETER_PREFIX}{text}"
    return text


def wall_face_endpoints(wall: object, side: int = 0) -> tuple[Point, Point] | None:
    """Return ``(start, end)`` in inches for a wall centerline or face offset.

    Args:
        wall: Straight wall object exposing ``start``, ``end``, and ``width``.
        side: ``0`` for centerline, ``+1`` for left-normal face, ``-1`` for right-normal face
            (matching the perpendicular ``(-dy/L, dx/L)`` normal convention in ``events_tools``).

    Returns:
        Endpoint pair ``(p0, p1)`` in **inches**, or ``None`` for zero-length walls.
    """
    start = getattr(wall, "start", None)
    end = getattr(wall, "end", None)
    if start is None or end is None:
        return None
    x0, y0 = float(start[0]), float(start[1])
    x1, y1 = float(end[0]), float(end[1])
    dx, dy = x1 - x0, y1 - y0
    length = math.hypot(dx, dy)
    if length < 1e-6:
        return None
    if side == 0:
        return ((x0, y0), (x1, y1))
    half_w = float(getattr(wall, "width", 0.0) or 0.0) / 2.0
    sign = 1.0 if side > 0 else -1.0
    nx = (-dy / length) * half_w * sign
    ny = (dx / length) * half_w * sign
    return ((x0 + nx, y0 + ny), (x1 + nx, y1 + ny))


def _is_obj_visible(canvas: object, obj: object) -> bool:
    checker = getattr(canvas, "is_object_on_visible_layer", None)
    if callable(checker):
        return bool(checker(obj))
    return bool(getattr(obj, "visible", True))


def find_wall_endpoint_link(
    canvas: object,
    start: Point,
    end: Point,
    tolerance_in: float = 1.5,
) -> tuple[str, int, bool] | None:
    """Find a visible straight wall whose centerline or face endpoints match ``(start, end)``.

    Returns:
        ``(wall_identifier, side, reversed)`` when matched within ``tolerance_in`` inches,
        otherwise ``None``.
    """
    best_err = tolerance_in * 2.0 + 1e-6
    best_match: tuple[str, int, bool] | None = None
    for wall_set in getattr(canvas, "wall_sets", ()) or ():
        for wall in wall_set:
            if not _is_obj_visible(canvas, wall):
                continue
            wall_id = str(getattr(wall, "identifier", "") or "")
            if not wall_id:
                continue
            for side in (0, 1, -1):
                pts = wall_face_endpoints(wall, side)
                if pts is None:
                    continue
                p0, p1 = pts
                d_fwd_0 = math.hypot(start[0] - p0[0], start[1] - p0[1])
                d_fwd_1 = math.hypot(end[0] - p1[0], end[1] - p1[1])
                if d_fwd_0 <= tolerance_in and d_fwd_1 <= tolerance_in:
                    err = d_fwd_0 + d_fwd_1
                    if err < best_err:
                        best_err = err
                        best_match = (wall_id, side, False)
                d_rev_0 = math.hypot(start[0] - p1[0], start[1] - p1[1])
                d_rev_1 = math.hypot(end[0] - p0[0], end[1] - p0[1])
                if d_rev_0 <= tolerance_in and d_rev_1 <= tolerance_in:
                    err = d_rev_0 + d_rev_1
                    if err < best_err:
                        best_err = err
                        best_match = (wall_id, side, True)
    return best_match


def _extract_radial_target_geometry(
    target_type: str,
    obj: object,
) -> tuple[Point, float] | None:
    """Return ``(center_xy, radius_in)`` for a ``circle``, ``arc``, or curved ``wall``."""
    if target_type in ("circle", "arc"):
        center = getattr(obj, "center", None)
        radius = float(getattr(obj, "radius", 0.0) or 0.0)
        if center is None or radius <= 1e-6:
            return None
        return ((float(center[0]), float(center[1])), radius)
    if target_type == "wall":
        params = arc_wall_params(obj)
        if params is None:
            return None
        cx, cy, radius, _start_a, _span = params
        if radius <= 1e-6:
            return None
        return ((float(cx), float(cy)), float(radius))
    return None


def find_radial_target_at(
    canvas: object,
    pt: Point,
    tolerance_in: float,
) -> tuple[str, object, Point, float] | None:
    """Find the closest visible ``Circle``, ``Arc``, or curved ``Wall`` near ``pt``.

    Matches either near the curve perimeter or near the center point within ``tolerance_in``.

    Returns:
        ``(target_type, obj, (cx, cy), radius_in)`` or ``None`` if nothing is within tolerance.
    """
    px, py = float(pt[0]), float(pt[1])
    best_dist = tolerance_in
    best: tuple[str, object, Point, float] | None = None

    for circle in getattr(canvas, "circles", ()) or ():
        if not _is_obj_visible(canvas, circle):
            continue
        geom = _extract_radial_target_geometry("circle", circle)
        if geom is None:
            continue
        (cx, cy), r = geom
        dc = math.hypot(px - cx, py - cy)
        dist = min(dc, abs(dc - r))
        if dist <= best_dist:
            best_dist = dist
            best = ("circle", circle, (cx, cy), r)

    for arc in getattr(canvas, "arcs", ()) or ():
        if not _is_obj_visible(canvas, arc):
            continue
        geom = _extract_radial_target_geometry("arc", arc)
        if geom is None:
            continue
        (cx, cy), r = geom
        dc = math.hypot(px - cx, py - cy)
        theta = math.atan2(py - cy, px - cx)
        a0 = float(getattr(arc, "start_angle", 0.0))
        a1 = float(getattr(arc, "end_angle", 0.0))
        span = a1 - a0
        # Handle both CCW positive spans and CW negative spans.
        on_arc = abs(span) >= 2.0 * math.pi - 1e-6 or angle_in_arc(theta, a0, span)
        dist = dc
        if on_arc:
            dist = min(dist, abs(dc - r))
        if dist <= best_dist:
            best_dist = dist
            best = ("arc", arc, (cx, cy), r)

    for wall_set in getattr(canvas, "wall_sets", ()) or ():
        for wall in wall_set:
            if not _is_obj_visible(canvas, wall):
                continue
            params = arc_wall_params(wall)
            if params is None:
                continue
            cx, cy, r, start_a, span = params
            dc = math.hypot(px - cx, py - cy)
            theta = math.atan2(py - cy, px - cx)
            on_arc = angle_in_arc(theta, start_a, span)
            dist = dc
            if on_arc:
                dist = min(dist, abs(dc - r))
            if dist <= best_dist:
                best_dist = dist
                best = ("wall", wall, (float(cx), float(cy)), float(r))

    return best


def radial_dimension_geometry(
    dimension: object,
) -> tuple[Point, Point, Point, Point, float]:
    """Compute key points for drawing and hit-testing a radial or diameter dimension.

    Returns:
        ``(center, start_pt, end_pt, leader_tip, radius)`` where:
        - ``start_pt`` is ``center`` for radial dims or the opposite perimeter point for diameter.
        - ``end_pt`` is the perimeter point along the leader angle.
        - ``leader_tip`` is ``end_pt`` extended outward by ``max(0.0, offset)``.
    """
    start = getattr(dimension, "start", (0.0, 0.0))
    end = getattr(dimension, "end", (0.0, 0.0))
    cx, cy = float(start[0]), float(start[1])
    dx = float(end[0]) - cx
    dy = float(end[1]) - cy
    theta = math.atan2(dy, dx) if math.hypot(dx, dy) > 1e-6 else -math.pi / 4.0
    radius = max(1e-3, dimension_radius_inches(dimension))
    ux, uy = math.cos(theta), math.sin(theta)
    dim_type = normalize_dimension_type(getattr(dimension, "dimension_type", "linear"))
    end_pt = (cx + radius * ux, cy + radius * uy)
    start_pt = (cx - radius * ux, cy - radius * uy) if dim_type == "diameter" else (cx, cy)
    ext = max(0.0, float(getattr(dimension, "offset", 0.0) or 0.0))
    leader_tip = (end_pt[0] + ext * ux, end_pt[1] + ext * uy)
    return ((cx, cy), start_pt, end_pt, leader_tip, radius)


def _coords_close(a: Point, b: Point, eps: float = 1e-4) -> bool:
    return abs(a[0] - b[0]) <= eps and abs(a[1] - b[1]) <= eps


def sync_associative_dimensions(canvas: object) -> int:
    """Update all live associative dimensions to match their linked targets.

    Performs a zero-allocation fast early-out when no dimension is linked and
    associative, keeping drag and redraw hot paths fast.

    Returns:
        Number of dimension objects whose geometry or link state changed.
    """
    dims = getattr(canvas, "dimensions", None)
    if not dims:
        return 0

    needed_types: set[str] = set()
    active_dims: list[object] = []
    for dim in dims:
        if getattr(dim, "associative", False) and getattr(dim, "target_id", ""):
            active_dims.append(dim)
            t_type = str(getattr(dim, "target_type", "") or "").lower()
            if t_type:
                needed_types.add(t_type)

    if not active_dims:
        return 0

    wall_map: dict[str, object] = {}
    if "wall" in needed_types:
        for wall_set in getattr(canvas, "wall_sets", ()) or ():
            for wall in wall_set:
                wid = str(getattr(wall, "identifier", "") or "")
                if wid:
                    wall_map[wid] = wall

    circle_map: dict[str, object] = {}
    if "circle" in needed_types:
        for circle in getattr(canvas, "circles", ()) or ():
            cid = str(getattr(circle, "identifier", "") or "")
            if cid:
                circle_map[cid] = circle

    arc_map: dict[str, object] = {}
    if "arc" in needed_types:
        for arc in getattr(canvas, "arcs", ()) or ():
            aid = str(getattr(arc, "identifier", "") or "")
            if aid:
                arc_map[aid] = arc

    lookup_maps = {"wall": wall_map, "circle": circle_map, "arc": arc_map}
    updated = 0

    for dim in active_dims:
        t_type = str(getattr(dim, "target_type", "") or "").lower()
        t_id = str(getattr(dim, "target_id", "") or "")
        target = lookup_maps.get(t_type, {}).get(t_id)
        if target is None:
            # Target was deleted: keep last measured coordinates and unlink cleanly.
            dim.target_id = ""
            dim.target_type = ""
            dim.associative = False
            updated += 1
            continue

        dim_type = normalize_dimension_type(getattr(dim, "dimension_type", "linear"))
        if dim_type == "linear" and t_type == "wall":
            side = int(getattr(dim, "target_side", 0) or 0)
            pts = wall_face_endpoints(target, side)
            if pts is None:
                continue
            p0, p1 = pts
            cur_s = (float(dim.start[0]), float(dim.start[1]))
            cur_e = (float(dim.end[0]), float(dim.end[1]))
            # Preserve original direction if user drew end-to-start.
            d_fwd = sum((
                math.hypot(cur_s[0] - p0[0], cur_s[1] - p0[1]),
                math.hypot(cur_e[0] - p1[0], cur_e[1] - p1[1]),
            ))
            d_rev = sum((
                math.hypot(cur_s[0] - p1[0], cur_s[1] - p1[1]),
                math.hypot(cur_e[0] - p0[0], cur_e[1] - p0[1]),
            ))
            new_s, new_e = (p1, p0) if d_rev < d_fwd else (p0, p1)
            if not _coords_close(cur_s, new_s) or not _coords_close(cur_e, new_e):
                dim.start = new_s
                dim.end = new_e
                updated += 1
        elif dim_type in ("radial", "diameter"):
            geom = _extract_radial_target_geometry(t_type, target)
            if geom is None:
                # Curved wall may have been straightened; unlink cleanly.
                dim.target_id = ""
                dim.target_type = ""
                dim.associative = False
                updated += 1
                continue
            (cx, cy), r = geom
            cur_s = (float(dim.start[0]), float(dim.start[1]))
            cur_e = (float(dim.end[0]), float(dim.end[1]))
            dx, dy = cur_e[0] - cur_s[0], cur_e[1] - cur_s[1]
            theta = math.atan2(dy, dx) if math.hypot(dx, dy) > 1e-6 else -math.pi / 4.0
            new_s = (cx, cy)
            new_e = (cx + r * math.cos(theta), cy + r * math.sin(theta))
            cur_r = float(getattr(dim, "radius", 0.0) or 0.0)
            changed = any((
                not _coords_close(cur_s, new_s),
                not _coords_close(cur_e, new_e),
                abs(cur_r - r) > 1e-4,
            ))
            if changed:
                dim.start = new_s
                dim.end = new_e
                dim.radius = r
                updated += 1

    return updated
