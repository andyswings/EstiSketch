"""Regression tests for pointer click / Shift-click wall selection without wall jumping."""

from __future__ import annotations

from types import SimpleNamespace

import gi

gi.require_version("Gdk", "4.0")
gi.require_version("Gtk", "4.0")
from gi.repository import Gdk  # noqa: E402
import pytest  # noqa: E402

from EstiSketch import bug_report, config  # noqa: E402
from EstiSketch.Canvas.canvas_area import CanvasArea  # noqa: E402
from EstiSketch.components import Room, Wall  # noqa: E402


def _make_fake_gesture(*, shift: bool = False) -> SimpleNamespace:
    state = Gdk.ModifierType.SHIFT_MASK if shift else 0
    event = SimpleNamespace(
        get_modifier_state=lambda: state,
        state=state,
    )
    return SimpleNamespace(
        get_current_event=lambda: event,
        set_state=lambda _s: None,
    )


def _simulate_pointer_interaction(
    canvas: CanvasArea,
    model_pt: tuple[float, float],
    *,
    shift: bool = False,
    offset_px: tuple[float, float] = (0.0, 0.0),
) -> None:
    ppi = float(getattr(canvas.config, "PIXELS_PER_INCH", 2.0))
    dev_x, dev_y = canvas.model_to_device(model_pt[0], model_pt[1], ppi)
    ox, oy = offset_px
    gesture = _make_fake_gesture(shift=shift)
    canvas.on_click_pressed(gesture, 1, dev_x, dev_y)
    canvas.on_drag_begin(gesture, dev_x, dev_y)
    if ox != 0.0 or oy != 0.0:
        canvas.on_drag_update(gesture, ox, oy)
    canvas.on_drag_end(gesture, ox, oy)
    canvas.on_click(gesture, 1, dev_x + ox, dev_y + oy)


def _make_room_box_canvas() -> CanvasArea:
    cfg = SimpleNamespace(**config.DEFAULT_SETTINGS)
    cfg.SNAP_ENABLED = True
    canvas = CanvasArea(cfg)
    canvas.zoom = 1.0
    canvas.offset_x = 80.0
    canvas.offset_y = 80.0
    canvas.tool_mode = "pointer"

    lid = canvas.active_layer_id
    w_top = Wall((192.0, 61.25), (580.0, 61.25), 4.5, 96.0, identifier="w_top", layer_id=lid)
    w_right = Wall((580.0, 61.25), (580.0, 345.0), 4.5, 96.0, identifier="w_right", layer_id=lid)
    w_bot = Wall((580.0, 345.0), (192.0, 345.0), 4.5, 96.0, identifier="w_bot", layer_id=lid)
    w_left = Wall((192.0, 345.0), (192.0, 61.25), 4.5, 96.0, identifier="w_left", layer_id=lid)
    canvas.wall_sets = [[w_top, w_right, w_bot, w_left]]

    # Enclosed room vertices sit half a wall width inside the wall centerlines.
    room = Room(
        points=[(194.25, 63.5), (577.75, 63.5), (577.75, 342.75), (194.25, 342.75)],
        layer_id=lid,
    )
    canvas.rooms = [room]
    return canvas


def _snapshot_wall_coords(
    canvas: CanvasArea,
) -> list[tuple[tuple[float, float], tuple[float, float]]]:
    return [(tuple(w.start), tuple(w.end)) for w in canvas.wall_sets[0]]


