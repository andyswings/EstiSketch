"""Pure-Python 3D architectural geometry solvers shared by SceneIR and Blender HB5.

All input project entities use EstiSketch 2D Y-down inches unless functions
explicitly specify meters (``*_m``) or centered Y-up coordinates.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Callable, Sequence

from ..geometry.arc_wall import arc_wall_params, normalize_signed_angle
from ..geometry.beams import beam_effective_endpoints, beam_world_corners, point_in_beam
from ..geometry.ceilings import (
    compute_vaulted_ceiling_facets_3d,
    effective_dropped_height,
    normalize_ceiling_type,
)
from ..geometry.room_holes import (
    clip_polygon_convex,
    is_convex_polygon,
    polygon_area,
    triangulate_polygon,
)
from ..geometry.shed_roof import polygon_edge_outward_normals
from .parsed import (
    INCH_TO_M,
    Line2D,
    ParsedBeam,
    ParsedColumn,
    ParsedFixture,
    ParsedLevel,
    ParsedProject,
    ParsedRoof,
    ParsedRoofEdge,
    ParsedRoom,
    ParsedStair,
    ParsedWall,
    Point2D,
    Point3D,
    RgbColor,
    RoomHoleCutout,
    SolvedGableInfill,
    SolvedRoofFacet,
    SolvedRoofGeometry,
    SolvedWallExtension,
)


def compute_plan_center(project: ParsedProject) -> Point2D:
    """Return the bounding-box center ``(cx, cy)`` in inches across walls and rooms."""
    xs: list[float] = []
    ys: list[float] = []
    for w in project.walls:
        xs.extend((w.start[0], w.end[0]))
        ys.extend((w.start[1], w.end[1]))
    for r in project.rooms:
        for x, y in r.points:
            xs.append(x)
            ys.append(y)
    if not xs:
        for col in getattr(project, "columns", ()):
            xs.append(col.x)
            ys.append(col.y)
        for beam in getattr(project, "beams", ()):
            xs.extend((beam.start[0], beam.end[0]))
            ys.extend((beam.start[1], beam.end[1]))
        for rail in getattr(project, "railings", ()):
            xs.extend((rail.start[0], rail.end[0]))
            ys.extend((rail.start[1], rail.end[1]))
    if not xs:
        return (0.0, 0.0)
    return ((min(xs) + max(xs)) / 2.0, (min(ys) + max(ys)) / 2.0)


def inches_to_blender_xy(
    x_in: float, y_in: float, cx: float, cy: float
) -> Point2D:
    """Convert EstiSketch 2D Y-down inches to centered Y-up meters."""
    return ((x_in - cx) * INCH_TO_M, -(y_in - cy) * INCH_TO_M)


def tessellate_curved_wall_points(
    start: Point2D,
    end: Point2D,
    arc_center: Point2D | None,
    arc_radius: float | None,
    max_seg_deg: float = 12.0,
) -> list[Point2D]:
    """Return polyline vertices along a curved wall arc in inches (or ``[start, end]``)."""
    if arc_center is None or arc_radius is None or arc_radius <= 1e-6:
        return [start, end]

    cx, cy = arc_center
    a0 = math.atan2(start[1] - cy, start[0] - cx)
    a1 = math.atan2(end[1] - cy, end[0] - cx)
    delta = normalize_signed_angle(a1 - a0)
    if abs(delta) < 1e-4:
        return [start, end]

    steps = max(2, math.ceil(math.degrees(abs(delta)) / max_seg_deg))
    pts = [start]
    for i in range(1, steps):
        t = i / steps
        ang = a0 + delta * t
        pts.append((cx + arc_radius * math.cos(ang), cy + arc_radius * math.sin(ang)))
    pts.append(end)
    return pts


def compute_opening_local_x(ratio: float, wall_len_m: float, width_m: float) -> float:
    """Compute clamped local X start offset in meters along a wall for an opening."""
    if wall_len_m <= 0.0:
        return 0.0
    max_x = max(0.0, wall_len_m - max(0.0, width_m))
    raw_x = ratio * wall_len_m - width_m / 2.0
    return max(0.0, min(raw_x, max_x))


@dataclass
class WallOpeningCut:
    """Local span along a single wall segment overlapped by a door or window (meters)."""

    wall: ParsedWall
    x_start_m: float
    x_end_m: float
    same_direction: bool
    min_height_m: float
    is_parallel_offset: bool = False


@dataclass
class OpeningChainPlacement:
    """Opening placement across a straight chain of collinear connected walls (meters)."""

    x_local_m: float
    width_m: float
    min_height_m: float
    cuts: list[WallOpeningCut]


def collinear_parsed_wall_chain(
    host_pw: ParsedWall,
    all_walls: list[ParsedWall],
    join_tol_in: float = 0.5,
    line_tol_in: float = 0.5,
) -> list[ParsedWall]:
    """Return ``host_pw`` plus all straight same-level walls connected collinearly."""
    hx = host_pw.end[0] - host_pw.start[0]
    hy = host_pw.end[1] - host_pw.start[1]
    host_len = math.hypot(hx, hy)
    if host_pw.is_curved or host_pw.symbolic or host_len <= 1e-6:
        return [host_pw]

    ux, uy = hx / host_len, hy / host_len
    ox, oy = host_pw.start

    def _on_line(w: ParsedWall) -> bool:
        for px, py in (w.start, w.end):
            if abs((px - ox) * uy - (py - oy) * ux) > line_tol_in:
                return False
        return True

    def _close(a: Point2D, b: Point2D) -> bool:
        return math.hypot(a[0] - b[0], a[1] - b[1]) <= join_tol_in

    def _is_candidate(w: ParsedWall) -> bool:
        if w is host_pw or w.symbolic or w.is_curved or w.level_id != host_pw.level_id:
            return False
        if math.hypot(w.end[0] - w.start[0], w.end[1] - w.start[1]) <= 1e-6:
            return False
        return _on_line(w)

    candidates = [w for w in all_walls if _is_candidate(w)]

    chain = [host_pw]
    grew = True
    while grew:
        grew = False
        for cand in list(candidates):
            if any(
                _close(m_pt, c_pt)
                for member in chain
                for m_pt in (member.start, member.end)
                for c_pt in (cand.start, cand.end)
            ):
                chain.append(cand)
                candidates.remove(cand)
                grew = True
    return chain


def find_parallel_overlapping_wall_cuts(
    host_pw: ParsedWall,
    open_start_in: float,
    open_end_in: float,
    all_walls: list[ParsedWall],
    exclude_wall_ids: set[int] | None = None,
    lateral_tol_in: float = 1.0,
    cos_tol: float = 0.99,
) -> list[WallOpeningCut]:
    """Return cuts for parallel same-level walls whose thickness strips touch/overlap the host."""
    hx = host_pw.end[0] - host_pw.start[0]
    hy = host_pw.end[1] - host_pw.start[1]
    host_len_in = math.hypot(hx, hy)
    if host_len_in <= 1e-6 or host_pw.is_curved or host_pw.symbolic:
        return []

    ux, uy = hx / host_len_in, hy / host_len_in
    # 2D Y-down counterpart to 3D Y-up left normal n = (-d.y, d.x): wall occupies [0, width].
    anx, any_ = uy, -ux
    ox, oy = host_pw.start
    host_w = max(0.0, float(host_pw.width))
    excluded = exclude_wall_ids or set()

    cuts: list[WallOpeningCut] = []
    for w in all_walls:
        if id(w) in excluded or w is host_pw or w.symbolic or w.is_curved:
            continue
        if w.level_id != host_pw.level_id:
            continue
        bx = w.end[0] - w.start[0]
        by = w.end[1] - w.start[1]
        w_len_in = math.hypot(bx, by)
        if w_len_in <= 1e-6:
            continue
        bux, buy = bx / w_len_in, by / w_len_in
        if abs(ux * bux + uy * buy) < cos_tol:
            continue

        ps = (w.start[0] - ox) * ux + (w.start[1] - oy) * uy
        pe = (w.end[0] - ox) * ux + (w.end[1] - oy) * uy
        ov_lo = max(open_start_in, min(ps, pe))
        ov_hi = min(open_end_in, max(ps, pe))
        if ov_hi - ov_lo <= 1e-3:
            continue

        bnx, bny = buy, -bux
        n_start = (w.start[0] - ox) * anx + (w.start[1] - oy) * any_
        n_end = (w.end[0] - ox) * anx + (w.end[1] - oy) * any_
        n_mid = 0.5 * (n_start + n_end)
        n_other = n_mid + (bnx * anx + bny * any_) * max(0.0, float(w.width))
        nb_lo = min(n_mid, n_other)
        nb_hi = max(n_mid, n_other)
        gap = max(nb_lo - host_w, -nb_hi, 0.0)
        if gap > lateral_tol_in:
            continue

        same_dir = pe >= ps
        if same_dir:
            wx0_in = ov_lo - ps
            wx1_in = ov_hi - ps
        else:
            wx0_in = ps - ov_hi
            wx1_in = ps - ov_lo
        wx0_in = max(0.0, min(w_len_in, wx0_in))
        wx1_in = max(0.0, min(w_len_in, wx1_in))
        if wx1_in - wx0_in <= 1e-3:
            continue

        t0 = wx0_in / w_len_in
        t1 = wx1_in / w_len_in
        h0 = w.height + (w.height_at_end - w.height) * t0
        h1 = w.height + (w.height_at_end - w.height) * t1
        cuts.append(
            WallOpeningCut(
                wall=w,
                x_start_m=wx0_in * INCH_TO_M,
                x_end_m=wx1_in * INCH_TO_M,
                same_direction=same_dir,
                min_height_m=min(h0, h1) * INCH_TO_M,
                is_parallel_offset=True,
            )
        )
    return cuts


def resolve_opening_chain_placement(
    host_pw: ParsedWall,
    ratio: float,
    opening_width_in: float,
    all_walls: list[ParsedWall],
) -> OpeningChainPlacement:
    """Resolve placement and per-wall cuts for an opening that may straddle split walls."""
    hx = host_pw.end[0] - host_pw.start[0]
    hy = host_pw.end[1] - host_pw.start[1]
    host_len_in = math.hypot(hx, hy)
    if host_len_in <= 1e-6:
        return OpeningChainPlacement(
            x_local_m=0.0,
            width_m=max(0.1, opening_width_in * INCH_TO_M),
            min_height_m=min(host_pw.height, host_pw.height_at_end) * INCH_TO_M,
            cuts=[],
        )

    ux, uy = hx / host_len_in, hy / host_len_in
    ox, oy = host_pw.start

    def _proj(pt: Point2D) -> float:
        return (pt[0] - ox) * ux + (pt[1] - oy) * uy

    chain = collinear_parsed_wall_chain(host_pw, all_walls)
    projected: list[tuple[ParsedWall, float, float, float, float]] = []
    for w in chain:
        ps = _proj(w.start)
        pe = _proj(w.end)
        projected.append((w, ps, pe, min(ps, pe), max(ps, pe)))

    chain_lo = min(item[3] for item in projected)
    chain_hi = max(item[4] for item in projected)
    chain_len_in = max(0.0, chain_hi - chain_lo)

    width_m = max(0.1, min(opening_width_in * INCH_TO_M, chain_len_in * INCH_TO_M))
    eff_width_in = width_m / INCH_TO_M
    raw_start_in = ratio * host_len_in - eff_width_in / 2.0
    max_start_in = max(chain_lo, chain_hi - eff_width_in)
    open_start_in = max(chain_lo, min(raw_start_in, max_start_in))
    open_end_in = open_start_in + eff_width_in

    cuts: list[WallOpeningCut] = []
    for w, ps, pe, s_lo, s_hi in projected:
        ov_lo = max(open_start_in, s_lo)
        ov_hi = min(open_end_in, s_hi)
        if ov_hi - ov_lo <= 1e-3:
            continue
        w_len_in = abs(pe - ps)
        if w_len_in <= 1e-6:
            continue
        same_dir = pe >= ps
        if same_dir:
            wx0_in = ov_lo - ps
            wx1_in = ov_hi - ps
        else:
            wx0_in = ps - ov_hi
            wx1_in = ps - ov_lo
        wx0_in = max(0.0, min(w_len_in, wx0_in))
        wx1_in = max(0.0, min(w_len_in, wx1_in))
        t0 = wx0_in / w_len_in
        t1 = wx1_in / w_len_in
        h0 = w.height + (w.height_at_end - w.height) * t0
        h1 = w.height + (w.height_at_end - w.height) * t1
        cuts.append(
            WallOpeningCut(
                wall=w,
                x_start_m=wx0_in * INCH_TO_M,
                x_end_m=wx1_in * INCH_TO_M,
                same_direction=same_dir,
                min_height_m=min(h0, h1) * INCH_TO_M,
            )
        )

    min_height_m = (
        min(c.min_height_m for c in cuts)
        if cuts
        else min(host_pw.height, host_pw.height_at_end) * INCH_TO_M
    )
    cuts.extend(
        find_parallel_overlapping_wall_cuts(
            host_pw,
            open_start_in,
            open_end_in,
            all_walls,
            exclude_wall_ids={id(w) for w in chain},
        )
    )
    return OpeningChainPlacement(
        x_local_m=open_start_in * INCH_TO_M,
        width_m=width_m,
        min_height_m=min_height_m,
        cuts=cuts,
    )


@dataclass
class StripSegment:
    """2D oriented strip segment (meters) with offsets along its left normal."""

    p0: Point2D
    p1: Point2D
    y0: float
    y1: float


def _intersect_2d_lines(
    p: Point2D,
    dp: Point2D,
    q: Point2D,
    dq: Point2D,
) -> Point2D | None:
    """Return intersection of lines ``p + t*dp`` and ``q + u*dq``, or ``None`` if parallel."""
    det = dp[0] * dq[1] - dp[1] * dq[0]
    if abs(det) < 1e-5:
        return None
    dx = q[0] - p[0]
    dy = q[1] - p[1]
    t = (dx * dq[1] - dy * dq[0]) / det
    return (p[0] + t * dp[0], p[1] + t * dp[1])


def _is_duplicate_seg(
    p0: Point2D,
    p1: Point2D,
    q0: Point2D,
    q1: Point2D,
    tol: float,
) -> bool:
    """True when two segments share both endpoints in either order within ``tol``."""
    same = math.hypot(p0[0] - q0[0], p0[1] - q0[1]) <= tol
    same_end = math.hypot(p1[0] - q1[0], p1[1] - q1[1]) <= tol
    if same and same_end:
        return True
    swap = math.hypot(p0[0] - q1[0], p0[1] - q1[1]) <= tol
    swap_end = math.hypot(p1[0] - q0[0], p1[1] - q0[1]) <= tol
    return swap and swap_end


def compute_mitered_strip_polygons(
    segments: list[StripSegment],
    join_tol_m: float = 0.015,
    miter_limit: float = 4.0,
) -> list[list[Point2D]]:
    """Compute mitered 2D quad polygons for connected 2D strips (footers, rim bands).

    Args:
        segments: List of ``StripSegment`` in meters.
        join_tol_m: Endpoint matching tolerance in meters.
        miter_limit: Maximum corner extension as a multiple of strip offset width.

    Returns:
        List of 4-vertex polygons ``[s0, e0, e1, s1]`` parallel to ``segments``
        (or ``[]`` for degenerate zero-length segments).
    """
    meta: list[tuple[Point2D, Point2D] | None] = []
    for seg in segments:
        dx = seg.p1[0] - seg.p0[0]
        dy = seg.p1[1] - seg.p0[1]
        length = math.hypot(dx, dy)
        if length < 1e-4:
            meta.append(None)
        else:
            d = (dx / length, dy / length)
            n = (-d[1], d[0])
            meta.append((d, n))

    def _pt_close(a: Point2D, b: Point2D) -> bool:
        return math.hypot(a[0] - b[0], a[1] - b[1]) <= join_tol_m

    def _miter_endpoint(
        idx: int,
        pt: Point2D,
        is_start: bool,
        cur_0: Point2D,
        cur_1: Point2D,
    ) -> tuple[Point2D, Point2D]:
        seg = segments[idx]
        m_idx = meta[idx]
        if m_idx is None:
            return (cur_0, cur_1)
        d, n = m_idx
        non_collinear: list[int] = []
        for j, other in enumerate(segments):
            m_other = meta[j]
            if j == idx or m_other is None:
                continue
            if _is_duplicate_seg(seg.p0, seg.p1, other.p0, other.p1, join_tol_m):
                continue
            if not (_pt_close(other.p0, pt) or _pt_close(other.p1, pt)):
                continue
            od, _ = m_other
            cross = d[0] * od[1] - d[1] * od[0]
            if abs(cross) < 1e-3:
                return (cur_0, cur_1)
            non_collinear.append(j)

        unique_nbs: list[int] = []
        for j in non_collinear:
            oj = segments[j]
            if not any(
                _is_duplicate_seg(
                    oj.p0, oj.p1, segments[k].p0, segments[k].p1, join_tol_m
                )
                for k in unique_nbs
            ):
                unique_nbs.append(j)

        if len(unique_nbs) != 1:
            return (cur_0, cur_1)

        nb_idx = unique_nbs[0]
        other = segments[nb_idx]
        m_nb = meta[nb_idx]
        if m_nb is None:
            return (cur_0, cur_1)
        od, on = m_nb
        same_flow = _pt_close(other.p1, pt) if is_start else _pt_close(other.p0, pt)
        other_y0, other_y1 = (other.y0, other.y1) if same_flow else (other.y1, other.y0)

        max_off = max(abs(seg.y0), abs(seg.y1), abs(other.y0), abs(other.y1), 0.1)
        max_dist = miter_limit * max_off

        ix0 = _intersect_2d_lines(
            (pt[0] + n[0] * seg.y0, pt[1] + n[1] * seg.y0),
            d,
            (pt[0] + on[0] * other_y0, pt[1] + on[1] * other_y0),
            od,
        )
        ix1 = _intersect_2d_lines(
            (pt[0] + n[0] * seg.y1, pt[1] + n[1] * seg.y1),
            d,
            (pt[0] + on[0] * other_y1, pt[1] + on[1] * other_y1),
            od,
        )
        ok0 = ix0 is not None and math.hypot(ix0[0] - pt[0], ix0[1] - pt[1]) <= max_dist
        ok1 = ix1 is not None and math.hypot(ix1[0] - pt[0], ix1[1] - pt[1]) <= max_dist
        out_0 = ix0 if (ix0 is not None and ok0) else cur_0
        out_1 = ix1 if (ix1 is not None and ok1) else cur_1
        return (out_0, out_1)

    result: list[list[Point2D]] = []
    for idx, seg in enumerate(segments):
        m = meta[idx]
        if m is None:
            result.append([])
            continue
        d, n = m
        sq_s0 = (seg.p0[0] + n[0] * seg.y0, seg.p0[1] + n[1] * seg.y0)
        sq_s1 = (seg.p0[0] + n[0] * seg.y1, seg.p0[1] + n[1] * seg.y1)
        sq_e0 = (seg.p1[0] + n[0] * seg.y0, seg.p1[1] + n[1] * seg.y0)
        sq_e1 = (seg.p1[0] + n[0] * seg.y1, seg.p1[1] + n[1] * seg.y1)

        s0, s1 = _miter_endpoint(idx, seg.p0, True, sq_s0, sq_s1)
        e0, e1 = _miter_endpoint(idx, seg.p1, False, sq_e0, sq_e1)

        dot0 = (e0[0] - s0[0]) * d[0] + (e0[1] - s0[1]) * d[1]
        dot1 = (e1[0] - s1[0]) * d[0] + (e1[1] - s1[1]) * d[1]
        if dot0 <= 1e-5 or dot1 <= 1e-5:
            result.append([sq_s0, sq_e0, sq_e1, sq_s1])
        else:
            result.append([s0, e0, e1, s1])
    return result


def _flip_parsed_wall(pw: ParsedWall, project: ParsedProject) -> None:
    """Reverse a wall's direction while preserving finishes, footers, and openings."""
    pw.start, pw.end = pw.end, pw.start
    pw.height, pw.height_at_end = pw.height_at_end, pw.height
    pw.left_finish, pw.right_finish = pw.right_finish, pw.left_finish
    pw.left_color, pw.right_color = pw.right_color, pw.left_color
    pw.left_baseboard, pw.right_baseboard = pw.right_baseboard, pw.left_baseboard
    pw.left_crown, pw.right_crown = pw.right_crown, pw.left_crown
    pw.left_chair_rail, pw.right_chair_rail = pw.right_chair_rail, pw.left_chair_rail
    pw.left_tile_pattern, pw.right_tile_pattern = pw.right_tile_pattern, pw.left_tile_pattern
    pw.left_tile_zone, pw.right_tile_zone = pw.right_tile_zone, pw.left_tile_zone
    pw.left_tile_scale, pw.right_tile_scale = pw.right_tile_scale, pw.left_tile_scale
    pw.left_tile_color, pw.right_tile_color = pw.right_tile_color, pw.left_tile_color
    pw.footer_left_offset, pw.footer_right_offset = (
        pw.footer_right_offset,
        pw.footer_left_offset,
    )
    key = (pw.set_index, pw.wall_index)
    for pd in project.doors:
        if (pd.set_index, pd.wall_index) == key:
            pd.ratio = 1.0 - pd.ratio
            if pd.orientation == "inswing":
                pd.orientation = "outswing"
            elif pd.orientation == "outswing":
                pd.orientation = "inswing"
            if pd.swing == "left":
                pd.swing = "right"
            elif pd.swing == "right":
                pd.swing = "left"
    for pw_win in project.windows:
        if (pw_win.set_index, pw_win.wall_index) == key:
            pw_win.ratio = 1.0 - pw_win.ratio


def orient_interior_wall_chains(
    project: ParsedProject, join_tol_in: float = 0.5
) -> int:
    """Orient connected interior wall L-/Z-chains head-to-tail for HB5 mitering.

    Only flips straight, non-symbolic interior walls at clean 2-wall non-collinear
    corners (skipping T-junctions and exterior walls). Returns the count of flipped walls.
    """
    walls_by_level: dict[str, list[ParsedWall]] = {}
    for pw in project.walls:
        if pw.exterior_wall or pw.symbolic or pw.is_curved:
            continue
        if math.hypot(pw.end[0] - pw.start[0], pw.end[1] - pw.start[1]) <= 1e-4:
            continue
        walls_by_level.setdefault(pw.level_id, []).append(pw)

    flipped = 0
    for lvl_walls in walls_by_level.values():
        clusters: list[Point2D] = []
        wall_clusters: list[tuple[int, int]] = []

        def _cluster_id(pt: Point2D) -> int:
            for cid, cpt in enumerate(clusters):
                if math.hypot(pt[0] - cpt[0], pt[1] - cpt[1]) <= join_tol_in:
                    return cid
            clusters.append(pt)
            return len(clusters) - 1

        at_cluster: dict[int, list[int]] = {}
        for idx, pw in enumerate(lvl_walls):
            c_s = _cluster_id(pw.start)
            c_e = _cluster_id(pw.end)
            wall_clusters.append((c_s, c_e))
            at_cluster.setdefault(c_s, []).append(idx)
            if c_e != c_s:
                at_cluster.setdefault(c_e, []).append(idx)

        adj: dict[int, list[tuple[int, int]]] = {i: [] for i in range(len(lvl_walls))}
        for cid, members in at_cluster.items():
            if len(members) != 2:
                continue
            ia, ib = members[0], members[1]
            wa, wb = lvl_walls[ia], lvl_walls[ib]
            dax, day = wa.end[0] - wa.start[0], wa.end[1] - wa.start[1]
            dbx, dby = wb.end[0] - wb.start[0], wb.end[1] - wb.start[1]
            la, lb = math.hypot(dax, day), math.hypot(dbx, dby)
            if la <= 1e-4 or lb <= 1e-4:
                continue
            cross = (dax * dby - day * dbx) / (la * lb)
            if abs(cross) <= 1e-3:
                continue
            adj[ia].append((cid, ib))
            adj[ib].append((cid, ia))

        visited: set[int] = set()

        def _walk_from(start_idx: int) -> None:
            nonlocal flipped
            nbs = adj[start_idx]
            if not nbs:
                visited.add(start_idx)
                return
            first_cid = nbs[0][0]
            w0 = lvl_walls[start_idx]
            c_s, c_e = wall_clusters[start_idx]
            if len(nbs) == 1 and c_s == first_cid and c_e != first_cid:
                _flip_parsed_wall(w0, project)
                wall_clusters[start_idx] = (c_e, c_s)
                flipped += 1

            curr = start_idx
            visited.add(curr)
            while True:
                curr_end_cid = wall_clusters[curr][1]
                next_idx: int | None = None
                for cid, nb in adj[curr]:
                    if cid == curr_end_cid and nb not in visited:
                        next_idx = nb
                        break
                if next_idx is None:
                    break
                wn = lvl_walls[next_idx]
                nc_s, nc_e = wall_clusters[next_idx]
                if nc_e == curr_end_cid and nc_s != curr_end_cid:
                    _flip_parsed_wall(wn, project)
                    wall_clusters[next_idx] = (nc_e, nc_s)
                    flipped += 1
                visited.add(next_idx)
                curr = next_idx

        for idx in range(len(lvl_walls)):
            if idx not in visited and len(adj[idx]) == 1:
                _walk_from(idx)
        for idx in range(len(lvl_walls)):
            if idx not in visited and len(adj[idx]) >= 1:
                _walk_from(idx)

    return flipped


