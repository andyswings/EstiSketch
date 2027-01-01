"""Headless unit tests for EstiSketch SceneIR extraction, diffing, and Rust FFI."""

from __future__ import annotations

import copy
import json
import struct
from dataclasses import dataclass, field
from pathlib import Path

import pytest

from EstiSketch import fixtures_catalog, native_3d
from EstiSketch.scene_ir import (
    INCH_TO_M,
    SCENE_IR_SCHEMA_VERSION,
    FixtureIR,
    LevelIR,
    RoomIR,
    SceneIR,
    build_scene_ir,
    build_scene_ir_from_canvas,
    build_scene_ir_from_xml,
    diff_scene_ir,
    parse_estisketch_canvas,
    parse_estisketch_xml,
)
from EstiSketch.scene_ir.solvers import solve_project_roofs_3d

REPO_ROOT = Path(__file__).resolve().parent.parent
SIMPLE_HOUSE_XML = REPO_ROOT / "tests" / "fixtures" / "simple_house.xml"
DEMO_HOUSES_DIR = REPO_ROOT / "tests" / "fixtures"


@dataclass
class _StubLevel:
    id: str
    name: str
    elevation: float
    height: float
    floor_thickness: float = 10.0


@dataclass
class _StubLayer:
    id: str
    name: str = "Layer"
    visible: bool = True
    locked: bool = False
    level_id: str = ""


@dataclass
class _StubWall:
    identifier: str
    start: tuple[float, float]
    end: tuple[float, float]
    width: float = 5.5
    height: float = 96.0
    height_at_end: float = 96.0
    exterior_wall: bool = True
    layer_id: str = "layer_0"
    visible: bool = True
    symbolic: bool = False
    is_curved: bool = False
    arc_center: tuple[float, float] | None = None
    arc_radius: float | None = None
    interior_finish: str = "Drywall"
    exterior_finish: str = "Siding"
    left_finish: str = "Drywall"
    right_finish: str = "Siding"
    left_color: tuple[float, float, float] | None = (0.9, 0.9, 0.9)
    right_color: tuple[float, float, float] | None = None
    left_baseboard: bool = True
    right_baseboard: bool = False
    footer: bool = True
    footer_left_offset: float = 6.0
    footer_right_offset: float = 6.0
    footer_depth: float = 8.0


@dataclass
class _StubRoom:
    identifier: str
    name: str
    points: list[tuple[float, float]]
    height: float = 96.0
    layer_id: str = "layer_0"
    visible: bool = True
    floor_type: str = "default"
    is_slab: bool = False
    slab_thickness: float = 4.0
    floor_pattern: str = "wood_plank"
    pattern_rotation: float = 0.0
    pattern_scale: float = 1.0
    room_type: str = "living"
    wall_finish: str = "Paint"


@dataclass
class _StubDoor:
    identifier: str
    door_type: str = "single"
    width: float = 36.0
    height: float = 80.0
    swing: str = "left"
    orientation: str = "inswing"
    layer_id: str = "layer_0"
    visible: bool = True


@dataclass
class _StubWindow:
    identifier: str
    window_type: str = "sliding"
    width: float = 48.0
    height: float = 36.0
    layer_id: str = "layer_0"
    visible: bool = True


@dataclass
class _StubCanvas:
    levels: list[_StubLevel] = field(default_factory=list)
    layers: list[_StubLayer] = field(default_factory=list)
    wall_sets: list[list[_StubWall]] = field(default_factory=list)
    rooms: list[_StubRoom] = field(default_factory=list)
    doors: list[tuple[object, object, float]] = field(default_factory=list)
    windows: list[tuple[object, object, float]] = field(default_factory=list)
    roofs: list[object] = field(default_factory=list)
    stairs: list[object] = field(default_factory=list)
    floor_openings: list[object] = field(default_factory=list)
    fixtures: list[object] = field(default_factory=list)
    cut_lower_ceiling_under_stairs: bool = False
    north_angle: float = 25.0


def _sample_xml_paths() -> list[Path]:
    paths: list[Path] = [SIMPLE_HOUSE_XML]
    if DEMO_HOUSES_DIR.is_dir():
        for xml_path in sorted(DEMO_HOUSES_DIR.glob("*.xml")):
            if xml_path not in paths:
                paths.append(xml_path)
    return paths


def test_build_scene_ir_does_not_mutate_parsed_project() -> None:
    parsed = parse_estisketch_xml(str(SIMPLE_HOUSE_XML))
    snapshot = copy.deepcopy(parsed)
    ir = build_scene_ir(parsed)
    assert ir.schema_version == SCENE_IR_SCHEMA_VERSION
    assert parsed == snapshot


