"""Regression tests for single-pitch shed roofs (porch floors & wall-bound)."""

from __future__ import annotations

import math
from pathlib import Path
from types import SimpleNamespace
import zipfile

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gtk  # noqa: E402
import pytest  # noqa: E402

from EstiSketch import config  # noqa: E402
from EstiSketch.Canvas import canvas_area  # noqa: E402
from EstiSketch.Dialogs.layers_panel import LayersPanel  # noqa: E402
from EstiSketch.Dialogs.properties_dock import PropertiesDock  # noqa: E402
from EstiSketch.components import Room, Wall  # noqa: E402
from EstiSketch.geometry.shed_roof import (  # noqa: E402
    choose_default_shed_eave_edge,
    clean_footprint_polygon,
    compute_shed_roof_geometry,
    compute_shed_slope_arrow,
    detect_abutting_footprint_edges,
    detect_blocking_footprint_edges,
)
from EstiSketch.project_io import open_project, save_project  # noqa: E402
from EstiSketch.roof_components import Roof  # noqa: E402
from EstiSketch.scene_ir import (  # noqa: E402
    INCH_TO_M,
    build_scene_ir,
    build_scene_ir_from_canvas,
)
from EstiSketch.scene_ir.parsed import (  # noqa: E402
    ParsedBeam,
    ParsedLevel,
    ParsedProject,
    ParsedRoof,
    ParsedRoofEdge,
    ParsedRoom,
    ParsedWall,
    parse_estisketch_canvas,
    parse_estisketch_xml,
)
from EstiSketch.scene_ir.solvers import (  # noqa: E402
    _subtract_half_strip_2d,
    compute_shed_tie_in_wall_extensions,
    solve_beam_roof_top_z,
    solve_project_roofs_3d,
    solve_roof_3d,
)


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

    # 3D SceneIR: single sloped facet rising from low south eave (88") past unobstructed
    # 108" house wall (overhangs 12" north to y=-12, where rise = 120/12 * 3 = 30" -> 118")
    scene = build_scene_ir_from_canvas(canvas)
    assert len(scene.roofs) == 1
    roof_ir = scene.roofs[0]
    assert roof_ir.gable_infills == []
    assert len(roof_ir.facets) == 1
    facet_verts = roof_ir.facets[0].vertices_m
    z_by_y = [(v[1], v[2]) for v in facet_verts]
    low_z_m = min(z for _, z in z_by_y)
    high_z_m = max(z for _, z in z_by_y)
    assert low_z_m == pytest.approx(88.0 * INCH_TO_M, abs=1e-3)
    assert high_z_m == pytest.approx((88.0 + 30.0) * INCH_TO_M, abs=1e-3)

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
    expected_area_2d = (144.0 * 144.0) / 144.0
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


def _make_gable_main_project(
    shed_roofs: list[ParsedRoof],
    *,
    extra_levels: list[ParsedLevel] | None = None,
    main_level_id: str = "lvl_1",
    main_eave_z: float = 96.0,
) -> ParsedProject:
    """Build a minimal ParsedProject with a 240\"x240\" 6/12 north-south gable main roof."""
    lvl1 = ParsedLevel(id="lvl_1", name="Level 1", elevation=0.0, height=main_eave_z)
    levels = [lvl1] + list(extra_levels or [])

    def _wall(wid: str, idx: int, s: tuple[float, float], e: tuple[float, float]) -> ParsedWall:
        return ParsedWall(
            identifier=wid,
            set_index=0,
            wall_index=idx,
            start=s,
            end=e,
            width=6.0,
            height=main_eave_z,
            height_at_end=main_eave_z,
            exterior_wall=True,
            level_id=main_level_id,
            layer_id="lay_1",
        )

    walls = [
        _wall("w_w", 0, (0.0, 0.0), (0.0, 240.0)),
        _wall("w_e", 1, (240.0, 0.0), (240.0, 240.0)),
        _wall("w_n", 2, (0.0, 0.0), (240.0, 0.0)),
        _wall("w_s", 3, (0.0, 240.0), (240.0, 240.0)),
    ]
    main_roof = ParsedRoof(
        identifier="roof_main",
        level_id=main_level_id,
        layer_id="lay_1",
        roof_type="gable",
        pitch_rise=6.0,
        pitch_run=12.0,
        overhang=12.0,
        material="asphalt_shingle",
        eave_height=main_eave_z,
        edges=[
            ParsedRoofEdge("w_w", "eave"),
            ParsedRoofEdge("w_e", "eave"),
            ParsedRoofEdge("w_n", "gable"),
            ParsedRoofEdge("w_s", "gable"),
        ],
        ridge_lines=[((120.0, -12.0), (120.0, 252.0))],
        eave_lines=[((0.0, 0.0), (0.0, 240.0)), ((240.0, 0.0), (240.0, 240.0))],
        outline_points=[(-12.0, -12.0), (252.0, -12.0), (252.0, 252.0), (-12.0, 252.0)],
    )
    return ParsedProject(
        levels=levels,
        walls=walls,
        roofs=[main_roof] + shed_roofs,
    )


def _make_shed_roof(
    roof_id: str,
    x_min: float,
    x_max: float,
    y_min: float,
    y_max: float,
    eave_side: str,
    *,
    pitch_rise: float = 3.0,
    eave_height: float = 96.0,
    level_id: str = "lvl_1",
) -> ParsedRoof:
    """Create a rectangular ParsedRoof of type 'shed' with low eave on ``eave_side``."""
    eave_map = {
        "west": ((x_min, y_max), (x_min, y_min)),
        "east": ((x_max, y_min), (x_max, y_max)),
        "north": ((x_min, y_min), (x_max, y_min)),
        "south": ((x_max, y_max), (x_min, y_max)),
    }
    return ParsedRoof(
        identifier=roof_id,
        level_id=level_id,
        layer_id="lay_1",
        roof_type="shed",
        pitch_rise=pitch_rise,
        pitch_run=12.0,
        overhang=12.0,
        material="asphalt_shingle",
        eave_height=eave_height,
        eave_lines=[eave_map[eave_side]],
        outline_points=[(x_min, y_min), (x_max, y_min), (x_max, y_max), (x_min, y_max)],
    )


def test_dual_porch_shed_roofs_tie_into_main_gable_on_same_pitch() -> None:
    """Left & right porch shed roofs extend upslope on their 3/12 plane until meeting the 6/12 main roof."""
    left_shed = _make_shed_roof("roof_left", -60.0, 0.0, 36.0, 204.0, "west")
    right_shed = _make_shed_roof("roof_right", 240.0, 300.0, 36.0, 204.0, "east")
    proj = _make_gable_main_project([left_shed, right_shed])

    solved = solve_project_roofs_3d(proj)
    assert len(solved) == 3

    left_verts = solved[1].facets[0].vertices_3d
    assert min(v[0] for v in left_verts) == pytest.approx(-60.0)
    assert max(v[0] for v in left_verts) == pytest.approx(60.0, abs=1e-3)
    assert min(v[2] for v in left_verts) == pytest.approx(96.0, abs=1e-3)
    assert max(v[2] for v in left_verts) == pytest.approx(126.0, abs=1e-3)
    for vx, _vy, vz in left_verts:
        # Must stay strictly on the original 3/12 shed plane: z = 96 + 0.25 * (x + 60)
        assert vz == pytest.approx(96.0 + 0.25 * (vx + 60.0), abs=1e-3)

    right_verts = solved[2].facets[0].vertices_3d
    assert max(v[0] for v in right_verts) == pytest.approx(300.0)
    assert min(v[0] for v in right_verts) == pytest.approx(180.0, abs=1e-3)
    assert min(v[2] for v in right_verts) == pytest.approx(96.0, abs=1e-3)
    assert max(v[2] for v in right_verts) == pytest.approx(126.0, abs=1e-3)
    for vx, _vy, vz in right_verts:
        assert vz == pytest.approx(96.0 + 0.25 * (300.0 - vx), abs=1e-3)


