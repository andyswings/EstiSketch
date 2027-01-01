"""Shared 2D stroke width, line style, and layer color resolution helpers.

Strictly free of GTK/Cairo/Printing/Pro imports so core drawing resolution rules
can be unit-tested headlessly under ``pytest``.
"""

from __future__ import annotations

from typing import Protocol

from .canvas_themes import CanvasPalette, adapt_ink_color, resolve_canvas_palette

Rgb = tuple[float, float, float]

LAYER_DEFAULT_PALETTE: tuple[Rgb, ...] = (
    (0.12, 0.15, 0.20),  # Charcoal Slate
    (0.12, 0.45, 0.80),  # Blueprint Blue
    (0.16, 0.60, 0.36),  # Architectural Green
    (0.84, 0.28, 0.24),  # Vermilion Red
    (0.86, 0.54, 0.14),  # Amber Ochre
    (0.54, 0.30, 0.72),  # Royal Plum
    (0.08, 0.58, 0.62),  # Drafting Teal
    (0.68, 0.24, 0.50),  # Magenta Plum
    (0.46, 0.36, 0.24),  # Warm Umber
    (0.42, 0.46, 0.52),  # Steel Gray
)

LINE_STYLES: tuple[tuple[str, str], ...] = (
    ("by_layer", "By Layer"),
    ("solid", "Solid"),
    ("dashed", "Dashed"),
    ("dotted", "Dotted"),
    ("dashdot", "Dash-Dot"),
    ("center", "Center"),
)

LAYER_LINE_STYLES: tuple[tuple[str, str], ...] = tuple(
    item for item in LINE_STYLES if item[0] != "by_layer"
)

LINE_WEIGHTS: tuple[tuple[str, str], ...] = (
    ("by_layer", "By Layer"),
    ("default", "Default"),
    ("hairline", "Hairline (0.5 px)"),
    ("thin", "Thin (1.0 px)"),
    ("medium", "Medium (2.0 px)"),
    ("thick", "Thick (3.5 px)"),
    ("heavy", "Heavy (5.0 px)"),
)

LAYER_LINE_WEIGHTS: tuple[tuple[str, str], ...] = tuple(
    item for item in LINE_WEIGHTS if item[0] != "by_layer"
)

SCREEN_LINE_WEIGHT_PX: dict[str, float] = {
    "hairline": 0.5,
    "thin": 1.0,
    "medium": 2.0,
    "thick": 3.5,
    "heavy": 5.0,
}

_VALID_LINE_STYLES: frozenset[str] = frozenset(k for k, _ in LINE_STYLES)
_VALID_LINE_WEIGHTS: frozenset[str] = frozenset(k for k, _ in LINE_WEIGHTS)


class _DashContext(Protocol):
    def set_dash(self, dashes: list[float]) -> None:
        ...


def normalize_line_style(raw: object, *, allow_by_layer: bool = True) -> str:
    """Normalize a raw line style string into a supported key."""
    val = str(raw or ("by_layer" if allow_by_layer else "solid")).strip().lower()
    if val not in _VALID_LINE_STYLES:
        return "by_layer" if allow_by_layer else "solid"
    if not allow_by_layer and val == "by_layer":
        return "solid"
    return val


def normalize_line_weight(raw: object, *, allow_by_layer: bool = True) -> str:
    """Normalize a raw line weight string into a supported key."""
    val = str(raw or ("by_layer" if allow_by_layer else "default")).strip().lower()
    if val not in _VALID_LINE_WEIGHTS:
        return "by_layer" if allow_by_layer else "default"
    if not allow_by_layer and val == "by_layer":
        return "default"
    return val


def resolve_layer_for_object(canvas: object, obj: object | None) -> object | None:
    """Return the ``Layer`` object owning ``obj``, or ``None`` if unassigned."""
    if obj is None:
        return None
    layer_id = str(getattr(obj, "layer_id", "") or "")
    if not layer_id:
        return None
    getter = getattr(canvas, "get_layer_by_id", None)
    if callable(getter):
        return getter(layer_id)
    for lyr in getattr(canvas, "layers", ()) or ():
        if getattr(lyr, "id", "") == layer_id:
            return lyr
    return None


def resolve_layer_color(canvas: object, layer: object) -> Rgb:
    """Return the display RGB tuple ``(0..1)`` for ``layer``."""
    raw = getattr(layer, "color", None)
    if isinstance(raw, (tuple, list)) and len(raw) >= 3:
        return (
            max(0.0, min(1.0, float(raw[0]))),
            max(0.0, min(1.0, float(raw[1]))),
            max(0.0, min(1.0, float(raw[2]))),
        )
    layers = list(getattr(canvas, "layers", ()) or ())
    idx = 0
    target_id = getattr(layer, "id", "")
    for i, item in enumerate(layers):
        if item is layer or (target_id and getattr(item, "id", "") == target_id):
            idx = i
            break
    return LAYER_DEFAULT_PALETTE[idx % len(LAYER_DEFAULT_PALETTE)]


