"""Main application file menu popover builder."""

from __future__ import annotations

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
    """Build the top-left application ``Gio.Menu`` model with plugin entries."""
    by_section: dict[str, list[MenuItemSpec]] = {
        "file_new": [],
        "export": [],
        "tools": [],
        "plugins": [],
    }
    for item in sorted(plugin_items, key=lambda spec: (spec.order, spec.label)):
        target_sec = item.section if item.section in by_section else "plugins"
        by_section[target_sec].append(item)

    menu_model = Gio.Menu()

    file_new_sec = Gio.Menu()
    file_new_sec.append("New", "app.new")
    file_new_sec.append("Generate Floor Plan...", "app.generate_floor_plan")
    file_new_sec.append("Open", "app.open")
    file_new_sec.append("Open Recent Project", "app.open_recent")
    file_new_sec.append_submenu("Sample Projects", _build_sample_projects_menu())
    file_new_sec.append("Import Sweet Home 3D (.sh3d)...", "app.import_sh3d")
    file_new_sec.append("Import Blueprint...", "app.import_blueprint")
    for spec in by_section["file_new"]:
        file_new_sec.append(spec.label, f"app.{spec.action_name}")
    menu_model.append_section(None, file_new_sec)

    export_sec = Gio.Menu()
    export_sec.append("Save", "app.save")
    export_sec.append("Save As", "app.save_as")
    export_sec.append("Print / Export (PDF / SVG)...", "app.print")
    export_sec.append("Export Image (PNG / JPG)...", "app.export_image")
    export_sec.append("Export Sweet Home 3D (.sh3d)...", "app.export_sh3d")
    export_sec.append("Import 3D Asset (.glb / .gltf / .obj)...", "app.import_3d_asset")
    export_sec.append("Export 3D Model (.glb)...", "app.export_glb")
    export_sec.append("Open 3D in Blender...", "app.open_in_blender")
    for spec in by_section["export"]:
        export_sec.append(spec.label, f"app.{spec.action_name}")
    menu_model.append_section(None, export_sec)

    tools_sec = Gio.Menu()
    tools_sec.append("Project Summary...", "app.project_summary")
    tools_sec.append("Check Architectural Layout...", "app.layout_checks")
    for spec in by_section["tools"]:
        tools_sec.append(spec.label, f"app.{spec.action_name}")
    tools_sec.append("Settings", "app.settings")
    tools_sec.append("Add-on Manager...", "app.addon_manager")
    tools_sec.append("Report a Bug...", "app.report_bug")
    tools_sec.append("About EstiSketch", "app.about")
    menu_model.append_section(None, tools_sec)

    if by_section["plugins"]:
        plugins_sec = Gio.Menu()
        for spec in by_section["plugins"]:
            plugins_sec.append(spec.label, f"app.{spec.action_name}")
        menu_model.append_section("Plugins", plugins_sec)

    exit_sec = Gio.Menu()
    exit_sec.append("Exit", "app.exit")
    menu_model.append_section(None, exit_sec)
    return menu_model


def refresh_file_menu(
    menu_button: Gtk.MenuButton,
    plugin_items: Sequence[MenuItemSpec] = (),
) -> None:
    """Rebuild and attach the popover menu on an existing ``Gtk.MenuButton``."""
    menu_model = build_file_menu_model(plugin_items=plugin_items)
    popover = Gtk.PopoverMenu.new_from_model(menu_model)
    menu_button.set_popover(popover)


def create_file_menu(
    app: Gtk.Application,
    plugin_items: Sequence[MenuItemSpec] = (),
) -> Gtk.MenuButton:
    """Create the top-left application file menu button bound to Gio actions."""
    menu_button = Gtk.MenuButton()
    menu_button.set_icon_name("open-menu-symbolic")
    refresh_file_menu(menu_button, plugin_items=plugin_items)
    return menu_button
