"""Headless unit tests for Beams (geometry, snapping, persistence, 3D/SceneIR, and editor)."""

from __future__ import annotations

import json
import math
from pathlib import Path
from types import SimpleNamespace

import cairo
import pytest

from EstiSketch import config, native_3d
from EstiSketch.Canvas.canvas_groups import CanvasGroupMixin
from EstiSketch.Canvas.canvas_state import CanvasStateMixin
from EstiSketch.Canvas.multi_move import apply_multi_drag_delta, capture_multi_drag_snapshot
from EstiSketch.Canvas.project_reset import reset_canvas_content
from EstiSketch.Canvas.render_beams import draw_beams
from EstiSketch.components import Beam, Column, Layer, Level, ObjectGroup, Room, Wall
from EstiSketch.geometry.beams import (
    beam_effective_endpoints,
    beam_world_corners,
    format_beam_callout,
    point_in_beam,
    snap_beam_endpoint_to_supports,
)
from EstiSketch.project_io import open_project, save_project
from EstiSketch.scene_ir import (
    INCH_TO_M,
    build_scene_ir_from_canvas,
    build_scene_ir_from_xml,
    diff_scene_ir,
)
from EstiSketch.View3D.editor import Editor3DController, canvas_in_to_world_m


class _FakeCanvas(CanvasStateMixin, CanvasGroupMixin):
    """Minimal headless canvas stub exercising beam state, groups, XML, and 3D."""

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
        self.column_constraints: list[object] = []
        self.beams: list[Beam] = []
        self.polylines: list[object] = []
        self.polyline_sets: list[list[object]] = []
        self.doors: list[object] = []
        self.windows: list[object] = []
        self.texts: list[object] = []
        self.dimensions: list[object] = []
        self.circles: list[object] = []
        self.arcs: list[object] = []
        self.roofs: list[object] = []
        self.stairs: list[object] = []
        self.blueprints: list[object] = []
        self.dimension_chains: list[object] = []
        self.leader_callouts: list[object] = []
        self.groups: list[ObjectGroup] = []
        self.custom_assets: list[object] = []
        self.overrides_3d: dict[str, object] = {}
        self.north_angle = 0.0
        self.selected_items: list[dict[str, object]] = []
        self.clipboard: list[object] = []
        self.undo_stack: list[dict[str, object]] = []
        self.redo_stack: list[dict[str, object]] = []
        self.snap_type = "none"

    def queue_draw(self) -> None:
        pass

    def emit(self, *_args: object) -> None:
        pass

    def is_object_on_locked_layer(self, obj: object) -> bool:
        if getattr(obj, "locked", False):
            return True
        lid = getattr(obj, "layer_id", "")
        layer = next((ly for ly in self.layers if ly.id == lid), None)
        return bool(layer and layer.locked)

    def is_object_on_visible_layer(self, obj: object) -> bool:
        if getattr(obj, "visible", True) is False:
            return False
        lid = getattr(obj, "layer_id", "")
        layer = next((ly for ly in self.layers if ly.id == lid), None)
        return True if layer is None else bool(layer.visible)


def test_beam_geometry_cantilevers_and_callout() -> None:
    beam = Beam(
        start=(100.0, 50.0),
        end=(220.0, 50.0),
        width=6.0,
        depth=12.0,
        elevation=84.0,
        beam_type="cantilever",
        material="lvl",
        profile="rectangular",
        cantilever_start=12.0,
        cantilever_end=24.0,
    )
    assert beam.identifier.startswith("beam-")
    assert beam.span_length == pytest.approx(120.0)
    assert beam.total_length == pytest.approx(156.0)
    assert beam.top_elevation == pytest.approx(96.0)

    eff_start, eff_end = beam_effective_endpoints(beam)
    assert eff_start == pytest.approx((88.0, 50.0))
    assert eff_end == pytest.approx((244.0, 50.0))

    corners = beam_world_corners(beam)
    xs = [pt[0] for pt in corners]
    ys = [pt[1] for pt in corners]
    assert min(xs) == pytest.approx(88.0)
    assert max(xs) == pytest.approx(244.0)
    assert min(ys) == pytest.approx(47.0)
    assert max(ys) == pytest.approx(53.0)

    # Inside core span and inside overhang extensions, outside lateral width
    assert point_in_beam(beam, 160.0, 50.0)
    assert point_in_beam(beam, 90.0, 51.0)
    assert point_in_beam(beam, 240.0, 49.0)
    assert not point_in_beam(beam, 250.0, 50.0)
    assert not point_in_beam(beam, 160.0, 58.0)

    assert format_beam_callout(beam) == '6"×12" LVL (CANT)'

    steel_beam = Beam(
        start=(0.0, 0.0),
        end=(120.0, 0.0),
        width=6.0,
        depth=10.0,
        beam_type="load_bearing",
        material="steel",
        profile="i_beam",
    )
    assert format_beam_callout(steel_beam) == '6"×10" STEEL W-BEAM (LB)'