def solve_hb5_miter_angles(
    a_rot: float,
    a_thick: float,
    b_rot: float,
    b_thick: float,
    max_shear_ratio: float = 8.0,
) -> tuple[float, float]:
    """Solve HB5 ``(Right Angle on A, Left Angle on B)`` in radians at a corner."""
    turn = b_rot - a_rot
    while turn > math.pi:
        turn -= 2.0 * math.pi
    while turn <= -math.pi:
        turn += 2.0 * math.pi
    if abs(turn) < 1e-6:
        return (0.0, 0.0)

    ca, sa = math.cos(a_rot), math.sin(a_rot)
    cb, sb = math.cos(b_rot), math.sin(b_rot)
    nax, nay = -sa, ca
    nbx, nby = -sb, cb

    det = ca * (-sb) - (-cb) * sa
    if abs(det) < 1e-9:
        return (-turn / 2.0, turn / 2.0)

    rhs_x = b_thick * nbx - a_thick * nax
    rhs_y = b_thick * nby - a_thick * nay
    shear_a = (rhs_x * (-sb) - (-cb) * rhs_y) / det
    shear_b = (ca * rhs_y - rhs_x * sa) / det

    if abs(shear_a) > max_shear_ratio * a_thick or abs(shear_b) > max_shear_ratio * b_thick:
        return (-turn / 2.0, turn / 2.0)

    right_a = math.atan2(shear_a, a_thick) if a_thick else 0.0
    left_b = math.atan2(shear_b, b_thick) if b_thick else 0.0
    return (right_a, left_b)


def _solve_t_junction_bevel_angle(
    d_stem: Point2D,
    d_host: Point2D,
    max_shear_ratio: float = 4.0,
) -> float:
    """Return stem end-cap miter angle (radians) to lie flush along ``d_host``."""
    cross = d_stem[0] * d_host[1] - d_stem[1] * d_host[0]
    if abs(cross) < 0.25:
        return 0.0
    dot = d_stem[0] * d_host[0] + d_stem[1] * d_host[1]
    if abs(dot) < 1e-3:
        return 0.0
    tan_val = max(-max_shear_ratio, min(max_shear_ratio, dot / cross))
    return math.atan(tan_val)


def compute_level_wall_miters(
    wall_entries: list[tuple[str, Point2D, Point2D, float, bool]],
    join_tol_m: float = 0.015,
) -> dict[str, tuple[float, float]]:
    """Compute ``{key: (left_angle_rad, right_angle_rad)}`` for walls on one level."""
    left_angles: dict[str, float] = {item[0]: 0.0 for item in wall_entries}
    right_angles: dict[str, float] = {item[0]: 0.0 for item in wall_entries}

    dirs: list[tuple[float, float, float] | None] = []
    for _, p0, p1, _, _ in wall_entries:
        dx, dy = p1[0] - p0[0], p1[1] - p0[1]
        length = math.hypot(dx, dy)
        if length < 1e-4:
            dirs.append(None)
        else:
            dirs.append((dx / length, dy / length, math.atan2(dy, dx)))

    def _pt_close(a: Point2D, b: Point2D) -> bool:
        return math.hypot(a[0] - b[0], a[1] - b[1]) <= join_tol_m

    def _has_collinear_at(idx: int, pt: Point2D) -> bool:
        d_i = dirs[idx]
        if d_i is None:
            return False
        _, p0_i, p1_i, _, _ = wall_entries[idx]
        for j, (_, p0_j, p1_j, _, _) in enumerate(wall_entries):
            d_j = dirs[j]
            if j == idx or d_j is None:
                continue
            if _is_duplicate_seg(p0_i, p1_i, p0_j, p1_j, join_tol_m):
                continue
            if not (_pt_close(p0_j, pt) or _pt_close(p1_j, pt)):
                continue
            cross = d_i[0] * d_j[1] - d_i[1] * d_j[0]
            if abs(cross) < 1e-3:
                return True
        return False

    # Pass 1: Standard end -> start corners (single non-collinear continuation)
    for i, (key_a, p0_a, p1_a, thick_a, ext_a) in enumerate(wall_entries):
        d_a = dirs[i]
        if d_a is None or _has_collinear_at(i, p1_a):
            continue

        cands: list[tuple[int, str, float, float, bool]] = []
        for j, (key_b, p0_b, p1_b, thick_b, ext_b) in enumerate(wall_entries):
            d_b = dirs[j]
            if j == i or d_b is None:
                continue
            if _is_duplicate_seg(p0_a, p1_a, p0_b, p1_b, join_tol_m):
                continue
            if not _pt_close(p0_b, p1_a):
                continue
            cross = d_a[0] * d_b[1] - d_a[1] * d_b[0]
            if abs(cross) < 1e-3 or _has_collinear_at(j, p0_b):
                continue
            cands.append((j, key_b, thick_b, d_b[2], ext_b))

        same_kind = [c for c in cands if c[4] == ext_a]
        if same_kind:
            cands = same_kind
        if len(cands) == 1:
            _, key_b, thick_b, rot_b, _ = cands[0]
            ra, lb = solve_hb5_miter_angles(d_a[2], thick_a, rot_b, thick_b)
            right_angles[key_a] = ra
            left_angles[key_b] = lb

    # Pass 2: 3-way split-vertex T-junctions, mid-wall T-junctions, and 3-way mixed hubs
    for i, (key_s, p0_s, p1_s, _thick_s, _ext_s) in enumerate(wall_entries):
        d_s = dirs[i]
        if d_s is None:
            continue
        stem_dir = (d_s[0], d_s[1])
        for is_end, pt in ((False, p0_s), (True, p1_s)):
            angles_map = right_angles if is_end else left_angles
            if abs(angles_map[key_s]) > 1e-6 or _has_collinear_at(i, pt):
                continue

            best_host_dir: Point2D | None = None
            best_score = float("inf")
            # 2a. Collinear through-wall passing through pt
            for j, (_, p0_j, p1_j, _, _) in enumerate(wall_entries):
                d_j = dirs[j]
                if j == i or d_j is None:
                    continue
                if _is_duplicate_seg(p0_s, p1_s, p0_j, p1_j, join_tol_m):
                    continue
                if (_pt_close(p0_j, pt) or _pt_close(p1_j, pt)) and _has_collinear_at(j, pt):
                    cross = abs(stem_dir[0] * d_j[1] - stem_dir[1] * d_j[0])
                    if cross >= 0.25:
                        best_host_dir = (d_j[0], d_j[1])
                        best_score = 0.0
                        break

            # 2b. Mid-wall T-junction landing inside another wall's span
            if best_host_dir is None:
                for j, (_, p0_j, p1_j, thick_j, _) in enumerate(wall_entries):
                    d_j = dirs[j]
                    if j == i or d_j is None:
                        continue
                    dx_j, dy_j = p1_j[0] - p0_j[0], p1_j[1] - p0_j[1]
                    len_sq = dx_j * dx_j + dy_j * dy_j
                    if len_sq <= 1e-6:
                        continue
                    t_proj = ((pt[0] - p0_j[0]) * dx_j + (pt[1] - p0_j[1]) * dy_j) / len_sq
                    if not (0.02 < t_proj < 0.98):
                        continue
                    px = p0_j[0] + t_proj * dx_j
                    py = p0_j[1] + t_proj * dy_j
                    dist_m = math.hypot(pt[0] - px, pt[1] - py)
                    if dist_m <= join_tol_m + thick_j and dist_m < best_score:
                        cross = abs(stem_dir[0] * d_j[1] - stem_dir[1] * d_j[0])
                        if cross >= 0.25:
                            best_score = dist_m
                            best_host_dir = (d_j[0], d_j[1])

            # 2c. 3-way mixed corner or oblique reversed endpoint pair at pt
            if best_host_dir is None:
                for j, (_, p0_j, p1_j, _, _) in enumerate(wall_entries):
                    d_j = dirs[j]
                    if j == i or d_j is None:
                        continue
                    if _is_duplicate_seg(p0_s, p1_s, p0_j, p1_j, join_tol_m):
                        continue
                    if not (_pt_close(p0_j, pt) or _pt_close(p1_j, pt)):
                        continue
                    cross = abs(stem_dir[0] * d_j[1] - stem_dir[1] * d_j[0])
                    if cross >= 0.25:
                        dist_ep = min(
                            math.hypot(pt[0] - p0_j[0], pt[1] - p0_j[1]),
                            math.hypot(pt[0] - p1_j[0], pt[1] - p1_j[1]),
                        )
                        if dist_ep < best_score:
                            best_score = dist_ep
                            best_host_dir = (d_j[0], d_j[1])

            if best_host_dir is not None:
                bevel = _solve_t_junction_bevel_angle(stem_dir, best_host_dir)
                if abs(bevel) > 1e-6:
                    angles_map[key_s] = bevel

    return {k: (left_angles[k], right_angles[k]) for k in left_angles}


def compute_sun_rotation_euler(north_angle_deg: float) -> Point3D:
    """Return sun ``rotation_euler`` in radians adjusted clockwise by ``north_angle_deg``."""
    return (math.radians(48.0), math.radians(15.0), math.radians(-35.0 - north_angle_deg))


def compute_window_sill_height_m(
    win_height_m: float,
    wall_min_h_m: float,
    head_height_m: float = 80.0 * INCH_TO_M,
) -> float:
    """Compute window sill height in meters aligned cleanly to an ~80\" head."""
    max_sill = max(0.0, wall_min_h_m - win_height_m - 0.05)
    target_head = min(head_height_m, max(win_height_m + 0.05, wall_min_h_m - 0.10))
    return max(0.0, min(target_head - win_height_m, max_sill))


def compute_baseboard_spans(
    wall_len_m: float,
    door_intervals: list[tuple[float, float]],
    min_span_m: float = 0.03,
) -> list[tuple[float, float]]:
    """Return uninterrupted ``(start_m, end_m)`` baseboard spans in meters along a wall."""
    if wall_len_m < min_span_m:
        return []
    cleaned: list[tuple[float, float]] = []
    for x0, x1 in door_intervals:
        a = max(0.0, min(x0, x1))
        b = min(wall_len_m, max(x0, x1))
        if b - a > 1e-4:
            cleaned.append((a, b))
    cleaned.sort()

    spans: list[tuple[float, float]] = []
    cursor = 0.0
    for a, b in cleaned:
        if a - cursor >= min_span_m:
            spans.append((cursor, a))
        cursor = max(cursor, b)
    if wall_len_m - cursor >= min_span_m:
        spans.append((cursor, wall_len_m))
    return spans


def resolve_curved_wall_segment(
    seg_lengths: list[float], ratio: float
) -> tuple[int, float]:
    """Map an opening ratio ``[0, 1]`` along a multi-segment wall to ``(seg_idx, ratio)``."""
    if not seg_lengths:
        return (0, 0.5)
    total = sum(seg_lengths)
    if total <= 1e-6:
        return (0, 0.5)
    clamped = max(0.0, min(1.0, ratio))
    target = clamped * total
    acc = 0.0
    for idx, slen in enumerate(seg_lengths):
        if target <= acc + slen + 1e-9 or idx == len(seg_lengths) - 1:
            local_r = (target - acc) / slen if slen > 1e-6 else 0.5
            return (idx, max(0.0, min(1.0, local_r)))
        acc += slen
    return (len(seg_lengths) - 1, 0.5)


@dataclass
class _EavePlaneDef:
    start: Point2D
    end: Point2D
    inward_normal: Point2D
    slope: float
    pitch_rise: float
    z_plate: float  # inches

    def elevation_at(self, x: float, y: float) -> float:
        dx = x - self.start[0]
        dy = y - self.start[1]
        proj = dx * self.inward_normal[0] + dy * self.inward_normal[1]
        return self.z_plate + self.slope * proj


def _pt_in_poly_2d(px: float, py: float, poly: list[Point2D]) -> bool:
    if len(poly) < 3:
        return False
    inside = False
    n = len(poly)
    for i in range(n):
        x1, y1 = poly[i]
        x2, y2 = poly[(i + 1) % n]
        if ((y1 > py) != (y2 > py)) and (px < (x2 - x1) * (py - y1) / (y2 - y1 + 1e-18) + x1):
            inside = not inside
    return inside


def _dist_pt_to_seg_2d(p: Point2D, a: Point2D, b: Point2D) -> tuple[float, float]:
    """Return ``(distance, clamped_t)`` from point ``p`` to segment ``a -> b``."""
    dx = b[0] - a[0]
    dy = b[1] - a[1]
    l2 = dx * dx + dy * dy
    if l2 <= 1e-12:
        return (math.hypot(p[0] - a[0], p[1] - a[1]), 0.0)
    t = max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / l2))
    proj = (a[0] + t * dx, a[1] + t * dy)
    return (math.hypot(p[0] - proj[0], p[1] - proj[1]), t)


def _line_intersect_2d(
    p1: Point2D,
    p2: Point2D,
    p3: Point2D,
    p4: Point2D,
) -> tuple[float, float, float, float] | None:
    """Return ``(ix, iy, t, u)`` for lines ``p1->p2`` and ``p3->p4``, or ``None``."""
    x1, y1 = p1
    x2, y2 = p2
    x3, y3 = p3
    x4, y4 = p4
    denom = (x1 - x2) * (y3 - y4) - (y1 - y2) * (x3 - x4)
    if abs(denom) < 1e-9:
        return None
    t = ((x1 - x3) * (y3 - y4) - (y1 - y3) * (x3 - x4)) / denom
    u = ((x1 - x3) * (y1 - y2) - (y1 - y3) * (x1 - x2)) / denom
    return (x1 + t * (x2 - x1), y1 + t * (y2 - y1), t, u)


def _clean_polygon_pts(pts: list[Point2D], tol: float = 0.25) -> list[Point2D]:
    cleaned: list[Point2D] = []
    for pt in pts:
        if not cleaned or math.hypot(pt[0] - cleaned[-1][0], pt[1] - cleaned[-1][1]) > tol:
            cleaned.append((float(pt[0]), float(pt[1])))
    if len(cleaned) >= 2:
        gap = math.hypot(cleaned[0][0] - cleaned[-1][0], cleaned[0][1] - cleaned[-1][1])
        if gap <= tol:
            cleaned.pop()
    return cleaned


def _order_walls_polygon(walls: list[ParsedWall]) -> list[Point2D]:
    """Order bound perimeter walls into a closed 2D loop of vertices (inches)."""
    if len(walls) < 3:
        return []
    segs = [(w.start, w.end) for w in walls]
    ordered = [segs[0]]
    rem = list(segs[1:])
    while rem:
        cur_end = ordered[-1][1]
        matched_idx = -1
        flip = False
        best_d = 2.0
        for idx, (s, e) in enumerate(rem):
            ds = math.hypot(s[0] - cur_end[0], s[1] - cur_end[1])
            de = math.hypot(e[0] - cur_end[0], e[1] - cur_end[1])
            if ds < best_d:
                best_d = ds
                matched_idx = idx
                flip = False
            if de < best_d:
                best_d = de
                matched_idx = idx
                flip = True
        if matched_idx < 0:
            break
        s, e = rem.pop(matched_idx)
        ordered.append((e, s) if flip else (s, e))
    if len(ordered) != len(segs):
        return []
    end_gap = math.hypot(
        ordered[-1][1][0] - ordered[0][0][0],
        ordered[-1][1][1] - ordered[0][0][1],
    )
    if end_gap > 2.0:
        return []
    return _clean_polygon_pts([s for s, _ in ordered])


def _polygon_signed_area_2d(pts: list[Point2D]) -> float:
    n = len(pts)
    if n < 3:
        return 0.0
    return 0.5 * sum(
        pts[i][0] * pts[(i + 1) % n][1] - pts[(i + 1) % n][0] * pts[i][1]
        for i in range(n)
    )


def _extract_planar_faces(
    outline: list[Point2D],
    interior_lines: list[Line2D],
    snap_tol: float = 0.75,
) -> tuple[list[Point2D], list[list[int]]]:
    """Decompose an outline polygon + interior roof lines into minimal 2D faces."""
    outline_clean = _clean_polygon_pts(outline, tol=0.25)
    if len(outline_clean) < 3:
        return [], []
    if not interior_lines:
        return outline_clean, [list(range(len(outline_clean)))]

    raw_segs: list[Line2D] = [
        (outline_clean[i], outline_clean[(i + 1) % len(outline_clean)])
        for i in range(len(outline_clean))
    ]
    for s, e in interior_lines:
        if math.hypot(e[0] - s[0], e[1] - s[1]) > 0.5:
            raw_segs.append((s, e))

    cand_pts: list[Point2D] = []
    for s, e in raw_segs:
        cand_pts.append(s)
        cand_pts.append(e)
    for i in range(len(raw_segs)):
        for j in range(i + 1, len(raw_segs)):
            res = _line_intersect_2d(
                raw_segs[i][0], raw_segs[i][1], raw_segs[j][0], raw_segs[j][1]
            )
            if res is not None:
                ix, iy, t, u = res
                if -0.02 <= t <= 1.02 and -0.02 <= u <= 1.02:
                    cand_pts.append((ix, iy))

    verts: list[Point2D] = []

    def _get_vid(pt: Point2D) -> int:
        best_i = -1
        best_d = snap_tol
        for vi, v in enumerate(verts):
            d = math.hypot(pt[0] - v[0], pt[1] - v[1])
            if d <= best_d:
                best_d = d
                best_i = vi
        if best_i >= 0:
            return best_i
        verts.append((float(pt[0]), float(pt[1])))
        return len(verts) - 1

    for pt in cand_pts:
        _get_vid(pt)

    edges_set: set[tuple[int, int]] = set()
    for s, e in raw_segs:
        dx = e[0] - s[0]
        dy = e[1] - s[1]
        seg_len = math.hypot(dx, dy)
        if seg_len <= 1e-4:
            continue
        ux, uy = dx / seg_len, dy / seg_len
        on_seg: list[tuple[float, int]] = []
        for vi, v in enumerate(verts):
            proj = (v[0] - s[0]) * ux + (v[1] - s[1]) * uy
            if -snap_tol <= proj <= seg_len + snap_tol:
                perp = abs((v[0] - s[0]) * (-uy) + (v[1] - s[1]) * ux)
                if perp <= snap_tol:
                    on_seg.append((proj, vi))
        on_seg.sort(key=lambda item: item[0])
        ordered_vids: list[int] = []
        for _, vi in on_seg:
            if not ordered_vids or ordered_vids[-1] != vi:
                ordered_vids.append(vi)
        for k in range(len(ordered_vids) - 1):
            u_id, v_id = ordered_vids[k], ordered_vids[k + 1]
            if u_id != v_id:
                edge = (u_id, v_id) if u_id < v_id else (v_id, u_id)
                edges_set.add(edge)

    if not edges_set:
        return outline_clean, [list(range(len(outline_clean)))]

    adj: dict[int, list[int]] = {}
    for u_id, v_id in edges_set:
        adj.setdefault(u_id, []).append(v_id)
        adj.setdefault(v_id, []).append(u_id)
    for u_id, nbrs in adj.items():
        ux, uy = verts[u_id]
        nbrs.sort(key=lambda vid: math.atan2(verts[vid][1] - uy, verts[vid][0] - ux))

    used_dir: set[tuple[int, int]] = set()
    cycles: list[tuple[float, list[int]]] = []
    max_steps = len(verts) * 2 + 4
    for u_id, v_id in list(edges_set):
        for start_dir in ((u_id, v_id), (v_id, u_id)):
            if start_dir in used_dir:
                continue
            cur_u, cur_v = start_dir
            face_vids = [cur_u]
            steps = 0
            closed = False
            while steps < max_steps:
                used_dir.add((cur_u, cur_v))
                nbrs = adj.get(cur_v, [])
                if len(nbrs) < 2:
                    break
                pos = nbrs.index(cur_u)
                nxt = nbrs[(pos - 1) % len(nbrs)]
                cur_u, cur_v = cur_v, nxt
                if (cur_u, cur_v) == start_dir:
                    closed = True
                    break
                face_vids.append(cur_u)
                steps += 1
            if closed and len(face_vids) >= 3:
                area = _polygon_signed_area_2d([verts[i] for i in face_vids])
                if abs(area) > 10.0:
                    cycles.append((area, face_vids))

    interior_faces = [f for area, f in cycles if area > 0.0]
    if not interior_faces and cycles:
        cycles.sort(key=lambda item: abs(item[0]))
        interior_faces = [f for _, f in cycles[:-1]] or [cycles[0][1]]

    return verts, interior_faces


