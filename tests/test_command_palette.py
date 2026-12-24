"""Headless and GTK4 regression tests for the Ctrl+K Command Palette and plugin hooks."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from EstiSketch import config
from EstiSketch.components import Wall
from EstiSketch.help_content import KEYBOARD_SHORTCUTS
from EstiSketch.plugins import (
    CommandProviderSpec,
    CommandSpec,
    MenuItemSpec,
    PluginContext,
    ShortcutSpec,
)
from EstiSketch.settings_schema import SETTINGS_PAGES, SettingField, SettingGroup
from EstiSketch.ui.command_registry import (
    build_command_catalog,
    filter_commands,
    format_shortcut_spec,
)


def _stub_canvas(**overrides: object) -> SimpleNamespace:
    base: dict[str, object] = {
        "tool_mode": "pointer",
        "selected_items": [],
        "wall_sets": [],
        "walls": [],
        "rooms": [],
        "doors": [],
        "windows": [],
        "roofs": [],
        "stairs": [],
        "floor_openings": [],
        "fixtures": [],
        "columns": [],
        "column_constraints": [],
        "beams": [],
        "railings": [],
        "dimensions": [],
        "groups": [],
        "drawing_wall": False,
        "current_wall": None,
        "wall_curve_mode": False,
        "save_state": MagicMock(),
        "emit": MagicMock(),
        "queue_draw": MagicMock(),
        "undo": MagicMock(),
        "redo": MagicMock(),
        "copy_selected": MagicMock(),
        "cut_selected": MagicMock(),
        "paste": MagicMock(),
        "delete_selected": MagicMock(),
        "select_all": MagicMock(),
        "group_selected": MagicMock(),
        "ungroup_selected": MagicMock(),
        "join_selected_walls": MagicMock(),
        "merge_selected_walls": MagicMock(),
        "split_wall": MagicMock(),
        "set_tool_mode": MagicMock(),
        "is_object_on_locked_layer": lambda _obj: False,
        "is_selection_item_in_group": lambda _it: False,
        "get_selected_groups": lambda: [],
        "extract_selection_object": lambda it: (it.get("type", ""), it.get("object")),
        "get_walls_marked_for_roof": lambda: {},
    }
    base.update(overrides)
    return SimpleNamespace(**base)


def _stub_viewport(*, has_framing: bool = False) -> SimpleNamespace:
    return SimpleNamespace(
        has_framing_provider=lambda: has_framing,
        set_interaction_mode=MagicMock(),
        apply_camera_preset=MagicMock(),
        fit_camera=MagicMock(),
        set_render_style=MagicMock(),
        toggle_auto_hide_roofs=MagicMock(),
        toggle_ssao=MagicMock(),
        toggle_ground_plane=MagicMock(),
        toggle_framing_view=MagicMock(),
    )


def _stub_app(
    *,
    canvas: object | None = None,
    viewport: object | None = None,
    plugin_context: PluginContext | None = None,
    view_mode: str = "2d",
) -> SimpleNamespace:
    cv = canvas if canvas is not None else _stub_canvas()
    vp = viewport if viewport is not None else _stub_viewport()
    settings_calls: list[str | None] = []

    def _on_settings(_btn: object = None, *, initial_page_id: str | None = None) -> None:
        settings_calls.append(initial_page_id)

    app = SimpleNamespace(
        canvas=cv,
        viewport_3d=vp,
        plugin_context=plugin_context,
        view_mode=view_mode,
        config=SimpleNamespace(**config.DEFAULT_SETTINGS),
        settings_calls=settings_calls,
        _activate_tool_mode=MagicMock(),
        _open_fixture_browser=MagicMock(),
        _open_kitchen_layout_dialog=MagicMock(),
        set_view_mode=MagicMock(),
        set_measurement_units=MagicMock(),
        on_zoom_in_clicked=MagicMock(),
        on_zoom_out_clicked=MagicMock(),
        on_zoom_reset_clicked=MagicMock(),
        on_new=MagicMock(),
        show_open_dialog=MagicMock(),
        on_open_recent=MagicMock(),
        on_browse_examples=MagicMock(),
        show_save_dialog=MagicMock(),
        show_save_as_dialog=MagicMock(),
        on_print=MagicMock(),
        on_import_blueprint=MagicMock(),
        on_import_sh3d=MagicMock(),
        show_import_3d_asset_dialog=MagicMock(),
        show_import_material_dialog=MagicMock(),
        show_image_export_dialog=MagicMock(),
        show_export_sh3d_dialog=MagicMock(),
        show_export_glb_dialog=MagicMock(),
        on_open_in_blender=MagicMock(),
        show_photo_render_dialog=MagicMock(),
        on_project_summary=MagicMock(),
        on_building_units=MagicMock(),
        on_layout_checks=MagicMock(),
        on_wall_cleanup=MagicMock(),
        on_mcp_server=MagicMock(),
        on_addon_manager_clicked=MagicMock(),
        on_settings_clicked=_on_settings,
        on_welcome_panel_clicked=MagicMock(),
        on_help_clicked=MagicMock(),
        on_video_tutorials_clicked=MagicMock(),
        on_open_website=MagicMock(),
        on_report_bug=MagicMock(),
        on_check_updates=MagicMock(),
        on_about_clicked=MagicMock(),
        on_exit=MagicMock(),
    )

    def _set_view(mode: str) -> None:
        app.view_mode = mode

    app.set_view_mode.side_effect = _set_view
    return app


def _by_id(commands: list[CommandSpec]) -> dict[str, CommandSpec]:
    return {cmd.command_id: cmd for cmd in commands}


def test_plugin_context_command_registration_and_sorting() -> None:
    ctx = PluginContext()
    static_cmd = CommandSpec(
        command_id="pro.specs",
        label="Project Build Specs",
        category="Estimating",
        callback=lambda: None,
    )
    ctx.register_command(static_cmd)
    ctx.register_command_provider(
        CommandProviderSpec(provider_id="zeta", get_commands=lambda: (), priority=5)
    )
    ctx.register_command_provider(
        CommandProviderSpec(provider_id="alpha", get_commands=lambda: (), priority=10)
    )
    ctx.register_command_provider(
        CommandProviderSpec(provider_id="beta", get_commands=lambda: (), priority=10)
    )

    assert ctx.commands == [static_cmd]
    ordered = [p.provider_id for p in ctx.sorted_command_providers()]
    assert ordered == ["alpha", "beta", "zeta"]


def test_format_shortcut_spec() -> None:
    sc_ctrl_shift = ShortcutSpec(key="m", ctrl=True, shift=True, callback=lambda: None)
    sc_comma = ShortcutSpec(key="comma", ctrl=True, callback=lambda: None)
    sc_f1 = ShortcutSpec(key="f1", callback=lambda: None)
    assert format_shortcut_spec(sc_ctrl_shift) == "Ctrl+Shift+M"
    assert format_shortcut_spec(sc_comma) == "Ctrl+,"
    assert format_shortcut_spec(sc_f1) == "F1"


def test_catalog_indexes_2d_tools_3d_controls_settings_and_dialogs() -> None:
    app = _stub_app(viewport=_stub_viewport(has_framing=True))
    catalog = _by_id(build_command_catalog(app))

    # 2D tools with inline shortcuts
    assert catalog["tool.draw_walls"].shortcut == "W"
    assert catalog["tool.design_roof"].shortcut == "Shift+R"
    assert catalog["tool.add_railing"].shortcut == "Shift+G"
    assert catalog["tool.draw_cabinet_run"].shortcut == "Shift+K"
    assert catalog["tool.add_fixture"].shortcut == "F"

    # 3D commands including conditional framing toggle
    assert "view.mode_3d" in catalog
    assert "view3d.mode.paint" in catalog
    assert "view3d.camera.iso" in catalog
    assert "view3d.style.clay" in catalog
    assert "view3d.toggle_framing" in catalog

    # All built-in Settings pages indexed
    for page in SETTINGS_PAGES:
        assert f"settings.page.{page.page_id}" in catalog

    # Dialogs & units
    assert catalog["tools.layout_checks"].shortcut == "Ctrl+Shift+L"
    assert catalog["tools.settings"].shortcut == "Ctrl+,"
    assert catalog["help.center"].shortcut == "F1"
    assert "units.meters" in catalog


def test_catalog_omits_3d_framing_toggle_without_provider() -> None:
    app = _stub_app(viewport=_stub_viewport(has_framing=False))
    catalog = _by_id(build_command_catalog(app))
    assert "view3d.toggle_framing" not in catalog


def test_activating_2d_and_3d_commands_switches_views_and_calls_handlers() -> None:
    app = _stub_app(view_mode="3d")
    catalog = _by_id(build_command_catalog(app))

    # Running a 2D tool from 3D-only mode switches back to 2D first.
    catalog["tool.draw_walls"].callback()
    app.set_view_mode.assert_called_with("2d")
    app._activate_tool_mode.assert_called_with("draw_walls")

    # Running a 3D command from 2D-only mode switches to 3D first.
    app.view_mode = "2d"
    catalog["view3d.style.clay"].callback()
    app.set_view_mode.assert_called_with("3d")
    app.viewport_3d.set_render_style.assert_called_once_with("clay")

    # Deep-linking to a Settings page passes initial_page_id.
    catalog["settings.page.snapping"].callback()
    assert app.settings_calls == ["snapping"]

    # Switching units uses set_measurement_units.
    catalog["units.meters"].callback()
    app.set_measurement_units.assert_called_once_with("meters")


def test_active_fixture_tool_reopens_browser_from_palette() -> None:
    canvas = _stub_canvas(tool_mode="add_fixture")
    app = _stub_app(canvas=canvas)
    catalog = _by_id(build_command_catalog(app))

    catalog["tool.add_fixture"].callback()
    app._open_fixture_browser.assert_called_once()
    app._activate_tool_mode.assert_not_called()


def test_contextual_selection_actions_float_to_top() -> None:
    w1 = Wall((0.0, 0.0), (120.0, 0.0), 6.0, 96.0)
    w2 = Wall((120.0, 0.0), (240.0, 0.0), 6.0, 96.0)
    canvas = _stub_canvas(
        wall_sets=[[w1, w2]],
        selected_items=[
            {"type": "wall", "object": w1},
            {"type": "wall", "object": w2},
        ],
    )
    app = _stub_app(canvas=canvas)
    commands = build_command_catalog(app)
    by_id = _by_id(commands)

    assert "context.wall.merge" in by_id
    by_id["context.wall.merge"].callback()
    canvas.merge_selected_walls.assert_called_once_with(None)

    # Empty query ranks contextual actions ahead of general commands.
    empty_results = filter_commands(commands, "")
    assert empty_results[0].command.category == "Contextual"

    # Searching for "merge" ranks Merge Walls first.
    merge_results = filter_commands(commands, "merge wall")
    assert merge_results[0].command.command_id == "context.wall.merge"


def test_plugin_commands_providers_fault_isolation_and_menu_fallback() -> None:
    ctx = PluginContext()
    explicit_cb = MagicMock()
    dynamic_cb = MagicMock()
    fallback_cb = MagicMock()

    ctx.register_command(
        CommandSpec(
            command_id="pro.build_specs",
            label="Project Build Specs & Materials",
            category="Estimating",
            shortcut="Ctrl+M",
            keywords=("framing", "post-frame"),
            callback=explicit_cb,
        )
    )
    ctx.register_command_provider(
        CommandProviderSpec(
            provider_id="pro.dynamic",
            priority=10,
            get_commands=lambda: [
                CommandSpec(
                    command_id="pro.toggle_post_frame",
                    label="Switch Project to Post-Frame",
                    category="Estimating",
                    callback=dynamic_cb,
                )
            ],
        )
    )
    ctx.register_command_provider(
        CommandProviderSpec(
            provider_id="broken.provider",
            priority=20,
            get_commands=lambda: (_ for _ in ()).throw(RuntimeError("boom")),
        )
    )
    # Fallback plugin menu item + shortcut (no explicit CommandSpec registered).
    ctx.register_menu_item(
        MenuItemSpec(
            action_name="pro_takeoff",
            label="Estimate Materials (Takeoff)...",
            callback=fallback_cb,
            section="plugins",
        )
    )
    ctx.register_shortcut(
        ShortcutSpec(
            key="m",
            ctrl=True,
            shift=True,
            callback=fallback_cb,
            label="Estimate Materials",
        )
    )
    # Duplicate menu item sharing explicit_cb should NOT duplicate in catalog.
    ctx.register_menu_item(
        MenuItemSpec(
            action_name="pro_specs_dup",
            label="Project Build Specs Dup",
            callback=explicit_cb,
            section="plugins",
        )
    )
    # Plugin settings group creates a searchable Settings page entry.
    ctx.register_settings_group(
        "plugins",
        SettingGroup(
            title="Ray Tracing Performance",
            fields=(SettingField(key="RT_MAX_THREADS", label="Max CPU Threads", kind="int"),),
        ),
    )

    app = _stub_app(plugin_context=ctx)
    with pytest.warns(UserWarning, match="broken.provider"):
        commands = build_command_catalog(app)

    by_id = _by_id(commands)
    assert "pro.build_specs" in by_id
    assert "pro.toggle_post_frame" in by_id
    assert "plugin.menu.pro_takeoff" in by_id
    assert by_id["plugin.menu.pro_takeoff"].shortcut == "Ctrl+Shift+M"
    assert "plugin.menu.pro_specs_dup" not in by_id
    assert "settings.page.plugins" in by_id

    # Fallback menu item executes cleanly.
    by_id["plugin.menu.pro_takeoff"].callback()
    fallback_cb.assert_called_once()

    # Searching plugin settings field keyword finds the Plugins settings page.
    rt_hits = filter_commands(commands, "cpu threads")
    assert any(m.command.command_id == "settings.page.plugins" for m in rt_hits)


def test_fuzzy_search_recent_boost_and_disabled_filtering() -> None:
    cmds = [
        CommandSpec("a.gen", "Generate Floor Plan", "Plugins", lambda: None),
        CommandSpec("a.walls", "Draw Walls", "2D Tools", lambda: None, shortcut="W"),
        CommandSpec("a.copy", "Copy Selected", "Edit", lambda: None, enabled=False),
        CommandSpec("a.clean", "Clean Up & Heal Walls", "Tools", lambda: None),
    ]

    # Disabled commands omitted by default.
    assert [m.command.command_id for m in filter_commands(cmds, "copy")] == []
    assert [
        m.command.command_id
        for m in filter_commands(cmds, "copy", include_disabled=True)
    ] == ["a.copy"]

    # Subsequence fuzzy match ("gfp" -> Generate Floor Plan).
    fuzzy_hits = filter_commands(cmds, "gfp")
    assert fuzzy_hits and fuzzy_hits[0].command.command_id == "a.gen"

    # Recent commands surface first on empty query.
    recent_hits = filter_commands(cmds, "", recent_ids=("a.clean",))
    assert recent_hits[0].command.command_id == "a.clean"
    assert recent_hits[0].is_recent is True


def test_help_shortcuts_and_tools_menu_expose_command_palette() -> None:
    assert any(
        entry.keys == "Ctrl+K" and "Command Palette" in entry.action
        for entry in KEYBOARD_SHORTCUTS
    )

    from EstiSketch.file_menu import build_tools_menu_model

    model = build_tools_menu_model()
    actions: list[str] = []
    for i in range(model.get_n_items()):
        section = model.get_item_link(i, "section")
        if section is not None:
            for j in range(section.get_n_items()):
                attr = section.get_item_attribute_value(j, "action")
                if attr is not None:
                    actions.append(attr.get_string())
    assert "app.command_palette" in actions


def test_gtk_command_palette_dialog_filtering_navigation_and_execution() -> None:
    gi = pytest.importorskip("gi")
    gi.require_version("Gdk", "4.0")
    gi.require_version("Gtk", "4.0")
    from gi.repository import Gdk, Gtk

    if Gdk.Display.get_default() is None and not Gtk.init_check():
        pytest.skip("No display server available for GTK4 CommandPaletteDialog test")

    from EstiSketch.Dialogs import settings_ui
    from EstiSketch.ui.command_palette import CommandPaletteDialog

    ran: list[str] = []
    executed_records: list[str] = []
    commands = [
        CommandSpec(
            command_id="tool.draw_walls",
            label="Draw Walls",
            category="2D Tools",
            shortcut="W",
            callback=lambda: ran.append("walls"),
        ),
        CommandSpec(
            command_id="tools.wall_cleanup",
            label="Clean Up & Heal Walls...",
            category="Tools",
            callback=lambda: ran.append("cleanup"),
        ),
        CommandSpec(
            command_id="tools.settings",
            label="Open Settings...",
            category="Settings",
            shortcut="Ctrl+,",
            callback=lambda: ran.append("settings"),
        ),
    ]

    palette = CommandPaletteDialog(
        None,
        commands,
        on_executed=lambda cmd: executed_records.append(cmd.command_id),
    )
    assert not palette.get_decorated()
    assert palette.get_modal()
    assert palette.get_visible_command_ids() == [
        "tool.draw_walls",
        "tools.wall_cleanup",
        "tools.settings",
    ]
    assert palette.get_selected_command_id() == "tool.draw_walls"

    # Filter narrows list and selects top match.
    palette.set_query("wall")
    assert palette.get_visible_command_ids() == [
        "tool.draw_walls",
        "tools.wall_cleanup",
    ]

    # Keyboard movement selects second match and activates it.
    palette.move_selection(1)
    assert palette.get_selected_command_id() == "tools.wall_cleanup"
    assert palette.activate_selected() is True
    assert ran == ["cleanup"]
    assert executed_records == ["tools.wall_cleanup"]

    # Verify Settings dialog initial_page_id deep-linking works.
    cfg = SimpleNamespace(**config.DEFAULT_SETTINGS)
    dlg = settings_ui.create_settings_dialog(
        None, cfg, _stub_canvas(), initial_page_id="snapping"
    )
    try:
        # Walk dialog children to verify Gtk.Stack active page is "snapping".
        root_box = dlg.get_content_area().get_first_child()
        stack = None
        child = root_box.get_first_child()
        while child is not None:
            if isinstance(child, Gtk.Stack):
                stack = child
                break
            child = child.get_next_sibling()
        assert stack is not None
        assert stack.get_visible_child_name() == "snapping"
    finally:
        dlg.destroy()


def test_video_tutorials_command_registered() -> None:
    """Command Palette registers help.video_tutorials and delegates to app handler."""
    app = _stub_app()
    catalog = _by_id(build_command_catalog(app))
    assert "help.video_tutorials" in catalog
    cmd = catalog["help.video_tutorials"]
    assert cmd.label == "Video Tutorials"
    assert cmd.category == "Help"
    cmd.callback()
    app.on_video_tutorials_clicked.assert_called_once()
