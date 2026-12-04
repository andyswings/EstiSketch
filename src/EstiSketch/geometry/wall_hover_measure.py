"""Headless geometry calculations for wall-drawing hover distance measurements.

All coordinates, widths, tolerances, and returned distances are in model inches.
This module is intentionally free of GTK and Cairo imports.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Protocol, Sequence

Point = tuple[float, float]

_EPS = 1e-6


class WallLike(Protocol):
    """Minimal wall protocol required for hover distance computation."""

    start: Point
    end: Point
    width: float
    is_curved: bool


@dataclass(frozen=True)
class WallHoverSideMeasurement:
    """Clear-distance measurement along one side of the proposed new wall.

    Attributes:
        proposed_edge_pt: Point on the host wall centerline corresponding to the
            proposed new wall's side face, in inches.
        target_pt: Point on the host wall centerline at the nearest intersecting
            wall's near face or the host wall chain's open end, in inches.
        distance_in: Clear distance between ``proposed_edge_pt`` and ``target_pt``
            in inches (``>= 0.0``).
        hit_kind: Either ``"wall_face"`` (bounded by an intersecting wall face)
            or ``"wall_end"`` (open end of the host wall chain).
    """

    proposed_edge_pt: Point
    target_pt: Point
    distance_in: float
    hit_kind: str


@dataclass(frozen=True)
class WallHoverMeasurements:
    """Hover measurements when placing a new wall onto an existing host wall.

    Attributes:
        host_wall: The straight wall currently under the cursor.
        snap_point: Snapped hover point projected onto ``host_wall`` centerline
            in inches.
        unit_dir: Unit tangent vector ``(ux, uy)`` from ``host_wall.start`` to
            ``host_wall.end``.
        unit_normal: Left-hand unit normal ``(-uy, ux)`` of ``host_wall``.
        host_width: Thickness of ``host_wall`` in inches.
        new_wall_width: Thickness of the new wall being placed in inches.
        neg_side: Measurement from the ``-unit_dir`` proposed edge, if valid.
        pos_side: Measurement from the ``+unit_dir`` proposed edge, if valid.
    """

    host_wall: WallLike
    snap_point: Point
    unit_dir: Point
    unit_normal: Point
    host_width: float
    new_wall_width: float
    neg_side: WallHoverSideMeasurement | None
    pos_side: WallHoverSideMeasurement | None


def _cross(a: Point, b: Point) -> float:
    return a[0] * b[1] - a[1] * b[0]


def _dot(a: Point, b: Point) -> float:
    return a[0] * b[0] + a[1] * b[1]


def _wall_frame(wall: WallLike) -> tuple[Point, Point, float, float] | None:
    """Return ``(start, unit_dir, length, width)`` for a non-zero straight wall."""
    if getattr(wall, "is_curved", False):
        return None
    sx, sy = wall.start
    ex, ey = wall.end
    dx = ex - sx
    dy = ey - sy
    length = math.hypot(dx, dy)
    if length <= _EPS:
        return None
    unit_dir = (dx / length, dy / length)
    width = float(getattr(wall, "width", 4.5) or 4.5)
    return (float(sx), float(sy)), unit_dir, length, max(0.0, width)


def _find_collinear_chain(
    host_wall: WallLike,
    origin: Point,
    unit_dir: Point,
    host_len: float,
    walls: Sequence[WallLike],
    joint_tolerance: float,
) -> tuple[float, float, set[int]]:
    """Merge collinear wall intervals connected to ``host_wall`` along ``unit_dir``."""
    collinear_segments: list[tuple[int, float, float]] = []
    for wall in walls:
        frame = _wall_frame(wall)
        if frame is None:
            continue
        w_start, w_dir, w_len, _ = frame
        if abs(_cross(unit_dir, w_dir)) > 1e-3:
            continue
        rx_s = w_start[0] - origin[0]
        ry_s = w_start[1] - origin[1]
        perp_s = abs(-unit_dir[1] * rx_s + unit_dir[0] * ry_s)
        w_end = (w_start[0] + w_len * w_dir[0], w_start[1] + w_len * w_dir[1])
        rx_e = w_end[0] - origin[0]
        ry_e = w_end[1] - origin[1]
        perp_e = abs(-unit_dir[1] * rx_e + unit_dir[0] * ry_e)
        if max(perp_s, perp_e) > 0.5:
            continue
        t_a = _dot((rx_s, ry_s), unit_dir)
        t_b = _dot((rx_e, ry_e), unit_dir)
        collinear_segments.append((id(wall), min(t_a, t_b), max(t_a, t_b)))

    chain_min = 0.0
    chain_max = host_len
    collinear_ids: set[int] = {id(host_wall)}
    changed = True
    while changed:
        changed = False
        for wall_id, seg_min, seg_max in collinear_segments:
            touches_chain = all((
                seg_max >= chain_min - joint_tolerance,
                seg_min <= chain_max + joint_tolerance,
            ))
            if not touches_chain:
                continue
            if wall_id not in collinear_ids:
                collinear_ids.add(wall_id)
                changed = True
            if seg_min < chain_min - 1e-9:
                chain_min = seg_min
                changed = True
            if seg_max > chain_max + 1e-9:
                chain_max = seg_max
                changed = True

    return chain_min, chain_max, collinear_ids


def _point_along(origin: Point, unit_dir: Point, t: float) -> Point:
    return (origin[0] + t * unit_dir[0], origin[1] + t * unit_dir[1])


def _find_nearest_host_wall(
    hover_pt: Point,
    walls: Sequence[WallLike],
    hover_tolerance: float | None,
) -> tuple[WallLike, Point, Point, float, float, float] | None:
    """Pick the closest straight wall to ``hover_pt`` within ``hover_tolerance``."""
    best: tuple[float, WallLike, Point, Point, float, float, float] | None = None
    hx, hy = hover_pt
    for wall in walls:
        frame = _wall_frame(wall)
        if frame is None:
            continue
        origin, unit_dir, length, width = frame
        rel = (hx - origin[0], hy - origin[1])
        t_raw = _dot(rel, unit_dir)
        t_clamped = max(0.0, min(length, t_raw))
        proj = _point_along(origin, unit_dir, t_clamped)
        dist = math.hypot(hx - proj[0], hy - proj[1])
        tol = hover_tolerance if hover_tolerance is not None else max(width / 2.0 + 4.0, 6.0)
        if dist > tol:
            continue
        if best is None or dist < best[0]:
            best = (dist, wall, origin, unit_dir, length, width, t_clamped)

    if best is None:
        return None
    _, wall, origin, unit_dir, length, width, t_clamped = best
    return wall, origin, unit_dir, length, width, t_clamped


def _find_blocking_wall_faces(
    t0: float,
    origin: Point,
    unit_dir: Point,
    host_width: float,
    chain_min: float,
    chain_max: float,
    collinear_ids: set[int],
    walls: Sequence[WallLike],
    joint_tolerance: float,
) -> tuple[float | None, float | None]:
    """Return ``(best_neg_face_t, best_pos_face_t)`` from intersecting walls."""
    best_neg_face: float | None = None
    best_pos_face: float | None = None
    reach = host_width / 2.0 + joint_tolerance

    for wall in walls:
        if id(wall) in collinear_ids:
            continue
        frame = _wall_frame(wall)
        if frame is None:
            continue
        w_start, w_dir, w_len, w_width = frame
        det = _cross(unit_dir, w_dir)
        sin_alpha = abs(det)
        if sin_alpha < 1e-3:
            continue

        rel = (w_start[0] - origin[0], w_start[1] - origin[1])
        t_hit = _cross(rel, w_dir) / det
        s_hit = _cross(rel, unit_dir) / det

        segment_hits = all((
            -reach <= s_hit <= w_len + reach,
            chain_min - reach <= t_hit <= chain_max + reach,
        ))
        if not segment_hits:
            continue

        if abs(t_hit - t0) <= _EPS:
            continue

        # Clamp oblique wall projection factor to avoid extreme grazing offsets.
        half_footprint = (w_width / 2.0) / max(sin_alpha, 0.25)
        if t_hit < t0 - _EPS:
            face_t = t_hit + half_footprint
            if best_neg_face is None or face_t > best_neg_face:
                best_neg_face = face_t
        else:
            face_t = t_hit - half_footprint
            if best_pos_face is None or face_t < best_pos_face:
                best_pos_face = face_t

    return best_neg_face, best_pos_face


def compute_wall_hover_measurements(
    hover_pt: Point,
    new_wall_width: float,
    walls: Sequence[WallLike],
    hover_tolerance: float | None = None,
    joint_tolerance: float = 1.5,
) -> WallHoverMeasurements | None:
    """Compute live clear-distance measurements while hovering over an existing wall.

    Measures from each proposed side edge of the new wall (offset by
    ``+/- new_wall_width / 2`` along the hovered wall) to the near face of the
    nearest intersecting wall on that side, falling back to the open end of the
    collinear host wall chain when no intersecting wall bounds that side.

    Args:
        hover_pt: Current snapped cursor position in model inches.
        new_wall_width: Width (thickness) of the new wall being drawn, in inches.
        walls: Visible candidate walls on the active level/layers.
        hover_tolerance: Maximum distance from cursor to host wall centerline in
            inches. Defaults to ``max(host_width / 2 + 4.0, 6.0)``.
        joint_tolerance: Endpoint tolerance in inches when joining collinear wall
            chains or matching face-flush T-junctions.

    Returns:
        ``WallHoverMeasurements`` when hovering on a straight wall, otherwise ``None``.
    """
    host = _find_nearest_host_wall(hover_pt, walls, hover_tolerance)
    if host is None:
        return None
    host_wall, origin, unit_dir, host_len, host_width, t0 = host

    chain_min, chain_max, collinear_ids = _find_collinear_chain(
        host_wall, origin, unit_dir, host_len, walls, joint_tolerance
    )

    half_new = max(0.0, float(new_wall_width)) / 2.0
    t_neg_edge = t0 - half_new
    t_pos_edge = t0 + half_new

    best_neg_face, best_pos_face = _find_blocking_wall_faces(
        t0,
        origin,
        unit_dir,
        host_width,
        chain_min,
        chain_max,
        collinear_ids,
        walls,
        joint_tolerance,
    )

    neg_side: WallHoverSideMeasurement | None = None
    if best_neg_face is not None and best_neg_face >= chain_min - 1e-3:
        target_t = min(best_neg_face, t_neg_edge)
        neg_side = WallHoverSideMeasurement(
            proposed_edge_pt=_point_along(origin, unit_dir, t_neg_edge),
            target_pt=_point_along(origin, unit_dir, target_t),
            distance_in=max(0.0, t_neg_edge - best_neg_face),
            hit_kind="wall_face",
        )
    elif t_neg_edge >= chain_min - 1e-3:
        neg_side = WallHoverSideMeasurement(
            proposed_edge_pt=_point_along(origin, unit_dir, t_neg_edge),
            target_pt=_point_along(origin, unit_dir, chain_min),
            distance_in=max(0.0, t_neg_edge - chain_min),
            hit_kind="wall_end",
        )

    pos_side: WallHoverSideMeasurement | None = None
    if best_pos_face is not None and best_pos_face <= chain_max + 1e-3:
        target_t = max(best_pos_face, t_pos_edge)
        pos_side = WallHoverSideMeasurement(
            proposed_edge_pt=_point_along(origin, unit_dir, t_pos_edge),
            target_pt=_point_along(origin, unit_dir, target_t),
            distance_in=max(0.0, best_pos_face - t_pos_edge),
            hit_kind="wall_face",
        )
    elif t_pos_edge <= chain_max + 1e-3:
        pos_side = WallHoverSideMeasurement(
            proposed_edge_pt=_point_along(origin, unit_dir, t_pos_edge),
            target_pt=_point_along(origin, unit_dir, chain_max),
            distance_in=max(0.0, chain_max - t_pos_edge),
            hit_kind="wall_end",
        )

    return WallHoverMeasurements(
        host_wall=host_wall,
        snap_point=_point_along(origin, unit_dir, t0),
        unit_dir=unit_dir,
        unit_normal=(-unit_dir[1], unit_dir[0]),
        host_width=host_width,
        new_wall_width=max(0.0, float(new_wall_width)),
        neg_side=neg_side,
        pos_side=pos_side,
    )
