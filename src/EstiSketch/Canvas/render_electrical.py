"""2D AIA plan symbol renderer for electrical outlets, switches, panels, and extended lighting."""

from __future__ import annotations

import math

import cairo

_EXTENDED_LIGHT_SYMBOLS: frozenset[str] = frozenset(
    {
        "ceiling_fan",
        "pendant_light",
        "chandelier",
        "exterior_wall_light",
    }
)

_SAFETY_SYMBOLS: frozenset[str] = frozenset({"smoke_detector"})

_POWER_ELECTRICAL_SYMBOLS: frozenset[str] = frozenset(
    {
        "outlet_duplex",
        "outlet_gfci",
        "outlet_quad",
        "outlet_240v",
        "outlet_weatherproof",
        "outlet_floor",
        "switch_single",
        "switch_3way",
        "switch_dimmer",
        "electrical_panel",
        "electrical_subpanel",
    }
)

ELECTRICAL_SYMBOL_TYPES: frozenset[str] = (
    _POWER_ELECTRICAL_SYMBOLS | _EXTENDED_LIGHT_SYMBOLS | _SAFETY_SYMBOLS
)


def _resolve_palette(
    fixture: object,
    sym: str,
    opacity: float,
) -> tuple[tuple[float, float, float], tuple[float, float, float, float]]:
    """Return ``(stroke_rgb, fill_rgba)`` palette for electrical/lighting symbol ``sym``."""
    if sym in _EXTENDED_LIGHT_SYMBOLS:
        stroke = (0.85, 0.52, 0.0)
        fill = (1.0, 0.96, 0.84, opacity * 0.55)
    elif sym in _SAFETY_SYMBOLS:
        stroke = (0.78, 0.16, 0.16)
        fill = (1.0, 0.93, 0.93, opacity * 0.65)
    else:
        stroke = (0.12, 0.34, 0.68)
        fill = (0.95, 0.97, 1.0, opacity * 0.72)

    custom = getattr(fixture, "fill_color", None)
    if custom:
        stroke = (float(custom[0]), float(custom[1]), float(custom[2]))
    return stroke, fill


