import math
from typing import Optional, Tuple
from gi.repository import Gtk
from ..components import Door, Window, Polyline
from ..geometry.annotations import (
    find_radial_target_at,
    find_wall_endpoint_link,
    normalize_dimension_type,
    sync_associative_dimensions,
)
from ..geometry.arc_wall import (
    arc_wall_project,
    clamp_opening_ratio,
    is_curved_wall,
)
from ..geometry.wall_chain import pocket_door_extents, resolve_opening_on_chain
from ..Resources.tool_hints import TOOL_HINTS


class CanvasToolsMixin:
    dimension_offset_preview: Optional[Tuple[float, float]]
    circle_radius_preview: Optional[float]
    def _opening_candidate_walls(self) -> list:
        """Visible, unlocked walls an opening may extend across (for split-wall placement)."""
        walls = []
        for wall_set in self.wall_sets:
            for wall in wall_set:
                if hasattr(self, "is_object_on_visible_layer") and not self.is_object_on_visible_layer(wall):
                    continue
                if hasattr(self, "is_object_on_locked_layer") and self.is_object_on_locked_layer(wall):
                    continue
                walls.append(wall)
        return walls

    def _locate_on_wall(self, x, y, opening_width=None, left_ext=None, right_ext=None):
        """Find the wall nearest to widget point (x, y) and the position ratio on it.

        Shared by door/window placement clicks and the placement ghost so the
        preview always matches what a click would create.

        Args:
            x, y: Pointer position in widget coordinates.
            opening_width: Optional opening width (inches). For straight walls
                the ratio is clamped so the opening stays within the wall.
            left_ext: Optional distance required before opening centre along wall.
            right_ext: Optional distance required after opening centre along wall.

        Returns:
            (wall, ratio) or None if no wall is within tolerance.
        """
        pixels_per_inch = getattr(self.config, "PIXELS_PER_INCH", 2.0)
        canvas_x = (x - self.offset_x) / (self.zoom * pixels_per_inch)
        canvas_y = (y - self.offset_y) / (self.zoom * pixels_per_inch)
        click_pt = (canvas_x, canvas_y)

        tolerance = 10 / (self.zoom * pixels_per_inch)
        best_dist = float('inf')
        selected_wall = None
        selected_ratio = None

        def normalize(a):
            return a % (2 * math.pi)

        for wall_set in self.wall_sets:
            for wall in wall_set:
                if hasattr(self, "is_object_on_visible_layer") and not self.is_object_on_visible_layer(wall):
                    continue
                if hasattr(self, "is_object_on_locked_layer") and self.is_object_on_locked_layer(wall):
                    continue
                curved = is_curved_wall(wall)
                ratio = 0.5
                if curved:
                    ratio, dist, _ = arc_wall_project(wall, click_pt)
                else:
                    dist = self.distance_point_to_segment(
                        click_pt, wall.start, wall.end)

                if not (dist < tolerance and dist < best_dist):
                    continue
                best_dist = dist
                selected_wall = wall
                selected_ratio = None

                if curved:
                    selected_ratio = clamp_opening_ratio(wall, ratio, opening_width)
                else:
                    dx = wall.end[0] - wall.start[0]
                    dy = wall.end[1] - wall.start[1]
                    wall_length = math.hypot(dx, dy)
                    if wall_length > 0:
                        t = ((canvas_x - wall.start[0]) * dx + (canvas_y - wall.start[1]) * dy) / (wall_length ** 2)
                        # Openings may straddle a split: pick the host by the opening's centre.
                        selected_wall, selected_ratio = resolve_opening_on_chain(
                            wall, t, opening_width, self._opening_candidate_walls(),
                            left_ext=left_ext, right_ext=right_ext)
                    else:
                        selected_ratio = 0.5

        if selected_wall is None:
            return None
        return selected_wall, selected_ratio

    def _default_door_dims(self):
        """Return (width, height) of the door the tool would currently place."""
        door_type = getattr(self.config, "DEFAULT_DOOR_TYPE", "single")
        if door_type == "garage":
            type_w = 96.0
        elif door_type in ("double", "double barn swing", "sliding"):
            type_w = 72.0
        else:
            type_w = 36.0
        cfg_w = getattr(self.config, "DEFAULT_DOOR_WIDTH", None)
        cfg_h = getattr(self.config, "DEFAULT_DOOR_HEIGHT", None)
        if cfg_w is not None and float(cfg_w) > 0:
            if (
                door_type not in ("garage", "double", "double barn swing", "sliding")
                or float(cfg_w) != 36.0
            ):
                width = float(cfg_w)
            else:
                width = type_w
        else:
            width = type_w
        height = float(cfg_h) if (cfg_h is not None and float(cfg_h) > 0) else 80.0
        return width, height

    def _default_window_dims(self):
        """Return (width, height) of the window the tool would currently place."""
        cfg_w = getattr(self.config, "DEFAULT_WINDOW_WIDTH", None)
        cfg_h = getattr(self.config, "DEFAULT_WINDOW_HEIGHT", None)
        width = float(cfg_w) if (cfg_w is not None and float(cfg_w) > 0) else 48.0
        height = float(cfg_h) if (cfg_h is not None and float(cfg_h) > 0) else 36.0
        return width, height

    def _build_default_door(self, identifier=""):
        """Build the door the door tool would place (used for click and ghost)."""
        door_type = getattr(self.config, "DEFAULT_DOOR_TYPE", "single")
        width, height = self._default_door_dims()
        orientation = (
            "outswing"
            if door_type in ("barn swing", "double barn swing")
            else "inswing"
        )
        return Door(
            door_type, width, height, "left", orientation,
            identifier=identifier, layer_id=self.active_layer_id)

    def _build_default_window(self, identifier=""):
        """Build the window the window tool would place (used for click and ghost)."""
        window_type = getattr(self.config, "DEFAULT_WINDOW_TYPE", "sliding")
        width, height = self._default_window_dims()
        return Window(
            width, height, window_type,
            identifier=identifier, layer_id=self.active_layer_id)

    def _handle_door_click(self, n_press: int, x: float, y: float) -> None:
        """
        Handle the addition of a door to the nearest wall based on a click event.

        This method is called when the user clicks on the canvas while the door tool is active.
        It converts the click coordinates to model space, finds the nearest wall segment within a
        tolerance, and attaches a new door object to that wall at the appropriate position ratio.
        The door type and identifier are determined from configuration and generated uniquely.
        The new door is added to the canvas and the display is updated.

        Args:
            n_press (int): The number of presses (usually 1 for a single click).
            x (float): The x-coordinate of the click in widget coordinates.
            y (float): The y-coordinate of the click in widget coordinates.

        Returns:
            None
        """
        new_door = self._build_default_door(identifier="")
        left_ext = None
        right_ext = None
        if getattr(new_door, "door_type", "") == "pocket":
            left_ext, right_ext = pocket_door_extents(new_door.width, new_door.swing)
        hit = self._locate_on_wall(
            x, y, opening_width=new_door.width, left_ext=left_ext, right_ext=right_ext
        )
        if hit is None:
            print("No wall was found near the click for door addition.")
            return
        selected_wall, selected_ratio = hit
        door_identifier = self.generate_identifier("door", self.existing_ids)
        new_door.identifier = door_identifier
        self.existing_ids.append(door_identifier)
        self.doors.append((selected_wall, new_door, selected_ratio))
        self.save_state()
        self.emit('content-changed')
        self.queue_draw()

    def _handle_window_click(self, n_press: int, x: float, y: float) -> None:
        """
        Handle the addition of a window to the nearest wall based on a click event.

        This method is called when the user clicks on the canvas while the window tool is active.
        It converts the click coordinates to model space, finds the nearest wall segment within a
        tolerance, and attaches a new window object to that wall at the appropriate position ratio.
        The window type and identifier are determined from configuration and generated uniquely.
        The new window is added to the canvas and the display is updated.

        Args:
            n_press (int): The number of presses (usually 1 for a single click).
            x (float): The x-coordinate of the click in widget coordinates.
            y (float): The y-coordinate of the click in widget coordinates.

        Returns:
            None
        """
        hit = self._locate_on_wall(x, y, opening_width=self._default_window_dims()[0])
        if hit is None:
            print("No wall was found near the click for window addition.")
            return

        selected_wall, selected_ratio = hit
        window_identifier = self.generate_identifier(
            "window", self.existing_ids)
        new_window = self._build_default_window(identifier=window_identifier)
        self.existing_ids.append(window_identifier)
        self.windows.append((selected_wall, new_window, selected_ratio))
        self.save_state()
        self.emit('content-changed')
        self.queue_draw()

    def _handle_polyline_click(self, n_press: int, x: float, y: float) -> None:
        """
        Handle click events for drawing polylines on the canvas.

        This method is called when the user clicks while the polyline drawing tool is active.
        On a single click, it starts or extends a polyline segment, snapping and aligning the endpoint.
        On a double click, it finalizes the polyline chain, closes the polyline set, and resets the drawing state.

        Args:
            n_press (int): The number of presses (1 for single click, 2 for double click).
            x (float): The x-coordinate of the click in widget coordinates.
            y (float): The y-coordinate of the click in widget coordinates.

        Returns:
            None
        """
        # Convert to model coords
        ppi = getattr(self.config, "PIXELS_PER_INCH", 2.0)
        mx, my = self.device_to_model(x, y, ppi)

        # Snap & align (only include previous point as a candidate when one exists;
        # appending the cursor itself causes self-snapping on the first click).
        prev_pt = self.current_polyline_start
        last = prev_pt if prev_pt is not None else (mx, my)
        candidates = self._get_candidate_points() + ([prev_pt] if prev_pt is not None else [])
        polylines = [
            pl for poly_set in getattr(self, "polyline_sets", []) for pl in poly_set
        ]
        (sx, sy), self.snap_type = self.snap_manager.snap_point(
            mx, my,
            last[0], last[1],
            self._get_snap_walls(), self.rooms,
            current_wall=None, last_wall=None,
            in_progress_points=candidates,
            canvas_width=self.get_allocation().width or self.config.WINDOW_WIDTH,
            zoom=self.zoom,
            polylines=polylines
        )
        if self.snap_type not in ("endpoint", "wall_corner", "midpoint", "wall_centerline", "face_flush", "wall_edge", "grid"):
            ax, ay, _ = self._apply_alignment_snapping(sx, sy)
        else:
            ax, ay = sx, sy
        snapped = (ax, ay)
        self.snap_pos = snapped

        if n_press == 1:
            # start or extend - removed save_state here
            if not self.drawing_polyline:
                self.drawing_polyline = True
                self.current_polyline_start = snapped
                self.polylines = []
                self.update_hint(TOOL_HINTS["add_polyline_active"])
                if hasattr(self, "emit"):
                    self.emit("tool-state-changed")
            else:
                polyline_identifier = self.generate_identifier(
                    "polyline", self.existing_ids)
                seg = Polyline(
                    self.current_polyline_start,
                    snapped,
                    identifier=polyline_identifier,
                    layer_id=self.active_layer_id)
                self.existing_ids.append(polyline_identifier)
                default_style = getattr(self.config, "POLYLINE_TYPE", "solid")
                seg_style = default_style if default_style in (
                    "solid", "dashed") else "solid"
                if seg_style == "dashed":
                    seg.style = "dashed"
                else:
                    seg.style = "solid"
                self.polylines.append(seg)
                self.current_polyline_start = snapped
                self.update_hint(TOOL_HINTS["add_polyline_active"])
                self.emit('content-changed')
            self.queue_draw()
            self.current_polyline_preview = None

        elif n_press == 2 and self.drawing_polyline:
            # finalize - only save here when complete
            self.save_state()
            if self.polylines:
                self.polyline_sets.append(self.polylines.copy())
            self.drawing_polyline = False
            self.current_polyline_start = None
            self.polylines = []
            inline = getattr(self, "inline_measure", None)
            if inline is not None and hasattr(inline, "clear"):
                inline.clear()
            self.emit('content-changed')
            self.emit('tool-state-changed')
            self.queue_draw()
            self.current_polyline_preview = None

            # Reset hint
            self.update_hint(TOOL_HINTS["add_polyline"])

    def _handle_text_click(self, n_press: int, x: float, y: float) -> None:
        """
        Handle simple click to create a default text box if no drag occurred.
        """
        # Check if we have a significant drag.
        if hasattr(self, "drag_active") and self.drag_active:
            self.drag_active = False
            return

        # Guard against duplicate if drag_start_x still exists (dirty state)
        if hasattr(self, "drag_start_x"):
            del self.drag_start_x
            return

        pixels_per_inch = getattr(self.config, "PIXELS_PER_INCH", 2.0)
        canvas_x = (x - self.offset_x) / (self.zoom * pixels_per_inch)
        canvas_y = (y - self.offset_y) / (self.zoom * pixels_per_inch)

        # Create default text
        text_id = self.generate_identifier("text", self.existing_ids)
        new_text = self.Text(
            canvas_x,
            canvas_y,
            content="Text",
            width=48.0,
            height=24.0,
            identifier=text_id,
            layer_id=self.active_layer_id)
        self.texts.append(new_text)
        self.existing_ids.append(text_id)

        # Select it
        self.selected_items = [{"type": "text", "object": new_text}]
        self.emit('selection-changed', self.selected_items)
        self.save_state()
        self.emit('content-changed')
        self.queue_draw()

    def _snap_tool_point(
        self,
        canvas_x: float,
        canvas_y: float,
        ref_pt: Optional[Tuple[float, float]] = None,
        *,
        include_alignment: bool = False,
    ) -> Tuple[Tuple[float, float], str]:
        """Snap a drafting/annotation tool point against committed walls, rooms, polylines, and grid."""
        sm = getattr(self, "snap_manager", None)
        if sm is None or not getattr(sm, "snap_enabled", True):
            return (canvas_x, canvas_y), "none"
        rx, ry = ref_pt if ref_pt is not None else (canvas_x, canvas_y)
        candidates = self._get_candidate_points()
        if ref_pt is not None:
            candidates = candidates + [ref_pt]
        polylines = [
            pl for poly_set in getattr(self, "polyline_sets", []) for pl in poly_set
        ]
        alloc = self.get_allocation() if hasattr(self, "get_allocation") else None
        canvas_width = (
            (alloc.width if alloc and alloc.width else 0)
            or getattr(self.config, "WINDOW_WIDTH", 1024)
        )
        (sx, sy), snap_type = sm.snap_point(
            canvas_x,
            canvas_y,
            rx,
            ry,
            self._get_snap_walls(),
            self.rooms,
            current_wall=None,
            last_wall=None,
            in_progress_points=candidates,
            canvas_width=canvas_width,
            zoom=self.zoom,
            polylines=polylines,
        )
        if include_alignment and snap_type not in (
            "endpoint",
            "wall_corner",
            "midpoint",
            "wall_centerline",
            "face_flush",
            "wall_edge",
            "grid",
        ):
            sx, sy, _ = self._apply_alignment_snapping(sx, sy)
        return (sx, sy), str(snap_type or "none")

    def _handle_dimension_click(
            self,
            n_press: int,
            x: float,
            y: float) -> None:
        """
        Handle dimension tool clicks with three-click workflow or auto-dimension on double-click.

        Workflow:
        1. Single click: Set start point
        2. Single click: Set end point
        3. Single click: Set offset and finalize

        Auto-dimension:
        - Double-click on wall: Auto-create dimension for that wall
        """
        pixels_per_inch = getattr(self.config, "PIXELS_PER_INCH", 2.0)
        canvas_x = (x - self.offset_x) / (self.zoom * pixels_per_inch)
        canvas_y = (y - self.offset_y) / (self.zoom * pixels_per_inch)

        # Check for double-click (n_press == 2)
        if n_press == 2:
            self._handle_auto_dimension(canvas_x, canvas_y, pixels_per_inch)
            return

        # Three-click workflow for manual dimensioning
        if not self.drawing_dimension:
            # First click - set start point (snapped to walls/corners/grid)
            snapped_pt, snap_type = self._snap_tool_point(canvas_x, canvas_y)
            self.snap_pos = snapped_pt
            self.snap_type = snap_type
            self.dimension_start = snapped_pt
            self.drawing_dimension = True
            self.dimension_end = None
            self.dimension_offset_preview = None
            print(f"Dimension start set at {self.dimension_start}")
            self.update_hint(TOOL_HINTS["add_dimension_active"])
            self.queue_draw()
        elif self.dimension_end is None:
            # Second click - set end point (snapped with reference to start)
            snapped_pt, snap_type = self._snap_tool_point(
                canvas_x, canvas_y, ref_pt=self.dimension_start
            )
            self.snap_pos = snapped_pt
            self.snap_type = snap_type
            self.dimension_end = snapped_pt
            print(f"Dimension end set at {self.dimension_end}")
            self.queue_draw()
            self.update_hint(TOOL_HINTS.get("add_dimension_offset", TOOL_HINTS["add_dimension_active"]))
        else:
            # Third click - finalize with offset
            self.snap_pos = None
            self.snap_type = "none"
            dim_start = self.dimension_start
            dim_end = self.dimension_end
            if dim_start is None or dim_end is None:
                return
            offset = self._calculate_dimension_offset(
                dim_start,
                dim_end,
                (canvas_x, canvas_y)
            )

            # Create dimension object and auto-link if snapped to a wall
            dim_id = self.generate_identifier("dimension", self.existing_ids)
            wall_link = find_wall_endpoint_link(self, dim_start, dim_end)
            new_dimension = self.Dimension(
                start=dim_start,
                end=dim_end,
                offset=offset,
                identifier=dim_id,
                layer_id=self.active_layer_id,
                dimension_type="linear",
                associative=(wall_link is not None),
                target_type="wall" if wall_link is not None else "",
                target_id=wall_link[0] if wall_link is not None else "",
                target_side=wall_link[1] if wall_link is not None else 0,
            )
            self.dimensions.append(new_dimension)
            self.existing_ids.append(dim_id)

            # Reset state
            self.drawing_dimension = False
            self.dimension_start = None
            self.dimension_end = None
            self.dimension_offset_preview = None

            self.save_state()
            self.emit('content-changed')
            self.queue_draw()

            self.update_hint(TOOL_HINTS["add_dimension"])

    def _handle_auto_dimension(
            self,
            canvas_x: float,
            canvas_y: float,
            pixels_per_inch: float) -> None:
        """
        Auto-create a dimension for a wall near the double-click point.
        """
        # Immediately reset any manual dimension state from the first click
        # (GTK fires single-click before double-click)
        self.drawing_dimension = False
        self.dimension_start = None
        self.dimension_end = None
        self.dimension_offset_preview = None

        click_pt = (canvas_x, canvas_y)
        tolerance = 10 / (self.zoom * pixels_per_inch)

        # Find nearest wall
        best_dist = float('inf')
        selected_wall = None

        for wall_set in self.wall_sets:
            for wall in wall_set:
                dist = self.distance_point_to_segment(
                    click_pt, wall.start, wall.end)
                if dist < tolerance and dist < best_dist:
                    best_dist = dist
                    selected_wall = wall

        if selected_wall is None:
            print("No wall found near double-click for auto-dimensioning")
            return

        edge = self._wall_edge_dimension_points(selected_wall, canvas_x, canvas_y)
        if edge is None:
            return
        edge_start, edge_end, direction = edge

        # Calculate automatic offset for dimension line
        # Use 12 inches as default offset from the edge
        default_offset = 12.0  # TODO: Make this configurable
        
        # Apply direction to offset so dimension extends outward from the edge
        final_offset = default_offset * direction

        # Create associative dimension object linked to the target wall face
        dim_id = self.generate_identifier("dimension", self.existing_ids)
        wall_id = str(getattr(selected_wall, "identifier", "") or "")
        new_dimension = self.Dimension(
            start=edge_start,
            end=edge_end,
            offset=final_offset,
            identifier=dim_id,
            layer_id=self.active_layer_id,
            dimension_type="linear",
            associative=bool(wall_id),
            target_type="wall" if wall_id else "",
            target_id=wall_id,
            target_side=int(direction),
        )
        self.dimensions.append(new_dimension)
        self.existing_ids.append(dim_id)
        self.save_state()
        self.emit('content-changed')
        self.queue_draw()

    def _handle_radial_dimension_click(self, n_press: int, x: float, y: float) -> None:
        """Handle clicks for creating radial (R) or diameter (Ø) dimensions."""
        pixels_per_inch = getattr(self.config, "PIXELS_PER_INCH", 2.0)
        canvas_x = (x - self.offset_x) / (self.zoom * pixels_per_inch)
        canvas_y = (y - self.offset_y) / (self.zoom * pixels_per_inch)
        pt = (canvas_x, canvas_y)
        tolerance = 14.0 / (self.zoom * pixels_per_inch)

        if not getattr(self, "drawing_radial_dimension", False):
            hit = find_radial_target_at(self, pt, tolerance)
            if hit is not None:
                target_type, target_obj, center, radius = hit
                target_id = str(getattr(target_obj, "identifier", "") or "")
                self.drawing_radial_dimension = True
                self.radial_dim_center = center
                self.radial_dim_radius = radius
                self.radial_dim_target = (target_type, target_id) if target_id else None
                self.update_hint(TOOL_HINTS["add_radial_dimension_leader"])
            else:
                snapped_pt, snap_type = self._snap_tool_point(canvas_x, canvas_y)
                self.snap_pos = snapped_pt
                self.snap_type = snap_type
                self.drawing_radial_dimension = True
                self.radial_dim_center = snapped_pt
                self.radial_dim_radius = None
                self.radial_dim_target = None
                self.update_hint(TOOL_HINTS["add_radial_dimension_radius"])
            self.queue_draw()
            return

        center = getattr(self, "radial_dim_center", None)
        if center is None:
            self.drawing_radial_dimension = False
            return

        cx, cy = center
        stored_r = getattr(self, "radial_dim_radius", None)

        if stored_r is None:
            snapped_pt, snap_type = self._snap_tool_point(
                canvas_x, canvas_y, ref_pt=center
            )
            self.snap_pos = snapped_pt
            self.snap_type = snap_type
            dist = math.hypot(snapped_pt[0] - cx, snapped_pt[1] - cy)
            if dist < 1e-3:
                return
            self.radial_dim_radius = dist
            self.update_hint(TOOL_HINTS["add_radial_dimension_leader"])
            self.queue_draw()
            return

        dist = math.hypot(canvas_x - cx, canvas_y - cy)

        radius = float(stored_r)
        theta = math.atan2(canvas_y - cy, canvas_x - cx) if dist > 1e-4 else -math.pi / 4.0
        end_pt = (cx + radius * math.cos(theta), cy + radius * math.sin(theta))
        ext_offset = max(0.0, dist - radius) if dist >= radius else 0.0
        target = getattr(self, "radial_dim_target", None)
        t_type, t_id = target if target else ("", "")
        dim_type = normalize_dimension_type(getattr(self, "radial_dim_mode", "radial"))
        if dim_type not in ("radial", "diameter"):
            dim_type = "radial"

        dim_id = self.generate_identifier("dimension", self.existing_ids)
        new_dimension = self.Dimension(
            start=(cx, cy),
            end=end_pt,
            offset=ext_offset,
            identifier=dim_id,
            layer_id=self.active_layer_id,
            dimension_type=dim_type,
            associative=bool(t_id),
            target_type=t_type,
            target_id=t_id,
            radius=radius,
        )
        self.dimensions.append(new_dimension)
        self.existing_ids.append(dim_id)
        self.drawing_radial_dimension = False
        self.radial_dim_center = None
        self.radial_dim_radius = None
        self.radial_dim_target = None
        self.save_state()
        self.emit("content-changed")
        self.queue_draw()
        self.update_hint(TOOL_HINTS["add_radial_dimension"])

    def set_radial_dim_mode(self, mode: str) -> None:
        """Set radial dimension placement mode to ``'radial'`` or ``'diameter'``."""
        norm = normalize_dimension_type(mode)
        if norm not in ("radial", "diameter"):
            return
        self.radial_dim_mode = norm
        if self.tool_mode != "add_radial_dimension":
            self.set_tool_mode("add_radial_dimension")
        elif hasattr(self, "emit"):
            self.emit("tool-state-changed")
        self.queue_draw()

    def toggle_dimension_associative(self, dim_items: list | None = None) -> None:
        """Toggle ``associative`` auto-update on selected unlocked dimensions."""
        items = dim_items if dim_items is not None else [
            it for it in getattr(self, "selected_items", []) if it.get("type") == "dimension"
        ]
        dims = [
            it["object"] for it in items
            if not self.is_object_on_locked_layer(it["object"])
        ]
        if not dims:
            return
        enable = not all(bool(getattr(d, "associative", False)) for d in dims)
        for dim in dims:
            dim.associative = enable
            if enable and not getattr(dim, "target_id", ""):
                if normalize_dimension_type(getattr(dim, "dimension_type", "linear")) == "linear":
                    link = find_wall_endpoint_link(self, dim.start, dim.end)
                    if link is not None:
                        dim.target_type = "wall"
                        dim.target_id = link[0]
                        dim.target_side = link[1]
        sync_associative_dimensions(self)
        self.save_state()
        self.emit("content-changed")
        self.queue_draw()

    def toggle_dimension_radial_diameter(self, dim_items: list | None = None) -> None:
        """Flip selected unlocked radial dimensions to diameter and vice versa."""
        items = dim_items if dim_items is not None else [
            it for it in getattr(self, "selected_items", []) if it.get("type") == "dimension"
        ]
        changed = False
        for it in items:
            dim = it["object"]
            if self.is_object_on_locked_layer(dim):
                continue
            cur = normalize_dimension_type(getattr(dim, "dimension_type", "linear"))
            if cur == "radial":
                dim.dimension_type = "diameter"
                changed = True
            elif cur == "diameter":
                dim.dimension_type = "radial"
                changed = True
        if changed:
            self.save_state()
            self.emit("content-changed")
            self.queue_draw()

    def apply_text_style_to_selection(self, style_id: str) -> bool:
        """Set active text style and apply it to any selected unlocked ``Text`` objects."""
        from ..geometry.text_styles import apply_text_style, get_text_style

        preset = get_text_style(style_id)
        if preset is None:
            return False
        self.active_text_style_id = preset.style_id
        selected_texts = [
            it["object"]
            for it in getattr(self, "selected_items", [])
            if it.get("type") == "text" and not self.is_object_on_locked_layer(it["object"])
        ]
        if selected_texts:
            for text_obj in selected_texts:
                apply_text_style(text_obj, preset)
            self.save_state()
            self.emit("content-changed")
            self.queue_draw()
        if hasattr(self, "emit"):
            self.emit("tool-state-changed")
        return True



    def _wall_edge_dimension_points(self, wall, canvas_x: float, canvas_y: float):
        """Return (edge_start, edge_end, direction) for the wall face nearest the point.

        Corner points account for miter joins. Returns None for zero-length walls.
        """
        start = wall.start
        end = wall.end
        dx = end[0] - start[0]
        dy = end[1] - start[1]
        length = math.hypot(dx, dy)
        if length == 0:
            return None

        ux = dx / length
        uy = dy / length
        px = -uy
        py = ux

        # Cross product determines which side of the wall the point is on
        cross = ux * (canvas_y - start[1]) - uy * (canvas_x - start[0])
        direction = 1.0 if cross >= 0 else -1.0

        half_width = wall.width / 2.0
        edge_offset_vector = (px * half_width * direction, py * half_width * direction)
        edge_start_simple = (start[0] + edge_offset_vector[0], start[1] + edge_offset_vector[1])
        edge_end_simple = (end[0] + edge_offset_vector[0], end[1] + edge_offset_vector[1])

        edge_start = self._get_corner_point_for_dimension(
            wall, start, edge_start_simple, edge_offset_vector)
        edge_end = self._get_corner_point_for_dimension(
            wall, end, edge_end_simple, edge_offset_vector)
        return edge_start, edge_end, direction

    def _auto_dimension_chain_at(self, canvas_x: float, canvas_y: float, pixels_per_inch: float) -> bool:
        """Create a two-point dimension chain for the wall or room edge under the point.

        Returns True if a chain was created.
        """
        tolerance = 10 / (self.zoom * pixels_per_inch)
        pts = None
        offset = 12.0

        best = float('inf')
        selected_wall = None
        for wall_set in self.wall_sets:
            for wall in wall_set:
                d = self.distance_point_to_segment((canvas_x, canvas_y), wall.start, wall.end)
                if d < tolerance and d < best:
                    best, selected_wall = d, wall
        if selected_wall is not None:
            edge = self._wall_edge_dimension_points(selected_wall, canvas_x, canvas_y)
            if edge is not None:
                pts = [edge[0], edge[1]]
                offset = 12.0 * edge[2]

        if pts is None:
            best = float('inf')
            for room in self.rooms:
                rpts = getattr(room, "points", [])
                n = len(rpts)
                for i in range(n):
                    a, b = rpts[i], rpts[(i + 1) % n]
                    d = self.distance_point_to_segment((canvas_x, canvas_y), a, b)
                    if d < tolerance and d < best:
                        best = d
                        pts = [tuple(a), tuple(b)]
                        offset = self._calculate_dimension_offset(a, b, (canvas_x, canvas_y))
                        offset = 12.0 if offset >= 0 else -12.0
        if pts is None:
            return False

        chain_id = self.generate_identifier("dim_chain", self.existing_ids)
        new_chain = self.DimensionChain(
            points=pts, offset=offset, identifier=chain_id,
            layer_id=self.active_layer_id, summary_dimension=False,
            arrow_style="architectural_tick", line_style="solid", text_size=12.0)
        self.dimension_chains.append(new_chain)
        self.existing_ids.append(chain_id)
        self.selected_items = [{"type": "dimension_chain", "object": new_chain}]
        self.save_state()
        self.emit('content-changed')
        self.emit('selection-changed', self.selected_items)
        return True

    def _drag_chain_handle(self, chain, handle_type: str, handle_idx: int,
                           new_x: float, new_y: float) -> None:
        """Move a dimension-chain handle to (new_x, new_y), with snapping.

        - "offset": sets the perpendicular offset of the dimension line (unsnapped).
        - "point": snaps to nearby features/other chain points. Intermediate points
          (index >= 2) then slide only along the baseline; the first two points
          move freely but a drag that would collapse the baseline is ignored.
        """
        pts = chain.points
        if handle_type == "offset":
            if len(pts) >= 2:
                chain.offset = self._calculate_dimension_offset(pts[0], pts[1], (new_x, new_y))
            return
        if handle_type != "point" or not (0 <= handle_idx < len(pts)):
            return

        old_pt = pts[handle_idx]
        others = [p for i, p in enumerate(pts) if i != handle_idx]
        candidates = self._get_candidate_points() + others
        polylines = [
            pl for poly_set in getattr(self, "polyline_sets", []) for pl in poly_set
        ]
        (sx, sy), _ = self.snap_manager.snap_point(
            new_x, new_y, old_pt[0], old_pt[1],
            self._get_snap_walls(), self.rooms,
            current_wall=None, last_wall=None,
            in_progress_points=candidates,
            canvas_width=self.get_allocation().width or self.config.WINDOW_WIDTH,
            zoom=self.zoom,
            polylines=polylines)

        seg = self._chain_segments(chain) if handle_idx >= 2 else None
        if seg is not None:
            (ux, uy), _ = seg
            d = (sx - old_pt[0]) * ux + (sy - old_pt[1]) * uy
            pts[handle_idx] = (old_pt[0] + d * ux, old_pt[1] + d * uy)
            return

        # Baseline points: refuse to collapse the baseline (would lose its direction)
        other_base = pts[1 - handle_idx] if handle_idx in (0, 1) and len(pts) >= 2 else None
        if other_base is not None and math.hypot(sx - other_base[0], sy - other_base[1]) < 0.5:
            return
        pts[handle_idx] = (sx, sy)

    def _chain_hover_point(self, canvas_x: float, canvas_y: float):
        """Return the point the next chain click would add, or None.

        Mirrors the click logic: a snapped cursor (or one close to the baseline)
        adds a point; an unsnapped cursor away from the baseline sets the offset.
        """
        pts = getattr(self, "dimension_chain_points", [])
        if not pts:
            return None
        pixels_per_inch = getattr(self.config, "PIXELS_PER_INCH", 2.0)
        last = pts[-1]
        candidates = self._get_candidate_points() + [last]
        polylines = [
            pl for poly_set in getattr(self, "polyline_sets", []) for pl in poly_set
        ]
        (sx, sy), snap_type = self.snap_manager.snap_point(
            canvas_x, canvas_y, last[0], last[1],
            self._get_snap_walls(), self.rooms,
            current_wall=None, last_wall=None,
            in_progress_points=candidates,
            canvas_width=self.get_allocation().width or self.config.WINDOW_WIDTH,
            zoom=self.zoom,
            polylines=polylines)
        if snap_type not in self.CHAIN_FEATURE_SNAPS and snap_type != "grid":
            ax, ay, _ = self._apply_alignment_snapping(sx, sy)
        else:
            ax, ay = sx, sy
        if len(pts) == 1:
            self.snap_pos = (ax, ay)
            self.snap_type = snap_type
            return (ax, ay)
        p0, p1 = pts[0], pts[1]
        blen = math.hypot(p1[0] - p0[0], p1[1] - p0[1])
        if blen < 1e-4:
            self.snap_pos = None
            self.snap_type = "none"
            return None
        ux, uy = (p1[0] - p0[0]) / blen, (p1[1] - p0[1]) / blen
        d_perp = (canvas_x - p0[0]) * -uy + (canvas_y - p0[1]) * ux
        snapped = snap_type in self.CHAIN_FEATURE_SNAPS
        if abs(d_perp) >= 6.0 and not snapped:
            self.snap_pos = None
            self.snap_type = "none"
            return None
        self.snap_pos = (ax, ay)
        self.snap_type = snap_type
        return (ax, ay)

    def _chain_segments(self, chain):
        """Return (u, sorted_points) where sorted_points = [(t, index, pt)] along the baseline."""
        pts = chain.points
        if len(pts) < 2:
            return None
        p0, p1 = pts[0], pts[1]
        blen = math.hypot(p1[0] - p0[0], p1[1] - p0[1])
        if blen < 1e-4:
            return None
        ux, uy = (p1[0] - p0[0]) / blen, (p1[1] - p0[1]) / blen
        items = [((p[0] - p0[0]) * ux + (p[1] - p0[1]) * uy, i, p) for i, p in enumerate(pts)]
        items.sort(key=lambda it: it[0])
        return (ux, uy), items

    def _try_edit_chain_segment(self, x: float, y: float) -> bool:
        """On double-click of a chain's dimension line, prompt for that segment's length.

        Points beyond the edited segment slide along the baseline. Returns True if
        a segment was hit.
        """
        from ..Dialogs.length_input_dialog import LengthInputDialog
        pixels_per_inch = getattr(self.config, "PIXELS_PER_INCH", 2.0)
        for chain in getattr(self, "dimension_chains", []):
            if self.is_object_on_locked_layer(chain) or not self.is_object_on_visible_layer(chain):
                continue
            if hasattr(self, "is_object_in_group") and self.is_object_in_group(chain):
                continue
            seg = self._chain_segments(chain)
            if seg is None:
                continue
            (ux, uy), items = seg
            px, py = -uy, ux
            p0 = chain.points[0]
            for k in range(len(items) - 1):
                ta, tb = items[k][0], items[k + 1][0]
                if tb - ta < 0.05:
                    continue
                a = self.model_to_device(p0[0] + ta * ux + chain.offset * px,
                                         p0[1] + ta * uy + chain.offset * py, pixels_per_inch)
                b = self.model_to_device(p0[0] + tb * ux + chain.offset * px,
                                         p0[1] + tb * uy + chain.offset * py, pixels_per_inch)
                if self.distance_point_to_segment((x, y), a, b) >= 12:
                    continue
                dialog = LengthInputDialog(self.get_root(), title="Edit Segment Length")
                dialog.entry.set_text(self.converter.format_measurement(tb - ta, use_fraction=False))

                def on_response(d, response, chain=chain, k=k, ux=ux, uy=uy, cur=tb - ta):
                    if response == Gtk.ResponseType.OK:
                        try:
                            new_len = self.converter.parse_measurement(d.get_length())
                        except ValueError:
                            new_len = None
                        if new_len and new_len > 0.05:
                            self._set_chain_segment_length(chain, k, new_len)
                    d.destroy()

                dialog.connect("response", on_response)
                dialog.present()
                return True
        return False

    def _set_chain_segment_length(self, chain, seg_index: int, new_len: float) -> None:
        """Set the length of the seg_index-th segment, sliding all later points along the baseline."""
        seg = self._chain_segments(chain)
        if seg is None:
            return
        (ux, uy), items = seg
        delta = new_len - (items[seg_index + 1][0] - items[seg_index][0])
        for _, idx, pt in items[seg_index + 1:]:
            chain.points[idx] = (pt[0] + delta * ux, pt[1] + delta * uy)
        self.save_state()
        self.emit('content-changed')
        self.queue_draw()

    def _calculate_dimension_offset(
            self,
            start: tuple,
            end: tuple,
            mouse_pos: tuple) -> float:
        """
        Calculate the perpendicular distance from the line (start to end) to mouse_pos.
        Returns a signed offset (positive on one side, negative on the other).
        """
        # Vector from start to end
        dx = end[0] - start[0]
        dy = end[1] - start[1]
        length = math.hypot(dx, dy)

        if length == 0:
            return 0.0

        # Unit vector along the line
        ux = dx / length
        uy = dy / length

        # Vector from start to mouse
        mx = mouse_pos[0] - start[0]
        my = mouse_pos[1] - start[1]

        # Perpendicular distance (cross product gives signed area, divide by length)
        # Using 2D cross product: ux * my - uy * mx
        offset = ux * my - uy * mx

        return offset

    def show_edit_text_dialog(self, text_obj, popover: Gtk.Popover):
        # Create a simple dialog to edit text
        popover.popdown()

        # Use Gtk.Window or simple Dialog? Gtk4 Dialog is different.
        # Let's create a temporary window.

        dialog = Gtk.Dialog(title="Edit Text")
        dialog.set_transient_for(self.get_native())
        dialog.set_modal(True)
        dialog.add_button("Cancel", Gtk.ResponseType.CANCEL)
        dialog.add_button("OK", Gtk.ResponseType.OK)

        content_area = dialog.get_content_area()
        entry = Gtk.Entry()
        entry.set_text(text_obj.content)
        entry.set_hexpand(True)
        content_area.append(entry)

        # We need to present it
        dialog.show()

        def on_response(d, response):
            if response == Gtk.ResponseType.OK:
                text_obj.content = entry.get_text()
                self.queue_draw()
                # Update properties dock by emitting selection-changed
                # Find this text in selected_items and re-emit the signal
                if hasattr(self, 'selected_items'):
                    for item in self.selected_items:
                        if item.get("type") == "text" and item.get(
                                "object") == text_obj:
                            # Re-emit selection-changed to update sidebar
                            self.emit('selection-changed', self.selected_items)
                            break
            d.destroy()

        dialog.connect("response", on_response)

    def _handle_circle_click(self, n_press: int, x: float, y: float) -> None:
        """
        Handle click events for drawing circles.
        Workflow: Click Center -> Move (Radius preview) -> Click Radius.
        """
        ppi = getattr(self.config, "PIXELS_PER_INCH", 2.0)
        mx, my = self.device_to_model(x, y, ppi)
        
        # Snap logic (reuse snap manager from other tools)
        ref = self.circle_center if self.drawing_circle and self.circle_center else None
        (sx, sy), self.snap_type = self._snap_tool_point(mx, my, ref_pt=ref)
        self.snap_pos = (sx, sy)
        
        if not self.drawing_circle:
             # First click: Set Center
             self.circle_center = (sx, sy)
             self.drawing_circle = True
             self.circle_radius_preview = 0.0
             self.circle_radius_preview = 0.0
             print(f"Circle center set at {self.circle_center}")
             self.update_hint(TOOL_HINTS["add_circle_active"])
        else:
            # Second click: Set Radius and Finalize
            center = self.circle_center
            if center is not None:
                radius = math.hypot(sx - center[0], sy - center[1])
                if radius > 0:
                    circle_id = self.generate_identifier("circle", self.existing_ids)
                    new_circle = self.Circle(
                        center=center,
                        radius=radius,
                        identifier=circle_id,
                        layer_id=self.active_layer_id
                    )
                    self.circles.append(new_circle)
                    self.existing_ids.append(circle_id)
                    print(f"Circle created with radius {radius}")
                    self.save_state()

            # Reset
            self.drawing_circle = False
            self.circle_center = None
            self.circle_radius_preview = None
            self.update_hint(TOOL_HINTS["add_circle"])
        
        
        if not self.drawing_circle:
             self.emit('content-changed')
        self.queue_draw()

    def _handle_arc_click(self, n_press: int, x: float, y: float) -> None:
        """
        Handle click events for drawing arcs (3-point).
        Workflow: Click Start -> Click End -> Click Point-on-Curve.
        """
        ppi = getattr(self.config, "PIXELS_PER_INCH", 2.0)
        mx, my = self.device_to_model(x, y, ppi)
        
        # Snap logic (simple point snap)
        ref = self.arc_start if self.drawing_arc and self.arc_start and self.arc_end is None else None
        (sx, sy), self.snap_type = self._snap_tool_point(mx, my, ref_pt=ref)
        self.snap_pos = (sx, sy)
        
        if not self.drawing_arc:
            # First click: Set Start
            self.arc_start = (sx, sy)
            self.drawing_arc = True
            self.arc_end = None
            self.arc_preview_point = None
            print(f"Arc start set at {self.arc_start}")
            
            self.update_hint(TOOL_HINTS["add_arc_active_end"])
        
        elif self.arc_end is None:
            # Second click: Set End
            if (sx, sy) != self.arc_start:
                self.arc_end = (sx, sy)
                print(f"Arc end set at {self.arc_end}")
                
                self.update_hint(TOOL_HINTS["add_arc_active_mid"])
            else:
                print("Arc end cannot be same as start")
        
        else:
            # Third click: Set Point-on-Curve and Finalize
            self.arc_preview_point = (sx, sy)
            
            # Calculate geometry
            geom = self.get_circle_from_3_points(self.arc_start, self.arc_end, (sx, sy))
            if geom:
                (cx, cy), radius = geom
                
                # Determine angles
                angle_start = self.get_angle_at_point((cx, cy), self.arc_start)
                angle_mid = self.get_angle_at_point((cx, cy), (sx, sy))
                angle_end = self.get_angle_at_point((cx, cy), self.arc_end)
                
                # Determine orientation for storage
                # Cairo assumes CW drawing from start to end by default OR we explicitly store CW/CCW?
                # Arc dataclass stores start/end angles. We need to know if we traverse CW or CCW.
                # Standard convention (like DXF): Arcs are CCW.
                # If our 3 points imply a CW arc from start to end, we should swap start/end logic?
                # Actually, standard math returns angles in CCW from X-axis.
                # If we draw from Angle Start to Angle End CCW, does it hit Mid?
                
                a_start_n = self.normalize_angle(angle_start)
                a_mid_n = self.normalize_angle(angle_mid)
                a_end_n = self.normalize_angle(angle_end)
                
                # Check if Mid is between Start and End in CCW direction
                # (Start < Mid < End) circular logic
                
                is_ccw = False
                if a_start_n < a_end_n:
                    if a_start_n < a_mid_n < a_end_n:
                         is_ccw = True
                else: # start > end (crosses 0)
                    if a_mid_n > a_start_n or a_mid_n < a_end_n:
                         is_ccw = True
                
                final_start = angle_start
                final_end = angle_end

                if not is_ccw:
                    # If the user defined points imply a CW arc (Start -> Mid -> End is CW),
                    # we should store it as an arc from End to Start (CCW) so standard renderers work?
                    # OR we just store it as is and renderer handles it. 
                    # My renderer currently handles CW/CCW check.
                    # Let's align with the renderer's logic in on_draw. Is uses arc/arc_negative.
                    # But simpler to just normalize to always be valid CCW arc? 
                    # If 3 points determine circle, arc is unique.
                    
                    # Let's perform the swap so stored arc is always CCW traversal?
                    # This makes rendering cleaner (always cr.arc, never cr.arc_negative).
                    final_start = angle_end
                    final_end = angle_start
                
                arc_id = self.generate_identifier("arc", self.existing_ids)
                new_arc = self.Arc(
                    center=(cx, cy),
                    radius=radius,
                    start_angle=final_start,
                    end_angle=final_end,
                    identifier=arc_id,
                    layer_id=self.active_layer_id
                )
                self.arcs.append(new_arc)
                self.existing_ids.append(arc_id)
                print(f"Arc created with radius {radius}")
                self.save_state()
            
            else:
                print("Points are collinear, cannot create arc.")

            # Reset
            self.drawing_arc = False
            self.arc_start = None
            self.arc_end = None
            self.arc_preview_point = None
            
            self.update_hint(TOOL_HINTS["add_arc"])
            
        # Emit change if we just finished an arc
        if not self.drawing_arc:
            self.emit('content-changed')
        self.queue_draw()

    # Snap types that lock onto a real feature. Generic snaps (grid, angle, axis,
    # alignment...) almost always fire, so they must not turn an offset click
    # into an added chain point.
    CHAIN_FEATURE_SNAPS = frozenset(
        {"endpoint", "wall_corner", "midpoint", "wall_centerline", "face_flush", "wall_edge"})

    def _handle_dimension_chain_click(self, n_press: int, x: float, y: float) -> None:
        """Handle multi-click continuous dimension chain creation."""
        pixels_per_inch = getattr(self.config, "PIXELS_PER_INCH", 2.0)
        canvas_x = (x - self.offset_x) / (self.zoom * pixels_per_inch)
        canvas_y = (y - self.offset_y) / (self.zoom * pixels_per_inch)

        # Snap point (only include prior chain points so click 1 never self-snaps to cursor)
        chain_pts = getattr(self, "dimension_chain_points", None) or []
        prev_pt = chain_pts[-1] if chain_pts else None
        last = prev_pt if prev_pt is not None else (canvas_x, canvas_y)
        candidates = self._get_candidate_points() + list(chain_pts)
        polylines = [
            pl for poly_set in getattr(self, "polyline_sets", []) for pl in poly_set
        ]
        (sx, sy), self.snap_type = self.snap_manager.snap_point(
            canvas_x, canvas_y,
            last[0], last[1],
            self._get_snap_walls(), self.rooms,
            current_wall=None, last_wall=None,
            in_progress_points=candidates,
            canvas_width=self.get_allocation().width or self.config.WINDOW_WIDTH,
            zoom=self.zoom,
            polylines=polylines
        )
        if self.snap_type not in self.CHAIN_FEATURE_SNAPS and self.snap_type != "grid":
            ax, ay, _ = self._apply_alignment_snapping(sx, sy)
        else:
            ax, ay = sx, sy
        click_pt = (ax, ay)
        self.snap_pos = click_pt

        # If double-click: finalize immediately (do not append duplicate point!)
        if n_press == 2:
            if len(getattr(self, "dimension_chain_points", [])) <= 1:
                # Double-click with no real chain in progress: dimension the object under cursor
                self.drawing_dimension_chain = False
                self.dimension_chain_points = []
                self.dimension_chain_offset = None
                self._auto_dimension_chain_at(canvas_x, canvas_y, pixels_per_inch)
                self.update_hint(TOOL_HINTS["add_dimension_chain"])
                self.queue_draw()
                return
            if getattr(self, "drawing_dimension_chain", False) and len(getattr(self, "dimension_chain_points", [])) >= 2:
                if self.dimension_chain_offset is None:
                    p0 = self.dimension_chain_points[0]
                    p1 = self.dimension_chain_points[1]
                    off = self._calculate_dimension_offset(p0, p1, (canvas_x, canvas_y))
                    self.dimension_chain_offset = off if abs(off) > 1.0 else 18.0
                self.finalize_dimension_chain()
            return

        if not getattr(self, "drawing_dimension_chain", False):
            # First click: start of chain
            self.selected_items = []
            self.dimension_chain_points = [click_pt]
            self.drawing_dimension_chain = True
            self.dimension_chain_offset = None
            self.update_hint(TOOL_HINTS["add_dimension_chain_baseline"])
            self.queue_draw()
            return

        if len(self.dimension_chain_points) == 1:
            # Second click: establishes baseline axis
            p0 = self.dimension_chain_points[0]
            if math.hypot(click_pt[0] - p0[0], click_pt[1] - p0[1]) < 0.5:
                return
            self.dimension_chain_points.append(click_pt)
            self.update_hint(TOOL_HINTS["add_dimension_chain_offset"])
            self.queue_draw()
            return

        # We have at least 2 points (p0 and p1) establishing the baseline
        p0 = self.dimension_chain_points[0]
        p1 = self.dimension_chain_points[1]
        dx = p1[0] - p0[0]
        dy = p1[1] - p0[1]
        blen = math.hypot(dx, dy)
        if blen < 1e-4:
            return
        ux = dx / blen
        uy = dy / blen
        px = -uy
        py = ux

        # Calculate perpendicular distance of click to baseline
        d_perp = (canvas_x - p0[0]) * px + (canvas_y - p0[1]) * py

        # A click that snapped to a feature adds a point to the chain (its
        # projection onto the baseline is what gets measured). Only an
        # unsnapped click away from the baseline sets the offset and finishes.
        snapped = getattr(self, "snap_type", "none") in self.CHAIN_FEATURE_SNAPS
        is_offset_click = (abs(d_perp) >= 6.0) and not snapped

        if is_offset_click:
            self.dimension_chain_offset = d_perp
            self.finalize_dimension_chain()
            return

        # Otherwise, user is clicking an additional point along the chain (e.g. wall feature)
        last_pt = self.dimension_chain_points[-1]
        if math.hypot(click_pt[0] - last_pt[0], click_pt[1] - last_pt[1]) >= 0.5:
            self.dimension_chain_points.append(click_pt)
            self.update_hint(TOOL_HINTS["add_dimension_chain_points"])
            self.queue_draw()

    def finalize_dimension_chain(self) -> None:
        """Finalize the in-progress dimension chain and save state."""
        pts = getattr(self, "dimension_chain_points", [])
        if len(pts) >= 2:
            chain_id = self.generate_identifier("dim_chain", self.existing_ids)
            offset = self.dimension_chain_offset if self.dimension_chain_offset is not None else 18.0
            if abs(offset) < 1.0:
                offset = 18.0
            new_chain = self.DimensionChain(
                points=list(pts),
                offset=offset,
                identifier=chain_id,
                layer_id=self.active_layer_id,
                summary_dimension=True,
                summary_offset=16.0,
                arrow_style="architectural_tick",
                line_style="solid",
                text_size=12.0
            )
            self.dimension_chains.append(new_chain)
            self.existing_ids.append(chain_id)
            self.selected_items = [{"type": "dimension_chain", "object": new_chain}]
            self.save_state()
            self.emit('content-changed')
            self.emit('selection-changed', self.selected_items)

        self.drawing_dimension_chain = False
        self.dimension_chain_points = []
        self.dimension_chain_offset = None
        self.dimension_chain_hover = None
        self.update_hint(TOOL_HINTS["add_dimension_chain"])
        self.queue_draw()

    def _snap_leader_target(self, x: float, y: float, snap_threshold: float = 15.0) -> tuple:
        """Snap leader arrowhead tip to wall faces, windows, doors, or stairs."""
        best_pt = (x, y)
        best_dist = snap_threshold

        # 1. Snap to discrete object features: doors, windows, stairs
        for door_item in getattr(self, "doors", []):
            if isinstance(door_item, (tuple, list)) and len(door_item) >= 3 and door_item[0]:
                wall, door, ratio = door_item[0], door_item[1], door_item[2]
                dx = wall.end[0] - wall.start[0]
                dy = wall.end[1] - wall.start[1]
                center_x = wall.start[0] + ratio * dx
                center_y = wall.start[1] + ratio * dy
                dist = math.hypot(x - center_x, y - center_y)
                if dist < best_dist:
                    best_dist = dist
                    best_pt = (center_x, center_y)
            elif hasattr(door_item, "floating_pos") and door_item.floating_pos:
                dist = math.hypot(x - door_item.floating_pos[0], y - door_item.floating_pos[1])
                if dist < best_dist:
                    best_dist = dist
                    best_pt = door_item.floating_pos

        for win_item in getattr(self, "windows", []):
            if isinstance(win_item, (tuple, list)) and len(win_item) >= 3 and win_item[0]:
                wall, win, ratio = win_item[0], win_item[1], win_item[2]
                dx = wall.end[0] - wall.start[0]
                dy = wall.end[1] - wall.start[1]
                center_x = wall.start[0] + ratio * dx
                center_y = wall.start[1] + ratio * dy
                dist = math.hypot(x - center_x, y - center_y)
                if dist < best_dist:
                    best_dist = dist
                    best_pt = (center_x, center_y)
            elif hasattr(win_item, "floating_pos") and win_item.floating_pos:
                dist = math.hypot(x - win_item.floating_pos[0], y - win_item.floating_pos[1])
                if dist < best_dist:
                    best_dist = dist
                    best_pt = win_item.floating_pos

        for stair in getattr(self, "stairs", []):
            s_start = getattr(stair, "start_point", None)
            if s_start:
                dist = math.hypot(x - s_start[0], y - s_start[1])
                if dist < best_dist:
                    best_dist = dist
                    best_pt = (s_start[0], s_start[1])

        # If a discrete feature point was snapped, prioritize it over continuous wall surfaces
        if best_pt != (x, y):
            return best_pt

        # 2. Snap to wall faces (centerline, outer face, inner face)
        walls_to_check = list(getattr(self, "walls", []))
        for wall_set in getattr(self, "wall_sets", []):
            walls_to_check.extend(wall_set)

        for wall in walls_to_check:
            w_start = wall.start
            w_end = wall.end
            dx = w_end[0] - w_start[0]
            dy = w_end[1] - w_start[1]
            w_len = math.hypot(dx, dy)
            if w_len == 0:
                continue
            ux = dx / w_len
            uy = dy / w_len
            px = -uy
            py = ux
            half_w = wall.width / 2.0

            # Project point onto segment
            t = max(0.0, min(w_len, (x - w_start[0]) * ux + (y - w_start[1]) * uy))
            base_x = w_start[0] + t * ux
            base_y = w_start[1] + t * uy

            # Candidates: outer edge (+normal), inner edge (-normal), and centerline
            for d_norm in (half_w, -half_w, 0.0):
                cand_x = base_x + d_norm * px
                cand_y = base_y + d_norm * py
                dist = math.hypot(x - cand_x, y - cand_y)
                if dist < best_dist:
                    best_dist = dist
                    best_pt = (cand_x, cand_y)

        if best_pt != (x, y):
            return best_pt

        if getattr(getattr(self, "snap_manager", None), "snap_enabled", False):
            snapped, _ = self._snap_tool_point(x, y)
            return snapped

        return best_pt

    def _handle_leader_click(self, n_press: int, x: float, y: float) -> None:
        """Handle 3-click architectural leader callout placement."""
        pixels_per_inch = getattr(self.config, "PIXELS_PER_INCH", 2.0)
        canvas_x = (x - self.offset_x) / (self.zoom * pixels_per_inch)
        canvas_y = (y - self.offset_y) / (self.zoom * pixels_per_inch)

        if not getattr(self, "drawing_leader", False):
            # Click 1: Arrowhead tip
            snap_dist = 16.0 / (self.zoom * pixels_per_inch)
            snapped_tip = self._snap_leader_target(canvas_x, canvas_y, snap_dist)
            self.leader_tip = snapped_tip
            self.drawing_leader = True
            self.leader_elbow = None
            self.update_hint(TOOL_HINTS["add_leader_elbow"])
            self.queue_draw()
            return

        if self.leader_elbow is None:
            # Click 2: Elbow bend
            tip = self.leader_tip
            if tip is None:
                return
            self.leader_elbow = (canvas_x, canvas_y)
            if n_press == 2:
                # Double-click: auto horizontal shoulder landing
                landing_dir = 16.0 if canvas_x >= tip[0] else -16.0
                shoulder = (canvas_x + landing_dir, canvas_y)
                self.finalize_leader(tip, self.leader_elbow, shoulder)
            else:
                self.update_hint(TOOL_HINTS["add_leader_shoulder"])
                self.queue_draw()
            return

        # Click 3: Shoulder landing point
        tip = self.leader_tip
        if tip is None:
            return
        shoulder = (canvas_x, canvas_y)
        self.finalize_leader(tip, self.leader_elbow, shoulder)

    def finalize_leader(
        self,
        tip: Optional[Tuple[float, float]] = None,
        elbow: Optional[Tuple[float, float]] = None,
        shoulder: Optional[Tuple[float, float]] = None,
    ) -> None:
        """Finalize the leader callout and select it for editing."""
        resolved_tip = tip if tip is not None else getattr(self, "leader_tip", None)
        resolved_elbow = elbow if elbow is not None else getattr(self, "leader_elbow", None)
        if resolved_tip is None or resolved_elbow is None:
            self.drawing_leader = False
            self.leader_tip = None
            self.leader_elbow = None
            self.queue_draw()
            return
        if shoulder is None:
            shoulder = (resolved_elbow[0] + 30.0, resolved_elbow[1])
        lead_id = self.generate_identifier("leader", self.existing_ids)
        new_leader = self.LeaderCallout(
            tip=resolved_tip,
            elbow=resolved_elbow,
            shoulder=shoulder,
            text="Note",
            identifier=lead_id,
            layer_id=self.active_layer_id,
            text_size=12.0,
            box_border=False,
            arrow_type="arrow",
            line_style="solid"
        )
        self.leader_callouts.append(new_leader)
        self.existing_ids.append(lead_id)
        self.selected_items = [{"type": "leader_callout", "object": new_leader}]
        self.emit('selection-changed', self.selected_items)
        self.save_state()
        self.emit('content-changed')

        self.drawing_leader = False
        self.leader_tip = None
        self.leader_elbow = None
        self.update_hint(TOOL_HINTS["add_leader"])
        self.queue_draw()