def test_shed_roof_wider_than_main_roof_notches_cleanly() -> None:
    """Overhanging porch section beyond main roof remains at x=0 while aligned section ties in to x=60."""
    wide_shed = _make_shed_roof("roof_wide", -60.0, 0.0, 100.0, 320.0, "west")
    proj = _make_gable_main_project([wide_shed])
    solved = solve_project_roofs_3d(proj)

    verts = solved[1].facets[0].vertices_3d
    assert len(verts) >= 6
    assert min(v[0] for v in verts) == pytest.approx(-60.0)
    assert max(v[0] for v in verts) == pytest.approx(60.0, abs=1e-3)
    # Overhanging corner at y=320 stays unextended at x=0
    assert any(
        abs(vx - 0.0) < 0.1 and abs(vy - 320.0) < 0.1 for vx, vy, _ in verts
    )
    for vx, _vy, vz in verts:
        assert vz == pytest.approx(96.0 + 0.25 * (vx + 60.0), abs=1e-3)


def test_first_floor_porch_does_not_extend_under_second_story_roof() -> None:
    """A 1st-floor porch abutting a 2nd-story wall must not extend into a higher 2nd-story roof."""
    lvl2 = ParsedLevel(id="lvl_2", name="Level 2", elevation=108.0, height=96.0)
    porch_shed = _make_shed_roof("roof_porch", -60.0, 0.0, 36.0, 204.0, "west", level_id="lvl_1")
    proj = _make_gable_main_project(
        [porch_shed],
        extra_levels=[lvl2],
        main_level_id="lvl_2",
        main_eave_z=204.0,
    )
    solved = solve_project_roofs_3d(proj)
    verts = solved[1].facets[0].vertices_3d
    assert max(v[0] for v in verts) == pytest.approx(0.0, abs=1e-3)


def test_detached_shed_across_yard_does_not_extend_to_house() -> None:
    """A freestanding shed roof more than 24\" from the main roof remains untouched."""
    detached_shed = _make_shed_roof("roof_detached", -120.0, -60.0, 48.0, 192.0, "west")
    proj = _make_gable_main_project([detached_shed])
    solved = solve_project_roofs_3d(proj)
    verts = solved[1].facets[0].vertices_3d
    assert max(v[0] for v in verts) == pytest.approx(-60.0, abs=1e-3)


def test_shed_roof_meeting_valley_creates_kinked_intersection() -> None:
    """A porch shed roof intersecting two adjacent valley facets produces an exact kink at the valley."""
    lvl1 = ParsedLevel(id="lvl_1", name="Level 1", elevation=0.0, height=96.0)
    # L-shaped courtyard walls: wing A along x=0 (y<=120), wing B along y=120 (x<=0)

    def _lwall(wid: str, idx: int, s: tuple[float, float], e: tuple[float, float]) -> ParsedWall:
        return ParsedWall(
            identifier=wid,
            set_index=0,
            wall_index=idx,
            start=s,
            end=e,
            width=6.0,
            height=96.0,
            height_at_end=96.0,
            exterior_wall=True,
            level_id="lvl_1",
            layer_id="lay_1",
        )

    walls = [
        _lwall("w1", 0, (0.0, -120.0), (0.0, 120.0)),
        _lwall("w2", 1, (0.0, 120.0), (-240.0, 120.0)),
        _lwall("w3", 2, (-240.0, 120.0), (-240.0, 360.0)),
        _lwall("w4", 3, (-240.0, 360.0), (240.0, 360.0)),
        _lwall("w5", 4, (240.0, 360.0), (240.0, -120.0)),
        _lwall("w6", 5, (240.0, -120.0), (0.0, -120.0)),
    ]
    main_roof = ParsedRoof(
        identifier="roof_l",
        level_id="lvl_1",
        layer_id="lay_1",
        roof_type="hip",
        pitch_rise=6.0,
        pitch_run=12.0,
        overhang=12.0,
        material="asphalt_shingle",
        eave_height=96.0,
        edges=[
            ParsedRoofEdge("w1", "eave"),
            ParsedRoofEdge("w2", "eave"),
            ParsedRoofEdge("w3", "eave"),
            ParsedRoofEdge("w4", "eave"),
            ParsedRoofEdge("w5", "eave"),
            ParsedRoofEdge("w6", "eave"),
        ],
        valley_lines=[((-12.0, 108.0), (120.0, 240.0))],
        ridge_lines=[((120.0, 0.0), (120.0, 240.0)), ((-120.0, 240.0), (120.0, 240.0))],
        hip_lines=[
            ((-12.0, -132.0), (120.0, 0.0)),
            ((252.0, -132.0), (120.0, 0.0)),
            ((252.0, 372.0), (120.0, 240.0)),
            ((-252.0, 372.0), (-120.0, 240.0)),
            ((-252.0, 108.0), (-120.0, 240.0)),
        ],
        eave_lines=[
            ((0.0, -120.0), (0.0, 120.0)),
            ((0.0, 120.0), (-240.0, 120.0)),
            ((-240.0, 120.0), (-240.0, 360.0)),
            ((-240.0, 360.0), (240.0, 360.0)),
            ((240.0, 360.0), (240.0, -120.0)),
            ((240.0, -120.0), (0.0, -120.0)),
        ],
        outline_points=[
            (-12.0, -132.0),
            (252.0, -132.0),
            (252.0, 372.0),
            (-252.0, 372.0),
            (-252.0, 108.0),
            (-12.0, 108.0),
        ],
    )
    # 45-deg rotated shed porch facing the inside corner (0, 120) so it spans across both valley slopes.
    s2 = math.sqrt(2.0) / 2.0
    # Low eave at (-48, 72) rotated +45 deg, high edge along x - y = -120 through (0, 120)
    eave_a = (-60.0, 100.0)
    eave_b = (-20.0, 60.0)
    high_a = (-20.0, 140.0)
    high_b = (20.0, 100.0)
    porch_shed = ParsedRoof(
        identifier="roof_valley_porch",
        level_id="lvl_1",
        layer_id="lay_1",
        roof_type="shed",
        pitch_rise=3.0,
        pitch_run=12.0,
        overhang=12.0,
        material="asphalt_shingle",
        eave_height=96.0,
        eave_lines=[(eave_a, eave_b)],
        outline_points=[eave_a, eave_b, high_b, high_a],
    )
    proj = ParsedProject(levels=[lvl1], walls=walls, roofs=[main_roof, porch_shed])
    solved = solve_project_roofs_3d(proj)
    verts = solved[1].facets[0].vertices_3d
    # Expect >= 5 vertices because the tie-in edge kinks where it crosses the valley x = y - 120.
    assert len(verts) >= 5
    # Verify a vertex sits directly on the valley line x = y - 120 upslope of (0, 120)
    assert any(
        vx > 5.0 and abs((vy - 120.0) - vx) < 0.5
        for vx, vy, _ in verts
    )
    # Verify all vertices lie on the shed plane: z = 96 + 0.25 * dist_from_eave
    ex0, ey0 = eave_a
    for vx, vy, vz in verts:
        d_up = (vx - ex0) * s2 + (vy - ey0) * s2
        assert vz == pytest.approx(96.0 + 0.25 * d_up, abs=1e-3)


