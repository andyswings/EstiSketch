from __future__ import annotations

import json
import os
from pathlib import Path
import sys

from .measurement_utils import detect_locale_unit_system
from .security_utils import write_private_file
from .settings_schema import normalize_settings


def get_config_dir() -> str:
    """Return the writable per-user configuration directory for EstiSketch."""
    if sys.platform == "win32":
        base_dir = os.environ.get("APPDATA") or os.path.expanduser("~")
        return os.path.join(base_dir, "EstiSketch")
    if sys.platform == "darwin":
        xdg_config = os.environ.get("XDG_CONFIG_HOME")
        if xdg_config:
            return os.path.join(xdg_config, "estisketch")
        return os.path.join(
            os.path.expanduser("~"), "Library", "Application Support", "EstiSketch"
        )
    xdg_config = os.environ.get("XDG_CONFIG_HOME") or os.path.join(
        os.path.expanduser("~"), ".config"
    )
    return os.path.join(xdg_config, "estisketch")


def get_autosave_dir(config_dir: str | Path | None = None) -> Path:
    """Return the directory path used for periodic crash-recovery snapshots."""
    base = Path(config_dir) if config_dir is not None else Path(get_config_dir())
    return base / "autosave"


def get_backups_dir(config_dir: str | Path | None = None) -> Path:
    """Return the directory path used for rolling project file backups."""
    base = Path(config_dir) if config_dir is not None else Path(get_config_dir())
    return base / "backups"


def get_plugins_dir(config_dir: str | Path | None = None) -> Path:
    """Return the user plugin directory path."""
    base = Path(config_dir) if config_dir is not None else Path(get_config_dir())
    return base / "plugins"


# Use platform-appropriate writable config directory for user settings
CONFIG_DIR = get_config_dir()
CONFIG_FILE = os.path.join(CONFIG_DIR, "settings.json")
DEFAULT_ADDON_REGISTRY_URL = (
    "https://raw.githubusercontent.com/andrewr34/EstiSketch-Addons/main/registry.json"
)

