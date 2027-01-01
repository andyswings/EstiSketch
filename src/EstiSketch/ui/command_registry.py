"""Headless command catalog, plugin hook aggregation, and fuzzy search ranking.

This module intentionally avoids ``gi``, ``Gtk``, and ``cairo`` imports so
command discovery, contextual integration, plugin provider aggregation, and
ranking can be unit-tested headlessly under standard ``pytest``.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
import inspect
import warnings

from ..measurement_utils import UNIT_SYSTEMS
from ..plugins.api import CommandSpec, MenuItemSpec, ShortcutSpec
from ..settings_schema import SETTINGS_PAGES, SettingGroup
from .context_actions import resolve_context_actions

_CATEGORY_PRIORITY: dict[str, int] = {
    "Contextual": 0,
    "Favorites": 5,
    "2D Tools": 10,
    "3D & View": 20,
    "Edit": 30,
    "File": 40,
    "Import": 50,
    "Export": 60,
    "Tools": 70,
    "Plugins": 80,
    "Settings": 90,
    "Help": 100,
}

_SPECIAL_KEY_LABELS: dict[str, str] = {
    "comma": ",",
    "period": ".",
    "equal": "=",
    "plus": "+",
    "minus": "-",
    "return": "Enter",
    "escape": "Esc",
    "delete": "Del",
    "backspace": "Backspace",
    "tab": "Tab",
    "space": "Space",
}


@dataclass(frozen=True)
class CommandMatch:
    """Ranked search result pairing a :class:`CommandSpec` with its match score."""

    command: CommandSpec
    score: int
    is_recent: bool = False
    is_favorite: bool = False


def format_shortcut_spec(spec: ShortcutSpec) -> str:
    """Format a plugin :class:`ShortcutSpec` into a human-readable keycap string."""
    parts: list[str] = []
    if spec.ctrl:
        parts.append("Ctrl")
    if spec.shift:
        parts.append("Shift")
    if spec.alt:
        parts.append("Alt")
    raw_key = str(spec.key or "").strip()
    if not raw_key:
        return ""
    lower = raw_key.lower()
    if lower in _SPECIAL_KEY_LABELS:
        key_text = _SPECIAL_KEY_LABELS[lower]
    elif len(raw_key) == 1:
        key_text = raw_key.upper()
    elif lower.startswith("f") and lower[1:].isdigit():
        key_text = raw_key.upper()
    else:
        key_text = raw_key.title()
    parts.append(key_text)
    return "+".join(parts)


def _call_if_present(target: object, method_name: str, *args: object, **kwargs: object) -> None:
    """Invoke ``target.<method_name>(*args, **kwargs)`` when present and callable."""
    fn = getattr(target, method_name, None)
    if callable(fn):
        fn(*args, **kwargs)


def _invoke_menu_callback(callback: Callable[..., None]) -> None:
    """Invoke a menu ``Gio.SimpleAction`` callback safely with 0 or 2 positional args."""
    try:
        sig = inspect.signature(callback)
        params = [
            p
            for p in sig.parameters.values()
            if p.kind in (p.POSITIONAL_ONLY, p.POSITIONAL_OR_KEYWORD)
        ]
        has_varargs = any(p.kind == p.VAR_POSITIONAL for p in sig.parameters.values())
        required = sum(1 for p in params if p.default is inspect.Parameter.empty)
        if required == 0 and not has_varargs and len(params) == 0:
            callback()
            return
        if required <= 0 and len(params) == 1:
            callback(None)
            return
        if len(params) >= 2 or has_varargs:
            callback(None, None)
            return
    except (TypeError, ValueError):
        pass
    callback(None, None)


def _activate_2d_tool(app: object, tool_mode: str, *, reopen_attr: str | None = None) -> None:
    """Ensure 2D canvas is visible and activate ``tool_mode`` via the host window."""
    if str(getattr(app, "view_mode", "2d") or "2d").lower() == "3d":
        _set_view_mode(app, "2d")

    canvas = getattr(app, "canvas", None)
    was_active = getattr(canvas, "tool_mode", None) == tool_mode
    if was_active and reopen_attr:
        reopen_fn = getattr(app, reopen_attr, None)
        if callable(reopen_fn):
            reopen_fn()
            return

    activate_fn = getattr(app, "_activate_tool_mode", None)
    if callable(activate_fn):
        activate_fn(tool_mode)
    elif canvas is not None:
        _call_if_present(canvas, "set_tool_mode", tool_mode)


def _set_view_mode(app: object, mode: str) -> None:
    """Switch the central workspace view mode while keeping header buttons synced."""
    buttons = getattr(app, "_view_mode_buttons", None)
    if isinstance(buttons, dict) and mode in buttons:
        btn = buttons[mode]
        set_active = getattr(btn, "set_active", None)
        get_active = getattr(btn, "get_active", None)
        if callable(set_active):
            if not (callable(get_active) and bool(get_active())):
                set_active(True)
            return
    _call_if_present(app, "set_view_mode", mode)


def _ensure_3d_visible(app: object) -> None:
    """Switch from 2D-only mode to 3D mode before executing a 3D viewport command."""
    if str(getattr(app, "view_mode", "2d") or "2d").lower() == "2d":
        _set_view_mode(app, "3d")


def _apply_unit_system(app: object, unit_id: str) -> None:
    """Switch measurement units through the host window's config and canvas signals."""
    setter = getattr(app, "set_measurement_units", None)
    if callable(setter):
        setter(unit_id)
        return
    if unit_id not in UNIT_SYSTEMS:
        return
    dropdown = getattr(app, "units_dropdown", None)
    set_selected = getattr(dropdown, "set_selected", None)
    if callable(set_selected):
        set_selected(UNIT_SYSTEMS.index(unit_id))
        return
    cfg = getattr(app, "config", None)
    if cfg is not None:
        setattr(cfg, "UNITS", unit_id)
    canvas = getattr(app, "canvas", None)
    if canvas is not None:
        _call_if_present(canvas, "emit", "config-changed")
        _call_if_present(canvas, "queue_draw")


def _append_contextual_commands(app: object, commands: list[CommandSpec]) -> None:
    """Index currently available contextual tool and selection actions."""
    canvas = getattr(app, "canvas", None)
    if canvas is None:
        return
    activate_fn = getattr(app, "_activate_tool_mode", None)
    state = resolve_context_actions(
        canvas,
        on_activate_tool=activate_fn if callable(activate_fn) else None,
    )
    if not state.actions:
        return
    badge = state.badge or "Selection"
    for idx, act in enumerate(state.actions):
        if not act.enabled:
            continue
        commands.append(
            CommandSpec(
                command_id=f"context.{act.action_id}",
                label=act.label,
                category="Contextual",
                description=f"{badge} — {act.tooltip}" if act.tooltip else badge,
                shortcut=act.shortcut,
                keywords=(badge, act.category, "selection", "context"),
                enabled=act.enabled,
                order=idx,
                context=badge,
                callback=act.callback,
            )
        )


