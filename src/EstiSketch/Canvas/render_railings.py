"""2D Cairo renderer for standalone railings/guardrails, previews, and handles."""

from __future__ import annotations

import math
from typing import Any

import cairo

from ..geometry.railings import (
    compute_railing_post_positions,
    format_railing_callout,
    railing_axis_frame,
    railing_world_corners,
)
from ..measurement_utils import MeasurementConverter
from .canvas_themes import adapt_ink_color, resolve_canvas_palette
from .label_utils import upright_angle
from .stroke_utils import resolve_stroke_width

RAILING_PALETTE: dict[str, tuple[float, float, float]] = {
    "wood": (0.72, 0.52, 0.32),
    "cedar": (0.68, 0.38, 0.22),
    "painted_wood": (0.90, 0.89, 0.86),
    "metal": (0.24, 0.26, 0.30),
    "aluminum": (0.58, 0.62, 0.68),
    "vinyl": (0.92, 0.92, 0.90),
}


def _railing_rgb(railing: Any) -> tuple[float, float, float]:
    custom = getattr(railing, "color", None)
    if isinstance(custom, (tuple, list)) and len(custom) >= 3:
        return (float(custom[0]), float(custom[1]), float(custom[2]))
    mat = str(getattr(railing, "material", "wood") or "wood").lower()
    return RAILING_PALETTE.get(mat, RAILING_PALETTE["wood"])


