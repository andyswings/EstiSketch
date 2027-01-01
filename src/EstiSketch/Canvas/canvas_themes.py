"""Headless UI/canvas theme and 2D rendering style palettes.

Pure Python with zero GTK/Cairo imports so theme resolution can be unit-tested
directly under ``pytest``.
"""

from __future__ import annotations

from dataclasses import dataclass

Rgb = tuple[float, float, float]

UI_THEMES: tuple[tuple[str, str], ...] = (
    ("system", "System Default"),
    ("light", "Light"),
    ("dark", "Dark"),
)

CANVAS_THEMES: tuple[tuple[str, str], ...] = (
    ("auto", "Match UI Theme"),
    ("light", "Classic Light Paper"),
    ("dark", "Dark Drafting Board"),
    ("warm_paper", "Warm Vellum Paper"),
    ("blueprint_board", "Blueprint Board"),
)

RENDER_STYLES_2D: tuple[tuple[str, str], ...] = (
    ("standard", "Standard"),
    ("sketch", "Sketch"),
    ("blueprint", "Blueprint"),
    ("presentation", "Presentation"),
)

_UI_THEME_IDS: frozenset[str] = frozenset(tid for tid, _ in UI_THEMES)
_CANVAS_THEME_IDS: frozenset[str] = frozenset(cid for cid, _ in CANVAS_THEMES)
_STYLE_2D_IDS: frozenset[str] = frozenset(sid for sid, _ in RENDER_STYLES_2D)


@dataclass(frozen=True)
class CanvasPalette:
    """Resolved color and stylistic parameters for one 2D rendering pass."""

    style_2d: str
    bg: Rgb
    grid_minor: Rgb
    grid_major: Rgb
    grid_alpha: float
    ruler_bg: Rgb
    ruler_fg: Rgb
    ink: Rgb
    wall_fill: Rgb
    room_tint_alpha: float
    dark_canvas: bool
    wall_shadow: bool
    sketch_overrun: bool


def normalize_ui_theme(raw: object) -> str:
    """Normalize a raw ``UI_THEME`` setting value to ``system``, ``light``, or ``dark``."""
    val = str(raw or "system").strip().lower()
    return val if val in _UI_THEME_IDS else "system"


def normalize_canvas_theme(raw: object) -> str:
    """Normalize a raw ``CANVAS_THEME`` setting value to a supported theme ID."""
    val = str(raw or "auto").strip().lower()
    return val if val in _CANVAS_THEME_IDS else "auto"


def normalize_render_style_2d(raw: object) -> str:
    """Normalize a raw ``RENDER_STYLE_2D`` setting value to a supported style ID."""
    val = str(raw or "standard").strip().lower()
    return val if val in _STYLE_2D_IDS else "standard"


def _effective_canvas_theme(cfg: object | None, *, system_dark: bool) -> str:
    canvas_theme = normalize_canvas_theme(
        getattr(cfg, "CANVAS_THEME", "auto") if cfg is not None else "auto"
    )
    if canvas_theme != "auto":
        return canvas_theme
    ui_theme = normalize_ui_theme(
        getattr(cfg, "UI_THEME", "system") if cfg is not None else "system"
    )
    if ui_theme == "dark":
        return "dark"
    if ui_theme == "system" and system_dark:
        return "dark"
    return "light"


