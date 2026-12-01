"""Headless tests for architectural layout checks and interactive wall clamping."""
from __future__ import annotations

from types import SimpleNamespace

import gi

gi.require_version("Gtk", "4.0")

import pytest  # noqa: E402

from EstiSketch import config  # noqa: E402
from EstiSketch.Canvas.canvas_area import CanvasArea  # noqa: E402
from EstiSketch.Canvas.complex_roof import calculate_complex_roof_geometry  # noqa: E402
from EstiSketch.components import (  # noqa: E402
    Door,
    Fixture,
    FloorOpening,
    Hole,
    Layer,
    Level,
    Room,
    Stair,
    Wall,
    Window,
)
from EstiSketch.floor_plan_generator.builder import PlanCanvas  # noqa: E402
from EstiSketch.geometry.design_checks import (  # noqa: E402
    bathroom_clearance_violations,
    bathroom_enclosure_violations,
    bathtub_drain_wall_violations,
    clamp_fixture_out_of_walls,
    door_swing_direction_violations,
    fixture_door_violations,
    fixture_floor_cutout_violations,
    fixture_wall_violations,
    fixture_window_violations,
    kitchen_island_and_walkway_violations,
    kitchen_sink_window_violations,
    laundry_appliance_violations,
    opening_ingress_egress_violations,
    pocket_door_violations,
    primary_bath_access_violations,
    roof_pitch_into_wall_violations,
    room_access_violations,
    sink_and_vanity_clearance_violations,
    stair_landing_and_access_violations,
    validate_project_layout_detailed,
)
from EstiSketch.roof_components import Roof, RoofEdge  # noqa: E402
from EstiSketch.scene_ir.parsed import parse_estisketch_canvas  # noqa: E402
from EstiSketch.scene_ir.solvers import solve_roof_3d  # noqa: E402


def _room_box() -> list[Wall]:
    return [
        Wall((0.0, 0.0), (200.0, 0.0), 6.0, 96.0, exterior_wall=True, layer_id="l1"),
        Wall((200.0, 0.0), (200.0, 200.0), 6.0, 96.0, exterior_wall=True, layer_id="l1"),
        Wall((200.0, 200.0), (0.0, 200.0), 6.0, 96.0, exterior_wall=True, layer_id="l1"),
        Wall((0.0, 200.0), (0.0, 0.0), 6.0, 96.0, exterior_wall=True, layer_id="l1"),
    ]


def test_fixture_wall_violations_and_clamping() -> None:
    walls = _room_box()
    layer_map = {"l1": "lvl1"}

    # Flush inside east wall (x_in = 197", bed depth 75" rotated 90 -> center at 159.5")
    bed_ok = Fixture("bed_twin", x=159.5, y=40.0, width=39.0, depth=75.0, rotation=90.0, layer_id="l1")
    assert fixture_wall_violations([bed_ok], walls, layer_map) == []

    # Extending through east exterior wall
    bed_bad = Fixture("bed_twin", x=185.0, y=40.0, width=39.0, depth=75.0, rotation=90.0, layer_id="l1")
    viols = fixture_wall_violations([bed_bad], walls, layer_map)
    assert len(viols) == 1 and "exterior wall" in viols[0]

    # Clamping pushes it back inside flush with inner face (197 - 37.5 = 159.5)
    assert clamp_fixture_out_of_walls(bed_bad, walls, orig_pos=(150.0, 40.0)) is True
    assert bed_bad.x <= 159.5 + 1e-3
    assert fixture_wall_violations([bed_bad], walls, layer_map) == []

    # Dragging across an interior wall resolves to the destination side without resting in it
    int_wall = Wall((100.0, 0.0), (100.0, 200.0), 4.5, 96.0, exterior_wall=False, layer_id="l1")
    chair = Fixture("armchair", x=101.0, y=100.0, width=34.0, depth=34.0, rotation=0.0, layer_id="l1")
    assert clamp_fixture_out_of_walls(chair, [int_wall], orig_pos=(60.0, 100.0)) is True
    assert chair.x >= 100.0 + 2.25 + 17.0 - 1e-3
    assert fixture_wall_violations([chair], [int_wall], layer_map) == []


def test_canvas_fixture_preview_clamped_inside_exterior_wall() -> None:
    cfg = SimpleNamespace(**config.load_config())
    canvas = CanvasArea(cfg)
    lid = canvas.active_layer_id
    canvas.wall_sets.append([
        Wall((0.0, 0.0), (200.0, 0.0), 6.0, 96.0, exterior_wall=True, layer_id=lid),
        Wall((200.0, 0.0), (200.0, 200.0), 6.0, 96.0, exterior_wall=True, layer_id=lid),
        Wall((200.0, 200.0), (0.0, 200.0), 6.0, 96.0, exterior_wall=True, layer_id=lid),
        Wall((0.0, 200.0), (0.0, 0.0), 6.0, 96.0, exterior_wall=True, layer_id=lid),
    ])
    canvas.active_fixture_type = "bed_twin"
    canvas.active_fixture_rotation = 90.0
    ghost = canvas._build_fixture_preview(195.0, 50.0)
    assert fixture_wall_violations([ghost], canvas.wall_sets[0], {lid: canvas.active_level_id}) == []


