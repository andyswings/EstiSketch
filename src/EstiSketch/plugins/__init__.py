"""Open-Core Plugin Host API for EstiSketch."""

from __future__ import annotations

from .api import (
    PLUGIN_API_VERSION,
    PLUGIN_ENTRY_POINT_GROUP,
    VALID_MENU_SECTIONS,
    BrandingSpec,
    CommandProviderSpec,
    CommandSpec,
    EstiSketchPlugin,
    FramingViewProviderSpec,
    McpProviderSpec,
    MenuItemSpec,
    PluginContext,
    PluginMetadata,
    ProjectOverviewCardSpec,
    ShortcutSpec,
    ToolbarButtonSpec,
    WelcomeTemplateSpec,
)
from .manager import (
    PluginLoadError,
    PluginManager,
    PluginRecord,
    discover_startup_branding,
    get_active_plugin_manager,
    get_user_plugins_dir,
    set_active_plugin_manager,
)

__all__ = [
    "BrandingSpec",
    "CommandProviderSpec",
    "CommandSpec",
    "EstiSketchPlugin",
    "FramingViewProviderSpec",
    "McpProviderSpec",
    "MenuItemSpec",
    "PLUGIN_API_VERSION",
    "PLUGIN_ENTRY_POINT_GROUP",
    "PluginContext",
    "PluginLoadError",
    "PluginManager",
    "PluginMetadata",
    "PluginRecord",
    "ProjectOverviewCardSpec",
    "ShortcutSpec",
    "ToolbarButtonSpec",
    "VALID_MENU_SECTIONS",
    "WelcomeTemplateSpec",
    "discover_startup_branding",
    "get_active_plugin_manager",
    "get_user_plugins_dir",
    "set_active_plugin_manager",
]
