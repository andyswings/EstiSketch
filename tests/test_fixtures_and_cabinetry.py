"""Tests for Phase 5 architectural fixtures, cabinetry, countertops, and appliances."""

import math
import os
from pathlib import Path
import sys
from types import SimpleNamespace
import xml.etree.ElementTree as ET

import cairo
import gi
import pytest

gi.require_version("Gdk", "4.0")
gi.require_version("Gtk", "4.0")
from gi.repository import Gdk, Gtk

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "../src")))

from EstiSketch.config import DEFAULT_SETTINGS
from EstiSketch.components import Fixture, Room, Wall
from EstiSketch.fixtures_catalog import (
    COUNTERTOP_MATERIALS,
    FIXTURE_CATALOG,
    FIXTURE_CATEGORIES,
    LAYOUT_PRESETS,
    MOUNT_SURFACES,
    generate_kitchen_or_vanity_layout,
    pack_cabinet_run,
    resolve_fixture_surface,
    snap_fixture_to_fixtures,
    snap_fixture_to_walls,
    snap_layout_to_walls,
    snap_point_to_wall_face,
)
from EstiSketch.Canvas.canvas_area import CanvasArea
from EstiSketch.Canvas.render_fixtures import draw_fixture_preview_icon, draw_fixtures
from EstiSketch.Dialogs.fixture_browser import FixtureBrowserDialog, KitchenLayoutDialog
from EstiSketch.Dialogs.layers_panel import LayersPanel
from EstiSketch.Dialogs.properties_dock import PropertiesDock
from EstiSketch.basic_print import export_basic_pdf
from EstiSketch.project_io import open_project, save_project


def _make_canvas():
    return CanvasArea(SimpleNamespace(**DEFAULT_SETTINGS))


def _make_room(points, name="Kitchen", floor_pattern="none", is_slab=False, slab_thickness=4.0):
    r = Room(points=points)
    r.name = name
    r.floor_pattern = floor_pattern
    r.is_slab = is_slab
    r.slab_thickness = slab_thickness
    return r


class _DummyGesture:
    def get_current_event(self):
        return SimpleNamespace(get_modifier_state=lambda: Gdk.ModifierType(0))

    def get_current_event_state(self):
        return Gdk.ModifierType(0)

    def set_state(self, _state):
        pass


def _to_device(canvas, mx: float, my: float):
    ppi = getattr(canvas.config, "PIXELS_PER_INCH", 2.0)
    T = canvas.zoom * ppi
    return (mx * T + canvas.offset_x, my * T + canvas.offset_y)


def test_catalog_and_fixture_dataclass_properties():
    assert len(FIXTURE_CATALOG) >= 120
    assert len(FIXTURE_CATEGORIES) >= 11
    for cat_key in (
        "lighting_ventilation",
        "electrical",
        "living_furniture",
        "bedroom_furniture",
        "dining_furniture",
        "office_furniture",
    ):
        assert any(k == cat_key for k, _ in FIXTURE_CATEGORIES)
    assert "quartz" in COUNTERTOP_MATERIALS
    assert "floor" in MOUNT_SURFACES and "slab" in MOUNT_SURFACES and "ceiling" in MOUNT_SURFACES

    base = Fixture(symbol_type="base_cabinet", x=100.0, y=50.0)
    assert base.identifier.startswith("fixture-")
    assert not base.is_upper
    assert base.has_countertop is True
    assert pytest.approx(base.total_top_elevation, rel=1e-6) == base.height + base.countertop_thickness
    assert len(base.world_corners()) == 4
    assert base.point_inside(100.0, 50.0)
    assert not base.point_inside(100.0 + 40.0, 50.0)

    upper = Fixture(symbol_type="upper_cabinet", x=100.0, y=50.0)
    assert upper.is_upper
    assert upper.has_countertop is False
    assert pytest.approx(upper.total_top_elevation, rel=1e-6) == upper.elevation + upper.height

    # L-corner notch exclusion: back-left wing vs open front-right quadrant
    l_cab = Fixture(symbol_type="corner_base_cabinet", x=0.0, y=0.0, width=36.0, depth=36.0, rotation=0.0)
    assert l_cab.point_inside(-12.0, -12.0)
    assert not l_cab.point_inside(14.0, 14.0)


def test_surface_resolution_and_wall_snapping():
    canvas = _make_canvas()
    r_floor = _make_room(
        [(0.0, 0.0), (144.0, 0.0), (144.0, 120.0), (0.0, 120.0)],
        name="Kitchen",
        floor_pattern="wood_plank",
        is_slab=False,
    )
    r_slab = _make_room(
        [(200.0, 0.0), (320.0, 0.0), (320.0, 120.0), (200.0, 120.0)],
        name="Garage",
        is_slab=True,
        slab_thickness=6.0,
    )
    canvas.rooms.extend([r_floor, r_slab])

    # Auto mode resolves to floor (0.0") on standard floor and slab (6.0") inside concrete slab room
    f_room = Fixture(symbol_type="refrigerator", x=60.0, y=60.0, mount_surface="auto")
    surf_r, elev_r = resolve_fixture_surface(f_room, canvas.rooms)
    assert surf_r == "floor"
    assert pytest.approx(elev_r) == 0.0

    f_slab = Fixture(symbol_type="water_heater", x=250.0, y=60.0, mount_surface="auto")
    surf_s, elev_s = resolve_fixture_surface(f_slab, canvas.rooms)
    assert surf_s == "slab"
    assert pytest.approx(elev_s) == 6.0

    # Explicit slab mount resolves to slab thickness
    f_forced_slab = Fixture(symbol_type="furnace", x=250.0, y=60.0, mount_surface="slab")
    surf_fs, elev_fs = resolve_fixture_surface(f_forced_slab, canvas.rooms)
    assert surf_fs == "slab"
    assert pytest.approx(elev_fs) == 6.0

    # Straight wall snapping: north wall along y=0, interior at y > 0
    w_straight = Wall(start=(0.0, 0.0), end=(144.0, 0.0), width=4.5, height=96.0)
    sx, sy, _rot, snapped = snap_fixture_to_walls(50.0, 18.0, 24.0, 24.0, [w_straight], snap_dist=20.0)
    assert snapped is w_straight
    assert pytest.approx(sy, abs=0.5) == (w_straight.width / 2.0 + 12.0)

    # Curved wall snapping (90 deg arc centered at (0,0), radius 100)
    w_arc = Wall(start=(100.0, 0.0), end=(0.0, 100.0), width=4.0, height=96.0)
    w_arc.is_curved = True
    w_arc.arc_center = (0.0, 0.0)
    w_arc.arc_radius = 100.0
    w_arc.arc_start_angle = 0.0
    w_arc.arc_end_angle = math.pi / 2.0
    ax, ay, _arot, asnapped = snap_fixture_to_walls(60.0, 60.0, 24.0, 24.0, [w_arc], snap_dist=25.0)
    assert asnapped is w_arc
    assert pytest.approx(math.hypot(ax, ay), abs=2.0) == 100.0 - (w_arc.width / 2.0 + 12.0)


