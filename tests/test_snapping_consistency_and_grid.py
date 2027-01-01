"""Tests for Issue #10: consistent snapping across tools and unit-aware Snap to Grid."""

from __future__ import annotations

import os
import sys
from collections.abc import Iterator
from types import SimpleNamespace

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from EstiSketch import config  # noqa: E402
from EstiSketch.Canvas.canvas_area import CanvasArea  # noqa: E402
from EstiSketch.components import Wall  # noqa: E402
from EstiSketch.measurement_utils import grid_spacings_inches, set_unit_system  # noqa: E402
from EstiSketch.snapping_manager import SnappingManager  # noqa: E402
from EstiSketch.ui.command_registry import build_command_catalog  # noqa: E402


@pytest.fixture(autouse=True)
def _reset_units() -> Iterator[None]:
    set_unit_system("feet_inches")
    yield
    set_unit_system("feet_inches")


def _make_canvas(**cfg_overrides: object) -> CanvasArea:
    cfg_dict = config.DEFAULT_SETTINGS.copy()
    cfg_dict.update(cfg_overrides)
    cfg = SimpleNamespace(**cfg_dict)
    canvas = CanvasArea(cfg)
    canvas.zoom = 1.0
    canvas.offset_x = 0.0
    canvas.offset_y = 0.0
    canvas.save_state = lambda: None
    return canvas


def _add_corner_walls(canvas: CanvasArea) -> tuple[Wall, Wall]:
    w1 = Wall((24.0, 24.0), (144.0, 24.0), 5.5, 96.0, identifier="w1", layer_id=canvas.active_layer_id)
    w2 = Wall((24.0, 24.0), (24.0, 120.0), 5.5, 96.0, identifier="w2", layer_id=canvas.active_layer_id)
    canvas.wall_sets = [[w1, w2]]
    canvas.walls = []
    return w1, w2


def _to_dev(canvas: CanvasArea, mx: float, my: float) -> tuple[float, float]:
    ppi = float(getattr(canvas.config, "PIXELS_PER_INCH", 2.0))
    return canvas.model_to_device(mx, my, ppi)


def test_dimension_tool_hover_and_clicks_snap_to_committed_walls() -> None:
    canvas = _make_canvas(SNAP_ENABLED=True, SNAP_TO_GRID=False, SNAP_THRESHOLD=4.0)
    _add_corner_walls(canvas)
    canvas.set_tool_mode("add_dimension")

    # Hover slightly off inside mitered corner (24 + 5.5/2 = 26.75, 26.75) before Click 1
    dx, dy = _to_dev(canvas, 26.0, 25.5)
    canvas.on_motion(None, dx, dy)
    assert canvas.snap_type in ("endpoint", "wall_corner")
    assert canvas.snap_pos == pytest.approx((26.75, 26.75), abs=0.05)

    # Click 1 near corner snaps start
    canvas._handle_dimension_click(1, dx, dy)
    assert canvas.drawing_dimension is True
    assert canvas.dimension_start == pytest.approx((26.75, 26.75), abs=0.05)

    # Click 2 near wall end (144, 24) snaps end
    dx2, dy2 = _to_dev(canvas, 142.0, 25.0)
    canvas._handle_dimension_click(1, dx2, dy2)
    assert canvas.dimension_end == pytest.approx((144.0, 24.0), abs=0.05)

    # Click 3 sets offset unsnapped
    dx3, dy3 = _to_dev(canvas, 84.0, 4.0)
    canvas._handle_dimension_click(1, dx3, dy3)
    assert len(canvas.dimensions) == 1
    dim = canvas.dimensions[0]
    assert dim.start == pytest.approx((26.75, 26.75), abs=0.05)
    assert dim.end == pytest.approx((144.0, 24.0), abs=0.05)


