"""Plans 11–20 (Intermediate-Complex to Complex): curved, sloped, multi-story, and custom homes.

All coordinates are in model **inches** (Y-down). Each builder returns
``(PlanMetadata, QAPlanCanvas)`` ready for ``write_plan_artifacts``.
"""

from __future__ import annotations

import math
from typing import List, Tuple

from EstiSketch.components import Arc, Circle, Polyline, Wall

from .builder_helpers import (
    Point,
    PlanMetadata,
    QAPlanCanvas,
    add_closed_wall_loop,
    add_dimension_chain,
    add_dining_set,
    add_door,
    add_fixture,
    add_floor_opening,
    add_interior_wall,
    add_leader,
    add_level_and_layer,
    add_roof,
    add_room,
    add_stair,
    add_wall,
    add_window,
)
from .plans_simple import PlanBuilder


def _arc_points(
    cx: float,
    cy: float,
    radius: float,
    start_deg: float,
    end_deg: float,
    steps: int = 16,
) -> List[Point]:
    pts: List[Point] = []
    for i in range(steps + 1):
        ang = math.radians(start_deg + (end_deg - start_deg) * (i / steps))
        pts.append((cx + radius * math.cos(ang), cy + radius * math.sin(ang)))
    return pts


def build_plan_11_bay_window_curved_sunroom() -> Tuple[PlanMetadata, QAPlanCanvas]:
    """Plan 11: 36'x26' main gable house with curved arc sunroom and patio primitives."""
    c = QAPlanCanvas()
    _, lyr = add_level_and_layer(c, "Level 1")
    ext_w, int_w, h = 6.0, 4.5, 96.0

    # Main 36' x 26' (432" x 312") straight loop
    w_top, w_right, w_bot, w_left = add_closed_wall_loop(
        c, [(0.0, 0.0), (432.0, 0.0), (432.0, 312.0), (0.0, 312.0)], ext_w, h, lyr.id
    )
    # Curved sunroom bowing East from (432, 60) -> (432, 252), center (432, 156), R=96"
    w_arc = add_wall(
        c,
        (432.0, 60.0),
        (432.0, 252.0),
        ext_w,
        h,
        lyr.id,
        exterior=True,
        footer=True,
        is_curved=True,
        arc_center=(432.0, 156.0),
        arc_radius=96.0,
        right_finish="Hardie Lap Siding",
    )
    c.wall_sets.append([w_arc])

    # Interior divisions (West bedrooms/baths x=0..180, East great room x=180..432)
    w_div_v = add_interior_wall(c, (180.0, 0.0), (180.0, 312.0), int_w, h, lyr.id)
    w_div_h1 = add_interior_wall(c, (0.0, 144.0), (180.0, 144.0), int_w, h, lyr.id)
    w_div_h2 = add_interior_wall(c, (0.0, 216.0), (180.0, 216.0), int_w, h, lyr.id)

    add_room(
        c, "Bedroom 1", [(0.0, 0.0), (180.0, 0.0), (180.0, 144.0), (0.0, 144.0)],
        h, lyr.id, room_type="bedroom", floor_pattern="carpet", room_number="101",
    )
    add_room(
        c, "Bath", [(0.0, 144.0), (180.0, 144.0), (180.0, 216.0), (0.0, 216.0)],
        h, lyr.id, room_type="bathroom", floor_pattern="tile_grid", room_number="102",
    )
    add_room(
        c, "Bedroom 2", [(0.0, 216.0), (180.0, 216.0), (180.0, 312.0), (0.0, 312.0)],
        h, lyr.id, room_type="bedroom", floor_pattern="carpet", room_number="103",
    )
    add_room(
        c, "Great Room & Kitchen", [(180.0, 0.0), (432.0, 0.0), (432.0, 312.0), (180.0, 312.0)],
        h, lyr.id, room_type="living", floor_pattern="wood_plank", room_number="104",
    )
    sunroom_pts = _arc_points(432.0, 156.0, 96.0, -90.0, 90.0, steps=16)
    add_room(
        c, "Curved Sunroom", sunroom_pts, h, lyr.id,
        room_type="living", floor_pattern="tile_herringbone", room_number="105",
    )

    add_door(c, w_bot, 300.0, "single", 36.0, 80.0, lyr.id, axis="x", swing="left")
    add_door(c, w_div_v, 108.0, "single", 32.0, 80.0, lyr.id, axis="y", swing="left")
    add_door(c, w_div_v, 180.0, "single", 30.0, 80.0, lyr.id, axis="y", swing="left")
    add_door(c, w_div_v, 252.0, "single", 32.0, 80.0, lyr.id, axis="y", swing="right")
    add_door(c, w_right, 156.0, "frame", 96.0, 84.0, lyr.id, axis="y")

    add_window(c, w_top, 90.0, "double_hung", 48.0, 48.0, lyr.id, axis="x")
    add_window(c, w_top, 252.0, "casement", 36.0, 36.0, lyr.id, axis="x")
    add_window(c, w_left, 264.0, "double_hung", 42.0, 48.0, lyr.id, axis="y")
    # Curved wall windows along the sunroom arc
    add_window(c, w_arc, 0.25, "casement", 36.0, 54.0, lyr.id)
    add_window(c, w_arc, 0.50, "picture", 48.0, 54.0, lyr.id)
    add_window(c, w_arc, 0.75, "casement", 36.0, 54.0, lyr.id)

    # Kitchen & Sunroom furniture
    add_fixture(c, "refrigerator", 216.0, 18.0, 0.0, lyr.id)
    add_fixture(c, "sink_base_cabinet", 252.0, 15.0, 0.0, lyr.id)
    add_fixture(c, "dishwasher", 282.0, 15.0, 0.0, lyr.id)
    add_fixture(c, "range_stove", 309.0, 16.0, 0.0, lyr.id)
    add_fixture(c, "sofa", 288.0, 156.0, 270.0, lyr.id)
    add_fixture(c, "armchair", 494.0, 156.0, 90.0, lyr.id)
    add_fixture(c, "bed_queen", 80.0, 44.0, 0.0, lyr.id)
    add_fixture(c, "bed_twin", 80.0, 270.0, 180.0, lyr.id)
    add_fixture(c, "bathtub", 33.0, 162.0, 0.0, lyr.id)
    add_fixture(c, "toilet", 90.0, 161.0, 0.0, lyr.id)
    add_fixture(c, "vanity_single", 125.0, 203.0, 180.0, lyr.id)

    # Drafting primitives: outdoor patio deck outline & planter circle/arc
    c.polyline_sets.append([
        Polyline((432.0, 252.0), (540.0, 252.0), identifier=c.new_id("polyline"), layer_id=lyr.id),
        Polyline((540.0, 252.0), (540.0, 312.0), identifier=c.new_id("polyline"), layer_id=lyr.id),
        Polyline((540.0, 312.0), (432.0, 312.0), identifier=c.new_id("polyline"), layer_id=lyr.id),
    ])
    c.circles.append(Circle((504.0, 282.0), 16.0, identifier=c.new_id("circle"), layer_id=lyr.id))
    c.arcs.append(
        Arc((432.0, 156.0), 114.0, -math.pi / 2.0, math.pi / 2.0,
            identifier=c.new_id("arc"), layer_id=lyr.id)
    )

    add_roof(c, [w_top, w_bot], [w_left, w_right], pitch_rise=6, overhang=18.0)
    add_roof(c, [w_arc], [], pitch_rise=5, overhang=12.0)

    meta = PlanMetadata(
        number=11,
        slug="bay_window_curved_sunroom",
        title="Curved Sunroom & Patio Residence (36' x 26' + Bow)",
        tier="Intermediate-Complex",
        target_sqft=1036,
        stories=1,
        roof_summary="6/12 Gable Main Roof + 5/12 Conical Sunroom Roof",
        features_tested=[
            "Curved arc wall (Shift+C while drawing) hosting 3 curved-wall windows",
            "Conical/radial curved-wall roof automatically tessellated over the sunroom bow",
            "Wide 96\" cased frame opening separating main house & curved sunroom",
            "2D drafting primitives (Polyline patio, Circle planter, Arc paver border)",
        ],
        manual_steps=[
            ("Main Shell & Curved Sunroom", [
                "Draw the 36' 0\" x 26' 0\" rectangular main shell (6\" walls).",
                (
                    "Start a 6\" wall on the East exterior wall at (36' 0\", 5' 0\"), end at "
                    "(36' 0\", 21' 0\"), press Shift+C for Curve Mode, and click the bulge at "
                    "(44' 0\", 13' 0\") to form an 8' 0\" radius arc."
                ),
            ]),
            ("Rooms, Curved Windows & Primitives", [
                "Partition the West side into Bed 1, Bath, and Bed 2; add a 96\" Frame opening on the East main wall into the Curved Sunroom.",
                "Place 3 windows directly along the curved sunroom wall and verify curved cuts in 3D.",
                "Draw the SE patio outline with Polylines, plus a Circle and Arc detail.",
            ]),
            ("Roof & Check", [
                "Mark main North & South walls as Eave and main West & East header walls as Gable, then generate a 6/12 roof (18\" overhang).",
                "Select only the curved sunroom arc wall, mark it as Eave, and generate a 5/12 conical roof (12\" overhang) over the sunroom.",
            ]),
        ],
        qa_checklist=[
            "Do all 3 windows follow the curved wall tangent and cut clean curved openings in 3D?",
            "Does the curved sunroom room polygon align cleanly with the arc wall?",
            "Does the 5/12 conical sunroom roof cleanly cover the curved sunroom bay in both 2D and 3D?",
        ],
    )
    return meta, c


