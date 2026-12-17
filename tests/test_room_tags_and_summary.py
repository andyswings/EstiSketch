"""Headless unit tests for on-canvas Room Tags, persistence, and Basic Summary Panel."""

from __future__ import annotations

from collections.abc import Iterator
import math
from pathlib import Path
from types import SimpleNamespace
import xml.etree.ElementTree as ET

import cairo
import numpy as np
import pytest

from EstiSketch import config
from EstiSketch.Canvas.canvas_area import CanvasArea
from EstiSketch.Canvas.wall_room_renderer import draw_room_tags
from EstiSketch.Dialogs.layers_panel import LayersPanel
from EstiSketch.Dialogs.length_input_dialog import LengthInputDialog
from EstiSketch.Dialogs.properties_dock import PropertiesDock
from EstiSketch.Dialogs.summary_panel import show_summary_dialog
from EstiSketch.Dialogs.wall_cleanup_dialog import WallCleanupDialog
from EstiSketch.components import (
    Beam,
    Door,
    FloorOpening,
    Layer,
    Level,
    Railing,
    Room,
    Wall,
    Window,
)
from EstiSketch.geometry.beams import format_beam_callout
from EstiSketch.geometry.railings import format_railing_callout
from EstiSketch.geometry.room_summary import (
    _point_in_polygon,
    compute_basic_project_summary,
    format_room_tag_lines,
    polygon_label_anchor,
    room_perimeter_feet,
    room_perimeter_inches,
)
from EstiSketch.measurement_utils import set_unit_system
from EstiSketch.models.building_units import (
    add_building_unit,
    assign_unit,
    compute_multi_unit_takeoff,
)
from EstiSketch.project_io import open_project, save_project


@pytest.fixture(autouse=True)
def _reset_units() -> Iterator[None]:
    set_unit_system("feet_inches")
    yield
    set_unit_system("feet_inches")


def _make_canvas() -> CanvasArea:
    return CanvasArea(SimpleNamespace(**config.DEFAULT_SETTINGS))


def test_room_perimeter_and_concave_hole_anchor() -> None:
    rect_room = Room([(0.0, 0.0), (120.0, 0.0), (120.0, 96.0), (0.0, 96.0)])
    assert math.isclose(room_perimeter_inches(rect_room), 432.0)
    assert math.isclose(room_perimeter_feet(rect_room), 36.0)

    # L-shaped concave room: centroid of bounding box lies outside the L-cutout,
    # so polygon_label_anchor must find a point strictly inside the L polygon.
    l_pts = [
        (0.0, 0.0),
        (240.0, 0.0),
        (240.0, 60.0),
        (60.0, 60.0),
        (60.0, 240.0),
        (0.0, 240.0),
    ]
    anchor = polygon_label_anchor(l_pts)
    assert _point_in_polygon(anchor, l_pts)

    # Rectangular room with a large central stair/atrium hole
    outer = [(0.0, 0.0), (240.0, 0.0), (240.0, 240.0), (0.0, 240.0)]
    center_hole = [(80.0, 80.0), (160.0, 80.0), (160.0, 160.0), (80.0, 160.0)]
    hole_anchor = polygon_label_anchor(outer, holes=[center_hole])
    assert _point_in_polygon(hole_anchor, outer)
    assert not _point_in_polygon(hole_anchor, center_hole)