def test_dimension_chain_hover_and_clicks_snap_to_wall_sets() -> None:
    canvas = _make_canvas(SNAP_ENABLED=True, SNAP_TO_GRID=False, SNAP_THRESHOLD=4.0)
    _add_corner_walls(canvas)
    canvas.set_tool_mode("add_dimension_chain")

    dx, dy = _to_dev(canvas, 26.0, 25.0)
    canvas.on_motion(None, dx, dy)
    assert canvas.snap_type in ("endpoint", "wall_corner")
    assert canvas.snap_pos == pytest.approx((26.75, 26.75), abs=0.05)

    canvas._handle_dimension_chain_click(1, dx, dy)
    assert canvas.dimension_chain_points[0] == pytest.approx((26.75, 26.75), abs=0.05)

    dx2, dy2 = _to_dev(canvas, 142.5, 25.0)
    canvas._handle_dimension_chain_click(1, dx2, dy2)
    assert canvas.dimension_chain_points[1] == pytest.approx((144.0, 24.0), abs=0.05)


def test_stair_hover_placement_and_drag_snap() -> None:
    canvas = _make_canvas(SNAP_ENABLED=True, SNAP_TO_GRID=False, SNAP_THRESHOLD=4.0)
    _add_corner_walls(canvas)
    canvas.set_tool_mode("add_stair")

    # Hover before placement snaps to inside mitered wall corner
    dx, dy = _to_dev(canvas, 25.5, 25.0)
    canvas._handle_stair_motion(dx, dy)
    assert canvas.snap_type in ("endpoint", "wall_corner")
    assert canvas.snap_pos == pytest.approx((26.75, 26.75), abs=0.05)

    # Click 1 places stair start at snapped wall corner
    canvas._handle_stair_click(1, dx, dy)
    assert canvas.temp_object is not None
    assert canvas.temp_object.start_point == pytest.approx((26.75, 26.75), abs=0.05)
    canvas.finish_adding_stair()
    stair = canvas.stairs[0]

    # Grid snapping applies to stair placement when enabled in open space
    # (away from any 22.5° polar ray off the acquired corner (26.75, 26.75))
    canvas.config.SNAP_TO_GRID = True
    canvas.snap_manager.sync_from_config()
    canvas.action_state = "idle"
    gx, gy = _to_dev(canvas, 100.0, 136.0)
    canvas._handle_stair_click(1, gx, gy)
    assert canvas.temp_object.start_point == pytest.approx((96.0, 132.0), abs=0.01)
    canvas.finish_adding_stair()

    # Dragging an existing stair snaps its start_point
    canvas.config.SNAP_TO_GRID = False
    canvas.snap_manager.sync_from_config()
    stair.start_point = (50.0, 50.0)
    canvas.dragging_stair = stair
    canvas.stair_drag_start_pos = (50.0, 50.0)
    ppi = float(getattr(canvas.config, "PIXELS_PER_INCH", 2.0))
    canvas.on_drag_update(None, (25.5 - 50.0) * ppi, (24.5 - 50.0) * ppi)
    assert stair.start_point == pytest.approx((26.75, 26.75), abs=0.05)
    assert canvas.snap_type in ("endpoint", "wall_corner")


def test_polyline_circle_arc_snap_to_committed_walls() -> None:
    canvas = _make_canvas(SNAP_ENABLED=True, SNAP_TO_GRID=False, SNAP_THRESHOLD=4.0)
    _add_corner_walls(canvas)
    dx, dy = _to_dev(canvas, 25.5, 25.0)

    canvas.set_tool_mode("add_polyline")
    canvas._handle_polyline_click(1, dx, dy)
    assert canvas.current_polyline_start == pytest.approx((26.75, 26.75), abs=0.05)

    canvas.set_tool_mode("add_circle")
    canvas._handle_circle_click(1, dx, dy)
    assert canvas.circle_center == pytest.approx((26.75, 26.75), abs=0.05)

    canvas.set_tool_mode("add_arc")
    canvas._handle_arc_click(1, dx, dy)
    assert canvas.arc_start == pytest.approx((26.75, 26.75), abs=0.05)


