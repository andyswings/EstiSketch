"""Headless regression tests for independent polygon roof drawing and editing."""

from __future__ import annotations

import math
from types import SimpleNamespace

from EstiSketch.Canvas.events_roof import CanvasRoofEventsMixin
from EstiSketch.components import Beam, Column, Layer, Level, Room, Wall
from EstiSketch.geometry.roof_polygon import (
    convert_wall_roof_to_polygon,
    detect_bearing_height_in,
    detect_polygon_tie_in_edges,
    initialize_polygon_roof_edges,
    solve_polygon_roof_2d,
)
from EstiSketch.help_content import TOOL_GUIDES, resolve_topic_for_tool
from EstiSketch.project_io import open_project, save_project
from EstiSketch.Resources.tool_hints import TOOL_HINTS
from EstiSketch.roof_components import Roof, RoofEdge, RoofLine
from EstiSketch.scene_ir.parsed import parse_estisketch_canvas
from EstiSketch.scene_ir.solvers import solve_project_roofs_3d, solve_roof_3d
from EstiSketch.ui.command_registry import build_command_catalog
from EstiSketch.ui.context_actions import resolve_context_actions


class _StubCanvas(CanvasRoofEventsMixin):
    """Minimal headless canvas stub exercising ``CanvasRoofMixin`` and XML I/O."""

    def __init__(self) -> None:
        self.config = SimpleNamespace(
            PIXELS_PER_INCH=2.0,
            WINDOW_WIDTH=1200,
            WINDOW_HEIGHT=800,
        )
        self.levels = [Level(id="lvl_1", name="Level 1", elevation=0.0, height=96.0)]
        self.layers = [Layer(id="layer_0", name="Layer 0", level_id="lvl_1")]
        self.active_layer_id = "layer_0"
        self.wall_sets: list[list[Wall]] = []
        self.walls: list[Wall] = []
        self.rooms: list[Room] = []
        self.floor_openings: list[object] = []
        self.doors: list[object] = []
        self.windows: list[object] = []
        self.texts: list[object] = []
        self.dimensions: list[object] = []
        self.dimension_chains: list[object] = []
        self.leader_callouts: list[object] = []
        self.polylines: list[object] = []
        self.polyline_sets: list[object] = []
        self.circles: list[object] = []
        self.arcs: list[object] = []
        self.roofs: list[Roof] = []
        self.stairs: list[object] = []
        self.fixtures: list[object] = []
        self.columns: list[Column] = []
        self.column_constraints: list[object] = []
        self.beams: list[Beam] = []
        self.railings: list[object] = []
        self.groups: list[object] = []
        self.building_units: list[object] = []
        self.blueprints: list[object] = []
        self.custom_assets: list[object] = []
        self.overrides_3d: dict[str, object] = {}
        self.north_angle = 0.0
        self.existing_ids: list[str] = []
        self.selected_items: list[dict[str, object]] = []
        self.saved_count = 0
        self.content_changed_count = 0
        self.hints: list[str] = []
        self.tool_mode = "draw_roof_polygon"
        self.roof_polygon_draw_shape = "polygon"
        self.roof_polygon_default_style = "gable"
        self.current_roof_polygon_points: list[tuple[float, float]] = []
        self.current_roof_polygon_preview: tuple[float, float] | None = None
        self.roof_polygon_rect_start: tuple[float, float] | None = None
        self.zoom = 1.0
        self.offset_x = 0.0
        self.offset_y = 0.0
        self.snap_manager = SimpleNamespace(snap_enabled=False)

    def get_all_walls(self) -> list[Wall]:
        return [w for ws in self.wall_sets for w in ws] + list(self.walls)

    def get_wall_by_identifier(self, wid: str) -> Wall | None:
        return next((w for w in self.get_all_walls() if w.identifier == wid), None)

    def get_layer_by_id(self, lid: str) -> Layer | None:
        return next((ly for ly in self.layers if ly.id == lid), None)

    def is_object_on_locked_layer(self, obj: object) -> bool:
        return bool(getattr(obj, "locked", False))

    def get_wall_top_elevations(self, wall: Wall) -> tuple[float, float]:
        lvl = self.levels[0]
        h0 = float(getattr(wall, "height", 96.0))
        h1 = float(getattr(wall, "height_at_end", h0))
        return (lvl.elevation + h0, lvl.elevation + h1)

    def generate_identifier(self, prefix: str, existing: object = None) -> str:
        ids = existing if isinstance(existing, list) else self.existing_ids
        idx = 1
        while f"{prefix}_{idx}" in ids:
            idx += 1
        return f"{prefix}_{idx}"

    def save_state(self) -> None:
        self.saved_count += 1

    def emit(self, signal: str, *_args: object) -> None:
        if signal == "content-changed":
            self.content_changed_count += 1

    def queue_draw(self) -> None:
        pass

    def update_hint(self, text: str) -> None:
        self.hints.append(text)

    def _emit_tool_state_changed(self) -> None:
        pass


