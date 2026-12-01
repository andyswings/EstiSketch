"""Plans 01–10 (Simple to Moderate): single-story homes, garages, L/U shapes, and ADUs.

All coordinates are in model **inches** (Y-down). Each builder returns
``(PlanMetadata, QAPlanCanvas)`` ready for ``write_plan_artifacts``.
"""

from __future__ import annotations

from typing import Callable, List, Tuple

from EstiSketch.components import ObjectGroup

from .builder_helpers import (
    PlanMetadata,
    QAPlanCanvas,
    add_cabinet_run,
    add_closed_wall_loop,
    add_dimension_chain,
    add_dining_set,
    add_door,
    add_extra_layer,
    add_fixture,
    add_interior_wall,
    add_leader,
    add_level_and_layer,
    add_roof,
    add_room,
    add_window,
)

PlanBuilder = Callable[[], Tuple[PlanMetadata, QAPlanCanvas]]


def build_plan_01_tiny_studio_cabin() -> Tuple[PlanMetadata, QAPlanCanvas]:
    """Plan 01: 24'x16' tiny studio cabin with gable roof and one-wall kitchenette."""
    c = QAPlanCanvas()
    _, lyr = add_level_and_layer(c, "Level 1")
    ext_w, h = 6.0, 96.0
    # 288" x 192" (24' x 16')
    w_top, w_right, w_bot, w_left = add_closed_wall_loop(
        c, [(0.0, 0.0), (288.0, 0.0), (288.0, 192.0), (0.0, 192.0)], ext_w, h, lyr.id
    )
    add_room(
        c, "Studio", [(0.0, 0.0), (288.0, 0.0), (288.0, 192.0), (0.0, 192.0)],
        h, lyr.id, room_type="living", floor_pattern="wood_plank", room_number="101",
    )
    add_door(c, w_bot, 144.0, "single", 36.0, 80.0, lyr.id, axis="x", swing="left")
    add_window(c, w_top, 60.0, "casement", 36.0, 36.0, lyr.id, axis="x")
    add_window(c, w_top, 204.0, "sliding", 48.0, 42.0, lyr.id, axis="x")
    add_window(c, w_left, 96.0, "double_hung", 36.0, 48.0, lyr.id, axis="y")
    add_window(c, w_right, 96.0, "casement", 36.0, 48.0, lyr.id, axis="y")

    # Top-left kitchenette run (y back at 3.0 -> center y = 15.0)
    add_fixture(c, "refrigerator", 24.0, 18.0, 0.0, lyr.id)
    add_fixture(c, "sink_base_cabinet", 60.0, 15.0, 0.0, lyr.id)
    add_fixture(c, "range_stove", 93.0, 16.0, 0.0, lyr.id)
    add_fixture(c, "range_hood", 93.0, 13.0, 0.0, lyr.id)
    add_fixture(c, "base_cabinet", 120.0, 15.0, 0.0, lyr.id)
    add_fixture(c, "upper_cabinet", 120.0, 9.0, 0.0, lyr.id)

    # Queen bed in NE corner + sofa facing south
    add_fixture(c, "bed_queen", 248.0, 45.0, 0.0, lyr.id)
    add_fixture(c, "sofa", 60.0, 160.0, 180.0, lyr.id)

    add_roof(c, [w_top, w_bot], [w_left, w_right], pitch_rise=6, overhang=18.0)
    add_dimension_chain(c, [(0.0, 0.0), (288.0, 0.0)], -24.0, lyr.id)
    add_dimension_chain(c, [(0.0, 0.0), (0.0, 192.0)], 24.0, lyr.id)

    meta = PlanMetadata(
        number=1,
        slug="tiny_studio_cabin",
        title="Tiny Studio Cabin (24' x 16')",
        tier="Simple",
        target_sqft=384,
        stories=1,
        roof_summary="6/12 Gable Roof (18\" overhangs)",
        features_tested=[
            "Closed 4-wall rectangle loop & 90-degree wall snapping",
            "Auto-enclosed Room creation, room tag & wood plank pattern",
            "Single entry door + sliding, double-hung & casement windows",
            "Wall-snapped + object-to-object snapped kitchenette & furniture",
            "Basic gable roof & exterior dimension chains",
        ],
        manual_steps=[
            ("Exterior Shell", [
                "Select Draw Walls and click origin (0' 0\", 0' 0\"). Set wall thickness to 6\" and height to 8' 0\".",
                "Draw East 24' 0\", South 16' 0\", West 24' 0\", and snap North back to the start point to close the 4-wall loop; double-click to finish.",
            ]),
            ("Room & Openings", [
                "Select Draw Rooms and double-click inside the perimeter to auto-create the Studio room; name it 'Studio', number '101', pattern 'wood_plank'.",
                "Use Add Doors to place a 36\" x 80\" single inswing door centered on the South wall (12' 0\" from West corner).",
                "Use Add Windows to add a 48\" sliding window centered on the North wall and 36\" windows centered on the West and East walls.",
            ]),
            ("Kitchenette & Furniture", [
                "Place a Refrigerator at the NW corner along the North wall, then snap a 36\" Sink Base Cabinet, 30\" Range/Stove, and 24\" Base Cabinet side-by-side to its right.",
                "Place a Range Hood above the range/stove and a 24\" Upper Cabinet above the base cabinet (keeping the sink window unobstructed).",
                "Place a Queen Bed in the NE corner and a Sofa along the SW wall facing inward.",
            ]),
            ("Roof, Dimensions & 3D Check", [
                "Switch to Design Roof, mark North & South walls as Eave and West & East walls as Gable, then generate a 6/12 roof with 1' 6\" overhang.",
                "Add Dimension Chains along the North (24' 0\") and West (16' 0\") exterior walls.",
                "Open 3D View to verify walls, door/window cutouts, roof gables, and cabinet heights.",
            ]),
        ],
        qa_checklist=[
            "Does closing the 4-wall loop snap cleanly to the start endpoint without leaving a tiny gap?",
            "Do the base cabinets snap to both the North wall and each other without overlapping?",
            "Does double-clicking inside the closed wall loop create the Studio room cleanly?",
        ],
    )
    return meta, c


