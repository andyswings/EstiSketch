"""2D Cairo renderer for structural/architectural columns, previews, and constraints."""

from __future__ import annotations

import math
from typing import Any

import cairo

from ..geometry.columns import get_door_anchor_frame
from .canvas_themes import adapt_ink_color, resolve_canvas_palette
from .stroke_utils import resolve_stroke_width

COLUMN_PALETTE: dict[str, tuple[float, float, float]] = {
    "wood": (0.76, 0.58, 0.36),
    "painted_wood": (0.93, 0.92, 0.89),
    "cedar": (0.70, 0.42, 0.25),
    "steel": (0.48, 0.55, 0.62),
    "concrete": (0.72, 0.72, 0.70),
    "brick": (0.68, 0.34, 0.27),
    "stone": (0.66, 0.63, 0.58),
}


def _column_rgb(col: Any) -> tuple[float, float, float]:
    custom = getattr(col, "color", None)
    if isinstance(custom, (tuple, list)) and len(custom) >= 3:
        return (float(custom[0]), float(custom[1]), float(custom[2]))
    mat = str(getattr(col, "material", "wood") or "wood").lower()
    return COLUMN_PALETTE.get(mat, COLUMN_PALETTE["wood"])


def _draw_single_column(
    cr: cairo.Context,
    col: Any,
    stroke_w: float,
    alpha: float = 1.0,
    palette: Any = None,
) -> None:
    shape = str(getattr(col, "shape", "square") or "square").lower()
    w = max(0.5, float(getattr(col, "width", 5.5) or 5.5))
    d = w if shape in ("square", "round") else max(0.5, float(getattr(col, "depth", w) or w))
    r, g, b = _column_rgb(col)
    border_rgb = (
        adapt_ink_color((0.15, 0.15, 0.18), palette)
        if palette is not None
        else (0.15, 0.15, 0.18)
    )

    cr.save()
    try:
        cr.translate(float(col.x), float(col.y))
        if shape != "round":
            cr.rotate(math.radians(float(getattr(col, "rotation", 0.0) or 0.0)))

        if shape == "round":
            rad = w / 2.0
            cr.arc(0.0, 0.0, rad, 0.0, 2.0 * math.pi)
            cr.set_source_rgba(r, g, b, alpha * 0.85)
            cr.fill_preserve()
            cr.set_source_rgba(*border_rgb, alpha)
            cr.set_line_width(stroke_w)
            cr.stroke()

            # Architectural center crosshair inside round post
            cross = rad * 0.6
            cr.set_source_rgba(0.15, 0.15, 0.18, alpha * 0.65)
            cr.set_line_width(stroke_w * 0.7)
            cr.move_to(-cross, 0.0)
            cr.line_to(cross, 0.0)
            cr.move_to(0.0, -cross)
            cr.line_to(0.0, cross)
            cr.stroke()
        else:
            hw, hd = w / 2.0, d / 2.0
            cr.rectangle(-hw, -hd, w, d)
            cr.set_source_rgba(r, g, b, alpha * 0.85)
            cr.fill_preserve()
            cr.set_source_rgba(*border_rgb, alpha)
            cr.set_line_width(stroke_w)
            cr.stroke()

            # Diagonal X architectural post mark
            cr.set_source_rgba(0.15, 0.15, 0.18, alpha * 0.55)
            cr.set_line_width(stroke_w * 0.65)
            cr.move_to(-hw, -hd)
            cr.line_to(hw, hd)
            cr.move_to(-hw, hd)
            cr.line_to(hw, -hd)
            cr.stroke()
    finally:
        cr.restore()


def _draw_constraint_overlays(
    canvas: Any,
    cr: cairo.Context,
    zoom_transform: float,
) -> None:
    constraints = getattr(canvas, "column_constraints", None) or []
    if not constraints:
        return
    selected = getattr(canvas, "selected_items", None) or []
    selected_col_ids: set[str] = set()
    selected_anchor_ids: set[str] = set()
    for item in selected:
        if not isinstance(item, dict):
            continue
        itype = item.get("type")
        obj = item.get("object")
        if itype == "column" and obj is not None:
            cid = getattr(obj, "identifier", "")
            if cid:
                selected_col_ids.add(cid)
        elif itype in ("door", "window") and isinstance(obj, tuple) and len(obj) >= 2:
            aid = getattr(obj[1], "identifier", "")
            if aid:
                selected_anchor_ids.add(aid)

    if not selected_col_ids and not selected_anchor_ids:
        return

    cols_by_id = {
        getattr(c, "identifier", ""): c
        for c in (getattr(canvas, "columns", []) or [])
        if getattr(c, "identifier", "")
    }
    inv_z = 1.0 / max(0.05, float(zoom_transform or 1.0))

    for c in constraints:
        if not any((
            c.anchor_id in selected_anchor_ids,
            c.column_a_id in selected_col_ids,
            c.column_b_id in selected_col_ids,
        )):
            continue
        col_a = cols_by_id.get(c.column_a_id)
        col_b = cols_by_id.get(c.column_b_id)
        if col_a is None or col_b is None:
            continue
        frame = get_door_anchor_frame(canvas, c.anchor_id)
        if frame is None:
            continue
        center = frame[0]

        cr.save()
        try:
            cr.set_source_rgba(0.04, 0.58, 0.56, 0.90)
            cr.set_line_width(1.6 * inv_z)
            cr.set_dash([5.0 * inv_z, 3.0 * inv_z])
            cr.move_to(col_a.x, col_a.y)
            cr.line_to(center[0], center[1])
            cr.line_to(col_b.x, col_b.y)
            cr.stroke()

            cr.set_dash([])
            d = 3.8 * inv_z
            cr.move_to(center[0], center[1] - d)
            cr.line_to(center[0] + d, center[1])
            cr.line_to(center[0], center[1] + d)
            cr.line_to(center[0] - d, center[1])
            cr.close_path()
            cr.fill()
        finally:
            cr.restore()


