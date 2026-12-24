"""Headless unit tests for exact mitered wall-corner, T-junction, and X-crossing snapping."""

from __future__ import annotations

from dataclasses import dataclass
import math
from types import SimpleNamespace

import pytest

from EstiSketch import config
from EstiSketch.geometry.wall_joins import WallJoinSegment, collect_wall_corner_points
from EstiSketch.snapping_manager import SnappingManager


@dataclass
class _StubWall:
    start: tuple[float, float]
    end: tuple[float, float]
    width: float
    level_id: str = "level_0"
    is_curved: bool = False


def _make_sm(threshold: float = 4.0) -> SnappingManager:
    cfg = SimpleNamespace(**config.DEFAULT_SETTINGS)
    cfg.ENABLE_CENTERLINE_SNAPPING = False
    return SnappingManager(snap_enabled=True, snap_threshold=threshold, config=cfg)


def _has_point(points: list[tuple[float, float]], target: tuple[float, float], tol: float = 1e-3) -> bool:
    return any(math.hypot(px - target[0], py - target[1]) <= tol for px, py in points)


def test_l_corner_6in_and_4_5in_snapping_beats_centerline() -> None:
    """Inside and outside mitered L-corners snap cleanly without centerline stealing the snap."""
    # 6-inch walls meeting at (0, 0)
    w_h = _StubWall((0.0, 0.0), (100.0, 0.0), 6.0)
    w_v = _StubWall((0.0, 0.0), (0.0, 100.0), 6.0)
    segs = [
        WallJoinSegment(1, w_h.start, w_h.end, w_h.width),
        WallJoinSegment(2, w_v.start, w_v.end, w_v.width),
    ]
    corners = collect_wall_corner_points(segs)
    assert _has_point(corners, (3.0, 3.0))
    assert _has_point(corners, (-3.0, -3.0))

    sm = _make_sm(threshold=4.0)
    pt_in, kind_in = sm.snap_point(3.1, 2.9, 3.1, 2.9, [w_h, w_v], [])
    assert kind_in == "wall_corner"
    assert pt_in == pytest.approx((3.0, 3.0), abs=1e-4)

    pt_out, kind_out = sm.snap_point(-2.9, -3.1, -2.9, -3.1, [w_h, w_v], [])
    assert kind_out == "wall_corner"
    assert pt_out == pytest.approx((-3.0, -3.0), abs=1e-4)

    pt_ep, kind_ep = sm.snap_point(0.1, -0.1, 0.1, -0.1, [w_h, w_v], [])
    assert kind_ep == "endpoint"
    assert pt_ep == pytest.approx((0.0, 0.0), abs=1e-4)

    # 4.5-inch walls: corner (2.25, 2.25) is within 4.0" of both centerlines and (0, 0)
    w45_h = _StubWall((0.0, 0.0), (100.0, 0.0), 4.5)
    w45_v = _StubWall((0.0, 0.0), (0.0, 100.0), 4.5)
    pt45, kind45 = sm.snap_point(2.25, 2.25, 2.25, 2.25, [w45_h, w45_v], [])
    assert kind45 == "wall_corner"
    assert pt45 == pytest.approx((2.25, 2.25), abs=1e-4)

    pt45_ep, kind45_ep = sm.snap_point(0.0, 0.0, 0.0, 0.0, [w45_h, w45_v], [])
    assert kind45_ep == "endpoint"
    assert pt45_ep == pytest.approx((0.0, 0.0), abs=1e-4)


def test_room_draw_from_first_corner_to_second_corner_not_pulled_to_centerline() -> None:
    """Dragging along a wall face to the next corner does not get hijacked by snap_ray_to_walls."""
    walls = [
        _StubWall((0.0, 0.0), (100.0, 0.0), 6.0),
        _StubWall((100.0, 0.0), (100.0, 100.0), 6.0),
        _StubWall((100.0, 100.0), (0.0, 100.0), 6.0),
        _StubWall((0.0, 100.0), (0.0, 0.0), 6.0),
    ]
    sm = _make_sm(threshold=4.0)

    # First vertex at inside corner (3, 3), dragging horizontally to (97, 3)
    pt, kind = sm.snap_point(97.2, 3.1, 3.0, 3.0, walls, [])
    assert kind == "wall_corner"
    assert pt == pytest.approx((97.0, 3.0), abs=1e-4)


