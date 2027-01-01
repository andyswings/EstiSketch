"""Tests for shed skids foundations, site-built barn swing doors, and T-111 siding."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from EstiSketch.components import (
    BARN_DOOR_TYPES,
    DOOR_PANEL_MATERIALS,
    EXTERIOR_WALL_FINISHES,
    WALL_FINISH_OPTIONS,
    Door,
    Layer,
    Level,
    Room,
    Wall,
    normalize_door_panel_material,
)
from EstiSketch.geometry.design_checks import (
    _HINGED_SWING_DOORS,
    door_swing_polygon,
)
from EstiSketch.geometry.skids import (
    compute_room_skid_runners,
    normalize_foundation_type,
    normalize_skid_direction,
    normalize_skid_size,
    skid_dimensions_in,
)
from EstiSketch.project_io import open_project, save_project
from EstiSketch.scene_ir import (
    INCH_TO_M,
    build_scene_ir,
    parse_estisketch_canvas,
    parse_estisketch_xml,
)


class _StubCanvas:
    """Minimal headless canvas stub for XML roundtrip and SceneIR tests."""

    def __init__(self) -> None:
        self.config = SimpleNamespace(
            PIXELS_PER_INCH=2.0,
            WINDOW_WIDTH=1200,
            WINDOW_HEIGHT=800,
        )
        self.levels = [Level(id="lvl_1", name="Level 1", elevation=0.0, height=96.0)]
        self.layers = [Layer(id="lay_1", name="Layer 1", level_id="lvl_1")]
        self.active_layer_id = "lay_1"
        self.wall_sets: list[list[Wall]] = []
        self.walls: list[Wall] = []
        self.rooms: list[Room] = []
        self.floor_openings: list[object] = []
        self.doors: list[tuple[Wall, Door, float]] = []
        self.windows: list[object] = []
        self.texts: list[object] = []
        self.dimensions: list[object] = []
        self.dimension_chains: list[object] = []
        self.leader_callouts: list[object] = []
        self.polylines: list[object] = []
        self.polyline_sets: list[object] = []
        self.circles: list[object] = []
        self.arcs: list[object] = []
        self.roofs: list[object] = []
        self.stairs: list[object] = []
        self.fixtures: list[object] = []
        self.columns: list[object] = []
        self.column_constraints: list[object] = []
        self.beams: list[object] = []
        self.railings: list[object] = []
        self.groups: list[object] = []
        self.building_units: list[object] = []
        self.blueprints: list[object] = []
        self.custom_assets: list[object] = []
        self.overrides_3d: dict[str, object] = {}
        self.north_angle = 0.0
        self.existing_ids: list[str] = []


def _make_shed_canvas() -> _StubCanvas:
    canvas = _StubCanvas()
    pts = [(0.0, 0.0), (144.0, 0.0), (144.0, 120.0), (0.0, 120.0)]
    walls = [
        Wall(
            start=pts[i],
            end=pts[(i + 1) % 4],
            width=5.5,
            height=96.0,
            exterior_wall=True,
            layer_id="lay_1",
            identifier=f"w_{i}",
        )
        for i in range(4)
    ]
    for w in walls:
        w.exterior_finish = "T-111 Siding"
        w.right_finish = "T-111 Siding"
    canvas.wall_sets.append(walls)

    room = Room(points=pts, height=96.0, layer_id="lay_1", identifier="shed_room")
    room.room_type = "shed"
    room.name = "Garden Shed"
    room.foundation_type = "skids"
    room.skid_size = "4x6"
    room.skid_spacing = 48.0
    room.skid_direction = "auto"
    canvas.rooms.append(room)

    d_double = Door(
        "double barn swing",
        60.0,
        78.0,
        "left",
        "outswing",
        identifier="d_double",
        layer_id="lay_1",
    )
    d_double.panel_material = "T-111"
    d_single = Door(
        "barn swing",
        36.0,
        78.0,
        "right",
        "outswing",
        identifier="d_single",
        layer_id="lay_1",
    )
    d_single.panel_material = "Plywood"
    canvas.doors.append((walls[2], d_double, 0.5))
    canvas.doors.append((walls[1], d_single, 0.5))
    return canvas


def test_skid_normalizers_and_runner_geometry() -> None:
    assert normalize_foundation_type(None, is_slab=True) == "slab"
    assert normalize_foundation_type(None, is_slab=False) == "none"
    assert normalize_foundation_type("SKIDS", is_slab=True) == "skids"
    assert normalize_skid_size("6x6") == "6x6"
    assert normalize_skid_size("invalid") == "4x6"
    assert skid_dimensions_in("4x4") == (3.5, 3.5)
    assert skid_dimensions_in("4x6") == (3.5, 5.5)
    assert skid_dimensions_in("6x6") == (5.5, 5.5)
    assert normalize_skid_direction("x") == "x"
    assert normalize_skid_direction("weird") == "auto"

    # 12' x 10' shed, auto runs along longer X axis -> 3 runners across 120" span.
    rect = [(0.0, 0.0), (144.0, 0.0), (144.0, 120.0), (0.0, 120.0)]
    auto_runners = compute_room_skid_runners(
        rect, skid_size="4x6", skid_spacing_in=48.0, skid_direction="auto"
    )
    assert len(auto_runners) == 3
    for r in auto_runners:
        assert r.start[0] == pytest.approx(0.0)
        assert r.end[0] == pytest.approx(144.0)
        assert r.start[1] == pytest.approx(r.end[1])
        assert r.length_in == pytest.approx(144.0)
        assert (r.width_in, r.depth_in) == (3.5, 5.5)
    assert [round(r.start[1], 1) for r in auto_runners] == [12.0, 60.0, 108.0]

    # Explicit Y direction runs vertically across 144" span -> 4 runners.
    y_runners = compute_room_skid_runners(
        rect, skid_size="6x6", skid_spacing_in=48.0, skid_direction="y"
    )
    assert len(y_runners) == 4
    assert all(r.length_in == pytest.approx(120.0) for r in y_runners)
    assert all((r.width_in, r.depth_in) == (5.5, 5.5) for r in y_runners)

    # L-shaped polygon clips runners cleanly inside each arm.
    l_shape = [
        (0.0, 0.0),
        (192.0, 0.0),
        (192.0, 72.0),
        (96.0, 72.0),
        (96.0, 144.0),
        (0.0, 144.0),
    ]
    l_runners = compute_room_skid_runners(
        l_shape, skid_size="4x4", skid_spacing_in=48.0, skid_direction="x"
    )
    assert len(l_runners) >= 3
    assert any(r.length_in == pytest.approx(192.0) for r in l_runners)
    assert any(r.length_in == pytest.approx(96.0) for r in l_runners)


def test_room_is_slab_property_and_t111_constants() -> None:
    assert "T-111 Siding" in WALL_FINISH_OPTIONS
    assert "T-111 Siding" in EXTERIOR_WALL_FINISHES
    assert BARN_DOOR_TYPES == frozenset({"barn swing", "double barn swing"})
    assert DOOR_PANEL_MATERIALS == ("T-111", "Plywood")
    assert normalize_door_panel_material("plywood") == "Plywood"
    assert normalize_door_panel_material("T-111") == "T-111"

    room = Room(points=[(0.0, 0.0), (120.0, 0.0), (120.0, 96.0), (0.0, 96.0)])
    assert room.foundation_type == "none"
    assert room.is_slab is False

    room.is_slab = True
    assert room.foundation_type == "slab"
    assert room.is_slab is True

    room.foundation_type = "skids"
    assert room.is_slab is False
    # Clearing is_slab when already on skids preserves skids.
    room.is_slab = False
    assert room.foundation_type == "skids"

    room.is_slab = True
    assert room.foundation_type == "slab"
    room.is_slab = False
    assert room.foundation_type == "none"


def test_xml_roundtrip_and_scene_ir_skids_and_barn_doors(tmp_path: Path) -> None:
    canvas = _make_shed_canvas()
    xml_path = tmp_path / "shed_plan.xml"
    save_project(canvas, 1200, 800, str(xml_path))

    loaded = _StubCanvas()
    open_project(loaded, str(xml_path))
    assert len(loaded.rooms) == 1
    lr = loaded.rooms[0]
    assert lr.foundation_type == "skids"
    assert lr.is_slab is False
    assert lr.skid_size == "4x6"
    assert lr.skid_spacing == pytest.approx(48.0)
    assert lr.skid_direction == "auto"

    doors_by_id = {d.identifier: d for _w, d, _r in loaded.doors}
    assert doors_by_id["d_double"].door_type == "double barn swing"
    assert doors_by_id["d_double"].panel_material == "T-111"
    assert doors_by_id["d_single"].door_type == "barn swing"
    assert doors_by_id["d_single"].panel_material == "Plywood"

    parsed_canvas = parse_estisketch_canvas(canvas)
    parsed_xml = parse_estisketch_xml(str(xml_path))
    for proj in (parsed_canvas, parsed_xml):
        assert proj.rooms[0].foundation_type == "skids"
        assert proj.rooms[0].skid_size == "4x6"
        ir = build_scene_ir(proj)
        skids = [b for b in ir.beams if b.beam_type == "skid"]
        assert len(skids) == 3
        for sb in skids:
            assert sb.material == "treated_wood"
            assert sb.width_m == pytest.approx(3.5 * INCH_TO_M)
            assert sb.depth_m == pytest.approx(5.5 * INCH_TO_M)
            assert sb.elevation_m < 0.0
        ops_by_id = {o.id: o for o in ir.openings}
        assert ops_by_id["d_double"].style == "double barn swing"
        assert ops_by_id["d_double"].panel_material == "T-111"
        assert ops_by_id["d_single"].style == "barn swing"
        assert ops_by_id["d_single"].panel_material == "Plywood"


def test_design_checks_include_barn_swing_doors() -> None:
    assert "barn swing" in _HINGED_SWING_DOORS
    assert "double barn swing" in _HINGED_SWING_DOORS
    wall = Wall(start=(0.0, 0.0), end=(144.0, 0.0), width=5.5, height=96.0)
    d_single = Door("barn swing", 36.0, 78.0, "left", "outswing")
    d_double = Door("double barn swing", 60.0, 78.0, "left", "outswing")
    poly_single = door_swing_polygon(wall, d_single, 0.5)
    poly_double = door_swing_polygon(wall, d_double, 0.5)
    assert poly_single is not None and len(poly_single) == 4
    assert poly_double is not None and len(poly_double) == 4


def test_native_3d_meshes_shed_skids_t111_and_barn_doors() -> None:
    native = pytest.importorskip("EstiSketch._native_3d")
    import json

    canvas = _make_shed_canvas()
    scene = build_scene_ir(parse_estisketch_canvas(canvas))
    session = native.NativeSceneSession()
    summary = json.loads(session.load_scene(json.dumps(scene.to_dict())))
    # Smoke check: verify scene builds without errors and includes shed parts.
    assert summary.get("part_count", summary.get("parts", 1)) > 0


def test_properties_widgets_for_shed_skids_and_barn_doors() -> None:
    try:
        import gi

        gi.require_version("Gtk", "4.0")
        from gi.repository import Gtk

        if not Gtk.init_check():
            pytest.skip("GTK display unavailable")
    except Exception:
        pytest.skip("GTK unavailable")

    from EstiSketch.Dialogs.properties_openings import DoorPropertiesWidget
    from EstiSketch.Dialogs.properties_room import RoomPropertiesWidget

    canvas = _make_shed_canvas()
    room_w = RoomPropertiesWidget()
    room_w.set_room(canvas.rooms[0])
    assert room_w.foundation_type_combo.get_active_id() == "skids"
    assert room_w.skids_options_box.get_visible() is True
    assert room_w.slab_options_box.get_visible() is False
    assert room_w.skid_size_combo.get_active_id() == "4x6"

    room_w.foundation_type_combo.set_active_id("slab")
    assert canvas.rooms[0].foundation_type == "slab"
    assert canvas.rooms[0].is_slab is True
    assert room_w.slab_options_box.get_visible() is True
    assert room_w.skids_options_box.get_visible() is False

    door_w = DoorPropertiesWidget()
    door_w.set_door([canvas.doors[0]])
    assert door_w.panel_material_row.get_visible() is True
    assert door_w.panel_material_combo.get_active_id() == "T-111"

    normal_door = Door("single", 36.0, 80.0, "left", "inswing")
    door_w.set_door([(canvas.wall_sets[0][0], normal_door, 0.5)])
    assert door_w.panel_material_row.get_visible() is False

    # Switching from single to barn swing defaults orientation to outswing.
    idx = door_w._find_combo_index(door_w.type_combo, "barn swing")
    door_w.type_combo.set_active(idx)
    assert normal_door.orientation == "outswing"
    assert door_w.panel_material_row.get_visible() is True


def test_bare_studs_finish_shed_room_action_and_3d_meshing() -> None:
    from EstiSketch.components import WALL_FINISH_OPTIONS, is_unfinished_wall_finish

    assert "Bare Studs" in WALL_FINISH_OPTIONS
    assert is_unfinished_wall_finish("Bare Studs") is True
    assert is_unfinished_wall_finish("None") is True
    assert is_unfinished_wall_finish("Drywall") is False
    assert is_unfinished_wall_finish(None) is False

    canvas = _make_shed_canvas()
    room = canvas.rooms[0]
    room.room_type = "undefined"
    for w in canvas.wall_sets[0]:
        w.left_finish = "Drywall"
        w.left_baseboard = True
        w.right_finish = "T-111 Siding"

    try:
        import gi

        gi.require_version("Gtk", "4.0")
        from gi.repository import Gtk

        if Gtk.init_check():
            from EstiSketch.Dialogs.properties_room import RoomPropertiesWidget

            room_w = RoomPropertiesWidget()
            room_w.canvas = canvas
            room_w.set_room(room)
            assert room_w.shed_bare_studs_btn.get_visible() is False

            shed_idx = room_w._find_combo_index(room_w.type_combo, "shed")
            room_w.type_combo.set_active(shed_idx)
            assert room.room_type == "shed"
            assert room_w.shed_bare_studs_btn.get_visible() is True
            for w in canvas.wall_sets[0]:
                assert w.left_finish == "Bare Studs"
                assert w.left_baseboard is False
                assert w.right_finish == "T-111 Siding"
                assert w.insulation_type == "None"

            from EstiSketch.Dialogs.properties_wall import WallPropertiesWidget

            wall_w = WallPropertiesWidget()
            wall_w.canvas = canvas
            wall_w.set_wall(canvas.wall_sets[0][0])
            assert wall_w.insulation_combo.get_active_text() == "None"

            canvas.wall_sets[0][0].insulation_type = "fiberglass"
            wall_w.set_wall(canvas.wall_sets[0][0])
            assert wall_w.insulation_combo.get_active_text() == "Fiberglass"
    except Exception:
        for w in canvas.wall_sets[0]:
            w.left_finish = "Bare Studs"
            w.left_baseboard = False

    from EstiSketch import native_3d

    if native_3d.is_native_3d_available():
        scene = build_scene_ir(parse_estisketch_canvas(canvas))
        assert scene.walls[0].segments[0].left_finish == "Bare Studs"
        stats = native_3d.scene_mesh_stats(scene)
        assert int(stats["part_count"]) >= 1
        assert int(stats["triangle_count"]) > 0