def test_detect_blocking_footprint_edges_elevation_rules() -> None:
    """Headless blocking checks distinguish taller/2nd-story walls from non-blocking walls."""
    porch = [(0.0, 0.0), (144.0, 0.0), (144.0, 96.0), (0.0, 96.0)]
    # Eave on south edge (idx=2) at z=88" + 12" overhang -> y=0 shed height is 115".
    base_kw = {
        "eave_edge_index": 2,
        "z_eave": 88.0,
        "pitch_rise": 3.0,
        "pitch_run": 12.0,
        "overhang": 12.0,
    }

    low_north = Wall(start=(0.0, 0.0), end=(144.0, 0.0), width=6.0, height=108.0)
    assert detect_blocking_footprint_edges(porch, [low_north], **base_kw) == set()

    tall_north = Wall(start=(0.0, 0.0), end=(144.0, 0.0), width=6.0, height=120.0)
    assert detect_blocking_footprint_edges(porch, [tall_north], **base_kw) == {0}

    # 2nd-story wall starting at z=108" blocks the y=0 shed edge rising to 115".
    second_story_north = SimpleNamespace(
        start=(0.0, 0.0),
        end=(144.0, 0.0),
        width=6.0,
        height=96.0,
        height_at_end=96.0,
        base_z=108.0,
        is_curved=False,
        symbolic=False,
    )
    assert detect_blocking_footprint_edges(
        porch,
        [second_story_north],
        wall_base_lookup=lambda w: float(getattr(w, "base_z", 0.0)),
        wall_top_lookup=lambda w: float(getattr(w, "base_z", 0.0)) + float(w.height),
        **base_kw,
    ) == {0}

    # Interior partition wall along y=48" does not match perimeter edges.
    interior_wall = Wall(start=(0.0, 48.0), end=(144.0, 48.0), width=6.0, height=144.0)
    assert detect_blocking_footprint_edges(porch, [interior_wall], **base_kw) == set()


def test_porch_shed_upper_overhang_clamped_only_by_blocking_wall_or_gable() -> None:
    _require_gtk_display()
    canvas = _make_canvas()
    lid = canvas.active_layer_id

    # Case 1: Taller 120" house wall along y=0 blocks the 115" shed roof -> 0" north overhang.
    tall_wall = Wall(start=(-24.0, 0.0), end=(192.0, 0.0), width=6.0, height=120.0, layer_id=lid)
    porch_pts = [(0.0, 0.0), (144.0, 0.0), (144.0, 96.0), (0.0, 96.0)]
    porch = Room(points=list(porch_pts), height=96.0, layer_id=lid)
    canvas.wall_sets.append([tall_wall])
    canvas.rooms.append(porch)

    roof = canvas.generate_shed_roof_from_room(
        porch, pitch_rise=3.0, overhang=12.0, eave_height=88.0
    )
    assert roof is not None
    assert min(pt[1] for pt in roof.outline_points) == pytest.approx(0.0)
    scene = build_scene_ir_from_canvas(canvas)
    high_z_m = max(v[2] for v in scene.roofs[0].facets[0].vertices_m)
    assert high_z_m == pytest.approx((88.0 + 27.0) * INCH_TO_M, abs=1e-3)

    # Case 2: Porch abutting a gable end wall of an adjacent roof also clamps to 0" overhang.
    canvas2 = _make_canvas()
    lid2 = canvas2.active_layer_id
    w_s = Wall(start=(0.0, 0.0), end=(240.0, 0.0), width=6.0, height=96.0, layer_id=lid2)
    w_e = Wall(start=(240.0, 0.0), end=(240.0, -240.0), width=6.0, height=96.0, layer_id=lid2)
    w_n = Wall(start=(240.0, -240.0), end=(0.0, -240.0), width=6.0, height=96.0, layer_id=lid2)
    w_w = Wall(start=(0.0, -240.0), end=(0.0, 0.0), width=6.0, height=96.0, layer_id=lid2)
    canvas2.wall_sets.append([w_s, w_e, w_n, w_w])
    canvas2.mark_walls_as_eave([w_w, w_e])
    canvas2.mark_walls_as_gable([w_n, w_s])
    main_roof = canvas2.generate_roof_from_marked_walls(pitch_rise=6, pitch_run=12, overhang=12.0)
    assert main_roof is not None

    porch2 = Room(
        points=[(48.0, 0.0), (192.0, 0.0), (192.0, 96.0), (48.0, 96.0)],
        height=96.0,
        layer_id=lid2,
    )
    canvas2.rooms.append(porch2)
    porch_roof = canvas2.generate_shed_roof_from_room(
        porch2, pitch_rise=3.0, overhang=12.0, eave_height=88.0
    )
    assert porch_roof is not None
    # Main gable on w_s peaks at 96 + 0.5*120 = 156", exceeding porch's 115" high edge.
    assert min(pt[1] for pt in porch_roof.outline_points) == pytest.approx(0.0)


