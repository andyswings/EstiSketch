"""Plugin discovery, lifecycle, and error isolation for EstiSketch."""

from __future__ import annotations

from dataclasses import dataclass
import importlib
from importlib import metadata as importlib_metadata
from importlib import util as importlib_util
import json
import os
from pathlib import Path
import shutil
import sys
import warnings

from .. import config as app_config
from .api import (
    PLUGIN_API_VERSION,
    PLUGIN_ENTRY_POINT_GROUP,
    BrandingSpec,
    EstiSketchPlugin,
    PluginContext,
    PluginMetadata,
)
from .installer import (
    ADDON_MANIFEST_NAME,
    InstalledAddonManifest,
    check_bundle_platform_compatibility,
    check_host_version_compatibility,
    inspect_addon_directory,
)


def get_user_plugins_dir(config_dir: str | Path | None = None) -> Path:
    """Return the user-writable plugin directory path."""
    return app_config.get_plugins_dir(config_dir)


@dataclass(frozen=True)
class PluginLoadError:
    """Recorded error from discovering, loading, or registering a plugin."""

    source: str
    error: str
    install_path: Path | None = None


class HostVersionRequiredError(RuntimeError):
    """Raised internally when a discovered add-on requires a newer EstiSketch host."""

    def __init__(self, manifest: InstalledAddonManifest, required_version: str) -> None:
        """Initialize with the add-on manifest and minimum required EstiSketch version."""
        super().__init__(
            f"Add-on '{manifest.name or manifest.addon_id}' requires "
            f"EstiSketch v{required_version} or newer."
        )
        self.manifest = manifest
        self.required_version = required_version


def _norm_path_key(path: Path) -> str:
    """Return a platform-normalized string key for deduplicating filesystem paths."""
    return os.path.normcase(str(path.resolve()))


def _resolve_error_install_path(err: PluginLoadError) -> Path | None:
    """Resolve the on-disk add-on path for a load error without breaking Windows drive letters."""
    if err.install_path is not None:
        return err.install_path if err.install_path.exists() else None
    if err.source.startswith("entry_point:"):
        return None
    direct = Path(err.source)
    if direct.exists():
        return direct
    head, sep, _tail = err.source.rpartition(":")
    if sep and len(head) > 1:
        candidate = Path(head)
        if candidate.exists():
            return candidate
    return None


@dataclass(frozen=True)
class PluginRecord:
    """Summary record for a discovered, loaded, disabled, or failed plugin."""

    plugin_id: str
    name: str
    version: str
    description: str
    source: str
    install_path: Path | None
    enabled: bool
    loaded: bool
    error: str | None = None
    requires_host_version: str | None = None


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


def _resolve_entry_point_target(target_spec: str) -> object:
    """Import ``module.path:attr`` specification from a manifest or pyproject."""
    mod_name, sep, attr_path = target_spec.partition(":")
    module = importlib.import_module(mod_name.strip())
    if not sep or not attr_path.strip():
        factory = getattr(module, "create_plugin", None)
        return factory if callable(factory) else module
    obj: object = module
    for part in attr_path.strip().split("."):
        obj = getattr(obj, part)
    return obj