def test_support_snapping_priority_and_visibility() -> None:
    col = Column(x=100.0, y=50.0, width=6.0, shape="square", visible=True)
    hidden_col = Column(x=101.0, y=50.0, visible=False)
    wall = Wall(start=(105.0, 50.0), end=(240.0, 50.0), width=4.5, height=96.0, visible=True)

    # Column center wins over nearby wall endpoint within tolerance
    pt, kind = snap_beam_endpoint_to_supports(
        100.8, 50.4, [hidden_col, col], [wall], tolerance=10.0
    )
    assert kind == "Column"
    assert pt == pytest.approx((100.0, 50.0))

    # Square column edge midpoint & corner
    pt_ce, kind_ce = snap_beam_endpoint_to_supports(
        100.2, 46.8, [col], [], tolerance=10.0
    )
    assert kind_ce == "Column Edge"
    assert pt_ce == pytest.approx((100.0, 47.0))

    pt_cc, kind_cc = snap_beam_endpoint_to_supports(
        103.3, 53.2, [col], [], tolerance=10.0
    )
    assert kind_cc == "Column Corner"
    assert pt_cc == pytest.approx((103.0, 53.0))

    # Rotated rectangular column (width=8, depth=4 rotated 90 deg -> half-extents dx=2, dy=4)
    rect_col = Column(
        x=20.0, y=20.0, width=8.0, depth=4.0, shape="rectangular", rotation=90.0, visible=True
    )
    pt_re, kind_re = snap_beam_endpoint_to_supports(20.1, 24.1, [rect_col], [], tolerance=5.0)
    assert kind_re == "Column Edge"
    assert pt_re == pytest.approx((20.0, 24.0), abs=1e-4)
    pt_rc, kind_rc = snap_beam_endpoint_to_supports(17.9, 15.9, [rect_col], [], tolerance=5.0)
    assert kind_rc == "Column Corner"
    assert pt_rc == pytest.approx((18.0, 16.0), abs=1e-4)

    # Round column perimeter quadrant
    round_col = Column(x=60.0, y=20.0, width=8.0, shape="round", visible=True)
    pt_rnd, kind_rnd = snap_beam_endpoint_to_supports(
        64.1, 20.1, [round_col], [], tolerance=5.0
    )
    assert kind_rnd == "Column Edge"
    assert pt_rnd == pytest.approx((64.0, 20.0), abs=1e-4)

    # Wall endpoint beats interior wall line projection when no column nearby
    pt2, kind2 = snap_beam_endpoint_to_supports(239.2, 50.3, [col], [wall], tolerance=10.0)
    assert kind2 == "Wall End"
    assert pt2 == pytest.approx((240.0, 50.0))

    # Wall endpoint outer corner & mid-wall outer face
    pt_wc, kind_wc = snap_beam_endpoint_to_supports(240.2, 52.3, [], [wall], tolerance=10.0)
    assert kind_wc == "Wall Corner"
    assert pt_wc == pytest.approx((240.0, 52.25))

    # Wall centerline projection when near mid-wall centerline
    pt3, kind3 = snap_beam_endpoint_to_supports(170.0, 50.5, [col], [wall], tolerance=10.0)
    assert kind3 == "Wall"
    assert pt3 == pytest.approx((170.0, 50.0))

    # Wall outer face projection when near mid-wall face
    pt_wf, kind_wf = snap_beam_endpoint_to_supports(170.0, 52.4, [], [wall], tolerance=10.0)
    assert kind_wf == "Wall Face"
    assert pt_wf == pytest.approx((170.0, 52.25))

    # Mitered inside/outside L-corner for two 6" walls meeting at (0, 0)
    w_a = Wall(start=(-120.0, 0.0), end=(0.0, 0.0), width=6.0, height=96.0, visible=True)
    w_b = Wall(start=(0.0, 0.0), end=(0.0, 120.0), width=6.0, height=96.0, visible=True)
    pt_out, kind_out = snap_beam_endpoint_to_supports(3.1, -3.1, [], [w_a, w_b], tolerance=10.0)
    assert kind_out == "Wall Corner"
    assert pt_out == pytest.approx((3.0, -3.0), abs=1e-4)
    pt_in, kind_in = snap_beam_endpoint_to_supports(-3.1, 3.1, [], [w_a, w_b], tolerance=10.0)
    assert kind_in == "Wall Corner"
    assert pt_in == pytest.approx((-3.0, 3.0), abs=1e-4)


