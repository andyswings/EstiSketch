import math
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from EstiSketch.Canvas.label_utils import (  # noqa: E402
    OrientedBox,
    choose_opening_label_side,
    obb_intersects,
    upright_angle,
)


@pytest.mark.parametrize("deg,expected", [
    (0, 0), (45, 45), (89, 89), (90, -90), (-90, -90), (135, -45),
    (180, 0), (-135, 45), (270, -90), (-45, -45), (360, 0), (-180, 0),
])
def test_upright_angle(deg, expected):
    got = math.degrees(upright_angle(math.radians(deg)))
    assert got == pytest.approx(expected, abs=1e-6)


def test_never_upside_down():
    for d in range(-720, 721, 7):
        r = upright_angle(math.radians(d))
        assert -math.pi / 2 - 1e-9 <= r < math.pi / 2


def test_obb_intersects_axis_aligned_and_rotated() -> None:
    """SAT intersection handles axis-aligned, rotated, and separated boxes."""
    a = OrientedBox(center=(0.0, 0.0), ux=1.0, uy=0.0, half_w=10.0, half_h=5.0)
    b_hit = OrientedBox(center=(12.0, 4.0), ux=1.0, uy=0.0, half_w=5.0, half_h=3.0)
    b_miss = OrientedBox(center=(16.0, 0.0), ux=1.0, uy=0.0, half_w=5.0, half_h=3.0)
    assert obb_intersects(a, b_hit) is True
    assert obb_intersects(a, b_miss) is False

    cos45 = math.cos(math.radians(45.0))
    sin45 = math.sin(math.radians(45.0))
    rot_hit = OrientedBox(center=(12.0, 6.0), ux=cos45, uy=sin45, half_w=6.0, half_h=4.0)
    rot_miss = OrientedBox(center=(18.0, 12.0), ux=cos45, uy=sin45, half_w=6.0, half_h=4.0)
    assert obb_intersects(a, rot_hit) is True
    assert obb_intersects(a, rot_miss) is False


def test_choose_opening_label_side_prefers_exterior_regardless_of_winding() -> None:
    """Exterior walls place labels outside even if cabinets sit inside on +p."""
    room = ([(0.0, 0.0), (240.0, 0.0), (240.0, 180.0), (0.0, 180.0)], [])
    sink_cabinet = OrientedBox(center=(100.0, 12.0), ux=1.0, uy=0.0, half_w=36.0, half_h=12.0)

    # Top wall drawn left-to-right (+p points downward into the room)
    sign_cw = choose_opening_label_side(
        center=(100.0, 0.0),
        tangent=(1.0, 0.0),
        normal=(0.0, 1.0),
        wall_thickness=6.0,
        label_width=36.0,
        label_height=12.0,
        margin=4.0,
        rooms=[room],
        fixture_boxes=[sink_cabinet],
        wall_boxes=[],
        is_exterior=True,
    )
    assert sign_cw == -1

    # Top wall drawn right-to-left (+p points upward outside the room)
    sign_ccw = choose_opening_label_side(
        center=(100.0, 0.0),
        tangent=(-1.0, 0.0),
        normal=(0.0, -1.0),
        wall_thickness=6.0,
        label_width=36.0,
        label_height=12.0,
        margin=4.0,
        rooms=[room],
        fixture_boxes=[sink_cabinet],
        wall_boxes=[],
        is_exterior=True,
    )
    assert sign_ccw == 1

    # Fallback when no rooms exist: point away from building_center
    sign_no_rooms = choose_opening_label_side(
        center=(100.0, 0.0),
        tangent=(1.0, 0.0),
        normal=(0.0, 1.0),
        wall_thickness=6.0,
        label_width=36.0,
        label_height=12.0,
        margin=4.0,
        rooms=[],
        fixture_boxes=[],
        wall_boxes=[],
        is_exterior=True,
        building_center=(120.0, 90.0),
    )
    assert sign_no_rooms == -1


def test_choose_opening_label_side_interior_swing_obstacles_rooms_and_awning() -> None:
    """Interior doors avoid swing arc and fixtures, prefer larger rooms, and clear awnings."""
    small_hall = ([(0.0, 0.0), (48.0, 0.0), (48.0, 120.0), (0.0, 120.0)], [])
    large_living = ([(-200.0, 0.0), (0.0, 0.0), (0.0, 200.0), (-200.0, 200.0)], [])

    # Interior door with clear space on both sides chooses preferred_side (+normal)
    sign_pref = choose_opening_label_side(
        center=(0.0, 60.0),
        tangent=(0.0, 1.0),
        normal=(-1.0, 0.0),
        wall_thickness=4.5,
        label_width=36.0,
        label_height=12.0,
        margin=4.0,
        rooms=[small_hall, large_living],
        fixture_boxes=[],
        wall_boxes=[],
        preferred_side=(-1.0, 0.0),
    )
    assert sign_pref == 1

    # If a fixture blocks preferred_side (-1, 0), flip to the unobstructed side (-1 -> +X)
    cabinet = OrientedBox(center=(-16.0, 60.0), ux=1.0, uy=0.0, half_w=12.0, half_h=24.0)
    sign_flipped = choose_opening_label_side(
        center=(0.0, 60.0),
        tangent=(0.0, 1.0),
        normal=(-1.0, 0.0),
        wall_thickness=4.5,
        label_width=36.0,
        label_height=12.0,
        margin=4.0,
        rooms=[small_hall, large_living],
        fixture_boxes=[cabinet],
        wall_boxes=[],
        preferred_side=(-1.0, 0.0),
    )
    assert sign_flipped == -1

    # Symmetric interior opening without preferred_side picks larger room (-X -> +1)
    sign_larger = choose_opening_label_side(
        center=(0.0, 60.0),
        tangent=(0.0, 1.0),
        normal=(-1.0, 0.0),
        wall_thickness=4.5,
        label_width=36.0,
        label_height=12.0,
        margin=4.0,
        rooms=[small_hall, large_living],
        fixture_boxes=[],
        wall_boxes=[],
        preferred_side=None,
    )
    assert sign_larger == 1

    # Window with projecting awning on +normal skips fixture sitting outside projection if needed
    # and respects extra_offset_pos when checking overlap
    planter = OrientedBox(center=(100.0, 24.0), ux=1.0, uy=0.0, half_w=20.0, half_h=6.0)
    sign_awning = choose_opening_label_side(
        center=(100.0, 0.0),
        tangent=(1.0, 0.0),
        normal=(0.0, 1.0),
        wall_thickness=6.0,
        label_width=36.0,
        label_height=12.0,
        margin=4.0,
        rooms=[],
        fixture_boxes=[planter],
        wall_boxes=[],
        extra_offset_pos=10.0,
    )
    assert sign_awning == -1