def build_plan_12_cathedral_sloped_wall_chalet() -> Tuple[PlanMetadata, QAPlanCanvas]:
    """Plan 12: 40'x30' chalet with sloped gable-end & vaulted interior walls + 10/12 roof."""
    c = QAPlanCanvas()
    _, lyr = add_level_and_layer(c, "Level 1", height=96.0)
    ext_w, int_w, low_h = 6.0, 4.5, 96.0
    peak_h = low_h + 180.0 * (10.0 / 12.0)  # 246.0" (20' 6") matching 10/12 roof at y=180" ridge

    # North/South eave walls at 96", West/East gable walls split at ridge y=180 rising to 168"
    w_top = add_wall(
        c, (0.0, 0.0), (480.0, 0.0), ext_w, low_h, lyr.id,
        exterior=True, footer=True, exterior_finish="Stone Veneer", right_finish="Stone Veneer",
    )
    w_r_n = add_wall(
        c, (480.0, 0.0), (480.0, 180.0), ext_w, low_h, lyr.id,
        height_at_end=peak_h, exterior=True, footer=True,
        exterior_finish="Stone Veneer", right_finish="Stone Veneer",
    )
    w_r_s = add_wall(
        c, (480.0, 180.0), (480.0, 360.0), ext_w, peak_h, lyr.id,
        height_at_end=low_h, exterior=True, footer=True,
        exterior_finish="Stone Veneer", right_finish="Stone Veneer",
    )
    w_bot = add_wall(
        c, (480.0, 360.0), (0.0, 360.0), ext_w, low_h, lyr.id,
        exterior=True, footer=True, exterior_finish="Stone Veneer", right_finish="Stone Veneer",
    )
    w_l_s = add_wall(
        c, (0.0, 360.0), (0.0, 180.0), ext_w, low_h, lyr.id,
        height_at_end=peak_h, exterior=True, footer=True,
        exterior_finish="Stone Veneer", right_finish="Stone Veneer",
    )
    w_l_n = add_wall(
        c, (0.0, 180.0), (0.0, 0.0), ext_w, peak_h, lyr.id,
        height_at_end=low_h, exterior=True, footer=True,
        exterior_finish="Stone Veneer", right_finish="Stone Veneer",
    )
    c.wall_sets.append([w_top, w_r_n, w_r_s, w_bot, w_l_s, w_l_n])

    # Vaulted interior divider at x=288 split at ridge y=180
    w_div_n = add_interior_wall(c, (288.0, 0.0), (288.0, 180.0), int_w, low_h, lyr.id, height_at_end=peak_h)
    w_div_s = add_interior_wall(c, (288.0, 180.0), (288.0, 360.0), int_w, peak_h, lyr.id, height_at_end=low_h)
    w_bath_h = add_interior_wall(c, (288.0, 144.0), (480.0, 144.0), int_w, low_h, lyr.id)
    w_bed_h = add_interior_wall(c, (288.0, 216.0), (480.0, 216.0), int_w, low_h, lyr.id)

    add_room(
        c, "Vaulted Great Room", [(0.0, 0.0), (288.0, 0.0), (288.0, 360.0), (0.0, 360.0)],
        low_h, lyr.id, room_type="living", floor_pattern="wood_plank", room_number="101",
        ceiling_type="cathedral",
    )
    add_room(
        c, "Bedroom 1", [(288.0, 0.0), (480.0, 0.0), (480.0, 144.0), (288.0, 144.0)],
        low_h, lyr.id, room_type="bedroom", floor_pattern="carpet", room_number="102",
    )
    add_room(
        c, "Bath", [(288.0, 144.0), (480.0, 144.0), (480.0, 216.0), (288.0, 216.0)],
        low_h, lyr.id, room_type="bathroom", floor_pattern="tile_grid", room_number="103",
    )
    add_room(
        c, "Bedroom 2", [(288.0, 216.0), (480.0, 216.0), (480.0, 360.0), (288.0, 360.0)],
        low_h, lyr.id, room_type="bedroom", floor_pattern="carpet", room_number="104",
    )

    add_door(c, w_bot, 144.0, "double", 60.0, 80.0, lyr.id, axis="x")
    add_door(c, w_div_n, 108.0, "single", 32.0, 80.0, lyr.id, axis="y", swing="left")
    add_door(c, w_div_s, 198.0, "single", 30.0, 80.0, lyr.id, axis="y", swing="left")
    add_door(c, w_div_s, 252.0, "single", 32.0, 80.0, lyr.id, axis="y", swing="right")

    add_window(c, w_top, 60.0, "casement", 36.0, 36.0, lyr.id, axis="x")
    add_window(c, w_top, 180.0, "picture", 72.0, 48.0, lyr.id, axis="x")
    add_window(c, w_l_n, 90.0, "picture", 48.0, 60.0, lyr.id, axis="y")
    add_window(c, w_l_s, 270.0, "picture", 48.0, 60.0, lyr.id, axis="y")

    add_fixture(c, "refrigerator", 24.0, 18.0, 0.0, lyr.id)
    add_fixture(c, "sink_base_cabinet", 60.0, 15.0, 0.0, lyr.id)
    add_fixture(c, "range_stove", 93.0, 16.0, 0.0, lyr.id)
    add_dining_set(c, 150.0, 110.0, False, lyr.id)
    add_fixture(c, "sofa", 120.0, 240.0, 180.0, lyr.id)
    add_fixture(c, "bed_queen", 390.0, 44.0, 0.0, lyr.id)
    add_fixture(c, "bathtub", 447.0, 162.0, 180.0, lyr.id)
    add_fixture(c, "toilet", 390.0, 161.0, 0.0, lyr.id)
    add_fixture(c, "vanity_single", 355.0, 203.0, 180.0, lyr.id)
    add_fixture(c, "bed_queen", 390.0, 314.0, 180.0, lyr.id)

    add_roof(c, [w_top, w_bot], [w_r_n, w_r_s, w_l_s, w_l_n], pitch_rise=10, overhang=24.0)

    meta = PlanMetadata(
        number=12,
        slug="cathedral_sloped_wall_chalet",
        title="Cathedral Sloped-Wall Mountain Chalet (40' x 30')",
        tier="Intermediate-Complex",
        target_sqft=1200,
        stories=1,
        roof_summary="10/12 Steep Chalet Gable Roof (24\" overhangs)",
        features_tested=[
            "Sloped walls (height 8' 0\" -> height_at_end 20' 6\") matched to 10/12 roof ridge",
            "Cathedral ceiling (ceiling_type='cathedral') pitched along overlying roof planes in 3D",
            "Steep 10/12 gable roof & Stone Veneer exterior finish",
            "Split-wall roof generation across collinear gable segments",
        ],
        manual_steps=[
            ("Perimeter & Split Sloped Walls", [
                "Draw a 40' 0\" x 30' 0\" exterior shell (6\" walls, Stone Veneer finish).",
                "Select West and East walls and use Split Wall to divide each at midpoint y = 15' 0\".",
                (
                    "In Properties Dock, set Start Height = 8' 0\" and End Height = 20' 6\" "
                    "(or vice versa) so both halves slope at 10/12 up to the ridge."
                ),
            ]),
            ("Vaulted Divider & Chalet Layout", [
                (
                    "Draw the interior divider at x = 24' 0\" split at y = 15' 0\" with matching "
                    "sloped heights (8' 0\" -> 20' 6\")."
                ),
                (
                    "Add East bedroom/bath horizontal partitions and rooms, set Vaulted Great Room "
                    "Ceiling Type to Cathedral (Follow Roof), and place double entry door, tall "
                    "picture windows, and furnishings."
                ),
            ]),
            ("Steep 10/12 Roof", [
                "Mark North & South walls as Eave and all 4 West/East gable segments as Gable; generate a 10/12 roof with 24\" overhangs.",
            ]),
        ],
        qa_checklist=[
            "Do the sloped wall triangles meet the 10/12 roof peak cleanly at 20' 6\" without pitch mismatch?",
            "Does the cathedral ceiling pitch cleanly beneath the roof slopes without protruding outside?",
            "Does the roof solver treat the two split gable segments per side as valid gable ends?",
        ],
    )
    return meta, c


def build_plan_13_simple_two_story_colonial() -> Tuple[PlanMetadata, QAPlanCanvas]:
    """Plan 13: 32'x24' 2-story colonial with straight staircase & automatic stair hole."""
    c = QAPlanCanvas()
    lvl1, lyr1 = add_level_and_layer(c, "Level 1", elevation=0.0, height=96.0, floor_thickness=10.0)
    lvl2, lyr2 = add_level_and_layer(c, "Level 2", elevation=106.0, height=96.0, floor_thickness=10.0)
    ext_w, int_w, h = 6.0, 4.5, 96.0
    box = [(0.0, 0.0), (384.0, 0.0), (384.0, 288.0), (0.0, 288.0)]

    # Level 1 (32' x 24')
    w1_top, w1_right, w1_bot, w1_left = add_closed_wall_loop(c, box, ext_w, h, lyr1.id)
    w1_div_v = add_interior_wall(c, (156.0, 0.0), (156.0, 288.0), int_w, h, lyr1.id)
    w1_bath = add_interior_wall(c, (0.0, 192.0), (156.0, 192.0), int_w, h, lyr1.id)

    add_room(
        c, "Kitchen / Dining", [(0.0, 0.0), (156.0, 0.0), (156.0, 192.0), (0.0, 192.0)],
        h, lyr1.id, room_type="kitchen", floor_pattern="tile_grid", room_number="101",
    )
    add_room(
        c, "Powder Room", [(0.0, 192.0), (156.0, 192.0), (156.0, 288.0), (0.0, 288.0)],
        h, lyr1.id, room_type="bathroom", floor_pattern="tile_hex", room_number="102",
    )
    add_room(
        c, "Living & Stair Hall", [(156.0, 0.0), (384.0, 0.0), (384.0, 288.0), (156.0, 288.0)],
        h, lyr1.id, room_type="living", floor_pattern="wood_plank", room_number="103",
    )

    add_door(c, w1_bot, 270.0, "single", 36.0, 80.0, lyr1.id, axis="x", swing="left")
    add_door(c, w1_div_v, 114.0, "frame", 48.0, 80.0, lyr1.id, axis="y")
    add_door(c, w1_div_v, 240.0, "single", 30.0, 80.0, lyr1.id, axis="y", swing="right")
    add_window(c, w1_top, 60.0, "casement", 36.0, 36.0, lyr1.id, axis="x")
    add_window(c, w1_right, 160.0, "double_hung", 48.0, 48.0, lyr1.id, axis="y")

    add_fixture(c, "refrigerator", 24.0, 18.0, 0.0, lyr1.id)
    add_fixture(c, "sink_base_cabinet", 60.0, 15.0, 0.0, lyr1.id)
    add_fixture(c, "range_stove", 93.0, 16.0, 0.0, lyr1.id)
    add_fixture(c, "toilet", 28.0, 271.0, 180.0, lyr1.id)
    add_fixture(c, "pedestal_sink", 70.0, 275.0, 180.0, lyr1.id)
    add_fixture(c, "sofa", 280.0, 180.0, 90.0, lyr1.id)

    # Straight stair flush against North exterior wall at (204, 21) going East (+X) 136.5" -> x=340.5
    add_stair(
        c, (204.0, 21.0), 0.0, lvl1.id, lvl2.id, lyr1.id,
        stair_type="straight", width=36.0, total_rise=106.0, num_steps=14, tread_depth=10.5,
    )

    # Level 2
    w2_top, w2_right, w2_bot, w2_left = add_closed_wall_loop(
        c, box, ext_w, h, lyr2.id, footer=False
    )
    w2_h_hall = add_interior_wall(c, (0.0, 120.0), (384.0, 120.0), int_w, h, lyr2.id)
    w2_v_n = add_interior_wall(c, (132.0, 0.0), (132.0, 120.0), int_w, h, lyr2.id)
    w2_v_s = add_interior_wall(c, (180.0, 120.0), (180.0, 288.0), int_w, h, lyr2.id)
    w2_v_bath = add_interior_wall(c, (264.0, 120.0), (264.0, 288.0), int_w, h, lyr2.id)

    add_room(
        c, "Upper Hall", [(132.0, 0.0), (384.0, 0.0), (384.0, 120.0), (132.0, 120.0)],
        h, lyr2.id, room_type="hallway", floor_pattern="wood_plank", room_number="201",
    )
    add_room(
        c, "Bedroom 1", [(0.0, 0.0), (132.0, 0.0), (132.0, 120.0), (0.0, 120.0)],
        h, lyr2.id, room_type="bedroom", floor_pattern="carpet", room_number="202",
    )
    add_room(
        c, "Bedroom 2", [(0.0, 120.0), (180.0, 120.0), (180.0, 288.0), (0.0, 288.0)],
        h, lyr2.id, room_type="bedroom", floor_pattern="carpet", room_number="203",
    )
    add_room(
        c, "Full Bath", [(180.0, 120.0), (264.0, 120.0), (264.0, 288.0), (180.0, 288.0)],
        h, lyr2.id, room_type="bathroom", floor_pattern="tile_grid", room_number="204",
    )
    add_room(
        c, "Bedroom 3", [(264.0, 120.0), (384.0, 120.0), (384.0, 288.0), (264.0, 288.0)],
        h, lyr2.id, room_type="bedroom", floor_pattern="carpet", room_number="205",
    )

    add_door(c, w2_v_n, 84.0, "single", 32.0, 80.0, lyr2.id, axis="y", swing="left")
    add_door(c, w2_h_hall, 156.0, "single", 32.0, 80.0, lyr2.id, axis="x", swing="left")
    add_door(c, w2_h_hall, 222.0, "single", 30.0, 80.0, lyr2.id, axis="x", swing="left")
    add_door(c, w2_h_hall, 324.0, "single", 32.0, 80.0, lyr2.id, axis="x", swing="right")
    add_window(c, w2_top, 66.0, "double_hung", 42.0, 48.0, lyr2.id, axis="x")
    add_window(c, w2_bot, 84.0, "double_hung", 42.0, 48.0, lyr2.id, axis="x")
    add_window(c, w2_bot, 324.0, "double_hung", 42.0, 48.0, lyr2.id, axis="x")

    add_fixture(c, "bed_twin", 48.0, 42.0, 0.0, lyr2.id)
    add_fixture(c, "bed_queen", 80.0, 240.0, 180.0, lyr2.id)
    add_fixture(c, "bathtub", 231.0, 270.0, 180.0, lyr2.id)
    add_fixture(c, "toilet", 198.0, 180.0, 270.0, lyr2.id)
    add_fixture(c, "vanity_single", 248.0, 220.0, 90.0, lyr2.id)
    add_fixture(c, "bed_twin", 324.0, 240.0, 180.0, lyr2.id)

    add_roof(c, [w2_top, w2_bot], [w2_left, w2_right], pitch_rise=6, overhang=18.0)

    meta = PlanMetadata(
        number=13,
        slug="simple_two_story_colonial",
        title="2-Story Colonial with Straight Staircase (32' x 24')",
        tier="Intermediate-Complex",
        target_sqft=1536,
        stories=2,
        roof_summary="6/12 Level 2 Gable Roof (18\" overhangs)",
        features_tested=[
            "2-story level elevation (0\" & 106\") + Level Ghosting reference alignment",
            "Straight staircase hugging North exterior wall spanning Level 1 -> Level 2",
            "3-bedroom 1.5-bath upper-level room layout + Level 2 roof",
        ],
        manual_steps=[
            ("Level 1 Shell & Straight Stair", [
                "On Level 1, draw a 32' 0\" x 24' 0\" exterior loop (6\" walls, 8' 0\" tall).",
                (
                    "Divide Kitchen/Dining (NW, 13' 0\" x 16' 0\") and fully walled Powder Room "
                    "(SW, 13' 0\" x 8' 0\"), then place Kitchen, Powder Room, and Living furniture."
                ),
                (
                    "Use Add Stair (Straight, 36\" wide, 14 steps, Total Rise 8' 10\") flush "
                    "against the North wall at (17' 0\", 1' 9\") pointing East (+X)."
                ),
            ]),
            ("Level 2 Shell, Stair Cutout & Rooms", [
                "Add Level 2 (elevation 8' 10\", height 8' 0\"). Enable Ghost Level 1 to trace the exact 32' 0\" x 24' 0\" perimeter directly above Level 1.",
                "Partition Level 2 into Upper Hall (covering the stair landing), 3 Bedrooms, and Full Bath with unobstructed door clearance.",
                "Verify the automatic stair hole appears in Upper Hall on Level 2 and passes into 3D cleanly.",
            ]),
            ("Level 2 Roof", [
                "On Level 2, mark North & South walls as Eave, West & East as Gable, and generate a 6/12 roof.",
            ]),
        ],
        qa_checklist=[
            "Does the Level 2 Upper Hall automatically cut a clean floor opening above the Level 1 straight stair?",
            "When Level 1 is isolated in 3D view, are Level 2 roofs and gable infills cleanly hidden?",
            "Is the Powder Room completely enclosed by walls on all 4 sides and clear of stairs/doors?",
        ],
    )
    return meta, c