def solve_roof_3d(roof: ParsedRoof, project: ParsedProject) -> SolvedRoofGeometry:
    """Reconstruct watertight 3D roof facets and gable-end wall infills in inches."""
    level_by_id = {lvl.id: lvl for lvl in project.levels}
    wall_by_id = {w.identifier: w for w in project.walls if not w.symbolic}

    def _wall_plate_z(w: ParsedWall) -> float:
        lvl = level_by_id.get(w.level_id, project.levels[0])
        return lvl.elevation + min(w.height, w.height_at_end)

    def _wall_top_max_z(w: ParsedWall) -> float:
        lvl = level_by_id.get(w.level_id, project.levels[0])
        return lvl.elevation + max(w.height, w.height_at_end)

    bound_walls: list[ParsedWall] = [
        wall_by_id[e.wall_identifier]
        for e in roof.edges
        if e.wall_identifier in wall_by_id
    ]
    eave_edges = [e for e in roof.edges if e.edge_type == "eave"]

    roof_lvl = level_by_id.get(roof.level_id, project.levels[0])
    if roof.eave_height is not None:
        default_z_plate = roof_lvl.elevation + roof.eave_height
    elif bound_walls:
        default_z_plate = _wall_plate_z(bound_walls[0])
        for edge in eave_edges:
            if edge.wall_identifier in wall_by_id:
                default_z_plate = _wall_plate_z(wall_by_id[edge.wall_identifier])
                break
    else:
        default_z_plate = roof_lvl.elevation + roof_lvl.height

    outline = _clean_polygon_pts(roof.outline_points, tol=0.25)
    bearing_poly = _clean_polygon_pts(roof.footprint_points, tol=0.25)
    if len(outline) < 3 and bound_walls:
        xs = [c for w in bound_walls for c in (w.start[0], w.end[0])]
        ys = [c for w in bound_walls for c in (w.start[1], w.end[1])]
        oh = roof.overhang
        outline = [
            (min(xs) - oh, min(ys) - oh),
            (max(xs) + oh, min(ys) - oh),
            (max(xs) + oh, max(ys) + oh),
            (min(xs) - oh, max(ys) + oh),
        ]
    elif len(outline) < 3 and len(bearing_poly) >= 3:
        outline = list(bearing_poly)

    wall_poly = _order_walls_polygon(bound_walls)
    if len(wall_poly) >= 3:
        test_poly = wall_poly
        test_step = 6.0
    elif len(bearing_poly) >= 3:
        test_poly = bearing_poly
        test_step = 6.0
    else:
        test_poly = outline
        test_step = max(6.0, roof.overhang + 12.0)
    poly_cx = sum(p[0] for p in outline) / len(outline) if outline else 0.0
    poly_cy = sum(p[1] for p in outline) / len(outline) if outline else 0.0

    raw_eave_segs: list[Line2D] = list(roof.eave_lines)
    if not raw_eave_segs:
        if len(bearing_poly) >= 3:
            bn = len(bearing_poly)
            for e_idx, edge in enumerate(roof.edges):
                if edge.edge_type == "eave" and e_idx < bn:
                    raw_eave_segs.append((bearing_poly[e_idx], bearing_poly[(e_idx + 1) % bn]))
        else:
            for edge in eave_edges:
                if edge.wall_identifier in wall_by_id:
                    w = wall_by_id[edge.wall_identifier]
                    raw_eave_segs.append((w.start, w.end))

    eave_defs: list[_EavePlaneDef] = []
    pitch_run = roof.pitch_run or 12.0
    for s, e in raw_eave_segs:
        dx = e[0] - s[0]
        dy = e[1] - s[1]
        seg_len = math.hypot(dx, dy)
        if seg_len <= 1e-4:
            continue
        mx, my = (s[0] + e[0]) / 2.0, (s[1] + e[1]) / 2.0
        ux, uy = dx / seg_len, dy / seg_len

        matched_edge: ParsedRoofEdge | None = None
        matched_wall: ParsedWall | None = None
        best_score = 1e9
        for e_idx, edge in enumerate(roof.edges):
            if edge.edge_type != "eave":
                continue
            w = wall_by_id.get(edge.wall_identifier) if edge.wall_identifier else None
            if w is not None:
                if w.is_curved and w.arc_center is not None and w.arc_radius is not None:
                    d_mid = abs(
                        math.hypot(mx - w.arc_center[0], my - w.arc_center[1]) - w.arc_radius
                    )
                else:
                    wmx = (w.start[0] + w.end[0]) / 2.0
                    wmy = (w.start[1] + w.end[1]) / 2.0
                    d_mid = math.hypot(mx - wmx, my - wmy)
                if d_mid < best_score and d_mid <= max(24.0, w.width + roof.overhang):
                    best_score = d_mid
                    matched_edge = edge
                    matched_wall = w
            elif len(bearing_poly) >= 3 and e_idx < len(bearing_poly):
                ba = bearing_poly[e_idx]
                bb = bearing_poly[(e_idx + 1) % len(bearing_poly)]
                bdx, bdy = bb[0] - ba[0], bb[1] - ba[1]
                blen = math.hypot(bdx, bdy)
                if blen <= 1e-4:
                    continue
                bux, buy = bdx / blen, bdy / blen
                if abs(ux * bux + uy * buy) < 0.96:
                    continue
                perp = abs((mx - ba[0]) * (-buy) + (my - ba[1]) * bux)
                edge_oh = edge.overhang if edge.overhang is not None else roof.overhang
                if perp < best_score and perp <= max(24.0, float(edge_oh) + 12.0):
                    best_score = perp
                    matched_edge = edge
                    matched_wall = None

        p_rise = (
            matched_edge.pitch_rise
            if (matched_edge and matched_edge.pitch_rise is not None)
            else roof.pitch_rise
        )
        slope = p_rise / pitch_run
        z_plate = (
            default_z_plate
            if roof.eave_height is not None
            else (_wall_plate_z(matched_wall) if matched_wall is not None else default_z_plate)
        )

        n1 = (-uy, ux)
        n2 = (uy, -ux)
        in1 = _pt_in_poly_2d(mx + test_step * n1[0], my + test_step * n1[1], test_poly)
        in2 = _pt_in_poly_2d(mx + test_step * n2[0], my + test_step * n2[1], test_poly)
        if in1 and not in2:
            n_in = n1
        elif in2 and not in1:
            n_in = n2
        else:
            dot1 = (poly_cx - mx) * n1[0] + (poly_cy - my) * n1[1]
            n_in = n1 if dot1 >= 0.0 else n2

        eave_defs.append(
            _EavePlaneDef(
                start=s,
                end=e,
                inward_normal=n_in,
                slope=slope,
                pitch_rise=p_rise,
                z_plate=z_plate,
            )
        )

    interior_lines: list[Line2D] = (
        list(roof.ridge_lines) + list(roof.hip_lines) + list(roof.valley_lines)
    )

    synthesized_ridges: list[Line2D] = []
    if not interior_lines and len(eave_defs) == 2 and len(outline) >= 3:
        ep0, ep1 = eave_defs[0], eave_defs[1]
        a0 = ep0.slope * ep0.inward_normal[0]
        b0 = ep0.slope * ep0.inward_normal[1]
        d0 = ep0.z_plate - (a0 * ep0.start[0] + b0 * ep0.start[1])
        a1 = ep1.slope * ep1.inward_normal[0]
        b1 = ep1.slope * ep1.inward_normal[1]
        d1 = ep1.z_plate - (a1 * ep1.start[0] + b1 * ep1.start[1])
        da, db, dc = a0 - a1, b0 - b1, d0 - d1
        norm2 = da * da + db * db
        if norm2 > 1e-12:
            p0_r = (-dc * da / norm2, -dc * db / norm2)
            p1_r = (p0_r[0] - db, p0_r[1] + da)
            hits: list[tuple[float, Point2D]] = []
            for k in range(len(outline)):
                oa = outline[k]
                ob = outline[(k + 1) % len(outline)]
                res = _line_intersect_2d(p0_r, p1_r, oa, ob)
                if res is not None:
                    ix, iy, t, u = res
                    if -1e-4 <= u <= 1.0 + 1e-4:
                        hits.append((t, (ix, iy)))
            hits.sort(key=lambda item: item[0])
            uniq_hits: list[Point2D] = []
            for _, pt in hits:
                if not uniq_hits:
                    uniq_hits.append(pt)
                elif math.hypot(pt[0] - uniq_hits[-1][0], pt[1] - uniq_hits[-1][1]) > 0.5:
                    uniq_hits.append(pt)
            if len(uniq_hits) >= 2:
                seg = (uniq_hits[0], uniq_hits[-1])
                interior_lines.append(seg)
                synthesized_ridges.append(seg)

    verts_2d, face_indices = _extract_planar_faces(outline, interior_lines)
    if not verts_2d or not face_indices:
        return SolvedRoofGeometry(
            roof_id=roof.identifier, level_id=roof.level_id, material=roof.material
        )

    face_eave: list[_EavePlaneDef | None] = []
    for f_vids in face_indices:
        fcx = sum(verts_2d[vi][0] for vi in f_vids) / len(f_vids)
        fcy = sum(verts_2d[vi][1] for vi in f_vids) / len(f_vids)
        best_eave: _EavePlaneDef | None = None
        best_score = -1e9
        for ep in eave_defs:
            edx = ep.end[0] - ep.start[0]
            edy = ep.end[1] - ep.start[1]
            elen = math.hypot(edx, edy)
            if elen <= 1e-4:
                continue
            eux, euy = edx / elen, edy / elen
            emx, emy = (ep.start[0] + ep.end[0]) / 2.0, (ep.start[1] + ep.end[1]) / 2.0
            rx, ry = fcx - ep.start[0], fcy - ep.start[1]
            inward_d = rx * ep.inward_normal[0] + ry * ep.inward_normal[1]

            edge_bonus = 0.0
            for k in range(len(f_vids)):
                va = verts_2d[f_vids[k]]
                vb = verts_2d[f_vids[(k + 1) % len(f_vids)]]
                fdx, fdy = vb[0] - va[0], vb[1] - va[1]
                flen = math.hypot(fdx, fdy)
                if flen <= 1e-4:
                    continue
                if abs((fdx / flen) * eux + (fdy / flen) * euy) > 0.98:
                    dist_e, _ = _dist_pt_to_seg_2d((emx, emy), va, vb)
                    if dist_e <= roof.overhang + 16.0:
                        edge_bonus = max(edge_bonus, 1000.0 - dist_e)

            inward_score = 100.0 - inward_d if inward_d >= -2.0 else -500.0 + inward_d
            score = edge_bonus + inward_score
            if score > best_score:
                best_score = score
                best_eave = ep
        face_eave.append(best_eave)

    vert_zs: dict[int, float] = {}
    for f_idx, f_vids in enumerate(face_indices):
        ep = face_eave[f_idx]
        for vi in f_vids:
            vx, vy = verts_2d[vi]
            z = ep.elevation_at(vx, vy) if ep is not None else default_z_plate
            if vi not in vert_zs or z > vert_zs[vi]:
                vert_zs[vi] = z

    facets: list[SolvedRoofFacet] = []
    for f_idx, f_vids in enumerate(face_indices):
        ep = face_eave[f_idx]
        p_rise = ep.pitch_rise if ep is not None else roof.pitch_rise
        v3d = [(verts_2d[vi][0], verts_2d[vi][1], vert_zs[vi]) for vi in f_vids]
        facets.append(SolvedRoofFacet(vertices_3d=v3d, pitch_rise=p_rise))

    gable_infills: list[SolvedGableInfill] = []
    ridge_candidates = list(roof.ridge_lines) + synthesized_ridges
    bearing_normals = (
        polygon_edge_outward_normals(bearing_poly) if len(bearing_poly) >= 3 else []
    )

    def _default_exterior_finish() -> str:
        counts: dict[str, int] = {}
        for pw_cand in project.walls:
            if not pw_cand.symbolic and pw_cand.exterior_wall and pw_cand.exterior_finish:
                counts[pw_cand.exterior_finish] = counts.get(pw_cand.exterior_finish, 0) + 1
        if counts:
            return max(counts, key=lambda k: counts[k])
        return "siding"

    default_ext_finish: str | None = None
    for edge_idx, edge in enumerate(roof.edges):
        if edge.edge_type != "gable":
            continue

        pw = wall_by_id.get(edge.wall_identifier) if edge.wall_identifier else None
        is_poly_gable = False
        poly_wall_id = ""
        thickness = 5.5
        level_id_inf = roof.level_id
        left_finish = ""
        right_finish = ""
        left_color: RgbColor | None = None
        right_color: RgbColor | None = None
        ext_finish = "siding"

        if pw is not None:
            if abs(pw.height - pw.height_at_end) > 2.0:
                continue
            z_base = _wall_top_max_z(pw)
            a = pw.start
            b = pw.end
            thickness = pw.width
            level_id_inf = pw.level_id
            poly_wall_id = pw.identifier
            left_finish = pw.left_finish
            right_finish = pw.right_finish
            left_color = pw.left_color
            right_color = pw.right_color
            ext_finish = pw.exterior_finish
        elif len(bearing_poly) >= 3 and edge_idx < len(bearing_poly):
            is_poly_gable = True
            bn = len(bearing_poly)
            a = bearing_poly[edge_idx]
            b = bearing_poly[(edge_idx + 1) % bn]
            out_nx, out_ny = bearing_normals[edge_idx]
            # Orient p_start -> p_end so mesher +n normal points inward.
            edx0, edy0 = b[0] - a[0], b[1] - a[1]
            elen0 = math.hypot(edx0, edy0)
            if elen0 <= 1.0:
                continue
            in_nx, in_ny = -out_nx, -out_ny
            mesher_nx, mesher_ny = edy0 / elen0, -edx0 / elen0
            if mesher_nx * in_nx + mesher_ny * in_ny < 0.0:
                a, b = b, a
            z_base = default_z_plate
            poly_wall_id = f"{roof.identifier}_gable_{edge_idx}"
            if default_ext_finish is None:
                default_ext_finish = _default_exterior_finish()
            ext_finish = default_ext_finish

            # Match an underlying aligned wall on the same level to inherit finish/thickness.
            e_ux, e_uy = (b[0] - a[0]) / elen0, (b[1] - a[1]) / elen0
            best_wall_score: tuple[int, int, float, float] | None = None
            for cand_w in project.walls:
                if cand_w.symbolic or cand_w.is_curved:
                    continue
                cand_lvl = cand_w.level_id or roof_lvl.id
                if cand_lvl != roof_lvl.id:
                    continue
                cdx = cand_w.end[0] - cand_w.start[0]
                cdy = cand_w.end[1] - cand_w.start[1]
                clen = math.hypot(cdx, cdy)
                if clen <= 1.0:
                    continue
                if abs((cdx / clen) * e_ux + (cdy / clen) * e_uy) < 0.96:
                    continue
                perp = abs((cand_w.start[0] - a[0]) * (-e_uy) + (cand_w.start[1] - a[1]) * e_ux)
                if perp > max(cand_w.width, 6.0) + 4.0:
                    continue
                p0 = (cand_w.start[0] - a[0]) * e_ux + (cand_w.start[1] - a[1]) * e_uy
                p1 = (cand_w.end[0] - a[0]) * e_ux + (cand_w.end[1] - a[1]) * e_uy
                ov = min(elen0, max(p0, p1)) - max(0.0, min(p0, p1))
                if ov >= min(12.0, 0.35 * elen0):
                    score = (
                        1 if cand_w.exterior_wall else 0,
                        1 if perp <= 0.5 * cand_w.width + 2.0 else 0,
                        ov,
                        -perp,
                    )
                    if best_wall_score is None or score > best_wall_score:
                        best_wall_score = score
                        pw = cand_w
            if pw is not None:
                if abs(pw.height - pw.height_at_end) > 2.0 and _wall_top_max_z(pw) > z_base + 4.0:
                    continue
                # Project polygon edge onto the matched wall's centerline and match direction
                # so centered [-T/2, +T/2] gable extrusion aligns flush and keeps left/right finishes.
                pw_dx = pw.end[0] - pw.start[0]
                pw_dy = pw.end[1] - pw.start[1]
                pw_len = math.hypot(pw_dx, pw_dy)
                if pw_len > 1.0:
                    pw_ux, pw_uy = pw_dx / pw_len, pw_dy / pw_len
                    ta = (a[0] - pw.start[0]) * pw_ux + (a[1] - pw.start[1]) * pw_uy
                    tb = (b[0] - pw.start[0]) * pw_ux + (b[1] - pw.start[1]) * pw_uy
                    a = (pw.start[0] + ta * pw_ux, pw.start[1] + ta * pw_uy)
                    b = (pw.start[0] + tb * pw_ux, pw.start[1] + tb * pw_uy)
                    if tb < ta:
                        a, b = b, a
                if abs(_wall_top_max_z(pw) - z_base) <= 2.0:
                    z_base = _wall_top_max_z(pw)
                thickness = pw.width
                level_id_inf = pw.level_id
                poly_wall_id = pw.identifier
                left_finish = pw.left_finish
                right_finish = pw.right_finish
                left_color = pw.left_color
                right_color = pw.right_color
                ext_finish = pw.exterior_finish or ext_finish
            else:
                matched_beam = None
                best_beam_score: tuple[float, float] | None = None
                for bm in project.beams:
                    bm_lvl = bm.level_id or roof_lvl.id
                    if bm_lvl != roof_lvl.id:
                        continue
                    bdx = bm.end[0] - bm.start[0]
                    bdy = bm.end[1] - bm.start[1]
                    blen = math.hypot(bdx, bdy)
                    if blen <= 1.0:
                        continue
                    if abs((bdx / blen) * e_ux + (bdy / blen) * e_uy) < 0.96:
                        continue
                    perp = abs((bm.start[0] - a[0]) * (-e_uy) + (bm.start[1] - a[1]) * e_ux)
                    if perp > max(bm.width, 6.0) + 2.0:
                        continue
                    p0 = (bm.start[0] - a[0]) * e_ux + (bm.start[1] - a[1]) * e_uy
                    p1 = (bm.end[0] - a[0]) * e_ux + (bm.end[1] - a[1]) * e_uy
                    ov = min(elen0, max(p0, p1)) - max(0.0, min(p0, p1))
                    if ov >= min(12.0, 0.35 * elen0):
                        b_score = (ov, -perp)
                        if best_beam_score is None or b_score > best_beam_score:
                            best_beam_score = b_score
                            matched_beam = bm
                if matched_beam is not None:
                    bdx = matched_beam.end[0] - matched_beam.start[0]
                    bdy = matched_beam.end[1] - matched_beam.start[1]
                    blen = math.hypot(bdx, bdy)
                    if blen > 1.0:
                        bux, buy = bdx / blen, bdy / blen
                        ta = (a[0] - matched_beam.start[0]) * bux + (a[1] - matched_beam.start[1]) * buy
                        tb = (b[0] - matched_beam.start[0]) * bux + (b[1] - matched_beam.start[1]) * buy
                        a = (matched_beam.start[0] + ta * bux, matched_beam.start[1] + ta * buy)
                        b = (matched_beam.start[0] + tb * bux, matched_beam.start[1] + tb * buy)
                        if tb < ta:
                            a, b = b, a
                    thickness = matched_beam.width
                else:
                    # No aligned wall or beam: shift inward by half thickness so the outer
                    # face of the centered infill sits flush with the polygon bearing edge.
                    half_t = 0.5 * thickness
                    a = (a[0] + half_t * in_nx, a[1] + half_t * in_ny)
                    b = (b[0] + half_t * in_nx, b[1] + half_t * in_ny)
        else:
            continue

        w_dx = b[0] - a[0]
        w_dy = b[1] - a[1]
        w_len = math.hypot(w_dx, w_dy)
        if w_len <= 1.0:
            continue
        w_ux, w_uy = w_dx / w_len, w_dy / w_len

        covered_by_upper = False
        for ow in project.walls:
            if ow.symbolic or (pw is not None and ow.identifier == pw.identifier):
                continue
            o_base = level_by_id.get(ow.level_id, project.levels[0]).elevation
            o_top = _wall_top_max_z(ow)
            if o_base > z_base + 14.0 or o_top <= z_base + 12.0:
                continue
            odx = ow.end[0] - ow.start[0]
            ody = ow.end[1] - ow.start[1]
            olen = math.hypot(odx, ody)
            if olen <= 1.0:
                continue
            if abs((odx / olen) * w_ux + (ody / olen) * w_uy) < 0.98:
                continue
            ow_w = pw.width if pw is not None else thickness
            perp = abs((ow.start[0] - a[0]) * (-w_uy) + (ow.start[1] - a[1]) * w_ux)
            if perp > max(ow_w, ow.width) + 2.0:
                continue
            p0 = (ow.start[0] - a[0]) * w_ux + (ow.start[1] - a[1]) * w_uy
            p1 = (ow.end[0] - a[0]) * w_ux + (ow.end[1] - a[1]) * w_uy
            overlap = min(w_len, max(p0, p1)) - max(0.0, min(p0, p1))
            if overlap >= 0.5 * w_len:
                covered_by_upper = True
                break
        if covered_by_upper:
            continue

        if is_poly_gable and roof.roof_type == "shed" and eave_defs:
            za = max(ep.elevation_at(a[0], a[1]) for ep in eave_defs)
            zb = max(ep.elevation_at(b[0], b[1]) for ep in eave_defs)
            if max(za, zb) > z_base + 2.0:
                _append_vertical_trapezoid_infills(
                    gable_infills,
                    p_start=a,
                    p_end=b,
                    z0_bot=z_base,
                    z1_bot=z_base,
                    z0_top=max(z_base, za),
                    z1_top=max(z_base, zb),
                    thickness=thickness,
                    level_id=level_id_inf,
                    wall_id=poly_wall_id,
                    exterior_finish=ext_finish,
                    color=left_color or right_color,
                    left_finish=left_finish,
                    right_finish=right_finish,
                    left_color=left_color,
                    right_color=right_color,
                )
            continue

        p_peak: Point2D | None = None
        if roof.roof_type == "shed" and eave_defs:
            za = max(ep.elevation_at(a[0], a[1]) for ep in eave_defs)
            zb = max(ep.elevation_at(b[0], b[1]) for ep in eave_defs)
            p_peak = a if za >= zb else b
            z_peak = max(za, zb)
        else:
            for r_s, r_e in ridge_candidates:
                res = _line_intersect_2d(a, b, r_s, r_e)
                if res is None:
                    continue
                ix, iy, t_wall, u_ridge = res
                if 0.05 < t_wall < 0.95 and -0.05 <= u_ridge <= 1.05:
                    p_peak = (ix, iy)
                    break
            if p_peak is None:
                p_peak = ((a[0] + b[0]) / 2.0, (a[1] + b[1]) / 2.0)

            z_peak = z_base
            for facet in facets:
                fverts = facet.vertices_3d
                for k in range(len(fverts)):
                    v0 = fverts[k]
                    v1 = fverts[(k + 1) % len(fverts)]
                    dist, t_seg = _dist_pt_to_seg_2d(p_peak, (v0[0], v0[1]), (v1[0], v1[1]))
                    if dist <= 1.5:
                        z_eval = v0[2] + t_seg * (v1[2] - v0[2])
                        if z_eval > z_peak:
                            z_peak = z_eval
            if z_peak <= z_base + 0.5 and eave_defs:
                z_peak = max(ep.elevation_at(p_peak[0], p_peak[1]) for ep in eave_defs)

        if z_peak > z_base + 2.0:
            gable_infills.append(
                SolvedGableInfill(
                    p_start=a,
                    p_end=b,
                    p_peak=p_peak,
                    z_base=z_base,
                    z_peak=z_peak,
                    thickness=thickness,
                    level_id=level_id_inf,
                    wall_id=poly_wall_id,
                    left_finish=left_finish,
                    right_finish=right_finish,
                    left_color=left_color,
                    right_color=right_color,
                    exterior_finish=ext_finish,
                )
            )

    if roof.roof_type == "shed" and eave_defs:
        gable_infills.extend(
            _collect_shed_flat_ceiling_infills(
                roof=roof,
                project=project,
                level_by_id=level_by_id,
                roof_lvl=roof_lvl,
                outline=outline,
                eave_defs=eave_defs,
                existing_infills=gable_infills,
                wall_top_max_z=_wall_top_max_z,
            )
        )

    return SolvedRoofGeometry(
        roof_id=roof.identifier,
        level_id=roof.level_id,
        material=roof.material,
        facets=facets,
        gable_infills=gable_infills,
    )


def _find_shed_rooms(
    roof: ParsedRoof,
    project: ParsedProject,
    roof_lvl: ParsedLevel,
    outline: list[Point2D],
) -> list[ParsedRoom]:
    """Return rooms covered by a shed roof (matching ``source_room_id`` or centroid inside outline)."""
    if roof.source_room_id:
        for room in project.rooms:
            if room.identifier == roof.source_room_id:
                return [room]
        return []
    if len(outline) < 3:
        return []
    matches: list[ParsedRoom] = []
    for room in project.rooms:
        r_lvl_id = room.level_id or roof_lvl.id
        if r_lvl_id != roof_lvl.id:
            continue
        pts_chk = _clean_polygon_pts(list(room.points), tol=0.25)
        if len(pts_chk) < 3:
            continue
        rcx = sum(p[0] for p in pts_chk) / len(pts_chk)
        rcy = sum(p[1] for p in pts_chk) / len(pts_chk)
        if _pt_in_poly_2d(rcx, rcy, outline):
            matches.append(room)
    return matches


def _find_shed_room(
    roof: ParsedRoof,
    project: ParsedProject,
    roof_lvl: ParsedLevel,
    outline: list[Point2D],
) -> ParsedRoom | None:
    """Return the primary room associated with ``roof``, or ``None``."""
    rooms = _find_shed_rooms(roof, project, roof_lvl, outline)
    return rooms[0] if rooms else None


def _append_vertical_trapezoid_infills(
    infills: list[SolvedGableInfill],
    *,
    p_start: Point2D,
    p_end: Point2D,
    z0_bot: float,
    z1_bot: float,
    z0_top: float,
    z1_top: float,
    thickness: float,
    level_id: str,
    wall_id: str,
    exterior_finish: str,
    color: RgbColor | None = None,
    left_finish: str = "",
    right_finish: str = "",
    left_color: RgbColor | None = None,
    right_color: RgbColor | None = None,
) -> None:
    """Append 1 or 2 gable infills covering a vertical trapezoid or triangle (inches).

    ``p_start -> p_end`` must already be oriented so the mesher ``+n`` normal extrudes
    inward. Bottom elevations are ``(z0_bot, z1_bot)`` and top elevations are
    ``(z0_top, z1_top)`` in inches.
    """
    h0 = z0_top - z0_bot
    h1 = z1_top - z1_bot
    if max(h0, h1) <= 0.25:
        return
    sloped_bot = abs(z1_bot - z0_bot) > 1e-4
    z_end_bot = z1_bot if sloped_bot else None
    if not left_finish and not right_finish:
        eff_left_color = color
        eff_right_color = color
    else:
        eff_left_color = left_color
        eff_right_color = right_color

    if h0 <= 0.25:
        infills.append(
            SolvedGableInfill(
                p_start=p_start,
                p_end=p_end,
                p_peak=p_end,
                z_base=z0_bot,
                z_end=z_end_bot,
                z_peak=z1_top,
                thickness=thickness,
                level_id=level_id,
                wall_id=wall_id,
                left_finish=left_finish,
                right_finish=right_finish,
                left_color=eff_left_color,
                right_color=eff_right_color,
                exterior_finish=exterior_finish,
            )
        )
        return
    if h1 <= 0.25:
        infills.append(
            SolvedGableInfill(
                p_start=p_start,
                p_end=p_end,
                p_peak=p_start,
                z_base=z0_bot,
                z_end=z_end_bot,
                z_peak=z0_top,
                thickness=thickness,
                level_id=level_id,
                wall_id=wall_id,
                left_finish=left_finish,
                right_finish=right_finish,
                left_color=eff_left_color,
                right_color=eff_right_color,
                exterior_finish=exterior_finish,
            )
        )
        return

    # True trapezoid: split along the diagonal (p_start, z0_bot) -> (p_end, z1_top).
    infills.append(
        SolvedGableInfill(
            p_start=p_start,
            p_end=p_end,
            p_peak=p_end,
            z_base=z0_bot,
            z_end=z_end_bot,
            z_peak=z1_top,
            thickness=thickness,
            level_id=level_id,
            wall_id=wall_id,
            left_finish=left_finish,
            right_finish=right_finish,
            left_color=eff_left_color,
            right_color=eff_right_color,
            exterior_finish=exterior_finish,
        )
    )
    infills.append(
        SolvedGableInfill(
            p_start=p_start,
            p_end=p_end,
            p_peak=p_start,
            z_base=z0_bot,
            z_end=z1_top,
            z_peak=z0_top,
            thickness=thickness,
            level_id=level_id,
            wall_id=wall_id,
            left_finish=left_finish,
            right_finish=right_finish,
            left_color=eff_left_color,
            right_color=eff_right_color,
            exterior_finish=exterior_finish,
        )
    )


def _find_abutting_exterior_wall_for_room(
    project: ParsedProject,
    room_pts: list[Point2D],
    room_lvl_id: str,
    default_lvl_id: str,
) -> ParsedWall | None:
    """Return the exterior straight wall best abutting any edge of ``room_pts``."""
    n = len(room_pts)
    if n < 3:
        return None
    best_score: tuple[float, float] | None = None
    best_wall: ParsedWall | None = None
    for pw in project.walls:
        if pw.symbolic or pw.is_curved or not pw.exterior_wall:
            continue
        if (pw.level_id or default_lvl_id) != room_lvl_id:
            continue
        wdx = pw.end[0] - pw.start[0]
        wdy = pw.end[1] - pw.start[1]
        wlen = math.hypot(wdx, wdy)
        if wlen < 6.0:
            continue
        wux, wuy = wdx / wlen, wdy / wlen
        tol = max(pw.width, 6.0) + 6.0
        for i in range(n):
            ra = room_pts[i]
            rb = room_pts[(i + 1) % n]
            rdx = rb[0] - ra[0]
            rdy = rb[1] - ra[1]
            rlen = math.hypot(rdx, rdy)
            if rlen < 6.0:
                continue
            rux, ruy = rdx / rlen, rdy / rlen
            if abs(wux * rux + wuy * ruy) < 0.85:
                continue
            perp = abs((pw.start[0] - ra[0]) * (-ruy) + (pw.start[1] - ra[1]) * rux)
            if perp > tol:
                continue
            p0 = (pw.start[0] - ra[0]) * rux + (pw.start[1] - ra[1]) * ruy
            p1 = (pw.end[0] - ra[0]) * rux + (pw.end[1] - ra[1]) * ruy
            overlap = min(rlen, max(p0, p1)) - max(0.0, min(p0, p1))
            if overlap < 6.0:
                continue
            score = (overlap, -perp)
            if best_score is None or score > best_score:
                best_score = score
                best_wall = pw
    return best_wall