def test_pack_cabinet_run_and_all_nine_layout_presets():
    run_items = pack_cabinet_run(
        start=(0.0, 0.0),
        end=(96.0, 0.0),
        include_uppers=True,
        countertop_material="granite",
        layer_id="layer-1",
    )
    bases = [f for f in run_items if not f.is_upper]
    uppers = [f for f in run_items if f.is_upper]
    assert len(bases) >= 3
    assert len(uppers) == len(bases)
    assert pytest.approx(sum(b.width for b in bases), abs=1.0) == 96.0
    assert all(b.countertop_material == "granite" for b in bases)
    assert len({f.identifier for f in run_items}) == len(run_items)

    assert len(LAYOUT_PRESETS) == 9
    for preset_id, _label in LAYOUT_PRESETS:
        items = generate_kitchen_or_vanity_layout(
            layout_type=preset_id,
            origin=(200.0, 200.0),
            rotation_deg=0.0,
            run_a=120.0,
            run_b=108.0,
            include_uppers=True,
            include_appliances=True,
            countertop_material="quartz",
            layer_id="layer-1",
        )
        assert len(items) >= 1, f"Preset {preset_id} generated no items"
        assert all(isinstance(f, Fixture) for f in items)
        assert len({f.identifier for f in items}) == len(items)


def test_canvas_placement_selection_edit_copy_paste_and_undo():
    canvas = _make_canvas()
    canvas.set_size_request(800, 600)
    canvas.rooms.append(
        _make_room(
            [(0.0, 0.0), (240.0, 0.0), (240.0, 180.0), (0.0, 180.0)],
            name="Kitchen",
            floor_pattern="wood_plank",
        )
    )

    # 1. Single fixture tool click placement
    canvas.tool_mode = "add_fixture"
    canvas.active_fixture_type = "refrigerator"
    canvas.rotate_active_fixture_preview(90.0)
    assert canvas.active_fixture_rotation == 90.0
    dx1, dy1 = _to_device(canvas, 60.0, 60.0)
    canvas._handle_fixture_click(1, dx1, dy1)
    assert len(canvas.fixtures) == 1
    fridge = canvas.fixtures[0]
    assert fridge.symbol_type == "refrigerator"
    assert fridge.rotation == 90.0

    # 2. 2-click Cabinet Run placement
    canvas.tool_mode = "draw_cabinet_run"
    rx1, ry1 = _to_device(canvas, 100.0, 24.0)
    rx2, ry2 = _to_device(canvas, 172.0, 24.0)
    canvas._handle_cabinet_run_click(1, rx1, ry1)
    assert canvas.cabinet_run_start is not None
    canvas._handle_cabinet_run_click(1, rx2, ry2)
    assert canvas.cabinet_run_start is None
    assert len(canvas.fixtures) > 1

    # 3. Kitchen Layout Generator click placement
    before_layout = len(canvas.fixtures)
    canvas.tool_mode = "add_kitchen_layout"
    canvas.pending_layout_config = {
        "layout_type": "vanity_double",
        "run_a": 60.0,
        "run_b": 60.0,
        "include_uppers": True,
        "include_appliances": True,
        "countertop_material": "quartz",
        "rotation_deg": 0.0,
    }
    lx, ly = _to_device(canvas, 180.0, 120.0)
    canvas._handle_kitchen_layout_click(1, lx, ly)
    assert len(canvas.fixtures) > before_layout

    # 4. Selection prioritizes fixture over underlying room
    canvas.tool_mode = "pointer"
    canvas.selected_items.clear()
    fx_d, fy_d = _to_device(canvas, fridge.x, fridge.y)
    canvas.click_start = (fx_d, fy_d)
    canvas._handle_pointer_click(_DummyGesture(), 1, fx_d, fy_d)
    assert any(item["type"] == "fixture" and item["object"] is fridge for item in canvas.selected_items)

    # 5. Translate, copy/paste, delete, undo/redo
    orig_x = fridge.x
    canvas.translate_object("fixture", fridge, 12.0, 0.0)
    assert pytest.approx(fridge.x) == orig_x + 12.0

    canvas.copy_selected()
    canvas.paste()
    assert any(f is not fridge and f.symbol_type == "refrigerator" for f in canvas.fixtures)

    count_before_del = len(canvas.fixtures)
    canvas.selected_items = [{"type": "fixture", "object": fridge}]
    canvas.delete_selected()
    canvas.save_state()
    assert len(canvas.fixtures) == count_before_del - 1

    canvas.undo()
    assert any(f.identifier == fridge.identifier for f in canvas.fixtures)
    canvas.redo()
    assert not any(f.identifier == fridge.identifier for f in canvas.fixtures)