def test_click_and_shift_click_on_walls_around_room_do_not_jump() -> None:
    canvas = _make_room_box_canvas()
    expected = _snapshot_wall_coords(canvas)
    initial_undo_depth = len(canvas.undo_stack)

    # 1. Click leftmost wall with sub-threshold jitter (0.5 px and 3.0 px).
    _simulate_pointer_interaction(canvas, (192.0, 200.0), shift=False, offset_px=(0.5, 0.5))
    _simulate_pointer_interaction(canvas, (192.0, 200.0), shift=False, offset_px=(2.5, 1.5))
    assert len(canvas.selected_items) == 1
    assert canvas.selected_items[0]["object"].identifier == "w_left"
    assert _snapshot_wall_coords(canvas) == expected
    assert len(canvas.undo_stack) == initial_undo_depth

    # 2. Shift-click uppermost wall with small jitter AND larger drift while Shift is held.
    _simulate_pointer_interaction(canvas, (380.0, 61.25), shift=True, offset_px=(0.5, 0.5))
    assert [it["object"].identifier for it in canvas.selected_items] == ["w_left", "w_top"]
    assert _snapshot_wall_coords(canvas) == expected
    assert len(canvas.undo_stack) == initial_undo_depth

    # Shift-click third wall even with 15 px drift while Shift held -> selection toggles, no jump.
    _simulate_pointer_interaction(canvas, (580.0, 200.0), shift=True, offset_px=(10.0, 10.0))
    assert [it["object"].identifier for it in canvas.selected_items] == [
        "w_left",
        "w_top",
        "w_right",
    ]
    assert _snapshot_wall_coords(canvas) == expected
    assert len(canvas.undo_stack) == initial_undo_depth


def test_shift_click_near_shared_corner_does_not_grab_handle() -> None:
    canvas = _make_room_box_canvas()
    expected = _snapshot_wall_coords(canvas)

    _simulate_pointer_interaction(canvas, (192.0, 200.0), shift=False)
    # Click 2 px away from the top-left corner along w_top while holding Shift.
    _simulate_pointer_interaction(canvas, (193.0, 61.25), shift=True, offset_px=(12.0, 12.0))

    assert canvas.editing_wall is None
    assert _snapshot_wall_coords(canvas) == expected


def test_shift_deselect_does_not_drag_remaining_wall() -> None:
    canvas = _make_room_box_canvas()
    w_top, _w_right, _w_bot, w_left = canvas.wall_sets[0]
    expected = _snapshot_wall_coords(canvas)

    canvas.selected_items = [
        {"type": "wall", "object": w_left},
        {"type": "wall", "object": w_top},
    ]
    _simulate_pointer_interaction(canvas, (380.0, 61.25), shift=True, offset_px=(10.0, 10.0))

    assert [it["object"] for it in canvas.selected_items] == [w_left]
    assert _snapshot_wall_coords(canvas) == expected


def test_intentional_wall_drag_above_threshold_moves_wall_and_saves_undo() -> None:
    canvas = _make_room_box_canvas()
    w_top, _w_right, _w_bot, w_left = canvas.wall_sets[0]
    orig_left_start = w_left.start
    orig_left_end = w_left.end
    canvas.save_state()
    undo_before = len(canvas.undo_stack)

    # First select w_left, then deliberately drag it -40 px horizontally (-20 inches).
    _simulate_pointer_interaction(canvas, (192.0, 200.0), shift=False, offset_px=(-40.0, 0.0))

    assert w_left.start[0] == pytest.approx(orig_left_start[0] - 20.0)
    assert w_left.end[0] == pytest.approx(orig_left_end[0] - 20.0)
    assert w_top.start[0] == pytest.approx(orig_left_end[0] - 20.0)
    assert len(canvas.undo_stack) == undo_before + 1


def test_bug_report_summarizes_dict_selection_items() -> None:
    canvas = _make_room_box_canvas()
    w_top, _w_right, _w_bot, w_left = canvas.wall_sets[0]
    canvas.selected_items = [
        {"type": "wall", "object": w_left},
        {"type": "wall", "object": w_top},
    ]

    diag = bug_report.collect_diagnostics(canvas, view_mode="2d")
    sel = diag["selection"]
    assert isinstance(sel, list) and len(sel) == 2
    assert sel[0]["type"] == "wall"
    assert sel[0]["identifier"] == "w_left"
    assert sel[0]["layer_id"] == canvas.active_layer_id
    assert sel[1]["type"] == "wall"
    assert sel[1]["identifier"] == "w_top"
