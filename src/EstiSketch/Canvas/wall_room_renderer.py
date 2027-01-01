import math
from types import SimpleNamespace

import cairo
from ..components import is_layer_on_ground_floor
from ..geometry.arc_wall import (
    arc_baseboard_angle_spans,
    arc_wall_face_radii,
    arc_wall_params,
    is_curved_wall,
)
from ..geometry.ceilings import compute_2d_ceiling_overlay
from ..geometry.room_holes import sync_stair_holes
from ..geometry.room_summary import format_room_tag_lines, polygon_label_anchor
from ..geometry.skids import compute_room_skid_runners
from ..geometry.wall_chain import opening_chain_cut_intervals
from ..geometry.wall_joins import (
    WallJoinSegment,
    collect_wall_corner_joins,
    compute_baseboard_polylines,
)
from .canvas_themes import (
    adapt_ink_color,
    canvas_accent_blue,
    canvas_label_bg,
    CanvasPalette,
    resolve_canvas_palette,
)
from .stroke_utils import (
    apply_line_style_dash,
    resolve_line_style,
    resolve_object_color,
    resolve_stroke_width,
)
from ..scene_ir import (
    compute_cutout_railing_segments,
    compute_stair_footprint_parts,
    parse_estisketch_canvas,
)
from .floor_patterns import draw_floor_pattern, pattern_base_color


def _unit_color_map(canvas: object) -> dict[str, tuple[float, float, float]]:
    """Return ``{unit_id: (r, g, b)}`` for units defined on ``canvas``."""
    colors: dict[str, tuple[float, float, float]] = {}
    for unit in getattr(canvas, "building_units", []) or []:
        uid = str(getattr(unit, "id", "") or "")
        col = getattr(unit, "color", None)
        if uid and isinstance(col, (tuple, list)) and len(col) >= 3:
            colors[uid] = (float(col[0]), float(col[1]), float(col[2]))
    return colors


def _unit_name_map(canvas: object) -> dict[str, str]:
    """Return ``{unit_id: name}`` for units defined on ``canvas``."""
    names: dict[str, str] = {}
    for unit in getattr(canvas, "building_units", []) or []:
        uid = str(getattr(unit, "id", "") or "")
        if uid:
            names[uid] = str(getattr(unit, "name", "") or uid)
    return names


def _resolve_wall_level_id(canvas: object, wall: object) -> str:
    """Resolve the floor ``level_id`` for ``wall`` via its ``layer_id``."""
    layer_id = getattr(wall, "layer_id", "") or ""
    if layer_id and hasattr(canvas, "get_layer_by_id"):
        layer = canvas.get_layer_by_id(layer_id)
        if layer is not None:
            return getattr(layer, "level_id", "") or ""
    return ""


def _trace_wall_segment(cr: cairo.Context, wall: object, *, move_to_start: bool) -> None:
    """Append a straight or curved wall path segment onto ``cr``."""
    if move_to_start:
        cr.move_to(wall.start[0], wall.start[1])
    arc_center = getattr(wall, "arc_center", None)
    arc_radius = getattr(wall, "arc_radius", None)
    if not getattr(wall, "is_curved", False):
        cr.line_to(wall.end[0], wall.end[1])
        return
    if not isinstance(arc_center, (tuple, list)) or len(arc_center) != 2:
        cr.line_to(wall.end[0], wall.end[1])
        return
    if not isinstance(arc_radius, (int, float)) or arc_radius <= 0:
        cr.line_to(wall.end[0], wall.end[1])
        return
    cx, cy = float(arc_center[0]), float(arc_center[1])
    radius = float(arc_radius)
    start_angle = math.atan2(wall.start[1] - cy, wall.start[0] - cx)
    end_angle = math.atan2(wall.end[1] - cy, wall.end[0] - cx)
    angle_diff = end_angle - start_angle
    while angle_diff > math.pi:
        angle_diff -= 2 * math.pi
    while angle_diff < -math.pi:
        angle_diff += 2 * math.pi
    if angle_diff < 0:
        cr.arc_negative(cx, cy, radius, start_angle, end_angle)
    else:
        cr.arc(cx, cy, radius, start_angle, end_angle)


def _finish_wall_path(
    cr: cairo.Context,
    path_start_point: tuple[float, float] | None,
    path_start_wall: object | None,
    path_last_wall: object | None,
    already_mitered_pairs: set[tuple[int, int]],
) -> None:
    """Close and stroke the current Cairo wall subpath, recording mitered closing joins."""
    cur_pt = cr.get_current_point()
    if path_start_point is not None and all((
        abs(cur_pt[0] - path_start_point[0]) < 1e-4,
        abs(cur_pt[1] - path_start_point[1]) < 1e-4,
    )):
        cr.close_path()
        if all((
            path_start_wall is not None,
            path_last_wall is not None,
            path_start_wall is not path_last_wall,
            not getattr(path_start_wall, "is_curved", False),
            not getattr(path_last_wall, "is_curved", False),
        )):
            a_id, b_id = id(path_start_wall), id(path_last_wall)
            already_mitered_pairs.add((a_id, b_id) if a_id < b_id else (b_id, a_id))
    cr.stroke()


def _get_palette(canvas: object, *, printing: bool = False) -> CanvasPalette:
    getter = getattr(canvas, "get_2d_palette", None)
    if callable(getter):
        return getter(printing=printing)
    return resolve_canvas_palette(
        getattr(canvas, "config", None),
        printing=printing,
        system_dark=bool(getattr(canvas, "_system_dark_mode", False)),
    )


def _stroke_wall_chain(
    canvas: object,
    cr: cairo.Context,
    chain: list,
    is_visible,
    get_opacity,
    join_segments: list[WallJoinSegment],
    already_mitered_pairs: set[tuple[int, int]],
    *,
    palette: CanvasPalette | None = None,
) -> None:
    """Stroke connected segments in ``chain`` and collect straight walls for corner mitering."""
    path_active = False
    path_start_point: tuple[float, float] | None = None
    path_start_wall: object | None = None
    path_last_wall: object | None = None
    current_width_user = -1.0
    current_opacity = -1.0
    current_color: tuple[float, float, float] | None = None
    current_style = "solid"
    ppi = getattr(getattr(canvas, "config", None), "PIXELS_PER_INCH", 2.0)
    active_palette = palette or _get_palette(canvas)

    for wall in chain:
        if getattr(wall, "symbolic", False) or not is_visible(wall):
            if path_active:
                _finish_wall_path(
                    cr, path_start_point, path_start_wall, path_last_wall, already_mitered_pairs
                )
                path_active = False
            continue

        width_user = wall.width
        if width_user <= 0 and getattr(canvas, "_print_line_weights", None) is not None:
            width_user = resolve_stroke_width(canvas, "walls_outline", 1.0, canvas.zoom * ppi)
        opacity = get_opacity(wall)
        wall_rgb = resolve_object_color(
            canvas, wall, active_palette.wall_fill, palette=active_palette
        )
        wall_style = resolve_line_style(canvas, wall, "solid")

        if not getattr(wall, "is_curved", False):
            join_segments.append(
                WallJoinSegment(
                    wall_id=id(wall),
                    start=(float(wall.start[0]), float(wall.start[1])),
                    end=(float(wall.end[0]), float(wall.end[1])),
                    width=float(width_user),
                    opacity=float(opacity),
                    level_id=_resolve_wall_level_id(canvas, wall),
                    left_baseboard=bool(getattr(wall, "left_baseboard", False)),
                    right_baseboard=bool(getattr(wall, "right_baseboard", False)),
                )
            )

        should_start_new = True
        if path_active and path_last_wall is not None:
            connected = all((
                abs(path_last_wall.end[0] - wall.start[0]) < 1e-4,
                abs(path_last_wall.end[1] - wall.start[1]) < 1e-4,
            ))
            if all((
                connected,
                abs(width_user - current_width_user) < 1e-6,
                abs(opacity - current_opacity) < 1e-6,
                wall_rgb == current_color,
                wall_style == current_style,
            )):
                should_start_new = False

        if should_start_new:
            if path_active:
                _finish_wall_path(
                    cr, path_start_point, path_start_wall, path_last_wall, already_mitered_pairs
                )
            current_width_user = width_user
            current_opacity = opacity
            current_color = wall_rgb
            current_style = wall_style
            cr.set_line_width(current_width_user)
            cr.set_source_rgba(wall_rgb[0], wall_rgb[1], wall_rgb[2], current_opacity)
            apply_line_style_dash(cr, wall_style, canvas.zoom * ppi)
            _trace_wall_segment(cr, wall, move_to_start=True)
            path_start_point = wall.start
            path_start_wall = wall
            path_last_wall = wall
            path_active = True
        else:
            if all((
                path_last_wall is not None,
                not getattr(path_last_wall, "is_curved", False),
                not getattr(wall, "is_curved", False),
            )):
                a_id, b_id = id(path_last_wall), id(wall)
                already_mitered_pairs.add((a_id, b_id) if a_id < b_id else (b_id, a_id))
            _trace_wall_segment(cr, wall, move_to_start=False)
            path_last_wall = wall

    if path_active:
        _finish_wall_path(
            cr, path_start_point, path_start_wall, path_last_wall, already_mitered_pairs
        )
    cr.set_dash([])