def test_cairo_three_pass_masking_and_svg_export(tmp_path):
    canvas = _make_canvas()
    room = _make_room(
        [(0.0, 0.0), (200.0, 0.0), (200.0, 200.0), (0.0, 200.0)],
        name="Kitchen",
        floor_pattern="wood_plank",
    )
    canvas.rooms.append(room)
    base = Fixture(symbol_type="base_cabinet", x=100.0, y=100.0, width=36.0, depth=24.0)
    upper = Fixture(symbol_type="upper_cabinet", x=100.0, y=96.0, width=36.0, depth=12.0)
    canvas.fixtures.extend([base, upper])

    # Render directly onto an ARGB32 ImageSurface at 1px == 1in
    surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, 200, 200)
    cr = cairo.Context(surface)
    cr.set_source_rgb(0.35, 0.2, 0.1)  # simulate dark brown floor texture underneath
    cr.paint()

    canvas.zoom = 0.5  # with PIXELS_PER_INCH=2.0 -> zoom_transform=1.0
    draw_fixtures(canvas, cr, 1.0, printing=False)
    surface.flush()

    data = surface.get_data()
    stride = surface.get_stride()
    idx = 100 * stride + 100 * 4
    b, g, r = data[idx], data[idx + 1], data[idx + 2]
    assert r > 180 and g > 180 and b > 170

    # Preview icon helper renders cleanly
    icon_surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, 40, 40)
    draw_fixture_preview_icon(cairo.Context(icon_surf), "toilet", 40, 40)

    # Basic PDF export succeeds cleanly with fixtures present
    pdf_path = tmp_path / "fixtures_export.pdf"
    export_basic_pdf(canvas, pdf_path)
    assert pdf_path.exists()
    assert pdf_path.read_bytes().startswith(b"%PDF-")
    assert pdf_path.stat().st_size > 100


def test_dialogs_properties_dock_layers_and_xml_roundtrip(tmp_path):
    canvas = _make_canvas()
    f1 = Fixture(
        symbol_type="base_cabinet",
        x=48.0,
        y=36.0,
        width=36.0,
        depth=24.0,
        height=34.5,
        rotation=90.0,
        countertop_material="marble",
        countertop_overhang=1.5,
        has_backsplash=True,
        mount_surface="slab",
        base_elevation=4.0,
        custom_name="Island Base",
    )
    f2 = Fixture(symbol_type="dishwasher", x=84.0, y=36.0)
    canvas.fixtures.extend([f1, f2])

    # Browser & Kitchen Layout Dialog
    win = Gtk.Window()
    picked = []
    browser = FixtureBrowserDialog(win, canvas, on_selected=lambda sym: picked.append(sym))
    browser.search_entry.set_text("dishwasher")
    browser._populate_list()
    browser.selected_symbol = "dishwasher"
    browser._commit_selection(close_after=False)
    assert picked == ["dishwasher"]

    configured = []
    layout_dlg = KitchenLayoutDialog(win, canvas, on_configured=lambda cfg: configured.append(cfg))
    layout_dlg.apply_config()
    assert len(configured) == 1 and "layout_type" in configured[0]

    # PropertiesDock & FixturePropertiesWidget
    dock = PropertiesDock(canvas)
    dock.refresh_tabs([{"type": "fixture", "object": f1}])
    assert dock.stack.get_visible_child_name() == "fixture"
    assert pytest.approx(dock.fixture_page.width_spin.get_value()) == 36.0
    assert pytest.approx(dock.fixture_page.elev_spin.get_value()) == 0.0
    assert "+4.0\"" in dock.fixture_page.surface_status_lbl.get_label()

    # LayersPanel fixture filtering
    panel = LayersPanel(canvas)
    fix_idx = next(i for i, (_, key) in enumerate(panel._type_filter_options) if key == "fixture")
    panel.obj_type_dropdown.set_selected(fix_idx)
    panel.refresh_objects_list()

    # XML round-trip
    project_file = tmp_path / "fixtures_test.xml"
    save_project(canvas, 800, 600, str(project_file))
    canvas2 = _make_canvas()
    open_project(canvas2, str(project_file))
    assert len(canvas2.fixtures) == 2
    r1 = next(f for f in canvas2.fixtures if f.symbol_type == "base_cabinet")
    assert pytest.approx(r1.width) == 36.0
    assert pytest.approx(r1.rotation) == 90.0
    assert r1.countertop_material == "marble"
    assert pytest.approx(r1.countertop_overhang) == 1.5
    assert r1.mount_surface == "slab"
    assert pytest.approx(r1.base_elevation) == 4.0
    assert r1.custom_name == "Island Base"


def test_furniture_preview_icons_render() -> None:
    """Verify preview icon rendering succeeds for furniture catalog symbols."""
    surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, 64, 64)
    cr = cairo.Context(surf)
    for sym in (
        "sofa",
        "bed_king",
        "dining_table",
        "desk",
        "office_chair",
        "tv_console",
        "bookshelf",
    ):
        draw_fixture_preview_icon(cr, sym, 64, 64)