def test_format_room_tag_lines_and_persistence(tmp_path: Path) -> None:
    canvas = _make_canvas()
    room = Room(
        [(0.0, 0.0), (120.0, 0.0), (120.0, 120.0), (0.0, 120.0)],
        identifier="room-tag-1",
        layer_id=canvas.active_layer_id,
    )
    room.name = "Kitchen"
    room.room_number = "102"
    room.show_tag = True
    room.show_area = True
    room.show_perimeter = True
    canvas.rooms.append(room)

    lines = format_room_tag_lines(
        room,
        show_name=True,
        show_number=True,
        show_area=True,
        show_perimeter=True,
    )
    assert lines == ["102 · Kitchen", "100.0 sq ft", "Perim: 40.0 ft"]

    # Round-trip save & load (.xml and .esk)
    for ext in (".xml", ".esk"):
        out_path = tmp_path / f"room_tags{ext}"
        save_project(canvas, 1024, 768, str(out_path))
        loaded = _make_canvas()
        open_project(loaded, str(out_path))
        assert len(loaded.rooms) == 1
        r2 = loaded.rooms[0]
        assert r2.room_number == "102"
        assert r2.show_tag is True
        assert r2.show_area is True
        assert r2.show_perimeter is True

    # Backwards compatibility when older XML lacks RoomNumber/ShowTag/ShowArea/ShowPerimeter
    legacy_xml = tmp_path / "legacy.xml"
    legacy_xml.write_text(
        ET.tostring(
            ET.fromstring(
                "<Project window_width='800' window_height='600'>"
                "<Levels><Level id='lv1' name='Level 1' elevation='0' height='96'/></Levels>"
                "<Layers><Layer id='lay1' name='L0' level_id='lv1'/></Layers>"
                "<Rooms><Room identifier='r1'><Points>"
                "<Point x='0' y='0'/><Point x='120' y='0'/>"
                "<Point x='120' y='120'/><Point x='0' y='120'/></Points>"
                "<Name>Den</Name><LayerId>lay1</LayerId></Room></Rooms>"
                "</Project>"
            ),
            encoding="unicode",
        ),
        encoding="utf-8",
    )
    legacy_canvas = _make_canvas()
    open_project(legacy_canvas, str(legacy_xml))
    assert len(legacy_canvas.rooms) == 1
    assert legacy_canvas.rooms[0].room_number == ""
    assert legacy_canvas.rooms[0].show_tag is True
    assert legacy_canvas.rooms[0].show_area is True
    assert legacy_canvas.rooms[0].show_perimeter is False


def test_compute_basic_project_summary_multi_level_and_holes() -> None:
    canvas = _make_canvas()
    lv1 = canvas.levels[0]
    lv2 = Level(id="level-2", name="Level 2", elevation=96.0)
    canvas.levels.append(lv2)
    lay1 = canvas.layers[0]
    lay2 = Layer(id="layer-2", name="Upper", level_id=lv2.id)
    canvas.layers.append(lay2)

    # Level 1: 20' x 10' room (200 sq ft, 60 ft perim) with a 4' x 5' opening (20 sq ft)
    rm1 = Room(
        [(0.0, 0.0), (240.0, 0.0), (240.0, 120.0), (0.0, 120.0)],
        identifier="r1",
        layer_id=lay1.id,
    )
    rm1.name = "Great Room"
    rm1.room_number = "101"
    canvas.rooms.append(rm1)
    canvas.floor_openings.append(
        FloorOpening(
            [(60.0, 30.0), (108.0, 30.0), (108.0, 90.0), (60.0, 90.0)],
            layer_id=lay1.id,
        )
    )

    # Level 1 walls: 20' exterior, 10' interior, plus symbolic wall (excluded)
    w_ext = Wall((0.0, 0.0), (240.0, 0.0), 5.5, 96.0, exterior_wall=True, layer_id=lay1.id)
    w_int = Wall((0.0, 0.0), (0.0, 120.0), 4.5, 96.0, exterior_wall=False, layer_id=lay1.id)
    w_sym = Wall((0.0, 120.0), (240.0, 120.0), 4.5, 96.0, layer_id=lay1.id)
    w_sym.symbolic = True
    canvas.wall_sets.append([w_ext, w_int, w_sym])
    canvas.doors.append((w_ext, Door("single", 36.0, 80.0, "left", "in"), 0.5))
    canvas.windows.append((w_ext, Window("sliding", 48.0, 36.0), 0.25))

    # Level 2: 10' x 10' room (100 sq ft, 40 ft perim) and curved 90-deg arc wall (r=120" -> 15.708 ft)
    rm2 = Room(
        [(0.0, 0.0), (120.0, 0.0), (120.0, 120.0), (0.0, 120.0)],
        identifier="r2",
        layer_id=lay2.id,
    )
    rm2.name = "Loft"
    canvas.rooms.append(rm2)
    w_arc = Wall(
        (120.0, 0.0),
        (0.0, 120.0),
        5.5,
        96.0,
        exterior_wall=True,
        layer_id=lay2.id,
        is_curved=True,
        arc_center=(0.0, 0.0),
        arc_radius=120.0,
    )
    canvas.wall_sets.append([w_arc])

    summary = compute_basic_project_summary(canvas)
    assert len(summary.rooms) == 2
    assert math.isclose(summary.total_room_gross_sqft, 300.0, abs_tol=1e-6)
    assert math.isclose(summary.total_room_net_sqft, 280.0, abs_tol=1e-6)
    assert math.isclose(summary.total_room_perimeter_ft, 100.0, abs_tol=1e-6)
    expected_arc_lf = (0.5 * math.pi * 120.0) / 12.0
    assert math.isclose(summary.exterior_wall_lf, 20.0 + expected_arc_lf, rel_tol=1e-5)
    assert math.isclose(summary.interior_wall_lf, 10.0, abs_tol=1e-6)
    assert summary.door_count == 1
    assert summary.window_count == 1

    lv1_summary = compute_basic_project_summary(canvas, level_id=lv1.id)
    assert len(lv1_summary.rooms) == 1
    assert math.isclose(lv1_summary.total_room_net_sqft, 180.0, abs_tol=1e-6)
    assert lv1_summary.door_count == 1

    report = summary.format_text_report()
    assert "101 Great Room" in report
    assert "280.0 sq ft" in report