@pytest.mark.parametrize("xml_path", _sample_xml_paths(), ids=lambda p: p.name)
def test_build_scene_ir_all_sample_projects(xml_path: Path) -> None:
    ir = build_scene_ir_from_xml(str(xml_path))
    assert ir.schema_version == SCENE_IR_SCHEMA_VERSION
    assert len(ir.levels) >= 1
    assert len(ir.walls) >= 1
    payload = ir.to_json()
    assert '"schema_version": 1' in payload
    for w in ir.walls:
        assert w.segments, f"Wall {w.id} has no segments"


def test_parse_estisketch_canvas_and_build_scene_ir() -> None:
    w0 = _StubWall(identifier="w_south", start=(0.0, 0.0), end=(240.0, 0.0))
    w1 = _StubWall(identifier="w_east", start=(240.0, 0.0), end=(240.0, 180.0))
    w2 = _StubWall(identifier="w_north", start=(240.0, 180.0), end=(0.0, 180.0))
    w3 = _StubWall(identifier="w_west", start=(0.0, 180.0), end=(0.0, 0.0))
    room = _StubRoom(
        identifier="r_main",
        name="Main Room",
        points=[(0.0, 0.0), (240.0, 0.0), (240.0, 180.0), (0.0, 180.0)],
    )
    door = _StubDoor(identifier="d_entry")
    win = _StubWindow(identifier="win_east")
    canvas = _StubCanvas(
        levels=[_StubLevel(id="lvl_1", name="First Floor", elevation=0.0, height=96.0)],
        layers=[_StubLayer(id="layer_0", level_id="lvl_1")],
        wall_sets=[[w0, w1, w2, w3]],
        rooms=[room],
        doors=[(w0, door, 0.5)],
        windows=[(w1, win, 0.5)],
    )

    parsed = parse_estisketch_canvas(canvas)
    assert parsed.north_angle == pytest.approx(25.0)
    assert len(parsed.walls) == 4
    assert len(parsed.doors) == 1
    assert len(parsed.windows) == 1

    ir = build_scene_ir_from_canvas(canvas)
    assert ir.plan_center_in == pytest.approx((120.0, 90.0))
    assert len(ir.walls) == 4
    assert len(ir.openings) == 2
    assert len(ir.footers) == 4
    assert len(ir.rooms) == 1
    # Hosted cuts should be recorded on the host wall segments.
    cuts_w0 = ir.walls[0].segments[0].opening_cuts
    assert len(cuts_w0) == 1
    assert cuts_w0[0].opening_id == "d_entry"


def test_diff_scene_ir_detects_adds_updates_and_removals() -> None:
    prev = build_scene_ir_from_xml(str(SIMPLE_HOUSE_XML))
    curr = copy.deepcopy(prev)
    removed_id = curr.walls.pop().id
    curr.rooms.append(
        RoomIR(
            id="room_extra",
            level_id=curr.levels[0].id,
            name="Loft",
            outer_m=[(0.0, 0.0), (2.0, 0.0), (2.0, 2.0), (0.0, 2.0)],
        )
    )
    delta = diff_scene_ir(prev, curr)
    assert removed_id in delta.removed_ids
    assert [r.id for r in delta.rooms] == ["room_extra"]
    assert delta.walls == []


def test_native_3d_round_trip_and_session() -> None:
    if not native_3d.is_native_3d_available():
        pytest.skip(f"_native_3d not built: {native_3d.native_3d_load_error()}")

    assert native_3d.native_schema_version() == SCENE_IR_SCHEMA_VERSION
    ir = build_scene_ir_from_xml(str(SIMPLE_HOUSE_XML))

    echoed = native_3d.echo_scene_ir(ir)
    assert echoed["schema_version"] == SCENE_IR_SCHEMA_VERSION
    echoed_walls = echoed["walls"]
    assert isinstance(echoed_walls, list)
    assert len(echoed_walls) == len(ir.walls)

    summary = native_3d.summarize_scene_ir(ir)
    assert summary["wall_count"] == len(ir.walls)
    assert summary["room_count"] == len(ir.rooms)

    session = native_3d.create_native_session()
    loaded = session.load_scene(ir.to_json())
    assert '"wall_count"' in loaded
    assert session.entity_count() > 0

    curr = copy.deepcopy(ir)
    removed_wall_id = curr.walls.pop().id
    delta = diff_scene_ir(ir, curr)
    session.upsert_entities(delta.to_json())
    assert session.entity_count() == ir_count(curr)

    with pytest.raises(ValueError):
        native_3d.echo_scene_ir(SceneIR(schema_version=99).to_json())
    assert removed_wall_id in delta.removed_ids