def test_corner_snapping_room_edge_snapping_and_run_face_alignment():
    walls = [
        Wall(start=(0.0, 0.0), end=(160.0, 0.0), width=4.0, height=96.0),
        Wall(start=(160.0, 0.0), end=(160.0, 140.0), width=4.0, height=96.0),
        Wall(start=(160.0, 140.0), end=(0.0, 140.0), width=4.0, height=96.0),
        Wall(start=(0.0, 140.0), end=(0.0, 0.0), width=4.0, height=96.0),
    ]
    # 1. All 4 room inside corners (inner faces at x=2..158, y=2..138 -> center +-18 from corner)
    expected = [
        ((20.0, 20.0), 20.0, 20.0, 0.0),
        ((140.0, 20.0), 140.0, 20.0, 90.0),
        ((140.0, 120.0), 140.0, 120.0, 180.0),
        ((20.0, 120.0), 20.0, 120.0, 270.0),
    ]
    for pt, ex, ey, erot in expected:
        sx, sy, rot, w_hit = snap_fixture_to_walls(
            pt[0], pt[1], 36.0, 36.0, walls, snap_dist=24.0, current_rotation=0.0, symbol_type="corner_base_cabinet"
        )
        assert w_hit is not None
        assert pytest.approx(sx, abs=0.5) == ex
        assert pytest.approx(sy, abs=0.5) == ey
        assert pytest.approx(rot, abs=0.5) == erot

    # 2. Dragging corner cabinet along top wall preserves 90 deg instead of flipping backwards
    sx_s, sy_s, rot_s, _ = snap_fixture_to_walls(
        80.0, 20.0, 36.0, 36.0, walls, snap_dist=24.0, current_rotation=90.0, symbol_type="corner_base_cabinet"
    )
    assert pytest.approx(rot_s, abs=0.5) == 90.0
    assert pytest.approx(sy_s, abs=0.5) == 20.0

    # 3. Regular cabinet flush to both top wall & left perpendicular corner wall
    rx, ry, rrot, rw = snap_fixture_to_walls(
        18.0, 16.0, 24.0, 24.0, walls, snap_dist=24.0, current_rotation=0.0, symbol_type="base_cabinet"
    )
    assert rw is not None
    assert pytest.approx(rx, abs=0.5) == 14.0
    assert pytest.approx(ry, abs=0.5) == 14.0
    assert pytest.approx(rrot, abs=0.5) == 0.0

    # 4. Layout snapping into top-right inside corner & single wall
    (lox, loy), lrot, lsnapped = snap_layout_to_walls("u_shaped", (152.0, 8.0), 0.0, walls, snap_dist=24.0)
    assert lsnapped is True
    assert pytest.approx(lox, abs=0.5) == 158.0
    assert pytest.approx(loy, abs=0.5) == 2.0
    assert pytest.approx(lrot, abs=0.5) == 90.0

    (oox, ooy), orot, osnapped = snap_layout_to_walls("one_wall", (152.0, 60.0), 0.0, walls, snap_dist=24.0)
    assert osnapped is True
    assert pytest.approx(oox, abs=0.5) == 158.0
    assert pytest.approx(orot, abs=0.5) == 90.0

    # 5. Room-edge fallback snapping when no Wall objects exist + cabinet run flush face alignment
    canvas = _make_canvas()
    canvas.rooms.append(_make_room([(0.0, 0.0), (144.0, 0.0), (144.0, 120.0), (0.0, 120.0)]))
    ghost = canvas._build_fixture_preview(60.0, 14.0)
    assert pytest.approx(ghost.y, abs=0.5) == 12.0  # back flush to y=0 room edge
    assert pytest.approx(ghost.rotation, abs=0.5) == 0.0

    # Right-to-left run along top wall still faces +Y into room
    canvas.tool_mode = "draw_cabinet_run"
    dx1, dy1 = _to_device(canvas, 120.0, 4.0)
    dx2, dy2 = _to_device(canvas, 24.0, 4.0)
    canvas._handle_cabinet_run_click(1, dx1, dy1)
    canvas._handle_cabinet_run_click(1, dx2, dy2)
    placed_bases = [f for f in canvas.fixtures if not f.is_upper]
    assert len(placed_bases) >= 2
    assert all(pytest.approx(b.y, abs=0.5) == 12.0 for b in placed_bases)
    assert all(pytest.approx(b.rotation, abs=0.5) == 0.0 for b in placed_bases)


def test_rotation_handle_persistence_multi_drag_and_layout_returns():
    canvas = _make_canvas()
    canvas.set_size_request(800, 600)
    cab = Fixture(symbol_type="corner_base_cabinet", x=100.0, y=100.0, width=36.0, depth=36.0, rotation=0.0)
    cab2 = Fixture(symbol_type="base_cabinet", x=142.0, y=94.0, width=24.0, depth=24.0, rotation=0.0)
    canvas.fixtures.extend([cab, cab2])
    canvas.tool_mode = "pointer"
    canvas.selected_items = [{"type": "fixture", "object": cab}]
    canvas.save_state()

    # 1. Drag rotation handle -> must NOT trigger box select / dragging_fixture & must persist + undo/redo
    h_dev = canvas.get_fixture_rotation_handle_device(cab)
    assert h_dev is not None
    canvas.on_click_pressed(_DummyGesture(), 1, h_dev[0], h_dev[1])
    assert canvas.rotating_fixture is cab
    canvas.on_drag_begin(_DummyGesture(), h_dev[0], h_dev[1])
    assert canvas.dragging_fixture is None and not canvas.box_selecting

    # Drag cursor to the -X side of cab -> front faces -X => rot=90 deg
    left_pt = _to_device(canvas, cab.x - 40.0, cab.y)
    canvas.on_drag_update(_DummyGesture(), left_pt[0] - h_dev[0], left_pt[1] - h_dev[1])
    assert pytest.approx(cab.rotation, abs=0.5) == 90.0
    canvas.on_drag_end(_DummyGesture(), left_pt[0] - h_dev[0], left_pt[1] - h_dev[1])
    assert canvas.rotating_fixture is None
    assert pytest.approx(cab.rotation, abs=0.5) == 90.0

    canvas.undo()
    cab_u = next(f for f in canvas.fixtures if f.identifier == cab.identifier)
    assert pytest.approx(cab_u.rotation, abs=0.5) == 0.0
    canvas.redo()
    cab_r = next(f for f in canvas.fixtures if f.identifier == cab.identifier)
    assert pytest.approx(cab_r.rotation, abs=0.5) == 90.0

    # 2. Multi-fixture drag preserves distinct rotations & moves whole selection
    cab2_r = next(f for f in canvas.fixtures if f.identifier == cab2.identifier)
    canvas.selected_items = [{"type": "fixture", "object": cab_r}, {"type": "fixture", "object": cab2_r}]
    start_d = _to_device(canvas, cab_r.x, cab_r.y)
    canvas.on_drag_begin(_DummyGesture(), start_d[0], start_d[1])
    assert canvas.dragging_fixtures is not None and len(canvas.dragging_fixtures) == 2
    end_d = _to_device(canvas, cab_r.x + 20.0, cab_r.y + 10.0)
    canvas.on_drag_update(_DummyGesture(), end_d[0] - start_d[0], end_d[1] - start_d[1])
    canvas.on_drag_end(_DummyGesture(), end_d[0] - start_d[0], end_d[1] - start_d[1])
    assert pytest.approx(cab_r.x, abs=0.5) == 120.0
    assert pytest.approx(cab2_r.x, abs=0.5) == 162.0
    assert pytest.approx(cab_r.rotation, abs=0.5) == 90.0
    assert pytest.approx(cab2_r.rotation, abs=0.5) == 0.0

    # 3. Properties dock dedicated rotation handler updates rotation without clobbering differing widths
    dock = PropertiesDock(canvas)
    dock.refresh_tabs(canvas.selected_items)
    dock.fixture_page.on_rotate_90_clicked(None)
    assert pytest.approx(cab_r.width) == 36.0
    assert pytest.approx(cab2_r.width) == 24.0
    assert pytest.approx(cab_r.rotation) == 180.0
    assert pytest.approx(cab2_r.rotation) == 180.0

    # 4. Peninsula & G-shaped corner orientations
    pen = generate_kitchen_or_vanity_layout("peninsula", (0.0, 0.0), run_a=120.0, run_b=108.0)
    pen_corners = sorted(f.rotation for f in pen if f.symbol_type == "corner_base_cabinet")
    assert pen_corners == [0.0, 270.0]

    gsh = generate_kitchen_or_vanity_layout("g_shaped", (0.0, 0.0), run_a=120.0, run_b=108.0)
    gsh_corners = sorted(f.rotation for f in gsh if f.symbol_type == "corner_base_cabinet")
    assert gsh_corners == [0.0, 90.0, 180.0]