def test_shed_roof_flat_ceiling_siding_triangle_infills_and_clipping() -> None:
    """Flat-ceiling shed rooms get inward-oriented siding rake infills; non-flat ceilings do not."""
    lvl = ParsedLevel(id="lvl_1", name="Level 1", elevation=0.0, height=96.0)
    house_wall = ParsedWall(
        identifier="house_w",
        set_index=0,
        wall_index=0,
        start=(-24.0, 0.0),
        end=(168.0, 0.0),
        width=6.0,
        height=120.0,
        height_at_end=120.0,
        exterior_wall=True,
        level_id="lvl_1",
        layer_id="lay_1",
        exterior_finish="Hardie Lap Siding",
    )

    def _make_porch_proj(ceiling_type: str, eave_height: float) -> ParsedProject:
        porch = ParsedRoom(
            identifier="porch_1",
            name="Porch",
            points=[(0.0, 0.0), (144.0, 0.0), (144.0, 96.0), (0.0, 96.0)],
            height=96.0,
            level_id="lvl_1",
            ceiling_type=ceiling_type,
        )
        shed = ParsedRoof(
            identifier="roof_porch",
            level_id="lvl_1",
            layer_id="lay_1",
            roof_type="shed",
            pitch_rise=3.0,
            pitch_run=12.0,
            overhang=12.0,
            material="asphalt_shingle",
            eave_height=eave_height,
            eave_lines=[((156.0, 108.0), (-12.0, 108.0))],
            outline_points=[(-12.0, 0.0), (156.0, 0.0), (156.0, 108.0), (-12.0, 108.0)],
            source_room_id="porch_1",
        )
        return ParsedProject(levels=[lvl], walls=[house_wall], rooms=[porch], roofs=[shed])

    # Flat ceiling with roof above ceiling along the entire rake (eave_height=96") -> 2 trapezoids
    proj_flat = _make_porch_proj("flat", 96.0)
    solved_flat = solve_roof_3d(proj_flat.roofs[0], proj_flat)
    assert len(solved_flat.gable_infills) == 4
    upper_count = 0
    for inf in solved_flat.gable_infills:
        assert inf.exterior_finish == "Hardie Lap Siding"
        assert inf.z_base == pytest.approx(96.0)
        assert min(inf.p_start[1], inf.p_end[1]) == pytest.approx(0.0, abs=1e-3)
        assert max(inf.p_start[1], inf.p_end[1]) == pytest.approx(96.0, abs=1e-3)
        # Centered infill outer face sits 0.06" outward from x=0 / x=144 (centerlines at 2.94 / 141.06).
        half_t = 0.5 * inf.thickness
        outer_x = inf.p_start[0] - half_t if inf.p_start[0] < 72.0 else inf.p_start[0] + half_t
        assert min(abs(outer_x - 0.0), abs(outer_x - 144.0)) == pytest.approx(
            0.06, abs=1e-3
        )
        assert min(abs(inf.p_start[0] - 2.94), abs(inf.p_start[0] - 141.06)) == pytest.approx(
            0.0, abs=1e-3
        )
        if inf.z_end is not None:
            upper_count += 1
            assert {round(inf.z_end, 1), round(inf.z_peak, 1)} == {99.0, 123.0}
        else:
            assert round(inf.z_peak, 1) in {99.0, 123.0}
        # Verify mesher +n direction points inward toward room center x=72
        dx_m = inf.p_end[0] - inf.p_start[0]
        dy_m = -(inf.p_end[1] - inf.p_start[1])
        nx_m, _ny_m = -dy_m, dx_m
        mid_x = 0.5 * (inf.p_start[0] + inf.p_end[0])
        assert nx_m * (72.0 - mid_x) > 0.0
    assert upper_count == 2

    # Flat ceiling with lower eave (eave_height=88") clips low corner where z_roof == 96 (y=76")
    proj_clip = _make_porch_proj("flat", 88.0)
    solved_clip = solve_roof_3d(proj_clip.roofs[0], proj_clip)
    assert len(solved_clip.gable_infills) == 2
    for inf in solved_clip.gable_infills:
        assert inf.z_base == pytest.approx(96.0)
        assert inf.z_end is None
        assert inf.z_peak == pytest.approx(115.0, abs=1e-3)
        assert min(inf.p_start[1], inf.p_end[1]) == pytest.approx(0.0, abs=1e-3)
        assert max(inf.p_start[1], inf.p_end[1]) == pytest.approx(76.0, abs=1e-3)

    # Freestanding fallback without exterior walls uses Vinyl Siding
    proj_free = _make_porch_proj("flat", 96.0)
    proj_free.walls = []
    solved_free = solve_roof_3d(proj_free.roofs[0], proj_free)
    assert len(solved_free.gable_infills) == 4
    assert all(inf.exterior_finish == "Vinyl Siding" for inf in solved_free.gable_infills)

    # Non-flat ceilings do not receive triangle siding infills
    for ctype in ("none", "cathedral", "vaulted"):
        proj_nf = _make_porch_proj(ctype, 96.0)
        solved_nf = solve_roof_3d(proj_nf.roofs[0], proj_nf)
        assert solved_nf.gable_infills == []


def test_shed_roof_with_upper_overhang_ties_in_and_pulls_back_overshoot() -> None:
    """Shed roofs with a 12\" upper overhang extend or pull back cleanly onto main roofs."""
    # Extending case: upper overhang at x=12 is still above main roof -> extends to x=60
    oh_extend = _make_shed_roof("roof_ext", -60.0, 12.0, 36.0, 204.0, "west", eave_height=96.0)
    solved_ext = solve_project_roofs_3d(_make_gable_main_project([oh_extend]))
    ext_verts = solved_ext[1].facets[0].vertices_3d
    assert max(v[0] for v in ext_verts) == pytest.approx(60.0, abs=1e-3)

    # Overshoot pullback case: eave_height=82 -> exact tie-in at x=4, 12" overhang reaches x=12
    oh_pull = _make_shed_roof("roof_pull", -60.0, 12.0, 36.0, 204.0, "west", eave_height=82.0)
    solved_pull = solve_project_roofs_3d(_make_gable_main_project([oh_pull]))
    pull_verts = solved_pull[1].facets[0].vertices_3d
    assert max(v[0] for v in pull_verts) == pytest.approx(4.0, abs=1e-3)
    for vx, _vy, vz in pull_verts:
        assert vz == pytest.approx(82.0 + 0.25 * (vx + 60.0), abs=1e-3)


def test_parsed_roof_preserves_source_room_id(tmp_path) -> None:
    _require_gtk_display()
    canvas = _make_canvas()
    porch = Room(
        points=[(0.0, 0.0), (120.0, 0.0), (120.0, 96.0), (0.0, 96.0)],
        height=96.0,
        layer_id=canvas.active_layer_id,
    )
    canvas.rooms.append(porch)
    roof = canvas.generate_shed_roof_from_room(porch, pitch_rise=3.0, overhang=12.0)
    assert roof is not None

    parsed_canvas = parse_estisketch_canvas(canvas)
    assert parsed_canvas.roofs[0].source_room_id == porch.identifier

    xml_path = tmp_path / "shed_source_room.xml"
    save_project(canvas, 800, 600, str(xml_path))
    parsed_xml = parse_estisketch_xml(str(xml_path))
    assert parsed_xml.roofs[0].source_room_id == porch.identifier


def test_porch_tie_in_clips_main_roof_eave_into_notch() -> None:
    """Partial-width tied-in porch shed roof clips the main roof eave at the wall centerline."""
    left_shed = _make_shed_roof("roof_left", -60.0, 0.0, 36.0, 204.0, "west")
    proj = _make_gable_main_project([left_shed])
    solved = solve_project_roofs_3d(proj)

    # Identify west main facet (x <= 120)
    west_facet = next(
        f for f in solved[0].facets if max(v[0] for v in f.vertices_3d) <= 120.0 + 1e-3
    )
    verts = west_facet.vertices_3d
    assert len(verts) == 8
    # Notched interior span y in (36, 204) is clipped to w_w centerline x=0.0 (centered width=6.0 in [-3, 3]).
    for vx, vy, _vz in verts:
        if 36.5 < vy < 203.5:
            assert vx >= 0.0 - 1e-3
        elif vy < 35.5 or vy > 204.5:
            assert vx in (pytest.approx(-12.0, abs=1e-3), pytest.approx(120.0, abs=1e-3))


