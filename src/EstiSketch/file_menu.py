"""Main application header menu builders (File, Tools, and Application Menu)."""

from __future__ import annotations

from dataclasses import dataclass
import sys
from typing import Sequence

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gio", "2.0")
from gi.repository import Gio, GLib, Gtk  # noqa: E402

from .Dialogs.window_utils import defer_after_popover  # noqa: E402
from .plugins.api import MenuItemSpec  # noqa: E402


@dataclass(frozen=True)
class HeaderMenus:
    """Container holding the top-bar menu buttons for File, Tools, and App Menu."""

    start_box: Gtk.Box
    file_button: Gtk.MenuButton
    tools_button: Gtk.MenuButton
    app_button: Gtk.MenuButton
    app: Gtk.Application | None = None


class _ButtonMenuPopover(Gtk.Popover):
    """Plain ``Gtk.Popover`` containing ``Gtk.Button`` rows for macOS Quartz reliability.

    On GTK4's macOS backend, ``Gtk.PopoverMenu`` can drop clicks before activating
    ``GAction`` items. Building explicit buttons that call ``popdown()`` and defer
    action activation via ``defer_after_popover()`` avoids Quartz popover grab bugs
    while exposing ``get_menu_model()`` for callers that inspect the menu structure.
    """

    def __init__(
        self,
        menu_model: Gio.Menu,
        *,
        app: Gtk.Application | None = None,
    ) -> None:
        super().__init__()
        self._menu_model = menu_model
        self._app = app
        self._action_buttons: dict[str, Gtk.Button] = {}

        self.set_has_arrow(True)
        self.set_autohide(True)

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        box.set_margin_top(6)
        box.set_margin_bottom(6)
        box.set_margin_start(6)
        box.set_margin_end(6)
        self._populate_box(box, menu_model)

        scrolled = Gtk.ScrolledWindow()
        scrolled.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scrolled.set_propagate_natural_width(True)
        scrolled.set_propagate_natural_height(True)
        scrolled.set_max_content_height(520)
        scrolled.set_child(box)
        self.set_child(scrolled)

    def get_menu_model(self) -> Gio.Menu:
        """Return the backing ``Gio.Menu`` model."""
        return self._menu_model

    def _populate_box(self, box: Gtk.Box, model: Gio.MenuModel) -> None:
        """Recursively append section headings, separators, and action buttons."""
        for idx in range(model.get_n_items()):
            section = model.get_item_link(idx, Gio.MENU_LINK_SECTION)
            submenu = model.get_item_link(idx, Gio.MENU_LINK_SUBMENU)
            linked = section if section is not None else submenu
            if linked is not None:
                if box.get_first_child() is not None:
                    box.append(Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL))
                lbl_var = model.get_item_attribute_value(idx, "label", None)
                if lbl_var is not None:
                    heading_text = lbl_var.get_string()
                    if heading_text:
                        heading = Gtk.Label(label=heading_text, xalign=0.0)
                        heading.add_css_class("dim-label")
                        heading.add_css_class("caption-heading")
                        heading.set_margin_start(8)
                        heading.set_margin_top(4)
                        heading.set_margin_bottom(2)
                        box.append(heading)
                self._populate_box(box, linked)
                continue

            lbl_var = model.get_item_attribute_value(idx, "label", None)
            action_var = model.get_item_attribute_value(idx, "action", None)
            if lbl_var is None or action_var is None:
                continue
            label_text = lbl_var.get_string()
            action_name = action_var.get_string()
            target_var = model.get_item_attribute_value(idx, "target", None)

            btn = Gtk.Button()
            btn.add_css_class("flat")
            btn.set_hexpand(True)
            row_label = Gtk.Label(label=label_text, xalign=0.0)
            row_label.set_hexpand(True)
            btn.set_child(row_label)
            btn.connect("clicked", self._on_item_clicked, action_name, target_var)
            self._action_buttons[action_name] = btn
            box.append(btn)

    def _on_item_clicked(
        self,
        _button: Gtk.Button,
        action_name: str,
        target: GLib.Variant | None,
    ) -> None:
        """Close the popover and activate the target action after Quartz teardown."""
        self.popdown()
        defer_after_popover(self._activate_menu_action, action_name, target)

    def _activate_menu_action(
        self,
        action_name: str,
        target: GLib.Variant | None,
    ) -> None:
        """Dispatch ``app.*`` actions on the ``Gtk.Application`` or fall back to widget."""
        target_app = self._app or Gio.Application.get_default()
        if all((
            action_name.startswith("app."),
            target_app is not None,
            hasattr(target_app, "activate_action"),
        )):
            target_app.activate_action(action_name[4:], target)
            return
        self.activate_action(action_name, target)