def build_plan_02_bisected_one_bed_cottage() -> Tuple[PlanMetadata, QAPlanCanvas]:
    """Plan 02: 30'x20' cottage with bisecting interior walls & pocket/single doors."""
    c = QAPlanCanvas()
    _, lyr = add_level_and_layer(c, "Level 1")
    ext_w, int_w, h = 6.0, 4.5, 96.0
    # 360" x 240" (30' x 20')
    w_top, w_right, w_bot, w_left = add_closed_wall_loop(
        c, [(0.0, 0.0), (360.0, 0.0), (360.0, 240.0), (0.0, 240.0)], ext_w, h, lyr.id
    )
    # Bisect vertically at x=216" (18') and split right wing horizontally at y=132" (11')
    w_div_v = add_interior_wall(c, (216.0, 0.0), (216.0, 240.0), int_w, h, lyr.id)
    w_div_h = add_interior_wall(c, (216.0, 132.0), (360.0, 132.0), int_w, h, lyr.id)

    add_room(
        c, "Living / Kitchen", [(0.0, 0.0), (216.0, 0.0), (216.0, 240.0), (0.0, 240.0)],
        h, lyr.id, room_type="living", floor_pattern="wood_plank", room_number="101",
    )
    add_room(
        c, "Bedroom", [(216.0, 0.0), (360.0, 0.0), (360.0, 132.0), (216.0, 132.0)],
        h, lyr.id, room_type="bedroom", floor_pattern="carpet", room_number="102",
    )
    add_room(
        c, "Bath", [(216.0, 132.0), (360.0, 132.0), (360.0, 240.0), (216.0, 240.0)],
        h, lyr.id, room_type="bathroom", floor_pattern="tile_grid", room_number="103",
    )

    add_door(c, w_bot, 72.0, "single", 36.0, 80.0, lyr.id, axis="x", swing="left")
    add_door(c, w_div_v, 66.0, "single", 32.0, 80.0, lyr.id, axis="y", swing="right")
    # Pocket door on South half of vertical divider (y=132..240 -> 108" long, center at y=186)
    add_door(c, w_div_v, 186.0, "pocket", 30.0, 80.0, lyr.id, axis="y", swing="left")

    add_window(c, w_top, 108.0, "casement", 36.0, 36.0, lyr.id, axis="x")
    add_window(c, w_top, 288.0, "casement", 42.0, 48.0, lyr.id, axis="x")
    add_window(c, w_left, 120.0, "sliding", 48.0, 42.0, lyr.id, axis="y")
    add_window(c, w_right, 186.0, "awning", 30.0, 24.0, lyr.id, axis="y")

    # Kitchen run along top-left wall (y=15)
    add_fixture(c, "refrigerator", 24.0, 18.0, 0.0, lyr.id)
    add_fixture(c, "base_cabinet", 54.0, 15.0, 0.0, lyr.id)
    add_fixture(c, "sink_base_cabinet", 108.0, 15.0, 0.0, lyr.id)
    add_fixture(c, "dishwasher", 138.0, 15.0, 0.0, lyr.id)
    add_fixture(c, "range_stove", 165.0, 16.0, 0.0, lyr.id)
    add_fixture(c, "sofa", 72.0, 140.0, 90.0, lyr.id)

    # Bedroom (x=218.25..357, y=3..129.75)
    add_fixture(c, "bed_queen", 294.0, 44.0, 0.0, lyr.id)
    add_fixture(c, "nightstand", 250.0, 13.0, 0.0, lyr.id)

    # Bath (x=218.25..357, y=134.25..237): bathtub on east/south corner (drain -X against East wall)
    add_fixture(c, "bathtub", 327.0, 222.0, 180.0, lyr.id)
    add_fixture(c, "toilet", 272.0, 223.0, 180.0, lyr.id)
    add_fixture(c, "vanity_single", 290.0, 145.0, 0.0, lyr.id)

    add_roof(c, [w_top, w_bot], [w_left, w_right], pitch_rise=6, overhang=18.0)
    add_dimension_chain(c, [(0.0, 0.0), (216.0, 0.0), (360.0, 0.0)], -24.0, lyr.id)

    meta = PlanMetadata(
        number=2,
        slug="bisected_one_bed_cottage",
        title="Bisected One-Bedroom Cottage (30' x 20')",
        tier="Simple",
        target_sqft=600,
        stories=1,
        roof_summary="6/12 Gable Roof (18\" overhangs)",
        features_tested=[
            "Bisecting closed room with 90-degree vertical & horizontal interior walls",
            "Mixed wall thicknesses (6\" exterior, 4.5\" interior)",
            "Pocket door vs single swing doors + room auto-detection on sub-rooms",
            "Object-to-object cabinet snapping & bathroom fixture clearances",
        ],
        manual_steps=[
            ("Exterior Perimeter", [
                "Draw a 30' 0\" x 20' 0\" closed exterior loop (6\" thick, 8' 0\" tall).",
            ]),
            ("Bisecting Interior Walls", [
                "Switch wall thickness to 4.5\". Start on the North wall at 18' 0\" from the NW corner and draw straight South 20' 0\" to bisect the room.",
                "Verify the bisecting wall stays locked at 90 degrees even as the cursor approaches the South wall.",
                "Draw a horizontal 4.5\" partition from the bisecting wall (at 11' 0\" down) 12' 0\" East to the East exterior wall.",
            ]),
            ("Rooms, Doors & Windows", [
                "Double-click inside each of the three enclosed spaces to create Living/Kitchen, Bedroom, and Bath rooms with wood_plank, carpet, and tile_grid patterns.",
                "Add a 36\" exterior entry door on the SW wall, a 32\" Bedroom swing door at the upper divider, and a 30\" Pocket Door into the Bath.",
                "Add double-hung, casement, sliding, and awning windows per the schedule.",
            ]),
            ("Kitchen, Bath & Roof", [
                "Place the North wall kitchen appliances and cabinets, snapping adjacent units edge-to-edge.",
                "Place the Bath tub (SE corner), toilet (South wall), and 36\" vanity (North bath divider wall).",
                "Mark North & South exterior walls as Eave, East & West as Gable, and generate a 6/12 roof.",
            ]),
        ],
        qa_checklist=[
            "Does the vertical bisecting wall stay strictly vertical when snapping onto the South wall?",
            "Does double-clicking inside each bisected zone generate three separate rooms without overlap?",
            "Does the pocket door render and pass clearance checks in the 9' 0\" bath divider span?",
        ],
    )
    return meta, c


def build_plan_03_detached_two_car_garage_workshop() -> Tuple[PlanMetadata, QAPlanCanvas]:
    """Plan 03: 30'x24' slab-on-grade garage & workshop with footers and MEP units."""
    c = QAPlanCanvas()
    _, lyr = add_level_and_layer(c, "Level 1")
    ext_w, h = 6.0, 108.0
    # 360" x 288" (30' x 24'), 9' ceiling
    w_top, w_right, w_bot, w_left = add_closed_wall_loop(
        c, [(0.0, 0.0), (360.0, 0.0), (360.0, 288.0), (0.0, 288.0)],
        ext_w, h, lyr.id, footer=True, exterior_finish="Stucco",
    )
    add_room(
        c, "2-Car Garage & Workshop", [(0.0, 0.0), (360.0, 0.0), (360.0, 288.0), (0.0, 288.0)],
        h, lyr.id, room_type="garage", floor_type="concrete", floor_pattern="concrete",
        is_slab=True, slab_thickness=6.0, room_number="101",
    )
    add_door(c, w_bot, 144.0, "garage", 192.0, 84.0, lyr.id, axis="x")
    add_door(c, w_right, 220.0, "single", 36.0, 80.0, lyr.id, axis="y", swing="right")
    add_window(c, w_top, 180.0, "sliding", 60.0, 36.0, lyr.id, axis="x")
    add_window(c, w_left, 144.0, "sliding", 60.0, 36.0, lyr.id, axis="y")

    # Workbench & mechanical utilities along North wall (slab elevation auto-resolved +6")
    add_cabinet_run(c, (24.0, 3.0), (144.0, 3.0), lyr.id, include_uppers=True, side=1.0)
    add_fixture(c, "utility_sink", 240.0, 14.0, 0.0, lyr.id)
    add_fixture(c, "water_heater", 280.0, 14.0, 0.0, lyr.id)
    add_fixture(c, "furnace", 316.0, 17.0, 0.0, lyr.id)
    # Outdoor A/C condenser along East exterior
    add_fixture(c, "air_conditioner", 384.0, 60.0, 270.0, lyr.id)

    add_roof(c, [w_top, w_bot], [w_left, w_right], pitch_rise=5, overhang=12.0)
    add_dimension_chain(c, [(0.0, 0.0), (360.0, 0.0)], -24.0, lyr.id)
    add_leader(c, (280.0, 14.0), (280.0, -30.0), (310.0, -30.0), "6\" Thickened Slab", lyr.id)

    meta = PlanMetadata(
        number=3,
        slug="detached_two_car_garage_workshop",
        title="Detached 2-Car Garage & Workshop (30' x 24')",
        tier="Simple",
        target_sqft=720,
        stories=1,
        roof_summary="5/12 Gable Roof (12\" overhangs)",
        features_tested=[
            "Foundation slab room (is_slab=True, 6\" thickness) & wall footers",
            "16' wide overhead Garage Door + 36\" man door",
            "Cabinet Run tool (Draw Cabinet Run) + mechanical/utility fixtures",
            "Exterior A/C condenser placement & Slab fixture elevation resolution",
        ],
        manual_steps=[
            ("Garage Shell & Slab", [
                "Draw a 30' 0\" x 24' 0\" closed exterior loop (6\" thick, 9' 0\" tall) and enable Footers on all 4 walls in Properties.",
                "Create the room inside, set Room Type to 'garage', Floor Pattern to 'concrete', and enable Slab with 6\" thickness.",
            ]),
            ("Garage & Man Doors", [
                "Place a 16' 0\" (192\") Garage Door on the South wall centered 12' 0\" from the SW corner.",
                "Place a 36\" single man door near the SE corner on the East wall and 60\" sliding windows on the North and West walls.",
            ]),
            ("Workbench Run & Mechanicals", [
                "Use Draw Cabinet Run along the North wall from x=2' 0\" to x=12' 0\" to generate workbench base & upper cabinets.",
                "Place a Utility Sink, Water Heater, and Furnace along the NE wall, plus an A/C Condenser outside the East wall.",
            ]),
            ("Roof & Annotations", [
                "Generate a 5/12 Gable roof with 12\" overhangs and add a dimension chain and leader callout.",
            ]),
        ],
        qa_checklist=[
            "Do all workbench and mechanical fixtures auto-resolve to +6.0\" slab base elevation?",
            "Does the 16' garage door render cleanly with dashed overhead tracks in 2D and cutout in 3D?",
            "Does Draw Cabinet Run pack modular cabinets smoothly along the 10' span?",
        ],
    )
    return meta, c


