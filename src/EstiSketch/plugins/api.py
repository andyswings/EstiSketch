"""Headless plugin contract and registration context for EstiSketch."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, Iterable, Protocol, Sequence

from ..models.building_units import (
    BuildingUnit,
    MultiUnitTakeoffSummary,
    UnitSummary,
    add_building_unit as _add_building_unit,
    assign_unit as _assign_unit,
    compute_multi_unit_takeoff as _compute_multi_unit_takeoff,
    compute_unit_summaries as _compute_unit_summaries,
    duplicate_unit_mirrored as _duplicate_unit_mirrored,
    sync_linked_units as _sync_linked_units,
)
from ..settings_schema import SettingGroup

PLUGIN_API_VERSION: int = 1
PLUGIN_ENTRY_POINT_GROUP: str = "estisketch.plugins"

VALID_MENU_SECTIONS: tuple[str, ...] = (
    "file_new",
    "file_import",
    "export",
    "tools",
    "estimating",
    "pro",
    "plugins",
)


@dataclass(frozen=True)
class PluginMetadata:
    """Identity and compatibility metadata declared by an EstiSketch plugin."""

    plugin_id: str
    name: str
    version: str
    description: str = ""
    api_version: int = PLUGIN_API_VERSION
    min_estisketch_version: str = ""


@dataclass(frozen=True)
class ToolbarButtonSpec:
    """Declarative specification for a plugin toolbar action button."""

    button_id: str
    label: str
    tooltip: str
    callback: Callable[[object], None]
    icon_path: str | None = None
    icon_name: str | None = None
    order: int = 100


@dataclass(frozen=True)
class MenuItemSpec:
    """Declarative specification for a plugin entry in the application File menu."""

    action_name: str
    label: str
    callback: Callable[..., None]
    section: str = "tools"
    order: int = 100


@dataclass(frozen=True)
class ShortcutSpec:
    """Declarative specification for a plugin keyboard shortcut."""

    key: str
    callback: Callable[[], None]
    ctrl: bool = False
    shift: bool = False
    alt: bool = False
    label: str = ""
    category: str = "Plugins"
    context: str = "2D"


@dataclass(frozen=True)
class BrandingSpec:
    """Optional application branding override supplied by an enabled plugin."""

    app_title: str | None = None
    splash_image_path: str | None = None
    app_icon_path: str | None = None
    app_icon_name: str | None = None
    priority: int = 0
    welcome_banner_path: str | None = None


@dataclass(frozen=True)
class WelcomeTemplateSpec:
    """Declarative specification for a plugin-provided Welcome Panel template."""

    template_id: str
    title: str
    category: str
    description: str
    callback: Callable[[], None]
    badge: str = ""
    order: int = 100


@dataclass(frozen=True)
class FramingViewProviderSpec:
    """Declarative hook letting a plugin supply 3D structural framing geometry."""

    provider_id: str
    build_members: Callable[[object, object, dict[str, object]], dict[str, object]]
    get_construction_type: Callable[[object], str]
    set_construction_type: Callable[[object, str], None]
    label: str = "Framing"
    check_access: Callable[[], bool] | None = None
    priority: int = 0
    get_roof_framing_method: Callable[[object], str] | None = None
    set_roof_framing_method: Callable[[object, str], None] | None = None
    get_post_footing_type: Callable[[object], str] | None = None
    set_post_footing_type: Callable[[object, str], None] | None = None
    post_footing_choices: tuple[str, ...] = ()
    on_edit_build_specs: Callable[[], None] | None = None


@dataclass(frozen=True)
class LightingPresetSpec:
    """Declarative sun/lighting preset shared between the 3D Display HUD and Render Studio."""

    preset_id: str
    label: str
    time_of_day_hour: float
    sun_azimuth_deg: float | None = None
    sun_elevation_deg: float | None = None
    exposure_ev: float = 0.0
    tone_mapper: str = "aces"
    sky_turbidity: float = 2.5
    description: str = ""


@dataclass(frozen=True)
class LightingProviderSpec:
    """Declarative hook supplying curated sun/lighting presets to the 3D viewport."""

    provider_id: str
    presets: tuple[LightingPresetSpec, ...]
    check_access: Callable[[], bool] | None = None
    priority: int = 0


@dataclass(frozen=True)
class CameraBookmarkProviderSpec:
    """Declarative hook for per-project saved 3D camera views stored via plugin extensions."""

    provider_id: str
    list_views: Callable[[object], Sequence[dict[str, object]]]
    save_view: Callable[[object, str, dict[str, object]], dict[str, object]]
    delete_view: Callable[[object, str], bool]
    check_access: Callable[[], bool] | None = None
    on_render_all_views: Callable[[], None] | None = None
    priority: int = 0


@dataclass(frozen=True)
class McpProviderSpec:
    """Declarative hook letting a plugin register MCP tools and resources."""

    provider_id: str
    register_mcp: Callable[[object, object], None]
    on_open_ai_setup: Callable[[], None] | None = None
    priority: int = 0


@dataclass(frozen=True)
class CommandSpec:
    """Declarative command surfaced in the global ``Ctrl+K`` Command Palette."""

    command_id: str
    label: str
    category: str
    callback: Callable[[], None]
    description: str = ""
    shortcut: str = ""
    keywords: tuple[str, ...] = ()
    enabled: bool = True
    order: int = 100
    context: str = ""


@dataclass(frozen=True)
class CommandProviderSpec:
    """Dynamic command provider queried when opening the ``Ctrl+K`` Command Palette."""

    provider_id: str
    get_commands: Callable[[], Sequence[CommandSpec]]
    priority: int = 0


@dataclass(frozen=True)
class ProjectOverviewCardSpec:
    """Declarative hook for a compact plugin card in the ``PropertiesDock`` empty state."""

    card_id: str
    title: str
    get_summary: Callable[[object], str]
    action_label: str = ""
    on_action: Callable[[], None] | None = None
    get_detail: Callable[[object], str] | None = None
    get_badge: Callable[[object], str] | None = None
    is_visible: Callable[[object], bool] | None = None
    selector_label: str = ""
    get_selector_options: Callable[[object], Sequence[tuple[str, str]]] | None = None
    get_selected_option: Callable[[object], str | None] | None = None
    on_select_option: Callable[[str], None] | None = None
    priority: int = 0


@dataclass
class PluginContext:
    """Host context passed to ``EstiSketchPlugin.register`` at startup."""

    app: object | None = None
    window: object | None = None
    canvas: object | None = None
    config: object | None = None
    api_version: int = PLUGIN_API_VERSION
    toolbar_buttons: list[ToolbarButtonSpec] = field(default_factory=list)
    menu_items: list[MenuItemSpec] = field(default_factory=list)
    shortcuts: list[ShortcutSpec] = field(default_factory=list)
    settings_groups: list[tuple[str, SettingGroup]] = field(default_factory=list)
    settings_defaults: dict[str, object] = field(default_factory=dict)
    help_topics: list[object] = field(default_factory=list)
    branding: list[BrandingSpec] = field(default_factory=list)
    print_handlers: list[tuple[int, Callable[..., object]]] = field(default_factory=list)
    render_handlers: list[tuple[int, Callable[..., object]]] = field(default_factory=list)
    welcome_templates: list[WelcomeTemplateSpec] = field(default_factory=list)
    framing_providers: list[FramingViewProviderSpec] = field(default_factory=list)
    lighting_providers: list[LightingProviderSpec] = field(default_factory=list)
    camera_bookmark_providers: list[CameraBookmarkProviderSpec] = field(default_factory=list)
    mcp_providers: list[McpProviderSpec] = field(default_factory=list)
    commands: list[CommandSpec] = field(default_factory=list)
    command_providers: list[CommandProviderSpec] = field(default_factory=list)
    overview_cards: list[ProjectOverviewCardSpec] = field(default_factory=list)

    def register_toolbar_button(self, spec: ToolbarButtonSpec) -> None:
        """Register a toolbar button specification."""
        self.toolbar_buttons.append(spec)

    def register_menu_item(self, spec: MenuItemSpec) -> None:
        """Register a File menu item specification."""
        self.menu_items.append(spec)

    def register_shortcut(self, spec: ShortcutSpec) -> None:
        """Register a global keyboard shortcut specification."""
        self.shortcuts.append(spec)

    def register_settings_defaults(self, defaults: dict[str, object]) -> None:
        """Register plugin default configuration keys and apply missing values to config."""
        self.settings_defaults.update(defaults)
        if self.config is not None:
            for key, value in defaults.items():
                if not hasattr(self.config, key):
                    setattr(self.config, key, value)

    def register_settings_group(
        self,
        page_id: str,
        group: SettingGroup,
        defaults: dict[str, object] | None = None,
    ) -> None:
        """Register a settings group on a target Settings page alongside optional defaults."""
        self.settings_groups.append((page_id, group))
        if defaults:
            self.register_settings_defaults(defaults)

    def register_help_topic(self, topic: object) -> None:
        """Register a help topic payload."""
        self.help_topics.append(topic)

    def register_branding(self, spec: BrandingSpec) -> None:
        """Register an application branding override (splash image, title, icon)."""
        self.branding.append(spec)

    def register_welcome_template(self, spec: WelcomeTemplateSpec) -> None:
        """Register a starter template entry shown in the Welcome Panel."""
        self.welcome_templates.append(spec)

    def register_framing_provider(self, spec: FramingViewProviderSpec) -> None:
        """Register a 3D framing component provider displayed in the 3D viewport HUD."""
        self.framing_providers.append(spec)

    def active_framing_provider(self) -> FramingViewProviderSpec | None:
        """Return the highest-priority registered :class:`FramingViewProviderSpec`, if any."""
        if not self.framing_providers:
            return None
        return max(self.framing_providers, key=lambda item: item.priority)

    def register_lighting_provider(self, spec: LightingProviderSpec) -> None:
        """Register a curated sun/lighting preset provider for the 3D Display HUD."""
        self.lighting_providers.append(spec)

    def active_lighting_provider(self) -> LightingProviderSpec | None:
        """Return the highest-priority registered :class:`LightingProviderSpec`, if any."""
        if not self.lighting_providers:
            return None
        return max(self.lighting_providers, key=lambda item: item.priority)

    def register_camera_bookmark_provider(self, spec: CameraBookmarkProviderSpec) -> None:
        """Register a saved named camera bookmark provider for the 3D Camera HUD."""
        self.camera_bookmark_providers.append(spec)

    def active_camera_bookmark_provider(self) -> CameraBookmarkProviderSpec | None:
        """Return the highest-priority registered :class:`CameraBookmarkProviderSpec`, if any."""
        if not self.camera_bookmark_providers:
            return None
        return max(self.camera_bookmark_providers, key=lambda item: item.priority)

    def register_mcp_provider(self, spec: McpProviderSpec) -> None:
        """Register an MCP tool/resource provider for the local MCP server."""
        self.mcp_providers.append(spec)

    def sorted_mcp_providers(self) -> list[McpProviderSpec]:
        """Return registered MCP providers ordered by descending priority, then ID."""
        return sorted(
            self.mcp_providers,
            key=lambda item: (-item.priority, item.provider_id),
        )

    def register_command(self, spec: CommandSpec) -> None:
        """Register a static command entry for the global ``Ctrl+K`` Command Palette."""
        self.commands.append(spec)

    def register_command_provider(self, spec: CommandProviderSpec) -> None:
        """Register a dynamic command provider queried when the Command Palette opens."""
        self.command_providers.append(spec)

    def sorted_command_providers(self) -> list[CommandProviderSpec]:
        """Return registered command providers ordered by descending priority, then ID."""
        return sorted(
            self.command_providers,
            key=lambda item: (-item.priority, item.provider_id),
        )

    def register_overview_card(self, spec: ProjectOverviewCardSpec) -> None:
        """Register a project overview card displayed in the ``PropertiesDock`` empty state."""
        self.overview_cards.append(spec)

    def sorted_overview_cards(self) -> list[ProjectOverviewCardSpec]:
        """Return registered overview cards ordered by descending priority, then ID."""
        return sorted(
            self.overview_cards,
            key=lambda item: (-item.priority, item.card_id),
        )

    def active_branding(self) -> BrandingSpec | None:
        """Return the highest-priority registered :class:`BrandingSpec`, if any."""
        if not self.branding:
            return None
        return max(self.branding, key=lambda item: item.priority)

    def register_print_handler(
        self,
        handler: Callable[..., object],
        priority: int = 0,
    ) -> None:
        """Register a custom Print / Export dialog handler overriding basic print."""
        self.print_handlers.append((int(priority), handler))

    def active_print_handler(self) -> Callable[..., object] | None:
        """Return the highest-priority registered print handler, if any."""
        if not self.print_handlers:
            return None
        _prio, handler = max(self.print_handlers, key=lambda item: item[0])
        return handler

    def register_render_handler(
        self,
        handler: Callable[..., object],
        priority: int = 0,
    ) -> None:
        """Register a custom photo/ray-trace render dialog handler overriding Free preview."""
        self.render_handlers.append((int(priority), handler))

    def active_render_handler(self) -> Callable[..., object] | None:
        """Return the highest-priority registered render handler, if any."""
        if not self.render_handlers:
            return None
        _prio, handler = max(self.render_handlers, key=lambda item: item[0])
        return handler

    def save_config(self) -> None:
        """Persist ``self.config.__dict__`` using EstiSketch user configuration storage."""
        if self.config is None:
            return
        from .. import config as app_config

        data = getattr(self.config, "__dict__", None)
        if isinstance(data, dict):
            app_config.save_config(data)

    def get_extension_bytes(self, plugin_id: str, rel_path: str) -> bytes | None:
        """Read a binary extension payload stored on the active canvas."""
        if self.canvas is None:
            return None
        extensions = getattr(self.canvas, "plugin_extensions", None)
        if not isinstance(extensions, dict):
            return None
        plugin_map = extensions.get(plugin_id)
        if not isinstance(plugin_map, dict):
            return None
        payload = plugin_map.get(rel_path)
        return bytes(payload) if isinstance(payload, (bytes, bytearray)) else None

    def set_extension_bytes(self, plugin_id: str, rel_path: str, data: bytes) -> None:
        """Store a binary extension payload on the active canvas for ``.esk`` persistence."""
        if self.canvas is None:
            return
        extensions = getattr(self.canvas, "plugin_extensions", None)
        if not isinstance(extensions, dict):
            extensions = {}
            setattr(self.canvas, "plugin_extensions", extensions)
        plugin_map = extensions.get(plugin_id)
        if not isinstance(plugin_map, dict):
            plugin_map = {}
            extensions[plugin_id] = plugin_map
        plugin_map[rel_path] = bytes(data)

    def get_xml_extension(self, plugin_id: str) -> str | None:
        """Read a string/XML extension payload stored on the active canvas."""
        if self.canvas is None:
            return None
        extensions = getattr(self.canvas, "plugin_xml_extensions", None)
        if not isinstance(extensions, dict):
            return None
        val = extensions.get(plugin_id)
        return str(val) if val is not None else None

    def set_xml_extension(self, plugin_id: str, payload: str) -> None:
        """Store a string/XML extension payload on the active canvas."""
        if self.canvas is None:
            return
        extensions = getattr(self.canvas, "plugin_xml_extensions", None)
        if not isinstance(extensions, dict):
            extensions = {}
            setattr(self.canvas, "plugin_xml_extensions", extensions)
        extensions[plugin_id] = str(payload)

    def _require_canvas(self) -> object:
        if self.canvas is None:
            raise RuntimeError("No active canvas is attached to PluginContext.")
        return self.canvas

    def get_building_units(self) -> list[BuildingUnit]:
        """Return the list of ``BuildingUnit`` definitions on the active canvas."""
        if self.canvas is None:
            return []
        return list(getattr(self.canvas, "building_units", []) or [])

    def add_building_unit(self, name: str | None = None) -> BuildingUnit:
        """Create and append a new ``BuildingUnit`` (up to 4) on the active canvas."""
        canvas = self._require_canvas()
        units = getattr(canvas, "building_units", None)
        if not isinstance(units, list):
            units = []
            setattr(canvas, "building_units", units)
        unit = _add_building_unit(units, name=name)
        if hasattr(canvas, "queue_draw"):
            canvas.queue_draw()
        if hasattr(canvas, "emit"):
            canvas.emit("content-changed")
        return unit

    def assign_unit_to_objects(self, objects: Iterable[object], unit_id: str) -> int:
        """Tag ``objects`` with ``unit_id`` (``""`` clears the tag) and return count tagged."""
        canvas = self._require_canvas()
        units = list(getattr(canvas, "building_units", []) or [])
        count = _assign_unit(objects, unit_id, units)
        if count:
            if hasattr(canvas, "queue_draw"):
                canvas.queue_draw()
            if hasattr(canvas, "emit"):
                canvas.emit("content-changed")
        return count

    def duplicate_unit_mirrored(
        self,
        source_unit_id: str,
        *,
        axis: str = "x",
        coord: float | None = None,
        name: str | None = None,
        linked: bool = True,
    ) -> tuple[BuildingUnit, int]:
        """Create a mirrored (and optionally linked) unit from ``source_unit_id``."""
        canvas = self._require_canvas()
        result = _duplicate_unit_mirrored(
            canvas,
            source_unit_id,
            axis=axis,
            coord=coord,
            name=name,
            linked=linked,
        )
        if hasattr(canvas, "queue_draw"):
            canvas.queue_draw()
        if hasattr(canvas, "emit"):
            canvas.emit("content-changed")
        return result

    def sync_linked_units(self, source_unit_id: str | None = None) -> int:
        """Refresh linked mirrored units (all or those tracking ``source_unit_id``)."""
        canvas = self._require_canvas()
        count = _sync_linked_units(canvas, source_unit_id=source_unit_id)
        if count:
            if hasattr(canvas, "queue_draw"):
                canvas.queue_draw()
            if hasattr(canvas, "emit"):
                canvas.emit("content-changed")
        return count

    def get_unit_summaries(self) -> list[UnitSummary]:
        """Return per-unit room, wall, opening, and fixture summaries."""
        if self.canvas is None:
            return []
        units = list(getattr(self.canvas, "building_units", []) or [])
        return _compute_unit_summaries(self.canvas, units)

    def get_multi_unit_takeoff(self) -> MultiUnitTakeoffSummary:
        """Return per-unit and combined framing, drywall, and fixture takeoffs."""
        if self.canvas is None:
            return MultiUnitTakeoffSummary(units=())
        units = list(getattr(self.canvas, "building_units", []) or [])
        return _compute_multi_unit_takeoff(self.canvas, units)

    def set_unit_overlay_visible(self, visible: bool) -> None:
        """Toggle the 2D/3D building-unit color overlay on the active canvas."""
        canvas = self._require_canvas()
        setattr(canvas, "show_unit_overlay", bool(visible))
        if hasattr(canvas, "queue_draw"):
            canvas.queue_draw()
        if hasattr(canvas, "emit"):
            canvas.emit("content-changed")


class EstiSketchPlugin(Protocol):
    """Protocol implemented by EstiSketch plugin objects."""

    metadata: PluginMetadata

    def register(self, context: PluginContext) -> None:
        """Register plugin actions, UI extensions, and defaults on ``context``."""
