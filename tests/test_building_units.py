"""Headless tests for Light Multi-Family (1-4 unit) mode across core, UI, 2D/3D, and plugins."""

from __future__ import annotations

import math
from pathlib import Path
from types import SimpleNamespace

import cairo
import numpy as np
import pytest

from EstiSketch import config
from EstiSketch.Canvas.canvas_area import CanvasArea
from EstiSketch.Canvas.project_reset import reset_canvas_content
from EstiSketch.Canvas.wall_room_renderer import draw_rooms, draw_walls
from EstiSketch.Dialogs.building_units_dialog import BuildingUnitsPanel
from EstiSketch.Dialogs.properties_dock import PropertiesDock
from EstiSketch.Dialogs.summary_panel import BasicSummaryPanel
from EstiSketch.components import (
    Beam,
    Column,
    Door,
    Fixture,
    FloorOpening,
    Room,
    Stair,
    Wall,
    Window,
)
from EstiSketch.models.building_units import (
    MAX_BUILDING_UNITS,
    add_building_unit,
    assign_unit,
    compute_multi_unit_takeoff,
    compute_unit_summaries,
    duplicate_unit_mirrored,
    remove_building_unit,
    sync_linked_units,
    unit_id_of,
)
from EstiSketch.plugins.api import PluginContext
from EstiSketch.project_io import open_project, save_project
from EstiSketch.scene_ir import build_scene_ir_from_canvas, build_scene_ir_from_xml


def _canvas() -> CanvasArea:
    return CanvasArea(SimpleNamespace(**config.DEFAULT_SETTINGS))


def _room(x0: float, y0: float = 0.0, w: float = 120.0, h: float = 120.0) -> Room:
    return Room([(x0, y0), (x0 + w, y0), (x0 + w, y0 + h), (x0, y0 + h)])


def test_add_assign_remove_and_limit() -> None:
    units: list = []
    a = add_building_unit(units)
    b = add_building_unit(units, "Upstairs")
    assert (a.name, b.name) == ("Unit A", "Upstairs")
    assert a.id != b.id
    b.linked_source_id = a.id
    b.linked = True

    room = _room(0)
    assert unit_id_of(room) == ""
    assert assign_unit([room], a.id, units) == 1
    assert unit_id_of(room) == a.id
    with pytest.raises(ValueError):
        assign_unit([room], "nope", units)

    remove_building_unit(units, a.id, [room])
    assert unit_id_of(room) == ""
    assert [u.id for u in units] == [b.id]
    assert b.linked_source_id == ""
    assert b.linked is False

    for _ in range(MAX_BUILDING_UNITS - 1):
        add_building_unit(units)
    with pytest.raises(ValueError):
        add_building_unit(units)


def test_unit_summaries_and_opening_tuple_resolution() -> None:
    canvas = _canvas()
    units = canvas.building_units
    a, b = add_building_unit(units), add_building_unit(units)
    r1, r2, r3 = _room(0), _room(200), _room(400)
    canvas.rooms.extend([r1, r2, r3])
    w1 = Wall((0, 0), (120, 0), 4.5, 96)
    w2 = Wall((200, 0), (440, 0), 4.5, 96)
    canvas.wall_sets = [[w1], [w2]]
    d_inherited = Door("single", 36, 80, "left", "inswing")
    d_explicit = Door("single", 36, 80, "right", "inswing")
    w_inherited = Window(36, 48, "double_hung")
    canvas.doors.extend([(w1, d_inherited, 0.5), (w1, d_explicit, 0.8)])
    canvas.windows.append((w2, w_inherited, 0.5))

    assign_unit([r1, w1], a.id, units)
    assign_unit([d_explicit, r2, w2], b.id, units)

    summaries = {s.unit_id: s for s in compute_unit_summaries(canvas, units)}
    assert summaries[a.id].room_count == 1
    assert summaries[a.id].floor_area_sqft == pytest.approx(100.0)
    assert summaries[a.id].wall_length_ft == pytest.approx(10.0)
    assert summaries[a.id].door_count == 1
    assert summaries[b.id].wall_length_ft == pytest.approx(20.0)
    assert summaries[b.id].door_count == 1
    assert summaries[b.id].window_count == 1
    assert summaries[""].room_count == 1