def _collect_door_baseboard_cuts(
    canvas: object,
    is_visible,
    straight_walls_by_level: dict[str, list[object]],
) -> tuple[dict[int, list[tuple[float, float]]], dict[int, list[tuple[float, float]]]]:
    """Collect door opening baseboard cuts (inches for straight walls, ratio/width for arcs).

    Windows are intentionally ignored so baseboards continue beneath window sills.
    """
    straight_cuts_by_wall: dict[int, list[tuple[float, float]]] = {}
    curved_doors_by_wall: dict[int, list[tuple[float, float]]] = {}

    for door_item in getattr(canvas, "doors", None) or ():
        if not isinstance(door_item, (tuple, list)) or len(door_item) < 3:
            continue
        door_wall, door, ratio = door_item[0], door_item[1], door_item[2]
        if any((
            door_wall is None,
            door is None,
            getattr(door_wall, "symbolic", False),
            not is_visible(door),
            not is_visible(door_wall),
        )):
            continue
        door_width = float(getattr(door, "width", 0.0) or 0.0)
        if door_width <= 0.0:
            continue
        ratio_f = float(ratio)
        if is_curved_wall(door_wall):
            curved_doors_by_wall.setdefault(id(door_wall), []).append((ratio_f, door_width))
            continue
        level_id = _resolve_wall_level_id(canvas, door_wall)
        candidates = straight_walls_by_level.get(level_id, ())
        for member, t0, t1 in opening_chain_cut_intervals(
            door_wall, ratio_f, door_width, candidates
        ):
            straight_cuts_by_wall.setdefault(id(member), []).append((t0, t1))

    return straight_cuts_by_wall, curved_doors_by_wall


def _draw_wall_side_accents(
    cr,
    wall_set,
    is_visible,
    get_opacity,
    bb_line_width: float = 0.7,
    draw_straight_baseboards: bool = True,
    curved_door_openings: dict[int, list[tuple[float, float]]] | None = None,
):
    """Draw optional per-side finish colors and baseboard trim indicators on straight and curved walls."""
    for wall in wall_set:
        if not is_visible(wall) or getattr(wall, "symbolic", False):
            continue
        left_color = getattr(wall, "left_color", None)
        right_color = getattr(wall, "right_color", None)
        left_bb = bool(getattr(wall, "left_baseboard", False))
        right_bb = bool(getattr(wall, "right_baseboard", False))
        if not (left_color or right_color or left_bb or right_bb):
            continue

        opacity = get_opacity(wall)
        params = arc_wall_params(wall)
        if params is not None:
            cx, cy, _radius, start_angle, angle_diff = params
            radii = arc_wall_face_radii(wall)
            if radii is None:
                continue
            r_left, r_right = radii
            end_angle = start_angle + angle_diff
            strip_w = min(float(wall.width) * 0.28, 1.5)
            # Inward/outward signs for radial offset of strip and baseboard
            # left normal radial sign is (-1 if angle_diff >= 0 else +1)
            l_rad_sign = -1.0 if angle_diff >= 0.0 else 1.0
            r_rad_sign = -l_rad_sign
            door_openings = (curved_door_openings or {}).get(id(wall), ())

            cr.save()
            try:
                cr.set_line_cap(cairo.LINE_CAP_BUTT)
                for face_r, rad_sign, color, has_bb in (
                    (r_left, l_rad_sign, left_color, left_bb),
                    (r_right, r_rad_sign, right_color, right_bb),
                ):
                    if isinstance(color, (tuple, list)) and len(color) >= 3:
                        # Inset slightly into the wall face
                        r_strip = max(1e-3, face_r - rad_sign * (strip_w / 2.0))
                        cr.set_line_width(strip_w)
                        cr.set_source_rgba(
                            float(color[0]), float(color[1]), float(color[2]), opacity
                        )
                        if angle_diff < 0:
                            cr.arc_negative(cx, cy, r_strip, start_angle, end_angle)
                        else:
                            cr.arc(cx, cy, r_strip, start_angle, end_angle)
                        cr.stroke()
                    if has_bb:
                        r_bb = max(1e-3, face_r + rad_sign * 0.5)
                        cr.set_line_width(bb_line_width)
                        cr.set_source_rgba(0.55, 0.35, 0.18, opacity * 0.85)
                        for span_start, span_end in arc_baseboard_angle_spans(wall, door_openings):
                            if angle_diff < 0:
                                cr.arc_negative(cx, cy, r_bb, span_start, span_end)
                            else:
                                cr.arc(cx, cy, r_bb, span_start, span_end)
                            cr.stroke()
            finally:
                cr.restore()
            continue

        x1, y1 = wall.start
        x2, y2 = wall.end
        dx, dy = x2 - x1, y2 - y1
        length = math.hypot(dx, dy)
        if length < 1e-6:
            continue
        # Unit left normal: +normal is Left side, -normal is Right side
        nx, ny = -dy / length, dx / length
        half_w = float(wall.width) / 2.0
        opacity = get_opacity(wall)

        cr.save()
        try:
            cr.set_line_cap(cairo.LINE_CAP_BUTT)

            for sign, color, has_bb in (
                (1.0, left_color, left_bb),
                (-1.0, right_color, right_bb),
            ):
                if isinstance(color, (tuple, list)) and len(color) >= 3:
                    strip_w = min(float(wall.width) * 0.28, 1.5)
                    off = sign * (half_w - strip_w / 2.0)
                    cr.set_line_width(strip_w)
                    cr.set_source_rgba(float(color[0]), float(color[1]), float(color[2]), opacity)
                    cr.move_to(x1 + nx * off, y1 + ny * off)
                    cr.line_to(x2 + nx * off, y2 + ny * off)
                    cr.stroke()
                if has_bb and draw_straight_baseboards:
                    off = sign * (half_w + 0.5)
                    cr.set_line_width(bb_line_width)
                    cr.set_source_rgba(0.55, 0.35, 0.18, opacity * 0.85)
                    cr.move_to(x1 + nx * off, y1 + ny * off)
                    cr.line_to(x2 + nx * off, y2 + ny * off)
                    cr.stroke()
        finally:
            cr.restore()