def test_fixture_door_violations() -> None:
    w_s = Wall((0.0, 200.0), (200.0, 200.0), 6.0, 96.0, exterior_wall=True, layer_id="l1")
    # Tangent along w_s is +X, normal p = (0, +1); inswing is +p, outswing is -p (inside room)
    d_in = Door("single", 36.0, 80.0, swing="left", orientation="outswing", layer_id="l1")
    d_slide = Door("sliding", 72.0, 80.0, swing="left", orientation="inswing", layer_id="l1")
    layer_map = {"l1": "lvl1"}

    blocker = Fixture("dryer", x=100.0, y=180.0, width=27.0, depth=30.0, layer_id="l1")
    clear = Fixture("dryer", x=40.0, y=180.0, width=27.0, depth=30.0, layer_id="l1")

    assert len(fixture_door_violations([blocker], [(w_s, d_in, 0.5)], layer_map)) == 1
    assert fixture_door_violations([clear], [(w_s, d_in, 0.5)], layer_map) == []
    assert fixture_door_violations([blocker], [(w_s, d_slide, 0.5)], layer_map) == []


def test_stair_landing_flushness_and_accessibility_checks() -> None:
    lvl1 = Level(id="lvl1", name="Level 1", elevation=0.0, height=96.0, floor_thickness=10.0)
    lvl2 = Level(id="lvl2", name="Level 2", elevation=106.0, height=96.0, floor_thickness=10.0)
    layer_map = {"l1": "lvl1", "l2": "lvl2"}

    r1 = Room([(0.0, 0.0), (300.0, 0.0), (300.0, 300.0), (0.0, 300.0)], layer_id="l1")
    r2 = Room([(0.0, 0.0), (300.0, 0.0), (300.0, 300.0), (0.0, 300.0)], layer_id="l2")
    r2.holes = [Hole("stair:st1", [(98.0, 78.0), (222.0, 78.0), (222.0, 122.0), (98.0, 122.0)])]

    stair_ok = Stair(
        identifier="st1", layer_id="l1", start_point=(100.0, 100.0), direction_angle=0.0,
        start_level_id="lvl1", end_level_id="lvl2", stair_type="straight",
        width=36.0, total_rise=106.0, num_steps=14, tread_depth=10.0, total_run=120.0,
    )
    assert stair_landing_and_access_violations(
        [stair_ok], [], [r1, r2], [], [], [lvl1, lvl2], layer_map
    ) == []

    # 1. Total rise mismatch (not flush with 2nd story)
    stair_bad_rise = Stair(
        identifier="st1", layer_id="l1", start_point=(100.0, 100.0), direction_angle=0.0,
        start_level_id="lvl1", end_level_id="lvl2", stair_type="straight",
        width=36.0, total_rise=96.0, num_steps=14, tread_depth=10.0, total_run=120.0,
    )
    v_rise = stair_landing_and_access_violations(
        [stair_bad_rise], [], [r1, r2], [], [], [lvl1, lvl2], layer_map
    )
    assert any("not flush" in m for m in v_rise)

    # 2. Missing top landing: wall crosses directly across top step at x=230"
    w_top_block = Wall((230.0, 0.0), (230.0, 200.0), 4.5, 96.0, layer_id="l2")
    v_top = stair_landing_and_access_violations(
        [stair_ok], [w_top_block], [r1, r2], [], [], [lvl1, lvl2], layer_map
    )
    assert any("top landing" in m for m in v_top)

    # 3. Enclosed bottom landing (surrounded by walls with no door)
    enclosure = [
        Wall((62.0, 80.0), (100.0, 80.0), 4.5, 96.0, layer_id="l1"),
        Wall((62.0, 80.0), (62.0, 120.0), 4.5, 96.0, layer_id="l1"),
        Wall((62.0, 120.0), (100.0, 120.0), 4.5, 96.0, layer_id="l1"),
    ]
    v_enc = stair_landing_and_access_violations(
        [stair_ok], enclosure, [r1, r2], [], [], [lvl1, lvl2], layer_map
    )
    assert any("enclosed" in m for m in v_enc)

    # Adding a 36" door through the west enclosure wall makes the bottom landing accessible
    access_door = Door(
        "single", 36.0, 80.0, swing="left", orientation="outswing", layer_id="l1"
    )
    v_open = stair_landing_and_access_violations(
        [stair_ok], enclosure, [r1, r2], [(enclosure[1], access_door, 0.5)], [], [lvl1, lvl2],
        layer_map,
    )
    assert not any("enclosed" in m for m in v_open)


def test_pocket_door_and_properties_dock_width() -> None:
    from EstiSketch.Dialogs.properties_dock import DoorPropertiesWidget

    w = Wall((0.0, 0.0), (100.0, 0.0), 4.5, 96.0, layer_id="l1")
    layer_map = {"l1": "lvl1"}

    # 36" pocket door needs 74" total width -> at ratio 0.3 (x=30), left pocket goes to -26"
    pkt_bad = Door("pocket", 36.0, 80.0, swing="left", orientation="inswing", layer_id="l1")
    assert pocket_door_violations([(w, pkt_bad, 0.30)], [w], [], layer_map)

    # At ratio 0.7 (x=70), spans [14, 88] cleanly inside [0, 100]
    assert pocket_door_violations([(w, pkt_bad, 0.70)], [w], [], layer_map) == []

    # DoorPropertiesWidget displays 6' 2" (74") for 36" pocket door
    dpw = DoorPropertiesWidget()
    dpw.set_door((w, pkt_bad, 0.70))
    assert dpw.pocket_width_row.get_visible() is True
    assert '74"' in dpw.pocket_width_label.get_text()
    assert "6' 2\"" in dpw.pocket_width_label.get_text()


