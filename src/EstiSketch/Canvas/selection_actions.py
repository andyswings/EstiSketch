"""Selection mutation actions for walls, openings, polylines, and dimensions."""

from __future__ import annotations

import math

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gtk  # noqa: E402

from ..components import is_layer_on_ground_floor  # noqa: E402


class CanvasSelectionActionsMixin:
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

