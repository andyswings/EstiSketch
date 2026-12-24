import math
import os
import stat
from types import SimpleNamespace

import pytest

from EstiSketch import config
from EstiSketch.Canvas import canvas_area
from EstiSketch.blender_bridge import estisketch_to_hb5 as bridge
from EstiSketch.blender_bridge import launcher
from EstiSketch.components import Wall
from EstiSketch.geometry.arc_wall import arc_wall_point
from EstiSketch.project_io import open_project, save_project


PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
SIMPLE_HOUSE_XML = os.path.join(PROJECT_ROOT, "tests", "fixtures", "simple_house.xml")


def test_parse_simple_house_xml():
    proj = bridge.parse_estisketch_xml(SIMPLE_HOUSE_XML)

    assert len(proj.levels) == 1
    assert proj.levels[0].name == "Level 1"
    assert proj.levels[0].elevation == pytest.approx(0.0)

    # 6 walls, including sloped gable walls (96" -> 144")
    assert len(proj.walls) == 6
    sloped = [w for w in proj.walls if abs(w.height - w.height_at_end) > 0.01]
    assert len(sloped) == 4
    assert max(w.height_at_end for w in proj.walls) == pytest.approx(144.0)

    # 1 room slab
    assert len(proj.rooms) == 1
    assert proj.rooms[0].is_slab is True
    assert proj.rooms[0].slab_thickness == pytest.approx(4.0)
    assert len(proj.rooms[0].points) == 6

    # simple_house.xml has 1 valid door (the other has set_index=-1) and
    # 4 valid windows (two others have set_index=-1)
    assert len(proj.doors) == 1
    assert proj.doors[0].wall_index == 5
    assert len(proj.windows) == 4


def test_coordinate_transform_y_flip_and_centering():
    proj = bridge.parse_estisketch_xml(SIMPLE_HOUSE_XML)
    cx, cy = bridge.compute_plan_center(proj)

    x0, y0 = bridge.inches_to_blender_xy(cx, cy, cx, cy)
    assert (x0, y0) == (0.0, 0.0)

    # EstiSketch +Y (down) maps to Blender -Y
    x1, y1 = bridge.inches_to_blender_xy(cx + 10.0, cy + 10.0, cx, cy)
    assert x1 == pytest.approx(10.0 * bridge.INCH_TO_M)
    assert y1 == pytest.approx(-10.0 * bridge.INCH_TO_M)


def test_compute_opening_local_x_clamps_within_wall():
    assert bridge.compute_opening_local_x(0.05, 3.0, 0.9) == pytest.approx(0.0)
    assert bridge.compute_opening_local_x(0.5, 4.0, 1.0) == pytest.approx(1.5)
    assert bridge.compute_opening_local_x(0.99, 3.0, 0.9) == pytest.approx(2.1)


def test_tessellate_curved_wall_points():
    pts = bridge.tessellate_curved_wall_points(
        start=(100.0, 0.0),
        end=(0.0, 100.0),
        arc_center=(0.0, 0.0),
        arc_radius=100.0,
        max_seg_deg=15.0,
    )
    assert len(pts) >= 7
    assert pts[0] == (100.0, 0.0)
    assert pts[-1] == (0.0, 100.0)
    for x, y in pts:
        assert math.hypot(x, y) == pytest.approx(100.0, rel=1e-6)


def test_tessellate_curved_wall_points_semicircle_direction():
    """180-degree arcs in 3D tessellation must match 2D arc_wall_point in both sweep directions."""
    center = (432.0, 156.0)
    radius = 96.0
    for start, end in (
        ((432.0, 60.0), (432.0, 252.0)),
        ((432.0, 252.0), (432.0, 60.0)),
    ):
        wall = Wall(
            start=start,
            end=end,
            width=6.0,
            height=96.0,
            is_curved=True,
            arc_center=center,
            arc_radius=radius,
        )
        mid_2d = arc_wall_point(wall, 0.5)
        assert mid_2d == pytest.approx((528.0, 156.0), abs=1e-6)

        pts = bridge.tessellate_curved_wall_points(
            start=start,
            end=end,
            arc_center=center,
            arc_radius=radius,
        )
        # Odd segment counts place the chord midpoint of the center segment at t=0.5.
        sample_pts = list(pts) + [
            ((a[0] + b[0]) * 0.5, (a[1] + b[1]) * 0.5)
            for a, b in zip(pts[:-1], pts[1:])
        ]
        min_dist = min(math.hypot(x - mid_2d[0], y - mid_2d[1]) for x, y in sample_pts)
        assert min_dist < 1.0


def test_find_blender_executable_configured_path(tmp_path):
    fake_bin = tmp_path / "blender"
    fake_bin.write_text("#!/bin/sh\nexit 0\n")
    fake_bin.chmod(fake_bin.stat().st_mode | stat.S_IXUSR)

    assert launcher.find_blender_executable(str(fake_bin)) == str(fake_bin)
    assert os.path.isfile(launcher.get_bridge_script_path())


