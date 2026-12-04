from __future__ import annotations

import os
from typing import Sequence

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gtk  # noqa: E402

from .plugins.api import ToolbarButtonSpec  # noqa: E402


def create_toolbar(
    config_constants,
    callbacks=None,
    canvas=None,
    plugin_buttons: Sequence[ToolbarButtonSpec] = (),
):
    if callbacks is None:
        callbacks = {}
    tb = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
    tool_buttons = {}

    icon_dir = os.path.join(os.path.dirname(__file__), "Icons")

    def create_icon_button(icon_name, tooltip):
        button = Gtk.Button()
        image = Gtk.Image.new_from_file(
            os.path.join(icon_dir, f"{icon_name}.png"))
        image.set_pixel_size(24)
        button.set_child(image)
        button.set_tooltip_text(tooltip)
        return button

    def create_icon_toggle_button(icon_name, tooltip):
        button = Gtk.ToggleButton()
        image = Gtk.Image.new_from_file(
            os.path.join(icon_dir, f"{icon_name}.png"))
        image.set_pixel_size(24)
        button.set_child(image)
        button.set_tooltip_text(tooltip)
        return button

    tool_buttons["save"] = create_icon_button(
        "save", f"{config_constants.SAVE_LABEL} (Ctrl+S)")
    tool_buttons["open"] = create_icon_button(
        "open", f"{config_constants.OPEN_LABEL} (Ctrl+O)")
    tool_buttons["export"] = create_icon_button(
        "export", f"{config_constants.EXPORT_LABEL} (Ctrl+E)")
    tb.append(tool_buttons["save"])
    tb.append(tool_buttons["open"])
    tb.append(tool_buttons["export"])

    # Undo and Redo (after Export)
    tool_buttons["undo"] = create_icon_button("undo", "Undo (Ctrl+Z)")
    tool_buttons["redo"] = create_icon_button("redo", "Redo (Ctrl+Y)")
    tb.append(tool_buttons["undo"])
    tb.append(tool_buttons["redo"])

    tb.append(Gtk.Separator.new(Gtk.Orientation.VERTICAL))

    # ─── Toolset Definitions ───
    TOOLSETS = {
        "Main": ["pointer", "panning", "draw_walls", "draw_rooms", "add_floor_opening", "add_doors", "add_windows", "add_stair", "add_fixture", "add_dimension", "add_dimension_chain", "add_leader", "add_text"],
        "Annotation": ["pointer", "panning", "add_polyline", "add_dimension", "add_dimension_chain", "add_leader", "add_text", "add_circle", "add_arc"],
        "Roof": ["pointer", "design_roof", "add_roof_line", "panning", "add_dimension"],
        "Interior Design": ["pointer", "panning", "add_fixture", "add_kitchen_layout", "draw_cabinet_run", "add_doors", "add_windows", "add_dimension", "add_text"],
    }
    
    # ─── Toolset Dropdown ───
    toolset_names = list(TOOLSETS.keys())
    toolset_model = Gtk.StringList.new(toolset_names)
    toolset_dropdown = Gtk.DropDown(model=toolset_model)
    toolset_dropdown.set_tooltip_text("Select Toolset")
    tb.append(toolset_dropdown)

    # Spacer to push tools to center
    left_spacer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
    left_spacer.set_hexpand(True)
    tb.append(left_spacer)

    # Group 2: Tool buttons (centered)
    tool_buttons["pointer"] = create_icon_toggle_button(
        "pointer", "Select (V)")
    tool_buttons["panning"] = create_icon_toggle_button("panning", "Pan (P)")
    tool_buttons["draw_walls"] = create_icon_toggle_button(
        "draw_walls", f"{config_constants.DRAW_WALLS_LABEL} (W)")
    tool_buttons["draw_rooms"] = create_icon_toggle_button(
        "draw_rooms", f"{config_constants.DRAW_ROOMS_LABEL} (R)")
    tool_buttons["add_floor_opening"] = create_icon_toggle_button(
        "add_floor_opening", "Add Floor Opening (O)")
    tool_buttons["add_doors"] = create_icon_toggle_button(
        "add_doors", f"{config_constants.ADD_DOORS_LABEL} (D)")
    tool_buttons["add_windows"] = create_icon_toggle_button(
        "add_windows", f"{config_constants.ADD_WINDOWS_LABEL} (A)")
    tool_buttons["add_stair"] = create_icon_toggle_button(
        "stairs", "Add Stairs (S)")
    tool_buttons["add_fixture"] = create_icon_toggle_button(
        "add_fixture", "Place Single Cabinet / Fixture / Appliance (F)")
    tool_buttons["add_kitchen_layout"] = create_icon_toggle_button(
        "add_kitchen_layout", "Kitchen & Bath Vanity Layout Generator (K)")
    tool_buttons["draw_cabinet_run"] = create_icon_toggle_button(
        "draw_cabinet_run", "Draw Cabinet Run (Shift+K)")
    tool_buttons["add_polyline"] = create_icon_toggle_button(
        "add_polyline", f"Add Polyline (L)")
    tool_buttons["add_dimension"] = create_icon_toggle_button(
        "add_dimension", f"{config_constants.ADD_DIMENSION_LABEL} (M)")
    tool_buttons["add_dimension_chain"] = create_icon_toggle_button(
        "add_dimension_chain", "Continuous Dimension Chain (Shift+M)")
    tool_buttons["add_leader"] = create_icon_toggle_button(
        "add_leader", "Leader Callout (Shift+T)")
    tool_buttons["add_text"] = create_icon_toggle_button(
        "add_text", f"{config_constants.ADD_TEXT_LABEL} (T)")
    tool_buttons["add_circle"] = create_icon_toggle_button(
        "add_circle", "Add Circle (C)")
    tool_buttons["add_arc"] = create_icon_toggle_button(
        "add_arc", "Add Arc (Shift+A)")
    tool_buttons["design_roof"] = create_icon_toggle_button(
        "roof", "Design Roof (Shift+R)")
    tool_buttons["add_roof_line"] = create_icon_toggle_button(
        "add_roof_line", "Draw Roof Line (Shift+L)")

    # Set up toggle button group
    tool_buttons["panning"].set_group(tool_buttons["pointer"])  # Add to group
    tool_buttons["draw_walls"].set_group(tool_buttons["pointer"])
    tool_buttons["draw_rooms"].set_group(tool_buttons["pointer"])
    tool_buttons["add_floor_opening"].set_group(tool_buttons["pointer"])
    tool_buttons["add_doors"].set_group(tool_buttons["pointer"])
    tool_buttons["add_windows"].set_group(tool_buttons["pointer"])
    tool_buttons["add_stair"].set_group(tool_buttons["pointer"])
    tool_buttons["add_fixture"].set_group(tool_buttons["pointer"])
    tool_buttons["add_kitchen_layout"].set_group(tool_buttons["pointer"])
    tool_buttons["draw_cabinet_run"].set_group(tool_buttons["pointer"])
    tool_buttons["add_polyline"].set_group(tool_buttons["pointer"])
    tool_buttons["add_dimension"].set_group(tool_buttons["pointer"])
    tool_buttons["add_dimension_chain"].set_group(tool_buttons["pointer"])
    tool_buttons["add_leader"].set_group(tool_buttons["pointer"])
    tool_buttons["add_text"].set_group(tool_buttons["pointer"])
    tool_buttons["add_circle"].set_group(tool_buttons["pointer"])
    tool_buttons["add_arc"].set_group(tool_buttons["pointer"])
    tool_buttons["design_roof"].set_group(tool_buttons["pointer"])
    tool_buttons["add_roof_line"].set_group(tool_buttons["pointer"])

    # Add tool buttons to toolbar
    tb.append(tool_buttons["pointer"])
    tb.append(tool_buttons["panning"])
    tb.append(tool_buttons["draw_walls"])
    tb.append(tool_buttons["draw_rooms"])
    tb.append(tool_buttons["add_floor_opening"])
    tb.append(tool_buttons["add_doors"])
    tb.append(tool_buttons["add_windows"])
    tb.append(tool_buttons["add_stair"])
    tb.append(tool_buttons["add_fixture"])
    tb.append(tool_buttons["add_kitchen_layout"])
    tb.append(tool_buttons["draw_cabinet_run"])
    tb.append(tool_buttons["add_polyline"])
    tb.append(tool_buttons["add_dimension"])
    tb.append(tool_buttons["add_dimension_chain"])
    tb.append(tool_buttons["add_leader"])
    tb.append(tool_buttons["add_text"])
    tb.append(tool_buttons["add_circle"])
    tb.append(tool_buttons["add_arc"])
    tb.append(tool_buttons["design_roof"])
    tb.append(tool_buttons["add_roof_line"])

    # Separator between tools and zoom controls
    tb.append(Gtk.Separator.new(Gtk.Orientation.VERTICAL))

    # Zoom buttons (after tools)
    tool_buttons["zoom_in"] = create_icon_button("zoom_in", "Zoom In (Ctrl+=)")
    tool_buttons["zoom_out"] = create_icon_button(
        "zoom_out", "Zoom Out (Ctrl+-)")
    tool_buttons["zoom_reset"] = create_icon_button(
        "zoom_reset", "Reset Zoom (Ctrl+0)")
    tb.append(tool_buttons["zoom_in"])
    tb.append(tool_buttons["zoom_out"])
    tb.append(tool_buttons["zoom_reset"])

    # Spacer to push right-side buttons
    right_spacer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
    right_spacer.set_hexpand(True)
    tb.append(right_spacer)

    tb.append(Gtk.Separator.new(Gtk.Orientation.VERTICAL))

    # Group 3: Right-side plugin buttons (hot-reloadable container) + Settings & Help
    plugin_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
    tb.append(plugin_box)
    plugin_sep = Gtk.Separator.new(Gtk.Orientation.VERTICAL)
    tb.append(plugin_sep)
    active_plugin_ids: list[str] = []

    def populate_plugin_buttons(buttons: Sequence[ToolbarButtonSpec]) -> None:
        """Replace plugin toolbar buttons in place for startup or hot-reload."""
        for old_id in active_plugin_ids:
            tool_buttons.pop(old_id, None)
        active_plugin_ids.clear()

        child = plugin_box.get_first_child()
        while child is not None:
            next_child = child.get_next_sibling()
            plugin_box.remove(child)
            child = next_child

        ordered_plugins = sorted(buttons, key=lambda b: (b.order, b.button_id))
        for spec in ordered_plugins:
            button = Gtk.Button()
            if spec.icon_path and os.path.isfile(spec.icon_path):
                image = Gtk.Image.new_from_file(spec.icon_path)
                image.set_pixel_size(24)
                button.set_child(image)
            elif spec.icon_name:
                image = Gtk.Image.new_from_icon_name(spec.icon_name)
                image.set_pixel_size(24)
                button.set_child(image)
            else:
                button.set_label(spec.label)
            button.set_tooltip_text(spec.tooltip or spec.label)
            button.connect("clicked", spec.callback)
            tool_buttons[spec.button_id] = button
            active_plugin_ids.append(spec.button_id)
            plugin_box.append(button)

        has_plugins = bool(ordered_plugins)
        plugin_box.set_visible(has_plugins)
        plugin_sep.set_visible(has_plugins)

    populate_plugin_buttons(plugin_buttons)

    settings_button = create_icon_button(
        "settings", f"{config_constants.SETTINGS_LABEL} (Ctrl+,)")
    help_button = create_icon_button(
        "help", f"{config_constants.HELP_LABEL} (F1)")

    tb.append(settings_button)
    tb.append(help_button)

    extra_buttons = {"settings": settings_button, "help": help_button}

    # Connect toggle button callbacks
    for key, callback in callbacks.items():
        if key in tool_buttons and isinstance(
                tool_buttons[key], Gtk.ToggleButton):
            tool_buttons[key].connect("toggled", callback)

    # Function to set tool visibility based on toolset
    def set_toolset_visibility(toolset_name):
        """Show/hide tool buttons based on selected toolset."""
        if toolset_name not in TOOLSETS:
            return
        
        visible_tools = TOOLSETS[toolset_name]
        
        # List of all toggle tool buttons that can be shown/hidden
        all_tools = ["pointer", "panning", "draw_walls", "draw_rooms", "add_floor_opening",
                     "add_doors", "add_windows", "add_stair", "add_fixture",
                     "add_kitchen_layout", "draw_cabinet_run", "add_polyline", 
                     "add_dimension", "add_dimension_chain", "add_leader",
                     "add_text", "add_circle", "add_arc", "design_roof", "add_roof_line"]
        
        for tool_name in all_tools:
            if tool_name in tool_buttons:
                tool_buttons[tool_name].set_visible(tool_name in visible_tools)
    
    # Set initial visibility to Main
    set_toolset_visibility("Main")
    
    # Package toolset info
    toolset_info = {
        "dropdown": toolset_dropdown,
        "definitions": TOOLSETS,
        "set_visibility": set_toolset_visibility,
        "refresh_plugin_buttons": populate_plugin_buttons,
    }

    return tb, tool_buttons, extra_buttons, toolset_info