def _collect_shed_flat_ceiling_infills(
    roof: ParsedRoof,
    project: ParsedProject,
    level_by_id: dict[str, ParsedLevel],
    roof_lvl: ParsedLevel,
    outline: list[Point2D],
    eave_defs: list[_EavePlaneDef],
    existing_infills: list[SolvedGableInfill],
    wall_top_max_z: Callable[[ParsedWall], float],
) -> list[SolvedGableInfill]:
    """Build siding rake-triangle infills between a shed roof and flat room ceilings."""
    candidate_rooms = [
        room
        for room in _find_shed_rooms(roof, project, roof_lvl, outline)
        if normalize_ceiling_type(room.ceiling_type) == "flat"
    ]

    if not candidate_rooms:
        return []

    default_lvl_id = project.levels[0].id if project.levels else roof_lvl.id
    eave_in = eave_defs[0].inward_normal
    infills: list[SolvedGableInfill] = []

    for room in candidate_rooms:
        pts = _clean_polygon_pts(list(room.points), tol=0.25)
        n = len(pts)
        if n < 3:
            continue
        out_normals = polygon_edge_outward_normals(pts)
        room_lvl = level_by_id.get(room.level_id, roof_lvl)
        z_base = room_lvl.elevation + room.height
        abutting_wall = _find_abutting_exterior_wall_for_room(
            project, pts, room_lvl.id or default_lvl_id, default_lvl_id
        )

        for i in range(n):
            nx_out, ny_out = out_normals[i]
            if abs(nx_out * eave_in[0] + ny_out * eave_in[1]) > 0.5:
                continue
            a = pts[i]
            b = pts[(i + 1) % n]
            if math.hypot(b[0] - a[0], b[1] - a[1]) <= 1.0:
                continue

            za = max(ep.elevation_at(a[0], a[1]) for ep in eave_defs)
            zb = max(ep.elevation_at(b[0], b[1]) for ep in eave_defs)
            if abs(zb - za) <= 2.0 or max(za, zb) <= z_base + 2.0:
                continue

            if za < z_base < zb:
                t = (z_base - za) / (zb - za)
                a = (a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1]))
                za = z_base
            elif zb < z_base < za:
                t = (z_base - zb) / (za - zb)
                b = (b[0] + t * (a[0] - b[0]), b[1] + t * (a[1] - b[1]))
                zb = z_base

            seg_dx = b[0] - a[0]
            seg_dy = b[1] - a[1]
            seg_len = math.hypot(seg_dx, seg_dy)
            if seg_len <= 1.0:
                continue
            seg_ux = seg_dx / seg_len
            seg_uy = seg_dy / seg_len

            dup = False
            for inf in existing_infills + infills:
                idx = inf.p_end[0] - inf.p_start[0]
                idy = inf.p_end[1] - inf.p_start[1]
                ilen = math.hypot(idx, idy)
                if ilen <= 1.0:
                    continue
                if abs((idx / ilen) * seg_ux + (idy / ilen) * seg_uy) < 0.98:
                    continue
                perp = abs((inf.p_start[0] - a[0]) * (-seg_uy) + (inf.p_start[1] - a[1]) * seg_ux)
                if perp > max(inf.thickness, 6.0) + 2.0:
                    continue
                p0 = (inf.p_start[0] - a[0]) * seg_ux + (inf.p_start[1] - a[1]) * seg_uy
                p1 = (inf.p_end[0] - a[0]) * seg_ux + (inf.p_end[1] - a[1]) * seg_uy
                overlap = min(seg_len, max(p0, p1)) - max(0.0, min(p0, p1))
                if overlap >= 0.5 * seg_len:
                    dup = True
                    break
            if dup:
                continue

            covered = False
            matched_wall: ParsedWall | None = None
            for ow in project.walls:
                if ow.symbolic or ow.is_curved:
                    continue
                odx = ow.end[0] - ow.start[0]
                ody = ow.end[1] - ow.start[1]
                olen = math.hypot(odx, ody)
                if olen <= 1.0:
                    continue
                if abs((odx / olen) * seg_ux + (ody / olen) * seg_uy) < 0.98:
                    continue
                perp = abs((ow.start[0] - a[0]) * (-seg_uy) + (ow.start[1] - a[1]) * seg_ux)
                if perp > max(ow.width, 6.0) + 2.0:
                    continue
                p0 = (ow.start[0] - a[0]) * seg_ux + (ow.start[1] - a[1]) * seg_uy
                p1 = (ow.end[0] - a[0]) * seg_ux + (ow.end[1] - a[1]) * seg_uy
                overlap = min(seg_len, max(p0, p1)) - max(0.0, min(p0, p1))
                if overlap < 0.5 * seg_len:
                    continue
                o_base = level_by_id.get(ow.level_id, project.levels[0]).elevation
                o_top = wall_top_max_z(ow)
                if o_base <= max(za, zb) + 12.0 and (
                    abs(ow.height - ow.height_at_end) > 2.0 or o_top > z_base + 2.0
                ):
                    covered = True
                    break
                if o_top <= z_base + 2.0 and matched_wall is None:
                    matched_wall = ow
            if covered:
                continue

            p_start, p_end = a, b
            z_start, z_end = za, zb
            # Orient edge so +n in mesher.rs (after Y-flip) extrudes inward toward the room.
            in_x, in_y = -nx_out, -ny_out
            if seg_uy * in_x - seg_ux * in_y < 0.0:
                p_start, p_end = b, a
                z_start, z_end = zb, za

            thickness = matched_wall.width if matched_wall is not None else 6.0
            if matched_wall is not None:
                mw_dx = matched_wall.end[0] - matched_wall.start[0]
                mw_dy = matched_wall.end[1] - matched_wall.start[1]
                mw_len = math.hypot(mw_dx, mw_dy)
                if mw_len > 1.0:
                    mw_ux, mw_uy = mw_dx / mw_len, mw_dy / mw_len
                    ts = (p_start[0] - matched_wall.start[0]) * mw_ux + (
                        p_start[1] - matched_wall.start[1]
                    ) * mw_uy
                    te = (p_end[0] - matched_wall.start[0]) * mw_ux + (
                        p_end[1] - matched_wall.start[1]
                    ) * mw_uy
                    p_start_out = (
                        matched_wall.start[0] + ts * mw_ux,
                        matched_wall.start[1] + ts * mw_uy,
                    )
                    p_end_out = (
                        matched_wall.start[0] + te * mw_ux,
                        matched_wall.start[1] + te * mw_uy,
                    )
                else:
                    p_start_out, p_end_out = p_start, p_end
            else:
                # Centered [-T/2, +T/2] extrusion: shift inward by T/2 - 0.06" so the outer
                # face sits 0.06" proud of the ceiling slab rim (no z-fighting).
                face_offset = 0.06
                center_shift = face_offset - 0.5 * thickness
                p_start_out = (
                    p_start[0] + center_shift * nx_out,
                    p_start[1] + center_shift * ny_out,
                )
                p_end_out = (
                    p_end[0] + center_shift * nx_out,
                    p_end[1] + center_shift * ny_out,
                )

            ext_fin, ext_col = _pick_exterior_siding_finish_and_color(
                project, matched_wall, abutting_wall
            )
            wall_id = matched_wall.identifier if matched_wall is not None else ""

            _append_vertical_trapezoid_infills(
                infills,
                p_start=p_start_out,
                p_end=p_end_out,
                z0_bot=z_base,
                z1_bot=z_base,
                z0_top=z_start,
                z1_top=z_end,
                thickness=thickness,
                level_id=room.level_id or roof_lvl.id,
                wall_id=wall_id,
                exterior_finish=ext_fin,
                color=ext_col,
            )

    return infills


def _facet_contains_2d(
    px: float,
    py: float,
    poly: list[Point2D],
    tol_in: float = 0.5,
) -> bool:
    """Return True if ``(px, py)`` lies inside or within ``tol_in`` of ``poly`` edges."""
    if _pt_in_poly_2d(px, py, poly):
        return True
    n = len(poly)
    for i in range(n):
        dist, _ = _dist_pt_to_seg_2d((px, py), poly[i], poly[(i + 1) % n])
        if dist <= tol_in:
            return True
    return False


def _tie_in_conical_roof_facets(
    solved: SolvedRoofGeometry,
    roof: ParsedRoof,
    project: ParsedProject,
    other_solved: list[SolvedRoofGeometry],
) -> SolvedRoofGeometry:
    """Extend a partial-arc conical roof across its back side to tie into a lower adjacent roof."""
    if not solved.facets or not other_solved:
        return solved

    wall_by_id = {w.identifier: w for w in project.walls if not w.symbolic}
    if len(roof.edges) != 1:
        return solved
    edge = roof.edges[0]
    w_curved = wall_by_id.get(edge.wall_identifier)
    if w_curved is None or edge.edge_type != "eave" or not w_curved.is_curved:
        return solved
    params = arc_wall_params(w_curved)
    if params is None:
        return solved
    cx, cy, radius, start_angle, angle_diff = params
    if abs(abs(angle_diff) - 2.0 * math.pi) <= 1e-3 or abs(angle_diff) < 1e-4:
        return solved

    level_by_id = {lvl.id: lvl for lvl in project.levels}
    lvl = level_by_id.get(w_curved.level_id, project.levels[0])
    z_plate = lvl.elevation + min(w_curved.height, w_curved.height_at_end)
    r_out = radius + 0.5 * w_curved.width + float(roof.overhang or 0.0)
    if r_out <= 1e-4:
        return solved

    apex_zs = [
        v[2]
        for f in solved.facets
        for v in f.vertices_3d
        if math.hypot(v[0] - cx, v[1] - cy) <= 1.0
    ]
    z_apex = max(apex_zs) if apex_zs else max(
        v[2] for f in solved.facets for v in f.vertices_3d
    )
    eff_slope = (z_apex - z_plate) / r_out
    if eff_slope <= 1e-6:
        return solved

    other_planes: list[tuple[list[Point2D], tuple[float, float, float]]] = []
    for orf in other_solved:
        for facet in orf.facets:
            plane = _facet_plane_equation(facet.vertices_3d)
            if plane is not None:
                poly_2d = [(v[0], v[1]) for v in facet.vertices_3d]
                other_planes.append((poly_2d, plane))
    if not other_planes:
        return solved

    def _z_other_at(x: float, y: float) -> float | None:
        zs = [
            a * x + b * y + c
            for poly_2d, (a, b, c) in other_planes
            if _facet_contains_2d(x, y, poly_2d, tol_in=1.0)
        ]
        return max(zs) if zs else None

    z_other_apex = _z_other_at(cx, cy)
    if z_other_apex is None or z_apex <= z_other_apex + 1.0:
        return solved

    back_span = 2.0 * math.pi - abs(angle_diff)
    sign = 1.0 if angle_diff >= 0.0 else -1.0
    end_angle = start_angle + angle_diff
    back_steps = max(12, math.ceil(math.degrees(back_span) / 10.0))

    boundary_pts: list[Point3D] = []
    for i in range(back_steps + 1):
        theta = end_angle + sign * back_span * (i / back_steps)
        dx, dy = math.cos(theta), math.sin(theta)
        best_r: float | None = None
        for poly_2d, (a, b, c) in other_planes:
            denom = eff_slope + a * dx + b * dy
            if abs(denom) <= 1e-6:
                continue
            r_cand = (z_apex - (a * cx + b * cy + c)) / denom
            if r_cand <= 1e-3 or r_cand > r_out + 4.0:
                continue
            px, py = cx + r_cand * dx, cy + r_cand * dy
            if not _facet_contains_2d(px, py, poly_2d, tol_in=0.5):
                continue
            z_cand = z_apex - eff_slope * r_cand
            z_top = _z_other_at(px, py)
            if z_top is not None and abs(z_top - z_cand) <= 0.75:
                if best_r is None or r_cand < best_r:
                    best_r = r_cand
        r_tuck = min(r_out, (best_r + 4.0) if best_r is not None else r_out)
        boundary_pts.append((
            cx + r_tuck * dx,
            cy + r_tuck * dy,
            z_apex - eff_slope * r_tuck,
        ))

    apex_3d: Point3D = (cx, cy, z_apex)
    tie_facets = [
        SolvedRoofFacet(
            vertices_3d=[apex_3d, boundary_pts[i], boundary_pts[i + 1]],
            pitch_rise=roof.pitch_rise,
        )
        for i in range(back_steps)
    ]
    return SolvedRoofGeometry(
        roof_id=solved.roof_id,
        level_id=solved.level_id,
        material=solved.material,
        facets=list(solved.facets) + tie_facets,
        gable_infills=list(solved.gable_infills),
    )


def _intersect_line_with_polygon_2d(
    da: float,
    db: float,
    dc: float,
    poly: list[Point2D],
) -> list[Line2D]:
    """Intersect infinite line ``da*x + db*y + dc = 0`` with closed polygon ``poly``."""
    norm = math.hypot(da, db)
    if norm <= 1e-9 or len(poly) < 3:
        return []
    tx, ty = -db / norm, da / norm
    hits: list[tuple[float, Point2D]] = []
    n = len(poly)
    for i in range(n):
        p0 = poly[i]
        p1 = poly[(i + 1) % n]
        f0 = da * p0[0] + db * p0[1] + dc
        f1 = da * p1[0] + db * p1[1] + dc
        if abs(f0) <= 1e-5:
            hits.append((p0[0] * tx + p0[1] * ty, p0))
        if (f0 > 1e-5 and f1 < -1e-5) or (f0 < -1e-5 and f1 > 1e-5):
            t = f0 / (f0 - f1)
            pt = (p0[0] + t * (p1[0] - p0[0]), p0[1] + t * (p1[1] - p0[1]))
            hits.append((pt[0] * tx + pt[1] * ty, pt))
    if len(hits) < 2:
        return []
    hits.sort(key=lambda item: item[0])
    uniq: list[Point2D] = []
    for _, pt in hits:
        if not uniq or math.hypot(pt[0] - uniq[-1][0], pt[1] - uniq[-1][1]) > 1e-3:
            uniq.append(pt)
    segs: list[Line2D] = []
    for k in range(len(uniq) - 1):
        q0, q1 = uniq[k], uniq[k + 1]
        if math.hypot(q1[0] - q0[0], q1[1] - q0[1]) <= 1e-3:
            continue
        mx, my = 0.5 * (q0[0] + q1[0]), 0.5 * (q0[1] + q1[1])
        if _facet_contains_2d(mx, my, poly, tol_in=0.25):
            segs.append((q0, q1))
    return segs


def _intersect_ray_with_polygon_2d(
    origin: Point2D,
    u: Point2D,
    poly: list[Point2D],
) -> list[tuple[float, float]]:
    """Return merged ``[t_in, t_out]`` ray intervals (``t >= 0``) inside ``poly``."""
    n = len(poly)
    if n < 3:
        return []
    ox, oy = origin
    ux, uy = u
    nx, ny = -uy, ux
    ts: list[float] = []
    if _facet_contains_2d(ox, oy, poly, tol_in=0.5):
        ts.append(0.0)
    for i in range(n):
        p0 = poly[i]
        p1 = poly[(i + 1) % n]
        f0 = (p0[0] - ox) * nx + (p0[1] - oy) * ny
        f1 = (p1[0] - ox) * nx + (p1[1] - oy) * ny
        if abs(f0) <= 1e-5:
            t0 = (p0[0] - ox) * ux + (p0[1] - oy) * uy
            if t0 >= -1e-4:
                ts.append(max(0.0, t0))
        if (f0 > 1e-5 and f1 < -1e-5) or (f0 < -1e-5 and f1 > 1e-5):
            alpha = f0 / (f0 - f1)
            px = p0[0] + alpha * (p1[0] - p0[0])
            py = p0[1] + alpha * (p1[1] - p0[1])
            t_cross = (px - ox) * ux + (py - oy) * uy
            if t_cross >= -1e-4:
                ts.append(max(0.0, t_cross))
    if len(ts) < 2:
        return []
    ts.sort()
    uniq_t: list[float] = []
    for t_val in ts:
        if not uniq_t or t_val - uniq_t[-1] > 1e-3:
            uniq_t.append(t_val)
    raw_intervals: list[tuple[float, float]] = []
    for k in range(len(uniq_t) - 1):
        t0, t1 = uniq_t[k], uniq_t[k + 1]
        if t1 - t0 <= 1e-3:
            continue
        tm = 0.5 * (t0 + t1)
        if _facet_contains_2d(ox + tm * ux, oy + tm * uy, poly, tol_in=0.25):
            raw_intervals.append((t0, t1))
    if not raw_intervals:
        return []
    merged: list[tuple[float, float]] = [raw_intervals[0]]
    for t0, t1 in raw_intervals[1:]:
        if t0 - merged[-1][1] <= 0.5:
            merged[-1] = (merged[-1][0], max(merged[-1][1], t1))
        else:
            merged.append((t0, t1))
    return merged


def _simplify_collinear_polygon_2d(
    poly: list[Point2D],
    dist_tol: float = 0.05,
) -> list[Point2D]:
    """Remove duplicate and collinear interior vertices from a 2D polygon (inches)."""
    pts = _clean_polygon_pts(poly, tol=0.1)
    if len(pts) < 3:
        return pts
    changed = True
    while changed and len(pts) > 3:
        changed = False
        n = len(pts)
        for i in range(n):
            prev = pts[(i - 1) % n]
            cur = pts[i]
            nxt = pts[(i + 1) % n]
            dx = nxt[0] - prev[0]
            dy = nxt[1] - prev[1]
            seg_len = math.hypot(dx, dy)
            if seg_len <= 1e-6:
                pts.pop(i)
                changed = True
                break
            perp = abs((cur[0] - prev[0]) * (-dy) + (cur[1] - prev[1]) * dx) / seg_len
            dot = (cur[0] - prev[0]) * (nxt[0] - cur[0]) + (cur[1] - prev[1]) * (nxt[1] - cur[1])
            if perp <= dist_tol and dot >= -1e-6:
                pts.pop(i)
                changed = True
                break
    return pts


def _tie_in_shed_roof_facets(
    solved: SolvedRoofGeometry,
    roof: ParsedRoof,
    other_solved: list[SolvedRoofGeometry],
    max_gap_in: float = 24.0,
) -> SolvedRoofGeometry:
    """Extend a single-pitch shed roof upslope along its plane until it meets an adjacent roof."""
    if roof.roof_type != "shed" or len(solved.facets) != 1 or not other_solved:
        return solved

    facet = solved.facets[0]
    shed_plane = _facet_plane_equation(facet.vertices_3d)
    if shed_plane is None:
        return solved
    a_s, b_s, c_s = shed_plane

    poly_2d = _clean_polygon_pts([(v[0], v[1]) for v in facet.vertices_3d], tol=0.25)
    if len(poly_2d) < 3:
        return solved
    if _polygon_signed_area_2d(poly_2d) < 0.0:
        poly_2d.reverse()

    s_shed = math.hypot(a_s, b_s)
    if s_shed > 1e-6:
        ux, uy = a_s / s_shed, b_s / s_shed
    elif roof.eave_lines:
        es, ee = roof.eave_lines[0]
        edx, edy = ee[0] - es[0], ee[1] - es[1]
        elen = math.hypot(edx, edy)
        if elen <= 1e-6:
            return solved
        ux, uy = -edy / elen, edx / elen
        cx = sum(p[0] for p in poly_2d) / len(poly_2d)
        cy = sum(p[1] for p in poly_2d) / len(poly_2d)
        emx, emy = 0.5 * (es[0] + ee[0]), 0.5 * (es[1] + ee[1])
        if (cx - emx) * ux + (cy - emy) * uy < 0.0:
            ux, uy = -ux, -uy
    else:
        return solved
    u: Point2D = (ux, uy)

    other_planes: list[tuple[list[Point2D], tuple[float, float, float]]] = []
    for orf in other_solved:
        for ofacet in orf.facets:
            oplane = _facet_plane_equation(ofacet.vertices_3d)
            if oplane is None:
                continue
            opoly = _clean_polygon_pts([(v[0], v[1]) for v in ofacet.vertices_3d], tol=0.25)
            if len(opoly) >= 3:
                other_planes.append((opoly, oplane))
    if not other_planes:
        return solved

    def _z_other_top(x: float, y: float) -> float | None:
        zs = [
            a * x + b * y + c
            for f_poly, (a, b, c) in other_planes
            if _facet_contains_2d(x, y, f_poly, tol_in=0.5)
        ]
        return max(zs) if zs else None

    candidate_facets: list[
        tuple[list[Point2D], tuple[float, float, float], float, list[Line2D]]
    ] = []
    for f_poly, (a, b, c) in other_planes:
        s_f = a * ux + b * uy
        if s_f <= s_shed + 1e-5:
            continue
        segs = _intersect_line_with_polygon_2d(a - a_s, b - b_s, c - c_s, f_poly)
        if segs:
            candidate_facets.append((f_poly, (a, b, c), s_f, segs))
    if not candidate_facets:
        return solved

    def _ray_hit(origin: Point2D) -> tuple[float, tuple[float, float, float]] | None:
        all_intervals: list[tuple[float, float]] = []
        for f_poly, _ in other_planes:
            all_intervals.extend(_intersect_ray_with_polygon_2d(origin, u, f_poly))
        if not all_intervals:
            return None
        all_intervals.sort(key=lambda item: item[0])
        merged: list[tuple[float, float]] = [all_intervals[0]]
        for t0, t1 in all_intervals[1:]:
            if t0 - merged[-1][1] <= 1.0:
                merged[-1] = (merged[-1][0], max(merged[-1][1], t1))
            else:
                merged.append((t0, t1))

        win_pair = next((iv for iv in merged if iv[0] <= max_gap_in), None)
        if win_pair is None:
            return None
        win_start, win_end = win_pair
        p_entry_x = origin[0] + win_start * ux
        p_entry_y = origin[1] + win_start * uy
        z_shed_entry = a_s * p_entry_x + b_s * p_entry_y + c_s
        z_other_entry = _z_other_top(p_entry_x, p_entry_y)
        if z_other_entry is None or z_shed_entry <= z_other_entry + 0.25:
            return None

        z_shed_o = a_s * origin[0] + b_s * origin[1] + c_s
        best: tuple[float, tuple[float, float, float]] | None = None
        for f_poly, (a_f, b_f, c_f), s_f, _segs in candidate_facets:
            z_f_o = a_f * origin[0] + b_f * origin[1] + c_f
            t_hit = (z_shed_o - z_f_o) / (s_f - s_shed)
            if t_hit <= 0.25 or t_hit < win_start - 0.5 or t_hit > win_end + 0.5:
                continue
            hx = origin[0] + t_hit * ux
            hy = origin[1] + t_hit * uy
            if not _facet_contains_2d(hx, hy, f_poly, tol_in=0.5):
                continue
            z_shed_h = a_s * hx + b_s * hy + c_s
            z_top = _z_other_top(hx, hy)
            if z_top is not None and abs(z_top - z_shed_h) <= 0.75:
                if best is None or t_hit < best[0]:
                    best = (t_hit, (a_f, b_f, c_f))
        return best

    def _ray_pullback(origin: Point2D) -> tuple[float, tuple[float, float, float]] | None:
        if roof.overhang <= 0.5:
            return None
        z_shed_o = a_s * origin[0] + b_s * origin[1] + c_s
        z_other_o = _z_other_top(origin[0], origin[1])
        if z_other_o is None or z_shed_o > z_other_o + 0.25:
            return None
        bx = origin[0] - roof.overhang * ux
        by = origin[1] - roof.overhang * uy
        z_shed_b = a_s * bx + b_s * by + c_s
        z_other_b = _z_other_top(bx, by)
        if z_other_b is None or z_shed_b <= z_other_b + 0.25:
            return None

        best: tuple[float, tuple[float, float, float]] | None = None
        for f_poly, (a_f, b_f, c_f), s_f, _segs in candidate_facets:
            z_f_o = a_f * origin[0] + b_f * origin[1] + c_f
            t_hit = (z_shed_o - z_f_o) / (s_f - s_shed)
            if t_hit >= -0.25 or t_hit < -roof.overhang - 0.5:
                continue
            hx = origin[0] + t_hit * ux
            hy = origin[1] + t_hit * uy
            if not _facet_contains_2d(hx, hy, f_poly, tol_in=0.5):
                continue
            z_shed_h = a_s * hx + b_s * hy + c_s
            z_top = _z_other_top(hx, hy)
            if z_top is not None and abs(z_top - z_shed_h) <= 0.75:
                if best is None or abs(t_hit) < abs(best[0]):
                    best = (t_hit, (a_f, b_f, c_f))
        return best

    # Pre-collect 2D points whose projection along -u onto upslope edges creates clean kinks.
    crit_points: list[Point2D] = []
    all_cand_segs: list[Line2D] = []
    for _f_poly, _plane, _sf, segs in candidate_facets:
        for s_pt, e_pt in segs:
            crit_points.append(s_pt)
            crit_points.append(e_pt)
            all_cand_segs.append((s_pt, e_pt))
    for i in range(len(all_cand_segs)):
        for j in range(i + 1, len(all_cand_segs)):
            res = _line_intersect_2d(
                all_cand_segs[i][0],
                all_cand_segs[i][1],
                all_cand_segs[j][0],
                all_cand_segs[j][1],
            )
            if res is not None:
                ix, iy, t_i, u_j = res
                if -1e-3 <= t_i <= 1.0 + 1e-3 and -1e-3 <= u_j <= 1.0 + 1e-3:
                    crit_points.append((ix, iy))
    for f_poly, _ in other_planes:
        crit_points.extend(f_poly)

    n_verts = len(poly_2d)
    edge_outputs: list[list[Point2D] | None] = [None] * n_verts
    pulled_corners: set[int] = set()
    modified = False
    max_proj_r = max(0.0, float(roof.overhang)) + 1e-3

    for i in range(n_verts):
        pa = poly_2d[i]
        pb = poly_2d[(i + 1) % n_verts]
        edx = pb[0] - pa[0]
        edy = pb[1] - pa[1]
        elen = math.hypot(edx, edy)
        if elen <= 1e-6:
            continue
        # poly_2d is CCW, so outward edge normal is (edy / elen, -edx / elen).
        out_dot = (edy * ux - edx * uy) / elen
        if out_dot <= 0.25:
            continue

        crit_s: list[float] = [0.0, 1.0]
        for cpt in crit_points:
            proj = _line_intersect_2d(pa, pb, cpt, (cpt[0] + ux, cpt[1] + uy))
            if proj is not None:
                _, _, s_ab, r_u = proj
                if r_u <= max_proj_r and 0.0 < s_ab < 1.0:
                    crit_s.append(s_ab)
        crit_s.sort()
        uniq_s: list[float] = []
        for sv in crit_s:
            if not uniq_s or sv - uniq_s[-1] > 1e-4:
                uniq_s.append(sv)
        if uniq_s[-1] < 1.0:
            uniq_s[-1] = 1.0

        segs_pts: list[Point2D] = []
        n_segs = len(uniq_s) - 1
        for k in range(n_segs):
            s0, s1 = uniq_s[k], uniq_s[k + 1]
            p0 = (pa[0] + s0 * edx, pa[1] + s0 * edy)
            p1 = (pa[0] + s1 * edx, pa[1] + s1 * edy)
            pm = (0.5 * (p0[0] + p1[0]), 0.5 * (p0[1] + p1[1]))
            hit = _ray_hit(pm)
            if hit is not None:
                _, (a_f, b_f, c_f) = hit
                s_f = a_f * ux + b_f * uy
                denom = s_f - s_shed
                if denom <= 1e-6:
                    segs_pts.extend((p0, p1))
                else:
                    z0_diff = (a_s * p0[0] + b_s * p0[1] + c_s) - (a_f * p0[0] + b_f * p0[1] + c_f)
                    z1_diff = (a_s * p1[0] + b_s * p1[1] + c_s) - (a_f * p1[0] + b_f * p1[1] + c_f)
                    t0 = max(0.0, z0_diff / denom)
                    t1 = max(0.0, z1_diff / denom)
                    segs_pts.append((p0[0] + t0 * ux, p0[1] + t0 * uy))
                    segs_pts.append((p1[0] + t1 * ux, p1[1] + t1 * uy))
                    modified = True
            else:
                pb_hit = _ray_pullback(pm)
                if pb_hit is None:
                    segs_pts.extend((p0, p1))
                else:
                    _, (a_f, b_f, c_f) = pb_hit
                    s_f = a_f * ux + b_f * uy
                    denom = s_f - s_shed
                    if denom <= 1e-6:
                        segs_pts.extend((p0, p1))
                    else:
                        z0_shed = a_s * p0[0] + b_s * p0[1] + c_s
                        z0_other = a_f * p0[0] + b_f * p0[1] + c_f
                        z1_shed = a_s * p1[0] + b_s * p1[1] + c_s
                        z1_other = a_f * p1[0] + b_f * p1[1] + c_f
                        z0_diff = z0_shed - z0_other
                        z1_diff = z1_shed - z1_other
                        min_t = -float(roof.overhang) - 0.5
                        t0 = max(min_t, min(0.0, z0_diff / denom))
                        t1 = max(min_t, min(0.0, z1_diff / denom))
                        segs_pts.append((p0[0] + t0 * ux, p0[1] + t0 * uy))
                        segs_pts.append((p1[0] + t1 * ux, p1[1] + t1 * uy))
                        if k == 0 and t0 < -1e-4:
                            pulled_corners.add(i)
                        if k == n_segs - 1 and t1 < -1e-4:
                            pulled_corners.add((i + 1) % n_verts)
                        modified = True
        edge_outputs[i] = segs_pts

    if not modified:
        return solved

    new_poly: list[Point2D] = []
    for i in range(n_verts):
        out_seg = edge_outputs[i]
        if out_seg is None:
            if i not in pulled_corners:
                new_poly.append(poly_2d[i])
        else:
            if i not in pulled_corners:
                new_poly.append(poly_2d[i])
            new_poly.extend(out_seg)
            next_idx = (i + 1) % n_verts
            if next_idx not in pulled_corners:
                new_poly.append(poly_2d[next_idx])

    simplified = _simplify_collinear_polygon_2d(new_poly)
    if len(simplified) < 3 or abs(_polygon_signed_area_2d(simplified)) <= 1.0:
        return solved

    lifted_verts: list[Point3D] = [
        (x, y, a_s * x + b_s * y + c_s) for x, y in simplified
    ]
    return SolvedRoofGeometry(
        roof_id=solved.roof_id,
        level_id=solved.level_id,
        material=solved.material,
        facets=[SolvedRoofFacet(vertices_3d=lifted_verts, pitch_rise=facet.pitch_rise)],
        gable_infills=list(solved.gable_infills),
    )