def _make_rect(
    x0: float, y0: float, x1: float, y1: float
) -> list[tuple[float, float]]:
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


def test_freestanding_polygon_gable_hip_and_shed() -> None:
    pts = _make_rect(0.0, 0.0, 240.0, 144.0)  # 20' x 12'

    # Gable: shorter pair (edges 1 and 3) become gables; longer pair eaves.
    g_edges, _ = initialize_polygon_roof_edges(pts, style="gable")
    assert [e.edge_type for e in g_edges] == ["eave", "gable", "eave", "gable"]
    g_res = solve_polygon_roof_2d(
        pts, g_edges, roof_type="gable", pitch_rise=6.0, overhang=12.0
    )
    assert g_res.roof_type == "gable"
    assert len(g_res.ridge_lines) == 1
    assert len(g_res.eave_lines) == 2
    assert len(g_res.rake_lines) == 2
    expected_2d_sqft = (264.0 * 168.0) / 144.0
    expected_3d_sqft = expected_2d_sqft * math.hypot(1.0, 6.0 / 12.0)
    total_area = sum(float(p["area_3d_sqft"]) for p in g_res.roof_planes)
    assert math.isclose(total_area, expected_3d_sqft, rel_tol=0.02)

    # Hip: all 4 edges eaves -> 4 hip lines, 1 ridge.
    h_edges, _ = initialize_polygon_roof_edges(pts, style="hip")
    assert [e.edge_type for e in h_edges] == ["eave", "eave", "eave", "eave"]
    h_res = solve_polygon_roof_2d(
        pts, h_edges, roof_type="hip", pitch_rise=6.0, overhang=12.0
    )
    assert h_res.roof_type == "hip"
    assert len(h_res.hip_lines) == 4
    assert len(h_res.ridge_lines) == 1

    # Freestanding shed: edge 0 defaults to low eave.
    s_edges, s_eave_idx = initialize_polygon_roof_edges(pts, style="shed")
    assert s_eave_idx == 0
    assert s_edges[0].edge_type == "eave"
    s_res = solve_polygon_roof_2d(
        pts,
        s_edges,
        roof_type="shed",
        pitch_rise=3.0,
        overhang=12.0,
        shed_eave_edge_index=s_eave_idx,
    )
    assert s_res.roof_type == "shed"
    assert len(s_res.eave_lines) == 1
    assert len(s_res.roof_planes) == 1
    expected_shed_3d = ((264.0 * 168.0) / 144.0) * math.hypot(1.0, 3.0 / 12.0)
    assert math.isclose(float(s_res.roof_planes[0]["area_3d_sqft"]), expected_shed_3d, rel_tol=0.01)