def test_full_width_porch_tie_in_cw_house_clip_and_wall_extensions() -> None:
    """Full-width CW porch clips main eave to wall center and extends wall by ceiling type."""
    _require_gtk_display()
    canvas = _make_canvas()
    lid = canvas.active_layer_id

    # CW house perimeter (centered west wall outer face at x=-3.0, inner face x=+3.0, center x=0.0).
    w_n = Wall(start=(0.0, 0.0), end=(240.0, 0.0), width=6.0, height=96.0, layer_id=lid)
    w_e = Wall(start=(240.0, 0.0), end=(240.0, 240.0), width=6.0, height=96.0, layer_id=lid)
    w_s = Wall(start=(240.0, 240.0), end=(0.0, 240.0), width=6.0, height=96.0, layer_id=lid)
    w_w = Wall(start=(0.0, 240.0), end=(0.0, 0.0), width=6.0, height=96.0, layer_id=lid)
    w_n.exterior_wall = True
    w_s.exterior_wall = True
    w_w.exterior_wall = True
    w_w.exterior_finish = "Hardie Lap Siding"
    w_w.right_finish = "Hardie Lap Siding"
    w_w.right_color = (0.3, 0.4, 0.5)
    canvas.wall_sets.append([w_n, w_e, w_s, w_w])

    canvas.mark_walls_as_eave([w_w, w_e])
    canvas.mark_walls_as_gable([w_n, w_s])
    main_roof = canvas.generate_roof_from_marked_walls(pitch_rise=6, pitch_run=12, overhang=12.0)
    assert main_roof is not None

    porch = Room(
        points=[(-72.0, 0.0), (0.0, 0.0), (0.0, 240.0), (-72.0, 240.0)],
        height=96.0,
        layer_id=lid,
    )
    porch.is_slab = True
    canvas.rooms.append(porch)
    shed_roof = canvas.generate_shed_roof_from_room(
        porch, pitch_rise=3.0, overhang=12.0, eave_height=88.0, eave_edge_index=3
    )
    assert shed_roof is not None
    assert porch.ceiling_type == "none"

    parsed = parse_estisketch_canvas(canvas)
    solved = solve_project_roofs_3d(parsed)
    west_facet = next(
        f for f in solved[0].facets if max(v[0] for v in f.vertices_3d) <= 120.0 + 1e-3
    )
    # Entire west eave overhang clipped flush to wall center (zero gable-end eave ears).
    assert min(v[0] for v in west_facet.vertices_3d) == pytest.approx(0.0, abs=1e-3)
    # Below tie-in (x < 52"), gable rake overhang clipped to gable wall midlines [0, 240].
    for vx, vy, _vz in west_facet.vertices_3d:
        if vx < 51.5:
            assert 0.0 - 1e-3 <= vy <= 240.0 + 1e-3
    # Above tie-in (x > 52.5"), full gable rake overhang [-15, 255] is preserved.
    upper_ys = [vy for vx, vy, _vz in west_facet.vertices_3d if vx > 52.5]
    assert min(upper_ys) == pytest.approx(-15.0, abs=1e-3)
    assert max(upper_ys) == pytest.approx(255.0, abs=1e-3)

    # Sloped-bottom cheek infills centered on gable wall midlines (y=0, 240; outer faces -3, 243).
    assert len(solved[1].gable_infills) == 2
    for inf in solved[1].gable_infills:
        assert min(inf.p_start[0], inf.p_end[0]) == pytest.approx(3.0, abs=1e-3)
        assert max(inf.p_start[0], inf.p_end[0]) == pytest.approx(52.0, abs=1e-3)
        assert inf.p_start[1] in (pytest.approx(0.0, abs=1e-3), pytest.approx(240.0, abs=1e-3))
        assert inf.p_end[1] == pytest.approx(inf.p_start[1], abs=1e-3)
        assert inf.z_end is not None
        assert {round(inf.z_base, 1), round(inf.z_end, 1)} == {97.5, 122.0}
        assert inf.z_peak == pytest.approx(109.75, abs=1e-3)
        # Mesher +n (in Y-down, negating 3D Y) points inward toward porch center y=120
        dx_m = inf.p_end[0] - inf.p_start[0]
        dy_m = -(inf.p_end[1] - inf.p_start[1])
        _nx_m, ny_m = -dy_m, dx_m
        mid_y = 0.5 * (inf.p_start[1] + inf.p_end[1])
        assert (-ny_m) * (120.0 - mid_y) > 0.0

    # ceiling_type='none' -> wall extends up to shed roof soffit at inner face x=3.0 (109.75").
    scene_none = build_scene_ir_from_canvas(canvas)
    porch_exts = [rb for rb in scene_none.rim_bands if rb.id.startswith("porch_ext:")]
    assert len(porch_exts) == 1
    rb = porch_exts[0]
    assert rb.z_bottom_m == pytest.approx(96.0 * INCH_TO_M, abs=1e-3)
    assert rb.z_bottom_m + rb.height_m == pytest.approx(109.75 * INCH_TO_M, abs=1e-3)
    assert rb.finish == "Hardie Lap Siding"
    assert rb.color == pytest.approx((0.3, 0.4, 0.5))

    # ceiling_type='flat' with ceiling == wall height (96") -> no extension, roof still clipped.
    porch.ceiling_type = "flat"
    porch.height = 96.0
    scene_flat_96 = build_scene_ir_from_canvas(canvas)
    assert not any(rb.id.startswith("porch_ext:") for rb in scene_flat_96.rim_bands)
    parsed_96 = parse_estisketch_canvas(canvas)
    solved_96 = solve_project_roofs_3d(parsed_96)
    west_96 = next(
        f for f in solved_96[0].facets if max(v[0] for v in f.vertices_3d) <= 120.0 + 1e-3
    )
    assert min(v[0] for v in west_96.vertices_3d) == pytest.approx(0.0, abs=1e-3)
    for vx, vy, _vz in west_96.vertices_3d:
        if vx < 51.5:
            assert 0.0 - 1e-3 <= vy <= 240.0 + 1e-3

    # ceiling_type='flat' with ceiling=104" -> extends from 96" to 104" (not 109.75").
    porch.height = 104.0
    scene_flat_104 = build_scene_ir_from_canvas(canvas)
    exts_104 = [rb for rb in scene_flat_104.rim_bands if rb.id.startswith("porch_ext:")]
    assert len(exts_104) == 1
    assert exts_104[0].z_bottom_m + exts_104[0].height_m == pytest.approx(
        104.0 * INCH_TO_M, abs=1e-3
    )

    # ceiling_type='flat' above shed roof (130") -> clamped to shed roof at wall (109.75").
    porch.height = 130.0
    scene_flat_130 = build_scene_ir_from_canvas(canvas)
    exts_130 = [rb for rb in scene_flat_130.rim_bands if rb.id.startswith("porch_ext:")]
    assert len(exts_130) == 1
    assert exts_130[0].z_bottom_m + exts_130[0].height_m == pytest.approx(
        109.75 * INCH_TO_M, abs=1e-3
    )


def test_partial_width_flat_ceiling_porch_clips_only_room_span() -> None:
    """Partial-width flat-ceiling porch stops main-roof clipping at room gable triangles."""
    left_shed = _make_shed_roof("roof_left", -60.0, 0.0, 24.0, 216.0, "west", eave_height=96.0)
    left_shed.source_room_id = "porch_partial"
    porch_room = ParsedRoom(
        identifier="porch_partial",
        name="Porch",
        points=[(-60.0, 36.0), (0.0, 36.0), (0.0, 204.0), (-60.0, 204.0)],
        height=96.0,
        level_id="lvl_1",
        ceiling_type="flat",
    )
    proj = _make_gable_main_project([left_shed])
    proj.rooms.append(porch_room)
    solved = solve_project_roofs_3d(proj)
    west_facet = next(
        f for f in solved[0].facets if max(v[0] for v in f.vertices_3d) <= 120.0 + 1e-3
    )
    notch_ys = sorted(v[1] for v in west_facet.vertices_3d if abs(v[0] - 0.0) < 0.1)
    assert notch_ys == pytest.approx([36.0, 204.0], abs=1e-3)