def test_bathroom_sink_tub_drain_and_laundry_checks() -> None:
    walls = _room_box()
    layer_map = {"l1": "lvl1"}
    bath = Room([(0.0, 0.0), (200.0, 0.0), (200.0, 200.0), (0.0, 200.0)], layer_id="l1")
    bath.name = "Full Bath"
    bath.room_type = "bathroom"
    entry = Door("single", 32.0, 80.0, swing="left", orientation="inswing", layer_id="l1")

    # 1. Bathroom door ingress blocked & toilet inside door swing
    toilet_in_swing = Fixture(
        "toilet", x=98.0, y=18.0, width=18.0, depth=28.0, rotation=0.0, layer_id="l1"
    )
    assert fixture_door_violations([toilet_in_swing], [(walls[0], entry, 0.5)], layer_map)
    assert bathroom_clearance_violations(
        [(walls[0], entry, 0.5)], [toilet_in_swing], [bath], walls, layer_map
    )

    # Toilet clear of door swing & with 21" front clearance passes
    toilet_ok = Fixture(
        "toilet", x=180.0, y=20.0, width=18.0, depth=28.0, rotation=0.0, layer_id="l1"
    )
    assert fixture_door_violations([toilet_ok], [(walls[0], entry, 0.5)], layer_map) == []
    assert bathroom_clearance_violations(
        [(walls[0], entry, 0.5)], [toilet_ok], [bath], walls, layer_map
    ) == []

    # 2. Vanity/sink 21" front clearance check
    vanity_bad = Fixture(
        "vanity_single", x=180.0, y=180.0, width=36.0, depth=21.0, rotation=0.0, layer_id="l1"
    )
    assert sink_and_vanity_clearance_violations([vanity_bad], walls, layer_map)
    vanity_ok = Fixture(
        "vanity_single", x=180.0, y=150.0, width=36.0, depth=21.0, rotation=0.0, layer_id="l1"
    )
    assert sink_and_vanity_clearance_violations([vanity_ok], walls, layer_map) == []

    # 3. Bathtub drain end (-X local) must butt against a plumbing wall (stub wall counts)
    tub_floating = Fixture(
        "bathtub", x=100.0, y=180.0, width=60.0, depth=30.0, rotation=0.0, layer_id="l1"
    )
    assert bathtub_drain_wall_violations([tub_floating], walls, layer_map)
    stub_wall = Wall((68.0, 165.0), (68.0, 197.0), 4.5, 96.0, layer_id="l1")
    assert bathtub_drain_wall_violations([tub_floating], walls + [stub_wall], layer_map) == []

    # 4. Laundry front-loader 30" clearance & bi-fold door swing check
    washer_blocked = Fixture(
        "washer", x=180.0, y=180.0, width=27.0, depth=30.0, rotation=0.0, layer_id="l1"
    )
    assert laundry_appliance_violations([washer_blocked], [], walls, layer_map)
    washer_ok = Fixture(
        "washer", x=100.0, y=18.0, width=27.0, depth=30.0, rotation=0.0, layer_id="l1"
    )
    assert laundry_appliance_violations([washer_ok], [], walls, layer_map) == []
    bifold_in = Door("bi-fold", 36.0, 80.0, swing="left", orientation="outswing", layer_id="l1")
    assert fixture_door_violations([washer_ok], [(walls[0], bifold_in, 0.5)], layer_map)


def test_opening_ingress_egress_and_room_access_checks() -> None:
    layer_map = {"l1": "lvl1"}
    # Two side-by-side rooms (left: Living, right: Enclosed)
    walls = [
        Wall((0.0, 0.0), (240.0, 0.0), 6.0, 96.0, exterior_wall=True, layer_id="l1"),
        Wall((240.0, 0.0), (240.0, 180.0), 6.0, 96.0, exterior_wall=True, layer_id="l1"),
        Wall((240.0, 180.0), (0.0, 180.0), 6.0, 96.0, exterior_wall=True, layer_id="l1"),
        Wall((0.0, 180.0), (0.0, 0.0), 6.0, 96.0, exterior_wall=True, layer_id="l1"),
        Wall((120.0, 0.0), (120.0, 180.0), 4.5, 96.0, exterior_wall=False, layer_id="l1"),
    ]
    r_left = Room([(0.0, 0.0), (120.0, 0.0), (120.0, 180.0), (0.0, 180.0)], layer_id="l1")
    r_left.name = "Living"
    r_right = Room([(120.0, 0.0), (240.0, 0.0), (240.0, 180.0), (120.0, 180.0)], layer_id="l1")
    r_right.name = "Sealed Room"

    slider = Door("sliding", 72.0, 80.0, swing="left", orientation="inswing", layer_id="l1")
    # Sealed Room has no door/opening -> flagged
    access_v = room_access_violations([r_left, r_right], walls, [(walls[0], slider, 0.25)], [], layer_map)
    assert any("Sealed Room" in m for m in access_v)
    assert not any("Living" in m for m in access_v)

    # Adding a framed opening on the dividing wall gives Sealed Room access
    opening = Door("frame", 42.0, 80.0, swing="left", orientation="inswing", layer_id="l1")
    assert room_access_violations(
        [r_left, r_right], walls, [(walls[0], slider, 0.25), (walls[4], opening, 0.5)], [], layer_map
    ) == []

    # Furniture directly in front of the sliding door fails ingress/egress check
    blocker_sofa = Fixture("sofa", x=60.0, y=24.0, width=84.0, depth=36.0, layer_id="l1")
    assert opening_ingress_egress_violations(
        [blocker_sofa], [(walls[0], slider, 0.25)], walls, layer_map
    )
    clear_sofa = Fixture("sofa", x=60.0, y=100.0, width=84.0, depth=36.0, layer_id="l1")
    assert opening_ingress_egress_violations(
        [clear_sofa], [(walls[0], slider, 0.25)], walls, layer_map
    ) == []