def test_duplicate_unit_mirrored_x_and_y_and_linked_sync() -> None:
    canvas = _canvas()
    a = add_building_unit(canvas.building_units, "Unit A")

    straight = Wall((0.0, 0.0), (120.0, 0.0), 4.5, 96.0)
    straight.left_finish = "Tile"
    straight.right_finish = "Drywall"
    straight.left_color = (1.0, 0.0, 0.0)
    straight.right_color = (0.0, 0.0, 1.0)
    straight.left_baseboard = True
    straight.right_baseboard = False
    straight.footer_left_offset = 8.0
    straight.footer_right_offset = 4.0

    curved = Wall(
        (0.0, 0.0),
        (0.0, 120.0),
        4.5,
        96.0,
        is_curved=True,
        arc_center=(60.0, 60.0),
        arc_radius=84.85,
    )
    canvas.wall_sets = [[straight, curved]]

    door = Door("single", 36.0, 80.0, "left", "inswing")
    win = Window(36.0, 48.0, "double_hung")
    canvas.doors.append((straight, door, 0.4))
    canvas.windows.append((straight, win, 0.7))

    room = _room(0.0, 0.0, 120.0, 120.0)
    canvas.rooms.append(room)

    fo = FloorOpening([(10.0, 10.0), (50.0, 10.0), (50.0, 50.0), (10.0, 50.0)])
    canvas.floor_openings.append(fo)

    fx = Fixture(symbol_type="refrigerator", x=30.0, y=40.0, rotation=30.0, door_swing="left")
    col = Column(x=20.0, y=30.0, rotation=25.0)
    beam = Beam(start=(10.0, 60.0), end=(110.0, 60.0))
    stair = Stair(
        start_point=(40.0, 80.0),
        direction_angle=0.5,
        has_left_rail=True,
        has_right_rail=False,
        turn_direction="left",
    )
    canvas.fixtures.append(fx)
    canvas.columns.append(col)
    canvas.beams.append(beam)
    canvas.stairs.append(stair)

    assign_unit([straight, curved, room, fo, fx, col, beam, stair], a.id, canvas.building_units)

    # Mirror horizontally across X=120
    b, cloned_x = duplicate_unit_mirrored(canvas, a.id, axis="x", coord=120.0, name="Unit B")
    assert cloned_x == 10
    assert b.linked is True
    assert b.linked_source_id == a.id
    assert b.mirror_axis == "x"
    assert b.mirror_coord == 120.0

    mir_walls = [w for ws in canvas.wall_sets for w in ws if unit_id_of(w) == b.id]
    assert len(mir_walls) == 2
    mir_straight = mir_walls[0]
    assert mir_straight.start == pytest.approx((240.0, 0.0))
    assert mir_straight.end == pytest.approx((120.0, 0.0))
    assert mir_straight.left_finish == "Drywall"
    assert mir_straight.right_finish == "Tile"
    assert mir_straight.left_color == (0.0, 0.0, 1.0)
    assert mir_straight.right_color == (1.0, 0.0, 0.0)
    assert mir_straight.left_baseboard is False
    assert mir_straight.right_baseboard is True
    assert mir_straight.footer_left_offset == 4.0
    assert mir_straight.footer_right_offset == 8.0
    assert mir_walls[1].arc_center == pytest.approx((180.0, 60.0))

    mir_doors = [d for d in canvas.doors if unit_id_of(d[1]) == b.id]
    assert len(mir_doors) == 1
    assert mir_doors[0][0] is mir_straight
    assert mir_doors[0][1].swing == "right"
    assert mir_doors[0][2] == pytest.approx(0.4)

    mir_wins = [w for w in canvas.windows if unit_id_of(w[1]) == b.id]
    assert len(mir_wins) == 1
    assert mir_wins[0][0] is mir_straight

    mir_rooms = [r for r in canvas.rooms if unit_id_of(r) == b.id]
    assert len(mir_rooms) == 1
    # Reversed reflected winding keeps original signed area sign
    assert mir_rooms[0].points == [
        pytest.approx((240.0, 120.0)),
        pytest.approx((120.0, 120.0)),
        pytest.approx((120.0, 0.0)),
        pytest.approx((240.0, 0.0)),
    ]

    mir_fx = [f for f in canvas.fixtures if unit_id_of(f) == b.id][0]
    assert (mir_fx.x, mir_fx.y) == pytest.approx((210.0, 40.0))
    assert mir_fx.rotation == pytest.approx(150.0)
    assert mir_fx.door_swing == "right"

    mir_col = [c for c in canvas.columns if unit_id_of(c) == b.id][0]
    assert (mir_col.x, mir_col.y) == pytest.approx((220.0, 30.0))
    assert mir_col.rotation == pytest.approx(155.0)

    mir_beam = [bm for bm in canvas.beams if unit_id_of(bm) == b.id][0]
    assert mir_beam.start == pytest.approx((230.0, 60.0))
    assert mir_beam.end == pytest.approx((130.0, 60.0))

    mir_stair = [s for s in canvas.stairs if unit_id_of(s) == b.id][0]
    assert mir_stair.start_point == pytest.approx((200.0, 80.0))
    assert mir_stair.direction_angle == pytest.approx((math.pi - 0.5) % (2.0 * math.pi))
    assert mir_stair.has_left_rail is False
    assert mir_stair.has_right_rail is True
    assert mir_stair.turn_direction == "right"

    # Mirror vertically across Y=120 too
    c_unit, _ = duplicate_unit_mirrored(canvas, a.id, axis="y", coord=120.0, linked=False)
    mir_c_fx = [f for f in canvas.fixtures if unit_id_of(f) == c_unit.id][0]
    assert (mir_c_fx.x, mir_c_fx.y) == pytest.approx((30.0, 200.0))
    assert mir_c_fx.rotation == pytest.approx(330.0)

    # Edit source wall & sync linked Unit B (preserving Unit B id/name/color)
    b_orig_color = b.color
    straight.end = (120.0, 24.0)
    synced = sync_linked_units(canvas, source_unit_id=a.id)
    assert synced == 10
    assert b.name == "Unit B"
    assert b.color == b_orig_color
    mir_walls_after = [w for ws in canvas.wall_sets for w in ws if unit_id_of(w) == b.id]
    assert mir_walls_after[0].end == pytest.approx((120.0, 24.0))