def _append_2d_tool_commands(app: object, commands: list[CommandSpec]) -> None:
    """Index all 2D drafting tools from the toolbar and flyouts."""
    tool_defs: tuple[tuple[str, str, str, str, tuple[str, ...], str | None], ...] = (
        (
            "pointer",
            "Select Tool",
            "V",
            "Select, move, and edit 2D objects",
            ("pointer", "cursor"),
            None,
        ),
        (
            "panning",
            "Pan Canvas",
            "P",
            "Drag to pan the 2D floor plan view",
            ("hand", "move view"),
            None,
        ),
        (
            "draw_walls",
            "Draw Walls",
            "W",
            "Draw straight or curved wall chains",
            ("wall", "framing"),
            None,
        ),
        (
            "draw_rooms",
            "Draw Rooms / Floors",
            "R",
            "Draw closed room or porch floor polygons",
            ("floor", "porch", "room"),
            None,
        ),
        (
            "add_floor_opening",
            "Add Floor Opening",
            "O",
            "Cut a stairwell, atrium, or ceiling opening",
            ("hole", "open to below", "cutout"),
            None,
        ),
        (
            "add_doors",
            "Add Doors",
            "D",
            "Place exterior, interior, pocket, or garage doors",
            ("opening", "entry"),
            None,
        ),
        (
            "add_windows",
            "Add Windows",
            "A",
            "Place windows into walls",
            ("opening", "glass"),
            None,
        ),
        (
            "add_stair",
            "Add Stairs",
            "S",
            "Place straight, L-shaped, U-shaped, or spiral stairs",
            ("staircase", "steps"),
            None,
        ),
        (
            "add_column",
            "Place Column / Post",
            "Shift+P",
            "Place a structural or decorative post/column",
            ("pillar", "structural", "post"),
            None,
        ),
        (
            "add_column_array",
            "Place Columns Along Room Edge",
            "Shift+E",
            "Place evenly spaced columns along a room or porch edge",
            ("porch", "posts", "array"),
            None,
        ),
        (
            "add_beam",
            "Draw Beam",
            "Shift+B",
            "Draw a structural or decorative beam",
            ("header", "structural", "ridge"),
            None,
        ),
        (
            "add_railing",
            "Draw Railing / Guardrail",
            "Shift+G",
            "Draw standalone railings or deck/porch guardrails",
            ("baluster", "cable", "deck", "guardrail"),
            None,
        ),
        (
            "add_fixture",
            "Place Fixture / Electrical / HVAC",
            "F",
            "Open Fixture Browser and place fixtures, cabinets, electrical, or HVAC",
            ("cabinet", "furniture", "plumbing", "outlet", "appliance"),
            "_open_fixture_browser",
        ),
        (
            "draw_cabinet_run",
            "Draw Cabinet Run",
            "Shift+K",
            "Draw continuous base/wall kitchen or bath cabinet runs",
            ("kitchen", "vanity", "countertop"),
            None,
        ),
        (
            "add_kitchen_layout",
            "Kitchen & Bath Layout Generator",
            "K",
            "Generate preset kitchen or vanity layouts",
            ("vanity", "cabinets", "layout"),
            "_open_kitchen_layout_dialog",
        ),
        (
            "design_roof",
            "Design Roof",
            "Shift+R",
            "Mark eaves/gables/tie-ins and generate roofs",
            ("gable", "hip", "shed", "roofing"),
            None,
        ),
        (
            "draw_roof_polygon",
            "Draw Roof Polygon",
            "Shift+L",
            "Draw a custom polygon or rectangular roof footprint with live eaves, gables, and tie-ins",
            ("roof", "polygon", "gable", "hip", "shed", "porch", "partial wall"),
            None,
        ),
        (
            "add_dimension",
            "Add Dimension",
            "M",
            "Measure and annotate distances between two points",
            ("measure", "length", "annotation"),
            None,
        ),
        (
            "add_dimension_chain",
            "Continuous Dimension Chain",
            "Shift+M",
            "Draw a chained multi-segment dimension string",
            ("measure", "string", "annotation"),
            None,
        ),
        (
            "add_radial_dimension",
            "Radial / Diameter Dimension",
            "Shift+D",
            "Annotate radius (R) or diameter (Ø) of a circle, arc, or curved wall",
            ("radius", "diameter", "circle", "arc", "measure", "annotation"),
            None,
        ),
        (
            "add_leader",
            "Leader Callout",
            "Shift+T",
            "Place an arrow callout annotation",
            ("note", "arrow", "annotation"),
            None,
        ),
        (
            "add_text",
            "Add Text Annotation",
            "T",
            "Place a text label on the floor plan",
            ("label", "note", "annotation"),
            None,
        ),
        (
            "add_polyline",
            "Add Polyline",
            "L",
            "Draw 2D drafting polylines",
            ("line", "shape", "drafting"),
            None,
        ),
        (
            "add_circle",
            "Add Circle",
            "C",
            "Draw a 2D drafting circle",
            ("shape", "drafting"),
            None,
        ),
        (
            "add_arc",
            "Add Arc",
            "Shift+A",
            "Draw a 2D drafting arc",
            ("curve", "shape", "drafting"),
            None,
        ),
    )
    for idx, (mode, label, shortcut, desc, kws, reopen_attr) in enumerate(tool_defs):
        commands.append(
            CommandSpec(
                command_id=f"tool.{mode}",
                label=label,
                category="2D Tools",
                description=desc,
                shortcut=shortcut,
                keywords=kws + (mode,),
                order=idx,
                context="2D",
                callback=lambda m=mode, ra=reopen_attr: _activate_2d_tool(
                    app, m, reopen_attr=ra
                ),
            )
        )

    from ..geometry.text_styles import load_text_styles

    canvas = getattr(app, "canvas", None)
    for idx, preset in enumerate(load_text_styles()):
        commands.append(
            CommandSpec(
                command_id=f"text.style.{preset.style_id}",
                label=f"Text Style: {preset.name}",
                category="Annotations",
                description=(
                    f"Apply {preset.font_family} {preset.font_size:g}pt style "
                    "to active/selected text"
                ),
                keywords=("text", "style", "font", "preset", preset.name.lower()),
                order=200 + idx,
                context="2D",
                callback=lambda sid=preset.style_id: (
                    _call_if_present(canvas, "apply_text_style_to_selection", sid)
                    if canvas is not None
                    else None
                ),
            )
        )