def _clip_tie_in_roof_facets(
    solved: SolvedRoofGeometry,
    roof: ParsedRoof,
    project: ParsedProject,
    other_solved: list[SolvedRoofGeometry],
) -> SolvedRoofGeometry:
    """Clip polygon/tie-in roof facets against taller walls and intersecting higher roofs.

    Prevents secondary gable, hip, or shed polygon roofs from poking through
    abutting tie-in walls or dipping underneath an intersecting main roof plane.
    """
    if not solved.facets or not any(e.edge_type == "tie_in" for e in roof.edges):
        return solved

    level_by_id = {lvl.id: lvl for lvl in project.levels}
    roof_lvl = level_by_id.get(roof.level_id, project.levels[0])
    default_z_plate = (
        roof_lvl.elevation + roof.eave_height
        if roof.eave_height is not None
        else roof_lvl.elevation + roof_lvl.height
    )
    facets = list(solved.facets)
    modified = False

    # A. Clip polygon roof facets against taller abutting walls on tie_in edges.
    bearing_poly = _clean_polygon_pts(roof.footprint_points, tol=0.25)
    if len(bearing_poly) >= 3:
        out_normals = polygon_edge_outward_normals(bearing_poly)
        bn = len(bearing_poly)
        for e_idx, edge in enumerate(roof.edges):
            if edge.edge_type != "tie_in" or e_idx >= bn:
                continue
            p0 = bearing_poly[e_idx]
            p1 = bearing_poly[(e_idx + 1) % bn]
            edx, edy = p1[0] - p0[0], p1[1] - p0[1]
            elen = math.hypot(edx, edy)
            if elen <= 1.0:
                continue
            eux, euy = edx / elen, edy / elen
            out_nx, out_ny = out_normals[e_idx]
            in_nx, in_ny = -out_nx, -out_ny

            has_taller_wall = False
            for pw in project.walls:
                if pw.symbolic or pw.is_curved:
                    continue
                lvl = level_by_id.get(pw.level_id, project.levels[0])
                w_top = lvl.elevation + max(pw.height, pw.height_at_end)
                if w_top <= default_z_plate + 4.0:
                    continue
                wdx = pw.end[0] - pw.start[0]
                wdy = pw.end[1] - pw.start[1]
                wlen = math.hypot(wdx, wdy)
                if wlen <= 1.0:
                    continue
                if abs((wdx / wlen) * eux + (wdy / wlen) * euy) < 0.96:
                    continue
                perp = abs((pw.start[0] - p0[0]) * (-euy) + (pw.start[1] - p0[1]) * eux)
                if perp > max(pw.width, 6.0) + 4.0:
                    continue
                q0 = (pw.start[0] - p0[0]) * eux + (pw.start[1] - p0[1]) * euy
                q1 = (pw.end[0] - p0[0]) * eux + (pw.end[1] - p0[1]) * euy
                if min(elen, max(q0, q1)) - max(0.0, min(q0, q1)) >= min(12.0, 0.35 * elen):
                    has_taller_wall = True
                    break
            if not has_taller_wall:
                continue

            # Orient clip line so left half-plane matches inward normal (+in_n).
            c0 = (p0[0] + out_nx * 0.25, p0[1] + out_ny * 0.25)
            left_nx, left_ny = -euy, eux
            if left_nx * in_nx + left_ny * in_ny >= 0.0:
                la, lb = c0, (c0[0] + eux, c0[1] + euy)
            else:
                la, lb = c0, (c0[0] - eux, c0[1] - euy)

            new_facets: list[SolvedRoofFacet] = []
            for facet in facets:
                plane = _facet_plane_equation(facet.vertices_3d)
                poly_2d = [(v[0], v[1]) for v in facet.vertices_3d]
                if plane is None or len(poly_2d) < 3:
                    new_facets.append(facet)
                    continue
                clipped = _clip_convex_by_line_halfplane(poly_2d, la, lb, keep_left=True)
                if len(clipped) >= 3 and abs(_polygon_signed_area_2d(clipped)) > 1.0:
                    if len(clipped) != len(poly_2d) or any(
                        math.hypot(a[0] - b[0], a[1] - b[1]) > 0.25
                        for a, b in zip(clipped, poly_2d)
                    ):
                        modified = True
                    a_p, b_p, c_p = plane
                    new_facets.append(
                        SolvedRoofFacet(
                            vertices_3d=[(x, y, a_p * x + b_p * y + c_p) for x, y in clipped],
                            pitch_rise=facet.pitch_rise,
                        )
                    )
                else:
                    modified = True
            facets = new_facets

    # B. Clip non-shed tie-in facets where they pass beneath an intersecting higher main roof plane.
    if roof.roof_type != "shed" and other_solved:
        other_planes: list[tuple[list[Point2D], tuple[float, float, float]]] = []
        for orf in other_solved:
            for o_facet in orf.facets:
                op = _facet_plane_equation(o_facet.vertices_3d)
                opoly = _clean_polygon_pts([(v[0], v[1]) for v in o_facet.vertices_3d], tol=0.1)
                if op is not None and len(opoly) >= 3:
                    other_planes.append((opoly, op))

        if other_planes:
            clipped_facets: list[SolvedRoofFacet] = []
            for facet in facets:
                sp = _facet_plane_equation(facet.vertices_3d)
                poly = _clean_polygon_pts([(v[0], v[1]) for v in facet.vertices_3d], tol=0.1)
                if sp is None or len(poly) < 3:
                    clipped_facets.append(facet)
                    continue
                a_s, b_s, c_s = sp
                cur_poly = poly
                dropped = False
                for opoly, (a_m, b_m, c_m) in other_planes:
                    if len(cur_poly) < 3:
                        dropped = True
                        break
                    has_below_inside = False
                    has_above_or_out = False
                    for vx, vy in cur_poly:
                        inside = _facet_contains_2d(vx, vy, opoly, tol_in=0.25)
                        z_diff = (a_s * vx + b_s * vy + c_s) - (a_m * vx + b_m * vy + c_m)
                        if inside and z_diff < -0.25:
                            has_below_inside = True
                        elif (not inside) or z_diff > 0.25:
                            has_above_or_out = True
                    if not (has_below_inside and has_above_or_out):
                        continue
                    da, db, dc = a_s - a_m, b_s - b_m, c_s - c_m
                    norm2 = da * da + db * db
                    if norm2 <= 1e-10:
                        continue
                    # Point on intersection line da*x + db*y + dc = 0 and direction keeping z_diff>=0.
                    ix = -dc * da / norm2
                    iy = -dc * db / norm2
                    la = (ix, iy)
                    lb = (ix + db, iy - da)
                    res_poly = _clip_convex_by_line_halfplane(cur_poly, la, lb, keep_left=True)
                    if len(res_poly) >= 3 and abs(_polygon_signed_area_2d(res_poly)) > 1.0:
                        cur_poly = res_poly
                        modified = True
                    else:
                        dropped = True
                        modified = True
                        break
                if not dropped and len(cur_poly) >= 3:
                    clipped_facets.append(
                        SolvedRoofFacet(
                            vertices_3d=[(x, y, a_s * x + b_s * y + c_s) for x, y in cur_poly],
                            pitch_rise=facet.pitch_rise,
                        )
                    )
            facets = clipped_facets

    if not modified:
        return solved
    return SolvedRoofGeometry(
        roof_id=solved.roof_id,
        level_id=solved.level_id,
        material=solved.material,
        facets=facets,
        gable_infills=list(solved.gable_infills),
    )


def solve_project_roofs_3d(project: ParsedProject) -> list[SolvedRoofGeometry]:
    """Solve all 3D roof geometries for ``project`` including conical and shed tie-ins."""
    base_solved = [solve_roof_3d(roof, project) for roof in project.roofs]
    out: list[SolvedRoofGeometry] = []
    for idx, (roof, solved) in enumerate(zip(project.roofs, base_solved)):
        others = [item for j, item in enumerate(base_solved) if j != idx]
        tied = _tie_in_conical_roof_facets(solved, roof, project, others) if others else solved
        tied = _tie_in_shed_roof_facets(tied, roof, others) if others else tied
        tied = _clip_tie_in_roof_facets(tied, roof, project, others)
        out.append(tied)
    if len(out) <= 1:
        return out
    return _clip_main_roofs_under_shed_tie_ins(project, out)


@dataclass(frozen=True)
class _ShedMainWallTieIn:
    """Resolved geometric relationship where a tied-in shed roof crosses an eave wall."""

    shed_idx: int
    main_idx: int
    wall: ParsedWall
    w_len: float
    w_u: Point2D
    out_dir: Point2D
    d_inner: float
    d_mid: float
    d_outer: float
    s_lo: float
    s_hi: float
    clip_lo: float
    clip_hi: float
    shed_plane: tuple[float, float, float]
    shed_poly: tuple[Point2D, ...]
    z_shed_at_wall: float
    flat_ceil_z: float | None
    room_s_range: tuple[float, float] | None
    porch_s_range: tuple[float, float] | None
    porch_d_near: float | None
    at_start: bool
    at_end: bool


def _intersect_line_with_polygon_intervals_2d(
    origin: Point2D,
    direction: Point2D,
    poly: list[Point2D],
) -> list[tuple[float, float]]:
    """Return sorted merged ``[s_lo, s_hi]`` intervals along ``origin + s * direction`` in ``poly``."""
    ux, uy = direction
    nx, ny = -uy, ux
    dc = -(nx * origin[0] + ny * origin[1])
    segs = _intersect_line_with_polygon_2d(nx, ny, dc, poly)
    if not segs:
        return []
    raw: list[tuple[float, float]] = []
    for q0, q1 in segs:
        s0 = (q0[0] - origin[0]) * ux + (q0[1] - origin[1]) * uy
        s1 = (q1[0] - origin[0]) * ux + (q1[1] - origin[1]) * uy
        lo, hi = (s0, s1) if s0 <= s1 else (s1, s0)
        if hi - lo > 1e-4:
            raw.append((lo, hi))
    if not raw:
        return []
    raw.sort(key=lambda item: item[0])
    merged: list[tuple[float, float]] = [raw[0]]
    for lo, hi in raw[1:]:
        if lo - merged[-1][1] <= 1e-2:
            merged[-1] = (merged[-1][0], max(merged[-1][1], hi))
        else:
            merged.append((lo, hi))
    return merged


def _subtract_half_strip_2d(
    poly_sd: list[Point2D],
    s0: float,
    s1: float,
    d_mid: float,
) -> list[list[Point2D]]:
    """Subtract axis-aligned half-strip ``[s0, s1] x [d_mid, +inf)`` from a 2D polygon."""
    pts = _clean_polygon_pts(list(poly_sd), tol=1e-4)
    if len(pts) < 3 or s1 <= s0 + 0.5:
        return [pts] if pts else []
    if _polygon_signed_area_2d(pts) < 0.0:
        pts.reverse()
    if max(p[1] for p in pts) <= d_mid + 0.25:
        return [pts]

    def _split_and_filter_poly_edge(
        pa: Point2D, pb: Point2D
    ) -> tuple[list[Line2D], bool]:
        edx = pb[0] - pa[0]
        edy = pb[1] - pa[1]
        elen = math.hypot(edx, edy)
        if elen <= 1e-6:
            return ([], False)
        ts: list[float] = [0.0, 1.0]
        if abs(edx) > 1e-9:
            for s_cut in (s0, s1):
                t = (s_cut - pa[0]) / edx
                if 1e-6 < t < 1.0 - 1e-6:
                    ts.append(t)
        if abs(edy) > 1e-9:
            t = (d_mid - pa[1]) / edy
            if 1e-6 < t < 1.0 - 1e-6:
                ts.append(t)
        ts.sort()
        uniq_ts: list[float] = []
        for tv in ts:
            if not uniq_ts or tv - uniq_ts[-1] > 1e-5:
                uniq_ts.append(tv)
        in_nx, in_ny = -edy / elen, edx / elen
        eps = 1e-2
        kept: list[Line2D] = []
        dropped_any = False
        for k in range(len(uniq_ts) - 1):
            ta, tb = uniq_ts[k], uniq_ts[k + 1]
            qa = (pa[0] + ta * edx, pa[1] + ta * edy)
            qb = (pa[0] + tb * edx, pa[1] + tb * edy)
            if math.hypot(qb[0] - qa[0], qb[1] - qa[1]) <= 1e-4:
                continue
            mx = 0.5 * (qa[0] + qb[0]) + eps * in_nx
            my = 0.5 * (qa[1] + qb[1]) + eps * in_ny
            if s0 < mx < s1 and my > d_mid:
                dropped_any = True
            else:
                kept.append((qa, qb))
        return (kept, dropped_any)

    kept_segs: list[Line2D] = []
    any_poly_dropped = False
    n = len(pts)
    for i in range(n):
        segs_i, dropped = _split_and_filter_poly_edge(pts[i], pts[(i + 1) % n])
        if dropped:
            any_poly_dropped = True
        kept_segs.extend(segs_i)

    d_max = max(p[1] for p in pts) + 100.0
    strip_cw: list[Line2D] = [
        ((s1, d_max), (s1, d_mid)),
        ((s1, d_mid), (s0, d_mid)),
        ((s0, d_mid), (s0, d_max)),
    ]
    any_strip_kept = False
    for ra, rb in strip_cw:
        rdx = rb[0] - ra[0]
        rdy = rb[1] - ra[1]
        rlen = math.hypot(rdx, rdy)
        if rlen <= 1e-6:
            continue
        ts_r: list[float] = [0.0, 1.0]
        for i in range(n):
            pa = pts[i]
            pb = pts[(i + 1) % n]
            res = _line_intersect_2d(ra, rb, pa, pb)
            if res is not None:
                _, _, t_r, u_p = res
                if -1e-5 <= u_p <= 1.0 + 1e-5 and 1e-6 < t_r < 1.0 - 1e-6:
                    ts_r.append(t_r)
            else:
                # Collinear vertex projection splits boundary segments cleanly at corner touches.
                for pv in (pa, pb):
                    dist_r, t_proj = _dist_pt_to_seg_2d(pv, ra, rb)
                    if dist_r <= 1e-4 and 1e-6 < t_proj < 1.0 - 1e-6:
                        ts_r.append(t_proj)
        ts_r.sort()
        uniq_tr: list[float] = []
        for tv in ts_r:
            if not uniq_tr or tv - uniq_tr[-1] > 1e-5:
                uniq_tr.append(tv)
        r_nx, r_ny = -rdy / rlen, rdx / rlen
        eps = 1e-2
        for k in range(len(uniq_tr) - 1):
            ta, tb = uniq_tr[k], uniq_tr[k + 1]
            qa = (ra[0] + ta * rdx, ra[1] + ta * rdy)
            qb = (ra[0] + tb * rdx, ra[1] + tb * rdy)
            if math.hypot(qb[0] - qa[0], qb[1] - qa[1]) <= 1e-4:
                continue
            mx = 0.5 * (qa[0] + qb[0])
            my = 0.5 * (qa[1] + qb[1])
            in_plus = _pt_in_poly_2d(mx + eps * r_nx, my + eps * r_ny, pts)
            in_minus = _pt_in_poly_2d(mx - eps * r_nx, my - eps * r_ny, pts)
            if in_plus and in_minus:
                kept_segs.append((qa, qb))
                any_strip_kept = True

    if not any_poly_dropped and not any_strip_kept:
        return [pts]
    if not kept_segs:
        return [pts]

    used = [False] * len(kept_segs)
    loops: list[list[Point2D]] = []
    match_tol = 5e-2
    for start_idx in range(len(kept_segs)):
        if used[start_idx]:
            continue
        used[start_idx] = True
        q0, q1 = kept_segs[start_idx]
        chain: list[Point2D] = [q0, q1]
        closed = False
        while True:
            cur = chain[-1]
            if math.hypot(cur[0] - chain[0][0], cur[1] - chain[0][1]) <= match_tol:
                closed = True
                break
            best_idx = -1
            best_d = match_tol
            for j, (na, _nb) in enumerate(kept_segs):
                if used[j]:
                    continue
                d_end = math.hypot(na[0] - cur[0], na[1] - cur[1])
                if d_end <= best_d:
                    best_d = d_end
                    best_idx = j
            if best_idx < 0:
                break
            used[best_idx] = True
            chain.append(kept_segs[best_idx][1])
        if not closed:
            return [pts]
        chain.pop()
        simp = _simplify_collinear_polygon_2d(chain)
        if len(simp) >= 3 and abs(_polygon_signed_area_2d(simp)) > 1.0:
            loops.append(simp)

    return loops or [pts]


def _candidate_main_eave_walls(
    main_roof: ParsedRoof,
    project: ParsedProject,
    wall_by_id: dict[str, ParsedWall],
    default_lvl_id: str,
) -> list[ParsedWall]:
    """Return non-symbolic straight exterior eave walls bound to ``main_roof``."""
    out: list[ParsedWall] = []
    seen_ids: set[str] = set()
    for edge in main_roof.edges:
        if edge.edge_type != "eave":
            continue
        pw = wall_by_id.get(edge.wall_identifier)
        if pw is None or pw.is_curved or not pw.exterior_wall:
            continue
        if math.hypot(pw.end[0] - pw.start[0], pw.end[1] - pw.start[1]) < 1.0:
            continue
        if pw.identifier not in seen_ids:
            seen_ids.add(pw.identifier)
            out.append(pw)
    if out or main_roof.edges:
        return out

    m_lvl = main_roof.level_id or default_lvl_id
    for es, ee in main_roof.eave_lines:
        edx = ee[0] - es[0]
        edy = ee[1] - es[1]
        elen = math.hypot(edx, edy)
        if elen < 1.0:
            continue
        eux, euy = edx / elen, edy / elen
        for pw in project.walls:
            if pw.symbolic or pw.is_curved or not pw.exterior_wall:
                continue
            if (pw.level_id or default_lvl_id) != m_lvl:
                continue
            wdx = pw.end[0] - pw.start[0]
            wdy = pw.end[1] - pw.start[1]
            wlen = math.hypot(wdx, wdy)
            if wlen < 1.0:
                continue
            if abs((wdx / wlen) * eux + (wdy / wlen) * euy) < 0.96:
                continue
            perp = abs((pw.start[0] - es[0]) * (-euy) + (pw.start[1] - es[1]) * eux)
            if perp > max(pw.width, 6.0) + 2.0:
                continue
            p0 = (pw.start[0] - es[0]) * eux + (pw.start[1] - es[1]) * euy
            p1 = (pw.end[0] - es[0]) * eux + (pw.end[1] - es[1]) * euy
            if min(elen, max(p0, p1)) - max(0.0, min(p0, p1)) >= 6.0:
                if pw.identifier not in seen_ids:
                    seen_ids.add(pw.identifier)
                    out.append(pw)
    return out