def build_plan_04_shotgun_narrow_tiny_home() -> Tuple[PlanMetadata, QAPlanCanvas]:
    """Plan 04: 40'x12' narrow tiny home with galley kitchen and opposing runs."""
    c = QAPlanCanvas()
    _, lyr = add_level_and_layer(c, "Level 1")
    ext_w, int_w, h = 6.0, 4.5, 96.0
    # 480" x 144" (40' x 12')
    w_top, w_right, w_bot, w_left = add_closed_wall_loop(
        c, [(0.0, 0.0), (480.0, 0.0), (480.0, 144.0), (0.0, 144.0)], ext_w, h, lyr.id
    )
    w_div1 = add_interior_wall(c, (264.0, 0.0), (264.0, 144.0), int_w, h, lyr.id)
    w_div2 = add_interior_wall(c, (372.0, 0.0), (372.0, 144.0), int_w, h, lyr.id)

    add_room(
        c, "Living & Galley Kitchen", [(0.0, 0.0), (264.0, 0.0), (264.0, 144.0), (0.0, 144.0)],
        h, lyr.id, room_type="living", floor_pattern="wood_plank", room_number="101",
    )
    add_room(
        c, "Bedroom", [(264.0, 0.0), (372.0, 0.0), (372.0, 144.0), (264.0, 144.0)],
        h, lyr.id, room_type="bedroom", floor_pattern="wood_plank", room_number="102",
    )
    add_room(
        c, "Bathroom", [(372.0, 0.0), (480.0, 0.0), (480.0, 144.0), (372.0, 144.0)],
        h, lyr.id, room_type="bathroom", floor_pattern="tile_hex", room_number="103",
    )

    add_door(c, w_left, 72.0, "sliding", 60.0, 80.0, lyr.id, axis="y")
    add_door(c, w_div1, 108.0, "single", 32.0, 80.0, lyr.id, axis="y", swing="left")
    add_door(c, w_div2, 108.0, "single", 30.0, 80.0, lyr.id, axis="y", swing="left")
    add_window(c, w_top, 84.0, "picture", 48.0, 42.0, lyr.id, axis="x")
    add_window(c, w_top, 186.0, "casement", 36.0, 36.0, lyr.id, axis="x")
    add_window(c, w_bot, 84.0, "picture", 48.0, 48.0, lyr.id, axis="x")
    add_window(c, w_top, 318.0, "casement", 36.0, 42.0, lyr.id, axis="x")
    add_window(c, w_right, 72.0, "awning", 30.0, 24.0, lyr.id, axis="y")

    # Galley kitchen opposing runs (y=15 facing South, y=129 facing North -> 90" aisle)
    add_fixture(c, "sofa", 64.0, 24.0, 0.0, lyr.id)
    add_fixture(c, "refrigerator", 150.0, 18.0, 0.0, lyr.id)
    add_fixture(c, "sink_base_cabinet", 186.0, 15.0, 0.0, lyr.id)
    add_fixture(c, "base_cabinet", 216.0, 15.0, 0.0, lyr.id)
    add_fixture(c, "range_stove", 186.0, 128.0, 180.0, lyr.id)
    add_fixture(c, "base_cabinet", 213.0, 129.0, 180.0, lyr.id)

    # Bedroom (x=266.25..369.75, y=3..141)
    add_fixture(c, "bed_twin", 318.0, 42.0, 0.0, lyr.id)

    # Bath (x=374.25..477, y=3..141)
    add_fixture(c, "bathtub", 447.0, 18.0, 180.0, lyr.id)
    add_fixture(c, "toilet", 404.0, 17.0, 0.0, lyr.id)
    add_fixture(c, "vanity_single", 456.0, 72.0, 90.0, lyr.id)

    add_roof(c, [w_top, w_bot], [w_left, w_right], pitch_rise=3, overhang=12.0)

    meta = PlanMetadata(
        number=4,
        slug="shotgun_narrow_tiny_home",
        title="Narrow Shotgun Tiny Home (40' x 12')",
        tier="Simple",
        target_sqft=480,
        stories=1,
        roof_summary="3/12 Low-Slope Gable Roof",
        features_tested=[
            "Long narrow shotgun proportions with 2 bisecting interior partitions",
            "Sliding patio door + opposing galley kitchen runs",
            "Low-slope 3/12 roof & narrow clearance checks",
        ],
        manual_steps=[
            ("Perimeter & Bisecting Walls", [
                "Draw a 40' 0\" x 12' 0\" closed exterior loop (6\" thick).",
                "Draw two 4.5\" interior bisecting walls across the 12' 0\" width at x = 22' 0\" and x = 31' 0\".",
            ]),
            ("Rooms, Sliding Door & Windows", [
                "Create Living & Galley Kitchen, Bedroom, and Bathroom rooms.",
                "Place a 60\" Sliding door centered on the West wall and 32\"/30\" interior doors along the bottom corridor.",
            ]),
            ("Galley Kitchen, Bath & Low-Slope Roof", [
                "Place opposing kitchen appliances/cabinets along North and South walls near x = 15' 0\"–19' 0\".",
                "Furnish Bedroom (twin bed) and Bath (tub, toilet, vanity) and generate a 3/12 Gable roof.",
            ]),
        ],
        qa_checklist=[
            "Do opposing galley cabinets maintain comfortable aisle width without triggering walkway warnings?",
            "Does rotating the vanity 90 degrees onto the East bath wall stay flush against the wall?",
        ],
    )
    return meta, c