def test_partial_wall_bumpout_tie_in_detection_and_styles() -> None:
    # 40' house wall along y=0 (x=0..480), bump-out porch 12'x10' attached at x=120..264.
    long_wall = Wall(start=(0.0, 0.0), end=(480.0, 0.0), width=5.5, height=96.0, identifier="w_main")
    house_room = Room(
        points=[(0.0, -240.0), (480.0, -240.0), (480.0, 0.0), (0.0, 0.0)],
        identifier="r_house",
    )
    bumpout_pts = _make_rect(120.0, 0.0, 264.0, 120.0)

    ties = detect_polygon_tie_in_edges(
        bumpout_pts,
        walls=[long_wall],
        rooms=[house_room],
        bearing_z_in=96.0,
    )
    assert ties == {0}

    # Gable wing: edge 0 tie_in (0" overhang), opposite edge 2 gable, sides eave.
    g_edges, _ = initialize_polygon_roof_edges(bumpout_pts, style="gable", tie_in_indices=ties)
    assert [e.edge_type for e in g_edges] == ["tie_in", "eave", "gable", "eave"]
    assert g_edges[0].overhang == 0.0
    g_res = solve_polygon_roof_2d(
        bumpout_pts, g_edges, roof_type="gable", pitch_rise=6.0, overhang=12.0
    )
    # Tie-in edge y stays flush at y=0 (no overhang into main house).
    tie_seg = g_res.tie_in_lines[0]
    assert math.isclose(tie_seg[0][1], 0.0, abs_tol=0.1)
    assert math.isclose(tie_seg[1][1], 0.0, abs_tol=0.1)
    # Front gable overhang extends outward to y=132.
    assert max(p[1] for p in g_res.outline_points) == 132.0

    # Hip wing: edge 0 tie_in, edges 1..3 eave -> 2 outer hips + 1 ridge into tie-in wall.
    h_edges, _ = initialize_polygon_roof_edges(bumpout_pts, style="hip", tie_in_indices=ties)
    assert [e.edge_type for e in h_edges] == ["tie_in", "eave", "eave", "eave"]
    h_res = solve_polygon_roof_2d(
        bumpout_pts, h_edges, roof_type="hip", pitch_rise=6.0, overhang=12.0
    )
    assert len(h_res.ridge_lines) == 1
    assert len(h_res.hip_lines) == 2

    # Shed porch: slopes AWAY from tie_in wall (edge 0) -> opposite edge 2 is low eave.
    s_edges, s_eave_idx = initialize_polygon_roof_edges(
        bumpout_pts, style="shed", tie_in_indices=ties
    )
    assert s_eave_idx == 2
    assert s_edges[0].edge_type == "tie_in"
    assert s_edges[2].edge_type == "eave"


def test_freestanding_four_walls_have_no_tie_in_edges() -> None:
    pts = _make_rect(0.0, 0.0, 240.0, 144.0)
    walls = [
        Wall(start=pts[i], end=pts[(i + 1) % 4], width=5.5, height=96.0, identifier=f"w{i}")
        for i in range(4)
    ]
    ties = detect_polygon_tie_in_edges(pts, walls=walls, bearing_z_in=96.0)
    assert ties == set()


def test_open_porch_bearing_height_from_beam_and_column() -> None:
    porch_pts = _make_rect(0.0, 0.0, 144.0, 96.0)
    beam = Beam(start=(0.0, 96.0), end=(144.0, 96.0), elevation=80.0, depth=10.0)
    col = Column(x=0.0, y=96.0, base_elevation=0.0, height=90.0)
    h_beam = detect_bearing_height_in(porch_pts, beams=[beam], level_height_in=96.0)
    h_col = detect_bearing_height_in(porch_pts, columns=[col], level_height_in=96.0)
    assert math.isclose(h_beam, 90.0, abs_tol=1e-3)
    assert math.isclose(h_col, 90.0, abs_tol=1e-3)


def test_l_shaped_polygon_roof_solver() -> None:
    l_pts = [
        (0.0, 0.0),
        (360.0, 0.0),
        (360.0, 180.0),
        (180.0, 180.0),
        (180.0, 360.0),
        (0.0, 360.0),
    ]
    edges, _ = initialize_polygon_roof_edges(l_pts, style="gable")
    res = solve_polygon_roof_2d(l_pts, edges, roof_type="gable", pitch_rise=6.0, overhang=12.0)
    assert len(res.ridge_lines) == 2
    assert len(res.valley_lines) == 1
    assert len(res.hip_lines) == 1
    assert len(res.outline_points) == 6
    assert sum(float(p["area_3d_sqft"]) for p in res.roof_planes) > 0.0


