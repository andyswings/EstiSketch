"""Canvas mixin for interactive chained railing/guardrail placement and editing."""

from __future__ import annotations

import math
from typing import Optional, Tuple

from ..components import Railing
from ..geometry.railings import snap_railing_endpoint
from ..measurement_utils import MeasurementConverter


class CanvasRailingMixin:
    """Interactive 2D placement and editing actions for :class:`Railing` objects."""

    def _init_railing_state(self) -> None:
        self.railings: list[Railing] = []
        self.active_railing_style: str = "baluster"
        self.active_railing_material: str = "wood"
        self.active_railing_height: float = 36.0
        self.active_railing_elevation: float = 0.0
        self.active_railing_width: float = 3.5
        self.active_railing_post_size: float = 3.5
        self.active_railing_post_spacing: float = 72.0
        self.active_railing_baluster_spacing: float = 4.0
        self.active_railing_bottom_clearance: float = 3.5
        self.drawing_railing: bool = False
        self.railing_start: Optional[Tuple[float, float]] = None
        self.railing_preview_end: Optional[Tuple[float, float]] = None
        self.railing_snap_label: Optional[str] = None
        self._railing_chain_count: int = 0
        self.editing_railing: Optional[Railing] = None
        self.editing_railing_handle: Optional[str] = None
        self.dragging_railing: Optional[Railing] = None
        self.dragging_railings: Optional[
            list[tuple[Railing, Tuple[float, float], Tuple[float, float]]]
        ] = None
        self.railing_drag_start_model: Optional[Tuple[float, float]] = None

    def _reset_railing_interaction_state(self) -> None:
        self.drawing_railing = False
        self.railing_start = None
        self.railing_preview_end = None
        self.railing_snap_label = None
        inline = getattr(self, "inline_measure", None)
        if inline is not None and hasattr(inline, "clear"):
            inline.clear()
        self._railing_chain_count = 0
        self.editing_railing = None
        self.editing_railing_handle = None
        self.dragging_railing = None
        self.dragging_railings = None
        self.railing_drag_start_model = None

    def _snap_railing_point(
        self,
        model_x: float,
        model_y: float,
        ref_start: Optional[Tuple[float, float]] = None,
    ) -> tuple[Tuple[float, float], Optional[str]]:
        """Snap a railing endpoint to railings, columns, walls, deck/slab edges, or grid."""
        sm = getattr(self, "snap_manager", None)
        if sm is not None and not getattr(sm, "snap_enabled", True):
            return ((float(model_x), float(model_y)), None)

        walls = [w for ws in getattr(self, "wall_sets", []) for w in ws]
        columns = list(getattr(self, "columns", []) or [])
        railings = list(getattr(self, "railings", []) or [])
        rooms = list(getattr(self, "rooms", []) or [])
        zoom = max(0.25, float(getattr(self, "zoom", 1.0) or 1.0))
        snap_tol = max(6.0, 10.0 / zoom)

        pt, snap_lbl = snap_railing_endpoint(
            model_x,
            model_y,
            columns=columns,
            walls=walls,
            railings=railings,
            rooms=rooms,
            tolerance=snap_tol,
        )
        if snap_lbl is not None:
            return (pt, snap_lbl)

        if sm is not None:
            rx, ry = ref_start if ref_start is not None else (model_x, model_y)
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
            lbl = str(snap_kind) if snap_kind and snap_kind != "none" else None
            return ((float(snapped[0]), float(snapped[1])), lbl)

        return ((float(model_x), float(model_y)), None)

    def _finish_railing_chain(self) -> None:
        """End an in-progress chained railing run without discarding placed segments."""
        self.drawing_railing = False
        self.railing_start = None
        self.railing_preview_end = None
        self.railing_snap_label = None
        inline = getattr(self, "inline_measure", None)
        if inline is not None and hasattr(inline, "clear"):
            inline.clear()
        self._railing_chain_count = 0
        self.update_hint(
            "Click railing start point (snaps to deck/slab edges, columns, walls) | Esc to cancel"
        )
        self.queue_draw()

    def _handle_railing_click(self, n_press: int, x: float, y: float) -> None:
        if n_press == 2 and getattr(self, "drawing_railing", False):
            self._finish_railing_chain()
            return
        if n_press != 1:
            return

        pixels_per_inch = getattr(self.config, "PIXELS_PER_INCH", 2.0)
        mx, my = self.device_to_model(x, y, pixels_per_inch)

        start_pt = getattr(self, "railing_start", None)
        if not getattr(self, "drawing_railing", False) or start_pt is None:
            snapped, snap_lbl = self._snap_railing_point(mx, my)
            self.drawing_railing = True
            self.railing_start = snapped
            self.railing_preview_end = snapped
            self.railing_snap_label = snap_lbl
            self._railing_chain_count = 0
            self.update_hint(
                "Click next railing corner | Right-click / double-click / Esc to finish run"
            )
            if hasattr(self, "emit"):
                self.emit("tool-state-changed")
            self.queue_draw()
            return

        end_pt, _ = self._snap_railing_point(mx, my, ref_start=start_pt)
        self._commit_railing_segment(start_pt, end_pt)

    def _commit_railing_segment(
        self,
        start_pt: Tuple[float, float],
        end_pt: Tuple[float, float],
    ) -> bool:
        """Create and commit a railing segment between ``start_pt`` and ``end_pt`` in inches."""
        span = math.hypot(end_pt[0] - start_pt[0], end_pt[1] - start_pt[1])
        if span < 1.0:
            self.update_hint("Move cursor at least 1\" from start point (or right-click to finish).")
            return False

        if hasattr(self, "save_state") and not getattr(self, "undo_stack", None):
            self.save_state()

        inc_start = getattr(self, "_railing_chain_count", 0) == 0
        railing = Railing(
            start=start_pt,
            end=end_pt,
            height=float(getattr(self, "active_railing_height", 36.0) or 36.0),
            elevation=float(getattr(self, "active_railing_elevation", 0.0) or 0.0),
            rail_width=float(getattr(self, "active_railing_width", 3.5) or 3.5),
            post_size=float(getattr(self, "active_railing_post_size", 3.5) or 3.5),
            post_spacing=float(
                getattr(self, "active_railing_post_spacing", 72.0) or 72.0
            ),
            baluster_spacing=float(
                getattr(self, "active_railing_baluster_spacing", 4.0) or 4.0
            ),
            bottom_clearance=float(
                getattr(self, "active_railing_bottom_clearance", 3.5) or 3.5
            ),
            style=str(getattr(self, "active_railing_style", "baluster") or "baluster"),
            material=str(getattr(self, "active_railing_material", "wood") or "wood"),
            include_start_post=inc_start,
            include_end_post=True,
            layer_id=getattr(self, "active_layer_id", ""),
        )
        railing.identifier = self.generate_identifier("railing", self.existing_ids)
        self.existing_ids.append(railing.identifier)
        if not hasattr(self, "railings"):
            self.railings = []
        self.railings.append(railing)

        self.drawing_railing = True
        self.railing_start = end_pt
        self.railing_preview_end = end_pt
        self.railing_snap_label = None
        self._railing_chain_count = getattr(self, "_railing_chain_count", 0) + 1
        inline = getattr(self, "inline_measure", None)
        if inline is not None and hasattr(inline, "clear"):
            inline.clear()
        self.selected_items = [{"type": "railing", "object": railing}]
        self.save_state()
        self.emit("selection-changed", self.selected_items)
        self.emit("content-changed")
        self.emit("tool-state-changed")
        self.update_hint(
            "Placed railing segment — click next corner or right-click / Esc to finish run"
        )
        self.queue_draw()
        return True

    def _handle_railing_motion(self, x: float, y: float) -> None:
        pixels_per_inch = getattr(self.config, "PIXELS_PER_INCH", 2.0)
        mx, my = self.device_to_model(x, y, pixels_per_inch)
        ref = self.railing_start if getattr(self, "drawing_railing", False) else None
        snapped, snap_lbl = self._snap_railing_point(mx, my, ref_start=ref)
        self.railing_preview_end = snapped
        self.railing_snap_label = snap_lbl
        if getattr(self, "drawing_railing", False) and self.railing_start is not None:
            span = math.hypot(
                snapped[0] - self.railing_start[0],
                snapped[1] - self.railing_start[1],
            )
            span_txt = MeasurementConverter.format_measurement(span)
            snap_part = f" ({snap_lbl})" if snap_lbl else ""
            self.update_hint(
                f"Railing run: {span_txt}{snap_part} | Click next corner | Right-click / Esc to end"
            )
        self.queue_draw()

    def _hit_test_railing_handle(
        self,
        railing: Railing,
        x_screen: float,
        y_screen: float,
        scale_t: float,
    ) -> Optional[str]:
        """Return ``'start'`` or ``'end'`` if ``(x_screen, y_screen)`` hits an endpoint handle."""
        if railing is None:
            return None
        hr = float(getattr(self, "handle_radius", 10) or 10)
        ox = float(getattr(self, "offset_x", 0.0) or 0.0)
        oy = float(getattr(self, "offset_y", 0.0) or 0.0)
        for key, pt in (("start", railing.start), ("end", railing.end)):
            sx = pt[0] * scale_t + ox
            sy = pt[1] * scale_t + oy
            if math.hypot(x_screen - sx, y_screen - sy) <= hr:
                return key
        return None

    def flip_selected_railings(self) -> int:
        """Swap start/end points and endpoint posts on selected unlocked railings."""
        locked_fn = getattr(self, "is_object_on_locked_layer", None)
        changed = 0
        for item in getattr(self, "selected_items", []) or []:
            if item.get("type") != "railing":
                continue
            railing = item.get("object")
            if railing is None:
                continue
            is_locked = (
                bool(locked_fn(railing))
                if callable(locked_fn)
                else bool(getattr(railing, "locked", False))
            )
            if is_locked:
                continue
            if hasattr(self, "save_state") and not getattr(self, "undo_stack", None) and changed == 0:
                self.save_state()
            railing.start, railing.end = railing.end, railing.start
            railing.include_start_post, railing.include_end_post = (
                bool(getattr(railing, "include_end_post", True)),
                bool(getattr(railing, "include_start_post", True)),
            )
            changed += 1
        if changed:
            self.save_state()
            self.emit("selection-changed", self.selected_items)
            self.emit("content-changed")
            self.queue_draw()
        return changed
