"""Regression tests for the 8 EstiSketch UI, 2D/3D rendering, and usability fixes."""

from __future__ import annotations

import json
import math
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import cairo
import gi

gi.require_version("Gdk", "4.0")
gi.require_version("Gtk", "4.0")
from gi.repository import Gdk, Gtk  # noqa: E402
import pytest  # noqa: E402

from EstiSketch import config, native_3d  # noqa: E402
from EstiSketch.Canvas import canvas_area, door_window_renderer  # noqa: E402
from EstiSketch.Canvas.floor_patterns import FLOOR_PATTERNS, draw_floor_pattern  # noqa: E402
from EstiSketch.Dialogs.fixture_browser import KitchenLayoutDialog  # noqa: E402
from EstiSketch.Dialogs.properties_dock import PropertiesDock  # noqa: E402
from EstiSketch.View3D import Viewport3DWidget  # noqa: E402
from EstiSketch.components import (  # noqa: E402
    Door,
    Fixture,
    FloorOpening,
    Room,
    Stair,
    Wall,
)
from EstiSketch.scene_ir import SceneIR, build_scene_ir_from_canvas  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parent.parent


def _require_gtk_display() -> None:
    if not Gtk.init_check():
        pytest.skip("GTK4 display not available")


def _make_canvas() -> canvas_area.CanvasArea:
    cfg = SimpleNamespace(**config.DEFAULT_SETTINGS)
    cfg.SNAP_ENABLED = False
    canvas = canvas_area.CanvasArea(cfg)
    canvas.zoom = 1.0
    canvas.offset_x = 0.0
    canvas.offset_y = 0.0
    canvas.tool_mode = "pointer"
    return canvas


def _make_gesture(
    *,
    shift: bool = False,
    time_ms: int = 100,
) -> SimpleNamespace:
    state = Gdk.ModifierType.SHIFT_MASK if shift else 0
    event = SimpleNamespace(
        get_modifier_state=lambda: state,
        get_time=lambda: time_ms,
        state=state,
    )
    return SimpleNamespace(
        get_current_event=lambda: event,
        set_state=lambda _s: None,
    )


def _render_door_diff_pixels(door_type: str, orientation: str) -> int:
    canvas = _make_canvas()
    wall = Wall((20.0, 60.0), (140.0, 60.0), 4.5, 96.0, identifier="w1")
    door = Door(width=48.0, height=80.0, door_type=door_type, swing="left", orientation=orientation)

    def _paint(with_door: bool) -> bytes:
        surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, 320, 240)
        cr = cairo.Context(surf)
        cr.set_source_rgb(1.0, 1.0, 1.0)
        cr.paint()
        cr.scale(2.0, 2.0)
        items = [(wall, door, 0.5)] if with_door else []
        door_window_renderer.draw_doors(canvas, cr, 2.0, items=items)
        return bytes(surf.get_data())

    # Compare against "frame" opening (which draws only the cutout, no leaves).
    frame_door = Door(width=48.0, height=80.0, door_type="frame", swing="left", orientation=orientation)
    surf_frame = cairo.ImageSurface(cairo.FORMAT_ARGB32, 320, 240)
    cr_f = cairo.Context(surf_frame)
    cr_f.set_source_rgb(1.0, 1.0, 1.0)
    cr_f.paint()
    cr_f.scale(2.0, 2.0)
    door_window_renderer.draw_doors(canvas, cr_f, 2.0, items=[(wall, frame_door, 0.5)])
    frame_bytes = bytes(surf_frame.get_data())

    leaf_bytes = _paint(True)
    return sum(
        1 for idx in range(0, len(frame_bytes), 4) if frame_bytes[idx:idx + 4] != leaf_bytes[idx:idx + 4]
    )


def test_double_bifold_door_leaves_render_and_sizes_json_matches() -> None:
    sizes_path = REPO_ROOT / "src" / "EstiSketch" / "Resources" / "window_door_sizes.json"
    data = json.loads(sizes_path.read_text(encoding="utf-8"))
    assert "double bi-fold" in data["door_types"]
    assert "double_bi-fold" not in data["door_types"]
    assert "frame" in data["door_types"]

    for dtype in ("double bi-fold", "double_bi-fold"):
        for orient in ("inswing", "outswing"):
            assert _render_door_diff_pixels(dtype, orient) > 80