def resolve_canvas_palette(
    cfg: object | None,
    *,
    printing: bool = False,
    system_dark: bool = False,
) -> CanvasPalette:
    """Resolve the active :class:`CanvasPalette` from application settings.

    Args:
        cfg: Settings object exposing ``UI_THEME``, ``CANVAS_THEME``, and ``RENDER_STYLE_2D``.
        printing: When ``True``, forces a crisp white-paper palette except for ``blueprint``.
        system_dark: Whether the host desktop reports a dark color scheme.

    Returns:
        A fully populated :class:`CanvasPalette` for 2D Cairo drawing.
    """
    style_2d = normalize_render_style_2d(
        getattr(cfg, "RENDER_STYLE_2D", "standard") if cfg is not None else "standard"
    )

    if style_2d == "blueprint":
        return CanvasPalette(
            style_2d="blueprint",
            bg=(0.08, 0.21, 0.42),
            grid_minor=(0.24, 0.42, 0.66),
            grid_major=(0.38, 0.58, 0.82),
            grid_alpha=0.55,
            ruler_bg=(0.06, 0.16, 0.34),
            ruler_fg=(0.86, 0.93, 1.0),
            ink=(0.94, 0.97, 1.0),
            wall_fill=(0.94, 0.97, 1.0),
            room_tint_alpha=0.14,
            dark_canvas=True,
            wall_shadow=False,
            sketch_overrun=False,
        )

    eff_theme = "light" if printing else _effective_canvas_theme(cfg, system_dark=system_dark)
    is_dark = eff_theme in ("dark", "blueprint_board")

    if style_2d == "sketch":
        if is_dark:
            return CanvasPalette(
                style_2d="sketch",
                bg=(0.12, 0.13, 0.15),
                grid_minor=(0.22, 0.24, 0.28),
                grid_major=(0.30, 0.33, 0.38),
                grid_alpha=0.45,
                ruler_bg=(0.16, 0.17, 0.20),
                ruler_fg=(0.84, 0.86, 0.90),
                ink=(0.90, 0.91, 0.93),
                wall_fill=(0.88, 0.89, 0.91),
                room_tint_alpha=0.18,
                dark_canvas=True,
                wall_shadow=False,
                sketch_overrun=True,
            )
        return CanvasPalette(
            style_2d="sketch",
            bg=(1.0, 1.0, 1.0) if printing else (0.98, 0.96, 0.91),
            grid_minor=(0.86, 0.83, 0.77),
            grid_major=(0.76, 0.72, 0.65),
            grid_alpha=0.65,
            ruler_bg=(0.93, 0.90, 0.84),
            ruler_fg=(0.24, 0.22, 0.20),
            ink=(0.18, 0.17, 0.16),
            wall_fill=(0.20, 0.19, 0.18),
            room_tint_alpha=0.55,
            dark_canvas=False,
            wall_shadow=False,
            sketch_overrun=True,
        )

    if style_2d == "presentation":
        if is_dark:
            return CanvasPalette(
                style_2d="presentation",
                bg=(0.11, 0.12, 0.14),
                grid_minor=(0.19, 0.21, 0.25),
                grid_major=(0.26, 0.29, 0.34),
                grid_alpha=0.35,
                ruler_bg=(0.15, 0.16, 0.19),
                ruler_fg=(0.86, 0.88, 0.92),
                ink=(0.91, 0.93, 0.96),
                wall_fill=(0.86, 0.88, 0.92),
                room_tint_alpha=0.26,
                dark_canvas=True,
                wall_shadow=True,
                sketch_overrun=False,
            )
        return CanvasPalette(
            style_2d="presentation",
            bg=(1.0, 1.0, 1.0),
            grid_minor=(0.92, 0.92, 0.92),
            grid_major=(0.84, 0.84, 0.84),
            grid_alpha=0.45,
            ruler_bg=(0.94, 0.94, 0.95),
            ruler_fg=(0.18, 0.19, 0.21),
            ink=(0.16, 0.17, 0.19),
            wall_fill=(0.20, 0.21, 0.23),
            room_tint_alpha=1.0,
            dark_canvas=False,
            wall_shadow=True,
            sketch_overrun=False,
        )

    # Standard 2D style honoring selected canvas theme
    if eff_theme == "blueprint_board":
        return CanvasPalette(
            style_2d="standard",
            bg=(0.08, 0.21, 0.42),
            grid_minor=(0.24, 0.42, 0.66),
            grid_major=(0.38, 0.58, 0.82),
            grid_alpha=0.55,
            ruler_bg=(0.06, 0.16, 0.34),
            ruler_fg=(0.86, 0.93, 1.0),
            ink=(0.94, 0.97, 1.0),
            wall_fill=(0.94, 0.97, 1.0),
            room_tint_alpha=0.14,
            dark_canvas=True,
            wall_shadow=False,
            sketch_overrun=False,
        )

    if eff_theme == "dark":
        return CanvasPalette(
            style_2d="standard",
            bg=(0.12, 0.13, 0.16),
            grid_minor=(0.20, 0.22, 0.26),
            grid_major=(0.29, 0.32, 0.38),
            grid_alpha=0.85,
            ruler_bg=(0.16, 0.17, 0.21),
            ruler_fg=(0.84, 0.86, 0.90),
            ink=(0.90, 0.92, 0.95),
            wall_fill=(0.90, 0.92, 0.95),
            room_tint_alpha=0.16,
            dark_canvas=True,
            wall_shadow=False,
            sketch_overrun=False,
        )

    if eff_theme == "warm_paper":
        return CanvasPalette(
            style_2d="standard",
            bg=(0.98, 0.96, 0.91),
            grid_minor=(0.88, 0.85, 0.79),
            grid_major=(0.79, 0.75, 0.68),
            grid_alpha=0.85,
            ruler_bg=(0.93, 0.90, 0.84),
            ruler_fg=(0.18, 0.16, 0.14),
            ink=(0.12, 0.11, 0.10),
            wall_fill=(0.10, 0.09, 0.08),
            room_tint_alpha=0.75,
            dark_canvas=False,
            wall_shadow=False,
            sketch_overrun=False,
        )

    return CanvasPalette(
        style_2d="standard",
        bg=(1.0, 1.0, 1.0),
        grid_minor=(0.9, 0.9, 0.9),
        grid_major=(0.8, 0.8, 0.8),
        grid_alpha=1.0,
        ruler_bg=(0.9, 0.9, 0.9),
        ruler_fg=(0.0, 0.0, 0.0),
        ink=(0.0, 0.0, 0.0),
        wall_fill=(0.0, 0.0, 0.0),
        room_tint_alpha=1.0,
        dark_canvas=False,
        wall_shadow=False,
        sketch_overrun=False,
    )