def test_draw_beams_no_line_leak_to_hover_cursor() -> None:
    """Finished beam callout text must not leak a Cairo current point into hover preview."""
    canvas = _FakeCanvas()
    beam = Beam(start=(40.0, 100.0), end=(240.0, 100.0), width=5.5, show_label=True)
    canvas.beams.append(beam)
    canvas.tool_mode = "add_beam"
    canvas.drawing_beam = False
    canvas.beam_preview_end = (350.0, 40.0)

    w, h = 420, 200
    surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, w, h)
    cr = cairo.Context(surface)
    draw_beams(canvas, cr, zoom_transform=1.0, pixels_per_inch=1.0, printing=False)
    assert not cr.has_current_point()

    surface.flush()
    data = surface.get_data()
    # Vertical column at x=290 sits cleanly between beam (ends at 240) and cursor (x=350+-6).
    assert all(data[(y * w + 290) * 4 + 3] == 0 for y in range(10, 190))


def test_xml_persistence_undo_groups_and_reset(tmp_path: Path) -> None:
    canvas = _FakeCanvas()
    b1 = Beam(
        start=(24.0, 48.0),
        end=(144.0, 48.0),
        width=5.5,
        depth=11.25,
        elevation=84.75,
        beam_type="load_bearing",
        material="glulam",
        profile="box",
        cantilever_start=6.0,
        cantilever_end=18.0,
        color=(0.4, 0.3, 0.2),
        show_label=False,
        identifier="beam_1",
        layer_id="layer_0",
        custom_name="Ridge Girder",
        comment="Main span",
    )
    canvas.beams.append(b1)
    canvas.save_state()

    xml_path = tmp_path / "beams_test.xml"
    save_project(canvas, 800, 600, str(xml_path))

    loaded = _FakeCanvas()
    open_project(loaded, str(xml_path))
    assert len(loaded.beams) == 1
    lb = loaded.beams[0]
    assert lb.identifier == "beam_1"
    assert lb.start == pytest.approx((24.0, 48.0))
    assert lb.end == pytest.approx((144.0, 48.0))
    assert lb.width == pytest.approx(5.5)
    assert lb.depth == pytest.approx(11.25)
    assert lb.elevation == pytest.approx(84.75)
    assert lb.beam_type == "load_bearing"
    assert lb.material == "glulam"
    assert lb.profile == "box"
    assert lb.cantilever_start == pytest.approx(6.0)
    assert lb.cantilever_end == pytest.approx(18.0)
    assert lb.color == pytest.approx((0.4, 0.3, 0.2), abs=0.02)
    assert lb.show_label is False
    assert lb.custom_name == "Ridge Girder"
    assert lb.comment == "Main span"

    # Multi-move and undo/redo
    snap = capture_multi_drag_snapshot(loaded, [{"type": "beam", "object": lb}])
    apply_multi_drag_delta(loaded, snap, 12.0, -8.0)
    assert lb.start == pytest.approx((36.0, 40.0))
    assert lb.end == pytest.approx((156.0, 40.0))

    # Group transform (rotate 90 degrees about midpoint + bounds check)
    loaded.rotate_object("beam", lb, 90.0, 96.0, 40.0)
    assert lb.start == pytest.approx((96.0, -20.0), abs=1e-4)
    assert lb.end == pytest.approx((96.0, 100.0), abs=1e-4)
    bounds = loaded.get_object_bounds("beam", lb)
    assert bounds is not None
    assert bounds[1] == pytest.approx(-26.0, abs=1e-4)
    assert bounds[3] == pytest.approx(118.0, abs=1e-4)

    # Backwards compatibility with XML without <Beams>
    legacy_xml = tmp_path / "legacy.xml"
    legacy_xml.write_text(
        '<Project><Levels><Level id="lvl_1" name="Level 1" elevation="0.0" height="96.0"/>'
        '</Levels><Layers><Layer id="layer_0" name="Layer 0" level_id="lvl_1"/></Layers>'
        "</Project>",
        encoding="utf-8",
    )
    open_project(loaded, str(legacy_xml))
    assert loaded.beams == []

    # reset_canvas_content clears beams
    loaded.beams.append(Beam())
    reset_canvas_content(loaded)
    assert loaded.beams == []