def build_plan_14_two_story_attached_garage_hip() -> Tuple[PlanMetadata, QAPlanCanvas]:
    """Plan 14: 2-story 36'x26' main + 20'x22' Level 1 slab garage with L-stair & dual roofs."""
    c = QAPlanCanvas()
    lvl1, lyr1 = add_level_and_layer(c, "Level 1", elevation=0.0, height=96.0, floor_thickness=10.0)
    lvl2, lyr2 = add_level_and_layer(c, "Level 2", elevation=106.0, height=96.0, floor_thickness=10.0)
    ext_w, int_w, h = 6.0, 4.5, 96.0

    # Level 1 main 36'x26' (432"x312"), East wall split at y=48 for shared garage wall
    w1_top = add_wall(c, (0.0, 0.0), (432.0, 0.0), ext_w, h, lyr1.id, exterior=True, footer=True)
    w1_r_top = add_wall(c, (432.0, 0.0), (432.0, 48.0), ext_w, h, lyr1.id, exterior=True, footer=True)
    w1_r_shared = add_wall(c, (432.0, 48.0), (432.0, 312.0), ext_w, h, lyr1.id, exterior=True, footer=True)
    w1_bot = add_wall(c, (432.0, 312.0), (0.0, 312.0), ext_w, h, lyr1.id, exterior=True, footer=True)
    w1_left = add_wall(c, (0.0, 312.0), (0.0, 0.0), ext_w, h, lyr1.id, exterior=True, footer=True)
    c.wall_sets.append([w1_top, w1_r_top, w1_r_shared, w1_bot, w1_left])

    # Attached 20'x22' (240"x264") garage loop sharing w1_r_shared
    wg_top = add_wall(c, (432.0, 48.0), (672.0, 48.0), ext_w, h, lyr1.id, exterior=True, footer=True)
    wg_right = add_wall(c, (672.0, 48.0), (672.0, 312.0), ext_w, h, lyr1.id, exterior=True, footer=True)
    wg_bot = add_wall(c, (672.0, 312.0), (432.0, 312.0), ext_w, h, lyr1.id, exterior=True, footer=True)
    c.wall_sets.append([wg_top, wg_right, wg_bot])

    w1_kit = add_interior_wall(c, (240.0, 0.0), (240.0, 156.0), int_w, h, lyr1.id)
    w1_mud = add_interior_wall(c, (240.0, 156.0), (432.0, 156.0), int_w, h, lyr1.id)
    w1_bath = add_interior_wall(c, (240.0, 156.0), (240.0, 312.0), int_w, h, lyr1.id)

    add_room(
        c, "Living & Dining", [(0.0, 0.0), (240.0, 0.0), (240.0, 312.0), (0.0, 312.0)],
        h, lyr1.id, room_type="living", floor_pattern="wood_plank", room_number="101",
    )
    add_room(
        c, "Kitchen", [(240.0, 0.0), (432.0, 0.0), (432.0, 156.0), (240.0, 156.0)],
        h, lyr1.id, room_type="kitchen", floor_pattern="tile_grid", room_number="102",
    )
    add_room(
        c, "Mudroom & Half Bath", [(240.0, 156.0), (432.0, 156.0), (432.0, 312.0), (240.0, 312.0)],
        h, lyr1.id, room_type="bathroom", floor_pattern="tile_hex", room_number="103",
    )
    add_room(
        c, "2-Car Garage", [(432.0, 48.0), (672.0, 48.0), (672.0, 312.0), (432.0, 312.0)],
        h, lyr1.id, room_type="garage", floor_pattern="concrete", is_slab=True,
        slab_thickness=6.0, room_number="104",
    )

    add_door(c, w1_bot, 120.0, "single", 36.0, 80.0, lyr1.id, axis="x", swing="left")
    add_door(c, w1_kit, 78.0, "frame", 60.0, 80.0, lyr1.id, axis="y")
    add_door(c, w1_bath, 234.0, "single", 32.0, 80.0, lyr1.id, axis="y", swing="right")
    add_door(c, w1_r_shared, 234.0, "single", 34.0, 80.0, lyr1.id, axis="y", swing="left")
    add_door(c, wg_bot, 552.0, "garage", 192.0, 84.0, lyr1.id, axis="x")

    add_window(c, w1_top, 160.0, "picture", 72.0, 48.0, lyr1.id, axis="x")
    add_window(c, w1_top, 300.0, "casement", 36.0, 36.0, lyr1.id, axis="x")
    add_window(c, w1_left, 220.0, "double_hung", 48.0, 48.0, lyr1.id, axis="y")

    add_fixture(c, "refrigerator", 264.0, 18.0, 0.0, lyr1.id)
    add_fixture(c, "sink_base_cabinet", 300.0, 15.0, 0.0, lyr1.id)
    add_fixture(c, "dishwasher", 330.0, 15.0, 0.0, lyr1.id)
    add_fixture(c, "range_stove", 357.0, 16.0, 0.0, lyr1.id)
    add_fixture(c, "toilet", 336.0, 174.0, 0.0, lyr1.id)
    add_fixture(c, "pedestal_sink", 384.0, 170.0, 0.0, lyr1.id)
    add_fixture(c, "washer", 280.0, 294.0, 180.0, lyr1.id)
    add_fixture(c, "dryer", 310.0, 294.0, 180.0, lyr1.id)
    add_fixture(c, "sofa", 60.0, 230.0, 270.0, lyr1.id)

    # L-shaped stair flush against North & West exterior walls (start at (102, 21) West, turn South)
    add_stair(
        c, (102.0, 21.0), math.pi, lvl1.id, lvl2.id, lyr1.id,
        stair_type="L-shaped", width=36.0, total_rise=106.0, num_steps=14,
        tread_depth=10.5, landing_depth=36.0, turn_direction="left", steps_before_landing=7,
    )

    # Level 2 over 36'x26' main box
    w2_top, w2_right, w2_bot, w2_left = add_closed_wall_loop(
        c, [(0.0, 0.0), (432.0, 0.0), (432.0, 312.0), (0.0, 312.0)],
        ext_w, h, lyr2.id, footer=False,
    )
    w2_v1 = add_interior_wall(c, (216.0, 0.0), (216.0, 312.0), int_w, h, lyr2.id)
    w2_h1 = add_interior_wall(c, (216.0, 156.0), (432.0, 156.0), int_w, h, lyr2.id)
    w2_pb = add_interior_wall(c, (0.0, 192.0), (216.0, 192.0), int_w, h, lyr2.id)

    add_room(
        c, "Upper Hall & Primary Bedroom", [(0.0, 0.0), (216.0, 0.0), (216.0, 192.0), (0.0, 192.0)],
        h, lyr2.id, room_type="bedroom", floor_pattern="wood_plank", room_number="201",
    )
    add_room(
        c, "Primary Bath", [(0.0, 192.0), (216.0, 192.0), (216.0, 312.0), (0.0, 312.0)],
        h, lyr2.id, room_type="bathroom", floor_pattern="tile_grid", room_number="202",
    )
    add_room(
        c, "Bedroom 2", [(216.0, 0.0), (432.0, 0.0), (432.0, 156.0), (216.0, 156.0)],
        h, lyr2.id, room_type="bedroom", floor_pattern="carpet", room_number="203",
    )
    add_room(
        c, "Bedroom 3", [(216.0, 156.0), (432.0, 156.0), (432.0, 312.0), (216.0, 312.0)],
        h, lyr2.id, room_type="bedroom", floor_pattern="carpet", room_number="204",
    )

    add_door(c, w2_pb, 144.0, "single", 30.0, 80.0, lyr2.id, axis="x", swing="left")
    add_door(c, w2_v1, 120.0, "single", 32.0, 80.0, lyr2.id, axis="y", swing="left")
    add_door(c, w2_v1, 210.0, "single", 32.0, 80.0, lyr2.id, axis="y", swing="right")
    add_window(c, w2_top, 324.0, "double_hung", 48.0, 48.0, lyr2.id, axis="x")
    add_window(c, w2_bot, 324.0, "double_hung", 48.0, 48.0, lyr2.id, axis="x")

    add_fixture(c, "bed_king", 148.0, 45.0, 0.0, lyr2.id)
    add_fixture(c, "bathtub", 33.0, 294.0, 0.0, lyr2.id)
    add_fixture(c, "toilet", 90.0, 295.0, 180.0, lyr2.id)
    add_fixture(c, "vanity_double", 160.0, 296.0, 180.0, lyr2.id)
    add_fixture(c, "bed_queen", 330.0, 44.0, 0.0, lyr2.id)
    add_fixture(c, "bed_queen", 330.0, 265.0, 180.0, lyr2.id)

    # Garage roof on Level 1 (East-West ridge perpendicular to 2-story wall; sheds North & South)
    add_roof(c, [wg_top, wg_bot], [wg_right, w1_r_shared], pitch_rise=5, overhang=12.0)
    add_roof(c, [w2_top, w2_right, w2_bot, w2_left], [], pitch_rise=6, overhang=18.0)

    meta = PlanMetadata(
        number=14,
        slug="two_story_attached_garage_hip",
        title="2-Story 3-Bed with Attached Garage & L-Stair (36'x26' + 20'x22')",
        tier="Intermediate-Complex",
        target_sqft=2312,
        stories=2,
        roof_summary="Dual Roofs: L1 Garage 5/12 Gable + L2 Main 6/12 Hip",
        features_tested=[
            "Dual independent roofs across Level 1 (Garage) and Level 2 (Main House)",
            "L-shaped staircase with flat landing + Level 2 cutout",
            "Attached slab garage sharing a split exterior wall with main house",
        ],
        manual_steps=[
            ("Level 1 Main + Attached Garage", [
                "Draw the 36' 0\" x 26' 0\" main perimeter, split its East wall at y = 4' 0\" to match the garage corner, and attach a 20' 0\" x 22' 0\" slab garage on the East.",
                "Place the L-shaped Staircase (14 steps, left turn after step 7) against the NW exterior corner, plus Kitchen, Mudroom/Laundry, and 16' Garage Door.",
                (
                    "On Level 1, mark North & South garage walls as Eave and East & shared West walls "
                    "as Gable to generate a 5/12 Gable roof that pitches away from the 2-story house."
                ),
            ]),
            ("Level 2 & Hip Roof", [
                (
                    "On Level 2, draw the 36' 0\" x 26' 0\" shell above the main house, "
                    "partition Primary Suite + 2 Bedrooms keeping furniture clear of the stair "
                    "cutout, and generate a 6/12 Hip roof over all 4 Level 2 walls."
                ),
            ]),
        ],
        qa_checklist=[
            "Does the Level 1 garage gable roof shed North/South away from the 2-story house wall without overhanging into Level 2?",
            "Does the L-shaped stair landing fit cleanly without clipping Level 1 or Level 2 walls or overlapping Level 2 furniture?",
        ],
    )
    return meta, c


