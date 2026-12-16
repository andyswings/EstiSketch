"""Headless unit tests for Columns / Posts, edge arrays, symmetry constraints, XML, and 3D."""

from __future__ import annotations

import json
import math
from types import SimpleNamespace
from pathlib import Path

import pytest

from EstiSketch import config, native_3d
from EstiSketch.Canvas.canvas_state import CanvasStateMixin
from EstiSketch.Canvas.multi_move import apply_multi_drag_delta, capture_multi_drag_snapshot
from EstiSketch.Canvas.project_reset import reset_canvas_content
from EstiSketch.components import Beam, Column, ColumnConstraint, Door, Layer, Level, Room, Wall
from EstiSketch.geometry.columns import (
    clamp_column_onto_slab,
    compute_edge_column_positions,
    create_door_centered_constraint,
    find_nearest_room_edge,
    generate_columns_along_edge,
    get_constraints_for_column,
    prune_column_constraints,
    solve_column_constraints,
)
from EstiSketch.geometry.shed_roof import compute_shed_roof_geometry
from EstiSketch.project_io import open_project, save_project
from EstiSketch.roof_components import Roof
from EstiSketch.scene_ir import (
    INCH_TO_M,
    build_scene_ir_from_canvas,
    build_scene_ir_from_xml,
    diff_scene_ir,
)
from EstiSketch.View3D.editor import Editor3DController, canvas_in_to_world_m


class _FakeCanvas(CanvasStateMixin):
    """Minimal headless canvas stub exercising state, persistence, constraints, and 3D."""

    def __init__(self) -> None:
        self.config = SimpleNamespace(**config.DEFAULT_SETTINGS)
        self.existing_ids: list[str] = ["lvl_1", "layer_0"]
        self.levels = [Level(id="lvl_1", name="Level 1", elevation=0.0, height=96.0)]
        self.layers = [Layer(id="layer_0", name="Layer 0", level_id="lvl_1")]
        self.active_level_id = "lvl_1"
        self.active_layer_id = "layer_0"
        self.wall_sets: list[list[Wall]] = []
        self.walls: list[Wall] = []
        self.current_wall = None
        self.drawing_wall = False
        self.rooms: list[Room] = []
        self.current_room_points: list[tuple[float, float]] = []
        self.floor_openings: list[object] = []
        self.current_opening_points: list[tuple[float, float]] = []
        self.current_opening_preview = None
        self.fixtures: list[object] = []
        self.columns: list[Column] = []
        self.column_constraints: list[ColumnConstraint] = []
        self.beams: list[Beam] = []
        self.polylines: list[object] = []
        self.polyline_sets: list[list[object]] = []
        self.doors: list[tuple[object, Door, float]] = []
        self.windows: list[tuple[object, object, float]] = []
        self.texts: list[object] = []
        self.dimensions: list[object] = []
        self.circles: list[object] = []
        self.arcs: list[object] = []
        self.roofs: list[object] = []
        self.stairs: list[object] = []
        self.blueprints: list[object] = []
        self.dimension_chains: list[object] = []
        self.leader_callouts: list[object] = []
        self.groups: list[object] = []
        self.custom_assets: list[object] = []
        self.overrides_3d: dict[str, object] = {}
        self.views_3d: dict[str, object] = {}
        self.blender_sync_state: dict[str, object] = {}
        self.plugin_extensions: dict[str, object] = {}
        self.plugin_xml_extensions: dict[str, object] = {}
        self.takeoff_state: dict[str, object] = {
            "assumptions": {},
            "overrides": {},
            "custom_items": [],
            "reference": None,
        }
        self.north_angle = 0.0
        self.cut_lower_ceiling_under_stairs = False
        self.ghost_level_id = None
        self.ghost_opacity = 0.25
        self.print_settings = None
        self.selected_items: list[dict[str, object]] = []
        self.clipboard: list[dict[str, object]] = []
        self.undo_stack: list[dict[str, object]] = []
        self.redo_stack: list[dict[str, object]] = []
        self.snap_type = "none"
        self.emitted: list[str] = []

    def emit(self, signal_name: str, *_args: object) -> None:
        self.emitted.append(signal_name)

    def queue_draw(self) -> None:
        pass

    def is_object_on_locked_layer(self, obj: object) -> bool:
        if getattr(obj, "locked", False):
            return True
        lid = getattr(obj, "layer_id", "")
        for ly in self.layers:
            if ly.id == lid:
                return bool(ly.locked)
        return False

    def is_object_on_visible_layer(self, obj: object) -> bool:
        if getattr(obj, "visible", True) is False:
            return False
        lid = getattr(obj, "layer_id", "")
        for ly in self.layers:
            if ly.id == lid:
                return bool(ly.visible)
        return True