@pytest.mark.parametrize("xml_path", _sample_xml_paths(), ids=lambda p: p.name)
def test_native_3d_meshing_and_glb_export(xml_path: Path, tmp_path: Path) -> None:
    if not native_3d.is_native_3d_available():
        pytest.skip(f"_native_3d not built: {native_3d.native_3d_load_error()}")

    ir = build_scene_ir_from_xml(str(xml_path))
    stats = native_3d.scene_mesh_stats(ir)
    part_count = stats["part_count"]
    tri_count = stats["triangle_count"]
    assert isinstance(part_count, int) and part_count > 0
    assert isinstance(tri_count, int) and tri_count > 10

    glb_path = tmp_path / f"{xml_path.stem}.glb"
    written = native_3d.export_scene_glb(ir, glb_path)
    assert written == glb_path.stat().st_size
    raw = glb_path.read_bytes()
    magic, version, total_len = struct.unpack("<III", raw[:12])
    assert magic == 0x46546C67
    assert version == 2
    assert total_len == len(raw)

    json_len, json_type = struct.unpack("<II", raw[12:20])
    assert json_type == 0x4E4F534A
    json_slice = raw[20 : 20 + json_len]  # noqa: E203
    doc = json.loads(json_slice.decode("utf-8"))
    assert doc["asset"]["version"] == "2.0"
    assert len(doc["nodes"]) == part_count
    assert doc["nodes"][0]["extras"]["estisketch_id"]


def test_all_46_fixture_symbols_and_asset_manifest() -> None:
    if not native_3d.is_native_3d_available():
        pytest.skip(f"_native_3d not built: {native_3d.native_3d_load_error()}")

    assert len(fixtures_catalog.FIXTURE_CATALOG) >= 120
    for idx, (sym, spec) in enumerate(fixtures_catalog.FIXTURE_CATALOG.items()):
        fx = FixtureIR(
            id=f"fx_{idx}",
            level_id="lvl_0",
            symbol_type=sym,
            category=str(spec["category"]),
            loc_m=(0.0, 0.0, 0.0),
            rot_z_rad=0.0,
            width_m=float(spec["width"]) * INCH_TO_M,
            depth_m=float(spec["depth"]) * INCH_TO_M,
            height_m=float(spec["height"]) * INCH_TO_M,
            has_countertop=bool(spec.get("has_countertop", False)),
            countertop_overhang_m=0.038,
            countertop_thickness_m=0.038,
            countertop_material="quartz",
            has_backsplash=True,
        )
        scene = SceneIR(
            schema_version=SCENE_IR_SCHEMA_VERSION,
            levels=[
                LevelIR(
                    id="lvl_0",
                    name="Level 1",
                    elevation_m=0.0,
                    height_m=2.4384,
                    floor_thickness_m=0.254,
                )
            ],
            fixtures=[fx],
        )
        stats = native_3d.scene_mesh_stats(scene)
        tri_count = stats["triangle_count"]
        assert isinstance(tri_count, int) and tri_count > 12, (
            f"Fixture symbol {sym!r} rendered only {tri_count} triangles"
        )

    session = native_3d.create_native_session()
    assert native_3d.ASSETS_3D_DIR.is_dir()
    loaded_manifest_count = session.set_asset_root(str(native_3d.ASSETS_3D_DIR))
    assert loaded_manifest_count >= 8


def test_adjacent_cabinet_run_merges_countertops(tmp_path: Path) -> None:
    if not native_3d.is_native_3d_available():
        pytest.skip(f"_native_3d not built: {native_3d.native_3d_load_error()}")

    cabs = [
        FixtureIR(
            id=f"cab_{i}",
            level_id="lvl_0",
            symbol_type="base_cabinet",
            category="kitchen_cabinet",
            loc_m=(i * 0.61, 0.0, 0.0),
            rot_z_rad=0.0,
            width_m=0.61,
            depth_m=0.61,
            height_m=0.876,
            has_countertop=True,
            countertop_overhang_m=0.038,
            countertop_thickness_m=0.038,
            countertop_material="quartz",
            has_backsplash=True,
        )
        for i in range(3)
    ]
    scene = SceneIR(schema_version=SCENE_IR_SCHEMA_VERSION, fixtures=cabs)
    glb_path = tmp_path / "run.glb"
    native_3d.export_scene_glb(scene, glb_path)
    raw = glb_path.read_bytes()
    json_len, _ = struct.unpack("<II", raw[12:20])
    json_slice = raw[20 : 20 + json_len]  # noqa: E203
    doc = json.loads(json_slice.decode("utf-8"))
    ct_nodes = [n for n in doc["nodes"] if n["extras"]["sub_part"] == "RunCountertop"]
    assert len(ct_nodes) == 1


def ir_count(ir: SceneIR) -> int:
    collections: tuple[list[object], ...] = (
        list(ir.walls),
        list(ir.openings),
        list(ir.rooms),
        list(ir.roofs),
        list(ir.footers),
        list(ir.rim_bands),
        list(ir.stairs),
        list(ir.fixtures),
        list(ir.custom_assets),
    )
    return sum(len(items) for items in collections)