def build_plan_05_compact_square_hip_bungalow() -> Tuple[PlanMetadata, QAPlanCanvas]:
    """Plan 05: 30'x30' square hip-roof bungalow with 2 beds, bath, and laundry."""
    c = QAPlanCanvas()
    _, lyr = add_level_and_layer(c, "Level 1")
    ext_w, int_w, h = 6.0, 4.5, 96.0
    # 360" x 360" (30' x 30')
    w_top, w_right, w_bot, w_left = add_closed_wall_loop(
        c, [(0.0, 0.0), (360.0, 0.0), (360.0, 360.0), (0.0, 360.0)], ext_w, h, lyr.id
    )
    # Left half: Living/Kitchen (x=0..192); Right half: Bed 1 (y=0..144), Bath+Hall (y=144..228), Bed 2 (y=228..360)
    w_mid_v = add_interior_wall(c, (192.0, 0.0), (192.0, 360.0), int_w, h, lyr.id)
    w_h1 = add_interior_wall(c, (192.0, 144.0), (360.0, 144.0), int_w, h, lyr.id)
    w_h2 = add_interior_wall(c, (192.0, 228.0), (360.0, 228.0), int_w, h, lyr.id)

    add_room(
        c, "Living / Kitchen", [(0.0, 0.0), (192.0, 0.0), (192.0, 360.0), (0.0, 360.0)],
        h, lyr.id, room_type="living", floor_pattern="wood_plank", room_number="101",
    )
    add_room(
        c, "Bedroom 1", [(192.0, 0.0), (360.0, 0.0), (360.0, 144.0), (192.0, 144.0)],
        h, lyr.id, room_type="bedroom", floor_pattern="carpet", room_number="102",
    )
    add_room(
        c, "Bath", [(192.0, 144.0), (360.0, 144.0), (360.0, 228.0), (192.0, 228.0)],
        h, lyr.id, room_type="bathroom", floor_pattern="tile_grid", room_number="103",
    )
    add_room(
        c, "Bedroom 2", [(192.0, 228.0), (360.0, 228.0), (360.0, 360.0), (192.0, 360.0)],
        h, lyr.id, room_type="bedroom", floor_pattern="carpet", room_number="104",
    )

    add_door(c, w_bot, 72.0, "single", 36.0, 80.0, lyr.id, axis="x", swing="left")
    add_door(c, w_mid_v, 114.0, "single", 32.0, 80.0, lyr.id, axis="y", swing="left")
    add_door(c, w_mid_v, 186.0, "single", 30.0, 80.0, lyr.id, axis="y", swing="left")
    add_door(c, w_mid_v, 258.0, "single", 32.0, 80.0, lyr.id, axis="y", swing="right")

    # All 5 window types across exterior walls
    add_window(c, w_top, 60.0, "casement", 36.0, 36.0, lyr.id, axis="x")
    add_window(c, w_top, 276.0, "double_hung", 36.0, 48.0, lyr.id, axis="x")
    add_window(c, w_right, 72.0, "casement", 36.0, 48.0, lyr.id, axis="y")
    add_window(c, w_right, 204.0, "awning", 24.0, 24.0, lyr.id, axis="y")
    add_window(c, w_bot, 144.0, "picture", 48.0, 48.0, lyr.id, axis="x")
    add_window(c, w_left, 180.0, "sliding", 60.0, 42.0, lyr.id, axis="y")

    # Kitchen NW + Laundry SW + Living center
    add_fixture(c, "refrigerator", 24.0, 18.0, 0.0, lyr.id)
    add_fixture(c, "sink_base_cabinet", 60.0, 15.0, 0.0, lyr.id)
    add_fixture(c, "range_stove", 93.0, 16.0, 0.0, lyr.id)
    add_fixture(c, "base_cabinet", 120.0, 15.0, 0.0, lyr.id)
    add_fixture(c, "washer", 18.0, 225.0, 270.0, lyr.id)
    add_fixture(c, "dryer", 18.0, 255.0, 270.0, lyr.id)
    add_dining_set(c, 96.0, 130.0, False, lyr.id)
    add_fixture(c, "sofa", 120.0, 240.0, 90.0, lyr.id)

    # Bed 1, Bath (corner shower + vanity + toilet), Bed 2
    add_fixture(c, "bed_queen", 280.0, 44.0, 0.0, lyr.id)
    add_fixture(c, "shower_square", 338.0, 164.0, 0.0, lyr.id)
    add_fixture(c, "toilet", 300.0, 160.0, 0.0, lyr.id)
    add_fixture(c, "vanity_single", 260.0, 215.0, 180.0, lyr.id)
    add_fixture(c, "bed_queen", 280.0, 314.0, 180.0, lyr.id)

    # All 4 eaves -> Hip roof
    add_roof(c, [w_top, w_right, w_bot, w_left], [], pitch_rise=6, overhang=18.0)

    meta = PlanMetadata(
        number=5,
        slug="compact_square_hip_bungalow",
        title="Compact Square Hip-Roof Bungalow (30' x 30')",
        tier="Moderate",
        target_sqft=900,
        stories=1,
        roof_summary="6/12 Hip Roof (all 4 walls Eave)",
        features_tested=[
            "Full Hip roof generation (4 Eave walls meeting at pyramid/ridge)",
            "All 5 window types (picture, double_hung, casement, awning, sliding)",
            "Washer & dryer laundry nook + square shower enclosure + dining set",
        ],
        manual_steps=[
            ("Exterior & Interior Partitions", [
                "Draw a 30' 0\" x 30' 0\" exterior square (6\" walls).",
                "Bisect vertically at x = 16' 0\" (4.5\" wall), then partition the East half horizontally at y = 12' 0\" and y = 19' 0\".",
            ]),
            ("Rooms, Doors & 5 Window Types", [
                "Create Living/Kitchen, Bedroom 1, Bath, and Bedroom 2 rooms with room numbers 101–104.",
                "Place interior doors along the x = 16' 0\" wall into Bed 1, Bath, and Bed 2, plus a 36\" entry door on the South wall.",
                "Place all 5 window types across North, East, and West walls.",
            ]),
            ("Fixtures & Hip Roof", [
                "Lay out kitchen appliances/cabinets (NW), dining table + 6 chairs, laundry washer/dryer (West wall), beds, and bath fixtures.",
                "Mark all 4 exterior walls as Eave (zero Gables) and generate a 6/12 Hip roof.",
            ]),
        ],
        qa_checklist=[
            "Do all 4 hip lines converge cleanly at the roof peak on a 30' x 30' square?",
            "Do the washer and dryer clear the front entry door swing and maintain 30\" front clearance?",
        ],
    )
    return meta, c