def _iter_shed_main_wall_tie_ins(
    project: ParsedProject,
    solved_roofs: list[SolvedRoofGeometry],
) -> list[_ShedMainWallTieIn]:
    """Identify exterior main-roof eave walls crossed by tied-in porch shed roofs."""
    if not project.roofs or len(solved_roofs) != len(project.roofs) or not project.levels:
        return []

    level_by_id = {lvl.id: lvl for lvl in project.levels}
    default_lvl = project.levels[0]
    wall_by_id = {w.identifier: w for w in project.walls if not w.symbolic}

    main_facets_by_idx: list[list[tuple[list[Point2D], tuple[float, float, float]]]] = []
    for srf in solved_roofs:
        flist: list[tuple[list[Point2D], tuple[float, float, float]]] = []
        for facet in srf.facets:
            plane = _facet_plane_equation(facet.vertices_3d)
            if plane is None:
                continue
            fpoly = _clean_polygon_pts([(v[0], v[1]) for v in facet.vertices_3d], tol=0.25)
            if len(fpoly) >= 3:
                flist.append((fpoly, plane))
        main_facets_by_idx.append(flist)

    tie_ins: list[_ShedMainWallTieIn] = []
    for shed_idx, shed_roof in enumerate(project.roofs):
        if shed_roof.roof_type != "shed":
            continue
        shed_solved = solved_roofs[shed_idx]
        if len(shed_solved.facets) != 1:
            continue
        shed_facet = shed_solved.facets[0]
        shed_plane = _facet_plane_equation(shed_facet.vertices_3d)
        if shed_plane is None:
            continue
        a_s, b_s, c_s = shed_plane
        s_shed = math.hypot(a_s, b_s)
        if s_shed <= 1e-6:
            continue
        u_shed: Point2D = (a_s / s_shed, b_s / s_shed)

        shed_poly = _clean_polygon_pts(
            [(v[0], v[1]) for v in shed_facet.vertices_3d], tol=0.25
        )
        if len(shed_poly) < 3:
            continue

        shed_lvl = level_by_id.get(shed_roof.level_id, default_lvl)
        shed_room = _find_shed_room(shed_roof, project, shed_lvl, shed_poly)
        flat_ceil_z: float | None = None
        room_pts_clean: list[Point2D] = []
        if shed_room is not None:
            room_pts_clean = _clean_polygon_pts(list(shed_room.points), tol=0.25)
            if normalize_ceiling_type(shed_room.ceiling_type) == "flat":
                rm_lvl = level_by_id.get(shed_room.level_id, shed_lvl)
                flat_ceil_z = rm_lvl.elevation + shed_room.height

        for main_idx, main_roof in enumerate(project.roofs):
            if main_idx == shed_idx:
                continue
            main_facet_planes = main_facets_by_idx[main_idx]
            if not main_facet_planes:
                continue
            eave_walls = _candidate_main_eave_walls(
                main_roof, project, wall_by_id, default_lvl.id
            )
            for pw in eave_walls:
                wdx = pw.end[0] - pw.start[0]
                wdy = pw.end[1] - pw.start[1]
                wlen = math.hypot(wdx, wdy)
                if wlen < 1.0:
                    continue
                w_ux, w_uy = wdx / wlen, wdy / wlen
                w_u: Point2D = (w_ux, w_uy)
                # (w_uy, -w_ux) matches mesher.rs +n offset after Y-flip.
                n_wall_x, n_wall_y = w_uy, -w_ux
                if abs(n_wall_x * u_shed[0] + n_wall_y * u_shed[1]) <= 0.85:
                    continue

                out_sign = 1.0 if (n_wall_x * (-u_shed[0]) + n_wall_y * (-u_shed[1])) >= 0.0 else -1.0
                out_dir: Point2D = (out_sign * n_wall_x, out_sign * n_wall_y)
                d_outer = 0.5 * pw.width
                d_inner = -0.5 * pw.width
                d_mid = 0.0

                min_out_d = min(
                    (pt[0] - pw.start[0]) * out_dir[0] + (pt[1] - pw.start[1]) * out_dir[1]
                    for pt in shed_poly
                )
                if min_out_d >= d_mid - 1.0:
                    continue

                mid_origin: Point2D = (
                    pw.start[0] + d_mid * out_dir[0],
                    pw.start[1] + d_mid * out_dir[1],
                )
                intervals = _intersect_line_with_polygon_intervals_2d(
                    mid_origin, w_u, shed_poly
                )
                for s_lo, s_hi in intervals:
                    ws0 = max(0.0, s_lo)
                    ws1 = min(wlen, s_hi)
                    if ws1 - ws0 < 6.0:
                        continue
                    s_mid = 0.5 * (ws0 + ws1)
                    base_x = pw.start[0] + s_mid * w_ux
                    base_y = pw.start[1] + s_mid * w_uy
                    pmx = base_x + d_mid * out_dir[0]
                    pmy = base_y + d_mid * out_dir[1]
                    z_shed_mid = a_s * pmx + b_s * pmy + c_s

                    matched_main = False
                    contain_tol = max(pw.width, 6.0) + 2.0
                    for f_poly, (a_m, b_m, c_m) in main_facet_planes:
                        if not _facet_contains_2d(pmx, pmy, f_poly, tol_in=contain_tol):
                            continue
                        slope_in = a_m * (-out_dir[0]) + b_m * (-out_dir[1])
                        if slope_in <= 1e-4:
                            continue
                        if a_m * u_shed[0] + b_m * u_shed[1] <= s_shed + 1e-5:
                            continue
                        z_main_mid = a_m * pmx + b_m * pmy + c_m
                        if z_shed_mid > z_main_mid + 0.25:
                            matched_main = True
                            break
                    if not matched_main:
                        continue

                    pox = base_x + d_outer * out_dir[0]
                    poy = base_y + d_outer * out_dir[1]
                    pix = base_x + d_inner * out_dir[0]
                    piy = base_y + d_inner * out_dir[1]
                    z_shed_outer = a_s * pox + b_s * poy + c_s
                    z_shed_inner = a_s * pix + b_s * piy + c_s
                    z_shed_at_wall = min(
                        max(z_shed_outer, z_shed_inner),
                        min(z_shed_outer, z_shed_inner) + 6.0,
                    )

                    clip_lo, clip_hi = s_lo, s_hi
                    porch_s_range: tuple[float, float] | None = None
                    porch_d_near: float | None = None
                    if len(room_pts_clean) >= 3:
                        r_projs = [
                            (rp[0] - pw.start[0]) * w_ux + (rp[1] - pw.start[1]) * w_uy
                            for rp in room_pts_clean
                        ]
                        r_d_projs = [
                            (rp[0] - pw.start[0]) * out_dir[0] + (
                                (rp[1] - pw.start[1]) * out_dir[1]
                            )
                            for rp in room_pts_clean
                        ]
                        r_lo, r_hi = min(r_projs), max(r_projs)
                        if min(ws1, r_hi) - max(ws0, r_lo) >= 1.0:
                            porch_s_range = (r_lo, r_hi)
                            porch_d_near = min(r_d_projs)
                    room_s_range = porch_s_range if flat_ceil_z is not None else None
                    end_tol = max(pw.width, 6.0) + 1.0
                    ref_lo, ref_hi = porch_s_range if porch_s_range is not None else (s_lo, s_hi)
                    at_start = ref_lo <= end_tol
                    at_end = ref_hi >= wlen - end_tol
                    if at_start:
                        clip_lo = min(s_lo, -1e4)
                    elif room_s_range is not None:
                        clip_lo = max(s_lo, room_s_range[0])
                    if at_end:
                        clip_hi = max(s_hi, wlen + 1e4)
                    elif room_s_range is not None:
                        clip_hi = min(s_hi, room_s_range[1])

                    tie_ins.append(
                        _ShedMainWallTieIn(
                            shed_idx=shed_idx,
                            main_idx=main_idx,
                            wall=pw,
                            w_len=wlen,
                            w_u=w_u,
                            out_dir=out_dir,
                            d_inner=d_inner,
                            d_mid=d_mid,
                            d_outer=d_outer,
                            s_lo=s_lo,
                            s_hi=s_hi,
                            clip_lo=clip_lo,
                            clip_hi=clip_hi,
                            shed_plane=shed_plane,
                            shed_poly=tuple(shed_poly),
                            z_shed_at_wall=z_shed_at_wall,
                            flat_ceil_z=flat_ceil_z,
                            room_s_range=room_s_range,
                            porch_s_range=porch_s_range,
                            porch_d_near=porch_d_near,
                            at_start=at_start,
                            at_end=at_end,
                        )
                    )
    return tie_ins


def _find_adjacent_gable_wall(
    project: ParsedProject,
    main_wall: ParsedWall,
    at_start: bool,
    w_u: Point2D,
    out_dir: Point2D,
    default_lvl_id: str,
) -> tuple[ParsedWall | None, float, float]:
    """Return ``(wall, s_mid, s_outer)`` for an exterior gable wall meeting ``main_wall``'s end."""
    corner = main_wall.start if at_start else main_wall.end
    s_default = 0.0 if at_start else math.hypot(
        main_wall.end[0] - main_wall.start[0], main_wall.end[1] - main_wall.start[1]
    )
    target_lvl = main_wall.level_id or default_lvl_id
    best: tuple[float, ParsedWall, float, float] | None = None

    for gw in project.walls:
        if gw.symbolic or gw.is_curved or not gw.exterior_wall:
            continue
        if gw.identifier == main_wall.identifier:
            continue
        if (gw.level_id or default_lvl_id) != target_lvl:
            continue
        gdx = gw.end[0] - gw.start[0]
        gdy = gw.end[1] - gw.start[1]
        glen = math.hypot(gdx, gdy)
        if glen < 6.0:
            continue
        g_ux, g_uy = gdx / glen, gdy / glen
        if abs(g_ux * w_u[0] + g_uy * w_u[1]) >= 0.25:
            continue
        dist, t_proj = _dist_pt_to_seg_2d(corner, gw.start, gw.end)
        if dist > max(gw.width, main_wall.width, 6.0) + 4.0:
            continue
        # Ensure the wall extends inward along -out_dir from the main wall.
        in_s0 = (gw.start[0] - corner[0]) * (-out_dir[0]) + (
            (gw.start[1] - corner[1]) * (-out_dir[1])
        )
        in_e0 = (gw.end[0] - corner[0]) * (-out_dir[0]) + (
            (gw.end[1] - corner[1]) * (-out_dir[1])
        )
        if max(in_s0, in_e0) < 6.0:
            continue
        # (g_uy, -g_ux) matches mesher.rs +n thickness offset after Y-flip.
        n_gx, n_gy = g_uy, -g_ux
        proj_pt = (gw.start[0] + t_proj * gdx, gw.start[1] + t_proj * gdy)
        s0 = (proj_pt[0] - main_wall.start[0]) * w_u[0] + (
            proj_pt[1] - main_wall.start[1]
        ) * w_u[1]
        half_proj = 0.5 * gw.width * abs(n_gx * w_u[0] + n_gy * w_u[1])
        s_mid = s0
        s_outer = s0 - half_proj if at_start else s0 + half_proj
        if best is None or dist < best[0]:
            best = (dist, gw, s_mid, s_outer)

    if best is None:
        return (None, s_default, s_default)
    return (best[1], best[2], best[3])


def _compute_shed_main_d_tie(
    tie: _ShedMainWallTieIn,
    s_val: float,
    a_m: float,
    b_m: float,
    c_m: float,
) -> float | None:
    """Return ``d`` along ``tie.out_dir`` at station ``s_val`` where shed and main planes meet."""
    a_s, b_s, c_s = tie.shed_plane
    ox, oy = tie.out_dir
    denom = (a_s - a_m) * ox + (b_s - b_m) * oy
    if denom <= 1e-5:
        return None
    px = tie.wall.start[0] + s_val * tie.w_u[0]
    py = tie.wall.start[1] + s_val * tie.w_u[1]
    z_s0 = a_s * px + b_s * py + c_s
    z_m0 = a_m * px + b_m * py + c_m
    return (z_m0 - z_s0) / denom


def _clip_main_roofs_under_shed_tie_ins(
    project: ParsedProject,
    solved_roofs: list[SolvedRoofGeometry],
) -> list[SolvedRoofGeometry]:
    """Clip main-roof overhangs under tied-in shed roofs and add cheek siding infills."""
    tie_ins = _iter_shed_main_wall_tie_ins(project, solved_roofs)
    if not tie_ins:
        return solved_roofs

    default_lvl_id = project.levels[0].id
    pre_clip_planes: list[list[tuple[list[Point2D], tuple[float, float, float]]]] = []
    for srf in solved_roofs:
        flist: list[tuple[list[Point2D], tuple[float, float, float]]] = []
        for fc in srf.facets:
            pl = _facet_plane_equation(fc.vertices_3d)
            fpoly = _clean_polygon_pts([(v[0], v[1]) for v in fc.vertices_3d], tol=0.25)
            if pl is not None and len(fpoly) >= 3:
                flist.append((fpoly, pl))
        pre_clip_planes.append(flist)

    tie_by_main: dict[int, list[_ShedMainWallTieIn]] = {}
    for item in tie_ins:
        tie_by_main.setdefault(item.main_idx, []).append(item)

    result = list(solved_roofs)
    for main_idx, main_ties in tie_by_main.items():
        solved = result[main_idx]
        new_facets: list[SolvedRoofFacet] = []
        changed = False
        for facet in solved.facets:
            plane = _facet_plane_equation(facet.vertices_3d)
            poly_xy = _clean_polygon_pts(
                [(v[0], v[1]) for v in facet.vertices_3d], tol=0.25
            )
            if plane is None or len(poly_xy) < 3:
                new_facets.append(facet)
                continue
            a_m, b_m, c_m = plane
            polys_xy = [poly_xy]
            facet_changed = False
            for tie in main_ties:
                slope_in = a_m * (-tie.out_dir[0]) + b_m * (-tie.out_dir[1])
                if slope_in <= 1e-4:
                    continue
                s_mid = 0.5 * (max(0.0, tie.s_lo) + min(tie.w_len, tie.s_hi))
                pmx = tie.wall.start[0] + s_mid * tie.w_u[0] + tie.d_mid * tie.out_dir[0]
                pmy = tie.wall.start[1] + s_mid * tie.w_u[1] + tie.d_mid * tie.out_dir[1]
                a_s, b_s, c_s = tie.shed_plane
                if (a_s * pmx + b_s * pmy + c_s) <= (a_m * pmx + b_m * pmy + c_m) + 0.25:
                    continue

                strip_cuts: list[tuple[float, float, float]] = [
                    (tie.clip_lo, tie.clip_hi, tie.d_mid)
                ]
                for is_start, is_flush in ((True, tie.at_start), (False, tie.at_end)):
                    if not is_flush:
                        continue
                    _, g_mid, _ = _find_adjacent_gable_wall(
                        project, tie.wall, is_start, tie.w_u, tie.out_dir, default_lvl_id
                    )
                    d_tie = _compute_shed_main_d_tie(tie, g_mid, a_m, b_m, c_m)
                    if d_tie is None or d_tie >= tie.d_mid - 0.5:
                        continue
                    pt_x = tie.wall.start[0] + g_mid * tie.w_u[0] + d_tie * tie.out_dir[0]
                    pt_y = tie.wall.start[1] + g_mid * tie.w_u[1] + d_tie * tie.out_dir[1]
                    if not _facet_contains_2d(
                        pt_x, pt_y, poly_xy, tol_in=max(tie.wall.width, 12.0)
                    ):
                        continue
                    if is_start:
                        strip_cuts.append((-1e4, g_mid, d_tie))
                    else:
                        strip_cuts.append((g_mid, tie.w_len + 1e4, d_tie))

                wx0, wy0 = tie.wall.start
                wux, wuy = tie.w_u
                ox, oy = tie.out_dir
                next_polys: list[list[Point2D]] = []
                for sub_xy in polys_xy:
                    poly_sd = [
                        (
                            (px - wx0) * wux + (py - wy0) * wuy,
                            (px - wx0) * ox + (py - wy0) * oy,
                        )
                        for px, py in sub_xy
                    ]
                    cur_sds = [poly_sd]
                    for sc_lo, sc_hi, sc_d in strip_cuts:
                        step_out: list[list[Point2D]] = []
                        for piece in cur_sds:
                            res_pieces = _subtract_half_strip_2d(
                                piece, sc_lo, sc_hi, sc_d
                            )
                            if len(res_pieces) != 1 or res_pieces[0] != piece:
                                facet_changed = True
                                changed = True
                            step_out.extend(res_pieces)
                        cur_sds = step_out
                    for c_sd in cur_sds:
                        c_xy = [
                            (
                                wx0 + s_val * wux + d_val * ox,
                                wy0 + s_val * wuy + d_val * oy,
                            )
                            for s_val, d_val in c_sd
                        ]
                        next_polys.append(c_xy)
                polys_xy = next_polys

            if not facet_changed:
                new_facets.append(facet)
                continue
            for p_xy in polys_xy:
                if len(p_xy) >= 3:
                    lifted = [(x, y, a_m * x + b_m * y + c_m) for x, y in p_xy]
                    new_facets.append(
                        SolvedRoofFacet(vertices_3d=lifted, pitch_rise=facet.pitch_rise)
                    )
        if changed:
            result[main_idx] = SolvedRoofGeometry(
                roof_id=solved.roof_id,
                level_id=solved.level_id,
                material=solved.material,
                facets=new_facets,
                gable_infills=list(solved.gable_infills),
            )
    return _append_shed_tie_in_cheek_infills(project, result, tie_ins, pre_clip_planes)


def _wall_exterior_finish_and_color(
    wall: ParsedWall,
) -> tuple[str, RgbColor | None] | None:
    """Return ``(finish, color)`` for the exterior side of ``wall``, or ``None`` if drywall."""
    lf = (wall.left_finish or "").strip()
    rf = (wall.right_finish or "").strip()
    ext = (wall.exterior_finish or "").strip()
    lf_dry = (not lf) or lf.lower() == "drywall"
    rf_dry = (not rf) or rf.lower() == "drywall"

    if lf_dry and not rf_dry:
        return (rf, wall.right_color)
    if rf_dry and not lf_dry:
        return (lf, wall.left_color)
    if ext and ext.lower() != "drywall":
        ext_low = ext.lower()
        if rf.lower() == ext_low:
            return (rf, wall.right_color)
        if lf.lower() == ext_low:
            return (lf, wall.left_color)
        col = wall.right_color if wall.right_color is not None else wall.left_color
        return (ext, col)
    if not rf_dry:
        return (rf, wall.right_color)
    if not lf_dry:
        return (lf, wall.left_color)
    return None


def _pick_exterior_siding_finish_and_color(
    project: ParsedProject, *walls: ParsedWall | None
) -> tuple[str, RgbColor | None]:
    """Return non-drywall exterior siding finish and RGB tint from ``walls`` or project walls."""
    for wall in walls:
        if wall is None:
            continue
        resolved = _wall_exterior_finish_and_color(wall)
        if resolved is not None:
            return resolved
    for pw in project.walls:
        if pw.symbolic or not pw.exterior_wall:
            continue
        resolved = _wall_exterior_finish_and_color(pw)
        if resolved is not None:
            return resolved
    return ("Vinyl Siding", None)


def _append_shed_tie_in_cheek_infills(
    project: ParsedProject,
    solved_roofs: list[SolvedRoofGeometry],
    tie_ins: list[_ShedMainWallTieIn],
    main_facet_planes_by_idx: list[list[tuple[list[Point2D], tuple[float, float, float]]]],
) -> list[SolvedRoofGeometry]:
    """Close triangular cheek spaces between main roofs and tied-in porch shed roofs."""
    if not tie_ins or not project.levels:
        return solved_roofs

    level_by_id = {lvl.id: lvl for lvl in project.levels}
    default_lvl = project.levels[0]
    result = list(solved_roofs)
    added_by_shed: dict[int, list[SolvedGableInfill]] = {}

    for tie in tie_ins:
        shed_solved = result[tie.shed_idx]
        a_s, b_s, c_s = tie.shed_plane
        s_shed = math.hypot(a_s, b_s)
        u_shed = (a_s / s_shed, b_s / s_shed)
        ox, oy = tie.out_dir
        wux, wuy = tie.w_u
        main_planes = main_facet_planes_by_idx[tie.main_idx]
        wall_lvl = level_by_id.get(tie.wall.level_id, default_lvl)
        wall_top_z = wall_lvl.elevation + max(tie.wall.height, tie.wall.height_at_end)
        ext_z_top = wall_top_z
        if tie.flat_ceil_z is not None:
            ext_z_top = max(wall_top_z, min(tie.flat_ceil_z, tie.z_shed_at_wall))
        else:
            ext_z_top = max(wall_top_z, tie.z_shed_at_wall)

        for is_start in (True, False):
            in_s_sign = 1.0 if is_start else -1.0
            is_flush = tie.at_start if is_start else tie.at_end
            if not is_flush and (
                tie.flat_ceil_z is None or tie.porch_s_range is None
            ):
                continue

            gw: ParsedWall | None = None
            wall_id = tie.wall.identifier
            if is_flush:
                gw, s_mid, _s_outer = _find_adjacent_gable_wall(
                    project, tie.wall, is_start, tie.w_u, tie.out_dir, default_lvl.id
                )
                thick = gw.width if gw is not None else tie.wall.width
                if gw is not None:
                    wall_id = gw.identifier
                s_face = s_mid
                d_end = tie.d_outer
            else:
                assert tie.porch_s_range is not None
                s_edge = tie.porch_s_range[0] if is_start else tie.porch_s_range[1]
                thick = 6.0
                s_face = s_edge + in_s_sign * 0.5 * thick
                d_end = (
                    tie.porch_d_near
                    if tie.porch_d_near is not None
                    else tie.d_mid
                )

            base_x = tie.wall.start[0] + s_face * wux
            base_y = tie.wall.start[1] + s_face * wuy
            pmx = base_x + tie.d_mid * ox
            pmy = base_y + tie.d_mid * oy
            contain_tol = max(tie.wall.width, 12.0)

            matched_plane: tuple[float, float, float] | None = None
            d_tie_val: float | None = None
            for f_poly, pl in main_planes:
                a_m, b_m, c_m = pl
                if a_m * (-ox) + b_m * (-oy) <= 1e-4:
                    continue
                if a_m * u_shed[0] + b_m * u_shed[1] <= s_shed + 1e-5:
                    continue
                if not _facet_contains_2d(pmx, pmy, f_poly, tol_in=contain_tol):
                    continue
                cand_d = _compute_shed_main_d_tie(tie, s_face, a_m, b_m, c_m)
                if cand_d is None or cand_d >= d_end - 0.5:
                    continue
                ptx = base_x + cand_d * ox
                pty = base_y + cand_d * oy
                if not _facet_contains_2d(ptx, pty, f_poly, tol_in=contain_tol):
                    continue
                matched_plane = pl
                d_tie_val = cand_d
                break

            if matched_plane is None or d_tie_val is None:
                continue

            # Clamp d_tie to the solved shed roof polygon along s = s_face.
            shed_d_ints = _intersect_line_with_polygon_intervals_2d(
                (base_x, base_y), tie.out_dir, list(tie.shed_poly)
            )
            if shed_d_ints:
                d_tie_val = max(d_tie_val, min(iv[0] for iv in shed_d_ints))
            if d_tie_val >= d_end - 0.5:
                continue

            a_m, b_m, c_m = matched_plane

            def _z_shed_at_d(dv: float) -> float:
                qx = base_x + dv * ox
                qy = base_y + dv * oy
                return a_s * qx + b_s * qy + c_s

            def _z_main_at_d(dv: float) -> float:
                qx = base_x + dv * ox
                qy = base_y + dv * oy
                return a_m * qx + b_m * qy + c_m

            # Skip if an existing taller wall along this rake already encloses the cheek.
            d_check = 0.5 * (d_tie_val + d_end)
            chk_x = base_x + d_check * ox
            chk_y = base_y + d_check * oy
            z_shed_chk = _z_shed_at_d(d_check)
            already_covered = False
            for ow in project.walls:
                if ow.symbolic or ow.is_curved:
                    continue
                odx = ow.end[0] - ow.start[0]
                ody = ow.end[1] - ow.start[1]
                olen = math.hypot(odx, ody)
                if olen <= 1.0:
                    continue
                if abs((odx / olen) * wux + (ody / olen) * wuy) >= 0.25:
                    continue
                dist_o, _ = _dist_pt_to_seg_2d((chk_x, chk_y), ow.start, ow.end)
                if dist_o > max(ow.width, 6.0) + 2.0:
                    continue
                o_lvl = level_by_id.get(ow.level_id, default_lvl)
                o_top = o_lvl.elevation + max(ow.height, ow.height_at_end)
                if o_top >= z_shed_chk + 0.5:
                    already_covered = True
                    break
            if already_covered:
                continue

            # Build piecewise d intervals splitting at d_inner (wall extension zone) and z_main==z_floor.
            splits_d = [d_tie_val]
            if d_tie_val + 0.5 < tie.d_inner < d_end - 0.5:
                splits_d.append(tie.d_inner)
            splits_d.append(d_end)

            d_spans: list[tuple[float, float, float]] = []
            slope_m_d = a_m * ox + b_m * oy
            for da, db in zip(splits_d[:-1], splits_d[1:]):
                if db - da <= 0.5:
                    continue
                z_floor = wall_top_z if db <= tie.d_inner + 1e-4 else ext_z_top
                za_m = _z_main_at_d(da)
                zb_m = _z_main_at_d(db)
                c1 = za_m > z_floor + 0.25 and zb_m < z_floor - 0.25
                c2 = za_m < z_floor - 0.25 and zb_m > z_floor + 0.25
                if abs(slope_m_d) > 1e-5 and (c1 or c2):
                    d_knee = da + (z_floor - za_m) / slope_m_d
                    if da + 0.5 < d_knee < db - 0.5:
                        d_spans.append((da, d_knee, z_floor))
                        d_spans.append((d_knee, db, z_floor))
                        continue
                d_spans.append((da, db, z_floor))

            ext_fin, ext_col = _pick_exterior_siding_finish_and_color(project, gw, tie.wall)
            in_s_sign = 1.0 if is_start else -1.0
            in_x, in_y = in_s_sign * wux, in_s_sign * wuy
            # Standard orientation runs along +out_dir; reverse when mesher +n points outward.
            flip_dir = (oy * in_x - ox * in_y) < 0.0
            bucket = added_by_shed.setdefault(tie.shed_idx, [])

            for da, db, z_floor in d_spans:
                z0_bot = max(_z_main_at_d(da), z_floor)
                z1_bot = max(_z_main_at_d(db), z_floor)
                z0_top = _z_shed_at_d(da)
                z1_top = _z_shed_at_d(db)
                pa = (base_x + da * ox, base_y + da * oy)
                pb = (base_x + db * ox, base_y + db * oy)
                if flip_dir:
                    pa, pb = pb, pa
                    z0_bot, z1_bot = z1_bot, z0_bot
                    z0_top, z1_top = z1_top, z0_top
                _append_vertical_trapezoid_infills(
                    bucket,
                    p_start=pa,
                    p_end=pb,
                    z0_bot=z0_bot,
                    z1_bot=z1_bot,
                    z0_top=z0_top,
                    z1_top=z1_top,
                    thickness=thick,
                    level_id=shed_solved.level_id or default_lvl.id,
                    wall_id=wall_id,
                    exterior_finish=ext_fin,
                    color=ext_col,
                )

    for shed_idx, extra in added_by_shed.items():
        if not extra:
            continue
        cur = result[shed_idx]
        result[shed_idx] = SolvedRoofGeometry(
            roof_id=cur.roof_id,
            level_id=cur.level_id,
            material=cur.material,
            facets=list(cur.facets),
            gable_infills=list(cur.gable_infills) + extra,
        )
    return result