def _segments_intersect_strict(
    a0: tuple[float, float],
    a1: tuple[float, float],
    b0: tuple[float, float],
    b1: tuple[float, float],
) -> bool:
    da_x, da_y = a1[0] - a0[0], a1[1] - a0[1]
    db_x, db_y = b1[0] - b0[0], b1[1] - b0[1]
    den = da_x * db_y - da_y * db_x
    if abs(den) <= 1e-9:
        return False
    rx, ry = b0[0] - a0[0], b0[1] - a0[1]
    t = (rx * db_y - ry * db_x) / den
    u = (rx * da_y - ry * da_x) / den
    return 1e-6 < t < 1.0 - 1e-6 and 1e-6 < u < 1.0 - 1e-6


def _is_simple_polygon(poly: list[tuple[float, float]]) -> bool:
    n = len(poly)
    if n < 3:
        return False
    for i in range(n):
        for j in range(i + 2, n):
            if i == 0 and j == n - 1:
                continue
            if _segments_intersect_strict(poly[i], poly[(i + 1) % n], poly[j], poly[(j + 1) % n]):
                return False
    return True


def test_stair_floor_cutouts_are_single_clean_polygons_and_match_house2_net_area(
    tmp_path: Path,
) -> None:
    """Every stair shape yields one simple cutout polygon and meshes to exact net floor area."""
    from EstiSketch.scene_ir.parsed import ParsedStair
    from EstiSketch.scene_ir.solvers import compute_stair_footprint_parts

    if not native_3d.is_native_3d_available():
        pytest.skip(f"_native_3d not built: {native_3d.native_3d_load_error()}")

    # 1. Verify synthetic L-shaped, U-shaped (closed & open well), and spiral cutout shapes.
    def _stair(**kw: object) -> ParsedStair:
        defaults: dict[str, object] = dict(
            identifier="st",
            layer_id="lay0",
            level_id="l0",
            start_level_id="l0",
            end_level_id="l1",
            stair_type="straight",
            start_point=(0.0, 0.0),
            direction_angle=0.0,
            width=36.0,
            total_rise=106.0,
            riser_height=7.57,
            num_steps=14,
            tread_depth=10.0,
            total_run=130.0,
            nosing=1.0,
            has_left_rail=True,
            has_right_rail=True,
            rail_height=36.0,
            landing_depth=36.0,
            turn_direction="left",
            steps_before_landing=7,
            winder_count=0,
            inner_radius=0.0,
            rotation_degrees=270.0,
            opening_clearance=0.0,
        )
        defaults.update(kw)
        return ParsedStair(**defaults)  # type: ignore[arg-type]

    cases = [
        _stair(
            identifier="st_l_left",
            stair_type="l-shaped",
            turn_direction="left",
            opening_clearance=2.0,
        ),
        _stair(
            identifier="st_l_right",
            stair_type="l-shaped",
            turn_direction="right",
            start_point=(10.0, 20.0),
            direction_angle=0.5,
            opening_clearance=0.0,
        ),
        _stair(
            identifier="st_u_open_well",
            stair_type="u-shaped",
            turn_direction="left",
            inner_radius=24.0,
            opening_clearance=2.0,
        ),
        _stair(
            identifier="st_spiral",
            stair_type="spiral",
            turn_direction="left",
            inner_radius=6.0,
            opening_clearance=2.0,
        ),
    ]
    for st in cases:
        parts = compute_stair_footprint_parts(st)
        assert len(parts) == 1, f"{st.identifier} expected 1 cutout polygon, got {len(parts)}"
        assert _is_simple_polygon(parts[0]), f"{st.identifier} cutout is self-intersecting"
    assert len(compute_stair_footprint_parts(cases[2])[0]) == 8

    # 2. Verify House 2 Upper Hall floor has 1 cutout and zero triangles inside stairwell.
    house2 = DEMO_HOUSES_DIR / "house2_two_story_3bed_2bath_garage_1800sqft.xml"
    ir = build_scene_ir_from_xml(house2)
    upper_hall = next(r for r in ir.rooms if r.name == "Upper Hall")
    assert len(upper_hall.floor_holes_m) == 1

    glb_path = tmp_path / "house2.glb"
    native_3d.export_scene_glb(ir, glb_path)
    raw = glb_path.read_bytes()
    jlen, _ = struct.unpack("<II", raw[12:20])
    doc = json.loads(raw[20 : 20 + jlen].decode("utf-8"))  # noqa: E203
    bin_data = raw[20 + jlen + 8 :]  # noqa: E203

    def _poly_area_m2(ring: list[tuple[float, float]]) -> float:
        total = 0.0
        n_pts = len(ring)
        for i in range(n_pts):
            x0, y0 = ring[i]
            x1, y1 = ring[(i + 1) % n_pts]
            total += x0 * y1 - x1 * y0
        return 0.5 * abs(total)

    expected_net = _poly_area_m2(upper_hall.outer_m) - _poly_area_m2(upper_hall.floor_holes_m[0])
    floor_node = next(
        n
        for n in doc["nodes"]
        if n.get("extras", {}).get("estisketch_id") == upper_hall.id
        if n.get("extras", {}).get("sub_part") == "Floor"
    )
    prim = doc["meshes"][floor_node["mesh"]]["primitives"][0]
    pos_acc = doc["accessors"][prim["attributes"]["POSITION"]]
    bv = doc["bufferViews"][pos_acc["bufferView"]]
    verts = [
        (x, -z, y)
        for (x, y, z) in (
            struct.unpack_from(
                "<3f", bin_data, bv["byteOffset"] + pos_acc.get("byteOffset", 0) + i * 12
            )
            for i in range(pos_acc["count"])
        )
    ]
    idx_acc = doc["accessors"][prim["indices"]]
    ibv = doc["bufferViews"][idx_acc["bufferView"]]
    fmt = "<I" if idx_acc["componentType"] == 5125 else "<H"
    stride = 4 if idx_acc["componentType"] == 5125 else 2
    idxs = [
        struct.unpack_from(
            fmt, bin_data, ibv["byteOffset"] + idx_acc.get("byteOffset", 0) + i * stride
        )[0]
        for i in range(idx_acc["count"])
    ]
    top_area = 0.0
    for i in range(0, len(idxs), 3):
        a, b, c = verts[idxs[i]], verts[idxs[i + 1]], verts[idxs[i + 2]]
        if abs(a[2] - upper_hall.z_top_m) < 0.02 and abs(b[2] - upper_hall.z_top_m) < 0.02:
            top_area += 0.5 * abs((b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0]))
    assert abs(top_area - expected_net) < 0.15