def build_plan_06_ranch_3bed_2bath_linear() -> Tuple[PlanMetadata, QAPlanCanvas]:
    """Plan 06: 48'x30' split-bedroom 3-bed 2-bath ranch with L-kitchen & island."""
    c = QAPlanCanvas()
    _, lyr = add_level_and_layer(c, "Level 1")
    ext_w, int_w, h = 6.0, 4.5, 96.0
    # 576" x 360" (48' x 30')
    w_top, w_right, w_bot, w_left = add_closed_wall_loop(
        c, [(0.0, 0.0), (576.0, 0.0), (576.0, 360.0), (0.0, 360.0)], ext_w, h, lyr.id
    )
    # Left wing (x=0..180): Primary Bed (y=0..216) + Primary Bath (y=216..360)
    w_l_div = add_interior_wall(c, (180.0, 0.0), (180.0, 360.0), int_w, h, lyr.id)
    w_pb_div = add_interior_wall(c, (0.0, 216.0), (180.0, 216.0), int_w, h, lyr.id)
    # Right wing (x=396..576): Bed 2 (y=0..156), Hall Bath (y=156..228), Bed 3 (y=228..360)
    w_r_div = add_interior_wall(c, (396.0, 0.0), (396.0, 360.0), int_w, h, lyr.id)
    w_rb1 = add_interior_wall(c, (396.0, 156.0), (576.0, 156.0), int_w, h, lyr.id)
    w_rb2 = add_interior_wall(c, (396.0, 228.0), (576.0, 228.0), int_w, h, lyr.id)

    add_room(
        c, "Primary Bedroom", [(0.0, 0.0), (180.0, 0.0), (180.0, 216.0), (0.0, 216.0)],
        h, lyr.id, room_type="bedroom", floor_pattern="carpet", room_number="101",
    )
    add_room(
        c, "Primary Bath", [(0.0, 216.0), (180.0, 216.0), (180.0, 360.0), (0.0, 360.0)],
        h, lyr.id, room_type="bathroom", floor_pattern="tile_grid", room_number="102",
    )
    add_room(
        c, "Great Room & Kitchen", [(180.0, 0.0), (396.0, 0.0), (396.0, 360.0), (180.0, 360.0)],
        h, lyr.id, room_type="living", floor_pattern="wood_plank", room_number="103",
    )
    add_room(
        c, "Bedroom 2", [(396.0, 0.0), (576.0, 0.0), (576.0, 156.0), (396.0, 156.0)],
        h, lyr.id, room_type="bedroom", floor_pattern="carpet", room_number="104",
    )
    add_room(
        c, "Hall Bath", [(396.0, 156.0), (576.0, 156.0), (576.0, 228.0), (396.0, 228.0)],
        h, lyr.id, room_type="bathroom", floor_pattern="tile_grid", room_number="105",
    )
    add_room(
        c, "Bedroom 3", [(396.0, 228.0), (576.0, 228.0), (576.0, 360.0), (396.0, 360.0)],
        h, lyr.id, room_type="bedroom", floor_pattern="carpet", room_number="106",
    )

    add_door(c, w_bot, 288.0, "single", 36.0, 80.0, lyr.id, axis="x", swing="left")
    add_door(c, w_l_div, 150.0, "single", 32.0, 80.0, lyr.id, axis="y", swing="right")
    add_door(c, w_pb_div, 120.0, "single", 30.0, 80.0, lyr.id, axis="x", swing="left")
    add_door(c, w_r_div, 126.0, "single", 32.0, 80.0, lyr.id, axis="y", swing="left")
    add_door(c, w_r_div, 192.0, "single", 30.0, 80.0, lyr.id, axis="y", swing="left")
    add_door(c, w_r_div, 260.0, "single", 32.0, 80.0, lyr.id, axis="y", swing="right")

    add_window(c, w_top, 90.0, "double_hung", 48.0, 48.0, lyr.id, axis="x")
    add_window(c, w_top, 315.5, "casement", 36.0, 36.0, lyr.id, axis="x")
    add_window(c, w_top, 486.0, "double_hung", 48.0, 48.0, lyr.id, axis="x")
    add_window(c, w_bot, 486.0, "double_hung", 48.0, 48.0, lyr.id, axis="x")
    add_window(c, w_left, 108.0, "casement", 36.0, 48.0, lyr.id, axis="y")
    add_window(c, w_right, 192.0, "awning", 30.0, 24.0, lyr.id, axis="y")

    # L-shaped kitchen in Great Room NE corner (x=216..393.75, y=3..140)
    add_fixture(c, "corner_base_cabinet", 375.5, 21.0, 90.0, lyr.id)
    add_fixture(c, "corner_upper_cabinet", 381.5, 15.0, 90.0, lyr.id)
    add_fixture(c, "dishwasher", 345.5, 15.0, 0.0, lyr.id)
    add_fixture(c, "sink_base_cabinet", 315.5, 15.0, 0.0, lyr.id)
    add_fixture(c, "base_cabinet", 285.5, 15.0, 0.0, lyr.id)
    add_fixture(c, "refrigerator", 255.5, 18.0, 0.0, lyr.id)
    add_fixture(c, "range_stove", 380.5, 54.0, 90.0, lyr.id)
    add_fixture(c, "base_cabinet", 381.5, 81.0, 90.0, lyr.id)
    # Island at (290, 90) -> clear 45"+ around
    add_fixture(c, "island_cabinet", 290.0, 92.0, 0.0, lyr.id)
    add_fixture(c, "sofa", 288.0, 230.0, 180.0, lyr.id)

    # Primary Suite
    add_fixture(c, "bed_king", 72.0, 45.0, 0.0, lyr.id)
    add_fixture(c, "bathtub", 33.0, 342.0, 0.0, lyr.id)
    add_fixture(c, "toilet", 100.0, 343.0, 180.0, lyr.id)
    add_fixture(c, "vanity_double", 145.0, 310.0, 90.0, lyr.id)

    # Right wing bedrooms + hall bath
    add_fixture(c, "bed_queen", 495.0, 44.0, 0.0, lyr.id)
    add_fixture(c, "bathtub", 543.0, 174.0, 180.0, lyr.id)
    add_fixture(c, "toilet", 488.0, 173.0, 0.0, lyr.id)
    add_fixture(c, "vanity_single", 450.0, 215.0, 180.0, lyr.id)
    add_fixture(c, "bed_queen", 495.0, 314.0, 180.0, lyr.id)

    add_roof(c, [w_top, w_bot], [w_left, w_right], pitch_rise=6, overhang=18.0)
    add_dimension_chain(c, [(0.0, 0.0), (180.0, 0.0), (396.0, 0.0), (576.0, 0.0)], -24.0, lyr.id)
    add_leader(c, (290.0, 92.0), (290.0, 150.0), (320.0, 150.0), "Kitchen Island", lyr.id)

    meta = PlanMetadata(
        number=6,
        slug="ranch_3bed_2bath_linear",
        title="Split-Bedroom 3-Bed 2-Bath Ranch (48' x 30')",
        tier="Moderate",
        target_sqft=1440,
        stories=1,
        roof_summary="6/12 Gable Roof (18\" overhangs)",
        features_tested=[
            "Primary Bedroom / Primary Bath direct-access validation",
            "Corner Base + Corner Upper cabinets + Island clearance checks",
            "Double Bath Vanity + split-wing multi-room partitioning",
        ],
        manual_steps=[
            ("Shell & Wing Partitions", [
                "Draw a 48' 0\" x 30' 0\" closed exterior loop (6\" walls).",
                "Bisect at x = 15' 0\" (West wing) and x = 33' 0\" (East wing) with 4.5\" interior walls.",
                "Split the West wing at y = 18' 0\" (Primary Bed / Primary Bath) and the East wing at y = 13' 0\" and y = 19' 0\".",
            ]),
            ("Rooms, Doors & L-Kitchen", [
                "Create all 6 rooms; make sure Primary Bedroom connects directly to Primary Bath via a 30\" door.",
                "Place a Corner Base & Corner Upper cabinet in the NE corner of the Great Room, then snap sink, dishwasher, range, and refrigerator flush to them.",
                "Place a Kitchen Island centered at (24' 2\", 7' 8\") maintaining >= 3' 0\" walkways on all sides.",
            ]),
            ("Bathrooms, Roof & Annotations", [
                "Place double vanity, tub, and toilet in Primary Bath, plus tub/vanity/toilet in Hall Bath.",
                "Generate a 6/12 Gable roof, add segmented exterior Dimension Chain and Kitchen Island Leader.",
            ]),
        ],
        qa_checklist=[
            "Does the corner cabinet snap into the NE inside corner of the Great Room?",
            "Does the Primary Bath pass the direct-access-from-Primary-Bedroom design check?",
        ],
    )
    return meta, c