def _create_menu_popover(
    menu_model: Gio.Menu,
    app: Gtk.Application | None = None,
) -> Gtk.Popover:
    """Create a menu popover using explicit buttons on macOS and ``PopoverMenu`` elsewhere."""
    if sys.platform == "darwin":
        return _ButtonMenuPopover(menu_model, app=app)
    return Gtk.PopoverMenu.new_from_model(menu_model)


_SECTION_ALIASES: dict[str, str] = {
    "file": "file_new",
    "import": "file_import",
    "file_export": "export",
}


def _partition_plugin_items(
    plugin_items: Sequence[MenuItemSpec],
) -> dict[str, list[MenuItemSpec]]:
    """Group plugin menu entries by target section ordered cleanly."""
    by_section: dict[str, list[MenuItemSpec]] = {
        "file_new": [],
        "file_import": [],
        "export": [],
        "tools": [],
        "estimating": [],
        "pro": [],
        "plugins": [],
    }
    for item in sorted(plugin_items, key=lambda spec: (spec.order, spec.label)):
        raw_sec = str(item.section or "").strip().lower()
        norm_sec = _SECTION_ALIASES.get(raw_sec, raw_sec)
        target_sec = norm_sec if norm_sec in by_section else "plugins"
        by_section[target_sec].append(item)
    return by_section


def build_file_menu_model(
    plugin_items: Sequence[MenuItemSpec] = (),
    *,
    flatten_submenus: bool | None = None,
) -> Gio.Menu:
    """Build the ``File`` menu model (documents, save/print, Import, Export).

    Args:
        plugin_items: Registered plugin menu items to merge into matching sections.
        flatten_submenus: When ``True``, emit ``Import`` and ``Export`` as flat titled
            sections instead of nested submenus (workaround for GTK4 Quartz popover
            submenu issues). Defaults to ``True`` on macOS, ``False`` elsewhere.
    """
    if flatten_submenus is None:
        flatten_submenus = sys.platform == "darwin"

    by_section = _partition_plugin_items(plugin_items)
    menu_model = Gio.Menu()

    doc_sec = Gio.Menu()
    doc_sec.append("New", "app.new")
    doc_sec.append("Open", "app.open")
    doc_sec.append("Open Recent Project", "app.open_recent")
    doc_sec.append("Example Projects Gallery...", "app.browse_examples")
    for spec in by_section["file_new"]:
        doc_sec.append(spec.label, f"app.{spec.action_name}")
    menu_model.append_section(None, doc_sec)

    save_sec = Gio.Menu()
    save_sec.append("Save", "app.save")
    save_sec.append("Save As", "app.save_as")
    save_sec.append("Print / Export PDF...", "app.print")
    menu_model.append_section(None, save_sec)

    import_sub = Gio.Menu()
    import_sub.append("Blueprint Image...", "app.import_blueprint")
    import_sub.append("Sweet Home 3D (.sh3d)...", "app.import_sh3d")
    import_sub.append(
        "3D Fixture / Model (.obj / .glb / .gltf)...",
        "app.import_3d_asset",
    )
    import_sub.append(
        "PBR Material / Texture (.png / .jpg / .mtl)...",
        "app.import_material",
    )
    for spec in by_section["file_import"]:
        import_sub.append(spec.label, f"app.{spec.action_name}")

    export_sub = Gio.Menu()
    export_sub.append("Image (PNG / JPG)...", "app.export_image")
    export_sub.append("Sweet Home 3D (.sh3d)...", "app.export_sh3d")
    export_sub.append("3D Model (.glb)...", "app.export_glb")
    export_sub.append("3D Model (.obj)...", "app.export_obj")
    export_sub.append("Open 3D in Blender...", "app.open_in_blender")
    export_sub.append("Render Image (Ray Trace)...", "app.render_photo")
    for spec in by_section["export"]:
        export_sub.append(spec.label, f"app.{spec.action_name}")

    if flatten_submenus:
        menu_model.append_section("Import", import_sub)
        menu_model.append_section("Export", export_sub)
    else:
        io_sec = Gio.Menu()
        io_sec.append_submenu("Import", import_sub)
        io_sec.append_submenu("Export", export_sub)
        menu_model.append_section(None, io_sec)
    return menu_model