def test_no_clip_or_wall_ext_for_second_story_detached_or_blocked_shed() -> None:
    """2nd-story roofs, detached sheds, and blocked sheds never clip main roofs or extend walls."""
    # (a) 1st-floor porch under 2nd-story roof
    lvl2 = ParsedLevel(id="lvl_2", name="Level 2", elevation=108.0, height=96.0)
    porch_shed = _make_shed_roof("roof_porch", -60.0, 0.0, 36.0, 204.0, "west", level_id="lvl_1")
    proj_2s = _make_gable_main_project(
        [porch_shed], extra_levels=[lvl2], main_level_id="lvl_2", main_eave_z=204.0
    )
    solved_2s = solve_project_roofs_3d(proj_2s)
    west_2s = next(
        f for f in solved_2s[0].facets if max(v[0] for v in f.vertices_3d) <= 120.0 + 1e-3
    )
    assert min(v[0] for v in west_2s.vertices_3d) == pytest.approx(-12.0, abs=1e-3)
    assert compute_shed_tie_in_wall_extensions(proj_2s, solved_2s) == []

    # (b) Detached shed across yard
    detached = _make_shed_roof("roof_det", -120.0, -60.0, 48.0, 192.0, "west")
    proj_det = _make_gable_main_project([detached])
    solved_det = solve_project_roofs_3d(proj_det)
    west_det = next(
        f for f in solved_det[0].facets if max(v[0] for v in f.vertices_3d) <= 120.0 + 1e-3
    )
    assert min(v[0] for v in west_det.vertices_3d) == pytest.approx(-12.0, abs=1e-3)
    assert compute_shed_tie_in_wall_extensions(proj_det, solved_det) == []

    # (c) Porch blocked by taller 120" wall (eave_height=88 -> y=0/x=0 z_shed=111 <= 120)
    blocked = _make_shed_roof("roof_blk", -60.0, 0.0, 36.0, 204.0, "west", eave_height=88.0)
    proj_blk = _make_gable_main_project([blocked])
    proj_blk.walls[0].height = 120.0
    proj_blk.walls[0].height_at_end = 120.0
    # Lower z_shed to 96 + 15 = 111 < 120 by shifting eave_height=96 on 2/12 pitch
    blocked.pitch_rise = 2.0
    blocked.eave_height = 96.0
    # With main eave_z=120, set w_w=120 and main_eave_z=120 so z_shed(3)=106.5 < z_main=121.5.
    proj_blk.roofs[0].eave_height = 120.0
    solved_blk = solve_project_roofs_3d(proj_blk)
    west_blk = next(
        f for f in solved_blk[0].facets if max(v[0] for v in f.vertices_3d) <= 120.0 + 1e-3
    )
    assert min(v[0] for v in west_blk.vertices_3d) == pytest.approx(-12.0, abs=1e-3)
    assert compute_shed_tie_in_wall_extensions(proj_blk, solved_blk) == []


def test_subtract_half_strip_2d_cases() -> None:
    """Verify exact 2D half-strip subtraction for gable notches, hip clips, flush & double notches."""
    # 1. Gable notch (8 verts)
    gable_rect = [(-12.0, -120.0), (252.0, -120.0), (252.0, 12.0), (-12.0, 12.0)]
    g_res = _subtract_half_strip_2d(gable_rect, 36.0, 204.0, -3.0)
    assert len(g_res) == 1
    assert len(g_res[0]) == 8

    # 2. Hip diagonal corner clip (5 verts)
    hip_tri = [(120.0, -120.0), (252.0, 12.0), (-12.0, 12.0)]
    h_res = _subtract_half_strip_2d(hip_tri, -20.0, 100.0, -3.0)
    assert len(h_res) == 1
    assert len(h_res[0]) == 5

    # 3. Full-width flush clip (4 verts)
    f_res = _subtract_half_strip_2d(gable_rect, -12.0, 252.0, -3.0)
    assert len(f_res) == 1
    assert len(f_res[0]) == 4
    assert max(p[1] for p in f_res[0]) == pytest.approx(-3.0, abs=1e-3)

    # 4. Two separate notches on same facet (12 verts)
    r1 = _subtract_half_strip_2d(gable_rect, 20.0, 80.0, -3.0)
    assert len(r1) == 1
    r2 = _subtract_half_strip_2d(r1[0], 140.0, 200.0, -3.0)
    assert len(r2) == 1
    assert len(r2[0]) == 12


def test_properties_dock_roof_tab_vhomogeneous_scroll_and_layer_flag() -> None:
    """Switching to roof tab resets vertical scroll and stack uses vhomogeneous=False."""
    _require_gtk_display()
    canvas = _make_canvas()
    dock = PropertiesDock(canvas, canvas.config)

    assert dock.stack.get_vhomogeneous() is False
    assert dock.props_scroll.get_vexpand() is True

    wall = Wall(start=(0.0, 0.0), end=(120.0, 0.0), width=6.0, height=96.0)
    porch = Room(
        points=[(0.0, 0.0), (120.0, 0.0), (120.0, 96.0), (0.0, 96.0)],
        layer_id=canvas.active_layer_id,
    )
    canvas.wall_sets.append([wall])
    canvas.rooms.append(porch)
    roof = canvas.generate_shed_roof_from_room(porch, pitch_rise=3.0, overhang=12.0)
    assert roof is not None

    dock.refresh_tabs([{"type": "wall", "object": wall}])
    vadj = dock.props_scroll.get_vadjustment()
    assert vadj is not None
    vadj.set_upper(800.0)
    vadj.set_page_size(200.0)
    vadj.set_value(350.0)

    dock.refresh_tabs([{"type": "roof", "object": roof}])
    assert dock.stack.get_visible_child_name() == "roof"
    assert vadj.get_value() == pytest.approx(0.0)

    # LayersPanel.on_select_all_layer must reset _selection_from_layers_panel even on error
    panel = LayersPanel(canvas)
    layer = canvas.get_layer_by_id(canvas.active_layer_id)
    assert layer is not None

    def _raising_sync() -> None:
        raise RuntimeError("boom")

    orig_sync = panel.sync_selection_checkboxes
    panel.sync_selection_checkboxes = _raising_sync
    try:
        with pytest.raises(RuntimeError, match="boom"):
            panel.on_select_all_layer(None, layer)
        assert getattr(canvas, "_selection_from_layers_panel", False) is False
    finally:
        panel.sync_selection_checkboxes = orig_sync