def test_column_shapes_corners_and_hit_testing() -> None:
    sq = Column(x=10.0, y=20.0, shape="square", width=6.0, depth=12.0)
    assert sq.effective_depth == pytest.approx(6.0)
    assert sq.point_inside(12.5, 22.5)
    assert not sq.point_inside(14.0, 20.0)

    rect = Column(x=0.0, y=0.0, shape="rectangular", width=12.0, depth=4.0, rotation=90.0)
    assert rect.effective_depth == pytest.approx(4.0)
    assert rect.point_inside(0.0, 5.5)
    assert not rect.point_inside(5.5, 0.0)
    assert len(rect.world_corners()) == 4

    rnd = Column(x=50.0, y=50.0, shape="round", width=10.0)
    assert rnd.point_inside(54.5, 50.0)
    assert not rnd.point_inside(54.0, 54.0)


def test_edge_array_spacing_count_and_winding_independence() -> None:
    # CCW porch room: 240" x 120"
    ccw_room = Room(points=[(0.0, 0.0), (240.0, 0.0), (240.0, 120.0), (0.0, 120.0)])
    # CW porch room (reversed)
    cw_room = Room(points=[(0.0, 0.0), (0.0, 120.0), (240.0, 120.0), (240.0, 0.0)])

    hit_ccw = find_nearest_room_edge([ccw_room], 100.0, 2.0, max_dist=12.0)
    hit_cw = find_nearest_room_edge([cw_room], 100.0, 2.0, max_dist=12.0)
    assert hit_ccw is not None and hit_cw is not None
    assert hit_ccw.inward_normal[1] == pytest.approx(1.0)
    assert hit_cw.inward_normal[1] == pytest.approx(1.0)

    # Approximate spacing: 240" at ~72" -> 3 bays -> 4 posts at 80" OC
    positions, actual_sp, angle = compute_edge_column_positions(
        hit_ccw.start,
        hit_ccw.end,
        hit_ccw.inward_normal,
        mode="spacing",
        spacing=72.0,
        include_ends=True,
        edge_offset=6.0,
    )
    assert len(positions) == 4
    assert actual_sp == pytest.approx(80.0)
    assert angle == pytest.approx(0.0)
    assert [round(p[0], 3) for p in positions] == [0.0, 80.0, 160.0, 240.0]
    assert all(p[1] == pytest.approx(6.0) for p in positions)

    # Count mode without end posts & with end inset
    existing_ids: list[str] = []
    cols = generate_columns_along_edge(
        (0.0, 0.0),
        (240.0, 0.0),
        (0.0, 1.0),
        mode="count",
        count=3,
        include_ends=False,
        end_inset=20.0,
        shape="round",
        width=8.0,
        material="painted_wood",
        existing_ids=existing_ids,
    )
    assert len(cols) == 3
    assert len({c.identifier for c in cols}) == 3
    assert [round(c.x, 3) for c in cols] == [70.0, 120.0, 170.0]
    # Moving/editing one generated post does not affect its siblings
    cols[0].x += 12.0
    cols[0].width = 10.0
    assert cols[1].x == pytest.approx(120.0)
    assert cols[1].width == pytest.approx(8.0)


