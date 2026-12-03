"""Pure geometry helpers for wall face alignment and mixed-thickness/disconnected joins.

Kept free of GTK/Cairo so they can be unit tested headlessly.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import List, Optional, Sequence, Tuple

Point = Tuple[float, float]


@dataclass(frozen=True)
class WallJoinSegment:
    """Lightweight straight wall descriptor (inches) for 2D corner join detection."""

    wall_id: int
    start: Point
    end: Point
    width: float
    opacity: float = 1.0
    level_id: str = ""


def _unit(start: Point, end: Point) -> Optional[Point]:
    dx = end[0] - start[0]
    dy = end[1] - start[1]
    length = math.hypot(dx, dy)
    if length < 1e-9:
        return None
    return dx / length, dy / length


def wall_join_polygon(
        a_start: Point, a_end: Point, a_width: float,
        b_start: Point, b_end: Point, b_width: float,
        miter_limit: float = 10.0) -> Optional[List[Point]]:
    """Polygon that fills the outer-corner notch where wall A meets wall B.

    Wall A ends at ``a_end`` where wall B starts at ``b_start``. Works whether
    the walls have equal or different thicknesses, and handles small endpoint
    gaps between disconnected wall chains. Returns the region bounded by the
    wall endpoints, outer faces, and the intersection of the two outer face
    lines (the miter point).

    Returns None for collinear/degenerate joins, when the outer faces already
    overlap without an exterior notch, or when the miter exceeds ``miter_limit``
    times the larger wall width.
    """
    a = _unit(a_start, a_end)
    b = _unit(b_start, b_end)
    if a is None or b is None:
        return None
    cross = a[0] * b[1] - a[1] * b[0]
    if abs(cross) < 1e-6:
        return None

    # Outer side is opposite the turn direction (normal = (-dy, dx)).
    side = -1.0 if cross > 0 else 1.0
    na = (-a[1] * side, a[0] * side)
    nb = (-b[1] * side, b[0] * side)
    pa = (a_end[0] + na[0] * a_width / 2.0, a_end[1] + na[1] * a_width / 2.0)
    pb = (b_start[0] + nb[0] * b_width / 2.0, b_start[1] + nb[1] * b_width / 2.0)

    vx = pb[0] - pa[0]
    vy = pb[1] - pa[1]
    t = (vx * b[1] - vy * b[0]) / cross
    s = (vx * a[1] - vy * a[0]) / cross
    if t < -1e-6 or s > 1e-6:
        return None
    miter = (pa[0] + t * a[0], pa[1] + t * a[1])
    mid_corner = (0.5 * (a_end[0] + b_start[0]), 0.5 * (a_end[1] + b_start[1]))
    if math.hypot(miter[0] - mid_corner[0], miter[1] - mid_corner[1]) > (
        miter_limit * max(a_width, b_width)
    ):
        return None
    if math.hypot(a_end[0] - b_start[0], a_end[1] - b_start[1]) <= 1e-6:
        return [a_end, pa, miter, pb]
    return [a_end, pa, miter, pb, b_start]


def collect_wall_corner_joins(
    segments: Sequence[WallJoinSegment],
    already_mitered_pairs: set[tuple[int, int]] | None = None,
    join_tol: float = 0.5,
    miter_limit: float = 10.0,
) -> list[tuple[list[Point], float]]:
    """Collect ``(polygon_inches, opacity)`` miter fills for unmitered 2D corners.

    Handles disconnected ``wall_sets``, reversed wall orientations, closing
    corners broken by width/opacity changes, small endpoint gaps (within
    ``join_tol`` inches), and walls on different layers of the same level.
    Walls on different ``level_id`` values are never joined, and collinear
    equal-width through-walls at T/X junctions are skipped so they keep clean
    straight faces.
    """
    mitered = already_mitered_pairs or set()
    by_level: dict[str, list[WallJoinSegment]] = {}
    for seg in segments:
        if seg.width <= 0.0:
            continue
        if math.hypot(seg.end[0] - seg.start[0], seg.end[1] - seg.start[1]) <= 1e-4:
            continue
        by_level.setdefault(seg.level_id, []).append(seg)

    joins: list[tuple[list[Point], float]] = []
    for level_segs in by_level.values():
        # Cluster endpoints into junctions: (seg, pt, other_pt, u_out)
        clusters: list[tuple[Point, list[tuple[WallJoinSegment, Point, Point, Point]]]] = []
        for seg in level_segs:
            for pt, other in ((seg.start, seg.end), (seg.end, seg.start)):
                u_out = _unit(pt, other)
                if u_out is None:
                    continue
                matched = False
                for anchor, entries in clusters:
                    if math.hypot(pt[0] - anchor[0], pt[1] - anchor[1]) <= join_tol:
                        if not any(e[0].wall_id == seg.wall_id for e in entries):
                            entries.append((seg, pt, other, u_out))
                        matched = True
                        break
                if not matched:
                    clusters.append((pt, [(seg, pt, other, u_out)]))

        for _anchor, entries in clusters:
            if len(entries) < 2:
                continue
            through_indices: set[int] = set()
            for p_idx in range(len(entries)):
                seg_p, _, _, u_p = entries[p_idx]
                for q_idx in range(p_idx + 1, len(entries)):
                    seg_q, _, _, u_q = entries[q_idx]
                    dot = u_p[0] * u_q[0] + u_p[1] * u_q[1]
                    if dot < -0.995 and abs(seg_p.width - seg_q.width) < 1e-3:
                        through_indices.add(p_idx)
                        through_indices.add(q_idx)

            for i in range(len(entries)):
                if i in through_indices:
                    continue
                seg_a, pt_a, other_a, _ = entries[i]
                for j in range(i + 1, len(entries)):
                    if j in through_indices:
                        continue
                    seg_b, pt_b, other_b, _ = entries[j]
                    if seg_a.wall_id == seg_b.wall_id:
                        continue
                    pair_key = (
                        (seg_a.wall_id, seg_b.wall_id)
                        if seg_a.wall_id < seg_b.wall_id
                        else (seg_b.wall_id, seg_a.wall_id)
                    )
                    if pair_key in mitered:
                        continue
                    poly = wall_join_polygon(
                        other_a,
                        pt_a,
                        seg_a.width,
                        pt_b,
                        other_b,
                        seg_b.width,
                        miter_limit=miter_limit,
                    )
                    if poly is not None:
                        joins.append((poly, min(seg_a.opacity, seg_b.opacity)))

    return joins


def face_flush_offsets(existing_width: float, new_width: float,
                       tol: float = 0.01) -> List[Tuple[float, float, str]]:
    """Centerline offsets that align a parallel new wall with an existing wall.

    Returns ``(offset, face_side, kind)`` tuples where ``offset`` is the signed
    distance (along the existing wall's left normal) from the existing
    centerline to the new centerline, ``face_side`` is +1/-1 for the existing
    wall's left/right face being matched (0 for centerlines), and ``kind`` is:

    * ``"center"`` - both centerlines coincide;
    * ``"flush"`` - new wall overlaps/continues the existing one with one face
      coplanar;
    * ``"abut"`` - new wall sits alongside, touching face to face.
    """
    out: List[Tuple[float, float, str]] = [(0.0, 0.0, "center")]
    for side in (1.0, -1.0):
        flush = side * (existing_width - new_width) / 2.0
        if abs(flush) > tol:
            out.append((flush, side, "flush"))
        out.append((side * (existing_width + new_width) / 2.0, side, "abut"))
    return out