def test_kitchen_sink_window_door_swing_and_walkway_checks() -> None:
    layer_map = {"l1": "lvl1"}
    w_n = Wall((0.0, 0.0), (240.0, 0.0), 6.0, 96.0, exterior_wall=True, layer_id="l1")
    w_e = Wall((240.0, 0.0), (240.0, 240.0), 6.0, 96.0, exterior_wall=True, layer_id="l1")
    w_s = Wall((240.0, 240.0), (0.0, 240.0), 6.0, 96.0, exterior_wall=True, layer_id="l1")
    w_w = Wall((0.0, 240.0), (0.0, 0.0), 6.0, 96.0, exterior_wall=True, layer_id="l1")
    w_hall_w = Wall((160.0, 0.0), (160.0, 240.0), 4.5, 96.0, layer_id="l1")
    w_hall_e = Wall((190.0, 0.0), (190.0, 240.0), 4.5, 96.0, layer_id="l1")  # 25.5" clear hall!
    walls = [w_n, w_e, w_s, w_w, w_hall_w, w_hall_e]

    # 1. Kitchen sink on exterior wall w_n (x=60, y=15)
    sink = Fixture("sink_base_cabinet", x=60.0, y=15.0, width=36.0, depth=24.0, layer_id="l1")
    assert kitchen_sink_window_violations([sink], walls, [], layer_map)

    win_off = Window(36.0, 36.0, "double-hung", layer_id="l1")
    assert kitchen_sink_window_violations([sink], walls, [(w_n, win_off, 0.30)], layer_map)
    assert kitchen_sink_window_violations([sink], walls, [(w_n, win_off, 0.25)], layer_map) == []

    # 2. Island 36" walkway check + narrow hallway < 36" check
    hall = Room([(160.0, 0.0), (190.0, 0.0), (190.0, 240.0), (160.0, 240.0)], layer_id="l1")
    hall.name = "Main Hallway"
    hall.room_type = "hallway"
    bed = Room([(190.0, 0.0), (240.0, 0.0), (240.0, 240.0), (190.0, 240.0)], layer_id="l1")
    bed.name = "Bedroom"
    bed.room_type = "bedroom"

    island_tight = Fixture("island_cabinet", x=60.0, y=70.0, width=60.0, depth=32.0, layer_id="l1")
    v_walk = kitchen_island_and_walkway_violations([sink, island_tight], walls, [hall, bed], layer_map)
    assert any("Kitchen island" in m for m in v_walk)
    assert any("Main Hallway" in m for m in v_walk)

    # 3. Door swinging into hallway instead of into bedroom, and exterior outswing
    d_bad_hall = Door("single", 32.0, 80.0, swing="left", orientation="outswing", layer_id="l1")
    # w_hall_e goes (190,0)->(190,240): t=(0,1), p=(-1,0). inswing is -X (into hall), outswing is +X (into bed)
    d_in_hall = Door("single", 32.0, 80.0, swing="left", orientation="inswing", layer_id="l1")
    v_sw = door_swing_direction_violations([(w_hall_e, d_in_hall, 0.5)], [hall, bed], layer_map)
    assert any("Main Hallway" in m for m in v_sw)
    assert door_swing_direction_violations([(w_hall_e, d_bad_hall, 0.5)], [hall, bed], layer_map) == []

    # 4. Structured validate_project_layout_detailed returns categorized LayoutIssue records
    w_sealed = Wall((0.0, 120.0), (160.0, 120.0), 4.5, 96.0, layer_id="l1")
    sealed = Room([(0.0, 120.0), (160.0, 120.0), (160.0, 240.0), (0.0, 240.0)], layer_id="l1")
    sealed.name = "Sealed Closet"
    fake_canvas = SimpleNamespace(
        layers=[Layer(id="l1", name="L1", level_id="lvl1")],
        levels=[Level(id="lvl1", name="Level 1", elevation=0.0)],
        wall_sets=[walls + [w_sealed]],
        walls=[],
        fixtures=[sink, island_tight],
        doors=[(w_hall_e, d_in_hall, 0.5)],
        windows=[],
        rooms=[hall, bed, sealed],
        stairs=[],
    )
    detailed = validate_project_layout_detailed(fake_canvas)
    cats = {issue.category for issue in detailed}
    assert "Kitchen Sink Window" in cats
    assert "Door Swing Direction" in cats
    assert "Kitchen Island & Walkway" in cats
    assert "Room Access" in cats