def _append_view_and_3d_commands(app: object, commands: list[CommandSpec]) -> None:
    """Index workspace view modes, 2D zoom actions, and 3D viewport controls."""
    viewport = getattr(app, "viewport_3d", None)

    view_defs: tuple[
        tuple[str, str, str, str, tuple[str, ...], Callable[[], None]], ...
    ] = (
        (
            "view.mode_2d",
            "Switch to 2D Floor Plan View",
            "",
            "Display the 2D drafting canvas full-width",
            ("2d", "plan", "canvas"),
            lambda: _set_view_mode(app, "2d"),
        ),
        (
            "view.mode_split",
            "Switch to Split 2D / 3D View",
            "",
            "Show 2D drafting canvas and live 3D viewport side-by-side",
            ("split", "side by side", "2d", "3d"),
            lambda: _set_view_mode(app, "split"),
        ),
        (
            "view.mode_3d",
            "Switch to 3D Viewport View",
            "",
            "Display the interactive OpenGL 3D viewport full-width",
            ("3d", "perspective", "model"),
            lambda: _set_view_mode(app, "3d"),
        ),
        (
            "view.zoom_in",
            "Zoom In",
            "Ctrl+=",
            "Zoom in on the 2D floor plan",
            ("magnify", "canvas"),
            lambda: _call_if_present(app, "on_zoom_in_clicked", None),
        ),
        (
            "view.zoom_out",
            "Zoom Out",
            "Ctrl+-",
            "Zoom out on the 2D floor plan",
            ("shrink", "canvas"),
            lambda: _call_if_present(app, "on_zoom_out_clicked", None),
        ),
        (
            "view.zoom_reset",
            "Reset Zoom (100%)",
            "Ctrl+0",
            "Reset 2D canvas zoom level to 100%",
            ("fit", "100%", "canvas"),
            lambda: _call_if_present(app, "on_zoom_reset_clicked", None),
        ),
    )
    for idx, (cid, label, shortcut, desc, kws, cb) in enumerate(view_defs):
        commands.append(
            CommandSpec(
                command_id=cid,
                label=label,
                category="3D & View",
                description=desc,
                shortcut=shortcut,
                keywords=kws,
                order=idx,
                callback=cb,
            )
        )

    # 2D Visual Polish, Themes & Layer Color / Line Weight toggles
    appearance_defs: tuple[tuple[str, str, str, tuple[str, ...], Callable[[], None]], ...] = (
        (
            "view.toggle_dark_mode",
            "Toggle Dark Mode",
            "Toggle between Light and Dark UI/canvas themes",
            ("theme", "dark", "light", "appearance", "mode"),
            lambda: _call_if_present(app, "toggle_dark_mode"),
        ),
        (
            "view.theme.light",
            "Theme: Light",
            "Switch UI and canvas default theme to Light",
            ("theme", "light", "appearance"),
            lambda: _call_if_present(app, "set_ui_theme", "light"),
        ),
        (
            "view.theme.dark",
            "Theme: Dark",
            "Switch UI and canvas default theme to Dark",
            ("theme", "dark", "appearance"),
            lambda: _call_if_present(app, "set_ui_theme", "dark"),
        ),
        (
            "view.theme.system",
            "Theme: System Default",
            "Follow operating system light/dark appearance",
            ("theme", "system", "auto", "appearance"),
            lambda: _call_if_present(app, "set_ui_theme", "system"),
        ),
        (
            "view.toggle_color_by_layer",
            "Toggle Color by Layer",
            "Toggle drawing 2D objects using their assigned layer colors",
            ("layer", "color", "cad", "2d"),
            lambda: _call_if_present(app, "toggle_color_by_layer"),
        ),
        (
            "view.toggle_line_weights",
            "Toggle On-Screen Line Weights",
            "Show or hide per-object and per-layer 2D line weights on screen",
            ("line", "weight", "thickness", "cad", "2d"),
            lambda: _call_if_present(app, "toggle_line_weights"),
        ),
    )
    for offset, (cid, label, desc, kws, cb) in enumerate(appearance_defs, start=60):
        commands.append(
            CommandSpec(
                command_id=cid,
                label=label,
                category="3D & View",
                description=desc,
                keywords=kws,
                order=offset,
                callback=cb,
            )
        )

    for offset, (skey, slabel) in enumerate(
        (
            ("standard", "Standard"),
            ("sketch", "Sketch"),
            ("blueprint", "Blueprint"),
            ("presentation", "Presentation"),
        ),
        start=70,
    ):
        commands.append(
            CommandSpec(
                command_id=f"view.style_2d.{skey}",
                label=f"2D Style: {slabel}",
                category="3D & View",
                description=f"Switch the 2D floor plan visual style to {slabel}",
                keywords=("style", "2d", "render", skey),
                order=offset,
                callback=lambda sk=skey: _call_if_present(app, "set_2d_render_style", sk),
            )
        )

    commands.append(
        CommandSpec(
            command_id="snap.toggle",
            label="Toggle Snapping",
            category="Settings",
            description="Enable or disable master 2D snapping",
            keywords=("snap", "precision", "toggle"),
            order=80,
            callback=lambda: _call_if_present(app, "toggle_snapping"),
        )
    )
    commands.append(
        CommandSpec(
            command_id="snap.toggle_grid",
            label="Toggle Snap to Grid",
            category="Settings",
            description="Snap placements to background grid intersections",
            keywords=("snap", "grid", "toggle", "precision"),
            order=80,
            callback=lambda: _call_if_present(app, "toggle_grid_snapping"),
        )
    )
    commands.append(
        CommandSpec(
            command_id="snap.toggle_smart_guides",
            label="Toggle Smart Guides (Equal Spacing)",
            category="Settings",
            description="Suggest equal spacing and distribution guides for fixtures and columns",
            keywords=("smart", "guides", "equal", "spacing", "distribute", "snap"),
            order=81,
            callback=lambda: _call_if_present(app, "toggle_smart_guides"),
        )
    )
    commands.append(
        CommandSpec(
            command_id="snap.toggle_polar_tracking",
            label="Toggle Polar Object Snap Tracking",
            category="Settings",
            description="Track polar angle rays and intersections from acquired snap points",
            keywords=("polar", "tracking", "angle", "ray", "snap"),
            order=82,
            callback=lambda: _call_if_present(app, "toggle_polar_tracking"),
        )
    )
    for p_idx, p_deg in enumerate((15.0, 22.5, 30.0, 45.0, 90.0), start=83):
        p_label = f"{p_deg:g}°"
        commands.append(
            CommandSpec(
                command_id=f"snap.polar_angle.{p_deg:g}",
                label=f"Polar Tracking Angle: {p_label}",
                category="Settings",
                description=f"Set polar/angle snap increment to {p_label}",
                keywords=("polar", "angle", "increment", "snap", f"{p_deg:g}"),
                order=p_idx,
                callback=lambda ang=p_deg: _call_if_present(
                    app, "set_polar_angle_increment", ang
                ),
            )
        )

    workspace_defs: tuple[tuple[str, str, str, tuple[str, ...], Callable[[], None]], ...] = (
        (
            "ui.dock.toggle_side",
            "Dock: Swap Left / Right Side",
            "Move the Layers & Properties dock between left and right sides",
            ("dock", "sidebar", "left", "right", "workspace", "layout"),
            lambda: _call_if_present(app, "toggle_dock_position"),
        ),
        (
            "ui.dock.left",
            "Dock: Move to Left Side",
            "Place the Layers & Properties dock on the left edge",
            ("dock", "sidebar", "left", "workspace"),
            lambda: _call_if_present(app, "set_dock_position", "left"),
        ),
        (
            "ui.dock.right",
            "Dock: Move to Right Side",
            "Place the Layers & Properties dock on the right edge",
            ("dock", "sidebar", "right", "workspace"),
            lambda: _call_if_present(app, "set_dock_position", "right"),
        ),
        (
            "ui.dock.toggle_visible",
            "Dock: Toggle Visibility",
            "Show or collapse the Layers & Properties dock panel",
            ("dock", "sidebar", "hide", "show", "toggle", "workspace"),
            lambda: _call_if_present(app, "toggle_properties_dock"),
        ),
        (
            "ui.toolbar.normal",
            "Toolbar Density: Standard (24 px)",
            "Use standard 24 px toolbar icons and spacing",
            ("toolbar", "density", "normal", "standard", "icons"),
            lambda: _call_if_present(app, "set_toolbar_density", "normal"),
        ),
        (
            "ui.toolbar.compact",
            "Toolbar Density: Compact (20 px)",
            "Use compact 20 px toolbar icons and tighter spacing",
            ("toolbar", "density", "compact", "small", "icons"),
            lambda: _call_if_present(app, "set_toolbar_density", "compact"),
        ),
        (
            "ui.workspace.reset",
            "Workspace UI: Reset Layout Defaults",
            "Reset dock side, width, toolbar density, and flyout defaults",
            ("workspace", "reset", "layout", "toolbar", "dock"),
            lambda: _call_if_present(app, "reset_workspace_ui"),
        ),
    )
    for w_idx, (cid, lbl, desc, kws, cb) in enumerate(workspace_defs, start=90):
        commands.append(
            CommandSpec(
                command_id=cid,
                label=lbl,
                category="Settings",
                description=desc,
                keywords=kws,
                order=w_idx,
                callback=cb,
            )
        )

    if viewport is None:
        return

    def _run_3d(method_name: str, *args: object) -> None:
        _ensure_3d_visible(app)
        _call_if_present(viewport, method_name, *args)

    mode_defs: tuple[tuple[str, str, str, str, tuple[str, ...]], ...] = (
        (
            "select",
            "3D Mode: Select & Edit",
            "V",
            "Select and edit objects directly in the 3D viewport",
            ("3d", "tool", "edit"),
        ),
        (
            "orbit",
            "3D Mode: Orbit / Dollhouse",
            "O",
            "Orbit around the 3D building model",
            ("3d", "camera", "dollhouse"),
        ),
        (
            "paint",
            "3D Mode: Paint Material Brush",
            "B",
            "Paint wall finishes, colors, floors, and materials in 3D",
            ("3d", "brush", "texture", "material"),
        ),
        (
            "walk",
            "3D Mode: First-Person Walkthrough",
            "",
            "Walk through rooms inside the 3D model using WASD",
            ("3d", "walkthrough", "interior", "wasd"),
        ),
    )
    for offset, (mode_key, label, shortcut, desc, kws) in enumerate(mode_defs, start=10):
        commands.append(
            CommandSpec(
                command_id=f"view3d.mode.{mode_key}",
                label=label,
                category="3D & View",
                description=desc,
                shortcut=shortcut,
                keywords=kws,
                order=offset,
                context="3D",
                callback=lambda mk=mode_key: _run_3d("set_interaction_mode", mk),
            )
        )

    preset_defs: tuple[tuple[str, str], ...] = (
        ("iso", "Isometric"),
        ("top", "Top / Plan"),
        ("front", "Front Elevation"),
        ("back", "Back Elevation"),
        ("left", "Left Elevation"),
        ("right", "Right Elevation"),
    )
    for offset, (preset_key, preset_lbl) in enumerate(preset_defs, start=20):
        commands.append(
            CommandSpec(
                command_id=f"view3d.camera.{preset_key}",
                label=f"3D Camera: {preset_lbl}",
                category="3D & View",
                description=f"Orient the 3D camera to the {preset_lbl.lower()} view",
                keywords=("camera", "preset", "3d", preset_key),
                order=offset,
                context="3D",
                callback=lambda pk=preset_key: _run_3d("apply_camera_preset", pk),
            )
        )

    commands.append(
        CommandSpec(
            command_id="view3d.camera.fit",
            label="3D Camera: Fit Entire Building",
            category="3D & View",
            description="Frame the entire building inside the 3D viewport",
            keywords=("camera", "fit", "frame", "3d"),
            order=29,
            context="3D",
            callback=lambda: _run_3d("fit_camera"),
        )
    )

    commands.append(
        CommandSpec(
            command_id="view3d.camera.save_view",
            label="3D Camera: Save Current View...",
            category="3D & View",
            description="Save the active 3D camera pose and view settings as a named bookmark",
            keywords=("camera", "bookmark", "save", "perspective", "view", "3d"),
            order=29,
            context="3D",
            callback=lambda: _run_3d("open_save_camera_view_prompt"),
        )
    )

    list_views_fn = getattr(viewport, "list_saved_camera_views", None)
    if callable(list_views_fn):
        for offset, bm in enumerate(list_views_fn() or (), start=50):
            if not isinstance(bm, dict):
                continue
            vid = str(bm.get("view_id") or "").strip()
            vname = str(bm.get("name") or "Saved View").strip() or "Saved View"
            if not vid:
                continue
            commands.append(
                CommandSpec(
                    command_id=f"view3d.saved_view.{vid}",
                    label=f"3D View: {vname}",
                    category="3D & View",
                    description="Jump to saved 3D camera bookmark",
                    keywords=("camera", "bookmark", "saved", "perspective", vname, "3d"),
                    order=offset,
                    context="3D",
                    callback=lambda view_id=vid: _run_3d("jump_to_camera_bookmark", view_id),
                )
            )

    section_defs: tuple[tuple[str, str, str, tuple[str, ...], Callable[[], None]], ...] = (
        (
            "view3d.section.toggle",
            "3D Toggle Section Cut",
            "Toggle vertical or angled 3D building section cut plane",
            ("section", "cut", "slice", "clip", "3d"),
            lambda: _run_3d("toggle_section_cut"),
        ),
        (
            "view3d.section.axis_x",
            "3D Section Cut: North–South (X)",
            "Orient the 3D section plane perpendicular to the X axis",
            ("section", "cut", "vertical", "axis", "x", "3d"),
            lambda: _run_3d("set_section_cut_preset", "x"),
        ),
        (
            "view3d.section.axis_y",
            "3D Section Cut: East–West (Y)",
            "Orient the 3D section plane perpendicular to the Y axis",
            ("section", "cut", "vertical", "axis", "y", "3d"),
            lambda: _run_3d("set_section_cut_preset", "y"),
        ),
        (
            "view3d.section.flip",
            "3D Section Cut: Flip Side",
            "Flip which half of the building is hidden by the section cut",
            ("section", "cut", "flip", "reverse", "3d"),
            lambda: _run_3d("flip_section_cut"),
        ),
        (
            "view3d.section.reset",
            "3D Section Cut: Reset",
            "Disable and center the 3D section cutting plane",
            ("section", "cut", "reset", "clear", "3d"),
            lambda: _run_3d("reset_section_cut"),
        ),
    )
    for offset, (cid, label, desc, kws, cb) in enumerate(section_defs, start=46):
        commands.append(
            CommandSpec(
                command_id=cid,
                label=label,
                category="3D & View",
                description=desc,
                keywords=kws,
                order=offset,
                context="3D",
                callback=cb,
            )
        )

    style_defs: tuple[tuple[str, str], ...] = (
        ("textured", "Textured (PBR)"),
        ("clay", "Clay Model"),
        ("sketch", "Architectural Sketch"),
        ("xray", "X-Ray Transparent"),
    )
    for offset, (style_key, style_lbl) in enumerate(style_defs, start=30):
        commands.append(
            CommandSpec(
                command_id=f"view3d.style.{style_key}",
                label=f"3D Style: {style_lbl}",
                category="3D & View",
                description=f"Switch the 3D viewport visual style to {style_lbl}",
                keywords=("render", "style", "display", "3d", style_key),
                order=offset,
                context="3D",
                callback=lambda sk=style_key: _run_3d("set_render_style", sk),
            )
        )

    toggle_defs: tuple[tuple[str, str, str, str, tuple[str, ...]], ...] = (
        (
            "view3d.toggle_auto_hide_roofs",
            "3D Toggle Auto-Hide Roofs",
            "toggle_auto_hide_roofs",
            "Toggle automatic roof hiding when looking down in 3D",
            ("roof", "dollhouse", "3d"),
        ),
        (
            "view3d.toggle_ssao",
            "3D Toggle Ambient Occlusion (SSAO)",
            "toggle_ssao",
            "Toggle real-time screen-space ambient occlusion shadows",
            ("shadows", "ssao", "display", "3d"),
        ),
        (
            "view3d.toggle_ground_plane",
            "3D Toggle Ground Plane",
            "toggle_ground_plane",
            "Show or hide the exterior grass/ground plane in 3D",
            ("grass", "ground", "display", "3d"),
        ),
    )
    for offset, (cid, label, method_name, desc, kws) in enumerate(toggle_defs, start=40):
        commands.append(
            CommandSpec(
                command_id=cid,
                label=label,
                category="3D & View",
                description=desc,
                keywords=kws,
                order=offset,
                context="3D",
                callback=lambda m=method_name: _run_3d(m),
            )
        )

    has_framing = getattr(viewport, "has_framing_provider", None)
    if callable(has_framing) and bool(has_framing()):
        commands.append(
            CommandSpec(
                command_id="view3d.toggle_framing",
                label="3D Toggle Framing View",
                category="3D & View",
                description="Toggle 3D structural framing component view",
                keywords=("framing", "studs", "trusses", "post-frame", "3d"),
                order=45,
                context="3D",
                callback=lambda: _run_3d("toggle_framing_view"),
            )
        )