def test_scene_ir_native_3d_pick_glb_and_editor(tmp_path: Path) -> None:
    canvas = _FakeCanvas()
    beam_wood = Beam(
        start=(0.0, 0.0),
        end=(120.0, 0.0),
        width=5.5,
        depth=11.25,
        elevation=84.75,
        beam_type="cantilever",
        material="lvl",
        profile="rectangular",
        cantilever_end=24.0,
        identifier="beam_wood",
        layer_id="layer_0",
    )
    beam_steel = Beam(
        start=(0.0, 72.0),
        end=(120.0, 72.0),
        width=6.0,
        depth=12.0,
        elevation=84.0,
        beam_type="load_bearing",
        material="steel",
        profile="i_beam",
        identifier="beam_steel",
        layer_id="layer_0",
    )
    canvas.beams.extend([beam_wood, beam_steel])

    ir = build_scene_ir_from_canvas(canvas)
    assert len(ir.beams) == 2
    assert ir.beams[0].profile == "rectangular"
    assert ir.beams[0].cantilever_end_m == pytest.approx(24.0 * INCH_TO_M)
    assert ir.beams[1].profile == "i_beam"

    xml_path = tmp_path / "scene_beams.xml"
    save_project(canvas, 800, 600, str(xml_path))
    ir_from_xml = build_scene_ir_from_xml(str(xml_path))
    assert len(ir_from_xml.beams) == 2

    # diff_scene_ir detects deletion cleanly
    canvas2 = _FakeCanvas()
    canvas2.beams.append(beam_wood)
    ir2 = build_scene_ir_from_canvas(canvas2)
    delta = diff_scene_ir(ir, ir2)
    assert "beam_steel" in delta.removed_ids

    if not native_3d.is_native_3d_available():
        pytest.skip("Native Rust 3D extension not available")

    session = native_3d.create_native_session()
    summary = json.loads(session.load_scene(ir.to_json()))
    assert summary["beam_count"] == 2
    stats = json.loads(session.mesh_stats_json())
    assert stats["part_count"] >= 2

    # Ray pick upward into underside of beam_wood
    wood_world = canvas_in_to_world_m((60.0, 0.0, 84.75), ir.plan_center_in)
    hit = native_3d.parse_pick_hit(
        session.pick_ray(
            (wood_world[0], wood_world[1], wood_world[2] - 1.0),
            (0.0, 0.0, 1.0),
        )
    )
    assert hit is not None
    assert hit.entity_id == "beam_wood"
    assert hit.entity_kind == "beam"

    # GLB export contains generated beam meshes
    glb_path = tmp_path / "beams.glb"
    session.export_glb(str(glb_path))
    assert glb_path.exists() and glb_path.stat().st_size > 12

    # 3D Editor: horizontal beam drag (downward camera ray), Alt+drag elevation, cancel & paint
    editor = Editor3DController()
    editor.set_tool("select")
    ray_dir_down = (0.0, 0.894427, -0.447214)
    ray_origin_init = (wood_world[0], wood_world[1] - 2.0, wood_world[2] + 1.0)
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
        (ray_origin_init[0] + 12.0 * INCH_TO_M, ray_origin_init[1], ray_origin_init[2]),
        ray_dir_down,
        ir.plan_center_in,
    )
    assert upd.mutated is True
    assert beam_wood.start[0] == pytest.approx(12.0, abs=0.5)
    assert beam_wood.end[0] == pytest.approx(132.0, abs=0.5)
    editor.cancel_drag(canvas)
    assert beam_wood.start[0] == pytest.approx(0.0, abs=1e-4)

    # Alt+drag elevation change
    elev_start = editor.begin_drag(
        canvas,
        hit,
        ray_origin_init,
        ray_dir_down,
        ir.plan_center_in,
        alt=True,
    )
    assert elev_start.handled is True
    # Move ray origin down by 6 inches along vertical plane -> lower beam elevation
    upd_z = editor.update_drag(
        canvas,
        (ray_origin_init[0], ray_origin_init[1], ray_origin_init[2] - 6.0 * INCH_TO_M),
        ray_dir_down,
        ir.plan_center_in,
    )
    assert upd_z.mutated is True
    assert beam_wood.elevation == pytest.approx(79.0, abs=1.5)
    editor.end_drag(canvas)
    assert not math.isnan(beam_wood.elevation)

    # Paint & eyedropper (Alt+click in paint mode) on beam
    editor.set_tool("paint")
    editor.brush.fixture_color = "#224466"
    paint_res = editor.handle_click(canvas, hit)
    assert paint_res.mutated is True
    assert beam_wood.color is not None
    editor.brush.fixture_color = "#000000"
    sample_res = editor.handle_click(canvas, hit, alt=True)
    assert sample_res.brush_sampled is True
    assert editor.brush.fixture_color == "#224466"