def test_primary_bath_access_violations_flags_hallway_only_and_passes_ensuite() -> None:
    layer_map = {"l1": "lvl1", "l2": "lvl2"}
    w_n = Wall((0.0, 0.0), (240.0, 0.0), 6.0, 96.0, exterior_wall=True, layer_id="l1")
    w_e = Wall((240.0, 0.0), (240.0, 180.0), 6.0, 96.0, exterior_wall=True, layer_id="l1")
    w_s = Wall((240.0, 180.0), (0.0, 180.0), 6.0, 96.0, exterior_wall=True, layer_id="l1")
    w_w = Wall((0.0, 180.0), (0.0, 0.0), 6.0, 96.0, exterior_wall=True, layer_id="l1")
    w_hall = Wall((0.0, 120.0), (240.0, 120.0), 4.5, 96.0, layer_id="l1")
    w_mid = Wall((144.0, 0.0), (144.0, 120.0), 4.5, 96.0, layer_id="l1")
    walls = [w_n, w_e, w_s, w_w, w_hall, w_mid]

    pbed = Room([(0.0, 0.0), (144.0, 0.0), (144.0, 120.0), (0.0, 120.0)], layer_id="l1")
    pbed.name = "Primary Bedroom"
    pbed.room_type = "bedroom"
    pbath = Room([(144.0, 0.0), (240.0, 0.0), (240.0, 120.0), (144.0, 120.0)], layer_id="l1")
    pbath.name = "Primary Bath"
    pbath.room_type = "bathroom"
    hall = Room([(0.0, 120.0), (240.0, 120.0), (240.0, 180.0), (0.0, 180.0)], layer_id="l1")
    hall.name = "Hallway"
    hall.room_type = "hallway"
    rooms = [pbed, pbath, hall]

    d_bed = Door("single", 32.0, 80.0, swing="left", orientation="outswing", layer_id="l1")
    d_bath_hall = Door("single", 30.0, 80.0, swing="left", orientation="outswing", layer_id="l1")
    d_ensuite = Door("pocket", 30.0, 80.0, swing="left", orientation="inswing", layer_id="l1")

    # 1. Both open only onto Hallway with solid wall between -> Primary Suite Access error
    hall_only_doors = [(w_hall, d_bed, 0.3), (w_hall, d_bath_hall, 0.8)]
    assert primary_bath_access_violations(rooms, walls, hall_only_doors, layer_map) == [
        "Primary bathroom 'Primary Bath' must be directly accessible from 'Primary Bedroom'"
    ]
    fake_bad = SimpleNamespace(
        layers=[Layer(id="l1", name="L1", level_id="lvl1")],
        levels=[Level(id="lvl1", name="Level 1", elevation=0.0)],
        wall_sets=[walls],
        walls=[],
        fixtures=[],
        doors=hall_only_doors,
        windows=[],
        rooms=rooms,
        stairs=[],
    )
    assert any(
        issue.category == "Primary Suite Access"
        for issue in validate_project_layout_detailed(fake_bad)
    )

    # 2. Adding direct door/pocket door on w_mid -> passes
    ensuite_doors = [(w_hall, d_bed, 0.3), (w_mid, d_ensuite, 0.5)]
    assert primary_bath_access_violations(rooms, walls, ensuite_doors, layer_map) == []

    # 3. Master suite with open passage (w_mid omitted -> >=30" open gap) -> passes
    pbed.name = "Master Bedroom"
    pbath.name = "Master Bath"
    assert primary_bath_access_violations(
        rooms, [w_n, w_e, w_s, w_w, w_hall], [(w_hall, d_bed, 0.3)], layer_map
    ) == []

    # 4. Hall bath not named primary/master/ensuite is not flagged
    pbath.name = "Full Bath 1"
    assert primary_bath_access_violations(rooms, walls, hall_only_doors, layer_map) == []

    # 5. Primary bath on Level 2 with Primary Bedroom only on Level 1 -> flagged
    pbath_l2 = Room([(144.0, 0.0), (240.0, 0.0), (240.0, 120.0), (144.0, 120.0)], layer_id="l2")
    pbath_l2.name = "En-Suite Bath"
    pbath_l2.room_type = "bathroom"
    viols_l2 = primary_bath_access_violations([pbed, pbath_l2], walls, [], layer_map)
    assert len(viols_l2) == 1
    assert "none found on this level" in viols_l2[0]