def test_column_and_beam_creation_auto_fit_shed_roof_and_allow_manual_override() -> None:
    """Posts and beams auto-fit a porch shed roof on creation and stay manually editable."""
    _require_gtk_display()
    canvas = _make_canvas()
    lid = canvas.active_layer_id
    ppi = getattr(canvas.config, "PIXELS_PER_INCH", 2.0)

    porch = Room(
        points=[(0.0, 0.0), (240.0, 0.0), (240.0, 120.0), (0.0, 120.0)],
        height=96.0,
        layer_id=lid,
    )
    porch.is_slab = True
    canvas.rooms.append(porch)
    roof = canvas.generate_shed_roof_from_room(
        porch, pitch_rise=4.0, overhang=12.0, eave_height=96.0, eave_edge_index=2
    )
    assert roof is not None

    # Place two posts near low eave inside porch edge (y=117.0) -> taller than default 96"
    for px in (24.0, 216.0):
        dx, dy = canvas.model_to_device(px, 117.0, ppi)
        canvas._handle_column_click(1, dx, dy)
    assert len(canvas.columns) == 2
    col1, col2 = canvas.columns
    assert col1.height == pytest.approx(102.42, abs=0.25)
    assert col2.height == pytest.approx(col1.height, abs=1e-3)
    pre_beam_h = col1.height

    # Place a beam across the two posts -> top meets roof soffit & posts shrink to beam bottom
    for px in (24.0, 216.0):
        dx, dy = canvas.model_to_device(px, 117.0, ppi)
        canvas._handle_beam_click(1, dx, dy)
    assert len(canvas.beams) == 1
    beam = canvas.beams[0]

    parsed = parse_estisketch_canvas(canvas)
    solved_roofs = solve_project_roofs_3d(parsed)
    expected_top = solve_beam_roof_top_z(parsed.beams[0], 0.0, solved_roofs, parsed.rooms)
    assert expected_top is not None
    assert beam.elevation + beam.depth == pytest.approx(expected_top, abs=0.05)
    assert col1.height == pytest.approx(beam.elevation, abs=0.05)
    assert col2.height == pytest.approx(beam.elevation, abs=0.05)

    # Undo removes the beam and restores both post heights
    canvas.undo()
    assert canvas.beams == []
    col1, col2 = canvas.columns
    assert col1.height == pytest.approx(pre_beam_h, abs=0.05)
    assert col2.height == pytest.approx(pre_beam_h, abs=0.05)

    # Manual height edit in PropertiesDock clears fit_to_roof so 3D honors the exact height
    dock = PropertiesDock(canvas, canvas.config)
    dock.column_page.set_columns([col1])
    dock.column_page.height_spin.set_value(84.0)
    assert col1.fit_to_roof is False
    assert col1.height == pytest.approx(84.0)
    ir = build_scene_ir_from_canvas(canvas)
    ir_col1 = next(c for c in ir.columns if c.id == col1.identifier)
    assert ir_col1.height_m / INCH_TO_M == pytest.approx(84.0, abs=1e-3)


def test_solve_beam_roof_top_z_caps_at_flat_ceiling() -> None:
    """solve_beam_roof_top_z tucks into open shed roofs and caps at flat ceiling height."""
    lvl = ParsedLevel(id="lvl_1", name="Level 1", elevation=0.0, height=96.0)
    shed = _make_shed_roof("roof_porch", 0.0, 240.0, 0.0, 120.0, "south", eave_height=96.0)
    shed.pitch_rise = 4.0
    shed.eave_lines = [((252.0, 132.0), (-12.0, 132.0))]
    shed.outline_points = [(-12.0, -12.0), (252.0, -12.0), (252.0, 132.0), (-12.0, 132.0)]
    beam = ParsedBeam(
        identifier="beam_1",
        level_id="lvl_1",
        layer_id="lay_1",
        start=(24.0, 60.0),
        end=(216.0, 60.0),
        width=5.5,
        depth=11.25,
        elevation=84.0,
        beam_type="load_bearing",
        material="wood",
        profile="rectangular",
    )
    porch_open = ParsedRoom(
        identifier="rm_1",
        name="Porch",
        points=[(0.0, 0.0), (240.0, 0.0), (240.0, 120.0), (0.0, 120.0)],
        height=96.0,
        level_id="lvl_1",
        ceiling_type="none",
    )
    proj_open = ParsedProject(levels=[lvl], rooms=[porch_open], roofs=[shed], beams=[beam])
    solved_open = solve_project_roofs_3d(proj_open)
    # At y=60 (width 5.5 -> y in [57.25, 62.75]), z_min=96+(132-62.75)/3=119.083, z_max=120.917
    top_open = solve_beam_roof_top_z(beam, 0.0, solved_open, proj_open.rooms)
    assert top_open == pytest.approx(120.917 + 0.25, abs=0.05)

    porch_flat = ParsedRoom(
        identifier="rm_1",
        name="Porch",
        points=[(0.0, 0.0), (240.0, 0.0), (240.0, 120.0), (0.0, 120.0)],
        height=96.0,
        level_id="lvl_1",
        ceiling_type="flat",
    )
    top_flat = solve_beam_roof_top_z(beam, 0.0, solved_open, [porch_flat])
    assert top_flat == pytest.approx(96.0, abs=1e-4)


def test_shed_roof_properties_dock_ceiling_controls() -> None:
    """RoofPropertiesWidget exposes ceiling type/height controls for slab-generated shed roofs."""
    _require_gtk_display()
    canvas = _make_canvas()
    lid = canvas.active_layer_id

    porch = Room(
        points=[(0.0, 0.0), (144.0, 0.0), (144.0, 96.0), (0.0, 96.0)],
        height=96.0,
        layer_id=lid,
    )
    porch.is_slab = True
    canvas.rooms.append(porch)
    shed = canvas.generate_shed_roof_from_room(porch, pitch_rise=3.0, overhang=12.0)
    assert shed is not None

    dock = PropertiesDock(canvas, canvas.config)
    dock.roof_page.set_roof(shed)
    assert dock.roof_page.shed_ceiling_row.get_visible() is True
    assert dock.roof_page.shed_ceiling_combo.get_active_id() == "none"
    assert dock.roof_page.shed_ceiling_height_row.get_visible() is False

    dock.roof_page.shed_ceiling_combo.set_active_id("flat")
    assert porch.ceiling_type == "flat"
    assert dock.roof_page.shed_ceiling_height_row.get_visible() is True

    dock.roof_page.shed_ceiling_height_spin.set_value(100.0)
    assert porch.height == pytest.approx(100.0)

    # Wall-bound shed roof (no source_room_id) hides linked slab ceiling controls
    shed_unlinked = Roof(
        identifier="roof_wall_shed",
        layer_id=lid,
        roof_type="shed",
        pitch_rise=4.0,
        pitch_run=12.0,
        overhang=12.0,
    )
    dock.roof_page.set_roof(shed_unlinked)
    assert dock.roof_page.shed_ceiling_row.get_visible() is False
    assert dock.roof_page.shed_ceiling_height_row.get_visible() is False


