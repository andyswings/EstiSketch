"""Headless tests for Sweet Home 3D (.sh3d) export and full-object import."""

from __future__ import annotations

import math
from pathlib import Path
from types import SimpleNamespace
import zipfile

from EstiSketch import config
from EstiSketch.Canvas.canvas_area import CanvasArea
from EstiSketch.components import (
    BackgroundImage,
    Dimension,
    DimensionChain,
    Door,
    Fixture,
    Layer,
    Level,
    Polyline,
    Room,
    Stair,
    Text,
    Wall,
    Window,
)
from EstiSketch.geometry.arc_wall import arc_wall_point
from EstiSketch.project_io import open_project
from EstiSketch.sh3d_exporter import export_sh3d
from EstiSketch.sh3d_importer import apply_sh3d_import_to_canvas, import_sh3d

_TINY_PNG = (
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
    b"\x08\x02\x00\x00\x00\x90wS\xde\x00\x00\x00\x0cIDATx\x9cc`\xf8\xcf\xc0"
    b"\x00\x00\x03\x01\x01\x00\x18\xdd\x8d\xb0\x00\x00\x00\x00IEND\xaeB`\x82"
)


def _make_canvas() -> CanvasArea:
    return CanvasArea(SimpleNamespace(**config.DEFAULT_SETTINGS))