def draw_walls(self, cr, printing=False):
    palette = _get_palette(self, printing=printing)
    cr.set_line_join(0)  # 0 = miter join.
    cr.set_line_cap(0)  # 0 = butt cap.
    cr.set_miter_limit(10.0)

    # Helper to check visibility
    def is_visible(obj):
        if hasattr(self, 'is_object_on_visible_layer'):
            return self.is_object_on_visible_layer(obj)
        return True

    def get_opacity(obj):
        if hasattr(self, 'get_object_opacity'):
            return self.get_object_opacity(obj)
        return 1.0

    # Presentation style: soft drop shadow under committed walls
    if palette.wall_shadow:
        cr.save()
        try:
            cr.translate(1.5, 1.5)
            shadow_a = 0.35 if palette.dark_canvas else 0.14
            for wall_set in self.wall_sets:
                for wall in wall_set or ():
                    if getattr(wall, "symbolic", False) or not is_visible(wall):
                        continue
                    cr.set_line_width(max(0.5, float(getattr(wall, "width", 4.5))))
                    cr.set_source_rgba(0.0, 0.0, 0.0, shadow_a * get_opacity(wall))
                    _trace_wall_segment(cr, wall, move_to_start=True)
                    cr.stroke()
        finally:
            cr.restore()

    join_segments: list[WallJoinSegment] = []
    already_mitered_pairs: set[tuple[int, int]] = set()

    # Draw wall sets (connected components)
    for wall_set in self.wall_sets:
        if wall_set:
            _stroke_wall_chain(
                self,
                cr,
                wall_set,
                is_visible,
                get_opacity,
                join_segments,
                already_mitered_pairs,
                palette=palette,
            )

    # Draw active drawing chain
    active_chain = []
    if self.walls:
        active_chain.extend(self.walls)
    if self.current_wall:
        active_chain.append(self.current_wall)
    if active_chain:
        _stroke_wall_chain(
            self,
            cr,
            active_chain,
            is_visible,
            get_opacity,
            join_segments,
            already_mitered_pairs,
            palette=palette,
        )

    # Sketch style: subtle hand-drawn graphite overrun strokes past straight wall corners
    if palette.sketch_overrun:
        cr.save()
        try:
            cr.set_line_width(0.45)
            cr.set_source_rgba(*palette.ink, 0.42)
            over = 1.5
            for seg in join_segments:
                dx = seg.end[0] - seg.start[0]
                dy = seg.end[1] - seg.start[1]
                length = math.hypot(dx, dy)
                if length < 1e-4:
                    continue
                ux, uy = dx / length, dy / length
                nx, ny = -uy * 0.4, ux * 0.4
                cr.move_to(seg.start[0] - ux * over + nx, seg.start[1] - uy * over + ny)
                cr.line_to(seg.end[0] + ux * over + nx, seg.end[1] + uy * over + ny)
                cr.stroke()
        finally:
            cr.restore()

    # Fill outer miter wedges for corners across separate wall_sets, reversed walls,
    # mixed thicknesses, broken stroke paths, and small endpoint gaps.
    corner_joins = collect_wall_corner_joins(
        join_segments,
        already_mitered_pairs=already_mitered_pairs,
        join_tol=0.5,
        miter_limit=10.0,
    )
    if corner_joins:
        cr.save()
        try:
            fill_rgb = palette.wall_fill
            for poly, join_opacity in corner_joins:
                cr.set_source_rgba(fill_rgb[0], fill_rgb[1], fill_rgb[2], join_opacity)
                cr.move_to(*poly[0])
                for pt in poly[1:]:
                    cr.line_to(*pt)
                cr.close_path()
                cr.fill()
        finally:
            cr.restore()

    straight_walls_by_level: dict[str, list[object]] = {}
    for wall_set in self.wall_sets:
        for wall in wall_set or ():
            if all((
                wall is not None,
                not getattr(wall, "symbolic", False),
                not is_curved_wall(wall),
                is_visible(wall),
            )):
                straight_walls_by_level.setdefault(
                    _resolve_wall_level_id(self, wall), []
                ).append(wall)
    for wall in active_chain:
        if all((
            wall is not None,
            not getattr(wall, "symbolic", False),
            not is_curved_wall(wall),
            is_visible(wall),
        )):
            straight_walls_by_level.setdefault(
                _resolve_wall_level_id(self, wall), []
            ).append(wall)
    straight_door_cuts, curved_door_openings = _collect_door_baseboard_cuts(
        self, is_visible, straight_walls_by_level
    )

    bb_lw = 0.7
    if getattr(self, "_print_line_weights", None) is not None:
        ppi = getattr(self.config, "PIXELS_PER_INCH", 2.0)
        bb_lw = resolve_stroke_width(self, "walls_outline", 0.7, self.zoom * ppi, factor=0.7)
    for wall_set in self.wall_sets:
        if wall_set:
            _draw_wall_side_accents(
                cr,
                wall_set,
                is_visible,
                get_opacity,
                bb_line_width=bb_lw,
                draw_straight_baseboards=False,
                curved_door_openings=curved_door_openings,
            )

    bb_polylines = compute_baseboard_polylines(
        join_segments,
        bb_offset=0.5,
        join_tol=0.5,
        miter_limit=10.0,
        opening_cuts=straight_door_cuts,
    )
    if bb_polylines:
        cr.save()
        try:
            cr.set_line_width(bb_lw)
            cr.set_line_join(cairo.LINE_JOIN_MITER)
            cr.set_line_cap(cairo.LINE_CAP_BUTT)
            cr.set_miter_limit(10.0)
            for pts, closed, bb_opacity in bb_polylines:
                if len(pts) < 2:
                    continue
                cr.set_source_rgba(0.55, 0.35, 0.18, bb_opacity * 0.85)
                cr.move_to(*pts[0])
                for pt in pts[1:]:
                    cr.line_to(*pt)
                if closed:
                    cr.close_path()
                cr.stroke()
        finally:
            cr.restore()

    if not printing and getattr(self, "show_unit_overlay", False):
        unit_colors = _unit_color_map(self)
        if unit_colors:
            cr.save()
            try:
                cr.set_line_cap(cairo.LINE_CAP_BUTT)
                for wall_set in self.wall_sets:
                    for wall in wall_set or ():
                        if getattr(wall, "symbolic", False) or not is_visible(wall):
                            continue
                        uid = str(getattr(wall, "unit_id", "") or "")
                        rgb = unit_colors.get(uid)
                        if rgb is None:
                            continue
                        opacity = get_opacity(wall)
                        cr.set_source_rgba(rgb[0], rgb[1], rgb[2], opacity * 0.85)
                        cr.set_line_width(max(1.0, float(getattr(wall, "width", 4.5)) * 0.35))
                        _trace_wall_segment(cr, wall, move_to_start=True)
                        cr.stroke()
            finally:
                cr.restore()

    # Draw curved wall preview if in curve mode
    if (hasattr(self, 'wall_curve_mode') and self.wall_curve_mode and 
        hasattr(self, 'wall_curve_point') and self.wall_curve_point and 
        hasattr(self, 'walls') and self.walls):
        
        last_wall = self.walls[-1]
        bulge_point = self.wall_curve_point
        
        # Calculate arc from 3 points
        geom = self.get_circle_from_3_points(
            last_wall.start, last_wall.end, bulge_point
        )
        
        if geom:
            (cx, cy), radius = geom
            
            # Draw preview arc in blue
            cr.save()
            cr.set_source_rgba(0, 0, 1, 0.6)  # Blue preview
            cr.set_line_width(self.config.DEFAULT_WALL_WIDTH)
            
            start_angle = math.atan2(last_wall.start[1] - cy, last_wall.start[0] - cx)
            end_angle = math.atan2(last_wall.end[1] - cy, last_wall.end[0] - cx)
            mid_angle = math.atan2(bulge_point[1] - cy, bulge_point[0] - cx)
            
            # Determine direction using the middle point
            a_mid_rel = (mid_angle - start_angle) % (2 * math.pi)
            a_end_rel = (end_angle - start_angle) % (2 * math.pi)
            
            cr.new_path()
            if a_mid_rel < a_end_rel:
                cr.arc(cx, cy, radius, start_angle, end_angle)
            else:
                cr.arc_negative(cx, cy, radius, start_angle, end_angle)
            cr.stroke()
            
            # Draw radius label near cursor (bulge point)
            if hasattr(self, 'converter'):
                pixels_per_inch = getattr(self.config, "PIXELS_PER_INCH", 2.0)
                radius_str = self.converter.format_measurement(radius, use_fraction=False)
                
                # Position label near the bulge point (cursor), offset slightly
                offset = 10 / (self.zoom * pixels_per_inch)
                label_x = bulge_point[0] + offset
                label_y = bulge_point[1] - offset
                
                cr.set_source_rgba(0, 0, 1, 0.8)
                cr.select_font_face("Sans", 0, 1)  # Bold
                cr.set_font_size(14 / (self.zoom * pixels_per_inch))
                
                text = f"R: {radius_str}"
                extents = cr.text_extents(text)
                
                # Draw background rectangle for better visibility
                padding = 2 / (self.zoom * pixels_per_inch)
                cr.set_source_rgba(1, 1, 1, 0.9)  # White background
                cr.rectangle(
                    label_x - padding,
                    label_y - extents.height - padding,
                    extents.width + 2 * padding,
                    extents.height + 2 * padding
                )
                cr.fill()
                
                # Draw text
                cr.set_source_rgba(0, 0, 1, 1.0)  # Blue text
                cr.move_to(label_x, label_y)
                cr.show_text(text)
            
            cr.restore()

    draw_sloped_wall_indicators(self, cr)


