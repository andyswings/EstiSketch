"""Drag begin/end interaction mixin for CanvasArea."""

from __future__ import annotations

import math

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gdk, Gtk  # noqa: E402



class CanvasSelectionDragMixin:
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
                            from ..geometry.roof_topology import distance_point_to_segment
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