def test_grid_snap_imperial_and_metric_and_priority() -> None:
    cfg = SimpleNamespace(**{**config.DEFAULT_SETTINGS, "SNAP_ENABLED": True, "SNAP_TO_GRID": True})
    sm = SnappingManager(snap_enabled=True, snap_threshold=4.0, config=cfg)

    # Imperial minor grid = 12"
    minor_imp, major_imp = grid_spacings_inches("feet_inches")
    assert (minor_imp, major_imp) == (12.0, 96.0)
    pt, stype = sm.snap_point(17.0, 29.0, 17.0, 29.0, [], [])
    assert stype == "grid"
    assert pt == pytest.approx((12.0, 24.0))

    # Metric minor grid = 0.25 m = 25/2.54 in
    set_unit_system("meters")
    minor_m, major_m = grid_spacings_inches("meters")
    assert minor_m == pytest.approx(25.0 / 2.54)
    assert major_m == pytest.approx(200.0 / 2.54)
    xm, ym = 1.2 * minor_m, 2.8 * minor_m
    pt_m, stype_m = sm.snap_point(xm, ym, xm, ym, [], [])
    assert stype_m == "grid"
    assert pt_m == pytest.approx((1.0 * minor_m, 3.0 * minor_m))

    # Wall endpoint/centerline always beats grid snap when within snap_threshold
    set_unit_system("feet_inches")
    w = Wall((27.0, 27.0), (144.0, 27.0), 5.5, 96.0)
    pt_w, stype_w = sm.snap_point(25.0, 25.0, 25.0, 25.0, [w], [])
    assert stype_w in ("endpoint", "wall_centerline", "wall_corner")
    assert pt_w == pytest.approx((27.0, 27.0))

    # When SNAP_TO_GRID is False, open-space point does not snap to grid
    cfg.SNAP_TO_GRID = False
    sm.sync_from_config()
    pt_off, stype_off = sm.snap_point(17.0, 29.0, 17.0, 29.0, [], [])
    assert stype_off != "grid"
    assert pt_off == pytest.approx((17.0, 29.0))


def test_wall_draw_respects_snap_to_grid() -> None:
    canvas = _make_canvas(SNAP_ENABLED=True, SNAP_TO_GRID=True, SNAP_THRESHOLD=4.0)
    canvas.set_tool_mode("draw_walls")
    (pt, stype, _cand, _nf) = canvas._compute_wall_draw_snap(17.0, 29.0)
    assert stype == "grid"
    assert pt == pytest.approx((12.0, 24.0))


def test_snap_popover_grid_toggle_and_command() -> None:
    gi = pytest.importorskip("gi")
    gi.require_version("Gtk", "4.0")
    from EstiSketch.main import EstimatorApp

    cfg = SimpleNamespace(**{**config.DEFAULT_SETTINGS, "SNAP_ENABLED": True, "SNAP_TO_GRID": False})
    sm = SnappingManager(snap_enabled=True, snap_threshold=4.0, config=cfg)
    app = EstimatorApp.__new__(EstimatorApp)
    app.config = cfg
    app.canvas = SimpleNamespace(
        snap_manager=sm,
        emit=lambda *_a: None,
        queue_draw=lambda: None,
    )
    app._is_demo_active = lambda: True

    app._build_snap_quick_popover()
    assert app.snap_grid_check.get_active() is False
    assert "Grid" not in app.snap_menu_btn.get_label()

    app.toggle_grid_snapping()
    assert cfg.SNAP_TO_GRID is True
    assert sm.snap_to_grid_enabled is True
    assert app.snap_grid_check.get_active() is True
    assert "Grid" in app.snap_menu_btn.get_label()

    calls: list[str] = []
    fake_app = SimpleNamespace(toggle_grid_snapping=lambda: calls.append("grid"))
    catalog = {c.command_id: c for c in build_command_catalog(fake_app)}
    assert "snap.toggle_grid" in catalog
    catalog["snap.toggle_grid"].callback()
    assert calls == ["grid"]