def test_mixed_thickness_oblique_t_and_x_junction_corners() -> None:
    """Mixed thicknesses, 45-deg corners, T-junctions, X-crossings, and level isolation."""
    # Mixed-thickness L-corner (6" horizontal + 4" vertical at (100, 0))
    mixed = [
        WallJoinSegment(1, (0.0, 0.0), (100.0, 0.0), 6.0),
        WallJoinSegment(2, (100.0, 0.0), (100.0, 100.0), 4.0),
    ]
    mixed_pts = collect_wall_corner_points(mixed)
    assert _has_point(mixed_pts, (98.0, 3.0))
    assert _has_point(mixed_pts, (102.0, -3.0))

    # Oblique 45-degree corner
    c45 = math.cos(math.radians(45.0))
    s45 = math.sin(math.radians(45.0))
    oblique = [
        WallJoinSegment(1, (0.0, 0.0), (100.0, 0.0), 6.0),
        WallJoinSegment(2, (0.0, 0.0), (100.0 * c45, 100.0 * s45), 6.0),
    ]
    oblique_pts = collect_wall_corner_points(oblique)
    tan_half = math.tan(math.radians(22.5))
    # Inside corner at y = +3, x = 3 / tan(22.5deg); outside corner at (-3 / tan(22.5deg), -3)
    assert _has_point(oblique_pts, (3.0 / tan_half, 3.0))
    assert _has_point(oblique_pts, (-3.0 / tan_half, -3.0))

    # Mid-wall T-junction (4" stem meeting 6" horizontal host, plus face-abutted variant)
    t_center = [
        WallJoinSegment(1, (0.0, 0.0), (200.0, 0.0), 6.0),
        WallJoinSegment(2, (100.0, 0.0), (100.0, 80.0), 4.0),
    ]
    t_pts = collect_wall_corner_points(t_center)
    assert _has_point(t_pts, (98.0, 3.0))
    assert _has_point(t_pts, (102.0, 3.0))

    t_abut = [
        WallJoinSegment(1, (0.0, 0.0), (200.0, 0.0), 6.0),
        WallJoinSegment(2, (100.0, 3.0), (100.0, 80.0), 4.0),
    ]
    t_abut_pts = collect_wall_corner_points(t_abut)
    assert _has_point(t_abut_pts, (98.0, 3.0))
    assert _has_point(t_abut_pts, (102.0, 3.0))

    # Split-endpoint T-junction (3 walls at (100, 0))
    split_t = [
        WallJoinSegment(1, (0.0, 0.0), (100.0, 0.0), 6.0),
        WallJoinSegment(2, (100.0, 0.0), (200.0, 0.0), 6.0),
        WallJoinSegment(3, (100.0, 0.0), (100.0, 80.0), 4.0),
    ]
    split_pts = collect_wall_corner_points(split_t)
    assert len(split_pts) == 2
    assert _has_point(split_pts, (98.0, 3.0))
    assert _has_point(split_pts, (102.0, 3.0))

    # Crossing X-junction
    x_cross = [
        WallJoinSegment(1, (0.0, 50.0), (100.0, 50.0), 6.0),
        WallJoinSegment(2, (50.0, 0.0), (50.0, 100.0), 4.0),
    ]
    x_pts = collect_wall_corner_points(x_cross)
    assert len(x_pts) == 4
    for cx in (48.0, 52.0):
        for cy in (47.0, 53.0):
            assert _has_point(x_pts, (cx, cy))

    # Different level_id walls never produce corners
    diff_lvl = [
        WallJoinSegment(1, (0.0, 0.0), (100.0, 0.0), 6.0, level_id="lvl_1"),
        WallJoinSegment(2, (0.0, 0.0), (0.0, 100.0), 6.0, level_id="lvl_2"),
    ]
    assert collect_wall_corner_points(diff_lvl) == []