def build_plan_07_l_shaped_courtyard_ranch() -> Tuple[PlanMetadata, QAPlanCanvas]:
    """Plan 07: 6-vertex L-shaped 2-bed 2-bath + office with intersecting gable roof."""
    c = QAPlanCanvas(north_angle=45.0)
    _, lyr = add_level_and_layer(c, "Level 1")
    ext_w, int_w, h = 6.0, 4.5, 96.0
    # L-shape: top bar 48' x 20' (0..576, 0..240), right wing 24' x 24' down to y=528 (288..576, 240..528)
    pts = [
        (0.0, 0.0), (576.0, 0.0), (576.0, 528.0),
        (288.0, 528.0), (288.0, 240.0), (0.0, 240.0),
    ]
    w_top, w_right, w_sbot, w_courtv, w_courth, w_left = add_closed_wall_loop(
        c, pts, ext_w, h, lyr.id
    )
    # Left wing (x=0..288): Living/Dining (x=96..288) | Office (x=0..96, y=0..240)
    w_off = add_interior_wall(c, (96.0, 0.0), (96.0, 240.0), int_w, h, lyr.id)
    # Junction divider at x=288 (0..240) and right wing horizontal split at y=360 (288..576)
    w_mid_v = add_interior_wall(c, (288.0, 0.0), (288.0, 240.0), int_w, h, lyr.id)
    w_s_h = add_interior_wall(c, (288.0, 360.0), (576.0, 360.0), int_w, h, lyr.id)
    w_s_bath = add_interior_wall(c, (456.0, 360.0), (456.0, 528.0), int_w, h, lyr.id)

    add_room(
        c, "Office", [(0.0, 0.0), (96.0, 0.0), (96.0, 240.0), (0.0, 240.0)],
        h, lyr.id, room_type="office", floor_pattern="wood_plank", room_number="101",
    )
    add_room(
        c, "Living / Kitchen", [(96.0, 0.0), (288.0, 0.0), (288.0, 240.0), (96.0, 240.0)],
        h, lyr.id, room_type="living", floor_pattern="wood_plank", room_number="102",
    )
    add_room(
        c, "Bedroom 1", [(288.0, 0.0), (576.0, 0.0), (576.0, 360.0), (288.0, 360.0)],
        h, lyr.id, room_type="bedroom", floor_pattern="carpet", room_number="103",
    )
    add_room(
        c, "Bedroom 2", [(288.0, 360.0), (456.0, 360.0), (456.0, 528.0), (288.0, 528.0)],
        h, lyr.id, room_type="bedroom", floor_pattern="carpet", room_number="104",
    )
    add_room(
        c, "Bath", [(456.0, 360.0), (576.0, 360.0), (576.0, 528.0), (456.0, 528.0)],
        h, lyr.id, room_type="bathroom", floor_pattern="tile_grid", room_number="105",
    )

    add_door(c, w_courth, 192.0, "sliding", 72.0, 80.0, lyr.id, axis="x")
    add_door(c, w_off, 120.0, "single", 32.0, 80.0, lyr.id, axis="y", swing="left")
    add_door(c, w_mid_v, 180.0, "single", 32.0, 80.0, lyr.id, axis="y", swing="left")
    add_door(c, w_s_h, 350.0, "single", 32.0, 80.0, lyr.id, axis="x", swing="left")
    add_door(c, w_s_bath, 410.0, "single", 30.0, 80.0, lyr.id, axis="y", swing="left")

    add_window(c, w_top, 156.0, "casement", 36.0, 36.0, lyr.id, axis="x")
    add_window(c, w_top, 432.0, "double_hung", 48.0, 48.0, lyr.id, axis="x")
    add_window(c, w_left, 120.0, "casement", 36.0, 48.0, lyr.id, axis="y")
    add_window(c, w_sbot, 372.0, "double_hung", 48.0, 48.0, lyr.id, axis="x")
    add_window(c, w_right, 180.0, "double_hung", 48.0, 48.0, lyr.id, axis="y")
    add_window(c, w_right, 444.0, "awning", 30.0, 24.0, lyr.id, axis="y")

    # Office furniture
    add_fixture(c, "desk", 48.0, 40.0, 0.0, lyr.id)
    add_fixture(c, "office_chair", 48.0, 72.0, 180.0, lyr.id)
    add_fixture(c, "bookshelf", 48.0, 231.0, 180.0, lyr.id)

    # Kitchen & Living
    add_fixture(c, "refrigerator", 120.0, 18.0, 0.0, lyr.id)
    add_fixture(c, "sink_base_cabinet", 156.0, 15.0, 0.0, lyr.id)
    add_fixture(c, "range_stove", 189.0, 16.0, 0.0, lyr.id)
    add_fixture(c, "base_cabinet", 216.0, 15.0, 0.0, lyr.id)
    add_fixture(c, "sofa", 220.0, 150.0, 90.0, lyr.id)

    # Bedrooms & Bath
    add_fixture(c, "bed_king", 480.0, 50.0, 0.0, lyr.id)
    add_fixture(c, "bed_queen", 372.0, 480.0, 180.0, lyr.id)
    add_fixture(c, "bathtub", 543.0, 510.0, 180.0, lyr.id)
    add_fixture(c, "toilet", 495.0, 511.0, 180.0, lyr.id)
    add_fixture(c, "vanity_single", 558.0, 420.0, 90.0, lyr.id)

    # Intersecting L-gable roof: North & South wing gables -> left & sbot are gable, others eave
    add_roof(c, [w_top, w_right, w_courtv, w_courth], [w_left, w_sbot], pitch_rise=6, overhang=18.0)

    meta = PlanMetadata(
        number=7,
        slug="l_shaped_courtyard_ranch",
        title="L-Shaped Courtyard Ranch + Office (48' x 44')",
        tier="Moderate",
        target_sqft=1536,
        stories=1,
        roof_summary="6/12 Intersecting L-Gable Roof (2 ridges + valley)",
        features_tested=[
            "6-vertex concave L-shaped exterior loop",
            "Intersecting gable roof solver (ridges + valley + hip junction)",
            "Office furniture suite + courtyard sliding glass door + 45 deg North azimuth",
        ],
        manual_steps=[
            ("6-Vertex L-Perimeter", [
                "Draw the clockwise L-shaped 6\" exterior loop: (0,0) -> (48',0) -> (48',44') -> (24',44') -> (24',20') -> (0,20') -> close.",
            ]),
            ("Interior Walls & Rooms", [
                "Add 4.5\" interior dividers at x=8' (Office), x=24' (Living/Bedroom 1), y=30' (Bed 2/Bath), and x=38' (Bath).",
                "Create Office, Living/Kitchen, Bedroom 1, Bedroom 2, and Bath rooms.",
            ]),
            ("Openings, Furniture, Compass & L-Roof", [
                "Place a 72\" sliding door onto the courtyard wall, office desk/chair/bookshelf, kitchen run, beds, and bath fixtures.",
                "Drag the North Compass to 45 degrees. Mark West and South-wing bottom walls as Gable, the other 4 exterior walls as Eave, and generate a 6/12 roof.",
            ]),
        ],
        qa_checklist=[
            "Does the L-shaped roof solver generate two intersecting ridges and a clean valley?",
            "Does rotating the North Compass persist cleanly in .esk and 3D sun direction?",
        ],
    )
    return meta, c