def _render_tags_ink_sum(canvas: CanvasArea, printing: bool = False) -> int:
    surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, 320, 240)
    cr = cairo.Context(surface)
    cr.scale(1.0, 1.0)
    draw_room_tags(canvas, cr, 1.0, printing=printing)
    surface.flush()
    buf = np.frombuffer(surface.get_data(), dtype=np.uint8)
    return int(buf.sum())


def test_draw_room_tags_cairo_and_config_toggle() -> None:
    canvas = _make_canvas()
    room = Room(
        [(20.0, 20.0), (260.0, 20.0), (260.0, 180.0), (20.0, 180.0)],
        layer_id=canvas.active_layer_id,
    )
    room.name = "Office"
    room.room_number = "105"
    canvas.rooms.append(room)

    assert _render_tags_ink_sum(canvas, printing=False) > 0
    assert _render_tags_ink_sum(canvas, printing=True) > 0

    canvas.config.SHOW_ROOM_TAGS = False
    assert _render_tags_ink_sum(canvas, printing=True) == 0


def test_properties_dock_embeds_live_summary_panel() -> None:
    cfg = SimpleNamespace(**config.DEFAULT_SETTINGS)
    canvas = CanvasArea(cfg)
    dock = PropertiesDock(canvas, cfg)

    assert hasattr(dock, "summary_panel")
    assert dock.stack.get_visible_child_name() == "empty"

    rm = Room(
        [(0.0, 0.0), (120.0, 0.0), (120.0, 120.0), (0.0, 120.0)],
        layer_id=canvas.active_layer_id,
    )
    rm.name = "Bedroom"
    canvas.rooms.append(rm)
    canvas.emit("content-changed")

    assert "100.0 sq ft" in dock.summary_panel._area_val.get_text()

    dock.room_page.set_room([rm])
    assert dock.room_page.metrics_label.get_text() == "Net Area: 100.0 sq ft | Perim: 40.0 ft"


def test_room_tags_and_snap_indicator_leave_no_stray_cursor_line() -> None:
    """Room tags and snap indicators clear Cairo's current point so no stray line connects."""
    canvas = _make_canvas()
    room = Room(
        [(20.0, 20.0), (100.0, 20.0), (100.0, 100.0), (20.0, 100.0)],
        layer_id=canvas.active_layer_id,
    )
    room.name = "Living"
    room.room_number = "101"
    canvas.rooms.append(room)

    surface = cairo.ImageSurface(cairo.Format.ARGB32, 400, 300)
    cr = cairo.Context(surface)
    cr.set_source_rgb(1.0, 1.0, 1.0)
    cr.paint()

    draw_room_tags(canvas, cr, 1.0, printing=False)
    assert cr.has_current_point() is False

    canvas.tool_mode = "draw_rooms"
    canvas.zoom = 1.0
    for snap_kind in ("endpoint", "midpoint", "alignment"):
        cr.set_source_rgb(1.0, 1.0, 1.0)
        cr.paint()
        cr.move_to(50.0, 50.0)
        cr.show_text("Living")
        canvas.snap_type = snap_kind
        canvas.snap_pos = (160.0, 110.0)
        canvas.draw_snap_indicator(cr, 2.0)
        surface.flush()

        stride = surface.get_stride()
        data = surface.get_data()
        # Midpoint between (50, 50) and snap_pos * 2.0 = (320, 220) is (185, 135)
        mid_off = 135 * stride + 185 * 4
        b, g, r = data[mid_off], data[mid_off + 1], data[mid_off + 2]
        assert (r, g, b) == (255, 255, 255)