def test_cathedral_and_clipped_ceiling_facets_and_xml_roundtrip(tmp_path: Path) -> None:
    import xml.etree.ElementTree as ET

    import gi

    gi.require_version("Gdk", "4.0")
    gi.require_version("Gtk", "4.0")
    from types import SimpleNamespace

    from EstiSketch import config
    from EstiSketch.Canvas.canvas_area import CanvasArea
    from EstiSketch.components import Room, Wall
    from EstiSketch.project_io import open_project, save_project
    from EstiSketch.scene_ir.parsed import (
        ParsedLevel,
        ParsedProject,
        ParsedRoof,
        ParsedRoofEdge,
        ParsedRoom,
        ParsedWall,
    )

    def _make_chalet_project(room_height: float, ceiling_type: str) -> ParsedProject:
        walls = [
            ParsedWall("W_TOP", 0, 0, (0.0, 0.0), (480.0, 0.0), 6.0, 96.0, 96.0, True, "lvl1", "lyr1"),
            ParsedWall("W_R", 0, 1, (480.0, 0.0), (480.0, 360.0), 6.0, 96.0, 96.0, True, "lvl1", "lyr1"),
            ParsedWall("W_BOT", 0, 2, (480.0, 360.0), (0.0, 360.0), 6.0, 96.0, 96.0, True, "lvl1", "lyr1"),
            ParsedWall("W_L", 0, 3, (0.0, 360.0), (0.0, 0.0), 6.0, 96.0, 96.0, True, "lvl1", "lyr1"),
        ]
        # 10/12 gable roof over 480" x 360" with 24" overhangs -> ridge y=180" at z=246"
        roof = ParsedRoof(
            identifier="ROOF_1",
            level_id="lvl1",
            layer_id="lyr1",
            roof_type="gable",
            pitch_rise=10.0,
            pitch_run=12.0,
            overhang=24.0,
            material="asphalt_shingle",
            outline_points=[(-24.0, -24.0), (504.0, -24.0), (504.0, 384.0), (-24.0, 384.0)],
            ridge_lines=[((-24.0, 180.0), (504.0, 180.0))],
            eave_lines=[((0.0, 0.0), (480.0, 0.0)), ((480.0, 360.0), (0.0, 360.0))],
            edges=[
                ParsedRoofEdge("W_TOP", "eave"),
                ParsedRoofEdge("W_R", "gable"),
                ParsedRoofEdge("W_BOT", "eave"),
                ParsedRoofEdge("W_L", "gable"),
            ],
        )
        room = ParsedRoom(
            identifier="R1",
            name="Great Room",
            points=[(0.0, 0.0), (288.0, 0.0), (288.0, 360.0), (0.0, 360.0)],
            height=room_height,
            level_id="lvl1",
            ceiling_type=ceiling_type,
        )
        return ParsedProject(
            levels=[ParsedLevel("lvl1", "Level 1", 0.0, 96.0)],
            walls=walls,
            rooms=[room],
            roofs=[roof],
        )

    # 1. Cathedral ceiling follows both 10/12 slopes from 96" (2.4384m) to 246" (6.2484m)
    ir_cathedral = build_scene_ir(_make_chalet_project(96.0, "cathedral"))
    rm_cathedral = ir_cathedral.rooms[0]
    assert len(rm_cathedral.ceiling_facets_m) == 2
    zs_cat = [v[2] for poly in rm_cathedral.ceiling_facets_m for v in poly]
    assert min(zs_cat) == pytest.approx(96.0 * INCH_TO_M, abs=0.01)
    assert max(zs_cat) == pytest.approx(246.0 * INCH_TO_M, abs=0.01)

    if native_3d.is_native_3d_available():
        echoed = native_3d.echo_scene_ir(ir_cathedral)
        assert len(echoed["rooms"][0]["ceiling_facets_m"]) == 2
        stats = native_3d.scene_mesh_stats(ir_cathedral)
        assert stats["triangle_count"] > 0

    # 2. Excessive flat room height (168") clips cleanly under the 10/12 roof (no roof poke-through)
    ir_clipped = build_scene_ir(_make_chalet_project(168.0, "flat"))
    rm_clipped = ir_clipped.rooms[0]
    assert len(rm_clipped.ceiling_facets_m) == 3
    zs_clip = [v[2] for poly in rm_clipped.ceiling_facets_m for v in poly]
    assert min(zs_clip) == pytest.approx(96.0 * INCH_TO_M, abs=0.01)
    assert max(zs_clip) == pytest.approx(168.0 * INCH_TO_M, abs=0.01)

    # 3. Standard flat room height (96") below roof leaves ceiling_facets_m empty
    ir_flat = build_scene_ir(_make_chalet_project(96.0, "flat"))
    assert ir_flat.rooms[0].ceiling_facets_m == []

    # 4. XML persistence preserves ceiling_type="cathedral" and defaults legacy XML to "flat"
    cfg = SimpleNamespace(**config.load_config())
    canvas = CanvasArea(cfg)
    canvas.wall_sets = [[
        Wall((0.0, 0.0), (120.0, 0.0), 6.0, 96.0),
        Wall((120.0, 0.0), (120.0, 120.0), 6.0, 96.0),
        Wall((120.0, 120.0), (0.0, 120.0), 6.0, 96.0),
        Wall((0.0, 120.0), (0.0, 0.0), 6.0, 96.0),
    ]]
    room = Room([(0.0, 0.0), (120.0, 0.0), (120.0, 120.0), (0.0, 120.0)], height=96.0)
    room.ceiling_type = "cathedral"
    canvas.rooms = [room]

    proj_xml = tmp_path / "cathedral_roundtrip.xml"
    save_project(canvas, 800, 600, str(proj_xml))

    reloaded = CanvasArea(SimpleNamespace(**config.load_config()))
    open_project(reloaded, str(proj_xml))
    assert reloaded.rooms[0].ceiling_type == "cathedral"

    # Strip <CeilingType> to verify backward-compatible default "flat" on legacy files
    tree = ET.parse(proj_xml)
    for r_el in tree.getroot().findall("./Rooms/Room"):
        c_el = r_el.find("CeilingType")
        if c_el is not None:
            r_el.remove(c_el)
    legacy_xml = tmp_path / "legacy_no_ceiling_type.xml"
    tree.write(legacy_xml, encoding="utf-8", xml_declaration=True)
    reloaded_legacy = CanvasArea(SimpleNamespace(**config.load_config()))
    open_project(reloaded_legacy, str(legacy_xml))
    assert reloaded_legacy.rooms[0].ceiling_type == "flat"


