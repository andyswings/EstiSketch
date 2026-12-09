"""Regression tests for Stage 1 pre-launch polish items."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import cairo
import gi
import pytest

gi.require_version("Gtk", "4.0")
from gi.repository import Gio, GLib, Gtk  # noqa: E402

from EstiSketch import config  # noqa: E402
from EstiSketch.Canvas import canvas_area  # noqa: E402
from EstiSketch.Canvas.wall_room_renderer import draw_footers  # noqa: E402
from EstiSketch.Dialogs import about_dialog, help_dialog  # noqa: E402
from EstiSketch.Dialogs.properties_dock import PropertiesDock  # noqa: E402
from EstiSketch.components import (  # noqa: E402
    Layer,
    Level,
    Wall,
    is_ground_floor_level,
    is_layer_on_ground_floor,
)
from EstiSketch.file_menu import create_header_menus  # noqa: E402
from EstiSketch.main import EstimatorApp, format_window_title  # noqa: E402
from EstiSketch.scene_ir import build_scene_ir_from_canvas  # noqa: E402
from EstiSketch.version import (  # noqa: E402
    APP_AUTHORS,
    APP_COPYRIGHT,
    APP_DESCRIPTION,
    WEBSITE_URL,
    __version__,
)

REPO_ROOT = Path(__file__).resolve().parent.parent


def _require_gtk_display() -> None:
    if not Gtk.init_check():
        pytest.skip("GTK4 display not available")


def _extract_menu_actions(model: Gio.MenuModel) -> list[str]:
    actions: list[str] = []
    for idx in range(model.get_n_items()):
        action_var = model.get_item_attribute_value(idx, "action", None)
        if action_var is not None:
            actions.append(action_var.get_string())
        link_iter = model.iterate_item_links(idx)
        while link_iter.next():
            sub = link_iter.get_value()
            actions.extend(_extract_menu_actions(sub))
    return actions


def test_packaging_and_metadata_descriptions_updated() -> None:
    """Verify packaging/metadata files use the updated 2D/3D drafting description."""
    targets = [
        REPO_ROOT / "pyproject.toml",
        REPO_ROOT / "packaging" / "build_deb.py",
        REPO_ROOT / "packaging" / "estisketch.desktop",
        REPO_ROOT / "conda-recipe" / "meta.yaml",
        REPO_ROOT / "menu" / "estisketch-menu.json",
        REPO_ROOT / "README.md",
    ]
    assert "2D/3D" in APP_DESCRIPTION
    for path in targets:
        text = path.read_text(encoding="utf-8")
        low = text.lower()
        assert "lightweight" not in low, f"Stale 'lightweight' wording in {path.name}"
        assert "floor-plan sketcher" not in low, f"Stale 'floor-plan sketcher' in {path.name}"
        assert "floor plan sketcher" not in low, f"Stale 'floor plan sketcher' in {path.name}"
        assert "2d/3d" in low, f"Expected 2D/3D wording in {path.name}"

    menu_data = json.loads((REPO_ROOT / "menu" / "estisketch-menu.json").read_text(encoding="utf-8"))
    assert "2D/3D" in menu_data["menu_items"][0]["description"]


def test_ground_floor_level_and_layer_helpers() -> None:
    """Ground-floor detection handles single-story, multi-story, raised, and basement plans."""
    assert is_ground_floor_level("", []) is True
    assert is_ground_floor_level("missing", [Level(id="l1", elevation=0.0)]) is True

    lvl1 = Level(id="l1", name="Level 1", elevation=0.0)
    lvl2 = Level(id="l2", name="Level 2", elevation=106.0)
    lvl3 = Level(id="l3", name="Level 3", elevation=212.0)
    levels = [lvl1, lvl2, lvl3]
    assert is_ground_floor_level("l1", levels) is True
    assert is_ground_floor_level("l2", levels) is False
    assert is_ground_floor_level("l3", levels) is False

    # Raised ground floor (e.g. crawlspace/pier house starting at +24")
    raised = [Level(id="g", elevation=24.0), Level(id="u", elevation=130.0)]
    assert is_ground_floor_level("g", raised) is True
    assert is_ground_floor_level("u", raised) is False

    # Basement (-96") + Ground (0") + Second (+106")
    with_basement = [
        Level(id="bsmt", elevation=-96.0),
        Level(id="l1", elevation=0.0),
        Level(id="l2", elevation=106.0),
    ]
    assert is_ground_floor_level("bsmt", with_basement) is True
    assert is_ground_floor_level("l1", with_basement) is True
    assert is_ground_floor_level("l2", with_basement) is False

    layers = [
        Layer(id="lyr_global", level_id=""),
        Layer(id="lyr_1", level_id="l1"),
        Layer(id="lyr_2", level_id="l2"),
    ]
    assert is_layer_on_ground_floor("lyr_global", layers, levels) is True
    assert is_layer_on_ground_floor("lyr_1", layers, levels) is True
    assert is_layer_on_ground_floor("lyr_2", layers, levels) is False


def test_draw_footers_and_scene_ir_restrict_footers_to_ground_floor() -> None:
    """2D rendering and 3D SceneIR must omit footers on non-ground levels."""
    _require_gtk_display()
    cfg = SimpleNamespace(**config.DEFAULT_SETTINGS)
    canvas = canvas_area.create_canvas_area(cfg)
    lvl1 = canvas.levels[0]
    lyr1_id = canvas.active_layer_id
    lvl2 = Level(id="level_2", name="Level 2", elevation=106.0, height=96.0)
    canvas.levels.append(lvl2)
    lyr2 = Layer(id="layer_2", name="Level 2 Plan", level_id=lvl2.id)
    canvas.layers.append(lyr2)

    w1 = Wall((0.0, 0.0), (120.0, 0.0), 6.0, 96.0, exterior_wall=True, layer_id=lyr1_id)
    w1.footer = True
    w2 = Wall((0.0, 0.0), (120.0, 0.0), 6.0, 96.0, exterior_wall=True, layer_id=lyr2.id)
    w2.footer = True  # simulate legacy/imported upper-level footer flag
    canvas.wall_sets.append([w1])
    canvas.wall_sets.append([w2])

    # Active level = Level 2: neither Level 1 footer (invisible layer) nor Level 2 footer renders.
    canvas.active_level_id = lvl2.id
    canvas.active_layer_id = lyr2.id
    surf_l2 = cairo.ImageSurface(cairo.FORMAT_ARGB32, 200, 200)
    cr_l2 = cairo.Context(surf_l2)
    draw_footers(canvas, cr_l2)
    assert not any(bytes(surf_l2.get_data()))

    # Active level = Level 1: Level 1 footer renders.
    canvas.active_level_id = lvl1.id
    canvas.active_layer_id = lyr1_id
    surf_l1 = cairo.ImageSurface(cairo.FORMAT_ARGB32, 200, 200)
    cr_l1 = cairo.Context(surf_l1)
    draw_footers(canvas, cr_l1)
    assert any(bytes(surf_l1.get_data()))

    # 3D SceneIR should only emit Footers for Level 1.
    scene = build_scene_ir_from_canvas(canvas)
    assert len(scene.footers) == 1
    assert scene.footers[0].level_id == lvl1.id

    # Properties dock disables adding footers on upper levels while allowing Level 1.
    dock = PropertiesDock(canvas, canvas.config)
    dock.refresh_tabs([{"type": "wall", "object": w1}])
    assert dock.wall_page.footer_check.get_sensitive() is True

    w2.footer = False
    dock.refresh_tabs([{"type": "wall", "object": w2}])
    assert dock.wall_page.footer_check.get_sensitive() is False
    assert dock.wall_page.symbolic_check.get_sensitive() is False
    assert dock.wall_page.footer_left_combo.get_sensitive() is False


def test_format_window_title_variants() -> None:
    """Window title includes active project name, dirty marker, and app name."""
    assert format_window_title("EstiSketch") == "Untitled — EstiSketch"
    assert format_window_title("EstiSketch", is_dirty=True) == "*Untitled — EstiSketch"
    title_esk = format_window_title("EstiSketch", filepath="/tmp/projects/lake_cabin.esk")
    assert title_esk == "lake_cabin — EstiSketch"
    title_xml = format_window_title("EstiSketch", filepath="/tmp/legacy.xml", is_dirty=True)
    assert title_xml == "*legacy — EstiSketch"
    title_sample = format_window_title(
        "EstiSketch", display_name="Demo House 1", is_dirty=False
    )
    assert title_sample == "Demo House 1 — EstiSketch"
    title_both = format_window_title(
        "EstiSketch",
        filepath="/tmp/saved.esk",
        display_name="Ignored Display",
    )
    assert title_both == "saved — EstiSketch"


def test_version_exposed_in_about_help_and_menu() -> None:
    """About dialog, Help Center, and File menu expose the running EstiSketch version."""
    _require_gtk_display()

    sys_info = about_dialog.build_system_information()
    assert __version__ in sys_info
    assert "EstiSketch Version:" in sys_info

    dlg = about_dialog.create_about_dialog(None)
    try:
        assert isinstance(dlg, Gtk.AboutDialog)
        assert dlg.get_program_name() == "EstiSketch"
        assert dlg.get_version() == "1.0.0"
        assert dlg.get_version() == __version__
        assert dlg.get_comments() == APP_DESCRIPTION
        assert dlg.get_authors() == list(APP_AUTHORS)
        assert dlg.get_copyright() == APP_COPYRIGHT
        assert dlg.get_website() == WEBSITE_URL
        assert dlg.get_website_label() == "estisketch.com"
        assert __version__ in (dlg.get_system_information() or "")
    finally:
        dlg.destroy()

    about_calls: list[str] = []
    help_win = help_dialog.create_help_dialog(
        None,
        on_about=lambda: about_calls.append("opened"),
    )
    try:
        assert __version__ in (help_win.get_title() or "")
    finally:
        help_win.destroy()

    menus = create_header_menus(Gtk.Application())
    popover = menus.app_button.get_popover()
    assert isinstance(popover, Gtk.PopoverMenu)
    actions = _extract_menu_actions(popover.get_menu_model())
    assert "app.about" in actions
    assert "app.help" in actions
    assert "app.open_website" in actions
    assert "app.exit" in actions


def test_app_menu_exit_calls_window_close() -> None:
    """Hamburger Exit calls Gtk.Window.close() (not emit('close-request')) or quit()."""
    _require_gtk_display()

    menus = create_header_menus(Gtk.Application())
    popover = menus.app_button.get_popover()
    assert isinstance(popover, Gtk.PopoverMenu)
    assert "app.exit" in _extract_menu_actions(popover.get_menu_model())

    win = Gtk.Window()
    close_requests: list[bool] = []
    win.connect("close-request", lambda _w: (close_requests.append(True), False)[1])
    win.present()
    assert win in Gtk.Window.get_toplevels()
    assert win.get_visible() is True

    quit_calls: list[bool] = []
    fake_app = SimpleNamespace(window=win, quit=lambda: quit_calls.append(True))
    try:
        EstimatorApp.on_exit(fake_app, None, None)  # type: ignore[arg-type]

        ctx = GLib.MainContext.default()
        while ctx.pending():
            ctx.iteration(False)

        assert close_requests == [True]
        assert win not in Gtk.Window.get_toplevels()
        assert win.get_visible() is False
        assert quit_calls == []
    finally:
        win.destroy()

    fake_no_win = SimpleNamespace(window=None, quit=lambda: quit_calls.append(True))
    EstimatorApp.on_exit(fake_no_win, None, None)  # type: ignore[arg-type]
    assert quit_calls == [True]
