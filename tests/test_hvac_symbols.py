"""Headless unit and integration tests for HVAC registers, diffusers, returns & controls."""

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

HVAC_NEW_SYMBOLS: tuple[str, ...] = (
    "hvac_supply_floor",
    "hvac_supply_ceiling",
    "hvac_supply_wall",
    "hvac_return_wall",
    "hvac_return_ceiling",
    "thermostat_wall",
    "mini_split_indoor",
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


def test_hvac_catalog_entries_flags_and_snap_helper() -> None:
    """All 7 new HVAC symbols exist under mechanical_utility with expected flags."""
    assert len(FIXTURE_CATALOG) >= 120
    for sym in HVAC_NEW_SYMBOLS:
        assert sym in FIXTURE_CATALOG
        assert FIXTURE_CATALOG[sym]["category"] == "mechanical_utility"
        fx = Fixture(symbol_type=sym, x=40.0, y=40.0)
        assert fx.is_upper is True
        assert fx.has_countertop is False

    for free_sym in ("hvac_supply_floor", "hvac_supply_ceiling", "hvac_return_ceiling"):
        assert fixture_skips_wall_snap(free_sym) is True

    for wall_sym in (
        "hvac_supply_wall",
        "hvac_return_wall",
        "thermostat_wall",
        "mini_split_indoor",
    ):
        assert fixture_skips_wall_snap(wall_sym) is False


def test_hvac_surface_resolution_and_wall_snapping() -> None:
    """Ceiling diffusers resolve room height, floor register resolves slab, wall units snap."""
    room_8 = _make_room([(0.0, 0.0), (160.0, 0.0), (160.0, 140.0), (0.0, 140.0)], height=96.0)
    room_9_slab = _make_room(
        [(200.0, 0.0), (360.0, 0.0), (360.0, 140.0), (200.0, 140.0)],
        height=108.0,
        is_slab=True,
        slab_thickness=4.0,
    )

    diff = Fixture(symbol_type="hvac_supply_ceiling", x=80.0, y=70.0)
    surf_d, base_d = resolve_fixture_surface(diff, [room_8, room_9_slab])
    assert surf_d == "ceiling"
    assert base_d == pytest.approx(0.0)
    assert diff.elevation == pytest.approx(96.0 - 2.0)

    creturn = Fixture(symbol_type="hvac_return_ceiling", x=280.0, y=70.0)
    surf_cr, base_cr = resolve_fixture_surface(creturn, [room_8, room_9_slab])
    assert surf_cr == "ceiling"
    assert base_cr == pytest.approx(4.0)
    assert creturn.elevation == pytest.approx(108.0 - 2.0)

    fsup = Fixture(symbol_type="hvac_supply_floor", x=280.0, y=90.0)
    surf_f, base_f = resolve_fixture_surface(fsup, [room_8, room_9_slab])
    assert surf_f == "slab"
    assert base_f == pytest.approx(4.0)

    stat = Fixture(symbol_type="thermostat_wall", x=50.0, y=6.0)
    surf_t, base_t = resolve_fixture_surface(stat, [room_8, room_9_slab])
    assert surf_t == "wall"
    assert base_t == pytest.approx(0.0)
    assert stat.elevation == pytest.approx(60.0)

    canvas = _canvas()
    north_wall = Wall(start=(0.0, 0.0), end=(160.0, 0.0), width=6.0, height=96.0)
    canvas.wall_sets.append([north_wall])
    canvas.rooms.append(room_8)

    for wall_sym, expected_y in (
        ("thermostat_wall", 6.0),
        ("hvac_return_wall", 5.0),
        ("mini_split_indoor", 7.5),
    ):
        canvas.active_fixture_type = wall_sym
        prev = canvas._build_fixture_preview(60.0, 14.0)
        assert prev.y == pytest.approx(expected_y)
        assert prev.rotation == pytest.approx(0.0)

    canvas.active_fixture_type = "hvac_supply_floor"
    prev_fl = canvas._build_fixture_preview(60.0, 16.0)
    assert prev_fl.x == pytest.approx(60.0)
    assert prev_fl.y == pytest.approx(16.0)

    canvas.active_fixture_type = "hvac_supply_ceiling"
    prev_ceil = canvas._build_fixture_preview(70.0, 20.0)
    assert prev_ceil.x == pytest.approx(70.0)
    assert prev_ceil.y == pytest.approx(20.0)

    # Single-fixture drag keeps floor supply free instead of snapping to wall
    canvas.dragging_fixture = Fixture(symbol_type="hvac_supply_floor", x=60.0, y=16.0)
    canvas.dragging_fixture_start_pos = (60.0, 16.0, 0.0)
    canvas.drag_start_x = 120.0
    canvas.drag_start_y = 32.0
    canvas.fixture_drag_start_model = (60.0, 16.0)
    canvas.on_drag_update(None, 0.0, -8.0)
    assert canvas.dragging_fixture.y == pytest.approx(12.0)


def test_hvac_symbols_no_floor_collision_issues() -> None:
    """Upper-mounted HVAC registers and controls do not trigger floor collision errors."""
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
    canvas.fixtures.extend(
        [
            Fixture(symbol_type="sofa", x=80.0, y=24.0, rotation=0.0),
            Fixture(symbol_type="hvac_supply_floor", x=80.0, y=12.0, rotation=0.0),
            Fixture(symbol_type="thermostat_wall", x=30.0, y=6.0, rotation=0.0),
            Fixture(symbol_type="hvac_return_wall", x=120.0, y=5.0, rotation=0.0),
            Fixture(symbol_type="mini_split_indoor", x=80.0, y=7.5, rotation=0.0),
        ]
    )
    issues = validate_project_layout_detailed(canvas)
    msgs = " | ".join(it.message.lower() for it in issues)
    for token in ("hvac", "thermostat", "mini_split", "supply", "return"):
        assert token not in msgs


def test_hvac_2d_cairo_rendering_rotations_and_thumbnails() -> None:
    """All 7 HVAC symbols render cleanly across rotations and as 44x44 thumbnails."""
    for sym in HVAC_NEW_SYMBOLS:
        thumb = cairo.ImageSurface(cairo.FORMAT_ARGB32, 44, 44)
        cr_thumb = cairo.Context(thumb)
        cr_thumb.set_source_rgb(1.0, 1.0, 1.0)
        cr_thumb.paint()
        draw_fixture_preview_icon(cr_thumb, sym, 44.0, 44.0)
        buf = np.frombuffer(thumb.get_data(), dtype=np.uint8).reshape((44, 44, 4))
        assert np.any(buf[:, :, :3] != 255), f"{sym} thumbnail rendered blank"

        for rot in (0.0, 90.0, 180.0, 270.0):
            surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, 140, 140)
            cr = cairo.Context(surf)
            cr.set_source_rgb(1.0, 1.0, 1.0)
            cr.paint()
            fx = Fixture(symbol_type=sym, x=70.0, y=70.0, rotation=rot)
            draw_fixture_list(cr, [fx], zoom_transform=1.0)
            img = np.frombuffer(surf.get_data(), dtype=np.uint8).reshape((140, 140, 4))
            assert np.any(img[:, :, :3] != 255), f"{sym} rot={rot} rendered blank"