def test_multi_unit_takeoff_and_report() -> None:
    canvas = _canvas()
    a = add_building_unit(canvas.building_units, "West")

    w_ext = Wall((0.0, 0.0), (120.0, 0.0), 5.5, 96.0, exterior_wall=True)
    w_ext.stud_spacing = 16
    w_party = Wall((120.0, 0.0), (120.0, 120.0), 5.5, 96.0, exterior_wall=False)
    w_sym = Wall((0.0, 120.0), (120.0, 120.0), 5.5, 96.0)
    w_sym.symbolic = True
    canvas.wall_sets = [[w_ext, w_party, w_sym]]
    canvas.rooms.append(_room(0.0, 0.0, 120.0, 120.0))
    canvas.beams.append(Beam(start=(0.0, 0.0), end=(120.0, 0.0)))

    assign_unit([w_ext, canvas.rooms[0], canvas.beams[0]], a.id, canvas.building_units)
    duplicate_unit_mirrored(canvas, a.id, axis="x", coord=120.0, name="East")
    b_units = [u for u in canvas.building_units if u.name == "East"]
    assert len(b_units) == 1

    takeoff = compute_multi_unit_takeoff(canvas)
    by_id = {item.unit_id: item for item in takeoff.units}
    # Unit A: 10 ft exterior wall -> studs ceil(120/16)+3 = 11, plates 30 LF, drywall 80 sq ft
    assert by_id[a.id].total_wall_lf == pytest.approx(10.0)
    assert by_id[a.id].estimated_studs == 11
    assert by_id[a.id].plate_lf == pytest.approx(30.0)
    assert by_id[a.id].drywall_sqft == pytest.approx(80.0)
    assert by_id[a.id].beam_lf == pytest.approx(10.0)
    # Shared party wall (interior, 10 ft): drywall 160 sq ft
    assert by_id[""].interior_wall_lf == pytest.approx(10.0)
    assert by_id[""].drywall_sqft == pytest.approx(160.0)
    # Combined totals
    assert takeoff.total_wall_lf == pytest.approx(30.0)
    assert takeoff.total_net_floor_area_sqft == pytest.approx(200.0)
    report = takeoff.format_text_report()
    assert "Multi-Unit Takeoff Summary" in report
    assert "Combined Total" in report


