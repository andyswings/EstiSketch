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


def wall_t_junction_polygon(
    stem_far: Point,
    stem_tip: Point,
    stem_width: float,
    host_start: Point,
    host_end: Point,
    host_width: float,
    join_tol: float = 0.5,
    miter_limit: float = 10.0,
) -> Optional[List[Point]]:
    """Compute a 2D fill polygon where a stem wall meets a host wall at a T-junction.

    Handles both oblique (non-orthogonal) T-junctions and face-abutted T-junctions
    stopping near the host's near face. Returns ``None`` for clean perpendicular
    centerline T-junctions (already covered by standard butt-cap strokes) or when
    the stem is near-parallel to or too far from the host wall.
    """
    u_stem = _unit(stem_far, stem_tip)
    u_host = _unit(host_start, host_end)
    if u_stem is None or u_host is None:
        return None
    cross = u_stem[0] * u_host[1] - u_stem[1] * u_host[0]
    if abs(cross) < 0.15:
        return None

    h_dx = host_end[0] - host_start[0]
    h_dy = host_end[1] - host_start[1]
    h_len_sq = h_dx * h_dx + h_dy * h_dy
    if h_len_sq <= 1e-9:
        return None

    h_nx, h_ny = -u_host[1], u_host[0]
    signed_d = (stem_tip[0] - host_start[0]) * h_nx + (stem_tip[1] - host_start[1]) * h_ny
    d_cl = abs(signed_d)
    if d_cl > host_width / 2.0 + join_tol:
        return None

    t_tip = ((stem_tip[0] - host_start[0]) * h_dx + (stem_tip[1] - host_start[1]) * h_dy) / h_len_sq
    if not (-0.08 <= t_tip <= 1.08):
        return None

    dot = abs(u_stem[0] * u_host[0] + u_stem[1] * u_host[1])
    if dot < 0.02 and d_cl <= join_tol:
        return None

    n_stem = (-u_stem[1], u_stem[0])
    hw_s = stem_width / 2.0
    s_left = (stem_tip[0] + n_stem[0] * hw_s, stem_tip[1] + n_stem[1] * hw_s)
    s_right = (stem_tip[0] - n_stem[0] * hw_s, stem_tip[1] - n_stem[1] * hw_s)

    denom = u_stem[0] * h_nx + u_stem[1] * h_ny
    if abs(denom) < 1e-6:
        return None

    max_reach = miter_limit * max(stem_width, host_width, 1.0)

    def _project_edge_to_host(s_pt: Point) -> tuple[float, Point] | None:
        dist_plane = (host_start[0] - s_pt[0]) * h_nx + (host_start[1] - s_pt[1]) * h_ny
        lam = dist_plane / denom
        if abs(lam) > max_reach:
            return None
        hx = s_pt[0] + lam * u_stem[0]
        hy = s_pt[1] + lam * u_stem[1]
        t_h = max(0.0, min(1.0, ((hx - host_start[0]) * h_dx + (hy - host_start[1]) * h_dy) / h_len_sq))
        return (lam, (host_start[0] + t_h * h_dx, host_start[1] + t_h * h_dy))

    res_l = _project_edge_to_host(s_left)
    res_r = _project_edge_to_host(s_right)
    if res_l is None or res_r is None:
        return None
    lam_l, h_left = res_l
    lam_r, h_right = res_r

    # Both side edges lie short of the host centerline -> clean quad up to centerline
    if lam_l >= -1e-4 and lam_r >= -1e-4:
        return [s_left, h_left, h_right, s_right]

    # One side edge already crossed centerline on an oblique join -> fill the acute gap triangle
    if lam_r > 1e-3:
        return [stem_tip, h_right, s_right]
    if lam_l > 1e-3:
        return [stem_tip, h_left, s_left]
    return None


def _line_line_intersect(p1: Point, d1: Point, p2: Point, d2: Point) -> Optional[Point]:
    """Return the intersection of infinite lines ``p1 + t*d1`` and ``p2 + s*d2``."""
    cross = d1[0] * d2[1] - d1[1] * d2[0]
    if abs(cross) < 1e-6:
        return None
    vx = p2[0] - p1[0]
    vy = p2[1] - p1[1]
    t = (vx * d2[1] - vy * d2[0]) / cross
    return (p1[0] + t * d1[0], p1[1] + t * d1[1])