def _append_edit_commands(app: object, commands: list[CommandSpec]) -> None:
    """Index core editing and selection commands."""
    canvas = getattr(app, "canvas", None)
    if canvas is None:
        return
    has_selection = bool(getattr(canvas, "selected_items", None))

    def _delete_selected() -> None:
        if getattr(canvas, "selected_items", None):
            _call_if_present(canvas, "delete_selected")
            _call_if_present(canvas, "save_state")
            _call_if_present(canvas, "queue_draw")

    edit_defs: tuple[
        tuple[str, str, str, str, tuple[str, ...], bool, Callable[[], None]], ...
    ] = (
        (
            "edit.undo",
            "Undo",
            "Ctrl+Z",
            "Undo the last canvas edit",
            ("revert",),
            True,
            lambda: _call_if_present(canvas, "undo"),
        ),
        (
            "edit.redo",
            "Redo",
            "Ctrl+Y",
            "Redo the last undone edit",
            ("repeat",),
            True,
            lambda: _call_if_present(canvas, "redo"),
        ),
        (
            "edit.cut",
            "Cut Selected",
            "Ctrl+X",
            "Cut selected objects to clipboard",
            ("clipboard",),
            has_selection,
            lambda: _call_if_present(canvas, "cut_selected"),
        ),
        (
            "edit.copy",
            "Copy Selected",
            "Ctrl+C",
            "Copy selected objects to clipboard",
            ("clipboard", "duplicate"),
            has_selection,
            lambda: _call_if_present(canvas, "copy_selected"),
        ),
        (
            "edit.paste",
            "Paste",
            "Ctrl+V",
            "Paste objects from clipboard",
            ("clipboard",),
            True,
            lambda: _call_if_present(canvas, "paste"),
        ),
        (
            "edit.delete",
            "Delete Selected",
            "Del",
            "Delete currently selected objects",
            ("remove", "erase"),
            has_selection,
            _delete_selected,
        ),
        (
            "edit.select_all",
            "Select All",
            "Ctrl+A",
            "Select all visible unlocked objects on the active level",
            ("selection",),
            True,
            lambda: _call_if_present(canvas, "select_all"),
        ),
        (
            "edit.group",
            "Group Selected Objects",
            "Ctrl+G",
            "Combine selected objects into a reusable group",
            ("selection",),
            has_selection,
            lambda: _call_if_present(canvas, "group_selected"),
        ),
        (
            "edit.ungroup",
            "Ungroup Selected Objects",
            "Ctrl+Shift+G",
            "Ungroup currently selected object groups",
            ("selection",),
            has_selection,
            lambda: _call_if_present(canvas, "ungroup_selected"),
        ),
        (
            "edit.join_walls",
            "Join Selected Walls",
            "Ctrl+J",
            "Join selected walls into one connected chain",
            ("walls", "corner"),
            has_selection,
            lambda: _call_if_present(canvas, "join_selected_walls", None),
        ),
        (
            "constraints.solve_all",
            "Constraints: Re-Solve All Parametric Constraints",
            "",
            "Re-apply all enabled parametric alignment, spacing, distance, and size rules",
            ("parametric", "rules", "align", "spacing", "distance", "size"),
            bool(getattr(canvas, "parametric_constraints", None)),
            lambda: _call_if_present(canvas, "solve_all_parametric_constraints"),
        ),
    )
    for idx, (cid, label, shortcut, desc, kws, enabled, cb) in enumerate(edit_defs):
        commands.append(
            CommandSpec(
                command_id=cid,
                label=label,
                category="Edit",
                description=desc,
                shortcut=shortcut,
                keywords=kws,
                enabled=enabled,
                order=idx,
                context="2D",
                callback=cb,
            )
        )


