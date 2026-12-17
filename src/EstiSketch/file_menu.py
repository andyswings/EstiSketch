"""Main application header menu builders (File, Tools, and Application Menu)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gio", "2.0")
from gi.repository import Gio, GLib, Gtk  # noqa: E402

from .plugins.api import MenuItemSpec  # noqa: E402
from .sample_projects import (  # noqa: E402
    discover_sample_projects,
    group_samples_by_category,
)


@dataclass(frozen=True)
class HeaderMenus:
    """Container holding the top-bar menu buttons for File, Tools, and App Menu."""

    start_box: Gtk.Box
    file_button: Gtk.MenuButton
    tools_button: Gtk.MenuButton
    app_button: Gtk.MenuButton


def _partition_plugin_items(
    plugin_items: Sequence[MenuItemSpec],
) -> dict[str, list[MenuItemSpec]]:
    """Group plugin menu entries by target section ordered cleanly."""
    by_section: dict[str, list[MenuItemSpec]] = {
        "file_new": [],
        "export": [],
        "tools": [],
        "plugins": [],
    }
    for item in sorted(plugin_items, key=lambda spec: (spec.order, spec.label)):
        target_sec = item.section if item.section in by_section else "plugins"
        by_section[target_sec].append(item)
    return by_section


def _build_sample_projects_menu() -> Gio.Menu:
    """Build the categorized ``Sample Projects`` submenu model."""
    sample_menu = Gio.Menu()
    samples = discover_sample_projects()
    if not samples:
        sample_menu.append("No Sample Projects Found", None)
        return sample_menu

    grouped = group_samples_by_category(samples)
    for category, items in grouped.items():
        section = Gio.Menu()
        for sample in items:
            menu_item = Gio.MenuItem.new(sample.title, None)
            menu_item.set_action_and_target_value(
                "app.open_sample_project",
                GLib.Variant.new_string(sample.sample_id),
            )
            section.append_item(menu_item)
        sample_menu.append_section(category, section)
    return sample_menu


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
    doc_sec.append_submenu("Sample Projects", _build_sample_projects_menu())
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

    export_sub = Gio.Menu()
    export_sub.append("Image (PNG / JPG)...", "app.export_image")
    export_sub.append("Sweet Home 3D (.sh3d)...", "app.export_sh3d")
    export_sub.append("3D Model (.glb)...", "app.export_glb")
    export_sub.append("Open 3D in Blender...", "app.open_in_blender")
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
    """Build the ``Tools`` menu model (drafting tools, checks, active plugins)."""
    by_section = _partition_plugin_items(plugin_items)
    menu_model = Gio.Menu()

    tools_sec = Gio.Menu()
    tools_sec.append("Project Summary...", "app.project_summary")
    tools_sec.append("Building Units (Multi-Family)...", "app.building_units")
    tools_sec.append("Check Architectural Layout...", "app.layout_checks")
    tools_sec.append("Clean Up & Heal Walls...", "app.wall_cleanup")
    for spec in by_section["tools"]:
        tools_sec.append(spec.label, f"app.{spec.action_name}")
    menu_model.append_section(None, tools_sec)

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
    help_sec.append("Visit estisketch.com", "app.open_website")
    help_sec.append("Report a Bug...", "app.report_bug")
    help_sec.append("Check for Updates...", "app.check_updates")
    help_sec.append("About EstiSketch", "app.about")
    menu_model.append_section("Help", help_sec)

    exit_sec = Gio.Menu()
    exit_sec.append("Exit", "app.exit")
    menu_model.append_section(None, exit_sec)
    return menu_model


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