def _cluster_wall_endpoints(
    level_segs: Sequence[WallJoinSegment],
    join_tol: float,
) -> tuple[
    list[tuple[Point, list[tuple[WallJoinSegment, Point, Point, Point, bool]]]],
    set[tuple[int, bool]],
]:
    """Cluster nearby wall endpoints on a single level into junction groups."""
    clusters: list[tuple[Point, list[tuple[WallJoinSegment, Point, Point, Point, bool]]]] = []
    for seg in level_segs:
        for is_end, (pt, other) in ((False, (seg.start, seg.end)), (True, (seg.end, seg.start))):
            u_out = _unit(pt, other)
            if u_out is None:
                continue
            matched = False
            for anchor, entries in clusters:
                if math.hypot(pt[0] - anchor[0], pt[1] - anchor[1]) <= join_tol:
                    if not any(e[0].wall_id == seg.wall_id for e in entries):
                        entries.append((seg, pt, other, u_out, is_end))
                    matched = True
                    break
            if not matched:
                clusters.append((pt, [(seg, pt, other, u_out, is_end)]))

    clustered_endpoints: set[tuple[int, bool]] = set()
    for _anchor, entries in clusters:
        if len(entries) >= 2:
            for seg, _, _, _, is_end in entries:
                clustered_endpoints.add((seg.wall_id, is_end))
    return clusters, clustered_endpoints