def _append_file_io_and_dialog_commands(app: object, commands: list[CommandSpec]) -> None:
    """Index File, Import, Export, Tools, Units, and Help commands."""
    entries: tuple[
        tuple[str, str, str, str, str, tuple[str, ...], Callable[[], None]], ...
    ] = (
        # File
        (
            "file.new",
            "New Project",
            "File",
            "Ctrl+N",
            "Start a blank EstiSketch project",
            ("create", "blank"),
            lambda: _call_if_present(app, "on_new", None, None),
        ),
        (
            "file.open",
            "Open Project...",
            "File",
            "Ctrl+O",
            "Open an existing .esk or .xml project file",
            ("load", "esk", "xml"),
            lambda: _call_if_present(app, "show_open_dialog"),
        ),
        (
            "file.open_recent",
            "Open Recent Project...",
            "File",
            "",
            "Browse recently opened EstiSketch projects",
            ("history", "recent"),
            lambda: _call_if_present(app, "on_open_recent", None, None),
        ),
        (
            "file.examples",
            "Example Projects Gallery...",
            "File",
            "",
            "Explore bundled showcase floor plans",
            ("samples", "demo", "templates"),
            lambda: _call_if_present(app, "on_browse_examples", None, None),
        ),
        (
            "file.save",
            "Save Project",
            "File",
            "Ctrl+S",
            "Save the current project",
            ("write",),
            lambda: _call_if_present(app, "show_save_dialog"),
        ),
        (
            "file.save_as",
            "Save Project As...",
            "File",
            "Ctrl+Shift+S",
            "Save a copy of the project to a new file",
            ("copy", "esk"),
            lambda: _call_if_present(app, "show_save_as_dialog"),
        ),
        (
            "file.print",
            "Print / Export PDF...",
            "File",
            "Ctrl+P",
            "Print floor plan or export architectural PDF/SVG",
            ("pdf", "svg", "plot", "Ctrl+E"),
            lambda: _call_if_present(app, "on_print"),
        ),
        # Import
        (
            "import.blueprint",
            "Import Blueprint Image...",
            "Import",
            "",
            "Load a background floor plan image to trace and calibrate",
            ("underlay", "image", "png", "jpg", "trace"),
            lambda: _call_if_present(app, "on_import_blueprint", None, None),
        ),
        (
            "import.sh3d",
            "Import Sweet Home 3D (.sh3d)...",
            "Import",
            "",
            "Import a Sweet Home 3D project file",
            ("sweethome3d", "sh3d"),
            lambda: _call_if_present(app, "on_import_sh3d", None, None),
        ),
        (
            "import.3d_asset",
            "Import 3D Fixture / Model (.obj / .glb / .gltf)...",
            "Import",
            "",
            "Import a custom 3D model into the fixture library",
            ("obj", "glb", "gltf", "mesh", "asset"),
            lambda: _call_if_present(app, "show_import_3d_asset_dialog"),
        ),
        (
            "import.material",
            "Import PBR Material / Texture (.png / .jpg / .mtl)...",
            "Import",
            "",
            "Import custom PBR textures or .mtl materials",
            ("texture", "pbr", "mtl", "image"),
            lambda: _call_if_present(app, "show_import_material_dialog"),
        ),
        # Export
        (
            "export.image",
            "Export Image (PNG / JPG)...",
            "Export",
            "",
            "Export a 2D floor plan or 3D snapshot image",
            ("png", "jpg", "screenshot", "snapshot"),
            lambda: _call_if_present(app, "show_image_export_dialog"),
        ),
        (
            "export.sh3d",
            "Export Sweet Home 3D (.sh3d)...",
            "Export",
            "",
            "Export the project to Sweet Home 3D format",
            ("sweethome3d", "sh3d"),
            lambda: _call_if_present(app, "show_export_sh3d_dialog"),
        ),
        (
            "export.glb",
            "Export 3D Model (.glb)...",
            "Export",
            "",
            "Export the 3D scene as a binary glTF (.glb) model",
            ("gltf", "glb", "3d"),
            lambda: _call_if_present(app, "show_export_glb_dialog"),
        ),
        (
            "export.obj",
            "Export 3D Model (.obj)...",
            "Export",
            "",
            "Export the 3D scene as Wavefront OBJ (.obj + .mtl)",
            ("wavefront", "obj", "mtl", "3d"),
            lambda: _call_if_present(app, "show_export_obj_dialog"),
        ),
        (
            "export.blender",
            "Open 3D in Blender...",
            "Export",
            "",
            "Launch or live-sync the 3D building model in Blender",
            ("blender", "cycles", "sync"),
            lambda: _call_if_present(app, "on_open_in_blender", None, None),
        ),
        (
            "export.render_photo",
            "Render Image (Ray Trace)...",
            "Export",
            "",
            "Render a ray-traced preview image of the active 3D view",
            ("raytrace", "photo", "render", "path trace"),
            lambda: _call_if_present(app, "show_photo_render_dialog"),
        ),
        # Tools
        (
            "tools.project_summary",
            "Project Summary...",
            "Tools",
            "",
            "View live room areas, wall lengths, and fixture counts",
            ("area", "sq ft", "summary", "metrics"),
            lambda: _call_if_present(app, "on_project_summary", None, None),
        ),
        (
            "tools.building_units",
            "Building Units (Multi-Family)...",
            "Tools",
            "",
            "Configure 1-4 unit duplex/triplex/quadplex zones and mirroring",
            ("duplex", "triplex", "quadplex", "multi-family"),
            lambda: _call_if_present(app, "on_building_units", None, None),
        ),
        (
            "tools.layout_checks",
            "Check Architectural Layout...",
            "Tools",
            "Ctrl+Shift+L",
            "Run automated door swing, clearance, and code checks",
            ("code", "irc", "validate", "audit"),
            lambda: _call_if_present(app, "on_layout_checks", None, None),
        ),
        (
            "tools.wall_cleanup",
            "Clean Up & Heal Walls...",
            "Tools",
            "",
            "Detect and repair wall gaps, stubs, and overlapping segments",
            ("heal", "gaps", "merge", "topology"),
            lambda: _call_if_present(app, "on_wall_cleanup", None, None),
        ),
        (
            "tools.mcp_server",
            "Local MCP Server...",
            "Tools",
            "",
            "Configure local Model Context Protocol endpoint for AI clients",
            ("ai", "mcp", "json-rpc", "http"),
            lambda: _call_if_present(app, "on_mcp_server", None, None),
        ),
        (
            "tools.addon_manager",
            "Add-on Manager...",
            "Tools",
            "",
            "Install, enable, disable, or update EstiSketch plugins and Pro",
            ("plugins", "extensions", "pro"),
            lambda: _call_if_present(app, "on_addon_manager_clicked", None),
        ),
        (
            "tools.asset_pack_manager",
            "Manage 3D Asset Packs (.esk-pack)...",
            "Tools",
            "",
            "Install, toggle, or uninstall downloadable .esk-pack 3D model libraries",
            ("packs", "esk-pack", "library", "assets", "3d", "models"),
            lambda: _call_if_present(app, "show_asset_pack_manager_dialog"),
        ),
        (
            "tools.settings",
            "Open Settings...",
            "Settings",
            "Ctrl+,",
            "Configure application, snapping, defaults, and integrations",
            ("preferences", "config", "options"),
            lambda: _call_if_present(app, "on_settings_clicked", None),
        ),
        # Quick unit switches
        (
            "units.feet_inches",
            "Units: Switch to Imperial (feet & inches)",
            "Settings",
            "",
            "Display and parse measurements in feet and inches",
            ("imperial", "ft", "in", "measurement"),
            lambda: _apply_unit_system(app, "feet_inches"),
        ),
        (
            "units.meters",
            "Units: Switch to Metric (meters)",
            "Settings",
            "",
            "Display and parse measurements in meters",
            ("metric", "m", "measurement"),
            lambda: _apply_unit_system(app, "meters"),
        ),
        (
            "units.centimeters",
            "Units: Switch to Metric (centimeters)",
            "Settings",
            "",
            "Display and parse measurements in centimeters",
            ("metric", "cm", "measurement"),
            lambda: _apply_unit_system(app, "centimeters"),
        ),
        (
            "units.millimeters",
            "Units: Switch to Metric (millimeters)",
            "Settings",
            "",
            "Display and parse measurements in millimeters",
            ("metric", "mm", "measurement"),
            lambda: _apply_unit_system(app, "millimeters"),
        ),
        # Help & App
        (
            "help.welcome",
            "Welcome Panel",
            "Help",
            "",
            "Open the startup Welcome Panel and recent projects",
            ("start", "getting started"),
            lambda: _call_if_present(app, "on_welcome_panel_clicked", None),
        ),
        (
            "help.center",
            "Help Center",
            "Help",
            "F1",
            "Browse user guide, tutorials, and keyboard shortcuts",
            ("docs", "shortcuts", "manual"),
            lambda: _call_if_present(app, "on_help_clicked", None),
        ),
        (
            "help.video_tutorials",
            "Video Tutorials",
            "Help",
            "",
            "Watch EstiSketch video walkthroughs on YouTube",
            ("youtube", "videos", "walkthroughs", "playlist", "learn"),
            lambda: _call_if_present(app, "on_video_tutorials_clicked"),
        ),
        (
            "help.guided_tour",
            "Start Guided Tour",
            "Help",
            "",
            "Launch the step-by-step interactive beginner walkthrough",
            ("tutorial", "onboarding", "walkthrough", "first run", "learn", "beginner", "guide"),
            lambda: _call_if_present(app, "on_guided_tour_clicked"),
        ),
        (
            "help.website",
            "Visit estisketch.com",
            "Help",
            "",
            "Open the EstiSketch website in your browser",
            ("web", "downloads"),
            lambda: _call_if_present(app, "on_open_website", None, None),
        ),
        (
            "help.report_bug",
            "Report a Bug...",
            "Help",
            "",
            "Open bug reporting instructions and diagnostics",
            ("issue", "github", "feedback"),
            lambda: _call_if_present(app, "on_report_bug", None, None),
        ),
        (
            "help.check_updates",
            "Check for Updates...",
            "Help",
            "",
            "Check GitHub Releases for a newer EstiSketch version",
            ("version", "release", "upgrade"),
            lambda: _call_if_present(app, "on_check_updates", None, None),
        ),
        (
            "help.about",
            "About EstiSketch",
            "Help",
            "",
            "Show version, license, and credits",
            ("version", "info"),
            lambda: _call_if_present(app, "on_about_clicked", None),
        ),
        (
            "file.exit",
            "Exit EstiSketch",
            "File",
            "",
            "Close the application (prompting to save unsaved changes)",
            ("quit", "close"),
            lambda: _call_if_present(app, "on_exit", None, None),
        ),
    )
    for idx, (cid, label, cat, shortcut, desc, kws, cb) in enumerate(entries):
        commands.append(
            CommandSpec(
                command_id=cid,
                label=label,
                category=cat,
                description=desc,
                shortcut=shortcut,
                keywords=kws,
                order=idx,
                callback=cb,
            )
        )


