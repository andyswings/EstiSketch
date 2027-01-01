"""Primary 2D Cairo canvas renderer orchestrating focused drawing mixins."""

from __future__ import annotations

import math
from typing import Any, Optional

import cairo
import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gtk  # noqa: E402

from ..measurement_utils import (  # noqa: E402
    format_metric,
    grid_spacings_inches,
    is_metric,
)
from . import door_window_renderer as dwr  # noqa: E402
from . import render_beams as rbeam  # noqa: E402
from . import render_columns as rcol  # noqa: E402
from . import render_fixtures as rf  # noqa: E402
from . import render_railings as rrail  # noqa: E402
from . import wall_room_renderer as wr  # noqa: E402
from .canvas_themes import CanvasPalette, resolve_canvas_palette  # noqa: E402
from .stroke_utils import (  # noqa: E402
    apply_line_style_dash,
    resolve_line_style,
    resolve_object_color,
    resolve_stroke_width,
)
from .draw_annotations import CanvasAnnotationsDrawMixin  # noqa: E402
from .draw_overlays import CanvasOverlayDrawMixin  # noqa: E402
from .draw_roofs import CanvasRoofsDrawMixin  # noqa: E402


class CanvasDrawMixin(
    CanvasOverlayDrawMixin,
    CanvasAnnotationsDrawMixin,
    CanvasRoofsDrawMixin,
):
    """Unified 2D Cairo rendering mixin combining overlays, annotations, and roofs."""

    zoom: float
    offset_x: float
    offset_y: float
    tool_mode: Optional[str]
    config: Any
    converter: Any
    handle_radius: int
    snap_type: str
    drawing_wall: bool
    drawing_circle: bool
    drawing_arc: bool
    drawing_polyline: bool
    current_wall: Any
    arc_start: Any
    arc_end: Any
    arc_preview_point: Any
    _last_mouse_pos: Any
    polylines: Any
    polyline_sets: Any
    current_polyline_start: Any
    current_polyline_preview: Any
    raw_current_end: Any
    alignment_candidate: Any
    dimension_start: Any
    dimension_end: Any
    Arc: Any

    def model_to_device(self, x, y, pixels_per_inch):
        T = self.zoom * pixels_per_inch
        device_x = T * x + self.offset_x
        device_y = T * y + self.offset_y
        return device_x, device_y


    def device_to_model(self, device_x, device_y, pixels_per_inch):
        T = self.zoom * pixels_per_inch
        model_x = (device_x - self.offset_x) / T
        model_y = (device_y - self.offset_y) / T
        return model_x, model_y


    def get_visible_model_range(self, width, height, pixels_per_inch):
        T = self.zoom * pixels_per_inch
        x_min = -self.offset_x
        x_max = width / T - self.offset_x
        y_min = -self.offset_y
        y_max = height / T - self.offset_y
        return x_min, x_max, y_min, y_max


    def get_major_grid_positions(self, width, height, pixels_per_inch):
        x_min, x_max, y_min, y_max = self.get_visible_model_range(
            width, height, pixels_per_inch)
        _, major_spacing = grid_spacings_inches()
        x_positions = []
        y_positions = []
        n_min = math.floor(x_min / major_spacing)
        n_max = math.ceil(x_max / major_spacing)
        for n in range(n_min, n_max + 1):
            x_positions.append(n * major_spacing)
        n_min_y = math.floor(y_min / major_spacing)
        n_max_y = math.ceil(y_max / major_spacing)
        for n in range(n_min_y, n_max_y + 1):
            y_positions.append(n * major_spacing)
        return x_positions, y_positions


    def inches_to_feet_inches(self, inches: float) -> str:
        """Format a length in inches in the active unit system (used for door/window labels)."""
        if is_metric():
            return format_metric(inches)
        feet = int(inches // 12)
        inch = inches % 12
        return f"{feet}'-{inch:.0f}\""


    def get_2d_palette(self, *, printing: bool = False) -> CanvasPalette:
        """Resolve the active 2D canvas palette for screen or print rendering."""
        return resolve_canvas_palette(
            getattr(self, "config", None),
            printing=printing,
            system_dark=bool(getattr(self, "_system_dark_mode", False)),
        )


    def on_draw(
            self,
            widget: Gtk.Widget,
            cr: "cairo.Context",
            width: int,
            height: int) -> None:
        """
        Render the entire canvas scene.

        Responsibilities:
        - Clear the device-background and set up the model->device transform using
          self.zoom, self.offset_x/offset_y and PIXELS_PER_INCH from self.config.
        - Draw the grid, walls, rooms, doors, windows.
        - Draw finished and in-progress polylines, plus the live rubber-band preview.
        - Draw selection indicators and wall endpoint handles for editing.
        - Draw live measurements, alignment guide, and snap indicator.
        - Restore device coordinates and draw rulers if enabled.

        Notes:
        - After the translate/scale transform, drawing is done in model units (inches).
        - Line widths, dash lengths and handle sizes are adjusted for zoom.
        - Uses configuration values: PIXELS_PER_INCH, DEFAULT_WALL_WIDTH, SHOW_RULERS, SHOW_GRID.
        Args:
            widget: the Gtk widget being drawn.
            cr: the Cairo context.
            width: device width in pixels.
            height: device height in pixels.

        Returns:
            None
        """
        # Clear background (device coordinates)
        cr.identity_matrix()
        palette = self.get_2d_palette(printing=False)
        cr.set_source_rgb(*palette.bg)
        cr.paint()

        # Save state and set up transformation for model coordinates.
        cr.save()
        pixels_per_inch = getattr(self.config, "PIXELS_PER_INCH", 2.0)
        # Scale factor for zooming.
        zoom_transform = self.zoom * pixels_per_inch
        # Transformation: device = model * zoom_transform + self.offset
        cr.translate(self.offset_x, self.offset_y)
        cr.scale(zoom_transform, zoom_transform)

        self.draw_scene(cr, zoom_transform, pixels_per_inch)

        cr.restore()  # Return to device coordinates.

        # Draw rulers in device coordinates.
        if getattr(self.config, "SHOW_RULERS", True):
            self.draw_rulers(cr, width, height, pixels_per_inch)

        # Draw interactive compass rose overlay in device coordinates.
        self.draw_compass_rose(cr, width, height)

        demo_overlay = getattr(self, "_demo_overlay_draw", None)
        if callable(demo_overlay):
            cr.save()
            try:
                demo_overlay(cr, width, height)
            finally:
                cr.restore()


    def draw_scene(self, cr, zoom_transform, pixels_per_inch, printing=False):
        """
        Draw the drawing content in model coordinates (cr must already be
        transformed). With printing=True only committed content is drawn:
        no grid, previews, selection handles, snap guides or other editing
        overlays.
        """
        # Get visible layer IDs for filtering - objects with no layer_id are
        # always visible
        visible_layer_ids = self.get_visible_layer_ids() if hasattr(
            self, 'get_visible_layer_ids') else set()

        # Blueprint underlays are painted first so everything draws over them
        self.draw_blueprints(cr)

        # Draw grid, walls, rooms, etc. in model coordinates.
        if not printing:
            self.draw_grid(cr)
            self.draw_ghost_level(cr, zoom_transform, pixels_per_inch)

        # Draw rooms first (under walls)
        wr.draw_rooms(self, cr, zoom_transform, printing=printing)

        # Draw manual floor openings and cutouts
        wr.draw_floor_openings(self, cr, zoom_transform, printing=printing)

        # Draw fixtures, cabinetry, countertops, and appliances (masks floor patterns)
        rf.draw_fixtures(self, cr, zoom_transform, printing=printing)
        self._draw_custom_assets(cr)

        # Draw footers (before walls to appear underneath)
        wr.draw_footers(self, cr)

        # Draw walls on top of rooms
        wr.draw_walls(self, cr, printing=printing)

        # Draw doors
        dwr.draw_doors(self, cr, pixels_per_inch)

        # Draw windows
        dwr.draw_windows(self, cr, pixels_per_inch)

        # Draw columns / posts
        rcol.draw_columns(self, cr, zoom_transform, pixels_per_inch, printing=printing)

        # Draw overhead structural / decorative beams
        rbeam.draw_beams(self, cr, zoom_transform, pixels_per_inch, printing=printing)

        # Draw standalone railings / guardrails
        rrail.draw_railings(self, cr, zoom_transform, pixels_per_inch, printing=printing)

        # Door/window placement ghost (translucent preview of the click result)
        ghost = None if printing else getattr(self, "opening_ghost", None)
        if ghost is not None:
            kind, item = ghost
            if kind == "door":
                dwr.draw_doors(self, cr, pixels_per_inch, items=[item], opacity_override=0.4)
            else:
                dwr.draw_windows(self, cr, pixels_per_inch, items=[item], opacity_override=0.4)

        # Draw on-canvas / print room tags (name, number, net area, perimeter)
        wr.draw_room_tags(self, cr, zoom_transform, printing=printing)

        # Draw texts
        self.draw_texts(cr)

        # Draw dimensions
        self.draw_dimensions(cr)

        # Draw dimension chains
        self.draw_dimension_chains(cr)

        # Draw leader callouts
        self.draw_leader_callouts(cr)

        # Draw roofs
        self.draw_roofs(cr)

        # Draw stairs
        self.draw_stairs(cr)

        # Draw stairs
        # Note: Stairs are also handled in canvas_area.py loop, but that logic seems to be partial.
        # Actually canvas_area.py overrides on_draw entirely? 
        # No, canvas_area.py sets set_draw_func(self.on_draw) which points to THIS method
        # if DrawMixin is inherited.
        
        # We need to iterate self.stairs and draw them.
        # However, canvas_area logic in recent edit loop handles generic object iteration?
        # Let's check...
        # The previous edit to canvas_area.py was mostly imports and list initialization. 
        # Unlike Walls/Rooms which have dedicated modules (wr.draw_walls), 
        # Stairs uses mixin method _draw_stair directly on self.
        
        # Let's add explicit stair drawing here to be safe and consistent.
        # We need to handle layer visibility and order.
        
        # Correct approach:
        # Since on_draw orchestrates everything, we should call the rendering logic here.
        # But wait, self.stairs is on 'self' (CanvasArea).
        
        for stair in getattr(self, 'stairs', []):
            # Check visibility
            if not self.is_object_on_visible_layer(stair):
                continue
                
            # Render
            if hasattr(self, '_draw_stair'):
                self._draw_stair(cr, stair, zoom_transform)
                
        # Draw Circles
        for circle in self.circles:
            if not self.is_object_on_visible_layer(circle):
                continue
            self._draw_circle(cr, circle)

        # Draw Arcs
        for arc in self.arcs:
            if not self.is_object_on_visible_layer(arc):
                continue
            self._draw_arc(cr, arc)
        
        # Draw finished polylines
        palette = self.get_2d_palette(printing=printing)
        cr.save()
        for poly_list in self.polyline_sets:
            for pl in poly_list:
                # Skip if polyline is on hidden layer
                if not self.is_object_on_visible_layer(pl):
                    continue

                opacity = 1.0
                if hasattr(self, 'get_object_opacity'):
                    opacity = self.get_object_opacity(pl)

                color = resolve_object_color(
                    self, pl, getattr(pl, 'color', (0.0, 0.0, 0.0)), palette=palette
                )
                cr.set_source_rgba(color[0], color[1], color[2], opacity)
                cr.set_line_width(
                    resolve_stroke_width(
                        self, "drafting", pixels_per_inch, zoom_transform, obj=pl
                    )
                )
                apply_line_style_dash(
                    cr, resolve_line_style(self, pl, getattr(pl, 'style', 'solid')), self.zoom
                )
                cr.move_to(pl.start[0], pl.start[1])
                cr.line_to(pl.end[0], pl.end[1])
                cr.stroke()
        cr.set_dash([])
        cr.restore()

        if printing:
            return

        # Draw temporary stair preview
        if getattr(self, 'tool_mode', None) == "add_stair" and getattr(self, 'temp_object', None):
             if hasattr(self, '_draw_stair') and hasattr(self.temp_object, 'stair_type'):
                  self._draw_stair(cr, self.temp_object, zoom_transform)

        # Draw text preview
        if self.tool_mode == "add_text" and hasattr(
                self, "current_text_preview"):
            x, y, w, h = self.current_text_preview
            cr.set_source_rgba(0, 0, 1, 0.3)
            cr.rectangle(x, y, w, h)
            cr.fill()
            cr.set_source_rgb(0, 0, 1)
            cr.rectangle(x, y, w, h)
            cr.set_line_width(1.0 / zoom_transform)
            cr.stroke()

        # Circle Preview
        if self.tool_mode == "add_circle" and self.drawing_circle and self.circle_center and self.circle_radius_preview is not None:
            temp_circle = self.Circle(
                center=self.circle_center,
                radius=self.circle_radius_preview
            )
            self._draw_circle(cr, temp_circle, is_preview=True)

        # Arc Preview
        if self.tool_mode == "add_arc" and self.drawing_arc:
            if self.arc_start and self.arc_end and self.arc_preview_point:
                 # 3-Point Arc Preview
                 geom = self.get_circle_from_3_points(self.arc_start, self.arc_end, self.arc_preview_point)
                 if geom:
                    (cx, cy), radius = geom
                    start_angle = self.get_angle_at_point((cx, cy), self.arc_start)
                    # For arc end, we need to know the *current* mouse pos angle
                    # Wait, 3-point arc is defined by start, end, and point-on-curve
                    # The angle range goes from start -> point-on-curve -> end OR start -> end?
                    # Standard 3-point arc: Arc passes through Start, Middle(Mouse), End? 
                    # User clicks Start, clicks End, then drags "bulge" point.
                    # So arc goes Start -> Mouse -> End.
                    
                    # Angles
                    angle_start = self.get_angle_at_point((cx, cy), self.arc_start)
                    angle_mid = self.get_angle_at_point((cx, cy), self.arc_preview_point)
                    angle_end = self.get_angle_at_point((cx, cy), self.arc_end)
                    
                    # We need to determine if we draw clockwise or counter-clockwise
                    # Arc is drawn from angle1 to angle2
                    # cairo.arc(xc, yc, radius, angle1, angle2) draws clockwise
                    # We need to normalize angles
                    
                    # Logic: Draw from start to end, checking if mid is between them in CW direction
                    
                    temp_arc = self.Arc(
                        center=(cx, cy),
                        radius=radius,
                        start_angle=angle_start,
                        end_angle=angle_end
                    )
                    
                    # Determine direction: Cairo arc is CW. arc_negative is CCW.
                    # Let's normalize angles to 0-2PI relative to start
                    # a_start = 0
                    # a_mid = (angle_mid - angle_start) % 2PI
                    # a_end = (angle_end - angle_start) % 2PI
                    # If a_mid < a_end, then CW path is Start -> Mid -> End.
                    
                    a_mid_rel = (angle_mid - angle_start) % (2 * math.pi)
                    a_end_rel = (angle_end - angle_start) % (2 * math.pi)
                    
                    cr.save()
                    pixels_per_inch = getattr(self.config, "PIXELS_PER_INCH", 2.0)
                    cr.set_source_rgba(0, 0, 1, 0.5)
                    cr.set_line_width(1.0 / (self.zoom * pixels_per_inch))
                    
                    if a_mid_rel < a_end_rel:
                         # CW
                         cr.arc(cx, cy, radius, angle_start, angle_end)
                    else:
                         # CCW (Use arc_negative)
                         cr.arc_negative(cx, cy, radius, angle_start, angle_end)
                         
                    cr.stroke()
                    cr.restore()
            elif self.arc_start and hasattr(self, '_last_mouse_pos'):
                 # Preview line from Start to Mouse (waiting for End click)
                 arc_s: Any = self.arc_start
                 last_pos: Any = self._last_mouse_pos
                 cr.save()
                 cr.set_source_rgb(0.5, 0.5, 0.5)
                 cr.set_line_width(1.0 / (self.zoom * getattr(self.config, "PIXELS_PER_INCH", 2.0)))
                 cr.set_dash([4.0, 4.0])
                 cr.move_to(arc_s[0], arc_s[1])
                 cr.line_to(last_pos[0], last_pos[1])
                 cr.stroke()
                 cr.restore()

        # Draw in-progress (fixed) segments
        if self.polylines:
            cr.save()
            cr.set_line_width(1.0 / self.zoom)
            polylines_list: Any = self.polylines
            for pl in polylines_list:
                opacity = 1.0
                if hasattr(self, 'get_object_opacity'):
                    opacity = self.get_object_opacity(pl)

                # Use polyline color if available, default to black
                color = resolve_object_color(
                    self, pl, getattr(pl, 'color', (0.0, 0.0, 0.0)), palette=palette
                )
                cr.set_source_rgba(color[0], color[1], color[2], opacity)

                if pl.style == "dashed":
                    cr.set_dash([4 / self.zoom, 4 / self.zoom])
                else:
                    cr.set_dash([])
                cr.move_to(pl.start[0], pl.start[1])
                cr.line_to(pl.end[0], pl.end[1])
                cr.stroke()
            cr.restore()

        # Draw the live “rubber-band” segment
        if self.tool_mode == "add_polyline" and self.drawing_polyline and self.current_polyline_preview:
            cr.save()
            cr.set_source_rgb(*palette.ink)
            cr.set_line_width(1.0 / self.zoom)

            default = getattr(self.config, "POLYLINE_TYPE", "solid")
            if default == "dashed":
                cr.set_dash([4 / self.zoom, 4 / self.zoom])
            else:
                cr.set_dash([])

            polylines_list = self.polylines
            preview_pt: Any = self.current_polyline_preview
            last_pt = self.current_polyline_start or polylines_list[-1].end
            cr.move_to(last_pt[0], last_pt[1])
            cr.line_to(
                preview_pt[0],
                preview_pt[1])
            cr.stroke()
            cr.restore()

        # Draw live selection rectangle if box selecting is active.
        if self.tool_mode in ("pointer", "design_roof") and self.box_selecting:
            cr.save()
            # Set a dashed line style.
            pixels_per_inch = getattr(self.config, "PIXELS_PER_INCH", 2.0)
            zoom_transform = self.zoom * pixels_per_inch
            dash_length = 4 / zoom_transform  # adjust dash length based on zoom
            cr.set_dash([dash_length, dash_length])
            # Set thin line width for box selection rectangle (1 pixel in model
            # space)
            cr.set_line_width(1.0 / zoom_transform)
            cr.set_source_rgba(0, 0, 1, 0.6)  # blue with 60% opacity

            # Compute the rectangle bounds using the model coordinates for
            # box_select_start and box_select_end.
            x1 = min(self.box_select_start[0], self.box_select_end[0])
            y1 = min(self.box_select_start[1], self.box_select_end[1])
            x2 = max(self.box_select_start[0], self.box_select_end[0])
            y2 = max(self.box_select_start[1], self.box_select_end[1])
            width = x2 - x1
            height = y2 - y1

            # Draw the dashed rectangle.
            cr.rectangle(x1, y1, width, height)
            cr.stroke()
            cr.restore()

        # Draw selection indicators.
        if hasattr(self, "selected_items"):
            cr.save()

            handle_radius = (self.handle_radius - 7) / \
                (self.zoom * pixels_per_inch)

            # We’re still in model coordinates here.
            for item in self.selected_items:
                if item["type"] == "wall":
                    # print("Wall selected")
                    wall = item["object"]
                    in_group = hasattr(self, "is_object_in_group") and self.is_object_in_group(wall)

                    if not in_group:
                        for pt, pt_name in [
                                (wall.start, "start"), (wall.end, "end")]:
                            cr.set_source_rgba(1, 1, 0, 1.0)  # Yellow handles
                            cr.arc(pt[0], pt[1], handle_radius, 0, 2 * 3.14159)
                            cr.fill()
                            # Draw a border
                            cr.set_source_rgba(0, 0, 0, 1.0)
                            cr.arc(pt[0], pt[1], handle_radius, 0, 2 * 3.14159)
                            cr.set_line_width(1.0 / self.zoom)
                            cr.stroke()

                        # Draw arc midpoint handle for curved walls
                        if wall.is_curved and wall.arc_center and wall.arc_radius:
                            cx, cy = wall.arc_center
                            radius = wall.arc_radius
                            start_angle = math.atan2(wall.start[1] - cy, wall.start[0] - cx)
                            end_angle = math.atan2(wall.end[1] - cy, wall.end[0] - cx)

                            # Calculate midpoint angle (accounting for arc direction)
                            angle_diff = end_angle - start_angle
                            while angle_diff > math.pi:
                                angle_diff -= 2 * math.pi
                            while angle_diff < -math.pi:
                                angle_diff += 2 * math.pi

                            mid_angle = start_angle + angle_diff / 2

                            # Arc midpoint position
                            arc_mid_x = cx + radius * math.cos(mid_angle)
                            arc_mid_y = cy + radius * math.sin(mid_angle)

                            # Draw cyan/teal handle for arc midpoint
                            cr.set_source_rgba(0, 0.8, 0.8, 1.0)  # Cyan handle
                            cr.arc(arc_mid_x, arc_mid_y, handle_radius, 0, 2 * 3.14159)
                            cr.fill()
                            # Draw a border
                            cr.set_source_rgba(0, 0, 0, 1.0)
                            cr.arc(arc_mid_x, arc_mid_y, handle_radius, 0, 2 * 3.14159)
                            cr.set_line_width(1.0 / self.zoom)
                            cr.stroke()

                    # Set a red color with some opacity.
                    cr.set_source_rgba(1, 0, 0, 1.0)  # Opaque red.
                    # Set line width same as wall width for selection
                    # indicator.
                    cr.set_line_width(wall.width / self.zoom)
                    # Draw the wall from start to end.
                    if wall.is_curved and wall.arc_center and wall.arc_radius:
                        cx, cy = wall.arc_center
                        radius = wall.arc_radius
                        start_angle = math.atan2(wall.start[1] - cy, wall.start[0] - cx)
                        end_angle = math.atan2(wall.end[1] - cy, wall.end[0] - cx)
                        
                        # Use same arc direction logic as renderer
                        angle_diff = end_angle - start_angle
                        while angle_diff > math.pi:
                            angle_diff -= 2 * math.pi
                        while angle_diff < -math.pi:
                            angle_diff += 2 * math.pi
                        
                        if angle_diff < 0:
                            cr.arc_negative(cx, cy, radius, start_angle, end_angle)
                        else:
                            cr.arc(cx, cy, radius, start_angle, end_angle)
                    else:
                        cr.move_to(wall.start[0], wall.start[1])
                        cr.line_to(wall.end[0], wall.end[1])
                    cr.stroke()
                elif item["type"] == "vertex":
                    room, idx = item["object"]
                    pts = getattr(room, "points", []) if room else []
                    if pts and 0 <= idx < len(pts):
                        cr.set_source_rgba(1, 0, 0, 0.7)
                        cr.set_line_width(1.5 / self.zoom)
                        cr.move_to(pts[0][0], pts[0][1])
                        for p in pts[1:]:
                            cr.line_to(p[0], p[1])
                        cr.close_path()
                        cr.stroke()

                        for v_idx, v_pt in enumerate(pts):
                            if v_idx == idx:
                                continue
                            cr.set_source_rgba(1, 1, 0, 1.0)
                            cr.arc(v_pt[0], v_pt[1], handle_radius, 0, 2 * 3.14159)
                            cr.fill()
                            cr.set_source_rgba(0, 0, 0, 1.0)
                            cr.arc(v_pt[0], v_pt[1], handle_radius, 0, 2 * 3.14159)
                            cr.set_line_width(1.0 / self.zoom)
                            cr.stroke()

                        pt = pts[idx]
                        cr.set_source_rgba(1.0, 0.2, 0.1, 1.0)
                        cr.arc(pt[0], pt[1], handle_radius * 1.2, 0, 2 * 3.14159)
                        cr.fill()
                        cr.set_source_rgba(0, 0, 0, 1.0)
                        cr.arc(pt[0], pt[1], handle_radius * 1.2, 0, 2 * 3.14159)
                        cr.set_line_width(1.0 / self.zoom)
                        cr.stroke()
                elif item["type"] == "door":
                    # print("Door selected")
                    wall, door, ratio = item["object"]

                    if wall is None:
                        continue

                    # Import arc-aware helpers
                    from .door_window_renderer import get_point_on_wall, get_wall_direction
                    
                    # Calculate door position (arc-aware)
                    H = get_point_on_wall(wall, ratio)
                    
                    # Calculate wall direction (tangent-aware for curved walls)
                    d = get_wall_direction(wall, ratio)
                    dx = d[0]
                    dy = d[1]
                    length = math.hypot(dx, dy)
                    if length == 0:
                        continue
                    d = (dx / length, dy / length)
                    p = (-d[1], d[0])
                    w = door.width
                    t = self.config.DEFAULT_WALL_WIDTH
                    H_start = (H[0] - (w / 2) * d[0], H[1] - (w / 2) * d[1])
                    H_end = (H[0] + (w / 2) * d[0], H[1] + (w / 2) * d[1])
                    P1 = (H_start[0] - (t / 2) * p[0],
                          H_start[1] - (t / 2) * p[1])
                    P2 = (H_start[0] + (t / 2) * p[0],
                          H_start[1] + (t / 2) * p[1])
                    P3 = (H_end[0] + (t / 2) * p[0], H_end[1] + (t / 2) * p[1])
                    P4 = (H_end[0] - (t / 2) * p[0], H_end[1] - (t / 2) * p[1])
                    cr.set_source_rgba(1, 0, 0, 1.0)  # red outline
                    cr.set_line_width(
                        (self.config.DEFAULT_WALL_WIDTH) / self.zoom)
                    cr.move_to(*P1)
                    cr.line_to(*P2)
                    cr.line_to(*P3)
                    cr.line_to(*P4)
                    cr.close_path()
                    cr.stroke()

                elif item["type"] == "window":
                    # print("Window selected")
                    wall, window, ratio = item["object"]

                    if wall is None:
                        continue

                    # Import arc-aware helpers
                    from .door_window_renderer import get_point_on_wall, get_wall_direction
                    
                    # Calculate window position (arc-aware)
                    H = get_point_on_wall(wall, ratio)
                    
                    # Calculate wall direction (tangent-aware for curved walls)
                    d = get_wall_direction(wall, ratio)
                    dx = d[0]
                    dy = d[1]
                    length = math.hypot(dx, dy)
                    if length == 0:
                        continue
                    d = (dx / length, dy / length)
                    p = (-d[1], d[0])
                    w = window.width
                    t = self.config.DEFAULT_WALL_WIDTH
                    H_start = (H[0] - (w / 2) * d[0], H[1] - (w / 2) * d[1])
                    H_end = (H[0] + (w / 2) * d[0], H[1] + (w / 2) * d[1])
                    P1 = (H_start[0] - (t / 2) * p[0],
                          H_start[1] - (t / 2) * p[1])
                    P2 = (H_start[0] + (t / 2) * p[0],
                          H_start[1] + (t / 2) * p[1])
                    P3 = (H_end[0] + (t / 2) * p[0], H_end[1] + (t / 2) * p[1])
                    P4 = (H_end[0] - (t / 2) * p[0], H_end[1] - (t / 2) * p[1])
                    cr.set_source_rgba(1, 0, 0, 1.0)
                    cr.set_line_width(
                        (self.config.DEFAULT_WALL_WIDTH) / self.zoom)
                    cr.move_to(*P1)
                    cr.line_to(*P2)
                    cr.line_to(*P3)
                    cr.line_to(*P4)
                    cr.close_path()
                    cr.stroke()

                elif item["type"] == "polyline":
                    pl = item["object"]
                    in_group = hasattr(self, "is_object_in_group") and self.is_object_in_group(pl)

                    if not in_group:
                        # Draw endpoint handles (yellow circles like walls)
                        for pt in [pl.start, pl.end]:
                            cr.set_source_rgba(1, 1, 0, 1.0)  # Yellow handles
                            cr.arc(pt[0], pt[1], handle_radius, 0, 2 * 3.14159)
                            cr.fill()
                            # Draw a border
                            cr.set_source_rgba(0, 0, 0, 1.0)
                            cr.arc(pt[0], pt[1], handle_radius, 0, 2 * 3.14159)
                            cr.set_line_width(1.0 / self.zoom)
                            cr.stroke()

                    # Draw selection highlight
                    cr.set_source_rgba(1, 0, 0, 1.0)               # solid red
                    cr.set_line_width(1.0 / self.zoom)
                    # optional: preserve dash style
                    if pl.style == "dashed":
                        cr.set_dash([4 / self.zoom, 4 / self.zoom])
                    else:
                        cr.set_dash([])
                    cr.move_to(pl.start[0], pl.start[1])
                    cr.line_to(pl.end[0], pl.end[1])
                    cr.stroke()

                elif item["type"] in ("roof_line", "roof_line_handle"):
                    rline = item["object"][0] if item["type"] == "roof_line_handle" else item["object"]
                    # Draw glowing halo / selection stroke
                    cr.set_source_rgba(0.0, 0.8, 1.0, 0.7)  # Bright cyan selection halo
                    cr.set_line_width(6.0 / self.zoom)
                    cr.set_dash([])
                    cr.move_to(rline.start[0], rline.start[1])
                    cr.line_to(rline.end[0], rline.end[1])
                    cr.stroke()

                    # Draw inner line
                    cr.set_source_rgba(1.0, 1.0, 1.0, 0.9)  # White core
                    cr.set_line_width(2.0 / self.zoom)
                    cr.move_to(rline.start[0], rline.start[1])
                    cr.line_to(rline.end[0], rline.end[1])
                    cr.stroke()

                    # Draw endpoint handles (yellow with black outline)
                    roof_obj = item.get("roof")
                    has_in_group_fn = hasattr(self, "is_object_in_group")
                    in_group = all((
                        roof_obj is not None,
                        has_in_group_fn,
                        bool(has_in_group_fn and self.is_object_in_group(roof_obj)),
                    ))
                    if not in_group:
                        for pt in [rline.start, rline.end]:
                            cr.set_source_rgba(1.0, 1.0, 0.0, 1.0)  # Yellow handle
                            cr.arc(pt[0], pt[1], handle_radius, 0, 2 * 3.14159)
                            cr.fill()
                            cr.set_source_rgba(0.0, 0.0, 0.0, 1.0)
                            cr.arc(pt[0], pt[1], handle_radius, 0, 2 * 3.14159)
                            cr.set_line_width(1.0 / self.zoom)
                            cr.stroke()

                elif item["type"] in ("roof", "roof_edge", "roof_vertex"):
                    if item["type"] == "roof":
                        roof = item["object"]
                        sel_edge_idx = None
                        sel_vert_idx = None
                    elif item["type"] == "roof_edge":
                        roof, sel_edge_idx = item["object"]
                        sel_vert_idx = None
                    else:
                        roof, sel_vert_idx = item["object"]
                        sel_edge_idx = None

                    if roof.outline_points:
                        cr.set_source_rgba(0.0, 0.7, 1.0, 0.6)  # Cyan highlight
                        cr.set_line_width(3.0 / self.zoom)
                        cr.set_dash([6.0 / self.zoom, 3.0 / self.zoom])
                        p0 = roof.outline_points[0]
                        cr.move_to(p0[0], p0[1])
                        for p in roof.outline_points[1:]:
                            cr.line_to(p[0], p[1])
                        cr.close_path()
                        cr.stroke()
                        cr.set_dash([])

                    # Highlight roof lines
                    lines = getattr(roof, 'solved_lines', []) or getattr(roof, 'manual_lines', [])
                    for rl in lines:
                        cr.set_source_rgba(0.0, 0.7, 1.0, 0.35)
                        cr.set_line_width(3.5 / self.zoom)
                        cr.set_dash([])
                        cr.move_to(rl.start[0], rl.start[1])
                        cr.line_to(rl.end[0], rl.end[1])
                        cr.stroke()

                    # Polygon roof direct-editing overlays (bearing edges + vertex handles)
                    if (
                        getattr(roof, "is_polygon_roof", False)
                        and not getattr(self, "printing", False)
                    ):
                        fp = roof.footprint_points
                        n_fp = len(fp)
                        edge_colors = {
                            "eave": (0.0, 0.78, 0.25, 0.95),     # Green
                            "gable": (0.95, 0.52, 0.0, 0.95),    # Orange
                            "tie_in": (0.90, 0.12, 0.48, 0.95),  # Pink / Magenta
                        }
                        for e_idx in range(n_fp):
                            pa = fp[e_idx]
                            pb = fp[(e_idx + 1) % n_fp]
                            etype = (
                                roof.edges[e_idx].edge_type
                                if e_idx < len(roof.edges)
                                else "eave"
                            )
                            if sel_edge_idx == e_idx:
                                cr.set_source_rgba(0.0, 0.85, 1.0, 0.85)
                                cr.set_line_width(8.0 / self.zoom)
                                cr.move_to(pa[0], pa[1])
                                cr.line_to(pb[0], pb[1])
                                cr.stroke()
                            rc, gc, bc, ac = edge_colors.get(etype, (0.5, 0.5, 0.5, 0.9))
                            cr.set_source_rgba(rc, gc, bc, ac)
                            cr.set_line_width(4.0 / self.zoom)
                            cr.move_to(pa[0], pa[1])
                            cr.line_to(pb[0], pb[1])
                            cr.stroke()

                            if sel_edge_idx == e_idx:
                                mx = 0.5 * (pa[0] + pb[0])
                                my = 0.5 * (pa[1] + pb[1])
                                lbl = etype.replace("_", "-").title()
                                cr.select_font_face("Sans", 0, 1)
                                cr.set_font_size(11.0 / self.zoom)
                                ext = cr.text_extents(lbl)
                                pad = 4.0 / self.zoom
                                cr.set_source_rgba(0.08, 0.12, 0.18, 0.88)
                                cr.rectangle(
                                    mx - ext.width / 2 - pad,
                                    my - ext.height / 2 - pad,
                                    ext.width + 2 * pad,
                                    ext.height + 2 * pad,
                                )
                                cr.fill()
                                cr.set_source_rgba(1.0, 1.0, 1.0, 1.0)
                                cr.move_to(mx - ext.width / 2, my + ext.height / 2)
                                cr.show_text(lbl)

                        has_in_group_fn = hasattr(self, "is_object_in_group")
                        in_group = bool(has_in_group_fn and self.is_object_in_group(roof))
                        if not in_group:
                            for v_idx, pt in enumerate(fp):
                                r_h = handle_radius * (1.25 if sel_vert_idx == v_idx else 1.0)
                                if sel_vert_idx == v_idx:
                                    cr.set_source_rgba(0.0, 0.85, 1.0, 1.0)
                                else:
                                    cr.set_source_rgba(1.0, 1.0, 0.0, 1.0)
                                cr.arc(pt[0], pt[1], r_h, 0, 2 * 3.14159)
                                cr.fill()
                                cr.set_source_rgba(0.0, 0.0, 0.0, 1.0)
                                cr.arc(pt[0], pt[1], r_h, 0, 2 * 3.14159)
                                cr.set_line_width(1.2 / self.zoom)
                                cr.stroke()

                elif item["type"] == "room":
                    room = item["object"]
                    if room and hasattr(room, "points") and room.points:
                        # Fill highlight
                        cr.set_source_rgba(1, 0, 0, 0.15)
                        p0 = room.points[0]
                        cr.move_to(p0[0], p0[1])
                        for p in room.points[1:]:
                            cr.line_to(p[0], p[1])
                        cr.close_path()
                        cr.fill_preserve()

                        # Outline highlight
                        cr.set_source_rgba(1, 0, 0, 0.8)
                        cr.set_line_width(2.0 / self.zoom)
                        cr.stroke()

                        # Vertex handles (suppressed when room belongs to a group)
                        if not (hasattr(self, "is_object_in_group") and self.is_object_in_group(room)):
                            for pt in room.points:
                                cr.set_source_rgba(1, 1, 0, 1.0)  # Yellow handles
                                cr.arc(pt[0], pt[1], handle_radius, 0, 2 * 3.14159)
                                cr.fill()
                                cr.set_source_rgba(0, 0, 0, 1.0)
                                cr.arc(pt[0], pt[1], handle_radius, 0, 2 * 3.14159)
                                cr.set_line_width(1.0 / self.zoom)
                                cr.stroke()

                elif item["type"] == "floor_opening":
                    opening = item["object"]
                    if opening and getattr(opening, "points", None):
                        cr.set_source_rgba(0.95, 0.35, 0.1, 0.18)
                        p0 = opening.points[0]
                        cr.move_to(p0[0], p0[1])
                        for p in opening.points[1:]:
                            cr.line_to(p[0], p[1])
                        cr.close_path()
                        cr.fill_preserve()

                        cr.set_source_rgba(0.95, 0.25, 0.05, 0.9)
                        cr.set_line_width(2.0 / self.zoom)
                        cr.stroke()

                        if not (hasattr(self, "is_object_in_group") and self.is_object_in_group(opening)):
                            for pt in opening.points:
                                cr.set_source_rgba(1, 1, 0, 1.0)
                                cr.arc(pt[0], pt[1], handle_radius, 0, 2 * 3.14159)
                                cr.fill()
                                cr.set_source_rgba(0, 0, 0, 1.0)
                                cr.arc(pt[0], pt[1], handle_radius, 0, 2 * 3.14159)
                                cr.set_line_width(1.0 / self.zoom)
                                cr.stroke()

                elif item["type"] == "opening_vertex":
                    opening, idx = item["object"]
                    if opening and 0 <= idx < len(getattr(opening, "points", [])):
                        pt = opening.points[idx]
                        cr.set_source_rgba(0.95, 0.25, 0.05, 0.85)
                        cr.set_line_width(1.5 / self.zoom)
                        p0 = opening.points[0]
                        cr.move_to(p0[0], p0[1])
                        for p in opening.points[1:]:
                            cr.line_to(p[0], p[1])
                        cr.close_path()
                        cr.stroke()

                        cr.set_source_rgba(1.0, 0.3, 0.05, 1.0)
                        cr.arc(pt[0], pt[1], handle_radius * 1.2, 0, 2 * 3.14159)
                        cr.fill()
                        cr.set_source_rgba(0, 0, 0, 1.0)
                        cr.arc(pt[0], pt[1], handle_radius * 1.2, 0, 2 * 3.14159)
                        cr.set_line_width(1.0 / self.zoom)
                        cr.stroke()

                elif item["type"] == "fixture":
                    fix = item["object"]
                    if fix and hasattr(fix, "world_corners"):
                        corners = fix.world_corners(include_overhang=True)
                        cr.set_source_rgba(0.10, 0.55, 0.78, 0.22)
                        cr.move_to(corners[0][0], corners[0][1])
                        for p in corners[1:]:
                            cr.line_to(p[0], p[1])
                        cr.close_path()
                        cr.fill_preserve()

                        cr.set_source_rgba(0.05, 0.45, 0.75, 0.95)
                        cr.set_line_width(2.0 / self.zoom)
                        cr.stroke()

                        # Rotation handle in front (+Y local) when single unlocked ungrouped fixture is selected
                        in_group = hasattr(self, "is_object_in_group") and self.is_object_in_group(fix)
                        if all((
                            len(self.selected_items) == 1,
                            not in_group,
                            not self.is_object_on_locked_layer(fix),
                        )):
                            front_mid = (
                                (corners[2][0] + corners[3][0]) / 2.0,
                                (corners[2][1] + corners[3][1]) / 2.0,
                            )
                            rad = math.radians(fix.rotation)
                            hx = front_mid[0] - math.sin(rad) * (12.0 / self.zoom)
                            hy = front_mid[1] + math.cos(rad) * (12.0 / self.zoom)
                            cr.set_source_rgba(0.05, 0.45, 0.75, 0.9)
                            cr.set_line_width(1.5 / self.zoom)
                            cr.move_to(front_mid[0], front_mid[1])
                            cr.line_to(hx, hy)
                            cr.stroke()
                            cr.set_source_rgba(0.2, 0.75, 0.95, 1.0)
                            cr.arc(hx, hy, handle_radius * 1.05, 0, 2 * math.pi)
                            cr.fill_preserve()
                            cr.set_source_rgba(0, 0, 0, 1.0)
                            cr.set_line_width(1.0 / self.zoom)
                            cr.stroke()

                elif item["type"] == "column":
                    rcol.draw_column_selection_overlay(
                        self, cr, item["object"], zoom_transform
                    )
                elif item["type"] == "beam":
                    rbeam.draw_beam_selection_overlay(
                        self, cr, item["object"], zoom_transform
                    )
                elif item["type"] == "railing":
                    rrail.draw_railing_selection_overlay(
                        self, cr, item["object"], zoom_transform
                    )
            cr.restore()

        self.draw_group_overlays(cr, pixels_per_inch)
        if getattr(self.config, "SHOW_MEASUREMENT_HINTS", True):
            self.draw_live_measurements(cr, pixels_per_inch)
            self.draw_wall_hover_measurements(cr, pixels_per_inch)
        self.draw_alignment_guide(cr, pixels_per_inch)
        self.draw_polar_tracking_guides(cr, pixels_per_inch)
        self.draw_smart_guides(cr, pixels_per_inch)
        self.draw_parametric_constraints(cr, pixels_per_inch)
        self.draw_inline_measurement_hud(cr, pixels_per_inch)
        self.draw_snap_indicator(cr, pixels_per_inch)
        self.draw_edit_face_guide(cr, pixels_per_inch)
        self.draw_blueprint_overlays(cr)

