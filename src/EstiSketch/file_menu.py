"""Main application file menu popover builder."""

from __future__ import annotations

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gio", "2.0")
from gi.repository import Gio, GLib, Gtk  # noqa: E402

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


def create_file_menu(app: Gtk.Application) -> Gtk.MenuButton:
    """Create the top-left application file menu button bound to Gio actions."""
    menu_model = Gio.Menu()
    menu_model.append("New", "app.new")
    menu_model.append("Generate Floor Plan...", "app.generate_floor_plan")
    menu_model.append("Open", "app.open")
    menu_model.append("Open Recent Project", "app.open_recent")
    menu_model.append_submenu("Sample Projects", _build_sample_projects_menu())
    menu_model.append("Import Sweet Home 3D (.sh3d)...", "app.import_sh3d")
    menu_model.append("Import Blueprint...", "app.import_blueprint")

    menu_model.append_section("", Gio.Menu())
    menu_model.append("Save", "app.save")
    menu_model.append("Save As", "app.save_as")
    menu_model.append("Print / Export (PDF / SVG)...", "app.print")
    menu_model.append("Export Image (PNG / JPG)...", "app.export_image")
    menu_model.append("Export Sweet Home 3D (.sh3d)...", "app.export_sh3d")
    menu_model.append("Import 3D Asset (.glb / .gltf / .obj)...", "app.import_3d_asset")
    menu_model.append("Export 3D Model (.glb)...", "app.export_glb")
    menu_model.append("Open 3D in Blender...", "app.open_in_blender")

    menu_model.append_section("", Gio.Menu())
    menu_model.append("Project Summary...", "app.project_summary")
    menu_model.append("Check Architectural Layout...", "app.layout_checks")
    menu_model.append("Settings", "app.settings")
    menu_model.append("Report a Bug...", "app.report_bug")
    menu_model.append("About EstiSketch", "app.about")

    menu_model.append_section("", Gio.Menu())
    menu_model.append("Exit", "app.exit")

    menu_button = Gtk.MenuButton()
    menu_button.set_icon_name("open-menu-symbolic")
    popover = Gtk.PopoverMenu.new_from_model(menu_model)
    menu_button.set_popover(popover)

    return menu_button
