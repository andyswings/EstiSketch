"""Builders converting ParsedProject, XML, or Canvas state into SceneIR v1."""

from __future__ import annotations

import copy
import math
from pathlib import Path
from typing import Protocol, TypeVar

from ..components import is_ground_floor_level
from ..geometry.ceilings import (
    compute_tray_inner_polygon,
    effective_dropped_height,
    normalize_ceiling_type,
)
from ..geometry.skids import compute_room_skid_runners
from ..material_library import resolve_material_override
from .parsed import (
    INCH_TO_M,
    ParsedFixture,
    ParsedLevel,
    ParsedProject,
    ParsedWall,
    Point2D,
    Point3D,
    RgbColor,
    parse_estisketch_canvas,
    parse_estisketch_xml,
)
from .schema import (
    BeamIR,
    ColumnIR,
    CustomAssetIR,
    FixtureIR,
    FooterIR,
    GableInfillIR,
    LevelIR,
    MaterialOverrideIR,
    OpeningCutIR,
    OpeningIR,
    RailingIR,
    RimBandIR,
    RoofFacetIR,
    RoofIR,
    RoomIR,
    SCENE_IR_SCHEMA_VERSION,
    SceneDeltaIR,
    SceneIR,
    ShowerSpecsIR,
    StairIR,
    SunIR,
    WallIR,
    WallSegmentIR,
)
from .solvers import (
    StripSegment,
    _polys_overlap_2d,
    compute_centered_fixture_transform,
    compute_cutout_railing_segments,
    compute_hb5_stair_transform,
    compute_level_wall_miters,
    compute_mitered_strip_polygons,
    compute_opening_local_x,
    compute_plan_center,
    compute_room_hole_cutouts,
    compute_shed_tie_in_wall_extensions,
    compute_stair_footprint_parts,
    compute_stair_railing_paths_3d,
    compute_window_sill_height_m,
    inches_to_blender_xy,
    orient_interior_wall_chains,
    resolve_curved_wall_segment,
    resolve_opening_chain_placement,
    solve_project_roofs_3d,
    solve_column_roof_top_z,
    solve_room_ceiling_facets_3d,
    solve_room_ceiling_gable_walls_3d,
    tessellate_curved_wall_points,
)


class _HasId(Protocol):
    """Structural protocol for SceneIR entities keyed by ``id``."""

    id: str


_EntityT = TypeVar("_EntityT", bound=_HasId)


def _diff_entity_list(
    prev_items: list[_EntityT],
    curr_items: list[_EntityT],
    removed_ids: list[str],
) -> list[_EntityT]:
    """Return added or modified items and append deleted IDs to ``removed_ids``."""
    prev_by_id = {item.id: item for item in prev_items}
    curr_by_id = {item.id: item for item in curr_items}

    changed: list[_EntityT] = []
    for item in curr_items:
        old = prev_by_id.get(item.id)
        if old is None or old != item:
            changed.append(item)

    for old_id in prev_by_id:
        if old_id not in curr_by_id:
            removed_ids.append(old_id)

    return changed


def _seg_id(base_id: str, seg_idx: int, total_segs: int) -> str:
    """Return stable unique identifier for strip polygons belonging to a wall."""
    if total_segs <= 1:
        return base_id
    return f"{base_id}__seg_{seg_idx}"


def _resolve_exterior_finish_and_color(
    left_finish: str,
    right_finish: str,
    left_color: RgbColor | None,
    right_color: RgbColor | None,
    exterior_finish: str,
    fallback_finish: str = "Drywall",
) -> tuple[str, RgbColor | None]:
    """Select the exterior-side finish name and RGB tint for a wall, gable, or rim band."""
    lf = left_finish or "Drywall"
    rf = right_finish or "Drywall"
    ext = exterior_finish or ""
    lf_dry = lf.lower() == "drywall"
    rf_dry = rf.lower() == "drywall"

    if lf_dry and not rf_dry:
        return (rf, right_color)
    if rf_dry and not lf_dry:
        return (lf, left_color)

    if ext:
        ext_low = ext.lower()
        if rf.lower() == ext_low:
            return (rf, right_color)
        if lf.lower() == ext_low:
            return (lf, left_color)
        if lf_dry and rf_dry:
            return (ext, right_color if right_color is not None else left_color)

    if right_color is not None:
        return (rf or fallback_finish, right_color)
    if left_color is not None:
        return (lf or fallback_finish, left_color)
    if not rf_dry:
        return (rf, None)
    return (ext or fallback_finish, None)


def _blend_unit_tint(
    base_color: RgbColor | None,
    unit_color: RgbColor | None,
    strength: float = 0.45,
) -> RgbColor | None:
    """Blend ``base_color`` (or neutral drywall) toward ``unit_color`` for 3D unit overlay."""
    if unit_color is None:
        return base_color
    br, bg, bb = base_color if base_color is not None else (0.88, 0.88, 0.86)
    s = max(0.0, min(1.0, float(strength)))
    return (
        br * (1.0 - s) + unit_color[0] * s,
        bg * (1.0 - s) + unit_color[1] * s,
        bb * (1.0 - s) + unit_color[2] * s,
    )


def _resolve_countertop_mount_elevation_in(
    fx: ParsedFixture,
    fixtures: list[ParsedFixture],
) -> float:
    """Align countertop-mounted fixtures (drop-in sinks/cooktops) to host countertop top."""
    if fx.mount_surface != "countertop":
        return fx.elevation
    for host in fixtures:
        if host.identifier == fx.identifier or not host.has_countertop:
            continue
        if host.level_id != fx.level_id:
            continue
        dx = fx.x - host.x
        dy = fx.y - host.y
        rad = math.radians(host.rotation)
        cos_r = math.cos(rad)
        sin_r = math.sin(rad)
        lx = dx * cos_r + dy * sin_r
        ly = -dx * sin_r + dy * cos_r
        in_x = abs(lx) <= 0.5 * host.width + 2.0
        in_y = abs(ly) <= 0.5 * host.depth + host.countertop_overhang + 2.0
        near_top = abs(fx.elevation - (host.elevation + host.height)) <= host.countertop_thickness + 1.0
        if in_x and in_y and near_top:
            return host.elevation + host.height + host.countertop_thickness
    return fx.elevation