def _draw_upright_text(
    cr: cairo.Context,
    text: str,
    cx: float,
    cy: float,
    max_w: float,
    size: float,
    rgb: tuple[float, float, float],
    opacity: float,
    rotation_deg: float,
) -> None:
    """Draw readable upright bold text centered at ``(cx, cy)`` in fixture-local inches."""
    if not text:
        return
    cr.save()
    try:
        cr.set_dash([])
        cr.translate(cx, cy)
        rot_norm = float(rotation_deg) % 360.0
        if 90.0 < rot_norm <= 270.0:
            cr.rotate(math.pi)
        cr.select_font_face("Sans", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
        cr.set_font_size(size)
        ext = cr.text_extents(text)
        if max_w > 1e-6 and ext.width > max_w * 0.92 and ext.width > 1e-6:
            size = max(1.3, size * (max_w * 0.92) / ext.width)
            cr.set_font_size(size)
            ext = cr.text_extents(text)
        cr.set_source_rgba(rgb[0], rgb[1], rgb[2], opacity * 0.95)
        cr.move_to(-(ext.width / 2.0 + ext.x_bearing), -(ext.height / 2.0 + ext.y_bearing))
        cr.show_text(text)
    finally:
        cr.restore()


def _draw_outlet_unit(
    cr: cairo.Context,
    cx: float,
    cy: float,
    radius: float,
    wall_y: float,
    prong_count: int,
    stroke: tuple[float, float, float],
    fill: tuple[float, float, float, float],
    opacity: float,
) -> None:
    """Draw one circular receptacle body with parallel prong lines from ``wall_y``."""
    cr.set_source_rgba(*fill)
    cr.arc(cx, cy, radius, 0.0, 2.0 * math.pi)
    cr.fill_preserve()
    cr.set_source_rgba(stroke[0], stroke[1], stroke[2], opacity)
    cr.stroke()

    if prong_count == 3:
        offsets = (-radius * 0.44, 0.0, radius * 0.44)
    else:
        offsets = (-radius * 0.34, radius * 0.34)
    prong_bottom = cy + radius * 0.86
    for dx in offsets:
        cr.move_to(cx + dx, wall_y)
        cr.line_to(cx + dx, prong_bottom)
    cr.stroke()


def _draw_outlet(
    cr: cairo.Context,
    sym: str,
    hw: float,
    hd: float,
    lw: float,
    stroke: tuple[float, float, float],
    fill: tuple[float, float, float, float],
    opacity: float,
    rot_deg: float,
) -> None:
    """Draw wall or floor electrical outlets."""
    if sym == "outlet_floor":
        bx = hw * 0.86
        by = hd * 0.86
        cr.set_source_rgba(*fill)
        cr.rectangle(-bx, -by, 2.0 * bx, 2.0 * by)
        cr.fill_preserve()
        cr.set_source_rgba(stroke[0], stroke[1], stroke[2], opacity)
        cr.stroke()

        r = min(hw, hd) * 0.50
        cr.arc(0.0, 0.0, r, 0.0, 2.0 * math.pi)
        cr.stroke()
        cr.set_line_width(lw * 0.85)
        span = r * 0.86
        for dy in (-r * 0.34, r * 0.34):
            cr.move_to(-span, dy)
            cr.line_to(span, dy)
        cr.stroke()
        return

    wall_y = -hd + 0.35
    tick_hw = hw * (0.78 if sym == "outlet_quad" else 0.58)
    cr.set_source_rgba(stroke[0], stroke[1], stroke[2], opacity)
    cr.move_to(-tick_hw, wall_y)
    cr.line_to(tick_hw, wall_y)
    cr.stroke()

    if sym == "outlet_duplex":
        r = min(hw, hd) * 0.54
        _draw_outlet_unit(cr, 0.0, 0.14 * hd, r, wall_y, 2, stroke, fill, opacity)
        return

    if sym == "outlet_quad":
        r = min(hw * 0.34, hd * 0.48)
        for sx in (-hw * 0.42, hw * 0.42):
            _draw_outlet_unit(cr, sx, 0.14 * hd, r, wall_y, 2, stroke, fill, opacity)
        return

    # outlet_gfci, outlet_240v, outlet_weatherproof
    r = min(hw * 0.38, hd * 0.48)
    prongs = 3 if sym == "outlet_240v" else 2
    _draw_outlet_unit(cr, -hw * 0.32, 0.10 * hd, r, wall_y, prongs, stroke, fill, opacity)
    tag = "GFCI" if sym == "outlet_gfci" else ("240" if sym == "outlet_240v" else "WP")
    _draw_upright_text(
        cr,
        tag,
        hw * 0.46,
        0.12 * hd,
        hw * 0.92,
        min(hw, hd) * 0.85,
        stroke,
        opacity,
        rot_deg,
    )


def _draw_switch(
    cr: cairo.Context,
    sym: str,
    hw: float,
    hd: float,
    stroke: tuple[float, float, float],
    fill: tuple[float, float, float, float],
    opacity: float,
    rot_deg: float,
) -> None:
    """Draw single-pole, 3-way, and dimmer AIA switch symbols."""
    wall_y = -hd + 0.35
    cr.set_source_rgba(stroke[0], stroke[1], stroke[2], opacity)
    cr.move_to(-hw * 0.48, wall_y)
    cr.line_to(hw * 0.48, wall_y)
    cr.move_to(0.0, wall_y)
    cr.line_to(0.0, -0.32 * hd)
    cr.stroke()

    r = min(hw, hd) * 0.42
    cr.set_source_rgba(*fill)
    cr.arc(0.0, 0.24 * hd, r, 0.0, 2.0 * math.pi)
    cr.fill_preserve()
    cr.set_source_rgba(stroke[0], stroke[1], stroke[2], opacity)
    cr.stroke()

    tag = "$" if sym == "switch_single" else ("$3" if sym == "switch_3way" else "$D")
    _draw_upright_text(
        cr,
        tag,
        0.0,
        0.24 * hd,
        r * 1.75,
        r * 1.35,
        stroke,
        opacity,
        rot_deg,
    )


def _draw_panel(
    cr: cairo.Context,
    sym: str,
    w: float,
    d: float,
    hw: float,
    hd: float,
    lw: float,
    stroke: tuple[float, float, float],
    opacity: float,
    rot_deg: float,
) -> None:
    """Draw main electrical panel or subpanel distribution enclosure symbol."""
    cr.set_source_rgba(0.98, 0.99, 1.0, opacity)
    cr.rectangle(-hw, -hd, w, d)
    cr.fill_preserve()
    cr.set_source_rgba(stroke[0], stroke[1], stroke[2], opacity)
    cr.stroke()

    if sym == "electrical_panel":
        cr.set_source_rgba(stroke[0], stroke[1], stroke[2], opacity * 0.88)
        cr.rectangle(-hw, -hd, w, d * 0.48)
        cr.fill()
        tag_rgb = stroke
        tag_y = d * 0.24
        tag = "EP"
    else:
        # Diagonal half-fill distinguishes subpanel cleanly from main panel
        cr.set_source_rgba(stroke[0], stroke[1], stroke[2], opacity * 0.78)
        cr.move_to(-hw, -hd)
        cr.line_to(hw, -hd)
        cr.line_to(-hw, hd)
        cr.close_path()
        cr.fill()
        tag_rgb = stroke
        tag_y = hd * 0.34
        tag = "SUB"

    cr.set_line_width(lw * 0.8)
    _draw_upright_text(
        cr,
        tag,
        hw * (0.28 if sym == "electrical_subpanel" else 0.0),
        tag_y,
        w * 0.72,
        min(d * 0.46, 3.2),
        tag_rgb,
        opacity,
        rot_deg,
    )


def _draw_extended_light_or_safety(
    cr: cairo.Context,
    sym: str,
    hw: float,
    hd: float,
    lw: float,
    zoom_transform: float,
    stroke: tuple[float, float, float],
    fill: tuple[float, float, float, float],
    opacity: float,
    rot_deg: float,
) -> None:
    """Draw ceiling fan, pendant, chandelier, exterior wall light, or smoke detector."""
    r = min(hw, hd)
    if sym == "ceiling_fan":
        cr.save()
        cr.set_source_rgba(stroke[0], stroke[1], stroke[2], opacity * 0.55)
        cr.set_line_width(lw * 0.85)
        cr.set_dash([4.0 / zoom_transform, 3.0 / zoom_transform])
        cr.arc(0.0, 0.0, r * 0.94, 0.0, 2.0 * math.pi)
        cr.stroke()
        cr.restore()

        for idx in range(5):
            ang = math.radians(idx * 72.0 - 90.0)
            ca, sa = math.cos(ang), math.sin(ang)
            px, py = -sa, ca
            inner_r = r * 0.16
            outer_r = r * 0.86
            w_in = r * 0.055
            w_out = r * 0.115
            cr.move_to(ca * inner_r - px * w_in, sa * inner_r - py * w_in)
            cr.line_to(ca * outer_r - px * w_out, sa * outer_r - py * w_out)
            cr.line_to(ca * outer_r + px * w_out, sa * outer_r + py * w_out)
            cr.line_to(ca * inner_r + px * w_in, sa * inner_r + py * w_in)
            cr.close_path()
            cr.set_source_rgba(*fill)
            cr.fill_preserve()
            cr.set_source_rgba(stroke[0], stroke[1], stroke[2], opacity)
            cr.stroke()

        cr.set_source_rgba(*fill)
        cr.arc(0.0, 0.0, r * 0.18, 0.0, 2.0 * math.pi)
        cr.fill_preserve()
        cr.set_source_rgba(stroke[0], stroke[1], stroke[2], opacity)
        cr.stroke()
        return

    if sym == "pendant_light":
        r_out = r * 0.82
        r_in = r * 0.42
        cr.set_source_rgba(*fill)
        cr.arc(0.0, 0.0, r_out, 0.0, 2.0 * math.pi)
        cr.fill_preserve()
        cr.set_source_rgba(stroke[0], stroke[1], stroke[2], opacity)
        cr.stroke()
        cr.arc(0.0, 0.0, r_in, 0.0, 2.0 * math.pi)
        cr.stroke()
        for deg in (0.0, 90.0, 180.0, 270.0):
            ang = math.radians(deg)
            cr.move_to(r_out * math.cos(ang), r_out * math.sin(ang))
            cr.line_to(r * 0.96 * math.cos(ang), r * 0.96 * math.sin(ang))
        cr.stroke()
        _draw_upright_text(
            cr,
            "P",
            0.0,
            0.0,
            r_in * 1.6,
            max(2.0, r_in * 1.35),
            stroke,
            opacity,
            rot_deg,
        )
        return

    if sym == "chandelier":
        cr.save()
        cr.set_source_rgba(stroke[0], stroke[1], stroke[2], opacity * 0.65)
        cr.set_dash([3.5 / zoom_transform, 2.5 / zoom_transform])
        cr.arc(0.0, 0.0, r * 0.90, 0.0, 2.0 * math.pi)
        cr.stroke()
        cr.restore()

        hub_r = r * 0.20
        arm_r = r * 0.72
        bulb_r = r * 0.14
        cr.set_source_rgba(*fill)
        cr.arc(0.0, 0.0, hub_r, 0.0, 2.0 * math.pi)
        cr.fill_preserve()
        cr.set_source_rgba(stroke[0], stroke[1], stroke[2], opacity)
        cr.stroke()

        for idx in range(6):
            ang = math.radians(idx * 60.0)
            ca, sa = math.cos(ang), math.sin(ang)
            cr.move_to(hub_r * ca, hub_r * sa)
            cr.line_to((arm_r - bulb_r) * ca, (arm_r - bulb_r) * sa)
            cr.stroke()
            cr.set_source_rgba(*fill)
            cr.arc(arm_r * ca, arm_r * sa, bulb_r, 0.0, 2.0 * math.pi)
            cr.fill_preserve()
            cr.set_source_rgba(stroke[0], stroke[1], stroke[2], opacity)
            cr.stroke()
        return

    if sym == "exterior_wall_light":
        back_y = -hd + 0.6
        cr.set_source_rgba(stroke[0], stroke[1], stroke[2], opacity)
        cr.set_line_width(lw * 1.3)
        cr.move_to(-hw * 0.72, back_y)
        cr.line_to(hw * 0.72, back_y)
        cr.stroke()

        cr.set_line_width(lw)
        globe_cy = 0.18 * hd
        globe_r = min(hw, hd) * 0.44
        cr.move_to(0.0, back_y)
        cr.line_to(0.0, globe_cy - globe_r)
        cr.stroke()

        cr.set_source_rgba(*fill)
        cr.arc(0.0, globe_cy, globe_r, 0.0, 2.0 * math.pi)
        cr.fill_preserve()
        cr.set_source_rgba(stroke[0], stroke[1], stroke[2], opacity)
        cr.stroke()

        cr.move_to(-globe_r * 0.70, globe_cy - globe_r * 0.70)
        cr.line_to(globe_r * 0.70, globe_cy + globe_r * 0.70)
        cr.move_to(globe_r * 0.70, globe_cy - globe_r * 0.70)
        cr.line_to(-globe_r * 0.70, globe_cy + globe_r * 0.70)
        cr.stroke()

        ray_in = globe_r * 1.05
        ray_out = min(hw * 0.88, globe_r * 1.55)
        for deg in (0.0, 90.0, 180.0):
            ang = math.radians(deg)
            ca, sa = math.cos(ang), math.sin(ang)
            cr.move_to(ray_in * ca, globe_cy + ray_in * sa)
            cr.line_to(ray_out * ca, globe_cy + ray_out * sa)
        cr.stroke()
        return

    # smoke_detector
    cr.set_source_rgba(*fill)
    cr.arc(0.0, 0.0, r * 0.88, 0.0, 2.0 * math.pi)
    cr.fill_preserve()
    cr.set_source_rgba(stroke[0], stroke[1], stroke[2], opacity)
    cr.stroke()

    cr.save()
    cr.set_dash([2.5 / zoom_transform, 2.0 / zoom_transform])
    cr.arc(0.0, 0.0, r * 0.66, 0.0, 2.0 * math.pi)
    cr.stroke()
    cr.restore()

    _draw_upright_text(
        cr,
        "SD",
        0.0,
        0.0,
        r * 1.15,
        max(1.8, r * 0.82),
        stroke,
        opacity,
        rot_deg,
    )


def draw_electrical_symbol(
    cr: cairo.Context,
    fixture: object,
    zoom_transform: float,
    opacity: float,
    lw: float,
) -> bool:
    """Draw 2D AIA drafting symbol for an electrical or extended lighting fixture.

    Assumes ``cr`` is already translated/rotated to ``fixture`` local coordinates
    (inches), where ``-width/2..+width/2`` is horizontal and ``-depth/2`` sits
    against the host wall face. Returns ``True`` if handled.
    """
    sym = str(getattr(fixture, "symbol_type", "") or "")
    if sym not in ELECTRICAL_SYMBOL_TYPES:
        return False

    w = max(1.0, float(getattr(fixture, "width", 6.0) or 6.0))
    d = max(1.0, float(getattr(fixture, "depth", 6.0) or 6.0))
    hw, hd = w / 2.0, d / 2.0
    rot_deg = float(getattr(fixture, "rotation", 0.0) or 0.0)
    stroke, fill = _resolve_palette(fixture, sym, opacity)

    cr.save()
    try:
        cr.set_dash([])
        cr.set_line_width(lw)
        if sym.startswith("outlet_"):
            _draw_outlet(cr, sym, hw, hd, lw, stroke, fill, opacity, rot_deg)
        elif sym.startswith("switch_"):
            _draw_switch(cr, sym, hw, hd, stroke, fill, opacity, rot_deg)
        elif sym in ("electrical_panel", "electrical_subpanel"):
            _draw_panel(cr, sym, w, d, hw, hd, lw, stroke, opacity, rot_deg)
        else:
            _draw_extended_light_or_safety(
                cr, sym, hw, hd, lw, zoom_transform, stroke, fill, opacity, rot_deg
            )
    finally:
        cr.restore()
    return True