def test_canvas_edge_vertex_editing_and_wall_conversion() -> None:
    canvas = _StubCanvas()
    pts = _make_rect(0.0, 0.0, 240.0, 144.0)
    roof = canvas.create_polygon_roof(pts, style="gable", pitch_rise=6.0, overhang=12.0)
    assert roof is not None
    assert roof.is_polygon_roof
    assert len(roof.footprint_points) == 4
    assert canvas.saved_count == 1
    assert canvas.content_changed_count == 1

    # Flip gable edge 1 -> eave and tie_in edge 0 -> tie_in.
    assert canvas.set_polygon_roof_edge_type(roof, 0, "tie_in")
    assert roof.edges[0].overhang == 0.0
    assert canvas.set_polygon_roof_edge_overhang(roof, 1, 24.0)
    assert roof.edges[1].overhang == 24.0
    assert canvas.set_polygon_roof_edge_pitch(roof, 2, 8.0)
    assert roof.edges[2].pitch_rise == 8.0

    # Insert & delete vertex (and guard min 3 vertices).
    assert canvas.insert_polygon_roof_vertex(roof, 2, point=(120.0, 160.0))
    assert len(roof.footprint_points) == 5
    assert canvas.delete_polygon_roof_vertex(roof, 3)
    assert len(roof.footprint_points) == 4
    assert canvas.delete_polygon_roof_vertex(roof, 0)
    assert len(roof.footprint_points) == 3
    assert not canvas.delete_polygon_roof_vertex(roof, 0)

    # Convert wall-marked roof to editable polygon (and reject curved-wall roof).
    walls = [
        Wall(start=pts[i], end=pts[(i + 1) % 4], width=5.5, height=96.0, identifier=f"w{i}")
        for i in range(4)
    ]
    wall_roof = Roof(
        identifier="roof_wall_1",
        roof_type="gable",
        pitch_rise=6.0,
        overhang=12.0,
        edges=[
            RoofEdge(wall_identifier="w0", edge_type="eave"),
            RoofEdge(wall_identifier="w1", edge_type="gable"),
            RoofEdge(wall_identifier="w2", edge_type="eave"),
            RoofEdge(wall_identifier="w3", edge_type="gable"),
        ],
    )
    assert convert_wall_roof_to_polygon(wall_roof, walls)
    assert wall_roof.is_polygon_roof
    assert [e.edge_type for e in wall_roof.edges] == ["eave", "gable", "eave", "gable"]
    assert all(e.wall_identifier == "" for e in wall_roof.edges)

    curved = Wall(
        start=(0.0, 0.0),
        end=(120.0, 0.0),
        width=5.5,
        height=96.0,
        is_curved=True,
        arc_center=(60.0, 60.0),
        arc_radius=60.0,
        identifier="w_arc",
    )
    curved_roof = Roof(
        identifier="roof_arc",
        edges=[RoofEdge(wall_identifier="w_arc", edge_type="eave")],
    )
    assert not convert_wall_roof_to_polygon(curved_roof, [curved])


def test_xml_roundtrip_polygon_and_legacy_manual_lines(tmp_path) -> None:
    canvas = _StubCanvas()
    pts = _make_rect(0.0, 0.0, 192.0, 120.0)
    poly_roof = canvas.create_polygon_roof(pts, style="gable", pitch_rise=5.0, overhang=18.0)
    assert poly_roof is not None
    canvas.set_polygon_roof_edge_type(poly_roof, 0, "tie_in")
    canvas.set_polygon_roof_edge_pitch(poly_roof, 2, 7.0)

    legacy_roof = Roof(
        identifier="roof_legacy",
        roof_type="custom",
        pitch_rise=6.0,
        overhang=12.0,
        manual_lines=[
            RoofLine(
                identifier="rl_1",
                start=(0.0, 0.0),
                end=(100.0, 0.0),
                line_type="ridge",
                pitch_rise=6.0,
            )
        ],
    )
    canvas.roofs.append(legacy_roof)

    xml_path = tmp_path / "poly_roof_roundtrip.esk"
    save_project(canvas, 1200, 800, str(xml_path))

    loaded = _StubCanvas()
    open_project(loaded, str(xml_path))
    assert len(loaded.roofs) == 2

    reloaded_poly = next(r for r in loaded.roofs if r.identifier == poly_roof.identifier)
    assert reloaded_poly.is_polygon_roof
    assert len(reloaded_poly.footprint_points) == 4
    assert reloaded_poly.edges[0].edge_type == "tie_in"
    assert reloaded_poly.edges[0].overhang == 0.0
    assert reloaded_poly.edges[2].pitch_rise == 7.0
    assert reloaded_poly.eave_height == 96.0

    reloaded_legacy = next(r for r in loaded.roofs if r.identifier == "roof_legacy")
    assert not reloaded_legacy.is_polygon_roof
    assert len(reloaded_legacy.manual_lines) == 1