def test_sh3d_full_object_export_import_round_trip(tmp_path: Path) -> None:
    canvas = _make_canvas()
    lv1 = canvas.levels[0]
    lv1.name = "First Floor"
    lv2 = Level(id="lv-2", name="Second Floor", elevation=106.0, height=96.0, floor_thickness=10.0)
    canvas.levels.append(lv2)

    lay1 = canvas.layers[0]
    lay2 = Layer(id="lay-2", name="Upper Layer", level_id=lv2.id)
    canvas.layers.append(lay2)
    canvas.north_angle = 42.5

    # Level 1: straight exterior walls + sloped wall + curved wall
    w_s = Wall(
        (0.0, 0.0), (240.0, 0.0), 5.5, 96.0,
        exterior_wall=True, layer_id=lay1.id, height_at_end=132.0,
    )
    w_s.left_color = (0.2, 0.4, 0.6)
    w_s.right_color = (0.9, 0.9, 0.8)
    w_s.left_baseboard = True
    w_s.left_finish = "Brick"

    w_e = Wall((240.0, 0.0), (240.0, 180.0), 5.5, 96.0, exterior_wall=True, layer_id=lay1.id)
    w_n = Wall((240.0, 180.0), (0.0, 180.0), 5.5, 96.0, exterior_wall=True, layer_id=lay1.id)
    w_w = Wall((0.0, 180.0), (0.0, 0.0), 5.5, 96.0, exterior_wall=True, layer_id=lay1.id)

    # Curved partition inside Level 1: center (120, 60), from (60, 60) to (120, 120), r=60
    w_curve = Wall(
        (60.0, 60.0), (120.0, 120.0), 4.5, 96.0,
        layer_id=lay1.id, is_curved=True, arc_center=(120.0, 60.0), arc_radius=60.0,
    )
    orig_curve_mid = arc_wall_point(w_curve, 0.5)

    canvas.wall_sets.append([w_s, w_e, w_n, w_w])
    canvas.wall_sets.append([w_curve])

    # Level 2 wall directly above w_s (same X/Y) to verify level isolation for openings
    w2 = Wall((0.0, 0.0), (240.0, 0.0), 5.5, 96.0, exterior_wall=True, layer_id=lay2.id)
    canvas.wall_sets.append([w2])

    # Rooms on Level 1 and Level 2 (Level 2 room covers stair well for cutout check)
    r1 = Room([(0.0, 0.0), (240.0, 0.0), (240.0, 180.0), (0.0, 180.0)], layer_id=lay1.id)
    r1.name = "Main Hall"
    r1.room_number = "101"
    r1.room_type = "living"
    r1.floor_pattern = "wood_plank"
    r1.show_perimeter = True

    r2 = Room([(0.0, 0.0), (240.0, 0.0), (240.0, 180.0), (0.0, 180.0)], layer_id=lay2.id)
    r2.name = "Upper Loft"
    canvas.rooms.extend([r1, r2])

    # Openings across types and levels
    canvas.doors.append((w_s, Door("pocket", 36.0, 80.0, "right", "inswing", layer_id=lay1.id), 0.25))
    canvas.doors.append((w_e, Door("double", 60.0, 80.0, "left", "outswing", layer_id=lay1.id), 0.50))
    canvas.doors.append((w_n, Door("garage", 96.0, 84.0, "left", "inswing", layer_id=lay1.id), 0.50))
    canvas.windows.append((w_w, Window(48.0, 36.0, "fixed", layer_id=lay1.id), 0.50))
    canvas.windows.append((w2, Window(36.0, 48.0, "double-hung", layer_id=lay2.id), 0.50))

    # Fixtures across categories
    canvas.fixtures.extend([
        Fixture("refrigerator", 30.0, 30.0, rotation=90.0, layer_id=lay1.id),
        Fixture("sink_base_cabinet", 80.0, 30.0, rotation=0.0, layer_id=lay1.id),
        Fixture("toilet", 200.0, 40.0, rotation=180.0, layer_id=lay1.id),
        Fixture("sofa", 120.0, 110.0, rotation=45.0, layer_id=lay1.id),
        Fixture("bed_queen", 120.0, 90.0, rotation=0.0, layer_id=lay2.id),
    ])

    # Stairs from Level 1 to Level 2
    canvas.stairs.append(
        Stair(
            layer_id=lay1.id,
            start_point=(40.0, 80.0),
            direction_angle=0.0,
            start_level_id=lv1.id,
            end_level_id=lv2.id,
            stair_type="L-shaped",
            width=38.0,
            total_rise=106.0,
            num_steps=14,
            tread_depth=10.5,
            total_run=136.5,
            landing_depth=38.0,
            turn_direction="right",
        )
    )

    # Dimensions, Chains, Text, Polylines & Blueprint
    canvas.dimensions.append(Dimension(start=(0.0, 0.0), end=(240.0, 0.0), offset=24.0, layer_id=lay1.id))
    canvas.dimension_chains.append(
        DimensionChain(points=[(0.0, 180.0), (120.0, 180.0), (240.0, 180.0)], offset=-20.0, layer_id=lay1.id)
    )
    canvas.texts.append(Text(x=120.0, y=90.0, content="NOTE A", font_size=14.0, rotation=15.0, layer_id=lay1.id))
    pl_seg = Polyline(start=(10.0, 10.0), end=(50.0, 50.0), layer_id=lay1.id, color=(0.8, 0.1, 0.1))
    pl_seg.style = "dashed"
    canvas.polyline_sets.append([pl_seg])
    canvas.blueprints.append(
        BackgroundImage(
            x=12.0, y=24.0, scale_x=0.5, scale_y=0.5, level_id=lv1.id, image_data=_TINY_PNG
        )
    )

    sh3d_path = tmp_path / "roundtrip.sh3d"
    nbytes = export_sh3d(canvas, sh3d_path)
    assert nbytes > 0 and sh3d_path.is_file()

    with zipfile.ZipFile(sh3d_path, "r") as zf:
        names = set(zf.namelist())
        assert "Home.xml" in names
        assert "models/unit_door.obj" in names
        assert "models/unit_window.obj" in names
        assert "models/unit_box.obj" in names
        assert "models/unit_stair.obj" in names
        assert any(n.startswith("images/blueprint_") for n in names)

    imported = import_sh3d(str(sh3d_path))
    restored = _make_canvas()
    apply_sh3d_import_to_canvas(imported, restored)

    assert len(restored.levels) == 2
    assert math.isclose(restored.north_angle, 42.5, abs_tol=0.1)

    flat_walls = [w for ws in restored.wall_sets for w in ws]
    assert len(flat_walls) == 6
    sloped = [w for w in flat_walls if abs(w.height - w.height_at_end) > 1.0]
    assert len(sloped) == 1
    assert {round(sloped[0].height), round(sloped[0].height_at_end)} == {96, 132}
    assert sloped[0].left_color is not None or sloped[0].right_color is not None
    assert sloped[0].left_baseboard or sloped[0].right_baseboard

    curved = [w for w in flat_walls if w.is_curved]
    assert len(curved) == 1
    rt_mid = arc_wall_point(curved[0], 0.5)
    assert math.hypot(rt_mid[0] - orig_curve_mid[0], rt_mid[1] - orig_curve_mid[1]) < 0.25

    assert len(restored.rooms) == 2
    rm_by_name = {r.name: r for r in restored.rooms}
    assert rm_by_name["Main Hall"].room_number == "101"
    assert rm_by_name["Main Hall"].floor_pattern == "wood_plank"
    assert rm_by_name["Main Hall"].show_perimeter is True

    assert len(restored.doors) == 3
    door_types = {d.door_type for _w, d, _r in restored.doors}
    assert door_types == {"pocket", "double", "garage"}
    pocket = next(d for _w, d, _r in restored.doors if d.door_type == "pocket")
    assert pocket.swing == "right"

    assert len(restored.windows) == 2
    win_types = {win.window_type for _w, win, _r in restored.windows}
    assert win_types == {"fixed", "double-hung"}
    # Level 2 window must attach to Level 2 layer, not Level 1
    lv2_lay_id = restored.layers[1].id
    dh_wall, _dh_win, _dh_r = next(item for item in restored.windows if item[1].window_type == "double-hung")
    assert dh_wall.layer_id == lv2_lay_id

    assert len(restored.fixtures) == 5
    fx_syms = {f.symbol_type for f in restored.fixtures}
    assert fx_syms == {"refrigerator", "sink_base_cabinet", "toilet", "sofa", "bed_queen"}
    sofa = next(f for f in restored.fixtures if f.symbol_type == "sofa")
    assert math.isclose(sofa.rotation, 45.0, abs_tol=0.1)

    assert len(restored.stairs) == 1
    assert restored.stairs[0].stair_type == "L-shaped"
    assert restored.stairs[0].turn_direction == "right"
    # Upper room automatically received stair hole(s) via sync_stair_holes
    loft_holes = rm_by_name["Upper Loft"].holes
    assert len(loft_holes) >= 1
    assert all(h.source_id.startswith("stair:") for h in loft_holes)

    # 1 Dimension + 2 DimensionChain segments = 3 dimensionLine elements
    assert len(restored.dimensions) == 3
    assert len(restored.texts) == 1
    assert restored.texts[0].content == "NOTE A"
    assert len(restored.polyline_sets) == 1
    assert restored.polyline_sets[0][0].style == "dashed"
    assert len(restored.blueprints) == 1
    assert restored.blueprints[0].image_data == _TINY_PNG