def test_fixture_browser_keeps_open_and_switches_symbols_live():
    canvas = _make_canvas()
    win = Gtk.Window()
    committed = []
    browser = FixtureBrowserDialog(win, canvas, on_selected=lambda sym: committed.append(sym))
    assert browser.keep_open_check.get_active() is True

    # Selecting another symbol row immediately updates canvas.active_fixture_type for multi-placement
    toilet_row = next(r for r, sym in browser._row_symbols.items() if sym == "toilet")
    browser.listbox.select_row(toilet_row)
    assert browser.selected_symbol == "toilet"
    assert canvas.active_fixture_type == "toilet"
    assert canvas.tool_mode == "add_fixture"

    closed = []
    browser.close = lambda: closed.append(True)

    # Activating / clicking Select & Place with keep_open checked keeps browser open & reusable
    browser._on_row_activated(browser.listbox, toilet_row)
    assert committed == ["toilet"]
    assert closed == []

    fridge_row = next(r for r, sym in browser._row_symbols.items() if sym == "refrigerator")
    browser.listbox.select_row(fridge_row)
    assert canvas.active_fixture_type == "refrigerator"

    # Unchecking Keep open and committing triggers close path
    browser.keep_open_check.set_active(False)
    browser.place_btn.emit("clicked")
    assert committed == ["toilet", "refrigerator"]
    assert closed == [True]


def test_fixture_placement_snaps_to_wall_and_adjacent_cabinet():
    """Placing a cabinet near a wall and existing cabinet snaps flush to both."""
    canvas = _make_canvas()
    w_top = Wall(start=(0.0, 0.0), end=(200.0, 0.0), width=4.0, height=96.0)
    canvas.wall_sets = [[w_top]]
    existing = Fixture(
        symbol_type="base_cabinet",
        x=50.0,
        y=14.0,
        width=24.0,
        depth=24.0,
        rotation=0.0,
        layer_id=canvas.active_layer_id,
    )
    canvas.fixtures.append(existing)
    canvas.tool_mode = "add_fixture"
    canvas.active_fixture_type = "base_cabinet"

    # Place to the right of existing (50 + 12 + 12 = 74.0)
    ghost_right = canvas._build_fixture_preview(77.0, 16.0)
    assert ghost_right.x == pytest.approx(74.0)
    assert ghost_right.y == pytest.approx(14.0)
    assert ghost_right.rotation == pytest.approx(0.0)
    assert canvas.fixture_snap_guide is not None

    # Place to the left of existing (50 - 12 - 12 = 26.0)
    ghost_left = canvas._build_fixture_preview(23.0, 16.0)
    assert ghost_left.x == pytest.approx(26.0)
    assert ghost_left.y == pytest.approx(14.0)
    assert ghost_left.rotation == pytest.approx(0.0)
    assert canvas.fixture_snap_guide is not None

    # Clicking commits the snapped cabinet and clears the active snap guide
    dx, dy = _to_device(canvas, 77.0, 16.0)
    canvas._handle_fixture_click(1, dx, dy)
    assert len(canvas.fixtures) == 2
    assert canvas.fixtures[1].x == pytest.approx(74.0)
    assert canvas.fixtures[1].y == pytest.approx(14.0)
    assert canvas.fixture_snap_guide is None


def test_fixture_snapping_handles_different_depths_corners_and_upper_vs_base():
    """Depth differences, corner cabinets, upper cabinets, and countertop sinks snap properly."""
    canvas = _make_canvas()
    w_top = Wall(start=(0.0, 0.0), end=(200.0, 0.0), width=4.0, height=96.0)
    w_left = Wall(start=(0.0, 160.0), end=(0.0, 0.0), width=4.0, height=96.0)
    canvas.wall_sets = [[w_top, w_left]]

    # 1. Corner cabinet at (20, 20) (spans x=2..38, y=2..38)
    corner = Fixture(
        symbol_type="corner_base_cabinet",
        x=20.0,
        y=20.0,
        width=36.0,
        depth=36.0,
        rotation=0.0,
        layer_id=canvas.active_layer_id,
    )
    canvas.fixtures.append(corner)

    # Base cabinet along top wall next to corner cabinet -> x = 38 + 12 = 50, y = 14
    canvas.active_fixture_type = "base_cabinet"
    ghost_top = canvas._build_fixture_preview(53.0, 15.0)
    assert ghost_top.x == pytest.approx(50.0)
    assert ghost_top.y == pytest.approx(14.0)
    assert ghost_top.rotation == pytest.approx(0.0)

    # Base cabinet along left wall next to corner cabinet -> x = 14, y = 38 + 12 = 50
    ghost_left = canvas._build_fixture_preview(15.0, 53.0)
    assert ghost_left.x == pytest.approx(14.0)
    assert ghost_left.y == pytest.approx(50.0)
    assert ghost_left.rotation == pytest.approx(270.0)

    # 2. Refrigerator (width=36, depth=30) next to base_cabinet at (50, 14)
    base_top = Fixture(
        symbol_type="base_cabinet",
        x=50.0,
        y=14.0,
        width=24.0,
        depth=24.0,
        rotation=0.0,
        layer_id=canvas.active_layer_id,
    )
    canvas.fixtures.append(base_top)
    canvas.active_fixture_type = "refrigerator"
    ghost_fridge = canvas._build_fixture_preview(83.0, 19.0)
    assert ghost_fridge.x == pytest.approx(80.0)  # 62 + 18 = 80
    assert ghost_fridge.y == pytest.approx(17.0)  # 2 (wall face) + 15 (half depth)
    assert ghost_fridge.rotation == pytest.approx(0.0)

    # 3. Upper cabinet centered over base_top (50, 8) is NOT pushed off by base_top,
    #    and DOES snap side-to-side to an adjacent upper cabinet.
    canvas.active_fixture_type = "upper_cabinet"
    ghost_upper_over_base = canvas._build_fixture_preview(50.0, 8.0)
    assert ghost_upper_over_base.x == pytest.approx(50.0)
    assert ghost_upper_over_base.y == pytest.approx(8.0)

    existing_upper = Fixture(
        symbol_type="upper_cabinet",
        x=50.0,
        y=8.0,
        width=24.0,
        depth=12.0,
        rotation=0.0,
        layer_id=canvas.active_layer_id,
    )
    canvas.fixtures.append(existing_upper)
    ghost_upper_next = canvas._build_fixture_preview(77.0, 9.0)
    assert ghost_upper_next.x == pytest.approx(74.0)
    assert ghost_upper_next.y == pytest.approx(8.0)

    # 4. Countertop sink over base_top is NOT pushed sideways by base_top
    canvas.active_fixture_type = "kitchen_sink_single"
    ghost_sink = canvas._build_fixture_preview(50.0, 14.0)
    assert ghost_sink.x == pytest.approx(50.0)