def compute_shed_tie_in_wall_extensions(
    project: ParsedProject,
    solved_roofs: list[SolvedRoofGeometry],
) -> list[SolvedWallExtension]:
    """Compute exterior wall extensions up to flat porch ceiling or tied-in shed roof soffit."""
    tie_ins = _iter_shed_main_wall_tie_ins(project, solved_roofs)
    if not tie_ins:
        return []

    level_by_id = {lvl.id: lvl for lvl in project.levels}
    default_lvl = project.levels[0]
    raw_exts: list[SolvedWallExtension] = []
    for tie in tie_ins:
        pw = tie.wall
        if abs(pw.height - pw.height_at_end) > 2.0:
            continue
        pw_lvl = level_by_id.get(pw.level_id, default_lvl)
        z_wall_top = pw_lvl.elevation + max(pw.height, pw.height_at_end)
        if tie.flat_ceil_z is not None:
            z_target = min(tie.flat_ceil_z, tie.z_shed_at_wall)
            if tie.room_s_range is not None:
                ws0 = max(0.0, tie.s_lo, tie.room_s_range[0])
                ws1 = min(tie.w_len, tie.s_hi, tie.room_s_range[1])
            else:
                ws0 = max(0.0, tie.s_lo)
                ws1 = min(tie.w_len, tie.s_hi)
        else:
            z_target = tie.z_shed_at_wall
            ws0 = max(0.0, tie.s_lo)
            ws1 = min(tie.w_len, tie.s_hi)

        if ws1 - ws0 < 1.0 or z_target <= z_wall_top + 0.25:
            continue
        p_start = (
            pw.start[0] + ws0 * tie.w_u[0],
            pw.start[1] + ws0 * tie.w_u[1],
        )
        p_end = (
            pw.start[0] + ws1 * tie.w_u[0],
            pw.start[1] + ws1 * tie.w_u[1],
        )
        shed_roof = project.roofs[tie.shed_idx]
        raw_exts.append(
            SolvedWallExtension(
                wall_id=pw.identifier,
                shed_roof_id=shed_roof.identifier,
                level_id=pw.level_id or default_lvl.id,
                p_start=p_start,
                p_end=p_end,
                s_start=ws0,
                s_end=ws1,
                wall_length=tie.w_len,
                z_bottom=z_wall_top,
                z_top=z_target,
                thickness=pw.width,
            )
        )

    # Deduplicate/merge overlapping extensions along the same wall, keeping highest z_top.
    by_wall: dict[str, list[SolvedWallExtension]] = {}
    for ext in raw_exts:
        by_wall.setdefault(ext.wall_id, []).append(ext)

    wall_by_id = {w.identifier: w for w in project.walls if not w.symbolic}
    extensions: list[SolvedWallExtension] = []
    for wid, exts in by_wall.items():
        exts.sort(key=lambda item: (item.s_start, item.s_end))
        pw = wall_by_id[wid]
        w_dx = pw.end[0] - pw.start[0]
        w_dy = pw.end[1] - pw.start[1]
        w_len = math.hypot(w_dx, w_dy)
        w_ux, w_uy = w_dx / w_len, w_dy / w_len
        merged: list[SolvedWallExtension] = []
        for ext in exts:
            if merged and ext.s_start < merged[-1].s_end - 0.1:
                prev = merged[-1]
                s0 = min(prev.s_start, ext.s_start)
                s1 = max(prev.s_end, ext.s_end)
                merged[-1] = SolvedWallExtension(
                    wall_id=wid,
                    shed_roof_id=prev.shed_roof_id,
                    level_id=prev.level_id,
                    p_start=(pw.start[0] + s0 * w_ux, pw.start[1] + s0 * w_uy),
                    p_end=(pw.start[0] + s1 * w_ux, pw.start[1] + s1 * w_uy),
                    s_start=s0,
                    s_end=s1,
                    wall_length=prev.wall_length,
                    z_bottom=min(prev.z_bottom, ext.z_bottom),
                    z_top=max(prev.z_top, ext.z_top),
                    thickness=prev.thickness,
                )
            else:
                merged.append(ext)
        extensions.extend(merged)
    return extensions


def _facet_plane_equation(verts_3d: list[Point3D]) -> tuple[float, float, float] | None:
    """Return plane coefficients ``(a, b, c)`` with ``z = a*x + b*y + c`` (inches)."""
    if len(verts_3d) < 3:
        return None
    p0 = verts_3d[0]
    best_nz = 0.0
    best_n: tuple[float, float, float] | None = None
    for i in range(1, len(verts_3d) - 1):
        p1 = verts_3d[i]
        p2 = verts_3d[i + 1]
        ux, uy, uz = p1[0] - p0[0], p1[1] - p0[1], p1[2] - p0[2]
        vx, vy, vz = p2[0] - p0[0], p2[1] - p0[1], p2[2] - p0[2]
        nx = uy * vz - uz * vy
        ny = uz * vx - ux * vz
        nz = ux * vy - uy * vx
        if abs(nz) > abs(best_nz):
            best_nz = nz
            best_n = (nx, ny, nz)
    if best_n is None or abs(best_nz) < 1e-6:
        return None
    nx, ny, nz = best_n
    a = -nx / nz
    b = -ny / nz
    c = (nx * p0[0] + ny * p0[1] + nz * p0[2]) / nz
    return (a, b, c)


def _clip_convex_by_plane_z(
    poly: list[Point2D],
    a: float,
    b: float,
    c: float,
    z_flat: float,
    *,
    keep_below: bool,
) -> list[Point2D]:
    """Clip convex 2D polygon against half-space ``z_plane <= z_flat`` or ``>= z_flat``."""
    if len(poly) < 3:
        return []
    out: list[Point2D] = []
    prev = poly[-1]
    prev_d = a * prev[0] + b * prev[1] + c - z_flat
    prev_in = (prev_d <= 1e-6) if keep_below else (prev_d >= -1e-6)
    for cur in poly:
        cur_d = a * cur[0] + b * cur[1] + c - z_flat
        cur_in = (cur_d <= 1e-6) if keep_below else (cur_d >= -1e-6)
        if cur_in != prev_in and abs(prev_d - cur_d) > 1e-9:
            t = max(0.0, min(1.0, prev_d / (prev_d - cur_d)))
            out.append((
                prev[0] + t * (cur[0] - prev[0]),
                prev[1] + t * (cur[1] - prev[1]),
            ))
        if cur_in:
            out.append(cur)
        prev, prev_d, prev_in = cur, cur_d, cur_in
    return _clean_polygon_pts(out, tol=0.05)


def _clamp_z_under_roofs(
    x: float,
    y: float,
    z_in: float,
    level_roof_planes: list[tuple[list[Point2D], tuple[float, float, float]]],
) -> float:
    """Clamp ceiling Z at ``(x, y)`` cleanly below any overlying roof plane."""
    best = z_in
    for f_poly, (a, b, c) in level_roof_planes:
        if _facet_contains_2d(x, y, f_poly, tol_in=1.0):
            z_roof = a * x + b * y + c - 0.5
            if z_roof < best:
                best = z_roof
    return best


def _clip_convex_by_line_halfplane(
    poly: list[Point2D],
    a: Point2D,
    b: Point2D,
    *,
    keep_left: bool,
) -> list[Point2D]:
    """Clip a 2D polygon against the closed half-plane left (or right) of ``a -> b`` (inches)."""
    if len(poly) < 3:
        return []
    ex = b[0] - a[0]
    ey = b[1] - a[1]
    elen = math.hypot(ex, ey)
    if elen <= 1e-9:
        return list(poly)
    tol = 1e-7 * elen

    def _inside(p: Point2D) -> bool:
        cross = ex * (p[1] - a[1]) - ey * (p[0] - a[0])
        return cross >= -tol if keep_left else cross <= tol

    def _intersect(p1: Point2D, p2: Point2D) -> Point2D:
        x1, y1 = p1
        x2, y2 = p2
        x3, y3 = a
        x4, y4 = b
        den = (x1 - x2) * (y3 - y4) - (y1 - y2) * (x3 - x4)
        if abs(den) < 1e-12:
            return p2
        t = ((x1 - x3) * (y3 - y4) - (y1 - y3) * (x3 - x4)) / den
        t = max(0.0, min(1.0, t))
        return (x1 + t * (x2 - x1), y1 + t * (y2 - y1))

    out: list[Point2D] = []
    prev = poly[-1]
    for cur in poly:
        cur_in = _inside(cur)
        prev_in = _inside(prev)
        if cur_in:
            if not prev_in:
                out.append(_intersect(prev, cur))
            out.append(cur)
        elif prev_in:
            out.append(_intersect(prev, cur))
        prev = cur
    return _clean_polygon_pts(out, tol=0.05)


def _subtract_convex_from_convex_list(
    pieces: list[list[Point2D]],
    clip: list[Point2D],
) -> list[list[Point2D]]:
    """Subtract convex ``clip`` from convex ``pieces``, returning disjoint convex pieces."""
    clean_clip = _clean_polygon_pts(clip, tol=0.05)
    if len(clean_clip) < 3 or polygon_area(clean_clip) <= 1.0:
        return list(pieces)
    if _polygon_signed_area_2d(clean_clip) < 0.0:
        clean_clip = list(reversed(clean_clip))

    out: list[list[Point2D]] = []
    n_clip = len(clean_clip)
    for subject in pieces:
        rem = _clean_polygon_pts(subject, tol=0.05)
        if len(rem) < 3 or polygon_area(rem) <= 1.0:
            continue
        for i in range(n_clip):
            a = clean_clip[i]
            b = clean_clip[(i + 1) % n_clip]
            outside = _clip_convex_by_line_halfplane(rem, a, b, keep_left=False)
            if len(outside) >= 3 and polygon_area(outside) > 1.0:
                out.append(outside)
            rem = _clip_convex_by_line_halfplane(rem, a, b, keep_left=True)
            if len(rem) < 3 or polygon_area(rem) <= 1.0:
                break
    return out


def solve_room_ceiling_facets_3d(
    room: ParsedRoom,
    level_elevation: float,
    solved_roofs: list[SolvedRoofGeometry],
) -> list[list[Point3D]]:
    """Compute pitched or roof-clipped 3D ceiling facet polygons (inches) for ``room``.

    Supports ``"vaulted"`` (self-pitched interior vault with optional flat peak strip),
    ``"cathedral"`` (following overlying roof slopes), and roof-clipped ``"flat"`` /
    ``"dropped"`` ceilings. Returns ``[]`` for ``"none"``, ``"tray"``, and unclipped
    flat/dropped ceilings (rendered as horizontal slabs by the 3D mesher).
    """
    ctype = normalize_ceiling_type(room.ceiling_type)
    if ctype in ("none", "tray"):
        return []

    level_roofs = [sr for sr in solved_roofs if sr.level_id == room.level_id and sr.facets]
    roof_planes: list[tuple[list[Point2D], tuple[float, float, float]]] = []
    for sr in level_roofs:
        for facet in sr.facets:
            plane = _facet_plane_equation(facet.vertices_3d)
            if plane is None:
                continue
            f_2d = _clean_polygon_pts([(v[0], v[1]) for v in facet.vertices_3d], tol=0.25)
            if len(f_2d) >= 3:
                roof_planes.append((f_2d, plane))

    if ctype == "vaulted":
        facets_3d, _ = compute_vaulted_ceiling_facets_3d(
            room.points,
            base_z=level_elevation + room.height,
            pitch_rise=room.vault_pitch,
            direction=room.vault_direction,
            flat_peak_width=room.vault_flat_peak,
        )
        if not roof_planes:
            return facets_3d
        return [
            [(x, y, _clamp_z_under_roofs(x, y, z, roof_planes)) for x, y, z in poly]
            for poly in facets_3d
        ]

    if not roof_planes:
        return []

    room_clean = _clean_polygon_pts(room.points, tol=0.25)
    if len(room_clean) < 3:
        return []
    room_pieces = (
        [room_clean]
        if is_convex_polygon(room_clean)
        else triangulate_polygon(room_clean)
    )
    if not room_pieces:
        return []

    clipped_pieces: list[tuple[list[Point2D], tuple[float, float, float]]] = []
    for f_2d, plane in roof_planes:
        f_pieces = (
            [f_2d]
            if is_convex_polygon(f_2d)
            else triangulate_polygon(f_2d)
        )
        for r_poly in room_pieces:
            for f_poly in f_pieces:
                clipped = _clean_polygon_pts(clip_polygon_convex(r_poly, f_poly), tol=0.05)
                if len(clipped) >= 3 and polygon_area(clipped) > 1.0:
                    clipped_pieces.append((clipped, plane))

    if not clipped_pieces:
        return []

    if ctype == "cathedral":
        return [
            [(x, y, a * x + b * y + c) for x, y in poly]
            for poly, (a, b, c) in clipped_pieces
        ]

    eff_h = (
        effective_dropped_height(room.height, room.ceiling_drop)
        if ctype == "dropped"
        else room.height
    )
    z_flat = level_elevation + eff_h
    protrudes = any(
        (a * x + b * y + c) < z_flat - 1.0
        for poly, (a, b, c) in clipped_pieces
        for x, y in poly
    )
    if not protrudes:
        return []

    result: list[list[Point3D]] = []
    flat_remaining: list[list[Point2D]] = [list(poly) for poly in room_pieces]
    for poly, (a, b, c) in clipped_pieces:
        sloped_poly = _clip_convex_by_plane_z(poly, a, b, c, z_flat, keep_below=True)
        if len(sloped_poly) >= 3 and polygon_area(sloped_poly) > 1.0:
            result.append([(x, y, a * x + b * y + c) for x, y in sloped_poly])
            flat_remaining = _subtract_convex_from_convex_list(
                flat_remaining, sloped_poly
            )
    for flat_poly in flat_remaining:
        if len(flat_poly) >= 3 and polygon_area(flat_poly) > 1.0:
            result.append([(x, y, z_flat) for x, y in flat_poly])
    return result


def solve_room_ceiling_gable_walls_3d(
    room: ParsedRoom,
    level_elevation: float,
    solved_roofs: list[SolvedRoofGeometry],
) -> list[list[Point3D]]:
    """Return vertical interior gable wall closure polygons (inches) for ``vaulted`` rooms."""
    if normalize_ceiling_type(room.ceiling_type) != "vaulted":
        return []
    _, gable_walls = compute_vaulted_ceiling_facets_3d(
        room.points,
        base_z=level_elevation + room.height,
        pitch_rise=room.vault_pitch,
        direction=room.vault_direction,
        flat_peak_width=room.vault_flat_peak,
    )
    if not gable_walls:
        return []
    roof_planes: list[tuple[list[Point2D], tuple[float, float, float]]] = []
    for sr in solved_roofs:
        if sr.level_id != room.level_id:
            continue
        for facet in sr.facets:
            plane = _facet_plane_equation(facet.vertices_3d)
            if plane is None:
                continue
            f_2d = _clean_polygon_pts([(v[0], v[1]) for v in facet.vertices_3d], tol=0.25)
            if len(f_2d) >= 3:
                roof_planes.append((f_2d, plane))
    if not roof_planes:
        return gable_walls
    base_z = level_elevation + room.height
    return [
        [
            (x, y, z if z <= base_z + 0.1 else max(base_z, _clamp_z_under_roofs(x, y, z, roof_planes)))
            for x, y, z in poly
        ]
        for poly in gable_walls
    ]


def solve_column_roof_top_z(
    col: ParsedColumn,
    level_elevation: float,
    solved_roofs: Sequence[SolvedRoofGeometry],
    rooms: Sequence[ParsedRoom],
    beams: Sequence[ParsedBeam] = (),
    roof_thickness_in: float = 8.0,
) -> float | None:
    """Compute world top Z (inches) so a supporting post seats flush under overlying roofs.

    Returns ``None`` when ``col.fit_to_roof`` is disabled, no same-level solved roof
    covers the post footprint, or the post is inside a flat-ceilinged room below an
    attic cavity without reaching down into the living space.
    """
    if not getattr(col, "fit_to_roof", True):
        return None
    level_roofs = [sr for sr in solved_roofs if sr.level_id == col.level_id and sr.facets]
    if not level_roofs:
        return None

    facet_planes: list[tuple[list[Point2D], tuple[float, float, float]]] = []
    for sr in level_roofs:
        for facet in sr.facets:
            plane = _facet_plane_equation(facet.vertices_3d)
            if plane is None:
                continue
            f_2d = _clean_polygon_pts([(v[0], v[1]) for v in facet.vertices_3d], tol=0.25)
            if len(f_2d) >= 3:
                facet_planes.append((f_2d, plane))
    if not facet_planes:
        return None

    z_base = float(level_elevation) + float(col.base_elevation)
    shape = str(col.shape or "square").lower()
    w = max(0.5, float(col.width))
    d = w if shape in ("square", "round") else max(0.5, float(col.depth))
    samples: list[Point2D] = [(col.x, col.y)]
    if shape == "round":
        rad = 0.5 * w
        samples.extend([
            (col.x + rad, col.y),
            (col.x - rad, col.y),
            (col.x, col.y + rad),
            (col.x, col.y - rad),
        ])
    else:
        hw, hd = 0.5 * w, 0.5 * d
        ang = math.radians(float(col.rotation))
        ca, sa = math.cos(ang), math.sin(ang)
        for lx, ly in ((-hw, -hd), (hw, -hd), (hw, hd), (-hw, hd)):
            samples.append((col.x + lx * ca - ly * sa, col.y + lx * sa + ly * ca))

    sample_zs: list[float] = []
    for sx, sy in samples:
        covering_zs = []
        for f_poly, (a, b, c) in facet_planes:
            if _facet_contains_2d(sx, sy, f_poly, tol_in=1.0):
                z_val = a * sx + b * sy + c
                if z_val > z_base + 6.0:
                    covering_zs.append(z_val)
        if covering_zs:
            sample_zs.append(min(covering_zs))
    if not sample_zs:
        return None

    z_min = min(sample_zs)
    z_max = max(sample_zs)
    roof_target = min(z_max + 0.5, z_min + max(1.0, float(roof_thickness_in) - 1.5))

    for room in rooms:
        if room.level_id != col.level_id:
            continue
        r_ctype = normalize_ceiling_type(room.ceiling_type)
        if r_ctype not in ("flat", "dropped", "tray"):
            continue
        if len(room.points) < 3 or not _pt_in_poly_2d(col.x, col.y, room.points):
            continue
        in_hole = any(
            len(hole) >= 3 and _pt_in_poly_2d(col.x, col.y, hole)
            for hole in getattr(room, "holes", ())
        )
        if in_hole:
            continue
        ceil_h = (
            effective_dropped_height(room.height, room.ceiling_drop)
            if r_ctype == "dropped"
            else room.height
        )
        z_ceil = float(level_elevation) + float(ceil_h)
        if z_ceil > z_base + 6.0 and roof_target > z_ceil + 0.5:
            return None

    for beam in beams:
        if beam.level_id != col.level_id:
            continue
        if point_in_beam(beam, col.x, col.y, tolerance=0.5):
            beam_bot_z = float(level_elevation) + float(beam.elevation)
            if z_base + 6.0 < beam_bot_z < roof_target:
                roof_target = min(roof_target, beam_bot_z + 0.25)

    return roof_target


def solve_beam_roof_top_z(
    beam: ParsedBeam,
    level_elevation: float,
    solved_roofs: Sequence[SolvedRoofGeometry],
    rooms: Sequence[ParsedRoom],
    roof_thickness_in: float = 8.0,
) -> float | None:
    """Compute world top Z (inches) so a beam seats flush under overlying roofs or flat ceilings.

    Returns ``None`` when no same-level solved roof covers the beam footprint.
    All coordinates, elevations, and thicknesses are in inches.
    """
    level_roofs = [sr for sr in solved_roofs if sr.level_id == beam.level_id and sr.facets]
    if not level_roofs:
        return None

    facet_planes: list[tuple[list[Point2D], tuple[float, float, float]]] = []
    for sr in level_roofs:
        for facet in sr.facets:
            plane = _facet_plane_equation(facet.vertices_3d)
            if plane is None:
                continue
            f_2d = _clean_polygon_pts([(v[0], v[1]) for v in facet.vertices_3d], tol=0.25)
            if len(f_2d) >= 3:
                facet_planes.append((f_2d, plane))
    if not facet_planes:
        return None

    eff_start, eff_end = beam_effective_endpoints(beam)
    samples: list[Point2D] = list(beam_world_corners(beam))
    samples.extend((eff_start, eff_end))
    dx = eff_end[0] - eff_start[0]
    dy = eff_end[1] - eff_start[1]
    span = math.hypot(dx, dy)
    steps = max(2, int(math.ceil(span / 24.0)))
    for i in range(1, steps):
        frac = i / float(steps)
        samples.append((eff_start[0] + frac * dx, eff_start[1] + frac * dy))

    z_lvl = float(level_elevation)
    sample_zs: list[float] = []
    for sx, sy in samples:
        covering_zs: list[float] = []
        for f_poly, (a, b, c) in facet_planes:
            if _facet_contains_2d(sx, sy, f_poly, tol_in=1.0):
                z_val = a * sx + b * sy + c
                if z_val > z_lvl + 6.0:
                    covering_zs.append(z_val)
        if covering_zs:
            sample_zs.append(min(covering_zs))
    if not sample_zs:
        return None

    z_min = min(sample_zs)
    z_max = max(sample_zs)
    target_top = min(z_max + 0.25, z_min + max(1.0, float(roof_thickness_in) - 1.5))

    mid_x = 0.5 * (eff_start[0] + eff_end[0])
    mid_y = 0.5 * (eff_start[1] + eff_end[1])
    for room in rooms:
        if room.level_id != beam.level_id:
            continue
        r_ctype = normalize_ceiling_type(room.ceiling_type)
        if r_ctype not in ("flat", "dropped", "tray"):
            continue
        if len(room.points) < 3 or not _pt_in_poly_2d(mid_x, mid_y, room.points):
            continue
        in_hole = any(
            len(hole) >= 3 and _pt_in_poly_2d(mid_x, mid_y, hole)
            for hole in getattr(room, "holes", ())
        )
        if in_hole:
            continue
        ceil_h = (
            effective_dropped_height(room.height, room.ceiling_drop)
            if r_ctype == "dropped"
            else room.height
        )
        z_ceil = z_lvl + float(ceil_h)
        if z_ceil > z_lvl + 6.0:
            target_top = min(target_top, z_ceil)

    return target_top


def _l_stair_layout_in(
    total_steps: int,
    steps_before_landing: int,
    tread_depth: float,
    landing_depth: float,
    width: float,
    winder_count: int = 0,
) -> dict[str, float]:
    """Compute flight step counts and run lengths (inches) for an L-shaped stair."""
    winders = max(0, min(winder_count or 0, 5, max(total_steps - 2, 0)))
    flight_total = max(1, total_steps - winders)
    if 0 < steps_before_landing < flight_total:
        steps_before = steps_before_landing
    else:
        steps_before = flight_total // 2
    steps_after = flight_total - steps_before
    if winders > 0:
        run_before = steps_before * tread_depth
        run_after = steps_after * tread_depth
        actual_ld = width
    else:
        run_before = (steps_before - 1) * tread_depth if steps_before > 0 else 0.0
        run_after = (steps_after - 1) * tread_depth if steps_after > 0 else 0.0
        actual_ld = landing_depth
    return {
        "steps_before": float(steps_before),
        "steps_after": float(steps_after),
        "run_before": run_before,
        "run_after": run_after,
        "landing_depth": actual_ld,
        "winder_count": float(winders),
    }


def _winder_tread_polys_local(
    width: float, count: int, turn: str = "left"
) -> list[list[Point2D]]:
    """Return wedge polygons (inches) tiling a ``width x width`` turn square."""
    if count < 1:
        return []

    def _bpt(phi: float) -> Point2D:
        if phi <= math.pi / 4.0 + 1e-12:
            return (width, width * math.tan(phi))
        return (width / math.tan(phi), width)

    polys: list[list[Point2D]] = []
    for i in range(count):
        phi_hi = (math.pi / 2.0) * (1.0 - i / count)
        phi_lo = (math.pi / 2.0) * (1.0 - (i + 1) / count)
        pts: list[Point2D] = [(0.0, 0.0), _bpt(phi_hi)]
        if phi_lo < math.pi / 4.0 < phi_hi:
            pts.append((width, width))
        pts.append(_bpt(phi_lo))
        polys.append(pts)
    if turn == "right":
        polys = [[(u, width - v) for (u, v) in poly] for poly in polys]
    return polys


def _expand_convex_poly_2d(poly: list[Point2D], margin: float) -> list[Point2D]:
    if margin <= 1e-6 or len(poly) < 3:
        return poly
    pts = list(poly)
    if _polygon_signed_area_2d(pts) < 0:
        pts.reverse()
    n = len(pts)
    lines: list[Line2D] = []
    for i in range(n):
        x1, y1 = pts[i]
        x2, y2 = pts[(i + 1) % n]
        dx, dy = x2 - x1, y2 - y1
        d = math.hypot(dx, dy) or 1.0
        nx, ny = dy / d, -dx / d
        lines.append(
            ((x1 + nx * margin, y1 + ny * margin), (x2 + nx * margin, y2 + ny * margin))
        )
    out: list[Point2D] = []
    for i in range(n):
        p1, p2 = lines[i - 1]
        p3, p4 = lines[i]
        res = _line_intersect_2d(p1, p2, p3, p4)
        out.append((res[0], res[1]) if res is not None else p3)
    return out