def build_plan_15_t_shaped_farmhouse_porch() -> Tuple[PlanMetadata, QAPlanCanvas]:
    """Plan 15: 8-vertex T-shaped farmhouse with intersecting cross-gable roof & peninsula."""
    c = QAPlanCanvas()
    _, lyr = add_level_and_layer(c, "Level 1")
    ext_w, int_w, h = 6.0, 4.5, 96.0
    # T-shape: cross bar x=0..624, y=0..240 (52'x20'); stem x=192..432, y=240..504 (20'x22')
    pts = [
        (0.0, 0.0), (624.0, 0.0), (624.0, 240.0), (432.0, 240.0),
        (432.0, 504.0), (192.0, 504.0), (192.0, 240.0), (0.0, 240.0),
    ]
    w_ext = add_closed_wall_loop(c, pts, ext_w, h, lyr.id)
    w_div_l = add_interior_wall(c, (192.0, 0.0), (192.0, 240.0), int_w, h, lyr.id)
    w_div_r = add_interior_wall(c, (432.0, 0.0), (432.0, 240.0), int_w, h, lyr.id)
    w_l_bath = add_interior_wall(c, (0.0, 144.0), (192.0, 144.0), int_w, h, lyr.id)
    w_r_bath = add_interior_wall(c, (432.0, 144.0), (624.0, 144.0), int_w, h, lyr.id)

    add_room(
        c, "Primary Bedroom", [(0.0, 0.0), (192.0, 0.0), (192.0, 144.0), (0.0, 144.0)],
        h, lyr.id, room_type="bedroom", floor_pattern="wood_plank", room_number="101",
    )
    add_room(
        c, "Primary Bath", [(0.0, 144.0), (192.0, 144.0), (192.0, 240.0), (0.0, 240.0)],
        h, lyr.id, room_type="bathroom", floor_pattern="tile_grid", room_number="102",
    )
    add_room(
        c, "Kitchen & Dining", [(192.0, 0.0), (432.0, 0.0), (432.0, 240.0), (192.0, 240.0)],
        h, lyr.id, room_type="kitchen", floor_pattern="wood_plank", room_number="103",
    )
    add_room(
        c, "Great Room", [(192.0, 240.0), (432.0, 240.0), (432.0, 504.0), (192.0, 504.0)],
        h, lyr.id, room_type="living", floor_pattern="wood_plank", room_number="104",
    )
    add_room(
        c, "Bedroom 2", [(432.0, 0.0), (624.0, 0.0), (624.0, 144.0), (432.0, 144.0)],
        h, lyr.id, room_type="bedroom", floor_pattern="carpet", room_number="105",
    )
    add_room(
        c, "Hall Bath", [(432.0, 144.0), (624.0, 144.0), (624.0, 240.0), (432.0, 240.0)],
        h, lyr.id, room_type="bathroom", floor_pattern="tile_grid", room_number="106",
    )

    add_door(c, w_ext[4], 312.0, "double", 60.0, 80.0, lyr.id, axis="x")
    add_door(c, w_div_l, 72.0, "single", 32.0, 80.0, lyr.id, axis="y", swing="left")
    add_door(c, w_l_bath, 132.0, "single", 30.0, 80.0, lyr.id, axis="x", swing="left")
    add_door(c, w_div_r, 72.0, "single", 32.0, 80.0, lyr.id, axis="y", swing="right")
    add_door(c, w_div_r, 192.0, "single", 30.0, 80.0, lyr.id, axis="y", swing="right")

    add_window(c, w_ext[0], 252.0, "casement", 36.0, 36.0, lyr.id, axis="x")
    add_window(c, w_ext[3], 372.0, "double_hung", 48.0, 48.0, lyr.id, axis="y")
    add_window(c, w_ext[5], 372.0, "double_hung", 48.0, 48.0, lyr.id, axis="y")

    # Peninsula kitchen
    add_fixture(c, "refrigerator", 216.0, 18.0, 0.0, lyr.id)
    add_fixture(c, "sink_base_cabinet", 252.0, 15.0, 0.0, lyr.id)
    add_fixture(c, "dishwasher", 282.0, 15.0, 0.0, lyr.id)
    add_fixture(c, "range_stove", 309.0, 16.0, 0.0, lyr.id)
    add_fixture(c, "base_cabinet", 336.0, 15.0, 0.0, lyr.id)
    add_dining_set(c, 312.0, 132.0, False, lyr.id)
    add_fixture(c, "sofa", 312.0, 340.0, 0.0, lyr.id)
    add_fixture(c, "bed_king", 72.0, 45.0, 0.0, lyr.id)
    add_fixture(c, "bathtub", 33.0, 222.0, 0.0, lyr.id)
    add_fixture(c, "toilet", 90.0, 223.0, 180.0, lyr.id)
    add_fixture(c, "vanity_double", 140.0, 222.0, 180.0, lyr.id)
    add_fixture(c, "bed_queen", 540.0, 44.0, 0.0, lyr.id)
    add_fixture(c, "bathtub", 591.0, 222.0, 180.0, lyr.id)
    add_fixture(c, "toilet", 540.0, 223.0, 180.0, lyr.id)
    add_fixture(c, "vanity_single", 495.0, 222.0, 180.0, lyr.id)

    # Porch outline with polylines + dimensions & leader
    c.polyline_sets.append([
        Polyline((192.0, 504.0), (192.0, 576.0), identifier=c.new_id("polyline"), layer_id=lyr.id),
        Polyline((192.0, 576.0), (432.0, 576.0), identifier=c.new_id("polyline"), layer_id=lyr.id),
        Polyline((432.0, 576.0), (432.0, 504.0), identifier=c.new_id("polyline"), layer_id=lyr.id),
    ])
    add_dimension_chain(c, [(0.0, 0.0), (192.0, 0.0), (432.0, 0.0), (624.0, 0.0)], -24.0, lyr.id)
    add_leader(c, (312.0, 540.0), (460.0, 540.0), (490.0, 540.0), "Covered Front Porch", lyr.id)

    # Intersecting T-gable roof: East, West, and South stem walls = Gable; other 5 = Eave
    add_roof(
        c,
        [w_ext[0], w_ext[2], w_ext[3], w_ext[5], w_ext[6]],
        [w_ext[1], w_ext[4], w_ext[7]],
        pitch_rise=7,
        overhang=18.0,
    )

    meta = PlanMetadata(
        number=15,
        slug="t_shaped_farmhouse_porch",
        title="T-Shaped Farmhouse with Cross-Gable & Porch (52' x 42')",
        tier="Intermediate-Complex",
        target_sqft=1480,
        stories=1,
        roof_summary="7/12 Cross-Gable T-Roof (3 gables + 2 valleys)",
        features_tested=[
            "8-vertex T-shaped footprint + cross-gable roof with 3 gable ends & 2 valleys",
            "Polyline front porch outline, segmented dimension chain & leader callout",
        ],
        manual_steps=[
            ("T-Perimeter & Wing Partitions", [
                "Draw the 8-wall T-shaped exterior perimeter: 52' 0\" wide top bar (20' deep) with centered 20' 0\" x 22' 0\" front Great Room stem.",
                "Partition West Primary Suite and East Bedroom/Bath wings using 4.5\" interior walls.",
            ]),
            ("Porch, Annotations & Cross-Gable Roof", [
                "Add the 20' 0\" x 6' 0\" front porch outline using Polylines and label it with a Leader Callout.",
                "Mark West, East, and South-stem exterior walls as Gable, the other 5 as Eave, and solve a 7/12 roof.",
            ]),
        ],
        qa_checklist=[
            "Do the 3 gable ridges meet cleanly at the T-junction with two symmetrical valleys?",
        ],
    )
    return meta, c


