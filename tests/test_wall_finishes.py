import json
import os
from pathlib import Path
import struct
import sys
import tempfile
from types import SimpleNamespace

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
gi = pytest.importorskip("gi")
gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
import cairo  # noqa: E402
from gi.repository import Gdk  # noqa: E402

from EstiSketch import config, native_3d  # noqa: E402
from EstiSketch.Canvas import canvas_area  # noqa: E402
from EstiSketch.Canvas.wall_room_renderer import draw_walls  # noqa: E402
from EstiSketch.Dialogs.properties_dock import WallPropertiesWidget  # noqa: E402
from EstiSketch.components import Wall  # noqa: E402
from EstiSketch.geometry.wall_joins import (  # noqa: E402
    WallJoinSegment,
    compute_baseboard_polylines,
)
from EstiSketch.roof_components import Roof, RoofEdge  # noqa: E402
from EstiSketch.project_io import save_project, open_project  # noqa: E402
from EstiSketch.scene_ir.builder import build_scene_ir, diff_scene_ir  # noqa: E402
from EstiSketch.scene_ir.parsed import parse_estisketch_canvas  # noqa: E402


def _make_canvas():
    cfg = SimpleNamespace(**config.DEFAULT_SETTINGS)
    return canvas_area.create_canvas_area(cfg)


def test_wall_per_side_defaults():
    w = Wall((0, 0), (120, 0), width=5.5, height=96.0)
    assert w.left_finish == "Drywall"
    assert w.right_finish == "Drywall"
    assert w.left_color is None
    assert w.right_color is None
    assert w.left_baseboard is False
    assert w.right_baseboard is False


def test_wall_per_side_xml_roundtrip_and_legacy():
    c = _make_canvas()
    w = Wall((0, 0), (120, 0), width=5.5, height=96.0, identifier="w-side-1", layer_id=c.active_layer_id)
    w.left_finish = "Vinyl Siding"
    w.right_finish = "Tile"
    w.left_color = (0.2, 0.4, 0.8)
    w.right_color = None
    w.left_baseboard = False
    w.right_baseboard = True
    c.wall_sets = [[w]]

    with tempfile.NamedTemporaryFile(suffix=".xml", delete=False) as tf:
        path = tf.name
    try:
        save_project(c, 800, 600, path)
        c2 = _make_canvas()
        open_project(c2, path)
        loaded = c2.wall_sets[0][0]
        assert loaded.left_finish == "Vinyl Siding"
        assert loaded.right_finish == "Tile"
        assert loaded.left_color is not None
        assert loaded.left_color[0] == pytest.approx(0.2, abs=0.01)
        assert loaded.left_color[1] == pytest.approx(0.4, abs=0.01)
        assert loaded.left_color[2] == pytest.approx(0.8, abs=0.01)
        assert loaded.right_color is None
        assert loaded.left_baseboard is False
        assert loaded.right_baseboard is True
    finally:
        if os.path.exists(path):
            os.remove(path)

    with tempfile.NamedTemporaryFile("w", suffix=".xml", delete=False) as tf:
        tf.write(
            '<Project window_width="800" window_height="600"><Levels/><Layers/>'
            '<WallSets><WallSet><Wall identifier="w-old">'
            '<Start x="0" y="0"/><End x="120" y="0"/><Width>5.5</Width><Height>96</Height>'
            '</Wall></WallSet></WallSets></Project>'
        )
        legacy_path = tf.name
    try:
        c3 = _make_canvas()
        open_project(c3, legacy_path)
        old_w = c3.wall_sets[0][0]
        assert old_w.left_finish == "Drywall"
        assert old_w.right_finish == "Drywall"
        assert old_w.left_color is None
        assert old_w.right_color is None
        assert old_w.left_baseboard is False
        assert old_w.right_baseboard is False
    finally:
        if os.path.exists(legacy_path):
            os.remove(legacy_path)