def compute_stair_footprint_parts(stair: ParsedStair) -> list[list[Point2D]]:
    """Return a single clean, non-self-intersecting footprint polygon (inches) for ``stair``.

    Emitting one unified simple polygon (including ``opening_clearance``) rather than adjacent
    or overlapping sub-rectangles guarantees ``earcutr`` receives disjoint hole contours for
    3D floor and ceiling slab cutouts.
    """
    width = max(12.0, stair.width)
    hw = width / 2.0
    sx, sy = stair.start_point
    ang = stair.direction_angle
    ca, sa = math.cos(ang), math.sin(ang)
    margin = max(0.0, stair.opening_clearance)

    def _xf(pts: list[Point2D]) -> list[Point2D]:
        return [(sx + u * ca - v * sa, sy + u * sa + v * ca) for u, v in pts]

    def _rect(u0: float, v0: float, u1: float, v1: float) -> list[Point2D]:
        return [(u0, v0), (u1, v0), (u1, v1), (u0, v1)]

    stype = stair.stair_type
    if stype == "spiral":
        r = max(2.0, stair.inner_radius) + width + margin
        n = 32
        return [
            [
                (
                    sx + r * math.cos(2.0 * math.pi * i / n),
                    sy + r * math.sin(2.0 * math.pi * i / n),
                )
                for i in range(n)
            ]
        ]

    if stype == "l-shaped":
        lay = _l_stair_layout_in(
            stair.num_steps,
            stair.steps_before_landing,
            stair.tread_depth,
            stair.landing_depth,
            width,
            stair.winder_count,
        )
        rb, ra, ld = lay["run_before"], lay["run_after"], lay["landing_depth"]
        u0 = -margin
        u_end = rb + ld + margin
        u_turn = rb + ld - width - margin
        if ra <= 1e-6 or u_turn <= u0 + 1e-3:
            u_min = min(u0, u_turn) if ra > 1e-6 else u0
            if ra <= 1e-6:
                v0, v1 = -hw - margin, hw + margin
            elif stair.turn_direction == "left":
                v0, v1 = -hw - ra - margin, hw + margin
            else:
                v0, v1 = -hw - margin, hw + ra + margin
            return [_xf(_rect(u_min, v0, u_end, v1))]

        if stair.turn_direction == "left":
            v_pos = hw + margin
            v_mid = -hw - margin
            v_far = -hw - ra - margin
            local_poly = [
                (u0, v_pos),
                (u_end, v_pos),
                (u_end, v_far),
                (u_turn, v_far),
                (u_turn, v_mid),
                (u0, v_mid),
            ]
        else:
            v_neg = -hw - margin
            v_mid = hw + margin
            v_far = hw + ra + margin
            local_poly = [
                (u0, v_neg),
                (u_end, v_neg),
                (u_end, v_far),
                (u_turn, v_far),
                (u_turn, v_mid),
                (u0, v_mid),
            ]
        return [_xf(local_poly)]

    if stype == "u-shaped":
        ld = stair.landing_depth or width
        well = max(0.0, stair.inner_radius if stair.inner_radius != 6.0 else 0.0)
        total = stair.num_steps
        before = (
            stair.steps_before_landing
            if 0 < stair.steps_before_landing < total
            else total // 2
        )
        after = total - before
        rb = (before - 1) * stair.tread_depth if before > 0 else 0.0
        ra = (after - 1) * stair.tread_depth if after > 0 else 0.0
        u_end = rb + ld + margin
        u_f1 = -margin
        u_f2 = rb - ra - margin
        u_well = rb - margin

        # Emit an 8-vertex U-polygon only when the expanded inner well remains open.
        if well > 2.0 * margin + 1e-3 and u_well > max(u_f1, u_f2) + 1e-3:
            if stair.turn_direction == "left":
                local_poly = [
                    (u_f1, hw + margin),
                    (u_end, hw + margin),
                    (u_end, -hw - well - width - margin),
                    (u_f2, -hw - well - width - margin),
                    (u_f2, -hw - well + margin),
                    (u_well, -hw - well + margin),
                    (u_well, -hw - margin),
                    (u_f1, -hw - margin),
                ]
            else:
                local_poly = [
                    (u_f1, -hw - margin),
                    (u_end, -hw - margin),
                    (u_end, hw + well + width + margin),
                    (u_f2, hw + well + width + margin),
                    (u_f2, hw + well - margin),
                    (u_well, hw + well - margin),
                    (u_well, hw + margin),
                    (u_f1, hw + margin),
                ]
            return [_xf(local_poly)]

        if stair.turn_direction == "left":
            v1 = hw + margin
            v2 = -hw - well - width - margin
            v_mid = -hw - 0.5 * well
        else:
            v1 = -hw - margin
            v2 = hw + well + width + margin
            v_mid = hw + 0.5 * well

        if abs(u_f1 - u_f2) <= 1e-3:
            return [_xf(_rect(min(u_f1, u_f2), min(v1, v2), u_end, max(v1, v2)))]
        if u_f2 > u_f1:
            local_poly = [
                (u_f1, v1),
                (u_end, v1),
                (u_end, v2),
                (u_f2, v2),
                (u_f2, v_mid),
                (u_f1, v_mid),
            ]
        else:
            local_poly = [
                (u_f1, v1),
                (u_end, v1),
                (u_end, v2),
                (u_f2, v2),
                (u_f2, v1),
                (u_f1, v_mid),
            ]
        return [_xf(local_poly)]

    run = max(stair.tread_depth, stair.total_run)
    return [_xf(_rect(-margin, -hw - margin, run + margin, hw + margin))]


def _polys_overlap_2d(poly_a: list[Point2D], poly_b: list[Point2D]) -> bool:
    """Fast 2D overlap test (AABB + vertex/centroid containment + edge intersection)."""
    if len(poly_a) < 3 or len(poly_b) < 3:
        return False
    ax0, ax1 = min(p[0] for p in poly_a), max(p[0] for p in poly_a)
    ay0, ay1 = min(p[1] for p in poly_a), max(p[1] for p in poly_a)
    bx0, bx1 = min(p[0] for p in poly_b), max(p[0] for p in poly_b)
    by0, by1 = min(p[1] for p in poly_b), max(p[1] for p in poly_b)
    if ax1 < bx0 - 1e-3 or bx1 < ax0 - 1e-3 or ay1 < by0 - 1e-3 or by1 < ay0 - 1e-3:
        return False
    for pt in poly_a:
        if _pt_in_poly_2d(pt[0], pt[1], poly_b):
            return True
    for pt in poly_b:
        if _pt_in_poly_2d(pt[0], pt[1], poly_a):
            return True
    ca = (sum(p[0] for p in poly_a) / len(poly_a), sum(p[1] for p in poly_a) / len(poly_a))
    cb = (sum(p[0] for p in poly_b) / len(poly_b), sum(p[1] for p in poly_b) / len(poly_b))
    if _pt_in_poly_2d(ca[0], ca[1], poly_b) or _pt_in_poly_2d(cb[0], cb[1], poly_a):
        return True
    for i in range(len(poly_a)):
        a0, a1 = poly_a[i], poly_a[(i + 1) % len(poly_a)]
        for j in range(len(poly_b)):
            b0, b1 = poly_b[j], poly_b[(j + 1) % len(poly_b)]
            res = _line_intersect_2d(a0, a1, b0, b1)
            if res is not None and 0.0 <= res[2] <= 1.0 and 0.0 <= res[3] <= 1.0:
                return True
    return False


def compute_room_hole_cutouts(project: ParsedProject) -> dict[str, list[RoomHoleCutout]]:
    """Compute floor and ceiling cutouts (inches) per room ID from stairs & openings."""
    out: dict[str, list[RoomHoleCutout]] = {}
    rooms_by_level: dict[str, list[ParsedRoom]] = {}
    for room in project.rooms:
        rooms_by_level.setdefault(room.level_id, []).append(room)
    sorted_levels = sorted(project.levels, key=lambda lvl: lvl.elevation)

    for stair in project.stairs:
        parts = compute_stair_footprint_parts(stair)
        src = f"stair:{stair.identifier}"
        if stair.end_level_id:
            for room in rooms_by_level.get(stair.end_level_id, []):
                for part in parts:
                    if _polys_overlap_2d(room.points, part):
                        out.setdefault(room.identifier, []).append(
                            RoomHoleCutout(
                                points=part, cuts_floor=True, cuts_ceiling=False, source_id=src
                            )
                        )
        diff_level = stair.start_level_id != stair.end_level_id
        should_cut_ceil = bool(stair.start_level_id) and (
            diff_level or project.cut_lower_ceiling_under_stairs
        )
        if should_cut_ceil:
            for room in rooms_by_level.get(stair.start_level_id, []):
                for part in parts:
                    if _polys_overlap_2d(room.points, part):
                        out.setdefault(room.identifier, []).append(
                            RoomHoleCutout(
                                points=part, cuts_floor=False, cuts_ceiling=True, source_id=src
                            )
                        )

    for fo in project.floor_openings:
        src = f"opening:{fo.identifier}"
        for room in rooms_by_level.get(fo.level_id, []):
            if _polys_overlap_2d(room.points, fo.points):
                out.setdefault(room.identifier, []).append(
                    RoomHoleCutout(
                        points=list(fo.points),
                        cuts_floor=not fo.ceiling_only,
                        cuts_ceiling=fo.ceiling_only,
                        source_id=src,
                    )
                )
        if not fo.ceiling_only:
            cur_lvl = next((lvl for lvl in sorted_levels if lvl.id == fo.level_id), None)
            if cur_lvl is not None:
                below = [lvl for lvl in sorted_levels if lvl.elevation < cur_lvl.elevation - 1e-3]
                if below:
                    lower_lvl = below[-1]
                    for room in rooms_by_level.get(lower_lvl.id, []):
                        if _polys_overlap_2d(room.points, fo.points):
                            out.setdefault(room.identifier, []).append(
                                RoomHoleCutout(
                                    points=list(fo.points),
                                    cuts_floor=False,
                                    cuts_ceiling=True,
                                    source_id=src,
                                )
                            )
    return out


def compute_hb5_stair_transform(
    stair: ParsedStair, z_start_in: float, cx: float, cy: float
) -> tuple[Point3D, float]:
    """Convert stair pose (inches) to HB5 origin ``(loc_m, rot_z_rad)``."""
    sx_m, sy_m = inches_to_blender_xy(stair.start_point[0], stair.start_point[1], cx, cy)
    theta_b = -stair.direction_angle
    rot_z = theta_b - math.pi / 2.0
    loc_z = z_start_in * INCH_TO_M
    if stair.stair_type == "spiral":
        return ((sx_m, sy_m, loc_z), rot_z)
    half_w_m = (stair.width * INCH_TO_M) / 2.0
    loc_x = sx_m - half_w_m * math.sin(theta_b)
    loc_y = sy_m + half_w_m * math.cos(theta_b)
    return ((loc_x, loc_y, loc_z), rot_z)


def compute_stair_railing_paths_3d(
    stair: ParsedStair, z_start_in: float
) -> list[list[Point3D]]:
    """Return 3D railing base polylines ``[(x_in, y_in, z_in), ...]`` in EstiSketch inches."""
    if not stair.has_left_rail and not stair.has_right_rail:
        return []

    width = max(12.0, stair.width)
    hw = width / 2.0
    total_rise = max(6.0, stair.total_rise)
    z0 = z_start_in
    z1 = z_start_in + total_rise
    sx, sy = stair.start_point
    ang = stair.direction_angle
    ca, sa = math.cos(ang), math.sin(ang)

    def _w(u: float, v: float, z: float) -> Point3D:
        return (sx + u * ca - v * sa, sy + u * sa + v * ca, z)

    left_3d: list[list[Point3D]] = []
    right_3d: list[list[Point3D]] = []
    stype = stair.stair_type

    if stype == "straight":
        run = max(stair.tread_depth, stair.total_run)
        left_3d.append([_w(0.0, -hw, z0), _w(run, -hw, z1)])
        right_3d.append([_w(0.0, hw, z0), _w(run, hw, z1)])

    elif stype == "l-shaped":
        lay = _l_stair_layout_in(
            stair.num_steps,
            stair.steps_before_landing,
            stair.tread_depth,
            stair.landing_depth,
            width,
            stair.winder_count,
        )
        sb = int(lay["steps_before"])
        sa_cnt = int(lay["steps_after"])
        rb = lay["run_before"]
        ra = lay["run_after"]
        ld = lay["landing_depth"]
        wc = int(lay["winder_count"])
        tot_steps = max(1, sb + wc + sa_cnt)
        z_land_s = z0 + total_rise * (sb / tot_steps)
        z_land_e = z0 + total_rise * ((sb + wc) / tot_steps) if wc > 0 else z_land_s

        if stair.turn_direction == "left":
            right_3d.append([
                _w(0.0, hw, z0),
                _w(rb, hw, z_land_s),
                _w(rb + ld, hw, 0.5 * (z_land_s + z_land_e)),
                _w(rb + ld, -hw, z_land_e),
                _w(rb + ld, -hw - ra, z1),
            ])
            left_3d.append([
                _w(0.0, -hw, z0),
                _w(rb, -hw, z_land_s),
                _w(rb, -hw, z_land_e),
                _w(rb, -hw - ra, z1),
            ])
        else:
            left_3d.append([
                _w(0.0, -hw, z0),
                _w(rb, -hw, z_land_s),
                _w(rb + ld, -hw, 0.5 * (z_land_s + z_land_e)),
                _w(rb + ld, hw, z_land_e),
                _w(rb + ld, hw + ra, z1),
            ])
            right_3d.append([
                _w(0.0, hw, z0),
                _w(rb, hw, z_land_s),
                _w(rb, hw, z_land_e),
                _w(rb, hw + ra, z1),
            ])

    elif stype == "u-shaped":
        ld = stair.landing_depth or width
        well = max(0.0, stair.inner_radius if stair.inner_radius != 6.0 else 0.0)
        tot = stair.num_steps
        sb = stair.steps_before_landing if 0 < stair.steps_before_landing < tot else tot // 2
        sa_cnt = tot - sb
        rb = (sb - 1) * stair.tread_depth if sb > 0 else 0.0
        ra = (sa_cnt - 1) * stair.tread_depth if sa_cnt > 0 else 0.0
        z_land = z0 + total_rise * (sb / max(1, tot))
        if stair.turn_direction == "left":
            oy = -width - well - hw
            iy = -hw - well
            right_3d.append([
                _w(0.0, hw, z0),
                _w(rb, hw, z_land),
                _w(rb + ld, hw, z_land),
                _w(rb + ld, oy, z_land),
                _w(rb, oy, z_land),
                _w(rb - ra, oy, z1),
            ])
            left_3d.append([
                _w(0.0, -hw, z0),
                _w(rb, -hw, z_land),
                _w(rb, iy, z_land),
                _w(rb - ra, iy, z1),
            ])
        else:
            oy = width + well + hw
            iy = hw + well
            left_3d.append([
                _w(0.0, -hw, z0),
                _w(rb, -hw, z_land),
                _w(rb + ld, -hw, z_land),
                _w(rb + ld, oy, z_land),
                _w(rb, oy, z_land),
                _w(rb - ra, oy, z1),
            ])
            right_3d.append([
                _w(0.0, hw, z0),
                _w(rb, hw, z_land),
                _w(rb, iy, z_land),
                _w(rb - ra, iy, z1),
            ])

    elif stype == "spiral":
        inner_r = max(2.0, stair.inner_radius)
        outer_r = inner_r + width
        rot_rad = math.radians(stair.rotation_degrees or 270.0)
        dir_mult = -1.0 if stair.turn_direction == "left" else 1.0
        steps = max(12, int((stair.rotation_degrees or 270.0) / 15.0))
        inner_pts: list[Point3D] = []
        outer_pts: list[Point3D] = []
        for i in range(steps + 1):
            frac = i / steps
            theta = ang + frac * rot_rad * dir_mult
            z_cur = z0 + frac * total_rise
            inner_pts.append(
                (sx + inner_r * math.cos(theta), sy + inner_r * math.sin(theta), z_cur)
            )
            outer_pts.append(
                (sx + outer_r * math.cos(theta), sy + outer_r * math.sin(theta), z_cur)
            )
        if stair.turn_direction == "left":
            if inner_r >= 4.0:
                left_3d.append(inner_pts)
            right_3d.append(outer_pts)
        else:
            left_3d.append(outer_pts)
            if inner_r >= 4.0:
                right_3d.append(inner_pts)

    paths: list[list[Point3D]] = []
    if stair.has_left_rail:
        paths.extend(left_3d)
    if stair.has_right_rail:
        paths.extend(right_3d)
    return paths


def compute_stair_top_exit_zone(stair: ParsedStair) -> tuple[str, object]:
    """Return the upper-floor ingress/egress zone (inches) at the top of ``stair``.

    Returns either ``("rect", [(x, y), ...])`` for straight/L/U stairs or
    ``("arc", (cx, cy, r_outer, theta_top, half_ang))`` for spiral stairs.
    """
    width = max(12.0, stair.width)
    hw = width / 2.0
    margin = max(0.0, stair.opening_clearance)
    sx, sy = stair.start_point
    ang = stair.direction_angle
    ca, sa = math.cos(ang), math.sin(ang)

    def _xf(u0: float, v0: float, u1: float, v1: float) -> list[Point2D]:
        lo_u, hi_u = min(u0, u1), max(u0, u1)
        lo_v, hi_v = min(v0, v1), max(v0, v1)
        corners = [(lo_u, lo_v), (hi_u, lo_v), (hi_u, hi_v), (lo_u, hi_v)]
        return [(sx + u * ca - v * sa, sy + u * sa + v * ca) for u, v in corners]

    stype = stair.stair_type
    if stype == "spiral":
        inner_r = max(2.0, stair.inner_radius)
        r_outer = inner_r + width + margin
        rot_rad = math.radians(stair.rotation_degrees or 270.0)
        dir_mult = -1.0 if stair.turn_direction == "left" else 1.0
        theta_top = ang + rot_rad * dir_mult
        half_ang = max(0.45, (max(width, 36.0) * 0.5 + 2.0) / max(12.0, r_outer))
        return ("arc", (sx, sy, r_outer, theta_top, half_ang))

    if stype == "l-shaped":
        lay = _l_stair_layout_in(
            stair.num_steps,
            stair.steps_before_landing,
            stair.tread_depth,
            stair.landing_depth,
            width,
            stair.winder_count,
        )
        rb, ra, ld = lay["run_before"], lay["run_after"], lay["landing_depth"]
        s_v = -1.0 if stair.turn_direction == "left" else 1.0
        u0 = rb + ld - width - margin - 2.0
        u1 = rb + ld + margin + 2.0
        if ra > 1e-6:
            return ("rect", _xf(u0, s_v * (hw + ra - 2.0), u1, s_v * (hw + ra + margin + 24.0)))
        return ("rect", _xf(rb - margin - 2.0, s_v * (hw - 2.0), u1, s_v * (hw + margin + 24.0)))

    if stype == "u-shaped":
        well = max(0.0, stair.inner_radius if stair.inner_radius != 6.0 else 0.0)
        total = stair.num_steps
        before = (
            stair.steps_before_landing
            if 0 < stair.steps_before_landing < total
            else total // 2
        )
        after = total - before
        rb = (before - 1) * stair.tread_depth if before > 0 else 0.0
        ra = (after - 1) * stair.tread_depth if after > 0 else 0.0
        s_v = -1.0 if stair.turn_direction == "left" else 1.0
        v_c = s_v * (width + well)
        return (
            "rect",
            _xf(
                rb - ra - margin - 24.0,
                v_c - hw - margin - 2.0,
                rb - ra + 2.0,
                v_c + hw + margin + 2.0,
            ),
        )

    run = max(stair.tread_depth, stair.total_run)
    return ("rect", _xf(run - 2.0, -hw - margin - 2.0, run + margin + 24.0, hw + margin + 2.0))


def _subtract_interval(
    intervals: list[tuple[float, float]], sub_lo: float, sub_hi: float
) -> list[tuple[float, float]]:
    """Remove ``[sub_lo, sub_hi]`` from disjoint sorted ``intervals``."""
    if sub_hi <= sub_lo:
        return intervals
    out: list[tuple[float, float]] = []
    for lo, hi in intervals:
        if sub_hi <= lo or sub_lo >= hi:
            out.append((lo, hi))
        else:
            if sub_lo > lo + 1e-4:
                out.append((lo, min(hi, sub_lo)))
            if sub_hi < hi - 1e-4:
                out.append((max(lo, sub_hi), hi))
    return out


def _clip_seg_to_convex_poly_t(
    p0: Point2D, p1: Point2D, poly: list[Point2D]
) -> tuple[float, float] | None:
    """Return parameter range ``(t0, t1)`` in ``[0, 1]`` where ``p0 -> p1`` lies in ``poly``."""
    if len(poly) < 3:
        return None
    pts = list(poly)
    if _polygon_signed_area_2d(pts) < 0.0:
        pts.reverse()
    dx, dy = p1[0] - p0[0], p1[1] - p0[1]
    t0, t1 = 0.0, 1.0
    n = len(pts)
    for i in range(n):
        ax, ay = pts[i]
        bx, by = pts[(i + 1) % n]
        ex, ey = bx - ax, by - ay
        # CCW polygon inward normal is (-ey, ex).
        nx, ny = -ey, ex
        num = nx * (p0[0] - ax) + ny * (p0[1] - ay)
        den = nx * dx + ny * dy
        if abs(den) <= 1e-9:
            if num < -1e-4:
                return None
        elif den > 0.0:
            t0 = max(t0, -num / den)
        else:
            t1 = min(t1, -num / den)
        if t0 > t1:
            return None
    if t1 - t0 <= 1e-4:
        return None
    return (max(0.0, t0), min(1.0, t1))


def compute_cutout_railing_segments(
    poly: list[Point2D],
    level_id: str,
    walls: list[ParsedWall],
    stairs: list[ParsedStair],
    *,
    wall_margin_in: float = 6.0,
) -> list[tuple[Point2D, Point2D]]:
    """Return un-walled perimeter segments (inches) needing guardrails around a cutout.

    Subtracts intervals backed by same-level non-symbolic walls and leaves upper stair
    arrival landings (from ``stairs`` where ``end_level_id == level_id``) unobstructed.
    """
    n = len(poly)
    if n < 3:
        return []

    same_lvl_walls = [
        w
        for w in walls
        if not w.symbolic and (not level_id or not w.level_id or w.level_id == level_id)
    ]
    exit_zones = [
        compute_stair_top_exit_zone(st)
        for st in stairs
        if not level_id or not st.end_level_id or st.end_level_id == level_id
    ]

    segments: list[tuple[Point2D, Point2D]] = []
    for i in range(n):
        p0 = poly[i]
        p1 = poly[(i + 1) % n]
        dx, dy = p1[0] - p0[0], p1[1] - p0[1]
        edge_len = math.hypot(dx, dy)
        if edge_len < 3.0:
            continue
        ux, uy = dx / edge_len, dy / edge_len
        mx, my = 0.5 * (p0[0] + p1[0]), 0.5 * (p0[1] + p1[1])
        intervals: list[tuple[float, float]] = [(0.0, edge_len)]

        for w in same_lvl_walls:
            tol = max(wall_margin_in, w.width * 0.5 + 4.0)
            if w.is_curved:
                params = arc_wall_params(w)
                if params is None:
                    continue
                cx_w, cy_w, r_w, a0_w, diff_w = params
                if abs(math.hypot(mx - cx_w, my - cy_w) - r_w) <= tol:
                    ang_m = math.atan2(my - cy_w, mx - cx_w)
                    rel = normalize_signed_angle(ang_m - a0_w)
                    spans = (0.0 <= rel <= diff_w) if diff_w >= 0.0 else (diff_w <= rel <= 0.0)
                    if spans or abs(rel) <= 0.15 or abs(rel - diff_w) <= 0.15:
                        intervals = []
                        break
                continue
            wdx, wdy = w.end[0] - w.start[0], w.end[1] - w.start[1]
            wlen = math.hypot(wdx, wdy)
            if wlen < 1.0:
                continue
            wux, wuy = wdx / wlen, wdy / wlen
            if abs(ux * wux + uy * wuy) < 0.96:
                continue
            perp = abs((w.start[0] - p0[0]) * (-uy) + (w.start[1] - p0[1]) * ux)
            if perp > tol:
                continue
            t_s = (w.start[0] - p0[0]) * ux + (w.start[1] - p0[1]) * uy
            t_e = (w.end[0] - p0[0]) * ux + (w.end[1] - p0[1]) * uy
            intervals = _subtract_interval(
                intervals,
                max(0.0, min(t_s, t_e) - w.width * 0.5),
                min(edge_len, max(t_s, t_e) + w.width * 0.5),
            )
            if not intervals:
                break

        if not intervals:
            continue

        for kind, payload in exit_zones:
            if kind == "rect":
                clipped = _clip_seg_to_convex_poly_t(p0, p1, payload)  # type: ignore[arg-type]
                if clipped is not None:
                    intervals = _subtract_interval(
                        intervals, clipped[0] * edge_len, clipped[1] * edge_len
                    )
            elif kind == "arc":
                cx_s, cy_s, r_out, theta_top, half_ang = payload  # type: ignore[misc]
                steps = max(4, math.ceil(edge_len / 4.0))
                step_len = edge_len / steps
                for si in range(steps):
                    s_lo = si * step_len
                    s_hi = (si + 1) * step_len
                    t_mid = 0.5 * (s_lo + s_hi)
                    px, py = p0[0] + ux * t_mid, p0[1] + uy * t_mid
                    if math.hypot(px - cx_s, py - cy_s) <= r_out + 12.0:
                        ang_p = math.atan2(py - cy_s, px - cx_s)
                        if abs(normalize_signed_angle(ang_p - theta_top)) <= half_ang:
                            intervals = _subtract_interval(intervals, s_lo - 1.0, s_hi + 1.0)
            if not intervals:
                break

        for lo, hi in intervals:
            if hi - lo >= 3.0:
                segments.append((
                    (p0[0] + ux * lo, p0[1] + uy * lo),
                    (p0[0] + ux * hi, p0[1] + uy * hi),
                ))

    return segments


def compute_hb5_fixture_transform(
    fx: ParsedFixture, level_elev_in: float, cx: float, cy: float
) -> tuple[Point3D, float]:
    """Convert centered fixture pose (inches) to HB5 back-left ``(loc_m, rot_z_rad)``."""
    r = math.radians(fx.rotation)
    ca, sa = math.cos(r), math.sin(r)
    lx, ly = -fx.width / 2.0, -fx.depth / 2.0
    bl_x = fx.x + lx * ca - ly * sa
    bl_y = fx.y + lx * sa + ly * ca
    loc_x, loc_y = inches_to_blender_xy(bl_x, bl_y, cx, cy)
    loc_z = (level_elev_in + fx.elevation) * INCH_TO_M
    return ((loc_x, loc_y, loc_z), -r)


def compute_centered_fixture_transform(
    fx: ParsedFixture, level_elev_in: float, cx: float, cy: float
) -> tuple[Point3D, float]:
    """Convert centered fixture pose (inches) to centered ``(loc_m, rot_z_rad)``."""
    cx_m, cy_m = inches_to_blender_xy(fx.x, fx.y, cx, cy)
    loc_z = (level_elev_in + fx.elevation) * INCH_TO_M
    return ((cx_m, cy_m, loc_z), -math.radians(fx.rotation))