def build_plan_16_two_story_open_to_below_foyer() -> Tuple[PlanMetadata, QAPlanCanvas]:
    """Plan 16: 40'x28' 2-story with U-shaped stair & double-height FloorOpening foyer."""
    c = QAPlanCanvas()
    lvl1, lyr1 = add_level_and_layer(c, "Level 1", elevation=0.0, height=96.0, floor_thickness=10.0)
    lvl2, lyr2 = add_level_and_layer(c, "Level 2", elevation=106.0, height=96.0, floor_thickness=10.0)
    ext_w, int_w, h = 6.0, 4.5, 96.0
    box = [(0.0, 0.0), (480.0, 0.0), (480.0, 336.0), (0.0, 336.0)]

    w1_top, w1_right, w1_bot, w1_left = add_closed_wall_loop(c, box, ext_w, h, lyr1.id)
    w1_v1 = add_interior_wall(c, (168.0, 0.0), (168.0, 144.0), int_w, h, lyr1.id)
    w1_h1 = add_interior_wall(c, (0.0, 144.0), (168.0, 144.0), int_w, h, lyr1.id)

    add_room(
        c, "Study", [(0.0, 0.0), (168.0, 0.0), (168.0, 144.0), (0.0, 144.0)],
        h, lyr1.id, room_type="office", floor_pattern="wood_plank", room_number="101",
    )
    add_room(
        c, "Foyer & Great Room", [(168.0, 0.0), (480.0, 0.0), (480.0, 336.0), (0.0, 336.0), (0.0, 144.0), (168.0, 144.0)],
        h, lyr1.id, room_type="living", floor_pattern="wood_plank", room_number="102",
    )

    add_door(c, w1_bot, 96.0, "double", 60.0, 80.0, lyr1.id, axis="x")
    add_door(c, w1_v1, 72.0, "single", 32.0, 80.0, lyr1.id, axis="y", swing="left")
    add_window(c, w1_top, 300.0, "casement", 36.0, 36.0, lyr1.id, axis="x")
    add_window(c, w1_right, 168.0, "sliding", 72.0, 54.0, lyr1.id, axis="y")

    add_fixture(c, "desk", 48.0, 42.0, 0.0, lyr1.id)
    add_fixture(c, "refrigerator", 264.0, 18.0, 0.0, lyr1.id)
    add_fixture(c, "sink_base_cabinet", 300.0, 15.0, 0.0, lyr1.id)
    add_fixture(c, "dishwasher", 330.0, 15.0, 0.0, lyr1.id)
    add_fixture(c, "range_stove", 357.0, 16.0, 0.0, lyr1.id)
    add_fixture(c, "island_cabinet", 330.0, 108.0, 0.0, lyr1.id)
    add_fixture(c, "sofa", 340.0, 260.0, 180.0, lyr1.id)

    # U-shaped stair in central-east zone (start at (216, 204), top landing x=180..216 clears x=168)
    add_stair(
        c, (216.0, 204.0), 0.0, lvl1.id, lvl2.id, lyr1.id,
        stair_type="U-shaped", width=36.0, total_rise=106.0, num_steps=14,
        tread_depth=10.5, landing_depth=36.0, turn_direction="left", steps_before_landing=7,
    )

    # Level 2 with double-height foyer FloorOpening
    w2_top, w2_right, w2_bot, w2_left = add_closed_wall_loop(
        c, box, ext_w, h, lyr2.id, footer=False
    )
    w2_v = add_interior_wall(c, (312.0, 0.0), (312.0, 336.0), int_w, h, lyr2.id)
    w2_h = add_interior_wall(c, (312.0, 168.0), (480.0, 168.0), int_w, h, lyr2.id)
    w2_b = add_interior_wall(c, (0.0, 144.0), (168.0, 144.0), int_w, h, lyr2.id)
    w2_bv = add_interior_wall(c, (168.0, 0.0), (168.0, 144.0), int_w, h, lyr2.id)

    add_room(
        c, "Upper Gallery", [(168.0, 0.0), (312.0, 0.0), (312.0, 336.0), (0.0, 336.0), (0.0, 144.0), (168.0, 144.0)],
        h, lyr2.id, room_type="hallway", floor_pattern="wood_plank", room_number="201",
    )
    add_room(
        c, "Bath 2", [(0.0, 0.0), (168.0, 0.0), (168.0, 144.0), (0.0, 144.0)],
        h, lyr2.id, room_type="bathroom", floor_pattern="tile_grid", room_number="202",
    )
    add_room(
        c, "Bedroom 1", [(312.0, 0.0), (480.0, 0.0), (480.0, 168.0), (312.0, 168.0)],
        h, lyr2.id, room_type="bedroom", floor_pattern="carpet", room_number="203",
    )
    add_room(
        c, "Bedroom 2", [(312.0, 168.0), (480.0, 168.0), (480.0, 336.0), (312.0, 336.0)],
        h, lyr2.id, room_type="bedroom", floor_pattern="carpet", room_number="204",
    )

    add_floor_opening(
        c, [(24.0, 192.0), (144.0, 192.0), (144.0, 312.0), (24.0, 312.0)],
        lyr2.id, opening_type="double_height", label="OPEN TO BELOW",
    )

    add_door(c, w2_bv, 72.0, "single", 30.0, 80.0, lyr2.id, axis="y", swing="right")
    add_door(c, w2_v, 84.0, "single", 32.0, 80.0, lyr2.id, axis="y", swing="left")
    add_door(c, w2_v, 252.0, "single", 32.0, 80.0, lyr2.id, axis="y", swing="right")

    add_fixture(c, "bathtub", 33.0, 18.0, 0.0, lyr2.id)
    add_fixture(c, "toilet", 90.0, 17.0, 0.0, lyr2.id)
    add_fixture(c, "vanity_single", 145.0, 17.0, 0.0, lyr2.id)
    add_fixture(c, "bed_king", 410.0, 45.0, 0.0, lyr2.id)
    add_fixture(c, "bed_queen", 410.0, 290.0, 180.0, lyr2.id)

    add_roof(c, [w2_top, w2_right, w2_bot, w2_left], [], pitch_rise=6, overhang=18.0)

    meta = PlanMetadata(
        number=16,
        slug="two_story_open_to_below_foyer",
        title="2-Story Double-Height Foyer & U-Stair (40' x 28')",
        tier="Complex",
        target_sqft=2140,
        stories=2,
        roof_summary="6/12 Level 2 Hip Roof",
        features_tested=[
            "U-shaped staircase with 180-degree return landing",
            "Manual Double-Height FloorOpening ('OPEN TO BELOW') in Level 2 gallery",
            "Automatic stair cutout + manual floor opening coexisting in one room",
        ],
        manual_steps=[
            ("Level 1 & U-Stair", [
                "Draw the 40' 0\" x 28' 0\" Level 1 exterior loop, Study (NW), and island kitchen + living zone.",
                "Place a U-Shaped Staircase (14 steps, turn left at step 7) at (16' 0\", 16' 8\") pointing East.",
            ]),
            ("Level 2, Open-to-Below & Hip Roof", [
                "On Level 2, trace the 40' 0\" x 28' 0\" loop, partition Bath 2 and two East Bedrooms, and create Upper Gallery.",
                "Use Add Floor Opening (Double-Height) in the SW foyer zone (2'–12' X, 16'–26' Y) so Level 1 entry is visible from Level 2.",
                "Solve a 6/12 Hip roof across all 4 Level 2 walls.",
            ]),
        ],
        qa_checklist=[
            "Does the Upper Gallery room show both the U-stair hole AND the OPEN TO BELOW cutout in 2D and 3D?",
            "Can you look down through the double-height foyer opening into Level 1 in 3D View?",
        ],
    )
    return meta, c


def build_plan_17_two_story_winder_stair_townhouse() -> Tuple[PlanMetadata, QAPlanCanvas]:
    """Plan 17: 20'x36' narrow urban townhouse with 8\" party walls & 3-winder L-stair."""
    c = QAPlanCanvas()
    lvl1, lyr1 = add_level_and_layer(c, "Level 1", elevation=0.0, height=96.0, floor_thickness=10.0)
    lvl2, lyr2 = add_level_and_layer(c, "Level 2", elevation=106.0, height=96.0, floor_thickness=10.0)
    party_w, int_w, h = 8.0, 4.5, 96.0
    box = [(0.0, 0.0), (240.0, 0.0), (240.0, 432.0), (0.0, 432.0)]

    w1_top, w1_right, w1_bot, w1_left = add_closed_wall_loop(
        c, box, party_w, h, lyr1.id, exterior_finish="Brick", right_finish="Brick"
    )
    w1_bath = add_interior_wall(c, (0.0, 144.0), (108.0, 144.0), int_w, h, lyr1.id)
    w1_bath_v = add_interior_wall(c, (108.0, 144.0), (108.0, 216.0), int_w, h, lyr1.id)
    w1_bath_s = add_interior_wall(c, (0.0, 216.0), (108.0, 216.0), int_w, h, lyr1.id)

    add_room(
        c, "Powder Room", [(0.0, 144.0), (108.0, 144.0), (108.0, 216.0), (0.0, 216.0)],
        h, lyr1.id, room_type="bathroom", floor_pattern="tile_hex", room_number="101",
    )
    add_room(
        c, "Townhouse Main Floor",
        [(0.0, 0.0), (240.0, 0.0), (240.0, 432.0), (0.0, 432.0), (0.0, 216.0), (108.0, 216.0), (108.0, 144.0), (0.0, 144.0)],
        h, lyr1.id, room_type="living", floor_pattern="wood_plank", room_number="102",
    )

    add_door(c, w1_bot, 120.0, "single", 36.0, 80.0, lyr1.id, axis="x", swing="left")
    add_door(c, w1_top, 120.0, "sliding", 60.0, 80.0, lyr1.id, axis="x")
    add_door(c, w1_bath_v, 180.0, "single", 28.0, 80.0, lyr1.id, axis="y", swing="left")
    add_window(c, w1_top, 62.0, "casement", 36.0, 36.0, lyr1.id, axis="x")

    add_fixture(c, "refrigerator", 26.0, 20.0, 0.0, lyr1.id)
    add_fixture(c, "sink_base_cabinet", 62.0, 16.0, 0.0, lyr1.id)
    add_fixture(c, "range_stove", 210.0, 20.0, 0.0, lyr1.id)
    add_fixture(c, "toilet", 24.0, 160.0, 0.0, lyr1.id)
    add_fixture(c, "pedestal_sink", 68.0, 156.0, 0.0, lyr1.id)
    add_fixture(c, "sofa", 120.0, 360.0, 180.0, lyr1.id)

    # L-shaped 3-winder stair flush against East party wall starting at (218, 270) North -> West
    add_stair(
        c, (218.0, 270.0), -math.pi / 2.0, lvl1.id, lvl2.id, lyr1.id,
        stair_type="L-shaped", width=36.0, total_rise=106.0, num_steps=14,
        tread_depth=10.5, landing_depth=36.0, turn_direction="left",
        steps_before_landing=6, winder_count=3,
    )

    # Level 2
    w2_top, w2_right, w2_bot, w2_left = add_closed_wall_loop(
        c, box, party_w, h, lyr2.id, footer=False, exterior_finish="Brick", right_finish="Brick"
    )
    w2_h1 = add_interior_wall(c, (0.0, 144.0), (240.0, 144.0), int_w, h, lyr2.id)
    w2_h2 = add_interior_wall(c, (0.0, 312.0), (240.0, 312.0), int_w, h, lyr2.id)
    w2_bath = add_interior_wall(c, (108.0, 144.0), (108.0, 312.0), int_w, h, lyr2.id)

    add_room(
        c, "North Suite", [(0.0, 0.0), (240.0, 0.0), (240.0, 144.0), (0.0, 144.0)],
        h, lyr2.id, room_type="bedroom", floor_pattern="carpet", room_number="201",
    )
    add_room(
        c, "Shared Bath", [(0.0, 144.0), (108.0, 144.0), (108.0, 312.0), (0.0, 312.0)],
        h, lyr2.id, room_type="bathroom", floor_pattern="tile_grid", room_number="202",
    )
    add_room(
        c, "Upper Stair Hall", [(108.0, 144.0), (240.0, 144.0), (240.0, 312.0), (108.0, 312.0)],
        h, lyr2.id, room_type="hallway", floor_pattern="wood_plank", room_number="203",
    )
    add_room(
        c, "South Suite", [(0.0, 312.0), (240.0, 312.0), (240.0, 432.0), (0.0, 432.0)],
        h, lyr2.id, room_type="bedroom", floor_pattern="carpet", room_number="204",
    )

    add_door(
        c, w2_h1, 148.0, "single", 32.0, 80.0, lyr2.id,
        axis="x", swing="left", orientation="outswing",
    )
    add_door(c, w2_bath, 228.0, "single", 30.0, 80.0, lyr2.id, axis="y", swing="left")
    add_door(c, w2_h2, 180.0, "single", 32.0, 80.0, lyr2.id, axis="x", swing="right")
    add_window(c, w2_top, 120.0, "double_hung", 48.0, 48.0, lyr2.id, axis="x")
    add_window(c, w2_bot, 120.0, "double_hung", 48.0, 48.0, lyr2.id, axis="x")

    add_fixture(c, "bed_queen", 100.0, 46.0, 0.0, lyr2.id)
    add_fixture(c, "bathtub", 34.0, 164.0, 0.0, lyr2.id)
    add_fixture(c, "toilet", 22.0, 294.0, 180.0, lyr2.id)
    add_fixture(c, "vanity_single", 70.0, 298.0, 180.0, lyr2.id)
    add_fixture(c, "bed_queen", 100.0, 384.0, 180.0, lyr2.id)

    add_roof(c, [w2_top, w2_bot], [w2_left, w2_right], pitch_rise=2, overhang=6.0, material="metal")

    meta = PlanMetadata(
        number=17,
        slug="two_story_winder_stair_townhouse",
        title="2-Story Urban Winder-Stair Townhouse (20' x 36')",
        tier="Complex",
        target_sqft=1440,
        stories=2,
        roof_summary="2/12 Metal Parapet-Style Gable Roof",
        features_tested=[
            "8\" thick brick party walls + 4.5\" interior partitions",
            "L-shaped 3-winder staircase (winder_count=3) with pie treads & railings",
            "Tight urban 20' wide 2-story footprint",
        ],
        manual_steps=[
            ("Level 1 & Winder Stair", [
                "Set exterior wall thickness to 8\" (Brick) and draw a 20' 0\" x 36' 0\" shell.",
                "Add the mid-level Powder Room, Kitchen, and place an L-Shaped Staircase with Winder Count = 3 at (12' 6\", 10' 0\") heading South.",
            ]),
            ("Level 2 & Low-Slope Roof", [
                "On Level 2, create North Suite, Shared Bath, Upper Stair Hall, and South Suite.",
                "Solve a 2/12 Metal roof with 6\" overhangs.",
            ]),
        ],
        qa_checklist=[
            "Do the 3 pie-shaped winder treads render cleanly in 2D and 3D with continuous handrails?",
            "Does the 8\" exterior wall thickness stay consistent when bisecting with 4.5\" walls?",
        ],
    )
    return meta, c


