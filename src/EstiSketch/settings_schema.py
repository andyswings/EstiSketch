"""Headless settings schema, categorization, and normalization helpers.

Defines the structured categories, groups, field metadata, and bounds used by
``Dialogs/settings_ui.py`` and ``config.load_config()``. This module is strictly
free of GTK/Cairo imports so it can be unit-tested headlessly.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Callable, Iterator, Literal

from .measurement_utils import (
    UNITS_CENTIMETERS,
    UNITS_METERS,
    UNITS_MILLIMETERS,
    inches_to_unit,
    is_metric_system,
    metric_spin_step_digits,
    unit_label,
)
from .ui.workspace_prefs import (
    DOCK_SIDES,
    FLYOUT_GROUP_CHOICES,
    TOOLBAR_DENSITIES,
)

SettingKind = Literal["int", "float", "bool", "choice", "string", "file_path"]


@dataclass(frozen=True)
class SettingField:
    """Metadata describing one user-configurable application setting."""

    key: str
    label: str
    kind: SettingKind
    tooltip: str = ""
    min_value: float | None = None
    max_value: float | None = None
    step: float = 1.0
    digits: int = 0
    choices: tuple[tuple[str, str], ...] = ()
    depends_on: str | None = None
    placeholder: str = ""
    is_length: bool = False
    is_secret: bool = False


@dataclass(frozen=True)
class SettingGroup:
    """Logical section of related settings within a settings category page."""

    title: str
    description: str = ""
    fields: tuple[SettingField, ...] = ()
    action_label: str = ""
    action_callback: Callable[[], None] | None = None


@dataclass(frozen=True)
class SettingsPage:
    """Top-level category page displayed in the Settings sidebar."""

    page_id: str
    title: str
    icon_name: str
    groups: tuple[SettingGroup, ...]


_LEGACY_FILE_FORMAT_MAP = {
    "esk": "esk",
    ".esk": "esk",
    "xml": "xml",
    ".xml": "xml",
}


SETTINGS_PAGES: tuple[SettingsPage, ...] = (
    SettingsPage(
        page_id="general",
        title="General & Canvas",
        icon_name="preferences-desktop-display-symbolic",
        groups=(
            SettingGroup(
                title="Display",
                fields=(
                    SettingField(
                        key="UNITS",
                        label="Measurement units",
                        kind="choice",
                        tooltip=(
                            "Unit system for measurement labels and typed lengths. Unit-less "
                            "numbers typed in metric modes use the selected unit; explicit "
                            "suffixes (ft/in, m, cm, mm) are always accepted."
                        ),
                        choices=(
                            ("feet_inches", "Imperial (feet & inches)"),
                            ("meters", "Metric (meters)"),
                            ("centimeters", "Metric (centimeters)"),
                            ("millimeters", "Metric (millimeters)"),
                        ),
                    ),
                    SettingField(
                        key="SHOW_GRID",
                        label="Show grid",
                        kind="bool",
                        tooltip="Display the 2D drafting background grid.",
                    ),
                    SettingField(
                        key="SHOW_RULERS",
                        label="Show rulers",
                        kind="bool",
                        tooltip="Display top and left measurement rulers on the 2D canvas.",
                    ),
                    SettingField(
                        key="SHOW_ROOM_TAGS",
                        label="Show room tags & area labels",
                        kind="bool",
                        tooltip=(
                            "Render room names, numbers, and net areas on the 2D "
                            "canvas and prints."
                        ),
                    ),
                    SettingField(
                        key="SHOW_MEASUREMENT_HINTS",
                        label="Show live measurement hints",
                        kind="bool",
                        tooltip="Show live dimension/length readouts while drawing.",
                    ),
                    SettingField(
                        key="SHOW_PROPERTIES_PANEL",
                        label="Show Properties & Layers panel on startup",
                        kind="bool",
                        tooltip=(
                            "Show the right-hand Layers & Properties dock when launching "
                            "EstiSketch (you can toggle it anytime from the dock)."
                        ),
                    ),
                    SettingField(
                        key="SHOW_SPLASH_SCREEN",
                        label="Show splash screen on startup",
                        kind="bool",
                        tooltip=(
                            "Display the startup splash screen with loading progress "
                            "when launching EstiSketch."
                        ),
                    ),
                    SettingField(
                        key="SHOW_WELCOME_PANEL",
                        label="Show Welcome Panel on startup",
                        kind="bool",
                        tooltip=(
                            "Display the Welcome Panel with quick actions, templates, "
                            "and release info when launching EstiSketch."
                        ),
                    ),
                    SettingField(
                        key="SHOW_GUIDED_TOUR_ON_STARTUP",
                        label="Show Guided Tour on startup",
                        kind="bool",
                        tooltip=(
                            "Automatically start the beginner Guided Tour on startup "
                            "when opening a blank plan or sample project."
                        ),
                    ),
                    SettingField(
                        key="CHECK_FOR_UPDATES",
                        label="Check for updates on startup",
                        kind="bool",
                        tooltip=(
                            "Notify when a newer EstiSketch release is available "
                            "(never downloads automatically)."
                        ),
                    ),
                    SettingField(
                        key="LAYER_FOCUS_MODE",
                        label="Layer focus mode",
                        kind="bool",
                        tooltip="Fade inactive layers so the active layer stands out.",
                    ),
                ),
            ),
            SettingGroup(
                title="Appearance & 2D Style",
                fields=(
                    SettingField(
                        key="UI_THEME",
                        label="UI theme",
                        kind="choice",
                        tooltip="Follow system light/dark appearance or force Light/Dark mode.",
                        choices=(
                            ("system", "System Default"),
                            ("light", "Light"),
                            ("dark", "Dark"),
                        ),
                    ),
                    SettingField(
                        key="CANVAS_THEME",
                        label="2D canvas theme",
                        kind="choice",
                        tooltip="Background color scheme for the 2D drafting board.",
                        choices=(
                            ("auto", "Match UI Theme"),
                            ("light", "Classic Light Paper"),
                            ("dark", "Dark Drafting Board"),
                            ("warm_paper", "Warm Vellum Paper"),
                            ("blueprint_board", "Blueprint Board"),
                        ),
                    ),
                    SettingField(
                        key="RENDER_STYLE_2D",
                        label="2D rendering style",
                        kind="choice",
                        tooltip="Visual drafting style for the 2D floor plan view.",
                        choices=(
                            ("standard", "Standard"),
                            ("sketch", "Sketch"),
                            ("blueprint", "Blueprint"),
                            ("presentation", "Presentation"),
                        ),
                    ),
                    SettingField(
                        key="COLOR_BY_LAYER",
                        label="Color objects by layer",
                        kind="bool",
                        tooltip="Draw 2D objects using their assigned layer color.",
                    ),
                    SettingField(
                        key="SHOW_LINE_WEIGHTS",
                        label="Show line weights on screen",
                        kind="bool",
                        tooltip=(
                            "Render object and layer line weight overrides on the 2D canvas "
                            "(disable for uniform thin drafting lines)."
                        ),
                    ),
                    SettingField(
                        key="RENDER_QUALITY_3D",
                        label="3D render quality",
                        kind="choice",
                        tooltip=(
                            "Shadow filter quality and post-processing tier for the live "
                            "3D viewport (Performance, Standard, or Studio)."
                        ),
                        choices=(
                            ("performance", "Performance"),
                            ("standard", "Standard"),
                            ("studio", "Studio"),
                        ),
                    ),
                ),
            ),
            SettingGroup(
                title="Canvas & Scale",
                fields=(
                    SettingField(
                        key="GRID_SPACING",
                        label="Grid spacing (px)",
                        kind="float",
                        tooltip="Screen pixel spacing factor used for grid snapping.",
                        min_value=1.0,
                        max_value=240.0,
                        step=1.0,
                        digits=1,
                    ),
                    SettingField(
                        key="DEFAULT_ZOOM_LEVEL",
                        label="Default zoom level",
                        kind="float",
                        tooltip="Initial 2D canvas zoom multiplier (1.00 = 100%).",
                        min_value=0.1,
                        max_value=10.0,
                        step=0.1,
                        digits=2,
                    ),
                    SettingField(
                        key="PIXELS_PER_INCH",
                        label="Pixels per inch (at 100% zoom)",
                        kind="float",
                        tooltip="Base screen scale in pixels per model inch.",
                        min_value=0.25,
                        max_value=20.0,
                        step=0.25,
                        digits=2,
                    ),
                ),
            ),
            SettingGroup(
                title="Undo History",
                fields=(
                    SettingField(
                        key="ENABLE_UNDO_REDO_LIMIT",
                        label="Limit undo history size",
                        kind="bool",
                        tooltip="Cap the number of stored undo snapshots to bound memory use.",
                    ),
                    SettingField(
                        key="UNDO_REDO_LIMIT",
                        label="Maximum undo steps",
                        kind="int",
                        tooltip="Maximum number of undo snapshots retained when limited.",
                        min_value=5,
                        max_value=500,
                        step=5,
                        depends_on="ENABLE_UNDO_REDO_LIMIT",
                    ),
                ),
            ),
        ),
    ),
    SettingsPage(
        page_id="workspace_ui",
        title="Workspace / UI",
        icon_name="preferences-desktop-apps-symbolic",
        groups=(
            SettingGroup(
                title="Dock & Toolbar Layout",
                description=(
                    "Customize where the Layers & Properties dock sits, its default "
                    "width, and toolbar icon density."
                ),
                fields=(
                    SettingField(
                        key="DOCK_POSITION",
                        label="Properties dock position",
                        kind="choice",
                        tooltip="Dock the Layers & Properties panel on the left or right side.",
                        choices=DOCK_SIDES,
                    ),
                    SettingField(
                        key="SIDEBAR_WIDTH",
                        label="Default dock width (px)",
                        kind="int",
                        tooltip="Preferred width in pixels for the Layers & Properties dock.",
                        min_value=220,
                        max_value=560,
                        step=10,
                    ),
                    SettingField(
                        key="TOOLBAR_DENSITY",
                        label="Toolbar density",
                        kind="choice",
                        tooltip="Choose standard (24 px) or compact (20 px) toolbar icons.",
                        choices=TOOLBAR_DENSITIES,
                    ),
                ),
            ),
            SettingGroup(
                title="Toolbar Flyout Defaults",
                description=(
                    "Select which tool is shown by default inside each grouped "
                    "toolbar flyout button."
                ),
                fields=(
                    SettingField(
                        key="FLYOUT_DEFAULT_STRUCTURAL",
                        label="Structural flyout default",
                        kind="choice",
                        choices=FLYOUT_GROUP_CHOICES["structural"],
                    ),
                    SettingField(
                        key="FLYOUT_DEFAULT_INTERIOR",
                        label="Interior & Cabinets flyout default",
                        kind="choice",
                        choices=FLYOUT_GROUP_CHOICES["interior"],
                    ),
                    SettingField(
                        key="FLYOUT_DEFAULT_ROOF",
                        label="Roof Tools flyout default",
                        kind="choice",
                        choices=FLYOUT_GROUP_CHOICES["roof"],
                    ),
                    SettingField(
                        key="FLYOUT_DEFAULT_ANNOTATE",
                        label="Annotation Tools flyout default",
                        kind="choice",
                        choices=FLYOUT_GROUP_CHOICES["annotate"],
                    ),
                    SettingField(
                        key="FLYOUT_DEFAULT_SHAPES",
                        label="2D Drafting & Shapes flyout default",
                        kind="choice",
                        choices=FLYOUT_GROUP_CHOICES["shapes"],
                    ),
                ),
            ),
        ),
    ),
    SettingsPage(
        page_id="files",
        title="Files & Recovery",
        icon_name="document-save-symbolic",
        groups=(
            SettingGroup(
                title="Project Files",
                fields=(
                    SettingField(
                        key="DEFAULT_FILE_FORMAT",
                        label="Default project format",
                        kind="choice",
                        tooltip="Default format suggested when saving new projects.",
                        choices=(
                            ("esk", "EstiSketch Project Bundle (.esk)"),
                            ("xml", "Legacy XML Project (.xml)"),
                        ),
                    ),
                    SettingField(
                        key="MAX_RECENT_FILES",
                        label="Recent files limit",
                        kind="int",
                        tooltip="Maximum number of entries kept in Open Recent Project.",
                        min_value=1,
                        max_value=20,
                        step=1,
                    ),
                ),
            ),
            SettingGroup(
                title="Auto-Save & Crash Recovery",
                description=(
                    "Periodically writes a recovery snapshot while you have unsaved edits."
                ),
                fields=(
                    SettingField(
                        key="ENABLE_AUTO_SAVE",
                        label="Enable periodic auto-save",
                        kind="bool",
                        tooltip="Automatically save recovery snapshots in the background.",
                    ),
                    SettingField(
                        key="AUTO_SAVE_INTERVAL",
                        label="Auto-save interval (minutes)",
                        kind="int",
                        tooltip="How often unsaved edits are written to recovery storage.",
                        min_value=1,
                        max_value=60,
                        step=1,
                        depends_on="ENABLE_AUTO_SAVE",
                    ),
                ),
            ),
            SettingGroup(
                title="Rolling Backups",
                description=(
                    "Copies the previous saved file to the backups folder before overwriting."
                ),
                fields=(
                    SettingField(
                        key="ENABLE_ROLLING_BACKUPS",
                        label="Keep rolling backups on save",
                        kind="bool",
                        tooltip="Preserve prior saved versions when saving over an existing file.",
                    ),
                    SettingField(
                        key="MAX_BACKUP_COUNT",
                        label="Backups kept per project",
                        kind="int",
                        tooltip="Number of rolling backup files retained per project.",
                        min_value=1,
                        max_value=50,
                        step=1,
                        depends_on="ENABLE_ROLLING_BACKUPS",
                    ),
                ),
            ),
        ),
    ),
    SettingsPage(
        page_id="snapping",
        title="Snapping & Precision",
        icon_name="view-grid-symbolic",
        groups=(
            SettingGroup(
                title="Snap Modes",
                fields=(
                    SettingField(
                        key="SNAP_ENABLED",
                        label="Enable snapping",
                        kind="bool",
                        tooltip="Master toggle for geometric, grid, and angle snapping.",
                    ),
                    SettingField(
                        key="SNAP_TO_GRID",
                        label="Snap to background grid",
                        kind="bool",
                        tooltip=(
                            "Snap placements to background grid intersections when no closer "
                            "geometric feature is nearby."
                        ),
                        depends_on="SNAP_ENABLED",
                    ),
                    SettingField(
                        key="ENABLE_CENTERLINE_SNAPPING",
                        label="Snap to wall intersections",
                        kind="bool",
                        tooltip="Include wall centerline/arc intersections as snap targets.",
                    ),
                    SettingField(
                        key="ENABLE_PERPENDICULAR_SNAPPING",
                        label="Snap perpendicular to previous wall",
                        kind="bool",
                        tooltip="Offer 90-degree perpendicular snaps from the last wall.",
                    ),
                    SettingField(
                        key="ENABLE_SMART_GUIDES",
                        label="Smart guides (equal-spacing suggestions)",
                        kind="bool",
                        tooltip=(
                            "Suggest equal spacing and distribution guides when placing "
                            "or moving fixtures and columns."
                        ),
                        depends_on="SNAP_ENABLED",
                    ),
                    SettingField(
                        key="ENABLE_POLAR_TRACKING",
                        label="Polar object snap tracking",
                        kind="bool",
                        tooltip=(
                            "Track polar angle rays and intersections from hovered snap "
                            "points and active segments."
                        ),
                        depends_on="SNAP_ENABLED",
                    ),
                ),
            ),
            SettingGroup(
                title="Tolerances & Angles",
                fields=(
                    SettingField(
                        key="SNAP_THRESHOLD",
                        label="Snap threshold (inches)",
                        kind="float",
                        tooltip="Maximum cursor distance in model inches for snap capture.",
                        min_value=0.5,
                        max_value=48.0,
                        step=0.5,
                        digits=1,
                        is_length=True,
                    ),
                    SettingField(
                        key="WALL_JOIN_TOLERANCE",
                        label="Wall join tolerance (inches)",
                        kind="float",
                        tooltip="Endpoint distance threshold for joining walls.",
                        min_value=0.5,
                        max_value=48.0,
                        step=0.5,
                        digits=1,
                        is_length=True,
                    ),
                    SettingField(
                        key="JOINT_SNAP_TOLERANCE",
                        label="Connected joint tolerance (inches)",
                        kind="float",
                        tooltip="Tolerance for keeping connected wall endpoints linked.",
                        min_value=0.1,
                        max_value=24.0,
                        step=0.25,
                        digits=2,
                        is_length=True,
                    ),
                    SettingField(
                        key="SNAP_TO_ANGLE_INCREMENT",
                        label="Angle snap increment (degrees)",
                        kind="float",
                        tooltip="Angular step in degrees used for directional snapping.",
                        min_value=1.0,
                        max_value=90.0,
                        step=2.5,
                        digits=1,
                    ),
                ),
            ),
            SettingGroup(
                title="Wall Length Precision",
                fields=(
                    SettingField(
                        key="WALL_LENGTH_SNAP_INCREMENT",
                        label="Wall length increment (inches)",
                        kind="float",
                        tooltip="Quantize drawn wall lengths to this inch increment (0 = off).",
                        min_value=0.0,
                        max_value=12.0,
                        step=0.25,
                        digits=2,
                        is_length=True,
                    ),
                    SettingField(
                        key="WALL_NEAR_FOOT_TOLERANCE",
                        label="Near-foot tolerance (inches)",
                        kind="float",
                        tooltip="Distance from an exact whole foot considered 'near-foot'.",
                        min_value=0.0,
                        max_value=6.0,
                        step=0.1,
                        digits=2,
                        is_length=True,
                    ),
                    SettingField(
                        key="WALL_NEAR_FOOT_BEHAVIOR",
                        label="Near-foot length fix",
                        kind="choice",
                        tooltip="How walls drawn close to a whole foot are handled.",
                        choices=(
                            ("auto", "Auto-Snap to Nearest Foot"),
                            ("prompt", "Prompt Before Snapping"),
                            ("off", "Off"),
                        ),
                    ),
                ),
            ),
        ),
    ),
    SettingsPage(
        page_id="defaults",
        title="Drawing Defaults",
        icon_name="applications-engineering-symbolic",
        groups=(
            SettingGroup(
                title="Walls & Levels",
                fields=(
                    SettingField(
                        key="DEFAULT_WALL_HEIGHT",
                        label="Default wall height (inches)",
                        kind="float",
                        tooltip="Default height in inches for newly drawn walls.",
                        min_value=12.0,
                        max_value=360.0,
                        step=1.0,
                        digits=1,
                        is_length=True,
                    ),
                    SettingField(
                        key="DEFAULT_WALL_WIDTH",
                        label="Default wall thickness (inches)",
                        kind="float",
                        tooltip="Default wall thickness in inches (e.g., 5.5 for 2x6).",
                        min_value=1.0,
                        max_value=36.0,
                        step=0.5,
                        digits=2,
                        is_length=True,
                    ),
                    SettingField(
                        key="DEFAULT_LEVEL_HEIGHT",
                        label="Default level height (inches)",
                        kind="float",
                        tooltip="Default story height in inches when adding new levels.",
                        min_value=12.0,
                        max_value=360.0,
                        step=1.0,
                        digits=1,
                        is_length=True,
                    ),
                    SettingField(
                        key="POLYLINE_TYPE",
                        label="Default polyline style",
                        kind="choice",
                        tooltip="Default stroke style for newly drawn polylines.",
                        choices=(
                            ("solid", "Solid"),
                            ("dashed", "Dashed"),
                        ),
                    ),
                ),
            ),
            SettingGroup(
                title="Doors",
                fields=(
                    SettingField(
                        key="DEFAULT_DOOR_TYPE",
                        label="Default door type",
                        kind="choice",
                        choices=(
                            ("single", "Single"),
                            ("double", "Double"),
                            ("sliding", "Sliding"),
                            ("pocket", "Pocket"),
                            ("bi-fold", "Bi-Fold"),
                            ("double bi-fold", "Double Bi-Fold"),
                            ("frame", "Frame"),
                            ("garage", "Garage"),
                        ),
                    ),
                    SettingField(
                        key="DEFAULT_DOOR_WIDTH",
                        label="Default door width (inches)",
                        kind="float",
                        min_value=12.0,
                        max_value=240.0,
                        step=1.0,
                        digits=1,
                        is_length=True,
                    ),
                    SettingField(
                        key="DEFAULT_DOOR_HEIGHT",
                        label="Default door height (inches)",
                        kind="float",
                        min_value=36.0,
                        max_value=144.0,
                        step=1.0,
                        digits=1,
                        is_length=True,
                    ),
                ),
            ),
            SettingGroup(
                title="Windows",
                fields=(
                    SettingField(
                        key="DEFAULT_WINDOW_TYPE",
                        label="Default window type",
                        kind="choice",
                        choices=(
                            ("sliding", "Sliding"),
                            ("fixed", "Fixed"),
                            ("double-hung", "Double-Hung"),
                        ),
                    ),
                    SettingField(
                        key="DEFAULT_WINDOW_WIDTH",
                        label="Default window width (inches)",
                        kind="float",
                        min_value=12.0,
                        max_value=240.0,
                        step=1.0,
                        digits=1,
                        is_length=True,
                    ),
                    SettingField(
                        key="DEFAULT_WINDOW_HEIGHT",
                        label="Default window height (inches)",
                        kind="float",
                        min_value=12.0,
                        max_value=144.0,
                        step=1.0,
                        digits=1,
                        is_length=True,
                    ),
                ),
            ),
        ),
    ),
    SettingsPage(
        page_id="integrations",
        title="3D & Integrations",
        icon_name="applications-multimedia-symbolic",
        groups=(
            SettingGroup(
                title="Blender Integration",
                fields=(
                    SettingField(
                        key="BLENDER_EXECUTABLE",
                        label="Blender executable",
                        kind="file_path",
                        tooltip="Path to Blender binary (leave blank to auto-detect).",
                        placeholder="Auto-detect Blender",
                    ),
                    SettingField(
                        key="BLENDER_ASSET_SOURCE",
                        label="Blender 3D asset source",
                        kind="choice",
                        tooltip="Asset pipeline used when opening the scene in Blender.",
                        choices=(
                            ("estisketch", "EstiSketch Assets (No Add-on Needed)"),
                            ("auto", "Auto (Home Builder 5 if Installed)"),
                            ("hb5", "Home Builder 5 Add-on (Optional)"),
                        ),
                    ),
                ),
            ),
            SettingGroup(
                title="Add-ons & Plugins",
                fields=(
                    SettingField(
                        key="ADDON_REGISTRY_URL",
                        label="Add-on registry URL",
                        kind="string",
                        tooltip=(
                            "JSON catalog URL used by the Add-on Manager to browse "
                            "downloadable add-ons."
                        ),
                        placeholder="https://.../registry.json",
                    ),
                ),
            ),
            SettingGroup(
                title="Local MCP Server",
                description=(
                    "Local-only Model Context Protocol endpoint (127.0.0.1) for AI "
                    "assistants to inspect or draft in this project."
                ),
                fields=(
                    SettingField(
                        key="MCP_ENABLED",
                        label="Enable Local MCP Server",
                        kind="bool",
                        tooltip=(
                            "Opt-in local HTTP MCP listener on 127.0.0.1 while "
                            "EstiSketch is running."
                        ),
                    ),
                    SettingField(
                        key="MCP_PORT",
                        label="MCP Port",
                        kind="int",
                        min_value=1024,
                        max_value=65535,
                        step=1,
                        tooltip="Localhost TCP port for the Streamable HTTP MCP endpoint.",
                    ),
                    SettingField(
                        key="MCP_READ_ONLY",
                        label="Read-Only Mode",
                        kind="bool",
                        tooltip="Block mutating MCP tools and expose inspection tools only.",
                    ),
                    SettingField(
                        key="MCP_AUTH_TOKEN",
                        label="Bearer Auth Token (optional)",
                        kind="string",
                        tooltip=(
                            "Require Authorization: Bearer <token> on POST /mcp "
                            "(recommended if untrusted local processes exist)."
                        ),
                    ),
                ),
            ),
            SettingGroup(
                title="Diagnostics",
                fields=(
                    SettingField(
                        key="DEBUG",
                        label="Verbose debug logging",
                        kind="bool",
                        tooltip="Print extra interaction and diagnostic logs to stdout.",
                    ),
                ),
            ),
        ),
    ),
)


def iter_setting_fields() -> Iterator[SettingField]:
    """Yield every ``SettingField`` defined across all settings pages."""
    for page in SETTINGS_PAGES:
        for group in page.groups:
            for field in group.fields:
                yield field


def all_exposed_setting_keys() -> set[str]:
    """Return the set of all setting keys exposed in the Settings UI."""
    return {field.key for field in iter_setting_fields()}


def length_spin_spec(
    field: SettingField,
    unit_system: str,
) -> tuple[float, float, float, int]:
    """Return ``(min, max, step, digits)`` for displaying a length ``field``.

    Bounds are converted from stored inches into ``unit_system``.
    """
    min_in = 0.0 if field.min_value is None else float(field.min_value)
    max_in = 10000.0 if field.max_value is None else float(field.max_value)
    base_step = float(field.step or 1.0)
    if not is_metric_system(unit_system):
        return (min_in, max_in, base_step, int(field.digits))

    min_disp = inches_to_unit(min_in, unit_system)
    max_disp = inches_to_unit(max_in, unit_system)
    step_disp, digits = metric_spin_step_digits(base_step, unit_system)
    return (min_disp, max_disp, step_disp, digits)


def format_field_label(field: SettingField, unit_system: str) -> str:
    """Return the Settings UI label for ``field`` in ``unit_system``."""
    if not is_metric_system(unit_system):
        return field.label
    lbl = unit_label(unit_system)
    if field.key == "WALL_NEAR_FOOT_TOLERANCE":
        return f"Near-meter tolerance ({lbl})"
    if field.key == "WALL_NEAR_FOOT_BEHAVIOR":
        return "Near-meter length fix"
    if field.is_length:
        if field.label.endswith(" (inches)"):
            return f"{field.label[:-len(' (inches)')]} ({lbl})"
        return f"{field.label} ({lbl})"
    return field.label


def format_field_tooltip(field: SettingField, unit_system: str) -> str:
    """Return the Settings UI tooltip for ``field`` in ``unit_system``."""
    if not is_metric_system(unit_system):
        return field.tooltip
    lbl = unit_label(unit_system)
    wall_width_examples = {
        UNITS_MILLIMETERS: "140 mm",
        UNITS_CENTIMETERS: "14 cm",
        UNITS_METERS: "0.14 m",
    }
    metric_tooltips: dict[str, str] = {
        "SNAP_THRESHOLD": f"Maximum cursor distance in {lbl} for snap capture.",
        "WALL_LENGTH_SNAP_INCREMENT": (
            f"Quantize drawn wall lengths to this {lbl} increment (0 = off)."
        ),
        "WALL_NEAR_FOOT_TOLERANCE": (
            f"Distance in {lbl} from an exact whole meter considered 'near-meter'."
        ),
        "WALL_NEAR_FOOT_BEHAVIOR": "How walls drawn close to a whole meter are handled.",
        "DEFAULT_WALL_HEIGHT": f"Default height in {lbl} for newly drawn walls.",
        "DEFAULT_WALL_WIDTH": (
            f"Default wall thickness in {lbl} "
            f"(e.g., {wall_width_examples.get(unit_system, lbl)})."
        ),
        "DEFAULT_LEVEL_HEIGHT": f"Default story height in {lbl} when adding new levels.",
    }
    return metric_tooltips.get(field.key, field.tooltip)


def format_field_choices(
    field: SettingField,
    unit_system: str,
) -> tuple[tuple[str, str], ...]:
    """Return ``(choice_id, choice_label)`` tuples for ``field`` in ``unit_system``."""
    if field.key == "WALL_NEAR_FOOT_BEHAVIOR" and is_metric_system(unit_system):
        return (
            ("auto", "Auto-Snap to Nearest Meter"),
            ("prompt", "Prompt Before Snapping"),
            ("off", "Off"),
        )
    return field.choices


def _clamp_number(value: float, field: SettingField) -> float:
    if field.min_value is not None:
        value = max(float(field.min_value), value)
    if field.max_value is not None:
        value = min(float(field.max_value), value)
    return value


def coerce_setting_value(
    field: SettingField,
    raw_value: object,
    default_value: object,
) -> int | float | bool | str:
    """Coerce and clamp ``raw_value`` according to ``field`` metadata."""
    if field.kind == "bool":
        if isinstance(raw_value, bool):
            return raw_value
        if isinstance(raw_value, (int, float)):
            return bool(raw_value)
        if isinstance(raw_value, str):
            norm = raw_value.strip().lower()
            if norm in ("1", "true", "yes", "on"):
                return True
            if norm in ("0", "false", "no", "off"):
                return False
        return bool(default_value)

    if field.kind == "int":
        try:
            num = int(round(float(raw_value)))  # type: ignore[arg-type]
        except (TypeError, ValueError):
            num = int(round(float(default_value)))  # type: ignore[arg-type]
        return int(round(_clamp_number(float(num), field)))

    if field.kind == "float":
        try:
            num_f = float(raw_value)  # type: ignore[arg-type]
        except (TypeError, ValueError):
            num_f = float(default_value)  # type: ignore[arg-type]
        return float(_clamp_number(num_f, field))

    if field.kind == "choice":
        valid_ids = {choice_id for choice_id, _label in field.choices}
        text = str(raw_value).strip() if raw_value is not None else ""
        if field.key == "DEFAULT_FILE_FORMAT":
            text = _LEGACY_FILE_FORMAT_MAP.get(text.lower(), str(default_value))
        if text in valid_ids:
            return text
        fallback = str(default_value)
        if fallback in valid_ids:
            return fallback
        return field.choices[0][0] if field.choices else ""

    # "string" or "file_path"
    if raw_value is None:
        return str(default_value or "")
    return str(raw_value).strip()


def normalize_settings(
    settings: Mapping[str, object],
    defaults: Mapping[str, object],
) -> dict[str, object]:
    """Return a copy of ``settings`` with all schema fields typed and bounded."""
    normalized = dict(settings)
    for field in iter_setting_fields():
        default_val = defaults.get(field.key)
        raw_val = normalized.get(field.key, default_val)
        normalized[field.key] = coerce_setting_value(field, raw_val, default_val)
    return normalized