DEMO_DIR = os.path.join(PROJECT_ROOT, "tests", "fixtures")


def test_solve_roof_simple_house_legacy_gable():
    proj = bridge.parse_estisketch_xml(SIMPLE_HOUSE_XML)
    assert len(proj.roofs) == 1
    roof = proj.roofs[0]
    assert roof.roof_type == "gable"
    assert roof.ridge_lines == []

    solved = bridge.solve_roof_3d(roof, proj)
    assert len(solved.facets) == 2
    zs = [v[2] for f in solved.facets for v in f.vertices_3d]
    assert max(zs) == pytest.approx(143.09, abs=0.25)
    assert min(zs) == pytest.approx(87.08, abs=0.25)
    # Gable walls in simple_house.xml are already sloped (96 -> 144), so no infill
    assert len(solved.gable_infills) == 0


def test_solve_roof_house1_gable():
    xml_path = os.path.join(DEMO_DIR, "house1_gable_2bed_1_5bath_1200sqft.xml")
    proj = bridge.parse_estisketch_xml(xml_path)
    assert len(proj.roofs) == 1
    solved = bridge.solve_roof_3d(proj.roofs[0], proj)
    assert len(solved.facets) == 2
    zs = [v[2] for f in solved.facets for v in f.vertices_3d]
    assert max(zs) == pytest.approx(186.0, abs=0.25)
    assert min(zs) == pytest.approx(85.5, abs=0.25)
    assert len(solved.gable_infills) == 2


def test_solve_roof_house2_two_story_and_garage():
    xml_path = os.path.join(DEMO_DIR, "house2_two_story_3bed_2bath_garage_1800sqft.xml")
    proj = bridge.parse_estisketch_xml(xml_path)
    assert len(proj.levels) == 2
    assert proj.levels[0].floor_thickness == pytest.approx(10.0)
    assert proj.levels[1].floor_thickness == pytest.approx(10.0)
    assert len(proj.roofs) == 2

    garage_roof = next(r for r in proj.roofs if r.roof_type == "gable")
    hip_roof = next(r for r in proj.roofs if r.roof_type == "hip")

    solved_gar = bridge.solve_roof_3d(garage_roof, proj)
    assert len(solved_gar.facets) == 2
    # West garage gable wall sits under Level 2 East wall, so only 1 infill on East
    assert len(solved_gar.gable_infills) == 1

    solved_hip = bridge.solve_roof_3d(hip_roof, proj)
    assert len(solved_hip.facets) == 4
    hip_zs = [v[2] for f in solved_hip.facets for v in f.vertices_3d]
    assert max(hip_zs) == pytest.approx(283.0, abs=0.25)
    assert len(solved_hip.gable_infills) == 0


def test_solve_roof_house3_l_shape_watertight():
    xml_path = os.path.join(DEMO_DIR, "house3_l_shape_2bed_2bath_office_1500sqft.xml")
    proj = bridge.parse_estisketch_xml(xml_path)
    assert len(proj.roofs) == 1
    assert proj.roofs[0].material == "standing_seam_metal"

    solved = bridge.solve_roof_3d(proj.roofs[0], proj)
    assert len(solved.facets) == 4
    assert len(solved.gable_infills) == 2

    # Verify watertight seams: every shared (x, y) coordinate has identical z across facets
    z_by_xy = {}
    for facet in solved.facets:
        for x, y, z in facet.vertices_3d:
            key = (round(x, 3), round(y, 3))
            if key in z_by_xy:
                assert z == pytest.approx(z_by_xy[key], abs=1e-4)
            else:
                z_by_xy[key] = z


def test_house2_stairs_cutouts_transform_and_railings():
    xml_path = os.path.join(DEMO_DIR, "house2_two_story_3bed_2bath_garage_1800sqft.xml")
    proj = bridge.parse_estisketch_xml(xml_path)
    assert len(proj.stairs) == 1
    st = proj.stairs[0]
    assert st.stair_type == "u-shaped"
    assert st.start_point == pytest.approx((304.0, 300.0))

    cutouts = bridge.compute_room_hole_cutouts(proj)
    upper_hall = next(r for r in proj.rooms if r.name == "Upper Hall")
    foyer = next(r for r in proj.rooms if r.name == "Foyer & Stair Hall")

    assert any(c.cuts_floor and not c.cuts_ceiling for c in cutouts[upper_hall.identifier])
    assert any(c.cuts_ceiling and not c.cuts_floor for c in cutouts[foyer.identifier])

    cx, cy = bridge.compute_plan_center(proj)
    loc, rot_z = bridge.compute_hb5_stair_transform(st, 0.0, cx, cy)
    sx_m, sy_m = bridge.inches_to_blender_xy(304.0, 300.0, cx, cy)
    assert loc[0] == pytest.approx(sx_m, abs=1e-5)
    assert loc[1] == pytest.approx(sy_m + (st.width * bridge.INCH_TO_M) / 2.0, abs=1e-5)
    assert loc[2] == pytest.approx(0.0)
    assert rot_z == pytest.approx(-math.pi / 2.0)

    rails = bridge.compute_stair_railing_paths_3d(st, 0.0)
    assert len(rails) == 2
    assert rails[0][0][2] == pytest.approx(0.0)
    assert rails[0][-1][2] == pytest.approx(106.0)


