"""Grid, guide, snap, ruler, compass, and parametric overlay rendering mixin."""

from __future__ import annotations

import math
from typing import Any, Optional, Tuple

import cairo
import gi

gi.require_version("Gtk", "4.0")

from ..measurement_utils import (  # noqa: E402
    format_length_compact,
    format_ruler_label,
    grid_spacings_inches,
)
from .canvas_themes import canvas_accent_blue  # noqa: E402
from .compass import draw_north_arrow  # noqa: E402
from .label_utils import upright_angle  # noqa: E402


class CanvasOverlayDrawMixin:
    def draw_grid(self, cr):
        if not self.config.SHOW_GRID:
            return
        palette = self.get_2d_palette(printing=False)
        minor_spacing, major_spacing = grid_spacings_inches()
        grid_min = -1000
        grid_max = 1000

        cr.set_line_width(
            1.0 / (self.zoom * getattr(self.config, "PIXELS_PER_INCH", 2.0)))
        cr.set_source_rgba(*palette.grid_minor, palette.grid_alpha)
        x = math.floor(grid_min / minor_spacing) * minor_spacing
        while x <= grid_max:
            cr.move_to(x, grid_min)
            cr.line_to(x, grid_max)
            x += minor_spacing
        y = math.floor(grid_min / minor_spacing) * minor_spacing
        while y <= grid_max:
            cr.move_to(grid_min, y)
            cr.line_to(grid_max, y)
            y += minor_spacing
        cr.stroke()

        cr.set_source_rgba(*palette.grid_major, palette.grid_alpha)
        cr.set_line_width(
            2.0 / (self.zoom * getattr(self.config, "PIXELS_PER_INCH", 2.0)))
        x = math.floor(grid_min / major_spacing) * major_spacing
        while x <= grid_max:
            cr.move_to(x, grid_min)
            cr.line_to(x, grid_max)
            x += major_spacing
        y = math.floor(grid_min / major_spacing) * major_spacing
        while y <= grid_max:
            cr.move_to(grid_min, y)
            cr.line_to(grid_max, y)
            y += major_spacing
        cr.stroke()


    def draw_group_overlays(self, cr, pixels_per_inch):
        """Draw dashed bounding boxes and rotation handles for selected ObjectGroups."""
        if not hasattr(self, "get_selected_groups"):
            return
        selected_groups = self.get_selected_groups()
        if not selected_groups:
            return

        T = self.zoom * pixels_per_inch
        if T <= 0:
            return

        pad = 6.0 / T
        dash = 6.0 / T
        stem_len = 24.0 / T
        handle_r = 6.0 / T

        cr.save()
        for group in selected_groups:
            bounds = self.get_group_bounds(group)
            if not bounds:
                continue
            min_x, min_y, max_x, max_y = bounds
            rx = min_x - pad
            ry = min_y - pad
            rw = (max_x - min_x) + 2 * pad
            rh = (max_y - min_y) + 2 * pad

            # Dashed bounding box
            cr.set_source_rgba(0.15, 0.45, 0.85, 0.85)
            cr.set_line_width(1.5 / T)
            cr.set_dash([dash, dash * 0.7])
            cr.rectangle(rx, ry, rw, rh)
            cr.stroke()

            # Group name label
            cr.set_dash([])
            label = getattr(group, "custom_name", "") or getattr(group, "name", "") or "Group"
            if group.locked:
                label = f"🔒 {label}"
            cr.select_font_face("Sans", 0, 0)
            cr.set_font_size(11.0 / T)
            cr.set_source_rgba(0.15, 0.45, 0.85, 0.95)
            cr.move_to(rx, ry - 4.0 / T)
            cr.show_text(label)

            # Rotation & corner scale handles (only when unlocked and a single group is selected)
            if not group.locked and len(selected_groups) == 1:
                cx = (min_x + max_x) / 2.0
                top_y = min_y
                hx = cx
                hy = top_y - stem_len

                # Stem line
                cr.set_source_rgba(0.15, 0.45, 0.85, 0.85)
                cr.set_line_width(1.5 / T)
                cr.move_to(cx, ry)
                cr.line_to(hx, hy)
                cr.stroke()

                # Circular rotation handle
                cr.set_source_rgba(0.2, 0.75, 0.35, 1.0)
                cr.arc(hx, hy, handle_r, 0, 2 * math.pi)
                cr.fill()
                cr.set_source_rgba(0.0, 0.0, 0.0, 0.9)
                cr.set_line_width(1.2 / T)
                cr.arc(hx, hy, handle_r, 0, 2 * math.pi)
                cr.stroke()

                # Four corner square scale handles
                sq = 8.0 / T
                corners = {
                    "nw": (rx, ry),
                    "ne": (rx + rw, ry),
                    "se": (rx + rw, ry + rh),
                    "sw": (rx, ry + rh),
                }
                for _corner_name, (sx, sy) in corners.items():
                    cr.set_source_rgba(1.0, 1.0, 1.0, 1.0)
                    cr.rectangle(sx - sq / 2.0, sy - sq / 2.0, sq, sq)
                    cr.fill_preserve()
                    cr.set_source_rgba(0.15, 0.45, 0.85, 1.0)
                    cr.set_line_width(1.4 / T)
                    cr.stroke()

                # Live rotation angle readout if actively rotating this group
                if getattr(self, "rotating_group", None) is group:
                    deg = getattr(self, "_rotating_group_current_deg", 0.0)
                    cr.set_source_rgba(0.1, 0.5, 0.2, 1.0)
                    cr.set_font_size(12.0 / T)
                    cr.move_to(hx + 10.0 / T, hy + 4.0 / T)
                    cr.show_text(f"{deg:.1f}°")

                # Live scale percentage readout if actively scaling this group
                if getattr(self, "scaling_group", None) is group:
                    factor = getattr(self, "_scaling_group_current_factor", 1.0)
                    active_corner = getattr(self, "_scaling_group_handle", "se")
                    ax, ay = corners.get(active_corner, corners["se"])
                    cr.set_source_rgba(0.15, 0.45, 0.85, 1.0)
                    cr.set_font_size(12.0 / T)
                    cr.move_to(ax + 10.0 / T, ay - 6.0 / T)
                    cr.show_text(f"{factor * 100.0:.0f}%")
        cr.restore()


    def draw_live_measurements(self, cr, pixels_per_inch):
        palette = self.get_2d_palette(printing=bool(getattr(self, "_print_line_weights", None)))
        walls_to_label = []
        if self.drawing_wall and self.current_wall:
            walls_to_label.append(self.current_wall)

        if hasattr(self, "selected_items"):
            for item in self.selected_items:
                if item.get("type") == "wall":
                    walls_to_label.append(item["object"])

        # Include wall being edited via arc midpoint handle
        editing_curved_wall = getattr(self, "editing_curved_wall", None)
        if editing_curved_wall and editing_curved_wall not in walls_to_label:
            walls_to_label.append(editing_curved_wall)

        # Circles
        circles_to_label = []
        if self.tool_mode == "add_circle" and self.drawing_circle and self.circle_center and self.circle_radius_preview is not None:
             # Create temp object for labeling
             circles_to_label.append(self.Circle(center=self.circle_center, radius=self.circle_radius_preview))
        
        if hasattr(self, "selected_items"):
             for item in self.selected_items:
                  if item.get("type") == "circle":
                       circles_to_label.append(item["object"])

        # Arcs
        arcs_to_label = []
        if self.tool_mode == "add_arc" and self.drawing_arc:
             # If we have a valid preview arc
             if self.arc_start and self.arc_end and self.arc_preview_point:
                  geom = self.get_circle_from_3_points(self.arc_start, self.arc_end, self.arc_preview_point)
                  if geom:
                       (cx, cy), radius = geom
                       arc_s: Any = self.arc_start
                       angle_start = math.atan2(arc_s[1] - cy, arc_s[0] - cx)
                       arcs_to_label.append(self.Arc(center=(cx, cy), radius=radius, start_angle=angle_start, end_angle=0))
        
        # Add currently edited objects (handles selected)
        if getattr(self, "editing_circle", None) and self.editing_circle not in circles_to_label:
             circles_to_label.append(self.editing_circle)

        if getattr(self, "editing_arc", None) and self.editing_arc not in arcs_to_label:
             arcs_to_label.append(self.editing_arc)

        if hasattr(self, "selected_items"):
             for item in self.selected_items:
                  if item.get("type") == "arc":
                       arcs_to_label.append(item["object"])

        for wall in walls_to_label:
            start = wall.start
            end = wall.end
            dx = end[0] - start[0]
            dy = end[1] - start[1]
            length = math.hypot(dx, dy)
            angle = math.atan2(dy, dx)
            deg = math.degrees(angle)
            mid_x = (start[0] + end[0]) / 2
            mid_y = (start[1] + end[1]) / 2
            measurement_str = self.converter.format_measurement(
                length, use_fraction=False)
            text = f'{measurement_str} @ {deg:.1f}°'
            cr.save()
            cr.translate(mid_x, mid_y)
            cr.rotate(upright_angle(angle))
            offset = 20 / (self.zoom * pixels_per_inch)
            cr.move_to(0, offset)
            cr.set_source_rgb(*palette.ink)
            cr.select_font_face("Sans", 0, 0)
            cr.set_font_size(12 / (self.zoom * pixels_per_inch))
            cr.show_text(text)
            cr.restore()
            
            # Draw radius label for curved walls
            if wall.is_curved and wall.arc_center and wall.arc_radius:
                cx, cy = wall.arc_center
                radius = wall.arc_radius
                
                # Calculate arc midpoint for label position
                start_angle = math.atan2(wall.start[1] - cy, wall.start[0] - cx)
                end_angle = math.atan2(wall.end[1] - cy, wall.end[0] - cx)
                
                angle_diff = end_angle - start_angle
                while angle_diff > math.pi:
                    angle_diff -= 2 * math.pi
                while angle_diff < -math.pi:
                    angle_diff += 2 * math.pi
                
                mid_angle = start_angle + angle_diff / 2
                arc_mid_x = cx + radius * math.cos(mid_angle)
                arc_mid_y = cy + radius * math.sin(mid_angle)
                
                # Format radius label
                radius_str = self.converter.format_measurement(radius, use_fraction=False)
                radius_text = f"R: {radius_str}"
                
                cr.save()
                # Draw dashed line from center to arc midpoint
                cr.set_source_rgb(*canvas_accent_blue(palette))
                cr.set_line_width(1.0 / (self.zoom * pixels_per_inch))
                cr.set_dash([4.0 / (self.zoom * pixels_per_inch), 4.0 / (self.zoom * pixels_per_inch)])
                cr.move_to(cx, cy)
                cr.line_to(arc_mid_x, arc_mid_y)
                cr.stroke()
                
                # Draw radius label at midpoint of the radius line
                label_x = (cx + arc_mid_x) / 2
                label_y = (cy + arc_mid_y) / 2
                
                cr.set_dash([])  # Reset dash
                cr.set_source_rgb(*palette.ink)
                cr.select_font_face("Sans", 0, 0)
                cr.set_font_size(12 / (self.zoom * pixels_per_inch))
                
                extents = cr.text_extents(radius_text)
                cr.move_to(label_x - extents.width / 2, label_y - 5 / (self.zoom * pixels_per_inch))
                cr.show_text(radius_text)
                cr.restore()
        
        # Determine font size for other labels
        font_size = 12 / (self.zoom * pixels_per_inch)

        for circle in circles_to_label:
             if not circle.radius or circle.radius <= 0:
                  continue
             
             measurement_str = self.converter.format_measurement(circle.radius, use_fraction=False)
             text = f"R: {measurement_str}"
             
             # Draw line from center to right edge
             cx, cy = circle.center
             rx = cx + circle.radius
             ry = cy
             
             cr.save()
             # Draw radius line
             cr.set_source_rgb(*canvas_accent_blue(palette))
             cr.set_line_width(1.0 / (self.zoom * pixels_per_inch))
             cr.set_dash([4.0 / (self.zoom * pixels_per_inch), 4.0 / (self.zoom * pixels_per_inch)])
             cr.move_to(cx, cy)
             cr.line_to(rx, ry)
             cr.stroke()
             
             # Draw text above line
             cr.translate((cx + rx) / 2, ry)
             cr.move_to(0, -5 / (self.zoom * pixels_per_inch))
             
             cr.set_source_rgb(*palette.ink)
             cr.select_font_face("Sans", 0, 0)
             cr.set_font_size(font_size)
             
             # Center text
             extents = cr.text_extents(text)
             cr.rel_move_to(-extents.width / 2, 0)
             
             cr.show_text(text)
             cr.restore()

        for arc in arcs_to_label:
             if not arc.radius or arc.radius <= 0:
                  continue
             
             measurement_str = self.converter.format_measurement(arc.radius, use_fraction=False)
             text = f"R: {measurement_str}"
             
             # Draw line from center to start or just horizontal?
             # Let's draw to start point if available, or just horizontal
             cx, cy = arc.center
             angle = 0 
             if hasattr(arc, 'start_angle'):
                  angle = arc.start_angle
             
             rx = cx + arc.radius * math.cos(angle)
             ry = cy + arc.radius * math.sin(angle)
             
             cr.save()
             # Draw radius line
             cr.set_source_rgb(*canvas_accent_blue(palette))
             cr.set_line_width(1.0 / (self.zoom * pixels_per_inch))
             cr.set_dash([4.0 / (self.zoom * pixels_per_inch), 4.0 / (self.zoom * pixels_per_inch)])
             cr.move_to(cx, cy)
             cr.line_to(rx, ry)
             cr.stroke()
             
             # Draw text
             mid_x = (cx + rx) / 2
             mid_y = (cy + ry) / 2
             
             cr.translate(mid_x, mid_y)
             # Rotate text to align with radius line? Or keep horizontal?
             # Let's align
             cr.rotate(upright_angle(angle))
             
             cr.move_to(0, -5 / (self.zoom * pixels_per_inch))
             
             cr.set_source_rgb(*palette.ink)
             cr.select_font_face("Sans", 0, 0)
             cr.set_font_size(font_size)
             
             extents = cr.text_extents(text)
             cr.rel_move_to(-extents.width / 2, 0)
             
             cr.show_text(text)
             cr.restore()

        # Arc span preview (first step of arc creation: start to end point)
        if self.tool_mode == "add_arc" and self.drawing_arc and self.arc_start and not self.arc_end and hasattr(self, '_last_mouse_pos'):
             start: Any = self.arc_start
             end: Any = self._last_mouse_pos
             dx = end[0] - start[0]
             dy = end[1] - start[1]
             length = math.hypot(dx, dy)

             if length > 0:
                  angle = math.atan2(dy, dx)
                  deg = math.degrees(angle)
                  mid_x = (start[0] + end[0]) / 2
                  mid_y = (start[1] + end[1]) / 2
                  measurement_str = self.converter.format_measurement(length, use_fraction=False)
                  text = f'{measurement_str}'

                  cr.save()
                  cr.translate(mid_x, mid_y)
                  cr.rotate(upright_angle(angle))
                  offset = 20 / (self.zoom * pixels_per_inch)
                  cr.move_to(0, offset)
                  cr.set_source_rgb(*palette.ink)
                  cr.select_font_face("Sans", 0, 0)
                  cr.set_font_size(12 / (self.zoom * pixels_per_inch))
                  cr.show_text(text)
                  cr.restore()


    def draw_alignment_guide(self, cr, pixels_per_inch):
        if not (self.alignment_candidate and self.raw_current_end):
            return
        is_active = (
            (getattr(self, "drawing_wall", False) and getattr(self, "current_wall", None)) or
            (getattr(self, "editing_wall", None) and getattr(self, "editing_handle", None)) or
            getattr(self, "dragging_wall", None)
        )
        if not is_active:
            return
        if getattr(self, "drawing_wall", False) and getattr(self, "current_wall", None):
            end_pt: Any = self.current_wall.end
        elif getattr(self, "editing_wall", None) and getattr(self, "editing_handle", None):
            end_pt = self.editing_wall.start if self.editing_handle == "start" else self.editing_wall.end
        else:
            end_pt = self.raw_current_end
        cand: Any = self.alignment_candidate
        dx = end_pt[0] - cand[0]
        dy = end_pt[1] - cand[1]
        if math.hypot(dx, dy) < 1:
            return
        cr.save()
        cr.new_path()
        scale = self.zoom * pixels_per_inch
        cr.set_line_width(1.0 / scale)
        dash = 4.0 / scale
        cr.set_dash([dash, dash])
        cr.set_source_rgb(0.3, 0.6, 1.0)
        cr.move_to(end_pt[0], end_pt[1])
        cr.line_to(cand[0], cand[1])
        cr.stroke()
        cr.restore()


    def _draw_guide_pill(
        self,
        cr: cairo.Context,
        x: float,
        y: float,
        text: str,
        scale: float,
        stroke_rgba: tuple[float, float, float, float],
        text_rgba: tuple[float, float, float, float],
    ) -> None:
        """Draw a compact legible pill badge centered at ``(x, y)`` in model inches."""
        cr.save()
        try:
            cr.select_font_face("Sans", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
            cr.set_font_size(10.5 / scale)
            ext = cr.text_extents(text)
            pad_x = 4.5 / scale
            pad_y = 2.5 / scale
            rx = x - ext.width / 2.0 - pad_x
            ry = y - ext.height / 2.0 - pad_y
            rw = ext.width + 2.0 * pad_x
            rh = ext.height + 2.0 * pad_y
            cr.set_source_rgba(1.0, 1.0, 1.0, 0.92)
            cr.rectangle(rx, ry, rw, rh)
            cr.fill_preserve()
            cr.set_source_rgba(*stroke_rgba)
            cr.set_line_width(1.0 / scale)
            cr.stroke()
            cr.set_source_rgba(*text_rgba)
            cr.move_to(x - ext.width / 2.0 - ext.x_bearing, y - ext.height / 2.0 - ext.y_bearing)
            cr.show_text(text)
        finally:
            cr.restore()


    def draw_polar_tracking_guides(
        self,
        cr: cairo.Context,
        pixels_per_inch: float,
        *,
        printing: bool = False,
    ) -> None:
        """Draw dashed polar object snap tracking rays, anchor markers, and readout pill."""
        if printing:
            return
        sm = getattr(self, "snap_manager", None)
        guide = getattr(sm, "polar_track_guide", None) if sm is not None else None
        if guide is None:
            return
        scale = float(getattr(self, "zoom", 1.0)) * float(pixels_per_inch)
        if scale <= 1e-9:
            return

        cr.save()
        try:
            teal = (0.0, 0.72, 0.58, 0.9)
            dash = 6.0 / scale
            gap = 4.0 / scale
            tick = 5.0 / scale

            rays: list[tuple[tuple[float, float], tuple[float, float]]] = [
                (guide.anchor, guide.ray_end)
            ]
            if guide.secondary_anchor is not None and guide.secondary_ray_end is not None:
                rays.append((guide.secondary_anchor, guide.secondary_ray_end))

            cr.set_source_rgba(*teal)
            cr.set_line_width(1.25 / scale)
            for anc, end_pt in rays:
                cr.set_dash([dash, gap])
                cr.move_to(anc[0], anc[1])
                cr.line_to(end_pt[0], end_pt[1])
                cr.stroke()

                # Small crosshair on the acquired tracking anchor.
                cr.set_dash([])
                cr.move_to(anc[0] - tick, anc[1])
                cr.line_to(anc[0] + tick, anc[1])
                cr.move_to(anc[0], anc[1] - tick)
                cr.line_to(anc[0], anc[1] + tick)
                cr.stroke()

            tx, ty = guide.target
            if guide.kind == "polar_intersect" and guide.secondary_angle_deg is not None:
                cr.set_dash([])
                cr.arc(tx, ty, 6.5 / scale, 0.0, 2.0 * math.pi)
                cr.stroke()
                label = (
                    f"Polar ∩ {guide.angle_deg:g}° / {guide.secondary_angle_deg:g}°"
                )
            else:
                label = (
                    f"Polar {guide.angle_deg:g}° · "
                    f"{format_length_compact(guide.distance_in)}"
                )
            self._draw_guide_pill(
                cr,
                tx + 12.0 / scale,
                ty - 16.0 / scale,
                label,
                scale,
                teal,
                (0.0, 0.42, 0.34, 1.0),
            )
        finally:
            cr.restore()


    def draw_smart_guides(
        self,
        cr: cairo.Context,
        pixels_per_inch: float,
        *,
        printing: bool = False,
    ) -> None:
        """Draw equal-spacing smart guide brackets and ``= <length>`` badges."""
        if printing:
            return
        sm = getattr(self, "snap_manager", None)
        guides = getattr(sm, "smart_guides", ()) if sm is not None else ()
        if not guides:
            return
        scale = float(getattr(self, "zoom", 1.0)) * float(pixels_per_inch)
        if scale <= 1e-9:
            return

        cr.save()
        try:
            stroke_col = (0.86, 0.18, 0.56, 0.92)
            text_col = (0.58, 0.08, 0.36, 1.0)
            tick = 5.0 / scale
            cr.set_source_rgba(*stroke_col)
            cr.set_line_width(1.35 / scale)
            for guide in guides:
                for p0, p1 in guide.segments:
                    cr.move_to(p0[0], p0[1])
                    cr.line_to(p1[0], p1[1])
                    if guide.axis == "x":
                        cr.move_to(p0[0], p0[1] - tick)
                        cr.line_to(p0[0], p0[1] + tick)
                        cr.move_to(p1[0], p1[1] - tick)
                        cr.line_to(p1[0], p1[1] + tick)
                        mx = 0.5 * (p0[0] + p1[0])
                        my = 0.5 * (p0[1] + p1[1]) - 12.0 / scale
                    else:
                        cr.move_to(p0[0] - tick, p0[1])
                        cr.line_to(p0[0] + tick, p0[1])
                        cr.move_to(p1[0] - tick, p1[1])
                        cr.line_to(p1[0] + tick, p1[1])
                        mx = 0.5 * (p0[0] + p1[0]) + 22.0 / scale
                        my = 0.5 * (p0[1] + p1[1])
                    cr.stroke()
                    self._draw_guide_pill(
                        cr, mx, my, guide.label, scale, stroke_col, text_col
                    )
        finally:
            cr.restore()


    def draw_inline_measurement_hud(
        self,
        cr: cairo.Context,
        pixels_per_inch: float,
        *,
        printing: bool = False,
    ) -> None:
        """Draw a cursor-adjacent readout pill while typing an inline segment length."""
        if printing:
            return
        active_fn = getattr(self, "is_inline_measurement_active", None)
        if not callable(active_fn) or not bool(active_fn()):
            return
        state = getattr(self, "inline_measure", None)
        if state is None or (not state.buffer and not state.error):
            return
        seg_fn = getattr(self, "get_inline_measurement_segment", None)
        seg = seg_fn() if callable(seg_fn) else None
        if seg is None:
            return
        scale = float(getattr(self, "zoom", 1.0)) * float(pixels_per_inch)
        if scale <= 1e-9:
            return
        _start, end_pt = seg
        if state.error and not state.buffer:
            label = f"Length: {state.error}"
            stroke_col = (0.85, 0.2, 0.2, 0.95)
            text_col = (0.65, 0.1, 0.1, 1.0)
        elif state.error:
            label = f"Length: {state.buffer}  ({state.error})"
            stroke_col = (0.85, 0.2, 0.2, 0.95)
            text_col = (0.65, 0.1, 0.1, 1.0)
        else:
            label = f"Length: {state.buffer}\u2502  [Enter]"
            stroke_col = (0.12, 0.48, 0.9, 0.95)
            text_col = (0.06, 0.24, 0.56, 1.0)
        cr.save()
        try:
            self._draw_guide_pill(
                cr,
                end_pt[0] + 42.0 / scale,
                end_pt[1] - 24.0 / scale,
                label,
                scale,
                stroke_col,
                text_col,
            )
        finally:
            cr.restore()


    def draw_parametric_constraints(
        self,
        cr: cairo.Context,
        pixels_per_inch: float,
        *,
        printing: bool = False,
    ) -> None:
        """Draw non-printing dashed constraint links and badges for selected objects."""
        if printing:
            return
        constraints = getattr(self, "parametric_constraints", None)
        if not constraints:
            return
        selected = getattr(self, "selected_items", None) or ()
        if not selected:
            return

        from ..geometry.constraints import (
            get_constraints_for_ids,
            get_object_center,
            index_canvas_objects,
            normalize_constraint_rule_type,
            selected_constrainable_ids,
        )
        from ..measurement_utils import format_length_compact

        sel_ids = selected_constrainable_ids(selected)
        if not sel_ids:
            return
        active_rules = get_constraints_for_ids(self, sel_ids)
        if not active_rules:
            return

        scale = float(getattr(self, "zoom", 1.0)) * float(pixels_per_inch)
        if scale <= 1e-9:
            return
        obj_index = index_canvas_objects(self)
        if not obj_index:
            return

        stroke_col = (0.31, 0.27, 0.90, 0.90)
        text_col = (0.20, 0.16, 0.68, 1.0)
        disabled_col = (0.50, 0.50, 0.58, 0.55)
        cr.save()
        try:
            for rule in active_rules:
                centers: list[tuple[float, float]] = []
                for tid in getattr(rule, "target_ids", ()) or ():
                    hit = obj_index.get(str(tid))
                    if hit is None:
                        continue
                    pt = get_object_center(hit[0], hit[1])
                    if pt is not None:
                        centers.append(pt)
                if len(centers) < 2:
                    continue

                rule_key = normalize_constraint_rule_type(getattr(rule, "rule_type", "align_x"))
                enabled = bool(getattr(rule, "enabled", True))
                val = float(getattr(rule, "value_in", 0.0) or 0.0)
                if rule_key == "equal_spacing_x":
                    centers.sort(key=lambda p: p[0])
                    badge = (
                        f"\u2261 X {format_length_compact(val)}" if val > 1e-4 else "\u2261 X"
                    )
                elif rule_key == "equal_spacing_y":
                    centers.sort(key=lambda p: p[1])
                    badge = (
                        f"\u2261 Y {format_length_compact(val)}" if val > 1e-4 else "\u2261 Y"
                    )
                elif rule_key == "align_x":
                    badge = "= X"
                elif rule_key == "align_y":
                    badge = "= Y"
                elif rule_key == "fixed_distance":
                    badge = f"\u21d4 {format_length_compact(val)}"
                else:
                    badge = "= Size"

                col = stroke_col if enabled else disabled_col
                cr.set_source_rgba(*col)
                cr.set_line_width(1.35 / scale)
                cr.set_dash([5.0 / scale, 4.0 / scale])
                cr.move_to(centers[0][0], centers[0][1])
                for cx, cy in centers[1:]:
                    cr.line_to(cx, cy)
                cr.stroke()
                cr.set_dash([])

                dot_r = 2.8 / scale
                for cx, cy in centers:
                    cr.arc(cx, cy, dot_r, 0.0, 2.0 * math.pi)
                    cr.fill()

                mid_idx = len(centers) // 2
                mx = 0.5 * (centers[mid_idx - 1][0] + centers[mid_idx][0])
                my = 0.5 * (centers[mid_idx - 1][1] + centers[mid_idx][1]) - 11.0 / scale
                self._draw_guide_pill(
                    cr,
                    mx,
                    my,
                    badge,
                    scale,
                    col,
                    text_col if enabled else disabled_col,
                )
        finally:
            cr.restore()


    def draw_wall_hover_measurements(
        self,
        cr: cairo.Context,
        pixels_per_inch: float,
    ) -> None:
        """Draw pre-click hover distances along an existing wall before drawing starts.

        Renders a subtle proposed-wall thickness notch on the host wall together
        with live dimension lines from both proposed wall faces to the nearest
        intersecting wall face (or open wall end) on each side.

        Args:
            cr: Active Cairo context transformed into model space (inches).
            pixels_per_inch: Base screen scale factor in pixels per inch.
        """
        if getattr(self, "drawing_wall", False):
            return
        if getattr(self, "tool_mode", None) != "draw_walls":
            return
        meas = getattr(self, "wall_hover_measurements", None)
        if meas is None:
            return
        scale = float(getattr(self, "zoom", 1.0)) * float(pixels_per_inch)
        if scale <= 1e-9:
            return

        sx, sy = meas.snap_point
        ux, uy = meas.unit_dir
        nx, ny = meas.unit_normal
        half_new = meas.new_wall_width / 2.0
        half_host = meas.host_width / 2.0

        # Place dimension lines outside the host wall on the side closest to cursor.
        dim_sign = 1.0
        last_pos = getattr(self, "_last_mouse_pos", None)
        if last_pos is not None:
            rel_n = (last_pos[0] - sx) * nx + (last_pos[1] - sy) * ny
            if rel_n < -1e-3:
                dim_sign = -1.0
        dnx, dny = nx * dim_sign, ny * dim_sign

        angle = math.atan2(uy, ux)
        label_angle = upright_angle(angle)

        cr.save()
        try:
            # 1. Proposed wall thickness notch across host wall
            p0 = (sx - half_new * ux - half_host * nx, sy - half_new * uy - half_host * ny)
            p1 = (sx + half_new * ux - half_host * nx, sy + half_new * uy - half_host * ny)
            p2 = (sx + half_new * ux + half_host * nx, sy + half_new * uy + half_host * ny)
            p3 = (sx - half_new * ux + half_host * nx, sy - half_new * uy + half_host * ny)

            cr.new_path()
            cr.move_to(p0[0], p0[1])
            cr.line_to(p1[0], p1[1])
            cr.line_to(p2[0], p2[1])
            cr.line_to(p3[0], p3[1])
            cr.close_path()
            cr.set_source_rgba(0.12, 0.52, 0.88, 0.22)
            cr.fill_preserve()
            cr.set_source_rgba(0.10, 0.45, 0.85, 0.90)
            cr.set_line_width(1.25 / scale)
            cr.set_dash([4.0 / scale, 3.0 / scale])
            cr.stroke()
            cr.set_dash([])

            # 2. Dual side dimension lines + upright measurement pills
            base_offset = half_host + 18.0 / scale
            ext_past = 4.0 / scale
            tick_half = 4.0 / scale

            sides = [meas.neg_side, meas.pos_side]
            for idx, side in enumerate(sides):
                if side is None or side.distance_in < 0.05:
                    continue
                ax, ay = side.proposed_edge_pt
                bx, by = side.target_pt

                w1_start = (ax + half_host * dnx, ay + half_host * dny)
                w2_start = (bx + half_host * dnx, by + half_host * dny)
                d1 = (ax + base_offset * dnx, ay + base_offset * dny)
                d2 = (bx + base_offset * dnx, by + base_offset * dny)
                w1_end = (
                    ax + (base_offset + ext_past) * dnx,
                    ay + (base_offset + ext_past) * dny,
                )
                w2_end = (
                    bx + (base_offset + ext_past) * dnx,
                    by + (base_offset + ext_past) * dny,
                )

                cr.set_source_rgba(0.12, 0.45, 0.80, 0.65)
                cr.set_line_width(1.0 / scale)
                cr.move_to(w1_start[0], w1_start[1])
                cr.line_to(w1_end[0], w1_end[1])
                cr.move_to(w2_start[0], w2_start[1])
                cr.line_to(w2_end[0], w2_end[1])
                cr.stroke()

                cr.set_source_rgba(0.08, 0.38, 0.75, 0.95)
                cr.set_line_width(1.4 / scale)
                cr.move_to(d1[0], d1[1])
                cr.line_to(d2[0], d2[1])
                for pt in (d1, d2):
                    tx = (ux - dnx) * tick_half * 0.7
                    ty = (uy - dny) * tick_half * 0.7
                    cr.move_to(pt[0] - tx, pt[1] - ty)
                    cr.line_to(pt[0] + tx, pt[1] + ty)
                cr.stroke()

                converter = getattr(self, "converter", None)
                if converter is not None:
                    label = converter.format_measurement(side.distance_in, use_fraction=False)
                else:
                    label = f'{side.distance_in:.1f}"'

                mid_x = (d1[0] + d2[0]) / 2.0
                mid_y = (d1[1] + d2[1]) / 2.0
                seg_px = math.hypot(d2[0] - d1[0], d2[1] - d1[1]) * scale

                cr.save()
                cr.translate(mid_x, mid_y)
                cr.rotate(label_angle)
                nudge = (16.0 if seg_px < 48.0 else 11.0) / scale
                if idx == 1 and seg_px < 48.0:
                    nudge += 4.0 / scale
                rot_ny = -math.sin(label_angle) * dnx + math.cos(label_angle) * dny
                label_y = math.copysign(nudge, rot_ny) if abs(rot_ny) > 1e-6 else -nudge

                cr.select_font_face(
                    "Sans",
                    cairo.FONT_SLANT_NORMAL,
                    cairo.FONT_WEIGHT_BOLD,
                )
                cr.set_font_size(11.0 / scale)
                ext = cr.text_extents(label)
                pad_x = 4.5 / scale
                pad_y = 2.5 / scale
                rx = -ext.width / 2.0 - pad_x
                ry = label_y - ext.height / 2.0 - pad_y
                rw = ext.width + 2.0 * pad_x
                rh = ext.height + 2.0 * pad_y

                cr.set_source_rgba(1.0, 1.0, 1.0, 0.92)
                cr.rectangle(rx, ry, rw, rh)
                cr.fill_preserve()
                cr.set_source_rgba(0.10, 0.45, 0.85, 0.85)
                cr.set_line_width(0.9 / scale)
                cr.stroke()

                cr.set_source_rgba(0.05, 0.22, 0.48, 1.0)
                text_x = -ext.width / 2.0 - ext.x_bearing
                text_y = label_y - ext.height / 2.0 - ext.y_bearing
                cr.move_to(text_x, text_y)
                cr.show_text(label)
                cr.restore()
        finally:
            cr.restore()


    def _stroke_face_guide(self, cr, guide, pixels_per_inch):
        """Stroke a face-flush or centerline guide.

        Returns the label text for the guide's kind."""
        g0, g1, kind = guide
        scale = self.zoom * pixels_per_inch
        if kind == "flush":
            cr.set_source_rgb(0.0, 0.7, 0.8)
            label = "Faces flush"
        elif kind == "center":
            cr.set_source_rgb(0.7, 0.2, 0.9)
            label = "Centerline aligned"
        else:
            cr.set_source_rgb(0.95, 0.5, 0.1)
            label = "Faces abutting"
        cr.set_line_width(1.5 / scale)
        cr.set_dash([6.0 / scale, 4.0 / scale])
        cr.move_to(g0[0], g0[1])
        cr.line_to(g1[0], g1[1])
        cr.stroke()
        cr.set_dash([])
        return label


    def draw_edit_face_guide(self, cr, pixels_per_inch):
        """Face guide shown while dragging a wall or wall endpoint if not drawn by snap_indicator."""
        if getattr(self, "snap_type", "none") == "face_flush":
            return  # Already drawn by draw_snap_indicator
        guide = getattr(self, "edit_face_guide", None)
        if not guide:
            return
        cr.save()
        label = self._stroke_face_guide(cr, guide, pixels_per_inch)
        target = getattr(self, "dragging_wall", None) or getattr(
            self, "editing_wall", None)
        if target is not None:
            if getattr(self, "dragging_wall", None):
                lx = (target.start[0] + target.end[0]) / 2.0
                ly = (target.start[1] + target.end[1]) / 2.0
            else:
                handle = getattr(self, "editing_handle", "end")
                lx, ly = target.start if handle == "start" else target.end
            scale = self.zoom * pixels_per_inch
            cr.set_font_size(12 / scale)
            cr.select_font_face("Sans", 0, 0)
            cr.move_to(lx + 15 / scale, ly - 10 / scale)
            cr.show_text(label)
        cr.restore()


    def draw_snap_indicator(self, cr, pixels_per_inch):
        if getattr(self, "snap_type", "none") == "none":
            return
        hover_snap_tools = (
            "draw_walls",
            "draw_rooms",
            "add_floor_opening",
            "add_dimension",
            "add_dimension_chain",
            "add_radial_dimension",
            "add_stair",
            "add_polyline",
            "add_circle",
            "add_arc",
            "add_leader",
            "add_beam",
            "add_railing",
            "add_column",
            "draw_roof_polygon",
            "add_roof_line",
        )
        is_active = (
            (getattr(self, "drawing_wall", False) and getattr(self, "current_wall", None)) or
            (getattr(self, "editing_wall", None) and getattr(self, "editing_handle", None)) or
            getattr(self, "dragging_wall", None) or
            getattr(self, "dragging_stair", None) or
            (getattr(self, "tool_mode", None) in hover_snap_tools
             and getattr(self, "snap_pos", None) is not None)
        )
        if not is_active:
            return

        snap_x = None
        snap_y = None
        base_x = None
        base_y = None

        if getattr(self, "snap_pos", None) is not None:
            snap_x, snap_y = self.snap_pos
        elif getattr(self, "drawing_wall", False) and getattr(self, "current_wall", None):
            snap_x, snap_y = self.current_wall.end
            base_x, base_y = self.current_wall.start
        elif getattr(self, "editing_wall", None) and getattr(self, "editing_handle", None):
            wall = self.editing_wall
            snap_x, snap_y = wall.start if self.editing_handle == "start" else wall.end
            base_x, base_y = wall.end if self.editing_handle == "start" else wall.start
        elif getattr(self, "dragging_wall", None):
            wall = self.dragging_wall
            snap_x, snap_y = (wall.start[0] + wall.end[0]) / 2.0, (wall.start[1] + wall.end[1]) / 2.0
            base_x, base_y = snap_x, snap_y

        if snap_x is None or snap_y is None:
            return
        if (base_x is None or base_y is None) and self.tool_mode == "draw_rooms" \
                and self.current_room_points:
            base_x, base_y = self.current_room_points[-1]
        if base_x is None or base_y is None:
            if getattr(self, "current_wall", None):
                base_x, base_y = self.current_wall.start
            elif getattr(self, "editing_wall", None) and getattr(self, "editing_handle", None):
                base_x, base_y = self.editing_wall.end if self.editing_handle == "start" else self.editing_wall.start
            else:
                base_x, base_y = snap_x, snap_y

        cr.save()
        cr.new_path()
        scale = self.zoom * pixels_per_inch
        cr.set_line_width(2.0 / scale)
        cr.set_font_size(12 / scale)
        cr.select_font_face("Sans", 0, 0)
        if self.snap_type == "endpoint":
            cr.set_source_rgb(1, 0, 0)
            cr.arc(snap_x, snap_y, 10 / scale, 0, 2 * math.pi)
            cr.fill()
            cr.move_to(snap_x + 15 / scale, snap_y)
            cr.show_text("Endpoint")
        elif self.snap_type == "wall_corner":
            cr.set_source_rgb(0.0, 0.72, 0.45)
            half_sz = 5.0 / scale
            cr.rectangle(snap_x - half_sz, snap_y - half_sz, half_sz * 2.0, half_sz * 2.0)
            cr.fill()
            cr.move_to(snap_x + 15 / scale, snap_y)
            cr.show_text("Wall Corner")
        elif self.snap_type == "midpoint":
            cr.set_source_rgb(0, 0, 1)
            cr.arc(snap_x, snap_y, 10 / scale, 0, 2 * math.pi)
            cr.stroke()
            cr.move_to(snap_x + 15 / scale, snap_y)
            cr.show_text("Midpoint")
        elif self.snap_type == "wall_centerline":
            cr.set_source_rgb(0.7, 0.2, 0.9)
            cr.arc(snap_x, snap_y, 8 / scale, 0, 2 * math.pi)
            cr.stroke()
            cr.arc(snap_x, snap_y, 3 / scale, 0, 2 * math.pi)
            cr.fill()
            cr.move_to(snap_x + 15 / scale, snap_y)
            cr.show_text("Centerline")
        elif self.snap_type == "face_flush":
            guide = getattr(self.snap_manager, "face_flush_guide", None) or getattr(self, "edit_face_guide", None)
            if guide:
                label = self._stroke_face_guide(cr, guide, pixels_per_inch)
                if guide[2] == "flush":
                    cr.set_source_rgb(0.0, 0.7, 0.8)
                elif guide[2] == "center":
                    cr.set_source_rgb(0.7, 0.2, 0.9)
                else:
                    cr.set_source_rgb(0.95, 0.5, 0.1)
            else:
                cr.set_source_rgb(0.0, 0.7, 0.8)
                label = "Faces flush"
            cr.new_path()
            cr.arc(snap_x, snap_y, 5 / scale, 0, 2 * math.pi)
            cr.fill()
            cr.move_to(snap_x + 15 / scale, snap_y)
            cr.show_text(label)
        elif self.snap_type == "wall_edge":
            cr.set_source_rgb(0.0, 0.7, 0.8)
            cr.arc(snap_x, snap_y, 5 / scale, 0, 2 * math.pi)
            cr.fill()
            cr.move_to(snap_x + 15 / scale, snap_y)
            cr.show_text("Wall Edge")
        elif self.snap_type == "axis":
            cr.set_source_rgb(0, 1, 0)
            cr.move_to(snap_x - 20 / scale, snap_y)
            cr.line_to(snap_x + 20 / scale, snap_y)
            cr.move_to(snap_x, snap_y - 20 / scale)
            cr.line_to(snap_x, snap_y + 20 / scale)
            cr.stroke()
            cr.move_to(snap_x + 15 / scale, snap_y)
            cr.show_text("Axis")
        elif self.snap_type in ["angle", "perpendicular"]:
            cr.set_source_rgb(1, 0, 1)
            cr.move_to(base_x, base_y)
            cr.line_to(snap_x, snap_y)
            cr.stroke()
            if self.snap_type == "perpendicular":
                cr.move_to(snap_x + 15 / scale, snap_y)
                cr.show_text("Perpendicular")
            else:
                cr.move_to(snap_x + 15 / scale, snap_y)
                cr.show_text("Angle")
        elif self.snap_type == "grid":
            cr.set_source_rgb(0.5, 0.5, 0.5)
            cr.rectangle(snap_x - 10 / scale,
                         snap_y - 10 / scale,
                         20 / scale,
                         20 / scale)
            cr.stroke()
            cr.move_to(snap_x + 15 / scale, snap_y)
            cr.show_text("Grid")
        elif self.snap_type == "distance":
            cr.set_source_rgb(1, 0.5, 0)
            cr.move_to(snap_x + 15 / scale, snap_y)
            cr.show_text("Distance")
        elif self.snap_type == "tangent":
            guide = getattr(self.snap_manager, "tangent_guide", None)
            if guide:
                g0, g1 = guide[0], guide[1]
                cr.save()
                cr.set_source_rgba(0.0, 0.85, 0.9, 0.85)
                cr.set_line_width(1.2 / scale)
                cr.set_dash([5.0 / scale, 3.0 / scale])
                cr.move_to(g0[0], g0[1])
                cr.line_to(g1[0], g1[1])
                cr.stroke()
                cr.restore()
            cr.set_source_rgb(0, 1, 1)
            cr.new_path()
            cr.arc(snap_x, snap_y, 7 / scale, 0, 2 * math.pi)
            cr.fill()
            cr.move_to(snap_x + 15 / scale, snap_y)
            tlabel = "Tangent Continue" if (guide and len(guide) >= 3 and guide[2] == "tangent_continue") else "Tangent"
            cr.show_text(tlabel)
        elif self.snap_type in ("polar_track", "polar_intersect"):
            # Main rays and labels are rendered by draw_polar_tracking_guides.
            if self.snap_type == "polar_intersect":
                cr.set_source_rgb(0.0, 0.72, 0.58)
                cr.arc(snap_x, snap_y, 7 / scale, 0, 2 * math.pi)
                cr.stroke()
            else:
                cr.set_source_rgb(0.0, 0.72, 0.58)
                d = 5.5 / scale
                cr.move_to(snap_x, snap_y - d)
                cr.line_to(snap_x + d, snap_y)
                cr.line_to(snap_x, snap_y + d)
                cr.line_to(snap_x - d, snap_y)
                cr.close_path()
                cr.stroke()
        elif self.snap_type in ["alignment", "alignment_cross", "alignment_vertical", "alignment_horizontal"]:
            cr.set_source_rgb(0.3, 0.6, 1.0)
            cr.arc(snap_x, snap_y, 6 / scale, 0, 2 * math.pi)
            cr.stroke()
            cr.move_to(snap_x + 15 / scale, snap_y)
            cr.show_text("Aligned")
        cr.new_path()
        cr.restore()


    def draw_rulers(self, cr, width, height, pixels_per_inch):
        """
        Draw rulers along the top and left edges (in device coordinates). Instead of recalculating tick positions,
        we reuse the same major grid positions as for the grid lines. Major ticks occur every 96 inches (8 ft)
        in model space. These positions are converted to device coordinates using the same transformation as the grid:
            device = model * T + self.offset
        """
        cr.save()
        cr.identity_matrix()  # Work in device coordinates.

        palette = self.get_2d_palette(printing=False)
        ruler_thickness = 20  # pixels

        # Draw ruler backgrounds.
        cr.set_source_rgb(*palette.ruler_bg)
        cr.rectangle(0, 0, width, ruler_thickness)   # Top ruler.
        cr.rectangle(0, 0, ruler_thickness, height)   # Left ruler.
        cr.fill()

        # Get the visible major grid positions.
        x_positions, y_positions = self.get_major_grid_positions(
            width, height, pixels_per_inch)

        cr.set_source_rgb(*palette.ruler_fg)
        cr.set_line_width(1)

        # Draw ticks and labels on the top ruler using the same positions as
        # the major grid lines.
        for x in x_positions:
            device_x, _ = self.model_to_device(x, 0, pixels_per_inch)
            if 0 <= device_x <= width:
                tick_length = 10  # pixels.
                cr.move_to(device_x, ruler_thickness)
                cr.line_to(device_x, ruler_thickness - tick_length)
                cr.stroke()
                cr.select_font_face("Sans", 0, 0)
                cr.set_font_size(10)
                cr.move_to(device_x + 2, ruler_thickness - tick_length - 2)
                cr.show_text(format_ruler_label(x))
        # Draw ticks and labels on the left ruler using the same positions as
        # the major grid lines.
        for y in y_positions:
            _, device_y = self.model_to_device(0, y, pixels_per_inch)
            if 0 <= device_y <= height:
                tick_length = 10  # pixels.
                cr.move_to(ruler_thickness, device_y)
                cr.line_to(ruler_thickness - tick_length, device_y)
                cr.stroke()
                cr.select_font_face("Sans", 0, 0)
                cr.set_font_size(10)
                cr.move_to(2, device_y - 2)
                cr.show_text(format_ruler_label(y))
        cr.restore()


    def _compass_geometry(
            self,
            width: Optional[float] = None,
            height: Optional[float] = None) -> Tuple[float, float, float]:
        """Return ``(cx, cy, radius)`` for the canvas compass widget in device coordinates."""
        radius = 28.0
        margin_right = 20.0
        margin_top = 36.0 if getattr(self.config, "SHOW_RULERS", True) else 20.0
        w = float(width) if width is not None else float(self.get_width())
        cx = w - margin_right - radius
        cy = margin_top + radius
        return cx, cy, radius


    def _hit_test_compass(self, x: float, y: float) -> bool:
        """Return True if device point ``(x, y)`` is inside the compass rose hit target."""
        if self.get_width() <= 0:
            return False
        cx, cy, radius = self._compass_geometry()
        return math.hypot(x - cx, y - cy) <= radius + 6.0


    def draw_compass_rose(self, cr, width: float, height: float) -> None:
        """Render the interactive North arrow overlay in the top-right corner."""
        if width < 120 or height < 120:
            return
        cx, cy, radius = self._compass_geometry(width, height)
        highlight = bool(
            getattr(self, "dragging_compass", False)
            or getattr(self, "_compass_hover", False)
        )
        palette = self.get_2d_palette(printing=False)
        draw_north_arrow(
            cr,
            cx,
            cy,
            radius,
            float(getattr(self, "north_angle", 0.0)),
            show_degree_label=True,
            highlight=highlight,
            dark_mode=palette.dark_canvas,
        )