def build_tools_menu_model(
    plugin_items: Sequence[MenuItemSpec] = (),
) -> Gio.Menu:
    """Build the ``Tools`` menu model (drafting tools, checks, Estimating, Pro, Plugins)."""
    by_section = _partition_plugin_items(plugin_items)
    menu_model = Gio.Menu()

    tools_sec = Gio.Menu()
    tools_sec.append("Command Palette...", "app.command_palette")
    tools_sec.append("Project Summary...", "app.project_summary")
    tools_sec.append("Building Units (Multi-Family)...", "app.building_units")
    tools_sec.append("Check Architectural Layout...", "app.layout_checks")
    tools_sec.append("Clean Up & Heal Walls...", "app.wall_cleanup")
    tools_sec.append("Local MCP Server...", "app.mcp_server")
    for spec in by_section["tools"]:
        tools_sec.append(spec.label, f"app.{spec.action_name}")
    menu_model.append_section(None, tools_sec)

    if by_section["estimating"]:
        est_sec = Gio.Menu()
        for spec in by_section["estimating"]:
            est_sec.append(spec.label, f"app.{spec.action_name}")
        menu_model.append_section("Estimating", est_sec)

    if by_section["pro"]:
        pro_sec = Gio.Menu()
        for spec in by_section["pro"]:
            pro_sec.append(spec.label, f"app.{spec.action_name}")
        menu_model.append_section("EstiSketch Pro", pro_sec)

    if by_section["plugins"]:
        plugins_sec = Gio.Menu()
        for spec in by_section["plugins"]:
            plugins_sec.append(spec.label, f"app.{spec.action_name}")
        menu_model.append_section("Plugins", plugins_sec)

    return menu_model


def build_app_menu_model() -> Gio.Menu:
    """Build the right-side hamburger application menu model."""
    menu_model = Gio.Menu()

    prefs_sec = Gio.Menu()
    prefs_sec.append("Toggle Dark Mode", "app.toggle_dark_mode")
    prefs_sec.append("Add-on Manager...", "app.addon_manager")
    prefs_sec.append("Settings", "app.settings")
    menu_model.append_section(None, prefs_sec)

    help_sec = Gio.Menu()
    help_sec.append("Welcome Panel", "app.welcome_panel")
    help_sec.append("Guided Tour", "app.guided_tour")
    help_sec.append("Help Center", "app.help")
    help_sec.append("Video Tutorials", "app.video_tutorials")
    help_sec.append("Visit estisketch.com", "app.open_website")
    help_sec.append("Report a Bug...", "app.report_bug")
    help_sec.append("Check for Updates...", "app.check_updates")
    help_sec.append("About EstiSketch", "app.about")
    menu_model.append_section("Help", help_sec)

    exit_sec = Gio.Menu()
    exit_sec.append("Exit", "app.exit")
    menu_model.append_section(None, exit_sec)
    return menu_model


