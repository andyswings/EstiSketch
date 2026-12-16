"""2D AIA plan symbol renderer for HVAC registers, grilles, diffusers, thermostats, and splits."""

from __future__ import annotations

import math

import cairo

HVAC_SYMBOL_TYPES: frozenset[str] = frozenset(
    {
        "hvac_supply_floor",
        "hvac_supply_ceiling",
        "hvac_supply_wall",
        "hvac_return_wall",
        "hvac_return_ceiling",
        "thermostat_wall",
        "mini_split_indoor",
    }
)


def _hvac_palette(
    fixture: object,
    opacity: float,
) -> tuple[tuple[float, float, float], tuple[float, float, float, float]]:
    """Return ``(stroke_rgb, fill_rgba)`` palette for HVAC symbols."""
    custom = getattr(fixture, "fill_color", None)
    if custom:
        stroke = (float(custom[0]), float(custom[1]), float(custom[2]))
    else:
        stroke = (0.0, 0.50, 0.58)
    fill = (0.92, 0.98, 0.99, opacity * 0.72)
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
        if max_w > 1e-6 and ext.width > max_w * 0.90 and ext.width > 1e-6:
            size = max(1.2, size * (max_w * 0.90) / ext.width)
            cr.set_font_size(size)
            ext = cr.text_extents(text)
        cr.set_source_rgba(rgb[0], rgb[1], rgb[2], opacity * 0.95)
        cr.move_to(-(ext.width / 2.0 + ext.x_bearing), -(ext.height / 2.0 + ext.y_bearing))
        cr.show_text(text)
    finally:
        cr.restore()


def _draw_arrow_head(
    cr: cairo.Context,
    tip_x: float,
    tip_y: float,
    dx: float,
    dy: float,
    size: float,
) -> None:
    """Draw a small directional arrowhead pointing along ``(dx, dy)`` ending at ``(tip_x, tip_y)``."""
    length = math.hypot(dx, dy)
    if length <= 1e-6:
        return
    ux, uy = dx / length, dy / length
    px, py = -uy, ux
    bx, by = tip_x - ux * size, tip_y - uy * size
    wing = size * 0.52
    cr.move_to(bx + px * wing, by + py * wing)
    cr.line_to(tip_x, tip_y)
    cr.line_to(bx - px * wing, by - py * wing)
    cr.stroke()


def _draw_floor_supply(
    cr: cairo.Context,
    w: float,
    d: float,
    hw: float,
    hd: float,
    lw: float,
    stroke: tuple[float, float, float],
    fill: tuple[float, float, float, float],
    opacity: float,
    rot_deg: float,
) -> None:
    """Draw floor supply register rectangle with louver bars and centered 'S'."""
    cr.set_source_rgba(*fill)
    cr.rectangle(-hw, -hd, w, d)
    cr.fill_preserve()
    cr.set_source_rgba(stroke[0], stroke[1], stroke[2], opacity)
    cr.stroke()

    inset = min(0.45, w * 0.10, d * 0.14)
    cr.set_line_width(lw * 0.85)
    cr.rectangle(-hw + inset, -hd + inset, w - 2.0 * inset, d - 2.0 * inset)
    cr.stroke()

    for frac in (-0.30, -0.15, 0.15, 0.30):
        lx = hw * frac * 2.0
        cr.move_to(lx, -hd + inset)
        cr.line_to(lx, hd - inset)
    cr.stroke()

    badge_r = min(hw, hd) * 0.52
    cr.set_source_rgba(*fill)
    cr.arc(0.0, 0.0, badge_r, 0.0, 2.0 * math.pi)
    cr.fill_preserve()
    cr.set_source_rgba(stroke[0], stroke[1], stroke[2], opacity)
    cr.stroke()
    _draw_upright_text(
        cr, "S", 0.0, 0.0, badge_r * 1.6, max(1.6, badge_r * 1.45), stroke, opacity, rot_deg
    )


def _draw_ceiling_diffuser(
    cr: cairo.Context,
    w: float,
    d: float,
    hw: float,
    hd: float,
    lw: float,
    stroke: tuple[float, float, float],
    fill: tuple[float, float, float, float],
    opacity: float,
) -> None:
    """Draw 4-way ceiling supply diffuser square with outward corner arrows."""
    cr.set_source_rgba(*fill)
    cr.rectangle(-hw, -hd, w, d)
    cr.fill_preserve()
    cr.set_source_rgba(stroke[0], stroke[1], stroke[2], opacity)
    cr.stroke()

    cr.set_line_width(lw * 0.9)
    cr.rectangle(-hw * 0.45, -hd * 0.45, w * 0.45, d * 0.45)
    cr.stroke()

    arr_sz = min(hw, hd) * 0.24
    for sx in (-1.0, 1.0):
        for sy in (-1.0, 1.0):
            x0, y0 = sx * hw * 0.45, sy * hd * 0.45
            x1, y1 = sx * hw * 0.88, sy * hd * 0.88
            cr.move_to(x0, y0)
            cr.line_to(x1, y1)
            cr.stroke()
            _draw_arrow_head(cr, x1, y1, x1 - x0, y1 - y0, arr_sz)