def test_metric_room_tags_openings_summary_and_live_refresh() -> None:
    canvas = _make_canvas()
    room = Room(
        [(0.0, 0.0), (120.0, 0.0), (120.0, 120.0), (0.0, 120.0)],
        identifier="rm-metric",
        layer_id=canvas.active_layer_id,
    )
    room.name = "Kitchen"
    room.room_number = "102"
    room.show_tag = True
    room.show_area = True
    room.show_perimeter = True
    canvas.rooms.append(room)

    w1 = Wall(
        (0.0, 0.0), (120.0, 0.0), 5.5, 96.0, identifier="wm-1", layer_id=canvas.active_layer_id
    )
    w1.exterior_wall = True
    canvas.wall_sets.append([w1])
    door = Door("single", 36.0, 80.0, "left", "in", identifier="dm-1", layer_id=canvas.active_layer_id)
    win = Window(48.0, 36.0, "sliding", identifier="wnm-1", layer_id=canvas.active_layer_id)
    canvas.doors.append((w1, door, 0.25))
    canvas.windows.append((w1, win, 0.75))

    opening = FloorOpening(
        [(0.0, 0.0), (60.0, 0.0), (60.0, 60.0), (0.0, 60.0)],
        identifier="fo-m",
        layer_id=canvas.active_layer_id,
    )
    canvas.floor_openings.append(opening)

    dock = PropertiesDock(canvas, canvas.config)
    dock.room_page.set_room([room])
    summary_win = show_summary_dialog(None, canvas)
    layers_panel = LayersPanel(canvas)
    try:
        # Imperial defaults first
        assert canvas.inches_to_feet_inches(36.0) == "3'-0\""
        assert dock.summary_panel._area_val.get_text() == "75.0 sq ft (gross 100.0)"

        # Switch to millimeters and emit config-changed
        set_unit_system("millimeters")
        canvas.emit("config-changed")

        assert canvas.inches_to_feet_inches(36.0) == "914 mm"
        assert format_room_tag_lines(
            room, show_name=True, show_number=True, show_area=True, show_perimeter=True
        ) == ["102 · Kitchen", "6.97 m²", "Perim: 12.19 m"]

        summary = compute_basic_project_summary(canvas)
        report = summary.format_text_report()
        assert "6.97 m²" in report
        assert "9.29 m²" in report
        assert "12.19 m" in report
        assert "sq ft" not in report
        assert " LF" not in report

        unit_a = add_building_unit(canvas.building_units, "Unit A")
        assign_unit([room, w1, door, win], unit_a.id, canvas.building_units)
        takeoff_report = compute_multi_unit_takeoff(canvas).format_text_report()
        assert "6.97 m²" in takeoff_report
        assert "sq ft" not in takeoff_report
        assert " LF" not in takeoff_report

        assert dock.summary_panel._area_val.get_text() == "6.97 m² (gross 9.29)"
        assert "12.19 m" in dock.summary_panel._perim_val.get_text()
        assert dock.room_page.show_area_check.get_label() == "Show Net Area (m²)"
        assert dock.room_page.show_perimeter_check.get_label() == "Show Perimeter (m)"
        assert dock.room_page.metrics_label.get_text() == "Net Area: 6.97 m² | Perim: 12.19 m"

        # Standalone summary window also updated on config-changed
        panel = summary_win.get_child().get_first_child()
        assert "6.97 m²" in panel._area_val.get_text()

        assert layers_panel._get_object_display_name("door", door) == "Door - 914 mm×2032 mm"
        assert layers_panel._get_object_display_name("window", win) == "Window - 1219 mm×914 mm"
        assert "2.32 m²" in layers_panel._get_object_display_name("floor_opening", opening)

        # Meters unit system for door/window label formatting
        set_unit_system("meters")
        assert canvas.inches_to_feet_inches(36.0) == "0.914 m"
    finally:
        summary_win.close()