def build_plan_18_split_wing_curved_gallery_villa() -> Tuple[PlanMetadata, QAPlanCanvas]:
    """Plan 18: Stepped villa with curved rotunda foyer, mixed finishes & 135 deg compass."""
    c = QAPlanCanvas(north_angle=135.0)
    _, lyr = add_level_and_layer(c, "Level 1", height=108.0)
    ext_w, int_w, h = 6.0, 4.5, 108.0

    # L-shaped straight volume + curved rotunda on South-East courtyard corner
    pts = [
        (0.0, 0.0), (528.0, 0.0), (528.0, 216.0),
        (336.0, 216.0), (336.0, 432.0), (0.0, 432.0),
    ]
    w_top, w_r1, w_h_step, w_v_step, w_bot, w_left = add_closed_wall_loop(
        c, pts, ext_w, h, lyr.id, exterior_finish="Stucco", right_finish="Stucco"
    )
    # Curved rotunda wall bowing from (336, 216) around to (528, 216)? Wait: bow from (336, 396) to (516, 216)
    # Better: quarter/half circle bowing SE from (336, 216) to (336, 408) centered at (336, 312), R=96
    w_rotunda = add_wall(
        c, (336.0, 216.0), (336.0, 408.0), ext_w, h, lyr.id,
        exterior=True, footer=True, is_curved=True, arc_center=(336.0, 312.0), arc_radius=96.0,
        exterior_finish="Stucco", right_finish="Stucco",
    )
    c.wall_sets.append([w_rotunda])

    w_div_n = add_interior_wall(c, (240.0, 0.0), (240.0, 216.0), int_w, h, lyr.id)
    w_div_w = add_interior_wall(c, (0.0, 216.0), (336.0, 216.0), int_w, h, lyr.id)
    w_bath_w = add_interior_wall(c, (168.0, 216.0), (168.0, 432.0), int_w, h, lyr.id)

    add_room(
        c, "Office / Library", [(0.0, 0.0), (240.0, 0.0), (240.0, 216.0), (0.0, 216.0)],
        h, lyr.id, room_type="office", floor_pattern="wood_herringbone", room_number="101",
    )
    add_room(
        c, "Kitchen & Dining", [(240.0, 0.0), (528.0, 0.0), (528.0, 216.0), (240.0, 216.0)],
        h, lyr.id, room_type="kitchen", floor_pattern="tile_diamond", room_number="102",
    )
    add_room(
        c, "Primary Bath", [(0.0, 216.0), (168.0, 216.0), (168.0, 432.0), (0.0, 432.0)],
        h, lyr.id, room_type="bathroom", floor_pattern="tile_hex", room_number="103",
    )
    add_room(
        c, "Primary Bedroom", [(168.0, 216.0), (336.0, 216.0), (336.0, 432.0), (168.0, 432.0)],
        h, lyr.id, room_type="bedroom", floor_pattern="wood_plank", room_number="104",
    )
    add_room(
        c, "Curved Rotunda Foyer", _arc_points(336.0, 312.0, 96.0, -90.0, 90.0, steps=16),
        h, lyr.id, room_type="living", floor_pattern="tile_diamond", room_number="105",
    )

    add_door(c, w_div_w, 100.0, "single", 32.0, 80.0, lyr.id, axis="x", swing="left")
    add_door(c, w_div_w, 252.0, "frame", 60.0, 84.0, lyr.id, axis="x")
    add_door(c, w_div_n, 108.0, "single", 32.0, 80.0, lyr.id, axis="y", swing="left")
    add_door(c, w_bath_w, 264.0, "single", 30.0, 80.0, lyr.id, axis="y", swing="right")
    add_door(c, w_v_step, 312.0, "frame", 96.0, 84.0, lyr.id, axis="y")
    add_door(c, w_rotunda, 0.5, "double", 60.0, 84.0, lyr.id)

    add_window(c, w_rotunda, 0.2, "casement", 36.0, 54.0, lyr.id)
    add_window(c, w_rotunda, 0.8, "casement", 36.0, 54.0, lyr.id)
    add_window(c, w_top, 120.0, "picture", 72.0, 54.0, lyr.id, axis="x")
    add_window(c, w_top, 300.0, "casement", 36.0, 36.0, lyr.id, axis="x")
    add_window(c, w_top, 420.0, "casement", 48.0, 48.0, lyr.id, axis="x")

    add_fixture(c, "desk", 80.0, 60.0, 0.0, lyr.id)
    add_fixture(c, "bookshelf", 20.0, 140.0, 270.0, lyr.id)
    add_fixture(c, "refrigerator", 264.0, 18.0, 0.0, lyr.id)
    add_fixture(c, "sink_base_cabinet", 300.0, 15.0, 0.0, lyr.id)
    add_fixture(c, "range_stove", 333.0, 16.0, 0.0, lyr.id)
    add_dining_set(c, 430.0, 120.0, False, lyr.id)
    add_fixture(c, "bed_king", 252.0, 385.0, 180.0, lyr.id)
    add_fixture(c, "bathtub", 33.0, 414.0, 0.0, lyr.id)
    add_fixture(c, "toilet", 90.0, 415.0, 180.0, lyr.id)
    add_fixture(c, "vanity_double", 150.0, 370.0, 90.0, lyr.id)

    add_roof(c, [w_top, w_r1, w_h_step, w_v_step, w_bot, w_left], [], pitch_rise=5, overhang=18.0, material="tile")
    add_roof(c, [w_rotunda], [], pitch_rise=5, overhang=12.0, material="tile")
    add_dimension_chain(c, [(0.0, 0.0), (240.0, 0.0), (528.0, 0.0)], -24.0, lyr.id)
    add_leader(c, (432.0, 312.0), (470.0, 350.0), (500.0, 350.0), "Curved Rotunda Entry", lyr.id)

    meta = PlanMetadata(
        number=18,
        slug="split_wing_curved_gallery_villa",
        title="Mediterranean Villa with Curved Rotunda Entry (44' x 36')",
        tier="Complex",
        target_sqft=1700,
        stories=1,
        roof_summary="5/12 Tile Hip Main Roof + 5/12 Conical Rotunda Roof",
        features_tested=[
            "Curved wall hosting BOTH a 60\" double entry door AND flanking casement windows",
            "Multiple decorative floor patterns (wood_herringbone, tile_diamond, tile_hex)",
            "9' walls, Stucco finish, Tile roof & 135 deg North Compass azimuth",
        ],
        manual_steps=[
            ("Stepped L-Shell & Curved Rotunda", [
                "Draw the 6-wall L-shaped Stucco exterior perimeter (9' 0\" tall): top bar 44' 0\" x 18' 0\", South-West wing 28' 0\" x 18' 0\".",
                "Add the 8' 0\" radius curved Rotunda arc wall along the inner South-East wall and place a 60\" Double Door at its apex with two Casement windows flanking it.",
            ]),
            ("Rooms, Patterns, Fixtures & Tile Hip Roof", [
                "Create Office, Kitchen & Dining, Primary Bath, Primary Bedroom, and Curved Rotunda Foyer with distinct herringbone/diamond/hex patterns.",
                "Set North Azimuth to 135 deg, add exterior dimension chain and leader callout, and generate a 5/12 Tile Hip roof over the L-shell.",
                "Select the curved Rotunda wall as Eave and generate a matching 5/12 conical Tile roof (12\" overhang) over the rotunda.",
            ]),
        ],
        qa_checklist=[
            "Does the 60\" double door on the curved rotunda wall orient and swing cleanly in 2D and 3D?",
            "Do wood_herringbone and tile_diamond floor patterns render accurately inside non-rectangular rooms?",
        ],
    )
    return meta, c