def test_new_stair_defaults_opening_railing_and_add_level_autolinks() -> None:
    _require_gtk_display()
    canvas = _make_canvas()
    lvl0_id = canvas.levels[0].id
    canvas._start_adding_stair(100.0, 100.0)
    assert canvas.temp_object is not None
    assert canvas.temp_object.has_opening_railing is True
    canvas.finish_adding_stair()
    assert len(canvas.stairs) == 1
    stair = canvas.stairs[0]
    assert stair.start_level_id == lvl0_id
    assert stair.end_level_id == ""

    room0 = Room([(0.0, 0.0), (300.0, 0.0), (300.0, 300.0), (0.0, 300.0)], layer_id=canvas.active_layer_id)
    canvas.rooms.append(room0)

    lvl1_id = canvas.add_level("Second Floor")
    assert stair.end_level_id == lvl1_id
    layer1 = canvas.add_layer("Second Floor Walls", level_id=lvl1_id)
    assert layer1 is not None
    room1 = Room([(0.0, 0.0), (300.0, 0.0), (300.0, 300.0), (0.0, 300.0)], layer_id=layer1)
    canvas.rooms.append(room1)

    dock = PropertiesDock(canvas, canvas.config)
    dock.refresh_tabs([{"type": "stair", "object": stair}])
    stair_page = dock.stair_page
    assert stair_page.check_opening_rail.get_active() is True
    stair_page.spin_rail_height.set_value(42.0)
    assert math.isclose(stair.rail_height, 42.0, abs_tol=1e-4)
    assert len(room1.holes) > 0


def test_floor_patterns_low_zoom_stipple_and_all_3d_materials() -> None:
    pts = [(0.0, 0.0), (144.0, 0.0), (144.0, 120.0), (0.0, 120.0)]
    for pid in ("carpet_stipple", "concrete_stipple"):
        surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, 200, 160)
        cr = cairo.Context(surf)
        cr.set_source_rgb(0.9, 0.9, 0.9)
        cr.paint()
        before = bytes(surf.get_data())
        cr.scale(0.5, 0.5)
        cr.rectangle(0.0, 0.0, 144.0, 120.0)
        cr.clip()
        draw_floor_pattern(cr, pts, pid, 0.0, 1.0, zoom_transform=0.5, opacity=1.0)
        after = bytes(surf.get_data())
        changed = sum(1 for i in range(0, len(before), 4) if before[i:i + 4] != after[i:i + 4])
        assert changed > 100

    canvas = _make_canvas()
    for idx, (pid, _label) in enumerate(FLOOR_PATTERNS):
        rm = Room(
            [(idx * 150.0, 0.0), (idx * 150.0 + 120.0, 0.0), (idx * 150.0 + 120.0, 120.0), (idx * 150.0, 120.0)],
            layer_id=canvas.active_layer_id,
        )
        rm.name = f"Room {pid}"
        rm.floor_pattern = pid
        canvas.rooms.append(rm)
    ir = build_scene_ir_from_canvas(canvas)
    assert len(ir.rooms) == len(FLOOR_PATTERNS)
    if native_3d.is_native_3d_available():
        stats = native_3d.scene_mesh_stats(ir.to_json())
        assert stats["triangle_count"] > 0
        if hasattr(native_3d, "create_native_session"):
            session = native_3d.create_native_session()
            session.load_scene(SceneIR(
                levels=ir.levels,
                rooms=ir.rooms,
            ).to_json())


def test_selected_room_handle_prioritized_over_surrounding_wall() -> None:
    canvas = _make_canvas()
    lid = canvas.active_layer_id
    w_top = Wall((100.0, 100.0), (300.0, 100.0), 4.5, 96.0, identifier="w_top", layer_id=lid)
    w_left = Wall((100.0, 300.0), (100.0, 100.0), 4.5, 96.0, identifier="w_left", layer_id=lid)
    canvas.wall_sets = [[w_top, w_left]]

    # Room corner sits directly on top of the wall corner (100, 100).
    room = Room([(100.0, 100.0), (300.0, 100.0), (300.0, 300.0), (100.0, 300.0)], layer_id=lid)
    canvas.rooms = [room]
    canvas.selected_items = [{"type": "room", "object": room}]

    dev_x, dev_y = canvas.model_to_device(100.0, 100.0, 2.0)
    g1 = _make_gesture(time_ms=200)
    canvas.on_click_pressed(g1, 1, dev_x, dev_y)
    canvas.on_drag_begin(g1, dev_x, dev_y)
    canvas.on_drag_update(g1, 30.0, 20.0)
    canvas.on_drag_end(g1, 30.0, 20.0)

    assert len(canvas.selected_items) == 1
    assert canvas.selected_items[0]["type"] == "vertex"
    assert room.points[0] == pytest.approx((115.0, 110.0))
    # Surrounding walls must NOT move.
    assert w_top.start == (100.0, 100.0)
    assert w_left.end == (100.0, 100.0)


