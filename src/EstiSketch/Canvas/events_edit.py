import math
import gi
gi.require_version('Gtk', '4.0')
from gi.repository import Gtk
from ..geometry.wall_chain import resolve_opening_on_chain
from ..geometry.wall_merge import (
    can_merge_walls,
    merge_walls,
    reassign_openings_after_split,
)
from ..geometry.arc_wall import (
    arc_wall_project,
    clamp_opening_ratio,
    is_curved_wall,
)


DRAG_THRESHOLD_PX = 4.0


class EditEventsMixin:
    @staticmethod
    def _passed_drag_threshold(
        offset_x: float,
        offset_y: float,
    ) -> bool:
        """Return True once pointer movement exceeds the click-vs-drag threshold."""
        return math.hypot(offset_x, offset_y) > DRAG_THRESHOLD_PX
    def _wall_set_containing(self, wall: object) -> list[object]:
        """Return the wall chain/set containing ``wall``, or ``[wall]`` if standalone."""
        for ws in getattr(self, "wall_sets", []) or []:
            if any(w is wall for w in ws):
                return ws
        active_walls = getattr(self, "walls", None)
        if active_walls and any(w is wall for w in active_walls):
            return active_walls
        return [wall]

    def join_selected_walls(self, popover: Gtk.Popover | None = None) -> None:
        """
        Join the wall sets that contain the selected walls.
        This merges the entire chains that the selected walls belong to.
        """
        # 1. Gather distinct wall sets containing selected walls
        sets_to_merge = []
        for item in self.selected_items:
            if item.get("type") == "wall":
                wall = item["object"]
                for ws in self.wall_sets:
                    if wall in ws and ws not in sets_to_merge:
                        sets_to_merge.append(ws)
                        break

        if len(sets_to_merge) < 2:
            print("Need at least 2 distinct wall sets selected to join.")
            return

        # 2. Remove old sets from self.wall_sets
        for ws in sets_to_merge:
            if ws in self.wall_sets:
                self.wall_sets.remove(ws)

        # 3. Flatten walls
        walls_to_join = []
        for ws in sets_to_merge:
            walls_to_join.extend(ws)

        # 4. Merge into a new ordered set using greedy logic
        new_set = self._order_walls_into_chain(walls_to_join)

        # 5. Add back
        self.wall_sets.append(new_set)

        # Cleanup
        self.selected_items = []
        self.save_state()
        self.emit('selection-changed', self.selected_items)
        self.emit('content-changed')
        self.queue_draw()
        if popover is not None:
            popover.popdown()

    def join_all_connected_walls(self, popover: Gtk.Popover | None = None) -> None:
        """
        Globally scan all wall sets and merge any that are connected.
        This effectively reconstructs the wall_sets based on geometric connectivity.
        """
        # 1. Flatten ALL walls
        all_walls = []
        for ws in self.wall_sets:
            all_walls.extend(ws)

        # 2. Rebuild sets based on connectivity
        self.wall_sets = self._group_walls_into_sets(all_walls)

        self.selected_items = []
        self.emit('selection-changed', self.selected_items)
        self.emit('content-changed')
        self.queue_draw()
        if popover is not None:
            try:
                popover.popdown()
            except BaseException:
                pass

    def separate_walls(self, popover: Gtk.Popover | None = None) -> None:
        """
        Extract selected walls from their current sets.
        - Selected walls are grouped into new sets based on their connectivity.
        - Remaining unselected walls in affected sets are also regrouped.
        - Other unaffected sets remain unchanged.
        """
        selected_walls = [
            item["object"]
            for item in self.selected_items
            if item["type"] == "wall" and not self.is_object_on_locked_layer(item["object"])
        ]
        if not selected_walls:
            return

        affected_sets_indices = set()
        # Lists of walls (whole sets) that are not affected
        walls_to_keep_as_is = []

        # Identify which sets are affected
        for i, wall_set in enumerate(self.wall_sets):
            is_affected = any(w in selected_walls for w in wall_set)
            if is_affected:
                affected_sets_indices.add(i)
            else:
                walls_to_keep_as_is.append(wall_set)

        # Gather 'remaining' walls from affected sets (those NOT selected)
        remaining_walls = []
        for i in affected_sets_indices:
            for w in self.wall_sets[i]:
                if w not in selected_walls:
                    remaining_walls.append(w)

        # Separate each selected wall into its own set (do NOT regroup by
        # connectivity)
        new_selected_sets = [[wall] for wall in selected_walls]

        # Regroup the remaining walls from affected sets
        new_remaining_sets = self._group_walls_into_sets(remaining_walls)

        # Combine everything
        self.wall_sets = walls_to_keep_as_is + new_selected_sets + new_remaining_sets

        # Clear selection, record undo snapshot, and redraw
        self.selected_items = []
        self.save_state()
        self.emit('selection-changed', self.selected_items)
        self.emit('content-changed')
        self.queue_draw()
        if popover is not None:
            try:
                popover.popdown()
            except BaseException:
                pass

    def merge_selected_walls(self, popover: Gtk.Popover | None = None) -> bool:
        """Merge two selected collinear, touching walls into a single wall.

        Openings on either wall keep their physical positions, so a door or window can then
        be centred across the former junction. Roof edges that referenced the absorbed wall
        are re-pointed at the surviving wall.

        Returns:
            True if the walls were merged.
        """
        selected = [i["object"] for i in self.selected_items if i.get("type") == "wall"]
        if len(selected) != 2 or not can_merge_walls(selected[0], selected[1]):
            self.update_hint("Select two straight, collinear, connected walls of equal thickness.")
            return False
        for wall in selected:
            if self.is_object_on_locked_layer(wall):
                self.update_hint("Cannot merge walls on a locked layer.")
                return False
        survivor, absorbed = selected
        merge_walls(survivor, absorbed, self.wall_sets, self.doors, self.windows)
        for roof in getattr(self, "roofs", []):
            ids = {e.wall_identifier for e in roof.edges}
            if absorbed.identifier in ids:
                roof.edges = [e for e in roof.edges
                              if e.wall_identifier != absorbed.identifier or survivor.identifier not in ids]
                for edge in roof.edges:
                    if edge.wall_identifier == absorbed.identifier:
                        edge.wall_identifier = survivor.identifier
        self.wall_sets = [ws for ws in self.wall_sets if ws]
        self.selected_items = [{"type": "wall", "object": survivor}]
        self.save_state()
        self.emit('content-changed')
        self.queue_draw()
        if popover is not None:
            try:
                popover.popdown()
            except BaseException:
                pass
        return True

    def split_wall(self, popover: Gtk.Popover | None = None) -> None:
        """
        Split a single selected wall into two connected walls at its midpoint.
        """
        selected_walls = [item["object"]
                          for item in self.selected_items if item["type"] == "wall"]
        if len(selected_walls) != 1:
            return

        wall = selected_walls[0]

        # Calculate midpoint
        mid_x = (wall.start[0] + wall.end[0]) / 2
        mid_y = (wall.start[1] + wall.end[1]) / 2
        midpoint = (mid_x, mid_y)

        # Create two new walls
        end_h = getattr(wall, "height_at_end", wall.height)
        mid_h = (wall.height + end_h) / 2.0
        wall_layer_id = getattr(wall, "layer_id", "")
        # Wall 1: start -> midpoint
        w1 = self.Wall(
            wall.start, midpoint, wall.width, wall.height, getattr(
                wall, "exterior_wall", True), identifier=self.generate_identifier(
                "wall", self.existing_ids), layer_id=wall_layer_id,
            height_at_end=mid_h)
        # Wall 2: midpoint -> end
        w2 = self.Wall(
            midpoint, wall.end, wall.width, mid_h, getattr(
                wall, "exterior_wall", True), identifier=self.generate_identifier(
                "wall", self.existing_ids), layer_id=wall_layer_id,
            height_at_end=end_h)

        # Copy wall construction, finish, visibility, and lock attributes
        for attr in [
            "material",
            "footer",
            "footer_left_offset",
            "footer_right_offset",
            "footer_depth",
            "symbolic",
            "stud_spacing",
            "insulation_type",
            "fire_rating",
            "exterior_finish",
            "interior_finish",
            "left_finish",
            "right_finish",
            "left_color",
            "right_color",
            "left_baseboard",
            "right_baseboard",
            "baseboard_profile",
            "left_crown",
            "right_crown",
            "left_chair_rail",
            "right_chair_rail",
            "trim_color",
            "left_tile_pattern",
            "right_tile_pattern",
            "left_tile_zone",
            "right_tile_zone",
            "left_tile_scale",
            "right_tile_scale",
            "left_tile_color",
            "right_tile_color",
            "visible",
            "locked",
        ]:
            if hasattr(wall, attr):
                val = getattr(wall, attr)
                setattr(w1, attr, val)
                setattr(w2, attr, val)

        self.existing_ids.extend([w1.identifier, w2.identifier])

        # Replace in wall_sets
        found = False
        for i, wall_set in enumerate(self.wall_sets):
            if wall in wall_set:
                idx = wall_set.index(wall)
                # Remove old wall
                wall_set.pop(idx)
                # Insert new walls. Order should be maintained if part of a chain.
                # Since w1 ends at midpoint and w2 starts at midpoint, inserting w1, w2 works if wall was Start->End.
                # If the wall was reversed in the chain logic, we might need care, but wall objects store absolute Start/End.
                # Inserting them in place usually works for the loop logic.
                wall_set.insert(idx, w2)
                wall_set.insert(idx, w1)

                reassign_openings_after_split(wall, w1, w2, self.doors, self.windows)
                found = True
                break

        if found:
            self.selected_items = []
            self.save_state()
            self.emit('selection-changed', self.selected_items)
            self.emit('content-changed')
            self.queue_draw()

        if popover is not None:
            try:
                popover.popdown()
            except BaseException:
                pass

    def on_drag_update(
            self,
            gesture: Gtk.Gesture,
            offset_x: float,
            offset_y: float) -> None:
        """
        Handle updates during a drag gesture on the canvas.

        This method is invoked repeatedly while the user drags. It supports three behaviors:
        - Wall endpoint editing: if a wall handle is active (self.editing_wall and self.editing_handle),
          compute the new endpoint in model coordinates from the drag offsets, update the edited wall,
          propagate the motion to any connected walls via _update_connected_walls(), and request a redraw.
        - Panning: when the current tool is "panning", update canvas offsets to move the view.
        - Box selection: when using the pointer tool and box selection is active, update the selection
          rectangle end coordinates for live feedback and redraw.

        The method converts drag offsets into model-space movement using the current zoom and
        PIXELS_PER_INCH config, updates relevant state, and queues a redraw as needed.

        Args:
            gesture (Gtk.Gesture): The gesture object for the drag event.
            offset_x (float): The horizontal offset from the drag start position.
            offset_y (float): The vertical offset from the drag start position.

        Returns:
            None
        """
        pixels_per_inch = getattr(self.config, "PIXELS_PER_INCH", 2.0)

        if getattr(self, "dragging_compass", False):
            cur_x = self.drag_start_x + offset_x
            cur_y = self.drag_start_y + offset_y
            cx, cy, _ = self._compass_geometry()
            if math.hypot(cur_x - cx, cur_y - cy) > 3.0:
                self.north_angle = float(
                    round(math.degrees(math.atan2(cur_x - cx, -(cur_y - cy)))) % 360
                )
                self._compass_drag_moved = True
                self.update_hint(
                    f"North Azimuth: {int(self.north_angle)}° (double-click compass to reset)"
                )
                self.queue_draw()
            return

        if self.tool_mode in ("move_blueprint", "straighten_blueprint"):
            if gesture is not None and hasattr(gesture, "set_state"):
                gesture.set_state(Gtk.EventSequenceState.CLAIMED)
            self._blueprint_drag_update(offset_x, offset_y)
            return

        if self.tool_mode in ("pointer", "design_roof"):
            if not getattr(self, "_drag_threshold_reached", False):
                if not self._passed_drag_threshold(offset_x, offset_y):
                    return
                self._drag_threshold_reached = True
                if gesture is not None and hasattr(gesture, "set_state"):
                    gesture.set_state(Gtk.EventSequenceState.CLAIMED)

        # Handle interactive ObjectGroup rotation
        if getattr(self, "rotating_group", None):
            curr_dev_x = self.drag_start_x + offset_x
            curr_dev_y = self.drag_start_y + offset_y
            px_dev, py_dev = self._rotating_group_pivot_dev
            curr_mouse_deg = math.degrees(math.atan2(curr_dev_y - py_dev, curr_dev_x - px_dev))
            total_deg = curr_mouse_deg - self._rotating_group_start_mouse_deg
            # Snap to 15-degree increments when Shift is held
            try:
                from gi.repository import Gdk
                event = gesture.get_current_event()
                state = event.get_modifier_state() if hasattr(event, "get_modifier_state") else event.state
                if state & Gdk.ModifierType.SHIFT_MASK:
                    total_deg = round(total_deg / 15.0) * 15.0
            except Exception:
                pass
            delta_deg = total_deg - getattr(self, "_rotating_group_last_deg", 0.0)
            if abs(delta_deg) > 1e-6:
                self.rotate_group(
                    self.rotating_group,
                    delta_deg,
                    pivot=self._rotating_group_pivot,
                    save_undo=False,
                )
                self._rotating_group_last_deg = total_deg
                self._rotating_group_current_deg = total_deg
            self.queue_draw()
            return

        # Handle interactive ObjectGroup scaling
        if getattr(self, "scaling_group", None):
            curr_dev_x = self.drag_start_x + offset_x
            curr_dev_y = self.drag_start_y + offset_y
            px, py = self._scaling_group_pivot
            curr_model = self.device_to_model(curr_dev_x, curr_dev_y, pixels_per_inch)
            curr_dist = math.hypot(curr_model[0] - px, curr_model[1] - py)
            start_dist = max(1e-3, float(getattr(self, "_scaling_group_start_dist", 1.0)))
            target_factor = max(0.05, min(20.0, curr_dist / start_dist))
            try:
                from gi.repository import Gdk
                event = gesture.get_current_event()
                state = event.get_modifier_state() if hasattr(event, "get_modifier_state") else event.state
                if state & Gdk.ModifierType.SHIFT_MASK:
                    target_factor = max(0.05, round(target_factor / 0.05) * 0.05)
            except Exception:
                pass
            last_factor = float(getattr(self, "_scaling_group_last_factor", 1.0))
            delta_factor = target_factor / last_factor
            if abs(delta_factor - 1.0) > 1e-5:
                if self.scale_group(
                    self.scaling_group,
                    delta_factor,
                    delta_factor,
                    pivot=self._scaling_group_pivot,
                    save_undo=False,
                ):
                    self._scaling_group_last_factor = target_factor
                    self._scaling_group_current_factor = target_factor
            self.queue_draw()
            return

        # Handle ObjectGroup unit dragging
        if getattr(self, "dragging_group", None):
            if not getattr(self, "_group_drag_moved", True):
                if not self._passed_drag_threshold(offset_x, offset_y):
                    return
                self._group_drag_moved = True
            curr_dev_x = self.drag_start_x + offset_x
            curr_dev_y = self.drag_start_y + offset_y
            curr_model = self.device_to_model(curr_dev_x, curr_dev_y, pixels_per_inch)
            last_model = getattr(self, "_group_drag_last_model", curr_model)
            dx = curr_model[0] - last_model[0]
            dy = curr_model[1] - last_model[1]
            if abs(dx) > 1e-9 or abs(dy) > 1e-9:
                self.translate_group(self.dragging_group, dx, dy, save_undo=False)
                self._group_drag_last_model = curr_model
            self.queue_draw()
            return

        # Handle unified multi-object dragging
        if getattr(self, "dragging_multi_snapshot", None) is not None:
            if not getattr(self, "_multi_drag_moved", False):
                if not self._passed_drag_threshold(offset_x, offset_y):
                    return
                self._multi_drag_moved = True
                self._pending_single_select_item = None
            curr_dev_x = self.drag_start_x + offset_x
            curr_dev_y = self.drag_start_y + offset_y
            curr_model = self.device_to_model(curr_dev_x, curr_dev_y, pixels_per_inch)
            start_model = getattr(self, "multi_drag_start_model", curr_model)
            dx = curr_model[0] - start_model[0]
            dy = curr_model[1] - start_model[1]
            from .multi_move import apply_multi_drag_delta
            apply_multi_drag_delta(self, self.dragging_multi_snapshot, dx, dy)
            self.queue_draw()
            return

        # Handle wall endpoint editing
        if getattr(
                self,
                "editing_wall",
                None) and getattr(
                self,
                "editing_handle",
                None):
            if not getattr(self, "_wall_handle_drag_moved", True):
                if not self._passed_drag_threshold(offset_x, offset_y):
                    return
                self._wall_handle_drag_moved = True
            # Use the ORIGINAL joint position and the TOTAL drag offset
            T = self.zoom * pixels_per_inch
            origin = getattr(
                self,
                "joint_drag_origin",
                self.editing_wall.start)

            new_x = origin[0] + (offset_x / T)
            new_y = origin[1] + (offset_y / T)

            # --- Snapping & Guide Logic for Endpoint Editing ---
            raw_point = (new_x, new_y)
            self.raw_current_end = raw_point
            self.alignment_candidate = None
            self.snap_pos = None
            self.snap_type = "none"
            self.edit_face_guide = None
            best_snap = (new_x, new_y)

            # Only apply snapping if enabled in settings
            if self.snap_manager.snap_enabled:
                connected = getattr(self, "connected_endpoints", [])
                edited = {id(w) for w, _ in connected}
                edited.add(id(self.editing_wall))
                primary = self.editing_wall
                anchor = (primary.end if self.editing_handle == "start"
                          else primary.start)
                others = [w for w in self._get_snap_walls()
                          if id(w) not in edited]
                canvas_width = getattr(getattr(self, "get_allocation", lambda: None)(), "width", None) or getattr(self.config, "WINDOW_WIDTH", 1024)

                snapped_pt, snap_type = self.snap_manager.snap_point(
                    new_x, new_y, anchor[0], anchor[1], others, self.rooms,
                    current_wall=primary, canvas_width=canvas_width,
                    zoom=self.zoom, new_wall_width=primary.width
                )

                if len(connected) <= 1 and snap_type in (
                    "midpoint", "wall_centerline", "wall_edge"
                ):
                    align_tol = max(
                        10.0 / (self.zoom or 1.0),
                        float(getattr(self.snap_manager, "snap_threshold", 4.0) or 4.0),
                    )
                    dx_a = new_x - anchor[0]
                    dy_a = new_y - anchor[1]
                    is_h = abs(dy_a) <= align_tol
                    is_v = abs(dx_a) <= align_tol
                    if is_h and is_v:
                        if abs(dx_a) >= abs(dy_a):
                            is_v = False
                        else:
                            is_h = False
                    ray_u: tuple[float, float] | None = None
                    if is_h and abs(dx_a) > 1e-4:
                        ray_u = (1.0 if dx_a > 0.0 else -1.0, 0.0)
                    elif is_v and abs(dy_a) > 1e-4:
                        ray_u = (0.0, 1.0 if dy_a > 0.0 else -1.0)
                    if ray_u is not None:
                        ux, uy = ray_u
                        keep_mid = False
                        if snap_type == "midpoint":
                            vx = snapped_pt[0] - anchor[0]
                            vy = snapped_pt[1] - anchor[1]
                            along = vx * ux + vy * uy
                            perp_d = abs(vx * (-uy) + vy * ux)
                            if perp_d <= 1e-3 and along > 1e-4:
                                keep_mid = True
                        if not keep_mid:
                            t_cursor = dx_a * ux + dy_a * uy
                            ray_hit = self.snap_manager.snap_ray_to_walls(
                                anchor[0], anchor[1], ux, uy, t_cursor, others
                            )
                            if ray_hit is not None:
                                snapped_pt, snap_type = ray_hit

                # Check angle snapping against any connected walls if snap_type was none
                if snap_type == "none":
                    for wall_obj, endpoint_name in connected:
                        other_anchor = wall_obj.end if endpoint_name == "start" else wall_obj.start
                        ang_pt, ang_type = self.snap_manager.snap_to_angle(
                            new_x, new_y, other_anchor[0], other_anchor[1])
                        if ang_type != "none":
                            snapped_pt = ang_pt
                            snap_type = ang_type
                            break

                # Horizontal / vertical alignment snapping to other vertices (excluding self anchor)
                aligned_x, aligned_y, candidate = self._apply_alignment_snapping(
                    new_x, new_y, exclude_points=[origin, anchor])
                self.alignment_candidate = candidate

                aligned_applied = False
                if snap_type in ("none", "grid", "angle", "axis") and candidate is not None:
                    if snap_type in ("angle", "axis"):
                        dx = snapped_pt[0] - anchor[0]
                        dy = snapped_pt[1] - anchor[1]
                        if abs(dy) < 1e-6:
                            if aligned_x != new_x:
                                snapped_pt = (aligned_x, anchor[1])
                                snap_type = "alignment"
                                aligned_applied = True
                        elif abs(dx) < 1e-6:
                            if aligned_y != new_y:
                                snapped_pt = (anchor[0], aligned_y)
                                snap_type = "alignment"
                                aligned_applied = True
                        else:
                            snapped_pt = (aligned_x, aligned_y)
                            snap_type = "alignment"
                            aligned_applied = True
                    else:
                        snapped_pt = (aligned_x, aligned_y)
                        snap_type = "alignment"
                        aligned_applied = True
                if not aligned_applied:
                    self.alignment_candidate = None
                    if len(connected) <= 1 and snap_type in (
                        "none", "grid", "angle", "axis", "perpendicular", "distance"
                    ):
                        snapped_pt, _, _ = self.snap_manager.quantize_wall_length(
                            anchor[0], anchor[1], snapped_pt[0], snapped_pt[1],
                            apply_near_foot_auto=True
                        )

                best_snap = snapped_pt
                self.snap_type = snap_type
                self.snap_pos = snapped_pt
                if snap_type == "face_flush":
                    self.edit_face_guide = self.snap_manager.face_flush_guide

            new_point = best_snap

            # Move all connected endpoints to this joint position
            for wall_obj, endpoint_name in getattr(
                    self, "connected_endpoints", []):
                # Get stored sagitta for curved walls (stored at drag start)
                stored_sagitta = getattr(self, 'curved_wall_sagittas', {}).get(id(wall_obj))

                # Move endpoint
                if endpoint_name == "start":
                    wall_obj.start = new_point
                else:
                    wall_obj.end = new_point

                # Recalculate arc geometry for curved walls to maintain sagitta
                if wall_obj.is_curved and stored_sagitta is not None:
                    new_start = wall_obj.start
                    new_end = wall_obj.end
                    new_chord_mid_x = (new_start[0] + new_end[0]) / 2
                    new_chord_mid_y = (new_start[1] + new_end[1]) / 2
                    new_half_chord = math.hypot(new_end[0] - new_start[0], new_end[1] - new_start[1]) / 2
                    
                    new_chord_dx = new_end[0] - new_start[0]
                    new_chord_dy = new_end[1] - new_start[1]
                    new_chord_len = math.hypot(new_chord_dx, new_chord_dy)
                    
                    if new_chord_len > 0 and abs(stored_sagitta) > 0.1:
                        # Perpendicular unit vector for new chord
                        new_perp_x = -new_chord_dy / new_chord_len
                        new_perp_y = new_chord_dx / new_chord_len
                        
                        # Calculate new radius from preserved sagitta (using absolute value)
                        new_radius = (stored_sagitta**2 + new_half_chord**2) / (2 * abs(stored_sagitta))
                        
                        # Distance from chord midpoint to center
                        new_center_dist = new_radius - abs(stored_sagitta)
                        
                        # Position center based on stored sagitta sign (preserved from drag start)
                        if stored_sagitta > 0:
                            new_cx = new_chord_mid_x - new_perp_x * new_center_dist
                            new_cy = new_chord_mid_y - new_perp_y * new_center_dist
                        else:
                            new_cx = new_chord_mid_x + new_perp_x * new_center_dist
                            new_cy = new_chord_mid_y + new_perp_y * new_center_dist
                        
                        wall_obj.arc_center = (new_cx, new_cy)
                        wall_obj.arc_radius = new_radius

            if getattr(self, "column_constraints", None) or getattr(
                self, "parametric_constraints", None
            ):
                moved_ids = {
                    getattr(w, "identifier", "")
                    for w, _ in getattr(self, "connected_endpoints", [])
                    if getattr(w, "identifier", "")
                }
                ew_id = getattr(self.editing_wall, "identifier", "")
                if ew_id:
                    moved_ids.add(ew_id)
                if moved_ids and getattr(self, "column_constraints", None):
                    from ..geometry.columns import solve_column_constraints
                    solve_column_constraints(self, moved_ids=moved_ids)
                if moved_ids and getattr(self, "parametric_constraints", None):
                    from ..geometry.constraints import solve_parametric_constraints
                    solve_parametric_constraints(self, moved_ids=moved_ids)

            self.queue_draw()
            return

        # Handle curved wall arc editing (arc midpoint handle)
        if getattr(self, "editing_curved_wall", None) and getattr(
                self, "editing_curved_wall_handle", None) == "arc_mid":
            pixels_per_inch = getattr(self.config, "PIXELS_PER_INCH", 2.0)
            T = self.zoom * pixels_per_inch
            
            # Calculate current mouse position in model coordinates
            current_device_x = self.drag_start_x + offset_x if hasattr(self, 'drag_start_x') else offset_x
            current_device_y = self.drag_start_y + offset_y if hasattr(self, 'drag_start_y') else offset_y
            new_x, new_y = self.device_to_model(current_device_x, current_device_y, pixels_per_inch)
            
            wall = self.editing_curved_wall
            
            # Calculate chord geometry
            start_x, start_y = wall.start
            end_x, end_y = wall.end
            chord_mid_x = (start_x + end_x) / 2
            chord_mid_y = (start_y + end_y) / 2
            half_chord = math.hypot(end_x - start_x, end_y - start_y) / 2
            
            # Perpendicular direction to chord
            chord_dx = end_x - start_x
            chord_dy = end_y - start_y
            chord_len = math.hypot(chord_dx, chord_dy)
            
            if chord_len > 0 and half_chord > 0:
                # Perpendicular unit vector
                perp_x = -chord_dy / chord_len
                perp_y = chord_dx / chord_len
                
                # Project mouse position onto perpendicular line through chord midpoint
                to_mouse_x = new_x - chord_mid_x
                to_mouse_y = new_y - chord_mid_y
                sagitta = perp_x * to_mouse_x + perp_y * to_mouse_y
                
                # Ensure minimum sagitta to avoid degenerate arcs
                min_sagitta = 0.5  # Half inch minimum
                if abs(sagitta) < min_sagitta:
                    if sagitta >= 0:
                        sagitta = min_sagitta
                    else:
                        sagitta = -min_sagitta
                
                # Calculate new radius: r = (sagitta² + half_chord²) / (2 * |sagitta|)
                new_radius = (sagitta**2 + half_chord**2) / (2 * abs(sagitta))
                
                if new_radius > 0:
                    # Distance from chord midpoint to center
                    center_dist = new_radius - abs(sagitta)
                    
                    # Position center based on sagitta direction
                    if sagitta > 0:
                        new_cx = chord_mid_x - perp_x * center_dist
                        new_cy = chord_mid_y - perp_y * center_dist
                    else:
                        new_cx = chord_mid_x + perp_x * center_dist
                        new_cy = chord_mid_y + perp_y * center_dist
                    
                    # Update wall arc properties
                    wall.arc_center = (new_cx, new_cy)
                    wall.arc_radius = new_radius
            
            self.queue_draw()
            return

        # Handle stair editing
        if getattr(self, "editing_stair", None) and getattr(self, "editing_stair_handle", None):
            pixels_per_inch = getattr(self.config, "PIXELS_PER_INCH", 2.0)
            
            # Current mouse position in device coords
            current_device_x = self.drag_start_x + offset_x if hasattr(self, 'drag_start_x') else offset_x
            current_device_y = self.drag_start_y + offset_y if hasattr(self, 'drag_start_y') else offset_y
            
            # Convert to model coordinates
            new_x, new_y = self.device_to_model(current_device_x, current_device_y, pixels_per_inch)
            
            stair = self.editing_stair
            start_x, start_y = stair.start_point
            
            if self.editing_stair_handle == "rotate":
                # Calculate angle from start point to mouse
                dx = new_x - start_x
                dy = new_y - start_y
                new_angle = math.atan2(dy, dx)
                
                # Snap to 15 degrees (approx 0.26 rad)
                # Or 45 degrees
                # Simple snap to 45 deg
                deg = math.degrees(new_angle)
                snap_interval = 15.0
                snapped_deg = round(deg / snap_interval) * snap_interval
                new_angle = math.radians(snapped_deg)
                
                # Add 180 because handle is at the "back" (-12 inches)?
                # Wait, handle is at (-12, 0) relative to start, rotated by angle.
                # So the vector from start to handle is (cos(a)*-12, sin(a)*-12).
                # Which is direction angle + 180 degrees.
                # So if mouse is at handle, angle(mouse-start) = angle + 180.
                # So stair angle = angle(mouse-start) - 180.
                
                stair.direction_angle = new_angle - math.pi
            
            self.queue_draw()
            return

        # Handle stair dragging
        if getattr(self, "dragging_stair", None):
            pixels_per_inch = getattr(self.config, "PIXELS_PER_INCH", 2.0)
            T = self.zoom * pixels_per_inch
            
            # Calculate offset in model coordinates
            # Since self.stair_drag_start_pos is the original start point,
            # and offset_x/y is total offset from start.
            
            dx = offset_x / T
            dy = offset_y / T
            
            start_x, start_y = self.stair_drag_start_pos
            target_x, target_y = start_x + dx, start_y + dy
            sm = getattr(self, "snap_manager", None)
            if sm is not None and getattr(sm, "snap_enabled", False):
                alloc = self.get_allocation() if hasattr(self, "get_allocation") else None
                canvas_width = (
                    (alloc.width if alloc and alloc.width else 0)
                    or getattr(getattr(self, "config", None), "WINDOW_WIDTH", 1024)
                )
                walls = (
                    self._get_snap_walls()
                    if hasattr(self, "_get_snap_walls")
                    else list(getattr(self, "walls", []))
                )
                candidates = (
                    self._get_candidate_points()
                    if hasattr(self, "_get_candidate_points")
                    else []
                )
                polylines = [
                    pl for poly_set in getattr(self, "polyline_sets", []) for pl in poly_set
                ]
                snapped, snap_type = sm.snap_point(
                    target_x,
                    target_y,
                    start_x,
                    start_y,
                    walls,
                    getattr(self, "rooms", []),
                    in_progress_points=candidates,
                    canvas_width=canvas_width,
                    zoom=getattr(self, "zoom", 1.0),
                    polylines=polylines,
                )
                self.dragging_stair.start_point = (float(snapped[0]), float(snapped[1]))
                self.snap_pos = (float(snapped[0]), float(snapped[1]))
                self.snap_type = str(snap_type or "none")
            else:
                self.dragging_stair.start_point = (target_x, target_y)
                self.snap_pos = None
                self.snap_type = "none"
            
            self.queue_draw()
            return

        # Handle dimension endpoint editing
        if getattr(
                self,
                "editing_dimension",
                None) and getattr(
                self,
                "editing_dimension_handle",
                None):
            T = self.zoom * pixels_per_inch

            # Calculate new position based on drag offset
            current_device_x = self.drag_start_x + \
                offset_x if hasattr(self, 'drag_start_x') else offset_x
            current_device_y = self.drag_start_y + \
                offset_y if hasattr(self, 'drag_start_y') else offset_y

            # Convert to model coordinates
            new_x, new_y = self.device_to_model(
                current_device_x, current_device_y, pixels_per_inch)

            # Apply snapping if enabled
            if self.snap_manager.snap_enabled:
                walls = [
                    wall for wall_set in self.wall_sets for wall in wall_set]
                # Calculate standard snaps
                snapped_pos, snap_type = self.snap_manager.snap_point(
                    new_x, new_y,
                    new_x, new_y,  # base point
                    walls, self.rooms,
                    canvas_width=self.get_width(),
                    zoom=self.zoom
                )

                # Calculate Wall Face Snaps (Mitered Corners)
                check_dist = self.snap_manager.snap_threshold
                best_face_snap = None


                
                for wall_set in self.wall_sets:
                    for wall in wall_set:
                        # Calculate normal
                        dx = wall.end[0] - wall.start[0]
                        dy = wall.end[1] - wall.start[1]
                        l = math.hypot(dx, dy)
                        if l == 0: continue
                        nx, ny = -dy/l, dx/l
                        
                        half_w = wall.width / 2.0
                        off_x = nx * half_w
                        off_y = ny * half_w
                        
                        off_vec = (off_x, off_y)
                        neg_off_vec = (-off_x, -off_y)
                        
                        # 4 corners
                        corners = []
                        
                        # Start-Left
                        sl_simple = (wall.start[0] + off_x, wall.start[1] + off_y)
                        sl = self._get_corner_point_for_dimension(wall, wall.start, sl_simple, off_vec)
                        corners.append(sl)
                        
                        # Start-Right
                        sr_simple = (wall.start[0] - off_x, wall.start[1] - off_y)
                        sr = self._get_corner_point_for_dimension(wall, wall.start, sr_simple, neg_off_vec)
                        corners.append(sr)
                        
                        # End-Left
                        el_simple = (wall.end[0] + off_x, wall.end[1] + off_y)
                        el = self._get_corner_point_for_dimension(wall, wall.end, el_simple, off_vec)
                        corners.append(el)
                        
                        # End-Right
                        er_simple = (wall.end[0] - off_x, wall.end[1] - off_y)
                        er = self._get_corner_point_for_dimension(wall, wall.end, er_simple, neg_off_vec)
                        corners.append(er)
                        
                        for pt in corners:
                            d = math.hypot(new_x - pt[0], new_y - pt[1])
                            if d < check_dist:
                                check_dist = d
                                best_face_snap = pt
                
                # Determine winner
                start_dist_sq = (new_x - snapped_pos[0])**2 + (new_y - snapped_pos[1])**2
                face_dist_sq = float('inf')
                if best_face_snap:
                    face_dist_sq = (new_x - best_face_snap[0])**2 + (new_y - best_face_snap[1])**2
                
                # If face snap is valid and closer (or if standard snap failed/was just 'grid' maybe?)
                # Actually, standard logic: pick closest.
                if best_face_snap and (face_dist_sq < start_dist_sq or snap_type == "none"):
                    new_x, new_y = best_face_snap
                elif snap_type != "none":
                    new_x, new_y = snapped_pos

            # Update the appropriate endpoint
            if self.editing_dimension_handle == "start":
                self.editing_dimension.start = (new_x, new_y)
            else:
                self.editing_dimension.end = (new_x, new_y)

            self.queue_draw()
            return

        # Handle editing dimension chain handles
        if getattr(self, "editing_dimension_chain", None) and getattr(self, "editing_dimension_chain_handle", None):
            pixels_per_inch = getattr(self.config, "PIXELS_PER_INCH", 2.0)
            if hasattr(self, "click_start"):
                cur_dev_x = self.click_start[0] + offset_x
                cur_dev_y = self.click_start[1] + offset_y
                new_x, new_y = self.device_to_model(cur_dev_x, cur_dev_y, pixels_per_inch)
                chain = self.editing_dimension_chain
                handle_type, handle_idx = self.editing_dimension_chain_handle

                self._drag_chain_handle(chain, handle_type, handle_idx, new_x, new_y)

                self.queue_draw()
                return

        # Handle editing leader callout handles
        if getattr(self, "editing_leader", None) and getattr(self, "editing_leader_handle", None):
            pixels_per_inch = getattr(self.config, "PIXELS_PER_INCH", 2.0)
            if hasattr(self, "click_start"):
                cur_dev_x = self.click_start[0] + offset_x
                cur_dev_y = self.click_start[1] + offset_y
                new_x, new_y = self.device_to_model(cur_dev_x, cur_dev_y, pixels_per_inch)
                callout = self.editing_leader
                handle_name = self.editing_leader_handle

                if handle_name == "tip":
                    callout.tip = self._snap_leader_target(new_x, new_y, 16.0 / (self.zoom * pixels_per_inch))
                elif handle_name == "elbow":
                    callout.elbow = (new_x, new_y)
                elif handle_name == "shoulder":
                    callout.shoulder = (new_x, new_y)

                self.queue_draw()
                return

        # Handle text rotation
        if getattr(self, "rotating_text", None):
            pixels_per_inch = getattr(self.config, "PIXELS_PER_INCH", 2.0)

            # Current mouse position in device coords
            # Use click_start which was set in on_click_pressed
            if not hasattr(self, "click_start"):
                return

            start_x, start_y = self.click_start
            current_x = start_x + offset_x
            current_y = start_y + offset_y

            # Calculate current angle from center to mouse
            center_x, center_y = self.rotation_center
            current_mouse_angle = math.degrees(math.atan2(
                current_y - center_y, current_x - center_x))

            # Calculate rotation delta
            angle_delta = current_mouse_angle - self.rotation_start_mouse_angle

            # Update text rotation
            new_rotation = self.rotation_start_angle + angle_delta

            # Normalize to -180 to 180 range
            while new_rotation > 180:
                new_rotation -= 360
            while new_rotation < -180:
                new_rotation += 360

            self.rotating_text.rotation = new_rotation

            # Update sidebar rotation spinner if properties dock is available
            if hasattr(self, "properties_dock") and self.properties_dock:
                text_page = self.properties_dock.text_page
                if text_page.current_text == self.rotating_text:
                    # Block the handler to prevent feedback loop
                    text_page._block_updates = True
                    text_page.rotation_spin.set_value(new_rotation)
                    text_page._block_updates = False

            self.queue_draw()
            return

        if getattr(self, "moving_text", None):
            pixels_per_inch = getattr(self.config, "PIXELS_PER_INCH", 2.0)
            T = self.zoom * pixels_per_inch

            # offset in model units
            dx = offset_x / T
            dy = offset_y / T

            start_x, start_y = self.moving_text_start_pos
            self.moving_text.x = start_x + dx
            self.moving_text.y = start_y + dy

            self.queue_draw()
            return

        # Handle vertex (room point) dragging - multiple vertices with snapping
        if getattr(self, "dragging_vertices", None):
            pixels_per_inch = getattr(self.config, "PIXELS_PER_INCH", 2.0)

            # Calculate current position in model coordinates
            current_device_x = self.drag_start_x + offset_x
            current_device_y = self.drag_start_y + offset_y
            current_model = self.device_to_model(
                current_device_x, current_device_y, pixels_per_inch)

            # Calculate offset in model coordinates
            dx = current_model[0] - self.vertex_drag_start_model[0]
            dy = current_model[1] - self.vertex_drag_start_model[1]

            # Apply snapping to the first vertex to determine snap offset
            if self.dragging_vertices:
                first_vertex = self.dragging_vertices[0]
                orig = first_vertex["original"]
                new_pos = (orig[0] + dx, orig[1] + dy)

                # Try snapping if enabled
                if self.snap_manager.snap_enabled:
                    # Flatten all wall endpoints for snapping
                    walls = [
                        wall for wall_set in self.wall_sets for wall in wall_set]
                    snapped_pos, snap_type = self.snap_manager.snap_point(
                        new_pos[0], new_pos[1],
                        orig[0], orig[1],  # base point for angle snapping
                        walls, self.rooms,
                        canvas_width=self.get_width(),
                        zoom=self.zoom
                    )
                    if snap_type != "none":
                        # Adjust dx/dy based on snap
                        dx = snapped_pos[0] - orig[0]
                        dy = snapped_pos[1] - orig[1]

            # Update all selected vertices with the (possibly snapped) offset
            for vertex_info in self.dragging_vertices:
                orig = vertex_info["original"]
                room = vertex_info["room"]
                idx = vertex_info["index"]
                new_pos = (orig[0] + dx, orig[1] + dy)
                room.points[idx] = new_pos

            self.queue_draw()
            return

        # Handle dimension dragging - moves entire dimension (start and end
        # points together)
        if getattr(self, "dragging_dimensions", None):
            pixels_per_inch = getattr(self.config, "PIXELS_PER_INCH", 2.0)

            # Calculate current position in model coordinates
            current_device_x = self.drag_start_x + offset_x
            current_device_y = self.drag_start_y + offset_y
            current_model = self.device_to_model(
                current_device_x, current_device_y, pixels_per_inch)

            # Calculate offset in model coordinates
            dx = current_model[0] - self.dimension_drag_start_model[0]
            dy = current_model[1] - self.dimension_drag_start_model[1]

            # Update all selected dimensions (radial/diameter rotate leader & adjust offset).
            for dim_info in self.dragging_dimensions:
                dim = dim_info["dimension"]
                dim_type = str(getattr(dim, "dimension_type", "linear") or "linear")
                if dim_type in ("radial", "diameter"):
                    from ..geometry.annotations import dimension_radius_inches

                    cx, cy = float(dim.start[0]), float(dim.start[1])
                    dist = math.hypot(current_model[0] - cx, current_model[1] - cy)
                    if dist > 1e-3:
                        theta = math.atan2(current_model[1] - cy, current_model[0] - cx)
                        r = dimension_radius_inches(dim)
                        dim.end = (cx + r * math.cos(theta), cy + r * math.sin(theta))
                        dim.offset = max(0.0, dist - r)
                else:
                    orig_start = dim_info["original_start"]
                    orig_end = dim_info["original_end"]
                    dim.start = (orig_start[0] + dx, orig_start[1] + dy)
                    dim.end = (orig_end[0] + dx, orig_end[1] + dy)

            self.queue_draw()
            return

        # Handle dimension chain dragging - translates all points together
        if getattr(self, "dragging_dimension_chains", None):
            pixels_per_inch = getattr(self.config, "PIXELS_PER_INCH", 2.0)
            current_device_x = self.drag_start_x + offset_x
            current_device_y = self.drag_start_y + offset_y
            current_model = self.device_to_model(current_device_x, current_device_y, pixels_per_inch)
            dx = current_model[0] - self.dimension_chain_drag_start_model[0]
            dy = current_model[1] - self.dimension_chain_drag_start_model[1]

            for item in self.dragging_dimension_chains:
                ch = item["chain"]
                orig_pts = item["original_points"]
                ch.points = [(p[0] + dx, p[1] + dy) for p in orig_pts]

            self.queue_draw()
            return

        # Handle leader callout dragging - translates tip, elbow, shoulder together
        if getattr(self, "dragging_leaders", None):
            pixels_per_inch = getattr(self.config, "PIXELS_PER_INCH", 2.0)
            current_device_x = self.drag_start_x + offset_x
            current_device_y = self.drag_start_y + offset_y
            current_model = self.device_to_model(current_device_x, current_device_y, pixels_per_inch)
            dx = current_model[0] - self.leader_drag_start_model[0]
            dy = current_model[1] - self.leader_drag_start_model[1]

            for item in self.dragging_leaders:
                ld = item["leader"]
                ld.tip = (item["original_tip"][0] + dx, item["original_tip"][1] + dy)
                ld.elbow = (item["original_elbow"][0] + dx, item["original_elbow"][1] + dy)
                ld.shoulder = (item["original_shoulder"][0] + dx, item["original_shoulder"][1] + dy)

            self.queue_draw()
            return

        # Handle polyline dragging - moves entire polyline (start and end
        # points together)
        if getattr(self, "dragging_polylines", None):
            pixels_per_inch = getattr(self.config, "PIXELS_PER_INCH", 2.0)

            # Calculate current position in model coordinates
            current_device_x = self.drag_start_x + offset_x
            current_device_y = self.drag_start_y + offset_y
            current_model = self.device_to_model(
                current_device_x, current_device_y, pixels_per_inch)

            # Calculate offset in model coordinates
            dx = current_model[0] - self.polyline_drag_start_model[0]
            dy = current_model[1] - self.polyline_drag_start_model[1]

            # Update all selected polylines by moving both endpoints
            for poly_info in self.dragging_polylines:
                poly = poly_info["polyline"]
                orig_start = poly_info["original_start"]
                orig_end = poly_info["original_end"]

                poly.start = (orig_start[0] + dx, orig_start[1] + dy)
                poly.end = (orig_end[0] + dx, orig_end[1] + dy)

            self.queue_draw()
            return

        # Handle whole-room dragging - moves all vertices together
        if getattr(self, "dragging_room", None):
            if not getattr(self, "_room_drag_moved", True):
                if not self._passed_drag_threshold(offset_x, offset_y):
                    return
                self._room_drag_moved = True
            pixels_per_inch = getattr(self.config, "PIXELS_PER_INCH", 2.0)

            # Calculate current position in model coordinates
            current_device_x = self.drag_start_x + offset_x
            current_device_y = self.drag_start_y + offset_y
            current_model = self.device_to_model(
                current_device_x, current_device_y, pixels_per_inch)

            # Calculate offset in model coordinates
            dx = current_model[0] - self.room_drag_start_model[0]
            dy = current_model[1] - self.room_drag_start_model[1]

            # Update all vertices by the same offset
            for i, orig_pt in enumerate(self.dragging_room_original_points):
                self.dragging_room.points[i] = (
                    orig_pt[0] + dx, orig_pt[1] + dy)

            self.queue_draw()
            return

        # Handle floor opening dragging - moves all vertices together and updates holes
        if getattr(self, "dragging_floor_opening", None):
            pixels_per_inch = getattr(self.config, "PIXELS_PER_INCH", 2.0)
            current_device_x = self.drag_start_x + offset_x
            current_device_y = self.drag_start_y + offset_y
            current_model = self.device_to_model(
                current_device_x, current_device_y, pixels_per_inch)
            dx = current_model[0] - self.opening_drag_start_model[0]
            dy = current_model[1] - self.opening_drag_start_model[1]
            for i, orig_pt in enumerate(self.dragging_floor_opening_original_points):
                self.dragging_floor_opening.points[i] = (orig_pt[0] + dx, orig_pt[1] + dy)
            from ..geometry.room_holes import sync_stair_holes
            sync_stair_holes(self)
            self.queue_draw()
            return

        # Handle floor opening corner dragging
        if getattr(self, "dragging_opening_vertices", None):
            pixels_per_inch = getattr(self.config, "PIXELS_PER_INCH", 2.0)
            current_device_x = self.drag_start_x + offset_x
            current_device_y = self.drag_start_y + offset_y
            current_model = self.device_to_model(
                current_device_x, current_device_y, pixels_per_inch)
            dx = current_model[0] - self.opening_vertex_drag_start_model[0]
            dy = current_model[1] - self.opening_vertex_drag_start_model[1]
            first = self.dragging_opening_vertices[0]
            orig = first["original"]
            new_pos = (orig[0] + dx, orig[1] + dy)
            if self.snap_manager.snap_enabled:
                walls = [w for ws in self.wall_sets for w in ws]
                snapped_pos, snap_type = self.snap_manager.snap_point(
                    new_pos[0], new_pos[1], orig[0], orig[1],
                    walls, self.rooms, canvas_width=self.get_width(), zoom=self.zoom,
                )
                if snap_type != "none":
                    dx = snapped_pos[0] - orig[0]
                    dy = snapped_pos[1] - orig[1]
            for vert_info in self.dragging_opening_vertices:
                vorig = vert_info["original"]
                vert_info["opening"].points[vert_info["index"]] = (vorig[0] + dx, vorig[1] + dy)
            from ..geometry.room_holes import sync_stair_holes
            sync_stair_holes(self)
            self.queue_draw()
            return

        if getattr(self, "rotating_fixture", None):
            fix = self.rotating_fixture
            pixels_per_inch = getattr(self.config, "PIXELS_PER_INCH", 2.0)
            if hasattr(self, "drag_start_x") and hasattr(self, "drag_start_y"):
                current_device_x = self.drag_start_x + offset_x
                current_device_y = self.drag_start_y + offset_y
            elif hasattr(self, "click_start"):
                current_device_x = self.click_start[0] + offset_x
                current_device_y = self.click_start[1] + offset_y
            else:
                current_device_x = self.mouse_x
                current_device_y = self.mouse_y
            mx, my = self.device_to_model(current_device_x, current_device_y, pixels_per_inch)
            ang = math.degrees(math.atan2(my - fix.y, mx - fix.x)) - 90.0
            fix.rotation = (round(ang / 15.0) * 15.0) % 360.0
            if hasattr(self, "_get_structural_visible_walls"):
                from ..geometry.design_checks import clamp_fixture_out_of_walls
                clamp_fixture_out_of_walls(
                    fix, self._get_structural_visible_walls(), orig_pos=(fix.x, fix.y)
                )
            self.queue_draw()
            return

        if getattr(self, "dragging_fixtures", None):
            pixels_per_inch = getattr(self.config, "PIXELS_PER_INCH", 2.0)
            current_device_x = self.drag_start_x + offset_x
            current_device_y = self.drag_start_y + offset_y
            current_model = self.device_to_model(current_device_x, current_device_y, pixels_per_inch)
            dx = current_model[0] - self.fixture_drag_start_model[0]
            dy = current_model[1] - self.fixture_drag_start_model[1]

            from ..fixtures_catalog import (
                resolve_fixture_surface,
                snap_fixture_to_fixtures,
                snap_fixture_to_walls,
            )

            self.fixture_snap_guide = None
            snap_shift = (0.0, 0.0)
            if getattr(getattr(self, "snap_manager", None), "snap_enabled", True):
                walls = self._get_visible_walls() if hasattr(self, "_get_visible_walls") else []
                best_mag = float("inf")
                wall_snapped = False
                for fix, ox, oy, orig_rot in self.dragging_fixtures:
                    cand_x, cand_y = ox + dx, oy + dy
                    sx, sy, _srot, wall_hit = snap_fixture_to_walls(
                        cand_x, cand_y, fix.width, fix.depth, walls,
                        snap_dist=14.0, current_rotation=orig_rot, symbol_type=fix.symbol_type,
                    )
                    if wall_hit is not None:
                        wall_snapped = True
                        mag = math.hypot(sx - cand_x, sy - cand_y)
                        if mag < best_mag:
                            best_mag = mag
                            snap_shift = (sx - cand_x, sy - cand_y)

                dragged_objs = [f for f, *_ in self.dragging_fixtures]
                other_fixtures = (
                    self._get_visible_fixtures(exclude=dragged_objs)
                    if hasattr(self, "_get_visible_fixtures")
                    else []
                )
                if other_fixtures:
                    best_f_mag = float("inf")
                    best_f_shift = (0.0, 0.0)
                    best_guide = None
                    for fix, ox, oy, orig_rot in self.dragging_fixtures:
                        cand_x = ox + dx + snap_shift[0]
                        cand_y = oy + dy + snap_shift[1]
                        fsx, fsy, _frot, f_hit, guide = snap_fixture_to_fixtures(
                            cand_x,
                            cand_y,
                            fix.width,
                            fix.depth,
                            orig_rot,
                            other_fixtures,
                            snap_dist=10.0,
                            wall_snapped=wall_snapped,
                            allow_rotate=False,
                            symbol_type=fix.symbol_type,
                            elevation=fix.elevation,
                            height=fix.height,
                        )
                        if f_hit is not None:
                            mag = math.hypot(fsx - cand_x, fsy - cand_y)
                            if mag < best_f_mag:
                                best_f_mag = mag
                                best_f_shift = (fsx - cand_x, fsy - cand_y)
                                best_guide = guide
                    if best_guide is not None:
                        snap_shift = (
                            snap_shift[0] + best_f_shift[0],
                            snap_shift[1] + best_f_shift[1],
                        )
                        self.fixture_snap_guide = best_guide

            rooms = getattr(self, "rooms", [])
            structural_walls = (
                self._get_structural_visible_walls()
                if hasattr(self, "_get_structural_visible_walls")
                else []
            )
            from ..geometry.design_checks import clamp_fixture_out_of_walls
            for fix, ox, oy, orig_rot in self.dragging_fixtures:
                fix.x = ox + dx + snap_shift[0]
                fix.y = oy + dy + snap_shift[1]
                fix.rotation = orig_rot
                clamp_fixture_out_of_walls(fix, structural_walls, orig_pos=(ox, oy))
                resolve_fixture_surface(fix, rooms)
            if getattr(self, "parametric_constraints", None):
                fix_ids = {
                    getattr(fix, "identifier", "")
                    for fix, *_ in self.dragging_fixtures
                    if getattr(fix, "identifier", "")
                }
                if fix_ids:
                    from ..geometry.constraints import solve_parametric_constraints
                    solve_parametric_constraints(self, moved_ids=fix_ids)
            self.queue_draw()
            return

        if getattr(self, "dragging_fixture", None):
            fix = self.dragging_fixture
            pixels_per_inch = getattr(self.config, "PIXELS_PER_INCH", 2.0)
            current_device_x = self.drag_start_x + offset_x
            current_device_y = self.drag_start_y + offset_y
            current_model = self.device_to_model(current_device_x, current_device_y, pixels_per_inch)
            dx = current_model[0] - self.fixture_drag_start_model[0]
            dy = current_model[1] - self.fixture_drag_start_model[1]
            ox, oy, orig_rot = self.dragging_fixture_start_pos
            nx, ny = ox + dx, oy + dy
            from ..fixtures_catalog import (
                fixture_skips_wall_snap,
                resolve_fixture_surface,
                snap_fixture_to_fixtures,
                snap_fixture_to_walls,
            )
            from ..geometry.design_checks import clamp_fixture_out_of_walls
            self.fixture_snap_guide = None
            sm = getattr(self, "snap_manager", None)
            if sm is not None and hasattr(sm, "smart_guides"):
                sm.smart_guides = ()
            if getattr(sm, "snap_enabled", True):
                if fixture_skips_wall_snap(fix.symbol_type, getattr(fix, "mount_surface", "")):
                    sx, sy, rot, wall_hit = nx, ny, orig_rot, None
                else:
                    sx, sy, rot, wall_hit = snap_fixture_to_walls(
                        nx, ny, fix.width, fix.depth,
                        self._get_visible_walls() if hasattr(self, "_get_visible_walls") else [],
                        snap_dist=20.0, current_rotation=orig_rot, symbol_type=fix.symbol_type,
                    )
                other_fixtures = (
                    self._get_visible_fixtures(exclude=[fix])
                    if hasattr(self, "_get_visible_fixtures")
                    else []
                )
                sx, sy, rot, fix_hit, snap_guide = snap_fixture_to_fixtures(
                    sx,
                    sy,
                    fix.width,
                    fix.depth,
                    rot,
                    other_fixtures,
                    snap_dist=10.0,
                    wall_snapped=(wall_hit is not None),
                    allow_rotate=(wall_hit is None),
                    symbol_type=fix.symbol_type,
                    elevation=fix.elevation,
                    height=fix.height,
                    exclude=[fix],
                )
                if all((
                    fix_hit is None,
                    sm is not None,
                    getattr(sm, "smart_guides_enabled", False),
                    hasattr(sm, "snap_smart_guides"),
                    hasattr(self, "_fixture_peer_bounds"),
                )):
                    from ..geometry.smart_guides import rotated_aabb

                    ax0, ay0, ax1, ay1 = rotated_aabb(sx, sy, fix.width, fix.depth, rot)
                    allow_x, allow_y = True, True
                    if wall_hit is not None:
                        ws = getattr(wall_hit, "start", None)
                        we = getattr(wall_hit, "end", None)
                        if ws is not None and we is not None:
                            dx_w = abs(float(we[0]) - float(ws[0]))
                            dy_w = abs(float(we[1]) - float(ws[1]))
                            allow_x = dx_w >= dy_w
                            allow_y = dy_w > dx_w
                    sg_res = sm.snap_smart_guides(
                        sx,
                        sy,
                        ax1 - ax0,
                        ay1 - ay0,
                        self._fixture_peer_bounds(exclude=[fix]),
                        allow_x=allow_x,
                        allow_y=allow_y,
                    )
                    if sg_res.snapped:
                        sx, sy = sg_res.snapped_pos
                fix.x, fix.y, fix.rotation = sx, sy, rot
                self.fixture_snap_guide = snap_guide
            else:
                fix.x, fix.y = nx, ny
            structural_walls = (
                self._get_structural_visible_walls()
                if hasattr(self, "_get_structural_visible_walls")
                else []
            )
            clamp_fixture_out_of_walls(fix, structural_walls, orig_pos=(ox, oy))
            resolve_fixture_surface(fix, getattr(self, "rooms", []))
            fid = getattr(fix, "identifier", "")
            if fid and getattr(self, "parametric_constraints", None):
                from ..geometry.constraints import solve_parametric_constraints
                solve_parametric_constraints(self, moved_ids={fid})
            self.queue_draw()
            return

        if getattr(self, "rotating_column", None):
            col = self.rotating_column
            pixels_per_inch = getattr(self.config, "PIXELS_PER_INCH", 2.0)
            if hasattr(self, "drag_start_x") and hasattr(self, "drag_start_y"):
                current_device_x = self.drag_start_x + offset_x
                current_device_y = self.drag_start_y + offset_y
            elif hasattr(self, "click_start"):
                current_device_x = self.click_start[0] + offset_x
                current_device_y = self.click_start[1] + offset_y
            else:
                current_device_x = self.mouse_x
                current_device_y = self.mouse_y
            mx, my = self.device_to_model(current_device_x, current_device_y, pixels_per_inch)
            ang = math.degrees(math.atan2(my - col.y, mx - col.x)) - 90.0
            col.rotation = (round(ang / 15.0) * 15.0) % 360.0
            self.queue_draw()
            return

        if getattr(self, "dragging_columns", None):
            pixels_per_inch = getattr(self.config, "PIXELS_PER_INCH", 2.0)
            current_device_x = self.drag_start_x + offset_x
            current_device_y = self.drag_start_y + offset_y
            current_model = self.device_to_model(current_device_x, current_device_y, pixels_per_inch)
            dx = current_model[0] - self.column_drag_start_model[0]
            dy = current_model[1] - self.column_drag_start_model[1]
            moved_ids: set[str] = set()
            for col, ox, oy, _orig_rot in self.dragging_columns:
                col.x = ox + dx
                col.y = oy + dy
                cid = getattr(col, "identifier", "")
                if cid:
                    moved_ids.add(cid)
            if moved_ids and getattr(self, "column_constraints", None):
                from ..geometry.columns import solve_column_constraints
                solve_column_constraints(self, moved_ids=moved_ids)
            if moved_ids and getattr(self, "parametric_constraints", None):
                from ..geometry.constraints import solve_parametric_constraints
                solve_parametric_constraints(self, moved_ids=moved_ids)
            self.queue_draw()
            return

        if getattr(self, "dragging_column", None):
            col = self.dragging_column
            pixels_per_inch = getattr(self.config, "PIXELS_PER_INCH", 2.0)
            current_device_x = self.drag_start_x + offset_x
            current_device_y = self.drag_start_y + offset_y
            current_model = self.device_to_model(current_device_x, current_device_y, pixels_per_inch)
            dx = current_model[0] - self.column_drag_start_model[0]
            dy = current_model[1] - self.column_drag_start_model[1]
            ox, oy, _orig_rot = self.dragging_column_start_pos
            nx, ny = ox + dx, oy + dy
            if hasattr(self, "_snap_column_point"):
                sx, sy = self._snap_column_point(nx, ny)
            else:
                sx, sy = nx, ny
            sm = getattr(self, "snap_manager", None)
            if sm is not None and hasattr(sm, "smart_guides"):
                sm.smart_guides = ()
                if all((
                    getattr(sm, "snap_enabled", True),
                    getattr(sm, "smart_guides_enabled", False),
                    hasattr(self, "_column_peer_bounds"),
                )):
                    from ..geometry.smart_guides import rotated_aabb

                    cw = float(getattr(col, "width", 5.5) or 5.5)
                    shape = str(getattr(col, "shape", "square") or "square")
                    cd = (
                        cw
                        if shape in ("square", "round")
                        else float(getattr(col, "depth", cw) or cw)
                    )
                    ax0, ay0, ax1, ay1 = rotated_aabb(
                        sx, sy, cw, cd, float(getattr(col, "rotation", 0.0) or 0.0)
                    )
                    sg_res = sm.snap_smart_guides(
                        sx,
                        sy,
                        ax1 - ax0,
                        ay1 - ay0,
                        self._column_peer_bounds(exclude=[col]),
                    )
                    if sg_res.snapped:
                        sx, sy = sg_res.snapped_pos
            col.x, col.y = sx, sy
            if sm is None or getattr(sm, "snap_enabled", True):
                from ..geometry.columns import clamp_column_onto_slab

                vis_fn = getattr(self, "is_object_on_visible_layer", None)
                clamp_column_onto_slab(
                    col,
                    getattr(self, "rooms", []) or [],
                    visible_filter=vis_fn if callable(vis_fn) else None,
                )
            cid = getattr(col, "identifier", "")
            if cid and getattr(self, "column_constraints", None):
                from ..geometry.columns import solve_column_constraints
                solve_column_constraints(self, moved_ids={cid})
            if cid and getattr(self, "parametric_constraints", None):
                from ..geometry.constraints import solve_parametric_constraints
                solve_parametric_constraints(self, moved_ids={cid})
            self.queue_draw()
            return

        if getattr(self, "editing_beam", None) and getattr(self, "editing_beam_handle", None):
            beam = self.editing_beam
            pixels_per_inch = getattr(self.config, "PIXELS_PER_INCH", 2.0)
            cur_x = self.drag_start_x + offset_x if hasattr(self, "drag_start_x") else offset_x
            cur_y = self.drag_start_y + offset_y if hasattr(self, "drag_start_y") else offset_y
            new_x, new_y = self.device_to_model(cur_x, cur_y, pixels_per_inch)
            other_pt = beam.end if self.editing_beam_handle == "start" else beam.start
            if hasattr(self, "_snap_beam_point"):
                (new_x, new_y), _ = self._snap_beam_point(new_x, new_y, ref_start=other_pt)
            if math.hypot(new_x - other_pt[0], new_y - other_pt[1]) >= 1.0:
                if self.editing_beam_handle == "start":
                    beam.start = (new_x, new_y)
                else:
                    beam.end = (new_x, new_y)
            self.queue_draw()
            return

        if getattr(self, "dragging_beams", None) and getattr(self, "beam_drag_start_model", None):
            pixels_per_inch = getattr(self.config, "PIXELS_PER_INCH", 2.0)
            cur_x = self.drag_start_x + offset_x
            cur_y = self.drag_start_y + offset_y
            cur_model = self.device_to_model(cur_x, cur_y, pixels_per_inch)
            dx = cur_model[0] - self.beam_drag_start_model[0]
            dy = cur_model[1] - self.beam_drag_start_model[1]
            for beam, orig_start, orig_end in self.dragging_beams:
                beam.start = (orig_start[0] + dx, orig_start[1] + dy)
                beam.end = (orig_end[0] + dx, orig_end[1] + dy)
            if getattr(self, "parametric_constraints", None):
                beam_ids = {
                    getattr(beam, "identifier", "")
                    for beam, _os, _oe in self.dragging_beams
                    if getattr(beam, "identifier", "")
                }
                if beam_ids:
                    from ..geometry.constraints import solve_parametric_constraints
                    solve_parametric_constraints(self, moved_ids=beam_ids)
            self.queue_draw()
            return

        if getattr(self, "editing_railing", None) and getattr(
            self, "editing_railing_handle", None
        ):
            rail = self.editing_railing
            pixels_per_inch = getattr(self.config, "PIXELS_PER_INCH", 2.0)
            cur_x = self.drag_start_x + offset_x if hasattr(self, "drag_start_x") else offset_x
            cur_y = self.drag_start_y + offset_y if hasattr(self, "drag_start_y") else offset_y
            new_x, new_y = self.device_to_model(cur_x, cur_y, pixels_per_inch)
            other_pt = rail.end if self.editing_railing_handle == "start" else rail.start
            if hasattr(self, "_snap_railing_point"):
                (new_x, new_y), _ = self._snap_railing_point(new_x, new_y, ref_start=other_pt)
            if math.hypot(new_x - other_pt[0], new_y - other_pt[1]) >= 1.0:
                if self.editing_railing_handle == "start":
                    rail.start = (new_x, new_y)
                else:
                    rail.end = (new_x, new_y)
            self.queue_draw()
            return

        if getattr(self, "dragging_railings", None) and getattr(
            self, "railing_drag_start_model", None
        ):
            pixels_per_inch = getattr(self.config, "PIXELS_PER_INCH", 2.0)
            cur_x = self.drag_start_x + offset_x
            cur_y = self.drag_start_y + offset_y
            cur_model = self.device_to_model(cur_x, cur_y, pixels_per_inch)
            dx = cur_model[0] - self.railing_drag_start_model[0]
            dy = cur_model[1] - self.railing_drag_start_model[1]
            for rail, orig_start, orig_end in self.dragging_railings:
                rail.start = (orig_start[0] + dx, orig_start[1] + dy)
                rail.end = (orig_end[0] + dx, orig_end[1] + dy)
            if getattr(self, "parametric_constraints", None):
                rail_ids = {
                    getattr(rail, "identifier", "")
                    for rail, _os, _oe in self.dragging_railings
                    if getattr(rail, "identifier", "")
                }
                if rail_ids:
                    from ..geometry.constraints import solve_parametric_constraints
                    solve_parametric_constraints(self, moved_ids=rail_ids)
            self.queue_draw()
            return

        # Handle polyline endpoint editing
        if getattr(
                self,
                "editing_polyline",
                None) and getattr(
                self,
                "editing_polyline_handle",
                None):
            pixels_per_inch = getattr(self.config, "PIXELS_PER_INCH", 2.0)

            # Calculate new position based on drag offset
            current_device_x = self.drag_start_x + \
                offset_x if hasattr(self, 'drag_start_x') else offset_x
            current_device_y = self.drag_start_y + \
                offset_y if hasattr(self, 'drag_start_y') else offset_y

            # Convert to model coordinates
            new_x, new_y = self.device_to_model(
                current_device_x, current_device_y, pixels_per_inch)

            # Apply snapping if enabled
            if self.snap_manager.snap_enabled:
                walls = [
                    wall for wall_set in self.wall_sets for wall in wall_set]
                polylines = [
                    pl for poly_set in self.polyline_sets for pl in poly_set]
                snapped_pos, snap_type = self.snap_manager.snap_point(
                    new_x, new_y,
                    new_x, new_y,
                    walls, self.rooms,
                    canvas_width=self.get_width(),
                    zoom=self.zoom,
                    polylines=polylines
                )
                if snap_type != "none":
                    new_x, new_y = snapped_pos

            # Update the appropriate endpoint
            if self.editing_polyline_handle == "start":
                self.editing_polyline.start = (new_x, new_y)
            else:
                self.editing_polyline.end = (new_x, new_y)

            self.queue_draw()
            return

        # Handle polygon roof corner vertex dragging
        if getattr(self, "dragging_roof_vertex", None):
            roof_obj, v_idx = self.dragging_roof_vertex
            if getattr(roof_obj, "is_polygon_roof", False) and 0 <= v_idx < len(roof_obj.footprint_points):
                pixels_per_inch = getattr(self.config, "PIXELS_PER_INCH", 2.0)
                cur_dev_x = (self.drag_start_x if hasattr(self, "drag_start_x") else 0.0) + offset_x
                cur_dev_y = (self.drag_start_y if hasattr(self, "drag_start_y") else 0.0) + offset_y
                new_x, new_y = self.device_to_model(cur_dev_x, cur_dev_y, pixels_per_inch)
                if hasattr(self, "_compute_roof_polygon_snap"):
                    (new_x, new_y), _ = self._compute_roof_polygon_snap(new_x, new_y)
                roof_obj.footprint_points[v_idx] = (new_x, new_y)
                if hasattr(self, "recalculate_roof"):
                    self.recalculate_roof(roof_obj, force_auto_geometry=True)
                self.queue_draw()
            return

        # Handle roof line endpoint editing
        if getattr(
                self,
                "editing_roof_line",
                None) and getattr(
                self,
                "editing_roof_line_handle",
                None):
            pixels_per_inch = getattr(self.config, "PIXELS_PER_INCH", 2.0)

            # Calculate new position based on drag offset
            current_device_x = self.drag_start_x + \
                offset_x if hasattr(self, 'drag_start_x') else offset_x
            current_device_y = self.drag_start_y + \
                offset_y if hasattr(self, 'drag_start_y') else offset_y

            # Convert to model coordinates
            new_x, new_y = self.device_to_model(
                current_device_x, current_device_y, pixels_per_inch)

            # Apply snapping if enabled
            if self.snap_manager.snap_enabled:
                walls = [
                    wall for wall_set in self.wall_sets for wall in wall_set]
                polylines = [
                    pl for poly_set in self.polyline_sets for pl in poly_set]
                snapped_pos, snap_type = self.snap_manager.snap_point(
                    new_x, new_y,
                    new_x, new_y,
                    walls, self.rooms,
                    canvas_width=self.get_width(),
                    zoom=self.zoom,
                    polylines=polylines
                )
                if snap_type != "none":
                    new_x, new_y = snapped_pos

            # Update the appropriate endpoint
            if self.editing_roof_line_handle == "start":
                self.editing_roof_line.start = (new_x, new_y)
            else:
                self.editing_roof_line.end = (new_x, new_y)

            self.queue_draw()
            return

        # Handle roof line dragging (moves entire roof line)
        if getattr(self, "dragging_roof_lines", None):
            pixels_per_inch = getattr(self.config, "PIXELS_PER_INCH", 2.0)

            # Calculate current position in model coordinates
            current_device_x = self.drag_start_x + offset_x
            current_device_y = self.drag_start_y + offset_y
            current_model = self.device_to_model(
                current_device_x, current_device_y, pixels_per_inch)

            # Calculate offset in model coordinates
            dx = current_model[0] - self.roof_line_drag_start_model[0]
            dy = current_model[1] - self.roof_line_drag_start_model[1]

            # Update all selected roof lines by moving both endpoints
            for rl_info in self.dragging_roof_lines:
                rl = rl_info["roof_line"]
                orig_start = rl_info["original_start"]
                orig_end = rl_info["original_end"]

                rl.start = (orig_start[0] + dx, orig_start[1] + dy)
                rl.end = (orig_end[0] + dx, orig_end[1] + dy)

            self.queue_draw()
            return

        # Handle wall dragging
        if getattr(self, "dragging_wall", None):
            if not getattr(self, "_wall_drag_moved", True):
                if not self._passed_drag_threshold(offset_x, offset_y):
                    return
                self._wall_drag_moved = True
            pixels_per_inch = getattr(self.config, "PIXELS_PER_INCH", 2.0)
            T = self.zoom * pixels_per_inch

            # Calculate current position in model coordinates
            current_device_x = self.drag_start_x + offset_x
            current_device_y = self.drag_start_y + offset_y
            current_model = self.device_to_model(
                current_device_x, current_device_y, pixels_per_inch)

            # Calculate offset in model coordinates
            dx = current_model[0] - self.wall_drag_start_model[0]
            dy = current_model[1] - self.wall_drag_start_model[1]

            # Update wall positions
            wall = self.dragging_wall
            new_start = (
                self.wall_drag_original_start[0] + dx,
                self.wall_drag_original_start[1] + dy)
            new_end = (
                self.wall_drag_original_end[0] + dx,
                self.wall_drag_original_end[1] + dy)

            # Face-to-face, centerline, and endpoint snapping for whole-wall drag
            self.edit_face_guide = None
            self.snap_pos = None
            self.snap_type = "none"
            self.alignment_candidate = None
            self.raw_current_end = None

            sm = self.snap_manager
            wlen = math.hypot(new_end[0] - new_start[0], new_end[1] - new_start[1])
            if (sm.snap_enabled and wlen > 1e-6 and
                    not getattr(wall, "is_curved", False)):
                excluded = {id(wall)}
                excluded.update(id(w) for w, _ in getattr(
                    self, "wall_drag_connected_start", []))
                excluded.update(id(w) for w, _ in getattr(
                    self, "wall_drag_connected_end", []))
                others = [w for w in self._get_snap_walls()
                          if id(w) not in excluded]
                mid = ((new_start[0] + new_end[0]) / 2.0,
                       (new_start[1] + new_end[1]) / 2.0)
                direction = ((new_end[0] - new_start[0]) / wlen,
                             (new_end[1] - new_start[1]) / wlen)
                snapped_mid, kind = sm.snap_face_flush_for_edit(
                    mid[0], mid[1], mid[0], mid[1], others, wall.width,
                    direction=direction)
                if kind == "face_flush":
                    sx, sy = snapped_mid[0] - mid[0], snapped_mid[1] - mid[1]
                    new_start = (new_start[0] + sx, new_start[1] + sy)
                    new_end = (new_end[0] + sx, new_end[1] + sy)
                    self.edit_face_guide = sm.face_flush_guide
                    self.snap_type = "face_flush"
                    self.snap_pos = ((new_start[0] + new_end[0]) / 2.0,
                                     (new_start[1] + new_end[1]) / 2.0)
                else:
                    # Endpoint-to-point / centerline snapping for the dragged wall
                    points = sm.collect_points_of_interest(others, self.rooms)
                    snap_candidates = []
                    pt_s, type_s = sm.snap_to_points(new_start[0], new_start[1], points, others)
                    if type_s != "none":
                        snap_candidates.append((pt_s, type_s, new_start))
                    else:
                        pt_sc, type_sc = sm.snap_to_wall_centerline(new_start[0], new_start[1], others)
                        if type_sc != "none":
                            snap_candidates.append((pt_sc, type_sc, new_start))

                    pt_e, type_e = sm.snap_to_points(new_end[0], new_end[1], points, others)
                    if type_e != "none":
                        snap_candidates.append((pt_e, type_e, new_end))
                    else:
                        pt_ec, type_ec = sm.snap_to_wall_centerline(new_end[0], new_end[1], others)
                        if type_ec != "none":
                            snap_candidates.append((pt_ec, type_ec, new_end))

                    if snap_candidates:
                        snap_candidates.sort(key=lambda item: (item[0][0] - item[2][0])**2 + (item[0][1] - item[2][1])**2)
                        target_pt, snap_k, orig_pt = snap_candidates[0]
                        sx = target_pt[0] - orig_pt[0]
                        sy = target_pt[1] - orig_pt[1]
                        new_start = (new_start[0] + sx, new_start[1] + sy)
                        new_end = (new_end[0] + sx, new_end[1] + sy)
                        self.snap_type = snap_k
                        self.snap_pos = target_pt
                    else:
                        # Try alignment snapping on the wall midpoint
                        raw_mid = mid
                        self.raw_current_end = raw_mid
                        exclude_pts = [self.wall_drag_original_start, self.wall_drag_original_end]
                        aligned_x, aligned_y, candidate = self._apply_alignment_snapping(
                            raw_mid[0], raw_mid[1], exclude_points=exclude_pts)
                        self.alignment_candidate = candidate
                        if candidate is not None:
                            sx, sy = aligned_x - raw_mid[0], aligned_y - raw_mid[1]
                            new_start = (new_start[0] + sx, new_start[1] + sy)
                            new_end = (new_end[0] + sx, new_end[1] + sy)
                            self.snap_type = "alignment"
                            self.snap_pos = candidate

            wall.start = new_start
            wall.end = new_end

            # Update connected walls at start point
            for wall_obj, endpoint_name in getattr(
                    self, "wall_drag_connected_start", []):
                if endpoint_name == "start":
                    wall_obj.start = new_start
                else:
                    wall_obj.end = new_start

            # Update connected walls at end point
            for wall_obj, endpoint_name in getattr(
                    self, "wall_drag_connected_end", []):
                if endpoint_name == "start":
                    wall_obj.start = new_end
                else:
                    wall_obj.end = new_end

            if getattr(self, "column_constraints", None) or getattr(
                self, "parametric_constraints", None
            ):
                moved_ids = {
                    getattr(w, "identifier", "")
                    for w, _ in (
                        getattr(self, "wall_drag_connected_start", [])
                        + getattr(self, "wall_drag_connected_end", [])
                    )
                    if getattr(w, "identifier", "")
                }
                wid = getattr(wall, "identifier", "")
                if wid:
                    moved_ids.add(wid)
                if moved_ids and getattr(self, "column_constraints", None):
                    from ..geometry.columns import solve_column_constraints
                    solve_column_constraints(self, moved_ids=moved_ids)
                if moved_ids and getattr(self, "parametric_constraints", None):
                    from ..geometry.constraints import solve_parametric_constraints
                    solve_parametric_constraints(self, moved_ids=moved_ids)

            self.queue_draw()
            return

        # Handle door/window dragging
        if getattr(self, "dragging_door_window", None):
            pixels_per_inch = getattr(self.config, "PIXELS_PER_INCH", 2.0)

            # Calculate current device position using stored start pos + offset
            # (delta)
            current_device_x = self.drag_start_x + offset_x
            current_device_y = self.drag_start_y + offset_y

            # Convert to model coords using the helper function
            cursor_x, cursor_y = self.device_to_model(
                current_device_x, current_device_y, pixels_per_inch)

            # Apply the offset stored at drag start to get target position
            target_x = cursor_x + getattr(self, "drag_offset_x", 0)
            target_y = cursor_y + getattr(self, "drag_offset_y", 0)

            item = self.dragging_door_window
            wall, obj, ratio = item["object"]

            # Find nearest wall (could be current or different wall)
            best_wall = None
            best_ratio = 0.0
            best_dist = float('inf')
            snap_threshold = 24.0  # 24 inches for switching to different wall

            # Check all walls (iterate through wall_sets)
            opening_width = getattr(obj, "width", None)
            for i, wall_set in enumerate(self.wall_sets):
                for j, check_wall in enumerate(wall_set):
                    is_current_wall = (check_wall is wall)
                    if not is_current_wall:
                        if hasattr(self, "is_object_on_visible_layer") and not self.is_object_on_visible_layer(check_wall):
                            continue
                        if hasattr(self, "is_object_on_locked_layer") and self.is_object_on_locked_layer(check_wall):
                            continue

                    raw_ratio = 0.5
                    if is_curved_wall(check_wall):
                        raw_ratio, dist, _ = arc_wall_project(check_wall, (target_x, target_y))
                    else:
                        dist = self.distance_point_to_segment(
                            (target_x, target_y), check_wall.start, check_wall.end)

                    # Qualification check: Current wall is always valid, others
                    # must be within threshold
                    is_valid_candidate = is_current_wall or (
                        dist < snap_threshold)

                    if is_valid_candidate and dist < best_dist:
                        best_dist = dist
                        best_wall = check_wall
                        if is_curved_wall(check_wall):
                            best_ratio = clamp_opening_ratio(check_wall, raw_ratio, opening_width)
                        else:
                            wx = check_wall.end[0] - check_wall.start[0]
                            wy = check_wall.end[1] - check_wall.start[1]
                            wall_len_sq = wx * wx + wy * wy
                            if wall_len_sq > 0:
                                dot = (
                                    target_x - check_wall.start[0]) * wx + (target_y - check_wall.start[1]) * wy
                                left_ext = None
                                right_ext = None
                                is_pocket = item["type"] == "door" and getattr(obj, "door_type", "") == "pocket"
                                if is_pocket and opening_width is not None:
                                    from ..geometry.wall_chain import pocket_door_extents
                                    left_ext, right_ext = pocket_door_extents(
                                        float(opening_width), getattr(obj, "swing", "left")
                                    )
                                # Host is chosen by the opening's centre so it can straddle a split.
                                best_wall, best_ratio = resolve_opening_on_chain(
                                    check_wall, dot / wall_len_sq, opening_width,
                                    self._opening_candidate_walls(),
                                    left_ext=left_ext, right_ext=right_ext)
                            else:
                                best_ratio = 0.5

            # Update the object's wall and ratio
            if best_wall:
                # Update the tuple in the list
                if item["type"] == "door":
                    for i, door_tuple in enumerate(self.doors):
                        if door_tuple[1] is obj:
                            new_tuple = (best_wall, obj, best_ratio)
                            self.doors[i] = new_tuple
                            item["object"] = new_tuple
                            # Update selected_items to reference new tuple
                            for sel_item in self.selected_items:
                                if sel_item["type"] == "door" and sel_item["object"][1] is obj:
                                    sel_item["object"] = new_tuple
                            break
                elif item["type"] == "window":
                    for i, window_tuple in enumerate(self.windows):
                        if window_tuple[1] is obj:
                            new_tuple = (best_wall, obj, best_ratio)
                            self.windows[i] = new_tuple
                            item["object"] = new_tuple
                            # Update selected_items to reference new tuple
                            for sel_item in self.selected_items:
                                if sel_item["type"] == "window" and sel_item["object"][1] is obj:
                                    sel_item["object"] = new_tuple
                            break

            oid = getattr(obj, "identifier", "")
            if oid and getattr(self, "column_constraints", None):
                from ..geometry.columns import solve_column_constraints
                solve_column_constraints(self, moved_ids={oid})

            self.queue_draw()
            return



        # Handle Circle Editing (Radius)
        if getattr(self, "editing_circle", None) and getattr(self, "editing_circle_handle", None):
            pixels_per_inch = getattr(self.config, "PIXELS_PER_INCH", 2.0)
            
            current_device_x = self.drag_start_x + offset_x
            current_device_y = self.drag_start_y + offset_y
            
            new_x, new_y = self.device_to_model(current_device_x, current_device_y, pixels_per_inch)
            
            cx, cy = self.editing_circle.center
            new_radius = math.hypot(new_x - cx, new_y - cy)
            
            if new_radius > 0:
                self.editing_circle.radius = new_radius
            
            self.queue_draw()
            return

        # Handle Arc Editing
        if getattr(self, "editing_arc", None) and getattr(self, "editing_arc_handle", None):
            pixels_per_inch = getattr(self.config, "PIXELS_PER_INCH", 2.0)
            
            current_device_x = self.drag_start_x + offset_x
            current_device_y = self.drag_start_y + offset_y
            
            new_x, new_y = self.device_to_model(current_device_x, current_device_y, pixels_per_inch)
            cx, cy = self.editing_arc.center
            
            # Calculate angle and distance
            angle = math.atan2(new_y - cy, new_x - cx)
            dist = math.hypot(new_x - cx, new_y - cy)
            
            if self.editing_arc_handle == "start":
                self.editing_arc.start_angle = angle
                # Update radius too when dragging endpoint
                self.editing_arc.radius = dist
            elif self.editing_arc_handle == "end":
                self.editing_arc.end_angle = angle
                self.editing_arc.radius = dist
            elif self.editing_arc_handle == "mid":
                # When editing radius/mid handle, keep endpoints fixed in space
                # Calculate current endpoint positions
                old_start_x = cx + self.editing_arc.radius * math.cos(self.editing_arc.start_angle)
                old_start_y = cy + self.editing_arc.radius * math.sin(self.editing_arc.start_angle)
                old_end_x = cx + self.editing_arc.radius * math.cos(self.editing_arc.end_angle)
                old_end_y = cy + self.editing_arc.radius * math.sin(self.editing_arc.end_angle)
                
                # Calculate chord geometry
                chord_mid_x = (old_start_x + old_end_x) / 2
                chord_mid_y = (old_start_y + old_end_y) / 2
                half_chord = math.hypot(old_end_x - old_start_x, old_end_y - old_start_y) / 2
                
                # Calculate perpendicular direction to chord
                chord_dx = old_end_x - old_start_x
                chord_dy = old_end_y - old_start_y
                chord_len = math.hypot(chord_dx, chord_dy)
                
                if chord_len > 0 and half_chord > 0:
                    # Perpendicular unit vector
                    perp_x = -chord_dy / chord_len
                    perp_y = chord_dx / chord_len
                    
                    # Project mouse position onto perpendicular line through chord midpoint
                    to_mouse_x = new_x - chord_mid_x
                    to_mouse_y = new_y - chord_mid_y
                    sagitta = perp_x * to_mouse_x + perp_y * to_mouse_y
                    
                    # Ensure minimum sagitta to avoid degenerate arcs (but allow sign change for flipping)
                    # Use a very small minimum to allow very flat arcs
                    min_sagitta = 0.01
                    if abs(sagitta) < min_sagitta:
                        # Keep the direction but enforce minimum distance
                        if sagitta >= 0:
                            sagitta = min_sagitta
                        else:
                            sagitta = -min_sagitta
                    
                    # Correct radius formula: r = (sagitta² + half_chord²) / (2 * |sagitta|)
                    new_radius = (sagitta**2 + half_chord**2) / (2 * abs(sagitta))
                    
                    if new_radius > 0:
                        # Distance from chord midpoint to center
                        # For minor arcs (sagitta < half_chord): center is on opposite side from mid handle
                        # For major arcs (sagitta > half_chord): center is on SAME side as mid handle
                        # center_dist = radius - sagitta (can be negative for major arcs)
                        center_dist = new_radius - abs(sagitta)
                        
                        # Position center based on sagitta direction
                        # When center_dist is negative, the multiplication handles the flip
                        if sagitta > 0:
                            new_cx = chord_mid_x - perp_x * center_dist
                            new_cy = chord_mid_y - perp_y * center_dist
                        else:
                            new_cx = chord_mid_x + perp_x * center_dist
                            new_cy = chord_mid_y + perp_y * center_dist
                        
                        # Update arc
                        self.editing_arc.center = (new_cx, new_cy)
                        self.editing_arc.radius = new_radius
                        
                        # Recalculate angles based on new center
                        new_start_angle = math.atan2(old_start_y - new_cy, old_start_x - new_cx)
                        new_end_angle = math.atan2(old_end_y - new_cy, old_end_x - new_cx)
                        
                        self.editing_arc.start_angle = new_start_angle
                        self.editing_arc.end_angle = new_end_angle
            
            self.queue_draw()
            return

        # Handle Circle Dragging (Move)
        if getattr(self, "dragging_circle", None):
            pixels_per_inch = getattr(self.config, "PIXELS_PER_INCH", 2.0)
            T = self.zoom * pixels_per_inch
            
            dx = offset_x / T
            dy = offset_y / T
            
            ox, oy = self.circle_drag_original_center
            self.dragging_circle.center = (ox + dx, oy + dy)
            self.queue_draw()
            return

        # Handle Arc Dragging (Move)
        if getattr(self, "dragging_arc", None):
            pixels_per_inch = getattr(self.config, "PIXELS_PER_INCH", 2.0)
            T = self.zoom * pixels_per_inch
            
            dx = offset_x / T
            dy = offset_y / T
            
            ox, oy = self.arc_drag_original_center
            self.dragging_arc.center = (ox + dx, oy + dy)
            self.queue_draw()
            return

        if self.tool_mode == "panning":
            if gesture is not None and hasattr(gesture, "set_state"):
                gesture.set_state(Gtk.EventSequenceState.CLAIMED)
            self.offset_x = self.last_offset_x + offset_x
            self.offset_y = self.last_offset_y + offset_y
            self.queue_draw()
        elif self.tool_mode in ("pointer", "design_roof") and self.box_selecting:
            current_x = self.box_select_start[0] + \
                (offset_x / (self.zoom * pixels_per_inch))
            current_y = self.box_select_start[1] + \
                (offset_y / (self.zoom * pixels_per_inch))
            self.box_select_end = (current_x, current_y)
            self.queue_draw()
        elif self.tool_mode == "add_text" and hasattr(self, "drag_start_x"):
            self.drag_active = True  # user is dragging
            # Calculate rect
            current_x = self.drag_start_x + offset_x
            current_y = self.drag_start_y + offset_y

            # Convert to model
            pixels_per_inch = getattr(self.config, "PIXELS_PER_INCH", 2.0)
            start_m_x, start_m_y = self.device_to_model(
                self.drag_start_x, self.drag_start_y, pixels_per_inch)
            curr_m_x, curr_m_y = self.device_to_model(
                current_x, current_y, pixels_per_inch)

            w = abs(curr_m_x - start_m_x)
            h = abs(curr_m_y - start_m_y)
            x = min(start_m_x, curr_m_x)
            y = min(start_m_y, curr_m_y)

            self.current_text_preview = (x, y, w, h)
            self.queue_draw()