def test_fixture_window_violations_and_sill_clearance() -> None:
    w_n = Wall((0.0, 0.0), (240.0, 0.0), 6.0, 96.0, exterior_wall=True, layer_id="l1")
    w_s = Wall((240.0, 180.0), (0.0, 180.0), 6.0, 96.0, exterior_wall=True, layer_id="l1")
    win_kitchen = Window(width=36.0, height=36.0, window_type="casement", layer_id="l1")
    win_low_sill = Window(width=48.0, height=48.0, window_type="double_hung", layer_id="l1")
    layer_map = {"l1": "lvl1", "l2": "lvl2"}

    # 1. Base-height sink cabinet & dishwasher beneath 36" kitchen window (sill 44") -> allowed
    sink = Fixture("sink_base_cabinet", x=100.0, y=15.0, width=36.0, depth=24.0, layer_id="l1")
    dw = Fixture("dishwasher", x=130.0, y=15.0, width=24.0, depth=24.0, layer_id="l1")
    assert fixture_window_violations([sink, dw], [(w_n, win_kitchen, 100.0 / 240.0)], layer_map) == []

    # 2. Sink base cabinet (34.5" tall) beneath low-sill 48" window (sill 32") -> flagged
    assert len(
        fixture_window_violations([sink], [(w_n, win_low_sill, 100.0 / 240.0)], layer_map)
    ) == 1

    # 3. Forbidden wall-blocking symbols directly in front of kitchen window -> flagged
    for sym in (
        "upper_cabinet",
        "corner_upper_cabinet",
        "range_hood",
        "microwave",
        "refrigerator",
        "tall_pantry",
        "range_stove",
        "shower_square",
        "tv_console",
    ):
        fx = Fixture(sym, x=100.0, y=15.0, layer_id="l1")
        viols = fixture_window_violations([fx], [(w_n, win_kitchen, 100.0 / 240.0)], layer_map)
        assert len(viols) == 1, f"Expected {sym} to be flagged in front of window"

    # 4. Validate surfaced category in validate_project_layout_detailed
    hood = Fixture("range_hood", x=100.0, y=13.0, layer_id="l1")
    proj = SimpleNamespace(
        layers=[Layer(id="l1", name="L1", level_id="lvl1")],
        levels=[Level(id="lvl1", name="Level 1", elevation=0.0)],
        wall_sets=[[w_n, w_s]],
        walls=[],
        fixtures=[hood],
        doors=[],
        windows=[(w_n, win_kitchen, 100.0 / 240.0)],
        rooms=[],
        stairs=[],
    )
    detailed = validate_project_layout_detailed(proj)
    assert any(issue.category == "Window Obstruction" for issue in detailed)

    # 5. Opposite wall or different level does not trigger window obstruction
    opp_hood = Fixture("range_hood", x=100.0, y=167.0, rotation=180.0, layer_id="l1")
    l2_hood = Fixture("range_hood", x=100.0, y=13.0, layer_id="l2")
    assert fixture_window_violations(
        [opp_hood, l2_hood], [(w_n, win_kitchen, 100.0 / 240.0)], layer_map
    ) == []


def test_bathroom_enclosure_and_upstairs_stair_door_clearance() -> None:
    layer_map = {"l1": "lvl1", "l2": "lvl2"}
    levels = [
        Level(id="lvl1", name="Level 1", elevation=0.0, height=96.0),
        Level(id="lvl2", name="Level 2", elevation=106.0, height=96.0),
    ]

    # 1. Bathroom missing an interior dividing wall is flagged by bathroom_enclosure_violations
    ext = [
        Wall((0.0, 0.0), (240.0, 0.0), 6.0, 96.0, layer_id="l1"),
        Wall((240.0, 0.0), (240.0, 180.0), 6.0, 96.0, layer_id="l1"),
        Wall((240.0, 180.0), (0.0, 180.0), 6.0, 96.0, layer_id="l1"),
        Wall((0.0, 180.0), (0.0, 0.0), 6.0, 96.0, layer_id="l1"),
        Wall((0.0, 96.0), (120.0, 96.0), 4.5, 96.0, layer_id="l1"),
    ]
    powder = Room([(0.0, 96.0), (120.0, 96.0), (120.0, 180.0), (0.0, 180.0)], 96.0, layer_id="l1")
    powder.name = "Powder Room"
    powder.room_type = "bathroom"
    viols = bathroom_enclosure_violations([powder], ext, layer_map)
    assert len(viols) == 1
    assert "unwalled open side" in viols[0]

    # Adding the missing wall encloses all 4 sides cleanly
    closing_wall = Wall((120.0, 96.0), (120.0, 180.0), 4.5, 96.0, layer_id="l1")
    assert bathroom_enclosure_violations([powder], ext + [closing_wall], layer_map) == []

    # 2. Upstairs door whose 24" ingress/egress zone hits the stair footprint is flagged
    w2_n = Wall((0.0, 0.0), (240.0, 0.0), 6.0, 96.0, layer_id="l2")
    w2_e = Wall((240.0, 0.0), (240.0, 180.0), 6.0, 96.0, layer_id="l2")
    w2_s = Wall((240.0, 180.0), (0.0, 180.0), 6.0, 96.0, layer_id="l2")
    w2_w = Wall((0.0, 180.0), (0.0, 0.0), 6.0, 96.0, layer_id="l2")
    w2_div = Wall((0.0, 60.0), (240.0, 60.0), 4.5, 96.0, layer_id="l2")
    hall2 = Room([(0.0, 0.0), (240.0, 0.0), (240.0, 60.0), (0.0, 60.0)], 96.0, layer_id="l2")
    bed2 = Room([(0.0, 60.0), (240.0, 60.0), (240.0, 180.0), (0.0, 180.0)], 96.0, layer_id="l2")
    hall1 = Room([(0.0, 0.0), (240.0, 0.0), (240.0, 180.0), (0.0, 180.0)], 96.0, layer_id="l1")
    stair = Stair(
        start_point=(48.0, 21.0),
        direction_angle=0.0,
        start_level_id="lvl1",
        end_level_id="lvl2",
        stair_type="straight",
        width=36.0,
        total_rise=106.0,
        num_steps=14,
        tread_depth=10.5,
        layer_id="l1",
    )
    door_up = Door(
        door_type="single",
        width=32.0,
        height=80.0,
        swing="left",
        orientation="inswing",
        layer_id="l2",
    )
    bad_viols = stair_landing_and_access_violations(
        [stair],
        ext + [closing_wall, w2_n, w2_e, w2_s, w2_w, w2_div],
        [hall1, hall2, bed2],
        [(w2_div, door_up, 0.5)],
        [],
        levels,
        layer_map,
    )
    assert any("lacks ingress/egress clearance" in msg for msg in bad_viols)

    # Shifting w2_div South to y=120 provides 81" hallway clearance in front of the stair
    w2_div_clear = Wall((0.0, 120.0), (240.0, 120.0), 4.5, 96.0, layer_id="l2")
    hall2_c = Room([(0.0, 0.0), (240.0, 0.0), (240.0, 120.0), (0.0, 120.0)], 96.0, layer_id="l2")
    bed2_c = Room([(0.0, 120.0), (240.0, 120.0), (240.0, 180.0), (0.0, 180.0)], 96.0, layer_id="l2")
    assert stair_landing_and_access_violations(
        [stair],
        ext + [closing_wall, w2_n, w2_e, w2_s, w2_w, w2_div_clear],
        [hall1, hall2_c, bed2_c],
        [(w2_div_clear, door_up, 0.5)],
        [],
        levels,
        layer_map,
    ) == []


