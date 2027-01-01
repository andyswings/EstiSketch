"""2D Cairo renderer for structural/architectural beams, previews, and selection handles."""

from __future__ import annotations

import math
from typing import Any

import cairo

from ..geometry.beams import (
    beam_axis_frame,
    beam_effective_endpoints,
    beam_world_corners,
    format_beam_callout,
)
from ..measurement_utils import MeasurementConverter
from .canvas_themes import adapt_ink_color, resolve_canvas_palette
from .label_utils import upright_angle
from .stroke_utils import resolve_stroke_width

BEAM_PALETTE: dict[str, tuple[float, float, float]] = {
    "wood": (0.76, 0.56, 0.34),
    "lvl": (0.82, 0.62, 0.28),
    "glulam": (0.72, 0.46, 0.22),
    "cedar": (0.70, 0.40, 0.24),
    "painted_wood": (0.88, 0.87, 0.84),
    "steel": (0.42, 0.50, 0.60),
    "concrete": (0.68, 0.68, 0.66),
}


def _beam_rgb(beam: Any) -> tuple[float, float, float]:
    custom = getattr(beam, "color", None)
    if isinstance(custom, (tuple, list)) and len(custom) >= 3:
        return (float(custom[0]), float(custom[1]), float(custom[2]))
    mat = str(getattr(beam, "material", "wood") or "wood").lower()
    return BEAM_PALETTE.get(mat, BEAM_PALETTE["wood"])


