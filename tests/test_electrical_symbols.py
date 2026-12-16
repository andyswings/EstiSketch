"""Headless unit and integration tests for Electrical & Extended Lighting symbols."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import cairo
import gi
import numpy as np
import pytest

from EstiSketch import _native_3d, config, native_3d
from EstiSketch.Canvas.canvas_area import CanvasArea
from EstiSketch.Canvas.render_fixtures import draw_fixture_list, draw_fixture_preview_icon
from EstiSketch.components import Fixture, Room, Wall
from EstiSketch.fixtures_catalog import (
    FIXTURE_CATALOG,
    FIXTURE_CATEGORIES,
    fixture_skips_wall_snap,
    resolve_fixture_surface,
)
from EstiSketch.geometry.design_checks import validate_project_layout_detailed
from EstiSketch.models.building_units import (
    add_building_unit,
    assign_unit,
    duplicate_unit_mirrored,
    unit_id_of,
)
from EstiSketch.project_io import open_project, save_project
from EstiSketch.scene_ir import build_scene_ir_from_canvas
from EstiSketch.sh3d_importer import _infer_fixture_symbol_type

ELECTRICAL_AND_LIGHTING_NEW_SYMBOLS: tuple[str, ...] = (
    "outlet_duplex",
    "outlet_gfci",
    "outlet_quad",
    "outlet_240v",
    "outlet_weatherproof",
    "outlet_floor",
    "switch_single",
    "switch_3way",
    "switch_dimmer",
    "electrical_panel",
    "electrical_subpanel",
    "ceiling_fan",
    "pendant_light",
    "chandelier",
    "exterior_wall_light",
    "smoke_detector",
)


def _canvas() -> CanvasArea:
    c = CanvasArea(SimpleNamespace(**config.DEFAULT_SETTINGS))
    c.zoom = 1.0
    c.offset_x = 0.0
    c.offset_y = 0.0
    return c


def _make_room(
    pts: list[tuple[float, float]],
    *,
    name: str = "Room",
    height: float = 96.0,
    is_slab: bool = False,
    slab_thickness: float = 4.0,
) -> Room:
    r = Room(pts)
    r.room_type = name
    r.height = height
    r.is_slab = is_slab
    r.slab_thickness = slab_thickness
    return r


def test_electrical_catalog_entries_flags_and_snap_helper() -> None:
    """All 16 electrical/lighting symbols exist with expected flags and snap helpers."""
    assert len(FIXTURE_CATALOG) >= 120
    assert any(key == "electrical" for key, _lbl in FIXTURE_CATEGORIES)

    for sym in ELECTRICAL_AND_LIGHTING_NEW_SYMBOLS:
        assert sym in FIXTURE_CATALOG
        fx = Fixture(symbol_type=sym, x=40.0, y=40.0)
        assert fx.is_upper is True
        assert fx.has_countertop is False

    for free_sym in ("ceiling_fan", "pendant_light", "chandelier", "smoke_detector", "outlet_floor"):
        assert fixture_skips_wall_snap(free_sym) is True

    for wall_sym in (
        "outlet_duplex",
        "outlet_gfci",
        "outlet_quad",
        "outlet_240v",
        "outlet_weatherproof",
        "switch_single",
        "switch_3way",
        "switch_dimmer",
        "electrical_panel",
        "electrical_subpanel",
        "exterior_wall_light",
    ):
        assert fixture_skips_wall_snap(wall_sym) is False


def test_electrical_surface_resolution_and_wall_snapping() -> None:
    """Ceiling fixtures resolve room height, floor outlet resolves slab, wall units snap."""
    room_8 = _make_room([(0.0, 0.0), (140.0, 0.0), (140.0, 120.0), (0.0, 120.0)], height=96.0)
    room_9_slab = _make_room(
        [(200.0, 0.0), (340.0, 0.0), (340.0, 120.0), (200.0, 120.0)],
        height=108.0,
        is_slab=True,
        slab_thickness=4.0,
    )

    fan = Fixture(symbol_type="ceiling_fan", x=70.0, y=60.0)
    surf, base_z = resolve_fixture_surface(fan, [room_8, room_9_slab])
    assert surf == "ceiling"
    assert base_z == pytest.approx(0.0)
    assert fan.elevation == pytest.approx(96.0 - 14.0)

    chand = Fixture(symbol_type="chandelier", x=270.0, y=60.0)
    surf_c, base_c = resolve_fixture_surface(chand, [room_8, room_9_slab])
    assert surf_c == "ceiling"
    assert base_c == pytest.approx(4.0)
    assert chand.elevation == pytest.approx(108.0 - 24.0)

    fl = Fixture(symbol_type="outlet_floor", x=270.0, y=80.0)
    surf_fl, base_fl = resolve_fixture_surface(fl, [room_8, room_9_slab])
    assert surf_fl == "slab"
    assert base_fl == pytest.approx(4.0)

    out = Fixture(symbol_type="outlet_gfci", x=50.0, y=6.0)
    surf_o, base_o = resolve_fixture_surface(out, [room_8, room_9_slab])
    assert surf_o == "wall"
    assert base_o == pytest.approx(0.0)
    assert out.elevation == pytest.approx(42.0)

    # Interactive preview & drag snapping: wall outlets snap flush; ceiling/floor skip wall snap.
    canvas = _canvas()
    north_wall = Wall(start=(0.0, 0.0), end=(140.0, 0.0), width=6.0, height=96.0)
    canvas.wall_sets.append([north_wall])
    canvas.rooms.append(room_8)

    canvas.active_fixture_type = "outlet_duplex"
    prev_out = canvas._build_fixture_preview(50.0, 12.0)
    assert prev_out.y == pytest.approx(6.0)
    assert prev_out.rotation == pytest.approx(0.0)

    canvas.active_fixture_type = "outlet_floor"
    prev_fl = canvas._build_fixture_preview(50.0, 18.0)
    assert prev_fl.x == pytest.approx(50.0)
    assert prev_fl.y == pytest.approx(18.0)

    canvas.active_fixture_type = "ceiling_fan"
    prev_cf = canvas._build_fixture_preview(60.0, 48.0)
    assert prev_cf.x == pytest.approx(60.0)
    assert prev_cf.y == pytest.approx(48.0)

    # Single-fixture drag skips wall snap for floor outlet
    canvas.dragging_fixture = Fixture(symbol_type="outlet_floor", x=50.0, y=18.0)
    canvas.dragging_fixture_start_pos = (50.0, 18.0, 0.0)
    canvas.drag_start_x = 100.0
    canvas.drag_start_y = 36.0
    canvas.fixture_drag_start_model = (50.0, 18.0)
    canvas.on_drag_update(None, 0.0, -10.0)
    assert canvas.dragging_fixture.y == pytest.approx(13.0)


def test_electrical_symbols_no_floor_collision_issues() -> None:
    """Upper-mounted electrical outlets/switches do not trigger floor collision errors."""
    canvas = _canvas()
    walls = [
        Wall(start=(0.0, 0.0), end=(160.0, 0.0), width=6.0, height=96.0),
        Wall(start=(160.0, 0.0), end=(160.0, 140.0), width=6.0, height=96.0),
        Wall(start=(160.0, 140.0), end=(0.0, 140.0), width=6.0, height=96.0),
        Wall(start=(0.0, 140.0), end=(0.0, 0.0), width=6.0, height=96.0),
    ]
    canvas.wall_sets.append(walls)
    canvas.rooms.append(
        _make_room([(0.0, 0.0), (160.0, 0.0), (160.0, 140.0), (0.0, 140.0)], name="Living")
    )
    sofa = Fixture(symbol_type="sofa", x=80.0, y=24.0, rotation=0.0)
    outlet = Fixture(symbol_type="outlet_duplex", x=80.0, y=6.0, rotation=0.0)
    switch = Fixture(symbol_type="switch_single", x=30.0, y=6.0, rotation=0.0)
    canvas.fixtures.extend([sofa, outlet, switch])

    issues = validate_project_layout_detailed(canvas)
    msgs = " | ".join(it.message.lower() for it in issues)
    assert "outlet" not in msgs
    assert "switch" not in msgs


def test_electrical_2d_cairo_rendering_rotations_and_thumbnails() -> None:
    """All 16 new symbols render cleanly across rotations and as 44x44 preview icons."""
    for sym in ELECTRICAL_AND_LIGHTING_NEW_SYMBOLS:
        # Preview thumbnail
        thumb = cairo.ImageSurface(cairo.FORMAT_ARGB32, 44, 44)
        cr_thumb = cairo.Context(thumb)
        cr_thumb.set_source_rgb(1.0, 1.0, 1.0)
        cr_thumb.paint()
        draw_fixture_preview_icon(cr_thumb, sym, 44.0, 44.0)
        buf = np.frombuffer(thumb.get_data(), dtype=np.uint8).reshape((44, 44, 4))
        assert np.any(buf[:, :, :3] != 255), f"{sym} thumbnail rendered blank"

        # Floor plan draw across all 4 cardinal rotations
        for rot in (0.0, 90.0, 180.0, 270.0):
            surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, 120, 120)
            cr = cairo.Context(surf)
            cr.set_source_rgb(1.0, 1.0, 1.0)
            cr.paint()
            fx = Fixture(symbol_type=sym, x=60.0, y=60.0, rotation=rot)
            draw_fixture_list(cr, [fx], zoom_transform=1.0)
            img = np.frombuffer(surf.get_data(), dtype=np.uint8).reshape((120, 120, 4))
            assert np.any(img[:, :, :3] != 255), f"{sym} rot={rot} rendered blank"


def test_fixture_browser_and_properties_widget_electrical_controls() -> None:
    """FixtureBrowserDialog filters electrical category and FixturePropertiesWidget keeps 1\" H."""
    gi.require_version("Gtk", "4.0")
    from gi.repository import Gtk
    from EstiSketch.Dialogs.fixture_browser import FixtureBrowserDialog
    from EstiSketch.Dialogs.properties_dock import FixturePropertiesWidget

    win = Gtk.Window()
    canvas = _canvas()
    picked: list[str] = []
    browser = FixtureBrowserDialog(win, canvas, on_selected=lambda sym: picked.append(sym))

    assert browser.cat_combo.set_active_id("electrical")
    assert len(browser._row_symbols) == 11
    assert "outlet_gfci" in browser._row_symbols.values()
    assert "electrical_panel" in browser._row_symbols.values()

    browser.cat_combo.set_active_id("all")
    for q, expected in (
        ("gfci", "outlet_gfci"),
        ("panel", "electrical_panel"),
        ("switch", "switch_single"),
        ("chandelier", "chandelier"),
    ):
        browser.search_entry.set_text(q)
        assert expected in browser._row_symbols.values()

    fl = Fixture(symbol_type="outlet_floor", x=50.0, y=50.0)
    assert fl.height == pytest.approx(1.0)
    widget = FixturePropertiesWidget()
    widget.canvas = canvas
    widget.set_fixtures([fl])
    assert widget.height_spin.get_value() == pytest.approx(1.0)
    assert fl.height == pytest.approx(1.0)
    browser.close()
    win.destroy()