def test_wall_properties_widget_per_side_controls():
    w_ui = WallPropertiesWidget()
    w_ui.canvas = SimpleNamespace(
        queue_draw=lambda: None,
        recalculate_roofs_for_wall=lambda wid: None,
        save_state=lambda: None,
    )
    wall = Wall((0, 0), (120, 0), width=5.5, height=96.0, identifier="w-ui")
    w_ui.set_wall(wall)

    w_ui.left_finish_combo.set_active(3)  # "Tile"
    w_ui.right_finish_combo.set_active(6)  # "Vinyl Siding"
    assert wall.left_finish == "Tile"
    assert wall.right_finish == "Vinyl Siding"

    rgba = Gdk.RGBA()
    rgba.red, rgba.green, rgba.blue, rgba.alpha = 0.8, 0.2, 0.1, 1.0
    w_ui.left_color_btn.set_rgba(rgba)
    w_ui.on_left_color_changed(w_ui.left_color_btn)
    assert wall.left_color == pytest.approx((0.8, 0.2, 0.1))

    w_ui.left_baseboard_check.set_active(True)
    assert wall.left_baseboard
    assert not wall.right_baseboard

    w_ui.on_swap_wall_sides(None)
    assert wall.left_finish == "Vinyl Siding"
    assert wall.right_finish == "Tile"
    assert wall.left_color is None
    assert wall.right_color == pytest.approx((0.8, 0.2, 0.1))
    assert not wall.left_baseboard
    assert wall.right_baseboard

    w_ui.on_clear_right_color(None)
    assert wall.right_color is None


def test_draw_walls_renders_per_side_accents():
    def _render(wall):
        c = _make_canvas()
        c.wall_sets = [[wall]]
        c.walls = []
        c.current_wall = None
        surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, 200, 100)
        cr = cairo.Context(surf)
        cr.set_source_rgb(1, 1, 1)
        cr.paint()
        draw_walls(c, cr)
        surf.flush()
        return bytes(surf.get_data())

    plain = Wall((20.0, 50.0), (180.0, 50.0), width=8.0, height=96.0, identifier="w-plain")
    styled = Wall((20.0, 50.0), (180.0, 50.0), width=8.0, height=96.0, identifier="w-styled")
    styled.left_color = (0.9, 0.2, 0.2)
    styled.right_baseboard = True

    assert _render(plain) != _render(styled)


def test_gable_infill_and_rim_band_inherit_wall_colors(tmp_path: Path) -> None:
    """Gable end triangles and rim bands inherit host wall finishes and colours."""
    c = _make_canvas()
    lid = c.active_layer_id
    sky_blue = (0.45, 0.65, 0.88)
    crimson = (0.78, 0.18, 0.22)

    pts = [(0.0, 0.0), (240.0, 0.0), (240.0, 180.0), (0.0, 180.0)]
    walls = []
    for idx in range(4):
        w = Wall(
            pts[idx],
            pts[(idx + 1) % 4],
            width=6.0,
            height=96.0,
            exterior_wall=True,
            identifier=f"w-gable-{idx}",
            layer_id=lid,
        )
        w.left_finish = "Drywall"
        w.right_finish = "Hardie Lap Siding"
        w.exterior_finish = "Hardie Lap Siding"
        w.right_color = sky_blue
        walls.append(w)
    c.wall_sets = [walls]

    edges = [
        RoofEdge(wall_identifier=walls[0].identifier, edge_type="eave", pitch_rise=6.0),
        RoofEdge(wall_identifier=walls[1].identifier, edge_type="gable", pitch_rise=6.0),
        RoofEdge(wall_identifier=walls[2].identifier, edge_type="eave", pitch_rise=6.0),
        RoofEdge(wall_identifier=walls[3].identifier, edge_type="gable", pitch_rise=6.0),
    ]
    c.roofs = [
        Roof(
            identifier="roof-gable-1",
            edges=edges,
            roof_type="gable",
            ridge_lines=[((0.0, 90.0), (240.0, 90.0))],
            pitch_rise=6.0,
            overhang=12.0,
            layer_id=lid,
        )
    ]

    ir1 = build_scene_ir(parse_estisketch_canvas(c))
    assert len(ir1.roofs) == 1
    assert len(ir1.roofs[0].gable_infills) == 2
    for infill in ir1.roofs[0].gable_infills:
        assert infill.finish == "Hardie Lap Siding"
        assert infill.color == pytest.approx(sky_blue)
        assert infill.right_color == pytest.approx(sky_blue)

    if native_3d.is_native_3d_available():
        glb_path = tmp_path / "gable.glb"
        session = native_3d.create_native_session()
        session.load_scene(ir1.to_json())
        session.export_glb(str(glb_path))
        data = glb_path.read_bytes()
        json_len = struct.unpack_from("<I", data, 12)[0]
        doc = json.loads(data[20:20 + json_len])
        gable_nodes = [
            n for n in doc["nodes"]
            if n.get("extras", {}).get("sub_part") == "GableInfill"
        ]
        assert gable_nodes
        gable_mat_indices = {
            prim["material"]
            for node in gable_nodes
            for prim in doc["meshes"][node["mesh"]]["primitives"]
        }
        gable_srgb = [
            tuple(doc["materials"][i]["extras"]["estisketch_base_color_srgb"][:3])
            for i in gable_mat_indices
        ]
        assert any(
            all(abs(a - b) < 1e-4 for a, b in zip(col, sky_blue))
            for col in gable_srgb
        ), f"Expected sky_blue in {gable_srgb}"

    # Repainting one gable wall updates the SceneIR delta and gable infill color
    walls[1].right_color = crimson
    ir2 = build_scene_ir(parse_estisketch_canvas(c))
    delta = diff_scene_ir(ir1, ir2)
    assert len(delta.roofs) == 1
    colors = {infill.color for infill in delta.roofs[0].gable_infills}
    assert any(
        col is not None and all(abs(a - b) < 1e-4 for a, b in zip(col, crimson))
        for col in colors
    )


