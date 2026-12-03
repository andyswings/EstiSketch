"""Regression tests for single-pitch shed roofs (porch floors & wall-bound)."""

from __future__ import annotations

import math
from types import SimpleNamespace

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gtk  # noqa: E402
import pytest  # noqa: E402

from EstiSketch import config  # noqa: E402
from EstiSketch.Canvas import canvas_area  # noqa: E402
from EstiSketch.Dialogs.properties_dock import PropertiesDock  # noqa: E402
from EstiSketch.components import Room, Wall  # noqa: E402
from EstiSketch.geometry.shed_roof import (  # noqa: E402
    choose_default_shed_eave_edge,
    clean_footprint_polygon,
    compute_shed_roof_geometry,
    compute_shed_slope_arrow,
    detect_abutting_footprint_edges,
)
from EstiSketch.project_io import open_project, save_project  # noqa: E402
from EstiSketch.roof_components import Roof  # noqa: E402
from EstiSketch.scene_ir import (  # noqa: E402
    INCH_TO_M,
    build_scene_ir_from_canvas,
)
from EstiSketch.scene_ir.parsed import parse_estisketch_canvas  # noqa: E402
from EstiSketch.scene_ir.solvers import solve_roof_3d  # noqa: E402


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
    return canvas


def test_shed_geometry_attached_l_corner_and_freestanding() -> None:
    porch = [(0.0, 0.0), (144.0, 0.0), (144.0, 96.0), (0.0, 96.0)]
    cleaned = clean_footprint_polygon(porch + [porch[0]])
    assert len(cleaned) == 4

    house_north_wall = Wall(start=(0.0, 0.0), end=(240.0, 0.0), width=6.0, height=96.0)
    abutting = detect_abutting_footprint_edges(cleaned, [house_north_wall])
    assert abutting == {0}
    eave_idx = choose_default_shed_eave_edge(cleaned, abutting)
    assert eave_idx == 2  # South edge facing away from north house wall

    geom = compute_shed_roof_geometry(
        cleaned,
        eave_edge_index=eave_idx,
        pitch_rise=3.0,
        pitch_run=12.0,
        overhang=12.0,
        zero_overhang_edges=abutting - {eave_idx},
    )
    assert len(geom.eave_lines) == 1
    assert len(geom.tie_in_lines) == 1
    assert len(geom.rake_lines) == 2
    ys = [pt[1] for pt in geom.outline_points]
    xs = [pt[0] for pt in geom.outline_points]
    assert min(ys) == pytest.approx(0.0)  # Flush against north house wall
    assert max(ys) == pytest.approx(108.0)  # +12" overhang on eave
    assert min(xs) == pytest.approx(-12.0)  # +12" rake overhang west
    assert max(xs) == pytest.approx(156.0)  # +12" rake overhang east

    # L-corner porch abutting both north and west house walls gets 0" on both
    west_wall = Wall(start=(0.0, -48.0), end=(0.0, 120.0), width=6.0, height=96.0)
    corner_abut = detect_abutting_footprint_edges(cleaned, [house_north_wall, west_wall])
    assert corner_abut == {0, 3}
    corner_geom = compute_shed_roof_geometry(
        cleaned,
        eave_edge_index=2,
        overhang=12.0,
        zero_overhang_edges=corner_abut - {2},
    )
    c_xs = [pt[0] for pt in corner_geom.outline_points]
    c_ys = [pt[1] for pt in corner_geom.outline_points]
    assert min(c_xs) == pytest.approx(0.0)
    assert max(c_xs) == pytest.approx(156.0)
    assert min(c_ys) == pytest.approx(0.0)
    assert max(c_ys) == pytest.approx(108.0)

    # Freestanding porch uses consistent +Y front default and points arrow downslope
    free_eave = choose_default_shed_eave_edge(cleaned, set())
    assert free_eave == 2
    arrow = compute_shed_slope_arrow(geom.outline_points, geom.eave_lines)
    assert arrow is not None
    tail, head = arrow
    assert head[1] > tail[1]
    assert abs(head[0] - tail[0]) < 1e-6


def test_shed_roof_from_porch_floor_3d_rotation_and_resize() -> None:
    _require_gtk_display()
    canvas = _make_canvas()
    lid = canvas.active_layer_id

    # Main house north-side wall shared by porch top edge y=0
    house_wall = Wall(start=(-24.0, 0.0), end=(192.0, 0.0), width=6.0, height=108.0, layer_id=lid)
    porch_pts = [(0.0, 0.0), (144.0, 0.0), (144.0, 96.0), (0.0, 96.0)]
    porch = Room(points=list(porch_pts), height=96.0, layer_id=lid)
    porch.name = "Front Porch"
    porch.is_slab = True
    porch.ceiling_type = "flat"
    canvas.wall_sets.append([house_wall])
    canvas.rooms.append(porch)

    roof = canvas.generate_shed_roof_from_room(porch, pitch_rise=3.0, overhang=12.0, eave_height=88.0)
    assert roof is not None
    assert roof.roof_type == "shed"
    assert roof.source_room_id == porch.identifier
    assert roof.edges == []
    assert porch.ceiling_type == "none"
    assert canvas.selected_items == [{"type": "roof", "object": roof}]
    assert len(roof.eave_lines) == 1
    assert len(roof.tie_in_lines) == 1
    assert len(roof.rake_lines) == 2

    # 3D SceneIR: single sloped facet rising from low south eave (88") to north house wall (~115")
    scene = build_scene_ir_from_canvas(canvas)
    assert len(scene.roofs) == 1
    roof_ir = scene.roofs[0]
    assert roof_ir.gable_infills == []
    assert len(roof_ir.facets) == 1
    facet_verts = roof_ir.facets[0].vertices_m
    z_by_y = [(v[1], v[2]) for v in facet_verts]
    # Check low eave elevation (~88" = 2.2352m) vs high edge (rise = 108/12 * 3 = 27" -> ~115")
    low_z_m = min(z for _, z in z_by_y)
    high_z_m = max(z for _, z in z_by_y)
    assert low_z_m == pytest.approx(88.0 * INCH_TO_M, abs=1e-3)
    assert high_z_m == pytest.approx((88.0 + 27.0) * INCH_TO_M, abs=1e-3)

    # Open porch room must not emit a floating flat ceiling slab above its floor
    porch_ir = next(rm for rm in scene.rooms if rm.id == porch.identifier)
    assert porch_ir.ceiling_z_m == pytest.approx(porch_ir.z_top_m)
    assert porch_ir.ceiling_facets_m == []

    # Rotate & flip direction change eave edge cleanly
    orig_idx = roof.shed_eave_edge_index
    assert canvas.rotate_shed_roof_direction(roof, step=1) is True
    assert roof.shed_eave_edge_index == (orig_idx + 1) % 4
    assert canvas.flip_shed_roof_direction(roof) is True
    assert roof.shed_eave_edge_index == (orig_idx + 3) % 4

    # Editing porch vertex automatically updates linked shed roof outline
    porch.points[2] = (144.0, 120.0)
    porch.points[3] = (0.0, 120.0)
    canvas.recalculate_roofs_for_room(porch.identifier)
    max_y = max(pt[1] for pt in roof.outline_points)
    assert max_y == pytest.approx(132.0)


