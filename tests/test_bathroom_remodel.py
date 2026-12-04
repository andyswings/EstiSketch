"""Headless regression tests for the 7 bathroom_remodel sample XML projects."""

from __future__ import annotations

import os
import sys
from types import SimpleNamespace

import cairo
import gi
import pytest

gi.require_version("Gdk", "4.0")
gi.require_version("Gtk", "4.0")

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "../src")))

from EstiSketch.Canvas.canvas_area import CanvasArea  # noqa: E402
from EstiSketch.blender_bridge import estisketch_to_hb5 as bridge  # noqa: E402
from EstiSketch.config import DEFAULT_SETTINGS  # noqa: E402
from EstiSketch.geometry.design_checks import validate_project_layout_detailed  # noqa: E402
from EstiSketch.geometry.room_holes import polygon_area  # noqa: E402
from EstiSketch.project_io import open_project  # noqa: E402
from EstiSketch.scene_ir.builder import build_scene_ir_from_xml  # noqa: E402

PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
BATH_DIR = os.path.join(PROJECT_ROOT, "examples", "bathroom_remodel")

BATH_SPECS: list[tuple[str, list[str], bool]] = [
    (
        "00_existing_bathroom.xml",
        [
            "vanity_double",
            "bathtub",
            "shower_square",
            "toilet",
            "wall_sconce",
            "wall_sconce",
            "recessed_light",
            "recessed_light",
            "recessed_light",
            "recessed_light_wet",
            "exhaust_fan",
        ],
        False,
    ),
    (
        "01_option1_dry_window_open.xml",
        [
            "vanity_double",
            "tall_pantry",
            "base_drawer_cabinet",
            "shower_square",
            "toilet",
            "wall_sconce",
            "wall_sconce",
            "recessed_light",
            "recessed_light",
            "recessed_light",
            "recessed_light_wet",
            "recessed_light_wet",
            "exhaust_fan",
        ],
        False,
    ),
    (
        "02_option2_partitioned_spa_shower.xml",
        [
            "vanity_double",
            "tall_pantry",
            "base_drawer_cabinet",
            "toilet",
            "shower_square",
            "wall_sconce",
            "wall_sconce",
            "recessed_light",
            "recessed_light",
            "recessed_light",
            "recessed_light",
            "recessed_light_wet",
            "recessed_light_wet",
            "exhaust_fan",
        ],
        False,
    ),
    (
        "03_option3_bcd_shower_linen_wall.xml",
        [
            "vanity_double",
            "tall_pantry",
            "shower_square",
            "tall_pantry",
            "toilet",
            "wall_sconce",
            "wall_sconce",
            "recessed_light",
            "recessed_light",
            "recessed_light",
            "recessed_light_wet",
            "recessed_light_wet",
            "exhaust_fan",
        ],
        True,
    ),
    (
        "04_option4_cd_vanity_bcd_shower.xml",
        [
            "base_drawer_cabinet",
            "tall_pantry",
            "shower_square",
            "vanity_double",
            "toilet",
            "wall_sconce",
            "wall_sconce",
            "recessed_light",
            "recessed_light",
            "recessed_light",
            "recessed_light_wet",
            "recessed_light_wet",
            "exhaust_fan",
        ],
        True,
    ),
    (
        "05_option5_de_vanity_bcd_shower.xml",
        [
            "base_drawer_cabinet",
            "tall_pantry",
            "shower_square",
            "vanity_double",
            "toilet",
            "wall_sconce",
            "wall_sconce",
            "recessed_light",
            "recessed_light",
            "recessed_light",
            "recessed_light",
            "recessed_light_wet",
            "recessed_light_wet",
            "exhaust_fan",
        ],
        True,
    ),
    (
        "06_option6_bc_vanity_cde_shower.xml",
        [
            "base_drawer_cabinet",
            "vanity_double",
            "base_cabinet",
            "shower_square",
            "toilet",
            "wall_sconce",
            "wall_sconce",
            "recessed_light",
            "recessed_light",
            "recessed_light",
            "recessed_light_wet",
            "recessed_light_wet",
            "exhaust_fan",
        ],
        False,
    ),
]


def _make_canvas() -> CanvasArea:
    """Create a headless ``CanvasArea`` with default settings."""
    return CanvasArea(SimpleNamespace(**DEFAULT_SETTINGS))


def _fx_aabb(fx: object) -> tuple[float, float, float, float]:
    """Return 2D axis-aligned bounding box ``(min_x, min_y, max_x, max_y)`` in inches."""
    pts = fx.world_corners(include_overhang=False)
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    return (min(xs), min(ys), max(xs), max(ys))