def adapt_ink_color(rgb: Rgb, palette: CanvasPalette) -> Rgb:
    """Lift dark neutral or low-luma colors for legibility on dark or blueprint canvases."""
    r, g, b = float(rgb[0]), float(rgb[1]), float(rgb[2])
    if not palette.dark_canvas:
        return (r, g, b)
    luma = 0.2126 * r + 0.7152 * g + 0.0722 * b
    chroma = max(r, g, b) - min(r, g, b)
    if chroma < 0.10:
        if luma < 0.18:
            return palette.ink
        if luma < 0.50:
            scale = max(0.74, 1.0 - (luma - 0.18) * 0.65)
            return (palette.ink[0] * scale, palette.ink[1] * scale, palette.ink[2] * scale)
    elif luma < 0.30:
        t = (0.48 - luma) / max(1e-6, 1.0 - luma)
        return (r + (1.0 - r) * t, g + (1.0 - g) * t, b + (1.0 - b) * t)
    return (r, g, b)


def canvas_label_bg(palette: CanvasPalette, alpha: float = 0.88) -> tuple[float, float, float, float]:
    """Return RGBA label backing fill matching the active 2D canvas theme."""
    if palette.dark_canvas:
        return (palette.bg[0] * 0.85, palette.bg[1] * 0.85, palette.bg[2] * 0.85, alpha)
    return (1.0, 1.0, 1.0, alpha)


def canvas_accent_blue(palette: CanvasPalette) -> Rgb:
    """Return high-contrast selection/construction blue for the active 2D canvas theme."""
    if palette.dark_canvas:
        return (0.35, 0.72, 1.0)
    return (0.0, 0.4, 0.8)