def draw_sloped_wall_indicators(self, cr):
    """Draw slope direction arrows and height labels for sloped/variable height walls."""
    import math

    pixels_per_inch = getattr(self.config, "PIXELS_PER_INCH", 2.0)
    zoom_transform = self.zoom * pixels_per_inch

    all_walls = []
    for wall_set in getattr(self, 'wall_sets', []):
        all_walls.extend(wall_set)
    all_walls.extend(getattr(self, 'walls', []))

    for wall in all_walls:
        if not getattr(wall, 'is_sloped', False):
            continue

        start_h = float(wall.height)
        end_h = float(getattr(wall, 'height_at_end', start_h))
        if abs(start_h - end_h) < 0.01:
            continue

        p_start = wall.start
        p_end = wall.end
        dx = p_end[0] - p_start[0]
        dy = p_end[1] - p_start[1]
        length = math.hypot(dx, dy)
        if length < 1e-4:
            continue

        # Unit vector along wall
        ux = dx / length
        uy = dy / length

        # Center point
        mid_x = (p_start[0] + p_end[0]) / 2.0
        mid_y = (p_start[1] + p_end[1]) / 2.0

        # Normal vector for offsetting label
        nx = -uy
        ny = ux

        cr.save()

        # Format label text
        if hasattr(self, 'converter'):
            s_str = self.converter.format_measurement(start_h, use_fraction=False)
            e_str = self.converter.format_measurement(end_h, use_fraction=False)
        else:
            s_str = f"{start_h:.0f}\""
            e_str = f"{end_h:.0f}\""

        label_text = f"{s_str} ↗ {e_str}"

        # Uphill direction vector
        if end_h > start_h:
            dir_x, dir_y = ux, uy
        else:
            dir_x, dir_y = -ux, -uy

        # Draw slope arrow along centerline
        arrow_len = min(24.0, length * 0.3)
        a_start_x = mid_x - dir_x * (arrow_len / 2.0)
        a_start_y = mid_y - dir_y * (arrow_len / 2.0)
        a_end_x = mid_x + dir_x * (arrow_len / 2.0)
        a_end_y = mid_y + dir_y * (arrow_len / 2.0)

        cr.set_source_rgba(0.1, 0.4, 0.8, 0.9)
        cr.set_line_width(2.0 / zoom_transform)

        cr.move_to(a_start_x, a_start_y)
        cr.line_to(a_end_x, a_end_y)
        cr.stroke()

        # Arrowhead
        head_size = 6.0 / zoom_transform
        angle = math.atan2(dir_y, dir_x)
        left_head_x = a_end_x - head_size * math.cos(angle - math.pi / 6)
        left_head_y = a_end_y - head_size * math.sin(angle - math.pi / 6)
        right_head_x = a_end_x - head_size * math.cos(angle + math.pi / 6)
        right_head_y = a_end_y - head_size * math.sin(angle + math.pi / 6)

        cr.move_to(a_end_x, a_end_y)
        cr.line_to(left_head_x, left_head_y)
        cr.line_to(right_head_x, right_head_y)
        cr.close_path()
        cr.fill()

        # Draw text label parallel to wall, slightly offset from wall centerline
        offset_dist = (wall.width / 2.0 + 8.0)
        text_x = mid_x + nx * offset_dist
        text_y = mid_y + ny * offset_dist

        # Compute wall alignment angle (SweetHome3D-style upright text)
        from .label_utils import upright_angle
        wall_angle = upright_angle(math.atan2(dy, dx))

        cr.save()
        cr.translate(text_x, text_y)
        cr.rotate(wall_angle)

        cr.select_font_face("Sans", 0, 1)
        cr.set_font_size(11.0 / zoom_transform)
        extents = cr.text_extents(label_text)

        pad = 3.0 / zoom_transform
        rect_x = -extents.width / 2.0 - pad
        rect_y = -extents.height / 2.0 - pad
        rect_w = extents.width + 2 * pad
        rect_h = extents.height + 2 * pad

        palette = _get_palette(self)
        cr.set_source_rgba(*canvas_label_bg(palette, 0.88))
        cr.rectangle(rect_x, rect_y, rect_w, rect_h)
        cr.fill()

        cr.set_source_rgba(*canvas_accent_blue(palette), 1.0)
        cr.move_to(-extents.width / 2.0, extents.height / 2.0)
        cr.show_text(label_text)
        cr.restore()

        cr.restore()


def _poly_path(cr, pts):
    cr.move_to(pts[0][0], pts[0][1])
    for pt in pts[1:]:
        cr.line_to(pt[0], pt[1])
    cr.close_path()


def _room_floor_holes(room):
    return [h.points for h in getattr(room, 'holes', [])
            if not h.ceiling_only and len(h.points) >= 3]


def _clip_outside_holes(cr, room, skip=None):
    """Clip to the area outside every floor hole (optionally except ``skip``).

    Each hole is subtracted with its own even-odd (big rectangle + hole) clip,
    so overlapping holes combine as a union instead of re-filling their overlap.
    """
    big = 1.0e6  # stay inside cairo fixed-point range (~8.3e6)
    for pts in _room_floor_holes(room):
        if pts is skip:
            continue
        cr.new_path()
        cr.rectangle(-big, -big, 2 * big, 2 * big)
        _poly_path(cr, pts)
        cr.set_fill_rule(cairo.FILL_RULE_EVEN_ODD)
        cr.clip()
    cr.new_path()