def _draw_single_beam(
    canvas: Any,
    cr: cairo.Context,
    beam: Any,
    zoom_transform: float,
    stroke_w: float,
    alpha: float = 1.0,
    printing: bool = False,
) -> None:
    span, (ux, uy), (nx, ny) = beam_axis_frame(beam.start, beam.end)
    if span <= 1e-4:
        return
    inv_z = 1.0 if printing else 1.0 / max(0.05, float(zoom_transform or 1.0))
    scale_dash = 0.5 if printing else inv_z

    eff_start, eff_end = beam_effective_endpoints(beam)
    corners = beam_world_corners(beam)
    r, g, b = _beam_rgb(beam)
    beam_type = str(getattr(beam, "beam_type", "load_bearing") or "load_bearing").lower()
    is_decorative = beam_type == "decorative"
    cs = max(0.0, float(getattr(beam, "cantilever_start", 0.0) or 0.0))
    ce = max(0.0, float(getattr(beam, "cantilever_end", 0.0) or 0.0))
    hw = max(0.5, float(getattr(beam, "width", 5.5) or 5.5) * 0.5)

    palette = None
    get_pal = getattr(canvas, "get_2d_palette", None)
    if callable(get_pal):
        palette = get_pal(printing=printing)
    elif canvas is not None:
        palette = resolve_canvas_palette(
            getattr(canvas, "config", None),
            printing=printing,
            system_dark=bool(getattr(canvas, "_system_dark_mode", False)),
        )
    edge_rgb = adapt_ink_color((0.14, 0.14, 0.18), palette) if palette is not None else (0.14, 0.14, 0.18)
    center_rgb = adapt_ink_color((0.18, 0.18, 0.24), palette) if palette is not None else (0.18, 0.18, 0.24)
    tick_rgb = adapt_ink_color((0.75, 0.32, 0.12), palette) if palette is not None else (0.75, 0.32, 0.12)
    text_rgb = adapt_ink_color((0.10, 0.10, 0.14), palette) if palette is not None else (0.10, 0.10, 0.14)

    cr.save()
    try:
        # Subtle translucent overhead footprint fill
        cr.move_to(corners[0][0], corners[0][1])
        for pt in corners[1:]:
            cr.line_to(pt[0], pt[1])
        cr.close_path()
        fill_alpha = alpha * (0.20 if is_decorative else 0.30)
        cr.set_source_rgba(r, g, b, fill_alpha)
        cr.fill_preserve()

        # Dashed architectural overhead beam perimeter
        dash_len = 5.0 * scale_dash if is_decorative else 7.0 * scale_dash
        gap_len = 4.0 * scale_dash if is_decorative else 3.0 * scale_dash
        cr.set_dash([dash_len, gap_len])
        edge_w = stroke_w * (0.9 if is_decorative else 1.25)
        cr.set_line_width(edge_w)
        cr.set_source_rgba(*edge_rgb, alpha * (0.75 if is_decorative else 0.92))
        cr.stroke()

        # Centerline dash-dot along full effective span
        cr.set_dash([9.0 * scale_dash, 3.5 * scale_dash, 2.0 * scale_dash, 3.5 * scale_dash])
        cr.set_line_width(stroke_w * 0.65)
        cr.set_source_rgba(*center_rgb, alpha * 0.60)
        cr.move_to(eff_start[0], eff_start[1])
        cr.line_to(eff_end[0], eff_end[1])
        cr.stroke()

        # Bearing line ticks + overhang highlight when cantilevered
        cr.set_dash([])
        tick_hw = hw + (1.5 * scale_dash)
        if cs > 1e-3:
            sx, sy = beam.start
            cr.set_source_rgba(*tick_rgb, alpha * 0.85)
            cr.set_line_width(stroke_w * 1.1)
            cr.move_to(sx - nx * tick_hw, sy - ny * tick_hw)
            cr.line_to(sx + nx * tick_hw, sy + ny * tick_hw)
            cr.stroke()
        if ce > 1e-3:
            ex, ey = beam.end
            cr.set_source_rgba(*tick_rgb, alpha * 0.85)
            cr.set_line_width(stroke_w * 1.1)
            cr.move_to(ex - nx * tick_hw, ey - ny * tick_hw)
            cr.line_to(ex + nx * tick_hw, ey + ny * tick_hw)
            cr.stroke()

        # Architectural beam callout centered along effective span
        if getattr(beam, "show_label", True) and alpha >= 0.7:
            callout = format_beam_callout(beam)
            total_len = span + cs + ce
            mid_x = 0.5 * (eff_start[0] + eff_end[0])
            mid_y = 0.5 * (eff_start[1] + eff_end[1])
            font_sz = max(3.5, min(7.0, 10.5 * scale_dash))
            cr.save()
            try:
                cr.select_font_face("Sans", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
                cr.set_font_size(font_sz)
                ext = cr.text_extents(callout)
                if total_len >= ext.width + 4.0 * scale_dash:
                    angle = upright_angle(math.atan2(uy, ux))
                    offset_n = hw + font_sz * 0.55
                    # Place label on the readable side of centerline (flipped upright normal)
                    lnx, lny = -math.sin(angle), math.cos(angle)
                    tx = mid_x - lnx * offset_n
                    ty = mid_y - lny * offset_n
                    cr.translate(tx, ty)
                    cr.rotate(angle)
                    cr.set_source_rgba(*text_rgb, alpha * 0.92)
                    cr.move_to(-ext.width * 0.5, ext.height * 0.35)
                    cr.show_text(callout)
                    cr.new_path()
            finally:
                cr.restore()
    finally:
        cr.restore()


def draw_beam_selection_overlay(
    canvas: Any,
    cr: cairo.Context,
    beam: Any,
    zoom_transform: float,
) -> None:
    """Draw selection outline and draggable start/end handles for a selected ``Beam``."""
    if beam is None:
        return
    inv_z = 1.0 / max(0.05, float(zoom_transform or 1.0))
    corners = beam_world_corners(beam)
    handle_r = max(1.5, float(getattr(canvas, "handle_radius", 10) or 10) * 0.45) * inv_z

    cr.save()
    try:
        cr.move_to(corners[0][0], corners[0][1])
        for pt in corners[1:]:
            cr.line_to(pt[0], pt[1])
        cr.close_path()
        cr.set_source_rgba(0.10, 0.55, 0.78, 0.18)
        cr.fill_preserve()
        cr.set_source_rgba(0.05, 0.45, 0.75, 0.95)
        cr.set_line_width(2.0 * inv_z)
        cr.stroke()

        in_group = bool(
            hasattr(canvas, "is_object_in_group") and canvas.is_object_in_group(beam)
        )
        locked_fn = getattr(canvas, "is_object_on_locked_layer", None)
        is_locked = (
            bool(locked_fn(beam))
            if callable(locked_fn)
            else bool(getattr(beam, "locked", False))
        )
        sel_len = len(getattr(canvas, "selected_items", []) or [])
        if sel_len == 1 and not in_group and not is_locked:
            for pt in (beam.start, beam.end):
                cr.set_source_rgba(0.20, 0.75, 0.95, 1.0)
                cr.new_sub_path()
                cr.arc(pt[0], pt[1], handle_r, 0.0, 2.0 * math.pi)
                cr.fill_preserve()
                cr.set_source_rgba(0.0, 0.0, 0.0, 1.0)
                cr.set_line_width(1.2 * inv_z)
                cr.stroke()
    finally:
        cr.restore()


def _draw_beam_preview(
    canvas: Any,
    cr: cairo.Context,
    zoom_transform: float,
    stroke_w: float,
) -> None:
    if getattr(canvas, "tool_mode", None) != "add_beam":
        return
    inv_z = 1.0 / max(0.05, float(zoom_transform or 1.0))

    if getattr(canvas, "drawing_beam", False):
        start = getattr(canvas, "beam_start", None)
        end = getattr(canvas, "beam_preview_end", None)
        if start is None or end is None:
            return
        span = math.hypot(end[0] - start[0], end[1] - start[1])
        if span >= 0.5:
            from ..components import Beam

            cs = float(getattr(canvas, "active_beam_cantilever_start", 0.0) or 0.0)
            ce = float(getattr(canvas, "active_beam_cantilever_end", 0.0) or 0.0)
            beam_type = str(getattr(canvas, "active_beam_type", "load_bearing") or "load_bearing")
            if beam_type == "cantilever" and cs == 0.0 and ce == 0.0:
                ce = 24.0
            temp = Beam(
                start=start,
                end=end,
                width=float(getattr(canvas, "active_beam_width", 5.5) or 5.5),
                depth=float(getattr(canvas, "active_beam_depth", 11.25) or 11.25),
                beam_type=beam_type,
                material=str(getattr(canvas, "active_beam_material", "wood") or "wood"),
                profile=str(getattr(canvas, "active_beam_profile", "rectangular") or "rectangular"),
                cantilever_start=cs,
                cantilever_end=ce,
                show_label=False,
            )
            _draw_single_beam(canvas, cr, temp, zoom_transform, stroke_w, alpha=0.55)

            # Live span pill near midpoint
            mid_x = 0.5 * (start[0] + end[0])
            mid_y = 0.5 * (start[1] + end[1]) - (14.0 * inv_z)
            label = MeasurementConverter.format_measurement(span)
            snap_lbl = getattr(canvas, "beam_snap_label", None)
            if snap_lbl:
                label = f"{label} ({snap_lbl})"
            cr.save()
            try:
                cr.select_font_face("Sans", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
                cr.set_font_size(11.0 * inv_z)
                ext = cr.text_extents(label)
                pad = 4.0 * inv_z
                bw = ext.width + 2.0 * pad
                bh = ext.height + 2.0 * pad
                cr.set_source_rgba(0.10, 0.14, 0.20, 0.85)
                cr.rectangle(mid_x - bw * 0.5, mid_y - bh * 0.5, bw, bh)
                cr.fill()
                cr.set_source_rgba(1.0, 1.0, 1.0, 0.96)
                cr.move_to(mid_x - ext.width * 0.5, mid_y + ext.height * 0.35)
                cr.show_text(label)
                cr.new_path()
            finally:
                cr.restore()
    else:
        cursor = getattr(canvas, "beam_preview_end", None)
        if cursor is None:
            return
        cr.save()
        try:
            r = 6.0 * inv_z
            cr.set_source_rgba(0.12, 0.58, 0.88, 0.9)
            cr.set_line_width(1.5 * inv_z)
            cr.new_path()
            cr.arc(cursor[0], cursor[1], r, 0.0, 2.0 * math.pi)
            cr.stroke()
        finally:
            cr.restore()


def draw_beams(
    canvas: Any,
    cr: cairo.Context,
    zoom_transform: float,
    pixels_per_inch: float = 2.0,
    printing: bool = False,
) -> None:
    """Draw all visible beams and live placement previews when editing."""
    stroke_w = resolve_stroke_width(canvas, "fixture", pixels_per_inch, zoom_transform)
    visible_fn = getattr(canvas, "is_object_on_visible_layer", None)
    opacity_fn = getattr(canvas, "get_object_opacity", None)

    for beam in getattr(canvas, "beams", []) or []:
        if getattr(beam, "visible", True) is False:
            continue
        if callable(visible_fn) and not visible_fn(beam):
            continue
        opacity = float(opacity_fn(beam)) if callable(opacity_fn) else 1.0
        _draw_single_beam(
            canvas,
            cr,
            beam,
            zoom_transform,
            stroke_w,
            alpha=opacity,
            printing=printing,
        )

    if not printing:
        _draw_beam_preview(canvas, cr, zoom_transform, stroke_w)