def test_synthetic_stairs_and_floor_opening_cutouts(tmp_path):
    xml_content = """<?xml version='1.0' encoding='utf-8'?>
<Project window_width="800" window_height="600" cut_lower_ceiling_under_stairs="False">
  <Levels>
    <Level id="lvl1" name="Level 1" elevation="0.0" height="96.0" floor_thickness="10.0" />
    <Level id="lvl2" name="Level 2" elevation="106.0" height="96.0" floor_thickness="10.0" />
  </Levels>
  <Layers>
    <Layer id="lay1" name="L1" visible="True" locked="False" opacity="1.0" level_id="lvl1" />
    <Layer id="lay2" name="L2" visible="True" locked="False" opacity="1.0" level_id="lvl2" />
  </Layers>
  <Rooms>
    <Room identifier="r1"><Points><Point x="0" y="0"/><Point x="400" y="0"/><Point x="400" y="400"/><Point x="0" y="400"/></Points><Height>96</Height><Name>Lower</Name><LayerId>lay1</LayerId></Room>
    <Room identifier="r2"><Points><Point x="0" y="0"/><Point x="400" y="0"/><Point x="400" y="400"/><Point x="0" y="400"/></Points><Height>96</Height><Name>Upper</Name><LayerId>lay2</LayerId></Room>
  </Rooms>
  <FloorOpenings>
    <FloorOpening identifier="fo1" opening_type="atrium" ceiling_only="False" layer_id="lay2">
      <Points><Point x="20" y="20"/><Point x="100" y="20"/><Point x="100" y="100"/><Point x="20" y="100"/></Points>
    </FloorOpening>
  </FloorOpenings>
  <Stairs>
    <Stair identifier="st_lflat" layer_id="lay1" start_x="150" start_y="60" direction_angle="0.0" start_level_id="lvl1" end_level_id="lvl2" stair_type="L-shaped" width="36" total_rise="106" riser_height="7.57" num_steps="14" tread_depth="10.5" total_run="136.5" has_left_rail="True" has_right_rail="True" rail_height="36" turn_direction="left" landing_depth="36" steps_before_landing="7" winder_count="0" opening_clearance="0" />
    <Stair identifier="st_lwind" layer_id="lay1" start_x="150" start_y="180" direction_angle="0.0" start_level_id="lvl1" end_level_id="lvl2" stair_type="L-shaped" width="36" total_rise="106" riser_height="7.57" num_steps="14" tread_depth="10.5" total_run="136.5" has_left_rail="True" has_right_rail="True" rail_height="36" turn_direction="right" landing_depth="36" steps_before_landing="5" winder_count="3" opening_clearance="0" />
    <Stair identifier="st_u" layer_id="lay1" start_x="280" start_y="180" direction_angle="0.0" start_level_id="lvl1" end_level_id="lvl2" stair_type="U-shaped" width="36" total_rise="106" riser_height="7.57" num_steps="14" tread_depth="10.5" total_run="136.5" has_left_rail="True" has_right_rail="True" rail_height="36" turn_direction="left" landing_depth="36" steps_before_landing="7" winder_count="0" opening_clearance="0" />
    <Stair identifier="st_sp" layer_id="lay1" start_x="320" start_y="320" direction_angle="0.0" start_level_id="lvl1" end_level_id="lvl2" stair_type="spiral" width="32" total_rise="106" riser_height="7.57" num_steps="14" tread_depth="10.5" total_run="100" has_left_rail="True" has_right_rail="True" rail_height="36" turn_direction="left" inner_radius="6" rotation_degrees="270" />
  </Stairs>
</Project>
"""
    xml_file = tmp_path / "stairs_and_atrium.xml"
    xml_file.write_text(xml_content, encoding="utf-8")

    proj = bridge.parse_estisketch_xml(str(xml_file))
    assert len(proj.stairs) == 4
    assert len(proj.floor_openings) == 1
    assert proj.stairs[1].winder_count == 3
    assert proj.stairs[3].inner_radius == pytest.approx(6.0)
    assert proj.stairs[3].rotation_degrees == pytest.approx(270.0)

    cutouts = bridge.compute_room_hole_cutouts(proj)
    assert any(c.source_id == "opening:fo1" and c.cuts_floor for c in cutouts["r2"])
    assert any(c.source_id == "opening:fo1" and c.cuts_ceiling for c in cutouts["r1"])
    assert any(c.source_id == "stair:st_sp" and c.cuts_floor for c in cutouts["r2"])

    for st in proj.stairs:
        rails = bridge.compute_stair_railing_paths_3d(st, 0.0)
        assert len(rails) == 2
        assert rails[0][0][2] == pytest.approx(0.0)
        assert rails[0][-1][2] == pytest.approx(106.0)