def test_3d_polygon_open_porch_gable_infill_and_tie_in_clipping() -> None:
    # Open porch gable roof with NO walls underneath -> must still generate gable infills!
    canvas = _StubCanvas()
    porch_pts = _make_rect(0.0, 0.0, 144.0, 120.0)
    porch_roof = canvas.create_polygon_roof(
        porch_pts, style="gable", pitch_rise=6.0, overhang=12.0
    )
    assert porch_roof is not None
    project = parse_estisketch_canvas(canvas)
    solved = solve_roof_3d(project.roofs[0], project)
    assert len(solved.facets) == 2
    assert len(solved.gable_infills) == 2
    assert all(inf.z_peak > inf.z_base + 12.0 for inf in solved.gable_infills)

    # Partial-wall tie-in wing attached to a taller wall + intersecting main roof slope.
    canvas2 = _StubCanvas()
    main_wall = Wall(
        start=(0.0, 0.0), end=(480.0, 0.0), width=5.5, height=144.0, identifier="w_tall"
    )
    canvas2.wall_sets = [[main_wall]]
    canvas2.rooms = [
        Room(
            points=[(0.0, -240.0), (480.0, -240.0), (480.0, 0.0), (0.0, 0.0)],
            identifier="r_main",
        )
    ]
    main_roof = Roof(
        identifier="roof_main",
        roof_type="gable",
        pitch_rise=8.0,
        pitch_run=12.0,
        overhang=12.0,
        eave_height=96.0,
        outline_points=[(-12.0, -252.0), (492.0, -252.0), (492.0, 12.0), (-12.0, 12.0)],
        eave_lines=[((492.0, 12.0), (-12.0, 12.0)), ((-12.0, -252.0), (492.0, -252.0))],
        ridge_lines=[((-12.0, -120.0), (492.0, -120.0))],
    )
    canvas2.roofs.append(main_roof)

    wing_pts = _make_rect(120.0, 0.0, 264.0, 120.0)
    wing_roof = canvas2.create_polygon_roof(
        wing_pts, style="gable", pitch_rise=6.0, overhang=12.0
    )
    assert wing_roof is not None
    assert wing_roof.edges[0].edge_type == "tie_in"
    wing_roof.eave_height = 96.0

    project2 = parse_estisketch_canvas(canvas2)
    solved_list = solve_project_roofs_3d(project2)
    solved_wing = next(s for s in solved_list if s.roof_id == wing_roof.identifier)
    assert len(solved_wing.facets) >= 2
    # No facet vertex should poke past the tie-in wall plane y=0 into the main house.
    for facet in solved_wing.facets:
        for _vx, vy, _vz in facet.vertices_3d:
            assert vy >= -0.5


def test_draw_roof_polygon_replaces_add_roof_line_in_ui_registries() -> None:
    from pathlib import Path

    toolbar_src = (
        Path(__file__).resolve().parents[1] / "src" / "EstiSketch" / "toolbar.py"
    ).read_text(encoding="utf-8")
    assert '"draw_roof_polygon"' in toolbar_src
    assert '("add_roof_line"' not in toolbar_src

    fake_app = SimpleNamespace(canvas=_StubCanvas(), tool_buttons={}, config=SimpleNamespace())
    cmd_ids = {spec.command_id for spec in build_command_catalog(fake_app)}
    assert "tool.draw_roof_polygon" in cmd_ids
    assert "tool.add_roof_line" not in cmd_ids

    assert "draw_roof_polygon" in TOOL_HINTS
    assert "add_roof_line" not in TOOL_HINTS

    guide_ids = {entry.tool_id for entry in TOOL_GUIDES}
    assert "draw_roof_polygon" in guide_ids
    assert "add_roof_line" not in guide_ids
    assert resolve_topic_for_tool("draw_roof_polygon") == "stairs_and_roofs"

    canvas = _StubCanvas()
    state = resolve_context_actions(canvas)
    action_ids = {a.action_id for a in state.actions}
    assert {
        "roof_poly.shape_polygon",
        "roof_poly.shape_rectangle",
        "roof_poly.style_gable",
        "roof_poly.style_hip",
        "roof_poly.style_shed",
    }.issubset(action_ids)

    # Edge and vertex contextual actions.
    roof = canvas.create_polygon_roof(_make_rect(0.0, 0.0, 144.0, 96.0), style="gable")
    assert roof is not None
    canvas.tool_mode = "pointer"
    canvas.selected_items = [{"type": "roof_edge", "object": (roof, 0), "roof": roof}]
    edge_state = resolve_context_actions(canvas)
    assert {"roof_edge.eave", "roof_edge.gable", "roof_edge.tie_in", "roof_edge.insert_vertex"} <= {
        a.action_id for a in edge_state.actions
    }

    canvas.selected_items = [{"type": "roof_vertex", "object": (roof, 0), "roof": roof}]
    vert_state = resolve_context_actions(canvas)
    assert "roof_vertex.delete" in {a.action_id for a in vert_state.actions}

    # Wall-marked roof exposes Convert to Editable Polygon.
    wall_roof = Roof(
        identifier="roof_wall",
        roof_type="gable",
        outline_points=_make_rect(0.0, 0.0, 144.0, 96.0),
    )
    canvas.selected_items = [{"type": "roof", "object": wall_roof}]
    wall_state = resolve_context_actions(canvas)
    assert "roof.convert_to_polygon" in {a.action_id for a in wall_state.actions}


