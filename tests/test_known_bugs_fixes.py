"""Regression tests for the 8 tracked EstiSketch known-bug fixes."""

from __future__ import annotations

import math
import os
import tempfile
from types import SimpleNamespace
import zipfile

import gi
import pytest

gi.require_version("Gtk", "4.0")
from gi.repository import Gtk  # noqa: E402

from EstiSketch import config, dialog_tab_state  # noqa: E402
from EstiSketch.Canvas.canvas_area import CanvasArea  # noqa: E402
from EstiSketch.Canvas.multi_move import capture_multi_drag_snapshot  # noqa: E402
from EstiSketch.Dialogs import help_dialog, settings_ui  # noqa: E402
from EstiSketch.Dialogs.fixture_browser import KitchenLayoutDialog  # noqa: E402
from EstiSketch.components import Fixture, Room, Wall  # noqa: E402
from EstiSketch.fixtures_catalog import snap_fixture_to_walls  # noqa: E402
from EstiSketch.geometry.room_loop import find_enclosed_room_inner_polygon  # noqa: E402
from EstiSketch.scene_ir.builder import build_scene_ir  # noqa: E402
from EstiSketch.scene_ir.parsed import (  # noqa: E402
    parse_estisketch_canvas,
    parse_estisketch_xml,
)


def _require_gtk() -> None:
    if not Gtk.init_check():
        pytest.skip("GTK4 display not available")


def _make_canvas() -> CanvasArea:
    cfg = SimpleNamespace(**config.DEFAULT_SETTINGS)
    return CanvasArea(cfg)


# ── Bug 1: Sticky cabinet tool mode ──────────────────────────────────────────


def test_set_tool_mode_clears_fixture_ghosts_and_selection() -> None:
    """Switching away from cabinet/fixture tools must clear all transient ghosts."""
    _require_gtk()
    canvas = _make_canvas()
    canvas.set_tool_mode("add_fixture")
    canvas.fixture_ghost = Fixture(symbol_type="base_cabinet", x=10.0, y=10.0)
    canvas.layout_ghost_fixtures = [Fixture(symbol_type="base_cabinet", x=20.0, y=10.0)]
    canvas.cabinet_run_start = (0.0, 0.0)
    canvas.cabinet_run_preview = ((0.0, 0.0), (48.0, 0.0))
    canvas.fixture_snap_guide = ((0.0, 0.0), (0.0, 12.0))
    canvas.selected_items = [{"type": "wall", "object": object()}]

    canvas.set_tool_mode("pointer")
    assert canvas.tool_mode == "pointer"
    assert canvas.fixture_ghost is None
    assert canvas.layout_ghost_fixtures == []
    assert canvas.cabinet_run_start is None
    assert canvas.cabinet_run_preview is None
    assert canvas.fixture_snap_guide is None

    # Activating fixture tool clears prior selection.
    canvas.selected_items = [{"type": "wall", "object": object()}]
    canvas.set_tool_mode("add_fixture")
    assert canvas.selected_items == []


def test_kitchen_layout_switch_to_single_browser_uses_callback() -> None:
    """Switching to single cabinets from Kitchen Layout delegates to singleton callback."""
    _require_gtk()
    canvas = _make_canvas()
    calls: list[tuple[str | None, str | None]] = []
    dlg = KitchenLayoutDialog(
        None,
        canvas,
        on_open_single_browser=lambda cat, sym: calls.append((cat, sym)),
    )
    dlg._switch_to_single_browser()
    assert canvas.tool_mode == "add_fixture"
    assert canvas.active_fixture_type == "base_cabinet"
    assert calls == [("kitchen_cabinet", "base_cabinet")]


# ── Bug 2: Remember last used dialog tab ─────────────────────────────────────


