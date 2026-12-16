"""Headless unit tests for per-room Ceiling Types in 2D, UI, XML, SceneIR, and 3D."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from EstiSketch import config, native_3d
from EstiSketch.Canvas.canvas_area import CanvasArea
from EstiSketch.Dialogs.properties_dock import PropertiesDock
from EstiSketch.components import Column, Layer, Level, Room
from EstiSketch.geometry.ceilings import (
    compute_2d_ceiling_overlay,
    compute_tray_inner_polygon,
    compute_vaulted_ceiling_facets_3d,
    effective_dropped_height,
    normalize_ceiling_type,
    normalize_vault_direction,
)
from EstiSketch.project_io import open_project, save_project
from EstiSketch.roof_components import Roof
from EstiSketch.scene_ir import (
    INCH_TO_M,
    build_scene_ir_from_canvas,
    build_scene_ir_from_xml,
)


def _make_canvas() -> CanvasArea:
    cfg = SimpleNamespace(**config.DEFAULT_SETTINGS)
    return CanvasArea(cfg)


def test_ceiling_geometry_dropped_tray_and_vaulted_modes() -> None:
    assert normalize_ceiling_type("VAULTED") == "vaulted"
    assert normalize_ceiling_type("unknown") == "flat"
    assert normalize_vault_direction("SINGLE_SLOPE") == "single_slope"
    assert normalize_vault_direction("bogus") == "auto"
    assert effective_dropped_height(96.0, 14.0) == pytest.approx(82.0)
    assert effective_dropped_height(96.0, 80.0) == pytest.approx(48.0)

    pts = [(0.0, 0.0), (240.0, 0.0), (240.0, 120.0), (0.0, 120.0)]

    # Vaulted: auto ridge picks X (240 > 120), sloping across Y (120" span -> 60" half span)
    facets, gable_walls = compute_vaulted_ceiling_facets_3d(
        pts,
        base_z=96.0,
        pitch_rise=4.0,
        direction="auto",
        flat_peak_width=0.0,
    )
    assert len(facets) == 2
    assert len(gable_walls) >= 2
    peak_z = max(pt[2] for poly in facets for pt in poly)
    assert peak_z == pytest.approx(96.0 + 60.0 * (4.0 / 12.0))

    # Flat-peak vaulted room emits 3 sloped/flat ceiling pieces
    trap_facets, trap_gables = compute_vaulted_ceiling_facets_3d(
        pts,
        base_z=96.0,
        pitch_rise=6.0,
        direction="x",
        flat_peak_width=24.0,
    )
    assert len(trap_facets) == 3
    assert len(trap_gables) >= 2
    assert max(pt[2] for poly in trap_facets for pt in poly) == pytest.approx(
        96.0 + 48.0 * (6.0 / 12.0)
    )

    # Single-slope vault rises linearly from min Y to max Y
    mono_facets, mono_gables = compute_vaulted_ceiling_facets_3d(
        pts,
        base_z=96.0,
        pitch_rise=3.0,
        direction="single_slope",
    )
    assert len(mono_facets) == 1
    assert len(mono_gables) >= 3
    assert max(pt[2] for pt in mono_facets[0]) == pytest.approx(96.0 + 120.0 * (3.0 / 12.0))

    # Tray inner inset polygon + narrow room fallback
    inner = compute_tray_inner_polygon(pts, 24.0)
    assert len(inner) == 4
    xs = [p[0] for p in inner]
    ys = [p[1] for p in inner]
    assert min(xs) == pytest.approx(24.0)
    assert max(xs) == pytest.approx(216.0)
    assert min(ys) == pytest.approx(24.0)
    assert max(ys) == pytest.approx(96.0)
    narrow_tray = compute_tray_inner_polygon(
        [(0.0, 0.0), (40.0, 0.0), (40.0, 40.0), (0.0, 40.0)], 24.0
    )
    assert narrow_tray == []

    # 2D ceiling overlays
    rm = Room(points=pts, height=96.0)
    rm.ceiling_type = "vaulted"
    segs, poly = compute_2d_ceiling_overlay(rm)
    assert len(segs) == 1
    assert poly == []
    assert segs[0][0][1] == pytest.approx(60.0)
    assert segs[0][1][1] == pytest.approx(60.0)

    rm.ceiling_type = "tray"
    rm.tray_border_width = 24.0
    segs_t, poly_t = compute_2d_ceiling_overlay(rm)
    assert segs_t == []
    assert len(poly_t) == 4


def test_xml_roundtrip_all_ceiling_types_and_legacy_defaults(tmp_path: Path) -> None:
    canvas = _make_canvas()
    layer_id = canvas.layers[0].id
    types = [
        ("flat", 12.0, 4.0, "auto", 0.0, 24.0),
        ("dropped", 18.0, 4.0, "auto", 0.0, 24.0),
        ("vaulted", 12.0, 6.0, "y", 18.0, 24.0),
        ("tray", 10.0, 4.0, "auto", 0.0, 30.0),
        ("cathedral", 12.0, 4.0, "auto", 0.0, 24.0),
        ("none", 12.0, 4.0, "auto", 0.0, 24.0),
    ]
    for idx, (ct, drop, vp, vdir, vpeak, tbw) in enumerate(types):
        rm = Room(
            points=[(0.0, 0.0), (144.0, 0.0), (144.0, 120.0), (0.0, 120.0)],
            height=96.0,
            identifier=f"rm_{idx}",
            layer_id=layer_id,
        )
        rm.ceiling_type = ct
        rm.ceiling_drop = drop
        rm.vault_pitch = vp
        rm.vault_direction = vdir
        rm.vault_flat_peak = vpeak
        rm.tray_border_width = tbw
        canvas.rooms.append(rm)

    xml_path = tmp_path / "all_ceilings.xml"
    save_project(canvas, 800, 600, str(xml_path))

    loaded = _make_canvas()
    open_project(loaded, str(xml_path))
    by_id = {r.identifier: r for r in loaded.rooms}
    assert by_id["rm_0"].ceiling_type == "flat"
    assert by_id["rm_1"].ceiling_type == "dropped"
    assert by_id["rm_1"].ceiling_drop == pytest.approx(18.0)
    assert by_id["rm_2"].ceiling_type == "vaulted"
    assert by_id["rm_2"].vault_pitch == pytest.approx(6.0)
    assert by_id["rm_2"].vault_direction == "y"
    assert by_id["rm_2"].vault_flat_peak == pytest.approx(18.0)
    assert by_id["rm_3"].ceiling_type == "tray"
    assert by_id["rm_3"].ceiling_drop == pytest.approx(10.0)
    assert by_id["rm_3"].tray_border_width == pytest.approx(30.0)
    assert by_id["rm_4"].ceiling_type == "cathedral"
    assert by_id["rm_5"].ceiling_type == "none"

    ir_xml = build_scene_ir_from_xml(str(xml_path))
    assert len(ir_xml.rooms) == 6


def test_properties_dock_ceiling_controls_and_contextual_visibility() -> None:
    cfg = SimpleNamespace(**config.DEFAULT_SETTINGS)
    canvas = CanvasArea(cfg)
    dock = PropertiesDock(canvas, cfg)
    rm = Room(
        points=[(0.0, 0.0), (180.0, 0.0), (180.0, 120.0), (0.0, 120.0)],
        height=96.0,
        identifier="rm_ui",
        layer_id=canvas.layers[0].id,
    )
    canvas.rooms.append(rm)
    dock.room_page.set_room(rm)

    assert dock.room_page.ceiling_type_combo.get_active_id() == "flat"
    assert dock.room_page.ceiling_params_box.get_visible() is False

    dock.room_page.ceiling_type_combo.set_active_id("dropped")
    assert rm.ceiling_type == "dropped"
    assert dock.room_page.ceiling_params_box.get_visible() is True
    assert dock.room_page.ceiling_drop_row.get_visible() is True
    assert dock.room_page.tray_border_row.get_visible() is False
    assert dock.room_page.vault_pitch_row.get_visible() is False

    dock.room_page.ceiling_drop_spin.set_value(16.0)
    assert rm.ceiling_drop == pytest.approx(16.0)

    dock.room_page.ceiling_type_combo.set_active_id("tray")
    assert rm.ceiling_type == "tray"
    assert dock.room_page.tray_border_row.get_visible() is True
    dock.room_page.tray_border_spin.set_value(30.0)
    assert rm.tray_border_width == pytest.approx(30.0)

    dock.room_page.ceiling_type_combo.set_active_id("vaulted")
    assert rm.ceiling_type == "vaulted"
    assert dock.room_page.vault_pitch_row.get_visible() is True
    assert dock.room_page.vault_dir_row.get_visible() is True
    assert dock.room_page.vault_peak_row.get_visible() is True
    dock.room_page.vault_pitch_spin.set_value(5.0)
    dock.room_page.vault_dir_combo.set_active_id("y")
    dock.room_page.vault_peak_spin.set_value(12.0)
    assert rm.vault_pitch == pytest.approx(5.0)
    assert rm.vault_direction == "y"
    assert rm.vault_flat_peak == pytest.approx(12.0)


def test_scene_ir_native_3d_vaulted_dropped_tray_and_roof_clamp(tmp_path: Path) -> None:
    canvas = _make_canvas()
    layer_id = canvas.layers[0].id

    rm_drop = Room(
        points=[(0.0, 0.0), (144.0, 0.0), (144.0, 120.0), (0.0, 120.0)],
        height=96.0,
        identifier="rm_drop",
        layer_id=layer_id,
    )
    rm_drop.ceiling_type = "dropped"
    rm_drop.ceiling_drop = 12.0

    rm_tray = Room(
        points=[(200.0, 0.0), (380.0, 0.0), (380.0, 144.0), (200.0, 144.0)],
        height=96.0,
        identifier="rm_tray",
        layer_id=layer_id,
    )
    rm_tray.ceiling_type = "tray"
    rm_tray.ceiling_drop = 10.0
    rm_tray.tray_border_width = 24.0

    rm_vault = Room(
        points=[(0.0, 200.0), (240.0, 200.0), (240.0, 320.0), (0.0, 320.0)],
        height=96.0,
        identifier="rm_vault",
        layer_id=layer_id,
    )
    rm_vault.ceiling_type = "vaulted"
    rm_vault.vault_pitch = 4.0
    rm_vault.vault_direction = "auto"

    # Put a low gable roof over rm_vault to test roof clamping, and a post in rm_drop
    low_roof = Roof(
        identifier="roof_low",
        layer_id=layer_id,
        roof_type="gable",
        pitch_rise=6.0,
        pitch_run=12.0,
        overhang=12.0,
        eave_height=96.0,
        eave_lines=[((-12.0, -12.0), (252.0, -12.0)), ((252.0, 132.0), (-12.0, 132.0))],
        ridge_lines=[((-12.0, 60.0), (252.0, 60.0))],
        outline_points=[(-12.0, -12.0), (252.0, -12.0), (252.0, 132.0), (-12.0, 132.0)],
    )
    drop_col = Column(
        x=72.0,
        y=60.0,
        width=6.0,
        height=84.0,
        identifier="col_under_drop",
        layer_id=layer_id,
    )
    canvas.rooms.extend([rm_drop, rm_tray, rm_vault])
    canvas.roofs.append(low_roof)
    canvas.columns.append(drop_col)

    ir = build_scene_ir_from_canvas(canvas)
    by_id = {r.id: r for r in ir.rooms}

    assert by_id["rm_drop"].ceiling_z_m == pytest.approx(84.0 * INCH_TO_M)
    assert by_id["rm_drop"].ceiling_slab_top_m == pytest.approx(96.0 * INCH_TO_M)

    assert by_id["rm_tray"].ceiling_z_m == pytest.approx(86.0 * INCH_TO_M)
    assert by_id["rm_tray"].ceiling_slab_top_m == pytest.approx(96.0 * INCH_TO_M)
    assert len(by_id["rm_tray"].ceiling_tray_inner_m) == 4

    assert len(by_id["rm_vault"].ceiling_facets_m) == 2
    assert len(by_id["rm_vault"].ceiling_gable_walls_m) >= 2

    # Post inside dropped-ceiling room stays capped cleanly at 84" (does not pierce attic)
    assert len(ir.columns) == 1
    assert ir.columns[0].height_m / INCH_TO_M == pytest.approx(84.0, abs=1e-4)

    if not native_3d.is_native_3d_available():
        pytest.skip("Native Rust 3D extension not available")

    session = native_3d.create_native_session()
    summary = json.loads(session.load_scene(ir.to_json()))
    assert summary["room_count"] == 3
    stats = json.loads(session.mesh_stats_json())
    assert stats["part_count"] >= 6

    glb_path = tmp_path / "ceilings.glb"
    session.export_glb(str(glb_path))
    assert glb_path.exists() and glb_path.stat().st_size > 12