def test_fixture_freestanding_object_snapping_and_occupied_slot_rejection():
    """Freestanding fixtures snap side-by-side and back-to-back without overlapping neighbors."""
    cab1 = Fixture(symbol_type="base_cabinet", x=100.0, y=100.0, width=24.0, depth=24.0, rotation=0.0)
    cab2 = Fixture(symbol_type="base_cabinet", x=124.0, y=100.0, width=24.0, depth=24.0, rotation=0.0)
    cab3 = Fixture(symbol_type="base_cabinet", x=148.0, y=100.0, width=24.0, depth=24.0, rotation=0.0)

    # Side-by-side with slight Y offset aligns back/front flush to y=100
    sx, sy, srot, hit, guide = snap_fixture_to_fixtures(
        175.0, 102.5, 24.0, 24.0, 0.0, [cab1], snap_dist=10.0, align_dist=6.0, wall_snapped=False
    )
    assert hit is None  # too far from cab1 (175 - 100 = 75)
    sx, sy, srot, hit, guide = snap_fixture_to_fixtures(
        127.0, 102.5, 24.0, 24.0, 0.0, [cab1], snap_dist=10.0, align_dist=6.0, wall_snapped=False
    )
    assert hit is cab1
    assert sx == pytest.approx(124.0)
    assert sy == pytest.approx(100.0)
    assert srot == pytest.approx(0.0)
    assert guide is not None

    # Back-to-back island snapping (below cab1 at y=124)
    bx, by, _brot, bhit, _bguide = snap_fixture_to_fixtures(
        102.0, 127.0, 24.0, 24.0, 0.0, [cab1], snap_dist=10.0, align_dist=6.0, wall_snapped=False
    )
    assert bhit is cab1
    assert bx == pytest.approx(100.0)
    assert by == pytest.approx(124.0)

    # Middle slot between cab1 and cab3 is occupied by cab2 -> snapping to cab1's right side
    # must NOT land on top of cab2; if near cab2's center it won't snap onto cab2/cab1 overlap.
    ox, oy, _or, ohit, _og = snap_fixture_to_fixtures(
        124.0, 100.0, 24.0, 24.0, 0.0, [cab1, cab2, cab3], snap_dist=10.0, wall_snapped=False
    )
    assert ohit is None
    assert (ox, oy) == pytest.approx((124.0, 100.0))


def test_fixture_drag_single_and_multi_snaps_to_neighbor_fixtures():
    """Dragging single or multiple fixtures snaps to adjacent fixtures in 2D and 3D."""
    canvas = _make_canvas()
    w_top = Wall(start=(0.0, 0.0), end=(240.0, 0.0), width=4.0, height=96.0)
    canvas.wall_sets = [[w_top]]
    anchor_cab = Fixture(
        symbol_type="base_cabinet",
        x=50.0,
        y=14.0,
        width=24.0,
        depth=24.0,
        rotation=0.0,
        layer_id=canvas.active_layer_id,
    )
    drag_cab1 = Fixture(
        symbol_type="base_cabinet",
        x=110.0,
        y=14.0,
        width=24.0,
        depth=24.0,
        rotation=0.0,
        layer_id=canvas.active_layer_id,
    )
    drag_cab2 = Fixture(
        symbol_type="base_cabinet",
        x=134.0,
        y=14.0,
        width=24.0,
        depth=24.0,
        rotation=0.0,
        layer_id=canvas.active_layer_id,
    )
    canvas.fixtures.extend([anchor_cab, drag_cab1, drag_cab2])
    canvas.tool_mode = "pointer"
    canvas.save_state()

    # 1. Single-fixture drag toward anchor_cab (110 -> 78 should snap to 74)
    canvas.selected_items = [{"type": "fixture", "object": drag_cab1}]
    start_d = _to_device(canvas, drag_cab1.x, drag_cab1.y)
    canvas.on_drag_begin(_DummyGesture(), start_d[0], start_d[1])
    end_d = _to_device(canvas, 78.0, 15.0)
    canvas.on_drag_update(_DummyGesture(), end_d[0] - start_d[0], end_d[1] - start_d[1])
    assert drag_cab1.x == pytest.approx(74.0)
    assert drag_cab1.y == pytest.approx(14.0)
    assert canvas.fixture_snap_guide is not None
    canvas.on_drag_end(_DummyGesture(), end_d[0] - start_d[0], end_d[1] - start_d[1])
    assert canvas.fixture_snap_guide is None

    # Respects snap_enabled = False
    canvas.snap_manager.snap_enabled = False
    drag_cab1.x = 110.0
    start_d = _to_device(canvas, 110.0, 14.0)
    canvas.on_drag_begin(_DummyGesture(), start_d[0], start_d[1])
    end_d = _to_device(canvas, 78.0, 14.0)
    canvas.on_drag_update(_DummyGesture(), end_d[0] - start_d[0], 0.0)
    assert drag_cab1.x == pytest.approx(78.0)
    canvas.on_drag_end(_DummyGesture(), end_d[0] - start_d[0], 0.0)

    # 2. Multi-fixture drag snaps whole group cleanly against anchor_cab
    canvas.snap_manager.snap_enabled = True
    drag_cab1.x = 110.0
    drag_cab2.x = 134.0
    canvas.selected_items = [
        {"type": "fixture", "object": drag_cab1},
        {"type": "fixture", "object": drag_cab2},
    ]
    start_d = _to_device(canvas, drag_cab1.x, drag_cab1.y)
    canvas.on_drag_begin(_DummyGesture(), start_d[0], start_d[1])
    end_d = _to_device(canvas, 78.0, 14.0)
    canvas.on_drag_update(_DummyGesture(), end_d[0] - start_d[0], 0.0)
    assert drag_cab1.x == pytest.approx(74.0)
    assert drag_cab2.x == pytest.approx(98.0)
    assert canvas.fixture_snap_guide is not None
    canvas.on_drag_end(_DummyGesture(), end_d[0] - start_d[0], 0.0)
    assert canvas.fixture_snap_guide is None

    # 3. 3D Editor3DController fixture drag also snaps to adjacent same-level fixture
    from EstiSketch.View3D.editor import Editor3DController, canvas_in_to_world_m
    from EstiSketch.native_3d import PickHit
    from EstiSketch.scene_ir.builder import build_scene_ir_from_canvas

    drag_cab1.x = 110.0
    drag_cab1.y = 60.0
    anchor_cab.x = 50.0
    anchor_cab.y = 60.0
    scene = build_scene_ir_from_canvas(canvas)
    plan_center = scene.plan_center_in
    ctrl = Editor3DController()
    start_world = canvas_in_to_world_m((110.0, 60.0, 18.0), plan_center)
    hit = PickHit(
        entity_id=drag_cab1.identifier,
        entity_kind="fixture",
        sub_part="CabinetBody",
        world_pos_m=start_world,
        normal=(0.0, 0.0, 1.0),
        distance_m=2.0,
    )
    ctrl.begin_drag(
        canvas,
        hit,
        ray_origin=(start_world[0], start_world[1], start_world[2] + 3.0),
        ray_dir=(0.0, 0.0, -1.0),
        plan_center_in=plan_center,
    )
    target_world = canvas_in_to_world_m((78.0, 60.0, 18.0), plan_center)
    ctrl.update_drag(
        canvas,
        ray_origin=(target_world[0], target_world[1], target_world[2] + 3.0),
        ray_dir=(0.0, 0.0, -1.0),
        plan_center_in=plan_center,
    )
    assert drag_cab1.x == pytest.approx(74.0)
    assert drag_cab1.y == pytest.approx(60.0)


