"""Headless workspace layout, toolbar density, flyout default, and pinned-shortcut preferences.

Intentionally free of ``gi``, ``Gtk``, ``cairo``, and ``bpy`` imports so workspace
normalization and shortcut-merging logic can be unit-tested headlessly under ``pytest``.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence

DOCK_SIDES: tuple[tuple[str, str], ...] = (
    ("right", "Right"),
    ("left", "Left"),
)

TOOLBAR_DENSITIES: tuple[tuple[str, str], ...] = (
    ("normal", "Standard (24 px)"),
    ("compact", "Compact (20 px)"),
)

FLYOUT_SETTING_KEYS: dict[str, str] = {
    "structural": "FLYOUT_DEFAULT_STRUCTURAL",
    "interior": "FLYOUT_DEFAULT_INTERIOR",
    "roof": "FLYOUT_DEFAULT_ROOF",
    "annotate": "FLYOUT_DEFAULT_ANNOTATE",
    "shapes": "FLYOUT_DEFAULT_SHAPES",
}

FLYOUT_GROUP_CHOICES: dict[str, tuple[tuple[str, str], ...]] = {
    "structural": (
        ("add_column", "Column / Post"),
        ("add_column_array", "Columns Along Edge"),
        ("add_beam", "Beam"),
        ("add_railing", "Railing"),
    ),
    "interior": (
        ("add_fixture", "Fixture / Electrical / HVAC"),
        ("draw_cabinet_run", "Cabinet Run"),
        ("add_kitchen_layout", "Kitchen & Bath Layout"),
    ),
    "roof": (
        ("design_roof", "Design Roof"),
        ("draw_roof_polygon", "Draw Roof Polygon"),
    ),
    "annotate": (
        ("add_dimension", "Dimension Lines"),
        ("add_dimension_chain", "Dimension Chain"),
        ("add_radial_dimension", "Radial / Diameter Dim"),
        ("add_leader", "Leader Callout"),
        ("add_text", "Add Text"),
    ),
    "shapes": (
        ("add_polyline", "Polyline"),
        ("add_circle", "Circle"),
        ("add_arc", "Arc"),
    ),
}

PINNABLE_SHORTCUT_COMMANDS: tuple[tuple[str, str], ...] = (
    ("tool.draw_walls", "Draw Walls (W)"),
    ("tool.draw_rooms", "Draw Rooms (R)"),
    ("tool.add_doors", "Add Doors (D)"),
    ("tool.add_windows", "Add Windows (A)"),
    ("tool.add_fixture", "Place Fixture / Electrical / HVAC (F)"),
    ("tool.design_roof", "Design Roof (Shift+R)"),
    ("view.toggle_dark_mode", "Toggle Dark Mode"),
    ("view.mode.3d", "Switch to 3D View"),
    ("export.glb", "Export 3D Model (.glb)"),
    ("tools.layout_checks", "Architectural Layout Checks"),
    ("file.save", "Save Project (Ctrl+S)"),
    ("file.print", "Print / Export PDF (Ctrl+E)"),
)

WORKSPACE_UI_DEFAULTS: dict[str, object] = {
    "DOCK_POSITION": "right",
    "SIDEBAR_WIDTH": 320,
    "TOOLBAR_DENSITY": "normal",
    "FLYOUT_DEFAULT_STRUCTURAL": "add_column",
    "FLYOUT_DEFAULT_INTERIOR": "add_fixture",
    "FLYOUT_DEFAULT_ROOF": "design_roof",
    "FLYOUT_DEFAULT_ANNOTATE": "add_dimension",
    "FLYOUT_DEFAULT_SHAPES": "add_polyline",
}

_VALID_DOCK_SIDES: frozenset[str] = frozenset(key for key, _ in DOCK_SIDES)
_VALID_DENSITIES: frozenset[str] = frozenset(key for key, _ in TOOLBAR_DENSITIES)


def normalize_dock_side(raw: object) -> str:
    """Normalize a dock position setting to ``'right'`` or ``'left'``."""
    val = str(raw or "right").strip().lower()
    return val if val in _VALID_DOCK_SIDES else "right"


def normalize_toolbar_density(raw: object) -> str:
    """Normalize toolbar density to ``'normal'`` or ``'compact'``."""
    val = str(raw or "normal").strip().lower()
    return val if val in _VALID_DENSITIES else "normal"


def toolbar_icon_pixel_size(density: object) -> int:
    """Return toolbar icon pixel size for ``density`` (``20`` compact, ``24`` normal)."""
    return 20 if normalize_toolbar_density(density) == "compact" else 24


def normalize_dock_width(raw: object) -> int:
    """Clamp the properties dock width in logical pixels to ``[220, 560]``."""
    try:
        val = int(round(float(raw)))  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return 320
    return max(220, min(560, val))


def normalize_flyout_default(group_id: str, raw: object) -> str:
    """Normalize the default featured tool key for flyout group ``group_id``."""
    choices = FLYOUT_GROUP_CHOICES.get(group_id, ())
    if not choices:
        return ""
    valid = {key for key, _ in choices}
    val = str(raw or choices[0][0]).strip()
    return val if val in valid else choices[0][0]


def resolve_flyout_defaults(cfg: object | None) -> dict[str, str]:
    """Return normalized default featured tool key for every toolbar flyout group."""
    resolved: dict[str, str] = {}
    for group_id, setting_key in FLYOUT_SETTING_KEYS.items():
        raw = getattr(cfg, setting_key, None) if cfg is not None else None
        resolved[group_id] = normalize_flyout_default(group_id, raw)
    return resolved


def merge_pinned_commands(
    existing: Sequence[str],
    checked_map: Mapping[str, bool],
) -> list[str]:
    """Merge toggled curated shortcut states while preserving custom pinned command IDs.

    Args:
        existing: Current list of pinned command IDs (e.g. from ``FAVORITE_COMMANDS``).
        checked_map: Mapping from curated ``command_id`` to desired pinned boolean.

    Returns:
        Deduplicated list of pinned command IDs preserving order of existing pins.
    """
    result: list[str] = []
    seen: set[str] = set()
    for raw_id in existing:
        cid = str(raw_id or "").strip()
        if not cid or cid in seen:
            continue
        if cid in checked_map and not checked_map[cid]:
            continue
        seen.add(cid)
        result.append(cid)

    for cid, is_checked in checked_map.items():
        if is_checked and cid not in seen:
            seen.add(cid)
            result.append(cid)
    return result
