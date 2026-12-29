"""Right-click context menu, submenus, and group dialogs for CanvasArea."""

from __future__ import annotations

import math
import sys
from typing import Callable, List, Optional

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gdk, Gtk  # noqa: E402

from ..components import is_layer_on_ground_floor  # noqa: E402
from ..measurement_utils import is_metric, major_unit_inches  # noqa: E402


class CanvasContextMenuMixin:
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

        self._append_registry_context_actions(
            box, parent_popover, categories=frozenset({"Constraints"})
        )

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


    def _append_registry_context_actions(
        self,
        menu_box: Gtk.Box,
        parent_popover: Gtk.Popover,
        *,
        exclude_ids: frozenset[str] = frozenset(),
        categories: frozenset[str] | None = None,
    ) -> int:
        """Append shared contextual actions from ``ui.context_actions`` into ``menu_box``."""
        from ..ui.context_actions import resolve_context_menu_actions

        specs = resolve_context_menu_actions(
            self,
            exclude_ids=exclude_ids,
            categories=categories,
        )
        if not specs:
            return 0
        menu_box.append(Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL))
        for spec in specs:
            btn = Gtk.Button(label=spec.label)
            if spec.tooltip:
                btn.set_tooltip_text(spec.tooltip)
            btn.connect(
                "clicked",
                lambda _b, cb=spec.callback: (parent_popover.popdown(), cb()),
            )
            menu_box.append(btn)
        return len(specs)