def test_dialog_tab_state_round_trip(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Headless tab memory persists string and int tabs inside the user config dir."""
    monkeypatch.setattr(config, "get_config_dir", lambda: str(tmp_path))
    dialog_tab_state.clear_dialog_tab_cache()

    assert dialog_tab_state.get_last_dialog_tab("estisketch.settings") is None
    dialog_tab_state.set_last_dialog_tab("estisketch.settings", "snapping")
    dialog_tab_state.set_last_dialog_tab("pro.takeoff", 2)

    dialog_tab_state.clear_dialog_tab_cache()
    assert dialog_tab_state.get_last_dialog_tab("estisketch.settings") == "snapping"
    assert dialog_tab_state.get_last_dialog_tab("pro.takeoff") == 2


def test_settings_and_help_dialogs_restore_last_tab(
    tmp_path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Settings and Help restore last-used pages and honor explicit deep links."""
    _require_gtk()
    monkeypatch.setattr(config, "get_config_dir", lambda: str(tmp_path))
    dialog_tab_state.clear_dialog_tab_cache()

    cfg = SimpleNamespace(**config.DEFAULT_SETTINGS)
    canvas = _make_canvas()

    dlg1 = settings_ui.create_settings_dialog(None, cfg, canvas)
    assert dlg1.select_page("snapping") is True
    dlg1.destroy()

    dlg2 = settings_ui.create_settings_dialog(None, cfg, canvas)
    stack2 = _find_child_of_type(dlg2, Gtk.Stack)
    assert stack2 is not None
    assert stack2.get_visible_child_name() == "snapping"
    dlg2.destroy()

    # Explicit initial_page_id overrides saved page.
    dlg3 = settings_ui.create_settings_dialog(None, cfg, canvas, initial_page_id="general")
    stack3 = _find_child_of_type(dlg3, Gtk.Stack)
    assert stack3 is not None
    assert stack3.get_visible_child_name() == "general"
    dlg3.destroy()

    # Help ignores transient "search" page and restores last real page.
    hw1 = help_dialog.create_help_dialog(None, initial_page="shortcuts")
    hw1.select_page("tutorials")
    hw1.select_page("search")
    hw1.destroy()

    hw2 = help_dialog.create_help_dialog(None)
    hstack2 = _find_child_of_type(hw2, Gtk.Stack)
    assert hstack2 is not None
    assert hstack2.get_visible_child_name() == "tutorials"
    hw2.destroy()


def _find_child_of_type(widget: Gtk.Widget, cls: type[Gtk.Widget]) -> Gtk.Widget | None:
    if isinstance(widget, cls):
        return widget
    child = widget.get_first_child()
    while child is not None:
        found = _find_child_of_type(child, cls)
        if found is not None:
            return found
        child = child.get_next_sibling()
    return None


# ── Bug 3: Single-instance sub-windows in EstiSketch ─────────────────────────


def test_main_window_single_instance_dialog_methods() -> None:
    """Calling Settings, Help, Layout Checks, About, or Bug Report twice reuses window."""
    from unittest.mock import MagicMock, patch
    from EstiSketch.main import EstimatorApp

    _require_gtk()
    app = EstimatorApp.__new__(EstimatorApp)
    app.window = None
    app.config = SimpleNamespace(**config.DEFAULT_SETTINGS)
    app.canvas = _make_canvas()
    app.plugin_context = None
    app.view_mode = "2d"
    app.viewport_3d = None
    app.current_filepath = None
    app._help_window = None
    app._refresh_sidebar_layers = MagicMock()
    app.open_sample_project = MagicMock()
    app.show_welcome_panel = MagicMock()
    app.on_settings_response = MagicMock()

    fake_win = MagicMock()
    fake_win.connect = MagicMock(return_value=1)

    with patch(
        "EstiSketch.main.settings_ui.create_settings_dialog",
        return_value=fake_win,
    ) as m_set:
        app.on_settings_clicked(None)
        app.on_settings_clicked(None, initial_page_id="general")
        assert m_set.call_count == 1
        fake_win.select_page.assert_called_once_with("general")
        assert fake_win.present.call_count == 2

    fake_help = MagicMock()
    with patch("EstiSketch.main.help_dialog.create_help_dialog", return_value=fake_help) as m_hlp:
        app.on_help_clicked(None)
        app.on_help_clicked(None, initial_page="tutorials")
        assert m_hlp.call_count == 1
        fake_help.select_page.assert_called_once_with("tutorials")
        assert fake_help.present.call_count == 2

    fake_lc = MagicMock()
    with patch(
        "EstiSketch.main.layout_checks_dialog.show_layout_checks_dialog",
        return_value=fake_lc,
    ) as m_lc:
        app.on_layout_checks(None, None)
        app.on_layout_checks(None, None)
        assert m_lc.call_count == 1
        fake_lc.present.assert_called_once()

    fake_about = MagicMock()
    with patch("EstiSketch.main.about_dialog.create_about_dialog", return_value=fake_about) as m_ab:
        app.on_about_clicked()
        app.on_about_clicked()
        assert m_ab.call_count == 1
        assert fake_about.present.call_count == 2


# ── Bug 4: Separating walls stays separated ──────────────────────────────────


def test_separate_walls_isolates_drag_multimove_and_length_adjust() -> None:
    """Separated walls sharing endpoint coordinates must stay detached during edits."""
    _require_gtk()
    canvas = _make_canvas()
    w1 = Wall((0.0, 0.0), (120.0, 0.0), 4.5, 96.0, identifier="w1", layer_id=canvas.active_layer_id)
    w2 = Wall(
        (120.0, 0.0), (120.0, 96.0), 4.5, 96.0, identifier="w2", layer_id=canvas.active_layer_id
    )
    canvas.wall_sets = [[w1, w2]]
    canvas.selected_items = [{"type": "wall", "object": w1}]
    saved_before = len(canvas.undo_stack)

    canvas.separate_walls()
    assert len(canvas.wall_sets) == 2
    assert len(canvas.undo_stack) == saved_before + 1
    assert canvas._wall_set_containing(w1) == [w1]
    assert canvas._wall_set_containing(w2) == [w2]

    # Multi-move snapshot must NOT pull separated wall w2 when only w1 moves.
    snap = capture_multi_drag_snapshot(canvas, [{"type": "wall", "object": w1}])
    assert snap.connected_wall_endpoints == []

    # adjust_wall_to_length must NOT drag separated wall w2's endpoint.
    assert canvas.adjust_wall_to_length(w1, 144.0) is True
    assert w1.end == pytest.approx((144.0, 0.0))
    assert w2.start == pytest.approx((120.0, 0.0))

    # Re-check drag helper scope: whole-wall drag and endpoint handle only see owner set.
    assert w2 not in canvas._wall_set_containing(w1)


# ── Bug 5: Zoom-scaled wall selection click target ───────────────────────────


def test_wall_hit_test_scales_with_zoom_for_straight_and_curved_walls() -> None:
    """Clicking anywhere across a wall's rendered thickness selects it when zoomed in."""
    _require_gtk()
    canvas = _make_canvas()
    canvas.offset_x = 0.0
    canvas.offset_y = 0.0
    wall = Wall((0.0, 0.0), (100.0, 0.0), 6.0, 96.0, identifier="w_thick")
    canvas.wall_sets = [[wall]]
    canvas.zoom = 10.0
    ppi = float(getattr(canvas.config, "PIXELS_PER_INCH", 2.0))
    scale_t = canvas.zoom * ppi  # 20 px/in -> 6" wall is 120 px wide (half = 60 px)

    # 45 px off centerline is well beyond fixed_threshold (~10 px) but inside wall body (60 px).
    assert canvas._hit_test_wall_widget((500.0, 45.0), wall, scale_t, 10.0) == pytest.approx(45.0)
    # 70 px off centerline is outside wall body.
    assert canvas._hit_test_wall_widget((500.0, 70.0), wall, scale_t, 10.0) is None

    # Curved wall also scales hit target with wall thickness * zoom.
    curved = Wall(
        (0.0, 50.0),
        (50.0, 0.0),
        6.0,
        96.0,
        identifier="w_curved",
        is_curved=True,
        arc_center=(0.0, 0.0),
        arc_radius=50.0,
    )
    r_px = 50.0 * scale_t
    ang = math.pi / 4.0
    click_inside_body = (
        math.cos(ang) * (r_px + 45.0),
        math.sin(ang) * (r_px + 45.0),
    )
    assert canvas._hit_test_wall_widget(click_inside_body, curved, scale_t, 10.0) is not None

    # get_selectable_items_at_point also finds the thick wall at 45 px off centerline.
    items = canvas.get_selectable_items_at_point(500.0, 45.0)
    assert any(it["type"] == "wall" and it["object"] is wall for it in items)


# ── Bug 6: Unfinalized wall segment discarded on Esc ─────────────────────────


def test_escape_discards_unfinalized_wall_segment_without_dirtying() -> None:
    """Pressing Esc after first click drops current_wall without adding wall_set or undo."""
    _require_gtk()
    canvas = _make_canvas()
    canvas.set_tool_mode("draw_walls")
    canvas.drawing_wall = True
    canvas.current_wall = Wall((0.0, 0.0), (120.0, 0.0), 4.5, 96.0, identifier="preview")
    canvas.walls = []
    undo_before = len(canvas.undo_stack)
    changed_events: list[int] = []
    canvas.connect("content-changed", lambda _c: changed_events.append(1))

    assert canvas.finish_wall_chain() is True
    assert canvas.wall_sets == []
    assert canvas.walls == []
    assert canvas.current_wall is None
    assert canvas.drawing_wall is False
    assert len(canvas.undo_stack) == undo_before
    assert changed_events == []


def test_double_click_and_tool_switch_clean_up_wall_chain() -> None:
    """Double-clicking finishes without appending preview; switching tools clears self.walls."""
    _require_gtk()
    canvas = _make_canvas()
    canvas.set_tool_mode("draw_walls")
    committed = Wall((0.0, 0.0), (96.0, 0.0), 4.5, 96.0, identifier="w_ok")
    canvas.drawing_wall = True
    canvas.walls = [committed]
    canvas.current_wall = Wall((96.0, 0.0), (120.0, 12.0), 4.5, 96.0, identifier="w_preview")

    canvas._handle_wall_click(2, 192.0, 0.0)
    assert canvas.wall_sets == [[committed]]
    assert canvas.current_wall is None
    assert canvas.drawing_wall is False

    # Switching away from draw_walls while drawing does not orphan committed walls.
    canvas.set_tool_mode("draw_walls")
    w2 = Wall((0.0, 0.0), (48.0, 0.0), 4.5, 96.0, identifier="w2")
    canvas.drawing_wall = True
    canvas.walls = [w2]
    canvas.current_wall = Wall((48.0, 0.0), (60.0, 0.0), 4.5, 96.0, identifier="w2_prev")
    canvas.set_tool_mode("pointer")
    assert canvas.walls == []
    assert canvas.current_wall is None
    assert [w2] in canvas.wall_sets


# ── Bugs 7 & 8: 3D centered walls & bottom-view floor-wall gap ───────────────


def test_auto_room_floor_outer_expands_under_walls_and_cabinets_flush() -> None:
    """RoomIR.floor_outer_m closes under walls while outer_m preserves interior area;
    snapped cabinets sit at 0.00 in gap on both -n and +n sides of centered 3D walls.
    """
    _require_gtk()
    canvas = _make_canvas()
    t = 6.0
    w_bot = Wall((0.0, 0.0), (120.0, 0.0), t, 96.0, exterior_wall=True, identifier="wb")
    w_rgt = Wall((120.0, 0.0), (120.0, 120.0), t, 96.0, exterior_wall=True, identifier="wr")
    w_top = Wall((120.0, 120.0), (0.0, 120.0), t, 96.0, exterior_wall=True, identifier="wt")
    w_lft = Wall((0.0, 120.0), (0.0, 0.0), t, 96.0, exterior_wall=False, identifier="wl")
    canvas.wall_sets = [[w_bot, w_rgt, w_top, w_lft]]

    inner = find_enclosed_room_inner_polygon([w_bot, w_rgt, w_top, w_lft], (60.0, 60.0))
    assert inner is not None
    room = Room(inner, identifier="r1")
    room.name = "Bath"
    canvas.rooms = [room]

    sx1, sy1, rot1, _ = snap_fixture_to_walls(
        60.0, 16.0, 30.0, 24.0, [w_bot], snap_dist=24.0, symbol_type="base_cabinet"
    )
    sx2, sy2, rot2, _ = snap_fixture_to_walls(
        60.0, 104.0, 30.0, 24.0, [w_top], snap_dist=24.0, symbol_type="base_cabinet"
    )
    canvas.fixtures = [
        Fixture(symbol_type="base_cabinet", x=sx1, y=sy1, rotation=rot1, identifier="cab1"),
        Fixture(symbol_type="base_cabinet", x=sx2, y=sy2, rotation=rot2, identifier="cab2"),
    ]

    scene = build_scene_ir(parse_estisketch_canvas(canvas))
    r_ir = scene.rooms[0]
    assert len(r_ir.floor_outer_m) >= 3

    def _bbox(pts: list[tuple[float, float]]) -> tuple[float, float, float, float]:
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        return (min(xs), max(xs), min(ys), max(ys))

    o_minx, o_maxx, o_miny, o_maxy = _bbox(r_ir.outer_m)
    f_minx, f_maxx, f_miny, f_maxy = _bbox(r_ir.floor_outer_m)
    assert f_minx < o_minx - 0.05
    assert f_maxx > o_maxx + 0.10
    assert f_miny < o_miny - 0.10
    assert f_maxy > o_maxy + 0.10

    # Verify both snapped cabinets sit flush (gap < 0.002 m) against centered 3D walls.
    for fx in scene.fixtures:
        sr, cr = math.sin(fx.rot_z_rad), math.cos(fx.rot_z_rad)
        bx = fx.loc_m[0] - sr * (fx.depth_m * 0.5)
        by = fx.loc_m[1] + cr * (fx.depth_m * 0.5)
        best_gap = 1.0
        for wir in scene.walls:
            for seg in wir.segments:
                x1, y1 = seg.start_m
                x2, y2 = seg.end_m
                dx, dy = x2 - x1, y2 - y1
                seg_len = math.hypot(dx, dy)
                ux, uy = dx / seg_len, dy / seg_len
                nx, ny = -uy, ux
                t_pos = ((bx - x1) * ux + (by - y1) * uy) / seg_len
                if t_pos < 0.0 or t_pos > 1.0:
                    continue
                half_t = seg.thickness_m * 0.5
                s_back = (bx - x1) * nx + (by - y1) * ny
                s_ctr = (fx.loc_m[0] - x1) * nx + (fx.loc_m[1] - y1) * ny
                gap = (-half_t - s_back) if s_ctr < 0.0 else (s_back - half_t)
                if abs(gap) < abs(best_gap):
                    best_gap = gap
        assert abs(best_gap) < 0.002


def test_remodel_bathroom_example_has_zero_cabinet_wall_gap() -> None:
    """Bundled Remodel Bathroom example aligns cabinets/vanity/shower flush with 3D walls."""
    esk_path = os.path.join(
        os.path.dirname(__file__),
        "..",
        "examples",
        "bathroom_remodel",
        "Remodel Bathroom.esk",
    )
    if not os.path.isfile(esk_path):
        pytest.skip("Remodel Bathroom.esk not present")
    with zipfile.ZipFile(esk_path) as zf:
        xml_name = next(n for n in zf.namelist() if n.endswith(".xml"))
        raw = zf.read(xml_name)
    with tempfile.NamedTemporaryFile(suffix=".xml", delete=False) as tf:
        tf.write(raw)
        tmp_xml = tf.name
    try:
        scene = build_scene_ir(parse_estisketch_xml(tmp_xml))
    finally:
        os.unlink(tmp_xml)

    assert len(scene.rooms[0].floor_outer_m) >= 3
    checked = 0
    for fx in scene.fixtures:
        if fx.symbol_type not in (
            "base_drawer_cabinet",
            "linen_tower",
            "custom_tile_shower",
            "vanity_double",
            "toilet",
        ):
            continue
        sr, cr = math.sin(fx.rot_z_rad), math.cos(fx.rot_z_rad)
        bx = fx.loc_m[0] - sr * (fx.depth_m * 0.5)
        by = fx.loc_m[1] + cr * (fx.depth_m * 0.5)
        best_gap = 1.0
        for wir in scene.walls:
            for seg in wir.segments:
                x1, y1 = seg.start_m
                x2, y2 = seg.end_m
                dx, dy = x2 - x1, y2 - y1
                seg_len = math.hypot(dx, dy)
                if seg_len < 1e-4:
                    continue
                ux, uy = dx / seg_len, dy / seg_len
                nx, ny = -uy, ux
                t_pos = ((bx - x1) * ux + (by - y1) * uy) / seg_len
                if t_pos < -0.05 or t_pos > 1.05:
                    continue
                half_t = seg.thickness_m * 0.5
                s_back = (bx - x1) * nx + (by - y1) * ny
                s_ctr = (fx.loc_m[0] - x1) * nx + (fx.loc_m[1] - y1) * ny
                gap = (-half_t - s_back) if s_ctr < 0.0 else (s_back - half_t)
                if abs(gap) < abs(best_gap):
                    best_gap = gap
        assert abs(best_gap) < 0.002, f"{fx.symbol_type} had 3D gap {best_gap:.4f}m"
        checked += 1
    assert checked >= 5