def build_macos_menubar(
    plugin_items: Sequence[MenuItemSpec] = (),
) -> Gio.Menu:
    """Build the native macOS global menubar model for ``Gtk.Application.set_menubar()``.

    Exposes native App Menu (About, Add-on Manager, Settings, Quit), File (including
    Import/Export submenus), Tools (including plugin sections), and Help entries so
    macOS Quartz handles nested menus and ``⌘Q`` cleanly through Cocoa ``NSMenu``.
    """
    menubar = Gio.Menu()

    app_menu = Gio.Menu()
    app_prefs = Gio.Menu()
    app_prefs.append("About EstiSketch", "app.about")
    app_prefs.append("Add-on Manager...", "app.addon_manager")
    app_prefs.append("Settings...", "app.settings")
    app_menu.append_section(None, app_prefs)
    app_quit = Gio.Menu()
    app_quit.append("Quit EstiSketch", "app.quit")
    app_menu.append_section(None, app_quit)
    menubar.append_submenu("EstiSketch", app_menu)

    file_menu = build_file_menu_model(plugin_items=plugin_items, flatten_submenus=False)
    menubar.append_submenu("File", file_menu)

    tools_menu = build_tools_menu_model(plugin_items=plugin_items)
    menubar.append_submenu("Tools", tools_menu)

    help_menu = Gio.Menu()
    help_items = Gio.Menu()
    help_items.append("Welcome Panel", "app.welcome_panel")
    help_items.append("Guided Tour", "app.guided_tour")
    help_items.append("Help Center", "app.help")
    help_items.append("Video Tutorials", "app.video_tutorials")
    help_items.append("Report a Bug...", "app.report_bug")
    help_items.append("Check for Updates...", "app.check_updates")
    help_menu.append_section(None, help_items)
    menubar.append_submenu("Help", help_menu)

    return menubar


def refresh_file_menu(
    menu_button: Gtk.MenuButton,
    plugin_items: Sequence[MenuItemSpec] = (),
    *,
    app: Gtk.Application | None = None,
) -> None:
    """Rebuild and attach the File popover menu on an existing ``Gtk.MenuButton``."""
    menu_model = build_file_menu_model(plugin_items=plugin_items)
    menu_button.set_popover(_create_menu_popover(menu_model, app=app))


def refresh_header_menus(
    menus: HeaderMenus,
    plugin_items: Sequence[MenuItemSpec] = (),
) -> None:
    """Rebuild File and Tools popovers in place for plugin hot-reload."""
    refresh_file_menu(menus.file_button, plugin_items=plugin_items, app=menus.app)
    tools_model = build_tools_menu_model(plugin_items=plugin_items)
    menus.tools_button.set_popover(_create_menu_popover(tools_model, app=menus.app))


def create_header_menus(
    app: Gtk.Application,
    plugin_items: Sequence[MenuItemSpec] = (),
) -> HeaderMenus:
    """Create the Option 2 header menus (left ``File`` + ``Tools``, right ``☰``)."""
    file_btn = Gtk.MenuButton(label="File")
    file_btn.add_css_class("flat")

    tools_btn = Gtk.MenuButton(label="Tools")
    tools_btn.add_css_class("flat")

    app_btn = Gtk.MenuButton()
    app_btn.set_icon_name("open-menu-symbolic")
    app_btn.set_tooltip_text("Application Menu")
    app_btn.add_css_class("flat")
    app_btn.set_popover(_create_menu_popover(build_app_menu_model(), app=app))

    start_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
    start_box.append(file_btn)
    start_box.append(tools_btn)

    menus = HeaderMenus(
        start_box=start_box,
        file_button=file_btn,
        tools_button=tools_btn,
        app_button=app_btn,
        app=app,
    )
    refresh_header_menus(menus, plugin_items=plugin_items)
    return menus


def create_file_menu(
    app: Gtk.Application,
    plugin_items: Sequence[MenuItemSpec] = (),
) -> Gtk.MenuButton:
    """Create the ``File`` menu button (kept for callers expecting a single button)."""
    return create_header_menus(app, plugin_items=plugin_items).file_button
