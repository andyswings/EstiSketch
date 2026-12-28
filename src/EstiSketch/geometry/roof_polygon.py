"""Headless polygon roof geometry solver and tie-in detector for EstiSketch.

All coordinates, widths, elevations, and overhangs are in **inches** in
EstiSketch 2D Y-down model space; areas are in **square_feet** (`sqft`).
This module intentionally imports no GTK, Cairo, or UI packages so it can be
unit-tested headlessly.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Callable, Sequence

from ..roof_components import Roof, RoofEdge
from .shed_roof import (
    Line2D,
    Point2D,
    choose_default_shed_eave_edge,
    clean_footprint_polygon,
    offset_polygon_per_edge,
    polygon_edge_outward_normals,
    polygon_signed_area,
)

VALID_POLYGON_ROOF_STYLES: tuple[str, ...] = ("gable", "hip", "shed")
VALID_EDGE_TYPES: tuple[str, ...] = ("eave", "gable", "tie_in")


@dataclass(frozen=True)
class _SyntheticWall:
    """Minimal wall-like stand-in for passing bearing polygon edges to roof solvers."""

    identifier: str
    start: Point2D
    end: Point2D
    width: float = 0.0
    is_curved: bool = False


@dataclass
class PolygonRoofResult:
    """Solved 2D geometry and edge metadata for an independent polygon roof.

    Attributes:
        footprint_points: Cleaned bearing/plate-line vertices in inches.
        edges: Edge metadata aligned 1-to-1 with ``footprint_points``.
        roof_type: Resolved roof type (``"gable"``, ``"hip"``, ``"shed"``, or ``"mixed"``).
        shed_eave_edge_index: Low-eave edge index (used when ``roof_type == "shed"``).
        outline_points: Overhung perimeter polygon vertices in inches.
        ridge_lines: Solved ridge segments in inches.
        hip_lines: Solved hip segments in inches.
        valley_lines: Solved valley segments in inches.
        rake_lines: Solved gable/rake perimeter segments in inches.
        eave_lines: Solved eave perimeter segments in inches.
        tie_in_lines: Solved tie-in perimeter segments in inches.
        roof_planes: Extracted roof plane dicts with ``area_2d_sqft`` and ``area_3d_sqft``.
    """

    footprint_points: list[Point2D]
    edges: list[RoofEdge]
    roof_type: str
    shed_eave_edge_index: int
    outline_points: list[Point2D]
    ridge_lines: list[Line2D]
    hip_lines: list[Line2D]
    valley_lines: list[Line2D]
    rake_lines: list[Line2D]
    eave_lines: list[Line2D]
    tie_in_lines: list[Line2D]
    roof_planes: list[dict[str, object]]


def _dist_pt_to_seg(pt: Point2D, a: Point2D, b: Point2D) -> tuple[float, float]:
    """Return ``(distance_in, t)`` from ``pt`` to segment ``a -> b``."""
    dx = b[0] - a[0]
    dy = b[1] - a[1]
    len_sq = dx * dx + dy * dy
    if len_sq <= 1e-9:
        return math.hypot(pt[0] - a[0], pt[1] - a[1]), 0.0
    t = max(0.0, min(1.0, ((pt[0] - a[0]) * dx + (pt[1] - a[1]) * dy) / len_sq))
    qx = a[0] + t * dx
    qy = a[1] + t * dy
    return math.hypot(pt[0] - qx, pt[1] - qy), t


def _point_in_polygon(px: float, py: float, poly: Sequence[Point2D]) -> bool:
    """Return True if ``(px, py)`` lies strictly inside ``poly`` (ray-casting)."""
    n = len(poly)
    if n < 3:
        return False
    inside = False
    j = n - 1
    for i in range(n):
        xi, yi = poly[i]
        xj, yj = poly[j]
        if (yi > py) != (yj > py):
            x_int = (xj - xi) * (py - yi) / ((yj - yi) or 1e-12) + xi
            if px < x_int:
                inside = not inside
        j = i
    return inside


def _slope_multiplier(pitch_rise: float, pitch_run: float = 12.0) -> float:
    """Return 3D secant slope factor for ``pitch_rise / pitch_run``."""
    run = float(pitch_run) if pitch_run and pitch_run > 0 else 12.0
    return math.hypot(1.0, float(pitch_rise) / run)


def detect_bearing_height_in(
    footprint_pts: Sequence[Point2D],
    walls: Sequence[object] = (),
    beams: Sequence[object] = (),
    columns: Sequence[object] = (),
    *,
    level_id: str | None = None,
    obj_level_lookup: Callable[[object], str] | None = None,
    level_height_in: float = 96.0,
    tol_in: float = 8.0,
) -> float:
    """Estimate roof bearing height above the owning level floor in inches.

    Checks beams, columns, and supporting walls touching the polygon perimeter
    within ``tol_in`` inches. For ``Beam``, bearing top is
    ``beam.elevation + beam.depth``; for ``Column``, it is
    ``column.base_elevation + column.height``; for ``Wall``, it is
    ``min(wall.height, wall.height_at_end)``. Falls back to ``level_height_in``
    when the polygon is freestanding.

    Args:
        footprint_pts: Closed bearing polygon vertices in inches.
        walls: Candidate walls in the project.
        beams: Candidate structural beams in the project.
        columns: Candidate structural columns in the project.
        level_id: Optional owning level identifier used to filter objects.
        obj_level_lookup: Optional callable returning an object's level ID.
        level_height_in: Fallback wall/level height in inches.
        tol_in: Perimeter contact tolerance in inches.

    Returns:
        Estimated bearing/eave elevation above the owning level in inches.
    """
    pts = clean_footprint_polygon(footprint_pts)
    if len(pts) < 3:
        return float(level_height_in)

    def _same_level(obj: object) -> bool:
        if not level_id or obj_level_lookup is None:
            return True
        obj_lvl = obj_level_lookup(obj)
        return not obj_lvl or obj_lvl == level_id

    n = len(pts)
    beam_heights: list[float] = []
    column_heights: list[float] = []
    wall_heights: list[float] = []

    for beam in beams:
        if not getattr(beam, "visible", True) or not _same_level(beam):
            continue
        bs = getattr(beam, "start", None)
        be = getattr(beam, "end", None)
        if bs is None or be is None:
            continue
        b_s = (float(bs[0]), float(bs[1]))
        b_e = (float(be[0]), float(be[1]))
        b_mid = (0.5 * (b_s[0] + b_e[0]), 0.5 * (b_s[1] + b_e[1]))
        touches = False
        for i in range(n):
            ea, eb = pts[i], pts[(i + 1) % n]
            if any(_dist_pt_to_seg(pt, ea, eb)[0] <= tol_in for pt in (b_mid, b_s, b_e)):
                touches = True
                break
        if touches:
            elev = float(getattr(beam, "elevation", 0.0) or 0.0)
            depth = float(getattr(beam, "depth", 0.0) or 0.0)
            beam_heights.append(elev + depth)

    for col in columns:
        if not getattr(col, "visible", True) or not _same_level(col):
            continue
        cx = float(getattr(col, "x", 0.0) or 0.0)
        cy = float(getattr(col, "y", 0.0) or 0.0)
        pt_c = (cx, cy)
        touches = any(
            _dist_pt_to_seg(pt_c, pts[i], pts[(i + 1) % n])[0] <= tol_in
            for i in range(n)
        )
        if touches:
            base_z = float(getattr(col, "base_elevation", 0.0) or 0.0)
            h = float(getattr(col, "height", level_height_in) or level_height_in)
            column_heights.append(base_z + h)

    for wall in walls:
        if getattr(wall, "symbolic", False) or not getattr(wall, "visible", True):
            continue
        if not _same_level(wall):
            continue
        ws = getattr(wall, "start", None)
        we = getattr(wall, "end", None)
        if ws is None or we is None:
            continue
        w_s = (float(ws[0]), float(ws[1]))
        w_e = (float(we[0]), float(we[1]))
        w_dx = w_e[0] - w_s[0]
        w_dy = w_e[1] - w_s[1]
        w_len = math.hypot(w_dx, w_dy)
        if w_len < 1.0:
            continue
        w_ux, w_uy = w_dx / w_len, w_dy / w_len
        w_width = float(getattr(wall, "width", 6.0) or 6.0)
        perp_tol = max(w_width, 6.0) + tol_in
        for i in range(n):
            ea, eb = pts[i], pts[(i + 1) % n]
            edx, edy = eb[0] - ea[0], eb[1] - ea[1]
            elen = math.hypot(edx, edy)
            if elen < 1.0:
                continue
            eux, euy = edx / elen, edy / elen
            if abs(w_ux * eux + w_uy * euy) < 0.96:
                continue
            perp = abs((w_s[0] - ea[0]) * (-euy) + (w_s[1] - ea[1]) * eux)
            if perp > perp_tol:
                continue
            p0 = (w_s[0] - ea[0]) * eux + (w_s[1] - ea[1]) * euy
            p1 = (w_e[0] - ea[0]) * eux + (w_e[1] - ea[1]) * euy
            overlap = min(elen, max(p0, p1)) - max(0.0, min(p0, p1))
            if overlap >= min(12.0, 0.35 * elen):
                h0 = float(getattr(wall, "height", level_height_in) or level_height_in)
                h1 = float(getattr(wall, "height_at_end", h0) or h0)
                wall_heights.append(min(h0, h1))
                break

    # Prefer explicit lower supporting heights (beams/columns or shorter walls)
    # so a single taller tie-in wall does not push a porch roof up to second-story height.
    all_candidates = beam_heights + column_heights + wall_heights
    if not all_candidates:
        return float(level_height_in)
    if beam_heights or column_heights:
        support_candidates = beam_heights + column_heights
        return round(min(support_candidates), 3)
    return round(min(wall_heights), 3)


def detect_polygon_tie_in_edges(
    footprint_pts: Sequence[Point2D],
    walls: Sequence[object] = (),
    rooms: Sequence[object] = (),
    other_roofs: Sequence[object] = (),
    *,
    bearing_z_in: float = 96.0,
    wall_base_lookup: Callable[[object], float] | None = None,
    wall_top_lookup: Callable[[object], float] | None = None,
) -> set[int]:
    """Identify polygon edges that tie into an existing taller or longer wall.

    An edge ``i`` is flagged as ``tie_in`` when an aligned wall along that edge:
    1. Rises above ``bearing_z_in + 2.0`` inches (e.g., upper-story wall), OR
    2. Extends past either edge endpoint by more than ``6.0`` inches
       (partial-wall wing / bump-out / porch attached to a longer wall), OR
    3. Borders an existing ``Room`` or another ``Roof`` outline on the
       **outward** side of edge ``i`` (12 inches outside the edge midpoint).

    A freestanding building traced on its own perimeter walls returns an empty set.

    Args:
        footprint_pts: Closed bearing polygon vertices in inches.
        walls: Candidate walls across all levels.
        rooms: Existing rooms in the project.
        other_roofs: Other existing roofs (excluding the roof being created).
        bearing_z_in: Absolute bearing elevation (level elevation + bearing height) in inches.
        wall_base_lookup: Optional callable returning a wall's base Z in inches.
        wall_top_lookup: Optional callable returning a wall's max top Z in inches.

    Returns:
        Set of 0-based edge indices that should default to ``tie_in``.
    """
    pts = clean_footprint_polygon(footprint_pts)
    n = len(pts)
    if n < 3 or not walls:
        return set()

    out_normals = polygon_edge_outward_normals(pts)
    room_polys = [
        clean_footprint_polygon(getattr(r, "points", ()) or ())
        for r in rooms
    ]
    room_polys = [p for p in room_polys if len(p) >= 3]
    roof_polys = [
        clean_footprint_polygon(getattr(rf, "outline_points", ()) or ())
        for rf in other_roofs
    ]
    roof_polys = [p for p in roof_polys if len(p) >= 3]

    tie_in_indices: set[int] = set()
    for i in range(n):
        ax, ay = pts[i]
        bx, by = pts[(i + 1) % n]
        edx, edy = bx - ax, by - ay
        elen = math.hypot(edx, edy)
        if elen < 1.0:
            continue
        eux, euy = edx / elen, edy / elen
        out_nx, out_ny = out_normals[i]
        mx = 0.5 * (ax + bx)
        my = 0.5 * (ay + by)
        probe_x = mx + out_nx * 12.0
        probe_y = my + out_ny * 12.0
        outside_occupied = any(
            _point_in_polygon(probe_x, probe_y, poly) for poly in room_polys + roof_polys
        )

        for wall in walls:
            if getattr(wall, "symbolic", False) or getattr(wall, "is_curved", False):
                continue
            ws = getattr(wall, "start", None)
            we = getattr(wall, "end", None)
            if ws is None or we is None:
                continue
            wsx, wsy = float(ws[0]), float(ws[1])
            wex, wey = float(we[0]), float(we[1])
            wdx, wdy = wex - wsx, wey - wsy
            wlen = math.hypot(wdx, wdy)
            if wlen < 1.0:
                continue
            if abs((wdx / wlen) * eux + (wdy / wlen) * euy) < 0.96:
                continue
            w_width = float(getattr(wall, "width", 6.0) or 6.0)
            perp = abs((wsx - ax) * (-euy) + (wsy - ay) * eux)
            if perp > max(w_width, 6.0) + 4.0:
                continue

            p0 = (wsx - ax) * eux + (wsy - ay) * euy
            p1 = (wex - ax) * eux + (wey - ay) * euy
            w_lo, w_hi = min(p0, p1), max(p0, p1)
            overlap = min(elen, w_hi) - max(0.0, w_lo)
            if overlap < min(12.0, 0.35 * elen):
                continue

            if wall_base_lookup is not None:
                w_base = float(wall_base_lookup(wall))
            else:
                w_base = 0.0
            if wall_top_lookup is not None:
                w_top = float(wall_top_lookup(wall))
            else:
                h0 = float(getattr(wall, "height", 96.0) or 96.0)
                h1 = float(getattr(wall, "height_at_end", h0) or h0)
                w_top = max(h0, h1)

            # Skip walls that sit completely below or far above the roof bearing line.
            if w_top < bearing_z_in - 12.0 or w_base > bearing_z_in + 12.0:
                continue

            is_taller = w_top > bearing_z_in + 2.0
            extends_past = (w_lo < -6.0) or (w_hi > elen + 6.0)
            if is_taller or extends_past or outside_occupied:
                tie_in_indices.add(i)
                break

    return tie_in_indices


def initialize_polygon_roof_edges(
    footprint_pts: Sequence[Point2D],
    style: str = "gable",
    tie_in_indices: set[int] | None = None,
) -> tuple[list[RoofEdge], int]:
    """Build default per-edge roles for a newly drawn polygon roof.

    Args:
        footprint_pts: Closed bearing polygon vertices in inches.
        style: Requested roof style (``"gable"``, ``"hip"``, or ``"shed"``).
        tie_in_indices: Edge indices automatically detected as tying into a wall.

    Returns:
        Tuple ``(edges, shed_eave_edge_index)`` aligned 1-to-1 with
        ``clean_footprint_polygon(footprint_pts)``.
    """
    pts = clean_footprint_polygon(footprint_pts)
    n = len(pts)
    if n < 3:
        return [], 0

    norm_style = (style or "gable").strip().lower()
    if norm_style not in VALID_POLYGON_ROOF_STYLES:
        norm_style = "gable"
    ties = {int(i) % n for i in (tie_in_indices or set())}

    edges = [
        RoofEdge(
            wall_identifier="",
            edge_type="tie_in" if i in ties else "eave",
            pitch_rise=None,
            overhang=0.0 if i in ties else None,
        )
        for i in range(n)
    ]

    if norm_style == "shed":
        if ties:
            eave_idx = choose_default_shed_eave_edge(pts, ties)
        else:
            eave_idx = 0
        for i in range(n):
            if i in ties:
                edges[i].edge_type = "tie_in"
                edges[i].overhang = 0.0
            elif i == eave_idx:
                edges[i].edge_type = "eave"
                edges[i].overhang = None
            else:
                edges[i].edge_type = "gable"
                edges[i].overhang = None
        return edges, eave_idx

    if norm_style == "hip":
        return edges, 0

    # Gable style defaults.
    if n == 4:
        if len(ties) == 1:
            t = next(iter(ties))
            opp = (t + 2) % 4
            edges[opp].edge_type = "gable"
        elif len(ties) == 2:
            t0, t1 = sorted(ties)
            if (t1 - t0) % 4 in (1, 3):
                # Adjacent tie-ins (inside corner): keep other two as eaves.
                pass
            # Opposite tie-ins: remaining two stay eaves.
        elif len(ties) == 0:
            l0 = math.hypot(pts[1][0] - pts[0][0], pts[1][1] - pts[0][1])
            l2 = math.hypot(pts[3][0] - pts[2][0], pts[3][1] - pts[2][1])
            l1 = math.hypot(pts[2][0] - pts[1][0], pts[2][1] - pts[1][1])
            l3 = math.hypot(pts[0][0] - pts[3][0], pts[0][1] - pts[3][1])
            if (l0 + l2) <= (l1 + l3):
                edges[0].edge_type = "gable"
                edges[2].edge_type = "gable"
            else:
                edges[1].edge_type = "gable"
                edges[3].edge_type = "gable"
        return edges, 0

    # Concave / general polygon (L/T/U/etc.): mark convex-to-convex wing ends as gable.
    signed_area = polygon_signed_area(pts)
    is_convex = [True] * n
    for i in range(n):
        p_prev = pts[(i - 1) % n]
        p_curr = pts[i]
        p_next = pts[(i + 1) % n]
        d1x, d1y = p_curr[0] - p_prev[0], p_curr[1] - p_prev[1]
        d2x, d2y = p_next[0] - p_curr[0], p_next[1] - p_curr[1]
        cross = d1x * d2y - d1y * d2x
        is_convex[i] = (cross * signed_area) >= -1e-5

    edge_lengths = [
        math.hypot(pts[(i + 1) % n][0] - pts[i][0], pts[(i + 1) % n][1] - pts[i][1])
        for i in range(n)
    ]
    if all(is_convex):
        # Convex multi-sided polygon: default shortest pair of opposite non-tie edges to gable.
        if len(ties) == 0:
            non_tie = list(range(n))
            non_tie.sort(key=lambda idx: edge_lengths[idx])
            g0 = non_tie[0]
            edges[g0].edge_type = "gable"
            # Pick the most opposite edge to g0.
            normals = polygon_edge_outward_normals(pts)
            best_opp = min(
                (k for k in range(n) if k != g0),
                key=lambda k: (
                    normals[g0][0] * normals[k][0] + normals[g0][1] * normals[k][1],
                    edge_lengths[k],
                ),
            )
            edges[best_opp].edge_type = "gable"
        return edges, 0

    # Concave polygon: edges connecting two convex corners that are not directly adjacent to a
    # reflex corner's long wall typically form wing ends. For L-shapes, segments (r-2) and (r+1)
    # are the two wing ends.
    reflex_indices = [i for i in range(n) if not is_convex[i]]
    wing_ends: set[int] = set()
    if n == 6 and len(reflex_indices) == 1:
        r = reflex_indices[0]
        wing_ends = {(r - 2) % 6, (r + 1) % 6}
    elif n == 8 and len(reflex_indices) == 2:
        r0, r1 = reflex_indices
        diff = (r1 - r0) % 8
        if diff in (3, 5):
            # T-shape: edges spanning two convex corners away from the stem reflex corners.
            for i in range(n):
                if is_convex[i] and is_convex[(i + 1) % n]:
                    if edge_lengths[i] <= sorted(edge_lengths)[n // 2]:
                        wing_ends.add(i)
        else:
            for i in range(n):
                if is_convex[i] and is_convex[(i + 1) % n]:
                    wing_ends.add(i)
    else:
        for i in range(n):
            if i not in ties and is_convex[i] and is_convex[(i + 1) % n]:
                prev_ok = not is_convex[(i - 1) % n]
                next_ok = not is_convex[(i + 2) % n]
                if not (prev_ok and next_ok):
                    continue
                wing_ends.add(i)

    for i in wing_ends:
        if i not in ties:
            edges[i].edge_type = "gable"

    return edges, 0


def _normalize_edges(edges: Sequence[RoofEdge], count: int) -> list[RoofEdge]:
    """Ensure ``edges`` has exactly ``count`` entries with valid types."""
    out: list[RoofEdge] = []
    for i in range(count):
        if i < len(edges):
            src = edges[i]
            etype = (src.edge_type or "eave").strip().lower()
            if etype not in VALID_EDGE_TYPES:
                etype = "eave"
            out.append(
                RoofEdge(
                    wall_identifier="",
                    edge_type=etype,
                    pitch_rise=src.pitch_rise,
                    overhang=src.overhang,
                )
            )
        else:
            out.append(RoofEdge(wall_identifier="", edge_type="eave"))
    return out


def _effective_edge_overhang(edge: RoofEdge, default_overhang: float) -> float:
    """Return resolved overhang in inches for ``edge``."""
    if edge.overhang is not None:
        return max(0.0, float(edge.overhang))
    if edge.edge_type == "tie_in":
        return 0.0
    return max(0.0, float(default_overhang))


def _resolve_roof_type(requested: str, edges: Sequence[RoofEdge]) -> str:
    """Infer effective roof type from ``requested`` style and edge roles."""
    req = (requested or "gable").strip().lower()
    etypes = [e.edge_type for e in edges]
    eave_cnt = etypes.count("eave")
    gable_cnt = etypes.count("gable")
    if req == "shed" or (eave_cnt == 1 and len(edges) >= 3):
        return "shed"
    if gable_cnt == 0 and eave_cnt >= 2:
        return "hip"
    if gable_cnt > 0 and eave_cnt >= 2:
        return "gable"
    return req if req in VALID_POLYGON_ROOF_STYLES else "mixed"


def _solve_shed_polygon(
    pts: list[Point2D],
    edges: list[RoofEdge],
    edge_offsets: list[float],
    pitch_rise: float,
    pitch_run: float,
    shed_eave_edge_index: int,
) -> PolygonRoofResult:
    """Solve a single-pitch shed roof with independent per-edge overhangs."""
    n = len(pts)
    eave_idx = next(
        (i for i, e in enumerate(edges) if e.edge_type == "eave"),
        int(shed_eave_edge_index) % n,
    )
    out_normals = polygon_edge_outward_normals(pts)
    inward_normal = (-out_normals[eave_idx][0], -out_normals[eave_idx][1])
    outline = offset_polygon_per_edge(pts, edge_offsets)

    eave_lines: list[Line2D] = []
    rake_lines: list[Line2D] = []
    tie_in_lines: list[Line2D] = []
    for i in range(n):
        seg: Line2D = (outline[i], outline[(i + 1) % n])
        etype = edges[i].edge_type
        if etype == "tie_in":
            tie_in_lines.append(seg)
        elif i == eave_idx or etype == "eave":
            eave_lines.append(seg)
        else:
            dot_in = out_normals[i][0] * inward_normal[0] + out_normals[i][1] * inward_normal[1]
            if dot_in > 0.5 and etype != "gable":
                tie_in_lines.append(seg)
            else:
                rake_lines.append(seg)

    eff_pitch = (
        float(edges[eave_idx].pitch_rise)
        if edges[eave_idx].pitch_rise is not None
        else float(pitch_rise)
    )
    run = float(pitch_run) if pitch_run and pitch_run > 0 else 12.0
    area_2d_sqft = abs(polygon_signed_area(outline)) / 144.0
    area_3d_sqft = area_2d_sqft * _slope_multiplier(eff_pitch, run)
    roof_planes: list[dict[str, object]] = [{
        "name": f"Shed Roof Slope (Pitch {eff_pitch:g}/{run:g})",
        "pitch": eff_pitch,
        "polygon_2d": list(outline),
        "area_2d_sqft": area_2d_sqft,
        "area_3d_sqft": area_3d_sqft,
    }]
    return PolygonRoofResult(
        footprint_points=list(pts),
        edges=edges,
        roof_type="shed",
        shed_eave_edge_index=eave_idx,
        outline_points=outline,
        ridge_lines=[],
        hip_lines=[],
        valley_lines=[],
        rake_lines=rake_lines,
        eave_lines=eave_lines,
        tie_in_lines=tie_in_lines,
        roof_planes=roof_planes,
    )


def _solve_inside_corner_porch(
    pts: list[Point2D],
    edges: list[RoofEdge],
    edge_offsets: list[float],
    pitch_rise: float,
    pitch_run: float,
) -> PolygonRoofResult:
    """Solve a 4-sided inside-corner roof (2 adjacent tie-ins + 2 adjacent eaves)."""
    n = 4
    outline = offset_polygon_per_edge(pts, edge_offsets)
    tie_indices = [i for i in range(n) if edges[i].edge_type == "tie_in"]
    eave_indices = [i for i in range(n) if edges[i].edge_type == "eave"]

    # Shared vertex between the two tie-in edges -> inside corner; opposite -> outer corner.
    t0, t1 = tie_indices[0], tie_indices[1]
    if (t0 + 1) % n == t1:
        inside_v = t1
    else:
        inside_v = t0
    outer_v = (inside_v + 2) % n

    hip_lines: list[Line2D] = [(outline[inside_v], outline[outer_v])]
    eave_lines = [(outline[i], outline[(i + 1) % n]) for i in eave_indices]
    tie_in_lines = [(outline[i], outline[(i + 1) % n]) for i in tie_indices]

    run = float(pitch_run) if pitch_run and pitch_run > 0 else 12.0
    roof_planes: list[dict[str, object]] = []
    for idx_e, ei in enumerate(eave_indices, 1):
        tri = [outline[inside_v], outline[ei], outline[(ei + 1) % n]]
        a2d = abs(polygon_signed_area(tri)) / 144.0
        p_rise = (
            float(edges[ei].pitch_rise)
            if edges[ei].pitch_rise is not None
            else float(pitch_rise)
        )
        roof_planes.append({
            "name": f"Corner Slope #{idx_e} (Pitch {p_rise:g}/{run:g})",
            "pitch": p_rise,
            "polygon_2d": tri,
            "area_2d_sqft": a2d,
            "area_3d_sqft": a2d * _slope_multiplier(p_rise, run),
        })

    return PolygonRoofResult(
        footprint_points=list(pts),
        edges=edges,
        roof_type="hip",
        shed_eave_edge_index=0,
        outline_points=outline,
        ridge_lines=[],
        hip_lines=hip_lines,
        valley_lines=[],
        rake_lines=[],
        eave_lines=eave_lines,
        tie_in_lines=tie_in_lines,
        roof_planes=roof_planes,
    )


def _compute_fallback_planes(
    outline: list[Point2D],
    pitch_rise: float,
    pitch_run: float,
    roof_type: str,
) -> list[dict[str, object]]:
    """Return a single aggregate plane dict when planar face extraction yields none."""
    if len(outline) < 3:
        return []
    run = float(pitch_run) if pitch_run and pitch_run > 0 else 12.0
    area_2d = abs(polygon_signed_area(outline)) / 144.0
    return [{
        "name": f"{roof_type.title()} Roof (Pitch {pitch_rise:g}/{run:g})",
        "pitch": float(pitch_rise),
        "polygon_2d": list(outline),
        "area_2d_sqft": area_2d,
        "area_3d_sqft": area_2d * _slope_multiplier(pitch_rise, run),
    }]


def solve_polygon_roof_2d(
    footprint_pts: Sequence[Point2D],
    edges: Sequence[RoofEdge] | None = None,
    *,
    roof_type: str = "gable",
    pitch_rise: float = 6.0,
    pitch_run: float = 12.0,
    overhang: float = 12.0,
    shed_eave_edge_index: int = 0,
) -> PolygonRoofResult:
    """Solve 2D outline, ridges, hips, valleys, perimeter edges, and 3D plane areas.

    Supports freestanding rectangles, partial-wall gable/hip/shed wings with
    ``tie_in`` edges (default 0-inch overhang), inside-corner porches, L/T/U
    shapes, and convex multisided polygons.

    Args:
        footprint_pts: Closed bearing/plate-line vertices in inches.
        edges: Optional per-edge metadata aligned with ``footprint_pts``.
        roof_type: Requested roof style (``"gable"``, ``"hip"``, ``"shed"``, or ``"mixed"``).
        pitch_rise: Default pitch rise in inches per ``pitch_run``.
        pitch_run: Pitch horizontal run reference in inches (typically 12.0).
        overhang: Default overhang in inches for non-tie-in edges.
        shed_eave_edge_index: Low-eave edge index when solving a shed roof.

    Returns:
        Populated :class:`PolygonRoofResult` in inches (plane areas in sq ft).

    Raises:
        ValueError: If ``footprint_pts`` has fewer than 3 valid vertices.
    """
    pts = clean_footprint_polygon(footprint_pts)
    n = len(pts)
    if n < 3:
        raise ValueError("Polygon roof footprint must contain at least 3 valid vertices")

    if edges is None or len(edges) == 0:
        norm_edges, shed_eave_edge_index = initialize_polygon_roof_edges(pts, style=roof_type)
    else:
        norm_edges = _normalize_edges(edges, n)

    edge_offsets = [_effective_edge_overhang(e, overhang) for e in norm_edges]
    eff_type = _resolve_roof_type(roof_type, norm_edges)

    if eff_type == "shed":
        return _solve_shed_polygon(
            pts, norm_edges, edge_offsets, pitch_rise, pitch_run, shed_eave_edge_index
        )

    # Special case: 4-sided inside-corner porch (2 adjacent tie-ins + 2 adjacent eaves).
    if n == 4:
        tie_idx = [i for i, e in enumerate(norm_edges) if e.edge_type == "tie_in"]
        eave_idx = [i for i, e in enumerate(norm_edges) if e.edge_type == "eave"]
        if len(tie_idx) == 2 and len(eave_idx) == 2 and (tie_idx[1] - tie_idx[0]) % 4 in (1, 3):
            return _solve_inside_corner_porch(pts, norm_edges, edge_offsets, pitch_rise, pitch_run)

    from ..Canvas.complex_roof import calculate_complex_roof_geometry
    from ..Canvas.roof_solver import extract_3d_roof_planes
    from ..roof_components import RoofLine

    synth_walls: list[_SyntheticWall] = []
    markings_for_solver: dict[str, str] = {}
    edge_pitches: dict[str, float] = {}
    edge_offset_map: dict[str, float] = {}
    for i in range(n):
        wid = f"poly_edge_{i}"
        synth_walls.append(_SyntheticWall(identifier=wid, start=pts[i], end=pts[(i + 1) % n]))
        e = norm_edges[i]
        # Treat tie-in edges as ridge-terminating gable ends inside the 2D ridge/hip solver
        # while keeping true "tie_in" classification on Roof.edges and tie_in_lines.
        markings_for_solver[wid] = "gable" if e.edge_type == "tie_in" else e.edge_type
        edge_pitches[wid] = float(e.pitch_rise) if e.pitch_rise is not None else float(pitch_rise)
        edge_offset_map[wid] = edge_offsets[i]

    ridge_lines, hip_lines, valley_lines, _rake_raw, _eave_raw, solver_outline = (
        calculate_complex_roof_geometry(
            synth_walls,
            markings_for_solver,
            overhang=float(overhang),
            pitch_rise=float(pitch_rise),
            pitch_run=float(pitch_run or 12.0),
            edge_pitches=edge_pitches,
            edge_offsets=edge_offset_map,
        )
    )

    outline = (
        list(solver_outline)
        if len(solver_outline) == n
        else offset_polygon_per_edge(pts, edge_offsets)
    )

    eave_lines: list[Line2D] = []
    rake_lines: list[Line2D] = []
    tie_in_lines: list[Line2D] = []
    for i in range(n):
        seg: Line2D = (outline[i], outline[(i + 1) % n])
        etype = norm_edges[i].edge_type
        if etype == "eave":
            eave_lines.append(seg)
        elif etype == "gable":
            rake_lines.append(seg)
        else:
            tie_in_lines.append(seg)

    temp_lines: list[RoofLine] = []
    for ltype, seg_list in (
        ("ridge", ridge_lines),
        ("hip", hip_lines),
        ("valley", valley_lines),
        ("rake", rake_lines),
        ("eave", eave_lines),
        ("tie_in", tie_in_lines),
    ):
        for idx_s, (s, e_pt) in enumerate(seg_list):
            temp_lines.append(
                RoofLine(
                    identifier=f"tmp_{ltype}_{idx_s}",
                    start=s,
                    end=e_pt,
                    line_type=ltype,
                    pitch_rise=float(pitch_rise),
                    overhang=float(overhang),
                    is_auto_generated=True,
                )
            )
    planes = extract_3d_roof_planes(temp_lines, float(pitch_rise))
    if not planes:
        planes = _compute_fallback_planes(outline, float(pitch_rise), float(pitch_run), eff_type)

    return PolygonRoofResult(
        footprint_points=list(pts),
        edges=norm_edges,
        roof_type=eff_type,
        shed_eave_edge_index=int(shed_eave_edge_index) % n,
        outline_points=outline,
        ridge_lines=list(ridge_lines),
        hip_lines=list(hip_lines),
        valley_lines=list(valley_lines),
        rake_lines=rake_lines,
        eave_lines=eave_lines,
        tie_in_lines=tie_in_lines,
        roof_planes=planes,
    )


def convert_wall_roof_to_polygon(
    roof: Roof,
    walls: Sequence[object],
    *,
    default_eave_height: float = 96.0,
) -> bool:
    """Convert a wall-marked straight-wall ``Roof`` into an independent polygon roof.

    Curved-wall roofs are not supported for polygon conversion and return ``False``
    without mutating ``roof``.

    Args:
        roof: Existing ``Roof`` instance to convert in place.
        walls: Project walls used to resolve ``edge.wall_identifier`` bindings.
        default_eave_height: Fallback bearing elevation (inches) when wall heights
            are unavailable.

    Returns:
        ``True`` if conversion succeeded, ``False`` otherwise.
    """
    if roof is None or getattr(roof, "is_polygon_roof", False):
        return False

    wall_by_id = {
        getattr(w, "identifier", ""): w
        for w in walls
        if getattr(w, "identifier", "")
    }
    edge_by_wid = {
        e.wall_identifier: e
        for e in getattr(roof, "edges", [])
        if e.wall_identifier
    }
    bound_walls = [wall_by_id[wid] for wid in edge_by_wid if wid in wall_by_id]
    if not bound_walls or any(getattr(w, "is_curved", False) for w in bound_walls):
        return False

    from ..Canvas.complex_roof import order_walls_into_loop

    markings = {wid: e.edge_type for wid, e in edge_by_wid.items()}
    ordered = order_walls_into_loop(bound_walls, markings)
    if len(ordered) < 3:
        return False

    footprint_pts = [(float(item["start"][0]), float(item["start"][1])) for item in ordered]
    new_edges: list[RoofEdge] = []
    eave_heights: list[float] = []
    for item in ordered:
        w = item.get("wall")
        wid = getattr(w, "identifier", "") if w is not None else ""
        src_edge = edge_by_wid.get(wid)
        etype = (src_edge.edge_type if src_edge else item.get("edge_type", "eave")) or "eave"
        e_pitch = src_edge.pitch_rise if src_edge else None
        e_oh = src_edge.overhang if src_edge else None
        if etype == "tie_in" and e_oh is None:
            e_oh = 0.0
        new_edges.append(
            RoofEdge(
                wall_identifier="",
                edge_type=etype,
                pitch_rise=e_pitch,
                overhang=e_oh,
            )
        )
        if w is not None:
            h0 = float(getattr(w, "height", default_eave_height) or default_eave_height)
            h1 = float(getattr(w, "height_at_end", h0) or h0)
            eave_heights.append(min(h0, h1))

    roof.footprint_points = footprint_pts
    roof.edges = new_edges
    if roof.eave_height is None:
        roof.eave_height = min(eave_heights) if eave_heights else float(default_eave_height)
    roof.source_room_id = ""
    return True
