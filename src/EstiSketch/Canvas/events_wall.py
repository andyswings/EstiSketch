import math
from gi.repository import Gtk, GLib
from typing import List, Optional, Tuple
from ..components import Wall
from ..measurement_utils import major_unit_inches
from ..Resources.tool_hints import TOOL_HINTS

from ..Dialogs.length_input_dialog import (
    create_length_input_dialog,
    create_near_foot_confirm_dialog,
)


class CanvasWallMixin:
    wall_curve_point: Optional[Tuple[float, float]]
    def _compute_wall_draw_snap(self, canvas_x: float, canvas_y: float, apply_near_foot_auto: bool = True):
        """Compute the snapped endpoint, snap_type, alignment_candidate, and near_foot_info for wall drawing."""
        last_wall = self.walls[-1] if self.walls else None
        alloc = self.get_allocation() if hasattr(self, "get_allocation") else None
        canvas_width = (alloc.width if alloc and alloc.width else 0) or getattr(self.config, "WINDOW_WIDTH", 1024)
        base_x, base_y = (
            (canvas_x, canvas_y) if not self.drawing_wall else self.current_wall.start
        )
        candidate_points = self._get_candidate_points()
        polylines = [
            pl for poly_set in getattr(self, "polyline_sets", []) for pl in poly_set
        ]
        snap_walls = self._get_snap_walls()

        (snapped_x, snapped_y), snap_type = self.snap_manager.snap_point(
            canvas_x, canvas_y, base_x, base_y, snap_walls, self.rooms,
            current_wall=self.current_wall, last_wall=last_wall,
            in_progress_points=candidate_points, canvas_width=canvas_width,
            zoom=self.zoom, polylines=polylines,
            new_wall_width=self.config.DEFAULT_WALL_WIDTH
        )

        # First click (no active wall segment yet) or curve bulge point:
        if not self.drawing_wall or not self.current_wall or getattr(self, "wall_curve_mode", False):
            candidate = None
            if self.snap_manager.snap_enabled and snap_type not in (
                "endpoint", "wall_corner", "midpoint", "wall_centerline",
                "face_flush", "wall_edge", "tangent", "grid"
            ):
                aligned_x, aligned_y, candidate = self._apply_alignment_snapping(
                    snapped_x, snapped_y
                )
                if candidate is not None:
                    snapped_x, snapped_y = aligned_x, aligned_y
                    if snap_type in ("none", "grid", "distance"):
                        snap_type = "alignment"
            return (snapped_x, snapped_y), snap_type, candidate, None

        # Active wall segment from (base_x, base_y) -> (canvas_x, canvas_y):
        # 1. Exact endpoint, mitered corner, and non-orthogonal polar intersections win.
        if snap_type in ("endpoint", "wall_corner"):
            return (snapped_x, snapped_y), snap_type, None, None

        if snap_type == "polar_intersect":
            guide = getattr(self.snap_manager, "polar_track_guide", None)
            if guide is not None:
                a1_ortho = abs(guide.angle_deg % 90.0) <= 1e-3
                a2_ortho = any((
                    guide.secondary_angle_deg is None,
                    abs((guide.secondary_angle_deg or 0.0) % 90.0) <= 1e-3,
                ))
                base_match_1 = (
                    math.hypot(guide.anchor[0] - base_x, guide.anchor[1] - base_y) <= 1e-3
                )
                sec_anc = guide.secondary_anchor
                base_match_2 = sec_anc is not None and (
                    math.hypot(sec_anc[0] - base_x, sec_anc[1] - base_y) <= 1e-3
                )
                if not (a1_ortho and a2_ortho and (base_match_1 or base_match_2)):
                    return (snapped_x, snapped_y), snap_type, None, None

        if snap_type == "tangent":
            guide = getattr(self.snap_manager, "tangent_guide", None)
            if guide and len(guide) >= 3 and guide[2] == "tangent_continue":
                (qx, qy), _, near_foot_info = self.snap_manager.quantize_wall_length(
                    base_x, base_y, snapped_x, snapped_y, apply_near_foot_auto=apply_near_foot_auto
                )
                return (qx, qy), snap_type, None, near_foot_info
            return (snapped_x, snapped_y), snap_type, None, None

        # 2. Face-flush snap fixes perpendicular offset; quantize distance along the wall.
        if snap_type == "face_flush":
            (qx, qy), _, near_foot_info = self.snap_manager.quantize_wall_length(
                base_x, base_y, snapped_x, snapped_y, apply_near_foot_auto=apply_near_foot_auto
            )
            return (qx, qy), snap_type, None, near_foot_info

        if snap_type == "grid":
            return (snapped_x, snapped_y), "grid", None, None

        # 3. Check horizontal/vertical alignment with current wall start and directional ray.
        if not self.snap_manager.snap_enabled:
            return (canvas_x, canvas_y), "none", None, None

        align_tol = max(
            10.0 / (self.zoom or 1.0),
            float(getattr(self.snap_manager, "snap_threshold", 4.0) or 4.0),
        )

        dir_snap_types = ("angle", "axis", "perpendicular", "polar_track")
        is_horiz = abs(canvas_y - base_y) <= align_tol or (
            snap_type in dir_snap_types and abs(snapped_y - base_y) < 1e-5
        )
        is_vert = abs(canvas_x - base_x) <= align_tol or (
            snap_type in dir_snap_types and abs(snapped_x - base_x) < 1e-5
        )

        # If both horizontal and vertical within tolerance (very close to start), pick dominant axis
        if is_horiz and is_vert:
            if abs(canvas_x - base_x) >= abs(canvas_y - base_y):
                is_vert = False
            else:
                is_horiz = False

        ray_dir: Optional[Tuple[float, float]] = None
        if is_horiz and abs(canvas_x - base_x) > 1e-4:
            ray_dir = (1.0 if canvas_x > base_x else -1.0, 0.0)
        elif is_vert and abs(canvas_y - base_y) > 1e-4:
            ray_dir = (0.0, 1.0 if canvas_y > base_y else -1.0)
        elif math.hypot(canvas_x - base_x, canvas_y - base_y) > 1e-4:
            thresh = float(getattr(self.snap_manager, "snap_threshold", 4.0) or 4.0)
            for cand_pt, cand_type in (
                self.snap_manager.snap_to_angle(canvas_x, canvas_y, base_x, base_y),
                self.snap_manager.snap_to_perpendicular(
                    canvas_x, canvas_y, base_x, base_y, last_wall
                ),
            ):
                if cand_type != "none" and math.hypot(
                    canvas_x - cand_pt[0], canvas_y - cand_pt[1]
                ) <= thresh:
                    dx_r = cand_pt[0] - base_x
                    dy_r = cand_pt[1] - base_y
                    rlen = math.hypot(dx_r, dy_r)
                    if rlen > 1e-6:
                        ray_dir = (dx_r / rlen, dy_r / rlen)
                        break

        if snap_type in ("midpoint", "wall_centerline", "wall_edge"):
            if ray_dir is not None:
                ux, uy = ray_dir
                if snap_type == "midpoint":
                    vx = snapped_x - base_x
                    vy = snapped_y - base_y
                    along = vx * ux + vy * uy
                    perp_dist = abs(vx * (-uy) + vy * ux)
                    if perp_dist <= 1e-3 and along > 1e-4:
                        return (snapped_x, snapped_y), "midpoint", None, None
                t_cursor = (canvas_x - base_x) * ux + (canvas_y - base_y) * uy
                ray_hit = self.snap_manager.snap_ray_to_walls(
                    base_x, base_y, ux, uy, t_cursor, snap_walls
                )
                if ray_hit is not None:
                    return ray_hit[0], ray_hit[1], None, None
                if not is_horiz and not is_vert:
                    proj_x = base_x + max(0.0, t_cursor) * ux
                    proj_y = base_y + max(0.0, t_cursor) * uy
                    (qx, qy), _, near_foot_info = self.snap_manager.quantize_wall_length(
                        base_x, base_y, proj_x, proj_y, apply_near_foot_auto=apply_near_foot_auto
                    )
                    return (qx, qy), "angle", None, near_foot_info
            else:
                return (snapped_x, snapped_y), snap_type, None, None

        other_pts = [
            pt for pt in candidate_points
            if math.hypot(pt[0] - base_x, pt[1] - base_y) > 1e-4
        ]
        for room in self.rooms:
            for pt in room.points:
                if math.hypot(pt[0] - base_x, pt[1] - base_y) > 1e-4:
                    other_pts.append(pt)
        for pl in polylines:
            for pt in (pl.start, pl.end):
                if math.hypot(pt[0] - base_x, pt[1] - base_y) > 1e-4:
                    other_pts.append(pt)

        cand_x_pt = None
        min_dx = align_tol
        for pt in other_pts:
            if abs(pt[0] - base_x) <= 1e-4:
                continue
            d = abs(pt[0] - canvas_x)
            if d < min_dx:
                min_dx = d
                cand_x_pt = pt

        cand_y_pt = None
        min_dy = align_tol
        for pt in other_pts:
            if abs(pt[1] - base_y) <= 1e-4:
                continue
            d = abs(pt[1] - canvas_y)
            if d < min_dy:
                min_dy = d
                cand_y_pt = pt

        if is_horiz:
            if ray_dir is not None:
                ux, uy = ray_dir
                t_cursor = (canvas_x - base_x) * ux + (canvas_y - base_y) * uy
                ray_hit = self.snap_manager.snap_ray_to_walls(
                    base_x, base_y, ux, uy, t_cursor, snap_walls
                )
                if ray_hit is not None:
                    return ray_hit[0], ray_hit[1], None, None
            if cand_x_pt is not None:
                return (cand_x_pt[0], base_y), "alignment", cand_x_pt, None
            (qx, qy), _, near_foot_info = self.snap_manager.quantize_wall_length(
                base_x, base_y, canvas_x, base_y, apply_near_foot_auto=apply_near_foot_auto
            )
            out_type = snap_type if snap_type in ("axis", "perpendicular", "angle") else "axis"
            return (qx, qy), out_type, None, near_foot_info

        if is_vert:
            if ray_dir is not None:
                ux, uy = ray_dir
                t_cursor = (canvas_x - base_x) * ux + (canvas_y - base_y) * uy
                ray_hit = self.snap_manager.snap_ray_to_walls(
                    base_x, base_y, ux, uy, t_cursor, snap_walls
                )
                if ray_hit is not None:
                    return ray_hit[0], ray_hit[1], None, None
            if cand_y_pt is not None:
                return (base_x, cand_y_pt[1]), "alignment", cand_y_pt, None
            (qx, qy), _, near_foot_info = self.snap_manager.quantize_wall_length(
                base_x, base_y, base_x, canvas_y, apply_near_foot_auto=apply_near_foot_auto
            )
            out_type = snap_type if snap_type in ("axis", "perpendicular", "angle") else "axis"
            return (qx, qy), out_type, None, near_foot_info

        # Non-orthogonal (angled) wall: check parallel endpoint alignment first
        if cand_x_pt is not None or cand_y_pt is not None:
            if snap_type in ("angle", "perpendicular", "polar_track"):
                dx = snapped_x - base_x
                dy = snapped_y - base_y
                dlen = math.hypot(dx, dy)
                if dlen > 1e-6:
                    ux, uy = dx / dlen, dy / dlen
                    if cand_x_pt is not None and abs(ux) > 0.2:
                        L = (cand_x_pt[0] - base_x) / ux
                        if L > 0:
                            ix, iy = cand_x_pt[0], base_y + L * uy
                            if abs(iy - canvas_y) <= align_tol:
                                return (ix, iy), "alignment", cand_x_pt, None
                    if cand_y_pt is not None and abs(uy) > 0.2:
                        L = (cand_y_pt[1] - base_y) / uy
                        if L > 0:
                            ix, iy = base_x + L * ux, cand_y_pt[1]
                            if abs(ix - canvas_x) <= align_tol:
                                return (ix, iy), "alignment", cand_y_pt, None
            ax = cand_x_pt[0] if cand_x_pt is not None else canvas_x
            ay = cand_y_pt[1] if cand_y_pt is not None else canvas_y
            ref_pt = cand_x_pt if cand_x_pt is not None else cand_y_pt
            return (ax, ay), "alignment", ref_pt, None

        # 4. Quantize wall length (0.25" increments + near-foot auto-snap/prompt detection)
        (qx, qy), _, near_foot_info = self.snap_manager.quantize_wall_length(
            base_x, base_y, snapped_x, snapped_y, apply_near_foot_auto=apply_near_foot_auto
        )
        return (qx, qy), snap_type, None, near_foot_info

    def _handle_wall_click(self, n_press: int, x: float, y: float) -> None:
        """
        Handle click events for drawing walls on the canvas.

        This method is called when the user clicks while the wall drawing tool is active.
        On a single click, it starts or extends a wall segment, snapping and aligning the endpoint.
        Hold Ctrl after second click to create a curved wall (3-point arc).
        On a double click, it finalizes the wall chain, closes the wall set, and resets the drawing state.
        If not currently drawing, a double click inside a room will auto-create walls along the room's outline.

        Args:
            n_press (int): The number of presses (1 for single click, 2 for double click).
            x (float): The x-coordinate of the click in widget coordinates.
            y (float): The y-coordinate of the click in widget coordinates.

        Returns:
            None
        """
        pixels_per_inch = getattr(self.config, "PIXELS_PER_INCH", 2.0)
        canvas_x, canvas_y = self.device_to_model(x, y, pixels_per_inch)
        raw_point = (canvas_x, canvas_y)

        (snapped_x, snapped_y), self.snap_type, candidate, near_foot_info = (
            self._compute_wall_draw_snap(canvas_x, canvas_y, apply_near_foot_auto=True)
        )
        self.raw_current_end = raw_point
        self.alignment_candidate = candidate
        auto_snapped_msg = None

        if n_press == 1:
            self.auto_dimension_mode = False
            wall_instance = None
            
            # Check if we're in curve mode (waiting for 3rd point)
            if self.wall_curve_mode:
                # Third click: complete the curved wall
                last_wall = self.walls[-1] if self.walls else None
                if last_wall is not None:
                    bulge_point = (snapped_x, snapped_y)
                    
                    # Calculate arc from 3 points: start, end, bulge
                    geom = self.get_circle_from_3_points(
                        last_wall.start, last_wall.end, bulge_point
                    )
                    
                    if geom:
                        (arc_cx, arc_cy), arc_radius = geom
                        # Update the last wall to be curved
                        last_wall.is_curved = True
                        last_wall.arc_center = (arc_cx, arc_cy)
                        last_wall.arc_radius = arc_radius
                    
                # Exit curve mode and continue normal wall drawing
                self.wall_curve_mode = False
                self.wall_curve_point = None
                # Continue from the END of the curved wall, not the bulge point
                if last_wall is not None and self.current_wall is not None:
                    self.current_wall.start = last_wall.end
                self._emit_tool_state_changed()
                self.queue_draw()
                
            elif not self.drawing_wall:
                # First click: start wall and clear pre-click hover hints
                self.drawing_wall = True
                self.wall_hover_measurements = None
                self.current_wall = self.Wall(
                    (snapped_x, snapped_y), (snapped_x, snapped_y),
                    self.config.DEFAULT_WALL_WIDTH, self.config.DEFAULT_WALL_HEIGHT,
                    identifier=self.generate_identifier("wall", self.existing_ids),
                    layer_id=self.active_layer_id
                )
                self._emit_tool_state_changed()
            else:
                # Second (or subsequent) click: create wall segment
                wall_instance = self.Wall(
                    self.current_wall.start,
                    (snapped_x, snapped_y),
                    self.config.DEFAULT_WALL_WIDTH,
                    self.config.DEFAULT_WALL_HEIGHT,
                    identifier=self.generate_identifier(
                        "wall",
                        self.existing_ids),
                    layer_id=self.active_layer_id)
                    
                self.existing_ids.append(wall_instance.identifier)
                self.walls.append(wall_instance)

                # Update angle
                dx = wall_instance.end[0] - wall_instance.start[0]
                dy = wall_instance.end[1] - wall_instance.start[1]
                self.last_wall_angle = math.atan2(dy, dx)

                self.current_wall.start = (snapped_x, snapped_y)
                self.current_wall.end = (snapped_x, snapped_y)
                if near_foot_info is not None:
                    target_ft = near_foot_info["nearest_foot"]
                    if near_foot_info.get("auto_applied"):
                        target_str = self.converter.format_measurement(target_ft, use_fraction=False)
                        auto_snapped_msg = f"Auto-snapped wall length to {target_str} — {TOOL_HINTS['draw_walls_active']}"
                    elif getattr(self.config, "WALL_NEAR_FOOT_BEHAVIOR", "auto") == "prompt":
                        self._prompt_near_foot_wall_fix(wall_instance, target_ft)
                self._emit_tool_state_changed()
                self.queue_draw()

        elif n_press == 2:
            if self.drawing_wall:
                # The first click of the double-click already committed the final
                # segment (if non-zero); finalize cleanly without appending the
                # transient ``current_wall`` preview.
                self.finish_wall_chain()
            else:
                # Double-click when NOT drawing walls: create walls from room
                test_point = (snapped_x, snapped_y)
                wall_created = False
                for room in self.rooms:
                    if len(room.points) < 3:
                        continue
                    if self._point_in_polygon(test_point, room.points):
                        pts = room.points if room.points[0] == room.points[-1] else room.points + [
                            room.points[0]]
                        new_wall_set = []
                        for i in range(len(pts) - 1):
                            wall_id = self.generate_identifier(
                                "wall", self.existing_ids)
                            new_wall = self.Wall(pts[i], pts[i + 1],
                                                 width=self.config.DEFAULT_WALL_WIDTH,
                                                 height=self.config.DEFAULT_WALL_HEIGHT,
                                                 identifier=wall_id,
                                                 layer_id=self.active_layer_id)
                            self.existing_ids.append(wall_id)
                            new_wall_set.append(new_wall)
                        self.wall_sets.append(new_wall_set)
                        wall_created = True
                        break

                if wall_created:
                    # Reset wall drawing state after creating walls from room
                    self.drawing_wall = False
                    self.current_wall = None
                    self.walls = []
                    self.snap_type = "none"
                    self.alignment_candidate = None
                    self.raw_current_end = None
                    self.save_state()
                    self.emit('content-changed')
                    self._emit_tool_state_changed()
                    
                    self.update_hint(TOOL_HINTS["draw_walls"])
                else:
                    self.snap_type = "none"
        
        # Update hints based on state
        if auto_snapped_msg:
             self.update_hint(auto_snapped_msg)
        elif self.drawing_wall:
             self.update_hint(TOOL_HINTS["draw_walls_active"])
        elif self.tool_mode == "draw_walls":
             self.update_hint(TOOL_HINTS["draw_walls"])

        self.queue_draw()

    def adjust_wall_to_length(self, wall: Wall, target_length: float) -> bool:
        """Adjust ``wall.end`` along the wall's current direction so its length equals ``target_length``.

        Also updates any connected wall endpoints (including ``self.current_wall.start`` if
        currently drawing a wall chain) so connected walls stay joined.
        """
        if wall is None or target_length <= 0:
            return False
        sx, sy = wall.start
        old_ex, old_ey = wall.end
        dx = old_ex - sx
        dy = old_ey - sy
        cur_len = math.hypot(dx, dy)
        if cur_len <= 1e-6:
            return False
        angle = math.atan2(dy, dx)
        new_end = (
            sx + target_length * math.cos(angle),
            sy + target_length * math.sin(angle),
        )
        tol = getattr(self.config, "JOINT_SNAP_TOLERANCE", 0.25)

        # Only move walls in the same wall set so separated walls stay detached.
        owner_set = (
            self._wall_set_containing(wall)
            if hasattr(self, "_wall_set_containing")
            else [wall]
        )
        for w in owner_set:
            if w is wall:
                continue
            if self._points_close(w.start, (old_ex, old_ey), tol):
                w.start = new_end
            if self._points_close(w.end, (old_ex, old_ey), tol):
                w.end = new_end

        wall.end = new_end

        if getattr(self, "drawing_wall", False) and getattr(self, "current_wall", None):
            if self._points_close(self.current_wall.start, (old_ex, old_ey), tol):
                if self._points_close(self.current_wall.end, self.current_wall.start, tol):
                    self.current_wall.end = new_end
                self.current_wall.start = new_end

        self.emit("content-changed")
        self.queue_draw()
        return True

    def _prompt_near_foot_wall_fix(self, wall: Wall, nearest_foot: float) -> None:
        """Prompt the user to snap a wall whose length is very close to ``nearest_foot``."""
        if wall is None:
            return
        cur_len = math.hypot(wall.end[0] - wall.start[0], wall.end[1] - wall.start[1])
        if abs(cur_len - nearest_foot) <= 1e-4:
            return
        drawn_str = self.converter.format_measurement(cur_len, use_fraction=False)
        target_str = self.converter.format_measurement(nearest_foot, use_fraction=False)
        self.last_near_foot_prompt = (wall, nearest_foot)

        root = self.get_root() if hasattr(self, "get_root") else None
        dialog = create_near_foot_confirm_dialog(root, drawn_str=drawn_str, target_str=target_str)

        def _on_response(dlg, response_id):
            if response_id == Gtk.ResponseType.OK:
                self.adjust_wall_to_length(wall, nearest_foot)
                if not getattr(self, "drawing_wall", False):
                    self.save_state()
                self.update_hint(f"Snapped wall length to {target_str}")
            dlg.destroy()

        dialog.connect("response", _on_response)
        dialog.present()

    def snap_selected_walls_to_nearest_foot(self, popover=None) -> int:
        """Snap selected walls to their nearest whole major unit (1 ft imperial / 1 m metric)."""
        count = 0
        major_step = major_unit_inches()
        for item in getattr(self, "selected_items", []):
            if item.get("type") == "wall":
                w = item.get("object")
                if w is None or self.is_object_on_locked_layer(w):
                    continue
                cur_len = math.hypot(w.end[0] - w.start[0], w.end[1] - w.start[1])
                nearest_foot = max(major_step, round(cur_len / major_step) * major_step)
                if abs(cur_len - nearest_foot) > 1e-4:
                    if self.adjust_wall_to_length(w, nearest_foot):
                        count += 1
        if count > 0:
            self.save_state()
        if popover is not None:
            try:
                popover.popdown()
            except Exception:
                pass
        return count

    def _emit_tool_state_changed(self) -> None:
        """Emit ``tool-state-changed`` when the host canvas exposes GObject signals."""
        emit_fn = getattr(self, "emit", None)
        if callable(emit_fn):
            emit_fn("tool-state-changed")

    def finish_wall_chain(self) -> bool:
        """Finalize committed wall segments and discard the unfinalized preview segment.

        Returns:
            True if an active wall-drawing session was finalized, False otherwise.
        """
        if self.tool_mode != "draw_walls" or not getattr(self, "drawing_wall", False):
            return False
        valid_walls = [
            w for w in self.walls
            if math.hypot(w.end[0] - w.start[0], w.end[1] - w.start[1]) > 1e-4
        ]
        had_walls = bool(valid_walls)
        if had_walls:
            self.wall_sets.append(valid_walls)
        self.walls = []
        self.current_wall = None
        self.drawing_wall = False
        self.wall_curve_mode = False
        self.wall_curve_point = None
        self.auto_dimension_mode = False
        self.snap_type = "none"
        self.alignment_candidate = None
        self.raw_current_end = None
        sm = getattr(self, "snap_manager", None)
        if sm is not None and hasattr(sm, "clear_tracking"):
            sm.clear_tracking()
        inline = getattr(self, "inline_measure", None)
        if inline is not None and hasattr(inline, "clear"):
            inline.clear()
        self.update_hint(TOOL_HINTS["draw_walls"])
        if had_walls:
            self.save_state()
        emit_fn = getattr(self, "emit", None)
        if callable(emit_fn):
            if had_walls:
                emit_fn("content-changed")
            emit_fn("tool-state-changed")
        self.queue_draw()
        return True

    def toggle_wall_curve_mode(self):
        """Toggle curved wall mode on/off. Call after placing second wall point."""
        if self.tool_mode != "draw_walls" or not self.drawing_wall:
            return
        
        # Only allow entering curve mode if we just placed a wall segment
        if not self.walls or len(self.walls) == 0:
            return
            
        if not self.wall_curve_mode:
            # Enter curve mode - waiting for 3rd point (bulge)
            self.wall_curve_mode = True
            self.update_hint("Click to set arc bulge point for curved wall (Shift+C to cancel)")
        else:
            # Exit curve mode - wall stays straight
            self.wall_curve_mode = False
            self.wall_curve_point = None
            self.update_hint(TOOL_HINTS["draw_walls_active"])
        self._emit_tool_state_changed()
        self.queue_draw()

    def enter_wall_length(self):
        """Open a dialog to enter precise wall length."""
        if self.tool_mode != "draw_walls" or not self.drawing_wall or not self.current_wall:
            return

        dialog = create_length_input_dialog(self.get_root())
        dialog.connect("response", self.on_length_input_response)
        dialog.present()
        self.update_hint("Enter exact length for wall segment")

    def on_length_input_response(self, dialog, response_id):
        if response_id == Gtk.ResponseType.OK:
            text = dialog.get_length()
            try:
                length = self.converter.parse_measurement(text)
                self.apply_wall_length(length)

                self.auto_dimension_mode = True
                GLib.idle_add(self.enter_wall_length)

            except ValueError:
                print("Invalid length entered")
        else:
            self.auto_dimension_mode = False

        dialog.destroy()
        
        if self.drawing_wall:
            self.update_hint(TOOL_HINTS["draw_walls_active"])
        elif self.tool_mode == "draw_walls":
            self.update_hint(TOOL_HINTS["draw_walls"])

    def apply_wall_length(self, length):
        if not self.current_wall:
            return

        start_x, start_y = self.current_wall.start

        # Determine angle
        if self.auto_dimension_mode and self.last_wall_angle is not None:
            angle = self.last_wall_angle + (math.pi / 2)
        else:
            cur_dx = self.current_wall.end[0] - start_x
            cur_dy = self.current_wall.end[1] - start_y
            if math.hypot(cur_dx, cur_dy) > 1e-4:
                angle = math.atan2(cur_dy, cur_dx)
            elif hasattr(self, "mouse_x") and hasattr(self, "mouse_y"):
                pixels_per_inch = getattr(self.config, "PIXELS_PER_INCH", 2.0)
                mx, my = self.device_to_model(
                    self.mouse_x, self.mouse_y, pixels_per_inch)
                dx = mx - start_x
                dy = my - start_y
                angle = 0.0 if (dx == 0 and dy == 0) else math.atan2(dy, dx)
            else:
                angle = 0.0

        end_x = start_x + length * math.cos(angle)
        end_y = start_y + length * math.sin(angle)

        # Snap near-closed endpoints onto existing wall endpoints to prevent float drift gaps.
        close_tol = 0.5
        best_dist = close_tol
        active_lvl = ""
        if hasattr(self, "get_layer_by_id"):
            act_layer = self.get_layer_by_id(self.active_layer_id)
            active_lvl = getattr(act_layer, "level_id", "") if act_layer is not None else ""
        candidate_walls = list(getattr(self, "walls", []))
        for ws in getattr(self, "wall_sets", []):
            for w in ws:
                w_lid = getattr(w, "layer_id", "")
                if w_lid == self.active_layer_id:
                    candidate_walls.append(w)
                elif active_lvl and hasattr(self, "get_layer_by_id"):
                    wl = self.get_layer_by_id(w_lid)
                    if wl is not None and getattr(wl, "level_id", "") == active_lvl:
                        candidate_walls.append(w)
        for cw in candidate_walls:
            for pt in (cw.start, cw.end):
                if math.hypot(pt[0] - start_x, pt[1] - start_y) <= 1e-4:
                    continue
                d = math.hypot(pt[0] - end_x, pt[1] - end_y)
                if d <= best_dist:
                    best_dist = d
                    end_x, end_y = pt[0], pt[1]

        # Create the wall segment
        wall_instance = self.Wall(
            (start_x, start_y), (end_x, end_y),
            self.config.DEFAULT_WALL_WIDTH, self.config.DEFAULT_WALL_HEIGHT,
            identifier=self.generate_identifier("wall", self.existing_ids),
            layer_id=self.active_layer_id
        )

        self.existing_ids.append(wall_instance.identifier)
        self.walls.append(wall_instance)

        # Update state for next segment
        self.current_wall.start = (end_x, end_y)
        self.current_wall.end = (end_x, end_y)
        self.last_wall_angle = angle
        self.emit('content-changed')
        self.queue_draw()

    def _group_walls_into_sets(self, walls: List[Wall]) -> List[List[Wall]]:
        """
        Group a list of walls into connected sets (chains).
        """
        sets = []
        remaining = walls.copy()

        while remaining:
            # Start a new component
            component_walls = [remaining.pop(0)]

            changed = True
            while changed:
                changed = False
                tol = (
                    getattr(
                        self.config,
                        "WALL_JOIN_TOLERANCE",
                        5.0)) / self.zoom

                # Check neighbors for head
                head_pt = component_walls[0].start
                for w in remaining:
                    if self._points_close(w.start, head_pt, tol):
                        w.start, w.end = w.end, w.start
                        w.end = head_pt  # Snap to exact point
                        component_walls.insert(0, w)
                        remaining.remove(w)
                        changed = True
                        break
                    elif self._points_close(w.end, head_pt, tol):
                        w.end = head_pt  # Snap to exact point
                        component_walls.insert(0, w)
                        remaining.remove(w)
                        changed = True
                        break

                if changed:
                    continue

                # Check neighbors for tail
                tail_pt = component_walls[-1].end
                for w in remaining:
                    if self._points_close(w.start, tail_pt, tol):
                        w.start = tail_pt  # Snap to exact point
                        component_walls.append(w)
                        remaining.remove(w)
                        changed = True
                        break
                    elif self._points_close(w.end, tail_pt, tol):
                        w.start, w.end = w.end, w.start
                        w.start = tail_pt  # Snap to exact point
                        component_walls.append(w)
                        remaining.remove(w)
                        changed = True
                        break


            # Check if the component forms a loop and snap the closure
            head_pt = component_walls[0].start
            tail_pt = component_walls[-1].end
            tol = (getattr(self.config, "WALL_JOIN_TOLERANCE", 5.0)) / self.zoom
            
            if len(component_walls) > 1 and self._points_close(head_pt, tail_pt, tol):
                 # Snap tail to head
                 component_walls[-1].end = head_pt

            sets.append(component_walls)
        return sets

    def _order_walls_into_chain(self, walls: List[Wall]) -> List[Wall]:
        """
        Helper to greedily order a list of walls into a contiguous chain.
        """
        if not walls:
            return []

        tol = (getattr(self.config, "WALL_JOIN_TOLERANCE", 5.0)) / self.zoom
        remaining = walls.copy()
        joined = [remaining.pop(0)]

        extended = True
        while extended and remaining:
            extended = False
            last_point = joined[-1].end
            for wall in remaining:
                if self._points_close(wall.start, last_point, tol):
                    wall.start = last_point  # Snap
                    joined.append(wall)
                    remaining.remove(wall)
                    extended = True
                    break
                elif self._points_close(wall.end, last_point, tol):
                    wall.start, wall.end = wall.end, wall.start
                    wall.start = last_point  # Snap
                    joined.append(wall)
                    remaining.remove(wall)
                    extended = True
                    break

        extended = True
        while extended and remaining:
            extended = False
            first_point = joined[0].start
            for wall in remaining:
                if self._points_close(wall.end, first_point, tol):
                    wall.end = first_point  # Snap
                    joined.insert(0, wall)
                    remaining.remove(wall)
                    extended = True
                    break
                elif self._points_close(wall.start, first_point, tol):
                    wall.start, wall.end = wall.end, wall.start
                    wall.end = first_point  # Snap
                    joined.insert(0, wall)
                    remaining.remove(wall)
                    extended = True
                    break
                    
        # Check for loop closure
        if len(joined) > 1:
            head_pt = joined[0].start
            tail_pt = joined[-1].end
            if self._points_close(head_pt, tail_pt, tol):
                joined[-1].end = head_pt

        # Any remaining walls are disjoint from the main chain we found.
        # We'll just append them (butt joins likely) to avoid losing data.
        if remaining:
            print(f"Warning: {len(remaining)} walls could not be linked to the main chain.")
            joined.extend(remaining)

        return joined