def _compute_room_floor_outer_in(
    room_pts_in: list[Point2D],
    level_walls: list[ParsedWall],
    is_upper_floor: bool,
) -> list[Point2D]:
    """Expand an interior room polygon outward under adjacent enclosing walls (inches).

    Preserves ``Room.points`` as the net interior face polygon for ceilings, tags, and
    flooring takeoffs while eliminating the bottom-view 3D gap between an inset floor
    slab and the walls sitting on or outside its perimeter.
    """
    pts = list(room_pts_in)
    if len(pts) >= 2 and math.hypot(pts[0][0] - pts[-1][0], pts[0][1] - pts[-1][1]) <= 1e-4:
        pts.pop()
    n = len(pts)
    if n < 3 or not level_walls:
        return []

    signed_area = 0.0
    for i in range(n):
        x1, y1 = pts[i]
        x2, y2 = pts[(i + 1) % n]
        signed_area += x1 * y2 - x2 * y1
    if abs(signed_area) <= 1.0:
        return []
    is_ccw = signed_area > 0.0

    edge_dirs: list[tuple[float, float]] = []
    edge_out_normals: list[tuple[float, float]] = []
    edge_deltas: list[float] = []

    for i in range(n):
        p0 = pts[i]
        p1 = pts[(i + 1) % n]
        dx = p1[0] - p0[0]
        dy = p1[1] - p0[1]
        edge_len = math.hypot(dx, dy)
        if edge_len <= 1.0:
            edge_dirs.append((1.0, 0.0))
            edge_out_normals.append((0.0, 0.0))
            edge_deltas.append(0.0)
            continue
        ux, uy = dx / edge_len, dy / edge_len
        # Outward unit normal points away from the room interior.
        out_n = (uy, -ux) if is_ccw else (-uy, ux)
        edge_dirs.append((ux, uy))
        edge_out_normals.append(out_n)

        best_err = 0.75
        best_wall: ParsedWall | None = None
        for pw in level_walls:
            if pw.symbolic or pw.is_curved:
                continue
            wdx = pw.end[0] - pw.start[0]
            wdy = pw.end[1] - pw.start[1]
            wlen = math.hypot(wdx, wdy)
            if wlen <= 1.0:
                continue
            wux, wuy = wdx / wlen, wdy / wlen
            if abs(ux * wux + uy * wuy) < 0.99:
                continue
            t0 = (pw.start[0] - p0[0]) * ux + (pw.start[1] - p0[1]) * uy
            t1 = (pw.end[0] - p0[0]) * ux + (pw.end[1] - p0[1]) * uy
            overlap = min(edge_len, max(t0, t1)) - max(0.0, min(t0, t1))
            if overlap <= min(2.0, edge_len * 0.25):
                continue
            perp = (pw.start[0] - p0[0]) * out_n[0] + (pw.start[1] - p0[1]) * out_n[1]
            if perp <= 0.0:
                continue
            err = abs(perp - 0.5 * pw.width)
            if err <= best_err:
                best_err = err
                best_wall = pw

        if best_wall is None:
            edge_deltas.append(0.0)
        elif best_wall.exterior_wall:
            if is_upper_floor:
                # Tuck 2mm into the centered RimBandIR without poking outside siding.
                edge_deltas.append(0.08)
            else:
                # Ground-floor slab extends to 3mm inside the exterior wall's outer face.
                edge_deltas.append(max(0.0, best_wall.width - 0.12))
        else:
            # Meet adjacent rooms cleanly at interior wall centerlines.
            edge_deltas.append(0.5 * best_wall.width)

    if not any(d > 1e-4 for d in edge_deltas):
        return []

    expanded: list[Point2D] = []
    for i in range(n):
        prev_i = (i - 1) % n
        d_prev = edge_deltas[prev_i]
        d_curr = edge_deltas[i]
        n_prev = edge_out_normals[prev_i]
        n_curr = edge_out_normals[i]
        u_prev = edge_dirs[prev_i]
        u_curr = edge_dirs[i]
        orig = pts[i]

        if d_prev <= 1e-4 and d_curr <= 1e-4:
            expanded.append(orig)
            continue

        det = u_prev[0] * (-u_curr[1]) - u_prev[1] * (-u_curr[0])
        if abs(det) > 1e-4:
            q_prev = (orig[0] + n_prev[0] * d_prev, orig[1] + n_prev[1] * d_prev)
            q_curr = (orig[0] + n_curr[0] * d_curr, orig[1] + n_curr[1] * d_curr)
            rhs_x = q_curr[0] - q_prev[0]
            rhs_y = q_curr[1] - q_prev[1]
            t_param = (rhs_x * (-u_curr[1]) - rhs_y * (-u_curr[0])) / det
            ix = q_prev[0] + u_prev[0] * t_param
            iy = q_prev[1] + u_prev[1] * t_param
            max_miter = 4.0 * max(d_prev, d_curr) + 1e-3
            if math.hypot(ix - orig[0], iy - orig[1]) <= max_miter:
                expanded.append((ix, iy))
                continue

        # Parallel or acute corner fallback: sum orthogonal shifts safely clamped.
        if d_prev >= d_curr:
            expanded.append((orig[0] + n_prev[0] * d_prev, orig[1] + n_prev[1] * d_prev))
        else:
            expanded.append((orig[0] + n_curr[0] * d_curr, orig[1] + n_curr[1] * d_curr))

    exp_area = 0.0
    for i in range(len(expanded)):
        x1, y1 = expanded[i]
        x2, y2 = expanded[(i + 1) % len(expanded)]
        exp_area += x1 * y2 - x2 * y1
    if abs(exp_area) < abs(signed_area) * 0.99:
        return []
    return expanded


