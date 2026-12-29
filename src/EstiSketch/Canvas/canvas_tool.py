from typing import Optional, Tuple


class CanvasToolMixin:
    tool_mode: Optional[str]
    dimension_offset_preview: Optional[Tuple[float, float]]
    circle_radius_preview: Optional[float]

    def set_tool_mode(self, mode):
        # Finalize any committed wall chain segments and discard unfinalized
        # ``current_wall`` preview when leaving the wall drawing tool.
        if getattr(self, "tool_mode", None) == "draw_walls" and (
            getattr(self, "drawing_wall", False) or getattr(self, "walls", None)
        ):
            if getattr(self, "walls", None) and hasattr(self, "finish_wall_chain"):
                self.finish_wall_chain()
            self.walls = []
            self.wall_curve_mode = False
            self.wall_curve_point = None

        self.tool_mode = mode
        self.opening_ghost = None  # clear door/window ghost on tool change
        self.current_wall = None
        self.drawing_wall = False
        self.wall_curve_mode = False
        self.wall_curve_point = None
        self.wall_hover_measurements = None
        self.snap_type = "none"
        self.alignment_candidate = None
        self.raw_current_end = None
        sm = getattr(self, "snap_manager", None)
        if sm is not None and hasattr(sm, "clear_tracking"):
            sm.clear_tracking()
        self.current_room_points = []
        self.current_room_preview = None
        self.current_roof_polygon_points = []
        self.current_roof_polygon_preview = None
        self.roof_polygon_rect_start = None
        self.dragging_roof_vertex = None
        self.drawing_roof_line = False
        self.roof_line_start = None
        self.roof_line_preview = None
        self.editing_roof_line = None
        self.editing_roof_line_handle = None
        self.dragging_roof_lines = None

        # Reset dimension tool state
        self.drawing_dimension = False
        self.dimension_start = None
        self.dimension_end = None
        self.dimension_offset_preview = None

        # Reset dimension chain tool state
        self.drawing_dimension_chain = False
        self.dimension_chain_points = []
        self.dimension_chain_offset = None

        # Reset leader callout tool state
        self.drawing_leader = False
        self.leader_tip = None
        self.leader_elbow = None

        # Reset stair tool state
        self.temp_object = None
        self.temp_start_point = None
        self.action_state = "idle"
        if hasattr(self, "_reset_fixture_interaction_state"):
            self._reset_fixture_interaction_state()
        if hasattr(self, "_reset_column_interaction_state"):
            self._reset_column_interaction_state()
        if hasattr(self, "_reset_beam_interaction_state"):
            self._reset_beam_interaction_state()
        if hasattr(self, "_reset_railing_interaction_state"):
            self._reset_railing_interaction_state()

        # Reset polyline, circle, and arc tool state
        self.drawing_polyline = False
        self.current_polyline_start = None
        self.current_polyline_preview = None
        self.drawing_circle = False
        self.circle_center = None
        self.circle_radius_preview = None
        self.drawing_arc = False
        self.arc_start = None
        self.arc_end = None
        self.arc_preview_point = None
        self.drawing_radial_dimension = False
        self.radial_dim_center = None
        self.radial_dim_radius = None
        self.radial_dim_target = None

        # Clear selection when activating creation tools
        creation_tools = (
            "add_dimension_chain", "add_dimension", "add_radial_dimension", "add_leader",
            "draw_walls", "draw_rooms", "add_floor_opening", "add_polyline",
            "add_doors", "add_windows", "add_circle", "add_arc", "add_stair",
            "add_roof_line", "add_fixture", "add_kitchen_layout",
            "draw_cabinet_run", "add_column", "add_column_array",
            "add_beam", "add_railing",
        )
        if mode in creation_tools and getattr(self, "selected_items", None):
            self.selected_items = []
            self.emit('selection-changed', self.selected_items)

        self.queue_draw()

        # Update hint for the new tool mode
        from ..Resources.tool_hints import TOOL_HINTS
        hint_key = mode if mode else "pointer"
        # Special case for circle/arc variants if needed, or just use base mode
        if hint_key in TOOL_HINTS:
            self.update_hint(TOOL_HINTS[hint_key])
        elif not mode:
            self.update_hint(TOOL_HINTS["pointer"])

        if hasattr(self, "emit"):
            self.emit("tool-state-changed")
