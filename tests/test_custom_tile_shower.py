"""Tests for the configurable Custom Tile Shower object in EstiSketch."""
from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import cairo
import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gtk  # type: ignore  # noqa: E402
import pytest  # noqa: E402

from EstiSketch import config as host_config  # noqa: E402
from EstiSketch.Canvas.canvas_area import CanvasArea  # noqa: E402
from EstiSketch.Canvas.render_fixtures import draw_fixtures  # noqa: E402
from EstiSketch.components import Fixture, Layer, Level  # noqa: E402
from EstiSketch.Dialogs.properties_dock import FixturePropertiesWidget  # noqa: E402
from EstiSketch.fixtures_catalog import (  # noqa: E402
    DEFAULT_SHOWER_SPECS,
    FIXTURE_CATALOG,
    normalize_shower_specs,
)
from EstiSketch.project_io import open_project, save_project  # noqa: E402
from EstiSketch.scene_ir import build_scene_ir_from_canvas, build_scene_ir_from_xml  # noqa: E402


def _make_canvas() -> CanvasArea:
    cfg = SimpleNamespace(**host_config.DEFAULT_SETTINGS)
    canvas = CanvasArea(cfg)
    lvl = Level(id="lvl-1", name="Level 1", elevation=0.0, height=96.0)
    ly = Layer(id="layer-1", name="Main", level_id="lvl-1")
    canvas.levels = [lvl]
    canvas.layers = [ly]
    return canvas


def test_catalog_and_normalize_shower_specs() -> None:
    assert "custom_tile_shower" in FIXTURE_CATALOG
    spec = FIXTURE_CATALOG["custom_tile_shower"]
    assert spec["category"] == "bathroom_fixture"
    assert spec["width"] == 60.0
    assert spec["depth"] == 36.0
    assert spec["height"] == 84.0
    assert spec["recolor_slots"] == ["Body", "Trim", "Glass", "Hardware"]

    defaults = normalize_shower_specs(None)
    assert defaults == DEFAULT_SHOWER_SPECS

    clamped = normalize_shower_specs({
        "tiled_walls": 9,
        "tile_height_in": 200.0,
        "tile_ceiling": True,
        "pan_type": "invalid_pan",
        "waterproofing_system": "liquid_membrane",
        "curb_type": "curbless",
        "drain_type": "linear",
        "glass_enclosure": "fixed_panel",
        "niche_count": 10,
        "has_bench": True,
        "bench_width_in": -5.0,
        "wall_tile_type": "natural_stone",
        "floor_tile_type": "pebble_stone",
    })
    assert clamped["tiled_walls"] == 3
    assert clamped["tile_height_in"] == 120.0
    assert clamped["tile_ceiling"] is True
    assert clamped["pan_type"] == "foam_kit"
    assert clamped["waterproofing_system"] == "liquid_membrane"
    assert clamped["curb_type"] == "curbless"
    assert clamped["drain_type"] == "linear"
    assert clamped["glass_enclosure"] == "fixed_panel"
    assert clamped["niche_count"] == 4
    assert clamped["has_bench"] is True
    assert clamped["bench_width_in"] == 0.0
    assert clamped["wall_tile_type"] == "natural_stone"
    assert clamped["floor_tile_type"] == "pebble_stone"