def test_door_centered_symmetry_constraints_straight_curved_and_floating() -> None:
    canvas = _FakeCanvas()
    wall = Wall(start=(0.0, 0.0), end=(240.0, 0.0), width=4.5, height=96.0, identifier="w1")
    canvas.wall_sets.append([wall])
    door = Door("single", 36.0, 80.0, "left", "inswing", identifier="d1")
    canvas.doors.append((wall, door, 0.5))  # center at (120, 0)

    col_a = Column(x=80.0, y=10.0, identifier="col_a")
    col_b = Column(x=150.0, y=14.0, identifier="col_b")
    canvas.columns.extend([col_a, col_b])

    c = create_door_centered_constraint(canvas, "d1", col_a, col_b)
    assert c.along_offset == pytest.approx(35.0)
    assert c.perp_offset == pytest.approx(12.0)
    assert col_a.x == pytest.approx(85.0)
    assert col_b.x == pytest.approx(155.0)
    assert col_a.y == pytest.approx(12.0)
    assert col_b.y == pytest.approx(12.0)

    # 1. Moving the door shifts both posts symmetrically
    canvas.doors[0] = (wall, door, 0.25)  # center at (60, 0)
    solve_column_constraints(canvas, moved_ids={"d1"})
    assert col_a.x == pytest.approx(25.0)
    assert col_b.x == pytest.approx(95.0)

    # 2. Moving the host wall shifts both posts
    wall.start = (0.0, 40.0)
    wall.end = (240.0, 40.0)
    solve_column_constraints(canvas, moved_ids={"w1"})
    assert col_a.y == pytest.approx(52.0)
    assert col_b.y == pytest.approx(52.0)

    # 3. Moving post A mirrors post B automatically
    col_a.x = 15.0
    col_a.y = 60.0
    solve_column_constraints(canvas, moved_ids={"col_a"})
    assert col_b.x == pytest.approx(105.0)
    assert col_b.y == pytest.approx(60.0)

    # 4. Moving post B mirrors post A automatically
    col_b.x = 90.0
    col_b.y = 55.0
    solve_column_constraints(canvas, moved_ids={"col_b"})
    assert col_a.x == pytest.approx(30.0)
    assert col_a.y == pytest.approx(55.0)

    # 5. Locked post is never mutated
    col_b.locked = True
    canvas.doors[0] = (wall, door, 0.5)
    solve_column_constraints(canvas, moved_ids={"d1"})
    assert col_a.x == pytest.approx(90.0)
    assert col_b.x == pytest.approx(90.0)  # locked post stayed put
    col_b.locked = False

    # 6. Curved wall anchor uses arc tangent
    arc_wall = Wall(
        start=(100.0, 0.0),
        end=(0.0, 100.0),
        width=4.5,
        height=96.0,
        is_curved=True,
        arc_center=(0.0, 0.0),
        arc_radius=100.0,
        identifier="w_arc",
    )
    arc_door = Door("single", 36.0, 80.0, "left", "inswing", identifier="d_arc")
    canvas.wall_sets.append([arc_wall])
    canvas.doors.append((arc_wall, arc_door, 0.5))
    c_a2 = Column(x=50.0, y=50.0, identifier="c_a2")
    c_b2 = Column(x=52.0, y=52.0, identifier="c_b2")
    canvas.columns.extend([c_a2, c_b2])
    create_door_centered_constraint(canvas, "d_arc", c_a2, c_b2)
    door_mid = (100.0 * math.cos(math.pi / 4.0), 100.0 * math.sin(math.pi / 4.0))
    # Tangent at 45 deg on quarter arc (100, 0) -> (0, 100) is (-1/sqrt(2), 1/sqrt(2))
    tangent = (-math.sin(math.pi / 4.0), math.cos(math.pi / 4.0))
    cols_mid = (0.5 * (c_a2.x + c_b2.x), 0.5 * (c_a2.y + c_b2.y))
    # Midpoint of columns has zero offset along tangent relative to door center
    assert (
        (cols_mid[0] - door_mid[0]) * tangent[0] + (cols_mid[1] - door_mid[1]) * tangent[1]
    ) == pytest.approx(0.0, abs=1e-4)
    # Vector between columns is parallel to arc tangent
    ab_vec = (c_b2.x - c_a2.x, c_b2.y - c_a2.y)
    assert ab_vec[0] * (-tangent[1]) + ab_vec[1] * tangent[0] == pytest.approx(0.0, abs=1e-4)

    # 7. Floating door + prune_column_constraints
    f_door = Door("single", 36.0, 80.0, "left", "inswing", identifier="d_float")
    f_door.floating_pos = (200.0, 200.0)
    canvas.doors.append((None, f_door, 0.5))
    c_f1 = Column(x=170.0, y=200.0, identifier="cf1")
    c_f2 = Column(x=230.0, y=200.0, identifier="cf2")
    canvas.columns.extend([c_f1, c_f2])
    create_door_centered_constraint(canvas, "d_float", c_f1, c_f2)
    f_door.floating_pos = (250.0, 220.0)
    solve_column_constraints(canvas, moved_ids={"d_float"})
    assert c_f1.x == pytest.approx(220.0)
    assert c_f2.x == pytest.approx(280.0)
    assert c_f1.y == pytest.approx(220.0)

    canvas.columns.remove(c_f1)
    pruned = prune_column_constraints(canvas)
    assert pruned == 1
    assert not get_constraints_for_column(canvas, "cf2")