def collect_wall_corner_points(
    segments: Sequence[WallJoinSegment],
    join_tol: float = 0.5,
    miter_limit: float = 10.0,
) -> list[Point]:
    """Return exact inside/outside mitered wall corner coordinates in inches.

    Computes true face-line intersections for L-corners, split-endpoint T-junctions,
    multi-branch hubs, mid-wall T-junctions, and X-crossings on each building level,
    handling equal and mixed wall thicknesses as well as oblique angles.
    """
    by_level: dict[str, list[WallJoinSegment]] = {}
    for seg in segments:
        if seg.width <= 0.0:
            continue
        if math.hypot(seg.end[0] - seg.start[0], seg.end[1] - seg.start[1]) <= 1e-4:
            continue
        by_level.setdefault(seg.level_id, []).append(seg)

    raw_points: list[Point] = []
    for level_segs in by_level.values():
        clusters, clustered_endpoints = _cluster_wall_endpoints(level_segs, join_tol)

        for _anchor, entries in clusters:
            if len(entries) < 2:
                continue
            ordered = sorted(entries, key=lambda e: math.atan2(e[3][1], e[3][0]))
            n_entries = len(ordered)
            for k in range(n_entries):
                seg_a, pt_a, _, ua, _ = ordered[k]
                seg_b, pt_b, _, ub, _ = ordered[(k + 1) % n_entries]
                if seg_a.wall_id == seg_b.wall_id:
                    continue
                na = (-ua[1], ua[0])
                nb = (ub[1], -ub[0])
                pa = (pt_a[0] + na[0] * seg_a.width * 0.5, pt_a[1] + na[1] * seg_a.width * 0.5)
                pb = (pt_b[0] + nb[0] * seg_b.width * 0.5, pt_b[1] + nb[1] * seg_b.width * 0.5)
                hit = _line_line_intersect(pa, ua, pb, ub)
                if hit is None:
                    continue
                mid_x = 0.5 * (pt_a[0] + pt_b[0])
                mid_y = 0.5 * (pt_a[1] + pt_b[1])
                if math.hypot(hit[0] - mid_x, hit[1] - mid_y) <= (
                    miter_limit * max(seg_a.width, seg_b.width)
                ):
                    raw_points.append(hit)

        # Mid-wall T-junctions
        for stem in level_segs:
            for is_end, (stem_tip, stem_far) in (
                (False, (stem.start, stem.end)),
                (True, (stem.end, stem.start)),
            ):
                if (stem.wall_id, is_end) in clustered_endpoints:
                    continue
                u_stem = _unit(stem_far, stem_tip)
                if u_stem is None:
                    continue
                n_stem = (-u_stem[1], u_stem[0])
                for host in level_segs:
                    if host.wall_id == stem.wall_id:
                        continue
                    u_host = _unit(host.start, host.end)
                    if u_host is None:
                        continue
                    if abs(u_stem[0] * u_host[1] - u_stem[1] * u_host[0]) < 0.15:
                        continue
                    h_nx, h_ny = -u_host[1], u_host[0]
                    d_cl = abs(
                        (stem_tip[0] - host.start[0]) * h_nx + (stem_tip[1] - host.start[1]) * h_ny
                    )
                    if d_cl > host.width * 0.5 + join_tol:
                        continue
                    h_dx = host.end[0] - host.start[0]
                    h_dy = host.end[1] - host.start[1]
                    h_len_sq = h_dx * h_dx + h_dy * h_dy
                    if h_len_sq <= 1e-6:
                        continue
                    t_h = (
                        (stem_tip[0] - host.start[0]) * h_dx + (stem_tip[1] - host.start[1]) * h_dy
                    ) / h_len_sq
                    if not (0.01 < t_h < 0.99):
                        continue
                    far_signed = (
                        (stem_far[0] - host.start[0]) * h_nx + (stem_far[1] - host.start[1]) * h_ny
                    )
                    side_near = 1.0 if far_signed >= 0.0 else -1.0
                    hf = (
                        host.start[0] + side_near * host.width * 0.5 * h_nx,
                        host.start[1] + side_near * host.width * 0.5 * h_ny,
                    )
                    max_r = miter_limit * max(stem.width, host.width)
                    for s_side in (-1.0, 1.0):
                        sp = (
                            stem_tip[0] + s_side * stem.width * 0.5 * n_stem[0],
                            stem_tip[1] + s_side * stem.width * 0.5 * n_stem[1],
                        )
                        hit = _line_line_intersect(sp, u_stem, hf, u_host)
                        if hit is not None and math.hypot(
                            hit[0] - stem_tip[0], hit[1] - stem_tip[1]
                        ) <= max_r:
                            raw_points.append(hit)

        # Crossing straight walls (X-junctions)
        n_segs = len(level_segs)
        for i in range(n_segs):
            seg_a = level_segs[i]
            ua = _unit(seg_a.start, seg_a.end)
            if ua is None:
                continue
            adx = seg_a.end[0] - seg_a.start[0]
            ady = seg_a.end[1] - seg_a.start[1]
            na = (-ua[1], ua[0])
            for j in range(i + 1, n_segs):
                seg_b = level_segs[j]
                ub = _unit(seg_b.start, seg_b.end)
                if ub is None:
                    continue
                if abs(ua[0] * ub[1] - ua[1] * ub[0]) < 1e-6:
                    continue
                bdx = seg_b.end[0] - seg_b.start[0]
                bdy = seg_b.end[1] - seg_b.start[1]
                denom = adx * bdy - ady * bdx
                if abs(denom) <= 1e-6:
                    continue
                rx = seg_b.start[0] - seg_a.start[0]
                ry = seg_b.start[1] - seg_a.start[1]
                ta = (rx * bdy - ry * bdx) / denom
                tb = (rx * ady - ry * adx) / denom
                if not (0.01 < ta < 0.99 and 0.01 < tb < 0.99):
                    continue
                cl_x = seg_a.start[0] + ta * adx
                cl_y = seg_a.start[1] + ta * ady
                nb = (-ub[1], ub[0])
                max_r = miter_limit * max(seg_a.width, seg_b.width)
                for sa in (-1.0, 1.0):
                    pa = (
                        seg_a.start[0] + sa * seg_a.width * 0.5 * na[0],
                        seg_a.start[1] + sa * seg_a.width * 0.5 * na[1],
                    )
                    for sb in (-1.0, 1.0):
                        pb = (
                            seg_b.start[0] + sb * seg_b.width * 0.5 * nb[0],
                            seg_b.start[1] + sb * seg_b.width * 0.5 * nb[1],
                        )
                        hit = _line_line_intersect(pa, ua, pb, ub)
                        if hit is not None and math.hypot(hit[0] - cl_x, hit[1] - cl_y) <= max_r:
                            raw_points.append(hit)

    deduped: list[Point] = []
    for pt in raw_points:
        if not any(math.hypot(pt[0] - ex, pt[1] - ey) <= 1e-3 for ex, ey in deduped):
            deduped.append(pt)
    return deduped