def test_metric_roof_pitch_ceiling_callouts_and_dialogs() -> None:
    canvas = _make_canvas()
    w1 = Wall((0.0, 0.0), (240.0, 0.0), 5.5, 96.0, identifier="rw-1", layer_id=canvas.active_layer_id)
    w2 = Wall((240.0, 0.0), (240.0, 240.0), 5.5, 96.0, identifier="rw-2", layer_id=canvas.active_layer_id)
    w3 = Wall((240.0, 240.0), (0.0, 240.0), 5.5, 96.0, identifier="rw-3", layer_id=canvas.active_layer_id)
    w4 = Wall((0.0, 240.0), (0.0, 0.0), 5.5, 96.0, identifier="rw-4", layer_id=canvas.active_layer_id)
    canvas.wall_sets.append([w1, w2, w3, w4])
    canvas.mark_walls_as_eave([w1, w3])
    canvas.mark_walls_as_gable([w2, w4])
    roof = canvas.generate_roof_from_marked_walls(pitch_rise=6, overhang=12.0)

    room = Room(
        [(0.0, 0.0), (240.0, 0.0), (240.0, 240.0), (0.0, 240.0)],
        identifier="rm-ceil",
        layer_id=canvas.active_layer_id,
    )
    room.ceiling_type = "vaulted"
    room.vault_pitch = 6.0
    canvas.rooms.append(room)

    dock = PropertiesDock(canvas, canvas.config)
    dock.roof_page.set_roof([roof])
    dock.room_page.set_room([room])

    # Switch to millimeters and emit config-changed
    set_unit_system("millimeters")
    canvas.emit("config-changed")

    # Roof pitch spin displays ~26.6 deg, run combo hidden, overhang displays ~305 mm
    assert dock.roof_page.pitch_rise_spin.get_value() == pytest.approx(26.565, abs=0.2)
    assert dock.roof_page.pitch_run_combo.get_visible() is False
    assert dock.roof_page.overhang_spin.get_value() == pytest.approx(12.0 * 25.4, abs=1.0)
    assert "m²" in dock.roof_page.summary_label.get_text()
    assert "sq ft" not in dock.roof_page.summary_label.get_text()

    slope_row = dock.roof_page.slopes_box.get_first_child()
    assert slope_row is not None
    slope_detail = slope_row.get_last_child().get_label()
    assert "26.6°" in slope_detail
    assert "m²" in slope_detail
    assert "/12" not in slope_detail

    # Editing pitch to 45.0 deg in metric mode writes ~12.0 pitch_rise back to roof
    dock.roof_page.pitch_rise_spin.set_value(45.0)
    assert roof.pitch_rise == pytest.approx(12.0, abs=0.1)

    # Vaulted ceiling controls & summary switch to deg / mm
    vault_lbl = dock.room_page.vault_pitch_row.get_first_child().get_label()
    assert vault_lbl == "Vault Pitch (°):"
    assert dock.room_page.vault_pitch_spin.get_value() == pytest.approx(26.565, abs=0.2)
    assert "mm" in dock.room_page.ceiling_summary_label.get_text()

    # Beam & railing callouts in metric
    beam = Beam((0.0, 0.0), (120.0, 0.0), width=6.0, depth=12.0, layer_id=canvas.active_layer_id)
    railing = Railing((0.0, 0.0), (120.0, 0.0), height=36.0, layer_id=canvas.active_layer_id)
    assert format_beam_callout(beam) == "152 mm×305 mm WOOD (LB)"
    assert format_railing_callout(railing) == "914 mm WOOD RAIL"

    # LengthInputDialog & WallCleanupDialog
    len_dlg = LengthInputDialog(None)
    cleanup_dlg = WallCleanupDialog(None, canvas)
    try:
        prompt_lbl = len_dlg.get_content_area().get_first_child().get_first_child().get_label()
        assert "mm" in prompt_lbl
        assert cleanup_dlg.endpoint_tol_spin.get_value() == pytest.approx(2.0 * 25.4, abs=1.0)
        cleanup_dlg.endpoint_tol_spin.set_value(100.0)
        opts = cleanup_dlg.build_options()
        assert opts.gap_tolerance_in == pytest.approx(100.0 / 25.4, rel=1e-4)
    finally:
        len_dlg.destroy()
        cleanup_dlg.close()