def test_unit_persistence_undo_and_reset(tmp_path: Path) -> None:
    canvas = _canvas()
    a = add_building_unit(canvas.building_units, "Left Half")
    room = _room(0)
    wall = Wall((0, 0), (120, 0), 4.5, 96)
    canvas.rooms.append(room)
    canvas.wall_sets = [[wall]]
    assign_unit([room, wall], a.id, canvas.building_units)
    b, _ = duplicate_unit_mirrored(canvas, a.id, axis="x", coord=120.0, name="Right Half")
    canvas.show_unit_overlay = True

    path = tmp_path / "duplex.xml"
    save_project(canvas, 800, 600, str(path))

    loaded = _canvas()
    open_project(loaded, str(path))
    assert [(u.id, u.name) for u in loaded.building_units] == [
        (a.id, "Left Half"),
        (b.id, "Right Half"),
    ]
    assert loaded.building_units[1].linked is True
    assert loaded.building_units[1].linked_source_id == a.id
    assert loaded.building_units[1].mirror_axis == "x"
    assert loaded.building_units[1].mirror_coord == pytest.approx(120.0)
    assert loaded.show_unit_overlay is True
    assert unit_id_of(loaded.rooms[0]) == a.id
    assert unit_id_of(loaded.rooms[1]) == b.id

    # Undo/redo preserves building_units
    loaded.save_state()
    add_building_unit(loaded.building_units, "Unit C")
    loaded.save_state()
    assert len(loaded.building_units) == 3
    loaded.undo()
    assert len(loaded.building_units) == 2
    loaded.redo()
    assert len(loaded.building_units) == 3

    # Reset clears building_units and overlay
    reset_canvas_content(loaded)
    assert loaded.building_units == []
    assert loaded.show_unit_overlay is False

    # Legacy file compatibility
    plain = _canvas()
    plain.rooms.append(_room(0))
    legacy = tmp_path / "single.xml"
    save_project(plain, 800, 600, str(legacy))
    assert "BuildingUnits" not in legacy.read_text(encoding="utf-8")
    reloaded = _canvas()
    reloaded.building_units.append(a)
    reloaded.show_unit_overlay = True
    open_project(reloaded, str(legacy))
    assert reloaded.building_units == []
    assert reloaded.show_unit_overlay is False


def test_2d_cairo_unit_overlay_and_printing() -> None:
    canvas = _canvas()
    a = add_building_unit(canvas.building_units, "Unit A")
    a.color = (0.0, 0.4, 1.0)
    room = _room(10.0, 10.0, 80.0, 80.0)
    wall = Wall((10.0, 10.0), (90.0, 10.0), 6.0, 96.0)
    canvas.rooms.append(room)
    canvas.wall_sets = [[wall]]
    assign_unit([room, wall], a.id, canvas.building_units)

    def _render(overlay: bool, printing: bool) -> np.ndarray:
        canvas.show_unit_overlay = overlay
        surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, 120, 120)
        cr = cairo.Context(surf)
        cr.set_source_rgb(1.0, 1.0, 1.0)
        cr.paint()
        draw_rooms(canvas, cr, 1.0, printing=printing)
        draw_walls(canvas, cr, printing=printing)
        buf = np.frombuffer(surf.get_data(), dtype=np.uint8).reshape((120, 120, 4)).copy()
        return buf

    img_off = _render(overlay=False, printing=False)
    img_on = _render(overlay=True, printing=False)
    img_print = _render(overlay=True, printing=True)

    assert not np.array_equal(img_off, img_on)
    assert np.array_equal(img_off, img_print)