@pytest.mark.parametrize(
    "filename,expected_count",
    [
        ("house1_gable_2bed_1_5bath_1200sqft.xml", 49),
        ("house2_two_story_3bed_2bath_garage_1800sqft.xml", 56),
        ("house3_l_shape_2bed_2bath_office_1500sqft.xml", 53),
    ],
)
def test_parse_demo_house_fixtures(filename, expected_count):
    proj = bridge.parse_estisketch_xml(os.path.join(DEMO_DIR, filename))
    assert len(proj.fixtures) == expected_count
    cats = {fx.category for fx in proj.fixtures}
    assert {"kitchen_cabinet", "kitchen_appliance", "bathroom_fixture", "living_furniture", "bedroom_furniture"}.issubset(cats)
    assert any(fx.has_countertop for fx in proj.fixtures)


def test_compute_hb5_fixture_transform_rotations_and_z():
    # Base cabinet 36"x24" centered at (100, 50) on a 106" level, elevation=0
    for rot_deg, exp_bl in [
        (0.0, (82.0, 38.0)),
        (90.0, (112.0, 32.0)),
        (180.0, (118.0, 62.0)),
        (270.0, (88.0, 68.0)),
    ]:
        fx = bridge.ParsedFixture(
            identifier="fx1",
            symbol_type="base_cabinet",
            category="kitchen_cabinet",
            level_id="lvl2",
            layer_id="lay2",
            x=100.0,
            y=50.0,
            width=36.0,
            depth=24.0,
            height=34.5,
            rotation=rot_deg,
            elevation=0.0,
            mount_surface="auto",
            has_countertop=True,
            countertop_overhang=1.5,
            countertop_thickness=1.5,
            countertop_material="quartz",
            has_backsplash=True,
            door_swing="left",
        )
        loc, rot_z = bridge.compute_hb5_fixture_transform(fx, 106.0, 100.0, 50.0)
        ex, ey = bridge.inches_to_blender_xy(exp_bl[0], exp_bl[1], 100.0, 50.0)
        assert loc[0] == pytest.approx(ex, abs=1e-5)
        assert loc[1] == pytest.approx(ey, abs=1e-5)
        assert loc[2] == pytest.approx(106.0 * bridge.INCH_TO_M, abs=1e-5)
        assert rot_z == pytest.approx(-math.radians(rot_deg), abs=1e-5)


def test_curved_wall_xml_roundtrip_and_bridge_parse(tmp_path):
    cfg = SimpleNamespace(**config.DEFAULT_SETTINGS)
    canvas = canvas_area.create_canvas_area(cfg)
    curved = Wall(
        (0.0, 0.0),
        (120.0, 120.0),
        width=6.0,
        height=96.0,
        exterior_wall=True,
        identifier="wall-curved-1",
        layer_id=canvas.active_layer_id,
        is_curved=True,
        arc_center=(0.0, 120.0),
        arc_radius=120.0,
    )
    curved.left_finish = "Painted Drywall"
    curved.right_finish = "Brick"
    curved.left_color = (0.85, 0.82, 0.78)
    curved.left_baseboard = True
    curved.footer = True
    canvas.wall_sets = [[curved]]

    out_xml = str(tmp_path / "curved.xml")
    save_project(canvas, 1280, 720, out_xml)

    canvas2 = canvas_area.create_canvas_area(cfg)
    open_project(canvas2, out_xml)
    loaded = canvas2.wall_sets[0][0]
    assert loaded.is_curved is True
    assert loaded.arc_center == pytest.approx((0.0, 120.0))
    assert loaded.arc_radius == pytest.approx(120.0)

    proj = bridge.parse_estisketch_xml(out_xml)
    assert len(proj.walls) == 1
    pw = proj.walls[0]
    assert pw.is_curved is True
    assert pw.arc_center == pytest.approx((0.0, 120.0))
    assert pw.arc_radius == pytest.approx(120.0)
    assert pw.left_finish == "Painted Drywall"
    assert pw.right_finish == "Brick"
    assert pw.left_color is not None
    assert pw.left_color[0] == pytest.approx(0.85, abs=0.01)
    assert pw.left_baseboard is True
    assert pw.right_baseboard is False
    assert pw.footer is True