def test_fixture_browser_and_properties_widget_hvac_controls() -> None:
    """FixtureBrowserDialog filters HVAC & Mechanical (10 items) and preserves 1\" H."""
    gi.require_version("Gtk", "4.0")
    from gi.repository import Gtk
    from EstiSketch.Dialogs.fixture_browser import FixtureBrowserDialog
    from EstiSketch.Dialogs.properties_dock import FixturePropertiesWidget

    win = Gtk.Window()
    canvas = _canvas()
    browser = FixtureBrowserDialog(win, canvas)

    assert browser.cat_combo.set_active_id("mechanical_utility")
    assert len(browser._row_symbols) == 10
    for sym in HVAC_NEW_SYMBOLS:
        assert sym in browser._row_symbols.values()

    browser.cat_combo.set_active_id("all")
    for q, expected in (
        ("thermostat", "thermostat_wall"),
        ("diffuser", "hvac_supply_ceiling"),
        ("return", "hvac_return_wall"),
        ("mini-split", "mini_split_indoor"),
        ("register", "hvac_supply_floor"),
    ):
        browser.search_entry.set_text(q)
        assert expected in browser._row_symbols.values()

    fl = Fixture(symbol_type="hvac_supply_floor", x=50.0, y=50.0)
    assert fl.height == pytest.approx(1.0)
    widget = FixturePropertiesWidget()
    widget.canvas = canvas
    widget.set_fixtures([fl])
    assert widget.height_spin.get_value() == pytest.approx(1.0)
    assert fl.height == pytest.approx(1.0)
    browser.close()
    win.destroy()