def _draw_wall_supply_or_return(
    cr: cairo.Context,
    is_return: bool,
    w: float,
    d: float,
    hw: float,
    hd: float,
    lw: float,
    zoom_transform: float,
    stroke: tuple[float, float, float],
    fill: tuple[float, float, float, float],
    opacity: float,
    rot_deg: float,
) -> None:
    """Draw flush wall supply register or wall return air grille."""
    wall_y = -hd + 0.35
    cr.set_source_rgba(stroke[0], stroke[1], stroke[2], opacity)
    cr.move_to(-hw, wall_y)
    cr.line_to(hw, wall_y)
    cr.stroke()

    box_d = d * (0.68 if is_return else 0.52)
    cr.set_source_rgba(*fill)
    cr.rectangle(-hw * 0.92, wall_y, w * 0.92, box_d)
    cr.fill_preserve()
    cr.set_source_rgba(stroke[0], stroke[1], stroke[2], opacity)
    cr.stroke()

    if is_return:
        # Classic AIA single diagonal return slash + louver lines
        cr.set_line_width(lw * 0.85)
        cr.move_to(-hw * 0.92, wall_y)
        cr.line_to(hw * 0.92, wall_y + box_d)
        cr.stroke()
        cr.save()
        cr.set_dash([2.5 / zoom_transform, 2.0 / zoom_transform])
        for frac in (0.35, 0.68):
            ly = wall_y + box_d * frac
            cr.move_to(-hw * 0.88, ly)
            cr.line_to(hw * 0.88, ly)
        cr.stroke()
        cr.restore()
        _draw_upright_text(
            cr,
            "RA",
            0.0,
            wall_y + box_d * 0.50,
            w * 0.55,
            min(box_d * 0.72, 2.8),
            stroke,
            opacity,
            rot_deg,
        )
    else:
        cr.set_line_width(lw * 0.9)
        tip_y = min(hd - 0.15, wall_y + box_d + min(hd * 0.42, 1.4))
        cr.move_to(0.0, wall_y + box_d)
        cr.line_to(0.0, tip_y)
        cr.stroke()
        _draw_arrow_head(cr, 0.0, tip_y, 0.0, 1.0, min(hw * 0.25, 1.1))
        _draw_upright_text(
            cr,
            "S",
            0.0,
            wall_y + box_d * 0.50,
            w * 0.50,
            min(box_d * 0.78, 2.2),
            stroke,
            opacity,
            rot_deg,
        )


def _draw_ceiling_return(
    cr: cairo.Context,
    w: float,
    d: float,
    hw: float,
    hd: float,
    lw: float,
    zoom_transform: float,
    stroke: tuple[float, float, float],
    fill: tuple[float, float, float, float],
    opacity: float,
    rot_deg: float,
) -> None:
    """Draw square ceiling return air grille with diagonal slash and louver lines."""
    cr.set_source_rgba(*fill)
    cr.rectangle(-hw, -hd, w, d)
    cr.fill_preserve()
    cr.set_source_rgba(stroke[0], stroke[1], stroke[2], opacity)
    cr.stroke()

    cr.save()
    cr.set_line_width(lw * 0.8)
    cr.set_dash([3.0 / zoom_transform, 2.5 / zoom_transform])
    for frac in (-0.50, -0.25, 0.25, 0.50):
        ly = hd * frac
        cr.move_to(-hw * 0.88, ly)
        cr.line_to(hw * 0.88, ly)
    cr.stroke()
    cr.restore()

    # Solid diagonal return slash
    cr.set_line_width(lw * 1.05)
    cr.move_to(-hw, -hd)
    cr.line_to(hw, hd)
    cr.stroke()

    r_badge = min(hw, hd) * 0.28
    cr.set_source_rgba(*fill)
    cr.arc(0.0, 0.0, r_badge, 0.0, 2.0 * math.pi)
    cr.fill_preserve()
    cr.set_source_rgba(stroke[0], stroke[1], stroke[2], opacity)
    cr.stroke()
    _draw_upright_text(
        cr, "RA", 0.0, 0.0, r_badge * 1.7, max(2.2, r_badge * 1.15), stroke, opacity, rot_deg
    )