def _append_settings_page_commands(app: object, commands: list[CommandSpec]) -> None:
    """Index every Settings category page (built-in and plugin-contributed)."""
    extra_by_page: dict[str, list[SettingGroup]] = {}
    plugin_ctx = getattr(app, "plugin_context", None)
    if plugin_ctx is not None:
        for page_id, group in getattr(plugin_ctx, "settings_groups", ()) or ():
            extra_by_page.setdefault(str(page_id), []).append(group)

    def _open_page(target_page_id: str) -> None:
        fn = getattr(app, "on_settings_clicked", None)
        if not callable(fn):
            return
        try:
            sig = inspect.signature(fn)
            if "initial_page_id" in sig.parameters:
                fn(None, initial_page_id=target_page_id)
                return
        except (TypeError, ValueError):
            pass
        fn(None)

    seen_pages: set[str] = set()
    for idx, page in enumerate(SETTINGS_PAGES, start=10):
        seen_pages.add(page.page_id)
        groups = list(page.groups) + extra_by_page.get(page.page_id, [])
        keywords: list[str] = ["settings", "preferences", page.page_id]
        for grp in groups:
            keywords.append(grp.title)
            for fld in grp.fields:
                keywords.append(fld.label)
        commands.append(
            CommandSpec(
                command_id=f"settings.page.{page.page_id}",
                label=f"Settings: {page.title}",
                category="Settings",
                description=f"Open Settings on the {page.title} page",
                keywords=tuple(keywords),
                order=idx,
                callback=lambda pid=page.page_id: _open_page(pid),
            )
        )

    for offset, (page_id, groups) in enumerate(extra_by_page.items(), start=50):
        if page_id in seen_pages:
            continue
        title = "Plugins" if page_id == "plugins" else page_id.replace("_", " ").title()
        keywords = ["settings", "preferences", page_id]
        for grp in groups:
            keywords.append(grp.title)
            for fld in grp.fields:
                keywords.append(fld.label)
        commands.append(
            CommandSpec(
                command_id=f"settings.page.{page_id}",
                label=f"Settings: {title}",
                category="Settings",
                description=f"Open Settings on the {title} page",
                keywords=tuple(keywords),
                order=offset,
                callback=lambda pid=page_id: _open_page(pid),
            )
        )