class PluginManager:
    """Discovers and manages EstiSketch plugins across entry points and user directories."""

    def __init__(self) -> None:
        """Initialize an empty plugin manager."""
        self._loaded: dict[str, EstiSketchPlugin] = {}
        self._records: dict[str, PluginRecord] = {}
        self.load_errors: list[PluginLoadError] = []
        self.host_upgrade_required: list[PluginRecord] = []
        self._deferred_host_upgrades: list[tuple[InstalledAddonManifest, str]] = []
        self.context: PluginContext | None = None

    @property
    def loaded_plugins(self) -> list[PluginMetadata]:
        """Return metadata objects for all currently registered plugins."""
        return [plugin.metadata for plugin in self._loaded.values()]

    def get_records(self) -> list[PluginRecord]:
        """Return status records for all discovered, loaded, disabled, and failed plugins."""
        return list(self._records.values())

    def _record_error(
        self,
        source: str,
        exc: BaseException | str,
        *,
        install_path: Path | None = None,
    ) -> None:
        msg = f"{exc}"
        self.load_errors.append(
            PluginLoadError(source=source, error=msg, install_path=install_path)
        )
        warnings.warn(f"Plugin load failure ({source}): {msg}", UserWarning, stacklevel=2)

    def discover_entry_points(
        self,
        group: str = PLUGIN_ENTRY_POINT_GROUP,
        *,
        disabled_plugins: set[str] | None = None,
    ) -> list[tuple[str, EstiSketchPlugin]]:
        """Discover and instantiate enabled plugins advertised via Python entry points."""
        discovered: list[tuple[str, EstiSketchPlugin]] = []
        disabled_set = set(disabled_plugins or ())
        eps = importlib_metadata.entry_points(group=group)
        for ep in eps:
            if ep.name in disabled_set:
                self._records[ep.name] = PluginRecord(
                    plugin_id=ep.name,
                    name=ep.name,
                    version="",
                    description="",
                    source="entry_point",
                    install_path=None,
                    enabled=False,
                    loaded=False,
                    error=None,
                )
                continue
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

    def _load_bundle_plugins(self, bundle_dir: Path) -> list[EstiSketchPlugin]:
        manifest = inspect_addon_directory(bundle_dir)
        required_host = check_host_version_compatibility(manifest.min_estisketch_version)
        if required_host is not None:
            raise HostVersionRequiredError(manifest, required_host)
        compat_error = check_bundle_platform_compatibility(bundle_dir, manifest)
        if compat_error is not None:
            raise ImportError(compat_error)
        base_resolved = bundle_dir.resolve()
        inserted_path = False
        for rel_path in manifest.python_paths:
            candidate = (bundle_dir / rel_path).resolve()
            is_inside = candidate == base_resolved or base_resolved in candidate.parents
            if is_inside and candidate.is_dir():
                cand_str = str(candidate)
                if cand_str not in sys.path:
                    sys.path.append(cand_str)
                    inserted_path = True
        if inserted_path:
            importlib.invalidate_caches()

        plugins: list[EstiSketchPlugin] = []
        if manifest.entry_points:
            for ep_spec in manifest.entry_points.values():
                target = _resolve_entry_point_target(ep_spec)
                plugin = _coerce_plugin(target, str(bundle_dir))
                if plugin is not None:
                    plugins.append(plugin)
            return plugins

        init_path = bundle_dir / "__init__.py"
        if init_path.is_file():
            mod_name = f"estisketch_user_plugin_{bundle_dir.name}"
            plugin = self._load_module_plugin(init_path, mod_name)
            if plugin is not None:
                plugins.append(plugin)
        return plugins

    @staticmethod
    def _static_disabled_plugin_record(
        entry: Path,
        has_bundle_meta: bool,
        disabled_set: set[str],
    ) -> PluginRecord | None:
        """Return a disabled ``PluginRecord`` without importing/executing plugin code."""
        if not disabled_set:
            return None
        if entry.is_file() and entry.suffix == ".py":
            if entry.stem in disabled_set:
                return PluginRecord(
                    plugin_id=entry.stem,
                    name=entry.stem,
                    version="",
                    description="",
                    source="user",
                    install_path=entry,
                    enabled=False,
                    loaded=False,
                    error=None,
                )
            return None
        if not entry.is_dir():
            return None
        if has_bundle_meta:
            try:
                manifest = inspect_addon_directory(entry)
            except (ValueError, OSError, json.JSONDecodeError):
                return None
            ep_names = set(manifest.entry_points.keys())
            id_disabled = manifest.addon_id in disabled_set
            eps_disabled = bool(ep_names) and ep_names.issubset(disabled_set)
            if id_disabled or eps_disabled:
                return PluginRecord(
                    plugin_id=manifest.addon_id,
                    name=manifest.name,
                    version=manifest.version,
                    description=manifest.description,
                    source="user",
                    install_path=entry,
                    enabled=False,
                    loaded=False,
                    error=None,
                )
            return None
        if entry.name in disabled_set:
            return PluginRecord(
                plugin_id=entry.name,
                name=entry.name,
                version="",
                description="",
                source="user",
                install_path=entry,
                enabled=False,
                loaded=False,
                error=None,
            )
        return None

    def discover_user_plugins(
        self,
        plugins_dir: Path | None = None,
        *,
        disabled_plugins: set[str] | None = None,
    ) -> list[tuple[str, EstiSketchPlugin]]:
        """Discover and instantiate enabled plugins located in ``plugins_dir``."""
        target_dir = plugins_dir if plugins_dir is not None else get_user_plugins_dir()
        if not target_dir.is_dir():
            return []

        disabled_set = set(disabled_plugins or ())
        discovered: list[tuple[str, EstiSketchPlugin]] = []
        for entry in sorted(target_dir.iterdir(), key=lambda p: p.name):
            if entry.name.startswith("_"):
                continue
            source = str(entry)
            if entry.is_file() and entry.suffix == ".py":
                disabled_rec = self._static_disabled_plugin_record(entry, False, disabled_set)
                if disabled_rec is not None:
                    self._records[disabled_rec.plugin_id] = disabled_rec
                    continue
                mod_name = f"estisketch_user_plugin_{entry.stem}"
                try:
                    plugin = self._load_module_plugin(entry, mod_name)
                    if plugin is not None:
                        discovered.append((source, plugin))
                except Exception as exc:
                    self._record_error(source, exc, install_path=entry)
                continue

            if not entry.is_dir():
                continue

            has_bundle_meta = any((
                (entry / ADDON_MANIFEST_NAME).is_file(),
                (entry / "pyproject.toml").is_file(),
                any(p.is_dir() and p.name.endswith(".dist-info") for p in entry.iterdir()),
            ))
            disabled_rec = self._static_disabled_plugin_record(
                entry, has_bundle_meta, disabled_set
            )
            if disabled_rec is not None:
                self._records[disabled_rec.plugin_id] = disabled_rec
                continue
            if has_bundle_meta:
                try:
                    for plugin in self._load_bundle_plugins(entry):
                        discovered.append((source, plugin))
                except HostVersionRequiredError as exc:
                    self._deferred_host_upgrades.append((exc.manifest, exc.required_version))
                except Exception as exc:
                    self._record_error(source, exc, install_path=entry)
            elif (entry / "__init__.py").is_file():
                mod_name = f"estisketch_user_plugin_{entry.name}"
                try:
                    plugin = self._load_module_plugin(entry / "__init__.py", mod_name)
                    if plugin is not None:
                        discovered.append((source, plugin))
                except Exception as exc:
                    self._record_error(source, exc, install_path=entry)
        return discovered

    def register_plugin(
        self,
        plugin: EstiSketchPlugin,
        context: PluginContext,
        source: str = "direct",
        *,
        install_path: Path | None = None,
    ) -> bool:
        """Validate and register a single plugin onto ``context``."""
        meta = getattr(plugin, "metadata", None)
        if not isinstance(meta, PluginMetadata):
            self._record_error(source, "Missing valid PluginMetadata", install_path=install_path)
            return False
        if not meta.plugin_id or not meta.plugin_id.strip():
            self._record_error(
                source,
                "Plugin plugin_id must be non-empty",
                install_path=install_path,
            )
            return False
        if meta.api_version > PLUGIN_API_VERSION:
            self._record_error(
                source,
                f"Plugin '{meta.plugin_id}' requires API v{meta.api_version} "
                f"(host supports <= v{PLUGIN_API_VERSION})",
                install_path=install_path,
            )
            return False
        if meta.plugin_id in self._loaded:
            self._record_error(
                source,
                f"Duplicate plugin_id '{meta.plugin_id}'",
                install_path=install_path,
            )
            return False

        try:
            plugin.register(context)
        except Exception as exc:
            self._record_error(
                f"{source}:{meta.plugin_id}",
                exc,
                install_path=install_path,
            )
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
        disabled_plugins: set[str] | None = None,
    ) -> list[PluginMetadata]:
        """Discover and register all enabled plugins onto ``context``."""
        self.context = context
        self._records.clear()
        self.host_upgrade_required.clear()
        self._deferred_host_upgrades.clear()
        disabled_set = set(disabled_plugins or ())
        candidates: list[tuple[str, EstiSketchPlugin]] = []
        if include_entry_points:
            candidates.extend(self.discover_entry_points(disabled_plugins=disabled_set))
        if include_user_dir:
            candidates.extend(
                self.discover_user_plugins(
                    plugins_dir=plugins_dir,
                    disabled_plugins=disabled_set,
                )
            )

        seen_paths: set[str] = set()
        for source, plugin in candidates:
            meta = plugin.metadata
            is_ep = source.startswith("entry_point:")
            install_path = None if is_ep else Path(source)
            if install_path is not None:
                seen_paths.add(_norm_path_key(install_path))
            record_source = "entry_point" if is_ep else "user"

            if meta.plugin_id in disabled_set:
                self._records[meta.plugin_id] = PluginRecord(
                    plugin_id=meta.plugin_id,
                    name=meta.name,
                    version=meta.version,
                    description=meta.description,
                    source=record_source,
                    install_path=install_path,
                    enabled=False,
                    loaded=False,
                    error=None,
                )
                continue

            required_host = check_host_version_compatibility(
                getattr(meta, "min_estisketch_version", "")
            )
            if required_host is not None:
                rec = PluginRecord(
                    plugin_id=meta.plugin_id,
                    name=meta.name,
                    version=meta.version,
                    description=meta.description,
                    source=record_source,
                    install_path=install_path,
                    enabled=True,
                    loaded=False,
                    error=None,
                    requires_host_version=required_host,
                )
                self._records[meta.plugin_id] = rec
                self.host_upgrade_required.append(rec)
                continue

            err_before = len(self.load_errors)
            ok = self.register_plugin(
                plugin,
                context,
                source=source,
                install_path=install_path,
            )
            err_msg = (
                self.load_errors[-1].error
                if not ok and len(self.load_errors) > err_before
                else None
            )
            record_key = (
                f"{meta.plugin_id}@{source}"
                if meta.plugin_id in self._records
                else meta.plugin_id
            )
            self._records[record_key] = PluginRecord(
                plugin_id=meta.plugin_id,
                name=meta.name,
                version=meta.version,
                description=meta.description,
                source=record_source,
                install_path=install_path,
                enabled=True,
                loaded=ok,
                error=err_msg,
            )

        # Include deferred host-version-gated add-ons without marking them as errors.
        for manifest, required_host in self._deferred_host_upgrades:
            resolved_key = _norm_path_key(manifest.install_path)
            if resolved_key in seen_paths:
                continue
            seen_paths.add(resolved_key)
            is_enabled = manifest.addon_id not in disabled_set
            rec = PluginRecord(
                plugin_id=manifest.addon_id,
                name=manifest.name,
                version=manifest.version,
                description=manifest.description,
                source="user",
                install_path=manifest.install_path,
                enabled=is_enabled,
                loaded=False,
                error=None,
                requires_host_version=required_host,
            )
            self._records[f"upgrade:{manifest.install_path.name}"] = rec
            if is_enabled:
                self.host_upgrade_required.append(rec)

        # Include discovery failures so broken user add-ons remain visible & removable.
        for err in self.load_errors:
            err_path = _resolve_error_install_path(err)
            if err_path is None:
                continue
            resolved_key = _norm_path_key(err_path)
            if resolved_key in seen_paths:
                continue
            seen_paths.add(resolved_key)
            plugin_id = err_path.stem
            name = err_path.name
            version = ""
            description = ""
            if err_path.is_dir():
                try:
                    manifest = inspect_addon_directory(err_path)
                    plugin_id = manifest.addon_id or plugin_id
                    name = manifest.name or name
                    version = manifest.version
                    description = manifest.description
                except (ValueError, OSError, json.JSONDecodeError):
                    pass
            self._records[f"error:{err_path.name}"] = PluginRecord(
                plugin_id=plugin_id,
                name=name,
                version=version,
                description=description,
                source="user",
                install_path=err_path,
                enabled=plugin_id not in disabled_set,
                loaded=False,
                error=err.error,
            )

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

    def _purge_user_plugin_modules(self, target_dir: Path) -> None:
        """Evict pure-Python modules loaded from ``target_dir`` before reloading."""
        base_dir = target_dir.resolve()
        native_suffixes = (".so", ".pyd", ".dylib")

        for mod_name, mod in list(sys.modules.items()):
            if mod_name == "EstiSketch" or mod_name.startswith("EstiSketch."):
                continue
            mod_file = getattr(mod, "__file__", None)
            if mod_file and str(mod_file).lower().endswith(native_suffixes):
                continue
            evict = mod_name.startswith("estisketch_user_plugin_")
            if not evict and mod_file:
                try:
                    resolved = Path(mod_file).resolve()
                    evict = resolved == base_dir or base_dir in resolved.parents
                except OSError:
                    evict = False
            if evict:
                sys.modules.pop(mod_name, None)

        cleaned_path: list[str] = []
        for entry in sys.path:
            try:
                resolved_entry = Path(entry).resolve()
                is_user_path = resolved_entry == base_dir or base_dir in resolved_entry.parents
            except OSError:
                is_user_path = False
            if is_user_path and not Path(entry).exists():
                continue
            cleaned_path.append(entry)
        sys.path[:] = cleaned_path
        if base_dir.is_dir():
            for cache_dir in base_dir.rglob("__pycache__"):
                if cache_dir.is_dir():
                    shutil.rmtree(cache_dir, ignore_errors=True)
        importlib.invalidate_caches()

    def reload_all(
        self,
        context: PluginContext,
        *,
        plugins_dir: Path | None = None,
        include_entry_points: bool = True,
        include_user_dir: bool = True,
        disabled_plugins: set[str] | None = None,
        purge_user_modules: bool = True,
    ) -> list[PluginMetadata]:
        """Unload active plugins and reload all enabled plugins onto ``context``."""
        self.unload_all()
        self.load_errors.clear()
        self.host_upgrade_required.clear()
        self._deferred_host_upgrades.clear()
        if purge_user_modules and include_user_dir:
            target_dir = plugins_dir if plugins_dir is not None else get_user_plugins_dir()
            self._purge_user_plugin_modules(target_dir)
        return self.load_all(
            context,
            plugins_dir=plugins_dir,
            include_entry_points=include_entry_points,
            include_user_dir=include_user_dir,
            disabled_plugins=disabled_plugins,
        )


