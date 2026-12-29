"""Pure-Cairo architectural north arrow / compass rose renderer."""
from __future__ import annotations

import math

import cairo


def draw_north_arrow(
    cr: cairo.Context,
    cx: float,
    cy: float,
    radius: float,
    angle_deg: float,
    show_degree_label: bool = False,
    highlight: bool = False,
    monochrome: bool = False,
    dark_mode: bool = False,
) -> None:
    """Draw a north arrow / compass rose centered at ``(cx, cy)``.

    ``angle_deg`` is the azimuth in degrees clockwise from straight up
    (0 = up, 90 = right, 180 = down, 270 = left). When ``dark_mode`` is ``True``
    (and ``monochrome`` is ``False``), uses a high-contrast dark-slate backdrop
    with bright ring, ticks, needle, and labels.
    """
    if radius <= 0:
        return

    norm_deg = float(angle_deg) % 360.0
    rad = math.radians(norm_deg)

    cr.save()
    try:
        if monochrome:
            stroke_rgb = (0.0, 0.0, 0.0)
            fill_dark = (0.0, 0.0, 0.0)
            fill_alt = (1.0, 1.0, 1.0)
            tick_rgb = (0.3, 0.3, 0.3)
            backdrop_rgba: tuple[float, float, float, float] | None = None
            pill_rgba = (1.0, 1.0, 1.0, 0.85)
        elif dark_mode:
            if highlight:
                stroke_rgb = (0.38, 0.70, 1.0)
                fill_dark = (0.48, 0.78, 1.0)
                tick_rgb = (0.38, 0.70, 1.0)
            else:
                stroke_rgb = (0.86, 0.90, 0.96)
                fill_dark = (0.92, 0.95, 1.0)
                tick_rgb = (0.58, 0.65, 0.75)
            fill_alt = (0.18, 0.21, 0.27)
            backdrop_rgba = (0.14, 0.16, 0.20, 0.90)
            pill_rgba = (0.14, 0.16, 0.20, 0.88)
        elif highlight:
            stroke_rgb = (0.2, 0.5, 0.9)
            fill_dark = (0.12, 0.35, 0.72)
            fill_alt = (1.0, 1.0, 1.0)
            tick_rgb = (0.2, 0.5, 0.9)
            backdrop_rgba = (1.0, 1.0, 1.0, 0.88)
            pill_rgba = (1.0, 1.0, 1.0, 0.85)
        else:
            stroke_rgb = (0.22, 0.27, 0.34)
            fill_dark = (0.15, 0.19, 0.25)
            fill_alt = (1.0, 1.0, 1.0)
            tick_rgb = (0.45, 0.50, 0.58)
            backdrop_rgba = (1.0, 1.0, 1.0, 0.88)
            pill_rgba = (1.0, 1.0, 1.0, 0.85)

        # Backdrop disk for legibility over canvas grid/lines
        if backdrop_rgba is not None:
            cr.arc(cx, cy, radius, 0, 2 * math.pi)
            cr.set_source_rgba(*backdrop_rgba)
            cr.fill()

        # Outer ring
        cr.arc(cx, cy, radius, 0, 2 * math.pi)
        cr.set_source_rgb(*stroke_rgb)
        cr.set_line_width(max(0.75, radius * (0.055 if highlight else 0.04)))
        cr.stroke()

        # Cardinal ticks rotated with azimuth
        cr.save()
        try:
            cr.translate(cx, cy)
            cr.rotate(rad)

            cr.set_source_rgb(*tick_rgb)
            cr.set_line_width(max(0.5, radius * 0.035))
            for i in range(4):
                cr.save()
                cr.rotate(i * math.pi / 2.0)
                cr.move_to(0.0, -radius * 0.96)
                cr.line_to(0.0, -radius * 0.82)
                cr.stroke()
                cr.restore()

            # Split architectural compass needle (pointing along -Y in rotated frame)
            tip_y = -radius * 0.50
            wing_x = radius * 0.25
            wing_y = radius * 0.42
            notch_y = radius * 0.20

            # Right half (primary filled)
            cr.move_to(0.0, tip_y)
            cr.line_to(wing_x, wing_y)
            cr.line_to(0.0, notch_y)
            cr.close_path()
            cr.set_source_rgb(*fill_dark)
            cr.fill_preserve()
            cr.set_source_rgb(*stroke_rgb)
            cr.set_line_width(max(0.6, radius * 0.035))
            cr.stroke()

            # Left half (contrasting fill with ring outline)
            cr.move_to(0.0, tip_y)
            cr.line_to(0.0, notch_y)
            cr.line_to(-wing_x, wing_y)
            cr.close_path()
            cr.set_source_rgb(*fill_alt)
            cr.fill_preserve()
            cr.set_source_rgb(*stroke_rgb)
            cr.set_line_width(max(0.6, radius * 0.035))
            cr.stroke()
        finally:
            cr.restore()

        # Upright "N" placed inside the ring along the North direction
        nx = cx + math.sin(rad) * radius * 0.74
        ny = cy - math.cos(rad) * radius * 0.74
        cr.select_font_face("Sans", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
        cr.set_font_size(max(5.5, radius * 0.34))
        ext = cr.text_extents("N")
        cr.set_source_rgb(*fill_dark)
        cr.move_to(
            nx - (ext.x_bearing + ext.width / 2.0),
            ny - (ext.y_bearing + ext.height / 2.0),
        )
        cr.show_text("N")

        if show_degree_label:
            deg_text = f"{round(norm_deg) % 360}°"
            cr.select_font_face("Sans", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_NORMAL)
            cr.set_font_size(max(8.0, radius * 0.36))
            dext = cr.text_extents(deg_text)
            lx = cx - (dext.x_bearing + dext.width / 2.0)
            ly = cy + radius + 12.0
            # Subtle pill background for readability
            pad_x, pad_y = 4.0, 2.0
            cr.set_source_rgba(*pill_rgba)
            cr.rectangle(
                cx - dext.width / 2.0 - pad_x,
                ly + dext.y_bearing - pad_y,
                dext.width + 2 * pad_x,
                dext.height + 2 * pad_y,
            )
            if dark_mode and not monochrome:
                cr.fill_preserve()
                cr.set_source_rgba(*stroke_rgb, 0.45)
                cr.set_line_width(0.8)
                cr.stroke()
            else:
                cr.fill()
            cr.set_source_rgb(*stroke_rgb)
            cr.move_to(lx, ly)
            cr.show_text(deg_text)

        # Clear leftover current point from show_text() so subsequent overlays do not connect.
        cr.new_path()
    finally:
        cr.restore()