def test_3d_scene_ir_unit_overlay(tmp_path: Path) -> None:
    canvas = _canvas()
    a = add_building_unit(canvas.building_units, "Unit A")
    a.color = (0.0, 0.5, 1.0)
    wall = Wall((0.0, 0.0), (120.0, 0.0), 5.5, 96.0)
    canvas.wall_sets = [[wall]]
    assign_unit([wall], a.id, canvas.building_units)

    canvas.show_unit_overlay = False
    ir_off = build_scene_ir_from_canvas(canvas)
    assert ir_off.walls[0].segments[0].left_color is None

    canvas.show_unit_overlay = True
    ir_on = build_scene_ir_from_canvas(canvas)
    lc = ir_on.walls[0].segments[0].left_color
    assert lc is not None
    assert lc[2] > lc[0]  # Blue tint applied

    xml_path = tmp_path / "overlay.xml"
    save_project(canvas, 800, 600, str(xml_path))
    ir_xml = build_scene_ir_from_xml(str(xml_path))
    assert ir_xml.walls[0].segments[0].left_color == pytest.approx(lc, abs=1e-2)


def test_plugin_context_multi_family_api() -> None:
    ctx_empty = PluginContext(canvas=None)
    assert ctx_empty.get_building_units() == []
    assert ctx_empty.get_unit_summaries() == []
    assert ctx_empty.get_multi_unit_takeoff().units == ()
    with pytest.raises(RuntimeError):
        ctx_empty.add_building_unit("Unit A")

    canvas = _canvas()
    ctx = PluginContext(canvas=canvas)
    a = ctx.add_building_unit("North")
    room = _room(0.0, 0.0, 120.0, 120.0)
    wall = Wall((0.0, 0.0), (120.0, 0.0), 4.5, 96.0)
    canvas.rooms.append(room)
    canvas.wall_sets = [[wall]]
    assert ctx.assign_unit_to_objects([room, wall], a.id) == 2
    b, count = ctx.duplicate_unit_mirrored(a.id, axis="x", coord=120.0, name="South")
    assert count == 2
    assert len(ctx.get_building_units()) == 2
    assert len(ctx.get_unit_summaries()) == 2
    assert ctx.get_multi_unit_takeoff().total_wall_lf == pytest.approx(20.0)
    ctx.set_unit_overlay_visible(True)
    assert canvas.show_unit_overlay is True
    assert ctx.sync_linked_units(a.id) == 2
    assert b.id in [u.id for u in ctx.get_building_units()]


def test_ui_dock_summary_and_units_panel_smoke() -> None:
    canvas = _canvas()
    a = add_building_unit(canvas.building_units, "Unit 1")
    room = _room(0.0, 0.0, 120.0, 120.0)
    wall = Wall((0.0, 0.0), (120.0, 0.0), 4.5, 96.0)
    canvas.rooms.append(room)
    canvas.wall_sets = [[wall]]
    assign_unit([room], a.id, canvas.building_units)

    dock = PropertiesDock(canvas, canvas.config)
    canvas.selected_items = [{"type": "room", "object": room}]
    dock.refresh_tabs(canvas.selected_items)
    assert dock.unit_assign_bar.get_visible() is True
    assert dock.unit_assign_combo.get_active_id() == a.id

    summary = BasicSummaryPanel(canvas, compact=True)
    assert summary._units_list.get_visible() is True

    units_panel = BuildingUnitsPanel(canvas)
    assert units_panel._units_list.get_first_child() is not None