def test_lighting_and_exhaust_fan_surface_snapping_and_cairo() -> None:
    """Verify lighting & exhaust fan properties, ceiling resolution, preview snap, and 2D render."""
    from EstiSketch.Canvas.render_fixtures import draw_fixture_list, draw_fixture_preview_icon

    light_syms = (
        "recessed_light",
        "recessed_light_wet",
        "ceiling_light",
        "wall_sconce",
        "exhaust_fan",
    )
    for sym in light_syms:
        fx = Fixture(symbol_type=sym, x=40.0, y=40.0)
        assert fx.is_upper is True
        assert fx.has_countertop is False

    # Ceiling mount resolves elevation to room.height - fx.height across room heights.
    room_8 = _make_room(
        [(0.0, 0.0), (120.0, 0.0), (120.0, 120.0), (0.0, 120.0)],
        name="Bath",
        is_slab=True,
        slab_thickness=4.0,
    )
    room_8.height = 96.0
    room_9 = _make_room(
        [(200.0, 0.0), (320.0, 0.0), (320.0, 120.0), (200.0, 120.0)],
        name="Living",
        is_slab=False,
    )
    room_9.height = 108.0

    rec_8 = Fixture(symbol_type="recessed_light", x=60.0, y=60.0)
    surf_8, base_8 = resolve_fixture_surface(rec_8, [room_8, room_9])
    assert surf_8 == "ceiling"
    assert base_8 == pytest.approx(4.0)
    assert rec_8.elevation == pytest.approx(94.0)

    fan_9 = Fixture(symbol_type="exhaust_fan", x=250.0, y=60.0)
    surf_9, base_9 = resolve_fixture_surface(fan_9, [room_8, room_9])
    assert surf_9 == "ceiling"
    assert base_9 == pytest.approx(0.0)
    assert fan_9.elevation == pytest.approx(105.5)

    # Ceiling fixtures skip wall snapping in preview, whereas wall_sconce snaps flush to wall.
    canvas = _make_canvas()
    north_wall = Wall(start=(0.0, 0.0), end=(120.0, 0.0), width=6.0, height=96.0)
    canvas.wall_sets.append([north_wall])
    canvas.rooms.append(room_8)

    canvas.active_fixture_type = "recessed_light"
    preview_ceil = canvas._build_fixture_preview(40.0, 12.0)
    assert preview_ceil.x == pytest.approx(40.0)
    assert preview_ceil.y == pytest.approx(12.0)

    canvas.active_fixture_type = "wall_sconce"
    preview_wall = canvas._build_fixture_preview(40.0, 10.0)
    assert preview_wall.y == pytest.approx(6.0)
    assert preview_wall.rotation == pytest.approx(0.0)

    # Headless Cairo list + preview-icon rendering succeeds for all 5 symbols.
    surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, 240, 240)
    cr = cairo.Context(surf)
    placed = [
        Fixture(symbol_type=sym, x=30.0 + idx * 40.0, y=60.0)
        for idx, sym in enumerate(light_syms)
    ]
    draw_fixture_list(cr, placed, zoom_transform=2.0)
    for sym in light_syms:
        draw_fixture_preview_icon(cr, sym, 44.0, 44.0)