def test_fixture_floor_cutout_violations_and_exemptions() -> None:
    """Fixtures must not overlap floor holes, openings, or stair cutouts (inches)."""
    layer_map = {"l1": "lvl1", "l2": "lvl2"}

    # 1. Rectangular room floor hole overlapped by bed
    hole = Hole(
        points=[(24.0, 24.0), (96.0, 24.0), (96.0, 72.0), (24.0, 72.0)],
        ceiling_only=False,
    )
    room = Room([(0.0, 0.0), (240.0, 0.0), (240.0, 240.0), (0.0, 240.0)], 96.0, layer_id="l2")
    room.holes.append(hole)
    bed_bad = Fixture("bed_king", 72.0, 48.0, rotation=0.0, layer_id="l2")
    bed_clear = Fixture("bed_king", 180.0, 180.0, rotation=0.0, layer_id="l2")

    assert len(fixture_floor_cutout_violations([bed_bad], [room], [], [], layer_map)) == 1
    assert fixture_floor_cutout_violations([bed_clear], [room], [], [], layer_map) == []

    # 2. ceiling_only=True holes do not flag floor-standing furniture
    hole.ceiling_only = True
    assert fixture_floor_cutout_violations([bed_bad], [room], [], [], layer_map) == []

    # 3. Concave L-shaped room hole (L-stair cutout) catches overlapping furniture cleanly
    l_pts = [
        (0.0, 0.0),
        (120.0, 0.0),
        (120.0, 48.0),
        (48.0, 48.0),
        (48.0, 144.0),
        (0.0, 144.0),
    ]
    l_room = Room([(0.0, 0.0), (240.0, 0.0), (240.0, 240.0), (0.0, 240.0)], 96.0, layer_id="l2")
    l_room.holes.append(Hole(points=l_pts, ceiling_only=False))
    sofa_notch_clear = Fixture("sofa", 100.0, 110.0, rotation=0.0, layer_id="l2")
    sofa_on_arm = Fixture("sofa", 36.0, 110.0, rotation=0.0, layer_id="l2")
    assert fixture_floor_cutout_violations([sofa_notch_clear], [l_room], [], [], layer_map) == []
    assert len(fixture_floor_cutout_violations([sofa_on_arm], [l_room], [], [], layer_map)) == 1

    # 4. Manual FloorOpening (non-ceiling-only) and Stair cutout on end_level_id
    open_atrium = FloorOpening(
        [(120.0, 120.0), (192.0, 120.0), (192.0, 192.0), (120.0, 192.0)],
        ceiling_only=False,
        layer_id="l2",
    )
    chair_on_opening = Fixture("armchair", 156.0, 156.0, rotation=0.0, layer_id="l2")
    opening_viols = fixture_floor_cutout_violations(
        [chair_on_opening], [], [open_atrium], [], layer_map
    )
    assert len(opening_viols) == 1

    stair = Stair(
        start_point=(24.0, 24.0),
        direction_angle=0.0,
        start_level_id="lvl1",
        end_level_id="lvl2",
        stair_type="straight",
        width=36.0,
        total_rise=106.0,
        num_steps=14,
        tread_depth=10.5,
        layer_id="l1",
    )
    bed_on_stair = Fixture("bed_queen", 80.0, 36.0, rotation=0.0, layer_id="l2")
    assert len(fixture_floor_cutout_violations([bed_on_stair], [], [], [stair], layer_map)) == 1


