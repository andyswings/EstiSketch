"""Canvas mixin for interactive 2-click beam placement, snapping, and actions."""

from __future__ import annotations

import math
from typing import Optional, Tuple

from ..components import Beam
from ..geometry.beams import snap_beam_endpoint_to_supports


class CanvasBeamMixin:
    """Interactive 2D placement and editing actions for :class:`Beam` objects."""

    def _init_beam_state(self) -> None:
        self.beams: list[Beam] = []
        self.active_beam_type: str = "load_bearing"
        self.active_beam_material: str = "wood"
        self.active_beam_profile: str = "rectangular"
        self.active_beam_width: float = 5.5
        self.active_beam_depth: float = 11.25
        self.active_beam_cantilever_start: float = 0.0
        self.active_beam_cantilever_end: float = 0.0
        self.drawing_beam: bool = False
        self.beam_start: Optional[Tuple[float, float]] = None
        self.beam_preview_end: Optional[Tuple[float, float]] = None
        self.beam_snap_label: Optional[str] = None
        self.editing_beam: Optional[Beam] = None
        self.editing_beam_handle: Optional[str] = None
        self.dragging_beam: Optional[Beam] = None
        self.dragging_beams: Optional[
            list[tuple[Beam, Tuple[float, float], Tuple[float, float]]]
        ] = None
        self.beam_drag_start_model: Optional[Tuple[float, float]] = None

    def _reset_beam_interaction_state(self) -> None:
        self.drawing_beam = False
        self.beam_start = None
        self.beam_preview_end = None
        self.beam_snap_label = None
        self.editing_beam = None
        self.editing_beam_handle = None
        self.dragging_beam = None
        self.dragging_beams = None
        self.beam_drag_start_model = None

    def _default_beam_level_height(self) -> float:
        """Return active building level wall/ceiling height in inches."""
        active_id = getattr(self, "active_level_id", "")
        for lvl in getattr(self, "levels", []) or []:
            if getattr(lvl, "id", "") == active_id:
                h = float(getattr(lvl, "height", 96.0) or 96.0)
                if h > 1.0:
                    return h
        return float(
            getattr(getattr(self, "config", None), "DEFAULT_LEVEL_HEIGHT", 96.0) or 96.0
        )

    def _default_beam_elevation(self, depth: float) -> float:
        """Return bottom-of-beam elevation so the beam top meets the ceiling."""
        return max(0.0, self._default_beam_level_height() - max(1.0, float(depth)))

    def _snap_beam_point(
        self,
        model_x: float,
        model_y: float,
        ref_start: Optional[Tuple[float, float]] = None,
    ) -> tuple[Tuple[float, float], Optional[str]]:
        """Snap a beam endpoint in inches to columns, walls, or general snap guides."""
        sm = getattr(self, "snap_manager", None)
        if sm is not None and not getattr(sm, "snap_enabled", True):
            return ((float(model_x), float(model_y)), None)

        walls = [w for ws in getattr(self, "wall_sets", []) for w in ws]
        columns = list(getattr(self, "columns", []) or [])
        zoom = max(0.25, float(getattr(self, "zoom", 1.0) or 1.0))
        support_tol = max(6.0, 12.0 / zoom)
        pt, support_lbl = snap_beam_endpoint_to_supports(
            model_x,
            model_y,
            columns,
            walls,
            tolerance=support_tol,
        )
        if support_lbl is not None:
            return (pt, support_lbl)

        if sm is not None:
            rx, ry = ref_start if ref_start is not None else (model_x, model_y)
            rooms = list(getattr(self, "rooms", []) or [])
            width_px = self.get_width() if hasattr(self, "get_width") else 1024
            snapped, snap_kind = sm.snap_point(
                model_x,
                model_y,
                rx,
                ry,
                walls,
                rooms,
                canvas_width=width_px,
                zoom=zoom,
            )
            lbl = str(snap_kind) if snap_kind else None
            return ((float(snapped[0]), float(snapped[1])), lbl)

        return ((float(model_x), float(model_y)), None)

    def _handle_beam_click(self, n_press: int, x: float, y: float) -> None:
        if n_press != 1:
            return
        pixels_per_inch = getattr(self.config, "PIXELS_PER_INCH", 2.0)
        mx, my = self.device_to_model(x, y, pixels_per_inch)

        if not getattr(self, "drawing_beam", False) or getattr(self, "beam_start", None) is None:
            snapped, snap_lbl = self._snap_beam_point(mx, my)
            self.drawing_beam = True
            self.beam_start = snapped
            self.beam_preview_end = snapped
            self.beam_snap_label = snap_lbl
            self.update_hint("Beam start set — click end support or press Esc to cancel")
            self.queue_draw()
            return

        start_pt = self.beam_start
        end_pt, _ = self._snap_beam_point(mx, my, ref_start=start_pt)
        span = math.hypot(end_pt[0] - start_pt[0], end_pt[1] - start_pt[1])
        if span < 1.0:
            self.update_hint("Move cursor at least 1\" from start point to place beam.")
            return

        depth = float(getattr(self, "active_beam_depth", 11.25) or 11.25)
        beam_type = str(getattr(self, "active_beam_type", "load_bearing") or "load_bearing")
        cs = float(getattr(self, "active_beam_cantilever_start", 0.0) or 0.0)
        ce = float(getattr(self, "active_beam_cantilever_end", 0.0) or 0.0)
        if beam_type == "cantilever" and cs == 0.0 and ce == 0.0:
            ce = 24.0

        beam = Beam(
            start=start_pt,
            end=end_pt,
            width=float(getattr(self, "active_beam_width", 5.5) or 5.5),
            depth=depth,
            elevation=self._default_beam_elevation(depth),
            beam_type=beam_type,
            material=str(getattr(self, "active_beam_material", "wood") or "wood"),
            profile=str(getattr(self, "active_beam_profile", "rectangular") or "rectangular"),
            cantilever_start=cs,
            cantilever_end=ce,
            layer_id=getattr(self, "active_layer_id", ""),
        )
        beam.identifier = self.generate_identifier("beam", self.existing_ids)
        self.existing_ids.append(beam.identifier)
        if not hasattr(self, "beams"):
            self.beams = []
        self.beams.append(beam)

        self.drawing_beam = False
        self.beam_start = None
        self.beam_preview_end = None
        self.beam_snap_label = None
        self.selected_items = [{"type": "beam", "object": beam}]
        self.save_state()
        self.emit("selection-changed", self.selected_items)
        self.emit("content-changed")
        self.queue_draw()

    def _handle_beam_motion(self, x: float, y: float) -> None:
        pixels_per_inch = getattr(self.config, "PIXELS_PER_INCH", 2.0)
        mx, my = self.device_to_model(x, y, pixels_per_inch)
        ref = self.beam_start if getattr(self, "drawing_beam", False) else None
        snapped, snap_lbl = self._snap_beam_point(mx, my, ref_start=ref)
        self.beam_preview_end = snapped
        self.beam_snap_label = snap_lbl
        if getattr(self, "drawing_beam", False) and self.beam_start is not None:
            span = math.hypot(snapped[0] - self.beam_start[0], snapped[1] - self.beam_start[1])
            unit = getattr(getattr(self, "config", None), "MEASUREMENT_UNIT", "ft_in")
            fmt_fn = getattr(getattr(self, "converter", None), "format_length", None)
            span_txt = fmt_fn(span, unit) if callable(fmt_fn) else f'{span:.1f}"'
            snap_part = f" ({snap_lbl})" if snap_lbl else ""
            self.update_hint(f"Beam span: {span_txt}{snap_part} | Click end point | Esc to cancel")
        self.queue_draw()

    def _hit_test_beam_handle(
        self,
        beam: Beam,
        x_screen: float,
        y_screen: float,
        scale_t: float,
    ) -> Optional[str]:
        """Return ``'start'`` or ``'end'`` if ``(x_screen, y_screen)`` hits an endpoint handle."""
        if beam is None:
            return None
        hr = float(getattr(self, "handle_radius", 10) or 10)
        ox = float(getattr(self, "offset_x", 0.0) or 0.0)
        oy = float(getattr(self, "offset_y", 0.0) or 0.0)
        for key, pt in (("start", beam.start), ("end", beam.end)):
            sx = pt[0] * scale_t + ox
            sy = pt[1] * scale_t + oy
            if math.hypot(x_screen - sx, y_screen - sy) <= hr:
                return key
        return None

    def flip_selected_beam_cantilevers(self) -> int:
        """Swap start/end cantilever overhangs (or start/end) on selected unlocked beams."""
        locked_fn = getattr(self, "is_object_on_locked_layer", None)
        changed = 0
        for item in getattr(self, "selected_items", []) or []:
            if item.get("type") != "beam":
                continue
            beam = item.get("object")
            if beam is None:
                continue
            is_locked = (
                bool(locked_fn(beam))
                if callable(locked_fn)
                else bool(getattr(beam, "locked", False))
            )
            if is_locked:
                continue
            cs = float(getattr(beam, "cantilever_start", 0.0) or 0.0)
            ce = float(getattr(beam, "cantilever_end", 0.0) or 0.0)
            if abs(cs - ce) > 1e-6:
                beam.cantilever_start, beam.cantilever_end = ce, cs
            else:
                beam.start, beam.end = beam.end, beam.start
            changed += 1
        if changed:
            self.save_state()
            self.emit("selection-changed", self.selected_items)
            self.emit("content-changed")
            self.queue_draw()
        return changed

    def align_selected_beams_to_ceiling(self) -> int:
        """Set bottom elevation of selected unlocked beams flush to the level ceiling."""
        locked_fn = getattr(self, "is_object_on_locked_layer", None)
        lvl_h = self._default_beam_level_height()
        changed = 0
        for item in getattr(self, "selected_items", []) or []:
            if item.get("type") != "beam":
                continue
            beam = item.get("object")
            if beam is None:
                continue
            is_locked = (
                bool(locked_fn(beam))
                if callable(locked_fn)
                else bool(getattr(beam, "locked", False))
            )
            if is_locked:
                continue
            beam.elevation = max(0.0, lvl_h - max(1.0, float(getattr(beam, "depth", 11.25))))
            changed += 1
        if changed:
            self.save_state()
            self.emit("selection-changed", self.selected_items)
            self.emit("content-changed")
            self.queue_draw()
        return changed