def test_baseboard_polylines_l_corner_single_side_rectangle_t_and_levels():
    """Baseboards miter at outside/inside corners, split at T-junctions, and stay level-scoped."""
    # 1. 90-degree L-corner with baseboards on both sides
    w1 = WallJoinSegment(
        wall_id=1, start=(0.0, 100.0), end=(0.0, 0.0), width=6.0, level_id="lvl_1",
        left_baseboard=True, right_baseboard=True,
    )
    w2 = WallJoinSegment(
        wall_id=2, start=(0.0, 0.0), end=(100.0, 0.0), width=6.0, level_id="lvl_1",
        left_baseboard=True, right_baseboard=True,
    )
    polys = compute_baseboard_polylines([w1, w2], bb_offset=0.5)
    assert len(polys) == 2
    assert all(not closed for _pts, closed, _op in polys)
    vertices = {tuple(round(c, 2) for c in pt) for pts, _c, _o in polys for pt in pts}
    assert (-3.5, -3.5) in vertices
    assert (3.5, 3.5) in vertices
    # Neither polyline should contain any unmitered centerline/overshoot endpoints at (3.5, 0) etc.
    assert (3.5, 0.0) not in vertices
    assert (0.0, 3.5) not in vertices

    # 2. 90-degree L-corner where only wall 1 has baseboards -> stops flush at wall 2's faces
    w2_no_bb = WallJoinSegment(
        wall_id=2, start=(0.0, 0.0), end=(100.0, 0.0), width=6.0, level_id="lvl_1",
        left_baseboard=False, right_baseboard=False,
    )
    single_polys = compute_baseboard_polylines([w1, w2_no_bb], bb_offset=0.5)
    assert len(single_polys) == 2
    single_pts = {tuple(round(c, 2) for c in pt) for pts, _c, _o in single_polys for pt in pts}
    assert (-3.5, -3.0) in single_pts
    assert (3.5, 3.0) in single_pts

    # 3. Closed 4-wall rectangle -> 2 closed loops (outer at +-3.5 outside, inner inside)
    rect = [
        WallJoinSegment(1, (0.0, 0.0), (100.0, 0.0), 6.0, 1.0, "lvl_1", True, True),
        WallJoinSegment(2, (100.0, 0.0), (100.0, 80.0), 6.0, 1.0, "lvl_1", True, True),
        WallJoinSegment(3, (100.0, 80.0), (0.0, 80.0), 6.0, 1.0, "lvl_1", True, True),
        WallJoinSegment(4, (0.0, 80.0), (0.0, 0.0), 6.0, 1.0, "lvl_1", True, True),
    ]
    rect_polys = compute_baseboard_polylines(rect, bb_offset=0.5)
    assert len(rect_polys) == 2
    assert all(closed and len(pts) == 4 for pts, closed, _op in rect_polys)
    bounds = sorted(
        (min(p[0] for p in pts), max(p[0] for p in pts), min(p[1] for p in pts), max(p[1] for p in pts))
        for pts, _c, _o in rect_polys
    )
    assert bounds[0] == pytest.approx((-3.5, 103.5, -3.5, 83.5))
    assert bounds[1] == pytest.approx((3.5, 96.5, 3.5, 76.5))

    # 4. Mid-wall T-junction: host split cleanly around stem, no baseboard running through stem
    host = WallJoinSegment(10, (0.0, 0.0), (200.0, 0.0), 6.0, 1.0, "lvl_1", True, False)
    stem = WallJoinSegment(11, (100.0, 0.0), (100.0, 100.0), 6.0, 1.0, "lvl_1", True, True)
    t_polys = compute_baseboard_polylines([host, stem], bb_offset=0.5)
    assert len(t_polys) == 2
    t_pts = {tuple(round(c, 2) for c in pt) for pts, _c, _o in t_polys for pt in pts}
    assert (96.5, 3.5) in t_pts
    assert (103.5, 3.5) in t_pts
    # Host must be cut across stem width [96.5, 103.5] at y=3.5 rather than crossing (100, 3.5)
    for pts, _c, _o in t_polys:
        for pa, pb in zip(pts[:-1], pts[1:]):
            if abs(pa[1] - 3.5) < 1e-3 and abs(pb[1] - 3.5) < 1e-3:
                assert not (min(pa[0], pb[0]) < 100.0 < max(pa[0], pb[0]))

    # 5. Cross-level isolation: walls on separate levels never join/trim each other
    w_lvl2 = WallJoinSegment(
        wall_id=2, start=(0.0, 0.0), end=(100.0, 0.0), width=6.0, level_id="lvl_2",
        left_baseboard=True, right_baseboard=True,
    )
    iso_polys = compute_baseboard_polylines([w1, w_lvl2], bb_offset=0.5)
    iso_pts = {tuple(round(c, 2) for c in pt) for pts, _c, _o in iso_polys for pt in pts}
    assert (-3.5, -3.5) not in iso_pts
    assert (-3.5, 0.0) in iso_pts