def draw_column_selection_overlay(
    canvas: Any,
    cr: cairo.Context,
    col: Any,
    zoom_transform: float,
) -> None:
    """Draw selection highlight and rotation handle for a selected ``Column``."""
    if col is None:
        return
    inv_z = 1.0 / max(0.05, float(zoom_transform or 1.0))
    shape = str(getattr(col, "shape", "square") or "square").lower()
    w = max(0.5, float(getattr(col, "width", 5.5) or 5.5))
    handle_radius = max(1.0, float(getattr(canvas, "handle_radius", 15) or 15) * 0.35) * inv_z

    cr.save()
    try:
        if shape == "round":
            cr.arc(col.x, col.y, w / 2.0, 0.0, 2.0 * math.pi)
            cr.set_source_rgba(0.10, 0.55, 0.78, 0.24)
            cr.fill_preserve()
            cr.set_source_rgba(0.05, 0.45, 0.75, 0.95)
            cr.set_line_width(2.0 * inv_z)
            cr.stroke()
        else:
            corners = col.world_corners()
            cr.move_to(corners[0][0], corners[0][1])
            for pt in corners[1:]:
                cr.line_to(pt[0], pt[1])
            cr.close_path()
            cr.set_source_rgba(0.10, 0.55, 0.78, 0.24)
            cr.fill_preserve()
            cr.set_source_rgba(0.05, 0.45, 0.75, 0.95)
            cr.set_line_width(2.0 * inv_z)
            cr.stroke()

            in_group = bool(
                hasattr(canvas, "is_object_in_group") and canvas.is_object_in_group(col)
            )
            locked_fn = getattr(canvas, "is_object_on_locked_layer", None)
            is_locked = (
                bool(locked_fn(col))
                if callable(locked_fn)
                else bool(getattr(col, "locked", False))
            )
            sel_len = len(getattr(canvas, "selected_items", []) or [])
            if sel_len == 1 and not in_group and not is_locked:
                front_mid = (
                    0.5 * (corners[2][0] + corners[3][0]),
                    0.5 * (corners[2][1] + corners[3][1]),
                )
                rad = math.radians(float(getattr(col, "rotation", 0.0) or 0.0))
                hx = front_mid[0] - math.sin(rad) * (12.0 * inv_z)
                hy = front_mid[1] + math.cos(rad) * (12.0 * inv_z)
                cr.set_source_rgba(0.05, 0.45, 0.75, 0.9)
                cr.set_line_width(1.5 * inv_z)
                cr.move_to(front_mid[0], front_mid[1])
                cr.line_to(hx, hy)
                cr.stroke()

                cr.set_source_rgba(0.2, 0.75, 0.95, 1.0)
                cr.arc(hx, hy, handle_radius, 0.0, 2.0 * math.pi)
                cr.fill_preserve()
                cr.set_source_rgba(0.0, 0.0, 0.0, 1.0)
                cr.set_line_width(1.0 * inv_z)
                cr.stroke()
    finally:
        cr.restore()


def draw_columns(
    canvas: Any,
    cr: cairo.Context,
    zoom_transform: float,
    pixels_per_inch: float = 2.0,
    printing: bool = False,
) -> None:
    """Draw all visible columns, plus placement ghosts and constraint overlays when editing."""
    stroke_w = resolve_stroke_width(canvas, "fixture", pixels_per_inch, zoom_transform)
    visible_fn = getattr(canvas, "is_object_on_visible_layer", None)
    opacity_fn = getattr(canvas, "get_object_opacity", None)
    get_pal = getattr(canvas, "get_2d_palette", None)
    palette = (
        get_pal(printing=printing)
        if callable(get_pal)
        else resolve_canvas_palette(
            getattr(canvas, "config", None),
            printing=printing,
            system_dark=bool(getattr(canvas, "_system_dark_mode", False)),
        )
    )

    for col in getattr(canvas, "columns", []) or []:
        if getattr(col, "visible", True) is False:
            continue
        if callable(visible_fn) and not visible_fn(col):
            continue
        opacity = float(opacity_fn(col)) if callable(opacity_fn) else 1.0
        _draw_single_column(cr, col, stroke_w, alpha=opacity, palette=palette)

    if printing:
        return

    tool_mode = getattr(canvas, "tool_mode", None)
    if tool_mode == "add_column":
        ghost = getattr(canvas, "column_ghost", None)
        if ghost is not None:
            _draw_single_column(cr, ghost, stroke_w, alpha=0.45, palette=palette)

    if tool_mode == "add_column_array":
        edge = getattr(canvas, "column_array_hover_edge", None)
        if edge is not None:
            inv_z = 1.0 / max(0.05, float(zoom_transform or 1.0))
            cr.save()
            try:
                cr.set_source_rgba(0.08, 0.62, 0.85, 0.85)
                cr.set_line_width(3.0 * inv_z)
                cr.move_to(edge.start[0], edge.start[1])
                cr.line_to(edge.end[0], edge.end[1])
                cr.stroke()
            finally:
                cr.restore()
        for preview_col in getattr(canvas, "column_array_preview", []) or []:
            _draw_single_column(cr, preview_col, stroke_w, alpha=0.45)

    _draw_constraint_overlays(canvas, cr, zoom_transform)
