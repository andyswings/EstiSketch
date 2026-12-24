"""Shared headless helpers for orienting and placing wall-aligned 2D labels."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
import math

from ..geometry.room_loop import point_in_polygon

Point = tuple[float, float]
RoomPolygons = tuple[Sequence[Point], Sequence[Sequence[Point]]]

_EPS = 1e-9


@dataclass(frozen=True)
class OrientedBox:
    """2D oriented bounding box in model **inches** centered at ``center``.

    Attributes:
        center: Box center ``(x, y)`` in inches.
        ux: Local X unit-axis X component.
        uy: Local X unit-axis Y component. Local Y unit axis is ``(-uy, ux)``.
        half_w: Half-extent along the local X axis in inches.
        half_h: Half-extent along the local Y axis in inches.
    """

    center: Point
    ux: float
    uy: float
    half_w: float
    half_h: float


def upright_angle(theta: float) -> float:
    """Return the text rotation closest to ``theta`` that reads right-side up.

    Text follows the wall angle and is flipped by 180 degrees when it would
    otherwise be upside down. With the y-down canvas, the readable range is
    [-90deg, 90deg), so exactly vertical walls read bottom-to-top.

    Args:
        theta: Wall angle in radians (any range).

    Returns:
        Rotation in radians, normalised to [-pi/2, pi/2).
    """
    t = math.atan2(math.sin(theta), math.cos(theta))  # (-pi, pi]
    half_pi = math.pi / 2
    if t >= half_pi - _EPS or t < -half_pi - _EPS:
        t -= math.copysign(math.pi, t)
    return t


def _obb_aabb(box: OrientedBox) -> tuple[float, float, float, float]:
    """Return ``(min_x, min_y, max_x, max_y)`` axis-aligned bounds for ``box``."""
    ex = abs(box.ux) * box.half_w + abs(box.uy) * box.half_h
    ey = abs(box.uy) * box.half_w + abs(box.ux) * box.half_h
    cx, cy = box.center
    return (cx - ex, cy - ey, cx + ex, cy + ey)


def obb_intersects(a: OrientedBox, b: OrientedBox) -> bool:
    """Return ``True`` when two 2D :class:`OrientedBox` rectangles overlap."""
    ax0, ay0, ax1, ay1 = _obb_aabb(a)
    bx0, by0, bx1, by1 = _obb_aabb(b)
    if ax1 < bx0 or bx1 < ax0 or ay1 < by0 or by1 < ay0:
        return False

    dx = b.center[0] - a.center[0]
    dy = b.center[1] - a.center[1]
    axes = (
        (a.ux, a.uy),
        (-a.uy, a.ux),
        (b.ux, b.uy),
        (-b.uy, b.ux),
    )
    for axis_x, axis_y in axes:
        dist = abs(dx * axis_x + dy * axis_y)
        ux_a = abs(a.ux * axis_x + a.uy * axis_y)
        vy_a = abs(-a.uy * axis_x + a.ux * axis_y)
        ux_b = abs(b.ux * axis_x + b.uy * axis_y)
        vy_b = abs(-b.uy * axis_x + b.ux * axis_y)
        if dist > (ux_a * a.half_w + vy_a * a.half_h) + (ux_b * b.half_w + vy_b * b.half_h):
            return False
    return True


def _point_in_room(
    pt: Point,
    outer: Sequence[Point],
    holes: Sequence[Sequence[Point]],
) -> bool:
    """Return ``True`` when ``pt`` lies inside ``outer`` and outside all ``holes``."""
    if len(outer) < 3 or not point_in_polygon(pt, outer):
        return False
    return not any(len(hole) >= 3 and point_in_polygon(pt, hole) for hole in holes)


def _polygon_area(pts: Sequence[Point]) -> float:
    """Return unsigned polygon area in square inches via the shoelace formula."""
    n = len(pts)
    if n < 3:
        return 0.0
    total = 0.0
    for i in range(n):
        x1, y1 = pts[i]
        x2, y2 = pts[(i + 1) % n]
        total += x1 * y2 - x2 * y1
    return abs(total) * 0.5


def _containing_room_area(pt: Point, rooms: Sequence[RoomPolygons]) -> float | None:
    """Return the area (sq in) of the first room containing ``pt``, or ``None``."""
    for outer, holes in rooms:
        if _point_in_room(pt, outer, holes):
            area = _polygon_area(outer)
            for hole in holes:
                area = max(0.0, area - _polygon_area(hole))
            return area
    return None


def choose_opening_label_side(
    center: Point,
    tangent: Point,
    normal: Point,
    wall_thickness: float,
    label_width: float,
    label_height: float,
    margin: float,
    rooms: Sequence[RoomPolygons],
    fixture_boxes: Sequence[OrientedBox],
    wall_boxes: Sequence[OrientedBox],
    *,
    preferred_side: Point | None = None,
    is_exterior: bool = False,
    building_center: Point | None = None,
    extra_offset_pos: float = 0.0,
    extra_offset_neg: float = 0.0,
) -> int:
    """Select ``+1`` or ``-1`` along ``normal`` for placing an opening dimension label.

    Evaluates both sides of the host wall in model **inches**, strongly preferring the
    outside of exterior walls, avoiding fixtures/cabinets and adjacent walls, and
    preferring the non-swing side (or roomier interior space) for interior openings.

    Returns:
        ``1`` to place the label along ``+normal``, or ``-1`` along ``-normal``.
    """
    half_wall = max(0.0, wall_thickness) * 0.5
    half_w = max(0.5, label_width) * 0.5
    half_h = max(0.5, label_height) * 0.5
    probe_dist = half_wall + 4.0

    probe_pos = (center[0] + probe_dist * normal[0], center[1] + probe_dist * normal[1])
    probe_neg = (center[0] - probe_dist * normal[0], center[1] - probe_dist * normal[1])
    area_pos = _containing_room_area(probe_pos, rooms)
    area_neg = _containing_room_area(probe_neg, rooms)
    one_side_outside = (area_pos is None) != (area_neg is None)

    dist2_pos = 0.0
    dist2_neg = 0.0
    if building_center is not None:
        dist2_pos = (probe_pos[0] - building_center[0]) ** 2 + (
            probe_pos[1] - building_center[1]
        ) ** 2
        dist2_neg = (probe_neg[0] - building_center[0]) ** 2 + (
            probe_neg[1] - building_center[1]
        ) ** 2

    scores: dict[int, float] = {}
    for sign in (1, -1):
        extra = extra_offset_pos if sign > 0 else extra_offset_neg
        offset = half_wall + max(0.0, margin) + half_h + max(0.0, extra)
        cand = OrientedBox(
            center=(
                center[0] + sign * offset * normal[0],
                center[1] + sign * offset * normal[1],
            ),
            ux=tangent[0],
            uy=tangent[1],
            half_w=half_w,
            half_h=half_h,
        )

        score = 0.0
        side_area = area_pos if sign > 0 else area_neg
        if one_side_outside:
            if side_area is None:
                score -= 200.0
        elif is_exterior and building_center is not None:
            my_d2 = dist2_pos if sign > 0 else dist2_neg
            other_d2 = dist2_neg if sign > 0 else dist2_pos
            if my_d2 > other_d2:
                score -= 120.0

        for fbox in fixture_boxes:
            if obb_intersects(cand, fbox):
                score += 100.0
        for wbox in wall_boxes:
            if obb_intersects(cand, wbox):
                score += 150.0

        if preferred_side is not None:
            dot = sign * (normal[0] * preferred_side[0] + normal[1] * preferred_side[1])
            if dot < -0.5:
                score += 40.0

        if side_area is not None:
            score -= min(5.0, side_area * 1e-4)

        scores[sign] = score

    return 1 if scores[1] <= scores[-1] else -1