def test_parse_milestone4_fields_and_skipped_openings(tmp_path):
    xml_path = str(tmp_path / "m4_parse.xml")
    with open(xml_path, "w", encoding="utf-8") as fh:
        fh.write(
            '<Project north_angle="45.0">'
            '<Levels><Level id="l1" name="Level 1" elevation="0" height="96" floor_thickness="10"/></Levels>'
            '<Layers><Layer id="lay1" name="L1" visible="True" level_id="l1"/></Layers>'
            '<WallSets><WallSet>'
            '<Wall identifier="w1" visible="True"><Start x="0" y="0"/><End x="240" y="0"/>'
            '<Width>6</Width><Height>96</Height><LayerId>lay1</LayerId>'
            '<LeftFinish>Tile</LeftFinish><RightFinish>Stucco</RightFinish>'
            '<LeftColor>#336699</LeftColor><LeftBaseboard>True</LeftBaseboard>'
            '<Footer>True</Footer><FooterLeftOffset>8</FooterLeftOffset><FooterRightOffset>4</FooterRightOffset>'
            '<FooterDepth>12</FooterDepth><Symbolic>False</Symbolic></Wall>'
            '<Wall identifier="w_foot" visible="True"><Start x="0" y="120"/><End x="240" y="120"/>'
            '<Width>8</Width><Height>96</Height><LayerId>lay1</LayerId>'
            '<Footer>True</Footer><Symbolic>True</Symbolic></Wall>'
            '</WallSet></WallSets>'
            '<Rooms><Room identifier="r1" visible="True"><LayerId>lay1</LayerId>'
            '<Points><Point x="0" y="0"/><Point x="240" y="0"/><Point x="240" y="120"/><Point x="0" y="120"/></Points>'
            '<FloorType>Tile</FloorType><FloorPattern>tile_18</FloorPattern>'
            '<PatternRotation>45.0</PatternRotation><PatternScale>1.5</PatternScale>'
            '</Room></Rooms>'
            '<Doors><Door identifier="orphan_d"><WallReference set_index="-1" wall_index="-1"/></Door></Doors>'
            '<Windows><Window identifier="orphan_w"><WallReference set_index="0" wall_index="1"/></Window></Windows>'
            '</Project>'
        )

    proj = bridge.parse_estisketch_xml(xml_path)
    assert proj.north_angle == pytest.approx(45.0)
    assert len(proj.walls) == 2
    assert proj.walls[0].left_color == pytest.approx((0x33 / 255.0, 0x66 / 255.0, 0x99 / 255.0))
    assert proj.walls[0].footer_depth == pytest.approx(12.0)
    assert proj.walls[1].symbolic is True
    assert proj.walls[1].footer is True
    assert proj.rooms[0].floor_pattern == "tile_18"
    assert proj.rooms[0].pattern_rotation == pytest.approx(45.0)
    assert proj.rooms[0].pattern_scale == pytest.approx(1.5)
    assert len(proj.skipped_openings) == 2


def test_milestone4_pure_python_helpers():
    e0 = bridge.compute_sun_rotation_euler(0.0)
    e90 = bridge.compute_sun_rotation_euler(90.0)
    assert math.degrees(e0[2] - e90[2]) == pytest.approx(90.0)

    # 24" awning on 96" wall aligns top at 80" -> sill at 56"
    sill_24 = bridge.compute_window_sill_height_m(24.0 * bridge.INCH_TO_M, 96.0 * bridge.INCH_TO_M)
    assert sill_24 / bridge.INCH_TO_M == pytest.approx(56.0, abs=0.01)

    # 48" double-hung on 96" wall aligns top at 80" -> sill at 32"
    sill_48 = bridge.compute_window_sill_height_m(48.0 * bridge.INCH_TO_M, 96.0 * bridge.INCH_TO_M)
    assert sill_48 / bridge.INCH_TO_M == pytest.approx(32.0, abs=0.01)

    spans = bridge.compute_baseboard_spans(5.0, [(1.0, 1.9), (3.5, 4.4)])
    assert len(spans) == 3
    assert spans[0] == pytest.approx((0.0, 1.0))
    assert spans[1] == pytest.approx((1.9, 3.5))
    assert spans[2] == pytest.approx((4.4, 5.0))

    seg_idx, local_r = bridge.resolve_curved_wall_segment([1.0, 2.0, 1.0], 0.5)
    assert seg_idx == 1
    assert local_r == pytest.approx(0.5)


def _parsed_wall(
    ident: str,
    wall_index: int,
    start: tuple[float, float],
    end: tuple[float, float],
    height: float = 96.0,
    height_at_end: float | None = None,
    level_id: str = "l1",
    width: float = 6.0,
) -> bridge.ParsedWall:
    return bridge.ParsedWall(
        identifier=ident,
        set_index=0,
        wall_index=wall_index,
        start=start,
        end=end,
        width=width,
        height=height,
        height_at_end=height if height_at_end is None else height_at_end,
        exterior_wall=True,
        level_id=level_id,
        layer_id="lay1",
    )


