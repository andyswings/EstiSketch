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
        inline = getattr(self, "inline_measure", None)
        if inline is not None and hasattr(inline, "clear"):
            inline.clear()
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

    def is_inline_measurement_active(self) -> bool:
        """Return True when the active tool has an in-progress segment for inline length entry."""
        mode = getattr(self, "tool_mode", None)
        if mode == "draw_walls":
            return all((
                bool(getattr(self, "drawing_wall", False)),
                getattr(self, "current_wall", None) is not None,
                not bool(getattr(self, "wall_curve_mode", False)),
            ))
        if mode == "draw_rooms":
            return bool(getattr(self, "current_room_points", None))
        if mode == "add_polyline":
            return all((
                bool(getattr(self, "drawing_polyline", False)),
                getattr(self, "current_polyline_start", None) is not None,
            ))
        if mode == "add_beam":
            return all((
                bool(getattr(self, "drawing_beam", False)),
                getattr(self, "beam_start", None) is not None,
            ))
        if mode == "add_railing":
            return all((
                bool(getattr(self, "drawing_railing", False)),
                getattr(self, "railing_start", None) is not None,
            ))
        return False

    def get_inline_measurement_segment(
        self,
    ) -> tuple[tuple[float, float], tuple[float, float]] | None:
        """Return ``(start, preview_end)`` in inches for the active drawing segment."""
        mode = getattr(self, "tool_mode", None)
        if mode == "draw_walls" and getattr(self, "current_wall", None) is not None:
            cw = self.current_wall
            return ((float(cw.start[0]), float(cw.start[1])), (float(cw.end[0]), float(cw.end[1])))
        if mode == "draw_rooms" and getattr(self, "current_room_points", None):
            start = self.current_room_points[-1]
            prev = getattr(self, "current_room_preview", None) or start
            return ((float(start[0]), float(start[1])), (float(prev[0]), float(prev[1])))
        if mode == "add_polyline" and getattr(self, "current_polyline_start", None) is not None:
            start = self.current_polyline_start
            prev = getattr(self, "current_polyline_preview", None) or start
            return ((float(start[0]), float(start[1])), (float(prev[0]), float(prev[1])))
        if mode == "add_beam" and getattr(self, "beam_start", None) is not None:
            start = self.beam_start
            prev = getattr(self, "beam_preview_end", None) or start
            return ((float(start[0]), float(start[1])), (float(prev[0]), float(prev[1])))
        if mode == "add_railing" and getattr(self, "railing_start", None) is not None:
            start = self.railing_start
            prev = getattr(self, "railing_preview_end", None) or start
            return ((float(start[0]), float(start[1])), (float(prev[0]), float(prev[1])))
        return None

    def apply_inline_measurement(self, text: str) -> bool:
        """Parse ``text`` (imperial or metric) and apply an exact length to the active segment."""
        from ..components import Polyline
        from ..geometry.inline_measurement import (
            InlineMeasurementState,
            compute_segment_endpoint,
            parse_inline_length_inches,
        )

        if not hasattr(self, "inline_measure") or self.inline_measure is None:
            self.inline_measure = InlineMeasurementState()
        length_in = parse_inline_length_inches(text)
        if length_in is None:
            self.inline_measure.error = "Invalid length"
            if hasattr(self, "emit"):
                self.emit("tool-state-changed")
            self.queue_draw()
            return False

        mode = getattr(self, "tool_mode", None)
        seg = self.get_inline_measurement_segment()
        if seg is None:
            return False
        start_pt, preview_pt = seg
        ok = False

        if mode == "draw_walls" and hasattr(self, "apply_wall_length"):
            self.apply_wall_length(length_in)
            ok = True
        elif mode == "draw_rooms":
            end_pt = compute_segment_endpoint(start_pt, preview_pt, length_in)
            self.current_room_points.append(end_pt)
            self.current_room_preview = end_pt
            ok = True
        elif mode == "add_polyline":
            end_pt = compute_segment_endpoint(start_pt, preview_pt, length_in)
            poly_id = self.generate_identifier("polyline", self.existing_ids)
            seg_obj = Polyline(
                start_pt,
                end_pt,
                identifier=poly_id,
                layer_id=getattr(self, "active_layer_id", ""),
            )
            self.existing_ids.append(poly_id)
            default_style = getattr(self.config, "POLYLINE_TYPE", "solid")
            seg_obj.style = default_style if default_style in ("solid", "dashed") else "solid"
            self.polylines.append(seg_obj)
            self.current_polyline_start = end_pt
            self.current_polyline_preview = None
            if hasattr(self, "emit"):
                self.emit("content-changed")
            ok = True
        elif mode == "add_beam" and hasattr(self, "_commit_beam_segment"):
            end_pt = compute_segment_endpoint(start_pt, preview_pt, length_in)
            ok = bool(self._commit_beam_segment(start_pt, end_pt))
        elif mode == "add_railing" and hasattr(self, "_commit_railing_segment"):
            end_pt = compute_segment_endpoint(start_pt, preview_pt, length_in)
            ok = bool(self._commit_railing_segment(start_pt, end_pt))

        if ok:
            self.inline_measure.clear()
        else:
            self.inline_measure.error = "Segment too short"
        if hasattr(self, "emit"):
            self.emit("tool-state-changed")
        self.queue_draw()
        return ok

    def handle_inline_measurement_key(self, keyname: str, unicode_char: str = "") -> bool:
        """Feed one key event into the inline modeless measurement buffer."""
        if not self.is_inline_measurement_active():
            return False
        from ..geometry.inline_measurement import InlineMeasurementState

        if not hasattr(self, "inline_measure") or self.inline_measure is None:
            self.inline_measure = InlineMeasurementState()
        action = self.inline_measure.feed_key(keyname, unicode_char)
        if action == "ignored":
            return False
        if action == "commit":
            self.apply_inline_measurement(self.inline_measure.buffer)
            return True
        if hasattr(self, "emit"):
            self.emit("tool-state-changed")
        self.queue_draw()
        return True
