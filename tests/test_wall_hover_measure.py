"""Unit tests for pre-click wall-drawing hover measurements and rendering."""

from __future__ import annotations

import math

import cairo
import gi
import pytest

gi.require_version("Gtk", "4.0")

from EstiSketch.Canvas.canvas_draw import CanvasDrawMixin  # noqa: E402
from EstiSketch.components import Wall  # noqa: E402
from EstiSketch.geometry.wall_hover_measure import (  # noqa: E402
    compute_wall_hover_measurements,
)
from EstiSketch.measurement_utils import MeasurementConverter  # noqa: E402


def test_hover_midpoint_between_perpendicular_walls() -> None:
    """Midpoint hover measures exact clear space to each intersecting wall's near face."""
    host = Wall((0.0, 0.0), (120.0, 0.0), width=4.5, height=96.0)
    left = Wall((0.0, 0.0), (0.0, 96.0), width=4.5, height=96.0)
    right = Wall((120.0, 0.0), (120.0, 96.0), width=4.5, height=96.0)

    meas = compute_wall_hover_measurements((60.0, 0.0), 4.5, [host, left, right])
    assert meas is not None
    assert meas.host_wall is host
    assert meas.neg_side is not None
    assert meas.pos_side is not None
    assert meas.neg_side.hit_kind == "wall_face"
    assert meas.pos_side.hit_kind == "wall_face"
    # (60 - 2.25) - 2.25 = 55.5" on each side
    assert math.isclose(meas.neg_side.distance_in, 55.5, rel_tol=1e-6)
    assert math.isclose(meas.pos_side.distance_in, 55.5, rel_tol=1e-6)


def test_hover_updates_as_cursor_slides_along_wall() -> None:
    """Sliding the cursor shifts negative/positive side measurements complementarily."""
    host = Wall((0.0, 0.0), (120.0, 0.0), width=4.5, height=96.0)
    left = Wall((0.0, 0.0), (0.0, 96.0), width=4.5, height=96.0)
    right = Wall((120.0, 0.0), (120.0, 96.0), width=4.5, height=96.0)

    m1 = compute_wall_hover_measurements((40.0, 1.0), 4.5, [host, left, right])
    m2 = compute_wall_hover_measurements((80.0, 1.0), 4.5, [host, left, right])
    assert m1 is not None and m2 is not None
    assert m1.neg_side is not None and m1.pos_side is not None
    assert m2.neg_side is not None and m2.pos_side is not None
    assert math.isclose(m1.neg_side.distance_in, 35.5, rel_tol=1e-6)
    assert math.isclose(m1.pos_side.distance_in, 75.5, rel_tol=1e-6)
    assert math.isclose(m2.neg_side.distance_in, 75.5, rel_tol=1e-6)
    assert math.isclose(m2.pos_side.distance_in, 35.5, rel_tol=1e-6)


def test_hover_open_wall_falls_back_to_wall_endpoints() -> None:
    """When no intersecting walls bound the host wall, fall back to wall ends."""
    host = Wall((10.0, 20.0), (110.0, 20.0), width=4.5, height=96.0)

    meas = compute_wall_hover_measurements((60.0, 20.0), 6.0, [host])
    assert meas is not None
    assert meas.neg_side is not None and meas.pos_side is not None
    assert meas.neg_side.hit_kind == "wall_end"
    assert meas.pos_side.hit_kind == "wall_end"
    # 50" to start - 3" half new wall = 47"
    assert math.isclose(meas.neg_side.distance_in, 47.0, rel_tol=1e-6)
    assert math.isclose(meas.pos_side.distance_in, 47.0, rel_tol=1e-6)


def test_hover_collinear_split_wall_chain_and_t_wall() -> None:
    """Collinear split segments merge into one chain while T-walls still bound faces."""
    seg_a = Wall((0.0, 0.0), (60.0, 0.0), width=4.5, height=96.0)
    seg_b = Wall((60.0, 0.0), (120.0, 0.0), width=4.5, height=96.0)
    t_wall = Wall((60.0, 0.0), (60.0, 60.0), width=4.5, height=96.0)

    # Hovering on seg_b at x=90: -u hits t_wall near face (62.25), +u hits chain open end (120)
    meas = compute_wall_hover_measurements((90.0, 0.0), 4.5, [seg_a, seg_b, t_wall])
    assert meas is not None
    assert meas.neg_side is not None and meas.pos_side is not None
    assert meas.neg_side.hit_kind == "wall_face"
    assert meas.pos_side.hit_kind == "wall_end"
    assert math.isclose(meas.neg_side.distance_in, (90.0 - 2.25) - 62.25, rel_tol=1e-6)
    assert math.isclose(meas.pos_side.distance_in, 120.0 - (90.0 + 2.25), rel_tol=1e-6)

    # Without t_wall, collinear seg_a extends the -u open end to x=0
    meas_open = compute_wall_hover_measurements((90.0, 0.0), 4.5, [seg_a, seg_b])
    assert meas_open is not None and meas_open.neg_side is not None
    assert meas_open.neg_side.hit_kind == "wall_end"
    assert math.isclose(meas_open.neg_side.distance_in, 90.0 - 2.25, rel_tol=1e-6)


def test_hover_diagonal_intersecting_wall_footprint() -> None:
    """An angled intersecting wall projects its half-thickness along sin(alpha)."""
    host = Wall((0.0, 0.0), (100.0, 0.0), width=4.5, height=96.0)
    # 45-degree wall intersecting host at x=0
    diag = Wall((-20.0, -20.0), (40.0, 40.0), width=4.5, height=96.0)

    meas = compute_wall_hover_measurements((50.0, 0.0), 4.5, [host, diag])
    assert meas is not None and meas.neg_side is not None
    assert meas.neg_side.hit_kind == "wall_face"
    expected_face = 2.25 / math.sin(math.pi / 4.0)
    assert math.isclose(meas.neg_side.distance_in, (50.0 - 2.25) - expected_face, rel_tol=1e-5)


def test_hover_far_from_walls_returns_none() -> None:
    """Hovering in open space away from walls yields None."""
    host = Wall((0.0, 0.0), (100.0, 0.0), width=4.5, height=96.0)
    assert compute_wall_hover_measurements((50.0, 40.0), 4.5, [host]) is None


class _DummyCanvas(CanvasDrawMixin):
    def __init__(self) -> None:
        self.zoom = 1.0
        self.offset_x = 0.0
        self.offset_y = 0.0
        self.tool_mode = "draw_walls"
        self.drawing_wall = False
        self.converter = MeasurementConverter()
        self._last_mouse_pos = (60.0, 12.0)
        self.wall_hover_measurements = None


def test_draw_wall_hover_measurements_cairo_balance() -> None:
    """Rendering preserves Cairo state stack and skips once drawing starts."""
    host = Wall((0.0, 0.0), (120.0, 0.0), width=4.5, height=96.0)
    left = Wall((0.0, 0.0), (0.0, 96.0), width=4.5, height=96.0)
    meas = compute_wall_hover_measurements((60.0, 0.0), 4.5, [host, left])

    canvas = _DummyCanvas()
    canvas.wall_hover_measurements = meas
    surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, 320, 200)
    cr = cairo.Context(surface)
    cr.save()

    canvas.draw_wall_hover_measurements(cr, 2.0)
    canvas.drawing_wall = True
    canvas.draw_wall_hover_measurements(cr, 2.0)

    # cr.restore() matches only the outer cr.save(), proving zero leaked saves.
    cr.restore()
    with pytest.raises(cairo.Error):
        cr.restore()