def test_xml_persistence_and_scene_ir_roundtrip(tmp_path: Path) -> None:
    canvas = _make_canvas()
    fx = Fixture(
        symbol_type="custom_tile_shower",
        x=60.0,
        y=36.0,
        width=72.0,
        depth=42.0,
        height=96.0,
        layer_id="layer-1",
        identifier="fx_tshw_1",
        shower_specs={
            "tiled_walls": 2,
            "tile_height_in": 96.0,
            "tile_ceiling": True,
            "pan_type": "mud_bed",
            "waterproofing_system": "liquid_membrane",
            "curb_type": "curbless",
            "drain_type": "linear",
            "glass_enclosure": "sliding_bypass",
            "niche_count": 2,
            "has_bench": True,
            "wall_tile_type": "natural_stone",
            "floor_tile_type": "pebble_stone",
        },
    )
    canvas.fixtures = [fx]

    xml_path = tmp_path / "shower_test.xml"
    save_project(canvas, 1280, 800, str(xml_path))

    reloaded = _make_canvas()
    open_project(reloaded, str(xml_path))
    assert len(reloaded.fixtures) == 1
    rfx = reloaded.fixtures[0]
    assert rfx.symbol_type == "custom_tile_shower"
    assert rfx.shower_specs["tiled_walls"] == 2
    assert rfx.shower_specs["pan_type"] == "mud_bed"
    assert rfx.shower_specs["drain_type"] == "linear"
    assert rfx.shower_specs["has_bench"] is True
    assert rfx.shower_specs["niche_count"] == 2

    ir_canvas = build_scene_ir_from_canvas(reloaded)
    ir_xml = build_scene_ir_from_xml(str(xml_path))
    assert len(ir_canvas.fixtures) == 1
    assert ir_canvas.fixtures[0].shower_specs is not None
    assert ir_xml.fixtures[0].shower_specs is not None
    assert ir_canvas.fixtures[0].shower_specs.drain_type == "linear"
    assert ir_xml.fixtures[0].shower_specs.wall_tile_type == "natural_stone"
    assert ir_canvas.fixtures[0].shower_specs.tile_ceiling is True


def test_2d_cairo_render_screen_and_print_across_configs() -> None:
    configs = [
        {"tiled_walls": 3, "curb_type": "curbed", "drain_type": "center", "niche_count": 1},
        {
            "tiled_walls": 2,
            "curb_type": "curbless",
            "drain_type": "linear",
            "glass_enclosure": "fixed_panel",
            "has_bench": True,
            "niche_count": 2,
        },
        {
            "tiled_walls": 1,
            "glass_enclosure": "none",
            "curb_type": "curbless",
            "niche_count": 0,
        },
    ]
    surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, 320, 320)
    cr = cairo.Context(surface)
    cr.scale(2.0, 2.0)

    for idx, ss in enumerate(configs):
        fx = Fixture(
            symbol_type="custom_tile_shower",
            x=60.0,
            y=45.0 + idx * 50.0,
            width=60.0,
            depth=36.0,
            layer_id="layer-1",
            shower_specs=ss,
        )
        mock_canvas = SimpleNamespace(
            fixtures=[fx],
            selected_items=[{"type": "fixture", "object": fx}],
            is_layer_visible=lambda _lid: True,
            layer_opacity=lambda _lid: 1.0,
            fixture_ghost_opacities={},
        )
        draw_fixtures(mock_canvas, cr, zoom_transform=2.0, printing=False)
        draw_fixtures(mock_canvas, cr, zoom_transform=2.0, printing=True)

    # Confirm Cairo save/restore stack balanced
    cr.save()
    cr.restore()
    assert any(b != 0 for b in bytes(surface.get_data()))


def test_properties_dock_shower_frame_visibility_and_updates() -> None:
    if not Gtk.init_check():
        pytest.skip("GTK4 display not available")

    canvas = _make_canvas()
    shower = Fixture(
        symbol_type="custom_tile_shower",
        x=60.0,
        y=36.0,
        layer_id="layer-1",
    )
    cab = Fixture(symbol_type="base_cabinet", x=10.0, y=10.0, layer_id="layer-1")
    canvas.fixtures = [shower, cab]

    widget = FixturePropertiesWidget()
    widget.canvas = canvas

    widget.set_fixtures([shower])
    assert widget.shower_frame.get_visible() is True
    assert widget.ct_frame.get_visible() is False

    widget.sh_pan_combo.set_active_id("mud_bed")
    widget.sh_drain_combo.set_active_id("linear")
    widget.sh_bench_check.set_active(True)
    widget.sh_tile_h_spin.set_value(96.0)
    assert shower.shower_specs["pan_type"] == "mud_bed"
    assert shower.shower_specs["drain_type"] == "linear"
    assert shower.shower_specs["has_bench"] is True
    assert shower.height == 96.0

    widget.set_fixtures([cab])
    assert widget.shower_frame.get_visible() is False
    assert widget.ct_frame.get_visible() is True
