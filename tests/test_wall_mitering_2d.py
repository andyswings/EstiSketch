"""Regression tests for 2D wall corner mitering across edge cases."""

from __future__ import annotations

import math
from types import SimpleNamespace

import cairo
import pytest

from EstiSketch import config
from EstiSketch.Canvas.events_wall import CanvasWallMixin
from EstiSketch.Canvas.wall_room_renderer import draw_walls
from EstiSketch.components import Layer, Wall
from EstiSketch.geometry.wall_joins import (
    WallJoinSegment,
    collect_wall_corner_joins,
)


def _make_render_canvas(wall_sets: list[list[Wall]]) -> SimpleNamespace:
    cfg = SimpleNamespace(**config.DEFAULT_SETTINGS)
    layers = {"layer-1": SimpleNamespace(id="layer-1", level_id="lvl-1", visible=True, opacity=1.0)}
    return SimpleNamespace(
        wall_sets=wall_sets,
        walls=[],
        current_wall=None,
        config=cfg,
        zoom=1.0,
        get_layer_by_id=lambda lid: layers.get(lid),
        is_object_on_visible_layer=lambda w: layers.get(w.layer_id, SimpleNamespace(visible=True)).visible,
        get_object_opacity=lambda w: layers.get(w.layer_id, SimpleNamespace(opacity=1.0)).opacity,
    )


def _render_walls(canvas: SimpleNamespace, width: int = 200, height: int = 200) -> tuple[bytes, int]:
    surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, width, height)
    cr = cairo.Context(surf)
    cr.set_source_rgb(1.0, 1.0, 1.0)
    cr.paint()
    draw_walls(canvas, cr)
    surf.flush()
    return bytes(surf.get_data()), surf.get_stride()


def _pixel_rgb(data: bytes, stride: int, x: int, y: int) -> tuple[int, int, int]:
    idx = y * stride + x * 4
    # Cairo ARGB32 on little-endian stores B, G, R, A.
    return (data[idx + 2], data[idx + 1], data[idx])


def test_collect_wall_corner_joins_orientations_levels_and_t_junction() -> None:
    # Separate sets meeting start==start and end==end produce outer miter polygons
    s_start = [
        WallJoinSegment(1, (0.0, 0.0), (100.0, 0.0), width=10.0, level_id="lvl1"),
        WallJoinSegment(2, (0.0, 0.0), (0.0, 100.0), width=10.0, level_id="lvl1"),
    ]
    joins_start = collect_wall_corner_joins(s_start)
    assert len(joins_start) == 1
    assert any(pt[0] == pytest.approx(-5.0) and pt[1] == pytest.approx(-5.0) for pt in joins_start[0][0])

    s_end = [
        WallJoinSegment(3, (0.0, 0.0), (100.0, 0.0), width=10.0, level_id="lvl1"),
        WallJoinSegment(4, (100.0, 100.0), (100.0, 0.0), width=10.0, level_id="lvl1"),
    ]
    joins_end = collect_wall_corner_joins(s_end)
    assert len(joins_end) == 1
    assert any(pt[0] == pytest.approx(105.0) and pt[1] == pytest.approx(-5.0) for pt in joins_end[0][0])

    # Different levels never miter together
    diff_lvl = [
        WallJoinSegment(5, (0.0, 0.0), (100.0, 0.0), width=10.0, level_id="lvl1"),
        WallJoinSegment(6, (0.0, 0.0), (0.0, 100.0), width=10.0, level_id="lvl2"),
    ]
    assert collect_wall_corner_joins(diff_lvl) == []

    # Same-level different layers DO miter together
    same_lvl = [
        WallJoinSegment(7, (0.0, 0.0), (100.0, 0.0), width=10.0, opacity=0.8, level_id="lvl1"),
        WallJoinSegment(8, (0.0, 0.0), (0.0, 100.0), width=10.0, opacity=0.6, level_id="lvl1"),
    ]
    same_joins = collect_wall_corner_joins(same_lvl)
    assert len(same_joins) == 1
    assert same_joins[0][1] == pytest.approx(0.6)

    # T-junction with continuous straight through-wall emits 0 joins
    t_junction = [
        WallJoinSegment(10, (0.0, 50.0), (50.0, 50.0), width=8.0, level_id="lvl1"),
        WallJoinSegment(11, (50.0, 50.0), (100.0, 50.0), width=8.0, level_id="lvl1"),
        WallJoinSegment(12, (50.0, 50.0), (50.0, 120.0), width=6.0, level_id="lvl1"),
    ]
    assert collect_wall_corner_joins(t_junction) == []


def test_draw_walls_miters_disconnected_and_reversed_corner_pixels() -> None:
    # 3 walls in set 0, 4th closing wall reversed in set 1
    w1 = Wall((40.0, 40.0), (140.0, 40.0), 12.0, 96.0, layer_id="layer-1")
    w2 = Wall((140.0, 40.0), (140.0, 140.0), 12.0, 96.0, layer_id="layer-1")
    w3 = Wall((140.0, 140.0), (40.0, 140.0), 12.0, 96.0, layer_id="layer-1")
    w4 = Wall((40.0, 40.0), (40.0, 140.0), 12.0, 96.0, layer_id="layer-1")
    canvas = _make_render_canvas([[w1, w2, w3], [w4]])
    data, stride = _render_walls(canvas)

    # Every outer corner notch (36,36), (143,36), (143,143), (36,143) must be filled black
    for px, py in ((36, 36), (143, 36), (143, 143), (36, 143)):
        assert _pixel_rgb(data, stride, px, py) == (0, 0, 0)