@pytest.mark.parametrize("filename,expected_symbols,_wet_win", BATH_SPECS)
def test_bathroom_remodel_loads_with_native_fixtures(
    filename: str,
    expected_symbols: list[str],
    _wet_win: bool,
) -> None:
    """Verify every bathroom remodel sample uses native fixtures without raw drafting shapes."""
    path = os.path.join(BATH_DIR, filename)
    assert os.path.isfile(path), f"Missing bathroom sample XML: {path}"

    canvas = _make_canvas()
    open_project(canvas, path)

    assert len(canvas.levels) == 1
    assert len(canvas.layers) == 4
    assert len(canvas.rooms) == 1

    room = canvas.rooms[0]
    assert polygon_area(room.points) / 144.0 == pytest.approx(105.0, abs=0.05)
    assert room.is_slab is True
    assert room.floor_type == "tile"
    assert room.floor_pattern == "tile_12"

    assert len(canvas.doors) >= 1
    assert all(wall is not None for wall, _d, _r in canvas.doors)
    assert len(canvas.windows) == 1
    assert all(wall is not None for wall, _w, _r in canvas.windows)

    actual_symbols = [fx.symbol_type for fx in canvas.fixtures]
    assert actual_symbols == expected_symbols
    assert all(fx.base_elevation == pytest.approx(4.0) for fx in canvas.fixtures)

    for fx in canvas.fixtures:
        if fx.symbol_type in ("recessed_light", "recessed_light_wet"):
            assert fx.elevation == pytest.approx(94.0)
        elif fx.symbol_type == "exhaust_fan":
            assert fx.elevation == pytest.approx(93.5)
        elif fx.symbol_type == "wall_sconce":
            assert fx.elevation == pytest.approx(68.0)

    protected_layer_ids = {
        ly.id for ly in canvas.layers
        if ly.name in ("Fixtures & Millwork", "Electrical & Ventilation")
    }
    for pset in canvas.polyline_sets:
        for pl in pset:
            assert pl.layer_id not in protected_layer_ids
    for circle in canvas.circles:
        assert circle.layer_id not in protected_layer_ids
    for arc in canvas.arcs:
        assert arc.layer_id not in protected_layer_ids


def test_existing_bathroom_shower_rotation_and_alcove() -> None:
    """Verify ``00_existing_bathroom.xml`` orients the 32\"x42\" shower into the SE alcove."""
    canvas = _make_canvas()
    open_project(canvas, os.path.join(BATH_DIR, "00_existing_bathroom.xml"))

    shower = next(fx for fx in canvas.fixtures if fx.symbol_type == "shower_square")
    assert shower.rotation == pytest.approx(90.0)
    assert shower.width == pytest.approx(42.0)
    assert shower.depth == pytest.approx(32.0)
    assert _fx_aabb(shower) == pytest.approx((136.0, 66.0, 168.0, 108.0))

    alcove_wall = canvas.wall_sets[3][0]
    assert alcove_wall.start == pytest.approx((136.0, 63.0))
    assert alcove_wall.end == pytest.approx((170.25, 63.0))


@pytest.mark.parametrize("filename,_syms,wet_window", BATH_SPECS)
def test_bathroom_remodel_layout_design_checks(
    filename: str,
    _syms: list[str],
    wet_window: bool,
) -> None:
    """Verify zero fixture overlaps and clean layout checks (except intentional wet windows)."""
    canvas = _make_canvas()
    open_project(canvas, os.path.join(BATH_DIR, filename))

    for i in range(len(canvas.fixtures)):
        a = canvas.fixtures[i]
        az0, az1 = float(a.elevation), float(a.elevation) + float(a.height)
        ax0, ay0, ax1, ay1 = _fx_aabb(a)
        for j in range(i + 1, len(canvas.fixtures)):
            b = canvas.fixtures[j]
            bz0, bz1 = float(b.elevation), float(b.elevation) + float(b.height)
            if min(az1, bz1) - max(az0, bz0) <= 0.5:
                continue
            bx0, by0, bx1, by1 = _fx_aabb(b)
            ox = min(ax1, bx1) - max(ax0, bx0)
            oy = min(ay1, by1) - max(ay0, by0)
            assert ox <= 0.5 or oy <= 0.5

    issues = validate_project_layout_detailed(canvas)
    unexpected = [
        iss for iss in issues
        if not (wet_window and iss.category == "Window Obstruction")
    ]
    assert unexpected == [], "\n".join(iss.message for iss in unexpected)


@pytest.mark.parametrize("filename,_syms,_wet_win", BATH_SPECS)
def test_bathroom_remodel_bridge_scene_ir_and_cairo_render(
    filename: str,
    _syms: list[str],
    _wet_win: bool,
) -> None:
    """Verify XML parsing, 3D SceneIR building, and headless 2D Cairo rendering."""
    path = os.path.join(BATH_DIR, filename)
    canvas = _make_canvas()
    open_project(canvas, path)

    parsed = bridge.parse_estisketch_xml(path)
    assert len(parsed.levels) == 1
    assert len(parsed.walls) == sum(len(ws) for ws in canvas.wall_sets)
    assert len(parsed.rooms) == 1
    assert len(parsed.doors) == len(canvas.doors)
    assert len(parsed.windows) == len(canvas.windows)
    assert len(parsed.fixtures) == len(canvas.fixtures)

    scene_ir = build_scene_ir_from_xml(path)
    assert len(scene_ir.walls) > 0
    assert len(scene_ir.fixtures) == len(canvas.fixtures)

    surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, 800, 600)
    cr = cairo.Context(surf)
    canvas.zoom = 2.0
    canvas.draw_scene(cr, 800, 600, printing=False)
    canvas.draw_scene(cr, 800, 600, printing=True)
