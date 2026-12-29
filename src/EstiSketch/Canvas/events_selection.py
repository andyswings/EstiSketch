import math
import sys
from typing import Any, Callable, List, Dict, Tuple, Optional
from gi.repository import Gtk, Gdk
from ..components import is_layer_on_ground_floor
from ..measurement_utils import is_metric, major_unit_inches
from .door_window_renderer import get_point_on_wall, get_wall_direction


class CanvasSelectionMixin:
    def _hit_test_wall_widget(
        self,
        click_pt: Tuple[float, float],
        wall: Any,
        scale_t: float,
        fixed_threshold: float,
    ) -> Optional[float]:
        """Return centerline pixel distance if ``click_pt`` hits ``wall``, else ``None``.

        Scales the hit zone with the rendered wall width (``wall.width * scale_t``)
        while preserving ``fixed_threshold`` pixels as a minimum pick target when
        zoomed far out.
        """
        start_widget = (
            (wall.start[0] * scale_t) + self.offset_x,
            (wall.start[1] * scale_t) + self.offset_y,
        )
        end_widget = (
            (wall.end[0] * scale_t) + self.offset_x,
            (wall.end[1] * scale_t) + self.offset_y,
        )
        wall_width_in = float(getattr(wall, "width", 5.5) or 5.5)
        half_wall_px = 0.5 * wall_width_in * scale_t
        eff_threshold = max(fixed_threshold, half_wall_px)

        if (
            getattr(wall, "is_curved", False)
            and getattr(wall, "arc_center", None)
            and getattr(wall, "arc_radius", None)
        ):
            center_widget = (
                (wall.arc_center[0] * scale_t) + self.offset_x,
                (wall.arc_center[1] * scale_t) + self.offset_y,
            )
            radius_widget = wall.arc_radius * scale_t
            start_angle = math.atan2(
                start_widget[1] - center_widget[1],
                start_widget[0] - center_widget[0],
            )
            end_angle = math.atan2(
                end_widget[1] - center_widget[1],
                end_widget[0] - center_widget[0],
            )
            dist_arc = self.distance_point_to_arc(
                click_pt, center_widget, radius_widget, start_angle, end_angle
            )
            return dist_arc if dist_arc < eff_threshold else None

        dist_seg = self.distance_point_to_segment(
            click_pt, start_widget, end_widget
        )
        if dist_seg < fixed_threshold:
            return dist_seg

        dx = end_widget[0] - start_widget[0]
        dy = end_widget[1] - start_widget[1]
        seg_len = math.hypot(dx, dy)
        if seg_len > 1e-6:
            ux = dx / seg_len
            uy = dy / seg_len
            vx = click_pt[0] - start_widget[0]
            vy = click_pt[1] - start_widget[1]
            along = vx * ux + vy * uy
            perp = abs(-vx * uy + vy * ux)
            if perp <= half_wall_px and -half_wall_px <= along <= seg_len + half_wall_px:
                return dist_seg
        elif dist_seg <= half_wall_px:
            return dist_seg
        return None

    # State attributes mixed in from CanvasArea
    zoom: float
    offset_x: float
    offset_y: float
    tool_mode: Optional[str]
    config: Any
    selected_items: List[Dict[str, Any]]
    clipboard: List[Any]
    walls: List[Any]
    wall_sets: List[Any]
    rooms: List[Any]
    doors: List[Any]
    windows: List[Any]
    polylines: List[Any]
    polyline_sets: List[Any]
    dimensions: List[Any]
    circles: List[Any]
    arcs: List[Any]
    stairs: List[Any]
    roofs: List[Any]
    blueprints: List[Any]
    handle_radius: int

    # Transient editing and dragging state
    editing_wall: Any
    editing_handle: Any
    editing_stair: Any
    editing_stair_handle: Any
    editing_dimension: Any
    editing_dimension_handle: Any
    editing_polyline: Any
    editing_polyline_handle: Any
    editing_circle: Any
    editing_circle_handle: Any
    editing_arc: Any
    editing_arc_handle: Any
    editing_curved_wall: Any
    editing_curved_wall_handle: Any
    editing_roof_line: Any
    editing_roof_line_handle: Any
    editing_roof_line_roof: Any
    dragging_door_window: Any
    dragging_door_window_start_ratio: Any
    dragging_wall: Any
    dragging_wall_start_pos: Any
    dragging_wall_initial_states: Any
    wall_drag_connected_start: Any
    wall_drag_connected_end: Any
    dragging_vertices: Any
    dragging_dimensions: Any
    dragging_dimension_chains: Any
    dragging_leaders: Any
    dragging_stair: Any
    dragging_stair_start_pos: Any
    box_selecting: bool
    box_select_start: Any
    box_select_end: Any
    box_select_extend: bool
    drag_start_x: float
    drag_start_y: float

    @staticmethod
    def _hit_test_stair_at_point(stair: Any, mx: float, my: float) -> bool:
        """Return True if model-space point ``(mx, my)`` hits ``stair``."""
        start_x, start_y = stair.start_point
        angle = stair.direction_angle
        width = stair.width
        stair_type = getattr(stair, 'stair_type', 'straight')

        cos_a = math.cos(-angle)
        sin_a = math.sin(-angle)
        dx = mx - start_x
        dy = my - start_y
        local_x = dx * cos_a - dy * sin_a
        local_y = dx * sin_a + dy * cos_a
        half_width = width / 2.0

        if stair_type == 'straight':
            run = stair.total_run
            return 0 <= local_x <= run and -half_width <= local_y <= half_width

        if stair_type == 'L-shaped':
            from .winder_geometry import l_stair_layout
            lay = l_stair_layout(
                stair.num_steps,
                getattr(stair, 'steps_before_landing', 0),
                stair.tread_depth,
                getattr(stair, 'landing_depth', 36.0),
                width,
                getattr(stair, 'winder_count', 0),
            )
            run_before = lay["run_before"]
            run_after = lay["run_after"]
            landing_depth = lay["landing_depth"]
            turn_dir = getattr(stair, 'turn_direction', 'left')

            if 0 <= local_x <= run_before and -half_width <= local_y <= half_width:
                return True
            landing_x = run_before
            if landing_x <= local_x <= landing_x + landing_depth and -half_width <= local_y <= half_width:
                return True
            if turn_dir == 'left':
                ox = landing_x + landing_depth - half_width
                oy = -half_width
                dx2 = local_x - ox
                dy2 = local_y - oy
                f2_x = -dy2
                f2_y = dx2
            else:
                ox = landing_x + landing_depth - half_width
                oy = half_width
                dx2 = local_x - ox
                dy2 = local_y - oy
                f2_x = dy2
                f2_y = -dx2
            return 0 <= f2_x <= run_after and -half_width <= f2_y <= half_width

        if stair_type == 'U-shaped':
            total_steps = stair.num_steps
            steps_before_landing = getattr(stair, 'steps_before_landing', 0)
            if steps_before_landing <= 0 or steps_before_landing >= total_steps:
                steps_before = total_steps // 2
            else:
                steps_before = steps_before_landing
            tread_depth = stair.tread_depth
            run_before = (steps_before - 1) * tread_depth
            run_after = (total_steps - steps_before - 1) * tread_depth
            landing_depth = getattr(stair, 'landing_depth', 36.0)
            turn_dir = getattr(stair, 'turn_direction', 'left')
            well = getattr(stair, 'inner_radius', 0.0)

            if 0 <= local_x <= run_before and -half_width <= local_y <= half_width:
                return True
            lx_min = run_before
            lx_max = run_before + landing_depth
            if turn_dir == 'left':
                ly_min = -half_width - well - width
                ly_max = half_width
            else:
                ly_min = -half_width
                ly_max = half_width + well + width
            if lx_min <= local_x <= lx_max and ly_min <= local_y <= ly_max:
                return True
            fx_max = run_before
            fx_min = run_before - run_after
            fy_c = -(width + well) if turn_dir == 'left' else (width + well)
            return fx_min <= local_x <= fx_max and (fy_c - half_width) <= local_y <= (fy_c + half_width)

        if stair_type == 'spiral':
            inner = getattr(stair, 'inner_radius', 6.0)
            outer = inner + width
            dist_sq = local_x * local_x + local_y * local_y
            if inner * inner <= dist_sq <= outer * outer:
                pt_angle = math.atan2(local_y, local_x)
                rot_rad = math.radians(getattr(stair, 'rotation_degrees', 270.0))
                turn_dir = getattr(stair, 'turn_direction', 'left')
                if turn_dir == 'left':
                    if pt_angle > 0:
                        pt_angle -= 2 * math.pi
                    return -rot_rad <= pt_angle <= 0.1
                if pt_angle < 0:
                    pt_angle += 2 * math.pi
                return -0.1 <= pt_angle <= rot_rad

        return False

    def _selection_contains_item(self, candidate: dict) -> bool:
        """Return True if ``candidate`` (or its enclosing room/opening vertices) is selected."""
        ctype = candidate.get("type")
        cobj = candidate.get("object")
        for existing in self.selected_items:
            if existing.get("type") == ctype and self.same_selection(existing.get("object"), cobj):
                return True
        if ctype == "room" and getattr(cobj, "points", None):
            verts = [
                it["object"][1]
                for it in self.selected_items
                if it.get("type") == "vertex" and it["object"][0] is cobj
            ]
            if len(verts) >= len(cobj.points):
                return True
        if ctype == "floor_opening" and getattr(cobj, "points", None):
            verts = [
                it["object"][1]
                for it in self.selected_items
                if it.get("type") == "opening_vertex" and it["object"][0] is cobj
            ]
            if len(verts) >= len(cobj.points):
                return True
        return False

    def _handle_pointer_click(
            self,
            gesture: Gtk.GestureClick,
            n_press: int,
            x: float,
            y: float) -> None:
        """
        Handle pointer-tool clicks to select canvas items or begin wall-handle editing.

        Summary:
        - If the click is on a handle of an already-selected wall endpoint, start endpoint editing:
          sets self.editing_wall and self.editing_handle ("start" or "end"). The selection entry for
          this is {"type": "wall_handle", "object": (wall, handle_name)}.
        - Otherwise detect and select the nearest canvas object (wall segment or endpoint, room vertex,
          door, window, or polyline segment) using device-space thresholds and snapping-aware transforms.
        - Polyline selection entries include "identifier" and "_obj_id" when available to allow robust
          deletion/matching.
        - Small pointer movement between press and click is ignored to avoid accidental drags.
        - Supports multi-selection when Shift is held; without Shift selection is replaced.

        Args:
            gesture (Gtk.GestureClick): The gesture object for the click event.
            n_press (int): The number of presses (usually 1 for a single click).
            x (float): The x-coordinate of the click in widget coordinates.
            y (float): The y-coordinate of the click in widget coordinates.

        Returns:
            None
        """
        pixels_per_inch = getattr(self.config, "PIXELS_PER_INCH", 2.0)
        if hasattr(self, "click_start"):
            dx = x - self.click_start[0]
            dy = y - self.click_start[1]
            if math.hypot(dx, dy) > 5:
                return

        click_pt = (x, y)
        if self.config.DEBUG:
            print(f"DEBUG: Click at {click_pt}")
        if n_press == 2 and self._try_edit_chain_segment(x, y):
            return
        fixed_threshold = 10      # device pixels for walls
        vertex_threshold = 15     # device pixels for vertices
        best_dist = float('inf')
        selected_item = None

        # Clear transient editing states
        self.editing_wall = None
        self.editing_handle = None
        self.editing_stair = None
        self.editing_stair_handle = None
        self.editing_dimension = None
        self.editing_dimension_handle = None
        self.editing_dimension_chain = None
        self.editing_dimension_chain_handle = None
        self.editing_leader = None
        self.editing_leader_handle = None
        self.editing_polyline = None
        self.editing_polyline_handle = None
        self.editing_circle = None
        self.editing_circle_handle = None
        self.editing_arc = None
        self.editing_arc_handle = None
        self.editing_curved_wall = None
        self.editing_curved_wall_handle = None
        self.editing_roof_line = None
        self.editing_roof_line_handle = None
        self.editing_roof_line_roof = None

        # Check for wall handle clicks (for editing)
        T = self.zoom * pixels_per_inch
        in_group_fn = getattr(self, "is_object_in_group", lambda _obj: False)
        for item in self.selected_items:
            if item["type"] == "wall":
                wall = item["object"]
                if self.is_object_on_locked_layer(wall) or in_group_fn(wall):
                    continue
                for handle_name, pt in [
                        ("start", wall.start), ("end", wall.end)]:
                    pt_widget = (
                        (pt[0] * T) + self.offset_x,
                        (pt[1] * T) + self.offset_y
                    )
                    dist = math.hypot(
                        click_pt[0] - pt_widget[0],
                        click_pt[1] - pt_widget[1])
                    if dist < self.handle_radius:
                        # Start editing this wall's handle
                        self.editing_wall = wall
                        self.editing_handle = handle_name
                        selected_item = {
                            "type": "wall_handle", "object": (
                                wall, handle_name)}
                        
                        from ..Resources.tool_hints import TOOL_HINTS
                        self.update_hint(TOOL_HINTS["select_wall"])
                        break
                
                # Check for arc midpoint handle on curved walls
                if selected_item is None and wall.is_curved and wall.arc_center and wall.arc_radius:
                    cx, cy = wall.arc_center
                    radius = wall.arc_radius
                    start_angle = math.atan2(wall.start[1] - cy, wall.start[0] - cx)
                    end_angle = math.atan2(wall.end[1] - cy, wall.end[0] - cx)
                    
                    # Calculate midpoint angle (same logic as drawing)
                    angle_diff = end_angle - start_angle
                    while angle_diff > math.pi:
                        angle_diff -= 2 * math.pi
                    while angle_diff < -math.pi:
                        angle_diff += 2 * math.pi
                    
                    mid_angle = start_angle + angle_diff / 2
                    arc_mid_x = cx + radius * math.cos(mid_angle)
                    arc_mid_y = cy + radius * math.sin(mid_angle)
                    
                    arc_mid_widget = (
                        (arc_mid_x * T) + self.offset_x,
                        (arc_mid_y * T) + self.offset_y
                    )
                    dist = math.hypot(
                        click_pt[0] - arc_mid_widget[0],
                        click_pt[1] - arc_mid_widget[1])
                    if dist < self.handle_radius:
                        # Start editing this curved wall's arc
                        self.editing_curved_wall = wall
                        self.editing_curved_wall_handle = "arc_mid"
                        selected_item = {
                            "type": "curved_wall_handle", "object": (
                                wall, "arc_mid")}
                        self.update_hint("Drag to adjust arc curvature")
                        break
                        
            if selected_item:
                break

        # Check for dimension endpoint clicks (for editing)
        if selected_item is None:
            for item in self.selected_items:
                if item["type"] == "dimension":
                    dim = item["object"]
                    if self.is_object_on_locked_layer(dim) or in_group_fn(dim):
                        continue
                    offset = dim.offset

                    # Calculate perpendicular offset
                    dx = dim.end[0] - dim.start[0]
                    dy = dim.end[1] - dim.start[1]
                    length = math.hypot(dx, dy)
                    if length > 0:
                        px = -dy / length
                        py = dx / length
                    else:
                        px, py = 0, 0

                    # Dimension line endpoints (with offset applied)
                    dim_start = (
                        dim.start[0] + offset * px,
                        dim.start[1] + offset * py)
                    dim_end = (
                        dim.end[0] + offset * px,
                        dim.end[1] + offset * py)

                    for handle_name, pt in [
                            ("start", dim_start), ("end", dim_end)]:
                        pt_widget = (
                            (pt[0] * T) + self.offset_x,
                            (pt[1] * T) + self.offset_y
                        )
                        dist = math.hypot(
                            click_pt[0] - pt_widget[0],
                            click_pt[1] - pt_widget[1])
                        if dist < self.handle_radius:
                            # Start editing this dimension's endpoint
                            self.editing_dimension = dim
                            self.editing_dimension_handle = handle_name
                            self.editing_dimension_original_start = dim.start
                            self.editing_dimension_original_end = dim.end
                            selected_item = {
                                "type": "dimension_handle", "object": (
                                    dim, handle_name)}
                            break
                if selected_item:
                    break

        # Check for dimension chain handle clicks
        if selected_item is None:
            for item in self.selected_items:
                if item["type"] == "dimension_chain":
                    chain = item["object"]
                    if self.is_object_on_locked_layer(chain) or in_group_fn(chain):
                        continue
                    # Check point handles
                    for idx, pt in enumerate(getattr(chain, "points", [])):
                        pt_widget = ((pt[0] * T) + self.offset_x, (pt[1] * T) + self.offset_y)
                        if math.hypot(click_pt[0] - pt_widget[0], click_pt[1] - pt_widget[1]) < self.handle_radius:
                            self.editing_dimension_chain = chain
                            self.editing_dimension_chain_handle = ("point", idx)
                            selected_item = {"type": "dimension_chain", "object": chain}
                            break
                    if selected_item:
                        break
                    # Check offset handle (midpoint of chain line)
                    pts = getattr(chain, "points", [])
                    if len(pts) >= 2:
                        p0, p1 = pts[0], pts[1]
                        dx, dy = p1[0] - p0[0], p1[1] - p0[1]
                        blen = math.hypot(dx, dy)
                        if blen > 1e-4:
                            ux, uy = dx / blen, dy / blen
                            px, py = -uy, ux
                            projs = [(p[0] - p0[0]) * ux + (p[1] - p0[1]) * uy for p in pts]
                            mid_t = (min(projs) + max(projs)) / 2.0
                            h_pt = (p0[0] + mid_t * ux + chain.offset * px, p0[1] + mid_t * uy + chain.offset * py)
                            h_widget = ((h_pt[0] * T) + self.offset_x, (h_pt[1] * T) + self.offset_y)
                            if math.hypot(click_pt[0] - h_widget[0], click_pt[1] - h_widget[1]) < self.handle_radius:
                                self.editing_dimension_chain = chain
                                self.editing_dimension_chain_handle = ("offset", 0)
                                selected_item = {"type": "dimension_chain", "object": chain}
                                break
                if selected_item:
                    break

        # Check for leader callout handle clicks
        if selected_item is None:
            for item in self.selected_items:
                if item["type"] == "leader_callout":
                    callout = item["object"]
                    if self.is_object_on_locked_layer(callout) or in_group_fn(callout):
                        continue
                    for h_name, h_pos in [("tip", callout.tip), ("elbow", callout.elbow), ("shoulder", callout.shoulder)]:
                        h_widget = ((h_pos[0] * T) + self.offset_x, (h_pos[1] * T) + self.offset_y)
                        if math.hypot(click_pt[0] - h_widget[0], click_pt[1] - h_widget[1]) < self.handle_radius:
                            self.editing_leader = callout
                            self.editing_leader_handle = h_name
                            selected_item = {"type": "leader_callout", "object": callout}
                            break
                    if selected_item:
                        break

        # Check for polyline endpoint clicks (for editing)
        if selected_item is None:
            for item in self.selected_items:
                if item["type"] == "polyline":
                    poly = item["object"]
                    if self.is_object_on_locked_layer(poly) or in_group_fn(poly):
                        continue

                    for handle_name, pt in [
                            ("start", poly.start), ("end", poly.end)]:
                        pt_widget = (
                            (pt[0] * T) + self.offset_x,
                            (pt[1] * T) + self.offset_y
                        )
                        dist = math.hypot(
                            click_pt[0] - pt_widget[0],
                            click_pt[1] - pt_widget[1])
                        if dist < self.handle_radius:
                            # Start editing this polyline's endpoint
                            self.editing_polyline = poly
                            self.editing_polyline_handle = handle_name
                            selected_item = {
                                "type": "polyline_handle", "object": (
                                    poly, handle_name)}
                            break
                if selected_item:
                    break

        # Check for circle/arc handle clicks
        if selected_item is None:
            for item in self.selected_items:
                if item["type"] == "circle":
                    circle = item["object"]
                    if self.is_object_on_locked_layer(circle) or in_group_fn(circle):
                        continue
                        
                    # Radius handle
                    cx, cy = circle.center
                    handle_x = cx + circle.radius
                    handle_y = cy
                    
                    pt_widget = (
                        (handle_x * T) + self.offset_x,
                        (handle_y * T) + self.offset_y
                    )
                    dist = math.hypot(click_pt[0] - pt_widget[0], click_pt[1] - pt_widget[1])
                    
                    if dist < self.handle_radius:
                        self.editing_circle = circle
                        self.editing_circle_handle = "radius"
                        selected_item = {"type": "circle_handle", "object": (circle, "radius")}
                        break
                        
                elif item["type"] == "arc":
                    arc = item["object"]
                    if self.is_object_on_locked_layer(arc) or in_group_fn(arc):
                         continue
                         
                    # Check start/end/mid handles
                    cx, cy = arc.center
                    r = arc.radius
                    
                    handles = [
                        ("start", arc.start_angle),
                        ("end", arc.end_angle),
                        ("mid", (arc.start_angle + arc.end_angle)/2) # Approximation
                    ]
                    
                    for name, angle in handles:
                        hx = cx + r * math.cos(angle)
                        hy = cy + r * math.sin(angle)
                        
                        pt_widget = (
                            (hx * T) + self.offset_x,
                            (hy * T) + self.offset_y
                        )
                        dist = math.hypot(click_pt[0] - pt_widget[0], click_pt[1] - pt_widget[1])
                        
                        if dist < self.handle_radius:
                            self.editing_arc = arc
                            self.editing_arc_handle = name
                            selected_item = {"type": "arc_handle", "object": (arc, name)}
                            break
                    if selected_item:
                        break
                
                elif item["type"] == "stair":
                    stair = item["object"]
                    if self.is_object_on_locked_layer(stair) or in_group_fn(stair):
                        continue
                    
                    # Calculate handle positions in model space
                    sx, sy = stair.start_point
                    angle = stair.direction_angle
                    run = stair.total_run
                    
                    # Rotate Handle: (-12, 0) local
                    # Length Handle: (run + 12, 0) local
                    
                    cos_a = math.cos(angle)
                    sin_a = math.sin(angle)
                    
                    # Rotate Handle
                    rx = sx + (-12.0) * cos_a - (0) * sin_a
                    ry = sy + (-12.0) * sin_a + (0) * cos_a
                    
                    # Length Handle
                    lx = sx + (run + 12.0) * cos_a - (0) * sin_a
                    ly = sy + (run + 12.0) * sin_a + (0) * cos_a
                    
                    handles = [
                        ("rotate", (rx, ry))
                    ]
                    
                    for name, pt in handles:
                         pt_widget = (
                             (pt[0] * T) + self.offset_x,
                             (pt[1] * T) + self.offset_y
                         )
                         dist = math.hypot(click_pt[0] - pt_widget[0], click_pt[1] - pt_widget[1])
                         
                         if dist < self.handle_radius:
                             self.editing_stair = stair
                             self.editing_stair_handle = name
                             # Also store check info if needed
                             self.stair_edit_start_angle = angle
                             self.stair_edit_start_run = run
                             selected_item = {"type": "stair_handle", "object": (stair, name)}
                             break
                    if selected_item:
                        break
                        
                elif item["type"] == "arc":
                    arc = item["object"]
                    if self.is_object_on_locked_layer(arc):
                        continue
                    cx, cy = arc.center
                    
                    # Handles: start, end, mid
                    sx = cx + arc.radius * math.cos(arc.start_angle)
                    sy = cy + arc.radius * math.sin(arc.start_angle)
                    
                    ex = cx + arc.radius * math.cos(arc.end_angle)
                    ey = cy + arc.radius * math.sin(arc.end_angle)
                    
                    mid_angle = (arc.start_angle + arc.end_angle) / 2
                    mx = cx + arc.radius * math.cos(mid_angle)
                    my = cy + arc.radius * math.sin(mid_angle)
                    
                    handles = [("start", sx, sy), ("end", ex, ey), ("mid", mx, my)]
                    
                    for h_name, hx, hy in handles:
                        tx = (hx * T) + self.offset_x
                        ty = (hy * T) + self.offset_y
                        
                        dist = math.hypot(click_pt[0] - tx, click_pt[1] - ty)
                        if dist < self.handle_radius:
                            self.editing_arc = arc
                            self.editing_arc_handle = h_name
                            selected_item = {"type": "arc_handle", "object": (arc, h_name)}
                            break
                    if selected_item:
                        break

                elif item["type"] in ("roof", "roof_edge", "roof_vertex"):
                    roof_obj = item.get("roof") if item["type"] != "roof" else item.get("object")
                    if (
                        roof_obj is None
                        or not getattr(roof_obj, "is_polygon_roof", False)
                        or self.is_object_on_locked_layer(roof_obj)
                        or not self.is_object_on_visible_layer(roof_obj)
                        or in_group_fn(roof_obj)
                    ):
                        continue
                    fp_pts = roof_obj.footprint_points
                    handle_hit_r = max(getattr(self, "handle_radius", 10), 12)
                    best_v_dist = float("inf")
                    for v_idx, pt in enumerate(fp_pts):
                        pt_widget = ((pt[0] * T) + self.offset_x, (pt[1] * T) + self.offset_y)
                        dist_pt = math.hypot(click_pt[0] - pt_widget[0], click_pt[1] - pt_widget[1])
                        if dist_pt < handle_hit_r and dist_pt < best_v_dist:
                            best_v_dist = dist_pt
                            selected_item = {
                                "type": "roof_vertex",
                                "object": (roof_obj, v_idx),
                                "roof": roof_obj,
                            }
                    if selected_item:
                        break
                    edge_hit_r = max(fixed_threshold, 10.0)
                    best_e_dist = float("inf")
                    n_fp = len(fp_pts)
                    for e_idx in range(n_fp):
                        pa = ((fp_pts[e_idx][0] * T) + self.offset_x, (fp_pts[e_idx][1] * T) + self.offset_y)
                        pb = (
                            (fp_pts[(e_idx + 1) % n_fp][0] * T) + self.offset_x,
                            (fp_pts[(e_idx + 1) % n_fp][1] * T) + self.offset_y,
                        )
                        dist_e = self._point_to_segment_distance(click_pt, pa, pb)
                        if dist_e < edge_hit_r and dist_e < best_e_dist:
                            best_e_dist = dist_e
                            selected_item = {
                                "type": "roof_edge",
                                "object": (roof_obj, e_idx),
                                "roof": roof_obj,
                            }
                    if selected_item:
                        break

                elif item["type"] == "roof_line":
                    rline = item["object"]
                    roof_obj = item.get("roof")
                    if roof_obj is not None and in_group_fn(roof_obj):
                        continue
                    for handle_name, pt in [("start", rline.start), ("end", rline.end)]:
                        pt_widget = (
                            (pt[0] * T) + self.offset_x,
                            (pt[1] * T) + self.offset_y
                        )
                        dist = math.hypot(click_pt[0] - pt_widget[0], click_pt[1] - pt_widget[1])
                        if dist < self.handle_radius:
                            self.editing_roof_line = rline
                            self.editing_roof_line_handle = handle_name
                            self.editing_roof_line_roof = item.get("roof")
                            selected_item = {"type": "roof_line_handle", "object": (rline, handle_name), "roof": item.get("roof")}
                            break
                    if selected_item:
                        break

        # Prioritize vertex handles of already-selected floor openings and rooms over surrounding walls.
        if selected_item is None:
            handle_hit_r = max(getattr(self, "handle_radius", 10), 12)
            selected_openings = []
            selected_rooms = []
            for item in self.selected_items:
                itype = item.get("type")
                obj = item.get("object")
                if itype == "floor_opening" and obj is not None:
                    if obj not in selected_openings:
                        selected_openings.append(obj)
                elif itype == "opening_vertex" and isinstance(obj, tuple) and len(obj) == 2:
                    if obj[0] not in selected_openings:
                        selected_openings.append(obj[0])
                elif itype == "room" and obj is not None:
                    if obj not in selected_rooms:
                        selected_rooms.append(obj)
                elif itype == "vertex" and isinstance(obj, tuple) and len(obj) == 2:
                    if obj[0] not in selected_rooms:
                        selected_rooms.append(obj[0])

            best_handle_dist = float("inf")
            for opening in selected_openings:
                blocked = any((
                    self.is_object_on_locked_layer(opening),
                    not self.is_object_on_visible_layer(opening),
                    in_group_fn(opening),
                ))
                if blocked:
                    continue
                for idx, pt in enumerate(getattr(opening, "points", [])):
                    pt_widget = ((pt[0] * T) + self.offset_x, (pt[1] * T) + self.offset_y)
                    dist_pt = math.hypot(click_pt[0] - pt_widget[0], click_pt[1] - pt_widget[1])
                    if dist_pt < handle_hit_r and dist_pt < best_handle_dist:
                        best_handle_dist = dist_pt
                        selected_item = {"type": "opening_vertex", "object": (opening, idx)}

            if selected_item is None:
                best_handle_dist = float("inf")
                for room in selected_rooms:
                    blocked = any((
                        self.is_object_on_locked_layer(room),
                        not self.is_object_on_visible_layer(room),
                        in_group_fn(room),
                    ))
                    if blocked:
                        continue
                    for idx, pt in enumerate(getattr(room, "points", [])):
                        pt_widget = ((pt[0] * T) + self.offset_x, (pt[1] * T) + self.offset_y)
                        dist_pt = math.hypot(click_pt[0] - pt_widget[0], click_pt[1] - pt_widget[1])
                        if dist_pt < handle_hit_r and dist_pt < best_handle_dist:
                            best_handle_dist = dist_pt
                            selected_item = {"type": "vertex", "object": (room, idx)}

        # T = self.zoom * pixels_per_inch
        if selected_item is None:
            for wall_set in self.wall_sets:
                for wall in wall_set:
                    if self.is_object_on_locked_layer(
                            wall) or not self.is_object_on_visible_layer(wall):
                        continue
                    hit_dist = self._hit_test_wall_widget(
                        click_pt, wall, T, fixed_threshold
                    )
                    if hit_dist is not None and hit_dist < best_dist:
                        best_dist = hit_dist
                        selected_item = {"type": "wall", "object": wall}

        for opening in getattr(self, "floor_openings", []):
            if self.is_object_on_locked_layer(opening) or not self.is_object_on_visible_layer(opening):
                continue
            for idx, pt in enumerate(opening.points):
                pt_widget = (
                    (pt[0] * T) + self.offset_x,
                    (pt[1] * T) + self.offset_y,
                )
                dist_pt = math.hypot(click_pt[0] - pt_widget[0],
                                     click_pt[1] - pt_widget[1])
                if dist_pt < vertex_threshold and dist_pt < best_dist:
                    best_dist = dist_pt
                    selected_item = {"type": "opening_vertex", "object": (opening, idx)}
                    from ..Resources.tool_hints import TOOL_HINTS
                    self.update_hint(TOOL_HINTS["select_floor_opening"])

        for room in self.rooms:
            if self.is_object_on_locked_layer(
                    room) or not self.is_object_on_visible_layer(room):
                continue
            for idx, pt in enumerate(room.points):
                pt_widget = (
                    (pt[0] * T) + self.offset_x,
                    (pt[1] * T) + self.offset_y
                )
                dist_pt = math.hypot(click_pt[0] - pt_widget[0],
                                     click_pt[1] - pt_widget[1])
                if dist_pt < vertex_threshold and dist_pt < best_dist:
                    best_dist = dist_pt
                    selected_item = {"type": "vertex", "object": (room, idx)}
                    
                    from ..Resources.tool_hints import TOOL_HINTS
                    self.update_hint(TOOL_HINTS["select_room"])

        # Check for clicks on room edges (between vertices) - double-click to
        # insert vertex
        edge_threshold = 10  # device pixels for edge detection
        if n_press == 2 and selected_item is None:  # Only on double-click, and if not clicking on a vertex
            for opening in getattr(self, "floor_openings", []):
                blocked = any((
                    self.is_object_on_locked_layer(opening),
                    not self.is_object_on_visible_layer(opening),
                    in_group_fn(opening),
                ))
                if blocked:
                    continue
                num_pts = len(opening.points)
                for i in range(num_pts):
                    p1 = opening.points[i]
                    p2 = opening.points[(i + 1) % num_pts]
                    p1_widget = ((p1[0] * T) + self.offset_x, (p1[1] * T) + self.offset_y)
                    p2_widget = ((p2[0] * T) + self.offset_x, (p2[1] * T) + self.offset_y)
                    if self.distance_point_to_segment(click_pt, p1_widget, p2_widget) < edge_threshold:
                        new_x, new_y = self.device_to_model(x, y, pixels_per_inch)
                        opening.points.insert(i + 1, (new_x, new_y))
                        selected_item = {"type": "opening_vertex", "object": (opening, i + 1)}
                        from ..geometry.room_holes import sync_stair_holes
                        sync_stair_holes(self)
                        self.save_state()
                        break
                if selected_item:
                    break

        if n_press == 2 and selected_item is None:  # Only on double-click, and if not clicking on a vertex
            for room in self.rooms:
                blocked = any((
                    self.is_object_on_locked_layer(room),
                    not self.is_object_on_visible_layer(room),
                    in_group_fn(room),
                ))
                if blocked:
                    continue
                num_pts = len(room.points)
                for i in range(num_pts):
                    # Get edge from point i to point (i+1) % num_pts (closed
                    # polygon)
                    p1 = room.points[i]
                    p2 = room.points[(i + 1) % num_pts]

                    # Convert to widget coordinates
                    p1_widget = (
                        (p1[0] * T) + self.offset_x,
                        (p1[1] * T) + self.offset_y)
                    p2_widget = (
                        (p2[0] * T) + self.offset_x,
                        (p2[1] * T) + self.offset_y)

                    # Check distance from click to this edge
                    dist = self.distance_point_to_segment(
                        click_pt, p1_widget, p2_widget)

                    if dist < edge_threshold:
                        # Convert click to model coordinates for new vertex
                        new_x, new_y = self.device_to_model(
                            x, y, pixels_per_inch)

                        # Insert new point at position (i+1) in the points list
                        room.points.insert(i + 1, (new_x, new_y))

                        # Select the new vertex for immediate editing
                        selected_item = {
                            "type": "vertex", "object": (
                                room, i + 1)}

                        print(f"Inserted new room vertex at ({new_x:.1f}, {new_y:.1f})")
                        self.save_state()
                        break
                if selected_item:
                    break


        for door_item in self.doors:
            wall, door, ratio = door_item

            # Skip invalid entries or restricted layers
            if wall is None:
                continue
            if self.is_object_on_locked_layer(
                    door) or not self.is_object_on_visible_layer(door) or not self.is_object_on_visible_layer(wall):
                continue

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
            n = (-p[0], -p[1]) if door.swing == "left" else (p[0], p[1])
            w = door.width
            t = self.config.DEFAULT_WALL_WIDTH
            H_start = (H[0] - (w / 2) * d[0], H[1] - (w / 2) * d[1])
            H_end = (H[0] + (w / 2) * d[0], H[1] + (w / 2) * d[1])
            P1 = (H_start[0] - (t / 2) * p[0], H_start[1] - (t / 2) * p[1])
            P2 = (H_start[0] + (t / 2) * p[0], H_start[1] + (t / 2) * p[1])
            P3 = (H_end[0] + (t / 2) * p[0], H_end[1] + (t / 2) * p[1])
            P4 = (H_end[0] - (t / 2) * p[0], H_end[1] - (t / 2) * p[1])
            P1_dev = self.model_to_device(P1[0], P1[1], pixels_per_inch)
            P2_dev = self.model_to_device(P2[0], P2[1], pixels_per_inch)
            P3_dev = self.model_to_device(P3[0], P3[1], pixels_per_inch)
            P4_dev = self.model_to_device(P4[0], P4[1], pixels_per_inch)
            door_poly = [P1_dev, P2_dev, P3_dev, P4_dev]
            if self._point_in_polygon(click_pt, door_poly):
                # print("Door selected")
                selected_item = {"type": "door", "object": door_item}
                break  # Exit loop
        # Check windows
        for window_item in self.windows:
            wall, window, ratio = window_item

            # Skip invalid entries or restricted layers
            if wall is None:
                continue
            if self.is_object_on_locked_layer(
                    window) or not self.is_object_on_visible_layer(window) or not self.is_object_on_visible_layer(wall):
                continue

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
            P1 = (H_start[0] - (t / 2) * p[0], H_start[1] - (t / 2) * p[1])
            P2 = (H_start[0] + (t / 2) * p[0], H_start[1] + (t / 2) * p[1])
            P3 = (H_end[0] + (t / 2) * p[0], H_end[1] + (t / 2) * p[1])
            P4 = (H_end[0] - (t / 2) * p[0], H_end[1] - (t / 2) * p[1])
            P1_dev = self.model_to_device(P1[0], P1[1], pixels_per_inch)
            P2_dev = self.model_to_device(P2[0], P2[1], pixels_per_inch)
            P3_dev = self.model_to_device(P3[0], P3[1], pixels_per_inch)
            P4_dev = self.model_to_device(P4[0], P4[1], pixels_per_inch)
            window_poly = [P1_dev, P2_dev, P3_dev, P4_dev]
            if self._point_in_polygon(click_pt, window_poly):
                # print("Window selected")
                selected_item = {"type": "window", "object": window_item}
                break

        for poly_list in self.polyline_sets:
            for pl in poly_list:
                if self.is_object_on_locked_layer(
                        pl) or not self.is_object_on_visible_layer(pl):
                    continue
                # transform endpoints from model to widget coords
                p1 = self.model_to_device(
                    pl.start[0], pl.start[1], pixels_per_inch)
                p2 = self.model_to_device(
                    pl.end[0], pl.end[1], pixels_per_inch)
                # distance from click to segment
                if self.distance_point_to_segment(
                        click_pt, p1, p2) < fixed_threshold:
                    selected_item = {
                        "type": "polyline",
                        "object": pl,
                        "identifier": getattr(pl, "identifier", None),
                        "_obj_id": id(pl)
                    }
                    break
            if selected_item:
                break

        # Check Texts
        if selected_item is None:
            for text in self.texts:
                if self.is_object_on_locked_layer(
                        text) or not self.is_object_on_visible_layer(text):
                    continue
                # Text hit test: check if click is within bounding box
                # text.x, text.y is top-left in model space
                # text.width, text.height are dimensions in model space
                # (inches)

                x_dev, y_dev = self.model_to_device(
                    text.x, text.y, pixels_per_inch)
                w_dev = text.width * T
                h_dev = text.height * T

                # Simple AABB check
                if (x_dev <= click_pt[0] <= x_dev +
                    w_dev) and (y_dev <= click_pt[1] <= y_dev +
                                h_dev):
                    selected_item = {"type": "text", "object": text}
                    break

        # Check Dimensions
        if selected_item is None:
            for dimension in self.dimensions:
                if self.is_object_on_locked_layer(
                        dimension) or not self.is_object_on_visible_layer(dimension):
                    continue
                # Check if click is near the dimension line
                # Calculate dimension line position
                dim_type = str(getattr(dimension, "dimension_type", "linear") or "linear")
                if dim_type in ("radial", "diameter"):
                    from ..geometry.annotations import radial_dimension_geometry

                    _c, p_start, _p_end, p_tip, _r = radial_dimension_geometry(dimension)
                    dim_start_dev = self.model_to_device(p_start[0], p_start[1], pixels_per_inch)
                    dim_end_dev = self.model_to_device(p_tip[0], p_tip[1], pixels_per_inch)
                    dist = self.distance_point_to_segment(
                        click_pt, dim_start_dev, dim_end_dev
                    )
                    if dist < fixed_threshold:
                        selected_item = {"type": "dimension", "object": dimension}
                        break
                    continue

                start = dimension.start
                end = dimension.end
                offset = dimension.offset

                dx = end[0] - start[0]
                dy = end[1] - start[1]
                length = math.hypot(dx, dy)

                if length == 0:
                    continue

                # Perpendicular unit vector
                ux = dx / length
                uy = dy / length
                px = -uy
                py = ux

                # Dimension line endpoints
                dim_start = (start[0] + offset * px, start[1] + offset * py)
                dim_end = (end[0] + offset * px, end[1] + offset * py)

                # Convert to device coordinates
                dim_start_dev = self.model_to_device(
                    dim_start[0], dim_start[1], pixels_per_inch)
                dim_end_dev = self.model_to_device(
                    dim_end[0], dim_end[1], pixels_per_inch)

                # Check distance to dimension line
                dist = self.distance_point_to_segment(
                    click_pt, dim_start_dev, dim_end_dev)
                if dist < fixed_threshold:
                    selected_item = {"type": "dimension", "object": dimension}
                    break

        # Check Dimension Chains
        if selected_item is None:
            for chain in getattr(self, "dimension_chains", []):
                if self.is_object_on_locked_layer(chain) or not self.is_object_on_visible_layer(chain):
                    continue
                pts = getattr(chain, "points", [])
                if len(pts) < 2:
                    continue
                p0, p1 = pts[0], pts[1]
                dx, dy = p1[0] - p0[0], p1[1] - p0[1]
                blen = math.hypot(dx, dy)
                if blen < 1e-4:
                    continue
                ux, uy = dx / blen, dy / blen
                px, py = -uy, ux
                offset = getattr(chain, "offset", 18.0)
                s_off = 1.0 if offset >= 0 else -1.0
                witness_overhang = getattr(chain, "witness_overhang", 6.0)
                summary_active = getattr(chain, "summary_dimension", True)
                summary_offset = getattr(chain, "summary_offset", 16.0)
                sum_off = offset + s_off * summary_offset

                # Check anchor points
                hit_chain = False
                for pt in pts:
                    pt_dev = self.model_to_device(pt[0], pt[1], pixels_per_inch)
                    if math.hypot(click_pt[0] - pt_dev[0], click_pt[1] - pt_dev[1]) < fixed_threshold:
                        selected_item = {"type": "dimension_chain", "object": chain}
                        hit_chain = True
                        break
                if hit_chain:
                    break

                # Project points onto baseline
                projected = []
                for pt in pts:
                    t = (pt[0] - p0[0]) * ux + (pt[1] - p0[1]) * uy
                    projected.append((t, pt))
                projected.sort(key=lambda item: item[0])
                unique_proj = []
                for t, pt in projected:
                    if not unique_proj or abs(t - unique_proj[-1][0]) > 0.01:
                        unique_proj.append((t, pt))
                if len(unique_proj) < 2:
                    continue

                t_min, t_max = unique_proj[0][0], unique_proj[-1][0]
                c_start = (p0[0] + t_min * ux + offset * px, p0[1] + t_min * uy + offset * py)
                c_end = (p0[0] + t_max * ux + offset * px, p0[1] + t_max * uy + offset * py)
                c_start_dev = self.model_to_device(c_start[0], c_start[1], pixels_per_inch)
                c_end_dev = self.model_to_device(c_end[0], c_end[1], pixels_per_inch)
                if self.distance_point_to_segment(click_pt, c_start_dev, c_end_dev) < fixed_threshold:
                    selected_item = {"type": "dimension_chain", "object": chain}
                    break

                if summary_active:
                    s_start = (p0[0] + t_min * ux + sum_off * px, p0[1] + t_min * uy + sum_off * py)
                    s_end = (p0[0] + t_max * ux + sum_off * px, p0[1] + t_max * uy + sum_off * py)
                    s_start_dev = self.model_to_device(s_start[0], s_start[1], pixels_per_inch)
                    s_end_dev = self.model_to_device(s_end[0], s_end[1], pixels_per_inch)
                    if self.distance_point_to_segment(click_pt, s_start_dev, s_end_dev) < fixed_threshold:
                        selected_item = {"type": "dimension_chain", "object": chain}
                        break

                # Check witness lines
                for i, (t, pt) in enumerate(unique_proj):
                    d_pt = (p0[0] + t * ux + offset * px, p0[1] + t * uy + offset * py)
                    if summary_active and (i == 0 or i == len(unique_proj) - 1):
                        w_end = (p0[0] + t * ux + (sum_off + witness_overhang * s_off) * px,
                                 p0[1] + t * uy + (sum_off + witness_overhang * s_off) * py)
                    else:
                        w_end = (d_pt[0] + witness_overhang * s_off * px, d_pt[1] + witness_overhang * s_off * py)
                    pt_dev = self.model_to_device(pt[0], pt[1], pixels_per_inch)
                    w_end_dev = self.model_to_device(w_end[0], w_end[1], pixels_per_inch)
                    if self.distance_point_to_segment(click_pt, pt_dev, w_end_dev) < fixed_threshold:
                        selected_item = {"type": "dimension_chain", "object": chain}
                        hit_chain = True
                        break
                if hit_chain:
                    break

        # Check Leader Callouts
        if selected_item is None:
            for callout in getattr(self, "leader_callouts", []):
                if self.is_object_on_locked_layer(callout) or not self.is_object_on_visible_layer(callout):
                    continue
                tip_dev = self.model_to_device(callout.tip[0], callout.tip[1], pixels_per_inch)
                elbow_dev = self.model_to_device(callout.elbow[0], callout.elbow[1], pixels_per_inch)
                shoulder_dev = self.model_to_device(callout.shoulder[0], callout.shoulder[1], pixels_per_inch)

                if self.distance_point_to_segment(click_pt, tip_dev, elbow_dev) < fixed_threshold:
                    selected_item = {"type": "leader_callout", "object": callout}
                    break
                if self.distance_point_to_segment(click_pt, elbow_dev, shoulder_dev) < fixed_threshold:
                    selected_item = {"type": "leader_callout", "object": callout}
                    break
                if math.hypot(click_pt[0] - shoulder_dev[0], click_pt[1] - shoulder_dev[1]) < fixed_threshold * 2:
                    selected_item = {"type": "leader_callout", "object": callout}
                    break

        # Check Circles
        if selected_item is None:
            for circle in self.circles:
                if self.is_object_on_locked_layer(circle) or not self.is_object_on_visible_layer(circle):
                    continue
                    
                center_widget = self.model_to_device(circle.center[0], circle.center[1], pixels_per_inch)
                radius_widget = circle.radius * T # T = zoom * ppi
                
                dist = math.hypot(click_pt[0] - center_widget[0], click_pt[1] - center_widget[1])
                
                # Check if click is near the circle edge (within threshold)
                dist_to_edge = abs(dist - radius_widget)
                if dist_to_edge < fixed_threshold:
                    selected_item = {"type": "circle", "object": circle}
                    break

        # Check Arcs
        if selected_item is None:
            for arc in self.arcs:
                if self.is_object_on_locked_layer(arc) or not self.is_object_on_visible_layer(arc):
                    continue
                    
                center_widget = self.model_to_device(arc.center[0], arc.center[1], pixels_per_inch)
                radius_widget = arc.radius * T
                
                dist = math.hypot(click_pt[0] - center_widget[0], click_pt[1] - center_widget[1])
                dist_to_edge = abs(dist - radius_widget)
                
                if dist_to_edge < fixed_threshold:
                    # Check angle
                    angle = math.atan2(click_pt[1] - center_widget[1], click_pt[0] - center_widget[0])
                    # Normalize to 0-2PI relative to start angle?
                    # arc.start_angle / end_angle are in radians.
                    # Need to check if 'angle' is between start and end in the arc's direction (CCW/CW)
                    # We store arcs as CCW from start to end (see previous step decision)
                    # OR we just check if angle is in [start, end] range normalized
                    
                    angle_norm = self.normalize_angle(angle)
                    start_norm = self.normalize_angle(arc.start_angle)
                    end_norm = self.normalize_angle(arc.end_angle)
                    
                    # Logic: if start < end, then angle must be in [start, end]
                    # if start > end (crosses 0), then angle > start OR angle < end
                    
                    in_angle = False
                    if start_norm < end_norm:
                        if start_norm <= angle_norm <= end_norm:
                            in_angle = True
                    else:
                        if angle_norm >= start_norm or angle_norm <= end_norm:
                            in_angle = True
                            
                    if in_angle:
                        selected_item = {"type": "arc", "object": arc}
                        break

        # Check Roofs
        if selected_item is None:
            for roof in getattr(self, 'roofs', []):
                 if self.is_object_on_locked_layer(roof) or not self.is_object_on_visible_layer(roof):
                     continue
                 
                 # First check individual roof lines (manual and solved lines)
                 all_roof_lines = (roof.solved_lines or []) + (roof.manual_lines or [])
                 for rline in all_roof_lines:
                     p1_dev = self.model_to_device(rline.start[0], rline.start[1], pixels_per_inch)
                     p2_dev = self.model_to_device(rline.end[0], rline.end[1], pixels_per_inch)
                     if self.distance_point_to_segment(click_pt, p1_dev, p2_dev) < fixed_threshold:
                         selected_item = {"type": "roof_line", "object": rline, "roof": roof}
                         self.update_hint("Click to select roof line")
                         break
                 if selected_item:
                     break


        # Check Stairs
        if selected_item is None:
            T = self.zoom * pixels_per_inch
            mx = (click_pt[0] - self.offset_x) / T
            my = (click_pt[1] - self.offset_y) / T
            for stair in getattr(self, 'stairs', []):
                if self.is_object_on_locked_layer(stair) or not self.is_object_on_visible_layer(stair):
                    continue
                if self._hit_test_stair_at_point(stair, mx, my):
                    selected_item = {"type": "stair", "object": stair}
                    self.update_hint("Click to select stair")
                    break

        # Check for click inside columns / posts before beams, fixtures, and rooms
        if selected_item is None:
            model_pt = self.device_to_model(x, y, pixels_per_inch)
            mx, my = model_pt
            col_tol = 4.0 / max(0.1, T)
            for col in getattr(self, "columns", []):
                if self.is_object_on_locked_layer(col) or not self.is_object_on_visible_layer(col):
                    continue
                if hasattr(col, "point_inside") and col.point_inside(mx, my, tolerance=col_tol):
                    selected_item = {"type": "column", "object": col}
                    break

        # Check for click inside beams before fixtures and rooms
        if selected_item is None:
            model_pt = self.device_to_model(x, y, pixels_per_inch)
            mx, my = model_pt
            beam_tol = max(3.0, 6.0 / max(0.1, T))
            for beam in getattr(self, "beams", []):
                if self.is_object_on_locked_layer(beam) or not self.is_object_on_visible_layer(beam):
                    continue
                if hasattr(beam, "point_inside") and beam.point_inside(mx, my, tolerance=beam_tol):
                    selected_item = {"type": "beam", "object": beam}
                    break

        # Check for click inside railings before fixtures and rooms
        if selected_item is None:
            model_pt = self.device_to_model(x, y, pixels_per_inch)
            mx, my = model_pt
            rail_tol = max(3.0, 6.0 / max(0.1, T))
            for rail in getattr(self, "railings", []):
                is_locked = self.is_object_on_locked_layer(rail)
                is_vis = self.is_object_on_visible_layer(rail)
                if is_locked or not is_vis:
                    continue
                if hasattr(rail, "point_inside") and rail.point_inside(mx, my, tolerance=rail_tol):
                    selected_item = {"type": "railing", "object": rail}
                    break

        # Check for click inside fixture / cabinet / appliance (upper/countertop first) before floor openings and rooms
        if selected_item is None:
            model_pt = self.device_to_model(x, y, pixels_per_inch)
            mx, my = model_pt
            ordered = sorted(
                getattr(self, "fixtures", []),
                key=lambda f: (2 if getattr(f, "is_upper", False) else (1 if getattr(f, "mount_surface", "") == "countertop" else 0)),
                reverse=True,
            )
            for fix in ordered:
                if self.is_object_on_locked_layer(fix) or not self.is_object_on_visible_layer(fix):
                    continue
                if hasattr(fix, "point_inside") and fix.point_inside(mx, my):
                    selected_item = {"type": "fixture", "object": fix}
                    from ..Resources.tool_hints import TOOL_HINTS
                    self.update_hint(TOOL_HINTS["select_fixture"])
                    break

        # Check for click inside manual floor opening before checking rooms beneath it
        if selected_item is None:
            for opening in getattr(self, "floor_openings", []):
                if self.is_object_on_locked_layer(opening) or not self.is_object_on_visible_layer(opening):
                    continue
                poly_widget = [
                    ((pt[0] * T) + self.offset_x, (pt[1] * T) + self.offset_y)
                    for pt in opening.points
                ]
                if self._point_in_polygon(click_pt, poly_widget):
                    selected_item = {"type": "floor_opening", "object": opening}
                    from ..Resources.tool_hints import TOOL_HINTS
                    self.update_hint(TOOL_HINTS["select_floor_opening"])
                    break

        # Check for click inside room (for whole-room dragging) - checked after discrete objects
        if selected_item is None:
            for room in self.rooms:
                if self.is_object_on_locked_layer(
                        room) or not self.is_object_on_visible_layer(room):
                    continue
                # Convert room points to widget coordinates
                poly_widget = [
                    ((pt[0] * T) + self.offset_x, (pt[1] * T) + self.offset_y)
                    for pt in room.points
                ]
                if self._point_in_polygon(click_pt, poly_widget):
                    selected_item = {"type": "room", "object": room}
                    from ..Resources.tool_hints import TOOL_HINTS
                    self.update_hint(TOOL_HINTS["select_room"])
                    break

        # Roof surface is a large filled area that covers the whole building, so it is
        # hit-tested last; otherwise it would swallow clicks on everything beneath it.
        if selected_item is None:
            for roof in getattr(self, 'roofs', []):
                if self.is_object_on_locked_layer(roof) or not self.is_object_on_visible_layer(roof):
                    continue
                if not getattr(roof, 'outline_points', None):
                    continue
                poly_widget = [
                    self.model_to_device(pt[0], pt[1], pixels_per_inch)
                    for pt in roof.outline_points
                ]
                if self._point_in_polygon(click_pt, poly_widget):
                    selected_item = {"type": "roof", "object": roof}
                    self.update_hint("Click to select roof")
                    break

        event = gesture.get_current_event()
        state = event.get_modifier_state() if hasattr(
            event, "get_modifier_state") else event.state
        shift_pressed = bool(state & Gdk.ModifierType.SHIFT_MASK)

        self._last_pressed_item = selected_item
        self._pending_single_select_item = None

        if selected_item:
            # If the clicked object belongs to an ObjectGroup, select/toggle the entire group as a unit
            clicked_group = None
            if (
                not str(selected_item.get("type", "")).endswith("_handle")
                and hasattr(self, "get_group_for_selection_item")
            ):
                clicked_group = self.get_group_for_selection_item(selected_item)

            if clicked_group is not None:
                if shift_pressed:
                    # Toggle the entire group
                    members = self.get_group_members(clicked_group)
                    any_selected = any(self._is_in_selected_items(m_obj) for _, m_obj in members)
                    if any_selected:
                        self.deselect_group(clicked_group, emit_signal=False)
                    else:
                        self.select_group(clicked_group, extend=True, emit_signal=False)
                else:
                    self.select_group(clicked_group, extend=False, emit_signal=False)
            elif shift_pressed:
                # Check if item is already selected
                existing_idx = None
                for i, existing in enumerate(self.selected_items):
                    if self.same_selection(existing["object"], selected_item["object"]):
                        existing_idx = i
                        break
                if existing_idx is not None:
                    # Remove from selection (toggle off)
                    self.selected_items.pop(existing_idx)
                else:
                    # Add to selection
                    self.selected_items.append(selected_item)
            else:
                # Preserve multi-selection when pressing an already-selected item so dragging
                # moves all selected objects; release without drag collapses to that item.
                if len(self.selected_items) > 1 and self._selection_contains_item(selected_item):
                    self._pending_single_select_item = selected_item
                else:
                    self.selected_items = [selected_item]
        else:
            if not shift_pressed:
                self.selected_items = []
                
        # Update generic selection hint if an item was selected but no specific hint set yet
        if self.tool_mode == "design_roof":
             from ..Resources.tool_hints import TOOL_HINTS
             self.update_hint(TOOL_HINTS["design_roof"])
        elif selected_item and not shift_pressed: 
             # We might want more specific hints based on type, but for now generic:
             from ..Resources.tool_hints import TOOL_HINTS
             if selected_item["type"] == "wall":
                  self.update_hint(TOOL_HINTS["select_wall"])
             elif selected_item["type"] == "room":
                  self.update_hint(TOOL_HINTS["select_room"])
             elif selected_item["type"] in ("floor_opening", "opening_vertex"):
                  self.update_hint(TOOL_HINTS["select_floor_opening"])
             elif selected_item["type"] == "fixture":
                  self.update_hint(TOOL_HINTS["select_fixture"])
             elif selected_item["type"] == "column":
                  self.update_hint(
                      TOOL_HINTS.get(
                          "select_column",
                          "Drag to move column | R/handle to rotate | Delete to remove",
                      )
                  )
             elif selected_item["type"] == "beam":
                  self.update_hint(
                      TOOL_HINTS.get(
                          "select_beam",
                          "Drag beam to move | Drag endpoint handle to resize/snap | Delete to remove",
                      )
                  )
             else:
                  self.update_hint(TOOL_HINTS["select_object"])
        elif not selected_item:
             # Reset to pointer hint if nothing selected
             from ..Resources.tool_hints import TOOL_HINTS
             self.update_hint(TOOL_HINTS["pointer"])

        if all((
            self.tool_mode != "design_roof",
            selected_item,
            not shift_pressed,
            isinstance(selected_item, dict) and selected_item.get("type") == "railing",
        )):
            from ..Resources.tool_hints import TOOL_HINTS
            self.update_hint(
                TOOL_HINTS.get(
                    "select_railing",
                    "Drag railing to move | Drag endpoint handle to resize/snap | Delete to remove",
                )
            )

        self.emit('selection-changed', self.selected_items)
        self.queue_draw()

    def on_drag_begin(
            self,
            gesture: Gtk.Gesture,
            start_x: float,
            start_y: float) -> None:
        """
        Handle the beginning of a drag gesture on the canvas.

        This method is called when the user starts dragging with the mouse or pointer.
        It initializes state for either panning (moving the canvas view) or box selection
        (selecting multiple items with a rectangular area), depending on the current tool mode.
        For box selection, it also checks if the Shift key is held to extend the selection.

        Args:
            gesture (Gtk.Gesture): The gesture object for the drag event.
            start_x (float): The x-coordinate where the drag started.
            start_y (float): The y-coordinate where the drag started.

        Returns:
            None
        """
        pixels_per_inch = getattr(self.config, "PIXELS_PER_INCH", 2.0)

        # Ensure press selection & handle detection run even if drag-begin fires
        # before GestureClick.pressed, without prematurely claiming the event.
        self._drag_threshold_reached = False
        event = (
            gesture.get_current_event()
            if gesture is not None and hasattr(gesture, "get_current_event")
            else None
        )
        if hasattr(self, "_press_event_token"):
            press_token = self._press_event_token(event, start_x, start_y)
        else:
            press_token = ("obj", id(event)) if event is not None else None
        if self.tool_mode in ("pointer", "design_roof"):
            if press_token is None or getattr(self, "_last_handled_press_token", None) != press_token:
                self.on_click_pressed(gesture, 1, start_x, start_y)

        # Always initialize drag start coordinates
        self.drag_start_x = start_x
        self.drag_start_y = start_y

        if getattr(self, "dragging_compass", False) or self._hit_test_compass(start_x, start_y):
            self.dragging_compass = True
            self._compass_drag_moved = False
            self._compass_click_consumed = True
            return

        if self.tool_mode in ("move_blueprint", "straighten_blueprint"):
            self._blueprint_drag_begin(start_x, start_y)
            return

        # If we already entered handle-editing or group-rotating on press, don't overwrite
        # box_select_start.
        if getattr(self, "rotating_group", None) or \
           getattr(self, "scaling_group", None) or \
           getattr(self, "rotating_fixture", None) or \
           (getattr(self, "editing_wall", None) and getattr(self, "editing_handle", None)) or \
           (getattr(self, "editing_curved_wall", None) and getattr(self, "editing_curved_wall_handle", None)) or \
           (getattr(self, "editing_dimension", None) and getattr(self, "editing_dimension_handle", None)) or \
           (getattr(self, "editing_circle", None) and getattr(self, "editing_circle_handle", None)) or \
           (getattr(self, "editing_arc", None) and getattr(self, "editing_arc_handle", None)) or \
           (getattr(self, "editing_roof_line", None) and getattr(self, "editing_roof_line_handle", None)) or \
           (getattr(self, "editing_polyline", None) and getattr(self, "editing_polyline_handle", None)) or \
           (getattr(self, "editing_beam", None) and getattr(self, "editing_beam_handle", None)) or \
           (getattr(self, "editing_railing", None) and getattr(self, "editing_railing_handle", None)) or \
           (getattr(self, "editing_stair", None) and getattr(self, "editing_stair_handle", None)) or \
           (getattr(self, "editing_dimension_chain", None) and getattr(self, "editing_dimension_chain_handle", None)) or \
           (getattr(self, "editing_leader", None) and getattr(self, "editing_leader_handle", None)):
            
            # Initializing drag start coordinates for calculating drag offset
            self.drag_start_x = start_x
            self.drag_start_y = start_y

            # Keep box_select_start set by on_click_pressed (model coords of endpoint).
            # No further initialization required for editing; on_drag_update
            # will handle motion.
            return

        if self.tool_mode == "panning":
            self.drag_start_x = start_x
            self.drag_start_y = start_y
            self.last_offset_x = self.offset_x
            self.last_offset_y = self.offset_y
        elif self.tool_mode in ("pointer", "design_roof"):
            self.box_selecting = True
            self.box_select_start = ((start_x -
                                      self.offset_x) /
                                     (self.zoom *
                                      pixels_per_inch), (start_y -
                                                         self.offset_y) /
                                     (self.zoom *
                                      pixels_per_inch))
            self.box_select_end = self.box_select_start
            event = gesture.get_current_event() if gesture is not None else None
            has_get_mod = event is not None and hasattr(event, "get_modifier_state")
            state = event.get_modifier_state() if has_get_mod else getattr(event, "state", 0)
            shift_pressed = bool(state & Gdk.ModifierType.SHIFT_MASK)
            self.box_select_extend = shift_pressed

            # Shift+click on an object is a selection toggle, never an object drag or box select.
            if shift_pressed and isinstance(getattr(self, "_last_pressed_item", None), dict):
                self.box_selecting = False
                return

            # If we are moving or rotating text, cancel box selection
            if getattr(
                    self,
                    "moving_text",
                    None) or getattr(
                    self,
                    "rotating_text",
                    None):
                self.box_selecting = False

            # Check for object dragging (only if the user actually pressed on an object,
            # not when pressing in empty space to box-select or Shift+box-select)
            if len(self.selected_items) > 0 and getattr(self, "_last_pressed_item", True) is not None:
                # Handle single selection drag for doors/windows
                item = self._last_pressed_item if isinstance(getattr(self, "_last_pressed_item", None), dict) and self._last_pressed_item in self.selected_items else self.selected_items[0]

                # If the pressed item belongs to a selected ObjectGroup, drag the whole group
                # (or abort individual drag if the group is locked).
                pressed_group = (
                    self.get_group_for_selection_item(item)
                    if hasattr(self, "get_group_for_selection_item")
                    else None
                )
                if pressed_group is not None:
                    if pressed_group.locked:
                        self.box_selecting = False
                        return
                    group_member_objs = {id(m_obj) for _, m_obj in self.get_group_members(pressed_group)}
                    extract_fn = getattr(self, "extract_selection_object", None)
                    extra_selected = any(
                        (
                            id(ext[1])
                            if extract_fn is not None and (ext := extract_fn(it))
                            else id(it.get("object"))
                        ) not in group_member_objs
                        for it in self.selected_items
                    )
                    if not extra_selected:
                        self.dragging_group = pressed_group
                        self._group_drag_moved = False
                        self._group_drag_last_model = self.device_to_model(
                            start_x, start_y, pixels_per_inch
                        )
                        self.box_selecting = False
                        try:
                            self.save_state()
                        except Exception:
                            pass
                        return

                # Unified multi-object drag for mixed selections and types without multi-handlers
                sel_types = {it.get("type") for it in self.selected_items}
                homogeneous_existing = (
                    {"vertex"},
                    {"opening_vertex"},
                    {"roof_line"},
                    {"dimension"},
                    {"dimension_chain"},
                    {"leader_callout"},
                    {"polyline"},
                    {"fixture"},
                    {"column"},
                    {"beam"},
                    {"railing"},
                )
                if len(self.selected_items) > 1 and sel_types not in homogeneous_existing:
                    from .multi_move import capture_multi_drag_snapshot
                    self.moving_text = None
                    self.moving_text_start_pos = None
                    tol = getattr(self.config, "JOINT_SNAP_TOLERANCE", 0.25)
                    snapshot = capture_multi_drag_snapshot(
                        self, self.selected_items, joint_tol=tol
                    )
                    if not snapshot.is_empty():
                        self.dragging_multi_snapshot = snapshot
                        self.drag_start_x = start_x
                        self.drag_start_y = start_y
                        self.multi_drag_start_model = self.device_to_model(
                            start_x, start_y, pixels_per_inch
                        )
                        self._multi_drag_moved = False
                        self.box_selecting = False
                        return

                has_item_group_fn = hasattr(self, "is_selection_item_in_group")
                item_in_group = has_item_group_fn and self.is_selection_item_in_group(item)
                if item_in_group:
                    self.box_selecting = False
                elif item["type"] in ["door", "window"]:
                    wall, obj, ratio = item["object"]
                    if wall is not None and not self.is_object_on_locked_layer(obj):  # Only drag if on a wall and not locked
                        self.dragging_door_window = item
                        self.dragging_door_window_start_ratio = ratio

                        # Store drag start coordinates (device space)
                        # explicitly
                        self.drag_start_x = start_x
                        self.drag_start_y = start_y

                        # Calculate the cursor position in model coords at drag
                        # start
                        pixels_per_inch = getattr(
                            self.config, "PIXELS_PER_INCH", 2.0)
                        start_model_x, start_model_y = self.device_to_model(
                            start_x, start_y, pixels_per_inch)

                        # Calculate current window center position
                        A = wall.start
                        B = wall.end
                        window_center_x = A[0] + ratio * (B[0] - A[0])
                        window_center_y = A[1] + ratio * (B[1] - A[1])

                        # Store offset from click to window center
                        self.drag_offset_x = window_center_x - start_model_x
                        self.drag_offset_y = window_center_y - start_model_y

                        self.box_selecting = False

                # Check for wall dragging (only if not already dragging
                # door/window)
                elif item["type"] == "wall" and not getattr(self, "dragging_door_window", None):
                    wall = item["object"]
                    if not self.is_object_on_locked_layer(wall):
                        self.dragging_wall = wall
                        self._wall_drag_moved = False
    
                        # Store original wall positions
                        self.wall_drag_original_start = wall.start
                        self.wall_drag_original_end = wall.end
    
                        # Store drag start coordinates (device space)
                        self.drag_start_x = start_x
                        self.drag_start_y = start_y
    
                        # Convert drag start to model coordinates
                        pixels_per_inch = getattr(
                            self.config, "PIXELS_PER_INCH", 2.0)
                        self.wall_drag_start_model = self.device_to_model(
                            start_x, start_y, pixels_per_inch)
    
                        # Find walls connected to this wall's endpoints strictly within the
                        # same wall set so separated walls do not pull each other.
                        connected_start = []
                        connected_end = []
                        tol = getattr(self.config, "JOINT_SNAP_TOLERANCE", 0.25)
                        owner_set = (
                            self._wall_set_containing(wall)
                            if hasattr(self, "_wall_set_containing")
                            else [wall]
                        )

                        for w in owner_set:
                            if w is not wall:  # Don't include the dragged wall itself
                                if self._points_close(w.start, wall.start, tol):
                                    connected_start.append((w, "start"))
                                if self._points_close(w.end, wall.start, tol):
                                    connected_start.append((w, "end"))
                                if self._points_close(w.start, wall.end, tol):
                                    connected_end.append((w, "start"))
                                if self._points_close(w.end, wall.end, tol):
                                    connected_end.append((w, "end"))
    
                        self.wall_drag_connected_start = connected_start
                        self.wall_drag_connected_end = connected_end
    
                        self.box_selecting = False

                # Check for vertex (room point) dragging - supports multiple
                # selected vertices
                elif item["type"] == "vertex" and not getattr(self, "dragging_door_window", None) and not getattr(self, "dragging_wall", None):
                    # Collect all selected vertices
                    selected_vertices = [
                        i for i in self.selected_items if i["type"] == "vertex" and not self.is_object_on_locked_layer(i["object"][0])]

                    if selected_vertices:
                        self.dragging_vertices = []
                        for vertex_item in selected_vertices:
                            room, idx = vertex_item["object"]
                            self.dragging_vertices.append({
                                "room": room,
                                "index": idx,
                                "original": room.points[idx]
                            })

                        # Store drag start coordinates
                        self.drag_start_x = start_x
                        self.drag_start_y = start_y

                        # Convert drag start to model coordinates
                        pixels_per_inch = getattr(
                            self.config, "PIXELS_PER_INCH", 2.0)
                        self.vertex_drag_start_model = self.device_to_model(
                            start_x, start_y, pixels_per_inch)

                        self.box_selecting = False

                # Check for dimension dragging - supports multiple selected
                # dimensions
                elif item["type"] == "dimension" and not getattr(self, "dragging_door_window", None) and not getattr(self, "dragging_wall", None) and not getattr(self, "dragging_vertices", None):
                    # Collect all selected dimensions
                    selected_dims = [
                        i for i in self.selected_items if i["type"] == "dimension" and not self.is_object_on_locked_layer(i["object"])]

                    if selected_dims:
                        self.dragging_dimensions = []
                        for dim_item in selected_dims:
                            dim = dim_item["object"]
                            
                            # Ensure we have the fresh object from self.dimensions
                            # This handles cases where selected_items might hold a stale reference
                            # (e.g. after undo/redo or state changes where deepcopy was used)
                            found_dim = None
                            
                            # 1. Try to match by identifier (most robust)
                            dim_id = getattr(dim, "identifier", None)
                            if dim_id:
                                for d in self.dimensions:
                                    if getattr(d, "identifier", None) == dim_id:
                                        found_dim = d
                                        break
                            
                            # 2. If no identifier match, try identity (fast)
                            if not found_dim:
                                for d in self.dimensions:
                                    if d is dim:
                                        found_dim = d
                                        break
                            
                            # 3. If no identity match, try equality (last resort)
                            if not found_dim:
                                for d in self.dimensions:
                                    if d == dim:
                                        found_dim = d
                                        break

                            if found_dim:
                                dim = found_dim
                                dim_item["object"] = dim  # Update selection to point to fresh object

                            self.dragging_dimensions.append({
                                "dimension": dim,
                                "original_start": dim.start,
                                "original_end": dim.end
                            })

                        # Store drag start coordinates
                        self.drag_start_x = start_x
                        self.drag_start_y = start_y

                        # Convert drag start to model coordinates
                        pixels_per_inch = getattr(
                            self.config, "PIXELS_PER_INCH", 2.0)
                        self.dimension_drag_start_model = self.device_to_model(
                            start_x, start_y, pixels_per_inch)

                        self.box_selecting = False

                # Check for dimension chain dragging
                elif item["type"] == "dimension_chain" and not getattr(self, "dragging_door_window", None) and not getattr(self, "dragging_wall", None) and not getattr(self, "dragging_vertices", None) and not getattr(self, "editing_dimension_chain", None):
                    selected_chains = [i["object"] for i in self.selected_items if i["type"] == "dimension_chain" and not self.is_object_on_locked_layer(i["object"])]
                    if selected_chains:
                        self.dragging_dimension_chains = []
                        for ch in selected_chains:
                            self.dragging_dimension_chains.append({
                                "chain": ch,
                                "original_points": list(ch.points)
                            })
                        self.drag_start_x = start_x
                        self.drag_start_y = start_y
                        pixels_per_inch = getattr(self.config, "PIXELS_PER_INCH", 2.0)
                        self.dimension_chain_drag_start_model = self.device_to_model(start_x, start_y, pixels_per_inch)
                        self.box_selecting = False

                # Check for leader callout dragging
                elif item["type"] == "leader_callout" and not getattr(self, "dragging_door_window", None) and not getattr(self, "dragging_wall", None) and not getattr(self, "dragging_vertices", None) and not getattr(self, "editing_leader", None):
                    selected_leaders = [i["object"] for i in self.selected_items if i["type"] == "leader_callout" and not self.is_object_on_locked_layer(i["object"])]
                    if selected_leaders:
                        self.dragging_leaders = []
                        for ld in selected_leaders:
                            self.dragging_leaders.append({
                                "leader": ld,
                                "original_tip": ld.tip,
                                "original_elbow": ld.elbow,
                                "original_shoulder": ld.shoulder
                            })
                        self.drag_start_x = start_x
                        self.drag_start_y = start_y
                        pixels_per_inch = getattr(self.config, "PIXELS_PER_INCH", 2.0)
                        self.leader_drag_start_model = self.device_to_model(start_x, start_y, pixels_per_inch)
                        self.box_selecting = False

                # Check for polyline dragging - supports multiple selected polylines
                # Skip if we're editing an endpoint
                elif item["type"] == "polyline" and not getattr(self, "dragging_door_window", None) and not getattr(self, "dragging_wall", None) and not getattr(self, "dragging_vertices", None) and not getattr(self, "dragging_dimensions", None) and not getattr(self, "editing_polyline", None):
                    # Collect all selected polylines
                    selected_polys = [
                        i for i in self.selected_items if i["type"] == "polyline" and not self.is_object_on_locked_layer(i["object"])]

                    if selected_polys:
                        self.dragging_polylines = []
                        for poly_item in selected_polys:
                            poly = poly_item["object"]
                            self.dragging_polylines.append({
                                "polyline": poly,
                                "original_start": poly.start,
                                "original_end": poly.end
                            })

                        # Store drag start coordinates
                        self.drag_start_x = start_x
                        self.drag_start_y = start_y

                        # Convert drag start to model coordinates
                        pixels_per_inch = getattr(
                            self.config, "PIXELS_PER_INCH", 2.0)
                        self.polyline_drag_start_model = self.device_to_model(
                            start_x, start_y, pixels_per_inch)

                        self.box_selecting = False

                # Check for whole-room dragging
                elif item["type"] == "room" and not getattr(self, "dragging_door_window", None) and not getattr(self, "dragging_wall", None) and not getattr(self, "dragging_vertices", None) and not getattr(self, "dragging_opening_vertices", None):
                    room = item["object"]

                    if not self.is_object_on_locked_layer(room):
                        # Store all original vertex positions
                        self.dragging_room = room
                        self._room_drag_moved = False
                        self.dragging_room_original_points = [
                            pt for pt in room.points]
    
                        # Store drag start coordinates
                        self.drag_start_x = start_x
                        self.drag_start_y = start_y
    
                        # Convert drag start to model coordinates
                        pixels_per_inch = getattr(
                            self.config, "PIXELS_PER_INCH", 2.0)
                        self.room_drag_start_model = self.device_to_model(
                            start_x, start_y, pixels_per_inch)
    
                        self.box_selecting = False

                elif item["type"] == "roof_vertex" and not getattr(self, "dragging_door_window", None) and not getattr(self, "dragging_wall", None) and not getattr(self, "dragging_vertices", None) and not getattr(self, "dragging_room", None):
                    roof_obj, v_idx = item["object"]
                    if not self.is_object_on_locked_layer(roof_obj) and getattr(roof_obj, "is_polygon_roof", False):
                        if 0 <= v_idx < len(roof_obj.footprint_points):
                            self.dragging_roof_vertex = (roof_obj, v_idx)
                            self.drag_start_x = start_x
                            self.drag_start_y = start_y
                            self.box_selecting = False

                elif item["type"] == "opening_vertex" and not getattr(self, "dragging_door_window", None) and not getattr(self, "dragging_wall", None) and not getattr(self, "dragging_vertices", None) and not getattr(self, "dragging_room", None):
                    selected_verts = [
                        i for i in self.selected_items
                        if i.get("type") == "opening_vertex" and not self.is_object_on_locked_layer(i["object"][0])
                    ]
                    if selected_verts:
                        self.dragging_opening_vertices = []
                        for vert_item in selected_verts:
                            opening, idx = vert_item["object"]
                            self.dragging_opening_vertices.append({
                                "opening": opening,
                                "index": idx,
                                "original": opening.points[idx],
                            })
                        self.drag_start_x = start_x
                        self.drag_start_y = start_y
                        pixels_per_inch = getattr(self.config, "PIXELS_PER_INCH", 2.0)
                        self.opening_vertex_drag_start_model = self.device_to_model(start_x, start_y, pixels_per_inch)
                        self.box_selecting = False

                elif item["type"] == "floor_opening" and not getattr(self, "dragging_door_window", None) and not getattr(self, "dragging_wall", None) and not getattr(self, "dragging_vertices", None) and not getattr(self, "dragging_room", None) and not getattr(self, "dragging_opening_vertices", None):
                    opening = item["object"]
                    if not self.is_object_on_locked_layer(opening):
                        self.dragging_floor_opening = opening
                        self.dragging_floor_opening_original_points = list(opening.points)
                        self.drag_start_x = start_x
                        self.drag_start_y = start_y
                        pixels_per_inch = getattr(self.config, "PIXELS_PER_INCH", 2.0)
                        self.opening_drag_start_model = self.device_to_model(start_x, start_y, pixels_per_inch)
                        self.box_selecting = False

                elif item["type"] == "fixture" and not getattr(self, "dragging_door_window", None) and not getattr(self, "dragging_wall", None) and not getattr(self, "dragging_vertices", None) and not getattr(self, "dragging_room", None) and not getattr(self, "dragging_floor_opening", None) and not getattr(self, "dragging_opening_vertices", None) and not getattr(self, "dragging_fixture", None) and not getattr(self, "dragging_fixtures", None):
                    sel_fixtures = [
                        it["object"]
                        for it in self.selected_items
                        if it.get("type") == "fixture" and not self.is_object_on_locked_layer(it["object"])
                    ]
                    if len(sel_fixtures) > 1:
                        self.dragging_fixture = None
                        self.dragging_fixtures = [(f, f.x, f.y, f.rotation) for f in sel_fixtures]
                        self.drag_start_x = start_x
                        self.drag_start_y = start_y
                        pixels_per_inch = getattr(self.config, "PIXELS_PER_INCH", 2.0)
                        self.fixture_drag_start_model = self.device_to_model(start_x, start_y, pixels_per_inch)
                        self.box_selecting = False
                    elif len(sel_fixtures) == 1:
                        fix = sel_fixtures[0]
                        self.dragging_fixture = fix
                        self.dragging_fixtures = None
                        self.dragging_fixture_start_pos = (fix.x, fix.y, fix.rotation)
                        self.drag_start_x = start_x
                        self.drag_start_y = start_y
                        pixels_per_inch = getattr(self.config, "PIXELS_PER_INCH", 2.0)
                        self.fixture_drag_start_model = self.device_to_model(start_x, start_y, pixels_per_inch)
                        self.box_selecting = False

                elif item["type"] == "column" and not getattr(self, "dragging_door_window", None) and not getattr(self, "dragging_wall", None) and not getattr(self, "dragging_vertices", None) and not getattr(self, "dragging_room", None) and not getattr(self, "dragging_floor_opening", None) and not getattr(self, "dragging_opening_vertices", None) and not getattr(self, "dragging_fixture", None) and not getattr(self, "dragging_fixtures", None) and not getattr(self, "dragging_column", None) and not getattr(self, "dragging_columns", None):
                    sel_columns = [
                        it["object"]
                        for it in self.selected_items
                        if it.get("type") == "column" and not self.is_object_on_locked_layer(it["object"])
                    ]
                    if len(sel_columns) > 1:
                        self.dragging_column = None
                        self.dragging_columns = [(c, c.x, c.y, c.rotation) for c in sel_columns]
                        self.drag_start_x = start_x
                        self.drag_start_y = start_y
                        pixels_per_inch = getattr(self.config, "PIXELS_PER_INCH", 2.0)
                        self.column_drag_start_model = self.device_to_model(start_x, start_y, pixels_per_inch)
                        self.box_selecting = False
                    elif len(sel_columns) == 1:
                        col = sel_columns[0]
                        self.dragging_column = col
                        self.dragging_columns = None
                        self.dragging_column_start_pos = (col.x, col.y, col.rotation)
                        self.drag_start_x = start_x
                        self.drag_start_y = start_y
                        pixels_per_inch = getattr(self.config, "PIXELS_PER_INCH", 2.0)
                        self.column_drag_start_model = self.device_to_model(start_x, start_y, pixels_per_inch)
                        self.box_selecting = False

                elif item["type"] == "beam" and not getattr(self, "dragging_door_window", None) and not getattr(self, "dragging_wall", None) and not getattr(self, "dragging_vertices", None) and not getattr(self, "dragging_room", None) and not getattr(self, "dragging_floor_opening", None) and not getattr(self, "dragging_opening_vertices", None) and not getattr(self, "dragging_fixture", None) and not getattr(self, "dragging_fixtures", None) and not getattr(self, "dragging_column", None) and not getattr(self, "dragging_columns", None) and not getattr(self, "dragging_beams", None) and not getattr(self, "editing_beam", None):
                    sel_beams = [
                        it["object"]
                        for it in self.selected_items
                        if it.get("type") == "beam" and not self.is_object_on_locked_layer(it["object"])
                    ]
                    if sel_beams:
                        self.dragging_beams = [
                            (b, (float(b.start[0]), float(b.start[1])), (float(b.end[0]), float(b.end[1])))
                            for b in sel_beams
                        ]
                        self.drag_start_x = start_x
                        self.drag_start_y = start_y
                        pixels_per_inch = getattr(self.config, "PIXELS_PER_INCH", 2.0)
                        self.beam_drag_start_model = self.device_to_model(start_x, start_y, pixels_per_inch)
                        self.box_selecting = False

                elif item["type"] == "railing" and all((
                    not getattr(self, "dragging_door_window", None),
                    not getattr(self, "dragging_wall", None),
                    not getattr(self, "dragging_vertices", None),
                    not getattr(self, "dragging_room", None),
                    not getattr(self, "dragging_floor_opening", None),
                    not getattr(self, "dragging_opening_vertices", None),
                    not getattr(self, "dragging_fixture", None),
                    not getattr(self, "dragging_fixtures", None),
                    not getattr(self, "dragging_column", None),
                    not getattr(self, "dragging_columns", None),
                    not getattr(self, "dragging_beams", None),
                    not getattr(self, "editing_beam", None),
                    not getattr(self, "dragging_railings", None),
                    not getattr(self, "editing_railing", None),
                )):
                    sel_rails = [
                        it["object"]
                        for it in self.selected_items
                        if all((
                            it.get("type") == "railing",
                            not self.is_object_on_locked_layer(it["object"]),
                        ))
                    ]
                    if sel_rails:
                        self.dragging_railings = [
                            (r, (float(r.start[0]), float(r.start[1])),
                             (float(r.end[0]), float(r.end[1])))
                            for r in sel_rails
                        ]
                        self.drag_start_x = start_x
                        self.drag_start_y = start_y
                        pixels_per_inch = getattr(self.config, "PIXELS_PER_INCH", 2.0)
                        self.railing_drag_start_model = self.device_to_model(
                            start_x, start_y, pixels_per_inch
                        )
                        self.box_selecting = False

                # Check for circle dragging
                elif item["type"] == "circle" and not getattr(self, "editing_circle", None) and not getattr(self, "dragging_door_window", None) and not getattr(self, "dragging_wall", None) and not getattr(self, "dragging_vertices", None) and not getattr(self, "dragging_dimensions", None) and not getattr(self, "dragging_polylines", None) and not getattr(self, "dragging_room", None) and not getattr(self, "dragging_floor_opening", None) and not getattr(self, "dragging_opening_vertices", None) and not getattr(self, "dragging_fixture", None) and not getattr(self, "dragging_column", None):
                    if not self.is_object_on_locked_layer(item["object"]):
                        self.dragging_circle = item["object"]
                        self.drag_start_x = start_x
                        self.drag_start_y = start_y
                        # Initial center
                        self.circle_drag_original_center = self.dragging_circle.center
                        
                        pixels_per_inch = getattr(self.config, "PIXELS_PER_INCH", 2.0)
                        self.circle_drag_start_model = self.device_to_model(start_x, start_y, pixels_per_inch)
                        self.box_selecting = False

                # Check for arc dragging
                elif item["type"] == "arc" and not getattr(self, "editing_arc", None) and not getattr(self, "dragging_door_window", None) and not getattr(self, "dragging_wall", None) and not getattr(self, "dragging_vertices", None) and not getattr(self, "dragging_dimensions", None) and not getattr(self, "dragging_polylines", None) and not getattr(self, "dragging_room", None) and not getattr(self, "dragging_floor_opening", None) and not getattr(self, "dragging_opening_vertices", None) and not getattr(self, "dragging_fixture", None) and not getattr(self, "dragging_circle", None):
                    if not self.is_object_on_locked_layer(item["object"]):
                        self.dragging_arc = item["object"]
                        self.drag_start_x = start_x
                        self.drag_start_y = start_y
                        self.arc_drag_original_center = self.dragging_arc.center
                        
                        pixels_per_inch = getattr(self.config, "PIXELS_PER_INCH", 2.0)
                        self.arc_drag_start_model = self.device_to_model(start_x, start_y, pixels_per_inch)
                        self.box_selecting = False

                # Check for stair dragging
                elif item["type"] == "stair" and not getattr(self, "editing_stair", None) and not getattr(self, "dragging_door_window", None) and not getattr(self, "dragging_wall", None) and not getattr(self, "dragging_vertices", None) and not getattr(self, "dragging_dimensions", None) and not getattr(self, "dragging_polylines", None) and not getattr(self, "dragging_room", None) and not getattr(self, "dragging_floor_opening", None) and not getattr(self, "dragging_opening_vertices", None) and not getattr(self, "dragging_fixture", None) and not getattr(self, "dragging_circle", None) and not getattr(self, "dragging_arc", None):
                    if not self.is_object_on_locked_layer(item["object"]):
                        self.dragging_stair = item["object"]
                        self.drag_start_x = start_x
                        self.drag_start_y = start_y
                        self.stair_drag_start_pos = self.dragging_stair.start_point
                        
                        self.box_selecting = False

                # Check for roof line dragging
                elif item["type"] == "roof_line" and not getattr(self, "editing_roof_line", None) and not getattr(self, "dragging_door_window", None) and not getattr(self, "dragging_wall", None) and not getattr(self, "dragging_vertices", None) and not getattr(self, "dragging_dimensions", None) and not getattr(self, "dragging_polylines", None) and not getattr(self, "dragging_room", None) and not getattr(self, "dragging_floor_opening", None) and not getattr(self, "dragging_opening_vertices", None) and not getattr(self, "dragging_fixture", None) and not getattr(self, "dragging_circle", None) and not getattr(self, "dragging_arc", None) and not getattr(self, "dragging_stair", None):
                    self.dragging_roof_lines = []
                    pixels_per_inch = getattr(self.config, "PIXELS_PER_INCH", 2.0)
                    model_x, model_y = self.device_to_model(start_x, start_y, pixels_per_inch)
                    for itm in self.selected_items:
                        if itm.get("type") == "roof_line":
                            rl = itm["object"]
                            self.dragging_roof_lines.append({
                                "roof_line": rl,
                                "original_start": rl.start,
                                "original_end": rl.end,
                                "roof": itm.get("roof")
                            })
                    self.drag_start_x = start_x
                    self.drag_start_y = start_y
                    self.roof_line_drag_start_model = (model_x, model_y)
                    self.box_selecting = False

        elif self.tool_mode == "add_text":
            self.drag_start_x = start_x
            self.drag_start_y = start_y

    def on_drag_end(
            self,
            gesture: Gtk.Gesture,
            offset_x: float,
            offset_y: float) -> None:
        """
        Handle the end of a drag gesture on the canvas.

        This method is called when the user releases the mouse or pointer after dragging.
        If the pointer tool and box selection are active, it finalizes the selection rectangle,
        determines which canvas items (walls, vertices, doors, windows, polylines) are within or intersect
        the selection area, and updates the selection. Supports extending the selection with Shift.

        Args:
            gesture (Gtk.Gesture): The gesture object for the drag event.
            offset_x (float): The horizontal offset from the drag start position.
            offset_y (float): The vertical offset from the drag start position.

        Returns:
            None
        """

        moved_drag = getattr(self, "_drag_threshold_reached", False) or (
            hasattr(self, "_passed_drag_threshold") and self._passed_drag_threshold(offset_x, offset_y)
        )
        self._drag_threshold_reached = False
        self._last_handled_press_token = None

        if getattr(self, "dragging_compass", False):
            self.dragging_compass = False
            self._compass_click_consumed = True
            if getattr(self, "_compass_drag_moved", False):
                self._compass_drag_moved = False
                self.save_state()
                self.emit('content-changed')
            self.queue_draw()
            return

        if self.tool_mode in ("move_blueprint", "straighten_blueprint"):
            self._blueprint_drag_end(offset_x, offset_y)
            return

        # Finalize ObjectGroup rotation
        if getattr(self, "rotating_group", None):
            self.rotating_group = None
            self._rotating_group_current_deg = 0.0
            self.save_state()
            self.emit('content-changed')
            self.queue_draw()
            return

        # Finalize ObjectGroup scaling
        if getattr(self, "scaling_group", None):
            self.scaling_group = None
            self._scaling_group_current_factor = 1.0
            self.save_state()
            self.emit('content-changed')
            self.queue_draw()
            return

        # Finalize ObjectGroup move
        if getattr(self, "dragging_group", None):
            moved = getattr(self, "_group_drag_moved", True)
            self.dragging_group = None
            self._group_drag_moved = False
            self._group_drag_last_model = None
            if moved:
                self.save_state()
                self.emit('content-changed')
            self.queue_draw()
            return

        # Finalize unified multi-object move
        snapshot = getattr(self, "dragging_multi_snapshot", None)
        if snapshot is not None:
            was_moved = getattr(self, "_multi_drag_moved", False)
            moved = was_moved or math.hypot(offset_x, offset_y) > 4.0
            self.dragging_multi_snapshot = None
            self.multi_drag_start_model = None
            self._multi_drag_moved = False
            if moved:
                from .multi_move import finalize_multi_drag
                self._pending_single_select_item = None
                finalize_multi_drag(self, snapshot)
                self.save_state()
                self.emit('content-changed')
                self.queue_draw()
            else:
                pending = getattr(self, "_pending_single_select_item", None)
                if pending is not None:
                    self._pending_single_select_item = None
                    self.selected_items = [pending]
                    self.emit('selection-changed', self.selected_items)
                    self.queue_draw()
            return

        # If we were editing a wall endpoint, just clear that state and stop.
        if getattr(
                self,
                "editing_wall",
                None) and getattr(
                self,
                "editing_handle",
                None):
            # Recalculate any roofs that depend on this wall
            if hasattr(self, 'recalculate_roofs_for_wall'):
                wall_id = getattr(self.editing_wall, 'identifier', None)
                if wall_id:
                    self.recalculate_roofs_for_wall(wall_id)
            self.editing_wall = None
            self.editing_handle = None
            self._wall_handle_drag_moved = False
            self.connected_endpoints = []
            self.joint_drag_origin = None
            self.edit_face_guide = None
            self.snap_pos = None
            self.snap_type = "none"
            self.alignment_candidate = None
            self.raw_current_end = None
            self.queue_draw()
            return

        # If we were editing a circle, clear that state and save
        if getattr(self, "editing_circle", None) and getattr(self, "editing_circle_handle", None):
            self.editing_circle = None
            self.editing_circle_handle = None
            self.save_state()
            return

        # If we were editing an arc, clear that state and save
        if getattr(self, "editing_arc", None) and getattr(self, "editing_arc_handle", None):
            self.editing_arc = None
            self.editing_arc_handle = None
            self.save_state()
            return

        # If we were editing a curved wall's arc, clear that state and save
        if getattr(self, "editing_curved_wall", None) and getattr(self, "editing_curved_wall_handle", None):
            self.editing_curved_wall = None
            self.editing_curved_wall_handle = None
            self.save_state()
            return

        # If we were dragging a circle, clear that state and save
        if getattr(self, "dragging_circle", None):
            self.dragging_circle = None
            self.circle_drag_original_center = None
            self.circle_drag_start_model = None
            if moved_drag:
                self.save_state()
            self.queue_draw()
            return

        # If we were dragging an arc, clear that state and save
        if getattr(self, "dragging_arc", None):
            self.dragging_arc = None
            self.arc_drag_original_center = None
            self.arc_drag_start_model = None
            if moved_drag:
                self.save_state()
            self.queue_draw()
            return

        # If we were editing a dimension endpoint, clear that state and save
        if getattr(
                self,
                "editing_dimension",
                None) and getattr(
                self,
                "editing_dimension_handle",
                None):
            self.editing_dimension = None
            self.editing_dimension_handle = None
            self.editing_dimension_original_start = None
            self.editing_dimension_original_end = None
            if moved_drag:
                self.save_state()
            return

        if getattr(self, "dragging_polylines", None):
            # Finalize polyline drag and clear dragging state
            self.dragging_polylines = None
            self.polyline_drag_start_model = None
            if moved_drag:
                self.save_state()
            self.queue_draw()
            return

        if getattr(self, "dragging_roof_lines", None):
            # Finalize roof line drag and clear dragging state
            roofs_to_solve = []
            for rinfo in self.dragging_roof_lines:
                r = rinfo.get("roof")
                rl = rinfo.get("roof_line")
                if r and rl:
                    if r not in roofs_to_solve:
                        roofs_to_solve.append(r)
                    
                    # Mark line as user-customized so solver preserves the dragged position
                    rl.is_auto_generated = False
                    
                    # Sync into roof.manual_lines
                    found = False
                    for ml in r.manual_lines:
                        if ml.identifier == rl.identifier:
                            ml.start = rl.start
                            ml.end = rl.end
                            ml.is_auto_generated = False
                            found = True
                            break
                    if not found:
                        r.manual_lines.append(rl)

                    # If this is a ridge line on a gable roof, calculate updated pitches across the span
                    if rl.line_type == "ridge" and r.roof_type == "gable":
                        all_walls = self.get_all_walls() if hasattr(self, 'get_all_walls') else []
                        eave_walls = []
                        for edge in r.edges:
                            if edge.edge_type == "eave":
                                for w in all_walls:
                                    if w.identifier == edge.wall_identifier:
                                        eave_walls.append((w, edge))
                        if len(eave_walls) >= 2:
                            w1, e1 = eave_walls[0]
                            w2, e2 = eave_walls[1]
                            from .roof_solver import distance_point_to_segment
                            r_mid = ((rl.start[0] + rl.end[0]) / 2.0, (rl.start[1] + rl.end[1]) / 2.0)
                            d1 = distance_point_to_segment(r_mid, w1.start, w1.end)[0]
                            d2 = distance_point_to_segment(r_mid, w2.start, w2.end)[0]
                            span = d1 + d2
                            if span > 10.0 and d1 > 2.0 and d2 > 2.0:
                                base_pitch = r.pitch_rise or 6.0
                                p1 = max(0.5, min(24.0, round(base_pitch * span / (2.0 * d1), 1)))
                                p2 = max(0.5, min(24.0, round(base_pitch * span / (2.0 * d2), 1)))
                                e1.pitch_rise = p1
                                e2.pitch_rise = p2

            self.dragging_roof_lines = None
            self.roof_line_drag_start_model = None
            for r in roofs_to_solve:
                if hasattr(self, "solve_active_roof"):
                    self.solve_active_roof(r)
            if hasattr(self, 'emit') and getattr(self, 'selected_items', None):
                self.emit("selection-changed", self.selected_items)
            self.save_state()
            self.queue_draw()
            return

        if getattr(
                self,
                "editing_polyline",
                None) and getattr(
                self,
                "editing_polyline_handle",
                None):
            # Finalize polyline endpoint editing
            self.editing_polyline = None
            self.editing_polyline_handle = None
            self.save_state()
            return

        if getattr(
                self,
                "editing_roof_line",
                None) and getattr(
                self,
                "editing_roof_line_handle",
                None):
            # Finalize roof line endpoint editing
            roof = getattr(self, "editing_roof_line_roof", None)
            rl = getattr(self, "editing_roof_line", None)
            if roof and rl:
                rl.is_auto_generated = False
                found = False
                for ml in roof.manual_lines:
                    if ml.identifier == rl.identifier:
                        ml.start = rl.start
                        ml.end = rl.end
                        ml.is_auto_generated = False
                        found = True
                        break
                if not found:
                    roof.manual_lines.append(rl)

            self.editing_roof_line = None
            self.editing_roof_line_handle = None
            self.editing_roof_line_roof = None
            if hasattr(self, "solve_active_roof"):
                self.solve_active_roof(roof)
            if hasattr(self, 'emit') and getattr(self, 'selected_items', None):
                self.emit("selection-changed", self.selected_items)
            self.save_state()
            self.queue_draw()
            return

        if getattr(self, "rotating_text", None):
            self.rotating_text = None
            self.rotation_start_angle = None
            self.rotation_center = None
            self.rotation_start_mouse_angle = None
            if moved_drag:
                self.save_state()
            return

        if getattr(self, "moving_text", None):
            self.moving_text = None
            self.moving_text_start_pos = None
            if moved_drag:
                self.save_state()
            return
        if getattr(self, "dragging_door_window", None):
            # Finalize door/window drag while keeping selection intact
            moved = abs(offset_x) > 1.0 or abs(offset_y) > 1.0
            self.dragging_door_window = None
            self.dragging_door_window_start_ratio = None
            self.drag_offset_x = 0
            self.drag_offset_y = 0
            if moved:
                self.save_state()
            self.queue_draw()
            return

        if getattr(self, "dragging_wall", None):
            moved = getattr(self, "_wall_drag_moved", True)
            dragged_wall = self.dragging_wall
            self.dragging_wall = None
            self._wall_drag_moved = False
            self.wall_drag_original_start = None
            self.wall_drag_original_end = None
            self.wall_drag_start_model = None
            self.wall_drag_connected_start = []
            self.wall_drag_connected_end = []
            self.edit_face_guide = None
            self.snap_pos = None
            self.snap_type = "none"
            self.alignment_candidate = None
            self.raw_current_end = None
            if moved:
                if hasattr(self, 'recalculate_roofs_for_wall'):
                    wall_id = getattr(dragged_wall, 'identifier', None)
                    if wall_id:
                        self.recalculate_roofs_for_wall(wall_id)
                self.save_state()
                self.emit('content-changed')
            self.queue_draw()
            return

        if getattr(self, "dragging_room", None):
            moved = getattr(self, "_room_drag_moved", True)
            self.dragging_room = None
            self._room_drag_moved = False
            self.dragging_room_original_points = None
            self.room_drag_start_model = None
            if moved:
                self.save_state()
            self.queue_draw()
            return

        if getattr(self, "rotating_fixture", None):
            self.rotating_fixture = None
            self.dragging_fixture = None
            self.dragging_fixtures = None
            self.save_state()
            self.emit("selection-changed", self.selected_items)
            self.emit("content-changed")
            self.queue_draw()
            return

        if getattr(self, "dragging_fixtures", None) or getattr(self, "dragging_fixture", None):
            self.dragging_fixture = None
            self.dragging_fixtures = None
            self.dragging_fixture_start_pos = None
            self.fixture_drag_start_model = None
            self.fixture_snap_guide = None
            sm = getattr(self, "snap_manager", None)
            if sm is not None and hasattr(sm, "clear_tracking"):
                sm.smart_guides = ()
                sm.polar_track_guide = None
            if moved_drag:
                self.save_state()
                self.emit("selection-changed", self.selected_items)
                self.emit("content-changed")
            self.queue_draw()
            return

        if getattr(self, "rotating_column", None):
            self.rotating_column = None
            self.dragging_column = None
            self.dragging_columns = None
            self.save_state()
            self.emit("selection-changed", self.selected_items)
            self.emit("content-changed")
            self.queue_draw()
            return

        if getattr(self, "dragging_columns", None) or getattr(self, "dragging_column", None):
            self.dragging_column = None
            self.dragging_columns = None
            self.dragging_column_start_pos = None
            self.column_drag_start_model = None
            sm = getattr(self, "snap_manager", None)
            if sm is not None and hasattr(sm, "smart_guides"):
                sm.smart_guides = ()
                sm.polar_track_guide = None
            if moved_drag:
                self.save_state()
                self.emit("selection-changed", self.selected_items)
                self.emit("content-changed")
            self.queue_draw()
            return

        if getattr(self, "editing_beam", None) or getattr(self, "dragging_beams", None):
            self.editing_beam = None
            self.editing_beam_handle = None
            self.dragging_beam = None
            self.dragging_beams = None
            self.beam_drag_start_model = None
            if moved_drag:
                self.save_state()
                self.emit("selection-changed", self.selected_items)
                self.emit("content-changed")
            self.queue_draw()
            return

        if getattr(self, "editing_railing", None) or getattr(self, "dragging_railings", None):
            self.editing_railing = None
            self.editing_railing_handle = None
            self.dragging_railing = None
            self.dragging_railings = None
            self.railing_drag_start_model = None
            if moved_drag:
                self.save_state()
                self.emit("selection-changed", self.selected_items)
                self.emit("content-changed")
            self.queue_draw()
            return

        if getattr(self, "dragging_floor_opening", None):
            self.dragging_floor_opening = None
            self.dragging_floor_opening_original_points = None
            self.opening_drag_start_model = None
            if moved_drag:
                from ..geometry.room_holes import sync_stair_holes
                sync_stair_holes(self)
                self.save_state()
                self.emit('content-changed')
            self.queue_draw()
            return

        if getattr(self, "dragging_roof_vertex", None):
            r_obj, _v_idx = self.dragging_roof_vertex
            self.dragging_roof_vertex = None
            if moved_drag:
                if hasattr(self, "recalculate_roof"):
                    self.recalculate_roof(r_obj, force_auto_geometry=True)
                self.save_state()
                self.emit("content-changed")
            self.queue_draw()
            return

        if getattr(self, "dragging_opening_vertices", None):
            self.dragging_opening_vertices = None
            self.opening_vertex_drag_start_model = None
            if moved_drag:
                from ..geometry.room_holes import sync_stair_holes
                sync_stair_holes(self)
                self.save_state()
                self.emit('content-changed')
            self.queue_draw()
            return

        if getattr(self, "dragging_vertices", None):
            # Finalize vertex drag and clear dragging state
            modified_room_ids = {
                getattr(entry.get("room"), "identifier", "")
                for entry in self.dragging_vertices
                if getattr(entry.get("room"), "identifier", "")
            }
            self.dragging_vertices = None
            self.vertex_drag_start_model = None
            if moved_drag:
                if hasattr(self, "recalculate_roofs_for_room"):
                    for rid in modified_room_ids:
                        self.recalculate_roofs_for_room(rid)
                self.save_state()
                self.emit('content-changed')
            self.queue_draw()
            return

        if getattr(self, "dragging_stair", None):
            # Finalize stair drag
            self.dragging_stair = None
            self.stair_drag_start_pos = None
            if moved_drag:
                self.save_state()
            self.queue_draw()
            return

        if getattr(self, "editing_stair", None) and getattr(self, "editing_stair_handle", None):
            self.editing_stair = None
            self.editing_stair_handle = None
            if moved_drag:
                self.save_state()
            self.queue_draw()
            return
            

            
        if getattr(self, "dragging_dimensions", None):
            self.dragging_dimensions = None
            self.dimension_drag_start_model = None
            if moved_drag:
                self.save_state()
            self.queue_draw()
            return

        if getattr(self, "dragging_dimension_chains", None):
            self.dragging_dimension_chains = None
            self.dimension_chain_drag_start_model = None
            if moved_drag:
                self.save_state()
            self.queue_draw()
            return

        if getattr(self, "dragging_leaders", None):
            self.dragging_leaders = None
            self.leader_drag_start_model = None
            if moved_drag:
                self.save_state()
            self.queue_draw()
            return

        if getattr(self, "editing_dimension_chain", None):
            self.editing_dimension_chain = None
            self.editing_dimension_chain_handle = None
            self.save_state()
            self.queue_draw()
            return

        if getattr(self, "editing_leader", None):
            self.editing_leader = None
            self.editing_leader_handle = None
            self.save_state()
            self.queue_draw()
            return

        if self.tool_mode in ("pointer", "design_roof") and self.box_selecting:
            x1 = min(self.box_select_start[0], self.box_select_end[0])
            y1 = min(self.box_select_start[1], self.box_select_end[1])
            x2 = max(self.box_select_start[0], self.box_select_end[0])
            y2 = max(self.box_select_start[1], self.box_select_end[1])
            
            # Skip box selection if the box is too small (just a click, not a real drag)
            # This prevents overwriting the shift+click toggle behavior
            box_width = x2 - x1
            box_height = y2 - y1
            min_box_size = 2.0  # minimum size in model units to count as a real box selection
            
            if box_width < min_box_size and box_height < min_box_size:
                # This was just a click, not a real box selection - don't override _handle_pointer_click
                self.box_selecting = False
                self.queue_draw()
                return
            
            rect = (x1, y1, x2, y2)

            new_selection = []

            for wall_set in self.wall_sets:
                for wall in wall_set:
                    if self.is_object_on_locked_layer(
                            wall) or not self.is_object_on_visible_layer(wall):
                        continue
                    if self.line_intersects_rect(wall.start, wall.end, rect):
                        new_selection.append({"type": "wall", "object": wall})

            for opening in getattr(self, "floor_openings", []):
                if self.is_object_on_locked_layer(opening) or not self.is_object_on_visible_layer(opening):
                    continue
                if any((x1 <= pt[0] <= x2) and (y1 <= pt[1] <= y2) for pt in opening.points):
                    new_selection.append({"type": "floor_opening", "object": opening})

            for fix in getattr(self, "fixtures", []):
                if self.is_object_on_locked_layer(fix) or not self.is_object_on_visible_layer(fix):
                    continue
                if hasattr(fix, "world_corners"):
                    if any((x1 <= pt[0] <= x2) and (y1 <= pt[1] <= y2) for pt in fix.world_corners(include_overhang=True)):
                        new_selection.append({"type": "fixture", "object": fix})

            for col in getattr(self, "columns", []):
                if self.is_object_on_locked_layer(col) or not self.is_object_on_visible_layer(col):
                    continue
                if hasattr(col, "world_corners"):
                    if any((x1 <= pt[0] <= x2) and (y1 <= pt[1] <= y2) for pt in col.world_corners()):
                        new_selection.append({"type": "column", "object": col})

            for beam in getattr(self, "beams", []):
                if self.is_object_on_locked_layer(beam) or not self.is_object_on_visible_layer(beam):
                    continue
                if hasattr(beam, "world_corners"):
                    pts_to_check = list(beam.world_corners()) + [beam.start, beam.end]
                    if any((x1 <= pt[0] <= x2) and (y1 <= pt[1] <= y2) for pt in pts_to_check):
                        new_selection.append({"type": "beam", "object": beam})

            for rail in getattr(self, "railings", []):
                if self.is_object_on_locked_layer(rail) or not self.is_object_on_visible_layer(rail):
                    continue
                if hasattr(rail, "world_corners"):
                    pts_to_check = list(rail.world_corners()) + [rail.start, rail.end]
                    if any((x1 <= pt[0] <= x2) and (y1 <= pt[1] <= y2) for pt in pts_to_check):
                        new_selection.append({"type": "railing", "object": rail})

            for room in self.rooms:
                if self.is_object_on_locked_layer(
                        room) or not self.is_object_on_visible_layer(room):
                    continue
                for idx, pt in enumerate(room.points):
                    if (x1 <= pt[0] <= x2) and (y1 <= pt[1] <= y2):
                        new_selection.append(
                            {"type": "vertex", "object": (room, idx)})

            # Check doors
            for door_item in self.doors:
                wall, door, ratio = door_item

                # Skip doors without a wall, or restricted layers
                if wall is None:
                    continue
                if self.is_object_on_locked_layer(
                        door) or not self.is_object_on_visible_layer(door):
                    continue

                A = wall.start
                B = wall.end
                H = (A[0] + ratio * (B[0] - A[0]),
                     A[1] + ratio * (B[1] - A[1]))
                dx = B[0] - A[0]
                dy = B[1] - A[1]
                length = math.hypot(dx, dy)
                if length == 0:
                    continue
                d = (dx / length, dy / length)
                p = (-d[1], d[0])
                n = (-p[0], -p[1]) if door.swing == "left" else (p[0], p[1])
                w = door.width
                t = self.config.DEFAULT_WALL_WIDTH
                H_start = (H[0] - (w / 2) * d[0], H[1] - (w / 2) * d[1])
                H_end = (H[0] + (w / 2) * d[0], H[1] + (w / 2) * d[1])
                P1 = (H_start[0] - (t / 2) * p[0], H_start[1] - (t / 2) * p[1])
                P2 = (H_start[0] + (t / 2) * p[0], H_start[1] + (t / 2) * p[1])
                P3 = (H_end[0] + (t / 2) * p[0], H_end[1] + (t / 2) * p[1])
                P4 = (H_end[0] - (t / 2) * p[0], H_end[1] - (t / 2) * p[1])
                # Compute bounding box for the door polygon.
                door_min_x = min(P1[0], P2[0], P3[0], P4[0])
                door_max_x = max(P1[0], P2[0], P3[0], P4[0])
                door_min_y = min(P1[1], P2[1], P3[1], P4[1])
                door_max_y = max(P1[1], P2[1], P3[1], P4[1])
                # If the door bounding box overlaps with the selection
                # rectangle, add it.
                if door_max_x >= x1 and door_min_x <= x2 and door_max_y >= y1 and door_min_y <= y2:
                    new_selection.append({"type": "door", "object": door_item})

            for window_item in self.windows:
                wall, window, ratio = window_item

                # Skip windows without a wall or restricted layers
                if wall is None:
                    continue
                if self.is_object_on_locked_layer(
                        window) or not self.is_object_on_visible_layer(window):
                    continue

                A = wall.start
                B = wall.end
                H = (A[0] + ratio * (B[0] - A[0]),
                     A[1] + ratio * (B[1] - A[1]))
                dx = B[0] - A[0]
                dy = B[1] - A[1]
                length = math.hypot(dx, dy)
                if length == 0:
                    continue
                d = (dx / length, dy / length)
                p = (-d[1], d[0])
                w = window.width
                t = self.config.DEFAULT_WALL_WIDTH
                H_start = (H[0] - (w / 2) * d[0], H[1] - (w / 2) * d[1])
                H_end = (H[0] + (w / 2) * d[0], H[1] + (w / 2) * d[1])
                P1 = (H_start[0] - (t / 2) * p[0], H_start[1] - (t / 2) * p[1])
                P2 = (H_start[0] + (t / 2) * p[0], H_start[1] + (t / 2) * p[1])
                P3 = (H_end[0] + (t / 2) * p[0], H_end[1] + (t / 2) * p[1])
                P4 = (H_end[0] - (t / 2) * p[0], H_end[1] - (t / 2) * p[1])
                window_min_x = min(P1[0], P2[0], P3[0], P4[0])
                window_max_x = max(P1[0], P2[0], P3[0], P4[0])
                window_min_y = min(P1[1], P2[1], P3[1], P4[1])
                window_max_y = max(P1[1], P2[1], P3[1], P4[1])
                if window_max_x >= x1 and window_min_x <= x2 and window_max_y >= y1 and window_min_y <= y2:
                    new_selection.append(
                        {"type": "window", "object": window_item})

            for poly_list in self.polyline_sets:
                for pl in poly_list:
                    if self.is_object_on_locked_layer(
                            pl) or not self.is_object_on_visible_layer(pl):
                        continue
                    if self.line_intersects_rect(pl.start, pl.end, rect):
                        new_selection.append(
                            {"type": "polyline", "object": pl, "identifier": pl.identifier})

            for dimension in self.dimensions:
                if self.is_object_on_locked_layer(
                        dimension) or not self.is_object_on_visible_layer(dimension):
                    continue
                # Calculate dimension line position
                dim_type = str(getattr(dimension, "dimension_type", "linear") or "linear")
                if dim_type in ("radial", "diameter"):
                    from ..geometry.annotations import radial_dimension_geometry

                    _c, p_start, _p_end, p_tip, _r = radial_dimension_geometry(dimension)
                    dim_start_dev = self.model_to_device(p_start[0], p_start[1], pixels_per_inch)
                    dim_end_dev = self.model_to_device(p_tip[0], p_tip[1], pixels_per_inch)
                    dist = self.distance_point_to_segment(
                        click_pt, dim_start_dev, dim_end_dev
                    )
                    if dist < fixed_threshold:
                        selected_item = {"type": "dimension", "object": dimension}
                        break
                    continue

                start = dimension.start
                end = dimension.end
                offset = dimension.offset

                dx = end[0] - start[0]
                dy = end[1] - start[1]
                length = math.hypot(dx, dy)

                if length == 0:
                    continue

                # Perpendicular unit vector
                ux = dx / length
                uy = dy / length
                px = -uy
                py = ux

                # Dimension line endpoints
                dim_start = (start[0] + offset * px, start[1] + offset * py)
                dim_end = (end[0] + offset * px, end[1] + offset * py)

                if self.line_intersects_rect(dim_start, dim_end, rect):
                    new_selection.append(
                        {"type": "dimension", "object": dimension})

            for chain in getattr(self, "dimension_chains", []):
                if self.is_object_on_locked_layer(chain) or not self.is_object_on_visible_layer(chain):
                    continue
                pts = getattr(chain, "points", [])
                if len(pts) >= 2:
                    p0, p1 = pts[0], pts[1]
                    dx, dy = p1[0] - p0[0], p1[1] - p0[1]
                    blen = math.hypot(dx, dy)
                    if blen > 1e-4:
                        ux, uy = dx / blen, dy / blen
                        px, py = -uy, ux
                        projs = [(p[0] - p0[0]) * ux + (p[1] - p0[1]) * uy for p in pts]
                        c_start = (p0[0] + min(projs) * ux + chain.offset * px, p0[1] + min(projs) * uy + chain.offset * py)
                        c_end = (p0[0] + max(projs) * ux + chain.offset * px, p0[1] + max(projs) * uy + chain.offset * py)
                        if self.line_intersects_rect(c_start, c_end, rect):
                            new_selection.append({"type": "dimension_chain", "object": chain})

            for callout in getattr(self, "leader_callouts", []):
                if self.is_object_on_locked_layer(callout) or not self.is_object_on_visible_layer(callout):
                    continue
                if self.line_intersects_rect(callout.tip, callout.elbow, rect) or self.line_intersects_rect(callout.elbow, callout.shoulder, rect):
                    new_selection.append({"type": "leader_callout", "object": callout})

            for text in self.texts:
                if self.is_object_on_locked_layer(
                        text) or not self.is_object_on_visible_layer(text):
                    continue
                tx1 = text.x
                ty1 = text.y
                tx2 = text.x + text.width
                ty2 = text.y + text.height

                # Check intersection (if NOT disjoint)
                if not (tx2 < x1 or tx1 > x2 or ty2 < y1 or ty1 > y2):
                    new_selection.append({"type": "text", "object": text})

            for circle in self.circles:
                if self.is_object_on_locked_layer(circle) or not self.is_object_on_visible_layer(circle):
                    continue
                # Simple check: if center is in rect OR if the circle intersects the rect
                # For now: check if center is in rect
                cx, cy = circle.center
                if (x1 <= cx <= x2) and (y1 <= cy <= y2):
                    new_selection.append({"type": "circle", "object": circle})
                # TODO: Add intersection check (dist to rect < radius)

            for arc in self.arcs:
                if self.is_object_on_locked_layer(arc) or not self.is_object_on_visible_layer(arc):
                    continue
                # Simple check: keys points (start, end, center?)
                cx, cy = arc.center
                sx = cx + arc.radius * math.cos(arc.start_angle)
                sy = cy + arc.radius * math.sin(arc.start_angle)
                ex = cx + arc.radius * math.cos(arc.end_angle)
                ey = cy + arc.radius * math.sin(arc.end_angle)
                
                # Check if start or end are in rect
                start_in = (x1 <= sx <= x2) and (y1 <= sy <= y2)
                end_in = (x1 <= ex <= x2) and (y1 <= ey <= y2)
                
                if start_in or end_in:
                    new_selection.append({"type": "arc", "object": arc})


            # Check Roofs
            for roof in getattr(self, "roofs", []):
                 if self.is_object_on_locked_layer(roof) or not self.is_object_on_visible_layer(roof):
                     continue
                 
                 # Check if any point of the roof is inside the selection box
                 # or if the roof polygon intersects the box.
                 # For simplicity, we check if any vertex is inside.
                 for pt in roof.outline_points:
                     if (x1 <= pt[0] <= x2) and (y1 <= pt[1] <= y2):
                         new_selection.append({"type": "roof", "object": roof})
                         break

            # Check Roof Lines
            for roof in getattr(self, "roofs", []):
                if self.is_object_on_locked_layer(roof) or not self.is_object_on_visible_layer(roof):
                    continue
                all_lines = (getattr(roof, "manual_lines", []) or []) + (getattr(roof, "solved_lines", []) or [])
                for rline in all_lines:
                    sx, sy = rline.start
                    ex, ey = rline.end
                    if (x1 <= sx <= x2 and y1 <= sy <= y2) or (x1 <= ex <= x2 and y1 <= ey <= y2):
                        new_selection.append({"type": "roof_line", "object": rline, "roof": roof})

            # Check Stairs
            for stair in getattr(self, "stairs", []):
                 if self.is_object_on_locked_layer(stair) or not self.is_object_on_visible_layer(stair):
                     continue
                 
                 # Calculate stair corners
                 start_x, start_y = stair.start_point
                 angle = stair.direction_angle
                 width = stair.width
                 run = stair.total_run
                 
                 half_width = width / 2.0
                 corners_local = [
                     (0, -half_width),
                     (run, -half_width),
                     (run, half_width),
                     (0, half_width)
                 ]
                 
                 # Rotate and translate
                 cos_a = math.cos(angle)
                 sin_a = math.sin(angle)
                 
                 # Check if any corner is inside box
                 for lx, ly in corners_local:
                     wx = start_x + lx * cos_a - ly * sin_a
                     wy = start_y + lx * sin_a + ly * cos_a
                     
                     if (x1 <= wx <= x2) and (y1 <= wy <= y2):
                         new_selection.append({"type": "stair", "object": stair})
                         break

            if hasattr(self, "get_group_for_selection_item") and hasattr(self, "make_selection_item"):
                expanded = []
                seen_keys = set()
                seen_groups = set()
                for item in new_selection:
                    grp = self.get_group_for_selection_item(item)
                    if grp is not None:
                        if grp.identifier not in seen_groups:
                            seen_groups.add(grp.identifier)
                            for m_type, m_obj in self.get_group_members(grp):
                                sel_item = self.make_selection_item(m_type, m_obj)
                                if sel_item is not None:
                                    key = (m_type, id(m_obj))
                                    if key not in seen_keys:
                                        seen_keys.add(key)
                                        expanded.append(sel_item)
                    else:
                        ext = self.extract_selection_object(item)
                        key = (item.get("type"), id(ext[1]) if ext else id(item.get("object")))
                        if key not in seen_keys:
                            seen_keys.add(key)
                            expanded.append(item)
                new_selection = expanded

            if hasattr(self, "box_select_extend") and self.box_select_extend:
                for item in new_selection:
                    if not any(
                        existing["type"] == item["type"] and self.same_selection(
                            existing["object"],
                            item["object"]) for existing in self.selected_items):
                        self.selected_items.append(item)
            else:
                self.selected_items = new_selection
            self.emit('selection-changed', self.selected_items)

            self.box_selecting = False
            self.editing_wall = None
            self.editing_handle = None
            self._wall_handle_drag_moved = False
            self.queue_draw()
        elif self.tool_mode == "add_text" and hasattr(self, "drag_start_x"):
            if hasattr(self, "current_text_preview"):
                x, y, w, h = self.current_text_preview
                # Ensure minimum size
                if w > 1 and h > 1:
                    text_id = self.generate_identifier(
                        "text", self.existing_ids)
                    new_text = self.Text(
                        x,
                        y,
                        content="Text",
                        width=w,
                        height=h,
                        identifier=text_id,
                        layer_id=self.active_layer_id,
                    )
                    active_style_id = str(getattr(self, "active_text_style_id", "") or "")
                    if active_style_id:
                        from ..geometry.text_styles import apply_text_style, get_text_style

                        preset = get_text_style(active_style_id)
                        if preset is not None:
                            apply_text_style(new_text, preset)
                    self.texts.append(new_text)
                    self.existing_ids.append(text_id)
                    self.selected_items = [
                        {"type": "text", "object": new_text}]
                    self.emit('selection-changed', self.selected_items)

                del self.current_text_preview
            if hasattr(self, "drag_start_x"):
                del self.drag_start_x
            # self.drag_active = False # REMOVED: Do not reset here, wait for
            # click release to check it
            self.queue_draw()
            self.box_selecting = False
            self.editing_wall = None
            self.editing_handle = None
            self._wall_handle_drag_moved = False
            self.queue_draw()

    def show_rotate_group_dialog(self, group) -> None:
        """Open a small modal dialog to rotate ``group`` by a custom angle in degrees."""
        dialog = Gtk.Window(title="Rotate Group")
        root = self.get_root() if hasattr(self, "get_root") else None
        if root:
            dialog.set_transient_for(root)
        dialog.set_modal(True)
        dialog.set_default_size(240, 110)

        vbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        for setter in (vbox.set_margin_top, vbox.set_margin_bottom, vbox.set_margin_start, vbox.set_margin_end):
            setter(12)
        dialog.set_child(vbox)

        lbl = Gtk.Label(label="Rotation angle (degrees, clockwise):")
        lbl.set_xalign(0)
        vbox.append(lbl)

        adj = Gtk.Adjustment(value=90.0, lower=-360.0, upper=360.0, step_increment=5.0, page_increment=45.0)
        spin = Gtk.SpinButton(adjustment=adj, digits=1)
        vbox.append(spin)

        btn_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        btn_row.set_halign(Gtk.Align.END)

        cancel_btn = Gtk.Button(label="Cancel")
        cancel_btn.connect("clicked", lambda b: dialog.close())
        btn_row.append(cancel_btn)

        apply_btn = Gtk.Button(label="Rotate")
        apply_btn.add_css_class("suggested-action")

        def do_rotate(*_args):
            self.rotate_group(group, spin.get_value())
            dialog.close()

        apply_btn.connect("clicked", do_rotate)
        spin.connect("activate", do_rotate)
        btn_row.append(apply_btn)
        vbox.append(btn_row)

        dialog.present()

    def show_scale_group_dialog(self, group) -> None:
        """Open a small modal dialog to scale ``group`` uniformly by a percentage."""
        dialog = Gtk.Window(title="Scale Group")
        root = self.get_root() if hasattr(self, "get_root") else None
        if root:
            dialog.set_transient_for(root)
        dialog.set_modal(True)
        dialog.set_default_size(240, 110)

        vbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        for setter in (
            vbox.set_margin_top,
            vbox.set_margin_bottom,
            vbox.set_margin_start,
            vbox.set_margin_end,
        ):
            setter(12)
        dialog.set_child(vbox)

        lbl = Gtk.Label(label="Scale factor (%):")
        lbl.set_xalign(0)
        vbox.append(lbl)

        adj = Gtk.Adjustment(
            value=100.0, lower=10.0, upper=1000.0, step_increment=10.0, page_increment=25.0
        )
        spin = Gtk.SpinButton(adjustment=adj, digits=1)
        vbox.append(spin)

        btn_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        btn_row.set_halign(Gtk.Align.END)

        cancel_btn = Gtk.Button(label="Cancel")
        cancel_btn.connect("clicked", lambda b: dialog.close())
        btn_row.append(cancel_btn)

        apply_btn = Gtk.Button(label="Scale")
        apply_btn.add_css_class("suggested-action")

        def do_scale(*_args):
            self.scale_group(group, spin.get_value() / 100.0)
            dialog.close()

        apply_btn.connect("clicked", do_scale)
        spin.connect("activate", do_scale)
        btn_row.append(apply_btn)
        vbox.append(btn_row)

        dialog.present()

    def on_right_click(
            self,
            gesture: Gtk.GestureClick,
            n_press: int,
            x: float,
            y: float) -> None:
        """
        Handle right-click events by invoking the pointer tool's right-click handler.

        Parameters:
            gesture (Gtk.GestureClick): The gesture object for the right-click.
            n_press (int): The click count.
            x (float): The x-coordinate of the click in widget coordinates.
            y (float): The y-coordinate of the click in widget coordinates.

        Returns:
            None
        """
        if self.tool_mode == "straighten_blueprint":
            popover = Gtk.Popover()
            popover.set_parent(self)
            menu_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
            for setter in (menu_box.set_margin_top, menu_box.set_margin_bottom,
                           menu_box.set_margin_start, menu_box.set_margin_end):
                setter(6)
            apply_btn = Gtk.Button(label="Apply Straighten")
            apply_btn.add_css_class("suggested-action")
            apply_btn.connect("clicked", lambda b: (popover.popdown(), self.apply_straighten()))
            menu_box.append(apply_btn)

            cancel_btn = Gtk.Button(label="Cancel")
            cancel_btn.connect("clicked", lambda b: (popover.popdown(), self.cancel_blueprint_tool()))
            menu_box.append(cancel_btn)

            popover.set_child(menu_box)
            rect = Gdk.Rectangle()
            rect.x, rect.y, rect.width, rect.height = int(x), int(y), 1, 1
            popover.set_pointing_to(rect)
            popover.popup()
            return

        if self.tool_mode == "add_dimension_chain" and getattr(self, "drawing_dimension_chain", False):
            if len(getattr(self, "dimension_chain_points", [])) >= 2:
                self.finalize_dimension_chain()
            else:
                self.drawing_dimension_chain = False
                self.dimension_chain_points = []
                self.dimension_chain_offset = None
                self.queue_draw()
            return

        if self.tool_mode == "add_leader" and getattr(self, "drawing_leader", False):
            if getattr(self, "leader_tip", None) and getattr(self, "leader_elbow", None):
                self.finalize_leader()
            else:
                self.drawing_leader = False
                self.leader_tip = None
                self.leader_elbow = None
                self.queue_draw()
            return

        if self.tool_mode == "add_polyline" and getattr(self, "drawing_polyline", False):
            self.save_state()
            if self.polylines:
                self.polyline_sets.append(self.polylines.copy())
            self.drawing_polyline = False
            self.current_polyline_start = None
            self.polylines = []
            self.emit('content-changed')
            self.queue_draw()
            return

        if self.tool_mode == "add_railing" and getattr(self, "drawing_railing", False):
            if hasattr(self, "_finish_railing_chain"):
                self._finish_railing_chain()
            else:
                self.drawing_railing = False
                self.railing_start = None
                self.railing_preview_end = None
                self.queue_draw()
            return

        # Invoke the existing right-click handler.
        self._handle_pointer_right_click(gesture, n_press, x, y)

    def _handle_pointer_right_click(
            self,
            gesture: Gtk.GestureClick,
            n_press: int,
            x: float,
            y: float) -> None:
        """
        Display a context menu (popover) at the pointer location for selected canvas items.

        This method is called when the user right-clicks on the canvas while using the pointer tool.
        It analyzes the current selection (walls, doors, windows, polylines) and dynamically builds
        a popover menu with relevant actions, such as setting wall exterior/interior, adding/removing
        footers, joining walls, changing door/window types, toggling door orientation/swing, and
        changing polyline styles.

        The popover is positioned at the click location and attached to the canvas. Selecting an action
        from the menu will apply the change to the selected items and update the canvas display.

        Args:
            gesture (Gtk.GestureClick): The gesture object for the right-click event.
            n_press (int): The number of presses (usually 1 for right-click).
            x (float): The x-coordinate of the click in widget coordinates.
            y (float): The y-coordinate of the click in widget coordinates.

        Returns:
            None
        """
        # If nothing is selected, clipboard is empty, and nothing selectable sits under pointer,
        # don't show any menu. Exception: design_roof mode can show menu when markings exist.
        stacked_items = self.get_selectable_items_at_point(x, y, include_vertices=True)
        show_select_menu = (
            len(stacked_items) >= 2
            or (len(stacked_items) == 1 and not self._selection_contains_item(stacked_items[0]))
        )
        has_roof_markings = hasattr(self, 'get_walls_marked_for_roof') and self.get_walls_marked_for_roof()
        if len(self.selected_items) == 0 and not self.clipboard and not show_select_menu:
            if not (self.tool_mode == "design_roof" and has_roof_markings):
                return

        # Filter selected items (exclude grouped objects from per-member edit actions)
        is_sel_grouped = getattr(self, "is_selection_item_in_group", lambda _it: False)
        selected_walls = [
            item for item in self.selected_items
            if item.get("type") == "wall" and not is_sel_grouped(item)]
        selected_doors = [
            item for item in self.selected_items
            if item.get("type") == "door" and not is_sel_grouped(item)]
        selected_windows = [
            item for item in self.selected_items
            if item.get("type") == "window" and not is_sel_grouped(item)]
        selected_polylines = [
            item for item in self.selected_items
            if item.get("type") == "polyline" and not is_sel_grouped(item)]
        selected_texts = [
            item for item in self.selected_items
            if item.get("type") == "text" and not is_sel_grouped(item)]
        selected_dimensions = [
            item for item in self.selected_items
            if item.get("type") == "dimension" and not is_sel_grouped(item)]
        selected_roof_lines = [
            item for item in self.selected_items
            if item.get("type") == "roof_line" and not is_sel_grouped(item)]
        selected_roofs = [
            item for item in self.selected_items
            if item.get("type") == "roof" and not is_sel_grouped(item)]
        selected_roof_edges = [
            item for item in self.selected_items
            if item.get("type") == "roof_edge" and not is_sel_grouped(item)]
        selected_roof_vertices = [
            item for item in self.selected_items
            if item.get("type") == "roof_vertex" and not is_sel_grouped(item)]
        selected_rooms = [
            item for item in self.selected_items
            if item.get("type") == "room" and not is_sel_grouped(item)]
        selected_fixtures = [
            item for item in self.selected_items
            if item.get("type") == "fixture" and not is_sel_grouped(item)]
        selected_columns = [
            item for item in self.selected_items
            if item.get("type") == "column" and not is_sel_grouped(item)]
        selected_beams = [
            item for item in self.selected_items
            if item.get("type") == "beam" and not is_sel_grouped(item)]
        selected_railings = [
            item for item in self.selected_items
            if item.get("type") == "railing" and not is_sel_grouped(item)]
        selected_stairs = [
            item for item in self.selected_items
            if item.get("type") == "stair" and not is_sel_grouped(item)]
        selected_floor_openings = [
            item for item in self.selected_items
            if item.get("type") == "floor_opening" and not is_sel_grouped(item)]

        # Create a popover to serve as the context menu
        parent_popover = Gtk.Popover()

        # Create a vertical box to hold the menu item(s)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        parent_popover.set_child(box)

        if show_select_menu:
            select_btn = Gtk.Button(label="Select Object \u25b8")
            select_btn.connect(
                "clicked",
                lambda btn: self.show_select_object_submenu(btn, stacked_items, parent_popover),
            )
            box.append(select_btn)

        # ─── Design Roof Tool: Show ONLY roof-related options ───
        if self.tool_mode == "design_roof":
            # Check current marking status
            markings = self.get_walls_marked_for_roof() if hasattr(self, 'get_walls_marked_for_roof') else {}
            
            if len(selected_walls) > 0:
                mark_eave_btn = Gtk.Button(label="Mark as Eave")
                mark_eave_btn.connect(
                    "clicked", lambda btn: (
                        self.mark_walls_as_eave([w["object"] for w in selected_walls]),
                        parent_popover.popdown()))
                box.append(mark_eave_btn)

                mark_gable_btn = Gtk.Button(label="Mark as Gable")
                mark_gable_btn.connect(
                    "clicked", lambda btn: (
                        self.mark_walls_as_gable([w["object"] for w in selected_walls]),
                        parent_popover.popdown()))
                box.append(mark_gable_btn)

                mark_tie_in_btn = Gtk.Button(label="Mark as Tie-In")
                mark_tie_in_btn.connect(
                    "clicked", lambda btn: (
                        self.mark_walls_as_tie_in([w["object"] for w in selected_walls]),
                        parent_popover.popdown()))
                box.append(mark_tie_in_btn)

            if selected_rooms:
                shed_room_btn = Gtk.Button(label="Generate Shed Roof from Floor")
                shed_room_btn.connect(
                    "clicked",
                    lambda btn: (
                        self.generate_shed_roof_from_room(selected_rooms[0]["object"]),
                        parent_popover.popdown(),
                    ),
                )
                box.append(shed_room_btn)

            active_shed_roof = None
            if selected_roofs and getattr(selected_roofs[0]["object"], "roof_type", "") == "shed":
                active_shed_roof = selected_roofs[0]["object"]
            elif selected_roof_lines:
                cand_roof = selected_roof_lines[0].get("roof")
                if cand_roof is not None and getattr(cand_roof, "roof_type", "") == "shed":
                    active_shed_roof = cand_roof

            if active_shed_roof is not None:
                rot_shed_btn = Gtk.Button(label="Rotate Shed Slope Direction")
                rot_shed_btn.connect(
                    "clicked",
                    lambda btn, r=active_shed_roof: (
                        self.rotate_shed_roof_direction(r),
                        parent_popover.popdown(),
                    ),
                )
                box.append(rot_shed_btn)

                flip_shed_btn = Gtk.Button(label="Flip Shed Slope Direction")
                flip_shed_btn.connect(
                    "clicked",
                    lambda btn, r=active_shed_roof: (
                        self.flip_shed_roof_direction(r),
                        parent_popover.popdown(),
                    ),
                )
                box.append(flip_shed_btn)

            # Generate Roof button (if we have markings)
            if markings:
                separator = Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL)
                box.append(separator)

                generate_roof_btn = Gtk.Button(label="Generate Roof")
                generate_roof_btn.connect(
                    "clicked", lambda btn: (
                        self.generate_roof_from_marked_walls(),
                        parent_popover.popdown()))
                box.append(generate_roof_btn)

                clear_markings_btn = Gtk.Button(label="Clear All Markings")
                clear_markings_btn.connect(
                    "clicked", lambda btn: (
                        self.clear_roof_markings(),
                        parent_popover.popdown()))
                box.append(clear_markings_btn)
            
            # Show menu if we have walls/rooms/shed roof selected, markings exist, or stacked objects
            has_content = any((
                len(selected_walls) > 0,
                len(selected_rooms) > 0,
                active_shed_roof is not None,
                bool(markings),
                show_select_menu,
            ))
            if has_content:
                rect = Gdk.Rectangle()
                rect.x = int(x)
                rect.y = int(y)
                rect.width = 1
                rect.height = 1
                parent_popover.set_pointing_to(rect)
                parent_popover.set_parent(self)
                parent_popover.popup()
            return  # Early return - don't show normal menu for design_roof

        if show_select_menu and (self.clipboard or len(self.selected_items) > 0):
            box.append(Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL))

        # Standard Edit Operations (Copy/Cut/Paste)
        # Paste - Available if clipboard has content
        if self.clipboard:
            paste_btn = Gtk.Button(label="Paste")
            paste_btn.connect(
                "clicked",
                lambda btn: (
                    self.paste(),
                    parent_popover.popdown()))
            box.append(paste_btn)

        # If nothing is selected, only show Paste (if clipboard has content)
        # and exit
        if len(self.selected_items) == 0:
            # Position and show the popover with only Paste option
            rect = Gdk.Rectangle()
            rect.x = int(x)
            rect.y = int(y)
            rect.width = 1
            rect.height = 1
            parent_popover.set_pointing_to(rect)
            parent_popover.set_parent(self)
            parent_popover.popup()
            return

        # Copy/Cut - Available if items are selected
        copy_btn = Gtk.Button(label="Copy")
        copy_btn.connect(
            "clicked",
            lambda btn: (
                self.copy_selected(),
                parent_popover.popdown()))
        box.append(copy_btn)

        cut_btn = Gtk.Button(label="Cut")
        cut_btn.connect(
            "clicked",
            lambda btn: (
                self.cut_selected(),
                parent_popover.popdown()))
        box.append(cut_btn)

        # Add a separator if we have other options coming up
        separator = Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL)
        box.append(separator)

        # Move to Layer
        if len(self.selected_items) > 0:
            move_layer_btn = Gtk.Button(label="Move to Layer...")
            move_layer_btn.connect(
                "clicked", lambda btn: self.show_move_to_layer_submenu(
                    btn, parent_popover))
            box.append(move_layer_btn)

            # Group / Ungroup / Group Manipulation actions
            distinct_ids = set()
            for it in self.selected_items:
                ext = self.extract_selection_object(it) if hasattr(self, "extract_selection_object") else None
                if ext and getattr(ext[1], "identifier", ""):
                    distinct_ids.add(ext[1].identifier)
            sel_groups = self.get_selected_groups() if hasattr(self, "get_selected_groups") else []

            if len(distinct_ids) >= 2 and not (len(sel_groups) == 1 and set(sel_groups[0].member_ids) == distinct_ids):
                group_btn = Gtk.Button(label="Group Objects (Ctrl+G)")
                group_btn.connect(
                    "clicked",
                    lambda btn: (self.group_selected(), parent_popover.popdown()),
                )
                box.append(group_btn)

            if sel_groups:
                ungroup_btn = Gtk.Button(label="Ungroup (Ctrl+Shift+G)")
                ungroup_btn.connect(
                    "clicked",
                    lambda btn: (self.ungroup_selected(), parent_popover.popdown()),
                )
                box.append(ungroup_btn)

                if len(sel_groups) == 1:
                    grp = sel_groups[0]
                    rot_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
                    rot_ccw = Gtk.Button(label="↺ 90°")
                    rot_ccw.set_tooltip_text("Rotate group 90° counter-clockwise")
                    rot_ccw.connect(
                        "clicked",
                        lambda b, g=grp: (self.rotate_group(g, -90.0), parent_popover.popdown()),
                    )
                    rot_row.append(rot_ccw)

                    rot_cw = Gtk.Button(label="↻ 90°")
                    rot_cw.set_tooltip_text("Rotate group 90° clockwise")
                    rot_cw.connect(
                        "clicked",
                        lambda b, g=grp: (self.rotate_group(g, 90.0), parent_popover.popdown()),
                    )
                    rot_row.append(rot_cw)

                    rot_180 = Gtk.Button(label="180°")
                    rot_180.set_tooltip_text("Rotate group 180°")
                    rot_180.connect(
                        "clicked",
                        lambda b, g=grp: (self.rotate_group(g, 180.0), parent_popover.popdown()),
                    )
                    rot_row.append(rot_180)

                    rot_custom = Gtk.Button(label="Angle...")
                    rot_custom.set_tooltip_text("Rotate group by custom angle")
                    rot_custom.connect(
                        "clicked",
                        lambda b, g=grp: (parent_popover.popdown(), self.show_rotate_group_dialog(g)),
                    )
                    rot_row.append(rot_custom)
                    box.append(rot_row)

                    scale_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
                    for lbl, factor in [("50%", 0.5), ("150%", 1.5), ("200%", 2.0)]:
                        sb = Gtk.Button(label=lbl)
                        sb.set_tooltip_text(f"Scale group to {lbl}")
                        sb.connect(
                            "clicked",
                            lambda b, g=grp, f=factor: (self.scale_group(g, f), parent_popover.popdown()),
                        )
                        scale_row.append(sb)
                    scale_custom = Gtk.Button(label="Scale...")
                    scale_custom.set_tooltip_text("Scale group by custom percentage")
                    scale_custom.connect(
                        "clicked",
                        lambda b, g=grp: (parent_popover.popdown(), self.show_scale_group_dialog(g)),
                    )
                    scale_row.append(scale_custom)
                    box.append(scale_row)

                    lock_lbl = "Unlock Group" if grp.locked else "Lock Group"
                    lock_grp_btn = Gtk.Button(label=lock_lbl)
                    lock_grp_btn.connect(
                        "clicked",
                        lambda b, g=grp: (self.set_group_locked(g, not g.locked), parent_popover.popdown()),
                    )
                    box.append(lock_grp_btn)

                    del_grp_btn = Gtk.Button(label="Delete Group")
                    del_grp_btn.add_css_class("destructive-action")
                    del_grp_btn.connect(
                        "clicked",
                        lambda b, g=grp: (self.delete_group(g), parent_popover.popdown()),
                    )
                    box.append(del_grp_btn)

            separator_layer = Gtk.Separator(
                orientation=Gtk.Orientation.HORIZONTAL)
            box.append(separator_layer)

        # Text options
        if selected_texts:
            # For brevity, let's just allow changing font size or something basic or just "Properties" (which opens dock)
            # Actually we can add "Edit Text" to open a dialog.
            edit_text_btn = Gtk.Button(label="Edit Text Content")
            edit_text_btn.connect(
                "clicked", lambda btn: self.show_edit_text_dialog(
                    selected_texts[0]["object"], parent_popover))
            box.append(edit_text_btn)

            # Additional text options can go here

        # Decide whether or not to create "Set as Exterior" or "Set as
        # Interior" buttons
        use_ext_button = False
        use_int_button = False
        for wall in selected_walls:
            if wall["object"].exterior_wall == False and use_ext_button == False:
                use_ext_button = True
            elif wall["object"].exterior_wall and use_int_button == False:
                use_int_button = True

        if use_ext_button:
            ext_button = Gtk.Button(label="Set as Exterior")
            ext_button.connect(
                "clicked", lambda btn: self.set_ext_int(
                    selected_walls, True, parent_popover))
            box.append(ext_button)

        if use_int_button:
            int_button = Gtk.Button(label="Set as Interior")
            int_button.connect(
                "clicked", lambda btn: self.set_ext_int(
                    selected_walls, False, parent_popover))
            box.append(int_button)

        use_add_footer_button = False
        use_remove_footer_button = False
        layers = getattr(self, "layers", ())
        levels = getattr(self, "levels", ())
        for wall in selected_walls:
            w_obj = wall["object"]
            if (
                not getattr(w_obj, "footer", False)
                and not use_add_footer_button
                and is_layer_on_ground_floor(
                    getattr(w_obj, "layer_id", ""), layers, levels
                )
            ):
                use_add_footer_button = True
            elif getattr(w_obj, "footer", False) and not use_remove_footer_button:
                use_remove_footer_button = True

        if use_add_footer_button:
            add_foot_btn = Gtk.Button(label="Add Footer")
            add_foot_btn.connect(
                "clicked", lambda btn: self.add_remove_footer(
                    selected_walls, parent_popover, state=True))
            box.append(add_foot_btn)

        if use_remove_footer_button:
            remove_foot_btn = Gtk.Button(label="Remove Footer")
            remove_foot_btn.connect(
                "clicked", lambda btn: self.add_remove_footer(
                    selected_walls, parent_popover, state=False))
            box.append(remove_foot_btn)

        # Curved/Straight wall conversion options
        use_convert_to_curved = False
        use_convert_to_straight = False
        for wall in selected_walls:
            if wall["object"].is_curved:
                use_convert_to_straight = True
            else:
                use_convert_to_curved = True

        if use_convert_to_curved:
            curved_btn = Gtk.Button(label="Convert to Curved")
            curved_btn.connect(
                "clicked", lambda btn: self.convert_walls_to_curved(
                    selected_walls, parent_popover))
            box.append(curved_btn)

        if use_convert_to_straight:
            straight_btn = Gtk.Button(label="Convert to Straight")
            straight_btn.connect(
                "clicked", lambda btn: self.convert_walls_to_straight(
                    selected_walls, parent_popover))
            box.append(straight_btn)

        # Create a button labeled "Join Walls"
        if len(selected_walls) >= 2:
            join_button = Gtk.Button(label="Join Walls")
            join_button.connect(
                "clicked", lambda btn: self.join_selected_walls(parent_popover))
            box.append(join_button)

        # "Join Connected Walls" applies globally or to touched sets, so show it if any walls exist.
        if self.wall_sets:
            join_all_button = Gtk.Button(label="Join Connected Walls")
            join_all_button.connect(
                "clicked", lambda btn: self.join_all_connected_walls(parent_popover))
            box.append(join_all_button)

        # Separate Walls button
        if len(selected_walls) > 0:
            sep_button = Gtk.Button(label="Separate Walls")
            sep_button.connect(
                "clicked", lambda btn: self.separate_walls(parent_popover))
            box.append(sep_button)

        # Split Wall button (only if exactly one wall selected)
        if len(selected_walls) == 1:
            split_button = Gtk.Button(label="Split Wall")
            split_button.connect(
                "clicked", lambda btn: self.split_wall(parent_popover))
            box.append(split_button)

        # Merge Walls button (two selected collinear, connected walls)
        if len(selected_walls) == 2 and hasattr(self, "merge_selected_walls"):
            from ..geometry.wall_merge import can_merge_walls
            if can_merge_walls(selected_walls[0]["object"], selected_walls[1]["object"]):
                merge_button = Gtk.Button(label="Merge Walls")
                merge_button.connect(
                    "clicked", lambda btn: self.merge_selected_walls(parent_popover))
                box.append(merge_button)

        # Snap Length to Nearest Foot/Meter button (when not already an exact major unit)
        if len(selected_walls) > 0 and hasattr(self, "snap_selected_walls_to_nearest_foot"):
            major_step = major_unit_inches()
            any_non_whole_major = False
            for w_item in selected_walls:
                w_obj = w_item["object"]
                w_len = math.hypot(w_obj.end[0] - w_obj.start[0], w_obj.end[1] - w_obj.start[1])
                nearest_major = max(major_step, round(w_len / major_step) * major_step)
                if abs(w_len - nearest_major) > 1e-4:
                    any_non_whole_major = True
                    break
            if any_non_whole_major:
                btn_label = (
                    "Snap Length to Nearest Meter"
                    if is_metric()
                    else "Snap Length to Nearest Foot"
                )
                snap_ft_button = Gtk.Button(label=btn_label)
                snap_ft_button.connect(
                    "clicked", lambda btn: self.snap_selected_walls_to_nearest_foot(parent_popover))
                box.append(snap_ft_button)

        # Roof marking options (only when design_roof tool is active AND walls are selected)
        if len(selected_walls) > 0 and self.tool_mode == "design_roof":
            roof_separator = Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL)
            box.append(roof_separator)

            # Check current marking status
            markings = self.get_walls_marked_for_roof() if hasattr(self, 'get_walls_marked_for_roof') else {}
            selected_wall_ids = [w["object"].identifier for w in selected_walls]
            
            # Show current marking status
            any_marked_eave = any(markings.get(wid) == "eave" for wid in selected_wall_ids)
            any_marked_gable = any(markings.get(wid) == "gable" for wid in selected_wall_ids)

            mark_eave_btn = Gtk.Button(label="Mark as Eave (Roof)")
            mark_eave_btn.connect(
                "clicked", lambda btn: (
                    self.mark_walls_as_eave([w["object"] for w in selected_walls]),
                    parent_popover.popdown()))
            box.append(mark_eave_btn)

            mark_gable_btn = Gtk.Button(label="Mark as Gable (Roof)")
            mark_gable_btn.connect(
                "clicked", lambda btn: (
                    self.mark_walls_as_gable([w["object"] for w in selected_walls]),
                    parent_popover.popdown()))
            box.append(mark_gable_btn)

            mark_tie_in_btn = Gtk.Button(label="Mark as Tie-In (Roof)")
            mark_tie_in_btn.connect(
                "clicked", lambda btn: (
                    self.mark_walls_as_tie_in([w["object"] for w in selected_walls]),
                    parent_popover.popdown()))
            box.append(mark_tie_in_btn)

            # Generate Roof button (if we have markings)
            if markings:
                generate_roof_btn = Gtk.Button(label="Generate Roof")
                generate_roof_btn.connect(
                    "clicked", lambda btn: (
                        self.generate_roof_from_marked_walls(),
                        parent_popover.popdown()))
                box.append(generate_roof_btn)

                clear_markings_btn = Gtk.Button(label="Clear Roof Markings")
                clear_markings_btn.connect(
                    "clicked", lambda btn: (
                        self.clear_roof_markings(),
                        parent_popover.popdown()))
                box.append(clear_markings_btn)

        # Door-specific options
        if selected_doors:
            door_button = Gtk.Button(label="Change Door Type")
            door_button.connect(
                "clicked", lambda btn: self.show_change_door_type_submenu(
                    btn, selected_doors, parent_popover))
            box.append(door_button)

            if selected_doors[0]["object"][1].orientation == "inswing":
                orientation_button = Gtk.Button(label="Change to Outswing")
                orientation_button.connect(
                    "clicked", lambda btn: self.toggle_door_orientation(
                        selected_doors, parent_popover, outswing=True))
                box.append(orientation_button)

            elif selected_doors[0]["object"][1].orientation == "outswing":
                orientation_button = Gtk.Button(label="Change to Inswing")
                orientation_button.connect(
                    "clicked", lambda btn: self.toggle_door_orientation(
                        selected_doors, parent_popover, inswing=True))
                box.append(orientation_button)

            toggle_swing_button = Gtk.Button(label="Toggle Swing Direction")
            toggle_swing_button.connect(
                "clicked", lambda btn: self.toggle_door_swing(
                    selected_doors, parent_popover))
            box.append(toggle_swing_button)

        # Window-specific option
        if selected_windows:
            window_button = Gtk.Button(label="Change Window Type")
            window_button.connect(
                "clicked", lambda btn: self.show_change_window_type_submenu(
                    btn, selected_windows, parent_popover))
            box.append(window_button)

        # Polyline-specific option
        if selected_polylines:
            polyline_button = Gtk.Button(label="Change Polyline Style")
            polyline_button.connect(
                "clicked", lambda btn: self.toggle_polyline_style(
                    selected_polylines, parent_popover, style="toggle"))
            box.append(polyline_button)

            if selected_polylines[0]["object"].style == "dashed":
                polyline_solid_button = Gtk.Button(
                    label="Change Polyline(s) to Solid")
                polyline_solid_button.connect(
                    "clicked", lambda btn: self.toggle_polyline_style(
                        selected_polylines, parent_popover, style="dashed"))
                box.append(polyline_solid_button)

            if selected_polylines[0]["object"].style == "solid":
                polyline_dashed_button = Gtk.Button(
                    label="Change Polyline(s) to Dashed")
                polyline_dashed_button.connect(
                    "clicked", lambda btn: self.toggle_polyline_style(
                        selected_polylines, parent_popover, style="solid"))
                box.append(polyline_dashed_button)

        # Dimension-specific options
        if selected_dimensions:
            mirror_offset_btn = Gtk.Button(label="Mirror Offset")
            mirror_offset_btn.connect(
                "clicked", lambda btn: self.mirror_dimension_offset(
                    selected_dimensions, parent_popover))
            box.append(mirror_offset_btn)

        # Room / Floor options
        if selected_rooms:
            room_sep = Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL)
            box.append(room_sep)

            if hasattr(self, "open_column_array_for_edge"):
                def _place_cols_along_room_edge(_btn):
                    from ..geometry.columns import find_nearest_room_edge
                    ppi = getattr(self.config, "PIXELS_PER_INCH", 2.0)
                    mx, my = self.device_to_model(x, y, ppi)
                    edge_hit = find_nearest_room_edge(
                        [selected_rooms[0]["object"]],
                        mx,
                        my,
                        max_dist=float("inf"),
                    )
                    parent_popover.popdown()
                    if edge_hit is not None:
                        self.open_column_array_for_edge(edge_hit)

                col_edge_btn = Gtk.Button(label="Place Columns Along Edge...")
                col_edge_btn.connect("clicked", _place_cols_along_room_edge)
                box.append(col_edge_btn)

            if hasattr(self, "generate_shed_roof_from_room"):
                gen_shed_btn = Gtk.Button(label="Generate Shed Roof from Floor")
                gen_shed_btn.connect(
                    "clicked",
                    lambda btn: (
                        self.generate_shed_roof_from_room(selected_rooms[0]["object"]),
                        parent_popover.popdown(),
                    ),
                )
                box.append(gen_shed_btn)

        # Roof line specific options
        if selected_roof_lines:
            rline_sep = Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL)
            box.append(rline_sep)

            cand_roof = selected_roof_lines[0].get("roof")
            if cand_roof is not None and getattr(cand_roof, "roof_type", "") == "shed":
                rot_shed_btn = Gtk.Button(label="Rotate Shed Slope Direction")
                rot_shed_btn.connect(
                    "clicked",
                    lambda btn, r=cand_roof: (
                        self.rotate_shed_roof_direction(r),
                        parent_popover.popdown(),
                    ),
                )
                box.append(rot_shed_btn)

                flip_shed_btn = Gtk.Button(label="Flip Shed Slope Direction")
                flip_shed_btn.connect(
                    "clicked",
                    lambda btn, r=cand_roof: (
                        self.flip_shed_roof_direction(r),
                        parent_popover.popdown(),
                    ),
                )
                box.append(flip_shed_btn)

            del_rline_btn = Gtk.Button(label="Delete Roof Line")
            del_rline_btn.connect(
                "clicked", lambda btn: (
                    self.delete_selected(),
                    parent_popover.popdown()))
            box.append(del_rline_btn)

            solve_roof_btn = Gtk.Button(label="Solve / Clean Roof Topology")
            solve_roof_btn.connect(
                "clicked", lambda btn: (
                    self.solve_active_roof(selected_roof_lines[0].get("roof")),
                    parent_popover.popdown()))
            box.append(solve_roof_btn)

        if selected_roof_edges:
            edge_sep = Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL)
            box.append(edge_sep)
            r_edge_obj, r_edge_idx = selected_roof_edges[0]["object"]
            for etype_key, etype_lbl in (
                ("eave", "Mark Edge as Eave"),
                ("gable", "Mark Edge as Gable"),
                ("tie_in", "Mark Edge as Tie-In"),
            ):
                ebtn = Gtk.Button(label=etype_lbl)
                ebtn.connect(
                    "clicked",
                    lambda _btn, r=r_edge_obj, idx=r_edge_idx, et=etype_key: (
                        self.set_polygon_roof_edge_type(r, idx, et),
                        parent_popover.popdown(),
                    ),
                )
                box.append(ebtn)
            ins_v_btn = Gtk.Button(label="Insert Vertex Here")
            ins_v_btn.connect(
                "clicked",
                lambda _btn, r=r_edge_obj, idx=r_edge_idx: (
                    self.insert_polygon_roof_vertex(r, idx),
                    parent_popover.popdown(),
                ),
            )
            box.append(ins_v_btn)

        elif selected_roof_vertices:
            rv_sep = Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL)
            box.append(rv_sep)
            r_vert_obj, r_vert_idx = selected_roof_vertices[0]["object"]
            if len(getattr(r_vert_obj, "footprint_points", [])) > 3:
                del_rv_btn = Gtk.Button(label="Delete Corner")
                del_rv_btn.connect(
                    "clicked",
                    lambda _btn, r=r_vert_obj, idx=r_vert_idx: (
                        self.delete_polygon_roof_vertex(r, idx),
                        parent_popover.popdown(),
                    ),
                )
                box.append(del_rv_btn)

        elif selected_roofs:
            roof_sep = Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL)
            box.append(roof_sep)

            sel_roof = selected_roofs[0]["object"]
            if not getattr(sel_roof, "is_polygon_roof", False):
                conv_btn = Gtk.Button(label="Convert to Editable Polygon")
                conv_btn.connect(
                    "clicked",
                    lambda _btn, r=sel_roof: (
                        self.convert_roof_to_polygon(r),
                        parent_popover.popdown(),
                    ),
                )
                box.append(conv_btn)
            if getattr(sel_roof, "roof_type", "") == "shed":
                rot_shed_btn = Gtk.Button(label="Rotate Shed Slope Direction")
                rot_shed_btn.connect(
                    "clicked",
                    lambda btn, r=sel_roof: (
                        self.rotate_shed_roof_direction(r),
                        parent_popover.popdown(),
                    ),
                )
                box.append(rot_shed_btn)

                flip_shed_btn = Gtk.Button(label="Flip Shed Slope Direction")
                flip_shed_btn.connect(
                    "clicked",
                    lambda btn, r=sel_roof: (
                        self.flip_shed_roof_direction(r),
                        parent_popover.popdown(),
                    ),
                )
                box.append(flip_shed_btn)

            del_roof_btn = Gtk.Button(label="Delete Roof")
            del_roof_btn.connect(
                "clicked", lambda btn: (
                    self.delete_selected(),
                    parent_popover.popdown()))
            box.append(del_roof_btn)

            solve_roof_btn = Gtk.Button(label="Solve / Clean Roof Topology")
            solve_roof_btn.connect(
                "clicked", lambda btn: (
                    self.solve_active_roof(selected_roofs[0]["object"]),
                    parent_popover.popdown()))
            box.append(solve_roof_btn)

        if selected_fixtures:
            fix_sep = Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL)
            box.append(fix_sep)

            def _rotate_sel_fixtures(delta_deg: float):
                for item in selected_fixtures:
                    fx = item["object"]
                    if not self.is_object_on_locked_layer(fx):
                        fx.rotation = (float(fx.rotation) + delta_deg) % 360.0
                self.save_state()
                self.emit("selection-changed", self.selected_items)
                self.emit("content-changed")
                self.queue_draw()
                parent_popover.popdown()

            def _snap_sel_fixtures():
                from ..fixtures_catalog import resolve_fixture_surface, snap_fixture_to_walls
                walls = self._get_visible_walls() if hasattr(self, "_get_visible_walls") else []
                rooms = getattr(self, "rooms", [])
                for item in selected_fixtures:
                    fx = item["object"]
                    if not self.is_object_on_locked_layer(fx):
                        sx, sy, rot, _ = snap_fixture_to_walls(
                            fx.x, fx.y, fx.width, fx.depth, walls,
                            snap_dist=36.0, current_rotation=fx.rotation, symbol_type=fx.symbol_type,
                        )
                        fx.x, fx.y, fx.rotation = sx, sy, rot
                        resolve_fixture_surface(fx, rooms)
                self.save_state()
                self.emit("selection-changed", self.selected_items)
                self.emit("content-changed")
                self.queue_draw()
                parent_popover.popdown()

            rot_cw_btn = Gtk.Button(label="Rotate 90° CW")
            rot_cw_btn.connect("clicked", lambda _b: _rotate_sel_fixtures(90.0))
            box.append(rot_cw_btn)

            rot_ccw_btn = Gtk.Button(label="Rotate 90° CCW")
            rot_ccw_btn.connect("clicked", lambda _b: _rotate_sel_fixtures(-90.0))
            box.append(rot_ccw_btn)

            snap_wall_btn = Gtk.Button(label="Snap to Nearest Wall")
            snap_wall_btn.connect("clicked", lambda _b: _snap_sel_fixtures())
            box.append(snap_wall_btn)

            del_fix_btn = Gtk.Button(label="Delete Selected")
            del_fix_btn.connect(
                "clicked", lambda _b: (
                    self.delete_selected(),
                    self.save_state(),
                    parent_popover.popdown()))
            box.append(del_fix_btn)

        if selected_columns:
            col_sep = Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL)
            box.append(col_sep)

            if len(selected_columns) == 2 and (len(selected_doors) == 1 or len(selected_windows) == 1):
                anchor_item = selected_doors[0] if selected_doors else selected_windows[0]
                anchor_obj = anchor_item["object"][1]
                anchor_id = getattr(anchor_obj, "identifier", "")
                anchor_lbl = "Center Columns on Door" if selected_doors else "Center Columns on Window"
                if anchor_id and hasattr(self, "center_selected_columns_on_door"):
                    center_btn = Gtk.Button(label=anchor_lbl)
                    center_btn.connect(
                        "clicked",
                        lambda _b, aid=anchor_id: (
                            self.center_selected_columns_on_door(
                                aid,
                                selected_columns[0]["object"],
                                selected_columns[1]["object"],
                            ),
                            parent_popover.popdown(),
                        ),
                    )
                    box.append(center_btn)

            from ..geometry.columns import get_constraints_for_column
            sel_col_ids = {
                getattr(it["object"], "identifier", "")
                for it in selected_columns
                if getattr(it["object"], "identifier", "")
            }
            if any(get_constraints_for_column(self, cid) for cid in sel_col_ids):
                unconstrain_btn = Gtk.Button(label="Remove Symmetry Constraint")
                unconstrain_btn.connect(
                    "clicked",
                    lambda _b, ids=sel_col_ids: (
                        self.remove_column_constraints_for(ids),
                        parent_popover.popdown(),
                    ),
                )
                box.append(unconstrain_btn)

            def _rotate_sel_columns(delta_deg: float) -> None:
                for it in selected_columns:
                    col = it["object"]
                    if not self.is_object_on_locked_layer(col):
                        col.rotation = (float(col.rotation) + delta_deg) % 360.0
                self.save_state()
                self.emit("selection-changed", self.selected_items)
                self.emit("content-changed")
                self.queue_draw()
                parent_popover.popdown()

            rot_col_btn = Gtk.Button(label="Rotate 90° CW")
            rot_col_btn.connect("clicked", lambda _b: _rotate_sel_columns(90.0))
            box.append(rot_col_btn)

            del_col_btn = Gtk.Button(label="Delete Selected")
            del_col_btn.connect(
                "clicked",
                lambda _b: (
                    self.delete_selected(),
                    self.save_state(),
                    parent_popover.popdown(),
                ),
            )
            box.append(del_col_btn)

        if selected_beams:
            beam_sep = Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL)
            box.append(beam_sep)

            if hasattr(self, "flip_selected_beam_cantilevers"):
                flip_beam_btn = Gtk.Button(label="Flip Cantilevers / Ends")
                flip_beam_btn.connect(
                    "clicked",
                    lambda _b: (
                        self.flip_selected_beam_cantilevers(),
                        parent_popover.popdown(),
                    ),
                )
                box.append(flip_beam_btn)

            if hasattr(self, "align_selected_beams_to_ceiling"):
                ceil_beam_btn = Gtk.Button(label="Flush Beam to Ceiling")
                ceil_beam_btn.connect(
                    "clicked",
                    lambda _b: (
                        self.align_selected_beams_to_ceiling(),
                        parent_popover.popdown(),
                    ),
                )
                box.append(ceil_beam_btn)

            del_beam_btn = Gtk.Button(label="Delete Selected")
            del_beam_btn.connect(
                "clicked",
                lambda _b: (
                    self.delete_selected(),
                    self.save_state(),
                    parent_popover.popdown(),
                ),
            )
            box.append(del_beam_btn)

        if selected_railings:
            rail_sep = Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL)
            box.append(rail_sep)

            if hasattr(self, "flip_selected_railings"):
                flip_rail_btn = Gtk.Button(label="Flip Railing Ends")
                flip_rail_btn.connect(
                    "clicked",
                    lambda _b: (
                        self.flip_selected_railings(),
                        parent_popover.popdown(),
                    ),
                )
                box.append(flip_rail_btn)

            del_rail_btn = Gtk.Button(label="Delete Selected")
            del_rail_btn.connect(
                "clicked",
                lambda _b: (
                    self.delete_selected(),
                    self.save_state(),
                    parent_popover.popdown(),
                ),
            )
            box.append(del_rail_btn)

        if selected_stairs:
            stair_sep = Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL)
            box.append(stair_sep)
            any_disabled = any(
                not getattr(it["object"], "has_opening_railing", False)
                for it in selected_stairs
            )
            lbl = (
                "Enable Floor Cutout Guardrail"
                if any_disabled
                else "Disable Floor Cutout Guardrail"
            )

            def _toggle_stair_opening_rail(_btn, enable=any_disabled):
                from ..geometry.room_holes import sync_stair_holes
                for it in selected_stairs:
                    st = it["object"]
                    if not self.is_object_on_locked_layer(st):
                        st.has_opening_railing = enable
                sync_stair_holes(self)
                self.save_state()
                self.emit("selection-changed", self.selected_items)
                self.emit("content-changed")
                self.queue_draw()
                parent_popover.popdown()

            stair_rail_btn = Gtk.Button(label=lbl)
            stair_rail_btn.connect("clicked", _toggle_stair_opening_rail)
            box.append(stair_rail_btn)

        non_ceiling_openings = [
            it for it in selected_floor_openings
            if not getattr(it["object"], "ceiling_only", False)
        ]
        if non_ceiling_openings:
            fo_sep = Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL)
            box.append(fo_sep)
            any_fo_disabled = any(
                not getattr(it["object"], "has_railing", False)
                for it in non_ceiling_openings
            )
            fo_lbl = "Enable Guardrail" if any_fo_disabled else "Disable Guardrail"

            def _toggle_fo_rail(_btn, enable=any_fo_disabled):
                from ..geometry.room_holes import sync_stair_holes
                for it in non_ceiling_openings:
                    op = it["object"]
                    if not self.is_object_on_locked_layer(op):
                        op.has_railing = enable
                sync_stair_holes(self)
                self.save_state()
                self.emit("selection-changed", self.selected_items)
                self.emit("content-changed")
                self.queue_draw()
                parent_popover.popdown()

            fo_rail_btn = Gtk.Button(label=fo_lbl)
            fo_rail_btn.connect("clicked", _toggle_fo_rail)
            box.append(fo_rail_btn)

        # Position the popover at the click location
        rect = Gdk.Rectangle()
        rect.x = int(x)
        rect.y = int(y)
        rect.width = 1
        rect.height = 1
        parent_popover.set_pointing_to(rect)

        # Set the popover's parent to the canvas (self)
        parent_popover.set_parent(self)

        # Show the popover
        parent_popover.popup()

    def _present_context_submenu(
        self,
        widget: Gtk.Widget,
        parent_popover: Gtk.Popover,
        title: str,
        build_buttons: Callable[[Callable[[], None]], List[Gtk.Widget]],
        *,
        position: Optional[Gtk.PositionType] = None,
    ) -> Optional[Gtk.Popover]:
        """Display a right-click submenu safely across Linux/Windows and macOS.

        On macOS, creating a nested child ``Gtk.Popover`` inside an open popover
        triggers Quartz focus-out auto-dismiss. Instead, swap the parent popover's
        child in place with a Back button to return to the root context menu.
        """
        if sys.platform == "darwin":
            orig_child = parent_popover.get_child()
            sub_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
            for setter in (
                sub_box.set_margin_top,
                sub_box.set_margin_bottom,
                sub_box.set_margin_start,
                sub_box.set_margin_end,
            ):
                setter(6)

            back_btn = Gtk.Button(label="\u2190 Back")
            back_btn.add_css_class("flat")

            def _go_back(_b: Gtk.Button) -> None:
                if orig_child is not None:
                    parent_popover.set_child(orig_child)

            back_btn.connect("clicked", _go_back)
            sub_box.append(back_btn)

            if title:
                lbl = Gtk.Label(label=f"<b>{title}</b>", use_markup=True)
                sub_box.append(lbl)

            for btn in build_buttons(parent_popover.popdown):
                sub_box.append(btn)

            parent_popover.set_child(sub_box)
            return None

        popover = Gtk.Popover()
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        for setter in (
            box.set_margin_top,
            box.set_margin_bottom,
            box.set_margin_start,
            box.set_margin_end,
        ):
            setter(6)
        popover.set_child(box)

        if title:
            lbl = Gtk.Label(label=f"<b>{title}</b>", use_markup=True)
            box.append(lbl)

        def _close_both() -> None:
            popover.popdown()
            parent_popover.popdown()

        for btn in build_buttons(_close_both):
            box.append(btn)

        popover.set_parent(widget)
        if position is not None:
            popover.set_position(position)
        allocation = widget.get_allocation()
        rect = Gdk.Rectangle()
        rect.x = allocation.width
        rect.y = (
            allocation.height // 2
            if position == Gtk.PositionType.RIGHT
            else allocation.height
        )
        rect.width = 1
        rect.height = 1
        popover.set_pointing_to(rect)
        popover.popup()
        return popover

    def show_change_door_type_submenu(
            self,
            widget: Gtk.Widget,
            selected_doors: list,
            parent_popover: Gtk.Popover) -> None:
        """
        Display a submenu popover for changing the type of selected doors.

        This method creates a submenu listing all available door types (swapping
        in place on macOS to avoid nested Quartz popover bugs).

        Args:
            widget: The Gtk widget to anchor the submenu popover to.
            selected_doors: List of selected door items to update.
            parent_popover: The parent popover to close after selection.

        Returns:
            None
        """
        door_types = [
            "single",
            "double",
            "sliding",
            "frame",
            "pocket",
            "bi-fold",
            "double bi-fold",
            "garage",
        ]

        def _build(close_fn: Callable[[], None]) -> List[Gtk.Widget]:
            buttons: List[Gtk.Widget] = []
            for dt in door_types:
                btn = Gtk.Button(label=dt)

                def _clicked(_b: Gtk.Button, chosen: str = dt) -> None:
                    for door_item in selected_doors:
                        _wall, door, _ratio = door_item["object"]
                        door.door_type = chosen
                    self.queue_draw()
                    close_fn()

                btn.connect("clicked", _clicked)
                buttons.append(btn)
            return buttons

        self._present_context_submenu(widget, parent_popover, "", _build)

    def on_change_door_type_selected(
            self,
            new_type: str,
            selected_doors: list,
            popover: Optional[Gtk.Popover],
            parent_popover: Gtk.Popover) -> None:
        """
        Handle selection of a new door type from the submenu.

        Updates the door type for all selected doors, redraws the canvas, and closes both the submenu and parent popover.

        Args:
            new_type (str): The new door type to apply.
            selected_doors (list): List of selected door items to update.
            popover (Gtk.Popover | None): The submenu popover to close.
            parent_popover (Gtk.Popover): The parent popover to close.

        Returns:
            None
        """
        for door_item in selected_doors:
            wall, door, ratio = door_item["object"]
            door.door_type = new_type
        self.queue_draw()
        if popover is not None:
            popover.popdown()  # Hide the sub-menu popover
        parent_popover.popdown()  # Hide the parent right-click popover

    def same_selection(self, a, b):
        # compare by identity first
        if a is b:
            return True
        if isinstance(a, tuple) and isinstance(b, tuple):
            # (wall, door/window, ratio) 3-tuples: compare opening object by identity or identifier
            if len(a) == 3 and len(b) == 3:
                if a[1] is b[1]:
                    return True
                ida = getattr(a[1], "identifier", None)
                idb = getattr(b[1], "identifier", None)
                if ida and idb:
                    return ida == idb
            return a == b
        # fall back to identifier match if available
        ida = getattr(a, "identifier", None)
        idb = getattr(b, "identifier", None)
        if ida and idb:
            return ida == idb
        return False

    def show_change_window_type_submenu(
            self,
            widget: Gtk.Widget,
            selected_windows: list,
            parent_popover: Gtk.Popover) -> None:
        """
        Display a submenu popover for changing the type of selected windows.

        This method creates a submenu listing all available window types (swapping
        in place on macOS to avoid nested Quartz popover bugs).

        Args:
            widget (Gtk.Widget): The widget to anchor the submenu popover to.
            selected_windows (list): List of selected window items to update.
            parent_popover (Gtk.Popover): The parent popover to close after selection.

        Returns:
            None
        """
        window_types = ["sliding", "fixed", "double-hung"]

        def _build(close_fn: Callable[[], None]) -> List[Gtk.Widget]:
            buttons: List[Gtk.Widget] = []
            for wt in window_types:
                btn = Gtk.Button(label=wt)

                def _clicked(_b: Gtk.Button, chosen: str = wt) -> None:
                    for win_item in selected_windows:
                        _wall, win, _ratio = win_item["object"]
                        win.window_type = chosen
                    self.queue_draw()
                    close_fn()

                btn.connect("clicked", _clicked)
                buttons.append(btn)
            return buttons

        self._present_context_submenu(widget, parent_popover, "", _build)

    def on_change_window_type_selected(
            self,
            new_type: str,
            selected_windows: list,
            popover: Optional[Gtk.Popover],
            parent_popover: Gtk.Popover) -> None:
        """
        Handle selection of a new window type from the submenu.

        Updates the window type for all selected windows, redraws the canvas, and closes both the submenu and parent popover.

        Args:
            new_type (str): The new window type to apply.
            selected_windows (list): List of selected window items to update.
            popover (Gtk.Popover | None): The submenu popover to close.
            parent_popover (Gtk.Popover): The parent popover to close.

        Returns:
            None
        """
        for window_item in selected_windows:
            wall, window, ratio = window_item["object"]
            window.window_type = new_type
        self.queue_draw()
        if popover is not None:
            popover.popdown()  # Hide the sub-menu popover
        parent_popover.popdown()  # Hide the parent right-click popover

    def toggle_polyline_style(
            self,
            selected_polylines: list,
            popover: Gtk.Popover,
            style: str) -> None:
        """
        Toggle or set the style of selected polylines.

        This method updates the style ("solid" or "dashed") of all selected polylines based on the given style argument.
        If style is "toggle", it switches each polyline's style between "solid" and "dashed".
        After updating, it redraws the canvas and closes the popover.

        Args:
            selected_polylines (list): List of selected polyline items to update.
            popover (Gtk.Popover): The popover to close after the action.
            style (str): The style to apply ("solid", "dashed", or "toggle").

        Returns:
            None
        """
        if style == "dashed":
            for polyline in selected_polylines:
                polyline["object"].style = "solid"
            self.queue_draw()
            popover.popdown()
        elif style == "solid":
            for polyline in selected_polylines:
                polyline["object"].style = "dashed"
            self.queue_draw()
            popover.popdown()
        elif style == "toggle":
            for polyline in selected_polylines:
                polyline["object"].style = "dashed" if polyline["object"].style == "solid" else "solid"
            self.queue_draw()
            popover.popdown()

    def show_move_to_layer_submenu(self, widget, parent_popover):
        """Show submenu to move selected objects to a different layer."""

        def _build(close_fn: Callable[[], None]) -> List[Gtk.Widget]:
            buttons: List[Gtk.Widget] = []
            for layer in self.layers:
                layer_name = layer.name
                if layer.id == self.active_layer_id:
                    layer_name += " (Active)"
                btn = Gtk.Button(label=layer_name)

                def _clicked(_b: Gtk.Button, lid: str = layer.id) -> None:
                    self._apply_move_to_layer(lid)
                    close_fn()

                btn.connect("clicked", _clicked)
                buttons.append(btn)
            return buttons

        self._present_context_submenu(widget, parent_popover, "Select Layer", _build)

    def _apply_move_to_layer(self, layer_id: str) -> None:
        """Move currently selected objects to ``layer_id``."""
        changed = False
        for item in self.selected_items:
            otype = item.get("type")
            obj = item["object"]

            real_obj = obj
            if otype in ("door", "window"):
                if isinstance(obj, tuple) and len(obj) >= 2:
                    real_obj = obj[1]
            elif otype == "vertex":
                if isinstance(obj, tuple) and len(obj) >= 1:
                    real_obj = obj[0]  # The room
            elif otype in ("wall_handle", "polyline_handle", "dimension_handle"):
                if isinstance(obj, tuple) and len(obj) >= 1:
                    real_obj = obj[0]

            if hasattr(real_obj, "layer_id") and real_obj.layer_id != layer_id:
                real_obj.layer_id = layer_id
                changed = True

        if changed:
            self.save_state()
            self.queue_draw()

    def on_move_to_layer_selected(self, layer_id, popover, parent_popover):
        """Handle layer selection from submenu."""
        self._apply_move_to_layer(layer_id)
        if popover is not None:
            popover.popdown()
        parent_popover.popdown()

    def set_ext_int(
            self,
            selected_walls: list,
            state: bool,
            popover: Gtk.Popover) -> None:
        """
        Set the exterior or interior state of selected walls.

        This method updates the 'exterior_wall' property of each selected wall to the given state (True for exterior, False for interior).
        After updating, it redraws the canvas and closes the popover.

        Args:
            selected_walls (list): List of selected wall items to update.
            state (bool): The state to set (True for exterior, False for interior).
            popover (Gtk.Popover): The popover to close after the action.

        Returns:
            None
        """
        for wall in selected_walls:
            wall["object"].exterior_wall = state
        self.queue_draw()
        popover.popdown()

    def add_remove_footer(
            self,
            selected_walls: list,
            popover: Gtk.Popover,
            state: bool) -> None:
        """Add or remove a footer for selected unlocked ground-floor walls.

        Enabling a footer is restricted to walls on the ground-floor level;
        removing a footer is permitted on any unlocked wall. Pushes an undo
        snapshot and emits ``content-changed`` when at least one wall changes.

        Args:
            selected_walls: List of selected wall items to update.
            popover: Context-menu popover to close after the action.
            state: Desired footer state (``True`` to add, ``False`` to remove).
        """
        layers = getattr(self, "layers", ())
        levels = getattr(self, "levels", ())
        is_locked = getattr(self, "is_object_on_locked_layer", None)
        changed = False
        for wall in selected_walls:
            w_obj = wall["object"]
            if callable(is_locked) and is_locked(w_obj):
                continue
            if getattr(w_obj, "locked", False):
                continue
            if state and not is_layer_on_ground_floor(
                getattr(w_obj, "layer_id", ""), layers, levels
            ):
                continue
            if bool(getattr(w_obj, "footer", False)) != bool(state):
                w_obj.footer = bool(state)
                changed = True
        if changed:
            if hasattr(self, "save_state"):
                self.save_state()
            if hasattr(self, "emit"):
                self.emit("content-changed")
            self.queue_draw()
        popover.popdown()

    def toggle_door_orientation(
            self,
            selected_doors: list,
            popover: Gtk.Popover | None = None,
            inswing: bool = False,
            outswing: bool = False) -> None:
        """
        Toggle or set the orientation of selected doors.

        This method updates the 'orientation' property of each selected door to "inswing" or "outswing"
        based on the provided arguments. If neither argument is True, it toggles the orientation.
        After updating, it redraws the canvas and closes the popover if provided.

        Args:
            selected_doors (list): List of selected door items to update.
            popover (Gtk.Popover | None): Optional popover to close after the action.
            inswing (bool, optional): If True, set orientation to "inswing".
            outswing (bool, optional): If True, set orientation to "outswing".

        Returns:
            None
        """
        for door_item in selected_doors:
            wall, door, ratio = door_item["object"]
            if inswing:
                door.orientation = "inswing"
            elif outswing:
                door.orientation = "outswing"
            else:
                door.orientation = "inswing" if door.orientation == "outswing" else "outswing"
        self.save_state()
        self.emit("content-changed")
        self.queue_draw()
        if popover is not None:
            popover.popdown()

    def toggle_door_swing(
            self,
            selected_doors: list,
            popover: Gtk.Popover | None = None) -> None:
        """
        Toggle the swing direction of selected doors.

        This method switches the 'swing' property of each selected door between "left" and "right".
        After updating, it redraws the canvas and closes the popover if provided.

        Args:
            selected_doors (list): List of selected door items to update.
            popover (Gtk.Popover | None): Optional popover to close after the action.

        Returns:
            None
        """
        for door_item in selected_doors:
            wall, door, ratio = door_item["object"]
            door.swing = "left" if door.swing == "right" else "right"
        self.save_state()
        self.emit("content-changed")
        self.queue_draw()
        if popover is not None:
            popover.popdown()

    def mirror_dimension_offset(
            self,
            selected_dimensions: list,
            popover: Gtk.Popover | None = None) -> None:
        """
        Mirror the offset of selected dimensions to the other side of the dimension line.

        This negates the offset property of each selected dimension, effectively
        flipping the dimension label to the opposite side of the measured line.

        Args:
            selected_dimensions (list): List of selected dimension items.
            popover (Gtk.Popover): The popover to close after the action.

        Returns:
            None
        """
        for dim_item in selected_dimensions:
            dim = dim_item["object"]
            
            # Find closest wall parallel to dimension
            dx = dim.end[0] - dim.start[0]
            dy = dim.end[1] - dim.start[1]
            dim_len = math.hypot(dx, dy)
            if dim_len == 0:
                dim.offset = -dim.offset
                continue
            
            # Center of dimension
            cx = (dim.start[0] + dim.end[0]) / 2
            cy = (dim.start[1] + dim.end[1]) / 2
            
            best_wall = None
            best_dist = 50.0 # Tolerance in inches (offset is usually ~12-24)
            
            for wall_set in self.wall_sets:
                for wall in wall_set:
                    # Check if parallel
                    w_dx = wall.end[0] - wall.start[0]
                    w_dy = wall.end[1] - wall.start[1]
                    w_len = math.hypot(w_dx, w_dy)
                    if w_len == 0: continue
                    
                    # Dot product of normalized vectors to check parallel alignment
                    dot = (dx/dim_len) * (w_dx/w_len) + (dy/dim_len) * (w_dy/w_len)
                    if abs(dot) < 0.9: continue # Not parallel
                    
                    # Check distance from center to wall segment
                    dist = self.distance_point_to_segment((cx, cy), wall.start, wall.end)
                    
                    if dist < best_dist:
                        best_dist = dist
                        best_wall = wall
            
            if best_wall:
                # Re-calculate corners for the "Other" side
                start = best_wall.start
                end = best_wall.end
                
                ux = (end[0] - start[0])
                uy = (end[1] - start[1])
                length = math.hypot(ux, uy)
                if length > 0:
                    ux /= length
                    uy /= length
                
                px, py = -uy, ux # Normal
                
                # Vector from wall start to dim center
                mx = cx - start[0]
                my = cy - start[1]
                
                # Cross product to determine current side
                cross = ux * my - uy * mx
                current_side = 1.0 if cross >= 0 else -1.0
                
                # New side (flip direction)
                new_direction = -current_side
                
                # Re-run logic for the new side
                half_width = best_wall.width / 2.0
                edge_offset_x = px * half_width * new_direction
                edge_offset_y = py * half_width * new_direction
                
                edge_offset_vector = (edge_offset_x, edge_offset_y)
                edge_start_simple = (start[0] + edge_offset_x, start[1] + edge_offset_y)
                edge_end_simple = (end[0] + edge_offset_x, end[1] + edge_offset_y)
                
                # Calculate true corner points
                new_start = self._get_corner_point_for_dimension(
                    best_wall, start, edge_start_simple, edge_offset_vector)
                new_end = self._get_corner_point_for_dimension(
                    best_wall, end, edge_end_simple, edge_offset_vector)
                
                dim.start = new_start
                dim.end = new_end
                
                # Flip offset sign to keep outward orientation
                dim.offset = -dim.offset
            else:
                # Fallback if no wall found
                dim.offset = -dim.offset

        self.save_state()
        self.emit("content-changed")
        self.queue_draw()
        if popover is not None:
            try:
                popover.popdown()
            except BaseException:
                pass

    def get_selectable_items_at_point(
        self,
        x: float,
        y: float,
        *,
        include_vertices: bool = True,
    ) -> List[Dict[str, Any]]:
        """Collect all visible, unlocked selectable objects under device point ``(x, y)``.

        Candidates are ordered front-to-back and deduplicated cleanly so both Tab-cycling
        and the SH3D-style right-click ``Select Object`` submenu share identical hit-testing.
        """
        pixels_per_inch = getattr(self.config, "PIXELS_PER_INCH", 2.0)
        T = self.zoom * pixels_per_inch
        click_pt = (x, y)
        if hasattr(self, "device_to_model"):
            model_pt = self.device_to_model(x, y, pixels_per_inch)
        else:
            model_pt = ((x - self.offset_x) / T, (y - self.offset_y) / T)
        mx, my = model_pt
        fixed_threshold = 10.0
        handle_hit_r = max(getattr(self, "handle_radius", 10), 12)

        candidates: List[Dict[str, Any]] = []
        seen_keys: set[tuple[Any, ...]] = set()

        def _add_candidate(item: Dict[str, Any]) -> None:
            itype = item.get("type")
            obj = item.get("object")
            if itype in ("vertex", "opening_vertex") and isinstance(obj, tuple) and len(obj) == 2:
                key: tuple[Any, ...] = (itype, id(obj[0]), int(obj[1]))
            elif itype in ("door", "window") and isinstance(obj, tuple) and len(obj) == 3:
                key = (itype, id(obj[1]))
            else:
                key = (itype, id(obj))
            if key not in seen_keys:
                seen_keys.add(key)
                candidates.append(item)

        # 1. Doors & Windows
        for door_item in getattr(self, "doors", []):
            wall, door, ratio = door_item
            if wall is None or self.is_object_on_locked_layer(door) or not self.is_object_on_visible_layer(door) or not self.is_object_on_visible_layer(wall):
                continue
            H = get_point_on_wall(wall, ratio)
            d = get_wall_direction(wall, ratio)
            length = math.hypot(d[0], d[1])
            if length > 1e-6:
                du = (d[0] / length, d[1] / length)
                pu = (-du[1], du[0])
                w = float(getattr(door, "width", 36.0) or 36.0)
                t = float(getattr(wall, "width", None) or getattr(self.config, "DEFAULT_WALL_WIDTH", 6.0))
                hs = (H[0] - (w / 2.0) * du[0], H[1] - (w / 2.0) * du[1])
                he = (H[0] + (w / 2.0) * du[0], H[1] + (w / 2.0) * du[1])
                poly_dev = [
                    self.model_to_device(pt[0], pt[1], pixels_per_inch)
                    for pt in (
                        (hs[0] - (t / 2.0) * pu[0], hs[1] - (t / 2.0) * pu[1]),
                        (hs[0] + (t / 2.0) * pu[0], hs[1] + (t / 2.0) * pu[1]),
                        (he[0] + (t / 2.0) * pu[0], he[1] + (t / 2.0) * pu[1]),
                        (he[0] - (t / 2.0) * pu[0], he[1] - (t / 2.0) * pu[1]),
                    )
                ]
                if self._point_in_polygon(click_pt, poly_dev):
                    _add_candidate({"type": "door", "object": door_item})
            else:
                dc = self.model_to_device(H[0], H[1], pixels_per_inch)
                if math.hypot(click_pt[0] - dc[0], click_pt[1] - dc[1]) < fixed_threshold * 2:
                    _add_candidate({"type": "door", "object": door_item})

        for window_item in getattr(self, "windows", []):
            wall, window, ratio = window_item
            if wall is None or self.is_object_on_locked_layer(window) or not self.is_object_on_visible_layer(window) or not self.is_object_on_visible_layer(wall):
                continue
            H = get_point_on_wall(wall, ratio)
            d = get_wall_direction(wall, ratio)
            length = math.hypot(d[0], d[1])
            if length > 1e-6:
                du = (d[0] / length, d[1] / length)
                pu = (-du[1], du[0])
                w = float(getattr(window, "width", 36.0) or 36.0)
                t = float(getattr(wall, "width", None) or getattr(self.config, "DEFAULT_WALL_WIDTH", 6.0))
                hs = (H[0] - (w / 2.0) * du[0], H[1] - (w / 2.0) * du[1])
                he = (H[0] + (w / 2.0) * du[0], H[1] + (w / 2.0) * du[1])
                poly_dev = [
                    self.model_to_device(pt[0], pt[1], pixels_per_inch)
                    for pt in (
                        (hs[0] - (t / 2.0) * pu[0], hs[1] - (t / 2.0) * pu[1]),
                        (hs[0] + (t / 2.0) * pu[0], hs[1] + (t / 2.0) * pu[1]),
                        (he[0] + (t / 2.0) * pu[0], he[1] + (t / 2.0) * pu[1]),
                        (he[0] - (t / 2.0) * pu[0], he[1] - (t / 2.0) * pu[1]),
                    )
                ]
                if self._point_in_polygon(click_pt, poly_dev):
                    _add_candidate({"type": "window", "object": window_item})
            else:
                wc = self.model_to_device(H[0], H[1], pixels_per_inch)
                if math.hypot(click_pt[0] - wc[0], click_pt[1] - wc[1]) < fixed_threshold * 2:
                    _add_candidate({"type": "window", "object": window_item})

        # 2. Columns, Beams & Fixtures (upper/countertop first)
        col_tol = 4.0 / max(0.1, T)
        for col in getattr(self, "columns", []):
            if self.is_object_on_locked_layer(col) or not self.is_object_on_visible_layer(col):
                continue
            if hasattr(col, "point_inside") and col.point_inside(mx, my, tolerance=col_tol):
                _add_candidate({"type": "column", "object": col})

        beam_tol = max(3.0, 6.0 / max(0.1, T))
        for beam in getattr(self, "beams", []):
            if self.is_object_on_locked_layer(beam) or not self.is_object_on_visible_layer(beam):
                continue
            if hasattr(beam, "point_inside") and beam.point_inside(mx, my, tolerance=beam_tol):
                _add_candidate({"type": "beam", "object": beam})

        rail_tol = max(3.0, 6.0 / max(0.1, T))
        for rail in getattr(self, "railings", []):
            if self.is_object_on_locked_layer(rail) or not self.is_object_on_visible_layer(rail):
                continue
            if hasattr(rail, "point_inside") and rail.point_inside(mx, my, tolerance=rail_tol):
                _add_candidate({"type": "railing", "object": rail})

        ordered_fixtures = sorted(
            getattr(self, "fixtures", []),
            key=lambda f: (2 if getattr(f, "is_upper", False) else (1 if getattr(f, "mount_surface", "") == "countertop" else 0)),
            reverse=True,
        )
        for fix in ordered_fixtures:
            if self.is_object_on_locked_layer(fix) or not self.is_object_on_visible_layer(fix):
                continue
            if hasattr(fix, "point_inside") and fix.point_inside(mx, my):
                _add_candidate({"type": "fixture", "object": fix})

        # 3. Stairs
        for stair in getattr(self, "stairs", []):
            if self.is_object_on_locked_layer(stair) or not self.is_object_on_visible_layer(stair):
                continue
            if self._hit_test_stair_at_point(stair, mx, my):
                _add_candidate({"type": "stair", "object": stair})

        # 4. Texts, Dimensions, Dimension Chains, Callouts, Polylines, Circles, Arcs
        for text in getattr(self, "texts", []):
            if self.is_object_on_locked_layer(text) or not self.is_object_on_visible_layer(text):
                continue
            text_widget = self.model_to_device(text.x, text.y, pixels_per_inch)
            text_width = getattr(text, 'width', 100) * T
            text_height = getattr(text, 'height', 30) * T
            if (text_widget[0] <= click_pt[0] <= text_widget[0] + text_width and
                    text_widget[1] <= click_pt[1] <= text_widget[1] + text_height):
                _add_candidate({"type": "text", "object": text})

        for dimension in getattr(self, "dimensions", []):
            if self.is_object_on_locked_layer(dimension) or not self.is_object_on_visible_layer(dimension):
                continue
            start, end, offset = dimension.start, dimension.end, dimension.offset
            dx, dy = end[0] - start[0], end[1] - start[1]
            length = math.hypot(dx, dy)
            if length == 0:
                continue
            ux, uy = dx / length, dy / length
            px, py = -uy, ux
            dim_start = (start[0] + offset * px, start[1] + offset * py)
            dim_end = (end[0] + offset * px, end[1] + offset * py)
            dim_start_dev = self.model_to_device(dim_start[0], dim_start[1], pixels_per_inch)
            dim_end_dev = self.model_to_device(dim_end[0], dim_end[1], pixels_per_inch)
            if self.distance_point_to_segment(click_pt, dim_start_dev, dim_end_dev) < fixed_threshold:
                _add_candidate({"type": "dimension", "object": dimension})

        for chain in getattr(self, "dimension_chains", []):
            if self.is_object_on_locked_layer(chain) or not self.is_object_on_visible_layer(chain):
                continue
            pts = getattr(chain, "points", [])
            if len(pts) >= 2:
                p0, p1 = pts[0], pts[1]
                dx, dy = p1[0] - p0[0], p1[1] - p0[1]
                blen = math.hypot(dx, dy)
                if blen > 1e-4:
                    ux, uy = dx / blen, dy / blen
                    px, py = -uy, ux
                    projs = [(p[0] - p0[0]) * ux + (p[1] - p0[1]) * uy for p in pts]
                    c_start = (p0[0] + min(projs) * ux + chain.offset * px, p0[1] + min(projs) * uy + chain.offset * py)
                    c_end = (p0[0] + max(projs) * ux + chain.offset * px, p0[1] + max(projs) * uy + chain.offset * py)
                    c_start_dev = self.model_to_device(c_start[0], c_start[1], pixels_per_inch)
                    c_end_dev = self.model_to_device(c_end[0], c_end[1], pixels_per_inch)
                    if self.distance_point_to_segment(click_pt, c_start_dev, c_end_dev) < fixed_threshold:
                        _add_candidate({"type": "dimension_chain", "object": chain})

        for callout in getattr(self, "leader_callouts", []):
            if self.is_object_on_locked_layer(callout) or not self.is_object_on_visible_layer(callout):
                continue
            tip_dev = self.model_to_device(callout.tip[0], callout.tip[1], pixels_per_inch)
            elbow_dev = self.model_to_device(callout.elbow[0], callout.elbow[1], pixels_per_inch)
            shoulder_dev = self.model_to_device(callout.shoulder[0], callout.shoulder[1], pixels_per_inch)
            if (self.distance_point_to_segment(click_pt, tip_dev, elbow_dev) < fixed_threshold or
                    self.distance_point_to_segment(click_pt, elbow_dev, shoulder_dev) < fixed_threshold):
                _add_candidate({"type": "leader_callout", "object": callout})

        for poly_list in getattr(self, "polyline_sets", []):
            for pl in poly_list:
                if self.is_object_on_locked_layer(pl) or not self.is_object_on_visible_layer(pl):
                    continue
                p1 = self.model_to_device(pl.start[0], pl.start[1], pixels_per_inch)
                p2 = self.model_to_device(pl.end[0], pl.end[1], pixels_per_inch)
                if self.distance_point_to_segment(click_pt, p1, p2) < fixed_threshold:
                    _add_candidate({
                        "type": "polyline",
                        "object": pl,
                        "identifier": getattr(pl, "identifier", None),
                        "_obj_id": id(pl),
                    })

        for circle in getattr(self, "circles", []):
            if self.is_object_on_locked_layer(circle) or not self.is_object_on_visible_layer(circle):
                continue
            center_widget = self.model_to_device(circle.center[0], circle.center[1], pixels_per_inch)
            radius_widget = circle.radius * T
            dist = math.hypot(click_pt[0] - center_widget[0], click_pt[1] - center_widget[1])
            if abs(dist - radius_widget) < fixed_threshold:
                _add_candidate({"type": "circle", "object": circle})

        for arc in getattr(self, "arcs", []):
            if self.is_object_on_locked_layer(arc) or not self.is_object_on_visible_layer(arc):
                continue
            center_widget = self.model_to_device(arc.center[0], arc.center[1], pixels_per_inch)
            radius_widget = arc.radius * T
            dist = math.hypot(click_pt[0] - center_widget[0], click_pt[1] - center_widget[1])
            if abs(dist - radius_widget) < fixed_threshold:
                angle = math.atan2(click_pt[1] - center_widget[1], click_pt[0] - center_widget[0])
                angle_norm = self.normalize_angle(angle)
                start_norm = self.normalize_angle(arc.start_angle)
                end_norm = self.normalize_angle(arc.end_angle)
                if start_norm < end_norm:
                    in_angle = start_norm <= angle_norm <= end_norm
                else:
                    in_angle = angle_norm >= start_norm or angle_norm <= end_norm
                if in_angle:
                    _add_candidate({"type": "arc", "object": arc})

        # 5. Walls (straight and curved)
        for wall_set in getattr(self, "wall_sets", []):
            for wall in wall_set:
                if self.is_object_on_locked_layer(wall) or not self.is_object_on_visible_layer(wall):
                    continue
                if self._hit_test_wall_widget(click_pt, wall, T, fixed_threshold) is not None:
                    _add_candidate({"type": "wall", "object": wall})

        # 6. Floor Opening corners & Floor Openings
        if include_vertices:
            for opening in getattr(self, "floor_openings", []):
                if self.is_object_on_locked_layer(opening) or not self.is_object_on_visible_layer(opening):
                    continue
                for idx, pt in enumerate(getattr(opening, "points", [])):
                    pt_w = ((pt[0] * T) + self.offset_x, (pt[1] * T) + self.offset_y)
                    if math.hypot(click_pt[0] - pt_w[0], click_pt[1] - pt_w[1]) < handle_hit_r:
                        _add_candidate({"type": "opening_vertex", "object": (opening, idx)})

        for opening in getattr(self, "floor_openings", []):
            if self.is_object_on_locked_layer(opening) or not self.is_object_on_visible_layer(opening):
                continue
            poly_widget = [((p[0] * T) + self.offset_x, (p[1] * T) + self.offset_y) for p in opening.points]
            if len(poly_widget) >= 3 and self._point_in_polygon(click_pt, poly_widget):
                _add_candidate({"type": "floor_opening", "object": opening})

        # 7. Room corners & Rooms
        if include_vertices:
            for room in getattr(self, "rooms", []):
                if self.is_object_on_locked_layer(room) or not self.is_object_on_visible_layer(room):
                    continue
                for idx, pt in enumerate(getattr(room, "points", [])):
                    pt_w = ((pt[0] * T) + self.offset_x, (pt[1] * T) + self.offset_y)
                    if math.hypot(click_pt[0] - pt_w[0], click_pt[1] - pt_w[1]) < handle_hit_r:
                        _add_candidate({"type": "vertex", "object": (room, idx)})

        for room in getattr(self, "rooms", []):
            if self.is_object_on_locked_layer(room) or not self.is_object_on_visible_layer(room):
                continue
            poly_widget = [((p[0] * T) + self.offset_x, (p[1] * T) + self.offset_y) for p in room.points]
            if len(poly_widget) >= 3 and self._point_in_polygon(click_pt, poly_widget):
                _add_candidate({"type": "room", "object": room})

        # 8. Roof lines & Roofs
        for roof in getattr(self, "roofs", []):
            if self.is_object_on_locked_layer(roof) or not self.is_object_on_visible_layer(roof):
                continue
            for rline in (getattr(roof, "solved_lines", None) or []) + (getattr(roof, "manual_lines", None) or []):
                p1_dev = self.model_to_device(rline.start[0], rline.start[1], pixels_per_inch)
                p2_dev = self.model_to_device(rline.end[0], rline.end[1], pixels_per_inch)
                if self.distance_point_to_segment(click_pt, p1_dev, p2_dev) < fixed_threshold:
                    _add_candidate({"type": "roof_line", "object": rline, "roof": roof})
            outline = getattr(roof, "outline_points", None)
            if outline and len(outline) >= 3:
                poly_dev = [self.model_to_device(pt[0], pt[1], pixels_per_inch) for pt in outline]
                if self._point_in_polygon(click_pt, poly_dev):
                    _add_candidate({"type": "roof", "object": roof})

        return candidates

    def _format_selectable_item_label(self, item: Dict[str, Any]) -> str:
        """Return a concise human-readable label for a candidate in the Select Object menu."""
        from ..measurement_utils import (
            MeasurementConverter,
            format_metric,
            format_pitch,
            is_metric,
        )
        itype = item.get("type", "")
        obj = item.get("object")
        prefix = "\u2713 " if self._selection_contains_item(item) else ""

        if itype == "door" and isinstance(obj, tuple) and len(obj) == 3:
            door = obj[1]
            cname = getattr(door, "custom_name", "") or ""
            dtype = getattr(door, "door_type", "door") or "door"
            w = float(getattr(door, "width", 36.0) or 36.0)
            w_txt = format_metric(w) if is_metric() else f'{w:.0f}"'
            label = f"Door: {cname}" if cname else f"Door ({dtype}, {w_txt})"
        elif itype == "window" and isinstance(obj, tuple) and len(obj) == 3:
            win = obj[1]
            cname = getattr(win, "custom_name", "") or ""
            wtype = getattr(win, "window_type", "window") or "window"
            w = float(getattr(win, "width", 36.0) or 36.0)
            h = float(getattr(win, "height", 48.0) or 48.0)
            dim_txt = (
                f"{format_metric(w)}\u00d7{format_metric(h)}"
                if is_metric()
                else f'{w:.0f}"\u00d7{h:.0f}"'
            )
            label = f"Window: {cname}" if cname else f"Window ({wtype}, {dim_txt})"
        elif itype == "fixture":
            name = getattr(obj, "custom_name", "") or getattr(obj, "name", "") or getattr(obj, "symbol_type", "Fixture")
            label = f"Fixture: {name}"
        elif itype == "column":
            cname = getattr(obj, "custom_name", "") or ""
            shape = getattr(obj, "shape", "square") or "square"
            col_w = float(getattr(obj, "width", 5.5) or 5.5)
            w_txt = format_metric(col_w) if is_metric() else f'{col_w:.1f}"'
            label = f"Column: {cname}" if cname else f"Column ({shape}, {w_txt})"
        elif itype == "beam":
            from ..geometry.beams import format_beam_callout
            label = f"Beam: {format_beam_callout(obj)}" if obj is not None else "Beam"
        elif itype == "railing":
            from ..geometry.railings import format_railing_callout
            label = f"Railing: {format_railing_callout(obj)}" if obj is not None else "Railing"
        elif itype == "stair":
            cname = getattr(obj, "custom_name", "") or ""
            stype = getattr(obj, "stair_type", "straight") or "straight"
            label = f"Stair: {cname} ({stype})" if cname else f"Stair ({stype})"
        elif itype == "text":
            content = (getattr(obj, "content", "") or "").replace("\n", " ").strip()
            snippet = (content[:22] + "\u2026") if len(content) > 22 else content
            label = f'Text: "{snippet}"' if snippet else "Text"
        elif itype == "dimension":
            length = math.hypot(obj.end[0] - obj.start[0], obj.end[1] - obj.start[1])
            label = f"Dimension ({MeasurementConverter.format_measurement(length)})"
        elif itype == "dimension_chain":
            segs = max(1, len(getattr(obj, "points", [])) - 1)
            label = f"Dimension Chain ({segs} segs)"
        elif itype == "leader_callout":
            txt = (getattr(obj, "text", "") or "").replace("\n", " ").strip()
            snippet = (txt[:22] + "\u2026") if len(txt) > 22 else txt
            label = f'Callout: "{snippet}"' if snippet else "Callout"
        elif itype == "polyline":
            length = math.hypot(obj.end[0] - obj.start[0], obj.end[1] - obj.start[1])
            style = getattr(obj, "style", "solid") or "solid"
            label = f"Polyline ({style}, {MeasurementConverter.format_measurement(length)})"
        elif itype == "circle":
            r_val = float(getattr(obj, "radius", 0.0) or 0.0)
            r_txt = format_metric(r_val) if is_metric() else f'{r_val:.1f}"'
            label = f"Circle (r={r_txt})"
        elif itype == "arc":
            r_val = float(getattr(obj, "radius", 0.0) or 0.0)
            r_txt = format_metric(r_val) if is_metric() else f'{r_val:.1f}"'
            label = f"Arc (r={r_txt})"
        elif itype == "wall":
            cname = getattr(obj, "custom_name", "") or ""
            length = math.hypot(obj.end[0] - obj.start[0], obj.end[1] - obj.start[1])
            kind = "Curved" if getattr(obj, "is_curved", False) else ("Exterior" if getattr(obj, "exterior_wall", False) else "Interior")
            tag = cname or kind
            label = f"Wall ({tag}, {MeasurementConverter.format_measurement(length)})"
        elif itype == "opening_vertex" and isinstance(obj, tuple) and len(obj) == 2:
            op, idx = obj
            oname = getattr(op, "custom_name", "") or getattr(op, "display_label", "") or "Opening"
            label = f"Opening Corner #{idx + 1} ({oname})"
        elif itype == "floor_opening":
            oname = getattr(obj, "custom_name", "") or getattr(obj, "display_label", "") or getattr(obj, "opening_type", "Opening")
            label = f"Floor Opening: {oname}"
        elif itype == "vertex" and isinstance(obj, tuple) and len(obj) == 2:
            room, idx = obj
            rname = getattr(room, "custom_name", "") or getattr(room, "name", "") or ""
            label = f"Room Corner #{idx + 1} ({rname})" if rname else f"Room Corner #{idx + 1}"
        elif itype == "room":
            rname = getattr(obj, "custom_name", "") or getattr(obj, "name", "") or "Room"
            kind = "Slab" if getattr(obj, "is_slab", False) else "Room"
            label = f"{kind}: {rname}"
        elif itype == "roof_line":
            ltype = getattr(obj, "line_type", "line") or "line"
            label = f"Roof Line ({ltype})"
        elif itype == "roof":
            rtype = getattr(obj, "roof_type", "roof") or "roof"
            pitch = float(getattr(obj, "pitch_rise", 6.0) or 6.0)
            pitch_run = float(getattr(obj, "pitch_run", 12.0) or 12.0)
            pitch_txt = format_pitch(pitch, pitch_run) if is_metric() else f"{pitch:.0f}/12"
            label = f"Roof ({rtype}, {pitch_txt})"
        else:
            label = str(itype).replace("_", " ").title()
        return f"{prefix}{label}"

    def show_select_object_submenu(
        self,
        widget: Gtk.Widget,
        candidates: List[Dict[str, Any]],
        parent_popover: Gtk.Popover,
    ) -> None:
        """Display a submenu popover listing stacked objects at the right-click point."""

        def _build(close_fn: Callable[[], None]) -> List[Gtk.Widget]:
            buttons: List[Gtk.Widget] = []
            for cand in candidates:
                btn = Gtk.Button(label=self._format_selectable_item_label(cand))

                def _pick(_b: Gtk.Button, c: Dict[str, Any] = cand) -> None:
                    self.selected_items = [c]
                    self.emit("selection-changed", self.selected_items)
                    self.queue_draw()
                    close_fn()

                btn.connect("clicked", _pick)
                buttons.append(btn)
            return buttons

        self._present_context_submenu(
            widget,
            parent_popover,
            "Select Object",
            _build,
            position=Gtk.PositionType.RIGHT,
        )

    def cycle_selection_at_mouse(self):
        """
        Cycle through overlapping objects at the current mouse position.

        When multiple objects overlap at the mouse position, pressing Tab
        will cycle through them, selecting the next one in the list.
        """
        if not hasattr(self, '_last_mouse_pos') or self._last_mouse_pos is None:
            return

        # _last_mouse_pos is stored in Model Coordinates (inches) by canvas_events.py
        mx, my = self._last_mouse_pos
        pixels_per_inch = getattr(self.config, "PIXELS_PER_INCH", 2.0)
        click_pt = self.model_to_device(mx, my, pixels_per_inch)
        candidates = self.get_selectable_items_at_point(
            click_pt[0], click_pt[1], include_vertices=False
        )
        if not candidates:
            return

        current_idx = -1
        if self.selected_items:
            current_obj = self.selected_items[0].get("object")
            for i, cand in enumerate(candidates):
                if self.same_selection(cand["object"], current_obj):
                    current_idx = i
                    break

        next_idx = (current_idx + 1) % len(candidates)
        self.selected_items = [candidates[next_idx]]
        self.emit('selection-changed', self.selected_items)
        self.queue_draw()
        print(f"Cycled to: {candidates[next_idx]['type']}")

    def convert_walls_to_curved(
            self,
            selected_walls: list,
            popover: Gtk.Popover | None = None) -> None:
        """
        Convert straight walls to curved using a bulge at the midpoint.
        
        Creates a gentle arc by placing a bulge point perpendicular to
        the wall's midpoint at 1/4 of the wall length offset.
        
        Args:
            selected_walls: List of selected wall items
            popover: Optional popover to close after the action
        """
        for item in selected_walls:
            wall = item["object"]
            if not wall.is_curved:
                # Calculate midpoint
                mid_x = (wall.start[0] + wall.end[0]) / 2
                mid_y = (wall.start[1] + wall.end[1]) / 2
                
                # Get perpendicular direction
                dx = wall.end[0] - wall.start[0]
                dy = wall.end[1] - wall.start[1]
                length = math.hypot(dx, dy)
                
                if length > 0:
                    # Bulge point offset by 1/4 wall length perpendicular
                    bulge_x = mid_x - dy / 4
                    bulge_y = mid_y + dx / 4
                    bulge = (bulge_x, bulge_y)
                    
                    # Calculate arc geometry
                    geom = self.get_circle_from_3_points(wall.start, wall.end, bulge)
                    if geom:
                        (cx, cy), radius = geom
                        wall.is_curved = True
                        wall.arc_center = (cx, cy)
                        wall.arc_radius = radius
        
        self.save_state()
        self.emit("selection-changed", self.selected_items)
        self.emit("content-changed")
        self.queue_draw()
        if popover is not None:
            popover.popdown()

    def convert_walls_to_straight(
            self,
            selected_walls: list,
            popover: Gtk.Popover | None = None) -> None:
        """
        Convert curved walls to straight walls.
        
        Clears the arc properties while keeping the start and end points.
        
        Args:
            selected_walls: List of selected wall items
            popover: Optional popover to close after the action
        """
        for item in selected_walls:
            wall = item["object"]
            if wall.is_curved:
                wall.is_curved = False
                wall.arc_center = None
                wall.arc_radius = None
        
        self.save_state()
        self.emit("selection-changed", self.selected_items)
        self.emit("content-changed")
        self.queue_draw()
        if popover is not None:
            popover.popdown()
