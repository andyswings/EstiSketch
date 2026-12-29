"""Pointer selection orchestrator mixin combining focused selection sub-mixins."""

from __future__ import annotations

import math
import sys  # noqa: F401
from typing import Any, Dict, List, Optional

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gdk, Gtk  # noqa: E402

from .door_window_renderer import get_point_on_wall, get_wall_direction  # noqa: E402
from .selection_actions import CanvasSelectionActionsMixin  # noqa: E402
from .selection_context_menu import CanvasContextMenuMixin  # noqa: E402
from .selection_drag import CanvasSelectionDragMixin  # noqa: E402
from .selection_hit_test import CanvasSelectionHitTestMixin  # noqa: E402


class CanvasSelectionMixin(
    CanvasSelectionHitTestMixin,
    CanvasSelectionDragMixin,
    CanvasContextMenuMixin,
    CanvasSelectionActionsMixin,
):
    """Unified canvas selection, drag, context-menu, and hit-test mixin."""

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