def test_xml_round_trip_undo_reset_and_multi_move(tmp_path: Path) -> None:
    canvas = _FakeCanvas()
    wall = Wall(start=(0.0, 0.0), end=(240.0, 0.0), width=4.5, height=96.0, identifier="w1")
    canvas.wall_sets.append([wall])
    door = Door("single", 36.0, 80.0, "left", "inswing", identifier="d1")
    canvas.doors.append((wall, door, 0.5))
    c1 = Column(
        x=84.0,
        y=12.0,
        shape="rectangular",
        width=8.0,
        depth=5.5,
        height=108.0,
        base_elevation=4.0,
        rotation=15.0,
        material="steel",
        color=(0.2, 0.3, 0.4),
        has_base_trim=True,
        has_capital=True,
        identifier="col_1",
        layer_id="layer_0",
        custom_name="Porch Left",
    )
    c2 = Column(
        x=156.0,
        y=12.0,
        shape="round",
        width=10.0,
        material="painted_wood",
        identifier="col_2",
        layer_id="layer_0",
    )
    canvas.columns.extend([c1, c2])
    create_door_centered_constraint(canvas, "d1", c1, c2, align_rotation=False)
    canvas.save_state()

    xml_path = tmp_path / "columns_project.xml"
    save_project(canvas, 1024, 768, str(xml_path))

    loaded = _FakeCanvas()
    open_project(loaded, str(xml_path))
    assert len(loaded.columns) == 2
    assert len(loaded.column_constraints) == 1
    lc1 = next(c for c in loaded.columns if c.identifier == "col_1")
    assert lc1.shape == "rectangular"
    assert lc1.width == pytest.approx(8.0)
    assert lc1.depth == pytest.approx(5.5)
    assert lc1.height == pytest.approx(108.0)
    assert lc1.base_elevation == pytest.approx(4.0)
    assert lc1.rotation == pytest.approx(15.0)
    assert lc1.material == "steel"
    assert lc1.color == pytest.approx((0.2, 0.3, 0.4), abs=0.01)
    assert lc1.has_base_trim is True
    assert lc1.has_capital is True
    assert lc1.custom_name == "Porch Left"

    # Undo / Redo + multi_move
    snap = capture_multi_drag_snapshot(loaded, [{"type": "column", "object": lc1}])
    apply_multi_drag_delta(loaded, snap, -10.0, 5.0)
    lc2 = next(c for c in loaded.columns if c.identifier == "col_2")
    assert lc1.x == pytest.approx(74.0)
    assert lc2.x == pytest.approx(166.0)
    assert lc2.y == pytest.approx(17.0)

    loaded.save_state()
    loaded.restore_state(canvas.undo_stack[-1])
    assert len(loaded.columns) == 2

    # Backwards compatibility with legacy XML lacking <Columns>
    legacy_xml = tmp_path / "legacy.xml"
    legacy_xml.write_text(
        '<Project><Levels><Level id="lvl_1" name="Level 1" elevation="0.0" height="96.0"/></Levels>'
        '<Layers><Layer id="layer_0" name="Layer 0" level_id="lvl_1"/></Layers></Project>',
        encoding="utf-8",
    )
    open_project(loaded, str(legacy_xml))
    assert loaded.columns == []
    assert loaded.column_constraints == []

    # reset_canvas_content clears columns and constraints
    loaded.columns.append(Column())
    loaded.column_constraints.append(ColumnConstraint())
    reset_canvas_content(loaded)
    assert loaded.columns == []
    assert loaded.column_constraints == []