def collect_wall_corner_joins(
    segments: Sequence[WallJoinSegment],
    already_mitered_pairs: set[tuple[int, int]] | None = None,
    join_tol: float = 0.5,
    miter_limit: float = 10.0,
) -> list[tuple[list[Point], float]]:
    """Collect ``(polygon_inches, opacity)`` miter fills for unmitered 2D corners & T-junctions.

    Handles disconnected ``wall_sets``, reversed wall orientations, closing corners
    broken by width/opacity changes, small endpoint gaps (within ``join_tol`` inches),
    mixed-thickness through-walls at T-junctions, oblique/face-abutted T-junctions,
    multi-branch hubs, and walls on different layers of the same level.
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
        clusters, clustered_endpoints = _cluster_wall_endpoints(level_segs, join_tol)

        for _anchor, entries in clusters:
            if len(entries) < 2:
                continue

            through_indices: set[int] = set()
            through_pairs: list[tuple[int, int]] = []
            for p_idx in range(len(entries)):
                _, _, _, u_p, _ = entries[p_idx]
                for q_idx in range(p_idx + 1, len(entries)):
                    _, _, _, u_q, _ = entries[q_idx]
                    dot = u_p[0] * u_q[0] + u_p[1] * u_q[1]
                    if dot < -0.995:
                        through_indices.add(p_idx)
                        through_indices.add(q_idx)
                        through_pairs.append((p_idx, q_idx))

            # If a through-wall pair exists in this cluster, treat non-through branches as T-stems
            if through_pairs:
                p_idx, q_idx = through_pairs[0]
                seg_p, _, other_p, _, _ = entries[p_idx]
                seg_q, _, other_q, _, _ = entries[q_idx]
                host_w = max(seg_p.width, seg_q.width)
                host_op = min(seg_p.opacity, seg_q.opacity)
                for k, (seg_s, pt_s, other_s, _u_s, _) in enumerate(entries):
                    if k in through_indices:
                        continue
                    poly = wall_t_junction_polygon(
                        other_s,
                        pt_s,
                        seg_s.width,
                        other_p,
                        other_q,
                        host_w,
                        join_tol=join_tol,
                        miter_limit=miter_limit,
                    )
                    if poly is not None:
                        joins.append((poly, min(seg_s.opacity, host_op)))
                continue

            non_through = list(entries)
            if len(non_through) > 2:
                non_through.sort(key=lambda e: math.atan2(e[3][1], e[3][0]))

            pair_count = len(non_through) if len(non_through) > 2 else 1
            for k in range(pair_count):
                seg_a, pt_a, other_a, _ua, _ = non_through[k]
                seg_b, pt_b, other_b, _ub, _ = non_through[(k + 1) % len(non_through)]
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

        # Mid-wall T-junctions for free endpoints meeting an interior host wall segment
        for stem in level_segs:
            for is_end, (stem_tip, stem_far) in (
                (False, (stem.start, stem.end)),
                (True, (stem.end, stem.start)),
            ):
                if (stem.wall_id, is_end) in clustered_endpoints:
                    continue
                for host in level_segs:
                    if host.wall_id == stem.wall_id:
                        continue
                    hx0, hy0 = host.start
                    hdx, hdy = host.end[0] - hx0, host.end[1] - hy0
                    h_len_sq = hdx * hdx + hdy * hdy
                    if h_len_sq <= 1e-6:
                        continue
                    t = ((stem_tip[0] - hx0) * hdx + (stem_tip[1] - hy0) * hdy) / h_len_sq
                    if not (0.01 < t < 0.99):
                        continue
                    poly = wall_t_junction_polygon(
                        stem_far,
                        stem_tip,
                        stem.width,
                        host.start,
                        host.end,
                        host.width,
                        join_tol=join_tol,
                        miter_limit=miter_limit,
                    )
                    if poly is not None:
                        joins.append((poly, min(stem.opacity, host.opacity)))
                        break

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