def test_roof_pitch_into_wall_violations_and_cricket_exemption() -> None:
    """Eave edges pitching into a taller upper-story wall fail unless a cricket exists."""
    levels = [Level("lvl1", "Level 1", 0.0, 96.0), Level("lvl2", "Level 2", 106.0, 96.0)]
    layer_map = {"l1": "lvl1", "l2": "lvl2"}

    wg_top = Wall((240.0, 24.0), (480.0, 24.0), 6.0, 96.0, layer_id="l1")
    wg_right = Wall((480.0, 24.0), (480.0, 264.0), 6.0, 96.0, layer_id="l1")
    wg_bot = Wall((480.0, 264.0), (240.0, 264.0), 6.0, 96.0, layer_id="l1")
    w_shared = Wall((240.0, 264.0), (240.0, 24.0), 6.0, 96.0, layer_id="l1")
    w2_east = Wall((240.0, 0.0), (240.0, 288.0), 6.0, 96.0, layer_id="l2")
    walls = [wg_top, wg_right, wg_bot, w_shared, w2_east]

    # Bad: shared wall marked "eave" pitches into taller Level 2 wall
    bad_roof = Roof(
        identifier="roof-bad",
        layer_id="l1",
        edges=[
            RoofEdge(wg_top.identifier, "gable"),
            RoofEdge(wg_bot.identifier, "gable"),
            RoofEdge(wg_right.identifier, "eave"),
            RoofEdge(w_shared.identifier, "eave"),
        ],
    )
    viols = roof_pitch_into_wall_violations([bad_roof], walls, levels, layer_map)
    assert len(viols) == 1
    assert "without a cricket" in viols[0]

    # Exempt when a cricket is present
    bad_roof.has_cricket = True
    assert roof_pitch_into_wall_violations([bad_roof], walls, levels, layer_map) == []

    # Good: shared wall marked "gable" (half-hip or gable ridge perpendicular to wall)
    good_roof = Roof(
        identifier="roof-good",
        layer_id="l1",
        edges=[
            RoofEdge(wg_top.identifier, "eave"),
            RoofEdge(wg_bot.identifier, "eave"),
            RoofEdge(wg_right.identifier, "eave"),
            RoofEdge(w_shared.identifier, "gable"),
        ],
    )
    assert roof_pitch_into_wall_violations([good_roof], walls, levels, layer_map) == []

    # Good: same-height adjacent walls (single-story house)
    assert roof_pitch_into_wall_violations(
        [
            Roof(
                identifier="roof-1story",
                layer_id="l1",
                edges=[RoofEdge(w_shared.identifier, "eave")],
            )
        ],
        [wg_top, wg_right, wg_bot, w_shared],
        levels[:1],
        {"l1": "lvl1"},
    ) == []


def test_half_hip_and_flush_tie_in_against_taller_wall() -> None:
    """3-eave + 1-gable half-hip solves in 2D/3D and terminates flush at taller walls."""
    lvl1 = Level("lvl1", "Level 1", 0.0, 96.0)
    lvl2 = Level("lvl2", "Level 2", 106.0, 96.0)
    lyr1 = Layer("l1", "Layer 1", level_id=lvl1.id)
    lyr2 = Layer("l2", "Layer 2", level_id=lvl2.id)

    wg_top = Wall((240.0, 24.0), (480.0, 24.0), 6.0, 96.0, layer_id=lyr1.id)
    wg_right = Wall((480.0, 24.0), (480.0, 264.0), 6.0, 96.0, layer_id=lyr1.id)
    wg_bot = Wall((480.0, 264.0), (240.0, 264.0), 6.0, 96.0, layer_id=lyr1.id)
    w_shared = Wall((240.0, 264.0), (240.0, 24.0), 6.0, 96.0, layer_id=lyr1.id)
    w2_east = Wall((240.0, 0.0), (240.0, 288.0), 6.0, 96.0, layer_id=lyr2.id)

    # 1. Direct complex_roof 3e+1g half-hip geometry + zero offset on abutting wall
    markings = {
        wg_top.identifier: "eave",
        wg_right.identifier: "eave",
        wg_bot.identifier: "eave",
        w_shared.identifier: "gable",
    }
    ridges, hips, _, _, _, outline = calculate_complex_roof_geometry(
        [wg_top, wg_right, wg_bot, w_shared],
        markings,
        overhang=12.0,
        pitch_rise=5.0,
        edge_offsets={w_shared.identifier: 0.0},
    )
    assert len(ridges) == 1
    assert len(hips) == 2
    assert abs(min(pt[0] for pt in outline) - 240.0) < 1e-6
    assert abs(min(pt[0] for seg in ridges for pt in seg) - 240.0) < 1e-6

    # 2. Full CanvasRoofEventsMixin -> SceneIR 3D solver verification
    canvas = PlanCanvas()
    canvas.levels = [lvl1, lvl2]
    canvas.layers = [lyr1, lyr2]
    canvas.active_layer_id = lyr1.id
    canvas.wall_sets = [[wg_top, wg_right, wg_bot, w_shared], [w2_east]]
    canvas.mark_walls_as_eave([wg_top, wg_right, wg_bot])
    canvas.mark_walls_as_gable([w_shared])
    roof = canvas.generate_roof_from_marked_walls(pitch_rise=5, pitch_run=12, overhang=12.0)
    assert roof is not None
    assert abs(min(pt[0] for pt in roof.outline_points) - 240.0) < 1e-6

    proj = parse_estisketch_canvas(canvas)
    solved = solve_roof_3d(proj.roofs[0], proj)
    assert len(solved.facets) == 3
    assert len(solved.gable_infills) == 0