def build_scene_ir(project: ParsedProject) -> SceneIR:
    """Build a complete centered-meter :class:`SceneIR` v1 from a ``ParsedProject``.

    Operates on a deep copy of ``project`` so ``orient_interior_wall_chains``
    does not mutate the caller's parsed project data.

    Args:
        project: Pure-Python parsed project whose dimensions are in inches.

    Returns:
        A complete :class:`SceneIR` instance (schema version 1) in meters.
    """
    work = copy.deepcopy(project)
    if not work.levels:
        work.levels.append(ParsedLevel(id="level_0", name="Level 1", elevation=0.0, height=96.0))

    orient_interior_wall_chains(work)
    cx, cy = compute_plan_center(work)

    level_by_id = {lvl.id: lvl for lvl in work.levels}
    default_level = work.levels[0]

    levels_ir = [
        LevelIR(
            id=lvl.id,
            name=lvl.name,
            elevation_m=lvl.elevation * INCH_TO_M,
            height_m=lvl.height * INCH_TO_M,
            floor_thickness_m=lvl.floor_thickness * INCH_TO_M,
        )
        for lvl in work.levels
    ]

    sun_ir = SunIR(
        north_angle_deg=work.north_angle,
        azimuth_deg=(145.0 - work.north_angle) % 360.0,
        elevation_deg=48.0,
    )

    # Assign unique SceneIR IDs per (set_index, wall_index) in case legacy files duplicate IDs.
    used_wall_ids: set[str] = set()
    wall_id_by_ref: dict[tuple[int, int], str] = {}
    for pw in work.walls:
        ref = (pw.set_index, pw.wall_index)
        base_id = pw.identifier or f"wall_{pw.set_index}_{pw.wall_index}"
        wid = base_id
        if wid in used_wall_ids:
            dup_idx = 1
            while f"{base_id}__dup_{dup_idx}" in used_wall_ids:
                dup_idx += 1
            wid = f"{base_id}__dup_{dup_idx}"
        used_wall_ids.add(wid)
        wall_id_by_ref[ref] = wid

    # Precompute per-level wall miter angles for straight non-symbolic walls.
    straight_wall_entries_by_level: dict[
        str, list[tuple[str, Point2D, Point2D, float, bool]]
    ] = {}
    for pw in work.walls:
        if pw.symbolic or pw.is_curved:
            continue
        p0_m = inches_to_blender_xy(pw.start[0], pw.start[1], cx, cy)
        p1_m = inches_to_blender_xy(pw.end[0], pw.end[1], cx, cy)
        thick_m = max(0.02, pw.width * INCH_TO_M)
        wid = wall_id_by_ref[(pw.set_index, pw.wall_index)]
        straight_wall_entries_by_level.setdefault(pw.level_id, []).append(
            (wid, p0_m, p1_m, thick_m, pw.exterior_wall)
        )

    wall_miters: dict[str, tuple[float, float]] = {}
    for entries in straight_wall_entries_by_level.values():
        wall_miters.update(compute_level_wall_miters(entries))

    # Build WallIR entries (non-symbolic walls) and lookup indices for openings.
    wall_ir_list: list[WallIR] = []
    wall_by_ref: dict[tuple[int, int], ParsedWall] = {}
    wall_ir_by_ref: dict[tuple[int, int], WallIR] = {}
    seg_lengths_by_ref: dict[tuple[int, int], list[float]] = {}

    for pw in work.walls:
        if pw.symbolic:
            continue
        ref = (pw.set_index, pw.wall_index)
        wid = wall_id_by_ref[ref]
        wall_by_ref[ref] = pw

        if pw.is_curved and pw.arc_center is not None and pw.arc_radius is not None:
            pts_in = tessellate_curved_wall_points(
                pw.start, pw.end, pw.arc_center, pw.arc_radius
            )
        else:
            pts_in = [pw.start, pw.end]
        pts_m = [inches_to_blender_xy(x, y, cx, cy) for x, y in pts_in]

        thick_m = max(0.02, pw.width * INCH_TO_M)
        h0_m = pw.height * INCH_TO_M
        h1_m = pw.height_at_end * INCH_TO_M
        num_segs = max(1, len(pts_m) - 1)
        miter_l, miter_r = wall_miters.get(wid, (0.0, 0.0))
        unit_rgb = (
            work.unit_colors.get(pw.unit_id)
            if work.show_unit_overlay and pw.unit_id
            else None
        )
        seg_left_color = _blend_unit_tint(pw.left_color, unit_rgb)
        seg_right_color = _blend_unit_tint(pw.right_color, unit_rgb)

        seg_irs: list[WallSegmentIR] = []
        seg_lens: list[float] = []
        for idx in range(len(pts_m) - 1):
            p0 = pts_m[idx]
            p1 = pts_m[idx + 1]
            seg_len = math.hypot(p1[0] - p0[0], p1[1] - p0[1])
            seg_lens.append(seg_len)
            t0 = idx / num_segs
            t1 = (idx + 1) / num_segs
            sh0 = h0_m + (h1_m - h0_m) * t0
            sh1 = h0_m + (h1_m - h0_m) * t1
            seg_irs.append(
                WallSegmentIR(
                    seg_index=idx,
                    start_m=p0,
                    end_m=p1,
                    thickness_m=thick_m,
                    height_start_m=sh0,
                    height_end_m=sh1,
                    left_angle_rad=miter_l if idx == 0 else 0.0,
                    right_angle_rad=miter_r if idx == num_segs - 1 else 0.0,
                    exterior=pw.exterior_wall,
                    left_finish=pw.left_finish,
                    right_finish=pw.right_finish,
                    left_color=seg_left_color,
                    right_color=seg_right_color,
                    left_baseboard=pw.left_baseboard,
                    right_baseboard=pw.right_baseboard,
                    baseboard_profile=pw.baseboard_profile,
                    left_crown=pw.left_crown,
                    right_crown=pw.right_crown,
                    left_chair_rail=pw.left_chair_rail,
                    right_chair_rail=pw.right_chair_rail,
                    trim_color=pw.trim_color,
                    left_tile_pattern=pw.left_tile_pattern,
                    right_tile_pattern=pw.right_tile_pattern,
                    left_tile_zone=pw.left_tile_zone,
                    right_tile_zone=pw.right_tile_zone,
                    left_tile_scale=pw.left_tile_scale,
                    right_tile_scale=pw.right_tile_scale,
                    left_tile_color=pw.left_tile_color,
                    right_tile_color=pw.right_tile_color,
                    stud_spacing_m=max(0.10, float(pw.stud_spacing or 16.0) * INCH_TO_M),
                    opening_cuts=[],
                )
            )

        wall_ir = WallIR(
            id=wid,
            level_id=pw.level_id,
            layer_id=pw.layer_id,
            visible=True,
            locked=False,
            segments=seg_irs,
            custom_3d_override=None,
        )
        wall_ir_list.append(wall_ir)
        wall_ir_by_ref[ref] = wall_ir
        seg_lengths_by_ref[ref] = seg_lens

    non_symbolic_walls = [w for w in work.walls if not w.symbolic]
    openings_ir: list[OpeningIR] = []

    def _register_opening(
        op_id: str,
        kind: str,
        host_pw: ParsedWall,
        ratio: float,
        op_width_in: float,
        op_height_in: float,
        style: str,
        swing: str,
        orientation: str,
        casing_profile: str = "standard",
        casing_color: tuple[float, float, float] | None = None,
        panel_material: str = "",
    ) -> None:
        host_ref = (host_pw.set_index, host_pw.wall_index)
        host_wir = wall_ir_by_ref.get(host_ref)
        seg_lens = seg_lengths_by_ref.get(host_ref, [])
        if host_wir is None or not host_wir.segments:
            return

        depth_m = max(0.05, host_pw.width * INCH_TO_M)
        if not host_pw.is_curved:
            placement = resolve_opening_chain_placement(
                host_pw, ratio, op_width_in, non_symbolic_walls
            )
            wall_len_m = seg_lens[0] if seg_lens else 0.0
            x_local_m = (
                placement.x_local_m
                if placement.cuts
                else compute_opening_local_x(ratio, wall_len_m, placement.width_m)
            )
            host_seg_index = 0
            host_min_h = placement.min_height_m
            width_m = placement.width_m
            height_m = max(0.2, min(op_height_in * INCH_TO_M, host_min_h - 0.03))
            z_local_m = (
                0.0
                if kind == "door"
                else compute_window_sill_height_m(height_m, host_min_h)
            )
            z0_cut = z_local_m
            z1_cut = z_local_m + height_m

            for cut in placement.cuts:
                cut_wir = wall_ir_by_ref.get((cut.wall.set_index, cut.wall.wall_index))
                if cut_wir and cut_wir.segments:
                    cut_wir.segments[0].opening_cuts.append(
                        OpeningCutIR(
                            opening_id=op_id,
                            x0_m=cut.x_start_m,
                            x1_m=cut.x_end_m,
                            z0_m=z0_cut,
                            z1_m=z1_cut,
                        )
                    )
        else:
            host_seg_index, local_ratio = resolve_curved_wall_segment(seg_lens, ratio)
            seg_ir = host_wir.segments[host_seg_index]
            seg_len_m = seg_lens[host_seg_index]
            width_m = max(0.1, min(op_width_in * INCH_TO_M, seg_len_m))
            x_local_m = compute_opening_local_x(local_ratio, seg_len_m, width_m)
            host_min_h = min(seg_ir.height_start_m, seg_ir.height_end_m)
            height_m = max(0.2, min(op_height_in * INCH_TO_M, host_min_h - 0.03))
            z_local_m = (
                0.0
                if kind == "door"
                else compute_window_sill_height_m(height_m, host_min_h)
            )
            seg_ir.opening_cuts.append(
                OpeningCutIR(
                    opening_id=op_id,
                    x0_m=x_local_m,
                    x1_m=x_local_m + width_m,
                    z0_m=z_local_m,
                    z1_m=z_local_m + height_m,
                )
            )

        openings_ir.append(
            OpeningIR(
                id=op_id,
                kind=kind,
                host_wall_id=host_wir.id,
                host_seg_index=host_seg_index,
                x_local_m=x_local_m,
                z_local_m=z_local_m,
                width_m=width_m,
                depth_m=depth_m,
                height_m=height_m,
                style=style,
                swing=swing,
                orientation=orientation,
                casing_profile=casing_profile,
                casing_color=casing_color,
                panel_material=panel_material,
            )
        )

    for pd in work.doors:
        host_pw = wall_by_ref.get((pd.set_index, pd.wall_index))
        if host_pw is not None:
            _register_opening(
                op_id=pd.identifier,
                kind="door",
                host_pw=host_pw,
                ratio=pd.ratio,
                op_width_in=pd.width,
                op_height_in=pd.height,
                style=pd.door_type,
                swing=pd.swing,
                orientation=pd.orientation,
                casing_profile=pd.casing_profile,
                casing_color=pd.casing_color,
                panel_material=pd.panel_material,
            )

    for pw_win in work.windows:
        host_pw = wall_by_ref.get((pw_win.set_index, pw_win.wall_index))
        if host_pw is not None:
            _register_opening(
                op_id=pw_win.identifier,
                kind="window",
                host_pw=host_pw,
                ratio=pw_win.ratio,
                op_width_in=pw_win.width,
                op_height_in=pw_win.height,
                style=pw_win.window_type,
                swing="",
                orientation="",
                casing_profile=pw_win.casing_profile,
                casing_color=pw_win.casing_color,
            )

    # Pre-solve roofs so cathedral/sloped room ceilings and conical tie-ins align cleanly.
    solved_roofs = solve_project_roofs_3d(work)

    # Rooms & cutouts
    cutouts_by_room = compute_room_hole_cutouts(work)
    seen_cutout_rail_keys: set[tuple[str, tuple[float, float], tuple[float, float]]] = set()
    rooms_ir: list[RoomIR] = []
    skid_beams_ir: list[BeamIR] = []
    for room in work.rooms:
        lvl = level_by_id.get(room.level_id, default_level)
        outer_m = [inches_to_blender_xy(x, y, cx, cy) for x, y in room.points]
        room_cuts = cutouts_by_room.get(room.identifier, [])
        floor_holes_m = [
            [inches_to_blender_xy(x, y, cx, cy) for x, y in cut.points]
            for cut in room_cuts
            if cut.cuts_floor
        ]
        ceiling_holes_m = [
            [inches_to_blender_xy(x, y, cx, cy) for x, y in cut.points]
            for cut in room_cuts
            if cut.cuts_ceiling
        ]
        ctype = normalize_ceiling_type(room.ceiling_type)
        ceiling_facets_m: list[list[Point3D]] = []
        if ctype not in ("none", "tray") and (ctype in ("cathedral", "vaulted") or not ceiling_holes_m):
            ceil_polys_in = solve_room_ceiling_facets_3d(room, lvl.elevation, solved_roofs)
            for poly_in in ceil_polys_in:
                poly_m: list[Point3D] = []
                for x_in, y_in, z_in in poly_in:
                    xm, ym = inches_to_blender_xy(x_in, y_in, cx, cy)
                    poly_m.append((xm, ym, z_in * INCH_TO_M))
                ceiling_facets_m.append(poly_m)

        ceiling_gable_walls_m: list[list[Point3D]] = []
        if ctype == "vaulted" and ceiling_facets_m:
            for gpoly_in in solve_room_ceiling_gable_walls_3d(room, lvl.elevation, solved_roofs):
                gpoly_m: list[Point3D] = []
                for x_in, y_in, z_in in gpoly_in:
                    xm, ym = inches_to_blender_xy(x_in, y_in, cx, cy)
                    gpoly_m.append((xm, ym, z_in * INCH_TO_M))
                ceiling_gable_walls_m.append(gpoly_m)

        guardrail_paths_m: list[list[Point3D]] = []
        guardrail_h_in = 36.0
        z_floor_m = lvl.elevation * INCH_TO_M
        candidate_polys_with_h: list[tuple[list[Point2D], float]] = []
        for fo in work.floor_openings:
            if fo.ceiling_only or not fo.has_railing:
                continue
            if fo.level_id and fo.level_id != room.level_id:
                continue
            if _polys_overlap_2d(room.points, fo.points):
                candidate_polys_with_h.append((fo.points, max(24.0, fo.rail_height)))
        for st in work.stairs:
            if st.has_opening_railing and st.end_level_id == room.level_id:
                for part in compute_stair_footprint_parts(st):
                    if _polys_overlap_2d(room.points, part):
                        candidate_polys_with_h.append((part, max(24.0, st.rail_height)))
        for poly_in, rh_in in candidate_polys_with_h:
            guardrail_h_in = max(guardrail_h_in, rh_in)
            for a_in, b_in in compute_cutout_railing_segments(
                poly_in, room.level_id, non_symbolic_walls, work.stairs
            ):
                p0_k = (round(a_in[0], 2), round(a_in[1], 2))
                p1_k = (round(b_in[0], 2), round(b_in[1], 2))
                edge_k = (room.level_id, min(p0_k, p1_k), max(p0_k, p1_k))
                if edge_k in seen_cutout_rail_keys:
                    continue
                seen_cutout_rail_keys.add(edge_k)
                ax_m, ay_m = inches_to_blender_xy(a_in[0], a_in[1], cx, cy)
                bx_m, by_m = inches_to_blender_xy(b_in[0], b_in[1], cx, cy)
                guardrail_paths_m.append([(ax_m, ay_m, z_floor_m), (bx_m, by_m, z_floor_m)])

        ceiling_slab_top_m = 0.0
        ceiling_tray_inner_m: list[Point2D] = []
        if ctype == "none":
            ceiling_z_m = lvl.elevation * INCH_TO_M
        elif ctype in ("dropped", "tray"):
            z_drop_in = effective_dropped_height(room.height, room.ceiling_drop)
            ceiling_z_m = (lvl.elevation + z_drop_in) * INCH_TO_M
            ceiling_slab_top_m = (lvl.elevation + room.height) * INCH_TO_M
            if ctype == "tray":
                inner_in = compute_tray_inner_polygon(room.points, room.tray_border_width)
                ceiling_tray_inner_m = [
                    inches_to_blender_xy(x, y, cx, cy) for x, y in inner_in
                ]
        else:
            ceiling_z_m = (lvl.elevation + room.height) * INCH_TO_M

        thick_in = room.slab_thickness if room.is_slab else lvl.floor_thickness
        level_walls = [w for w in non_symbolic_walls if w.level_id == room.level_id]
        is_upper_floor = (lvl.elevation - thick_in) * INCH_TO_M > 0.05
        floor_outer_in = _compute_room_floor_outer_in(
            room.points, level_walls, is_upper_floor
        )
        floor_outer_m = [
            inches_to_blender_xy(x, y, cx, cy) for x, y in floor_outer_in
        ]
        rooms_ir.append(
            RoomIR(
                id=room.identifier,
                level_id=room.level_id,
                name=room.name,
                outer_m=outer_m,
                floor_outer_m=floor_outer_m,
                floor_holes_m=floor_holes_m,
                ceiling_holes_m=ceiling_holes_m,
                ceiling_facets_m=ceiling_facets_m,
                z_top_m=lvl.elevation * INCH_TO_M,
                thickness_m=max(0.02, thick_in * INCH_TO_M),
                ceiling_z_m=ceiling_z_m,
                floor_pattern=room.floor_pattern,
                pattern_rotation_deg=room.pattern_rotation,
                pattern_scale=room.pattern_scale,
                ceiling_pattern=room.ceiling_pattern,
                ceiling_pattern_rotation_deg=room.ceiling_pattern_rotation,
                ceiling_pattern_scale=room.ceiling_pattern_scale,
                ceiling_color=room.ceiling_color,
                guardrail_paths_m=guardrail_paths_m,
                guardrail_height_m=guardrail_h_in * INCH_TO_M,
                ceiling_slab_top_m=ceiling_slab_top_m,
                ceiling_tray_inner_m=ceiling_tray_inner_m,
                ceiling_gable_walls_m=ceiling_gable_walls_m,
            )
        )
        skid_poly_in = floor_outer_in if len(floor_outer_in) >= 3 else room.points
        if (
            getattr(room, "foundation_type", "none") == "skids"
            and is_ground_floor_level(room.level_id, work.levels)
            and len(skid_poly_in) >= 3
        ):
            runners = compute_room_skid_runners(
                skid_poly_in,
                skid_size=getattr(room, "skid_size", "4x6"),
                skid_spacing_in=float(getattr(room, "skid_spacing", 48.0) or 48.0),
                skid_direction=getattr(room, "skid_direction", "auto"),
            )
            for s_idx, runner in enumerate(runners):
                sx_m, sy_m = inches_to_blender_xy(
                    runner.start[0], runner.start[1], cx, cy
                )
                ex_m, ey_m = inches_to_blender_xy(
                    runner.end[0], runner.end[1], cx, cy
                )
                skid_beams_ir.append(
                    BeamIR(
                        id=f"skid:{room.identifier}:{s_idx}",
                        level_id=lvl.id,
                        start_m=(sx_m, sy_m),
                        end_m=(ex_m, ey_m),
                        width_m=runner.width_in * INCH_TO_M,
                        depth_m=runner.depth_in * INCH_TO_M,
                        elevation_m=(lvl.elevation - thick_in - runner.depth_in) * INCH_TO_M,
                        beam_type="skid",
                        material="treated_wood",
                        profile="rectangular",
                    )
                )

    # Roofs
    ext_siding = ""
    for pw in non_symbolic_walls:
        if pw.exterior_wall and pw.exterior_finish:
            ext_siding = pw.exterior_finish
            break
    roofs_ir: list[RoofIR] = []
    for solved in solved_roofs:
        facets_ir: list[RoofFacetIR] = []
        for facet in solved.facets:
            verts_m = []
            for x_in, y_in, z_in in facet.vertices_3d:
                xm, ym = inches_to_blender_xy(x_in, y_in, cx, cy)
                verts_m.append((xm, ym, z_in * INCH_TO_M))
            facets_ir.append(RoofFacetIR(vertices_m=verts_m, pitch_rise=facet.pitch_rise))

        infills_ir: list[GableInfillIR] = []
        for infill in solved.gable_infills:
            infill_fin, infill_col = _resolve_exterior_finish_and_color(
                infill.left_finish,
                infill.right_finish,
                infill.left_color,
                infill.right_color,
                infill.exterior_finish,
                ext_siding or "Drywall",
            )
            infills_ir.append(
                GableInfillIR(
                    p_start_m=inches_to_blender_xy(
                        infill.p_start[0], infill.p_start[1], cx, cy
                    ),
                    p_end_m=inches_to_blender_xy(infill.p_end[0], infill.p_end[1], cx, cy),
                    p_peak_m=inches_to_blender_xy(infill.p_peak[0], infill.p_peak[1], cx, cy),
                    z_base_m=infill.z_base * INCH_TO_M,
                    z_peak_m=infill.z_peak * INCH_TO_M,
                    thickness_m=max(0.02, infill.thickness * INCH_TO_M),
                    finish=infill_fin,
                    level_id=infill.level_id,
                    color=infill_col,
                    left_finish=infill.left_finish,
                    right_finish=infill.right_finish,
                    left_color=infill.left_color,
                    right_color=infill.right_color,
                    z_end_m=(
                        infill.z_end * INCH_TO_M if infill.z_end is not None else None
                    ),
                )
            )
        roofs_ir.append(
            RoofIR(
                id=solved.roof_id,
                level_id=solved.level_id,
                material=solved.material,
                thickness_m=8.0 * INCH_TO_M,
                facets=facets_ir,
                gable_infills=infills_ir,
            )
        )

    # Footers (ground-floor level only)
    footer_groups: dict[tuple[str, float], list[ParsedWall]] = {}
    for pw in work.walls:
        if pw.footer and is_ground_floor_level(pw.level_id, work.levels):
            footer_groups.setdefault((pw.level_id, round(pw.footer_depth, 3)), []).append(pw)

    footers_ir: list[FooterIR] = []
    for (lvl_id, _), group_walls in footer_groups.items():
        lvl = level_by_id.get(lvl_id, default_level)
        segs: list[StripSegment] = []
        seg_ranges: list[tuple[ParsedWall, int, int]] = []
        for pw in group_walls:
            if pw.is_curved and pw.arc_center is not None and pw.arc_radius is not None:
                pts_in = tessellate_curved_wall_points(
                    pw.start, pw.end, pw.arc_center, pw.arc_radius
                )
            else:
                pts_in = [pw.start, pw.end]
            pts_m = [inches_to_blender_xy(x, y, cx, cy) for x, y in pts_in]
            thick_m = max(0.02, pw.width * INCH_TO_M)
            left_off_m = max(0.0, pw.footer_left_offset * INCH_TO_M)
            right_off_m = max(0.0, pw.footer_right_offset * INCH_TO_M)
            y0 = -(thick_m / 2.0 + left_off_m)
            y1 = thick_m / 2.0 + right_off_m
            start_idx = len(segs)
            for idx in range(len(pts_m) - 1):
                segs.append(StripSegment(pts_m[idx], pts_m[idx + 1], y0, y1))
            seg_ranges.append((pw, start_idx, len(segs)))

        polys = compute_mitered_strip_polygons(segs)
        for pw, s_idx, e_idx in seg_ranges:
            seg_polys = [poly for poly in polys[s_idx:e_idx] if len(poly) >= 3]
            wid = wall_id_by_ref.get((pw.set_index, pw.wall_index), pw.identifier)
            for p_idx, poly in enumerate(seg_polys):
                footers_ir.append(
                    FooterIR(
                        id=_seg_id(f"footer:{wid}", p_idx, len(seg_polys)),
                        level_id=lvl.id,
                        footprint_m=poly,
                        z_top_m=lvl.elevation * INCH_TO_M,
                        depth_m=max(0.05, pw.footer_depth * INCH_TO_M),
                    )
                )

    # Rim bands for upper levels
    rim_bands_ir: list[RimBandIR] = []
    for lvl in work.levels:
        if lvl.elevation <= 0.1 or lvl.floor_thickness <= 0.01:
            continue
        ext_walls = [
            pw
            for pw in non_symbolic_walls
            if pw.level_id == lvl.id and pw.exterior_wall
        ]
        if not ext_walls:
            continue
        z_bot_m = (lvl.elevation - lvl.floor_thickness) * INCH_TO_M
        height_m = lvl.floor_thickness * INCH_TO_M
        segs = []
        seg_ranges = []
        for pw in ext_walls:
            if pw.is_curved and pw.arc_center is not None and pw.arc_radius is not None:
                pts_in = tessellate_curved_wall_points(
                    pw.start, pw.end, pw.arc_center, pw.arc_radius
                )
            else:
                pts_in = [pw.start, pw.end]
            pts_m = [inches_to_blender_xy(x, y, cx, cy) for x, y in pts_in]
            thick_m = max(0.02, pw.width * INCH_TO_M)
            start_idx = len(segs)
            for idx in range(len(pts_m) - 1):
                segs.append(StripSegment(pts_m[idx], pts_m[idx + 1], -thick_m / 2.0, thick_m / 2.0))
            seg_ranges.append((pw, start_idx, len(segs)))

        polys = compute_mitered_strip_polygons(segs)
        for pw, s_idx, e_idx in seg_ranges:
            rim_fin, rim_col = _resolve_exterior_finish_and_color(
                pw.left_finish,
                pw.right_finish,
                pw.left_color,
                pw.right_color,
                pw.exterior_finish,
                ext_siding or "Drywall",
            )
            seg_polys = [poly for poly in polys[s_idx:e_idx] if len(poly) >= 3]
            wid = wall_id_by_ref.get((pw.set_index, pw.wall_index), pw.identifier)
            for p_idx, poly in enumerate(seg_polys):
                rim_bands_ir.append(
                    RimBandIR(
                        id=_seg_id(f"rim:{wid}", p_idx, len(seg_polys)),
                        level_id=lvl.id,
                        footprint_m=poly,
                        z_bottom_m=z_bot_m,
                        height_m=height_m,
                        finish=rim_fin,
                        color=rim_col,
                    )
                )

    # Exterior wall extensions above walls under tied-in porch shed roofs
    wall_by_id_map = {pw.identifier: pw for pw in non_symbolic_walls if pw.identifier}
    for ext_idx, ext in enumerate(compute_shed_tie_in_wall_extensions(work, solved_roofs)):
        pw = wall_by_id_map.get(ext.wall_id)
        if pw is None:
            continue
        wid = wall_id_by_ref.get((pw.set_index, pw.wall_index), pw.identifier)
        a_m = inches_to_blender_xy(ext.p_start[0], ext.p_start[1], cx, cy)
        b_m = inches_to_blender_xy(ext.p_end[0], ext.p_end[1], cx, cy)
        dx_m = b_m[0] - a_m[0]
        dy_m = b_m[1] - a_m[1]
        seg_len_m = math.hypot(dx_m, dy_m)
        if seg_len_m <= 1e-4:
            continue
        d_ux, d_uy = dx_m / seg_len_m, dy_m / seg_len_m
        n_ux, n_uy = -d_uy, d_ux
        thick_m = max(0.02, ext.thickness * INCH_TO_M)
        half_t = thick_m * 0.5
        miter_l, miter_r = wall_miters.get(wid, (0.0, 0.0))
        max_shear = 4.0 * half_t
        half_shear_l = (
            max(-max_shear, min(max_shear, math.tan(miter_l) * half_t))
            if ext.s_start <= 1.0
            else 0.0
        )
        half_shear_r = (
            max(-max_shear, min(max_shear, math.tan(miter_r) * half_t))
            if ext.s_end >= ext.wall_length - 1.0
            else 0.0
        )
        u_l0 = -half_shear_l
        u_l1 = seg_len_m - half_shear_r
        if u_l1 - u_l0 <= 1e-4:
            u_l0 = 0.0
            u_l1 = seg_len_m
        u_r0 = half_shear_l
        u_r1 = seg_len_m + half_shear_r
        if u_r1 - u_r0 <= 1e-4:
            u_r0 = 0.0
            u_r1 = seg_len_m
        p_l0 = (
            a_m[0] + d_ux * u_l0 - n_ux * half_t,
            a_m[1] + d_uy * u_l0 - n_uy * half_t,
        )
        p_l1 = (
            a_m[0] + d_ux * u_l1 - n_ux * half_t,
            a_m[1] + d_uy * u_l1 - n_uy * half_t,
        )
        p_r1 = (
            a_m[0] + d_ux * u_r1 + n_ux * half_t,
            a_m[1] + d_uy * u_r1 + n_uy * half_t,
        )
        p_r0 = (
            a_m[0] + d_ux * u_r0 + n_ux * half_t,
            a_m[1] + d_uy * u_r0 + n_uy * half_t,
        )
        fin, col = _resolve_exterior_finish_and_color(
            pw.left_finish,
            pw.right_finish,
            pw.left_color,
            pw.right_color,
            pw.exterior_finish,
            ext_siding or "Vinyl Siding",
        )
        rim_bands_ir.append(
            RimBandIR(
                id=f"porch_ext:{ext.shed_roof_id}:{wid}:{ext_idx}",
                level_id=ext.level_id,
                footprint_m=[p_l0, p_l1, p_r1, p_r0],
                z_bottom_m=ext.z_bottom * INCH_TO_M,
                height_m=(ext.z_top - ext.z_bottom) * INCH_TO_M,
                finish=fin,
                color=col,
            )
        )

    # Stairs
    stairs_ir: list[StairIR] = []
    for stair in work.stairs:
        lvl = level_by_id.get(stair.start_level_id)
        if lvl is None:
            lvl = level_by_id.get(stair.level_id) or default_level
        loc_m, rot_z_rad = compute_hb5_stair_transform(stair, lvl.elevation, cx, cy)
        rail_paths_in = compute_stair_railing_paths_3d(stair, lvl.elevation)
        rail_paths_m = [
            [
                (*inches_to_blender_xy(px, py, cx, cy), pz * INCH_TO_M)
                for px, py, pz in path
            ]
            for path in rail_paths_in
        ]
        stairs_ir.append(
            StairIR(
                id=stair.identifier,
                level_id=lvl.id,
                stair_type=stair.stair_type,
                loc_m=loc_m,
                rot_z_rad=rot_z_rad,
                width_m=stair.width * INCH_TO_M,
                total_rise_m=stair.total_rise * INCH_TO_M,
                num_steps=stair.num_steps,
                tread_depth_m=stair.tread_depth * INCH_TO_M,
                total_run_m=stair.total_run * INCH_TO_M,
                turn_direction=stair.turn_direction,
                landing_depth_m=stair.landing_depth * INCH_TO_M,
                steps_before_landing=stair.steps_before_landing,
                winder_count=stair.winder_count,
                inner_radius_m=stair.inner_radius * INCH_TO_M,
                rotation_degrees=stair.rotation_degrees,
                has_left_rail=stair.has_left_rail,
                has_right_rail=stair.has_right_rail,
                rail_height_m=stair.rail_height * INCH_TO_M,
                railing_paths_m=rail_paths_m,
            )
        )

    # Fixtures
    fixtures_ir: list[FixtureIR] = []
    for fx in work.fixtures:
        lvl = level_by_id.get(fx.level_id, default_level)
        loc_m, rot_z_rad = compute_centered_fixture_transform(fx, lvl.elevation, cx, cy)
        resolved_elev_in = _resolve_countertop_mount_elevation_in(fx, work.fixtures)
        if resolved_elev_in != fx.elevation:
            loc_m = (loc_m[0], loc_m[1], (lvl.elevation + resolved_elev_in) * INCH_TO_M)
        effective_height_in = fx.height + (
            fx.countertop_thickness if fx.has_countertop else 0.0
        )
        resolved_overrides: dict[str, MaterialOverrideIR] = {}
        for slot_key, raw_ov in getattr(fx, "material_overrides", {}).items():
            if not isinstance(raw_ov, dict):
                continue
            ov_kwargs, _tex = resolve_material_override(raw_ov)
            if ov_kwargs:
                resolved_overrides[str(slot_key)] = MaterialOverrideIR(**ov_kwargs)
        shower_specs_ir: ShowerSpecsIR | None = None
        if fx.symbol_type == "custom_tile_shower":
            from ..fixtures_catalog import normalize_shower_specs

            ss = normalize_shower_specs(getattr(fx, "shower_specs", None))
            tile_h_in = float(ss["tile_height_in"])  # type: ignore[arg-type]
            bench_w_in = float(ss["bench_width_in"])  # type: ignore[arg-type]
            shower_specs_ir = ShowerSpecsIR(
                tiled_walls=int(ss["tiled_walls"]),  # type: ignore[arg-type]
                tile_height_m=tile_h_in * INCH_TO_M,
                tile_ceiling=bool(ss["tile_ceiling"]),
                pan_type=str(ss["pan_type"]),
                waterproofing_system=str(ss["waterproofing_system"]),
                curb_type=str(ss["curb_type"]),
                drain_type=str(ss["drain_type"]),
                glass_enclosure=str(ss["glass_enclosure"]),
                niche_count=int(ss["niche_count"]),  # type: ignore[arg-type]
                has_bench=bool(ss["has_bench"]),
                bench_width_m=bench_w_in * INCH_TO_M,
                wall_tile_type=str(ss["wall_tile_type"]),
                floor_tile_type=str(ss["floor_tile_type"]),
            )
        fixtures_ir.append(
            FixtureIR(
                id=fx.identifier,
                level_id=lvl.id,
                symbol_type=fx.symbol_type,
                category=fx.category,
                loc_m=loc_m,
                rot_z_rad=rot_z_rad,
                width_m=fx.width * INCH_TO_M,
                depth_m=fx.depth * INCH_TO_M,
                height_m=effective_height_in * INCH_TO_M,
                has_countertop=fx.has_countertop,
                countertop_overhang_m=fx.countertop_overhang * INCH_TO_M,
                countertop_thickness_m=fx.countertop_thickness * INCH_TO_M,
                countertop_material=fx.countertop_material,
                has_backsplash=fx.has_backsplash,
                fill_color=fx.fill_color,
                countertop_color=fx.countertop_color,
                material_overrides=resolved_overrides,
                custom_glb_path=(fx.custom_glb_path or None),
                shower_specs=shower_specs_ir,
            )
        )

    columns_ir: list[ColumnIR] = []
    for col in getattr(work, "columns", []):
        lvl = level_by_id.get(col.level_id, default_level)
        xm, ym = inches_to_blender_xy(col.x, col.y, cx, cy)
        roof_top_z = solve_column_roof_top_z(
            col,
            lvl.elevation,
            solved_roofs,
            work.rooms,
            getattr(work, "beams", ()),
        )
        if roof_top_z is not None:
            eff_height_in = max(6.0, roof_top_z - (lvl.elevation + col.base_elevation))
        else:
            eff_height_in = col.height
        columns_ir.append(
            ColumnIR(
                id=col.identifier,
                level_id=lvl.id,
                shape=col.shape,
                loc_m=(xm, ym, (lvl.elevation + col.base_elevation) * INCH_TO_M),
                rot_z_rad=-math.radians(col.rotation),
                width_m=col.width * INCH_TO_M,
                depth_m=col.depth * INCH_TO_M,
                height_m=eff_height_in * INCH_TO_M,
                material=col.material,
                color=col.color,
                has_base_trim=col.has_base_trim,
                has_capital=col.has_capital,
            )
        )

    beams_ir: list[BeamIR] = list(skid_beams_ir)
    for beam in getattr(work, "beams", []):
        lvl = level_by_id.get(beam.level_id, default_level)
        sx_m, sy_m = inches_to_blender_xy(beam.start[0], beam.start[1], cx, cy)
        ex_m, ey_m = inches_to_blender_xy(beam.end[0], beam.end[1], cx, cy)
        beams_ir.append(
            BeamIR(
                id=beam.identifier,
                level_id=lvl.id,
                start_m=(sx_m, sy_m),
                end_m=(ex_m, ey_m),
                width_m=beam.width * INCH_TO_M,
                depth_m=beam.depth * INCH_TO_M,
                elevation_m=(lvl.elevation + beam.elevation) * INCH_TO_M,
                beam_type=beam.beam_type,
                material=beam.material,
                profile=beam.profile,
                cantilever_start_m=beam.cantilever_start * INCH_TO_M,
                cantilever_end_m=beam.cantilever_end * INCH_TO_M,
                color=beam.color,
            )
        )

    railings_ir: list[RailingIR] = []
    for rail in getattr(work, "railings", []):
        lvl = level_by_id.get(rail.level_id, default_level)
        sx_m, sy_m = inches_to_blender_xy(rail.start[0], rail.start[1], cx, cy)
        ex_m, ey_m = inches_to_blender_xy(rail.end[0], rail.end[1], cx, cy)
        railings_ir.append(
            RailingIR(
                id=rail.identifier,
                level_id=lvl.id,
                start_m=(sx_m, sy_m),
                end_m=(ex_m, ey_m),
                height_m=rail.height * INCH_TO_M,
                elevation_m=(lvl.elevation + rail.elevation) * INCH_TO_M,
                rail_width_m=rail.rail_width * INCH_TO_M,
                post_size_m=rail.post_size * INCH_TO_M,
                post_spacing_m=rail.post_spacing * INCH_TO_M,
                baluster_spacing_m=rail.baluster_spacing * INCH_TO_M,
                bottom_clearance_m=rail.bottom_clearance * INCH_TO_M,
                style=rail.style,
                material=rail.material,
                include_start_post=rail.include_start_post,
                include_end_post=rail.include_end_post,
                color=rail.color,
            )
        )

    custom_assets_ir: list[CustomAssetIR] = []
    for ca in work.custom_assets:
        xm, ym = inches_to_blender_xy(ca.x, ca.y, cx, cy)
        custom_assets_ir.append(
            CustomAssetIR(
                id=ca.identifier,
                path=ca.glb_path,
                loc_m=(xm, ym, ca.z * INCH_TO_M),
                rot_z_rad=-math.radians(ca.rotation),
                scale=ca.scale,
            )
        )

    return SceneIR(
        schema_version=SCENE_IR_SCHEMA_VERSION,
        plan_center_in=(cx, cy),
        sun=sun_ir,
        levels=levels_ir,
        walls=wall_ir_list,
        openings=openings_ir,
        rooms=rooms_ir,
        roofs=roofs_ir,
        footers=footers_ir,
        rim_bands=rim_bands_ir,
        stairs=stairs_ir,
        fixtures=fixtures_ir,
        columns=columns_ir,
        beams=beams_ir,
        railings=railings_ir,
        custom_assets=custom_assets_ir,
    )