def test_draw_walls_miters_equal_width_closing_corner_after_width_change() -> None:
    # W2 has a thinner width (8"), breaking Cairo's continuous subpath before closing corner (W4->W1, both 12")
    w1 = Wall((40.0, 40.0), (140.0, 40.0), 12.0, 96.0, layer_id="layer-1")
    w2 = Wall((140.0, 40.0), (140.0, 140.0), 8.0, 96.0, layer_id="layer-1")
    w3 = Wall((140.0, 140.0), (40.0, 140.0), 12.0, 96.0, layer_id="layer-1")
    w4 = Wall((40.0, 140.0), (40.0, 40.0), 12.0, 96.0, layer_id="layer-1")
    canvas = _make_render_canvas([[w1, w2, w3, w4]])
    data, stride = _render_walls(canvas)

    assert _pixel_rgb(data, stride, 36, 36) == (0, 0, 0)
    assert _pixel_rgb(data, stride, 142, 36) == (0, 0, 0)
    assert _pixel_rgb(data, stride, 142, 143) == (0, 0, 0)
    assert _pixel_rgb(data, stride, 36, 143) == (0, 0, 0)


def test_draw_walls_miters_closing_corner_with_small_float_drift() -> None:
    w1 = Wall((40.0, 40.0), (140.0, 40.0), 12.0, 96.0, layer_id="layer-1")
    w2 = Wall((140.0, 40.0), (140.0, 140.0), 12.0, 96.0, layer_id="layer-1")
    w3 = Wall((140.0, 140.0), (40.0, 140.0), 12.0, 96.0, layer_id="layer-1")
    w4 = Wall((40.0, 140.0), (40.05, 40.05), 12.0, 96.0, layer_id="layer-1")
    canvas = _make_render_canvas([[w1, w2, w3, w4]])
    data, stride = _render_walls(canvas)

    assert _pixel_rgb(data, stride, 36, 36) == (0, 0, 0)


def test_draw_walls_t_junction_does_not_protrude_past_through_wall() -> None:
    w_left = Wall((40.0, 100.0), (100.0, 100.0), 10.0, 96.0, layer_id="layer-1")
    w_right = Wall((100.0, 100.0), (160.0, 100.0), 10.0, 96.0, layer_id="layer-1")
    w_stem = Wall((100.0, 100.0), (100.0, 160.0), 10.0, 96.0, layer_id="layer-1")
    canvas = _make_render_canvas([[w_left, w_right], [w_stem]])
    data, stride = _render_walls(canvas)

    # Just outside the top exterior face of the horizontal through-wall must stay white
    assert _pixel_rgb(data, stride, 100, 93) == (255, 255, 255)
    assert _pixel_rgb(data, stride, 100, 100) == (0, 0, 0)


def test_apply_wall_length_snaps_closing_corner_exactly() -> None:
    class _DummyCanvas(CanvasWallMixin):
        def __init__(self) -> None:
            self.Wall = Wall
            self.config = SimpleNamespace(**config.DEFAULT_SETTINGS)
            self.config.PIXELS_PER_INCH = 1.0
            self.active_layer_id = "layer-1"
            self._layers = {"layer-1": Layer(id="layer-1", name="L1", level_id="lvl-1")}
            self.existing_ids: list[str] = []
            self.wall_sets: list[list[Wall]] = []
            self.walls: list[Wall] = [
                Wall((0.0, 0.0), (120.0, 0.0), 6.0, 96.0, layer_id="layer-1"),
                Wall((120.0, 0.0), (120.0, 96.0), 6.0, 96.0, layer_id="layer-1"),
                Wall((120.0, 96.0), (0.1, 96.0), 6.0, 96.0, layer_id="layer-1"),
            ]
            self.current_wall = Wall((0.1, 96.0), (0.1, 96.0), 6.0, 96.0, layer_id="layer-1")
            self.mouse_x = 0.1
            self.mouse_y = 0.0
            self.auto_dimension_mode = False
            self.last_wall_angle = math.pi
            self.drawn = False

        def get_layer_by_id(self, lid: str):
            return self._layers.get(lid)

        def generate_identifier(self, prefix: str, _existing: list[str]) -> str:
            return f"{prefix}-{len(self.walls)}"

        def device_to_model(self, x: float, y: float, _ppi: float) -> tuple[float, float]:
            return (x, y)

        def emit(self, _sig: str) -> None:
            pass

        def queue_draw(self) -> None:
            self.drawn = True

    c = _DummyCanvas()
    c.apply_wall_length(96.0)
    assert c.walls[-1].end == (0.0, 0.0)
    assert c.current_wall.start == (0.0, 0.0)