def test_wall_bound_shed_roof_and_xml_roundtrip(tmp_path) -> None:
    _require_gtk_display()
    canvas = _make_canvas()
    lid = canvas.active_layer_id
    w_n = Wall(start=(0.0, 0.0), end=(120.0, 0.0), width=6.0, height=96.0, layer_id=lid)
    w_e = Wall(start=(120.0, 0.0), end=(120.0, 120.0), width=6.0, height=96.0, layer_id=lid)
    w_s = Wall(start=(120.0, 120.0), end=(0.0, 120.0), width=6.0, height=96.0, layer_id=lid)
    w_w = Wall(start=(0.0, 120.0), end=(0.0, 0.0), width=6.0, height=96.0, layer_id=lid)
    canvas.wall_sets.append([w_n, w_e, w_s, w_w])

    canvas.mark_walls_as_tie_in([w_n])
    canvas.mark_walls_as_eave([w_s])
    canvas.mark_walls_as_gable([w_e, w_w])
    ok, rtype, err = canvas.validate_roof_configuration()
    assert (ok, rtype, err) == (True, "shed", "")

    roof = canvas.generate_roof_from_marked_walls(pitch_rise=4, pitch_run=12, overhang=12.0)
    assert roof is not None
    assert roof.roof_type == "shed"

    # Gable side walls should get right-triangular infills rising up to the high tie-in edge
    parsed = parse_estisketch_canvas(canvas)
    solved = solve_roof_3d(parsed.roofs[0], parsed)
    assert len(solved.facets) == 1
    assert len(solved.gable_infills) == 2
    for infill in solved.gable_infills:
        # Eave anchors at y=132" (12" overhang) -> 132" run to y=0" at 4/12 is 44" rise -> 140"
        assert infill.z_peak == pytest.approx(140.0, abs=1.0)
        assert infill.p_peak[1] == pytest.approx(0.0, abs=0.5)

    # Save and reload project XML preserving shed roof fields & plane area
    roof.eave_height = 90.0
    roof.source_room_id = "room-test-123"
    xml_path = tmp_path / "shed_test.xml"
    save_project(canvas, 800, 600, str(xml_path))

    loaded = _make_canvas()
    open_project(loaded, str(xml_path))
    assert len(loaded.roofs) == 1
    loaded_roof: Roof = loaded.roofs[0]
    assert loaded_roof.roof_type == "shed"
    assert loaded_roof.eave_height == pytest.approx(90.0)
    assert loaded_roof.source_room_id == "room-test-123"
    assert loaded_roof.shed_eave_edge_index == roof.shed_eave_edge_index
    assert len(loaded_roof.eave_lines) == 1
    assert len(loaded_roof.tie_in_lines) == 1
    assert len(loaded_roof.roof_planes) == 1
    expected_area_2d = (144.0 * 132.0) / 144.0
    assert loaded_roof.roof_planes[0]["area_2d_sqft"] == pytest.approx(expected_area_2d)
    assert math.isfinite(loaded_roof.roof_planes[0]["area_3d_sqft"])


def test_properties_dock_shed_and_room_ceiling_none() -> None:
    _require_gtk_display()
    canvas = _make_canvas()
    porch = Room(
        points=[(0.0, 0.0), (120.0, 0.0), (120.0, 84.0), (0.0, 84.0)],
        layer_id=canvas.active_layer_id,
    )
    porch.name = "Porch"
    canvas.rooms.append(porch)
    dock = PropertiesDock(canvas, canvas.config)

    dock.room_page.set_room(porch)
    dock.room_page.ceiling_type_combo.set_active_id("none")
    assert porch.ceiling_type == "none"

    dock.room_page.on_generate_shed_roof_clicked(None)
    assert len(canvas.roofs) == 1
    roof = canvas.roofs[0]
    assert roof.roof_type == "shed"

    dock.roof_page.set_roof(roof)
    assert dock.roof_page.shed_box.get_visible() is True
    assert dock.roof_page.pitch_mode_row.get_visible() is False
    dock.roof_page.eave_height_spin.set_value(92.0)
    assert roof.eave_height == pytest.approx(92.0)