def test_demo_house_flat_ceiling_porch_tie_in_geometry(tmp_path: Path) -> None:
    """Demo house with flat-ceiling porch resolves trapezoid infills, gable clip, and cheeks."""
    repo_root = Path(__file__).resolve().parent.parent
    esk_path = repo_root / "examples" / "demo_houses" / "2 Bed 1.5 Bath 1200 sq ft.esk"
    with zipfile.ZipFile(esk_path) as archive:
        xml_path = tmp_path / "project.xml"
        xml_path.write_bytes(archive.read("project.xml"))

    proj = parse_estisketch_xml(str(xml_path))
    porch_room = next(
        rm for rm in proj.rooms if rm.identifier == "room-899d3e8b-be03-472d-abb1-c878000462d7"
    )
    porch_room.ceiling_type = "flat"

    solved = solve_project_roofs_3d(proj)
    main_solved = next(sr for sr in solved if sr.roof_id == "roof-4a3cd397-dd70-4709-87da-6b9004fa1f9b")
    shed_solved = next(sr for sr in solved if sr.roof_id == "roof-9a752ef4-dbeb-4c93-95e9-7576fcadc81c")

    # Main roof south facet keeps full 24" gable overhang above y=285.6 and clips under porch.
    south_facet = next(
        fc for fc in main_solved.facets if max(v[1] for v in fc.vertices_3d) > 300.0
    )
    for vx, vy, _vz in south_facet.vertices_3d:
        if vy > 286.5:
            assert 0.0 - 1e-3 <= vx <= 480.0 + 1e-3
    upper_xs = [vx for vx, vy, _vz in south_facet.vertices_3d if vy < 285.0]
    assert min(upper_xs) == pytest.approx(-27.0, abs=1e-3)
    assert max(upper_xs) == pytest.approx(507.0, abs=1e-3)

    # Porch rake trapezoids are centered at x=-0.06 / 480.06 (outer faces -3.06 / 483.06)
    # and match ~102" roof height at the front beam line y=459.97.
    rake_traps = [
        inf
        for inf in shed_solved.gable_infills
        if max(inf.p_start[1], inf.p_end[1]) > 450.0 and inf.z_end is not None
    ]
    assert len(rake_traps) == 2
    for inf in rake_traps:
        half_t = 0.5 * inf.thickness
        outer_x = inf.p_start[0] - half_t if inf.p_start[0] < 240.0 else inf.p_start[0] + half_t
        assert round(outer_x, 2) in {-3.06, 483.06}
        assert round(inf.p_start[0], 2) in {-0.06, 480.06}
        assert min(inf.z_base, inf.z_end or inf.z_base, inf.z_peak) == pytest.approx(96.0, abs=1e-2)
        assert inf.z_peak == pytest.approx(102.0, abs=0.2) or inf.z_end == pytest.approx(
            102.0, abs=0.2
        )

    # Flush gable cheeks centered at x=0 and x=480 (outer faces -3 and 483) meet the porch rakes at y=363.
    cheek_infills = [
        inf
        for inf in shed_solved.gable_infills
        if max(inf.p_start[1], inf.p_end[1]) <= 364.0
    ]
    cheek_xs = [round(inf.p_start[0], 1) for inf in cheek_infills if inf.z_end is not None]
    assert 0.0 in cheek_xs and 480.0 in cheek_xs
    assert max(max(inf.p_start[1], inf.p_end[1]) for inf in cheek_infills) == pytest.approx(
        363.0, abs=1e-2
    )

    # All porch rake trapezoids and cheek infills inherit adjacent exterior wall siding color.
    expected_rgb = (0.803921568627451, 0.6705882352941176, 0.5607843137254902)
    for inf in shed_solved.gable_infills:
        assert inf.left_color == pytest.approx(expected_rgb, abs=1e-4)
        assert inf.right_color == pytest.approx(expected_rgb, abs=1e-4)

    scene = build_scene_ir(proj)
    shed_ir = next(rf for rf in scene.roofs if rf.id == shed_solved.roof_id)
    assert any(g.z_end_m is not None for g in shed_ir.gable_infills)
    for g in shed_ir.gable_infills:
        assert g.color == pytest.approx(expected_rgb, abs=1e-4)


def test_shed_flat_ceiling_infills_inherit_abutting_wall_color_over_distant_wall() -> None:
    """Flat-ceiling shed infills inherit the abutting wall's finish/color over distant walls."""
    lvl = ParsedLevel(id="lvl_1", name="Level 1", elevation=0.0, height=96.0)
    distant_wall = ParsedWall(
        identifier="distant_blue",
        set_index=0,
        wall_index=0,
        start=(0.0, -300.0),
        end=(144.0, -300.0),
        width=6.0,
        height=96.0,
        height_at_end=96.0,
        exterior_wall=True,
        level_id="lvl_1",
        layer_id="lay_1",
        exterior_finish="Vinyl Siding",
        right_finish="Vinyl Siding",
        right_color=(0.1, 0.2, 0.9),
    )
    abutting_wall = ParsedWall(
        identifier="abut_tan",
        set_index=0,
        wall_index=1,
        start=(-12.0, 0.0),
        end=(156.0, 0.0),
        width=6.0,
        height=120.0,
        height_at_end=120.0,
        exterior_wall=True,
        level_id="lvl_1",
        layer_id="lay_1",
        exterior_finish="Hardie Lap Siding",
        right_finish="Hardie Lap Siding",
        right_color=(0.82, 0.68, 0.52),
    )
    porch = ParsedRoom(
        identifier="porch_1",
        name="Porch",
        points=[(0.0, 0.0), (144.0, 0.0), (144.0, 96.0), (0.0, 96.0)],
        height=96.0,
        level_id="lvl_1",
        ceiling_type="flat",
    )
    shed = ParsedRoof(
        identifier="roof_porch",
        level_id="lvl_1",
        layer_id="lay_1",
        roof_type="shed",
        pitch_rise=3.0,
        pitch_run=12.0,
        overhang=12.0,
        material="asphalt_shingle",
        eave_height=96.0,
        eave_lines=[((156.0, 108.0), (-12.0, 108.0))],
        outline_points=[(-12.0, 0.0), (156.0, 0.0), (156.0, 108.0), (-12.0, 108.0)],
        source_room_id="porch_1",
    )
    proj = ParsedProject(
        levels=[lvl], walls=[distant_wall, abutting_wall], rooms=[porch], roofs=[shed]
    )
    solved = solve_roof_3d(shed, proj)
    assert len(solved.gable_infills) == 4
    for inf in solved.gable_infills:
        assert inf.exterior_finish == "Hardie Lap Siding"
        assert inf.right_color == pytest.approx((0.82, 0.68, 0.52), abs=1e-4)


def test_properties_dock_wall_and_roof_emit_content_changed() -> None:
    """Editing wall or roof materials in PropertiesDock emits content-changed for 3D sync."""
    _require_gtk_display()
    canvas = _make_canvas()
    lid = canvas.active_layer_id
    events: list[str] = []
    canvas.connect("content-changed", lambda _c: events.append("changed"))

    wall = Wall(start=(0.0, 0.0), end=(120.0, 0.0), width=6.0, height=96.0, layer_id=lid)
    roof = Roof(
        identifier="roof_1",
        layer_id=lid,
        roof_type="gable",
        pitch_rise=6.0,
        pitch_run=12.0,
        overhang=12.0,
        material="asphalt_shingle",
    )
    dock = PropertiesDock(canvas, canvas.config)

    dock.wall_page.set_wall(wall)
    events.clear()
    wall_model = dock.wall_page.right_finish_combo.get_model()
    next_wall_idx = 1 if wall_model is not None and len(wall_model) > 1 else 0
    if dock.wall_page.right_finish_combo.get_active() == next_wall_idx:
        next_wall_idx = 0
    dock.wall_page.right_finish_combo.set_active(next_wall_idx)
    assert len(events) >= 1

    events.clear()
    dock.wall_page.on_clear_right_color(None)
    assert len(events) >= 1

    dock.roof_page.set_roof(roof)
    events.clear()
    roof_model = dock.roof_page.material_combo.get_model()
    next_roof_idx = 1 if roof_model is not None and len(roof_model) > 1 else 0
    if dock.roof_page.material_combo.get_active() == next_roof_idx:
        next_roof_idx = 0
    dock.roof_page.material_combo.set_active(next_roof_idx)
    assert len(events) >= 1