def test_plan17_18_19_stairs_and_conical_roof_tie_in() -> None:
    """Verify Plan 17 winder stair, Plan 18 conical roof tie-in, and Plan 19 spiral center."""
    import sys

    repo_str = str(REPO_ROOT)
    if repo_str not in sys.path:
        sys.path.insert(0, repo_str)
    from qa_test_plans.plans_complex import (  # noqa: E402
        build_plan_11_bay_window_curved_sunroom,
        build_plan_17_two_story_winder_stair_townhouse,
        build_plan_18_split_wing_curved_gallery_villa,
        build_plan_19_three_story_narrow_spiral_tower_home,
    )

    # 1. Plan 17 winder stair SceneIR + upper railing continuity
    _, c17 = build_plan_17_two_story_winder_stair_townhouse()
    ir17 = build_scene_ir_from_canvas(c17)
    assert len(ir17.stairs) == 1
    assert ir17.stairs[0].winder_count == 3
    assert len(ir17.stairs[0].railing_paths_m) == 2
    if native_3d.is_native_3d_available():
        assert native_3d.scene_mesh_stats(ir17)["triangle_count"] > 0

    # 2. Plan 18 conical rotunda ties back into lower main hip roof, whereas Plan 11 does not
    _, c18 = build_plan_18_split_wing_curved_gallery_villa()
    proj18 = parse_estisketch_canvas(c18)
    solved18 = solve_project_roofs_3d(proj18)
    cone18 = solved18[1]
    assert len(cone18.facets) > 12
    all_v18 = [v for f in cone18.facets for v in f.vertices_3d]
    assert min(v[0] for v in all_v18) < 336.0
    assert min(v[2] for v in all_v18) == pytest.approx(108.0, abs=0.25)

    _, c11 = build_plan_11_bay_window_curved_sunroom()
    proj11 = parse_estisketch_canvas(c11)
    solved11 = solve_project_roofs_3d(proj11)
    assert len(solved11[1].facets) == 12

    # 3. Plan 19 spiral stair loc_m is centered on the railing circle (no half-width shift)
    _, c19 = build_plan_19_three_story_narrow_spiral_tower_home()
    ir19 = build_scene_ir_from_canvas(c19)
    assert len(ir19.stairs) == 2
    for st in ir19.stairs:
        lx, ly = st.loc_m[0], st.loc_m[1]
        outer_path = st.railing_paths_m[-1]
        radii = [((p[0] - lx) ** 2 + (p[1] - ly) ** 2) ** 0.5 for p in outer_path]
        expected_r = st.inner_radius_m + st.width_m
        assert max(abs(r - expected_r) for r in radii) < 1e-4
    if native_3d.is_native_3d_available():
        assert native_3d.scene_mesh_stats(ir19)["triangle_count"] > 0