def _draw_thermostat(
    cr: cairo.Context,
    hw: float,
    hd: float,
    stroke: tuple[float, float, float],
    fill: tuple[float, float, float, float],
    opacity: float,
    rot_deg: float,
) -> None:
    """Draw wall thermostat stem and circular 'T' symbol."""
    wall_y = -hd + 0.35
    cr.set_source_rgba(stroke[0], stroke[1], stroke[2], opacity)
    cr.move_to(-hw * 0.48, wall_y)
    cr.line_to(hw * 0.48, wall_y)
    cr.move_to(0.0, wall_y)
    cr.line_to(0.0, -0.24 * hd)
    cr.stroke()

    r = min(hw, hd) * 0.46
    cy = 0.22 * hd
    cr.set_source_rgba(*fill)
    cr.arc(0.0, cy, r, 0.0, 2.0 * math.pi)
    cr.fill_preserve()
    cr.set_source_rgba(stroke[0], stroke[1], stroke[2], opacity)
    cr.stroke()

    _draw_upright_text(
        cr, "T", 0.0, cy, r * 1.7, max(1.8, r * 1.35), stroke, opacity, rot_deg
    )


def _draw_mini_split(
    cr: cairo.Context,
    w: float,
    d: float,
    hw: float,
    hd: float,
    lw: float,
    stroke: tuple[float, float, float],
    fill: tuple[float, float, float, float],
    opacity: float,
    rot_deg: float,
) -> None:
    """Draw wall-mounted mini-split indoor evaporator head with airflow ticks."""
    body_d = d * 0.78
    y0 = -hd + 0.35
    cr.set_source_rgba(*fill)
    cr.rectangle(-hw, y0, w, body_d)
    cr.fill_preserve()
    cr.set_source_rgba(stroke[0], stroke[1], stroke[2], opacity)
    cr.stroke()

    cr.set_line_width(lw * 0.85)
    louver_y = y0 + body_d * 0.72
    cr.move_to(-hw + 1.5, louver_y)
    cr.line_to(hw - 1.5, louver_y)
    cr.stroke()

    arr_sz = min(d * 0.16, 1.0)
    tip_y = min(hd - 0.15, y0 + body_d + min(d * 0.20, 1.4))
    for fx in (-hw * 0.55, 0.0, hw * 0.55):
        cr.move_to(fx, y0 + body_d)
        cr.line_to(fx, tip_y)
        cr.stroke()
        _draw_arrow_head(cr, fx, tip_y, 0.0, 1.0, arr_sz)

    _draw_upright_text(
        cr, "MS", 0.0, y0 + body_d * 0.38, w * 0.65, min(d * 0.40, 3.6), stroke, opacity, rot_deg
    )


def draw_hvac_symbol(
    cr: cairo.Context,
    fixture: object,
    zoom_transform: float,
    opacity: float,
    lw: float,
) -> bool:
    """Draw 2D AIA drafting symbol for HVAC registers, grilles, diffusers, thermostats, or splits.

    Assumes ``cr`` is already translated/rotated to ``fixture`` local coordinates
    (inches), where ``-depth/2`` faces the host wall. Returns ``True`` if handled.
    """
    sym = str(getattr(fixture, "symbol_type", "") or "")
    if sym not in HVAC_SYMBOL_TYPES:
        return False

    w = max(1.0, float(getattr(fixture, "width", 6.0) or 6.0))
    d = max(1.0, float(getattr(fixture, "depth", 6.0) or 6.0))
    hw, hd = w / 2.0, d / 2.0
    rot_deg = float(getattr(fixture, "rotation", 0.0) or 0.0)
    stroke, fill = _hvac_palette(fixture, opacity)

    cr.save()
    try:
        cr.set_dash([])
        cr.set_line_width(lw)
        if sym == "hvac_supply_floor":
            _draw_floor_supply(cr, w, d, hw, hd, lw, stroke, fill, opacity, rot_deg)
        elif sym == "hvac_supply_ceiling":
            _draw_ceiling_diffuser(cr, w, d, hw, hd, lw, stroke, fill, opacity)
        elif sym in ("hvac_supply_wall", "hvac_return_wall"):
            _draw_wall_supply_or_return(
                cr,
                sym == "hvac_return_wall",
                w,
                d,
                hw,
                hd,
                lw,
                zoom_transform,
                stroke,
                fill,
                opacity,
                rot_deg,
            )
        elif sym == "hvac_return_ceiling":
            _draw_ceiling_return(
                cr, w, d, hw, hd, lw, zoom_transform, stroke, fill, opacity, rot_deg
            )
        elif sym == "thermostat_wall":
            _draw_thermostat(cr, hw, hd, stroke, fill, opacity, rot_deg)
        else:
            _draw_mini_split(cr, w, d, hw, hd, lw, stroke, fill, opacity, rot_deg)
    finally:
        cr.restore()
    return True