def test_resolve_opening_chain_single_wall():
    w = _parsed_wall("w1", 0, (0.0, 0.0), (120.0, 0.0))
    res = bridge.resolve_opening_chain_placement(w, 0.05, 36.0, [w])
    expected_x = bridge.compute_opening_local_x(
        0.05, 120.0 * bridge.INCH_TO_M, 36.0 * bridge.INCH_TO_M
    )
    assert res.x_local_m == pytest.approx(expected_x)
    assert res.width_m == pytest.approx(36.0 * bridge.INCH_TO_M)
    assert len(res.cuts) == 1
    assert res.cuts[0].wall is w
    assert res.cuts[0].x_start_m == pytest.approx(0.0)
    assert res.cuts[0].x_end_m == pytest.approx(36.0 * bridge.INCH_TO_M)
    assert res.cuts[0].same_direction is True


def test_resolve_opening_chain_straddles_split_same_direction():
    w1 = _parsed_wall("w1", 0, (0.0, 0.0), (100.0, 0.0))
    w2 = _parsed_wall("w2", 1, (100.0, 0.0), (200.0, 0.0))

    # Host is left wall at ratio=1.0, 48" wide -> spans [76", 124"]
    res_left = bridge.resolve_opening_chain_placement(w1, 1.0, 48.0, [w1, w2])
    assert res_left.x_local_m == pytest.approx(76.0 * bridge.INCH_TO_M)
    assert res_left.width_m == pytest.approx(48.0 * bridge.INCH_TO_M)
    assert len(res_left.cuts) == 2
    c1, c2 = res_left.cuts
    assert c1.wall is w1 and c1.same_direction is True
    assert c1.x_start_m == pytest.approx(76.0 * bridge.INCH_TO_M)
    assert c1.x_end_m == pytest.approx(100.0 * bridge.INCH_TO_M)
    assert c2.wall is w2 and c2.same_direction is True
    assert c2.x_start_m == pytest.approx(0.0)
    assert c2.x_end_m == pytest.approx(24.0 * bridge.INCH_TO_M)

    # Host is right wall at ratio=0.0, 48" wide -> x_local_m = -24" on right wall
    res_right = bridge.resolve_opening_chain_placement(w2, 0.0, 48.0, [w1, w2])
    assert res_right.x_local_m == pytest.approx(-24.0 * bridge.INCH_TO_M)
    assert res_right.width_m == pytest.approx(48.0 * bridge.INCH_TO_M)
    cuts_by_id = {c.wall.identifier: c for c in res_right.cuts}
    assert cuts_by_id["w1"].x_start_m == pytest.approx(76.0 * bridge.INCH_TO_M)
    assert cuts_by_id["w1"].x_end_m == pytest.approx(100.0 * bridge.INCH_TO_M)
    assert cuts_by_id["w2"].x_start_m == pytest.approx(0.0)
    assert cuts_by_id["w2"].x_end_m == pytest.approx(24.0 * bridge.INCH_TO_M)


def test_resolve_opening_chain_wider_than_single_segment():
    w1 = _parsed_wall("w1", 0, (0.0, 0.0), (60.0, 0.0))
    w2 = _parsed_wall("w2", 1, (60.0, 0.0), (120.0, 0.0))
    res = bridge.resolve_opening_chain_placement(w1, 1.0, 96.0, [w1, w2])
    assert res.width_m == pytest.approx(96.0 * bridge.INCH_TO_M)
    assert res.x_local_m == pytest.approx(12.0 * bridge.INCH_TO_M)
    assert len(res.cuts) == 2


def test_resolve_opening_chain_sloped_gable_height_interpolation():
    w1 = _parsed_wall("w1", 0, (0.0, 0.0), (100.0, 0.0), height=96.0, height_at_end=144.0)
    w2 = _parsed_wall("w2", 1, (100.0, 0.0), (200.0, 0.0), height=144.0, height_at_end=96.0)
    res = bridge.resolve_opening_chain_placement(w1, 1.0, 48.0, [w1, w2])
    # Span is [76", 124"]; lowest wall top on that span is at x=76" / 124":
    # 96 + (144 - 96) * 0.76 = 132.48"
    assert res.min_height_m == pytest.approx(132.48 * bridge.INCH_TO_M)


def test_resolve_opening_chain_reversed_neighbor_and_exclusions():
    w1 = _parsed_wall("w1", 0, (0.0, 0.0), (100.0, 0.0))
    w2_rev = _parsed_wall("w2", 1, (200.0, 0.0), (100.0, 0.0))
    corner = _parsed_wall("wc", 2, (200.0, 0.0), (200.0, 100.0))
    other_lvl = _parsed_wall("wl2", 3, (200.0, 0.0), (300.0, 0.0), level_id="l2")

    res = bridge.resolve_opening_chain_placement(
        w1, 1.0, 48.0, [w1, w2_rev, corner, other_lvl]
    )
    assert len(res.cuts) == 2
    cuts_by_id = {c.wall.identifier: c for c in res.cuts}
    assert cuts_by_id["w2"].same_direction is False
    # w2_rev runs from (200, 0) to (100, 0), so global [100", 124"] is local [76", 100"]
    assert cuts_by_id["w2"].x_start_m == pytest.approx(76.0 * bridge.INCH_TO_M)
    assert cuts_by_id["w2"].x_end_m == pytest.approx(100.0 * bridge.INCH_TO_M)

    # Clamps to outer ends of chain (0..200"), ignoring corner and other-level wall
    res_end = bridge.resolve_opening_chain_placement(
        w2_rev, 0.0, 48.0, [w1, w2_rev, corner, other_lvl]
    )
    # w2_rev ratio=0.0 is x=200"; clamping to chain keeps opening in [152", 200"] -> local [0", 48"]
    cuts_end = {c.wall.identifier: c for c in res_end.cuts}
    assert list(cuts_end.keys()) == ["w2"]
    assert cuts_end["w2"].x_start_m == pytest.approx(0.0)
    assert cuts_end["w2"].x_end_m == pytest.approx(48.0 * bridge.INCH_TO_M)