def test_scene_ir_native_3d_pick_glb_and_editor(tmp_path: Path) -> None:
    canvas = _FakeCanvas()
    wall = Wall(start=(0.0, 0.0), end=(240.0, 0.0), width=4.5, height=96.0, identifier="w1")
    canvas.wall_sets.append([wall])
    door = Door("single", 36.0, 80.0, "left", "inswing", identifier="d1")
    canvas.doors.append((wall, door, 0.5))
    c1 = Column(
        x=80.0,
        y=36.0,
        shape="square",
        width=8.0,
        height=96.0,
        has_base_trim=True,
        has_capital=True,
        identifier="col_left",
        layer_id="layer_0",
    )
    c2 = Column(
        x=160.0,
        y=36.0,
        shape="round",
        width=8.0,
        height=96.0,
        material="steel",
        identifier="col_right",
        layer_id="layer_0",
    )
    canvas.columns.extend([c1, c2])
    create_door_centered_constraint(canvas, "d1", c1, c2)

    ir = build_scene_ir_from_canvas(canvas)
    assert len(ir.columns) == 2
    assert ir.columns[0].shape == "square"
    assert ir.columns[1].shape == "round"

    xml_path = tmp_path / "scene_cols.xml"
    save_project(canvas, 800, 600, str(xml_path))
    ir_from_xml = build_scene_ir_from_xml(str(xml_path))
    assert len(ir_from_xml.columns) == 2

    # Diff removes deleted column cleanly
    c1_removed = Column(x=c1.x, y=c1.y, identifier="col_left", layer_id="layer_0")
    canvas2 = _FakeCanvas()
    canvas2.wall_sets.append([wall])
    canvas2.columns.append(c1_removed)
    ir2 = build_scene_ir_from_canvas(canvas2)
    delta = diff_scene_ir(ir, ir2)
    assert "col_right" in delta.removed_ids

    if not native_3d.is_native_3d_available():
        pytest.skip("Native Rust 3D extension not available")

    session = native_3d.create_native_session()
    summary = json.loads(session.load_scene(ir.to_json()))
    assert summary["column_count"] == 2
    stats = json.loads(session.mesh_stats_json())
    assert stats["part_count"] > 0

    col_world = canvas_in_to_world_m((c1.x, c1.y, 48.0), ir.plan_center_in)
    hit = native_3d.parse_pick_hit(
        session.pick_ray(
            (col_world[0], col_world[1] - 1.5, col_world[2]),
            (0.0, 1.0, 0.0),
        )
    )
    assert hit is not None
    assert hit.entity_id == "col_left"
    assert hit.entity_kind == "column"

    glb_path = tmp_path / "columns.glb"
    session.export_glb(str(glb_path))
    assert glb_path.exists() and glb_path.stat().st_size > 12

    # 3D Editor: pick, drag constrained column, paint, and cancel (downward camera ray)
    editor = Editor3DController()
    editor.set_tool("select")
    ray_dir_down = (0.0, 0.894427, -0.447214)
    ray_origin_init = (col_world[0], col_world[1] - 2.0, col_world[2] + 1.0)
    drag_res = editor.begin_drag(
        canvas,
        hit,
        ray_origin_init,
        ray_dir_down,
        ir.plan_center_in,
    )
    assert drag_res.handled is True
    upd = editor.update_drag(
        canvas,
        (ray_origin_init[0] - 12.0 * INCH_TO_M, ray_origin_init[1], ray_origin_init[2]),
        ray_dir_down,
        ir.plan_center_in,
    )
    assert upd.mutated is True
    assert upd.needs_mesh_sync is True
    assert c1.x == pytest.approx(68.0, abs=0.5)
    assert c2.x == pytest.approx(172.0, abs=0.5)
    cancel_res = editor.cancel_drag(canvas)
    assert cancel_res.handled is True
    assert c1.x == pytest.approx(80.0, abs=1e-4)
    assert c2.x == pytest.approx(160.0, abs=1e-4)

    editor.set_tool("paint")
    editor.brush.fixture_color = "#112233"
    paint_res = editor.handle_click(canvas, hit)
    assert paint_res.mutated is True
    assert c1.color is not None


