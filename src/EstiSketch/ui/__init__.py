"""UI helpers and headless action/command registries for EstiSketch."""

from .command_registry import (
    CommandMatch,
    build_command_catalog,
    filter_commands,
    format_shortcut_spec,
)
from .context_actions import (
    ContextActionSpec,
    ContextBarState,
    resolve_context_actions,
)
from .properties_panel import RoofPropertiesPanel, bind_plane_pitch, bind_roof_overhang

__all__ = [
    "CommandMatch",
    "ContextActionSpec",
    "ContextBarState",
    "RoofPropertiesPanel",
    "bind_plane_pitch",
    "bind_roof_overhang",
    "build_command_catalog",
    "filter_commands",
    "format_shortcut_spec",
    "resolve_context_actions",
]