def test_xml_roundtrip_sh3d_mapping_and_unit_mirroring(tmp_path: Path) -> None:
    """Electrical fixtures round-trip via XML, mirror across units, and resolve from SH3D."""
    assert _infer_fixture_symbol_type("GFCI Kitchen Receptacle", "", {}) == "outlet_gfci"
    assert _infer_fixture_symbol_type("Main Breaker Panel 200A", "", {}) == "electrical_panel"
    assert _infer_fixture_symbol_type("Ceiling Fan Light", "", {}) == "ceiling_fan"
    assert _infer_fixture_symbol_type("Dining Chandelier", "", {}) == "chandelier"
    assert _infer_fixture_symbol_type("Smoke Alarm", "", {}) == "smoke_detector"
    assert _infer_fixture_symbol_type("3-Way Switch", "", {}) == "switch_3way"

    canvas = _canvas()
    u1 = add_building_unit(canvas.building_units, name="Unit A")
    out = Fixture(symbol_type="outlet_gfci", x=20.0, y=10.0, rotation=0.0)
    fan = Fixture(symbol_type="ceiling_fan", x=80.0, y=60.0, rotation=0.0)
    assign_unit([out, fan], u1.id, canvas.building_units)
    canvas.fixtures.extend([out, fan])

    u2, cloned_count = duplicate_unit_mirrored(
        canvas, u1.id, axis="x", coord=120.0, name="Unit B"
    )
    assert cloned_count == 2
    mirrored_out = next(
        f for f in canvas.fixtures if f.symbol_type == "outlet_gfci" and unit_id_of(f) == u2.id
    )
    assert mirrored_out.x == pytest.approx(220.0)
    assert unit_id_of(mirrored_out) == u2.id

    xml_path = tmp_path / "electrical.xml"
    save_project(canvas, 800, 600, str(xml_path))
    restored = _canvas()
    open_project(restored, str(xml_path))
    syms = sorted(f.symbol_type for f in restored.fixtures)
    assert syms == ["ceiling_fan", "ceiling_fan", "outlet_gfci", "outlet_gfci"]


def test_native_rust_3d_meshing_all_electrical_symbols() -> None:
    """Native Rust 3D core meshes every electrical/lighting symbol with > 12 triangles."""
    if not native_3d.is_native_3d_available():
        pytest.skip(f"_native_3d not built: {native_3d.native_3d_load_error()}")

    for sym in ELECTRICAL_AND_LIGHTING_NEW_SYMBOLS:
        canvas = _canvas()
        fx = Fixture(symbol_type=sym, x=40.0, y=40.0)
        canvas.fixtures.append(fx)
        ir = build_scene_ir_from_canvas(canvas)
        eng = _native_3d.NativeSceneSession()
        summary = json.loads(eng.load_scene(ir.to_json()))
        assert summary["fixture_count"] == 1
        stats = json.loads(eng.mesh_stats_json())
        assert stats["part_count"] >= 1, f"{sym} produced 0 mesh parts"
        assert stats["triangle_count"] > 12, f"{sym} produced only {stats['triangle_count']} tris"