def test_polygon_roof_gable_infills_flush_with_walls_and_freestanding() -> None:
    import pytest

    def _make_house_canvas() -> _StubCanvas:
        c = _StubCanvas()
        w_n = Wall(start=(0.0, 0.0), end=(240.0, 0.0), width=6.0, height=96.0, identifier="w_n")
        w_e = Wall(start=(240.0, 0.0), end=(240.0, 144.0), width=6.0, height=96.0, identifier="w_e")
        w_s = Wall(start=(240.0, 144.0), end=(0.0, 144.0), width=6.0, height=96.0, identifier="w_s")
        w_w = Wall(start=(0.0, 144.0), end=(0.0, 0.0), width=6.0, height=96.0, identifier="w_w")
        for w in (w_n, w_e, w_s, w_w):
            w.exterior_wall = True
            w.exterior_finish = "Hardie Lap Siding"
            w.left_finish = "Drywall"
            w.right_finish = "Hardie Lap Siding"
            w.right_color = (0.7, 0.6, 0.5)
        c.wall_sets = [[w_n, w_e, w_s, w_w]]
        return c

    # 1. Polygon snapped to outer wall corners (-3..243, -3..147) aligns flush on wall centerlines 0 and 240.
    c_outer = _make_house_canvas()
    r_outer = c_outer.create_polygon_roof(
        _make_rect(-3.0, -3.0, 243.0, 147.0), style="gable", pitch_rise=6.0, overhang=12.0
    )
    assert r_outer is not None
    p_outer = parse_estisketch_canvas(c_outer)
    s_outer = solve_roof_3d(p_outer.roofs[0], p_outer)
    assert len(s_outer.gable_infills) == 2
    by_x_outer = {round(inf.p_start[0], 2): inf for inf in s_outer.gable_infills}
    assert set(by_x_outer.keys()) == {0.0, 240.0}
    west_inf = by_x_outer[0.0]
    east_inf = by_x_outer[240.0]
    for inf in (west_inf, east_inf):
        assert inf.thickness == pytest.approx(6.0)
        assert inf.p_end[0] == pytest.approx(inf.p_start[0])
        assert inf.left_finish == "Drywall"
        assert inf.right_finish == "Hardie Lap Siding"
        assert inf.right_color == pytest.approx((0.7, 0.6, 0.5))
    # Direction matches pw.start -> pw.end so left/right finishes are not swapped.
    assert west_inf.p_start[1] > west_inf.p_end[1]  # w_w runs (0,144) -> (0,0)
    assert east_inf.p_start[1] < east_inf.p_end[1]  # w_e runs (240,0) -> (240,144)

    # 2. Polygon snapped to inner wall corners (3..237, 3..141) also aligns flush on 0 and 240.
    c_inner = _make_house_canvas()
    r_inner = c_inner.create_polygon_roof(
        _make_rect(3.0, 3.0, 237.0, 141.0), style="gable", pitch_rise=6.0, overhang=12.0
    )
    assert r_inner is not None
    p_inner = parse_estisketch_canvas(c_inner)
    s_inner = solve_roof_3d(p_inner.roofs[0], p_inner)
    assert len(s_inner.gable_infills) == 2
    assert {round(inf.p_start[0], 2) for inf in s_inner.gable_infills} == {0.0, 240.0}
    assert {round(inf.p_end[0], 2) for inf in s_inner.gable_infills} == {0.0, 240.0}

    # 3. Freestanding polygon roof (no walls) shifts inward by 0.5*thickness so outer faces are flush at 0 and 144.
    c_free = _StubCanvas()
    r_free = c_free.create_polygon_roof(
        _make_rect(0.0, 0.0, 144.0, 120.0), style="gable", pitch_rise=6.0, overhang=12.0
    )
    assert r_free is not None
    p_free = parse_estisketch_canvas(c_free)
    s_free = solve_roof_3d(p_free.roofs[0], p_free)
    assert len(s_free.gable_infills) == 2
    for inf in s_free.gable_infills:
        half_t = 0.5 * inf.thickness
        assert inf.p_start[0] == pytest.approx(inf.p_end[0])
        if inf.p_start[0] < 72.0:
            assert inf.p_start[0] - half_t == pytest.approx(0.0, abs=1e-3)
        else:
            assert inf.p_start[0] + half_t == pytest.approx(144.0, abs=1e-3)