def _append_plugin_commands(app: object, commands: list[CommandSpec]) -> None:
    """Index explicit plugin commands, dynamic command providers, and fallback menu items."""
    plugin_ctx = getattr(app, "plugin_context", None)
    if plugin_ctx is None:
        return

    seen_ids: set[str] = {c.command_id for c in commands}
    seen_callbacks: set[int] = set()

    def _add_command(spec: CommandSpec) -> None:
        if not spec.command_id or spec.command_id in seen_ids:
            return
        seen_ids.add(spec.command_id)
        seen_callbacks.add(id(spec.callback))
        commands.append(spec)

    for static_cmd in getattr(plugin_ctx, "commands", ()) or ():
        if isinstance(static_cmd, CommandSpec):
            _add_command(static_cmd)

    sorted_fn = getattr(plugin_ctx, "sorted_command_providers", None)
    providers = (
        sorted_fn()
        if callable(sorted_fn)
        else list(getattr(plugin_ctx, "command_providers", ()) or ())
    )
    for provider in providers:
        try:
            produced = provider.get_commands()
        except Exception as exc:  # noqa: BLE001
            warnings.warn(
                f"Command provider '{getattr(provider, 'provider_id', 'unknown')}' failed: {exc}",
                UserWarning,
                stacklevel=2,
            )
            continue
        for cmd in produced or ():
            if isinstance(cmd, CommandSpec):
                _add_command(cmd)

    # Synthesize commands for plugins that only registered MenuItemSpec + ShortcutSpec.
    shortcut_by_cb: dict[int, str] = {}
    for sc in getattr(plugin_ctx, "shortcuts", ()) or ():
        if isinstance(sc, ShortcutSpec):
            formatted = format_shortcut_spec(sc)
            if formatted and id(sc.callback) not in shortcut_by_cb:
                shortcut_by_cb[id(sc.callback)] = formatted

    section_categories = {
        "file_new": "File",
        "file": "File",
        "file_import": "Import",
        "import": "Import",
        "export": "Export",
        "file_export": "Export",
        "tools": "Tools",
        "estimating": "Estimating",
    }

    menu_items: Sequence[MenuItemSpec] = getattr(plugin_ctx, "menu_items", ()) or ()
    for item in sorted(menu_items, key=lambda m: (m.order, m.label)):
        if not isinstance(item, MenuItemSpec):
            continue
        if id(item.callback) in seen_callbacks:
            continue
        cmd_id = f"plugin.menu.{item.action_name}"
        if cmd_id in seen_ids:
            continue
        seen_ids.add(cmd_id)
        seen_callbacks.add(id(item.callback))
        cat = section_categories.get(str(item.section or "").strip().lower(), "Plugins")
        commands.append(
            CommandSpec(
                command_id=cmd_id,
                label=item.label,
                category=cat,
                description="Plugin action",
                shortcut=shortcut_by_cb.get(id(item.callback), ""),
                keywords=("plugin", item.section, item.action_name),
                order=item.order,
                context="Plugin",
                callback=lambda cb=item.callback: _invoke_menu_callback(cb),
            )
        )


