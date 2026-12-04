"""Open-Core Plugin Host API for EstiSketch."""

from __future__ import annotations

from .api import (
    PLUGIN_API_VERSION,
    PLUGIN_ENTRY_POINT_GROUP,
    EstiSketchPlugin,
    MenuItemSpec,
    PluginContext,
    PluginMetadata,
    ShortcutSpec,
    ToolbarButtonSpec,
)
from .manager import (
    PluginLoadError,
    PluginManager,
    PluginRecord,
    get_active_plugin_manager,
    get_user_plugins_dir,
    set_active_plugin_manager,
)

__all__ = [
    "EstiSketchPlugin",
    "MenuItemSpec",
    "PLUGIN_API_VERSION",
    "PLUGIN_ENTRY_POINT_GROUP",
    "PluginContext",
    "PluginLoadError",
    "PluginManager",
    "PluginMetadata",
    "PluginRecord",
    "ShortcutSpec",
    "ToolbarButtonSpec",
    "get_active_plugin_manager",
    "get_user_plugins_dir",
    "set_active_plugin_manager",
]