_active_manager: PluginManager | None = None


def get_active_plugin_manager() -> PluginManager | None:
    """Return the active process-level ``PluginManager``, if initialized."""
    return _active_manager


def set_active_plugin_manager(manager: PluginManager | None) -> None:
    """Set the active process-level ``PluginManager``."""
    global _active_manager
    _active_manager = manager


def discover_startup_branding(
    disabled_plugins: set[str] | None = None,
    user_plugins_dir: Path | None = None,
    *,
    include_entry_points: bool = True,
    include_user_dir: bool = True,
) -> BrandingSpec | None:
    """Inspect enabled plugins for a :class:`BrandingSpec` before main window creation.

    Never calls ``register()`` or creates GTK widgets; only reads ``plugin.get_branding()``
    or ``plugin.branding`` so the splash screen reflects active Pro branding immediately.
    """
    disabled = {str(pid).strip() for pid in (disabled_plugins or set()) if str(pid).strip()}
    probe = PluginManager()
    discovered: list[tuple[str, EstiSketchPlugin]] = []
    if include_entry_points:
        try:
            discovered.extend(probe.discover_entry_points())
        except Exception:
            pass
    if include_user_dir:
        try:
            discovered.extend(probe.discover_user_plugins(user_plugins_dir))
        except Exception:
            pass

    specs: list[BrandingSpec] = []
    seen_ids: set[str] = set()
    for _source, plugin in discovered:
        meta = getattr(plugin, "metadata", None)
        pid = str(getattr(meta, "plugin_id", "") or "").strip()
        if not pid or pid in disabled or pid in seen_ids:
            continue
        seen_ids.add(pid)
        try:
            getter = getattr(plugin, "get_branding", None)
            cand = getter() if callable(getter) else getattr(plugin, "branding", None)
        except Exception:
            continue
        if isinstance(cand, BrandingSpec):
            specs.append(cand)

    if not specs:
        return None
    return max(specs, key=lambda item: item.priority)