def _append_favorite_fixture_commands(app: object, commands: list[CommandSpec]) -> None:
    """Expose favorited fixtures from ``config.FAVORITE_FIXTURES`` as quick-place commands."""
    cfg = getattr(app, "config", None)
    raw_favs = getattr(cfg, "FAVORITE_FIXTURES", None) if cfg is not None else None
    if not isinstance(raw_favs, (list, tuple)) or not raw_favs:
        return
    from ..fixtures_catalog import FIXTURE_CATALOG

    seen: set[str] = set()
    for idx, sym_obj in enumerate(raw_favs):
        sym = str(sym_obj or "").strip()
        if not sym or sym in seen or sym not in FIXTURE_CATALOG:
            continue
        seen.add(sym)
        spec = FIXTURE_CATALOG[sym]
        label = str(spec.get("label") or sym)
        cat_label = str(spec.get("category") or "")

        def _place_fav(symbol: str = sym) -> None:
            canvas = getattr(app, "canvas", None)
            if canvas is not None:
                setattr(canvas, "active_fixture_type", symbol)
            _activate_2d_tool(app, "add_fixture")
            if canvas is not None:
                _call_if_present(canvas, "queue_draw")

        commands.append(
            CommandSpec(
                command_id=f"fixture.place.{sym}",
                label=f"Place Fixture: {label}",
                category="Favorites",
                description=f"Favorite fixture ({cat_label})" if cat_label else "Favorite fixture",
                keywords=("favorite", "fixture", "place", sym, cat_label),
                order=idx,
                callback=_place_fav,
            )
        )


def build_command_catalog(app: object) -> list[CommandSpec]:
    """Assemble the full live command catalog for ``app``.

    Includes active contextual selection/tool actions, pinned favorite fixtures,
    2D drafting tools, 3D viewport modes/cameras/styles, edit commands,
    file/import/export dialogs, settings pages, and plugin-registered commands.
    """
    commands: list[CommandSpec] = []
    _append_contextual_commands(app, commands)
    _append_favorite_fixture_commands(app, commands)
    _append_2d_tool_commands(app, commands)
    _append_view_and_3d_commands(app, commands)
    _append_edit_commands(app, commands)
    _append_file_io_and_dialog_commands(app, commands)
    _append_settings_page_commands(app, commands)
    _append_plugin_commands(app, commands)
    return commands


def _subsequence_score(token: str, text: str) -> int | None:
    """Return a positive fuzzy subsequence score if ``token`` matches ``text`` in order."""
    t_idx = 0
    t_len = len(token)
    if t_len == 0:
        return 0
    score = 0
    prev_match = -2
    for idx, ch in enumerate(text):
        if ch == token[t_idx]:
            if idx == 0 or text[idx - 1] in (" ", ":", "/", "-", "_", "(", "."):
                score += 12
            elif idx == prev_match + 1:
                score += 8
            else:
                score += 3
            prev_match = idx
            t_idx += 1
            if t_idx == t_len:
                # Penalize heavily spread-out matches slightly.
                return max(1, score - (idx - t_len) // 4)
    return None


def _score_token(token: str, command: CommandSpec) -> int | None:
    """Compute a relevance score for one lowercase query ``token`` against ``command``."""
    label = command.label.lower()
    category = command.category.lower()
    desc = command.description.lower()
    shortcut = command.shortcut.lower()
    keywords = " ".join(command.keywords).lower()

    if label == token:
        return 500
    if label.startswith(token):
        return 350
    label_words = [w for w in label.replace("/", " ").replace(":", " ").split() if w]
    if any(w.startswith(token) for w in label_words):
        return 260
    if token in label:
        return 200
    if category.startswith(token):
        return 140
    if token in category:
        return 115
    if shortcut and token in shortcut:
        return 110
    if token in keywords:
        return 95
    if token in desc:
        return 75

    sub_label = _subsequence_score(token, label)
    if sub_label is not None:
        return 40 + min(sub_label, 120)
    sub_cat_label = _subsequence_score(token, f"{category} {label}")
    if sub_cat_label is not None:
        return 20 + min(sub_cat_label, 80)
    return None


def filter_commands(
    commands: Sequence[CommandSpec],
    query: str,
    *,
    recent_ids: Sequence[str] = (),
    favorite_ids: Sequence[str] = (),
    include_disabled: bool = False,
) -> list[CommandMatch]:
    """Filter and rank ``commands`` for ``query`` using multi-token fuzzy matching.

    Args:
        commands: Available command catalog.
        query: Raw user search input (whitespace splits independent tokens).
        recent_ids: Recently executed ``command_id``s ordered most-recent first.
        favorite_ids: Pinned favorite ``command_id``s ordered first.
        include_disabled: When False, omits disabled commands from results.

    Returns:
        Ordered list of :class:`CommandMatch` objects with highest-relevance matches first.
    """
    recent_rank: dict[str, int] = {}
    for idx, cid in enumerate(recent_ids):
        if cid not in recent_rank:
            recent_rank[cid] = idx
    fav_rank: dict[str, int] = {}
    for idx, cid in enumerate(favorite_ids):
        if cid not in fav_rank:
            fav_rank[cid] = idx

    tokens = [tok for tok in query.strip().lower().split() if tok]
    matches: list[tuple[tuple[int, int, int, str], CommandMatch]] = []

    for cmd in commands:
        if not cmd.enabled and not include_disabled:
            continue
        is_recent = cmd.command_id in recent_rank
        is_favorite = cmd.command_id in fav_rank
        cat_prio = _CATEGORY_PRIORITY.get(cmd.category, 85)

        if not tokens:
            # Empty query: Pinned favorites first, then Contextual, then recent, then category.
            if is_favorite:
                group_rank = 0
                tie = fav_rank[cmd.command_id]
            elif cmd.category == "Contextual":
                group_rank = 1
                tie = cmd.order
            elif is_recent:
                group_rank = 2
                tie = recent_rank[cmd.command_id]
            else:
                group_rank = 3 + cat_prio
                tie = cmd.order
            enabled_penalty = 0 if cmd.enabled else 1
            sort_key = (enabled_penalty, group_rank, tie, cmd.label.lower())
            matches.append(
                (
                    sort_key,
                    CommandMatch(
                        command=cmd,
                        score=0,
                        is_recent=is_recent,
                        is_favorite=is_favorite,
                    ),
                )
            )
            continue

        total_score = 0
        matched_all = True
        for tok in tokens:
            tok_score = _score_token(tok, cmd)
            if tok_score is None:
                matched_all = False
                break
            total_score += tok_score
        if not matched_all:
            continue

        if len(tokens) > 1 and query.strip().lower() in cmd.label.lower():
            total_score += 180
        if cmd.category == "Contextual":
            total_score += 45
        if is_favorite:
            total_score += 35
        if is_recent:
            total_score += max(5, 30 - recent_rank[cmd.command_id] * 4)

        enabled_penalty = 0 if cmd.enabled else 1
        sort_key = (enabled_penalty, -total_score, cat_prio, cmd.label.lower())
        matches.append(
            (
                sort_key,
                CommandMatch(
                    command=cmd,
                    score=total_score,
                    is_recent=is_recent,
                    is_favorite=is_favorite,
                ),
            )
        )

    matches.sort(key=lambda pair: pair[0])
    return [pair[1] for pair in matches]