DEFAULT_SETTINGS: dict[str, object] = {
    "WINDOW_TITLE": "EstiSketch",
    "WINDOW_WIDTH": 1024,
    "WINDOW_HEIGHT": 900,
    "SAVE_LABEL": "Save",
    "OPEN_LABEL": "Open File",
    "EXPORT_LABEL": "Export as PDF",
    "POINTER_LABEL": "Pointer Tool",
    "DRAW_WALLS_LABEL": "Draw Walls",
    "DRAW_ROOMS_LABEL": "Draw Rooms",
    "ADD_DOORS_LABEL": "Add Doors",
    "ADD_WINDOWS_LABEL": "Add Windows",
    "ADD_DIMENSION_LABEL": "Add Dimension Lines",
    "ADD_TEXT_LABEL": "Add Text",
    "ADD_CIRCLE_LABEL": "Add Circle",
    "ADD_ARC_LABEL": "Add Arc",
    "SETTINGS_LABEL": "Settings",
    "HELP_LABEL": "Help",
    "SETTINGS_TITLE": "Settings",
    "OK_LABEL": "OK",
    "CANCEL_LABEL": "Cancel",
    "DEFAULT_WALL_HEIGHT": 96.0,
    "DEFAULT_LEVEL_HEIGHT": 96.0,
    "DEFAULT_WALL_WIDTH": 5.5,
    "UNITS": "feet_inches",
    "SNAP_ENABLED": True,
    "SNAP_TO_GRID": False,
    "SNAP_THRESHOLD": 4,
    "SHOW_GRID": True,
    "SHOW_ROOM_TAGS": True,
    "UI_THEME": "system",
    "CANVAS_THEME": "auto",
    "RENDER_STYLE_2D": "standard",
    "RENDER_QUALITY_3D": "studio",
    "COLOR_BY_LAYER": False,
    "SHOW_LINE_WEIGHTS": True,
    "FONT": "Sans 10",
    "SHOW_RULERS": True,
    "WALL_DISPLAY_PATTERN": "solid",
    "CONSTRUCTION_TYPE": "stick",
    "DEFAULT_ZOOM_LEVEL": 1.0,
    "ENABLE_AUTO_SAVE": True,
    "AUTO_SAVE_INTERVAL": 5,
    "ENABLE_ROLLING_BACKUPS": True,
    "MAX_BACKUP_COUNT": 5,
    "GRID_SPACING": 20,
    "SHOW_GRID_LABELS": True,
    "PRECISION_LEVEL": 2,
    "SHOW_MEASUREMENT_HINTS": True,
    "DEFAULT_ROOM_HEIGHT": 96.0,
    "WALL_JOIN_TOLERANCE": 5,
    "WALL_LENGTH_SNAP_INCREMENT": 0.25,
    "WALL_NEAR_FOOT_TOLERANCE": 0.5,
    "WALL_NEAR_FOOT_BEHAVIOR": "auto",
    "SNAP_TO_ANGLE_INCREMENT": 22.5,
    "ENABLE_PERPENDICULAR_SNAPPING": True,
    "ENABLE_CENTERLINE_SNAPPING": True,
    "ENABLE_SMART_GUIDES": True,
    "ENABLE_POLAR_TRACKING": True,
    "ENABLE_UNDO_REDO_LIMIT": True,
    "UNDO_REDO_LIMIT": 50,
    "ENABLE_OBJECT_LOCKING": True,
    "DEFAULT_DIMENSION_STYLE": "inline",
    "ENABLE_DIMENSION_AUTO_UPDATE": True,
    "FONT_SIZE_DIMENSIONS": 12,
    "DEFAULT_FILE_FORMAT": "esk",
    "ENABLE_PDF_EXPORT_OPTIONS": True,
    "ALLOW_CURVED_WALLS": False,
    "DEFAULT_INTERIOR_WALL_MATERIAL": "Drywall",
    "DEFAULT_EXTERIOR_WALL_MATERIAL": "Brick",
    "DEFAULT_DOOR_TYPE": "single",
    "DEFAULT_DOOR_WIDTH": 36.0,
    "DEFAULT_DOOR_HEIGHT": 80.0,
    "DEFAULT_WINDOW_TYPE": "sliding",
    "DEFAULT_WINDOW_WIDTH": 48.0,
    "DEFAULT_WINDOW_HEIGHT": 36.0,
    "PIXELS_PER_INCH": 2.0,
    "RECENT_FILES": [],
    "MAX_RECENT_FILES": 6,
    "POLYLINE_TYPE": "solid",
    "SHOW_PROPERTIES_PANEL": True,
    "SHOW_SPLASH_SCREEN": True,
    "SHOW_WELCOME_PANEL": True,
    "SHOW_GUIDED_TOUR_ON_STARTUP": True,
    "CHECK_FOR_UPDATES": True,
    "SKIPPED_UPDATE_VERSION": "",
    "LAYERS_PROPERTIES_SPLIT": 200,
    "JOINT_SNAP_TOLERANCE": 1,
    "LAYER_FOCUS_MODE": False,
    "BLENDER_EXECUTABLE": "",
    "BLENDER_ASSET_SOURCE": "estisketch",
    "ADDON_REGISTRY_URL": DEFAULT_ADDON_REGISTRY_URL,
    "DISABLED_PLUGINS": [],
    "DISABLED_ASSET_PACKS": [],
    "FAVORITE_FIXTURES": [],
    "FAVORITE_COMMANDS": [],
    "RECENT_FIXTURES": [],
    "DOCK_POSITION": "right",
    "SIDEBAR_WIDTH": 320,
    "TOOLBAR_DENSITY": "normal",
    "FLYOUT_DEFAULT_STRUCTURAL": "add_column",
    "FLYOUT_DEFAULT_INTERIOR": "add_fixture",
    "FLYOUT_DEFAULT_ROOF": "design_roof",
    "FLYOUT_DEFAULT_ANNOTATE": "add_dimension",
    "FLYOUT_DEFAULT_SHAPES": "add_polyline",
    "MCP_ENABLED": False,
    "MCP_PORT": 8765,
    "MCP_READ_ONLY": False,
    "MCP_AUTH_TOKEN": "",
    "DEBUG": False
}


def load_config() -> dict[str, object]:
    """Load user settings merged on top of ``DEFAULT_SETTINGS``."""
    settings: dict[str, object] = DEFAULT_SETTINGS.copy()
    if os.path.exists(CONFIG_FILE):
        try:
            with open(CONFIG_FILE, "r", encoding="utf-8") as f:
                contents = f.read().strip()
                if contents:
                    loaded = json.loads(contents)
                    if isinstance(loaded, dict):
                        settings.update(loaded)
        except (json.JSONDecodeError, OSError):
            pass
    else:
        settings["UNITS"] = detect_locale_unit_system()
    return normalize_settings(settings, DEFAULT_SETTINGS)


def save_config(settings: dict[str, object]) -> None:
    """Persist user settings JSON atomically with owner-only permissions on POSIX."""
    write_private_file(Path(CONFIG_FILE), json.dumps(settings, indent=4))
