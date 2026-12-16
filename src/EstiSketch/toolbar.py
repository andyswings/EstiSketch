"""Main 2D drafting toolbar with grouped direct tools and compact flyouts."""

from __future__ import annotations

import os
from typing import Callable, Mapping, Sequence

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gtk  # noqa: E402

from .plugins.api import ToolbarButtonSpec  # noqa: E402


def create_toolbar(
    config_constants,
    callbacks=None,
    canvas=None,
    plugin_buttons: Sequence[ToolbarButtonSpec] = (),
    reopen_callbacks: Mapping[str, Callable[[], None]] | None = None,
):
    """Build the unified 2D drafting toolbar without hidden workbench modes."""
    if callbacks is None:
        callbacks = {}
    tb = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
    tool_buttons: dict[str, Gtk.Widget] = {}

    icon_dir = os.path.join(os.path.dirname(__file__), "Icons")

    def create_icon_button(icon_name: str, tooltip: str) -> Gtk.Button:
        button = Gtk.Button()
        image = Gtk.Image.new_from_file(os.path.join(icon_dir, f"{icon_name}.png"))
        image.set_pixel_size(24)
        button.set_child(image)
        button.set_tooltip_text(tooltip)
        return button

    def create_icon_toggle_button(icon_name: str, tooltip: str) -> Gtk.ToggleButton:
        button = Gtk.ToggleButton()
        image = Gtk.Image.new_from_file(os.path.join(icon_dir, f"{icon_name}.png"))
        image.set_pixel_size(24)
        button.set_child(image)
        button.set_tooltip_text(tooltip)
        return button

    tool_buttons["save"] = create_icon_button(
        "save", f"{config_constants.SAVE_LABEL} (Ctrl+S)"
    )
    tool_buttons["open"] = create_icon_button(
        "open", f"{config_constants.OPEN_LABEL} (Ctrl+O)"
    )
    tool_buttons["export"] = create_icon_button(
        "export", f"{config_constants.EXPORT_LABEL} (Ctrl+E)"
    )
    tb.append(tool_buttons["save"])
    tb.append(tool_buttons["open"])
    tb.append(tool_buttons["export"])

    tool_buttons["undo"] = create_icon_button("undo", "Undo (Ctrl+Z)")
    tool_buttons["redo"] = create_icon_button("redo", "Redo (Ctrl+Y)")
    tb.append(tool_buttons["undo"])
    tb.append(tool_buttons["redo"])

    left_spacer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
    left_spacer.set_hexpand(True)
    tb.append(left_spacer)

    # Navigation group
    tool_buttons["pointer"] = create_icon_toggle_button("pointer", "Select (V)")
    tool_buttons["panning"] = create_icon_toggle_button("panning", "Pan (P)")

    # Structure & Openings direct 1-click tools
    tool_buttons["draw_walls"] = create_icon_toggle_button(
        "draw_walls", f"{config_constants.DRAW_WALLS_LABEL} (W)"
    )
    tool_buttons["draw_rooms"] = create_icon_toggle_button(
        "draw_rooms", f"{config_constants.DRAW_ROOMS_LABEL} (R)"
    )
    tool_buttons["add_floor_opening"] = create_icon_toggle_button(
        "add_floor_opening", "Add Floor Opening (O)"
    )
    tool_buttons["add_doors"] = create_icon_toggle_button(
        "add_doors", f"{config_constants.ADD_DOORS_LABEL} (D)"
    )
    tool_buttons["add_windows"] = create_icon_toggle_button(
        "add_windows", f"{config_constants.ADD_WINDOWS_LABEL} (A)"
    )
    tool_buttons["add_stair"] = create_icon_toggle_button("stairs", "Add Stairs (S)")

    # Secondary flyout groups: (key, icon_name, tooltip, menu_label)
    flyout_specs: list[tuple[str, str, list[tuple[str, str, str, str]]]] = [
        (
            "structural",
            "Structural Elements",
            [
                (
                    "add_column",
                    "add_column",
                    "Place Column / Post (Shift+P)",
                    "Column / Post (Shift+P)",
                ),
                (
                    "add_column_array",
                    "add_column_array",
                    "Place Columns Along Room Edge (Shift+E)",
                    "Columns Along Edge (Shift+E)",
                ),
                (
                    "add_beam",
                    "add_beam",
                    "Draw Beam (Shift+B)",
                    "Beam (Shift+B)",
                ),
                (
                    "add_railing",
                    "add_railing",
                    "Draw Railing / Guardrail (Shift+G)",
                    "Railing (Shift+G)",
                ),
            ],
        ),
        (
            "interior",
            "Interior & Cabinets Tools",
            [
                (
                    "add_fixture",
                    "add_fixture",
                    "Place Cabinet / Fixture / Electrical / HVAC (F)",
                    "Fixture / Electrical / HVAC (F)",
                ),
                (
                    "draw_cabinet_run",
                    "draw_cabinet_run",
                    "Draw Cabinet Run (Shift+K)",
                    "Cabinet Run (Shift+K)",
                ),
                (
                    "add_kitchen_layout",
                    "add_kitchen_layout",
                    "Kitchen & Bath Vanity Layout Generator (K)",
                    "Kitchen & Bath Layout (K)",
                ),
            ],
        ),
        (
            "roof",
            "Roof Tools",
            [
                ("design_roof", "roof", "Design Roof (Shift+R)", "Design Roof (Shift+R)"),
                (
                    "add_roof_line",
                    "add_roof_line",
                    "Draw Roof Line (Shift+L)",
                    "Draw Roof Line (Shift+L)",
                ),
            ],
        ),
        (
            "annotate",
            "Annotation Tools",
            [
                (
                    "add_dimension",
                    "add_dimension",
                    f"{config_constants.ADD_DIMENSION_LABEL} (M)",
                    f"{config_constants.ADD_DIMENSION_LABEL} (M)",
                ),
                (
                    "add_dimension_chain",
                    "add_dimension_chain",
                    "Continuous Dimension Chain (Shift+M)",
                    "Dimension Chain (Shift+M)",
                ),
                (
                    "add_leader",
                    "add_leader",
                    "Leader Callout (Shift+T)",
                    "Leader Callout (Shift+T)",
                ),
                (
                    "add_text",
                    "add_text",
                    f"{config_constants.ADD_TEXT_LABEL} (T)",
                    f"{config_constants.ADD_TEXT_LABEL} (T)",
                ),
            ],
        ),
        (
            "shapes",
            "2D Drafting & Shapes",
            [
                ("add_polyline", "add_polyline", "Add Polyline (L)", "Polyline (L)"),
                ("add_circle", "add_circle", "Add Circle (C)", "Circle (C)"),
                ("add_arc", "add_arc", "Add Arc (Shift+A)", "Arc (Shift+A)"),
            ],
        ),
    ]

    for _, _, items in flyout_specs:
        for tool_key, icon_name, tooltip, _ in items:
            tool_buttons[tool_key] = create_icon_toggle_button(icon_name, tooltip)

    pointer_btn = tool_buttons["pointer"]
    for key, btn in tool_buttons.items():
        if key != "pointer" and isinstance(btn, Gtk.ToggleButton):
            btn.set_group(pointer_btn)

    # Assemble visible navigation + core structure buttons
    tb.append(tool_buttons["pointer"])
    tb.append(tool_buttons["panning"])
    tb.append(Gtk.Separator.new(Gtk.Orientation.VERTICAL))

    for key in (
        "draw_walls",
        "draw_rooms",
        "add_floor_opening",
        "add_doors",
        "add_windows",
        "add_stair",
    ):
        tb.append(tool_buttons[key])
    tb.append(Gtk.Separator.new(Gtk.Orientation.VERTICAL))

    flyout_groups: dict[str, dict[str, object]] = {}

    def _build_flyout_group(
        group_id: str,
        group_tooltip: str,
        items: list[tuple[str, str, str, str]],
    ) -> Gtk.Box:
        split_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        split_box.add_css_class("linked")

        slot_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        group_keys = [item[0] for item in items]
        default_key = group_keys[0]

        def _show_featured(active_key: str) -> None:
            for gk in group_keys:
                tool_buttons[gk].set_visible(gk == active_key)

        for idx, (tool_key, _icon, _tip, _lbl) in enumerate(items):
            btn = tool_buttons[tool_key]
            btn.set_visible(idx == 0)
            slot_box.append(btn)

            def _on_group_btn_toggled(
                tb_btn: Gtk.ToggleButton,
                k: str = tool_key,
            ) -> None:
                if tb_btn.get_active():
                    _show_featured(k)

            btn.connect("toggled", _on_group_btn_toggled)

        menu_btn = Gtk.MenuButton()
        menu_btn.set_icon_name("pan-down-symbolic")
        menu_btn.set_tooltip_text(group_tooltip)

        popover = Gtk.Popover()
        pop_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        pop_box.set_margin_start(4)
        pop_box.set_margin_end(4)
        pop_box.set_margin_top(4)
        pop_box.set_margin_bottom(4)

        for tool_key, icon_name, _tip, menu_label in items:
            row_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            img = Gtk.Image.new_from_file(os.path.join(icon_dir, f"{icon_name}.png"))
            img.set_pixel_size(20)
            row_box.append(img)
            lbl = Gtk.Label(label=menu_label)
            lbl.set_xalign(0.0)
            row_box.append(lbl)

            row_btn = Gtk.Button()
            row_btn.add_css_class("flat")
            row_btn.set_child(row_box)

            def _on_row_clicked(
                _b: Gtk.Button,
                k: str = tool_key,
            ) -> None:
                popover.popdown()
                _show_featured(k)
                target_btn = tool_buttons[k]
                if not target_btn.get_active():
                    target_btn.set_active(True)
                elif reopen_callbacks and k in reopen_callbacks:
                    reopen_callbacks[k]()

            row_btn.connect("clicked", _on_row_clicked)
            pop_box.append(row_btn)

        popover.set_child(pop_box)
        menu_btn.set_popover(popover)

        split_box.append(slot_box)
        split_box.append(menu_btn)
        flyout_groups[group_id] = {
            "keys": group_keys,
            "featured": default_key,
            "menu_button": menu_btn,
            "show_featured": _show_featured,
        }
        return split_box

    for grp_id, grp_tip, items in flyout_specs:
        tb.append(_build_flyout_group(grp_id, grp_tip, items))

    tb.append(Gtk.Separator.new(Gtk.Orientation.VERTICAL))

    tool_buttons["zoom_in"] = create_icon_button("zoom_in", "Zoom In (Ctrl+=)")
    tool_buttons["zoom_out"] = create_icon_button("zoom_out", "Zoom Out (Ctrl+-)")
    tool_buttons["zoom_reset"] = create_icon_button("zoom_reset", "Reset Zoom (Ctrl+0)")
    tb.append(tool_buttons["zoom_in"])
    tb.append(tool_buttons["zoom_out"])
    tb.append(tool_buttons["zoom_reset"])

    right_spacer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
    right_spacer.set_hexpand(True)
    tb.append(right_spacer)

    tb.append(Gtk.Separator.new(Gtk.Orientation.VERTICAL))

    # Right-side plugin buttons (hot-reloadable container) + Settings & Help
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
        "settings", f"{config_constants.SETTINGS_LABEL} (Ctrl+,)"
    )
    help_button = create_icon_button("help", f"{config_constants.HELP_LABEL} (F1)")

    tb.append(settings_button)
    tb.append(help_button)

    extra_buttons = {"settings": settings_button, "help": help_button}

    for key, callback in callbacks.items():
        if key in tool_buttons and isinstance(tool_buttons[key], Gtk.ToggleButton):
            tool_buttons[key].connect("toggled", callback)

    toolset_info = {
        "dropdown": None,
        "definitions": {},
        "set_visibility": lambda _toolset_name: None,
        "refresh_plugin_buttons": populate_plugin_buttons,
        "flyout_groups": flyout_groups,
    }

    return tb, tool_buttons, extra_buttons, toolset_info