def build_scene_ir_from_xml(xml_path: str | Path) -> SceneIR:
    """Parse an EstiSketch ``.xml`` project file and build a :class:`SceneIR`."""
    return build_scene_ir(parse_estisketch_xml(xml_path))


def build_scene_ir_from_canvas(canvas: object) -> SceneIR:
    """Extract a live EstiSketch canvas directly into a :class:`SceneIR`."""
    return build_scene_ir(parse_estisketch_canvas(canvas))


def diff_scene_ir(prev: SceneIR, curr: SceneIR) -> SceneDeltaIR:
    """Compute an incremental :class:`SceneDeltaIR` between two snapshots.

    Args:
        prev: Previous :class:`SceneIR` state already loaded in the renderer.
        curr: Newly built :class:`SceneIR` state.

    Returns:
        A :class:`SceneDeltaIR` containing only added/modified entities and
        deleted entity IDs in ``removed_ids``.
    """
    removed_ids: list[str] = []
    return SceneDeltaIR(
        schema_version=curr.schema_version,
        plan_center_in=curr.plan_center_in,
        sun=curr.sun,
        levels=_diff_entity_list(prev.levels, curr.levels, removed_ids),
        walls=_diff_entity_list(prev.walls, curr.walls, removed_ids),
        openings=_diff_entity_list(prev.openings, curr.openings, removed_ids),
        rooms=_diff_entity_list(prev.rooms, curr.rooms, removed_ids),
        roofs=_diff_entity_list(prev.roofs, curr.roofs, removed_ids),
        footers=_diff_entity_list(prev.footers, curr.footers, removed_ids),
        rim_bands=_diff_entity_list(prev.rim_bands, curr.rim_bands, removed_ids),
        stairs=_diff_entity_list(prev.stairs, curr.stairs, removed_ids),
        fixtures=_diff_entity_list(prev.fixtures, curr.fixtures, removed_ids),
        columns=_diff_entity_list(prev.columns, curr.columns, removed_ids),
        beams=_diff_entity_list(prev.beams, curr.beams, removed_ids),
        railings=_diff_entity_list(prev.railings, curr.railings, removed_ids),
        custom_assets=_diff_entity_list(prev.custom_assets, curr.custom_assets, removed_ids),
        framing_members=_diff_entity_list(
            prev.framing_members, curr.framing_members, removed_ids
        ),
        removed_ids=sorted(set(removed_ids)),
    )