def test_kitchen_base_cabinet_range_and_sink_heights_align() -> None:
    """Base cabinet total height includes countertop (36\"), matching range_stove and sink elevation."""
    from EstiSketch.components import Fixture  # noqa: E402
    from EstiSketch.scene_ir import build_scene_ir_from_canvas  # noqa: E402
    from EstiSketch.scene_ir.parsed import ParsedFixture, ParsedLevel, ParsedProject  # noqa: E402
    from EstiSketch.scene_ir.builder import build_scene_ir  # noqa: E402

    base = Fixture(symbol_type="base_cabinet", x=12.0, y=12.0)
    stove = Fixture(symbol_type="range_stove", x=39.0, y=13.0)
    sink = Fixture(symbol_type="kitchen_sink_single", x=12.0, y=12.0)

    proj = ParsedProject(
        levels=[ParsedLevel(id="lvl_1", name="Level 1", elevation=0.0, height=96.0)],
        fixtures=[
            ParsedFixture(
                identifier=base.identifier,
                symbol_type="base_cabinet",
                category="kitchen_cabinet",
                level_id="lvl_1",
                layer_id="lay_1",
                x=base.x,
                y=base.y,
                width=base.width,
                depth=base.depth,
                height=base.height,
                rotation=0.0,
                elevation=base.elevation,
                mount_surface=base.mount_surface,
                has_countertop=base.has_countertop,
                countertop_overhang=base.countertop_overhang,
                countertop_thickness=base.countertop_thickness,
                countertop_material=base.countertop_material,
                has_backsplash=base.has_backsplash,
                door_swing=base.door_swing,
            ),
            ParsedFixture(
                identifier=stove.identifier,
                symbol_type="range_stove",
                category="kitchen_appliance",
                level_id="lvl_1",
                layer_id="lay_1",
                x=stove.x,
                y=stove.y,
                width=stove.width,
                depth=stove.depth,
                height=stove.height,
                rotation=0.0,
                elevation=stove.elevation,
                mount_surface=stove.mount_surface,
                has_countertop=stove.has_countertop,
                countertop_overhang=stove.countertop_overhang,
                countertop_thickness=stove.countertop_thickness,
                countertop_material=stove.countertop_material,
                has_backsplash=stove.has_backsplash,
                door_swing=stove.door_swing,
            ),
            ParsedFixture(
                identifier=sink.identifier,
                symbol_type="kitchen_sink_single",
                category="bathroom_fixture",
                level_id="lvl_1",
                layer_id="lay_1",
                x=sink.x,
                y=sink.y,
                width=sink.width,
                depth=sink.depth,
                height=sink.height,
                rotation=0.0,
                elevation=sink.elevation,
                mount_surface=sink.mount_surface,
                has_countertop=sink.has_countertop,
                countertop_overhang=sink.countertop_overhang,
                countertop_thickness=sink.countertop_thickness,
                countertop_material=sink.countertop_material,
                has_backsplash=sink.has_backsplash,
                door_swing=sink.door_swing,
            ),
        ],
    )
    ir = build_scene_ir(proj)
    by_sym = {f.symbol_type: f for f in ir.fixtures}
    assert by_sym["base_cabinet"].height_m == pytest.approx(36.0 * INCH_TO_M)
    assert by_sym["range_stove"].height_m == pytest.approx(36.0 * INCH_TO_M)
    assert by_sym["kitchen_sink_single"].loc_m[2] == pytest.approx(36.0 * INCH_TO_M)
    assert callable(build_scene_ir_from_canvas)


