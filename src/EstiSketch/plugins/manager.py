"""Plugin discovery, lifecycle, and error isolation for EstiSketch."""

from __future__ import annotations

from dataclasses import dataclass
from importlib import metadata as importlib_metadata
from importlib import util as importlib_util
from pathlib import Path
import sys
import warnings

from .. import config as app_config
from .api import (
    PLUGIN_API_VERSION,
    PLUGIN_ENTRY_POINT_GROUP,
    EstiSketchPlugin,
    PluginContext,
    PluginMetadata,
)


def get_user_plugins_dir(config_dir: str | Path | None = None) -> Path:
    """Return the user-writable plugin directory path."""
    return app_config.get_plugins_dir(config_dir)


@dataclass(frozen=True)
class PluginLoadError:
    """Recorded error from discovering, loading, or registering a plugin."""

    source: str
    error: str


def _coerce_plugin(obj: object, source: str) -> EstiSketchPlugin | None:
    """Coerce a plugin factory or instance into an ``EstiSketchPlugin``."""
    candidate = obj
    if isinstance(obj, type) or (callable(obj) and not hasattr(obj, "register")):
        candidate = obj()
    meta = getattr(candidate, "metadata", None)
    reg = getattr(candidate, "register", None)
    if not isinstance(meta, PluginMetadata) or not callable(reg):
        raise TypeError(
            f"Plugin from '{source}' must provide PluginMetadata 'metadata' and callable 'register'"
        )
    return candidate  # type: ignore[return-value]


class PluginManager:
    """Discovers and manages EstiSketch plugins across entry points and user directories."""

    def __init__(self) -> None:
        """Initialize an empty plugin manager."""
        self._loaded: dict[str, EstiSketchPlugin] = {}
        self.load_errors: list[PluginLoadError] = []
        self.context: PluginContext | None = None

    @property
    def loaded_plugins(self) -> list[PluginMetadata]:
        """Return metadata objects for all currently registered plugins."""
        return [plugin.metadata for plugin in self._loaded.values()]

    def _record_error(self, source: str, exc: BaseException | str) -> None:
        msg = f"{exc}"
        self.load_errors.append(PluginLoadError(source=source, error=msg))
        warnings.warn(f"Plugin load failure ({source}): {msg}", UserWarning, stacklevel=2)

    def discover_entry_points(
        self,
        group: str = PLUGIN_ENTRY_POINT_GROUP,
    ) -> list[tuple[str, EstiSketchPlugin]]:
        """Discover and instantiate plugins advertised via Python entry points."""
        discovered: list[tuple[str, EstiSketchPlugin]] = []
        eps = importlib_metadata.entry_points(group=group)
        for ep in eps:
            source = f"entry_point:{ep.name}"
            try:
                loaded_obj = ep.load()
                plugin = _coerce_plugin(loaded_obj, source)
                if plugin is not None:
                    discovered.append((source, plugin))
            except Exception as exc:
                self._record_error(source, exc)
        return discovered

    def _load_module_plugin(self, module_path: Path, module_name: str) -> EstiSketchPlugin | None:
        spec = importlib_util.spec_from_file_location(module_name, str(module_path))
        if spec is None or spec.loader is None:
            raise ImportError(f"Could not create module spec for '{module_path}'")
        module = importlib_util.module_from_spec(spec)
        sys.modules[module_name] = module
        spec.loader.exec_module(module)
        factory = getattr(module, "create_plugin", None)
        if callable(factory):
            return _coerce_plugin(factory, str(module_path))
        plugin_obj = getattr(module, "PLUGIN", None)
        if plugin_obj is not None:
            return _coerce_plugin(plugin_obj, str(module_path))
        raise AttributeError(
            f"Plugin module '{module_path}' defines neither create_plugin() nor PLUGIN"
        )

    def discover_user_plugins(
        self,
        plugins_dir: Path | None = None,
    ) -> list[tuple[str, EstiSketchPlugin]]:
        """Discover and instantiate plugins located in ``plugins_dir``."""
        target_dir = plugins_dir if plugins_dir is not None else get_user_plugins_dir()
        if not target_dir.is_dir():
            return []

        discovered: list[tuple[str, EstiSketchPlugin]] = []
        for entry in sorted(target_dir.iterdir(), key=lambda p: p.name):
            if entry.name.startswith("_"):
                continue
            if entry.is_file() and entry.suffix == ".py":
                mod_path = entry
                mod_name = f"estisketch_user_plugin_{entry.stem}"
            elif entry.is_dir() and (entry / "__init__.py").is_file():
                mod_path = entry / "__init__.py"
                mod_name = f"estisketch_user_plugin_{entry.name}"
            else:
                continue
            source = str(entry)
            try:
                plugin = self._load_module_plugin(mod_path, mod_name)
                if plugin is not None:
                    discovered.append((source, plugin))
            except Exception as exc:
                self._record_error(source, exc)
        return discovered

    def register_plugin(
        self,
        plugin: EstiSketchPlugin,
        context: PluginContext,
        source: str = "direct",
    ) -> bool:
        """Validate and register a single plugin onto ``context``."""
        meta = getattr(plugin, "metadata", None)
        if not isinstance(meta, PluginMetadata):
            self._record_error(source, "Missing valid PluginMetadata")
            return False
        if not meta.plugin_id or not meta.plugin_id.strip():
            self._record_error(source, "Plugin plugin_id must be non-empty")
            return False
        if meta.api_version > PLUGIN_API_VERSION:
            self._record_error(
                source,
                f"Plugin '{meta.plugin_id}' requires API v{meta.api_version} "
                f"(host supports <= v{PLUGIN_API_VERSION})",
            )
            return False
        if meta.plugin_id in self._loaded:
            self._record_error(source, f"Duplicate plugin_id '{meta.plugin_id}'")
            return False

        try:
            plugin.register(context)
        except Exception as exc:
            self._record_error(f"{source}:{meta.plugin_id}", exc)
            return False

        self._loaded[meta.plugin_id] = plugin
        return True

    def load_all(
        self,
        context: PluginContext,
        *,
        plugins_dir: Path | None = None,
        include_entry_points: bool = True,
        include_user_dir: bool = True,
    ) -> list[PluginMetadata]:
        """Discover and register all available plugins onto ``context``."""
        self.context = context
        candidates: list[tuple[str, EstiSketchPlugin]] = []
        if include_entry_points:
            candidates.extend(self.discover_entry_points())
        if include_user_dir:
            candidates.extend(self.discover_user_plugins(plugins_dir=plugins_dir))

        for source, plugin in candidates:
            self.register_plugin(plugin, context, source=source)

        return self.loaded_plugins

    def unload_all(self) -> None:
        """Call ``unregister()`` on loaded plugins exposing it and clear active state."""
        for plugin_id, plugin in list(self._loaded.items()):
            hook = getattr(plugin, "unregister", None)
            if callable(hook):
                try:
                    hook()
                except Exception as exc:
                    warnings.warn(
                        f"Plugin unregister failed ({plugin_id}): {exc}",
                        UserWarning,
                        stacklevel=2,
                    )
        self._loaded.clear()
        self.context = None


_active_manager: PluginManager | None = None


def get_active_plugin_manager() -> PluginManager | None:
    """Return the active process-level ``PluginManager``, if initialized."""
    return _active_manager


def set_active_plugin_manager(manager: PluginManager | None) -> None:
    """Set the active process-level ``PluginManager``."""
    global _active_manager
    _active_manager = manager