def test_resolve_opening_chain_cuts_parallel_overlapping_and_skips_distant():
    host = _parsed_wall("host", 0, (200.0, 0.0), (0.0, 0.0), width=6.0)
    furring_rev = _parsed_wall("furring", 1, (0.0, 1.0), (200.0, 1.0), width=3.5)
    distant = _parsed_wall("distant", 2, (0.0, 24.0), (200.0, 24.0), width=3.5)

    res = bridge.resolve_opening_chain_placement(
        host, 0.5, 36.0, [host, furring_rev, distant]
    )
    cuts_by_id = {c.wall.identifier: c for c in res.cuts}
    assert set(cuts_by_id.keys()) == {"host", "furring"}
    fur_cut = cuts_by_id["furring"]
    assert fur_cut.is_parallel_offset is True
    assert fur_cut.same_direction is False
    # Host opening centered on [0, 200] with width 36" -> [82", 118"] along both walls.
    assert fur_cut.x_start_m == pytest.approx(82.0 * bridge.INCH_TO_M)
    assert fur_cut.x_end_m == pytest.approx(118.0 * bridge.INCH_TO_M)


def test_compute_mitered_strip_polygons_rect_l_t_and_reversed():
    # 1. 4-wall rectangle with asymmetric footer offsets (-0.15, +0.30)
    rect = [
        bridge.StripSegment((0.0, 0.0), (4.0, 0.0), -0.15, 0.30),
        bridge.StripSegment((4.0, 0.0), (4.0, -3.0), -0.15, 0.30),
        bridge.StripSegment((4.0, -3.0), (0.0, -3.0), -0.15, 0.30),
        bridge.StripSegment((0.0, -3.0), (0.0, 0.0), -0.15, 0.30),
    ]
    polys = bridge.compute_mitered_strip_polygons(rect)
    assert len(polys) == 4
    # At corner (4.0, 0.0), seg 0 end and seg 1 start must meet at exact miter points
    assert polys[0][1] == pytest.approx(polys[1][0])
    assert polys[0][2] == pytest.approx(polys[1][3])
    assert polys[0][2] == pytest.approx((4.30, 0.30))
    assert polys[0][1] == pytest.approx((3.85, -0.15))

    # 2. L-shaped loop (6 corners including inside reflex corner)
    l_loop = [
        bridge.StripSegment((0.0, 0.0), (6.0, 0.0), -0.10, 0.25),
        bridge.StripSegment((6.0, 0.0), (6.0, -2.0), -0.10, 0.25),
        bridge.StripSegment((6.0, -2.0), (3.0, -2.0), -0.10, 0.25),
        bridge.StripSegment((3.0, -2.0), (3.0, -5.0), -0.10, 0.25),
        bridge.StripSegment((3.0, -5.0), (0.0, -5.0), -0.10, 0.25),
        bridge.StripSegment((0.0, -5.0), (0.0, 0.0), -0.10, 0.25),
    ]
    l_polys = bridge.compute_mitered_strip_polygons(l_loop)
    for i in range(6):
        nxt = (i + 1) % 6
        assert l_polys[i][1] == pytest.approx(l_polys[nxt][0])
        assert l_polys[i][2] == pytest.approx(l_polys[nxt][3])

    # 3. T-junction & duplicate coincident wall: continuous run stays square, stem stays square
    t_segs = [
        bridge.StripSegment((0.0, 0.0), (2.0, 0.0), -0.1, 0.2),
        bridge.StripSegment((2.0, 0.0), (5.0, 0.0), -0.1, 0.2),
        bridge.StripSegment((2.0, 0.0), (2.0, -3.0), -0.1, 0.2),
        bridge.StripSegment((2.0, 0.0), (2.0, -3.0), -0.1, 0.2),
    ]
    t_polys = bridge.compute_mitered_strip_polygons(t_segs)
    assert t_polys[0][1] == pytest.approx((2.0, -0.1))
    assert t_polys[2][0] == pytest.approx((1.9, 0.0))

    # 4. Reversed-direction L-corner (end-to-end)
    rev_l = [
        bridge.StripSegment((0.0, 0.0), (3.0, 0.0), -0.10, 0.25),
        bridge.StripSegment((3.0, -3.0), (3.0, 0.0), -0.25, 0.10),
    ]
    rev_polys = bridge.compute_mitered_strip_polygons(rev_l)
    assert rev_polys[0][2] == pytest.approx((3.25, 0.25))
    assert rev_polys[1][1] == pytest.approx((3.25, 0.25))
    assert rev_polys[0][1] == pytest.approx(rev_polys[1][2])