def test_clamp_column_onto_slab_keeps_full_post_footprint_inside() -> None:
    porch = Room(points=[(0.0, 0.0), (240.0, 0.0), (240.0, 120.0), (0.0, 120.0)])

    # Post placed right on corner (0, 0) would hang halfway off X and Y without clamping
    corner_post = Column(x=0.0, y=0.0, shape="square", width=6.0, depth=6.0)
    assert clamp_column_onto_slab(corner_post, [porch]) is True
    assert corner_post.x == pytest.approx(3.0)
    assert corner_post.y == pytest.approx(3.0)
    for cx, cy in corner_post.world_corners():
        assert -1e-4 <= cx <= 240.0 + 1e-4
        assert -1e-4 <= cy <= 120.0 + 1e-4

    # Round post overhanging slightly outside bottom edge
    round_post = Column(x=120.0, y=121.0, shape="round", width=8.0)
    assert clamp_column_onto_slab(round_post, [porch]) is True
    assert round_post.x == pytest.approx(120.0)
    assert round_post.y == pytest.approx(116.0)

    # Rotated rectangular post seated at corner
    rect_post = Column(x=240.0, y=120.0, shape="rectangular", width=10.0, depth=4.0, rotation=45.0)
    assert clamp_column_onto_slab(rect_post, [porch]) is True
    for cx, cy in rect_post.world_corners():
        assert -1e-4 <= cx <= 240.0 + 1e-4
        assert -1e-4 <= cy <= 120.0 + 1e-4

    # Standalone yard post far outside any slab stays untouched
    yard_post = Column(x=-48.0, y=-48.0, shape="square", width=6.0)
    assert clamp_column_onto_slab(yard_post, [porch]) is False
    assert (yard_post.x, yard_post.y) == pytest.approx((-48.0, -48.0))