def test_import_native_sh3d_without_estisketch_properties(tmp_path: Path) -> None:
    """Verify native Sweet Home 3D XML without estisketch:* metadata imports cleanly."""
    native_xml = """<?xml version="1.0" encoding="UTF-8"?>
<home version="7" wallHeight="243.84">
  <level id="lvl0" name="Ground" elevation="0" floorThickness="25" height="243.84"/>
  <compass x="0" y="0" diameter="100" northDirection="0.52359877" visible="true"/>
  <wall id="nw1" xStart="0" yStart="0" xEnd="500" yEnd="0" thickness="15" height="243.84"
        level="lvl0" leftSideColor="#FF336699" rightSideColor="#FFEFEFEF">
    <leftSideBaseboard thickness="1.5" height="10"/>
  </wall>
  <wall id="nw2" xStart="500" yStart="0" xEnd="500" yEnd="400" thickness="15" height="243.84" level="lvl0"/>
  <wall id="nw3" xStart="500" yStart="400" xEnd="0" yEnd="400" thickness="15" height="243.84" level="lvl0"/>
  <wall id="nw4" xStart="0" yStart="400" xEnd="0" yEnd="0" thickness="15" height="243.84" level="lvl0"/>
  <room id="nr1" name="Living" level="lvl0" nameVisible="true" areaVisible="false">
    <point x="0" y="0"/><point x="500" y="0"/><point x="500" y="400"/><point x="0" y="400"/>
  </room>
  <doorOrWindow id="nd1" name="Double French Door" x="250" y="0" width="150" depth="15" height="205" modelMirrored="true" level="lvl0"/>
  <doorOrWindow id="ng1" name="Garage Door" x="500" y="200" width="240" depth="15" height="213" level="lvl0"/>
  <doorOrWindow id="nw_win" name="Fixed Window" x="250" y="400" width="120" depth="15" height="100" level="lvl0"/>
  <pieceOfFurniture id="nf1" name="WC Toilet" x="60" y="60" width="45" depth="70" height="75" angle="1.5707963" level="lvl0"/>
  <pieceOfFurniture id="nf2" name="Refrigerator" x="120" y="60" width="90" depth="80" height="180" level="lvl0"/>
  <pieceOfFurniture id="nf3" name="Bathtub" x="200" y="60" width="152" depth="76" height="55" level="lvl0"/>
  <pieceOfFurniture id="nf4" name="Queen Bed" x="300" y="200" width="152" depth="203" height="60" level="lvl0"/>
  <pieceOfFurniture id="nf5" name="Sofa" x="120" y="250" width="210" depth="90" height="80" level="lvl0"/>
  <pieceOfFurniture id="nf6" name="Kitchen Sink" x="180" y="340" width="84" depth="56" height="25" level="lvl0"/>
  <pieceOfFurniture id="nst1" name="Wooden Staircase" x="400" y="300" width="100" depth="260" height="270" angle="0" staircaseCutOutShape="M0,0 v1 h1 v-1 z" level="lvl0"/>
  <dimensionLine id="ndim1" xStart="0" yStart="0" xEnd="500" yEnd="0" offset="-40" level="lvl0"/>
  <label id="nlbl1" x="250" y="200" angle="0" level="lvl0"><text>Main Area</text><textStyle fontSize="24"/></label>
  <polyline id="npl1" dashStyle="DASH" closedPath="true" color="#FF112233" level="lvl0">
    <point x="50" y="50"/><point x="150" y="50"/><point x="150" y="150"/>
  </polyline>
</home>"""
    sh3d_file = tmp_path / "native.sh3d"
    with zipfile.ZipFile(sh3d_file, "w") as zf:
        zf.writestr("Home.xml", native_xml)

    imported = import_sh3d(str(sh3d_file))
    assert math.isclose(imported["north_angle"], 30.0, abs_tol=0.1)  # type: ignore[arg-type]
    assert len(imported["wall_sets"]) == 1  # type: ignore[arg-type]
    assert len(imported["rooms"]) == 1  # type: ignore[arg-type]
    assert imported["rooms"][0].show_area is False  # type: ignore[index]

    doors = imported["doors"]  # type: ignore[assignment]
    assert len(doors) == 2
    assert {d.door_type for _w, d, _r in doors} == {"double", "garage"}
    french = next(d for _w, d, _r in doors if d.door_type == "double")
    assert french.swing == "right"

    windows = imported["windows"]  # type: ignore[assignment]
    assert len(windows) == 1
    assert windows[0][1].window_type == "fixed"  # type: ignore[index]

    fixtures = imported["fixtures"]  # type: ignore[assignment]
    assert [f.symbol_type for f in fixtures] == [
        "toilet",
        "refrigerator",
        "bathtub",
        "bed_queen",
        "sofa",
        "kitchen_sink_single",
    ]
    assert math.isclose(fixtures[0].rotation, 90.0, abs_tol=0.1)
    assert len(imported["stairs"]) == 1  # type: ignore[arg-type]
    assert len(imported["dimensions"]) == 1  # type: ignore[arg-type]
    assert imported["texts"][0].content == "Main Area"  # type: ignore[index]
    # closedPath="true" with 3 points creates 3 closed polyline segments
    assert len(imported["polyline_sets"][0]) == 3  # type: ignore[index]
    assert imported["polyline_sets"][0][0].style == "dashed"  # type: ignore[index]


def test_demo_house2_sh3d_round_trip(tmp_path: Path) -> None:
    repo_root = Path(__file__).resolve().parent.parent
    house2 = (
        repo_root / "tests" / "fixtures" / "house2_two_story_3bed_2bath_garage_1800sqft.xml"
    )
    src_canvas = _make_canvas()
    open_project(src_canvas, str(house2))

    out_sh3d = tmp_path / "house2.sh3d"
    assert export_sh3d(src_canvas, out_sh3d) > 0

    imported = import_sh3d(str(out_sh3d))
    dst_canvas = _make_canvas()
    apply_sh3d_import_to_canvas(imported, dst_canvas)

    assert len(dst_canvas.levels) == len(src_canvas.levels) == 2
    assert sum(len(ws) for ws in dst_canvas.wall_sets) == sum(len(ws) for ws in src_canvas.wall_sets)
    assert len(dst_canvas.rooms) == len(src_canvas.rooms)
    assert len(dst_canvas.doors) == len(src_canvas.doors)
    assert len(dst_canvas.windows) == len(src_canvas.windows)
    assert len(dst_canvas.fixtures) == len(src_canvas.fixtures)
    assert len(dst_canvas.stairs) == len(src_canvas.stairs)