def resolve_object_color(
    canvas: object,
    obj: object | None,
    default_rgb: Rgb,
    *,
    palette: CanvasPalette | None = None,
) -> Rgb:
    """Resolve an object's effective 2D RGB color honoring Color-by-Layer and canvas theme."""
    cfg = getattr(canvas, "config", None)
    if cfg is not None and bool(getattr(cfg, "COLOR_BY_LAYER", False)):
        layer = resolve_layer_for_object(canvas, obj)
        if layer is not None:
            return resolve_layer_color(canvas, layer)
    active_palette = palette
    if active_palette is None:
        get_pal = getattr(canvas, "get_2d_palette", None)
        if callable(get_pal):
            active_palette = get_pal()
        else:
            active_palette = resolve_canvas_palette(
                cfg,
                system_dark=bool(getattr(canvas, "_system_dark_mode", False)),
            )
    return adapt_ink_color(default_rgb, active_palette)


def resolve_line_style(
    canvas: object,
    obj: object | None,
    default: str = "solid",
) -> str:
    """Resolve an object's effective line style, inheriting from its layer when ``by_layer``."""
    raw_style = ""
    if obj is not None:
        raw_style = str(getattr(obj, "line_style", "") or "").strip().lower()
        if not raw_style:
            raw_style = str(getattr(obj, "style", "") or "").strip().lower()
    if raw_style in ("solid", "dashed", "dotted", "dashdot", "center"):
        return raw_style
    if obj is not None and (not raw_style or raw_style == "by_layer"):
        layer = resolve_layer_for_object(canvas, obj)
        if layer is not None:
            l_style = normalize_line_style(
                getattr(layer, "line_style", "solid"), allow_by_layer=False
            )
            if l_style != "solid" or raw_style == "by_layer":
                return l_style
    return normalize_line_style(default, allow_by_layer=False)


def dash_pattern_for_style(style: str, scale: float) -> list[float]:
    """Return scaled Cairo dash lengths in user units for ``style``."""
    s = max(float(scale), 1e-6)
    norm = normalize_line_style(style, allow_by_layer=False)
    if norm == "dashed":
        return [8.0 / s, 5.0 / s]
    if norm == "dotted":
        return [2.0 / s, 4.0 / s]
    if norm == "dashdot":
        return [10.0 / s, 4.0 / s, 2.0 / s, 4.0 / s]
    if norm == "center":
        return [14.0 / s, 4.0 / s, 3.0 / s, 4.0 / s]
    return []


def apply_line_style_dash(cr: _DashContext, style: str, scale: float) -> None:
    """Apply the scaled dash pattern for ``style`` onto a Cairo context."""
    cr.set_dash(dash_pattern_for_style(style, scale))


def resolve_object_line_weight(canvas: object, obj: object | None) -> str:
    """Resolve an object's effective line weight key (inheriting from its layer if needed)."""
    if obj is None:
        return "default"
    raw = str(getattr(obj, "line_weight", "") or "").strip().lower()
    if raw in SCREEN_LINE_WEIGHT_PX:
        return raw
    if raw == "default":
        return "default"
    layer = resolve_layer_for_object(canvas, obj)
    if layer is not None:
        l_weight = normalize_line_weight(
            getattr(layer, "line_weight", "default"), allow_by_layer=False
        )
        return l_weight
    return "default"


def resolve_stroke_width(
    canvas: object,
    category: str,
    screen_px: float,
    scale: float,
    factor: float = 1.0,
    *,
    obj: object | None = None,
) -> float:
    """Return user-space stroke width (model inches) for interactive or print passes.

    During interactive drawing ``canvas._print_line_weights`` is ``None``. When
    ``config.SHOW_LINE_WEIGHTS`` is ``False``, lines collapse to a uniform hairline
    screen weight so dense geometry stays legible while editing. When ``True``,
    per-object and per-layer weight overrides take precedence over ``screen_px``.
    During ``printing=True`` it delegates to ``lw.width_pt(category, factor) / scale``.
    """
    denom = max(float(scale), 1e-6)
    lw = getattr(canvas, "_print_line_weights", None)
    width_pt = getattr(lw, "width_pt", None)
    if callable(width_pt):
        return float(width_pt(category, factor)) / denom

    cfg = getattr(canvas, "config", None)
    if cfg is not None and not bool(getattr(cfg, "SHOW_LINE_WEIGHTS", True)):
        return min(1.0, max(0.75, float(screen_px))) / denom

    if obj is not None:
        weight_key = resolve_object_line_weight(canvas, obj)
        if weight_key in SCREEN_LINE_WEIGHT_PX:
            return (SCREEN_LINE_WEIGHT_PX[weight_key] * float(factor)) / denom

    return float(screen_px) / denom