def test_orient_interior_wall_chains_flips_end_to_end_and_start_to_start():
    ext = _parsed_wall("ext0", 0, (0.0, 0.0), (300.0, 0.0))
    w_a = _parsed_wall("int_a", 0, (100.0, 0.0), (100.0, 120.0), height=96.0, height_at_end=108.0)
    w_a.set_index = 1
    w_a.exterior_wall = False
    w_a.left_finish = "Tile"
    w_a.right_finish = "Drywall"
    w_b = _parsed_wall("int_b", 1, (0.0, 120.0), (100.0, 120.0))
    w_b.set_index = 1
    w_b.exterior_wall = False
    w_b.left_finish = "Plaster"
    w_b.right_finish = "Drywall"

    door = bridge.ParsedDoor(
        identifier="d1",
        set_index=1,
        wall_index=1,
        ratio=0.25,
        door_type="single",
        width=36.0,
        height=80.0,
        swing="left",
        orientation="inswing",
        level_id="l1",
    )
    win = bridge.ParsedWindow(
        identifier="win1",
        set_index=1,
        wall_index=1,
        ratio=0.75,
        window_type="sliding",
        width=36.0,
        height=48.0,
        level_id="l1",
    )
    proj = bridge.ParsedProject(
        levels=[bridge.ParsedLevel("l1", "Level 1", 0.0, 96.0)],
        walls=[ext, w_a, w_b],
        doors=[door],
        windows=[win],
    )
    flipped = bridge.orient_interior_wall_chains(proj)
    assert flipped == 1
    assert ext.start == (0.0, 0.0) and ext.end == (300.0, 0.0)
    assert w_a.end == w_b.start
    assert w_b.left_finish == "Drywall"
    assert w_b.right_finish == "Plaster"
    assert door.ratio == pytest.approx(0.75)
    assert door.orientation == "outswing"
    assert door.swing == "right"
    assert win.ratio == pytest.approx(0.25)

    # Verify real House 2 interior L-corners orient head-to-tail
    house2_xml = os.path.join(
        DEMO_DIR, "house2_two_story_3bed_2bath_garage_1800sqft.xml"
    )
    h2 = bridge.parse_estisketch_xml(house2_xml)
    bridge.orient_interior_wall_chains(h2)
    by_sw = {(w.set_index, w.wall_index): w for w in h2.walls}
    assert by_sw[(2, 0)].end == by_sw[(2, 1)].start
    assert by_sw[(2, 2)].end == by_sw[(2, 3)].start or by_sw[(2, 3)].end == by_sw[(2, 2)].start


def test_compute_level_wall_miters_isolates_levels_and_miters_interior_l_corners():
    # 1. Equal-thickness 90-degree corner (CW in Blender XY) -> +45 / -45 deg
    entries = [
        ("A", (0.0, 0.0), (4.0, 0.0), 0.15, True),
        ("B", (4.0, 0.0), (4.0, -4.0), 0.15, True),
    ]
    miters = bridge.compute_level_wall_miters(entries)
    assert miters["A"][1] == pytest.approx(math.pi / 4.0)
    assert miters["B"][0] == pytest.approx(-math.pi / 4.0)

    # 2. Mixed-thickness 90-degree corner: outer corners must coincide
    ra, lb = bridge.solve_hb5_miter_angles(0.0, 0.20, -math.pi / 2.0, 0.10)
    assert math.tan(ra) * 0.20 == pytest.approx(0.10)
    assert math.tan(-lb) * 0.10 == pytest.approx(0.20)

    # 3. Collinear split walls get 0.0 at split joint; interior L-corner gets +-45 deg
    entries_split = [
        ("S1", (0.0, 0.0), (2.0, 0.0), 0.15, True),
        ("S2", (2.0, 0.0), (4.0, 0.0), 0.15, True),
        ("I1", (1.0, 0.0), (1.0, -2.0), 0.11, False),
        ("I2", (1.0, -2.0), (0.0, -2.0), 0.11, False),
    ]
    split_m = bridge.compute_level_wall_miters(entries_split)
    assert split_m["S1"][1] == pytest.approx(0.0)
    assert split_m["S2"][0] == pytest.approx(0.0)
    assert split_m["I1"][1] == pytest.approx(math.pi / 4.0)
    assert split_m["I2"][0] == pytest.approx(-math.pi / 4.0)
