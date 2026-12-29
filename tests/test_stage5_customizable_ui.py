"""Regression tests for Stage 5 Customizable UI (Workspace / UI settings, dock, toolbar)."""

from __future__ import annotations

import os
import sys
from types import SimpleNamespace

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from EstiSketch import config  # noqa: E402
from EstiSketch.settings_schema import SETTINGS_PAGES, normalize_settings  # noqa: E402
from EstiSketch.ui.command_registry import build_command_catalog  # noqa: E402
from EstiSketch.ui.workspace_prefs import (  # noqa: E402
    FLYOUT_GROUP_CHOICES,
    WORKSPACE_UI_DEFAULTS,
    merge_pinned_commands,
    normalize_dock_side,
    normalize_dock_width,
    normalize_flyout_default,
    normalize_toolbar_density,
    resolve_flyout_defaults,
    toolbar_icon_pixel_size,
)


def _make_cfg(**overrides: object) -> SimpleNamespace:
    data = dict(config.DEFAULT_SETTINGS)
    data.update(overrides)
    return SimpleNamespace(**data)


def test_workspace_prefs_normalizers_and_pin_merge() -> None:
    assert normalize_dock_side("left") == "left"
    assert normalize_dock_side("RIGHT") == "right"
    assert normalize_dock_side("bogus") == "right"

    assert normalize_toolbar_density("compact") == "compact"
    assert normalize_toolbar_density("normal") == "normal"
    assert normalize_toolbar_density("huge") == "normal"
    assert toolbar_icon_pixel_size("compact") == 20
    assert toolbar_icon_pixel_size("normal") == 24

    assert normalize_dock_width(100) == 220
    assert normalize_dock_width(900) == 560
    assert normalize_dock_width("350") == 350
    assert normalize_dock_width("bad") == 320

    assert normalize_flyout_default("roof", "draw_roof_polygon") == "draw_roof_polygon"
    assert normalize_flyout_default("roof", "invalid_key") == "design_roof"
    assert normalize_flyout_default("unknown", "x") == ""

    cfg = _make_cfg(
        FLYOUT_DEFAULT_STRUCTURAL="add_beam",
        FLYOUT_DEFAULT_ANNOTATE="add_text",
        FLYOUT_DEFAULT_ROOF="bogus",
    )
    resolved = resolve_flyout_defaults(cfg)
    assert resolved["structural"] == "add_beam"
    assert resolved["annotate"] == "add_text"
    assert resolved["roof"] == "design_roof"
    for gid, choices in FLYOUT_GROUP_CHOICES.items():
        assert resolved[gid] in {k for k, _ in choices}

    # merge_pinned_commands preserves custom Ctrl+D pins not listed in checked_map.
    merged = merge_pinned_commands(
        ["custom.user.pin", "tool.draw_walls", "tool.add_doors"],
        {"tool.draw_walls": False, "tool.add_doors": True, "view.mode.3d": True},
    )
    assert merged == ["custom.user.pin", "tool.add_doors", "view.mode.3d"]


def test_workspace_settings_schema_defaults_and_command_registry() -> None:
    for key in WORKSPACE_UI_DEFAULTS:
        assert key in config.DEFAULT_SETTINGS

    page = next(p for p in SETTINGS_PAGES if p.page_id == "workspace_ui")
    keys = {f.key for g in page.groups for f in g.fields}
    for key in WORKSPACE_UI_DEFAULTS:
        assert key in keys

    norm = normalize_settings(
        {"DOCK_POSITION": "left", "SIDEBAR_WIDTH": 380, "TOOLBAR_DENSITY": "compact"},
        config.DEFAULT_SETTINGS,
    )
    assert norm["DOCK_POSITION"] == "left"
    assert norm["SIDEBAR_WIDTH"] == 380
    assert norm["TOOLBAR_DENSITY"] == "compact"

    calls: list[tuple[str, object | None]] = []
    app = SimpleNamespace(
        view_mode="2d",
        config=_make_cfg(),
        canvas=SimpleNamespace(tool_mode="pointer", selected_items=[]),
        viewport_3d=None,
        toggle_dock_position=lambda: calls.append(("toggle_side", None)),
        set_dock_position=lambda side: calls.append(("side", side)),
        toggle_properties_dock=lambda: calls.append(("toggle_vis", None)),
        set_toolbar_density=lambda d: calls.append(("density", d)),
        reset_workspace_ui=lambda: calls.append(("reset", None)),
    )
    catalog = {cmd.command_id: cmd for cmd in build_command_catalog(app)}
    for cid in (
        "settings.page.workspace_ui",
        "ui.dock.toggle_side",
        "ui.dock.left",
        "ui.dock.right",
        "ui.dock.toggle_visible",
        "ui.toolbar.normal",
        "ui.toolbar.compact",
        "ui.workspace.reset",
    ):
        assert cid in catalog

    catalog["ui.dock.toggle_side"].callback()
    catalog["ui.dock.left"].callback()
    catalog["ui.dock.toggle_visible"].callback()
    catalog["ui.toolbar.compact"].callback()
    catalog["ui.workspace.reset"].callback()
    assert calls == [
        ("toggle_side", None),
        ("side", "left"),
        ("toggle_vis", None),
        ("density", "compact"),
        ("reset", None),
    ]