def build_plan_19_three_story_narrow_spiral_tower_home() -> Tuple[PlanMetadata, QAPlanCanvas]:
    """Plan 19: 24'x24' 3-story tower home with stacked spiral stairs & cutouts on Levels 2 & 3."""
    c = QAPlanCanvas()
    lvl1, lyr1 = add_level_and_layer(c, "Level 1", elevation=0.0, height=96.0, floor_thickness=10.0)
    lvl2, lyr2 = add_level_and_layer(c, "Level 2", elevation=106.0, height=96.0, floor_thickness=10.0)
    lvl3, lyr3 = add_level_and_layer(c, "Level 3", elevation=212.0, height=96.0, floor_thickness=10.0)
    ext_w, int_w, h = 6.0, 4.5, 96.0
    box = [(0.0, 0.0), (288.0, 0.0), (288.0, 288.0), (0.0, 288.0)]

    # Level 1: Entry / Utility / Half Bath + Spiral Stair 1->2
    w1_top, w1_right, w1_bot, w1_left = add_closed_wall_loop(c, box, ext_w, h, lyr1.id)
    w1_bath_v = add_interior_wall(c, (120.0, 0.0), (120.0, 120.0), int_w, h, lyr1.id)
    w1_bath_h = add_interior_wall(c, (0.0, 120.0), (120.0, 120.0), int_w, h, lyr1.id)

    add_room(
        c, "Entry & Utility Hall", [(120.0, 0.0), (288.0, 0.0), (288.0, 288.0), (0.0, 288.0), (0.0, 120.0), (120.0, 120.0)],
        h, lyr1.id, room_type="living", floor_pattern="concrete", is_slab=True,
        slab_thickness=4.0, room_number="101",
    )
    add_room(
        c, "L1 Bath", [(0.0, 0.0), (120.0, 0.0), (120.0, 120.0), (0.0, 120.0)],
        h, lyr1.id, room_type="bathroom", floor_pattern="tile_grid", room_number="102",
    )
    add_door(c, w1_bot, 72.0, "single", 36.0, 80.0, lyr1.id, axis="x", swing="left")
    add_door(c, w1_bath_v, 60.0, "single", 30.0, 80.0, lyr1.id, axis="y", swing="left")
    add_fixture(c, "toilet", 26.0, 17.0, 0.0, lyr1.id)
    add_fixture(c, "pedestal_sink", 70.0, 13.0, 0.0, lyr1.id)
    add_fixture(c, "water_heater", 260.0, 24.0, 0.0, lyr1.id)

    # Spiral stair center around (216, 210) pointing West (-X) so landings clear hole & walls
    add_stair(
        c, (216.0, 210.0), math.pi, lvl1.id, lvl2.id, lyr1.id,
        stair_type="spiral", width=36.0, total_rise=106.0, num_steps=14,
        inner_radius=6.0, rotation_degrees=270.0,
    )

    # Level 2: Kitchen & Living + Spiral Stair 2->3
    w2_top, w2_right, w2_bot, w2_left = add_closed_wall_loop(
        c, box, ext_w, h, lyr2.id, footer=False
    )
    add_room(
        c, "L2 Kitchen & Living", box, h, lyr2.id,
        room_type="living", floor_pattern="wood_plank", room_number="201",
    )
    add_window(c, w2_top, 60.0, "casement", 36.0, 36.0, lyr2.id, axis="x")
    add_window(c, w2_top, 180.0, "picture", 72.0, 48.0, lyr2.id, axis="x")
    add_window(c, w2_bot, 144.0, "double_hung", 48.0, 48.0, lyr2.id, axis="x")
    add_fixture(c, "refrigerator", 24.0, 18.0, 0.0, lyr2.id)
    add_fixture(c, "sink_base_cabinet", 60.0, 15.0, 0.0, lyr2.id)
    add_fixture(c, "range_stove", 93.0, 16.0, 0.0, lyr2.id)
    add_fixture(c, "sofa", 52.0, 180.0, 270.0, lyr2.id)

    add_stair(
        c, (216.0, 210.0), math.pi, lvl2.id, lvl3.id, lyr2.id,
        stair_type="spiral", width=36.0, total_rise=106.0, num_steps=14,
        inner_radius=6.0, rotation_degrees=270.0,
    )

    # Level 3: Primary Bedroom & Bath + Hip Roof
    w3_top, w3_right, w3_bot, w3_left = add_closed_wall_loop(
        c, box, ext_w, h, lyr3.id, footer=False
    )
    w3_v = add_interior_wall(c, (120.0, 0.0), (120.0, 132.0), int_w, h, lyr3.id)
    w3_h = add_interior_wall(c, (0.0, 132.0), (120.0, 132.0), int_w, h, lyr3.id)
    add_room(
        c, "L3 Primary Bath", [(0.0, 0.0), (120.0, 0.0), (120.0, 132.0), (0.0, 132.0)],
        h, lyr3.id, room_type="bathroom", floor_pattern="tile_grid", room_number="301",
    )
    add_room(
        c, "L3 Primary Bedroom", [(120.0, 0.0), (288.0, 0.0), (288.0, 288.0), (0.0, 288.0), (0.0, 132.0), (120.0, 132.0)],
        h, lyr3.id, room_type="bedroom", floor_pattern="carpet", room_number="302",
    )
    add_door(c, w3_v, 66.0, "single", 30.0, 80.0, lyr3.id, axis="y", swing="left")
    add_window(c, w3_top, 210.0, "casement", 42.0, 48.0, lyr3.id, axis="x")
    add_fixture(c, "shower_square", 24.0, 24.0, 0.0, lyr3.id)
    add_fixture(c, "toilet", 70.0, 17.0, 0.0, lyr3.id)
    add_fixture(c, "vanity_single", 70.0, 118.0, 180.0, lyr3.id)
    add_fixture(c, "bed_queen", 245.0, 48.0, 90.0, lyr3.id)

    add_roof(c, [w3_top, w3_right, w3_bot, w3_left], [], pitch_rise=6, overhang=18.0)

    meta = PlanMetadata(
        number=19,
        slug="three_story_narrow_spiral_tower_home",
        title="3-Story Stacked Spiral-Stair Tower Home (24' x 24')",
        tier="Complex",
        target_sqft=1728,
        stories=3,
        roof_summary="6/12 Level 3 Hip Roof",
        features_tested=[
            "3 building levels (0\", 106\", 212\") with Dollhouse level slicing",
            "Stacked spiral staircases (L1->L2 and L2->L3) with auto circular cutouts",
            "Slab Level 1 + upper-story kitchen & suite",
        ],
        manual_steps=[
            ("Level 1 (Slab) + Spiral Stair 1", [
                "Create a 24' 0\" x 24' 0\" Level 1 exterior shell, slab Entry Hall, and L1 Bath.",
                "Place a Spiral Staircase (36\" width, 6\" center pole, 270 deg) at (16' 4\", 16' 4\") spanning Level 1 -> Level 2.",
            ]),
            ("Level 2 + Stacked Spiral Stair 2", [
                "Add Level 2 (elevation 8' 10\") and trace the 24' 0\" x 24' 0\" perimeter.",
                "Furnish L2 Kitchen & Living and place a second identical Spiral Staircase directly above at (16' 4\", 16' 4\") spanning Level 2 -> Level 3.",
            ]),
            ("Level 3 Suite & Hip Roof", [
                "Add Level 3 (elevation 17' 8\"), draw the 24' 0\" x 24' 0\" shell, partition L3 Primary Bath & Primary Bedroom, and solve a 6/12 Hip roof.",
            ]),
        ],
        qa_checklist=[
            "Do both Level 2 and Level 3 cut circular stair openings cleanly around the stacked spiral stairs?",
            "Does the 3D Dollhouse level slider cleanly slice through Level 1, Level 2, and Level 3?",
        ],
    )
    return meta, c


