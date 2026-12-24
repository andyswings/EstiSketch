"""Headless column placement arrays, room-edge detection, and symmetry constraints.

All coordinates, dimensions, and distances are in **inches** (2D Y-down model space).
This module contains no ``gi``, ``Gtk``, or ``cairo`` imports so it can be unit-tested
headlessly under ``pytest``.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any, Callable, Iterable, Sequence

from ..Canvas.utils import generate_identifier
from ..components import Column, ColumnConstraint
from .arc_wall import arc_wall_left_normal, arc_wall_point, arc_wall_tangent

Point = tuple[float, float]


@dataclass
class EdgeHit:
    """Nearest room boundary edge hit in model inches."""

    room: Any
    edge_index: int
    start: Point
    end: Point
    inward_normal: Point
    distance: float

    @property
    def length(self) -> float:
        """Return edge length in inches."""
        return math.hypot(self.end[0] - self.start[0], self.end[1] - self.start[1])


def _signed_polygon_area(points: Sequence[Point]) -> float:
    """Return signed shoelace area (positive for CCW in standard basis)."""
    n = len(points)
    if n < 3:
        return 0.0
    area = 0.0
    for i in range(n):
        x1, y1 = points[i]
        x2, y2 = points[(i + 1) % n]
        area += x1 * y2 - x2 * y1
    return 0.5 * area


def _point_to_segment_distance(px: float, py: float, a: Point, b: Point) -> float:
    """Return Euclidean distance from point ``(px, py)`` to segment ``a -> b`` (inches)."""
    dx = b[0] - a[0]
    dy = b[1] - a[1]
    len_sq = dx * dx + dy * dy
    if len_sq <= 1e-9:
        return math.hypot(px - a[0], py - a[1])
    t = max(0.0, min(1.0, ((px - a[0]) * dx + (py - a[1]) * dy) / len_sq))
    proj_x = a[0] + t * dx
    proj_y = a[1] + t * dy
    return math.hypot(px - proj_x, py - proj_y)


def _point_in_polygon(px: float, py: float, poly: Sequence[Point]) -> bool:
    """Return True if ``(px, py)`` lies inside ``poly`` using even-odd ray casting."""
    n = len(poly)
    if n < 3:
        return False
    inside = False
    x1, y1 = float(poly[-1][0]), float(poly[-1][1])
    for pt in poly:
        x2, y2 = float(pt[0]), float(pt[1])
        if (y1 > py) != (y2 > py):
            denom = y2 - y1
            if abs(denom) > 1e-12:
                x_int = x1 + (py - y1) * (x2 - x1) / denom
                if px < x_int:
                    inside = not inside
        x1, y1 = x2, y2
    return inside


def _column_footprint_samples(col: Any) -> list[Point]:
    """Return perimeter sample points ``(x, y)`` in inches for ``col``."""
    shape = str(getattr(col, "shape", "square") or "square").lower()
    cx = float(getattr(col, "x", 0.0))
    cy = float(getattr(col, "y", 0.0))
    w = max(0.5, float(getattr(col, "width", 5.5) or 5.5))
    if shape == "round":
        rad = 0.5 * w
        return [
            (cx + rad * math.cos(i * math.pi / 4.0), cy + rad * math.sin(i * math.pi / 4.0))
            for i in range(8)
        ]
    d = w if shape == "square" else max(0.5, float(getattr(col, "depth", 5.5) or 5.5))
    hw = 0.5 * w
    hd = 0.5 * d
    ang = math.radians(float(getattr(col, "rotation", 0.0) or 0.0))
    ca, sa = math.cos(ang), math.sin(ang)
    return [
        (cx + lx * ca - ly * sa, cy + lx * sa + ly * ca)
        for lx, ly in ((-hw, -hd), (hw, -hd), (hw, hd), (-hw, hd))
    ]


def clamp_column_onto_slab(
    col: Any,
    rooms: Iterable[Any],
    *,
    edge_tolerance: float = 6.0,
    visible_filter: Callable[[Any], bool] | None = None,
) -> bool:
    """Shift ``col`` inward when needed so its full footprint rests on a nearby floor/slab.

    Standalone posts placed well outside any room/slab (beyond ``half_diag + edge_tolerance``
    inches from all visible room boundaries) are left untouched. Returns ``True`` if
    ``(col.x, col.y)`` was adjusted.
    """
    shape = str(getattr(col, "shape", "square") or "square").lower()
    w = max(0.5, float(getattr(col, "width", 5.5) or 5.5))
    d = w if shape in ("square", "round") else max(0.5, float(getattr(col, "depth", 5.5) or 5.5))
    max_extent = (0.5 * w) if shape == "round" else (0.5 * math.hypot(w, d))
    reach = max_extent + max(0.0, float(edge_tolerance))

    cx = float(getattr(col, "x", 0.0))
    cy = float(getattr(col, "y", 0.0))
    best_room_pts: list[Point] | None = None
    best_edge_dist = float("inf")

    for room in rooms:
        if getattr(room, "visible", True) is False:
            continue
        if visible_filter is not None and not visible_filter(room):
            continue
        raw_pts = list(getattr(room, "points", []) or [])
        if len(raw_pts) < 3:
            continue
        pts = [(float(p[0]), float(p[1])) for p in raw_pts]
        edge_dist = min(
            _point_to_segment_distance(cx, cy, pts[i], pts[(i + 1) % len(pts)])
            for i in range(len(pts))
        )
        inside = _point_in_polygon(cx, cy, pts)
        if not inside and edge_dist > reach:
            continue
        if edge_dist < best_edge_dist:
            best_edge_dist = edge_dist
            best_room_pts = pts

    if best_room_pts is None:
        return False

    area = _signed_polygon_area(best_room_pts)
    inward_sign = 1.0 if area >= 0.0 else -1.0
    edges: list[tuple[Point, Point, Point]] = []
    n_pts = len(best_room_pts)
    for i in range(n_pts):
        p0 = best_room_pts[i]
        p1 = best_room_pts[(i + 1) % n_pts]
        elen = math.hypot(p1[0] - p0[0], p1[1] - p0[1])
        if elen <= 1e-6:
            continue
        ux = (p1[0] - p0[0]) / elen
        uy = (p1[1] - p0[1]) / elen
        edges.append((p0, p1, (-uy * inward_sign, ux * inward_sign)))

    adjusted = False
    for _pass in range(2):
        for p0, p1, (nx, ny) in edges:
            dist = _point_to_segment_distance(float(col.x), float(col.y), p0, p1)
            if dist > reach:
                continue
            samples = _column_footprint_samples(col)
            min_sd = min((sx - p0[0]) * nx + (sy - p0[1]) * ny for sx, sy in samples)
            if min_sd < -1e-4:
                col.x = float(col.x) + nx * (-min_sd)
                col.y = float(col.y) + ny * (-min_sd)
                adjusted = True
    return adjusted


def find_nearest_room_edge(
    rooms: Iterable[Any],
    px: float,
    py: float,
    max_dist: float = 18.0,
    visible_filter: Callable[[Any], bool] | None = None,
) -> EdgeHit | None:
    """Find the closest room boundary edge to ``(px, py)`` within ``max_dist`` inches.

    Computes signed polygon area so ``inward_normal`` always points toward the room
    interior for both clockwise and counter-clockwise room point orderings.
    """
    best: EdgeHit | None = None
    best_dist = float(max_dist)

    for room in rooms:
        if getattr(room, "visible", True) is False:
            continue
        if visible_filter is not None and not visible_filter(room):
            continue
        pts = list(getattr(room, "points", []) or [])
        n_pts = len(pts)
        if n_pts < 3:
            continue
        area = _signed_polygon_area(pts)
        inward_sign = 1.0 if area >= 0.0 else -1.0

        for idx in range(n_pts):
            p0 = (float(pts[idx][0]), float(pts[idx][1]))
            p1 = (float(pts[(idx + 1) % n_pts][0]), float(pts[(idx + 1) % n_pts][1]))
            edge_len = math.hypot(p1[0] - p0[0], p1[1] - p0[1])
            if edge_len <= 1e-6:
                continue
            dist = _point_to_segment_distance(px, py, p0, p1)
            if dist <= best_dist:
                ux = (p1[0] - p0[0]) / edge_len
                uy = (p1[1] - p0[1]) / edge_len
                inward_normal = (-uy * inward_sign, ux * inward_sign)
                best_dist = dist
                best = EdgeHit(
                    room=room,
                    edge_index=idx,
                    start=p0,
                    end=p1,
                    inward_normal=inward_normal,
                    distance=dist,
                )
    return best


def compute_edge_column_positions(
    start: Point,
    end: Point,
    inward_normal: Point,
    *,
    mode: str = "spacing",
    spacing: float = 72.0,
    count: int = 3,
    include_ends: bool = True,
    end_inset: float = 0.0,
    edge_offset: float = 0.0,
) -> tuple[list[Point], float, float]:
    """Compute evenly spaced column center coordinates along an edge.

    Args:
        start: Edge start coordinate ``(x, y)`` in inches.
        end: Edge end coordinate ``(x, y)`` in inches.
        inward_normal: Unit vector pointing into the room in inches.
        mode: ``"spacing"`` (approximate spacing) or ``"count"`` (exact post count).
        spacing: Target center-to-center spacing in inches when ``mode == "spacing"``.
        count: Exact number of posts when ``mode == "count"``.
        include_ends: Whether to place posts at the inset start/end endpoints.
        end_inset: Distance pulled inward from each edge corner in inches.
        edge_offset: Perpendicular offset along ``inward_normal`` in inches.

    Returns:
        Tuple ``(positions, actual_spacing_in, edge_angle_deg)``.
    """
    dx = float(end[0]) - float(start[0])
    dy = float(end[1]) - float(start[1])
    edge_len = math.hypot(dx, dy)
    if edge_len <= 1e-6:
        nx, ny = float(inward_normal[0]), float(inward_normal[1])
        pt = (float(start[0]) + nx * edge_offset, float(start[1]) + ny * edge_offset)
        return ([pt], 0.0, 0.0)

    ux, uy = dx / edge_len, dy / edge_len
    nx, ny = float(inward_normal[0]), float(inward_normal[1])
    n_len = math.hypot(nx, ny)
    if n_len > 1e-9:
        nx, ny = nx / n_len, ny / n_len
    else:
        nx, ny = -uy, ux

    edge_angle_deg = math.degrees(math.atan2(dy, dx)) % 360.0
    inset = max(0.0, float(end_inset))
    eff_len = edge_len - 2.0 * inset
    if eff_len <= 1e-3:
        mx = 0.5 * (start[0] + end[0]) + nx * edge_offset
        my = 0.5 * (start[1] + end[1]) + ny * edge_offset
        return ([(mx, my)], 0.0, edge_angle_deg)

    p_a = (
        start[0] + ux * inset + nx * edge_offset,
        start[1] + uy * inset + ny * edge_offset,
    )
    p_b = (
        end[0] - ux * inset + nx * edge_offset,
        end[1] - uy * inset + ny * edge_offset,
    )

    ts: list[float]
    if mode == "count":
        n_posts = max(1, int(count))
        if n_posts == 1:
            ts = [0.5]
        elif include_ends:
            ts = [i / (n_posts - 1) for i in range(n_posts)]
        else:
            ts = [(i + 1) / (n_posts + 1) for i in range(n_posts)]
    else:
        target_spacing = max(1.0, float(spacing))
        num_bays = max(1, round(eff_len / target_spacing))
        if include_ends:
            ts = [i / num_bays for i in range(num_bays + 1)]
        else:
            n_posts = max(1, num_bays - 1)
            ts = [(i + 1) / (n_posts + 1) for i in range(n_posts)]

    positions = [
        (p_a[0] + t * (p_b[0] - p_a[0]), p_a[1] + t * (p_b[1] - p_a[1]))
        for t in ts
    ]
    actual_spacing = (
        math.hypot(positions[1][0] - positions[0][0], positions[1][1] - positions[0][1])
        if len(positions) >= 2
        else 0.0
    )
    return (positions, actual_spacing, edge_angle_deg)


def generate_columns_along_edge(
    start: Point,
    end: Point,
    inward_normal: Point,
    *,
    mode: str = "spacing",
    spacing: float = 72.0,
    count: int = 3,
    include_ends: bool = True,
    end_inset: float = 0.0,
    edge_offset: float = 0.0,
    shape: str = "square",
    width: float = 5.5,
    depth: float = 5.5,
    height: float = 96.0,
    base_elevation: float = 0.0,
    material: str = "wood",
    color: tuple[float, float, float] | None = None,
    has_base_trim: bool = False,
    has_capital: bool = False,
    layer_id: str = "",
    align_rotation: bool = True,
    existing_ids: list[str] | None = None,
) -> list[Column]:
    """Build independent :class:`Column` instances evenly spaced along an edge."""
    positions, _, edge_angle_deg = compute_edge_column_positions(
        start,
        end,
        inward_normal,
        mode=mode,
        spacing=spacing,
        count=count,
        include_ends=include_ends,
        end_inset=end_inset,
        edge_offset=edge_offset,
    )
    rot = edge_angle_deg if align_rotation else 0.0
    columns: list[Column] = []
    for px, py in positions:
        col_id = generate_identifier("column", existing_ids)
        if existing_ids is not None:
            existing_ids.append(col_id)
        columns.append(
            Column(
                x=px,
                y=py,
                shape=shape,
                width=width,
                depth=depth,
                height=height,
                base_elevation=base_elevation,
                rotation=rot,
                material=material,
                color=color,
                has_base_trim=has_base_trim,
                has_capital=has_capital,
                identifier=col_id,
                layer_id=layer_id,
            )
        )
    return columns


def get_door_anchor_frame(
    canvas: Any,
    anchor_id: str,
) -> tuple[Point, Point, Point, float, str | None] | None:
    """Resolve ``(center, unit_tangent_u, unit_normal_n, width, host_wall_id)`` for a door/window.

    Supports straight walls, curved arc walls, and floating openings.
    """
    if not anchor_id:
        return None
    for attr in ("doors", "windows"):
        for entry in getattr(canvas, attr, []) or []:
            if not isinstance(entry, tuple) or len(entry) < 3:
                continue
            wall, opening, ratio = entry[0], entry[1], float(entry[2])
            if getattr(opening, "identifier", "") != anchor_id:
                continue
            width = float(getattr(opening, "width", 36.0) or 36.0)
            if wall is not None:
                center = arc_wall_point(wall, ratio)
                u = arc_wall_tangent(wall, ratio)
                n = arc_wall_left_normal(wall, ratio)
                wid = str(getattr(wall, "identifier", "") or "") or None
                return (center, u, n, width, wid)
            fpos = getattr(opening, "floating_pos", None)
            if fpos is not None:
                center = (float(fpos[0]), float(fpos[1]))
                return (center, (1.0, 0.0), (0.0, 1.0), width, None)
    return None


def _is_obj_locked(canvas: Any, obj: Any) -> bool:
    checker = getattr(canvas, "is_object_on_locked_layer", None)
    if callable(checker):
        return bool(checker(obj))
    return bool(getattr(obj, "locked", False))


def _dot(ax: float, ay: float, bx: float, by: float) -> float:
    return ax * bx + ay * by


def create_door_centered_constraint(
    canvas: Any,
    anchor_id: str,
    col_a: Column,
    col_b: Column,
    *,
    align_rotation: bool = True,
    existing_ids: list[str] | None = None,
) -> ColumnConstraint:
    """Link two columns symmetrically around a door (or window) anchor.

    The two columns are ordered along the anchor tangent ``u`` and snapped
    immediately to symmetric positions about the anchor center.
    """
    if col_a is col_b or col_a.identifier == col_b.identifier:
        raise ValueError("Two distinct columns are required to create a symmetry constraint.")
    frame = get_door_anchor_frame(canvas, anchor_id)
    if frame is None:
        raise ValueError(f"Anchor door/window '{anchor_id}' was not found on the canvas.")
    center, u, n, opening_width, _ = frame

    # Order (col_a, col_b) so col_a sits on -u and col_b sits on +u.
    delta_ab = (col_b.x - col_a.x, col_b.y - col_a.y)
    if _dot(delta_ab[0], delta_ab[1], u[0], u[1]) < 0.0:
        col_a, col_b = col_b, col_a

    along = abs(_dot(col_b.x - col_a.x, col_b.y - col_a.y, u[0], u[1])) / 2.0
    if along < 1.0:
        along = opening_width / 2.0 + max(col_a.width, col_b.width) / 2.0 + 6.0

    perp_a = _dot(col_a.x - center[0], col_a.y - center[1], n[0], n[1])
    perp_b = _dot(col_b.x - center[0], col_b.y - center[1], n[0], n[1])
    perp = 0.5 * (perp_a + perp_b)

    raw_constraints = getattr(canvas, "column_constraints", None)
    constraints: list[ColumnConstraint]
    if isinstance(raw_constraints, list):
        constraints = raw_constraints
    else:
        constraints = []
        setattr(canvas, "column_constraints", constraints)

    pair_ids = {col_a.identifier, col_b.identifier}
    constraints[:] = [
        c for c in constraints if {c.column_a_id, c.column_b_id} != pair_ids
    ]

    cid = generate_identifier("col_constraint", existing_ids)
    if existing_ids is not None:
        existing_ids.append(cid)

    constraint = ColumnConstraint(
        constraint_type="center_on_door",
        anchor_id=anchor_id,
        column_a_id=col_a.identifier,
        column_b_id=col_b.identifier,
        along_offset=along,
        perp_offset=perp,
        identifier=cid,
    )
    constraints.append(constraint)

    edge_rot = math.degrees(math.atan2(u[1], u[0])) % 360.0
    if not _is_obj_locked(canvas, col_a):
        col_a.x = center[0] - along * u[0] + perp * n[0]
        col_a.y = center[1] - along * u[1] + perp * n[1]
        if align_rotation:
            col_a.rotation = edge_rot
    if not _is_obj_locked(canvas, col_b):
        col_b.x = center[0] + along * u[0] + perp * n[0]
        col_b.y = center[1] + along * u[1] + perp * n[1]
        if align_rotation:
            col_b.rotation = edge_rot
    return constraint


def solve_column_constraints(
    canvas: Any,
    moved_ids: set[str] | None = None,
) -> list[str]:
    """Propagate symmetry constraints after moving a door, wall, or linked column.

    Args:
        canvas: Canvas or project container exposing ``columns`` and ``column_constraints``.
        moved_ids: Set of object identifiers that just moved, or ``None`` to enforce
            all constraints from their anchors.

    Returns:
        List of modified column identifiers.
    """
    constraints = list(getattr(canvas, "column_constraints", []) or [])
    if not constraints:
        return []
    cols_by_id: dict[str, Column] = {
        getattr(col, "identifier", ""): col
        for col in (getattr(canvas, "columns", []) or [])
        if getattr(col, "identifier", "")
    }
    modified: list[str] = []

    for c in constraints:
        if getattr(c, "constraint_type", "") != "center_on_door":
            continue
        col_a = cols_by_id.get(c.column_a_id)
        col_b = cols_by_id.get(c.column_b_id)
        if col_a is None or col_b is None:
            continue
        frame = get_door_anchor_frame(canvas, c.anchor_id)
        if frame is None:
            continue
        center, u, n, _, host_wall_id = frame

        anchor_moved = any((
            moved_ids is None,
            moved_ids is not None and c.anchor_id in moved_ids,
            moved_ids is not None and host_wall_id is not None and host_wall_id in moved_ids,
        ))
        a_moved = moved_ids is not None and c.column_a_id in moved_ids
        b_moved = moved_ids is not None and c.column_b_id in moved_ids

        if anchor_moved:
            pass
        elif a_moved and not b_moved:
            c.along_offset = -_dot(col_a.x - center[0], col_a.y - center[1], u[0], u[1])
            c.perp_offset = _dot(col_a.x - center[0], col_a.y - center[1], n[0], n[1])
        elif b_moved and not a_moved:
            c.along_offset = _dot(col_b.x - center[0], col_b.y - center[1], u[0], u[1])
            c.perp_offset = _dot(col_b.x - center[0], col_b.y - center[1], n[0], n[1])
        elif a_moved and b_moved:
            c.along_offset = 0.5 * _dot(col_b.x - col_a.x, col_b.y - col_a.y, u[0], u[1])
            perp_a = _dot(col_a.x - center[0], col_a.y - center[1], n[0], n[1])
            perp_b = _dot(col_b.x - center[0], col_b.y - center[1], n[0], n[1])
            c.perp_offset = 0.5 * (perp_a + perp_b)
        else:
            continue

        target_ax = center[0] - c.along_offset * u[0] + c.perp_offset * n[0]
        target_ay = center[1] - c.along_offset * u[1] + c.perp_offset * n[1]
        target_bx = center[0] + c.along_offset * u[0] + c.perp_offset * n[0]
        target_by = center[1] + c.along_offset * u[1] + c.perp_offset * n[1]

        if not _is_obj_locked(canvas, col_a) and (
            abs(col_a.x - target_ax) > 1e-6 or abs(col_a.y - target_ay) > 1e-6
        ):
            col_a.x = target_ax
            col_a.y = target_ay
            if col_a.identifier not in modified:
                modified.append(col_a.identifier)
        if not _is_obj_locked(canvas, col_b) and (
            abs(col_b.x - target_bx) > 1e-6 or abs(col_b.y - target_by) > 1e-6
        ):
            col_b.x = target_bx
            col_b.y = target_by
            if col_b.identifier not in modified:
                modified.append(col_b.identifier)

    return modified


def prune_column_constraints(canvas: Any) -> int:
    """Remove constraints whose anchor or either linked column no longer exists."""
    constraints = getattr(canvas, "column_constraints", None)
    if not constraints:
        return 0
    col_ids = {
        getattr(col, "identifier", "")
        for col in (getattr(canvas, "columns", []) or [])
        if getattr(col, "identifier", "")
    }
    anchor_ids: set[str] = set()
    for attr in ("doors", "windows"):
        for entry in getattr(canvas, attr, []) or []:
            if isinstance(entry, tuple) and len(entry) >= 2:
                aid = getattr(entry[1], "identifier", "")
                if aid:
                    anchor_ids.add(aid)

    before = len(constraints)
    constraints[:] = [
        c
        for c in constraints
        if all((
            c.column_a_id in col_ids,
            c.column_b_id in col_ids,
            c.anchor_id in anchor_ids,
        ))
    ]
    return before - len(constraints)


def get_constraints_for_column(canvas: Any, column_id: str) -> list[ColumnConstraint]:
    """Return all active constraints referencing ``column_id``."""
    if not column_id:
        return []
    return [
        c
        for c in (getattr(canvas, "column_constraints", []) or [])
        if c.column_a_id == column_id or c.column_b_id == column_id
    ]
