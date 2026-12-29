"""Canvas mixin for interactive column/post placement, edge arrays, and symmetry constraints."""

from __future__ import annotations

import math
from typing import Any, Optional, Sequence, Tuple

from ..components import Column
from ..geometry.columns import (
    EdgeHit,
    clamp_column_onto_slab,
    create_door_centered_constraint,
    find_nearest_room_edge,
    generate_columns_along_edge,
    solve_column_constraints,
)
from ..Resources.tool_hints import TOOL_HINTS


class CanvasColumnMixin:
    """Interactive 2D placement and constraint actions for :class:`Column` objects."""

    def _init_column_state(self) -> None:
        self.columns: list[Column] = []
        self.column_constraints: list[Any] = []
        self.active_column_shape: str = "square"
        self.active_column_width: float = 5.5
        self.active_column_depth: float = 5.5
        self.active_column_material: str = "wood"
        self.active_column_rotation: float = 0.0
        self.active_column_base_trim: bool = False
        self.active_column_capital: bool = False
        self.column_ghost: Optional[Column] = None
        self.column_array_hover_edge: Optional[EdgeHit] = None
        self.column_array_preview: list[Column] = []
        self.dragging_column: Optional[Column] = None
        self.dragging_columns: Optional[list[tuple[Column, float, float, float]]] = None
        self.dragging_column_start_pos: Optional[tuple[float, float, float]] = None
        self.column_drag_start_model: Optional[tuple[float, float]] = None
        self.rotating_column: Optional[Column] = None
        self._rotating_column_start: float = 0.0

    def _reset_column_interaction_state(self) -> None:
        self.column_ghost = None
        self.column_array_hover_edge = None
        self.column_array_preview = []
        self.dragging_column = None
        self.dragging_columns = None
        self.dragging_column_start_pos = None
        self.column_drag_start_model = None
        self.rotating_column = None
        sm = getattr(self, "snap_manager", None)
        if sm is not None and hasattr(sm, "smart_guides"):
            sm.smart_guides = ()

    def _column_peer_bounds(
        self, exclude: list[object] | None = None
    ) -> list[tuple[float, float, float, float]]:
        """Return rotated AABBs in inches for visible peer columns."""
        from ..geometry.smart_guides import rotated_aabb

        excluded_ids = {id(obj) for obj in (exclude or ())}
        vis_fn = getattr(self, "is_object_on_visible_layer", None)
        bounds: list[tuple[float, float, float, float]] = []
        for col in getattr(self, "columns", []) or []:
            if id(col) in excluded_ids or getattr(col, "visible", True) is False:
                continue
            if callable(vis_fn) and not vis_fn(col):
                continue
            cw = float(getattr(col, "width", 5.5) or 5.5)
            shape = str(getattr(col, "shape", "square") or "square")
            cd = cw if shape in ("square", "round") else float(getattr(col, "depth", cw) or cw)
            cr_deg = float(getattr(col, "rotation", 0.0) or 0.0)
            cx = float(getattr(col, "x", 0.0) or 0.0)
            cy = float(getattr(col, "y", 0.0) or 0.0)
            bounds.append(rotated_aabb(cx, cy, cw, cd, cr_deg))
        return bounds

    def _default_column_height(self) -> float:
        """Return default post height in inches from the active building level."""
        active_id = getattr(self, "active_level_id", "")
        for lvl in getattr(self, "levels", []) or []:
            if getattr(lvl, "id", "") == active_id:
                h = float(getattr(lvl, "height", 96.0) or 96.0)
                if h > 1.0:
                    return h
        return float(getattr(getattr(self, "config", None), "DEFAULT_LEVEL_HEIGHT", 96.0) or 96.0)

    def _solve_column_roof_heights(self, columns: Sequence[Column]) -> list[float | None]:
        """Compute roof-fit heights in inches for newly placed ``columns``."""
        if not columns or not getattr(self, "roofs", None):
            return [None] * len(columns)

        from ..scene_ir.parsed import ParsedColumn, parse_estisketch_canvas
        from ..scene_ir.solvers import solve_column_roof_top_z, solve_project_roofs_3d

        parsed = parse_estisketch_canvas(self)
        if not parsed.levels:
            return [None] * len(columns)
        solved_roofs = solve_project_roofs_3d(parsed)
        level_by_id = {lvl.id: lvl for lvl in parsed.levels}
        default_lvl = parsed.levels[0]
        parsed_beams = getattr(parsed, "beams", ())

        heights: list[float | None] = []
        for idx, col in enumerate(columns):
            resolved_lvl = (
                self._resolve_level_id_for_obj(col)
                if hasattr(self, "_resolve_level_id_for_obj")
                else ""
            )
            col_lvl_id = resolved_lvl or getattr(self, "active_level_id", "") or default_lvl.id
            lvl_elev = float(level_by_id.get(col_lvl_id, default_lvl).elevation)
            pcol = ParsedColumn(
                identifier=getattr(col, "identifier", "") or f"__preview_col_{idx}",
                level_id=col_lvl_id,
                layer_id=getattr(col, "layer_id", "") or "",
                x=float(col.x),
                y=float(col.y),
                shape=str(getattr(col, "shape", "square") or "square"),
                width=float(getattr(col, "width", 5.5) or 5.5),
                depth=float(getattr(col, "depth", 5.5) or 5.5),
                height=float(getattr(col, "height", 96.0) or 96.0),
                base_elevation=float(getattr(col, "base_elevation", 0.0) or 0.0),
                rotation=float(getattr(col, "rotation", 0.0) or 0.0),
                material=str(getattr(col, "material", "wood") or "wood"),
                fit_to_roof=True,
            )
            top_z = solve_column_roof_top_z(
                pcol,
                lvl_elev,
                solved_roofs,
                parsed.rooms,
                parsed_beams,
            )
            if top_z is None:
                heights.append(None)
            else:
                eff_h = max(6.0, round(top_z - (lvl_elev + pcol.base_elevation), 2))
                heights.append(eff_h)
        return heights

    def _snap_column_point(self, model_x: float, model_y: float) -> tuple[float, float]:
        """Snap a column center point using ``snap_manager`` when snapping is enabled."""
        sm = getattr(self, "snap_manager", None)
        if sm is None or not getattr(sm, "snap_enabled", True):
            return (float(model_x), float(model_y))
        walls = [w for ws in getattr(self, "wall_sets", []) for w in ws]
        rooms = list(getattr(self, "rooms", []) or [])
        width_px = self.get_width() if hasattr(self, "get_width") else 1024
        snapped, _ = sm.snap_point(
            model_x,
            model_y,
            model_x,
            model_y,
            walls,
            rooms,
            canvas_width=width_px,
            zoom=getattr(self, "zoom", 1.0),
        )
        return (float(snapped[0]), float(snapped[1]))

    def _build_column_preview(self, model_x: float, model_y: float) -> Column:
        """Build a preview :class:`Column` at ``(model_x, model_y)`` in model inches."""
        sx, sy = self._snap_column_point(model_x, model_y)
        col_w = float(getattr(self, "active_column_width", 5.5) or 5.5)
        col_shape = getattr(self, "active_column_shape", "square")
        col_d = (
            col_w
            if col_shape in ("square", "round")
            else float(getattr(self, "active_column_depth", 5.5) or 5.5)
        )
        col_rot = float(getattr(self, "active_column_rotation", 0.0) or 0.0)
        sm = getattr(self, "snap_manager", None)
        if sm is not None and hasattr(sm, "smart_guides"):
            sm.smart_guides = ()
            if getattr(sm, "snap_enabled", True) and getattr(sm, "smart_guides_enabled", False):
                from ..geometry.smart_guides import rotated_aabb

                ax0, ay0, ax1, ay1 = rotated_aabb(sx, sy, col_w, col_d, col_rot)
                sg_res = sm.snap_smart_guides(
                    sx, sy, ax1 - ax0, ay1 - ay0, self._column_peer_bounds()
                )
                if sg_res.snapped:
                    sx, sy = sg_res.snapped_pos
        col = Column(
            x=sx,
            y=sy,
            shape=col_shape,
            width=col_w,
            depth=float(getattr(self, "active_column_depth", 5.5) or 5.5),
            height=self._default_column_height(),
            rotation=col_rot,
            material=getattr(self, "active_column_material", "wood"),
            has_base_trim=bool(getattr(self, "active_column_base_trim", False)),
            has_capital=bool(getattr(self, "active_column_capital", False)),
            layer_id=getattr(self, "active_layer_id", ""),
        )
        sm = getattr(self, "snap_manager", None)
        if sm is None or getattr(sm, "snap_enabled", True):
            vis_fn = getattr(self, "is_object_on_visible_layer", None)
            clamp_column_onto_slab(
                col,
                getattr(self, "rooms", []) or [],
                visible_filter=vis_fn if callable(vis_fn) else None,
            )
        return col

    def _update_column_array_preview(self, model_x: float, model_y: float) -> None:
        """Update hovered room edge highlight and preview posts for ``add_column_array``."""
        vis_fn = getattr(self, "is_object_on_visible_layer", None)
        hit = find_nearest_room_edge(
            getattr(self, "rooms", []) or [],
            model_x,
            model_y,
            max_dist=18.0,
            visible_filter=vis_fn if callable(vis_fn) else None,
        )
        self.column_array_hover_edge = hit
        if hit is None:
            self.column_array_preview = []
            return
        shape = str(getattr(self, "active_column_shape", "square") or "square")
        width = float(getattr(self, "active_column_width", 5.5) or 5.5)
        raw_depth = float(getattr(self, "active_column_depth", 5.5) or 5.5)
        depth = width if shape in ("square", "round") else raw_depth
        self.column_array_preview = generate_columns_along_edge(
            hit.start,
            hit.end,
            hit.inward_normal,
            mode="spacing",
            spacing=72.0,
            include_ends=True,
            end_inset=0.5 * width,
            edge_offset=0.5 * depth,
            shape=shape,
            width=width,
            depth=depth,
            height=self._default_column_height(),
            material=getattr(self, "active_column_material", "wood"),
            layer_id=getattr(self, "active_layer_id", ""),
        )

    def rotate_active_column_preview(self, delta_deg: float = 90.0) -> None:
        """Rotate the active column placement preview by ``delta_deg`` degrees."""
        self.active_column_rotation = (
            float(getattr(self, "active_column_rotation", 0.0) or 0.0) + delta_deg
        ) % 360.0
        pos = getattr(self, "_last_mouse_pos", None)
        if pos is not None and getattr(self, "tool_mode", None) == "add_column":
            self.column_ghost = self._build_column_preview(pos[0], pos[1])
        self.queue_draw()

    def get_column_rotation_handle_device(
        self, col: Column
    ) -> Optional[Tuple[float, float]]:
        """Return device-space rotation handle center for square/rectangular columns."""
        if col is None or getattr(col, "shape", "square") == "round":
            return None
        corners = col.world_corners()
        front_mid = (
            0.5 * (corners[2][0] + corners[3][0]),
            0.5 * (corners[2][1] + corners[3][1]),
        )
        rad = math.radians(float(getattr(col, "rotation", 0.0) or 0.0))
        zoom = max(0.05, float(getattr(self, "zoom", 1.0) or 1.0))
        hx = front_mid[0] - math.sin(rad) * (12.0 / zoom)
        hy = front_mid[1] + math.cos(rad) * (12.0 / zoom)
        pixels_per_inch = getattr(self.config, "PIXELS_PER_INCH", 2.0)
        t_scale = zoom * pixels_per_inch
        return (hx * t_scale + self.offset_x, hy * t_scale + self.offset_y)

    def _handle_column_click(self, n_press: int, x: float, y: float) -> None:
        if n_press != 1:
            return
        pixels_per_inch = getattr(self.config, "PIXELS_PER_INCH", 2.0)
        mx, my = self.device_to_model(x, y, pixels_per_inch)
        col = self._build_column_preview(mx, my)
        col.identifier = self.generate_identifier("column", self.existing_ids)
        self.existing_ids.append(col.identifier)
        solved_h = self._solve_column_roof_heights([col])[0]
        if solved_h is not None:
            col.height = solved_h
        if not hasattr(self, "columns"):
            self.columns = []
        self.columns.append(col)
        self.selected_items = [{"type": "column", "object": col}]
        self.save_state()
        self.emit("selection-changed", self.selected_items)
        self.emit("content-changed")
        self.queue_draw()

    def _handle_column_motion(self, x: float, y: float) -> None:
        pixels_per_inch = getattr(self.config, "PIXELS_PER_INCH", 2.0)
        mx, my = self.device_to_model(x, y, pixels_per_inch)
        self.column_ghost = self._build_column_preview(mx, my)
        self.queue_draw()

    def _handle_column_array_click(self, n_press: int, x: float, y: float) -> None:
        if n_press != 1:
            return
        pixels_per_inch = getattr(self.config, "PIXELS_PER_INCH", 2.0)
        mx, my = self.device_to_model(x, y, pixels_per_inch)
        vis_fn = getattr(self, "is_object_on_visible_layer", None)
        hit = find_nearest_room_edge(
            getattr(self, "rooms", []) or [],
            mx,
            my,
            max_dist=18.0,
            visible_filter=vis_fn if callable(vis_fn) else None,
        )
        if hit is None:
            self.update_hint("Click on an edge of a room to place evenly spaced columns.")
            return
        self.open_column_array_for_edge(hit)

    def _handle_column_array_motion(self, x: float, y: float) -> None:
        pixels_per_inch = getattr(self.config, "PIXELS_PER_INCH", 2.0)
        mx, my = self.device_to_model(x, y, pixels_per_inch)
        self._update_column_array_preview(mx, my)
        self.queue_draw()

    def open_column_array_for_edge(self, edge_hit: EdgeHit) -> None:
        """Open ``ColumnArrayDialog`` for ``edge_hit`` and insert generated columns."""
        from ..Dialogs.column_array_dialog import ColumnArrayDialog

        parent = self.get_root() if hasattr(self, "get_root") else None

        mid_x = 0.5 * (edge_hit.start[0] + edge_hit.end[0])
        mid_y = 0.5 * (edge_hit.start[1] + edge_hit.end[1])
        probe_col = Column(
            x=mid_x,
            y=mid_y,
            shape=getattr(self, "active_column_shape", "square"),
            width=float(getattr(self, "active_column_width", 5.5) or 5.5),
            depth=float(getattr(self, "active_column_depth", 5.5) or 5.5),
            height=self._default_column_height(),
            material=getattr(self, "active_column_material", "wood"),
            layer_id=getattr(self, "active_layer_id", ""),
        )
        probed_h = self._solve_column_roof_heights([probe_col])[0]
        dialog_default_h = probed_h if probed_h is not None else self._default_column_height()

        def _on_apply(params: dict[str, Any]) -> None:
            requested_h = float(params.get("height", dialog_default_h))
            new_cols = generate_columns_along_edge(
                edge_hit.start,
                edge_hit.end,
                edge_hit.inward_normal,
                mode=str(params.get("mode", "spacing")),
                spacing=float(params.get("spacing", 72.0)),
                count=int(params.get("count", 3)),
                include_ends=bool(params.get("include_ends", True)),
                end_inset=float(params.get("end_inset", 0.0)),
                edge_offset=float(params.get("edge_offset", 0.0)),
                shape=str(params.get("shape", "square")),
                width=float(params.get("width", 5.5)),
                depth=float(params.get("depth", 5.5)),
                height=requested_h,
                material=str(params.get("material", "wood")),
                has_base_trim=bool(params.get("has_base_trim", False)),
                has_capital=bool(params.get("has_capital", False)),
                layer_id=getattr(self, "active_layer_id", ""),
                align_rotation=bool(params.get("align_rotation", True)),
                existing_ids=self.existing_ids,
            )
            if not new_cols:
                return
            if abs(requested_h - dialog_default_h) <= 0.05:
                for col, fitted_h in zip(new_cols, self._solve_column_roof_heights(new_cols)):
                    if fitted_h is not None:
                        col.height = fitted_h
            else:
                for col in new_cols:
                    col.fit_to_roof = False
            if not hasattr(self, "columns"):
                self.columns = []
            self.columns.extend(new_cols)
            self.active_column_shape = new_cols[0].shape
            self.active_column_width = new_cols[0].width
            self.active_column_depth = new_cols[0].depth
            self.active_column_material = new_cols[0].material
            self.column_array_hover_edge = None
            self.column_array_preview = []
            self.selected_items = [{"type": "column", "object": c} for c in new_cols]
            self.save_state()
            self.emit("selection-changed", self.selected_items)
            self.emit("content-changed")
            self.update_hint(f"Placed {len(new_cols)} columns along room edge.")
            self.queue_draw()

        dlg = ColumnArrayDialog(
            parent,
            edge_length=edge_hit.length,
            default_height=dialog_default_h,
            default_shape=getattr(self, "active_column_shape", "square"),
            default_width=float(getattr(self, "active_column_width", 5.5) or 5.5),
            default_depth=float(getattr(self, "active_column_depth", 5.5) or 5.5),
            default_material=getattr(self, "active_column_material", "wood"),
            converter=getattr(self, "converter", None),
            on_accept=_on_apply,
        )
        dlg.present()

    def center_selected_columns_on_door(
        self,
        anchor_id: str,
        col_a: Column,
        col_b: Column,
    ) -> Any:
        """Create a door-centered symmetry constraint between ``col_a`` and ``col_b``."""
        constraint = create_door_centered_constraint(
            self,
            anchor_id,
            col_a,
            col_b,
            existing_ids=getattr(self, "existing_ids", None),
        )
        self.save_state()
        self.emit("selection-changed", self.selected_items)
        self.emit("content-changed")
        self.update_hint(TOOL_HINTS.get("column_constraint_created", "Columns centered on door."))
        self.queue_draw()
        return constraint

    def remove_column_constraints_for(self, column_ids: set[str]) -> int:
        """Remove all symmetry constraints referencing any ID in ``column_ids``."""
        constraints = getattr(self, "column_constraints", None)
        if not constraints or not column_ids:
            return 0
        before = len(constraints)
        constraints[:] = [
            c
            for c in constraints
            if c.column_a_id not in column_ids and c.column_b_id not in column_ids
        ]
        removed = before - len(constraints)
        if removed:
            self.save_state()
            self.emit("selection-changed", self.selected_items)
            self.emit("content-changed")
            self.queue_draw()
        return removed

    def solve_columns_for_moved(self, moved_ids: set[str] | None = None) -> list[str]:
        """Propagate column symmetry constraints for moved walls, doors, or columns."""
        return solve_column_constraints(self, moved_ids=moved_ids)