def test_fixture_corner_snap_requires_cursor_near_corner_position():
    """Cabinets near (but not touching) a corner stay where placed instead of jumping in."""
    walls = [
        Wall(start=(0.0, 0.0), end=(160.0, 0.0), width=4.0, height=96.0),
        Wall(start=(0.0, 140.0), end=(0.0, 0.0), width=4.0, height=96.0),
    ]
    # Cursor ~14" from the corner-flush position (center x=14): stays on the wall at x=28.
    far_x, far_y, _rot, hit = snap_fixture_to_walls(
        28.0, 16.0, 24.0, 24.0, walls, snap_dist=24.0, symbol_type="base_cabinet"
    )
    assert hit is not None
    assert pytest.approx(far_x, abs=0.5) == 28.0
    assert pytest.approx(far_y, abs=0.5) == 14.0

    # Cursor within a few inches of the corner-flush position: snaps into the corner.
    near_x, near_y, _rot, _hit = snap_fixture_to_walls(
        20.0, 16.0, 24.0, 24.0, walls, snap_dist=24.0, symbol_type="base_cabinet"
    )
    assert pytest.approx(near_x, abs=0.5) == 14.0
    assert pytest.approx(near_y, abs=0.5) == 14.0

    # Corner cabinets likewise only snap when close to the corner.
    cx, _cy, _crot, _chit = snap_fixture_to_walls(
        60.0, 20.0, 36.0, 36.0, walls, snap_dist=24.0, symbol_type="corner_base_cabinet"
    )
    assert cx > 40.0


def test_open_project_repairs_off_level_active_layer_for_fixture_placement(
    tmp_path: Path,
) -> None:
    """Loading a plan whose active_layer_id is on another level repairs it so objects appear."""
    root = ET.Element(
        "Project",
        {
            "window_width": "1200",
            "window_height": "800",
            "active_level_id": "level-1",
            "active_layer_id": "layer-lvl2",
        },
    )
    levels_el = ET.SubElement(root, "Levels")
    ET.SubElement(
        levels_el,
        "Level",
        {"id": "level-1", "name": "Level 1", "elevation": "0.0", "height": "96.0"},
    )
    ET.SubElement(
        levels_el,
        "Level",
        {"id": "level-2", "name": "Level 2", "elevation": "106.0", "height": "96.0"},
    )
    layers_el = ET.SubElement(root, "Layers")
    ET.SubElement(
        layers_el,
        "Layer",
        {
            "id": "layer-lvl1",
            "name": "Level 1 Plan",
            "visible": "True",
            "locked": "False",
            "opacity": "1.0",
            "level_id": "level-1",
        },
    )
    ET.SubElement(
        layers_el,
        "Layer",
        {
            "id": "layer-lvl2",
            "name": "Level 2 Plan",
            "visible": "True",
            "locked": "False",
            "opacity": "1.0",
            "level_id": "level-2",
        },
    )
    xml_path = tmp_path / "off_level_layer.xml"
    ET.ElementTree(root).write(xml_path, encoding="utf-8", xml_declaration=True)

    canvas = _make_canvas()
    canvas.show_all_levels = True
    open_project(canvas, str(xml_path))

    assert canvas.active_level_id == "level-1"
    assert canvas.active_layer_id == "layer-lvl1"
    assert canvas.show_all_levels is False

    canvas.set_tool_mode("add_fixture")
    canvas.active_fixture_type = "sofa_3seat"
    dev_x, dev_y = _to_device(canvas, 120.0, 120.0)
    canvas.on_motion(None, dev_x, dev_y)
    assert canvas.fixture_ghost is not None

    canvas.on_click(None, 1, dev_x, dev_y)
    assert len(canvas.fixtures) == 1
    placed = canvas.fixtures[0]
    assert placed.layer_id == "layer-lvl1"
    assert canvas.is_object_on_visible_layer(placed) is True


def test_fixture_click_repairs_off_level_layer_and_blocks_hidden_layer() -> None:
    """Fixture placement repairs off-level active layers and refuses hidden layers."""
    canvas = _make_canvas()
    lvl1_id = canvas.levels[0].id
    lvl1_layer_id = canvas.active_layer_id
    lvl2_id = canvas.add_level("Level 2")
    lvl2_layer_id = canvas.add_layer("Level 2 Plan", level_id=lvl2_id)
    assert lvl2_layer_id is not None
    assert canvas.active_level_id == lvl1_id

    # Simulate stale off-level active_layer_id while viewing Level 1
    canvas.active_layer_id = lvl2_layer_id
    canvas.show_all_levels = False
    canvas.set_tool_mode("add_fixture")
    canvas.active_fixture_type = "base_cabinet"

    dev_x, dev_y = _to_device(canvas, 80.0, 80.0)
    canvas.on_click(None, 1, dev_x, dev_y)
    assert canvas.active_layer_id == lvl1_layer_id
    assert len(canvas.fixtures) == 1
    assert canvas.fixtures[0].layer_id == lvl1_layer_id
    assert canvas.is_object_on_visible_layer(canvas.fixtures[0]) is True

    # If the only layer on Level 1 is hidden, clicking must not silently add an invisible object
    hints: list[str] = []
    canvas.update_hint = lambda msg: hints.append(msg)  # type: ignore[method-assign]
    lvl1_layer = canvas.get_layer_by_id(lvl1_layer_id)
    assert lvl1_layer is not None
    lvl1_layer.visible = False

    canvas.on_click(None, 1, dev_x + 40.0, dev_y)
    assert len(canvas.fixtures) == 1
    assert any("hidden" in h.lower() for h in hints)


def test_stale_compass_click_consumed_does_not_swallow_fixture_click() -> None:
    """An aborted compass drag must not eat the user's subsequent placement click."""
    canvas = _make_canvas()
    canvas._compass_click_consumed = True
    canvas.set_tool_mode("add_fixture")
    canvas.active_fixture_type = "base_cabinet"

    dev_x, dev_y = _to_device(canvas, 100.0, 100.0)
    canvas.on_click_pressed(None, 1, dev_x, dev_y)
    canvas.on_click(None, 1, dev_x, dev_y)
    assert len(canvas.fixtures) == 1


def test_layers_panel_hiding_active_layer_switches_to_visible_layer() -> None:
    """Hiding the active layer in LayersPanel switches to a remaining visible layer."""
    canvas = _make_canvas()
    first_layer_id = canvas.active_layer_id
    second_layer_id = canvas.add_layer("Furniture", level_id=canvas.active_level_id)
    assert second_layer_id is not None
    canvas.set_active_layer(second_layer_id)

    panel = LayersPanel(canvas)
    second_layer = canvas.get_layer_by_id(second_layer_id)
    assert second_layer is not None

    fake_btn = Gtk.ToggleButton()
    fake_btn.set_active(False)
    panel.on_visibility_toggled(fake_btn, second_layer)

    assert second_layer.visible is False
    assert canvas.active_layer_id == first_layer_id
