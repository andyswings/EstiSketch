"""Main application header menu builders (File, Tools, and Application Menu)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gio", "2.0")
from gi.repository import Gio, Gtk  # noqa: E402

from .plugins.api import MenuItemSpec  # noqa: E402


@dataclass(frozen=True)
class HeaderMenus:
    """Container holding the top-bar menu buttons for File, Tools, and App Menu."""

    start_box: Gtk.Box
    file_button: Gtk.MenuButton
    tools_button: Gtk.MenuButton
    app_button: Gtk.MenuButton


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
) -> Gio.Menu:
    """Build the ``File`` menu model (documents, save/print, Import, Export)."""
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
    export_sub.append("Open 3D in Blender...", "app.open_in_blender")
    export_sub.append("Render Image (Ray Trace)...", "app.render_photo")
    for spec in by_section["export"]:
        export_sub.append(spec.label, f"app.{spec.action_name}")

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
    prefs_sec.append("Add-on Manager...", "app.addon_manager")
    prefs_sec.append("Settings", "app.settings")
    menu_model.append_section(None, prefs_sec)

    help_sec = Gio.Menu()
    help_sec.append("Welcome Panel", "app.welcome_panel")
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


def build_macos_menubar() -> Gio.Menu:
    """Build a minimal native macOS global menubar model for ``Gtk.Application.set_menubar()``.

    Exposes standard App Menu (About, Settings, Quit), File, and Help entries wired
    to application actions so macOS Quartz integrates ``⌘Q`` and top-menu Quit cleanly.
    """
    menubar = Gio.Menu()

    app_menu = Gio.Menu()
    app_prefs = Gio.Menu()
    app_prefs.append("About EstiSketch", "app.about")
    app_prefs.append("Settings...", "app.settings")
    app_menu.append_section(None, app_prefs)
    app_quit = Gio.Menu()
    app_quit.append("Quit EstiSketch", "app.quit")
    app_menu.append_section(None, app_quit)
    menubar.append_submenu("EstiSketch", app_menu)

    file_menu = Gio.Menu()
    file_docs = Gio.Menu()
    file_docs.append("New", "app.new")
    file_docs.append("Open...", "app.open")
    file_docs.append("Save", "app.save")
    file_docs.append("Save As...", "app.save_as")
    file_menu.append_section(None, file_docs)
    file_print = Gio.Menu()
    file_print.append("Print...", "app.print")
    file_menu.append_section(None, file_print)
    menubar.append_submenu("File", file_menu)

    help_menu = Gio.Menu()
    help_items = Gio.Menu()
    help_items.append("Help Center", "app.help")
    help_items.append("Video Tutorials", "app.video_tutorials")
    help_items.append("Check for Updates...", "app.check_updates")
    help_menu.append_section(None, help_items)
    menubar.append_submenu("Help", help_menu)

    return menubar


def refresh_file_menu(
    menu_button: Gtk.MenuButton,
    plugin_items: Sequence[MenuItemSpec] = (),
) -> None:
    """Rebuild and attach the File popover menu on an existing ``Gtk.MenuButton``."""
    menu_model = build_file_menu_model(plugin_items=plugin_items)
    menu_button.set_popover(Gtk.PopoverMenu.new_from_model(menu_model))


def refresh_header_menus(
    menus: HeaderMenus,
    plugin_items: Sequence[MenuItemSpec] = (),
) -> None:
    """Rebuild File and Tools popovers in place for plugin hot-reload."""
    refresh_file_menu(menus.file_button, plugin_items=plugin_items)
    tools_model = build_tools_menu_model(plugin_items=plugin_items)
    menus.tools_button.set_popover(Gtk.PopoverMenu.new_from_model(tools_model))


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
    app_btn.set_popover(Gtk.PopoverMenu.new_from_model(build_app_menu_model()))

    start_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
    start_box.append(file_btn)
    start_box.append(tools_btn)

    menus = HeaderMenus(
        start_box=start_box,
        file_button=file_btn,
        tools_button=tools_btn,
        app_button=app_btn,
    )
    refresh_header_menus(menus, plugin_items=plugin_items)
    return menus


def create_file_menu(
    app: Gtk.Application,
    plugin_items: Sequence[MenuItemSpec] = (),
) -> Gtk.MenuButton:
    """Create the ``File`` menu button (kept for callers expecting a single button)."""
    return create_header_menus(app, plugin_items=plugin_items).file_button