def _draw_single_railing(
    cr: cairo.Context,
    railing: Any,
    zoom_transform: float,
    stroke_w: float,
    alpha: float = 1.0,
    printing: bool = False,
    palette: Any = None,
) -> None:
    span, (ux, uy), (nx, ny) = railing_axis_frame(railing.start, railing.end)
    if span <= 1e-4:
        return
    inv_z = 1.0 if printing else 1.0 / max(0.05, float(zoom_transform or 1.0))
    scale_dash = 0.5 if printing else inv_z

    sx, sy = float(railing.start[0]), float(railing.start[1])
    ex, ey = float(railing.end[0]), float(railing.end[1])
    rw = max(1.5, float(getattr(railing, "rail_width", 3.5) or 3.5))
    hw = rw * 0.5
    ps = max(1.5, float(getattr(railing, "post_size", 3.5) or 3.5))
    hps = ps * 0.5
    style = str(getattr(railing, "style", "baluster") or "baluster").lower()
    r, g, b = _railing_rgb(railing)
    solid_edge_rgb = adapt_ink_color((0.12, 0.12, 0.15), palette) if palette is not None else (0.12, 0.12, 0.15)
    rail_edge_rgb = adapt_ink_color((0.14, 0.14, 0.18), palette) if palette is not None else (0.14, 0.14, 0.18)
    cable_rgb = adapt_ink_color((0.28, 0.34, 0.42), palette) if palette is not None else (0.28, 0.34, 0.42)
    baluster_rgb = adapt_ink_color((0.18, 0.18, 0.22), palette) if palette is not None else (0.18, 0.18, 0.22)
    post_edge_rgb = adapt_ink_color((0.10, 0.10, 0.12), palette) if palette is not None else (0.10, 0.10, 0.12)
    text_rgb = adapt_ink_color((0.10, 0.10, 0.14), palette) if palette is not None else (0.10, 0.10, 0.14)

    cr.save()
    try:
        # Rail body footprint between outer parallel edges
        p0 = (sx + nx * hw, sy + ny * hw)
        p1 = (ex + nx * hw, ey + ny * hw)
        p2 = (ex - nx * hw, ey - ny * hw)
        p3 = (sx - nx * hw, sy - ny * hw)

        cr.move_to(p0[0], p0[1])
        cr.line_to(p1[0], p1[1])
        cr.line_to(p2[0], p2[1])
        cr.line_to(p3[0], p3[1])
        cr.close_path()

        if style == "solid_half_wall":
            cr.set_source_rgba(r, g, b, alpha * 0.85)
            cr.fill_preserve()
            cr.set_source_rgba(*solid_edge_rgb, alpha * 0.95)
            cr.set_line_width(stroke_w * 1.2)
            cr.stroke()
        else:
            fill_alpha = alpha * (0.28 if style == "glass" else 0.45)
            cr.set_source_rgba(r, g, b, fill_alpha)
            cr.fill()

            # Parallel outer edges of the top rail
            cr.set_source_rgba(*rail_edge_rgb, alpha * 0.92)
            cr.set_line_width(stroke_w * 0.95)
            cr.move_to(p0[0], p0[1])
            cr.line_to(p1[0], p1[1])
            cr.move_to(p3[0], p3[1])
            cr.line_to(p2[0], p2[1])
            cr.stroke()

            # Style-specific architectural 2D centerline cues
            if style == "glass":
                cr.set_source_rgba(0.32, 0.72, 0.88, alpha * 0.75)
                cr.set_line_width(max(0.8, rw * 0.25))
                cr.move_to(sx, sy)
                cr.line_to(ex, ey)
                cr.stroke()
            elif style == "cable":
                cr.set_dash([3.0 * scale_dash, 2.5 * scale_dash])
                cr.set_source_rgba(*cable_rgb, alpha * 0.85)
                cr.set_line_width(stroke_w * 0.65)
                cr.move_to(sx, sy)
                cr.line_to(ex, ey)
                cr.stroke()
                cr.set_dash([])
            else:
                # Baluster / horizontal slat tick marks along centerline
                step = max(3.5, float(getattr(railing, "baluster_spacing", 4.0) or 4.0))
                if style == "horizontal_slat":
                    step = max(step, 8.0)
                count = int(span // step)
                if count >= 2:
                    cr.set_source_rgba(*baluster_rgb, alpha * 0.45)
                    cr.set_line_width(stroke_w * 0.55)
                    tick_hw = hw * 0.65
                    for i in range(1, count):
                        dist = i * step
                        cx = sx + ux * dist
                        cy = sy + uy * dist
                        cr.move_to(cx - nx * tick_hw, cy - ny * tick_hw)
                        cr.line_to(cx + nx * tick_hw, cy + ny * tick_hw)
                    cr.stroke()

        # Posts (rendered crisp & opaque above rails)
        posts = compute_railing_post_positions(railing)
        for px, py in posts:
            c0 = (px + ux * hps + nx * hps, py + uy * hps + ny * hps)
            c1 = (px - ux * hps + nx * hps, py - uy * hps + ny * hps)
            c2 = (px - ux * hps - nx * hps, py - uy * hps - ny * hps)
            c3 = (px + ux * hps - nx * hps, py + uy * hps - ny * hps)
            cr.move_to(c0[0], c0[1])
            cr.line_to(c1[0], c1[1])
            cr.line_to(c2[0], c2[1])
            cr.line_to(c3[0], c3[1])
            cr.close_path()
            cr.set_source_rgba(r, g, b, alpha)
            cr.fill_preserve()
            cr.set_source_rgba(*post_edge_rgb, alpha)
            cr.set_line_width(stroke_w * 0.9)
            cr.stroke()

        # Optional callout label
        if getattr(railing, "show_label", False) and alpha >= 0.7:
            callout = format_railing_callout(railing)
            mid_x = 0.5 * (sx + ex)
            mid_y = 0.5 * (sy + ey)
            font_sz = max(3.5, min(6.5, 9.5 * scale_dash))
            cr.save()
            try:
                cr.select_font_face("Sans", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
                cr.set_font_size(font_sz)
                ext = cr.text_extents(callout)
                if span >= ext.width + 4.0 * scale_dash:
                    angle = upright_angle(math.atan2(uy, ux))
                    offset_n = max(hw, hps) + font_sz * 0.55
                    lnx, lny = -math.sin(angle), math.cos(angle)
                    tx = mid_x - lnx * offset_n
                    ty = mid_y - lny * offset_n
                    cr.translate(tx, ty)
                    cr.rotate(angle)
                    cr.set_source_rgba(*text_rgb, alpha * 0.92)
                    cr.move_to(-ext.width * 0.5, ext.height * 0.35)
                    cr.show_text(callout)
            finally:
                cr.restore()
    finally:
        cr.restore()


def draw_railing_selection_overlay(
    canvas: Any,
    cr: cairo.Context,
    railing: Any,
    zoom_transform: float,
) -> None:
    """Draw selection outline and draggable start/end handles for a selected ``Railing``."""
    if railing is None:
        return
    inv_z = 1.0 / max(0.05, float(zoom_transform or 1.0))
    corners = railing_world_corners(railing)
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
            hasattr(canvas, "is_object_in_group") and canvas.is_object_in_group(railing)
        )
        locked_fn = getattr(canvas, "is_object_on_locked_layer", None)
        is_locked = (
            bool(locked_fn(railing))
            if callable(locked_fn)
            else bool(getattr(railing, "locked", False))
        )
        sel_len = len(getattr(canvas, "selected_items", []) or [])
        if sel_len == 1 and not in_group and not is_locked:
            for pt in (railing.start, railing.end):
                cr.set_source_rgba(0.20, 0.75, 0.95, 1.0)
                cr.arc(pt[0], pt[1], handle_r, 0.0, 2.0 * math.pi)
                cr.fill_preserve()
                cr.set_source_rgba(0.0, 0.0, 0.0, 1.0)
                cr.set_line_width(1.2 * inv_z)
                cr.stroke()
    finally:
        cr.restore()


def _draw_railing_preview(
    canvas: Any,
    cr: cairo.Context,
    zoom_transform: float,
    stroke_w: float,
) -> None:
    if getattr(canvas, "tool_mode", None) != "add_railing":
        return
    inv_z = 1.0 / max(0.05, float(zoom_transform or 1.0))

    if getattr(canvas, "drawing_railing", False):
        start = getattr(canvas, "railing_start", None)
        end = getattr(canvas, "railing_preview_end", None)
        if start is None or end is None:
            return
        span = math.hypot(end[0] - start[0], end[1] - start[1])
        if span >= 0.5:
            from ..components import Railing

            temp = Railing(
                start=start,
                end=end,
                height=float(getattr(canvas, "active_railing_height", 36.0) or 36.0),
                rail_width=float(getattr(canvas, "active_railing_width", 3.5) or 3.5),
                post_size=float(getattr(canvas, "active_railing_post_size", 3.5) or 3.5),
                post_spacing=float(
                    getattr(canvas, "active_railing_post_spacing", 72.0) or 72.0
                ),
                style=str(getattr(canvas, "active_railing_style", "baluster") or "baluster"),
                material=str(getattr(canvas, "active_railing_material", "wood") or "wood"),
                show_label=False,
            )
            _draw_single_railing(cr, temp, zoom_transform, stroke_w, alpha=0.55)

            mid_x = 0.5 * (start[0] + end[0])
            mid_y = 0.5 * (start[1] + end[1]) - (14.0 * inv_z)
            label = MeasurementConverter.format_measurement(span)
            snap_lbl = getattr(canvas, "railing_snap_label", None)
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
            finally:
                cr.restore()
    else:
        cursor = getattr(canvas, "railing_preview_end", None)
        if cursor is None:
            return
        cr.save()
        try:
            r = 6.0 * inv_z
            cr.set_source_rgba(0.12, 0.58, 0.88, 0.9)
            cr.set_line_width(1.5 * inv_z)
            cr.arc(cursor[0], cursor[1], r, 0.0, 2.0 * math.pi)
            cr.stroke()
        finally:
            cr.restore()


def draw_railings(
    canvas: Any,
    cr: cairo.Context,
    zoom_transform: float,
    pixels_per_inch: float = 2.0,
    printing: bool = False,
) -> None:
    """Draw all visible railings and live placement previews when editing."""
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

    for railing in getattr(canvas, "railings", []) or []:
        if getattr(railing, "visible", True) is False:
            continue
        if callable(visible_fn) and not visible_fn(railing):
            continue
        opacity = float(opacity_fn(railing)) if callable(opacity_fn) else 1.0
        _draw_single_railing(
            cr,
            railing,
            zoom_transform,
            stroke_w,
            alpha=opacity,
            printing=printing,
            palette=palette,
        )

    if not printing:
        _draw_railing_preview(canvas, cr, zoom_transform, stroke_w)
