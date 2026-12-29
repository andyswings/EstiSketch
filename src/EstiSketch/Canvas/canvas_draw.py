import math
import cairo
from typing import Any, Optional, Tuple, List, Dict, Union
from gi.repository import Gtk, Pango, PangoCairo
from . import door_window_renderer as dwr
from . import wall_room_renderer as wr
from . import render_fixtures as rf
from . import render_beams as rbeam
from . import render_railings as rrail
from . import render_columns as rcol
from ..geometry.annotations import (
    format_dimension_label,
    normalize_dimension_type,
    radial_dimension_geometry,
)
from .label_utils import upright_angle
from .compass import draw_north_arrow
from .canvas_themes import CanvasPalette, resolve_canvas_palette
from .stroke_utils import (
    apply_line_style_dash,
    resolve_line_style,
    resolve_object_color,
    resolve_stroke_width,
)
from ..measurement_utils import (
    format_length_compact,
    format_metric,
    format_pitch,
    format_ruler_label,
    is_metric,
)


class CanvasDrawMixin:
    # State attributes mixed in from CanvasArea / CanvasEvents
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
    # Helper: convert a model coordinate (in inches) to device coordinates.
    def model_to_device(self, x, y, pixels_per_inch):
        T = self.zoom * pixels_per_inch
        device_x = T * x + self.offset_x
        device_y = T * y + self.offset_y
        return device_x, device_y

    # Helper: convert a device coordinate (pixels) to a model coordinate (in
    # inches).
    def device_to_model(self, device_x, device_y, pixels_per_inch):
        T = self.zoom * pixels_per_inch
        model_x = (device_x - self.offset_x) / T
        model_y = (device_y - self.offset_y) / T
        return model_x, model_y

    # Helper: compute the visible model range (in inches) given device width
    # and height.
    def get_visible_model_range(self, width, height, pixels_per_inch):
        T = self.zoom * pixels_per_inch
        x_min = -self.offset_x
        x_max = width / T - self.offset_x
        y_min = -self.offset_y
        y_max = height / T - self.offset_y
        return x_min, x_max, y_min, y_max

    # Helper: get the major grid positions (multiples of 96 inches) that are
    # visible.
    def get_major_grid_positions(self, width, height, pixels_per_inch):
        x_min, x_max, y_min, y_max = self.get_visible_model_range(
            width, height, pixels_per_inch)
        major_spacing = 96  # inches (8 ft)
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

    def _draw_custom_assets(self, cr) -> None:
        """Draw imported 3D custom asset 2D silhouettes on the canvas."""
        assets = getattr(self, "custom_assets", None)
        if not assets:
            return
        selected_items = getattr(self, "selected_items", ())
        visible_fn = getattr(self, "is_object_on_visible_layer", None)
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
                    cr.set_source_rgb(0.20, 0.36, 0.50)
                    cr.set_line_width(1.2)
                cr.stroke()

                cx = sum(p[0] for p in poly) / len(poly)
                cy = sum(p[1] for p in poly) / len(poly)
                label = getattr(asset, "custom_name", "") or getattr(
                    asset, "name", "3D Asset"
                )
                cr.set_source_rgb(0.15, 0.25, 0.35)
                cr.select_font_face("Sans", 0, 0)
                cr.set_font_size(5.0)
                ext = cr.text_extents(label)
                cr.move_to(cx - ext.width / 2.0, cy + ext.height / 2.0)
                cr.show_text(label)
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
                color = getattr(pl, 'color', (0.0, 0.0, 0.0))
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
            cr.set_source_rgb(0, 0, 0)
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

    def draw_grid(self, cr):
        if not self.config.SHOW_GRID:
            return
        palette = self.get_2d_palette(printing=False)
        minor_spacing = 12   # inches (1 ft)
        major_spacing = 96   # inches (8 ft)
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
            cr.set_source_rgb(0, 0, 0)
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
                cr.set_source_rgb(0, 0, 1)  # Blue
                cr.set_line_width(1.0 / (self.zoom * pixels_per_inch))
                cr.set_dash([4.0 / (self.zoom * pixels_per_inch), 4.0 / (self.zoom * pixels_per_inch)])
                cr.move_to(cx, cy)
                cr.line_to(arc_mid_x, arc_mid_y)
                cr.stroke()
                
                # Draw radius label at midpoint of the radius line
                label_x = (cx + arc_mid_x) / 2
                label_y = (cy + arc_mid_y) / 2
                
                cr.set_dash([])  # Reset dash
                cr.set_source_rgb(0, 0, 0)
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
             cr.set_source_rgb(0, 0, 1) # Blue
             cr.set_line_width(1.0 / (self.zoom * pixels_per_inch))
             cr.set_dash([4.0 / (self.zoom * pixels_per_inch), 4.0 / (self.zoom * pixels_per_inch)])
             cr.move_to(cx, cy)
             cr.line_to(rx, ry)
             cr.stroke()
             
             # Draw text above line
             cr.translate((cx + rx) / 2, ry)
             cr.move_to(0, -5 / (self.zoom * pixels_per_inch))
             
             cr.set_source_rgb(0, 0, 0)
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
             cr.set_source_rgb(0, 0, 1) # Blue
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
             
             cr.set_source_rgb(0, 0, 0)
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
                  cr.set_source_rgb(0, 0, 0)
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
        is_active = (
            (getattr(self, "drawing_wall", False) and getattr(self, "current_wall", None)) or
            (getattr(self, "editing_wall", None) and getattr(self, "editing_handle", None)) or
            getattr(self, "dragging_wall", None) or
            (getattr(self, "tool_mode", None) in ("draw_walls", "draw_rooms", "add_floor_opening")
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

    def draw_texts(self, cr):
        pixels_per_inch = getattr(self.config, "PIXELS_PER_INCH", 2.0)

        # Helper to check visibility
        def is_visible(obj):
            if hasattr(self, 'is_object_on_visible_layer'):
                return self.is_object_on_visible_layer(obj)
            return True

        for text in self.texts:
            if not is_visible(text):
                continue

            # Check if selected to draw frame/handles
            is_selected = any(
                item["type"] == "text" and item["object"] == text for item in self.selected_items)

            # Using model space drawing for positioning, but text rendering often needs careful scaling
            # Strategy: Render text at projected device location for sharpness,
            # scaled by zoom

            # Calculate device bounds
            device_x, device_y = self.model_to_device(
                text.x, text.y, pixels_per_inch)
            zoom_transform = self.zoom * pixels_per_inch

            cr.save()
            cr.identity_matrix()  # Reset to device pixels
            cr.new_path()  # Clear any leftover path state from window/door rendering
            cr.translate(device_x, device_y)

            # Apply rotation (convert degrees to radians)
            # Ensure rotation is a valid number
            rot = getattr(text, 'rotation', 0)
            rotation_radians = math.radians(rot)
            cr.rotate(rotation_radians)

            cr.scale(self.zoom, self.zoom)  # Scale text with zoom

            layout = PangoCairo.create_layout(cr)
            layout.set_text(text.content, -1)
            desc = Pango.FontDescription(
                f"{text.font_family} {text.font_size}")
            if text.bold:
                desc.set_weight(Pango.Weight.BOLD)
            if text.italic:
                desc.set_style(Pango.Style.ITALIC)
            layout.set_font_description(desc)

            attr_list = Pango.AttrList()
            if text.underline:
                attr = Pango.attr_underline_new(Pango.Underline.SINGLE)
                attr_list.insert(attr)
            layout.set_attributes(attr_list)

            palette = self.get_2d_palette(printing=bool(getattr(self, "_print_line_weights", None)))
            color = resolve_object_color(
                self, text, getattr(text, 'color', (0.0, 0.0, 0.0)), palette=palette
            )
            # Apply layer opacity
            opacity = 1.0
            if hasattr(self, 'get_object_opacity'):
                opacity = self.get_object_opacity(text)
            cr.set_source_rgba(color[0], color[1], color[2], opacity)
            PangoCairo.show_layout(cr, layout)

            # Measure layout for selection box
            if is_selected:
                # Get logical extents
                ink_rect, logical_rect = layout.get_extents()
                w = logical_rect.width / Pango.SCALE
                h = logical_rect.height / Pango.SCALE

                # Draw selection border
                cr.set_source_rgb(0, 0, 1)
                cr.set_line_width(1.0)
                cr.set_dash([4.0, 2.0])
                cr.rectangle(0, 0, w, h)
                cr.stroke()

                # Draw rotation handle (small circle at top-right corner) unless grouped
                if not (hasattr(self, "is_object_in_group") and self.is_object_in_group(text)):
                    handle_radius = 4.0
                    cr.set_source_rgb(0, 0.5, 1)
                    cr.set_dash([])
                    cr.arc(w, 0, handle_radius, 0, 2 * math.pi)
                    cr.fill()
                    cr.set_source_rgb(0, 0, 0)
                    cr.arc(w, 0, handle_radius, 0, 2 * math.pi)
                    cr.set_line_width(1.0)
                    cr.stroke()

            cr.restore()

    def draw_dimensions(self, cr):
        """Draw all dimension objects with extension lines, dimension lines, arrows, and measurement text."""
        from ..geometry.annotations import sync_associative_dimensions

        sync_associative_dimensions(self)
        pixels_per_inch = self.config.PIXELS_PER_INCH

        # Helper to check visibility
        def is_visible(obj):
            if hasattr(self, 'is_object_on_visible_layer'):
                return self.is_object_on_visible_layer(obj)
            return True

        for dim in self.dimensions:
            if not is_visible(dim):
                continue
            self._draw_single_dimension(cr, dim, pixels_per_inch)

        # Draw dimension preview during creation
        if self.drawing_dimension and self.dimension_start:
            if self.dimension_end:
                # After second click - show preview with current mouse position
                if self.dimension_offset_preview:
                    # Create temporary dimension for preview
                    offset = self._calculate_dimension_offset(
                        self.dimension_start,
                        self.dimension_end,
                        self.dimension_offset_preview
                    )
                    temp_dim = self.Dimension(
                        start=self.dimension_start,
                        end=self.dimension_end,
                        offset=offset,
                        text_size=12.0
                    )
                    self._draw_single_dimension(
                        cr, temp_dim, pixels_per_inch, is_preview=True)
            else:
                # After first click - show line from start to current mouse
                if hasattr(self, "_last_mouse_pos"):
                    cr.save()
                    cr.set_source_rgb(0.5, 0.5, 0.5)
                    cr.set_line_width(1.0 / (self.zoom * pixels_per_inch))
                    cr.set_dash([4.0 / (self.zoom * pixels_per_inch),
                                4.0 / (self.zoom * pixels_per_inch)])
                    dim_start: Any = self.dimension_start
                    mouse_pos: Any = self._last_mouse_pos
                    cr.move_to(
                        dim_start[0],
                        dim_start[1])
                    cr.line_to(
                        mouse_pos[0],
                        mouse_pos[1])
                    cr.stroke()
                    cr.restore()

        # Draw radial / diameter dimension preview during creation
        if getattr(self, "drawing_radial_dimension", False) and getattr(
            self, "radial_dim_center", None
        ):
            center = self.radial_dim_center
            mouse_pos = getattr(self, "_last_mouse_pos", None)
            if center is not None and mouse_pos is not None:
                stored_r = getattr(self, "radial_dim_radius", None)
                dist = math.hypot(mouse_pos[0] - center[0], mouse_pos[1] - center[1])
                radius = float(stored_r) if stored_r is not None else max(0.1, dist)
                theta = (
                    math.atan2(mouse_pos[1] - center[1], mouse_pos[0] - center[0])
                    if dist > 1e-4
                    else -math.pi / 4.0
                )
                end_pt = (
                    center[0] + radius * math.cos(theta),
                    center[1] + radius * math.sin(theta),
                )
                ext = max(0.0, dist - radius) if stored_r is not None and dist >= radius else 0.0
                temp_dim = self.Dimension(
                    start=center,
                    end=end_pt,
                    offset=ext,
                    text_size=12.0,
                    dimension_type=getattr(self, "radial_dim_mode", "radial"),
                    radius=radius,
                )
                if stored_r is None:
                    cr.save()
                    cr.set_source_rgba(0.3, 0.5, 0.85, 0.45)
                    cr.set_line_width(1.0 / (self.zoom * pixels_per_inch))
                    cr.set_dash([
                        4.0 / (self.zoom * pixels_per_inch),
                        4.0 / (self.zoom * pixels_per_inch),
                    ])
                    cr.arc(center[0], center[1], radius, 0.0, 2.0 * math.pi)
                    cr.stroke()
                    cr.restore()
                self._draw_single_dimension(
                    cr, temp_dim, pixels_per_inch, is_preview=True
                )

    def _draw_single_dimension(
            self,
            cr,
            dimension,
            pixels_per_inch,
            is_preview=False):
        """Draw a single linear, radial, or diameter dimension."""
        dim_type = normalize_dimension_type(getattr(dimension, "dimension_type", "linear"))
        if dim_type in ("radial", "diameter"):
            self._draw_radial_dimension(cr, dimension, pixels_per_inch, is_preview=is_preview)
            return

        start = dimension.start
        end = dimension.end
        offset = dimension.offset

        # Calculate dimension line position (parallel to measured line, offset
        # perpendicularly)
        dx = end[0] - start[0]
        dy = end[1] - start[1]
        length = math.hypot(dx, dy)

        if length == 0:
            return

        # Unit vector along the line
        ux = dx / length
        uy = dy / length

        # Perpendicular unit vector (rotate 90 degrees)
        px = -uy
        py = ux

        # Dimension line endpoints (offset from measured line)
        dim_start = (start[0] + offset * px, start[1] + offset * py)
        dim_end = (end[0] + offset * px, end[1] + offset * py)

        cr.save()

        # Check if this dimension is selected
        is_selected = any(
            item.get("type") == "dimension" and item.get("object") is dimension
            for item in self.selected_items
        )

        # Set color
        palette = self.get_2d_palette(printing=bool(getattr(self, "_print_line_weights", None)))
        color = resolve_object_color(
            self, dimension, getattr(dimension, 'color', (0.0, 0.0, 0.0)), palette=palette
        )
        if is_preview:
            # Semi-transparent for preview
            cr.set_source_rgba(color[0], color[1], color[2], 0.5)
        else:
            if is_selected:
                # Blue for selected (keep opaque)
                cr.set_source_rgb(0.0, 0.4, 0.8)
            else:
                opacity = 1.0
                if hasattr(self, 'get_object_opacity'):
                    opacity = self.get_object_opacity(dimension)
                cr.set_source_rgba(color[0], color[1], color[2], opacity)

        line_width = resolve_stroke_width(
            self, "dimensions", 1.0, self.zoom * pixels_per_inch, obj=dimension
        )
        if is_selected:
            line_width *= 2.5  # Thicker line for selected dimensions
        cr.set_line_width(line_width)

        # Set line style
        apply_line_style_dash(
            cr,
            resolve_line_style(self, dimension, getattr(dimension, 'line_style', 'solid')),
            self.zoom * pixels_per_inch,
        )

        # Draw Dimension Line
        cr.move_to(dim_start[0], dim_start[1])
        cr.line_to(dim_end[0], dim_end[1])
        cr.stroke()

        # Draw Extension Lines
        extension_gap = 4.0 / pixels_per_inch  # small gap from measurement point
        extension_overhang = 6.0 / \
            pixels_per_inch  # extend past dimension line

        # Extension vectors (from nominal point to past dimension line)
        # Vector P goes "up" (offset direction)
        # We start a bit off nominal point, go to dim line + overhang
        ext1_start_pt = (start[0] + extension_gap * px,
                         start[1] + extension_gap * py)
        ext1_end_pt = (start[0] + (offset + extension_overhang)
                       * px, start[1] + (offset + extension_overhang) * py)

        ext2_start_pt = (end[0] + extension_gap * px, end[1] + extension_gap * py)
        ext2_end_pt = (end[0] + (offset + extension_overhang) * px,
                       end[1] + (offset + extension_overhang) * py)

        cr.set_line_width(
            resolve_stroke_width(
                self, "dimensions", 0.5, self.zoom * pixels_per_inch, factor=0.5
            )
        )
        cr.move_to(ext1_start_pt[0], ext1_start_pt[1])
        cr.line_to(ext1_end_pt[0], ext1_end_pt[1])
        cr.move_to(ext2_start_pt[0], ext2_start_pt[1])
        cr.line_to(ext2_end_pt[0], ext2_end_pt[1])
        cr.stroke()

        # Draw Arrows (if enabled)
        show_arrows = getattr(dimension, 'show_arrows', True)
        if show_arrows:
            arrow_size = 10.0 / (self.zoom * pixels_per_inch)
            arrow_angle = 30 * math.pi / 180.0

            # Arrow at start (pointing towards start from inside)
            # Actually standard arrows point OUT from the dimension line end points
            # We want arrows at dim_start and dim_end pointing INWARDS or OUTWARDS depending on style
            # Simple tick style:
            # Draw arrow head at dim_start pointing to dim_end
            
            # Start Arrow
            angle_vec = math.atan2(dim_end[1] - dim_start[1], dim_end[0] - dim_start[0])
            cr.move_to(dim_start[0], dim_start[1])
            cr.line_to(dim_start[0] + arrow_size * math.cos(angle_vec + arrow_angle),
                       dim_start[1] + arrow_size * math.sin(angle_vec + arrow_angle))
            cr.move_to(dim_start[0], dim_start[1])
            cr.line_to(dim_start[0] + arrow_size * math.cos(angle_vec - arrow_angle),
                       dim_start[1] + arrow_size * math.sin(angle_vec - arrow_angle))
            cr.stroke()

            # End Arrow
            angle_vec_end = math.atan2(dim_start[1] - dim_end[1], dim_start[0] - dim_end[0])
            cr.move_to(dim_end[0], dim_end[1])
            cr.line_to(dim_end[0] + arrow_size * math.cos(angle_vec_end + arrow_angle),
                       dim_end[1] + arrow_size * math.sin(angle_vec_end + arrow_angle))
            cr.move_to(dim_end[0], dim_end[1])
            cr.line_to(dim_end[0] + arrow_size * math.cos(angle_vec_end - arrow_angle),
                       dim_end[1] + arrow_size * math.sin(angle_vec_end - arrow_angle))
            cr.stroke()

        # Draw measurement text
        # ... existing logic for text ...
        dx = dim_end[0] - dim_start[0]
        dy = dim_end[1] - dim_start[1]
        mid_x = (dim_start[0] + dim_end[0]) / 2
        mid_y = (dim_start[1] + dim_end[1]) / 2
        dim_angle = math.atan2(dy, dx)
        
        # Keep text readable (upright)
        deg = math.degrees(dim_angle) % 360
        if 90 < deg < 270:
            dim_angle += math.pi

        measurement_str = format_dimension_label(dimension, self.converter)
        text_size = getattr(dimension, 'text_size', 12.0)
        
        cr.save()
        cr.translate(mid_x, mid_y)
        cr.rotate(dim_angle)
        
        # Offset text slightly above line
        text_offset = 4.0 / (self.zoom * pixels_per_inch) + (text_size / (self.zoom * pixels_per_inch))
        cr.move_to(0, -text_offset)
        
        cr.set_source_rgb(0, 0, 0) # Text always black? Or follow dim color?
        cr.set_source_rgba(color[0], color[1], color[2], 1.0) # Match dim color
        cr.select_font_face("Sans", 0, 0)
        cr.set_font_size(text_size / (self.zoom * pixels_per_inch))
        
        # Center align text
        extents = cr.text_extents(measurement_str)
        cr.rel_move_to(-extents.width / 2, 0)
        
        cr.show_text(measurement_str)
        cr.restore()
        
        cr.restore()

    def _draw_radial_dimension(
        self,
        cr,
        dimension,
        pixels_per_inch: float,
        *,
        is_preview: bool = False,
    ) -> None:
        """Render a radial (``R``) or diameter (``Ø``) dimension with leader and label."""
        center, start_pt, end_pt, leader_tip, _radius = radial_dimension_geometry(dimension)
        dim_type = normalize_dimension_type(getattr(dimension, "dimension_type", "radial"))
        scale = max(1e-6, self.zoom * pixels_per_inch)

        is_selected = any(
            item.get("type") == "dimension" and item.get("object") is dimension
            for item in self.selected_items
        )
        palette = self.get_2d_palette(printing=bool(getattr(self, "_print_line_weights", None)))
        color = resolve_object_color(
            self, dimension, getattr(dimension, "color", (0.0, 0.0, 0.0)), palette=palette
        )

        cr.save()
        try:
            if is_preview:
                cr.set_source_rgba(color[0], color[1], color[2], 0.55)
            elif is_selected:
                cr.set_source_rgb(0.0, 0.4, 0.8)
            else:
                opacity = (
                    self.get_object_opacity(dimension)
                    if hasattr(self, "get_object_opacity")
                    else 1.0
                )
                cr.set_source_rgba(color[0], color[1], color[2], opacity)

            line_width = resolve_stroke_width(
                self, "dimensions", 1.0, scale, obj=dimension
            )
            if is_selected:
                line_width *= 2.2
            cr.set_line_width(line_width)
            apply_line_style_dash(
                cr,
                resolve_line_style(self, dimension, getattr(dimension, "line_style", "solid")),
                scale,
            )

            # Main radial/diameter line plus optional outward leader extension.
            cr.move_to(start_pt[0], start_pt[1])
            cr.line_to(leader_tip[0], leader_tip[1])
            cr.stroke()

            # Center crosshair mark for quick visual anchoring.
            cross = 4.0 / scale
            cr.set_dash([])
            cr.set_line_width(resolve_stroke_width(self, "dimensions", 0.6, scale, factor=0.6))
            cr.move_to(center[0] - cross, center[1])
            cr.line_to(center[0] + cross, center[1])
            cr.move_to(center[0], center[1] - cross)
            cr.line_to(center[0], center[1] + cross)
            cr.stroke()

            # Arrowhead(s) at perimeter endpoint(s).
            if getattr(dimension, "show_arrows", True):
                arrow_size = 9.0 / scale
                arrow_angle = math.radians(28.0)
                ang_to_center = math.atan2(center[1] - end_pt[1], center[0] - end_pt[0])
                cr.set_line_width(line_width)
                for tip, back_ang in (
                    (end_pt, ang_to_center),
                    *(([(start_pt, ang_to_center + math.pi)]) if dim_type == "diameter" else []),
                ):
                    cr.move_to(tip[0], tip[1])
                    cr.line_to(
                        tip[0] + arrow_size * math.cos(back_ang + arrow_angle),
                        tip[1] + arrow_size * math.sin(back_ang + arrow_angle),
                    )
                    cr.move_to(tip[0], tip[1])
                    cr.line_to(
                        tip[0] + arrow_size * math.cos(back_ang - arrow_angle),
                        tip[1] + arrow_size * math.sin(back_ang - arrow_angle),
                    )
                    cr.stroke()

            # Upright measurement text positioned along the leader line.
            label = format_dimension_label(dimension, self.converter)
            text_size = float(getattr(dimension, "text_size", 12.0))
            dx = leader_tip[0] - center[0]
            dy = leader_tip[1] - center[1]
            dim_angle = math.atan2(dy, dx)
            deg = math.degrees(dim_angle) % 360.0
            if 90.0 < deg < 270.0:
                dim_angle += math.pi

            anchor_x = (
                (end_pt[0] + leader_tip[0]) / 2.0
                if math.hypot(leader_tip[0] - end_pt[0], leader_tip[1] - end_pt[1]) > 14.0 / scale
                else (center[0] + end_pt[0]) / 2.0
            )
            anchor_y = (
                (end_pt[1] + leader_tip[1]) / 2.0
                if math.hypot(leader_tip[0] - end_pt[0], leader_tip[1] - end_pt[1]) > 14.0 / scale
                else (center[1] + end_pt[1]) / 2.0
            )
            cr.save()
            try:
                cr.translate(anchor_x, anchor_y)
                cr.rotate(dim_angle)
                cr.move_to(0.0, -(4.0 + text_size * 0.45) / scale)
                cr.select_font_face("Sans", 0, 0)
                cr.set_font_size(text_size / scale)
                extents = cr.text_extents(label)
                cr.rel_move_to(-extents.width / 2.0, 0.0)
                cr.show_text(label)
            finally:
                cr.restore()
        finally:
            cr.restore()

    def draw_dimension_chains(self, cr):
        """Draw all continuous dimension chains and any in-progress creation preview."""
        pixels_per_inch = self.config.PIXELS_PER_INCH

        def is_visible(obj):
            if hasattr(self, 'is_object_on_visible_layer'):
                return self.is_object_on_visible_layer(obj)
            return True

        for chain in getattr(self, 'dimension_chains', []):
            if not is_visible(chain):
                continue
            self._draw_single_dimension_chain(cr, chain, pixels_per_inch)

        # Draw in-progress preview
        if getattr(self, 'drawing_dimension_chain', False) and getattr(self, 'dimension_chain_points', None):
            pts = list(self.dimension_chain_points)
            mouse_pos = getattr(self, '_last_mouse_pos', None)

            # Draw handle dots at all clicked points
            cr.save()
            for pt in pts:
                cr.arc(pt[0], pt[1], 4.0 / (self.zoom * pixels_per_inch), 0, 2 * math.pi)
                cr.set_source_rgba(0.15, 0.45, 0.9, 0.9)
                cr.fill_preserve()
                cr.set_source_rgba(1.0, 1.0, 1.0, 0.95)
                cr.set_line_width(1.5 / (self.zoom * pixels_per_inch))
                cr.stroke()
            cr.restore()

            hover = getattr(self, 'dimension_chain_hover', None)
            if len(pts) == 1 and hover and math.hypot(hover[0] - pts[0][0], hover[1] - pts[0][1]) > 0.5:
                # Live length of the baseline segment
                self._draw_chain_live_label(cr, pts[0], hover, pixels_per_inch)
            if len(pts) == 1 and mouse_pos:
                # 1st point clicked: draw dashed line to cursor
                cr.save()
                cr.set_source_rgba(0.2, 0.5, 0.9, 0.8)
                cr.set_line_width(1.5 / (self.zoom * pixels_per_inch))
                cr.set_dash([4.0 / (self.zoom * pixels_per_inch), 4.0 / (self.zoom * pixels_per_inch)])
                cr.move_to(pts[0][0], pts[0][1])
                cr.line_to(mouse_pos[0], mouse_pos[1])
                cr.stroke()
                cr.restore()
            elif len(pts) >= 2:
                # 2+ points: preview chain
                offset = self.dimension_chain_offset
                if offset is None and mouse_pos:
                    # Calculate preview offset from baseline
                    offset = self._calculate_dimension_offset(pts[0], pts[1], mouse_pos)
                if offset is None or abs(offset) < 1.0:
                    offset = 18.0
                preview_pts = list(pts)
                if hover and offset is not None and self.dimension_chain_offset is None \
                        and math.hypot(hover[0] - pts[-1][0], hover[1] - pts[-1][1]) > 0.5:
                    preview_pts.append(hover)
                preview_chain = self.DimensionChain(
                    points=preview_pts,
                    offset=offset,
                    summary_dimension=True,
                    summary_offset=16.0,
                    text_size=12.0
                )
                self._draw_single_dimension_chain(cr, preview_chain, pixels_per_inch, is_preview=True)

    def _draw_chain_live_label(self, cr, a, b, pixels_per_inch):
        """Draw a live length label at the midpoint of a→b while placing a chain."""
        length = math.hypot(b[0] - a[0], b[1] - a[1])
        ang = math.atan2(b[1] - a[1], b[0] - a[0])
        deg = math.degrees(ang) % 360
        if 90 < deg < 270:
            ang += math.pi
        text = self.converter.format_measurement(length, use_fraction=False)
        cr.save()
        cr.translate((a[0] + b[0]) / 2.0, (a[1] + b[1]) / 2.0)
        cr.rotate(ang)
        cr.select_font_face("Sans", 0, 0)
        cr.set_font_size(12.0 / (self.zoom * pixels_per_inch))
        ext = cr.text_extents(text)
        pad = 2.0 / (self.zoom * pixels_per_inch)
        cr.set_source_rgba(1.0, 1.0, 1.0, 0.85)
        cr.rectangle(-ext.width / 2.0 - pad, -ext.height - pad * 3, ext.width + 2 * pad, ext.height + 2 * pad)
        cr.fill()
        cr.set_source_rgb(0.1, 0.35, 0.8)
        cr.move_to(-ext.width / 2.0, -pad * 2)
        cr.show_text(text)
        cr.restore()

    def _draw_single_dimension_chain(self, cr, chain, pixels_per_inch, is_preview=False):
        """Draw a single continuous dimension chain with witness lines, ticks/arrows, and summary dimension."""
        points = getattr(chain, 'points', [])
        if len(points) < 2:
            return

        p0 = points[0]
        p1 = points[1]
        dx = p1[0] - p0[0]
        dy = p1[1] - p0[1]
        baseline_len = math.hypot(dx, dy)
        if baseline_len < 1e-4:
            return

        ux = dx / baseline_len
        uy = dy / baseline_len
        px = -uy
        py = ux

        # Project points onto baseline
        projected = []
        for pt in points:
            t = (pt[0] - p0[0]) * ux + (pt[1] - p0[1]) * uy
            projected.append((t, pt))

        # Sort by t
        projected.sort(key=lambda item: item[0])

        # Remove duplicate projections
        unique_proj = []
        for t, pt in projected:
            if not unique_proj or abs(t - unique_proj[-1][0]) > 0.01:
                unique_proj.append((t, pt))

        if len(unique_proj) < 2:
            return

        offset = getattr(chain, 'offset', 18.0)
        s_off = 1.0 if offset >= 0 else -1.0
        witness_gap = getattr(chain, 'witness_gap', 4.0)
        witness_overhang = getattr(chain, 'witness_overhang', 6.0)
        text_size = getattr(chain, 'text_size', 12.0)
        show_arrows = getattr(chain, 'show_arrows', True)
        arrow_style = getattr(chain, 'arrow_style', 'architectural_tick')
        summary_dimension = getattr(chain, 'summary_dimension', True)
        summary_offset = getattr(chain, 'summary_offset', 16.0)

        is_selected = False
        if not is_preview:
            is_selected = any(
                item.get("type") == "dimension_chain" and item.get("object") is chain
                for item in self.selected_items
            )

        palette = self.get_2d_palette(printing=bool(getattr(self, "_print_line_weights", None)))
        color = resolve_object_color(
            self, chain, getattr(chain, 'color', (0.0, 0.0, 0.0)), palette=palette
        )
        cr.save()

        if is_preview:
            cr.set_source_rgba(color[0], color[1], color[2], 0.5)
        elif is_selected:
            cr.set_source_rgb(0.0, 0.4, 0.8)
        else:
            opacity = 1.0
            if hasattr(self, 'get_object_opacity'):
                opacity = self.get_object_opacity(chain)
            cr.set_source_rgba(color[0], color[1], color[2], opacity)

        line_width = resolve_stroke_width(
            self, "dimensions", 1.0, self.zoom * pixels_per_inch, obj=chain
        )
        if is_selected:
            line_width *= 2.0
        cr.set_line_width(line_width)

        apply_line_style_dash(
            cr,
            resolve_line_style(self, chain, getattr(chain, 'line_style', 'solid')),
            self.zoom * pixels_per_inch,
        )

        def dim_pt(t, off=offset):
            return (p0[0] + t * ux + off * px, p0[1] + t * uy + off * py)

        t_min = unique_proj[0][0]
        t_max = unique_proj[-1][0]
        start_dim = dim_pt(t_min)
        end_dim = dim_pt(t_max)

        # 1. Continuous Dimension Line
        cr.move_to(start_dim[0], start_dim[1])
        cr.line_to(end_dim[0], end_dim[1])
        cr.stroke()

        # 2. Witness Lines
        cr.set_line_width(
            resolve_stroke_width(
                self, "dimensions", 0.5, self.zoom * pixels_per_inch, factor=0.5
            )
        )
        summary_active = summary_dimension and len(unique_proj) >= 2
        sum_off = offset + s_off * summary_offset

        for i, (t, pt) in enumerate(unique_proj):
            d_pt = dim_pt(t)
            w_start = (pt[0] + witness_gap * s_off * px, pt[1] + witness_gap * s_off * py)
            
            # The two extreme points extend out to the summary dimension line if enabled
            if summary_active and (i == 0 or i == len(unique_proj) - 1):
                w_end = (p0[0] + t * ux + (sum_off + witness_overhang * s_off) * px,
                         p0[1] + t * uy + (sum_off + witness_overhang * s_off) * py)
            else:
                w_end = (d_pt[0] + witness_overhang * s_off * px, d_pt[1] + witness_overhang * s_off * py)

            cr.move_to(w_start[0], w_start[1])
            cr.line_to(w_end[0], w_end[1])
            cr.stroke()

        # 3. Ticks or Arrows at each witness intersection
        slash_vec_x = 0.0
        slash_vec_y = 0.0
        if show_arrows:
            slash_len = 6.0 / (self.zoom * pixels_per_inch)
            slash_vec_x = (ux + px) * 0.7071 * slash_len
            slash_vec_y = (uy + py) * 0.7071 * slash_len

            if arrow_style == 'architectural_tick':
                cr.set_line_width(
                    resolve_stroke_width(
                        self, "dimensions", 1.8, self.zoom * pixels_per_inch, factor=1.5
                    )
                )
                for t, _ in unique_proj:
                    d_pt = dim_pt(t)
                    cr.move_to(d_pt[0] - slash_vec_x, d_pt[1] - slash_vec_y)
                    cr.line_to(d_pt[0] + slash_vec_x, d_pt[1] + slash_vec_y)
                    cr.stroke()
            else:
                # Standard arrows along segments
                arrow_size = 8.0 / (self.zoom * pixels_per_inch)
                arrow_angle = 25.0 * math.pi / 180.0
                for i in range(len(unique_proj) - 1):
                    t_a = unique_proj[i][0]
                    t_b = unique_proj[i+1][0]
                    pa = dim_pt(t_a)
                    pb = dim_pt(t_b)
                    seg_len = math.hypot(pb[0] - pa[0], pb[1] - pa[1])
                    if seg_len > arrow_size * 2:
                        ang = math.atan2(pb[1] - pa[1], pb[0] - pa[0])
                        # Arrow at pa pointing to pb
                        cr.move_to(pa[0], pa[1])
                        cr.line_to(pa[0] + arrow_size * math.cos(ang + arrow_angle),
                                   pa[1] + arrow_size * math.sin(ang + arrow_angle))
                        cr.move_to(pa[0], pa[1])
                        cr.line_to(pa[0] + arrow_size * math.cos(ang - arrow_angle),
                                   pa[1] + arrow_size * math.sin(ang - arrow_angle))
                        # Arrow at pb pointing to pa
                        cr.move_to(pb[0], pb[1])
                        cr.line_to(pb[0] - arrow_size * math.cos(ang + arrow_angle),
                                   pb[1] - arrow_size * math.sin(ang + arrow_angle))
                        cr.move_to(pb[0], pb[1])
                        cr.line_to(pb[0] - arrow_size * math.cos(ang - arrow_angle),
                                   pb[1] - arrow_size * math.sin(ang - arrow_angle))
                        cr.stroke()

        # 4. Segment Measurement Texts
        dim_angle = math.atan2(uy, ux)
        deg = math.degrees(dim_angle) % 360
        flip = (90 < deg < 270)
        text_rot = dim_angle + (math.pi if flip else 0.0)

        for i in range(len(unique_proj) - 1):
            t_a = unique_proj[i][0]
            t_b = unique_proj[i+1][0]
            seg_len = t_b - t_a
            if seg_len < 0.05:
                continue
            mid_t = (t_a + t_b) / 2.0
            mid_pt = dim_pt(mid_t)
            measurement_str = self.converter.format_measurement(seg_len, use_fraction=False)

            cr.save()
            cr.translate(mid_pt[0], mid_pt[1])
            cr.rotate(text_rot)
            cr.select_font_face("Sans", 0, 0)
            cr.set_font_size(text_size / (self.zoom * pixels_per_inch))
            extents = cr.text_extents(measurement_str)

            # Mask background behind text
            cr.save()
            pad = 2.0 / (self.zoom * pixels_per_inch)
            cr.set_source_rgba(1.0, 1.0, 1.0, 0.85)
            cr.rectangle(-extents.width / 2.0 - pad, -extents.height - pad, extents.width + 2 * pad, extents.height + 2 * pad)
            cr.fill()
            cr.restore()

            if is_selected:
                cr.set_source_rgb(0.0, 0.4, 0.8)
            else:
                cr.set_source_rgba(color[0], color[1], color[2], 1.0)
            cr.move_to(-extents.width / 2.0, -extents.height * 0.1)
            cr.show_text(measurement_str)
            cr.restore()

        # 5. Summary Dimension
        if summary_active:
            sum_start = dim_pt(t_min, off=sum_off)
            sum_end = dim_pt(t_max, off=sum_off)

            cr.set_line_width(line_width)
            cr.move_to(sum_start[0], sum_start[1])
            cr.line_to(sum_end[0], sum_end[1])
            cr.stroke()

            # Summary ticks or arrows
            if show_arrows:
                if arrow_style == 'architectural_tick':
                    cr.set_line_width(
                        resolve_stroke_width(
                            self, "dimensions", 2.0, self.zoom * pixels_per_inch, factor=1.5
                        )
                    )
                    for pt_ in (sum_start, sum_end):
                        cr.move_to(pt_[0] - slash_vec_x, pt_[1] - slash_vec_y)
                        cr.line_to(pt_[0] + slash_vec_x, pt_[1] + slash_vec_y)
                        cr.stroke()

            # Summary Text
            tot_len = t_max - t_min
            sum_mid = dim_pt((t_min + t_max) / 2.0, off=sum_off)
            sum_text = self.converter.format_measurement(tot_len, use_fraction=False)

            cr.save()
            cr.translate(sum_mid[0], sum_mid[1])
            cr.rotate(text_rot)
            cr.select_font_face("Sans", 0, 0)
            cr.set_font_size((text_size + 1.0) / (self.zoom * pixels_per_inch))
            extents = cr.text_extents(sum_text)

            pad = 2.0 / (self.zoom * pixels_per_inch)
            cr.save()
            cr.set_source_rgba(1.0, 1.0, 1.0, 0.85)
            cr.rectangle(-extents.width / 2.0 - pad, -extents.height - pad, extents.width + 2 * pad, extents.height + 2 * pad)
            cr.fill()
            cr.restore()

            if is_selected:
                cr.set_source_rgb(0.0, 0.4, 0.8)
            else:
                cr.set_source_rgba(color[0], color[1], color[2], 1.0)
            cr.move_to(-extents.width / 2.0, -extents.height * 0.1)
            cr.show_text(sum_text)
            cr.restore()

        # 6. Selected handles
        if is_selected and not (hasattr(self, "is_object_in_group") and self.is_object_in_group(chain)):
            handle_r = 4.0 / (self.zoom * pixels_per_inch)
            # Offset handle at center of chain
            mid_t = (t_min + t_max) / 2.0
            h_offset = dim_pt(mid_t)
            cr.arc(h_offset[0], h_offset[1], handle_r, 0, 2 * math.pi)
            cr.set_source_rgb(0.0, 0.6, 1.0)
            cr.fill_preserve()
            cr.set_source_rgb(1.0, 1.0, 1.0)
            cr.set_line_width(1.0 / (self.zoom * pixels_per_inch))
            cr.stroke()

            # Handles at each measured anchor point
            for _, pt in unique_proj:
                cr.arc(pt[0], pt[1], handle_r, 0, 2 * math.pi)
                cr.set_source_rgb(0.0, 0.4, 0.8)
                cr.fill_preserve()
                cr.set_source_rgb(1.0, 1.0, 1.0)
                cr.set_line_width(1.0 / (self.zoom * pixels_per_inch))
                cr.stroke()

        cr.restore()

    def draw_leader_callouts(self, cr):
        """Draw all leader callout annotations and in-progress creation preview."""
        pixels_per_inch = self.config.PIXELS_PER_INCH

        def is_visible(obj):
            if hasattr(self, 'is_object_on_visible_layer'):
                return self.is_object_on_visible_layer(obj)
            return True

        for callout in getattr(self, 'leader_callouts', []):
            if not is_visible(callout):
                continue
            self._draw_single_leader_callout(cr, callout, pixels_per_inch)

        # In-progress preview
        if getattr(self, 'drawing_leader', False) and getattr(self, 'leader_tip', None):
            tip = self.leader_tip
            elbow = getattr(self, 'leader_elbow', None)
            mouse_pos = getattr(self, '_last_mouse_pos', None)
            if elbow is None and mouse_pos:
                # 1st point clicked: draw line from tip to cursor
                cr.save()
                cr.set_source_rgba(0.2, 0.5, 0.9, 0.7)
                cr.set_line_width(1.0 / (self.zoom * pixels_per_inch))
                cr.set_dash([4.0 / (self.zoom * pixels_per_inch), 4.0 / (self.zoom * pixels_per_inch)])
                cr.move_to(tip[0], tip[1])
                cr.line_to(mouse_pos[0], mouse_pos[1])
                cr.stroke()
                cr.restore()
            elif elbow is not None and mouse_pos:
                # Tip and elbow set: preview leader to cursor
                preview_callout = self.LeaderCallout(
                    tip=tip,
                    elbow=elbow,
                    shoulder=mouse_pos,
                    text="Note",
                    text_size=12.0
                )
                self._draw_single_leader_callout(cr, preview_callout, pixels_per_inch, is_preview=True)

    def _draw_single_leader_callout(self, cr, callout, pixels_per_inch, is_preview=False):
        """Draw a single leader callout with arrowhead, elbow, landing shoulder, and multiline text."""
        tip = getattr(callout, 'tip', (0.0, 0.0))
        elbow = getattr(callout, 'elbow', tip)
        shoulder = getattr(callout, 'shoulder', elbow)
        text = getattr(callout, 'text', '')
        text_size = getattr(callout, 'text_size', 12.0)
        box_border = getattr(callout, 'box_border', False)
        arrow_type = getattr(callout, 'arrow_type', 'arrow')
        palette = self.get_2d_palette(printing=bool(getattr(self, "_print_line_weights", None)))
        color = resolve_object_color(
            self, callout, getattr(callout, 'color', (0.0, 0.0, 0.0)), palette=palette
        )

        is_selected = False
        if not is_preview:
            is_selected = any(
                item.get("type") == "leader_callout" and item.get("object") is callout
                for item in self.selected_items
            )

        cr.save()

        if is_preview:
            cr.set_source_rgba(color[0], color[1], color[2], 0.5)
        elif is_selected:
            cr.set_source_rgb(0.0, 0.4, 0.8)
        else:
            opacity = 1.0
            if hasattr(self, 'get_object_opacity'):
                opacity = self.get_object_opacity(callout)
            cr.set_source_rgba(color[0], color[1], color[2], opacity)

        line_width = resolve_stroke_width(
            self, "dimensions", 1.0, self.zoom * pixels_per_inch, obj=callout
        )
        if is_selected:
            line_width *= 2.0
        cr.set_line_width(line_width)

        apply_line_style_dash(
            cr,
            resolve_line_style(self, callout, getattr(callout, 'line_style', 'solid')),
            self.zoom * pixels_per_inch,
        )

        # Draw leader lines
        cr.move_to(tip[0], tip[1])
        cr.line_to(elbow[0], elbow[1])
        cr.line_to(shoulder[0], shoulder[1])
        cr.stroke()

        # Arrowhead / Tip marker
        dx = elbow[0] - tip[0]
        dy = elbow[1] - tip[1]
        dist = math.hypot(dx, dy)
        if dist > 1e-4:
            ang = math.atan2(dy, dx)
            if arrow_type == "arrow":
                arrow_len = 10.0 / (self.zoom * pixels_per_inch)
                arrow_w = 25.0 * math.pi / 180.0
                cr.move_to(tip[0], tip[1])
                cr.line_to(tip[0] + arrow_len * math.cos(ang + arrow_w),
                           tip[1] + arrow_len * math.sin(ang + arrow_w))
                cr.line_to(tip[0] + arrow_len * math.cos(ang - arrow_w),
                           tip[1] + arrow_len * math.sin(ang - arrow_w))
                cr.close_path()
                cr.fill()
            elif arrow_type == "dot":
                dot_r = 3.5 / (self.zoom * pixels_per_inch)
                cr.arc(tip[0], tip[1], dot_r, 0, 2 * math.pi)
                cr.fill()
            elif arrow_type == "slash":
                tick_len = 6.0 / (self.zoom * pixels_per_inch)
                slash_ang = ang + math.pi / 4.0
                cr.move_to(tip[0] - tick_len * math.cos(slash_ang), tip[1] - tick_len * math.sin(slash_ang))
                cr.line_to(tip[0] + tick_len * math.cos(slash_ang), tip[1] + tick_len * math.sin(slash_ang))
                cr.stroke()
            elif arrow_type == "open_arrow":
                arrow_len = 8.0 / (self.zoom * pixels_per_inch)
                arrow_w = 25.0 * math.pi / 180.0
                cr.move_to(tip[0] + arrow_len * math.cos(ang + arrow_w),
                           tip[1] + arrow_len * math.sin(ang + arrow_w))
                cr.line_to(tip[0], tip[1])
                cr.line_to(tip[0] + arrow_len * math.cos(ang - arrow_w),
                           tip[1] + arrow_len * math.sin(ang - arrow_w))
                cr.stroke()

        # Multiline text at shoulder
        lines = text.split("\n") if text else ["Note"]
        cr.select_font_face("Sans", 0, 0)
        cr.set_font_size(text_size / (self.zoom * pixels_per_inch))

        line_height = (text_size * 1.3) / (self.zoom * pixels_per_inch)
        max_w = 0.0
        for l in lines:
            ext = cr.text_extents(l)
            if ext.width > max_w:
                max_w = ext.width

        total_h = len(lines) * line_height
        pad = 4.0 / (self.zoom * pixels_per_inch)

        # Right-facing vs left-facing shoulder
        is_right = (shoulder[0] >= elbow[0])
        if is_right:
            box_x = shoulder[0] + pad
        else:
            box_x = shoulder[0] - max_w - pad * 3

        box_y = shoulder[1] - total_h / 2.0 - pad
        box_w = max_w + pad * 2
        box_h = total_h + pad * 2

        # White background backing
        cr.save()
        cr.set_source_rgba(1.0, 1.0, 1.0, 0.9)
        cr.rectangle(box_x, box_y, box_w, box_h)
        cr.fill()
        if box_border:
            if is_selected:
                cr.set_source_rgb(0.0, 0.4, 0.8)
            else:
                cr.set_source_rgba(color[0], color[1], color[2], 1.0)
            cr.set_line_width(1.0 / (self.zoom * pixels_per_inch))
            cr.rectangle(box_x, box_y, box_w, box_h)
            cr.stroke()
        cr.restore()

        # Render text lines
        if is_selected:
            cr.set_source_rgb(0.0, 0.4, 0.8)
        else:
            cr.set_source_rgba(color[0], color[1], color[2], 1.0)

        for idx, line_str in enumerate(lines):
            ty = box_y + pad + (idx + 0.85) * line_height
            cr.move_to(box_x + pad, ty)
            cr.show_text(line_str)

        # Selection handles
        if is_selected and not (hasattr(self, "is_object_in_group") and self.is_object_in_group(callout)):
            handle_r = 4.0 / (self.zoom * pixels_per_inch)
            for h_pt in (tip, elbow, shoulder):
                cr.arc(h_pt[0], h_pt[1], handle_r, 0, 2 * math.pi)
                cr.set_source_rgb(0.0, 0.4, 0.8)
                cr.fill_preserve()
                cr.set_source_rgb(1.0, 1.0, 1.0)
                cr.set_line_width(1.0 / (self.zoom * pixels_per_inch))
                cr.stroke()

        cr.restore()

    def _draw_circle(self, cr, circle, is_preview=False):
        """Draw a circle object."""
        if not circle.radius or circle.radius <= 0:
            return

        cx, cy = circle.center
        
        cr.save()
        cr.new_path()  # Clear any leftover path state from previous drawing operations
        
        # Selection check
        is_selected = False
        if not is_preview:
            is_selected = any(
                (item.get("type") == "circle" and item.get("object") is circle) or
                (item.get("type") == "circle_handle" and item.get("object")[0] is circle)
                for item in self.selected_items
            )

        pixels_per_inch = getattr(self.config, "PIXELS_PER_INCH", 2.0)
        palette = self.get_2d_palette(printing=bool(getattr(self, "_print_line_weights", None)))
        line_width = resolve_stroke_width(
            self, "drafting", 1.0, self.zoom * pixels_per_inch, obj=circle
        )
        
        if is_selected:
            cr.set_source_rgb(1, 0, 0)
            line_width *= 2.0
        else:
            color = resolve_object_color(
                self, circle, getattr(circle, 'color', (0, 0, 0)), palette=palette
            )
            opacity = 1.0
            if hasattr(self, 'get_object_opacity'):
                opacity = self.get_object_opacity(circle)
            cr.set_source_rgba(color[0], color[1], color[2], opacity)
        
        cr.set_line_width(line_width)
        
        apply_line_style_dash(
            cr,
            resolve_line_style(self, circle, getattr(circle, 'line_style', 'solid')),
            self.zoom * pixels_per_inch,
        )
            
        cr.arc(cx, cy, circle.radius, 0, 2 * math.pi)
        cr.stroke()

        if is_selected and not (hasattr(self, "is_object_in_group") and self.is_object_in_group(circle)):
            # Draw handle at 0 degrees (right side)
            handle_radius = (self.handle_radius - 7) / (self.zoom * pixels_per_inch)
            hx = cx + circle.radius
            hy = cy
            
            cr.set_source_rgba(1, 1, 0, 1.0)  # Yellow fill
            cr.arc(hx, hy, handle_radius, 0, 2 * math.pi)
            cr.fill()
            
            cr.set_source_rgba(0, 0, 0, 1.0)  # Black border
            cr.set_line_width(1.0 / (self.zoom * pixels_per_inch))
            cr.arc(hx, hy, handle_radius, 0, 2 * math.pi)
            cr.stroke()
        
        cr.restore()

    def _draw_arc(self, cr, arc, is_preview=False):
        """Draw an arc object."""
        if not arc.radius or arc.radius <= 0:
            return

        cx, cy = arc.center
        
        cr.save()
        cr.new_path()  # Clear any leftover path state from previous drawing operations
        
        # Selection check
        is_selected = False
        if not is_preview:
            is_selected = any(
                (item.get("type") == "arc" and item.get("object") is arc) or
                (item.get("type") == "arc_handle" and item.get("object")[0] is arc)
                for item in self.selected_items
            )

        pixels_per_inch = getattr(self.config, "PIXELS_PER_INCH", 2.0)
        palette = self.get_2d_palette(printing=bool(getattr(self, "_print_line_weights", None)))
        line_width = resolve_stroke_width(
            self, "drafting", 1.0, self.zoom * pixels_per_inch, obj=arc
        )
        
        if is_selected:
            cr.set_source_rgb(1, 0, 0)
            line_width *= 2.0
        else:
            color = resolve_object_color(
                self, arc, getattr(arc, 'color', (0, 0, 0)), palette=palette
            )
            opacity = 1.0
            if hasattr(self, 'get_object_opacity'):
                opacity = self.get_object_opacity(arc)
            cr.set_source_rgba(color[0], color[1], color[2], opacity)
        
        cr.set_line_width(line_width)
        
        apply_line_style_dash(
            cr,
            resolve_line_style(self, arc, getattr(arc, 'line_style', 'solid')),
            self.zoom * pixels_per_inch,
        )
            
        # Calculate angle difference to determine arc direction
        angle_diff = arc.end_angle - arc.start_angle
        # Normalize to -2π to 2π range
        while angle_diff > math.pi:
            angle_diff -= 2 * math.pi
        while angle_diff < -math.pi:
            angle_diff += 2 * math.pi
        
        # Use arc_negative for clockwise arcs (negative angle difference)
        if angle_diff < 0:
            cr.arc_negative(cx, cy, arc.radius, arc.start_angle, arc.end_angle)
        else:
            cr.arc(cx, cy, arc.radius, arc.start_angle, arc.end_angle)
        cr.stroke()

        if is_selected and not (hasattr(self, "is_object_in_group") and self.is_object_in_group(arc)):
            handle_radius = (self.handle_radius - 7) / (self.zoom * pixels_per_inch)

            # Start Handle
            sx = cx + arc.radius * math.cos(arc.start_angle)
            sy = cy + arc.radius * math.sin(arc.start_angle)
            
            # End Handle
            ex = cx + arc.radius * math.cos(arc.end_angle)
            ey = cy + arc.radius * math.sin(arc.end_angle)

            # Mid selection handle (strictly for radius adjustment)
            # Calculate mid angle. Handle wrap around logic for "mid"
            # If we draw from start to end CW/CCW? 
            # Cairo arc is Clockwise from start to end? No, Cairo is angle1 to angle2... 
            # actually cairo.arc adds path from current point to start of arc, then adds circle segment CW?
            # cairo.arc is clockwise by default? Wait.
            # `cairo_arc` adds a circular arc... from angle1 to angle2... 
            # Angles increase clockwise in cairo (y down).
            # So start_angle to end_angle is the "positive" direction (Clockwise).
            
            mid_angle = arc.start_angle + angle_diff / 2
            mx = cx + arc.radius * math.cos(mid_angle)
            my = cy + arc.radius * math.sin(mid_angle)

            handles = [(sx, sy), (ex, ey), (mx, my)]
            
            for hx, hy in handles:
                cr.set_source_rgba(1, 1, 0, 1.0)
                cr.arc(hx, hy, handle_radius, 0, 2 * math.pi)
                cr.fill()
                cr.set_source_rgba(0, 0, 0, 1.0)
                cr.set_line_width(1.0 / (self.zoom * pixels_per_inch))
                cr.arc(hx, hy, handle_radius, 0, 2 * math.pi)
                cr.stroke()
        
        cr.restore()
        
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
                            cr.set_source_rgba(0.22, 0.28, 0.31, opacity)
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
                cr.set_source_rgba(0, 0, 0, opacity)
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