def test_columns_fit_flush_to_shed_and_gable_roofs_without_gaps(tmp_path: Path) -> None:
    canvas = _FakeCanvas()
    # Open porch slab (240" x 120") with shed roof sloping down toward y=120
    porch = Room(
        points=[(0.0, 0.0), (240.0, 0.0), (240.0, 120.0), (0.0, 120.0)],
        height=96.0,
        layer_id="layer_0",
        identifier="porch_room",
    )
    porch.ceiling_type = "none"
    canvas.rooms.append(porch)
    shed_geom = compute_shed_roof_geometry(
        porch.points,
        eave_edge_index=2,  # y=120 bottom edge is low eave
        pitch_rise=4.0,
        pitch_run=12.0,
        overhang=12.0,
        zero_overhang_edges={0},
    )
    shed_roof = Roof(
        identifier="roof_shed",
        layer_id="layer_0",
        roof_type="shed",
        pitch_rise=4.0,
        pitch_run=12.0,
        overhang=12.0,
        eave_height=96.0,
        eave_lines=list(shed_geom.eave_lines),
        rake_lines=list(shed_geom.rake_lines),
        tie_in_lines=list(shed_geom.tie_in_lines),
        outline_points=list(shed_geom.outline_points),
    )
    canvas.roofs.append(shed_roof)

    # Low eave post at y=117 (inside porch edge y=120, eave overhang line is at y=132 ->
    # roof plane at y=117 is HIGHER than eave_height=96 by (132 - 117) * (4/12) = 5.0",
    # so without fit_to_roof there used to be a 5"+ gap!)
    low_post = Column(
        x=60.0,
        y=117.0,
        width=6.0,
        depth=6.0,
        height=96.0,
        identifier="post_low",
        layer_id="layer_0",
    )
    # Mid-span post at y=60 -> roof is 24" above eave -> post must extend cleanly to meet it
    mid_post = Column(
        x=180.0,
        y=60.0,
        width=6.0,
        depth=6.0,
        height=96.0,
        identifier="post_mid",
        layer_id="layer_0",
    )
    # Manual post with fit_to_roof=False keeps exact height
    manual_post = Column(
        x=120.0,
        y=117.0,
        width=6.0,
        depth=6.0,
        height=90.0,
        fit_to_roof=False,
        identifier="post_manual",
        layer_id="layer_0",
    )
    canvas.columns.extend([low_post, mid_post, manual_post])

    ir = build_scene_ir_from_canvas(canvas)
    by_id = {c.id: c for c in ir.columns}
    # At y=117 (upslope edge y=114 is highest on post: (132-114)*(4/12) + 96 = 102.0")
    assert by_id["post_low"].height_m / INCH_TO_M == pytest.approx(102.5, abs=0.2)
    # At y=60 (upslope edge y=57: (132-57)*(4/12) + 96 = 121.0")
    assert by_id["post_mid"].height_m / INCH_TO_M == pytest.approx(121.5, abs=0.2)
    # fit_to_roof=False keeps user's 90.0"
    assert by_id["post_manual"].height_m / INCH_TO_M == pytest.approx(90.0, abs=1e-4)

    # Beam over a post under the roof stops the post cleanly at beam bottom
    beam = Beam(
        start=(30.0, 117.0),
        end=(90.0, 117.0),
        width=6.0,
        depth=10.0,
        elevation=92.0,
        layer_id="layer_0",
    )
    canvas.beams.append(beam)
    ir_beam = build_scene_ir_from_canvas(canvas)
    by_id_beam = {c.id: c for c in ir_beam.columns}
    assert by_id_beam["post_low"].height_m / INCH_TO_M == pytest.approx(92.25, abs=0.1)

    # Flat-ceiling interior room under a gable roof does NOT push interior columns into attic
    canvas.beams.clear()
    canvas.roofs.clear()
    canvas.columns.clear()
    porch.ceiling_type = "flat"
    gable_roof = Roof(
        identifier="roof_gable",
        layer_id="layer_0",
        roof_type="gable",
        pitch_rise=6.0,
        pitch_run=12.0,
        overhang=12.0,
        eave_height=96.0,
        eave_lines=[((-12.0, -12.0), (252.0, -12.0)), ((252.0, 132.0), (-12.0, 132.0))],
        ridge_lines=[((-12.0, 60.0), (252.0, 60.0))],
        outline_points=[(-12.0, -12.0), (252.0, -12.0), (252.0, 132.0), (-12.0, 132.0)],
    )
    canvas.roofs.append(gable_roof)
    interior_col = Column(
        x=120.0, y=60.0, width=6.0, height=96.0, identifier="col_int", layer_id="layer_0"
    )
    canvas.columns.append(interior_col)
    ir_flat = build_scene_ir_from_canvas(canvas)
    assert ir_flat.columns[0].height_m / INCH_TO_M == pytest.approx(96.0, abs=1e-4)

    # When ceiling is cathedral / none, gable ridge post extends to meet the gable peak!
    porch.ceiling_type = "none"
    ir_gable = build_scene_ir_from_canvas(canvas)
    assert ir_gable.columns[0].height_m / INCH_TO_M > 125.0

    # XML round-trip preserves fit_to_roof=False
    canvas.columns.append(manual_post)
    xml_path = tmp_path / "fit_to_roof.xml"
    save_project(canvas, 800, 600, str(xml_path))
    reloaded = _FakeCanvas()
    open_project(reloaded, str(xml_path))
    by_id_xml = {c.identifier: c for c in reloaded.columns}
    assert by_id_xml["col_int"].fit_to_roof is True
    assert by_id_xml["post_manual"].fit_to_roof is False