def test_kitchen_layout_dialog_updates_live_preview_immediately() -> None:
    _require_gtk_display()
    canvas = _make_canvas()
    parent = Gtk.Window()
    dlg = KitchenLayoutDialog(parent, canvas)

    assert canvas.tool_mode == "add_kitchen_layout"
    assert canvas.pending_layout_config is not None
    assert canvas.pending_layout_config["layout_type"] == "l_shaped"
    assert len(canvas.layout_ghost_fixtures) > 0

    dlg.preset_combo.set_active_id("u_shaped")
    assert canvas.pending_layout_config["layout_type"] == "u_shaped"
    u_count = len(canvas.layout_ghost_fixtures)
    assert u_count > 0

    dlg.preset_combo.set_active_id("vanity_single")
    assert canvas.pending_layout_config["layout_type"] == "vanity_single"
    assert len(canvas.layout_ghost_fixtures) < u_count

    dlg.close()
    parent.destroy()


def test_click_then_immediate_drag_moves_object_instead_of_box_selecting() -> None:
    canvas = _make_canvas()
    fix = Fixture(symbol_type="sofa_3seat", x=200.0, y=200.0, layer_id=canvas.active_layer_id)
    canvas.fixtures = [fix]

    dev_x, dev_y = canvas.model_to_device(200.0, 200.0, 2.0)

    # Case 1: drag-begin fires BEFORE click-pressed on an initially unselected object.
    g1 = _make_gesture(time_ms=300)
    canvas.on_drag_begin(g1, dev_x, dev_y)
    canvas.on_click_pressed(g1, 1, dev_x, dev_y)
    assert canvas.box_selecting is False
    assert canvas.dragging_fixture is fix
    canvas.on_drag_update(g1, 40.0, 20.0)
    canvas.on_drag_end(g1, 40.0, 20.0)
    canvas.on_click(g1, 1, dev_x + 40.0, dev_y + 20.0)
    assert fix.x == pytest.approx(220.0)
    assert fix.y == pytest.approx(210.0)

    # Case 2: quick double-click-drag (click, then immediately click+drag) moves object.
    dev2_x, dev2_y = canvas.model_to_device(220.0, 210.0, 2.0)
    g2 = _make_gesture(time_ms=320)
    canvas.on_click_pressed(g2, 1, dev2_x, dev2_y)
    canvas.on_drag_begin(g2, dev2_x, dev2_y)
    canvas.on_drag_end(g2, 0.0, 0.0)
    canvas.on_click(g2, 1, dev2_x, dev2_y)

    g3 = _make_gesture(time_ms=360)
    canvas.on_drag_begin(g3, dev2_x, dev2_y)
    canvas.on_click_pressed(g3, 2, dev2_x, dev2_y)
    assert canvas.box_selecting is False
    assert canvas.dragging_fixture is fix
    canvas.on_drag_update(g3, -20.0, 30.0)
    canvas.on_drag_end(g3, -20.0, 30.0)
    assert fix.x == pytest.approx(210.0)
    assert fix.y == pytest.approx(225.0)


def test_stacked_selectable_items_and_labels_for_right_click_menu() -> None:
    canvas = _make_canvas()
    lid = canvas.active_layer_id
    room = Room(
        [(0.0, 0.0), (240.0, 0.0), (240.0, 240.0), (0.0, 240.0)],
        layer_id=lid,
    )
    room.name = "Living Room"
    wall = Wall((0.0, 120.0), (240.0, 120.0), 4.5, 96.0, identifier="w_mid", layer_id=lid)
    door = Door(width=36.0, height=80.0, door_type="single", swing="left", orientation="inswing")
    fix = Fixture(symbol_type="coffee_table", x=120.0, y=120.0, layer_id=lid)
    canvas.rooms = [room]
    canvas.wall_sets = [[wall]]
    canvas.doors = [(wall, door, 0.5)]
    canvas.fixtures = [fix]

    dev_x, dev_y = canvas.model_to_device(120.0, 120.0, 2.0)
    stacked = canvas.get_selectable_items_at_point(dev_x, dev_y, include_vertices=True)
    types = [it["type"] for it in stacked]
    assert "door" in types
    assert "fixture" in types
    assert "wall" in types
    assert "room" in types

    labels = [canvas._format_selectable_item_label(it) for it in stacked]
    assert any("Door" in lbl for lbl in labels)
    assert any("Living Room" in lbl for lbl in labels)


def test_viewport_3d_ctrl_s_propagates_to_main_window() -> None:
    _require_gtk_display()
    canvas = _make_canvas()
    viewport = Viewport3DWidget(canvas)
    mock_session = MagicMock()
    viewport._session = mock_session  # noqa: SLF001

    # Ctrl+S must NOT trigger walkthrough movement and must return False to propagate.
    handled = viewport._on_key_pressed(  # noqa: SLF001
        None, Gdk.KEY_s, 0, Gdk.ModifierType.CONTROL_MASK
    )
    assert handled is False
    mock_session.walk_move.assert_not_called()

    # Plain S without Ctrl should move camera backward and return True.
    handled_plain = viewport._on_key_pressed(None, Gdk.KEY_s, 0, Gdk.ModifierType(0))  # noqa: SLF001
    assert handled_plain is True
    mock_session.walk_move.assert_called_once()
