"""Stairs, roofs, custom 3D asset silhouettes, and ghost-level rendering mixin."""

from __future__ import annotations

import math

import cairo
import gi

gi.require_version("Gtk", "4.0")

from ..measurement_utils import (  # noqa: E402
    format_pitch,
)
from . import door_window_renderer as dwr  # noqa: E402
from . import render_beams as rbeam  # noqa: E402
from . import render_columns as rcol  # noqa: E402
from . import render_fixtures as rf  # noqa: E402
from . import render_railings as rrail  # noqa: E402
from . import wall_room_renderer as wr  # noqa: E402
from .canvas_themes import adapt_ink_color  # noqa: E402
from .stroke_utils import (  # noqa: E402
    resolve_stroke_width,
)


class CanvasRoofsDrawMixin:
    def draw_stairs(self, cr):
        """Draw all stairs on the canvas."""
        pixels_per_inch = getattr(self.config, "PIXELS_PER_INCH", 2.0)
        scale = self.zoom * pixels_per_inch

        # Draw committed stairs
        if hasattr(self, 'stairs'):
             for stair in self.stairs:
                 # Check simple layer visibility
                 if self.is_object_on_visible_layer(stair):
                     self._draw_stair(cr, stair, scale)
                     
        # Draw temporary stair if placing
        if self.tool_mode == "add_stair" and getattr(self, 'temp_object', None):
             # Draw with some transparency/highlight? 
             # For now just draw it normally, _draw_stair handles it
             self._draw_stair(cr, self.temp_object, scale)


    def draw_roofs(self, cr):
        """
        Draw all roof objects and roof lines on the canvas.
        
        Rendering includes:
        - Wall edge markings (Eave, Gable, Tie-In indicators)
        - Color-coded RoofLines (Ridge, Hip, Valley, Rake, Eave, Tie-In)
        - Roof outlines with overhang offsets
        - Pitch & Material annotations
        - Live rubber-band preview when drawing roof lines
        """
        pixels_per_inch = getattr(self.config, "PIXELS_PER_INCH", 2.0)
        zoom_transform = self.zoom * pixels_per_inch
        palette = self.get_2d_palette(printing=bool(getattr(self, "_print_line_weights", None)))
        
        # Import line colors
        from ..roof_components import ROOF_LINE_COLORS
        
        # Helper to convert hex color to RGB floats
        def hex_to_rgb(hex_str: str) -> tuple[float, float, float]:
            hex_str = hex_str.lstrip('#')
            return (
                int(hex_str[0:2], 16) / 255.0,
                int(hex_str[2:4], 16) / 255.0,
                int(hex_str[4:6], 16) / 255.0
            )

        # 1. Draw wall edge markings FIRST
        markings = self.get_walls_marked_for_roof() if hasattr(self, 'get_walls_marked_for_roof') else {}
        if markings:
            cr.save()
            cr.set_line_width(6.0 / zoom_transform)
            
            for wall_id, edge_type in markings.items():
                wall = self.get_wall_by_identifier(wall_id) if hasattr(self, 'get_wall_by_identifier') else None
                if not wall:
                    continue
                
                if edge_type == "eave":
                    cr.set_source_rgba(0.0, 0.8, 0.0, 0.8)  # Emerald green for eave
                elif edge_type == "gable":
                    cr.set_source_rgba(0.9, 0.5, 0.0, 0.8)  # Orange for gable
                elif edge_type == "tie_in":
                    cr.set_source_rgba(0.85, 0.1, 0.4, 0.8) # Magenta for tie-in
                else:
                    cr.set_source_rgba(0.5, 0.5, 0.5, 0.8)
                
                cr.set_dash([8.0 / zoom_transform, 4.0 / zoom_transform])
                cr.move_to(wall.start[0], wall.start[1])
                cr.line_to(wall.end[0], wall.end[1])
                cr.stroke()
            
            cr.restore()

        # 2. Draw live rubber-band preview when drawing roof polygon / rectangle
        if (
            getattr(self, "tool_mode", None) == "draw_roof_polygon"
            and not getattr(self, "printing", False)
        ):
            self._draw_roof_polygon_preview(cr, zoom_transform)

        # 2b. Draw live rubber-band preview when drawing legacy custom roof line
        if getattr(self, 'tool_mode', None) == "add_roof_line" and getattr(self, 'drawing_roof_line', False):
            if getattr(self, 'current_roof_line_start', None) and getattr(self, 'current_roof_line_preview', None):
                cr.save()
                ltype = getattr(self, 'active_roof_line_type', 'ridge')
                hex_col = ROOF_LINE_COLORS.get(ltype, '#E53935')
                r, g, b = hex_to_rgb(hex_col)
                
                cr.set_source_rgba(r, g, b, 0.8)
                cr.set_line_width(3.0 / zoom_transform)
                cr.set_dash([6.0 / zoom_transform, 3.0 / zoom_transform])
                
                start_p = self.current_roof_line_start
                prev_p = self.current_roof_line_preview
                cr.move_to(start_p[0], start_p[1])
                cr.line_to(prev_p[0], prev_p[1])
                cr.stroke()
                cr.restore()
        
        # 3. Draw committed roofs & roof lines
        if not hasattr(self, 'roofs') or not self.roofs:
            return
        
        line_width = resolve_stroke_width(self, "roofs", 3.0, zoom_transform)
        thin_line_width = resolve_stroke_width(self, "roofs", 1.2, zoom_transform, factor=0.55)
        dash_pattern = [8.0 / zoom_transform, 4.0 / zoom_transform]
        OUTLINE_COLOR = (0.4, 0.4, 0.4)
        
        for roof in self.roofs:
            if not self.is_object_on_visible_layer(roof):
                continue
            
            opacity = getattr(self, 'get_object_opacity', lambda obj: 1.0)(roof)
            
            cr.save()
            
            # Draw roof outline with overhang offset
            if roof.outline_points and len(roof.outline_points) >= 3:
                cr.set_source_rgba(OUTLINE_COLOR[0], OUTLINE_COLOR[1], OUTLINE_COLOR[2], opacity * 0.7)
                cr.set_line_width(thin_line_width)
                cr.set_dash(dash_pattern)
                
                cr.move_to(roof.outline_points[0][0], roof.outline_points[0][1])
                for pt in roof.outline_points[1:]:
                    cr.line_to(pt[0], pt[1])
                cr.close_path()
                cr.stroke()

            # Draw manually sketched or auto-solved RoofLine instances
            lines_to_draw = roof.solved_lines if roof.solved_lines else roof.manual_lines
            if lines_to_draw:
                for line in lines_to_draw:
                    hex_col = ROOF_LINE_COLORS.get(line.line_type, '#E53935')
                    r, g, b = hex_to_rgb(hex_col)
                    cr.set_source_rgba(r, g, b, opacity)
                    cr.set_line_width(line_width)
                    cr.set_dash([])
                    
                    cr.move_to(line.start[0], line.start[1])
                    cr.line_to(line.end[0], line.end[1])
                    cr.stroke()

            # Render legacy / fallback line lists if present
            if not lines_to_draw:
                # Ridge lines
                r, g, b = hex_to_rgb(ROOF_LINE_COLORS['ridge'])
                cr.set_source_rgba(r, g, b, opacity)
                cr.set_line_width(line_width * 1.2)
                for (p1, p2) in roof.ridge_lines:
                    cr.move_to(p1[0], p1[1])
                    cr.line_to(p2[0], p2[1])
                cr.stroke()
                
                # Hip lines
                r, g, b = hex_to_rgb(ROOF_LINE_COLORS['hip'])
                cr.set_source_rgba(r, g, b, opacity)
                cr.set_line_width(line_width)
                for (p1, p2) in roof.hip_lines:
                    cr.move_to(p1[0], p1[1])
                    cr.line_to(p2[0], p2[1])
                cr.stroke()
                
                # Valley lines
                r, g, b = hex_to_rgb(ROOF_LINE_COLORS['valley'])
                cr.set_source_rgba(r, g, b, opacity)
                cr.set_line_width(line_width)
                for (p1, p2) in roof.valley_lines:
                    cr.move_to(p1[0], p1[1])
                    cr.line_to(p2[0], p2[1])
                cr.stroke()

            # Draw pitch annotation near ridge or peak center
            eaves_with_pitch = [
                e for e in getattr(roof, 'edges', [])
                if e.edge_type == 'eave' and e.pitch_rise is not None
            ]
            eave_pitches = []
            for e in eaves_with_pitch:
                val = float(e.pitch_rise)
                if not any(abs(val - existing) <= 0.05 for existing in eave_pitches):
                    eave_pitches.append(val)
            if len(eave_pitches) >= 2:
                p0 = format_pitch(eave_pitches[0], roof.pitch_run)
                p1 = format_pitch(eave_pitches[1], roof.pitch_run)
                pitch_text = f"{p0} & {p1}"
            elif len(eave_pitches) == 1:
                pitch_text = format_pitch(eave_pitches[0], roof.pitch_run)
            else:
                pitch_text = format_pitch(roof.pitch_rise, roof.pitch_run)

            mid_x, mid_y = None, None
            if roof.ridge_lines:
                ridge = roof.ridge_lines[0]
                mid_x = (ridge[0][0] + ridge[1][0]) / 2
                mid_y = (ridge[0][1] + ridge[1][1]) / 2
            elif roof.hip_lines:
                # Pyramid / triangle apex
                mid_x, mid_y = roof.hip_lines[0][0][0], roof.hip_lines[0][0][1]
            elif lines_to_draw:
                first = lines_to_draw[0]
                mid_x = (first.start[0] + first.end[0]) / 2
                mid_y = (first.start[1] + first.end[1]) / 2
            
            if mid_x is not None and mid_y is not None:
                arrow_offset_x, arrow_offset_y = 0.0, -10.0 / zoom_transform
                if getattr(roof, "roof_type", "") == "shed":
                    from ..geometry.shed_roof import compute_shed_slope_arrow

                    arrow = compute_shed_slope_arrow(
                        roof.outline_points, getattr(roof, "eave_lines", [])
                    )
                    if arrow is not None:
                        (tx, ty), (hx, hy) = arrow
                        adx = hx - tx
                        ady = hy - ty
                        alen = math.hypot(adx, ady)
                        if alen > 1e-4:
                            ux, uy = adx / alen, ady / alen
                            head_len = min(14.0 / zoom_transform, alen * 0.32)
                            wing = head_len * 0.55
                            px, py = -uy, ux
                            cr.set_dash([])
                            cr.set_source_rgba(
                                *adapt_ink_color((0.22, 0.28, 0.31), palette), opacity
                            )
                            cr.set_line_width(max(line_width * 0.75, 1.5 / zoom_transform))
                            cr.move_to(tx, ty)
                            cr.line_to(hx, hy)
                            cr.move_to(hx, hy)
                            cr.line_to(hx - ux * head_len + px * wing, hy - uy * head_len + py * wing)
                            cr.move_to(hx, hy)
                            cr.line_to(hx - ux * head_len - px * wing, hy - uy * head_len - py * wing)
                            cr.stroke()
                            mid_x = 0.5 * (tx + hx)
                            mid_y = 0.5 * (ty + hy)
                            arrow_offset_x = px * (14.0 / zoom_transform)
                            arrow_offset_y = py * (14.0 / zoom_transform)
                cr.set_dash([])
                cr.set_source_rgba(*palette.ink, opacity)
                cr.select_font_face("Sans", 0, 0)
                cr.set_font_size(12 / zoom_transform)
                
                extents = cr.text_extents(pitch_text)
                cr.move_to(mid_x + arrow_offset_x - extents.width / 2, mid_y + arrow_offset_y)
                cr.show_text(pitch_text)
            
            cr.restore()

        # Draw in-progress manual roof line preview
        if getattr(self, "tool_mode", None) == "add_roof_line" and getattr(self, "drawing_roof_line", False):
            start_pt = getattr(self, "roof_line_start", None)
            preview_pt = getattr(self, "roof_line_preview", None)
            if start_pt and preview_pt:
                cr.save()
                try:
                    cr.set_source_rgba(0.9, 0.2, 0.2, 0.8)
                    cr.set_line_width(2.0)
                    cr.set_dash([6.0, 4.0])
                    cr.move_to(start_pt[0], start_pt[1])
                    cr.line_to(preview_pt[0], preview_pt[1])
                    cr.stroke()
                finally:
                    cr.restore()


    def _draw_roof_polygon_preview(self, cr, zoom_transform: float) -> None:
        """Render in-progress roof polygon or 2-click rectangle preview (model inches)."""
        shape = getattr(self, "roof_polygon_draw_shape", "polygon")
        preview_pt = getattr(self, "current_roof_polygon_preview", None)
        if shape == "rectangle":
            rect_start = getattr(self, "roof_polygon_rect_start", None)
            if rect_start is None or preview_pt is None:
                return
            x0, y0 = rect_start
            x1, y1 = preview_pt
            pts = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
            cr.save()
            try:
                cr.set_source_rgba(0.0, 0.65, 0.35, 0.14)
                cr.move_to(pts[0][0], pts[0][1])
                for pt in pts[1:]:
                    cr.line_to(pt[0], pt[1])
                cr.close_path()
                cr.fill_preserve()
                cr.set_source_rgba(0.0, 0.65, 0.35, 0.9)
                cr.set_line_width(2.5 / zoom_transform)
                cr.set_dash([8.0 / zoom_transform, 4.0 / zoom_transform])
                cr.stroke()
                cr.set_dash([])
                # Show width x depth readout at center
                w_in = abs(x1 - x0)
                h_in = abs(y1 - y0)
                if w_in > 1.0 and h_in > 1.0:
                    lbl = f"{w_in / 12.0:.1f}' × {h_in / 12.0:.1f}'"
                    cr.set_source_rgba(0.05, 0.25, 0.15, 0.95)
                    cr.select_font_face("Sans", 0, 1)
                    cr.set_font_size(12.0 / zoom_transform)
                    ext = cr.text_extents(lbl)
                    cr.move_to(0.5 * (x0 + x1) - ext.width / 2, 0.5 * (y0 + y1) + ext.height / 2)
                    cr.show_text(lbl)
            finally:
                cr.restore()
            return

        pts = list(getattr(self, "current_roof_polygon_points", []) or [])
        if not pts:
            return
        cr.save()
        try:
            poly = list(pts) + ([preview_pt] if preview_pt is not None else [])
            if len(poly) >= 3:
                cr.set_source_rgba(0.0, 0.65, 0.35, 0.12)
                cr.move_to(poly[0][0], poly[0][1])
                for pt in poly[1:]:
                    cr.line_to(pt[0], pt[1])
                cr.close_path()
                cr.fill()
            cr.set_source_rgba(0.0, 0.65, 0.35, 0.92)
            cr.set_line_width(2.5 / zoom_transform)
            cr.set_dash([8.0 / zoom_transform, 4.0 / zoom_transform])
            cr.move_to(pts[0][0], pts[0][1])
            for pt in pts[1:]:
                cr.line_to(pt[0], pt[1])
            if preview_pt is not None:
                cr.line_to(preview_pt[0], preview_pt[1])
            cr.stroke()
            cr.set_dash([])

            # Active edge length readout
            if preview_pt is not None:
                last_pt = pts[-1]
                edge_len = math.hypot(preview_pt[0] - last_pt[0], preview_pt[1] - last_pt[1])
                if edge_len > 1.0:
                    lbl = f"{edge_len / 12.0:.1f}'"
                    cr.set_source_rgba(0.05, 0.25, 0.15, 0.95)
                    cr.select_font_face("Sans", 0, 1)
                    cr.set_font_size(11.0 / zoom_transform)
                    mx = 0.5 * (last_pt[0] + preview_pt[0])
                    my = 0.5 * (last_pt[1] + preview_pt[1])
                    cr.move_to(mx + 6.0 / zoom_transform, my - 6.0 / zoom_transform)
                    cr.show_text(lbl)

            # Vertex dots & start close ring when >= 3 points
            r_dot = 4.5 / zoom_transform
            for idx, pt in enumerate(pts):
                if idx == 0 and len(pts) >= 3 and preview_pt is not None:
                    close_tol = max(12.0 / zoom_transform, 3.0)
                    if math.hypot(preview_pt[0] - pt[0], preview_pt[1] - pt[1]) <= close_tol:
                        cr.set_source_rgba(0.0, 0.85, 0.35, 0.9)
                        cr.set_line_width(2.0 / zoom_transform)
                        cr.arc(pt[0], pt[1], r_dot * 2.2, 0, 2 * math.pi)
                        cr.stroke()
                cr.set_source_rgba(1.0, 1.0, 1.0, 1.0)
                cr.arc(pt[0], pt[1], r_dot, 0, 2 * math.pi)
                cr.fill()
                cr.set_source_rgba(0.0, 0.55, 0.28, 1.0)
                cr.set_line_width(1.5 / zoom_transform)
                cr.arc(pt[0], pt[1], r_dot, 0, 2 * math.pi)
                cr.stroke()
        finally:
            cr.restore()


    def _draw_custom_assets(self, cr) -> None:
        """Draw imported 3D custom asset 2D silhouettes on the canvas."""
        assets = getattr(self, "custom_assets", None)
        if not assets:
            return
        selected_items = getattr(self, "selected_items", ())
        visible_fn = getattr(self, "is_object_on_visible_layer", None)
        palette = self.get_2d_palette(printing=bool(getattr(self, "_print_line_weights", None)))
        for asset in assets:
            if not getattr(asset, "visible", True):
                continue
            if callable(visible_fn) and not visible_fn(asset):
                continue
            poly = asset.world_silhouette()
            if len(poly) < 3:
                continue
            selected = any(
                isinstance(item, dict) and item.get("object") is asset
                for item in selected_items
            )
            cr.save()
            try:
                cr.move_to(poly[0][0], poly[0][1])
                for px, py in poly[1:]:
                    cr.line_to(px, py)
                cr.close_path()
                cr.set_source_rgba(0.32, 0.55, 0.72, 0.16)
                cr.fill_preserve()
                if selected:
                    cr.set_source_rgb(0.0, 0.48, 0.85)
                    cr.set_line_width(2.0)
                else:
                    cr.set_source_rgb(*adapt_ink_color((0.20, 0.36, 0.50), palette))
                    cr.set_line_width(1.2)
                cr.stroke()

                cx = sum(p[0] for p in poly) / len(poly)
                cy = sum(p[1] for p in poly) / len(poly)
                label = getattr(asset, "custom_name", "") or getattr(
                    asset, "name", "3D Asset"
                )
                cr.set_source_rgb(*adapt_ink_color((0.15, 0.25, 0.35), palette))
                cr.select_font_face("Sans", 0, 0)
                cr.set_font_size(5.0)
                ext = cr.text_extents(label)
                cr.move_to(cx - ext.width / 2.0, cy + ext.height / 2.0)
                cr.show_text(label)
            finally:
                cr.restore()


    def draw_ghost_level(self, cr, zoom_transform, pixels_per_inch) -> None:
        """Render an adjacent or chosen level as a muted background trace."""
        ghost_id = (
            self.resolve_ghost_level_id()
            if hasattr(self, "resolve_ghost_level_id")
            else None
        )
        if not ghost_id:
            return

        opacity = max(0.05, min(0.80, float(getattr(self, "ghost_opacity", 0.25))))
        saved_focus = getattr(self.config, "LAYER_FOCUS_MODE", None)
        saved_current_wall = getattr(self, "current_wall", None)
        saved_walls = getattr(self, "walls", [])
        saved_room_pts = getattr(self, "current_room_points", [])
        saved_opening_pts = getattr(self, "current_opening_points", [])
        saved_fix_ghost = getattr(self, "fixture_ghost", None)
        saved_layout_ghost = getattr(self, "layout_ghost_fixtures", [])
        saved_cab_start = getattr(self, "cabinet_run_start", None)
        saved_temp_obj = getattr(self, "temp_object", None)
        saved_selected = getattr(self, "selected_items", [])

        cr.save()
        cr.push_group()
        try:
            self._rendering_ghost_level = ghost_id
            if saved_focus is not None:
                self.config.LAYER_FOCUS_MODE = False
            self.current_wall = None
            self.walls = []
            self.current_room_points = []
            self.current_opening_points = []
            self.fixture_ghost = None
            self.layout_ghost_fixtures = []
            self.cabinet_run_start = None
            self.temp_object = None
            self.selected_items = []

            wr.draw_rooms(self, cr, zoom_transform, printing=True)
            wr.draw_floor_openings(self, cr, zoom_transform, printing=True)
            rf.draw_fixtures(self, cr, zoom_transform, printing=True)
            wr.draw_footers(self, cr)
            wr.draw_walls(self, cr, printing=True)
            dwr.draw_doors(self, cr, pixels_per_inch)
            dwr.draw_windows(self, cr, pixels_per_inch)
            rcol.draw_columns(self, cr, zoom_transform, pixels_per_inch, printing=True)
            rbeam.draw_beams(self, cr, zoom_transform, pixels_per_inch, printing=True)
            rrail.draw_railings(self, cr, zoom_transform, pixels_per_inch, printing=True)
            self.draw_roofs(cr)
            self.draw_stairs(cr)

            for circle in getattr(self, "circles", []):
                if self.is_object_on_visible_layer(circle):
                    self._draw_circle(cr, circle)
            for arc in getattr(self, "arcs", []):
                if self.is_object_on_visible_layer(arc):
                    self._draw_arc(cr, arc)

            # Tint all painted ghost-level pixels into a muted cyan/slate trace
            cr.save()
            cr.set_operator(cairo.OPERATOR_ATOP)
            cr.set_source_rgba(0.15, 0.55, 0.72, 0.55)
            cr.paint()
            cr.restore()
        finally:
            self._rendering_ghost_level = None
            if saved_focus is not None:
                self.config.LAYER_FOCUS_MODE = saved_focus
            self.current_wall = saved_current_wall
            self.walls = saved_walls
            self.current_room_points = saved_room_pts
            self.current_opening_points = saved_opening_pts
            self.fixture_ghost = saved_fix_ghost
            self.layout_ghost_fixtures = saved_layout_ghost
            self.cabinet_run_start = saved_cab_start
            self.temp_object = saved_temp_obj
            self.selected_items = saved_selected

        cr.pop_group_to_source()
        cr.paint_with_alpha(opacity)
        cr.restore()