def test_hvac_xml_roundtrip_sh3d_mapping_and_unit_mirroring(tmp_path: Path) -> None:
    """HVAC symbols round-trip via XML, mirror across units, and resolve from SH3D."""
    assert _infer_fixture_symbol_type("Smart Thermostat", "", {}) == "thermostat_wall"
    assert _infer_fixture_symbol_type("Ceiling Supply Diffuser", "", {}) == "hvac_supply_ceiling"
    assert _infer_fixture_symbol_type("Wall Return Air Grille", "", {}) == "hvac_return_wall"
    assert _infer_fixture_symbol_type("Floor Supply Register", "", {}) == "hvac_supply_floor"
    assert _infer_fixture_symbol_type("Mini-Split Indoor Head", "", {}) == "mini_split_indoor"

    canvas = _canvas()
    u1 = add_building_unit(canvas.building_units, name="Unit A")
    stat = Fixture(symbol_type="thermostat_wall", x=30.0, y=10.0, rotation=0.0)
    diff = Fixture(symbol_type="hvac_supply_ceiling", x=70.0, y=60.0, rotation=0.0)
    assign_unit([stat, diff], u1.id, canvas.building_units)
    canvas.fixtures.extend([stat, diff])

    u2, cloned_count = duplicate_unit_mirrored(
        canvas, u1.id, axis="x", coord=120.0, name="Unit B"
    )
    assert cloned_count == 2
    mirrored_stat = next(
        f for f in canvas.fixtures if f.symbol_type == "thermostat_wall" and unit_id_of(f) == u2.id
    )
    assert mirrored_stat.x == pytest.approx(210.0)
    assert unit_id_of(mirrored_stat) == u2.id

    xml_path = tmp_path / "hvac.xml"
    save_project(canvas, 800, 600, str(xml_path))
    restored = _canvas()
    open_project(restored, str(xml_path))
    syms = sorted(f.symbol_type for f in restored.fixtures)
    assert syms == [
        "hvac_supply_ceiling",
        "hvac_supply_ceiling",
        "thermostat_wall",
        "thermostat_wall",
    ]


def test_native_rust_3d_meshing_all_hvac_symbols() -> None:
    """Native Rust 3D core meshes every new HVAC symbol with > 12 triangles."""
    if not native_3d.is_native_3d_available():
        pytest.skip(f"_native_3d not built: {native_3d.native_3d_load_error()}")

    for sym in HVAC_NEW_SYMBOLS:
        canvas = _canvas()
        canvas.fixtures.append(Fixture(symbol_type=sym, x=40.0, y=40.0))
        ir = build_scene_ir_from_canvas(canvas)
        eng = _native_3d.NativeSceneSession()
        summary = json.loads(eng.load_scene(ir.to_json()))
        assert summary["fixture_count"] == 1
        stats = json.loads(eng.mesh_stats_json())
        assert stats["part_count"] >= 1, f"{sym} produced 0 mesh parts"
        assert stats["triangle_count"] > 12, f"{sym} produced only {stats['triangle_count']} tris"