def build_plan_08_u_shaped_atrium_ranch() -> Tuple[PlanMetadata, QAPlanCanvas]:
    """Plan 08: 8-vertex U-shaped brick ranch with multi-wing hip roof."""
    c = QAPlanCanvas()
    _, lyr = add_level_and_layer(c, "Level 1")
    ext_w, int_w, h = 6.0, 4.5, 96.0
    # U-shape: back bar y=0..216 (x=0..576), left wing x=0..180 (y=216..408), right wing x=396..576 (y=216..408)
    pts = [
        (0.0, 0.0), (576.0, 0.0), (576.0, 408.0), (396.0, 408.0),
        (396.0, 216.0), (180.0, 216.0), (180.0, 408.0), (0.0, 408.0),
    ]
    ext_walls = add_closed_wall_loop(
        c, pts, ext_w, h, lyr.id, exterior_finish="Brick", right_finish="Brick"
    )
    w_l_div = add_interior_wall(
        c, (180.0, 0.0), (180.0, 216.0), int_w, h, lyr.id,
        left_color=(0.91, 0.93, 0.95), right_color=(0.95, 0.94, 0.90),
    )
    w_r_div = add_interior_wall(c, (396.0, 0.0), (396.0, 216.0), int_w, h, lyr.id)
    w_pb = add_interior_wall(c, (0.0, 216.0), (180.0, 216.0), int_w, h, lyr.id)
    w_rb = add_interior_wall(c, (396.0, 216.0), (576.0, 216.0), int_w, h, lyr.id)

    add_room(
        c, "Primary Bedroom", [(0.0, 0.0), (180.0, 0.0), (180.0, 216.0), (0.0, 216.0)],
        h, lyr.id, room_type="bedroom", floor_pattern="carpet", room_number="101",
    )
    add_room(
        c, "Primary Bath", [(0.0, 216.0), (180.0, 216.0), (180.0, 408.0), (0.0, 408.0)],
        h, lyr.id, room_type="bathroom", floor_pattern="tile_hex", room_number="102",
    )
    add_room(
        c, "Atrium Living & Kitchen", [(180.0, 0.0), (396.0, 0.0), (396.0, 216.0), (180.0, 216.0)],
        h, lyr.id, room_type="living", floor_pattern="wood_plank", room_number="103",
    )
    add_room(
        c, "Guest Suite", [(396.0, 0.0), (576.0, 0.0), (576.0, 216.0), (396.0, 216.0)],
        h, lyr.id, room_type="bedroom", floor_pattern="carpet", room_number="104",
    )
    add_room(
        c, "Den / Study", [(396.0, 216.0), (576.0, 216.0), (576.0, 408.0), (396.0, 408.0)],
        h, lyr.id, room_type="office", floor_pattern="wood_plank", room_number="105",
    )

    add_door(c, ext_walls[4], 288.0, "sliding", 72.0, 80.0, lyr.id, axis="x")
    add_door(c, w_l_div, 108.0, "single", 32.0, 80.0, lyr.id, axis="y", swing="right")
    add_door(c, w_pb, 90.0, "single", 30.0, 80.0, lyr.id, axis="x", swing="left")
    add_door(c, w_r_div, 108.0, "single", 32.0, 80.0, lyr.id, axis="y", swing="left")
    add_door(c, w_rb, 486.0, "single", 32.0, 80.0, lyr.id, axis="x", swing="left")

    add_window(c, ext_walls[0], 90.0, "double_hung", 48.0, 48.0, lyr.id, axis="x")
    add_window(c, ext_walls[0], 252.0, "casement", 36.0, 36.0, lyr.id, axis="x")
    add_window(c, ext_walls[0], 486.0, "double_hung", 48.0, 48.0, lyr.id, axis="x")
    add_window(c, ext_walls[3], 312.0, "casement", 48.0, 48.0, lyr.id, axis="y")

    add_fixture(c, "bed_king", 72.0, 45.0, 0.0, lyr.id)
    add_fixture(c, "bathtub", 33.0, 390.0, 0.0, lyr.id)
    add_fixture(c, "toilet", 100.0, 391.0, 180.0, lyr.id)
    add_fixture(c, "vanity_double", 145.0, 330.0, 90.0, lyr.id)
    add_fixture(c, "refrigerator", 216.0, 18.0, 0.0, lyr.id)
    add_fixture(c, "sink_base_cabinet", 252.0, 15.0, 0.0, lyr.id)
    add_fixture(c, "range_stove", 285.0, 16.0, 0.0, lyr.id)
    add_fixture(c, "sofa", 288.0, 120.0, 0.0, lyr.id)
    add_fixture(c, "bed_queen", 495.0, 44.0, 0.0, lyr.id)
    add_fixture(c, "desk", 486.0, 360.0, 180.0, lyr.id)

    # All 8 walls Eave -> multi-wing hip roof
    add_roof(c, ext_walls, [], pitch_rise=6, overhang=18.0)

    meta = PlanMetadata(
        number=8,
        slug="u_shaped_atrium_ranch",
        title="U-Shaped Brick Atrium Ranch (48' x 34')",
        tier="Moderate",
        target_sqft=1620,
        stories=1,
        roof_summary="6/12 U-Shaped Multi-Wing Hip Roof",
        features_tested=[
            "8-vertex concave U-shaped exterior loop with brick exterior finish",
            "Multi-wing straight-skeleton / hip roof generation on U-footprint",
            "Per-side wall color customization & multi-wing room layout",
        ],
        manual_steps=[
            ("8-Vertex U-Perimeter", [
                "Draw the 8-wall U-shaped exterior loop: top 48' 0\" wide, two 15' 0\" x 16' 0\" South wings framing an 18' 0\" x 16' 0\" center courtyard.",
                "Select exterior walls and set Exterior Finish to 'Brick'.",
            ]),
            ("Wing Dividers & Rooms", [
                "Add 4.5\" interior walls across the two courtyard corners (x=15', x=33', y=18') to create Primary Suite, Atrium Living/Kitchen, Guest Suite, and Den.",
            ]),
            ("Openings, Fixtures & U-Hip Roof", [
                "Place the 72\" sliding glass door overlooking the center courtyard plus windows and furniture.",
                "Mark all 8 exterior walls as Eave and solve the U-shaped 6/12 Hip roof.",
            ]),
        ],
        qa_checklist=[
            "Do all 8 hip edges solve cleanly with valleys at the two inner courtyard corners?",
            "Does brick exterior siding render properly in 3D alongside painted interior drywall?",
        ],
    )
    return meta, c


def build_plan_09_modern_flat_roof_loft() -> Tuple[PlanMetadata, QAPlanCanvas]:
    """Plan 09: 40'x28' modern 10' ceiling loft with 1/12 metal roof & Furniture layer."""
    c = QAPlanCanvas()
    lvl, lyr = add_level_and_layer(c, "Level 1", height=120.0)
    furn_lyr = add_extra_layer(c, "Level 1 — Furniture", lvl.id)
    ext_w, int_w, h = 6.0, 4.5, 120.0
    # 480" x 336" (40' x 28')
    w_top, w_right, w_bot, w_left = add_closed_wall_loop(
        c, [(0.0, 0.0), (480.0, 0.0), (480.0, 336.0), (0.0, 336.0)],
        ext_w, h, lyr.id, exterior_finish="Stucco", right_finish="Stucco",
    )
    w_bed_v = add_interior_wall(c, (312.0, 0.0), (312.0, 336.0), int_w, h, lyr.id)
    w_bath_h = add_interior_wall(c, (312.0, 192.0), (480.0, 192.0), int_w, h, lyr.id)

    add_room(
        c, "Open Loft & Kitchen", [(0.0, 0.0), (312.0, 0.0), (312.0, 336.0), (0.0, 336.0)],
        h, lyr.id, room_type="living", floor_pattern="concrete", room_number="101",
    )
    add_room(
        c, "Primary Bedroom", [(312.0, 0.0), (480.0, 0.0), (480.0, 192.0), (312.0, 192.0)],
        h, lyr.id, room_type="bedroom", floor_pattern="wood_plank", room_number="102",
    )
    add_room(
        c, "Primary Bath", [(312.0, 192.0), (480.0, 192.0), (480.0, 336.0), (312.0, 336.0)],
        h, lyr.id, room_type="bathroom", floor_pattern="tile_grid", room_number="103",
    )

    add_door(c, w_bot, 144.0, "double", 60.0, 84.0, lyr.id, axis="x")
    add_door(c, w_bed_v, 144.0, "single", 34.0, 84.0, lyr.id, axis="y", swing="left")
    add_door(c, w_bath_h, 396.0, "pocket", 32.0, 84.0, lyr.id, axis="x")

    add_window(c, w_top, 90.0, "casement", 36.0, 36.0, lyr.id, axis="x")
    add_window(c, w_top, 252.0, "picture", 72.0, 60.0, lyr.id, axis="x")
    add_window(c, w_left, 168.0, "picture", 96.0, 60.0, lyr.id, axis="y")
    add_window(c, w_top, 396.0, "casement", 48.0, 48.0, lyr.id, axis="x")

    # Modern kitchen run with tall pantry, wall oven, cooktop, hood, sink + island
    add_fixture(c, "tall_pantry", 24.0, 15.0, 0.0, lyr.id)
    add_fixture(c, "refrigerator", 54.0, 18.0, 0.0, lyr.id)
    add_fixture(c, "sink_base_cabinet", 90.0, 15.0, 0.0, lyr.id)
    add_fixture(c, "dishwasher", 120.0, 15.0, 0.0, lyr.id)
    add_fixture(c, "base_cabinet", 144.0, 15.0, 0.0, lyr.id)
    add_fixture(c, "cooktop", 144.0, 15.0, 0.0, lyr.id)
    add_fixture(c, "range_hood", 144.0, 13.0, 0.0, lyr.id)
    add_fixture(c, "wall_oven", 171.0, 15.0, 0.0, lyr.id)
    add_fixture(c, "island_cabinet", 120.0, 108.0, 0.0, lyr.id)

    # Furniture on dedicated layer for layer visibility/locking QA
    add_fixture(c, "sofa", 160.0, 240.0, 270.0, furn_lyr.id)
    add_fixture(c, "coffee_table", 210.0, 240.0, 90.0, furn_lyr.id)
    add_fixture(c, "tv_console", 300.0, 240.0, 90.0, furn_lyr.id)
    add_fixture(c, "bed_king", 420.0, 45.0, 0.0, furn_lyr.id)

    add_fixture(c, "shower_square", 456.0, 213.0, 0.0, lyr.id)
    add_fixture(c, "toilet", 456.0, 318.0, 180.0, lyr.id)
    add_fixture(c, "vanity_double", 360.0, 321.0, 180.0, lyr.id)

    add_roof(c, [w_top, w_right, w_bot, w_left], [], pitch_rise=1, overhang=24.0, material="metal")

    meta = PlanMetadata(
        number=9,
        slug="modern_flat_roof_loft",
        title="Modern 10'-Ceiling Flat-Slope Loft (40' x 28')",
        tier="Moderate",
        target_sqft=1120,
        stories=1,
        roof_summary="1/12 Standing-Seam Metal Low-Slope Roof (24\" overhangs)",
        features_tested=[
            "10' (120\") ceiling height + 84\" double entry door + 60\" picture windows",
            "Multi-layer organization (separate Furniture layer for visibility/lock toggles)",
            "Tall pantry, wall oven, drop-in cooktop, range hood & 1/12 metal roof",
        ],
        manual_steps=[
            ("10' Walls & Layers", [
                "Set Level 1 height to 10' 0\" (120\"). Draw a 40' 0\" x 28' 0\" exterior loop with Stucco finish.",
                "Add a second layer 'Level 1 — Furniture' in the Layers Panel.",
            ]),
            ("Loft Layout & Appliances", [
                "Partition East side at x = 26' 0\" and y = 16' 0\" for Primary Bedroom and Primary Bath.",
                "Place a 60\" x 84\" Double Entry Door on the South wall, a 36\" x 36\" kitchen casement "
                "window centered over the sink, and Picture Windows along the open North/West loft walls.",
                "Assemble the modern kitchen run (tall pantry, fridge, sink base, dishwasher, cooktop base + range hood, wall oven) and 72\" island.",
                "Switch to 'Level 1 — Furniture' to place the living room sofa/coffee table, TV console along the solid East loft divider wall, and king bed.",
            ]),
            ("Low-Slope Metal Roof", [
                "Mark all 4 exterior walls as Eave and generate a 1/12 Metal roof with 24\" overhangs.",
            ]),
        ],
        qa_checklist=[
            "Does toggling visibility or locking 'Level 1 — Furniture' hide/protect furniture cleanly?",
            "Do countertop drop-in cooktops and upper range hoods render above the base cabinet without snapping errors?",
        ],
    )
    return meta, c