def build_plan_20_executive_two_story_custom_estate() -> Tuple[PlanMetadata, QAPlanCanvas]:
    """Plan 20: Comprehensive 2-story custom estate exercising nearly every EstiSketch tool."""
    c = QAPlanCanvas(north_angle=30.0)
    lvl1, lyr1 = add_level_and_layer(c, "Level 1", elevation=0.0, height=96.0, floor_thickness=10.0)
    lvl2, lyr2 = add_level_and_layer(c, "Level 2", elevation=106.0, height=96.0, floor_thickness=10.0)
    ext_w, int_w, h = 6.0, 4.5, 96.0

    # Level 1 Main: 48' x 30' (576" x 360"), East wall split at y=72 for attached 22'x24' slab garage
    w1_top = add_wall(c, (0.0, 0.0), (576.0, 0.0), ext_w, h, lyr1.id, exterior=True, footer=True)
    w1_r_top = add_wall(c, (576.0, 0.0), (576.0, 72.0), ext_w, h, lyr1.id, exterior=True, footer=True)
    w1_r_shared = add_wall(c, (576.0, 72.0), (576.0, 360.0), ext_w, h, lyr1.id, exterior=True, footer=True)
    w1_bot = add_wall(c, (576.0, 360.0), (0.0, 360.0), ext_w, h, lyr1.id, exterior=True, footer=True)
    w1_left = add_wall(c, (0.0, 360.0), (0.0, 0.0), ext_w, h, lyr1.id, exterior=True, footer=True)
    c.wall_sets.append([w1_top, w1_r_top, w1_r_shared, w1_bot, w1_left])

    # Attached 2-Car Slab Garage: x=576..840 (22'), y=72..360 (24')
    wg_top = add_wall(c, (576.0, 72.0), (840.0, 72.0), ext_w, h, lyr1.id, exterior=True, footer=True)
    wg_right = add_wall(c, (840.0, 72.0), (840.0, 360.0), ext_w, h, lyr1.id, exterior=True, footer=True)
    wg_bot = add_wall(c, (840.0, 360.0), (576.0, 360.0), ext_w, h, lyr1.id, exterior=True, footer=True)
    c.wall_sets.append([wg_top, wg_right, wg_bot])

    # Level 1 Interior Partitions
    w1_off_v = add_interior_wall(c, (156.0, 0.0), (156.0, 168.0), int_w, h, lyr1.id)
    w1_off_h = add_interior_wall(c, (0.0, 168.0), (156.0, 168.0), int_w, h, lyr1.id)
    w1_kit_v = add_interior_wall(c, (384.0, 0.0), (384.0, 192.0), int_w, h, lyr1.id)
    w1_mud_h = add_interior_wall(c, (384.0, 192.0), (576.0, 192.0), int_w, h, lyr1.id)
    w1_pwd_v = add_interior_wall(c, (480.0, 192.0), (480.0, 360.0), int_w, h, lyr1.id)

    add_room(
        c, "Executive Office", [(0.0, 0.0), (156.0, 0.0), (156.0, 168.0), (0.0, 168.0)],
        h, lyr1.id, room_type="office", floor_pattern="wood_herringbone", room_number="101",
    )
    add_room(
        c, "Foyer & Great Room",
        [(156.0, 0.0), (384.0, 0.0), (384.0, 360.0), (0.0, 360.0), (0.0, 168.0), (156.0, 168.0)],
        h, lyr1.id, room_type="living", floor_pattern="wood_plank", room_number="102",
    )
    add_room(
        c, "Gourmet Kitchen", [(384.0, 0.0), (576.0, 0.0), (576.0, 192.0), (384.0, 192.0)],
        h, lyr1.id, room_type="kitchen", floor_pattern="tile_diamond", room_number="103",
    )
    add_room(
        c, "Laundry & Mudroom", [(384.0, 192.0), (480.0, 192.0), (480.0, 360.0), (384.0, 360.0)],
        h, lyr1.id, room_type="utility", floor_pattern="tile_grid", room_number="104",
    )
    add_room(
        c, "Powder Room", [(480.0, 192.0), (576.0, 192.0), (576.0, 360.0), (480.0, 360.0)],
        h, lyr1.id, room_type="bathroom", floor_pattern="tile_hex", room_number="105",
    )
    add_room(
        c, "2-Car Garage", [(576.0, 72.0), (840.0, 72.0), (840.0, 360.0), (576.0, 360.0)],
        h, lyr1.id, room_type="garage", floor_pattern="concrete", is_slab=True,
        slab_thickness=6.0, room_number="106",
    )

    add_door(c, w1_bot, 120.0, "double", 60.0, 80.0, lyr1.id, axis="x")
    add_door(c, w1_top, 270.0, "sliding", 72.0, 80.0, lyr1.id, axis="x")
    add_door(c, w1_off_v, 84.0, "single", 32.0, 80.0, lyr1.id, axis="y", swing="left")
    add_door(c, w1_kit_v, 96.0, "frame", 60.0, 80.0, lyr1.id, axis="y")
    add_door(c, w1_mud_h, 416.0, "pocket", 32.0, 80.0, lyr1.id, axis="x", swing="right")
    add_door(c, w1_pwd_v, 276.0, "single", 30.0, 80.0, lyr1.id, axis="y", swing="left")
    add_door(c, w1_r_shared, 276.0, "single", 34.0, 80.0, lyr1.id, axis="y", swing="left")
    add_door(c, wg_bot, 708.0, "garage", 192.0, 84.0, lyr1.id, axis="x")

    add_window(c, w1_top, 78.0, "casement", 42.0, 48.0, lyr1.id, axis="x")
    add_window(c, w1_top, 494.5, "casement", 36.0, 36.0, lyr1.id, axis="x")
    add_window(c, w1_left, 264.0, "picture", 72.0, 54.0, lyr1.id, axis="y")
    add_window(c, wg_right, 216.0, "sliding", 48.0, 42.0, lyr1.id, axis="y")
    add_window(c, w1_bot, 48.0, "double_hung", 48.0, 48.0, lyr1.id, axis="x")

    # Office, Great Room, Kitchen, Laundry, Bath, Garage fixtures
    add_fixture(c, "desk", 64.0, 48.0, 0.0, lyr1.id)
    add_fixture(c, "office_chair", 64.0, 82.0, 180.0, lyr1.id)
    add_fixture(c, "bookshelf", 20.0, 120.0, 270.0, lyr1.id)
    add_fixture(c, "sofa", 60.0, 240.0, 270.0, lyr1.id)
    add_dining_set(c, 280.0, 96.0, False, lyr1.id)

    add_fixture(c, "corner_base_cabinet", 554.5, 21.0, 90.0, lyr1.id)
    add_fixture(c, "corner_upper_cabinet", 560.5, 15.0, 90.0, lyr1.id)
    add_fixture(c, "dishwasher", 524.5, 15.0, 0.0, lyr1.id)
    add_fixture(c, "sink_base_cabinet", 494.5, 15.0, 0.0, lyr1.id)
    add_fixture(c, "refrigerator", 458.5, 18.0, 0.0, lyr1.id)
    add_fixture(c, "tall_pantry", 428.5, 15.0, 0.0, lyr1.id)
    add_fixture(c, "range_stove", 559.5, 54.0, 90.0, lyr1.id)
    add_fixture(c, "island_cabinet", 468.0, 108.0, 0.0, lyr1.id)

    add_fixture(c, "washer", 404.0, 270.0, 270.0, lyr1.id)
    add_fixture(c, "dryer", 404.0, 304.0, 270.0, lyr1.id)
    add_fixture(c, "toilet", 548.0, 342.0, 180.0, lyr1.id)
    add_fixture(c, "pedestal_sink", 500.0, 345.0, 180.0, lyr1.id)
    add_fixture(c, "water_heater", 818.0, 92.0, 90.0, lyr1.id)
    add_fixture(c, "furnace", 814.0, 130.0, 90.0, lyr1.id)

    # L-shaped stair flush against South exterior wall & Level 2 gallery wall
    add_stair(
        c, (293.25, 339.0), math.pi, lvl1.id, lvl2.id, lyr1.id,
        stair_type="L-shaped", width=36.0, total_rise=106.0, num_steps=14,
        tread_depth=10.5, landing_depth=36.0, turn_direction="right", steps_before_landing=7,
    )

    # Level 2 over 48'x30' main house
    w2_top, w2_right, w2_bot, w2_left = add_closed_wall_loop(
        c, [(0.0, 0.0), (576.0, 0.0), (576.0, 360.0), (0.0, 360.0)],
        ext_w, h, lyr2.id, footer=False,
    )
    w2_v1 = add_interior_wall(c, (192.0, 0.0), (192.0, 360.0), int_w, h, lyr2.id)
    w2_pb = add_interior_wall(c, (0.0, 216.0), (192.0, 216.0), int_w, h, lyr2.id)
    w2_v2 = add_interior_wall(c, (384.0, 0.0), (384.0, 360.0), int_w, h, lyr2.id)
    w2_h2a = add_interior_wall(c, (384.0, 144.0), (576.0, 144.0), int_w, h, lyr2.id)
    w2_h2b = add_interior_wall(c, (384.0, 216.0), (576.0, 216.0), int_w, h, lyr2.id)

    add_room(
        c, "Primary Bedroom", [(0.0, 0.0), (192.0, 0.0), (192.0, 216.0), (0.0, 216.0)],
        h, lyr2.id, room_type="bedroom", floor_pattern="wood_plank", room_number="201",
    )
    add_room(
        c, "Primary Bath", [(0.0, 216.0), (192.0, 216.0), (192.0, 360.0), (0.0, 360.0)],
        h, lyr2.id, room_type="bathroom", floor_pattern="tile_grid", room_number="202",
    )
    add_room(
        c, "Upper Gallery", [(192.0, 0.0), (384.0, 0.0), (384.0, 360.0), (192.0, 360.0)],
        h, lyr2.id, room_type="hallway", floor_pattern="wood_plank", room_number="203",
    )
    add_room(
        c, "Bedroom 2", [(384.0, 0.0), (576.0, 0.0), (576.0, 144.0), (384.0, 144.0)],
        h, lyr2.id, room_type="bedroom", floor_pattern="carpet", room_number="204",
    )
    add_room(
        c, "Upper Hall Bath", [(384.0, 144.0), (576.0, 144.0), (576.0, 216.0), (384.0, 216.0)],
        h, lyr2.id, room_type="bathroom", floor_pattern="tile_grid", room_number="205",
    )
    add_room(
        c, "Bedroom 3", [(384.0, 216.0), (576.0, 216.0), (576.0, 360.0), (384.0, 360.0)],
        h, lyr2.id, room_type="bedroom", floor_pattern="carpet", room_number="206",
    )

    add_floor_opening(
        c, [(216.0, 24.0), (360.0, 24.0), (360.0, 144.0), (216.0, 144.0)],
        lyr2.id, opening_type="double_height", label="OPEN TO BELOW",
    )

    add_door(c, w2_v1, 168.0, "single", 32.0, 80.0, lyr2.id, axis="y", swing="left")
    add_door(c, w2_pb, 96.0, "single", 30.0, 80.0, lyr2.id, axis="x", swing="left")
    add_door(c, w2_v2, 96.0, "single", 32.0, 80.0, lyr2.id, axis="y", swing="right")
    add_door(c, w2_v2, 180.0, "single", 30.0, 80.0, lyr2.id, axis="y", swing="left")
    add_door(c, w2_v2, 264.0, "single", 32.0, 80.0, lyr2.id, axis="y", swing="right")
    add_window(c, w2_top, 96.0, "double_hung", 48.0, 48.0, lyr2.id, axis="x")
    add_window(c, w2_top, 480.0, "double_hung", 48.0, 48.0, lyr2.id, axis="x")
    add_window(c, w2_bot, 480.0, "double_hung", 48.0, 48.0, lyr2.id, axis="x")

    add_fixture(c, "bed_king", 72.0, 45.0, 0.0, lyr2.id)
    add_fixture(c, "bathtub", 33.0, 342.0, 0.0, lyr2.id)
    add_fixture(c, "toilet", 90.0, 343.0, 180.0, lyr2.id)
    add_fixture(c, "vanity_double", 150.0, 342.0, 180.0, lyr2.id)
    add_fixture(c, "bed_queen", 495.0, 44.0, 0.0, lyr2.id)
    add_fixture(c, "bathtub", 543.0, 162.0, 180.0, lyr2.id)
    add_fixture(c, "toilet", 488.0, 161.0, 0.0, lyr2.id)
    add_fixture(c, "vanity_single", 450.0, 203.0, 180.0, lyr2.id)
    add_fixture(c, "bed_queen", 495.0, 314.0, 180.0, lyr2.id)

    # Garage roof on Level 1 (East-West ridge perpendicular to 2-story wall; sheds North & South)
    add_roof(c, [wg_top, wg_bot], [wg_right, w1_r_shared], pitch_rise=5, overhang=12.0)
    add_roof(c, [w2_top, w2_right, w2_bot, w2_left], [], pitch_rise=6, overhang=18.0)

    # Rear Patio Polylines, Dimension Chains & Leader Callout
    c.polyline_sets.append([
        Polyline((180.0, 0.0), (180.0, -96.0), identifier=c.new_id("polyline"), layer_id=lyr1.id),
        Polyline((180.0, -96.0), (384.0, -96.0), identifier=c.new_id("polyline"), layer_id=lyr1.id),
        Polyline((384.0, -96.0), (384.0, 0.0), identifier=c.new_id("polyline"), layer_id=lyr1.id),
    ])
    add_dimension_chain(c, [(0.0, 0.0), (576.0, 0.0), (840.0, 0.0)], -132.0, lyr1.id)
    add_leader(c, (280.0, -48.0), (390.0, -48.0), (420.0, -48.0), "Rear Patio", lyr1.id)

    meta = PlanMetadata(
        number=20,
        slug="executive_two_story_custom_estate",
        title="Executive 2-Story Estate with Garage, Open Foyer & Gourmet Kitchen",
        tier="Complex",
        target_sqft=3528,
        stories=2,
        roof_summary="Dual Roofs: L1 Garage 5/12 Gable + L2 Main 6/12 Hip",
        features_tested=[
            "Full end-to-end EstiSketch feature stress test (2 stories, attached slab garage, dual roofs)",
            "L-shaped stair + Level 2 Double-Height FloorOpening ('OPEN TO BELOW')",
            "All 5 window types + single/double/pocket/sliding/frame/garage doors",
            "Gourmet corner + island + pantry kitchen, 2.5 baths, laundry, office, patio & annotations",
        ],
        manual_steps=[
            ("Level 1 Main + Garage + Gourmet Kitchen", [
                "On Level 1, draw the 48' 0\" x 30' 0\" main shell (split East wall at y = 6' 0\") and attach the 22' 0\" x 24' 0\" Slab Garage on the East.",
                "Partition Office, Foyer/Great Room, Gourmet Kitchen, Laundry/Mudroom, and Powder Room.",
                "Place Double Entry Door, Sliding Patio Door, Pocket Laundry Door, Frame Kitchen Opening, and 16' Garage Door.",
                "Lay out Corner Cabinets, Dishwasher, Sink Base, Fridge, Tall Pantry, Range, and Kitchen Island.",
                "Place L-Shaped Staircase (14 steps, right turn at step 7) at (19' 0\", 16' 0\"), and generate a 5/12 Gable roof over the Garage.",
            ]),
            ("Level 2 + Open-to-Below + Hip Roof", [
                "Add Level 2 (elevation 8' 10\"), trace the 48' 0\" x 30' 0\" shell, and partition Primary Suite, Upper Gallery, Bed 2, Hall Bath, and Bed 3.",
                "Add a Double-Height FloorOpening ('OPEN TO BELOW') in the North Upper Gallery overlooking the Great Room/Dining.",
                "Generate a 6/12 Hip roof over Level 2, add Rear Patio polylines, exterior Dimension Chain, Leader, and set North Compass to 30 deg.",
            ]),
            ("End-to-End Export & Takeoff Check", [
                "Inspect 3D View (Textured/Clay/Sketch/X-Ray, Dollhouse Level slider, sun angle).",
                "Test Takeoff / Material Estimates, PDF/SVG Print Preview, PNG/JPG Snapshot, .sh3d Export, and Save/Reopen .esk.",
            ]),
        ],
        qa_checklist=[
            "Do all rooms, openings, stairs, dual roofs, and fixtures survive Save -> Reopen .esk without any drift?",
            "Does Project Design Check pass with zero errors?",
            "Do Takeoff, Print Export, 3D Viewport, and .sh3d Export all complete cleanly on this complex model?",
        ],
    )
    return meta, c


COMPLEX_PLAN_BUILDERS: List[PlanBuilder] = [
    build_plan_11_bay_window_curved_sunroom,
    build_plan_12_cathedral_sloped_wall_chalet,
    build_plan_13_simple_two_story_colonial,
    build_plan_14_two_story_attached_garage_hip,
    build_plan_15_t_shaped_farmhouse_porch,
    build_plan_16_two_story_open_to_below_foyer,
    build_plan_17_two_story_winder_stair_townhouse,
    build_plan_18_split_wing_curved_gallery_villa,
    build_plan_19_three_story_narrow_spiral_tower_home,
    build_plan_20_executive_two_story_custom_estate,
]