def test_two_story_kitchen_partial_roof_keeps_full_ceiling(tmp_path: Path) -> None:
    """Partially roof-overlapped flat rooms keep their remaining flat ceiling area intact."""
    import zipfile
    from EstiSketch.geometry.room_holes import polygon_area
    from EstiSketch.scene_ir import parse_estisketch_xml

    esk_path = (
        REPO_ROOT / "examples" / "demo_houses" / "2 Story 3 Bed 2 Bath with Garage.esk"
    )
    with zipfile.ZipFile(esk_path) as archive:
        xml_path = tmp_path / "project.xml"
        xml_path.write_bytes(archive.read("project.xml"))

    proj = parse_estisketch_xml(str(xml_path))
    ir = build_scene_ir(proj)
    kitchen = next(rm for rm in ir.rooms if rm.name == "Kitchen")
    floor_area = abs(polygon_area(kitchen.outer_m))
    ceil_area = sum(
        abs(polygon_area([(x, y) for x, y, _ in fc])) for fc in kitchen.ceiling_facets_m
    )
    assert len(kitchen.ceiling_facets_m) >= 2
    assert ceil_area == pytest.approx(floor_area, rel=1e-3, abs=1e-3)


@pytest.mark.parametrize("num_steps,sbl", [(13, 0), (14, 5), (14, 8), (14, 7)])
@pytest.mark.parametrize("turn_direction", ["left", "right"])
@pytest.mark.parametrize("inner_radius", [0.0, 6.0, 24.0])
@pytest.mark.parametrize("opening_clearance", [0.0, 2.0])
def test_u_shaped_stair_footprint_orthogonal_and_exact_area(
    num_steps: int,
    sbl: int,
    turn_direction: str,
    inner_radius: float,
    opening_clearance: float,
) -> None:
    """U-shaped stair footprints are simple, orthogonal, and preserve exact width and area."""
    from EstiSketch.geometry.room_holes import polygon_area
    from EstiSketch.scene_ir.parsed import ParsedStair
    from EstiSketch.scene_ir.solvers import compute_stair_footprint_parts

    width = 36.0
    tread = 11.0
    ld = 36.0
    st = ParsedStair(
        identifier="st_u_matrix",
        layer_id="lay0",
        level_id="l0",
        start_level_id="l0",
        end_level_id="l1",
        stair_type="u-shaped",
        start_point=(100.0, 100.0),
        direction_angle=0.0,
        width=width,
        total_rise=106.0,
        riser_height=106.0 / num_steps,
        num_steps=num_steps,
        tread_depth=tread,
        total_run=120.0,
        nosing=1.0,
        has_left_rail=True,
        has_right_rail=True,
        rail_height=36.0,
        landing_depth=ld,
        turn_direction=turn_direction,
        steps_before_landing=sbl,
        winder_count=0,
        inner_radius=inner_radius,
        rotation_degrees=270.0,
        opening_clearance=opening_clearance,
    )
    parts = compute_stair_footprint_parts(st)
    assert len(parts) == 1
    poly = parts[0]
    assert _is_simple_polygon(poly)

    # All edges must be strictly horizontal or vertical when direction_angle == 0.
    for i in range(len(poly)):
        p0, p1 = poly[i], poly[(i + 1) % len(poly)]
        assert abs(p1[0] - p0[0]) < 1e-6 or abs(p1[1] - p0[1]) < 1e-6, (
            f"non-orthogonal edge {p0} -> {p1}"
        )

    # Outer span across both flights + well + both clearances.
    ys = [p[1] for p in poly]
    assert (max(ys) - min(ys)) == pytest.approx(2.0 * width + inner_radius + 2.0 * opening_clearance)

    before = sbl if 0 < sbl < num_steps else num_steps // 2
    after = num_steps - before
    rb = (before - 1) * tread
    ra = (after - 1) * tread
    m = opening_clearance
    u_f1, u_f2, u_well, u_end = -m, rb - ra - m, rb - m, rb + ld + m
    if inner_radius - 2.0 * m >= 12.0 and u_well > max(u_f1, u_f2) + 1e-3:
        assert len(poly) == 8
        expected_area = (
            (u_end - u_well) * (2 * width + inner_radius + 2 * m)
            + (u_well - u_f1) * (width + 2 * m)
            + (u_well - u_f2) * (width + 2 * m)
        )
    else:
        span_total = 2 * width + inner_radius + 2 * m
        f_w = width + 2 * m
        if abs(u_f1 - u_f2) <= 1e-3:
            expected_area = (u_end - u_f1) * span_total
        elif u_f2 > u_f1:
            expected_area = (u_end - u_f2) * span_total + (u_f2 - u_f1) * f_w
        else:
            expected_area = (u_end - u_f1) * span_total + (u_f1 - u_f2) * f_w
    assert polygon_area(poly) == pytest.approx(expected_area, abs=1e-4)
