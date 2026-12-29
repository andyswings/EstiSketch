"""UI helpers and headless action/command registries for EstiSketch."""

from __future__ import annotations

from importlib import import_module

_EXPORTS: dict[str, tuple[str, str]] = {
    "CommandMatch": (".command_registry", "CommandMatch"),
    "build_command_catalog": (".command_registry", "build_command_catalog"),
    "filter_commands": (".command_registry", "filter_commands"),
    "format_shortcut_spec": (".command_registry", "format_shortcut_spec"),
    "ContextActionSpec": (".context_actions", "ContextActionSpec"),
    "ContextBarState": (".context_actions", "ContextBarState"),
    "resolve_context_actions": (".context_actions", "resolve_context_actions"),
    "RoofPropertiesPanel": (".properties_panel", "RoofPropertiesPanel"),
    "bind_plane_pitch": (".properties_panel", "bind_plane_pitch"),
    "bind_roof_overhang": (".properties_panel", "bind_roof_overhang"),
}

__all__ = sorted(_EXPORTS.keys())


def __getattr__(name: str) -> object:
    target = _EXPORTS.get(name)
    if target is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    mod_name, attr_name = target
    mod = import_module(mod_name, __name__)
    val = getattr(mod, attr_name)
    globals()[name] = val
    return val