def test_cairo_draw_walls_miters_baseboard_corner_without_overshoot():
    """Cairo wall rendering strokes a clean mitered baseboard at outside/inside L-corners."""
    w1 = Wall((0.0, 40.0), (0.0, 0.0), width=6.0, height=96.0)
    w2 = Wall((0.0, 0.0), (40.0, 0.0), width=6.0, height=96.0)
    for w in (w1, w2):
        w.left_baseboard = True
        w.right_baseboard = True

    c = _make_canvas()
    c.wall_sets = [[w1, w2]]

    scale = 10
    width_px, height_px = 600, 600
    surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, width_px, height_px)
    cr = cairo.Context(surface)
    cr.set_source_rgb(1.0, 1.0, 1.0)
    cr.paint()
    cr.translate(200.0, 200.0)
    cr.scale(scale, scale)
    draw_walls(c, cr, printing=True)
    surface.flush()

    buf = bytes(surface.get_data())
    stride = surface.get_stride()

    def _pixel_rgb(ux: float, uy: float) -> tuple[int, int, int]:
        px = int(round(200.0 + ux * scale))
        py = int(round(200.0 + uy * scale))
        off = py * stride + px * 4
        # Cairo ARGB32 on little-endian stores B, G, R, A.
        return (buf[off + 2], buf[off + 1], buf[off])

    def _is_brown(rgb: tuple[int, int, int]) -> bool:
        r, g, b = rgb
        return r > b + 30 and r > 80

    # Outside miter corner (-3.5, -3.5) and inside miter corner (3.5, 3.5) must be brown.
    assert _is_brown(_pixel_rgb(-3.5, -3.5))
    assert _is_brown(_pixel_rgb(3.5, 3.5))
    # Spots where unmitered straight segments used to overshoot into black/empty corner must stay non-brown.
    assert not _is_brown(_pixel_rgb(0.0, 3.5))
    assert not _is_brown(_pixel_rgb(3.5, 0.0))


def test_metal_siding_option_and_native_3d_meshing() -> None:
    """Metal Siding is exposed as an exterior finish and meshes cleanly in native 3D."""
    from EstiSketch.components import EXTERIOR_WALL_FINISHES, WALL_FINISH_OPTIONS

    assert "Metal Siding" in WALL_FINISH_OPTIONS
    assert "Metal Siding" in EXTERIOR_WALL_FINISHES
    assert WALL_FINISH_OPTIONS.index("Vinyl Siding") == 6
    assert WALL_FINISH_OPTIONS.index("Hardie Lap Siding") == 7
    assert WALL_FINISH_OPTIONS.index("Metal Siding") == 8

    w_ui = WallPropertiesWidget()
    assert not hasattr(w_ui, "interior_combo")
    assert not hasattr(w_ui, "exterior_combo")
    assert hasattr(w_ui, "material_combo")
    assert hasattr(w_ui, "left_finish_combo")
    assert hasattr(w_ui, "right_finish_combo")

    if not native_3d.is_native_3d_available():
        return

    c = _make_canvas()
    w = Wall(
        (0.0, 0.0),
        (120.0, 0.0),
        width=5.5,
        height=96.0,
        exterior_wall=True,
        identifier="w-metal-1",
        layer_id=c.active_layer_id,
    )
    w.right_finish = "Metal Siding"
    w.right_color = (0.2, 0.35, 0.55)
    c.wall_sets = [[w]]

    scene = build_scene_ir(parse_estisketch_canvas(c))
    stats = native_3d.scene_mesh_stats(scene)
    assert int(stats["part_count"]) >= 1
    assert int(stats["triangle_count"]) > 0