def draw_rooms(self, cr, zoom_transform, printing=False):
    from ..geometry.room_holes import sync_stair_holes
    sync_stair_holes(self)  # keep stair-derived holes current
    palette = _get_palette(self, printing=printing)
    room_lw = resolve_stroke_width(self, "rooms", 1.0, zoom_transform)
    cr.set_line_width(room_lw)

    def is_visible(obj):
        if hasattr(self, 'is_object_on_visible_layer'):
            return self.is_object_on_visible_layer(obj)
        return True

    def get_opacity(obj):
        if hasattr(self, 'get_object_opacity'):
            return self.get_object_opacity(obj)
        return 1.0

    for room in self.rooms:
        if not is_visible(room):
            continue

        opacity = get_opacity(room)

        if room.points:
            cr.save()
            # Fill only outside every floor hole (union of overlapping holes)
            cr.save()
            _clip_outside_holes(cr, room)
            _poly_path(cr, room.points)

            pattern = getattr(room, "floor_pattern", "none") or "none"
            is_slab = getattr(room, "is_slab", False)
            base_r, base_g, base_b = pattern_base_color(pattern, is_slab)
            if getattr(getattr(self, "config", None), "COLOR_BY_LAYER", False):
                base_r, base_g, base_b = resolve_object_color(
                    self, room, (base_r, base_g, base_b), palette=palette
                )
            cr.set_source_rgba(base_r, base_g, base_b, opacity * palette.room_tint_alpha)
            cr.fill()
            cr.restore()

            if pattern != "none":
                cr.save()
                _clip_outside_holes(cr, room)
                _poly_path(cr, room.points)
                cr.clip()
                pattern_lw = (
                    resolve_stroke_width(self, "floor_patterns", 0.6, zoom_transform)
                    if getattr(self, "_print_line_weights", None) is not None
                    else None
                )
                draw_floor_pattern(
                    cr,
                    room.points,
                    pattern,
                    getattr(room, "pattern_rotation", 0.0),
                    getattr(room, "pattern_scale", 1.0),
                    zoom_transform,
                    opacity=opacity,
                    line_width_override=pattern_lw,
                )
                cr.restore()

            # Outline: room boundary, then each hole outline outside the others
            cr.set_source_rgba(*palette.ink, opacity)
            _poly_path(cr, room.points)
            cr.stroke()
            # Manual FloorOpenings with >1 parts (concave triangulations) draw their own clean outer boundary
            opening_part_counts = {}
            for hole in getattr(room, "holes", []):
                if not hole.ceiling_only and getattr(hole, "source_id", "").startswith("opening:"):
                    opening_part_counts[hole.source_id] = opening_part_counts.get(hole.source_id, 0) + 1
            for hole in getattr(room, "holes", []):
                if hole.ceiling_only or len(hole.points) < 3:
                    continue
                if opening_part_counts.get(getattr(hole, "source_id", ""), 0) > 1:
                    continue
                hole_pts = hole.points
                cr.save()
                _clip_outside_holes(cr, room, skip=hole_pts)
                _poly_path(cr, hole_pts)
                cr.stroke()
                cr.restore()
            
            # Draw hatching pattern for slabs when no explicit floor pattern is set
            if is_slab and pattern == "none" and room.points:
                cr.save()
                # Create clipping path from room polygon
                _clip_outside_holes(cr, room)
                _poly_path(cr, room.points)
                cr.clip()
                
                # Calculate bounding box
                min_x = min(p[0] for p in room.points)
                max_x = max(p[0] for p in room.points)
                min_y = min(p[1] for p in room.points)
                max_y = max(p[1] for p in room.points)
                
                # Draw diagonal hatching lines
                cr.set_source_rgba(0.6, 0.6, 0.6, opacity * 0.5)
                cr.set_line_width(
                    resolve_stroke_width(self, "floor_patterns", 0.5, zoom_transform, factor=0.8)
                )
                spacing = 12  # inches between hatch lines
                
                # Diagonal lines from bottom-left to top-right
                start_offset = int(min_x + min_y - max_y - spacing)
                end_offset = int(max_x + max_y - min_y + spacing)
                for offset in range(start_offset, end_offset, int(spacing)):
                    cr.move_to(offset, min_y - spacing)
                    cr.line_to(offset + (max_y - min_y) + 2 * spacing, max_y + spacing)
                cr.stroke()
                cr.restore()

            # Draw dashed timber skid runners for shed/skid-foundation rooms
            if getattr(room, "foundation_type", "none") == "skids" and room.points:
                skid_runners = compute_room_skid_runners(
                    room.points,
                    skid_size=getattr(room, "skid_size", "4x6"),
                    skid_spacing_in=float(getattr(room, "skid_spacing", 48.0) or 48.0),
                    skid_direction=getattr(room, "skid_direction", "auto"),
                )
                if skid_runners:
                    cr.save()
                    try:
                        _clip_outside_holes(cr, room)
                        _poly_path(cr, room.points)
                        cr.clip()
                        inv_z = 1.0 / max(0.05, float(zoom_transform or 1.0))
                        skid_lw = resolve_stroke_width(
                            self, "footers", 1.0, zoom_transform, factor=0.8
                        )
                        for runner in skid_runners:
                            rx = runner.end[0] - runner.start[0]
                            ry = runner.end[1] - runner.start[1]
                            rlen = math.hypot(rx, ry)
                            if rlen <= 1e-3:
                                continue
                            nx = -ry / rlen * (runner.width_in * 0.5)
                            ny = rx / rlen * (runner.width_in * 0.5)
                            quad = [
                                (runner.start[0] + nx, runner.start[1] + ny),
                                (runner.end[0] + nx, runner.end[1] + ny),
                                (runner.end[0] - nx, runner.end[1] - ny),
                                (runner.start[0] - nx, runner.start[1] - ny),
                            ]
                            _poly_path(cr, quad)
                            cr.set_source_rgba(0.46, 0.36, 0.22, opacity * 0.28)
                            cr.fill_preserve()
                            cr.set_source_rgba(0.35, 0.26, 0.14, opacity * 0.72)
                            cr.set_line_width(skid_lw)
                            cr.set_dash([5.0 * inv_z, 3.0 * inv_z])
                            cr.stroke()
                            cr.set_dash([])
                    finally:
                        cr.restore()

            if not printing and getattr(self, "show_unit_overlay", False):
                uid = str(getattr(room, "unit_id", "") or "")
                unit_rgb = _unit_color_map(self).get(uid)
                if unit_rgb is not None:
                    cr.save()
                    try:
                        _clip_outside_holes(cr, room)
                        _poly_path(cr, room.points)
                        cr.set_source_rgba(unit_rgb[0], unit_rgb[1], unit_rgb[2], opacity * 0.22)
                        cr.fill_preserve()
                        cr.set_source_rgba(unit_rgb[0], unit_rgb[1], unit_rgb[2], opacity * 0.70)
                        cr.set_line_width(max(room_lw * 1.5, 1.5))
                        cr.stroke()
                    finally:
                        cr.restore()

            # Architectural 2D ceiling indicator (vault ridge, tray step, or dropped perimeter)
            ceil_segs, ceil_poly = compute_2d_ceiling_overlay(room)
            if ceil_segs or len(ceil_poly) >= 3:
                cr.save()
                try:
                    inv_z = 1.0 / max(0.05, float(zoom_transform or 1.0))
                    cr.set_source_rgba(*adapt_ink_color((0.28, 0.34, 0.44), palette), opacity * 0.60)
                    cr.set_line_width(
                        resolve_stroke_width(self, "rooms", 0.5, zoom_transform, factor=0.65)
                    )
                    cr.set_dash([6.0 * inv_z, 4.0 * inv_z])
                    for p0, p1 in ceil_segs:
                        cr.move_to(p0[0], p0[1])
                        cr.line_to(p1[0], p1[1])
                    if len(ceil_poly) >= 3:
                        _poly_path(cr, ceil_poly)
                    cr.stroke()
                finally:
                    cr.restore()

            cr.restore()

    if self.tool_mode == "draw_rooms" and self.current_room_points:
        active_opacity = 1.0
        if hasattr(
                self,
                'active_layer_id') and hasattr(
                self,
                'get_layer_by_id'):
            active_layer = self.get_layer_by_id(self.active_layer_id)
            if active_layer:
                active_opacity = active_layer.opacity

        cr.save()
        cr.set_source_rgba(0, 0, 1, active_opacity)
        cr.set_line_width(2.0 / zoom_transform)
        cr.move_to(
            self.current_room_points[0][0],
            self.current_room_points[0][1])
        for pt in self.current_room_points[1:]:
            cr.line_to(pt[0], pt[1])
        if self.current_room_preview:
            cr.line_to(
                self.current_room_preview[0],
                self.current_room_preview[1])
        cr.stroke()
        cr.restore()


def _rounded_rect_path(
    cr: cairo.Context,
    x: float,
    y: float,
    width: float,
    height: float,
    radius: float,
) -> None:
    """Trace a rounded rectangle path in current user coordinates."""
    r = max(0.0, min(radius, width * 0.5, height * 0.5))
    cr.new_sub_path()
    cr.arc(x + width - r, y + r, r, -math.pi * 0.5, 0.0)
    cr.arc(x + width - r, y + height - r, r, 0.0, math.pi * 0.5)
    cr.arc(x + r, y + height - r, r, math.pi * 0.5, math.pi)
    cr.arc(x + r, y + r, r, math.pi, math.pi * 1.5)
    cr.close_path()