def test_toolbar_flyout_defaults_and_density_live_apply() -> None:
    gi = pytest.importorskip("gi")
    gi.require_version("Gtk", "4.0")
    from EstiSketch import toolbar

    cfg = _make_cfg(
        TOOLBAR_DENSITY="compact",
        FLYOUT_DEFAULT_STRUCTURAL="add_beam",
        FLYOUT_DEFAULT_INTERIOR="draw_cabinet_run",
        FLYOUT_DEFAULT_ROOF="draw_roof_polygon",
        FLYOUT_DEFAULT_ANNOTATE="add_text",
        FLYOUT_DEFAULT_SHAPES="add_circle",
    )
    tb, buttons, _extra, info = toolbar.create_toolbar(cfg)
    assert tb.get_spacing() == 4
    assert buttons["add_beam"].get_visible() is True
    assert buttons["add_column"].get_visible() is False
    assert buttons["draw_cabinet_run"].get_visible() is True
    assert buttons["draw_roof_polygon"].get_visible() is True
    assert buttons["add_text"].get_visible() is True
    assert buttons["add_circle"].get_visible() is True
    assert buttons["draw_walls"].get_child().get_pixel_size() == 20

    cfg.TOOLBAR_DENSITY = "normal"
    cfg.FLYOUT_DEFAULT_STRUCTURAL = "add_railing"
    cfg.FLYOUT_DEFAULT_ANNOTATE = "add_radial_dimension"
    info["apply_workspace_ui"](cfg)
    assert tb.get_spacing() == 6
    assert buttons["add_railing"].get_visible() is True
    assert buttons["add_beam"].get_visible() is False
    assert buttons["add_radial_dimension"].get_visible() is True
    assert buttons["draw_walls"].get_child().get_pixel_size() == 24


def test_dock_side_switching_and_settings_pinned_shortcuts() -> None:
    gi = pytest.importorskip("gi")
    gi.require_version("Gtk", "4.0")
    from gi.repository import Gtk
    from EstiSketch.Dialogs import settings_ui
    from EstiSketch.main import EstimatorApp

    cfg = _make_cfg(
        DOCK_POSITION="right",
        SIDEBAR_WIDTH=340,
        FAVORITE_COMMANDS=["custom.user.pin", "tool.draw_walls"],
    )
    win = Gtk.Window(title="Main")
    win.set_default_size(1200, 800)
    ws = Gtk.Box()
    dock = Gtk.Box()
    dock.stack = Gtk.Box()
    paned = Gtk.Paned(orientation=Gtk.Orientation.HORIZONTAL)
    paned.set_start_child(ws)
    paned.set_end_child(dock)

    app = EstimatorApp.__new__(EstimatorApp)
    app.config = cfg
    app.window = win
    app.workspace_paned = ws
    app.properties_dock = dock
    app.main_paned = paned
    app.toolset_info = {}
    app.canvas = SimpleNamespace(emit=lambda *_a: None, queue_draw=lambda: None)
    app._is_demo_active = lambda: True

    try:
        app.set_dock_position("left")
        assert cfg.DOCK_POSITION == "left"
        assert paned.get_start_child() is dock
        assert paned.get_end_child() is ws

        app.toggle_dock_position()
        assert cfg.DOCK_POSITION == "right"
        assert paned.get_start_child() is ws
        assert paned.get_end_child() is dock

        # Verify Settings -> Workspace / UI pins shortcuts while preserving custom pins.
        dlg = settings_ui.create_settings_dialog(
            win, cfg, app.canvas, initial_page_id="workspace_ui"
        )
        checks: list[Gtk.CheckButton] = []
        stack: list[Gtk.Widget] = [dlg.get_child()]
        while stack:
            w = stack.pop()
            if isinstance(w, Gtk.CheckButton):
                checks.append(w)
            ch = w.get_first_child()
            while ch is not None:
                stack.append(ch)
                ch = ch.get_next_sibling()
        by_label = {c.get_label(): c for c in checks}
        assert by_label["Draw Walls (W)"].get_active() is True
        by_label["Draw Walls (W)"].set_active(False)
        by_label["Toggle Dark Mode"].set_active(True)
        dlg.response(Gtk.ResponseType.OK)
        assert "custom.user.pin" in cfg.FAVORITE_COMMANDS
        assert "tool.draw_walls" not in cfg.FAVORITE_COMMANDS
        assert "view.toggle_dark_mode" in cfg.FAVORITE_COMMANDS
        dlg.destroy()
    finally:
        win.close()