def build_plan_10_accessible_inlaw_adu_suite() -> Tuple[PlanMetadata, QAPlanCanvas]:
    """Plan 10: 32'x24' accessible ADU with frame opening, ObjectGroup & custom metadata."""
    c = QAPlanCanvas()
    _, lyr = add_level_and_layer(c, "Level 1")
    ext_w, int_w, h = 6.0, 4.5, 96.0
    # 384" x 288" (32' x 24')
    w_top, w_right, w_bot, w_left = add_closed_wall_loop(
        c, [(0.0, 0.0), (384.0, 0.0), (384.0, 288.0), (0.0, 288.0)], ext_w, h, lyr.id
    )
    w_div_v = add_interior_wall(c, (216.0, 0.0), (216.0, 288.0), int_w, h, lyr.id)
    w_div_h = add_interior_wall(c, (216.0, 156.0), (384.0, 156.0), int_w, h, lyr.id)

    add_room(
        c, "Living / Kitchen", [(0.0, 0.0), (216.0, 0.0), (216.0, 288.0), (0.0, 288.0)],
        h, lyr.id, room_type="living", floor_pattern="wood_plank", room_number="101",
    )
    add_room(
        c, "Bedroom", [(216.0, 0.0), (384.0, 0.0), (384.0, 156.0), (216.0, 156.0)],
        h, lyr.id, room_type="bedroom", floor_pattern="wood_plank", room_number="102",
    )
    add_room(
        c, "Accessible Bath", [(216.0, 156.0), (384.0, 156.0), (384.0, 288.0), (216.0, 288.0)],
        h, lyr.id, room_type="bathroom", floor_pattern="tile_grid", room_number="103",
    )

    add_door(c, w_bot, 108.0, "single", 36.0, 80.0, lyr.id, axis="x", swing="left")
    add_door(c, w_div_v, 114.0, "frame", 36.0, 80.0, lyr.id, axis="y")
    add_door(c, w_div_v, 222.0, "pocket", 36.0, 80.0, lyr.id, axis="y")

    add_window(c, w_top, 60.0, "casement", 36.0, 36.0, lyr.id, axis="x")
    add_window(c, w_top, 168.0, "double_hung", 48.0, 48.0, lyr.id, axis="x")
    add_window(c, w_top, 300.0, "casement", 48.0, 48.0, lyr.id, axis="x")
    add_window(c, w_left, 144.0, "sliding", 60.0, 48.0, lyr.id, axis="y")

    add_fixture(c, "refrigerator", 24.0, 18.0, 0.0, lyr.id)
    add_fixture(c, "sink_base_cabinet", 60.0, 15.0, 0.0, lyr.id)
    add_fixture(c, "range_stove", 93.0, 16.0, 0.0, lyr.id)
    add_fixture(c, "base_cabinet", 120.0, 15.0, 0.0, lyr.id)

    sofa = add_fixture(
        c, "sofa", 52.0, 180.0, 270.0, lyr.id,
        custom_name="ADA Lounge Sofa", comment="Grouped living seating",
    )
    chair = add_fixture(c, "armchair", 136.0, 180.0, 90.0, lyr.id)
    tbl = add_fixture(c, "coffee_table", 94.0, 180.0, 90.0, lyr.id)
    grp = ObjectGroup(
        identifier=c.new_id("group"),
        name="Living Seating Group",
        member_ids=[sofa.identifier, chair.identifier, tbl.identifier],
        layer_id=lyr.id,
    )
    c.groups.append(grp)

    add_fixture(c, "bed_queen", 318.0, 44.0, 0.0, lyr.id)
    add_fixture(c, "shower_square", 360.0, 178.0, 0.0, lyr.id)
    add_fixture(c, "toilet", 300.0, 271.0, 180.0, lyr.id)
    add_fixture(c, "pedestal_sink", 355.0, 275.0, 180.0, lyr.id)

    add_roof(c, [w_top, w_right, w_bot, w_left], [], pitch_rise=6, overhang=18.0)

    meta = PlanMetadata(
        number=10,
        slug="accessible_inlaw_adu_suite",
        title="Accessible In-Law ADU Suite (32' x 24')",
        tier="Moderate",
        target_sqft=768,
        stories=1,
        roof_summary="6/12 Hip Roof (18\" overhangs)",
        features_tested=[
            "36\" accessible frame cased opening + 36\" pocket door",
            "Pedestal sink + roll-in square shower + ObjectGroup furniture grouping",
            "Custom object names and comments round-trip",
        ],
        manual_steps=[
            ("Perimeter & Dividers", [
                "Draw a 32' 0\" x 24' 0\" exterior rectangle (6\" walls), split vertically at x = 18' 0\" and horizontally at y = 13' 0\" on the East side.",
            ]),
            ("Accessible Openings & Grouping", [
                "Place a 36\" Frame cased opening into the Bedroom and a 36\" Pocket Door into the Accessible Bath.",
                "Place Sofa, Armchair, and Coffee Table in the Living area, select all three, and Group them (Ctrl+G).",
                "Set a custom name and comment on the Sofa in the Properties Dock.",
            ]),
            ("Bath & Hip Roof", [
                "Place Square Shower, Toilet, and Pedestal Sink in the Accessible Bath, then solve a 6/12 Hip roof.",
            ]),
        ],
        qa_checklist=[
            "Does dragging or rotating the grouped Living Seating Group move all 3 items together cleanly?",
            "Do custom names and comments survive Save -> Close -> Open .esk?",
        ],
    )
    return meta, c


SIMPLE_PLAN_BUILDERS: List[PlanBuilder] = [
    build_plan_01_tiny_studio_cabin,
    build_plan_02_bisected_one_bed_cottage,
    build_plan_03_detached_two_car_garage_workshop,
    build_plan_04_shotgun_narrow_tiny_home,
    build_plan_05_compact_square_hip_bungalow,
    build_plan_06_ranch_3bed_2bath_linear,
    build_plan_07_l_shaped_courtyard_ranch,
    build_plan_08_u_shaped_atrium_ranch,
    build_plan_09_modern_flat_roof_loft,
    build_plan_10_accessible_inlaw_adu_suite,
]