def draw_room_tags(
    self,
    cr: cairo.Context,
    zoom_transform: float,
    printing: bool = False,
) -> None:
    """Render room tags (number, name, net area, optional perimeter) on 2D canvas and prints."""
    cfg = getattr(self, "config", None)
    if not getattr(cfg, "SHOW_ROOM_TAGS", True):
        return

    sync_stair_holes(self)

    def is_visible(obj: object) -> bool:
        if hasattr(self, "is_object_on_visible_layer"):
            return bool(self.is_object_on_visible_layer(obj))
        return True

    def get_opacity(obj: object) -> float:
        if hasattr(self, "get_object_opacity"):
            return float(self.get_object_opacity(obj))
        return 1.0

    palette = _get_palette(self, printing=printing)
    border_lw = resolve_stroke_width(self, "rooms", 0.45, zoom_transform, factor=0.5)

    for room in getattr(self, "rooms", []) or []:
        pts = getattr(room, "points", None) or []
        if len(pts) < 3 or not is_visible(room):
            continue
        if not getattr(room, "show_tag", True):
            continue

        lines = format_room_tag_lines(
            room,
            show_name=True,
            show_number=True,
            show_area=bool(getattr(room, "show_area", True)),
            show_perimeter=bool(getattr(room, "show_perimeter", False)),
        )
        if not printing and getattr(self, "show_unit_overlay", False):
            uid = str(getattr(room, "unit_id", "") or "")
            unit_name = _unit_name_map(self).get(uid)
            if unit_name:
                lines = [*lines, f"[{unit_name}]"]
        if not lines:
            continue

        active_holes = [
            hole.points
            for hole in getattr(room, "holes", []) or []
            if not getattr(hole, "ceiling_only", False)
            and len(getattr(hole, "points", []) or []) >= 3
        ]
        ax, ay = polygon_label_anchor(pts, active_holes)

        min_x = min(p[0] for p in pts)
        max_x = max(p[0] for p in pts)
        min_y = min(p[1] for p in pts)
        max_y = max(p[1] for p in pts)
        room_w = max(1.0, max_x - min_x)
        room_h = max(1.0, max_y - min_y)

        # Base text sizes in model inches, scaled down only for compact rooms.
        title_size = 5.2
        sub_size = 4.2
        scale = 1.0
        opacity = get_opacity(room)

        cr.save()
        try:
            cr.select_font_face("Sans", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
            cr.set_font_size(title_size)
            title_ext = cr.text_extents(lines[0])
            max_line_w = title_ext.width

            cr.select_font_face("Sans", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_NORMAL)
            cr.set_font_size(sub_size)
            for sub_line in lines[1:]:
                max_line_w = max(max_line_w, cr.text_extents(sub_line).width)

            raw_box_w = max_line_w + 5.0
            raw_box_h = title_size + len(lines[1:]) * (sub_size + 1.6) + 4.4
            fit_x = (room_w * 0.85) / raw_box_w if raw_box_w > 0 else 1.0
            fit_y = (room_h * 0.85) / raw_box_h if raw_box_h > 0 else 1.0
            scale = max(0.45, min(1.0, fit_x, fit_y))

            t_sz = title_size * scale
            s_sz = sub_size * scale
            gap = 1.6 * scale
            pad_x = 2.6 * scale
            pad_y = 2.0 * scale

            extents: list[tuple[str, float, float, bool]] = []
            block_w = 0.0
            block_h = 0.0
            for idx, text in enumerate(lines):
                is_title = idx == 0
                font_sz = t_sz if is_title else s_sz
                weight = cairo.FONT_WEIGHT_BOLD if is_title else cairo.FONT_WEIGHT_NORMAL
                cr.select_font_face("Sans", cairo.FONT_SLANT_NORMAL, weight)
                cr.set_font_size(font_sz)
                ext = cr.text_extents(text)
                block_w = max(block_w, ext.width)
                block_h += font_sz + (gap if idx > 0 else 0.0)
                extents.append((text, ext.width, ext.x_bearing, is_title))

            pill_w = block_w + 2.0 * pad_x
            pill_h = block_h + 2.0 * pad_y
            pill_x = ax - pill_w * 0.5
            pill_y = ay - pill_h * 0.5

            _rounded_rect_path(cr, pill_x, pill_y, pill_w, pill_h, 2.2 * scale)
            if palette.dark_canvas:
                cr.set_source_rgba(
                    palette.bg[0] * 0.85,
                    palette.bg[1] * 0.85,
                    palette.bg[2] * 0.85,
                    (0.90 if printing else 0.82) * opacity,
                )
                cr.fill_preserve()
                cr.set_source_rgba(*palette.ink, 0.35 * opacity)
            else:
                cr.set_source_rgba(1.0, 1.0, 1.0, (0.90 if printing else 0.82) * opacity)
                cr.fill_preserve()
                cr.set_source_rgba(0.24, 0.30, 0.38, 0.35 * opacity)
            cr.set_line_width(border_lw)
            cr.stroke()

            cursor_y = pill_y + pad_y
            for idx, (text, text_w, x_bearing, is_title) in enumerate(extents):
                font_sz = t_sz if is_title else s_sz
                weight = cairo.FONT_WEIGHT_BOLD if is_title else cairo.FONT_WEIGHT_NORMAL
                cr.select_font_face("Sans", cairo.FONT_SLANT_NORMAL, weight)
                cr.set_font_size(font_sz)
                if palette.dark_canvas:
                    cr.set_source_rgba(*palette.ink, opacity if is_title else 0.82 * opacity)
                elif is_title:
                    cr.set_source_rgba(0.10, 0.14, 0.20, opacity)
                else:
                    cr.set_source_rgba(0.28, 0.35, 0.44, opacity)
                baseline_y = cursor_y + font_sz * 0.84
                text_x = ax - (text_w * 0.5) - x_bearing
                cr.move_to(text_x, baseline_y)
                cr.show_text(text)
                cursor_y += font_sz + (gap if idx < len(extents) - 1 else 0.0)
        finally:
            cr.new_path()
            cr.restore()


def _polygon_centroid(pts):
    """Return ``(cx, cy)`` area-weighted centroid of a simple polygon, falling back to vertex mean."""
    n = len(pts)
    if n == 0:
        return (0.0, 0.0)
    a2 = 0.0
    cx = 0.0
    cy = 0.0
    for i in range(n):
        x0, y0 = pts[i]
        x1, y1 = pts[(i + 1) % n]
        cross = x0 * y1 - x1 * y0
        a2 += cross
        cx += (x0 + x1) * cross
        cy += (y0 + y1) * cross
    if abs(a2) > 1e-6:
        return (cx / (3.0 * a2), cy / (3.0 * a2))
    return (sum(p[0] for p in pts) / n, sum(p[1] for p in pts) / n)


def _pt_in_poly(pt, pts) -> bool:
    x, y = pt
    inside = False
    n = len(pts)
    for i in range(n):
        x1, y1 = pts[i]
        x2, y2 = pts[(i + 1) % n]
        if ((y1 > y) != (y2 > y)) and (x < (x2 - x1) * (y - y1) / (y2 - y1 + 1e-18) + x1):
            inside = not inside
    return inside


def _draw_guardrail_segments(cr, segments, zoom_transform, opacity, palette=None):
    """Draw 2D guardrail double bars and corner/intermediate posts for ``segments`` (inches)."""
    if not segments:
        return
    bar_rgb = adapt_ink_color((0.28, 0.22, 0.16), palette) if palette is not None else (0.28, 0.22, 0.16)
    post_rgb = adapt_ink_color((0.18, 0.15, 0.12), palette) if palette is not None else (0.18, 0.15, 0.12)
    cr.save()
    try:
        cr.set_dash([])
        rail_half_w = 1.15
        bar_w = max(0.75 / zoom_transform, 0.35)
        post_r = max(1.1 / zoom_transform, 1.0)
        for p0, p1 in segments:
            dx, dy = p1[0] - p0[0], p1[1] - p0[1]
            seg_len = math.hypot(dx, dy)
            if seg_len < 1.0:
                continue
            nx, ny = (-dy / seg_len) * rail_half_w, (dx / seg_len) * rail_half_w
            cr.set_source_rgba(bar_rgb[0], bar_rgb[1], bar_rgb[2], opacity)
            cr.set_line_width(bar_w)
            for sgn in (-1.0, 1.0):
                cr.move_to(p0[0] + sgn * nx, p0[1] + sgn * ny)
                cr.line_to(p1[0] + sgn * nx, p1[1] + sgn * ny)
            cr.stroke()

            post_count = max(1, int(math.ceil(seg_len / 48.0)))
            cr.set_source_rgba(post_rgb[0], post_rgb[1], post_rgb[2], opacity)
            for idx in range(post_count + 1):
                frac = idx / post_count
                px = p0[0] + dx * frac
                py = p0[1] + dy * frac
                cr.arc(px, py, post_r, 0.0, 6.283185307179586)
                cr.fill()
    finally:
        cr.restore()


def draw_floor_openings(self, cr, zoom_transform, printing=False):
    """Draw manual FloorOpening objects, cutout guardrails, X-crosses, labels, and preview."""
    def is_visible(obj):
        if hasattr(self, 'is_object_on_visible_layer'):
            return self.is_object_on_visible_layer(obj)
        return True

    def get_opacity(obj):
        if hasattr(self, 'get_object_opacity'):
            return self.get_object_opacity(obj)
        return 1.0

    raw_openings = list(getattr(self, "floor_openings", []))
    raw_stairs = list(getattr(self, "stairs", []))
    palette = _get_palette(self, printing=printing)
    needs_guardrails = any(
        getattr(op, "has_railing", False) and not getattr(op, "ceiling_only", False)
        for op in raw_openings
    ) or any(getattr(st, "has_opening_railing", False) for st in raw_stairs)
    parsed = parse_estisketch_canvas(self) if needs_guardrails else None
    parsed_fo_by_id = {fo.identifier: fo for fo in parsed.floor_openings} if parsed else {}
    parsed_st_by_id = {st.identifier: st for st in parsed.stairs} if parsed else {}

    for opening in raw_openings:
        pts = getattr(opening, "points", None) or []
        if len(pts) < 3 or not is_visible(opening):
            continue

        opacity = get_opacity(opening)
        ceiling_only = bool(getattr(opening, "ceiling_only", False))
        min_x = min(p[0] for p in pts)
        max_x = max(p[0] for p in pts)
        min_y = min(p[1] for p in pts)
        max_y = max(p[1] for p in pts)
        bw = max_x - min_x
        bh = max_y - min_y

        cr.save()
        # Subtle fill tint only for ceiling_only dashed openings so users recognize non-floor voids
        if ceiling_only:
            _poly_path(cr, pts)
            cr.set_source_rgba(0.75, 0.86, 0.96, opacity * 0.14)
            cr.fill()

        # Crisp opening outline (dashed blue-slate for ceiling-only; dashed/charcoal for full floor cutout)
        cr.set_line_width(resolve_stroke_width(self, "rooms", 1.5, zoom_transform))
        if ceiling_only:
            cr.set_source_rgba(0.22, 0.44, 0.68, opacity * 0.9)
            cr.set_dash([6.0 / zoom_transform, 4.0 / zoom_transform])
        else:
            cr.set_source_rgba(*adapt_ink_color((0.18, 0.20, 0.24), palette), opacity)
            cr.set_dash([])
        _poly_path(cr, pts)
        cr.stroke()

        # Architectural X-cross inside the opening
        if getattr(opening, "show_cross", True):
            cr.save()
            _poly_path(cr, pts)
            cr.clip()
            cr.set_line_width(resolve_stroke_width(self, "rooms", 0.9, zoom_transform, factor=0.6))
            if ceiling_only:
                cr.set_source_rgba(0.28, 0.48, 0.70, opacity * 0.75)
                cr.set_dash([5.0 / zoom_transform, 4.0 / zoom_transform])
            else:
                cr.set_source_rgba(*adapt_ink_color((0.35, 0.37, 0.42), palette), opacity * 0.75)
                cr.set_dash([6.0 / zoom_transform, 3.0 / zoom_transform])
            if len(pts) == 4:
                cr.move_to(pts[0][0], pts[0][1])
                cr.line_to(pts[2][0], pts[2][1])
                cr.move_to(pts[1][0], pts[1][1])
                cr.line_to(pts[3][0], pts[3][1])
            else:
                cr.move_to(min_x, min_y)
                cr.line_to(max_x, max_y)
                cr.move_to(max_x, min_y)
                cr.line_to(min_x, max_y)
            cr.stroke()
            cr.restore()

        # Label centered inside the opening
        if getattr(opening, "show_label", True):
            label_text = getattr(opening, "display_label", "") or ""
            if label_text:
                cx, cy = _polygon_centroid(pts)
                if not _pt_in_poly((cx, cy), pts):
                    cx, cy = (min_x + max_x) / 2.0, (min_y + max_y) / 2.0
                cr.save()
                cr.set_dash([])
                cr.select_font_face("Sans", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
                font_sz = max(3.5, min(9.0, min(bw, bh) * 0.14))
                cr.set_font_size(font_sz)
                ext = cr.text_extents(label_text)
                if ext.width > bw * 0.85 and ext.width > 1e-6:
                    font_sz = max(2.5, font_sz * (bw * 0.85) / ext.width)
                    cr.set_font_size(font_sz)
                    ext = cr.text_extents(label_text)
                tx = cx - (ext.width / 2.0 + ext.x_bearing)
                ty = cy - (ext.height / 2.0 + ext.y_bearing)
                pad = font_sz * 0.25
                cr.set_source_rgba(*canvas_label_bg(palette, 0.88 * opacity))
                cr.rectangle(
                    tx + ext.x_bearing - pad,
                    ty + ext.y_bearing - pad,
                    ext.width + 2 * pad,
                    ext.height + 2 * pad,
                )
                cr.fill()
                if ceiling_only:
                    c_lbl = (0.55, 0.78, 1.0) if palette.dark_canvas else (0.18, 0.38, 0.62)
                    cr.set_source_rgba(*c_lbl, opacity)
                else:
                    cr.set_source_rgba(*palette.ink, opacity)
                cr.move_to(tx, ty)
                cr.show_text(label_text)
                cr.restore()

        cr.restore()
        if (
            not ceiling_only
            and getattr(opening, "has_railing", False)
            and parsed is not None
        ):
            p_fo = parsed_fo_by_id.get(getattr(opening, "identifier", ""))
            fo_lvl = p_fo.level_id if p_fo is not None else ""
            segs = compute_cutout_railing_segments(
                list(pts), fo_lvl, parsed.walls, parsed.stairs
            )
            _draw_guardrail_segments(cr, segs, zoom_transform, opacity, palette=palette)

    # Guardrails around stair floor cutouts on the destination upper level
    if parsed is not None:
        layers = list(getattr(self, "layers", []))
        for st in raw_stairs:
            if not getattr(st, "has_opening_railing", False):
                continue
            p_st = parsed_st_by_id.get(getattr(st, "identifier", ""))
            if p_st is None or not p_st.end_level_id:
                continue
            end_layers = [
                lyr for lyr in layers if getattr(lyr, "level_id", "") == p_st.end_level_id
            ]
            if end_layers and not any(
                is_visible(SimpleNamespace(layer_id=lyr.id, visible=getattr(lyr, "visible", True)))
                for lyr in end_layers
            ):
                continue
            opacity = (
                get_opacity(SimpleNamespace(layer_id=end_layers[0].id))
                if end_layers
                else get_opacity(st)
            )
            for part in compute_stair_footprint_parts(p_st):
                segs = compute_cutout_railing_segments(
                    part, p_st.end_level_id, parsed.walls, parsed.stairs
                )
                _draw_guardrail_segments(cr, segs, zoom_transform, opacity, palette=palette)

    # In-progress rubber-band preview while drawing
    cur_pts = getattr(self, "current_opening_points", None)
    if not printing and getattr(self, "tool_mode", None) == "add_floor_opening" and cur_pts:
        active_opacity = 1.0
        if hasattr(self, 'active_layer_id') and hasattr(self, 'get_layer_by_id'):
            active_layer = self.get_layer_by_id(self.active_layer_id)
            if active_layer:
                active_opacity = active_layer.opacity

        cr.save()
        cr.set_source_rgba(0.85, 0.35, 0.05, active_opacity)
        cr.set_line_width(2.0 / zoom_transform)
        cr.set_dash([5.0 / zoom_transform, 3.0 / zoom_transform])
        cr.move_to(cur_pts[0][0], cur_pts[0][1])
        for pt in cur_pts[1:]:
            cr.line_to(pt[0], pt[1])
        preview = getattr(self, "current_opening_preview", None)
        if preview:
            cr.line_to(preview[0], preview[1])
            if len(cur_pts) >= 2:
                cr.stroke()
                cr.set_source_rgba(0.85, 0.35, 0.05, active_opacity * 0.45)
                cr.move_to(preview[0], preview[1])
                cr.line_to(cur_pts[0][0], cur_pts[0][1])
        cr.stroke()
        cr.set_dash([])
        r = 3.5 / zoom_transform
        for pt in cur_pts:
            cr.arc(pt[0], pt[1], r, 0, 6.283185307179586)
            cr.fill()
        cr.restore()


def draw_footers(self, cr):
    import math

    if not self.wall_sets:
        return

    # Helper: Normalize vector
    def normalize(v):
        l = math.hypot(v[0], v[1])
        if l == 0: return (0, 0)
        return (v[0] / l, v[1] / l)

    # Helper: Line intersection: P1 + t*V1 = P2 + u*V2
    def intersect(p1, v1, p2, v2):
        # cross product 2d
        det = v1[0] * v2[1] - v1[1] * v2[0]
        if abs(det) < 1e-9:
            return None # Parallel
        
        dx = p2[0] - p1[0]
        dy = p2[1] - p1[1]
        
        u = (dx * v1[1] - dy * v1[0]) / det
        # t = (dx * v2[1] - dy * v2[0]) / det # not needed unless checking bounds
        
        # Intersection point
        return (p2[0] + u * v2[0], p2[1] + u * v2[1])

    # 1. Build adjacency graph for visible ground-floor walls with footers
    adjacency = {}  # (x, y) -> list of walls
    layers = getattr(self, "layers", ())
    levels = getattr(self, "levels", ())
    check_visible = hasattr(self, "is_object_on_visible_layer")

    footer_walls = []
    for wall_set in self.wall_sets:
        for wall in wall_set:
            if not getattr(wall, "footer", False):
                continue
            if not getattr(wall, "visible", True):
                continue
            if check_visible and not self.is_object_on_visible_layer(wall):
                continue
            if not is_layer_on_ground_floor(
                getattr(wall, "layer_id", ""), layers, levels
            ):
                continue
            footer_walls.append(wall)
            # Register endpoints
            # Rounding to handle float precision issues
            s = (round(wall.start[0], 4), round(wall.start[1], 4))
            e = (round(wall.end[0], 4), round(wall.end[1], 4))

            if s not in adjacency:
                adjacency[s] = []
            adjacency[s].append(wall)
            if e not in adjacency:
                adjacency[e] = []
            adjacency[e].append(wall)

    if not footer_walls:
        return

    # Setup drawing style
    pixels_per_inch = getattr(self.config, "PIXELS_PER_INCH", 2.0)
    zoom_transform = self.zoom * pixels_per_inch
    
    cr.save()
    # Earthy brown
    cr.set_source_rgba(0.5, 0.4, 0.3, 0.8)
    cr.set_line_width(resolve_stroke_width(self, "footers", 2.0, zoom_transform)) # consistent thin line
    
    # Dashed line
    dash_len = 6.0 / zoom_transform
    cr.set_dash([dash_len, dash_len * 0.5])

    for wall in footer_walls:
        # Calculate wall direction and normal
        dx = wall.end[0] - wall.start[0]
        dy = wall.end[1] - wall.start[1]
        length = math.hypot(dx, dy)
        if length < 1e-6: continue
        
        dir_v = (dx / length, dy / length)
        # Normal vector (Left side relative to wall direction)
        
        perp_L = (dir_v[1], -dir_v[0]) 
        perp_R = (-dir_v[1], dir_v[0])

        w_l = wall.footer_left_offset
        w_r = wall.footer_right_offset
        
        # Base Points
        p_start = wall.start
        p_end = wall.end
        
        # Start corners default (just offset)
        start_L = (p_start[0] + perp_L[0] * w_l, p_start[1] + perp_L[1] * w_l)
        start_R = (p_start[0] + perp_R[0] * w_r, p_start[1] + perp_R[1] * w_r)
        
        # End corners default
        end_L = (p_end[0] + perp_L[0] * w_l, p_end[1] + perp_L[1] * w_l)
        end_R = (p_end[0] + perp_R[0] * w_r, p_end[1] + perp_R[1] * w_r)
        
        # --- Handle Start Junction ---
        s_key = (round(wall.start[0], 4), round(wall.start[1], 4))
        neighbors = [w for w in adjacency.get(s_key, []) if w is not wall]
        
        if not neighbors:
             # Free End: Extend backwards
             ext = max(w_l, w_r)
             start_L = (start_L[0] - dir_v[0] * ext, start_L[1] - dir_v[1] * ext)
             start_R = (start_R[0] - dir_v[0] * ext, start_R[1] - dir_v[1] * ext)
        else:
            other = neighbors[0]
            
            o_dx = other.end[0] - other.start[0]
            o_dy = other.end[1] - other.start[1]
            o_len = math.hypot(o_dx, o_dy)
            o_dir = (o_dx/o_len, o_dy/o_len) if o_len > 0 else (0,0)
            o_perp_L = (o_dir[1], -o_dir[0])
            o_perp_R = (-o_dir[1], o_dir[0])
            o_wl = other.footer_left_offset
            o_wr = other.footer_right_offset

            # Connectivity Check
            s_key_val = (round(wall.start[0], 4), round(wall.start[1], 4))
            other_at_start = (s_key_val == (round(other.start[0], 4), round(other.start[1], 4)))
            start_connection = (round(other.end[0], 4) == round(wall.start[0], 4))
            
            if start_connection:
                # Other -> Wall
                o_p_start = (other.start[0] + o_perp_L[0] * o_wl, other.start[1] + o_perp_L[1] * o_wl)
                pt_L = intersect(start_L, dir_v, o_p_start, o_dir)
                if pt_L: start_L = pt_L
                
                o_p_start_R = (other.start[0] + o_perp_R[0] * o_wr, other.start[1] + o_perp_R[1] * o_wr)
                pt_R = intersect(start_R, dir_v, o_p_start_R, o_dir)
                if pt_R: start_R = pt_R
                
            elif other_at_start:
                 # Start->Start
                 # Flip logic: Match Left with Other.Right
                 o_p_start_R = (other.start[0] + o_perp_R[0] * o_wr, other.start[1] + o_perp_R[1] * o_wr)
                 pt_L = intersect(start_L, dir_v, o_p_start_R, o_dir)
                 if pt_L: start_L = pt_L

                 o_p_start_L = (other.start[0] + o_perp_L[0] * o_wl, other.start[1] + o_perp_L[1] * o_wl)
                 pt_R = intersect(start_R, dir_v, o_p_start_L, o_dir)
                 if pt_R: start_R = pt_R
            else:
                 # End->Start but not matched? (Float issue?). Already covered by start_connection check.
                 # Fallback
                 ext = max(w_l, w_r)
                 start_L = (start_L[0] - dir_v[0] * ext, start_L[1] - dir_v[1] * ext)
                 start_R = (start_R[0] - dir_v[0] * ext, start_R[1] - dir_v[1] * ext)

        # --- Handle End Junction ---
        e_key = (round(wall.end[0], 4), round(wall.end[1], 4))
        neighbors_e = [w for w in adjacency.get(e_key, []) if w is not wall]
        
        if not neighbors_e:
              ext = max(w_l, w_r)
              end_L = (end_L[0] + dir_v[0] * ext, end_L[1] + dir_v[1] * ext)
              end_R = (end_R[0] + dir_v[0] * ext, end_R[1] + dir_v[1] * ext)
        else:
             other = neighbors_e[0]
             
             o_dx = other.end[0] - other.start[0]
             o_dy = other.end[1] - other.start[1]
             o_len = math.hypot(o_dx, o_dy)
             o_dir = (o_dx/o_len, o_dy/o_len) if o_len > 0 else (0,0)
             o_perp_L = (o_dir[1], -o_dir[0])
             o_perp_R = (-o_dir[1], o_dir[0])
             o_wl = other.footer_left_offset
             o_wr = other.footer_right_offset

             end_connection = (round(wall.end[0], 4) == round(other.start[0], 4))
             
             if end_connection:
                 # Match Left with Left
                 o_p_start_L = (other.start[0] + o_perp_L[0] * o_wl, other.start[1] + o_perp_L[1] * o_wl)
                 pt_L = intersect(end_L, dir_v, o_p_start_L, o_dir)
                 if pt_L: end_L = pt_L
                 
                 o_p_start_R = (other.start[0] + o_perp_R[0] * o_wr, other.start[1] + o_perp_R[1] * o_wr)
                 pt_R = intersect(end_R, dir_v, o_p_start_R, o_dir)
                 if pt_R: end_R = pt_R
             else:
                 flip_other = (round(wall.end[0], 4) == round(other.end[0], 4))
                 if flip_other:
                     # Match Left with Other.Right
                     o_p_end_R = (other.end[0] + o_perp_R[0] * o_wr, other.end[1] + o_perp_R[1] * o_wr)
                     pt_L = intersect(end_L, dir_v, o_p_end_R, o_dir)
                     if pt_L: end_L = pt_L
                     
                     o_p_end_L = (other.end[0] + o_perp_L[0] * o_wl, other.end[1] + o_perp_L[1] * o_wl)
                     pt_R = intersect(end_R, dir_v, o_p_end_L, o_dir)
                     if pt_R: end_R = pt_R
                 else:
                     ext = max(w_l, w_r)
                     end_L = (end_L[0] + dir_v[0] * ext, end_L[1] + dir_v[1] * ext)
                     end_R = (end_R[0] + dir_v[0] * ext, end_R[1] + dir_v[1] * ext)


        # Draw Polygon
        # Draw outlines (skipping shared edges)
        c1 = start_L
        c2 = end_L
        c3 = end_R
        c4 = start_R
        
        cr.move_to(c1[0], c1[1])
        cr.line_to(c2[0], c2[1])
        
        if not neighbors_e:
            cr.line_to(c3[0], c3[1])
        else:
            cr.move_to(c3[0], c3[1])
            
        cr.line_to(c4[0], c4[1])
        
        if not neighbors:
            cr.line_to(c1[0], c1[1])
            
        cr.stroke()
        
    cr.restore()
