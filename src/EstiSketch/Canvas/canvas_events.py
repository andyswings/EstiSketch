import math
from typing import Optional, Tuple

from gi.repository import Gdk, Gtk

from ..geometry.wall_hover_measure import compute_wall_hover_measurements
from .utils import scroll_delta_to_zoom_factor


def is_surface_scroll_unit(controller: object | None) -> bool:
    """Return True when a GTK scroll controller reports surface pixel deltas."""
    if controller is None or not hasattr(controller, "get_unit"):
        return False
    if not hasattr(Gdk, "ScrollUnit"):
        return False
    # Calling get_unit() on a real EventControllerScroll without a live event logs Gdk-CRITICAL.
    if hasattr(controller, "get_current_event") and controller.get_current_event() is None:
        return False
    return controller.get_unit() == Gdk.ScrollUnit.SURFACE


class CanvasEventsMixin:
    walls: list
    current_room_points: list
    circle_center: Optional[Tuple[float, float]]
    handle_radius: int
    wall_curve_point: Optional[Tuple[float, float]]
    dimension_offset_preview: Optional[Tuple[float, float]]
    circle_radius_preview: Optional[float]
    mouse_x: Optional[float]
    mouse_y: Optional[float]

    def on_click(
            self,
            gesture: Gtk.Gesture,
            n_press: int,
            x: float,
            y: float) -> None:
        """
        Handle click events on the canvas and dispatch to the appropriate tool handler.

        This method is called when the user clicks on the canvas. It checks the current tool mode
        and calls the corresponding handler for wall drawing, room drawing, door/window addition,
        pointer selection, polyline drawing, or other tools. For unimplemented tools, it prints a message.

        Args:
            gesture: The gesture object for the click event (may be None for some tools).
            n_press (int): The number of presses (usually 1 for a single click).
            x (float): The x-coordinate of the click in widget coordinates.
            y (float): The y-coordinate of the click in widget coordinates.

        Returns:
            None
        """
        # Check if active layer is locked for creation tools
        if getattr(self, "_compass_click_consumed", False):
            self._compass_click_consumed = False
            return
        if self._hit_test_compass(x, y) or getattr(self, "dragging_compass", False):
            return

        creating_tools = [
            "draw_walls", "draw_rooms", "add_floor_opening", "add_doors", "add_windows", 
            "add_polyline", "add_dimension", "add_dimension_chain", "add_radial_dimension",
            "add_leader", "add_text", 
            "add_circle", "add_arc", "add_stair", "design_roof", "add_roof_line",
            "add_fixture", "add_kitchen_layout", "draw_cabinet_run",
            "add_column", "add_column_array", "add_beam", "add_railing",
        ]
        
        if self.tool_mode in creating_tools:
            active_layer = self.get_layer_by_id(self.active_layer_id)
            show_all = bool(getattr(self, "show_all_levels", False))
            layer_level = getattr(active_layer, "level_id", "") if active_layer else ""
            off_level = all((
                active_layer is not None,
                not show_all,
                bool(layer_level),
                layer_level != getattr(self, "active_level_id", ""),
            ))
            if (active_layer is None or off_level) and hasattr(
                self, "_ensure_valid_active_layer"
            ):
                self._ensure_valid_active_layer()
                active_layer = self.get_layer_by_id(self.active_layer_id)
            if active_layer and active_layer.locked:
                self.update_hint("Cannot place objects on a locked layer.")
                return
            if active_layer and not active_layer.visible:
                self.update_hint(
                    "Cannot place objects on a hidden layer — "
                    "unhide or select a visible layer."
                )
                return

        if self.tool_mode == "draw_walls":
            self._handle_wall_click(n_press, x, y)
        elif self.tool_mode == "draw_rooms":
            self._handle_room_click(n_press, x, y)
        elif self.tool_mode == "add_floor_opening":
            self._handle_floor_opening_click(n_press, x, y)
        elif self.tool_mode == "add_doors":
            self._handle_door_click(n_press, x, y)
        elif self.tool_mode == "add_windows":
            self._handle_window_click(n_press, x, y)
        elif self.tool_mode in ("pointer", "design_roof"):
            # If the user clicked an already-selected item inside a multi-selection
            # without dragging, collapse the selection down to that clicked item now.
            pending = getattr(self, "_pending_single_select_item", None)
            if pending is not None and not getattr(self, "_multi_drag_moved", False):
                self._pending_single_select_item = None
                self.selected_items = [pending]
                self.emit("selection-changed", self.selected_items)
                self.queue_draw()
            self._last_handled_press_token = None
        elif self.tool_mode == "draw_roof_polygon":
            self._handle_roof_polygon_click(n_press, x, y)
        elif self.tool_mode == "add_roof_line":
            self._handle_roof_line_click(n_press, x, y)
        elif self.tool_mode == "add_polyline":
            self._handle_polyline_click(n_press, x, y)
        elif self.tool_mode == "add_dimension":
            self._handle_dimension_click(n_press, x, y)
        elif self.tool_mode == "add_dimension_chain":
            self._handle_dimension_chain_click(n_press, x, y)
        elif self.tool_mode == "add_radial_dimension":
            self._handle_radial_dimension_click(n_press, x, y)
        elif self.tool_mode == "add_leader":
            self._handle_leader_click(n_press, x, y)
        elif self.tool_mode == "add_text":
            self._handle_text_click(n_press, x, y)
        elif self.tool_mode == "add_circle":
            self._handle_circle_click(n_press, x, y)
        elif self.tool_mode == "add_arc":
            self._handle_arc_click(n_press, x, y)
        elif self.tool_mode == "add_stair":
            self._handle_stair_click(n_press, x, y)
        elif self.tool_mode == "add_fixture":
            self._handle_fixture_click(n_press, x, y)
        elif self.tool_mode == "add_kitchen_layout":
            self._handle_kitchen_layout_click(n_press, x, y)
        elif self.tool_mode == "draw_cabinet_run":
            self._handle_cabinet_run_click(n_press, x, y)
        elif self.tool_mode == "add_column":
            self._handle_column_click(n_press, x, y)
        elif self.tool_mode == "add_column_array":
            self._handle_column_array_click(n_press, x, y)
        elif self.tool_mode == "add_beam":
            self._handle_beam_click(n_press, x, y)
        elif self.tool_mode == "add_railing":
            self._handle_railing_click(n_press, x, y)
        elif self.tool_mode == "calibrate_blueprint":
            self._handle_calibration_click(n_press, x, y)


    @staticmethod
    def _press_event_token(event, x: float, y: float):
        if event is None:
            return None
        if hasattr(event, "get_time"):
            return ("gdk", int(event.get_time()), round(float(x), 1), round(float(y), 1))
        return ("obj", id(event))

    def on_click_pressed(
            self,
            gesture: Gtk.GestureClick,
            n_press: int,
            x: float,
            y: float) -> None:
        """
        Store the starting coordinates of a mouse click gesture.

        This method is called when the user presses a mouse button on the canvas.
        It records the initial click position, which can be used for subsequent
        drag or selection operations.

        Args:
            gesture (Gtk.GestureClick): The gesture object for the click event.
            n_press (int): The number of presses (usually 1 for a single click).
            x (float): The x-coordinate of the click in widget coordinates.
            y (float): The y-coordinate of the click in widget coordinates.

        Returns:
            None
        """
        self.grab_focus()
        self.click_start = (x, y)

        # Reset drag active state on new press
        self.drag_active = False
        self._drag_threshold_reached = False

        event = (
            gesture.get_current_event()
            if gesture is not None and hasattr(gesture, "get_current_event")
            else None
        )
        press_token = self._press_event_token(event, x, y)
        if press_token is not None and getattr(self, "_last_handled_press_token", None) == press_token:
            # Press already processed for this GdkEvent (e.g. drag-begin ran first);
            # only allow double-click-specific actions.
            if n_press == 2 and self._hit_test_compass(x, y):
                self.north_angle = 0.0
                self.dragging_compass = False
                self._compass_drag_moved = False
                self.save_state()
                self.emit('content-changed')
                self.update_hint("North azimuth reset to 0°")
                self.queue_draw()
            elif n_press == 2 and self.tool_mode in ("pointer", "design_roof"):
                if not self._try_edit_chain_segment(x, y) and not self.selected_items:
                    self._handle_pointer_click(gesture, n_press, x, y)
            return
        self._last_handled_press_token = press_token

        self._compass_click_consumed = False
        if self._hit_test_compass(x, y):
            self._compass_click_consumed = True
            if n_press == 2:
                self.north_angle = 0.0
                self.dragging_compass = False
                self._compass_drag_moved = False
                self.save_state()
                self.emit('content-changed')
                self.update_hint("North azimuth reset to 0°")
                self.queue_draw()
                return
            self.dragging_compass = True
            self._compass_drag_moved = False
            self.queue_draw()
            return

        # --- Detect wall-handle press so drag can edit endpoints ---
        # If a selected wall handle was pressed, set editing state and record
        # the model-space start point for the drag logic (box_select_start).

        if self.tool_mode not in ("pointer", "design_roof"):
            return

        pixels_per_inch = getattr(self.config, "PIXELS_PER_INCH", 2.0)
        T = self.zoom * pixels_per_inch
        # Ensure attributes exist
        if not hasattr(self, "handle_radius"):
            self.handle_radius = 10

        # Shift+click always toggles selection rather than grabbing handles or initiating drags.
        event = (
            gesture.get_current_event()
            if gesture is not None and hasattr(gesture, "get_current_event")
            else None
        )
        has_get_mod = event is not None and hasattr(event, "get_modifier_state")
        mod_state = event.get_modifier_state() if has_get_mod else getattr(event, "state", 0)
        if bool(mod_state & Gdk.ModifierType.SHIFT_MASK):
            self._handle_pointer_click(gesture, n_press, x, y)
            return

        # Check for selected ObjectGroup rotation and scale handles before individual handles
        if hasattr(self, "get_selected_groups"):
            sel_groups = self.get_selected_groups()
            if len(sel_groups) == 1 and not sel_groups[0].locked:
                grp = sel_groups[0]
                h_dev = self.get_group_rotation_handle_device(grp)
                if h_dev and math.hypot(x - h_dev[0], y - h_dev[1]) < max(self.handle_radius, 12):
                    pivot = self.get_group_center(grp)
                    if pivot is not None:
                        self.rotating_group = grp
                        self._rotating_group_pivot = pivot
                        pivot_dev = (pivot[0] * T + self.offset_x, pivot[1] * T + self.offset_y)
                        self._rotating_group_pivot_dev = pivot_dev
                        self._rotating_group_start_mouse_deg = math.degrees(
                            math.atan2(y - pivot_dev[1], x - pivot_dev[0])
                        )
                        self._rotating_group_last_deg = 0.0
                        self._rotating_group_current_deg = 0.0
                        try:
                            self.save_state()
                        except Exception:
                            pass
                        return

                scale_handles = (
                    self.get_group_scale_handles_device(grp)
                    if hasattr(self, "get_group_scale_handles_device")
                    else None
                )
                if scale_handles:
                    hit_r = max(self.handle_radius, 12)
                    for corner_name, sh_dev in scale_handles.items():
                        if math.hypot(x - sh_dev[0], y - sh_dev[1]) < hit_r:
                            pivot = self.get_group_scale_anchor_model(grp, corner_name)
                            if pivot is not None:
                                m_pt = self.device_to_model(x, y, pixels_per_inch)
                                start_dist = math.hypot(m_pt[0] - pivot[0], m_pt[1] - pivot[1])
                                if start_dist > 1e-3:
                                    self.scaling_group = grp
                                    self._scaling_group_pivot = pivot
                                    self._scaling_group_handle = corner_name
                                    self._scaling_group_start_dist = start_dist
                                    self._scaling_group_last_factor = 1.0
                                    self._scaling_group_current_factor = 1.0
                                    try:
                                        self.save_state()
                                    except Exception:
                                        pass
                                    return

        in_group_fn = getattr(self, "is_object_in_group", lambda _obj: False)

        for item in self.selected_items:
            if item.get("type") == "wall":
                wall = item.get("object")
                if self.is_object_on_locked_layer(wall) or in_group_fn(wall):
                    continue
                for handle_name, pt in [
                        ("start", wall.start), ("end", wall.end)]:
                    pt_widget = (
                        (pt[0] * T) + self.offset_x,
                        (pt[1] * T) + self.offset_y)
                    dx = x - pt_widget[0]
                    dy = y - pt_widget[1]
                    if math.hypot(dx, dy) < self.handle_radius:
                        # Begin editing this wall endpoint.
                        self.editing_wall = wall
                        self.editing_handle = handle_name
                        self._wall_handle_drag_moved = False

                        # Original joint position in model space
                        self.joint_drag_origin = pt

                        # Find connected endpoints strictly within the same wall set so
                        # separated walls do not pull each other by proximity.
                        connected = []
                        tol = getattr(
                            self.config, "JOINT_SNAP_TOLERANCE", 0.25)
                        owner_set = (
                            self._wall_set_containing(wall)
                            if hasattr(self, "_wall_set_containing")
                            else [wall]
                        )
                        for w in owner_set:
                            if self._points_close(w.start, pt, tol):
                                connected.append((w, "start"))
                            if self._points_close(w.end, pt, tol):
                                connected.append((w, "end"))
                        self.connected_endpoints = connected

                        # Store sagitta for curved walls to maintain arc direction during drag
                        self.curved_wall_sagittas = {}
                        for w, ep in connected:
                            if w.is_curved and w.arc_center and w.arc_radius:
                                old_start = w.start
                                old_end = w.end
                                old_chord_mid_x = (old_start[0] + old_end[0]) / 2
                                old_chord_mid_y = (old_start[1] + old_end[1]) / 2
                                old_chord_dx = old_end[0] - old_start[0]
                                old_chord_dy = old_end[1] - old_start[1]
                                old_chord_len = math.hypot(old_chord_dx, old_chord_dy)
                                
                                if old_chord_len > 0:
                                    old_perp_x = -old_chord_dy / old_chord_len
                                    old_perp_y = old_chord_dx / old_chord_len
                                    
                                    old_cx, old_cy = w.arc_center
                                    to_center_x = old_cx - old_chord_mid_x
                                    to_center_y = old_cy - old_chord_mid_y
                                    old_center_dist = math.hypot(to_center_x, to_center_y)
                                    
                                    center_side = old_perp_x * to_center_x + old_perp_y * to_center_y
                                    sagitta = w.arc_radius - old_center_dist
                                    if center_side < 0:
                                        sagitta = -sagitta
                                    
                                    self.curved_wall_sagittas[id(w)] = sagitta

                        self.box_select_start = pt

                        # Snapshot state for undo.
                        try:
                            self.save_state()
                        except Exception:
                            pass
                        return

            if item.get("type") == "roof_line":
                rline = item.get("object")
                roof_obj = item.get("roof")
                if roof_obj is not None and in_group_fn(roof_obj):
                    continue
                for handle_name, pt in [("start", rline.start), ("end", rline.end)]:
                    pt_widget = (
                        (pt[0] * T) + self.offset_x,
                        (pt[1] * T) + self.offset_y)
                    dx = x - pt_widget[0]
                    dy = y - pt_widget[1]
                    if math.hypot(dx, dy) < self.handle_radius:
                        self.editing_roof_line = rline
                        self.editing_roof_line_handle = handle_name
                        self.editing_roof_line_roof = item.get("roof")
                        self.box_select_start = pt
                        try:
                            self.save_state()
                        except Exception:
                            pass
                        return

            if item.get("type") == "dimension_chain":
                chain = item.get("object")
                if not self.is_object_on_locked_layer(chain) and not in_group_fn(chain):
                    pts = getattr(chain, "points", [])
                    # Check point handles
                    for idx, pt in enumerate(pts):
                        pt_widget = ((pt[0] * T) + self.offset_x, (pt[1] * T) + self.offset_y)
                        if math.hypot(x - pt_widget[0], y - pt_widget[1]) < self.handle_radius:
                            self.editing_dimension_chain = chain
                            self.editing_dimension_chain_handle = ("point", idx)
                            self.box_select_start = pt
                            try:
                                self.save_state()
                            except Exception:
                                pass
                            return
                    # Check offset handle (midpoint of chain line)
                    if len(pts) >= 2:
                        p0, p1 = pts[0], pts[1]
                        blen = math.hypot(p1[0] - p0[0], p1[1] - p0[1])
                        if blen > 1e-4:
                            ux, uy = (p1[0] - p0[0]) / blen, (p1[1] - p0[1]) / blen
                            px, py = -uy, ux
                            projs = [(p[0] - p0[0]) * ux + (p[1] - p0[1]) * uy for p in pts]
                            mid_t = (min(projs) + max(projs)) / 2.0
                            h_pt = (p0[0] + mid_t * ux + chain.offset * px, p0[1] + mid_t * uy + chain.offset * py)
                            h_widget = ((h_pt[0] * T) + self.offset_x, (h_pt[1] * T) + self.offset_y)
                            if math.hypot(x - h_widget[0], y - h_widget[1]) < self.handle_radius:
                                self.editing_dimension_chain = chain
                                self.editing_dimension_chain_handle = ("offset", 0)
                                self.box_select_start = h_pt
                                try:
                                    self.save_state()
                                except Exception:
                                    pass
                                return

            if item.get("type") == "leader_callout":
                callout = item.get("object")
                if not self.is_object_on_locked_layer(callout) and not in_group_fn(callout):
                    for h_name, h_pos in [("tip", callout.tip), ("elbow", callout.elbow), ("shoulder", callout.shoulder)]:
                        h_widget = ((h_pos[0] * T) + self.offset_x, (h_pos[1] * T) + self.offset_y)
                        if math.hypot(x - h_widget[0], y - h_widget[1]) < self.handle_radius:
                            self.editing_leader = callout
                            self.editing_leader_handle = h_name
                            self.box_select_start = h_pos
                            try:
                                self.save_state()
                            except Exception:
                                pass
                            return

        if len(self.selected_items) == 1 and self.selected_items[0].get("type") == "fixture":
            fix = self.selected_items[0]["object"]
            can_rotate = all((
                not self.is_object_on_locked_layer(fix),
                not in_group_fn(fix),
                hasattr(self, "get_fixture_rotation_handle_device"),
            ))
            if can_rotate:
                h_dev = self.get_fixture_rotation_handle_device(fix)
                if h_dev and math.hypot(x - h_dev[0], y - h_dev[1]) < max(self.handle_radius, 12):
                    self.rotating_fixture = fix
                    self._rotating_fixture_start = fix.rotation
                    try:
                        self.save_state()
                    except Exception:
                        pass
                    return

        if len(self.selected_items) == 1 and self.selected_items[0].get("type") == "column":
            col = self.selected_items[0]["object"]
            can_rotate = all((
                not self.is_object_on_locked_layer(col),
                not in_group_fn(col),
                hasattr(self, "get_column_rotation_handle_device"),
            ))
            if can_rotate:
                h_dev = self.get_column_rotation_handle_device(col)
                if h_dev and math.hypot(x - h_dev[0], y - h_dev[1]) < max(self.handle_radius, 12):
                    self.rotating_column = col
                    self._rotating_column_start = col.rotation
                    try:
                        self.save_state()
                    except Exception:
                        pass
                    return

        if len(self.selected_items) == 1 and self.selected_items[0].get("type") == "beam":
            beam = self.selected_items[0]["object"]
            can_edit_beam = all((
                not self.is_object_on_locked_layer(beam),
                not in_group_fn(beam),
                hasattr(self, "_hit_test_beam_handle"),
            ))
            if can_edit_beam:
                handle_name = self._hit_test_beam_handle(beam, x, y, T)
                if handle_name is not None:
                    self.editing_beam = beam
                    self.editing_beam_handle = handle_name
                    self.box_select_start = beam.start if handle_name == "start" else beam.end
                    return

        if len(self.selected_items) == 1 and self.selected_items[0].get("type") == "railing":
            railing = self.selected_items[0]["object"]
            can_edit_rail = all((
                not self.is_object_on_locked_layer(railing),
                not in_group_fn(railing),
                hasattr(self, "_hit_test_railing_handle"),
            ))
            if can_edit_rail:
                handle_name = self._hit_test_railing_handle(railing, x, y, T)
                if handle_name is not None:
                    self.editing_railing = railing
                    self.editing_railing_handle = handle_name
                    self.box_select_start = (
                        railing.start if handle_name == "start" else railing.end
                    )
                    return

        # If no handle was pressed, proceed with normal click selection
        self._handle_pointer_click(gesture, n_press, x, y)

        # Check if we clicked on a text object's rotation handle or for potential dragging
        # (Since _handle_pointer_click should have selected it)
        if hasattr(self, "selected_items"):
            for item in self.selected_items:
                if item["type"] == "text":
                    text = item["object"]
                    if in_group_fn(text):
                        continue
                    # Check if click was on rotation handle (small circle at top-right)
                    # First calculate handle position in device coordinates
                    from gi.repository import Pango, PangoCairo
                    import cairo

                    # Create temporary surface to measure text
                    temp_surface = cairo.ImageSurface(
                        cairo.Format.ARGB32, 1, 1)
                    temp_cr = cairo.Context(temp_surface)
                    layout = PangoCairo.create_layout(temp_cr)
                    layout.set_text(text.content, -1)
                    desc = Pango.FontDescription(
                        f"{text.font_family} {text.font_size}")
                    if text.bold:
                        desc.set_weight(Pango.Weight.BOLD)
                    if text.italic:
                        desc.set_style(Pango.Style.ITALIC)
                    layout.set_font_description(desc)
                    ink_rect, logical_rect = layout.get_extents()
                    text_width = (logical_rect.width / Pango.SCALE) * self.zoom

                    # Get text position in device coords
                    text_x_dev, text_y_dev = self.model_to_device(
                        text.x, text.y, pixels_per_inch)

                    # Rotation handle is at top-right of text, rotated with
                    # text
                    rotation_radians = math.radians(text.rotation)
                    # Handle position relative to text origin
                    handle_rel_x = text_width * math.cos(rotation_radians)
                    handle_rel_y = text_width * math.sin(rotation_radians)
                    handle_x = text_x_dev + handle_rel_x
                    handle_y = text_y_dev + handle_rel_y

                    handle_radius = 8.0  # Slightly larger hit area than visual radius
                    dx = x - handle_x
                    dy = y - handle_y

                    if math.hypot(dx, dy) < handle_radius:
                        # User clicked on rotation handle, start rotation
                        self.rotating_text = text
                        self.rotation_start_angle = text.rotation
                        self.rotation_center = (text_x_dev, text_y_dev)
                        # Calculate initial angle from center to mouse
                        self.rotation_start_mouse_angle = math.degrees(
                            math.atan2(y - text_y_dev, x - text_x_dev))
                        return

                    # Otherwise, start moving the single text (multi-selections use multi-drag)
                    if len(getattr(self, "selected_items", [])) <= 1:
                        self.moving_text = text
                        self.moving_text_start_pos = (
                            self.moving_text.x, self.moving_text.y)
                    return

    def _update_opening_ghost(self, x: float, y: float) -> None:
        """Show/hide the translucent door or window ghost under the pointer.

        Uses the same wall hit-test as the click handlers so the ghost matches
        exactly what a click would place. Hidden when the pointer is not near a
        wall or the active layer is locked.
        """
        new_ghost = None
        if self.tool_mode in ("add_doors", "add_windows"):
            active_layer = self.get_layer_by_id(self.active_layer_id)
            layer_locked = bool(active_layer and active_layer.locked)
            if not layer_locked:
                left_ext = None
                right_ext = None
                if self.tool_mode == "add_doors":
                    opening = self._build_default_door(identifier="ghost")
                    width = opening.width
                    kind = "door"
                    if getattr(opening, "door_type", "") == "pocket":
                        from ..geometry.wall_chain import pocket_door_extents
                        left_ext, right_ext = pocket_door_extents(width, opening.swing)
                else:
                    opening = self._build_default_window(identifier="ghost")
                    width = opening.width
                    kind = "window"
                hit = self._locate_on_wall(
                    x, y, opening_width=width, left_ext=left_ext, right_ext=right_ext
                )
                if hit is not None:
                    wall, ratio = hit
                    new_ghost = (kind, (wall, opening, ratio))
        old = getattr(self, "opening_ghost", None)
        self.opening_ghost = new_ghost
        if old is not None or new_ghost is not None:
            self.queue_draw()

    def _on_pointer_leave(self, controller) -> None:
        """Clear the door/window ghost when the pointer leaves the canvas."""
        if getattr(self, "opening_ghost", None) is not None:
            self.opening_ghost = None
            self.queue_draw()
        if getattr(self, "_hover_snap_shown", False):
            self.snap_pos = None
            self.snap_type = "none"
            self.current_room_preview = None
            self.current_opening_preview = None
            self.wall_hover_measurements = None
            self.queue_draw()
        elif getattr(self, "wall_hover_measurements", None) is not None:
            self.wall_hover_measurements = None
            self.queue_draw()
        if getattr(self, "_compass_hover", False):
            self._compass_hover = False
            self.queue_draw()
        if getattr(self, "fixture_ghost", None) is not None or getattr(self, "layout_ghost_fixtures", None):
            self.fixture_ghost = None
            self.layout_ghost_fixtures = []
            self.queue_draw()

    def on_motion(
            self,
            controller: Gtk.EventControllerMotion,
            x: float,
            y: float) -> None:
        """
        Handle pointer motion events on the canvas.

        This method is called when the pointer moves over the canvas. It updates the mouse coordinates,
        converts them to model space, and provides live previews for wall, polyline, and room drawing
        with snapping and alignment assistance.

        Args:
            controller (Gtk.EventControllerMotion): The motion event controller.
            x (float): The x-coordinate of the pointer in widget coordinates.
            y (float): The y-coordinate of the pointer in widget coordinates.

        Returns:
            None
        """
        self.mouse_x = x
        self.mouse_y = y
        self._last_mouse_pos = (x, y)  # Track for Tab-to-cycle selection

        pixels_per_inch = getattr(self.config, "PIXELS_PER_INCH", 2.0)
        canvas_x, canvas_y = self.device_to_model(x, y, pixels_per_inch)
        raw_point = (canvas_x, canvas_y)

        # Store last mouse position for dimension preview
        self._last_mouse_pos = (canvas_x, canvas_y)

        # Door/window placement ghost
        self._update_opening_ghost(x, y)

        hover_compass = self._hit_test_compass(x, y)
        if hover_compass != getattr(self, "_compass_hover", False):
            self._compass_hover = hover_compass
            self.queue_draw()

        # Update dimension preview if in dimension drawing mode
        if self.tool_mode == "add_dimension":
            if self.drawing_dimension and self.dimension_end:
                # After second click - update offset preview (unsnapped)
                self.snap_pos = None
                self.snap_type = "none"
                self.dimension_offset_preview = (canvas_x, canvas_y)
                self.queue_draw()
            elif self.drawing_dimension and self.dimension_start:
                (sx, sy), stype = self._snap_tool_point(
                    canvas_x, canvas_y, ref_pt=self.dimension_start
                )
                self.snap_pos = (sx, sy)
                self.snap_type = stype
                self._last_mouse_pos = (sx, sy)
                self.queue_draw()
            else:
                (sx, sy), stype = self._snap_tool_point(canvas_x, canvas_y)
                self.snap_pos = (sx, sy)
                self.snap_type = stype
                self.queue_draw()

        if self.tool_mode == "add_dimension_chain":
            if getattr(self, "drawing_dimension_chain", False):
                self.dimension_chain_hover = self._chain_hover_point(canvas_x, canvas_y)
                self.queue_draw()
            else:
                (sx, sy), stype = self._snap_tool_point(canvas_x, canvas_y)
                self.snap_pos = (sx, sy)
                self.snap_type = stype
                self.queue_draw()

        if self.tool_mode == "add_radial_dimension":
            if not getattr(self, "drawing_radial_dimension", False):
                (sx, sy), stype = self._snap_tool_point(canvas_x, canvas_y)
                self.snap_pos = (sx, sy)
                self.snap_type = stype
                self.queue_draw()
            elif getattr(self, "radial_dim_radius", None) is None:
                center = getattr(self, "radial_dim_center", None)
                (sx, sy), stype = self._snap_tool_point(
                    canvas_x, canvas_y, ref_pt=center
                )
                self.snap_pos = (sx, sy)
                self.snap_type = stype
                self._last_mouse_pos = (sx, sy)
                self.queue_draw()
            else:
                self.snap_pos = None
                self.snap_type = "none"
                self.queue_draw()

        if self.tool_mode == "add_leader":
            if getattr(self, "drawing_leader", False):
                self.snap_pos = None
                self.snap_type = "none"
                self.queue_draw()
            else:
                snap_dist = 16.0 / (self.zoom * pixels_per_inch)
                snapped_tip = self._snap_leader_target(canvas_x, canvas_y, snap_dist)
                if snapped_tip != (canvas_x, canvas_y):
                    self.snap_pos = snapped_tip
                    self.snap_type = "endpoint"
                else:
                    self.snap_pos = None
                    self.snap_type = "none"
                self.queue_draw()

        if self.tool_mode == "draw_walls" and self.drawing_wall and self.current_wall:
            self.wall_hover_measurements = None
            (snapped_x, snapped_y), self.snap_type, candidate, _ = (
                self._compute_wall_draw_snap(canvas_x, canvas_y, apply_near_foot_auto=True)
            )
            self.raw_current_end = raw_point
            self.alignment_candidate = candidate
            self.snap_pos = None

            # Check if we're in curve mode - update curve preview point
            if self.wall_curve_mode:
                self.wall_curve_point = (snapped_x, snapped_y)
            else:
                self.current_wall.end = (snapped_x, snapped_y)
            self.queue_draw()

        _hover_snap_tools = (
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
        # Hover snap indicator for the wall tool before the first click
        if self.tool_mode == "draw_walls" and not self.drawing_wall:
            (hx, hy), self.snap_type, _, _ = self._compute_wall_draw_snap(
                canvas_x, canvas_y, apply_near_foot_auto=False)
            self.snap_pos = (hx, hy)
            new_wall_width = float(getattr(self.config, "DEFAULT_WALL_WIDTH", 4.5))
            self.wall_hover_measurements = compute_wall_hover_measurements(
                (hx, hy), new_wall_width, self._get_snap_walls()
            )
            self.queue_draw()
        else:
            if getattr(self, "wall_hover_measurements", None) is not None:
                self.wall_hover_measurements = None
                self.queue_draw()
            if self.tool_mode not in _hover_snap_tools:
                if getattr(self, "_hover_snap_shown", False):
                    self.snap_pos = None
                    self.snap_type = "none"
        self._hover_snap_shown = self.tool_mode in _hover_snap_tools

        # Live preview for polylines
        if self.tool_mode == "add_polyline":
            if self.drawing_polyline:
                base_x, base_y = self.current_polyline_start
                candidates = self._get_candidate_points() + [(base_x, base_y)]
                polylines = [
                    pl for poly_set in self.polyline_sets for pl in poly_set]
                (sx, sy), stype = self.snap_manager.snap_point(
                    canvas_x, canvas_y,
                    base_x, base_y,
                    self._get_snap_walls(), self.rooms,
                    current_wall=None, last_wall=None,
                    in_progress_points=candidates,
                    canvas_width=self.get_allocation().width or self.config.WINDOW_WIDTH,
                    zoom=self.zoom,
                    polylines=polylines
                )
                if stype not in ("endpoint", "wall_corner", "midpoint", "wall_centerline", "face_flush", "wall_edge", "grid"):
                    ax, ay, _ = self._apply_alignment_snapping(sx, sy)
                else:
                    ax, ay = sx, sy
                self.snap_pos = (ax, ay)
                self.snap_type = stype
                self.current_polyline_preview = (ax, ay)
                self.queue_draw()
            else:
                (sx, sy), stype = self._snap_tool_point(canvas_x, canvas_y)
                self.snap_pos = (sx, sy)
                self.snap_type = stype
                self.queue_draw()

        elif self.tool_mode == "draw_rooms":
            (snapped_x, snapped_y), self.snap_type, _ = self._compute_room_snap(
                canvas_x, canvas_y)
            self.snap_pos = (snapped_x, snapped_y)
            self.current_room_preview = (snapped_x, snapped_y)
            self.queue_draw()

        elif self.tool_mode == "add_floor_opening":
            (snapped_x, snapped_y), self.snap_type, _ = self._compute_opening_snap(
                canvas_x, canvas_y)
            self.snap_pos = (snapped_x, snapped_y)
            self.current_opening_preview = (snapped_x, snapped_y)
            self.queue_draw()

        elif self.tool_mode == "add_circle":
            if self.drawing_circle and self.circle_center:
                (sx, sy), stype = self._snap_tool_point(
                    canvas_x, canvas_y, ref_pt=self.circle_center
                )
                self.snap_pos = (sx, sy)
                self.snap_type = stype
                self.circle_radius_preview = math.hypot(
                    sx - self.circle_center[0], sy - self.circle_center[1]
                )
                self.queue_draw()
            else:
                (sx, sy), stype = self._snap_tool_point(canvas_x, canvas_y)
                self.snap_pos = (sx, sy)
                self.snap_type = stype
                self.queue_draw()

        elif self.tool_mode == "add_arc":
            if self.drawing_arc and self.arc_start and self.arc_end:
                (sx, sy), stype = self._snap_tool_point(canvas_x, canvas_y)
                self.snap_pos = (sx, sy)
                self.snap_type = stype
                self.arc_preview_point = (sx, sy)
                self.queue_draw()
            elif self.drawing_arc and self.arc_start:
                (sx, sy), stype = self._snap_tool_point(
                    canvas_x, canvas_y, ref_pt=self.arc_start
                )
                self.snap_pos = (sx, sy)
                self.snap_type = stype
                self._last_mouse_pos = (sx, sy)
                self.queue_draw()
            else:
                (sx, sy), stype = self._snap_tool_point(canvas_x, canvas_y)
                self.snap_pos = (sx, sy)
                self.snap_type = stype
                self.queue_draw()

        elif self.tool_mode == "add_stair":
            self._handle_stair_motion(x, y)
        elif self.tool_mode == "add_fixture":
            self._handle_fixture_motion(x, y)
        elif self.tool_mode == "add_kitchen_layout":
            self._handle_kitchen_layout_motion(x, y)
        elif self.tool_mode == "draw_cabinet_run":
            self._handle_cabinet_run_motion(x, y)
        elif self.tool_mode == "add_column":
            self._handle_column_motion(x, y)
        elif self.tool_mode == "add_column_array":
            self._handle_column_array_motion(x, y)
        elif self.tool_mode == "add_beam":
            self._handle_beam_motion(x, y)
        elif self.tool_mode == "add_railing":
            self._handle_railing_motion(x, y)
        elif self.tool_mode == "draw_roof_polygon":
            self._handle_roof_polygon_motion(x, y)
        elif self.tool_mode == "add_roof_line":
            self._handle_roof_line_motion(x, y)
        elif self.tool_mode == "calibrate_blueprint":
            self._handle_calibration_motion(x, y)

    def _get_zoom_center(self, controller: object | None = None) -> tuple[float, float]:
        """Return widget-space zoom anchor (pixels), preferring pinch center then pointer."""
        if controller is not None and hasattr(controller, "get_bounding_box_center"):
            ok, cx, cy = controller.get_bounding_box_center()
            if ok and math.isfinite(cx) and math.isfinite(cy):
                return (float(cx), float(cy))
        mouse_x = getattr(self, "mouse_x", None)
        mouse_y = getattr(self, "mouse_y", None)
        if mouse_x is not None and mouse_y is not None:
            if math.isfinite(mouse_x) and math.isfinite(mouse_y):
                return (float(mouse_x), float(mouse_y))
        allocation = self.get_allocation()
        return (allocation.width / 2.0, allocation.height / 2.0)

    def on_zoom_begin(
        self,
        _controller: Gtk.GestureZoom,
        _sequence: object = None,
    ) -> None:
        """Reset cumulative pinch baseline when a two-finger zoom gesture begins."""
        self._pinch_last_scale = 1.0

    def on_zoom_end(
        self,
        _controller: Gtk.GestureZoom,
        _sequence: object = None,
    ) -> None:
        """Clear cumulative pinch baseline when a two-finger zoom gesture ends."""
        self._pinch_last_scale = None

    def on_zoom_changed(
        self,
        controller: Gtk.GestureZoom,
        scale: float,
    ) -> None:
        """Handle two-finger pinch zoom updates on the 2D canvas.

        GTK4 reports ``scale`` cumulatively relative to gesture start, so each update
        applies the incremental ratio ``scale / prev_scale`` anchored at the pinch
        center (falling back to pointer or widget center).

        Args:
            controller: The ``Gtk.GestureZoom`` controller emitting ``scale-changed``.
            scale: Cumulative dimensionless gesture scale factor (> 0.0).
        """
        if not math.isfinite(scale) or scale <= 0.0:
            return
        prev_scale = getattr(self, "_pinch_last_scale", None)
        if prev_scale is None or not math.isfinite(prev_scale) or prev_scale <= 0.0:
            prev_scale = 1.0
        factor = scale / prev_scale
        self._pinch_last_scale = scale
        center_x, center_y = self._get_zoom_center(controller)
        self.adjust_zoom(factor, center_x, center_y)

    def on_scroll(
        self,
        controller: Gtk.EventControllerScroll,
        dx: float,
        dy: float,
    ) -> bool:
        """Handle wheel and touchpad two-finger scroll events to zoom the 2D canvas.

        Args:
            controller: The ``Gtk.EventControllerScroll`` reporting scroll deltas.
            dx: Horizontal scroll delta (unused).
            dy: Vertical scroll delta (wheel notches or surface pixels; positive zooms out).

        Returns:
            True if a non-zero scroll delta zoomed the canvas, False otherwise.
        """
        if not math.isfinite(dy) or dy == 0.0:
            return False
        zoom_factor = scroll_delta_to_zoom_factor(
            dy,
            is_surface_unit=is_surface_scroll_unit(controller),
        )
        center_x, center_y = self._get_zoom_center()
        self.adjust_zoom(zoom_factor, center_x, center_y)
        return True
