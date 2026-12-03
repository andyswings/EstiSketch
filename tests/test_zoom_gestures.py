"""Regression tests for 2D/3D two-finger touchpad scroll and pinch-to-zoom gestures."""

from __future__ import annotations

import math
from types import SimpleNamespace
from unittest.mock import MagicMock

import gi

gi.require_version("Gdk", "4.0")
gi.require_version("Gtk", "4.0")
from gi.repository import Gdk, Gtk  # noqa: E402
import pytest  # noqa: E402

from EstiSketch import config  # noqa: E402
from EstiSketch.Canvas import canvas_area  # noqa: E402
from EstiSketch.Canvas.utils import (  # noqa: E402
    MAX_CANVAS_ZOOM,
    MAX_SCROLL_STEPS_PER_EVENT,
    MIN_CANVAS_ZOOM,
    SCROLL_SURFACE_PIXELS_PER_STEP,
    SCROLL_ZOOM_BASE,
    normalize_scroll_delta,
    pinch_scale_to_3d_delta,
    scroll_delta_to_zoom_factor,
)
from EstiSketch.View3D import Viewport3DWidget  # noqa: E402


def _require_gtk_display() -> None:
    if not Gtk.init_check():
        pytest.skip("GTK4 display not available")


def _make_canvas() -> canvas_area.CanvasArea:
    cfg = SimpleNamespace(**config.DEFAULT_SETTINGS)
    cfg.SNAP_ENABLED = False
    canvas = canvas_area.CanvasArea(cfg)
    canvas.zoom = 1.0
    canvas.offset_x = 80.0
    canvas.offset_y = 80.0
    return canvas


def _make_scroll_controller(*, surface: bool) -> SimpleNamespace:
    unit = Gdk.ScrollUnit.SURFACE if surface else Gdk.ScrollUnit.WHEEL
    return SimpleNamespace(
        get_unit=lambda: unit,
        get_current_event=lambda: object(),
    )


def _make_pinch_controller(center: tuple[float, float] | None) -> SimpleNamespace:
    if center is None:
        return SimpleNamespace(get_bounding_box_center=lambda: (False, 0.0, 0.0))
    cx, cy = center
    return SimpleNamespace(get_bounding_box_center=lambda: (True, cx, cy))


def test_normalize_scroll_delta_units_and_clamping() -> None:
    assert normalize_scroll_delta(0.0) == 0.0
    assert normalize_scroll_delta(float("nan")) == 0.0
    assert normalize_scroll_delta(float("inf"), is_surface_unit=True) == 0.0
    assert normalize_scroll_delta(-1.5) == pytest.approx(-1.5)
    assert normalize_scroll_delta(12.0) == pytest.approx(MAX_SCROLL_STEPS_PER_EVENT)
    assert normalize_scroll_delta(-12.0) == pytest.approx(-MAX_SCROLL_STEPS_PER_EVENT)

    surface_step = normalize_scroll_delta(
        -SCROLL_SURFACE_PIXELS_PER_STEP,
        is_surface_unit=True,
    )
    assert surface_step == pytest.approx(-1.0)
    assert normalize_scroll_delta(9999.0, is_surface_unit=True) == pytest.approx(
        MAX_SCROLL_STEPS_PER_EVENT
    )


def test_scroll_delta_to_zoom_factor_reversible_and_positive() -> None:
    zoom_in = scroll_delta_to_zoom_factor(-1.0)
    zoom_out = scroll_delta_to_zoom_factor(1.0)
    assert zoom_in == pytest.approx(SCROLL_ZOOM_BASE)
    assert zoom_in * zoom_out == pytest.approx(1.0)

    large_surface_out = scroll_delta_to_zoom_factor(500.0, is_surface_unit=True)
    assert 0.0 < large_surface_out < 1.0
    assert scroll_delta_to_zoom_factor(-SCROLL_SURFACE_PIXELS_PER_STEP, is_surface_unit=True) == (
        pytest.approx(SCROLL_ZOOM_BASE)
    )


def test_pinch_scale_to_3d_delta_sign_and_bounds() -> None:
    assert pinch_scale_to_3d_delta(1.0) == pytest.approx(0.0)
    assert pinch_scale_to_3d_delta(0.0) == 0.0
    assert pinch_scale_to_3d_delta(-1.0) == 0.0
    assert pinch_scale_to_3d_delta(float("nan")) == 0.0

    delta_in = pinch_scale_to_3d_delta(1.2)
    delta_out = pinch_scale_to_3d_delta(1.0 / 1.2)
    assert delta_in > 0.0
    assert delta_in == pytest.approx(-delta_out)
    assert pinch_scale_to_3d_delta(1e6) == pytest.approx(4.0)
    assert pinch_scale_to_3d_delta(1e-6) == pytest.approx(-4.0)


def test_canvas_registers_vertical_scroll_and_pinch_controllers() -> None:
    _require_gtk_display()
    canvas = _make_canvas()
    flags = canvas._scroll_controller.get_flags()
    assert flags != Gtk.EventControllerScrollFlags.NONE
    assert bool(flags & Gtk.EventControllerScrollFlags.VERTICAL)
    assert isinstance(canvas._pinch_gesture, Gtk.GestureZoom)


def test_canvas_on_scroll_zooms_around_pointer_and_handles_surface_units() -> None:
    _require_gtk_display()
    canvas = _make_canvas()
    canvas.mouse_x = 320.0
    canvas.mouse_y = 240.0
    ppi = getattr(canvas.config, "PIXELS_PER_INCH", 2.0)
    model_before = canvas.device_to_model(320.0, 240.0, ppi)

    wheel_ctrl = _make_scroll_controller(surface=False)
    assert canvas.on_scroll(wheel_ctrl, 0.0, -1.0) is True
    assert canvas.zoom == pytest.approx(SCROLL_ZOOM_BASE)
    model_after = canvas.device_to_model(320.0, 240.0, ppi)
    assert model_after == pytest.approx(model_before)

    assert canvas.on_scroll(wheel_ctrl, 0.0, 0.0) is False

    surface_ctrl = _make_scroll_controller(surface=True)
    canvas.zoom = 1.0
    assert canvas.on_scroll(surface_ctrl, 0.0, -SCROLL_SURFACE_PIXELS_PER_STEP) is True
    assert canvas.zoom == pytest.approx(SCROLL_ZOOM_BASE)

    assert canvas.on_scroll(surface_ctrl, 0.0, 300.0) is True
    assert 0.0 < canvas.zoom < SCROLL_ZOOM_BASE


def test_canvas_on_scroll_falls_back_when_pointer_unset() -> None:
    _require_gtk_display()
    canvas = _make_canvas()
    canvas.mouse_x = None
    canvas.mouse_y = None
    canvas.get_allocation = lambda: SimpleNamespace(width=800, height=600)

    wheel_ctrl = _make_scroll_controller(surface=False)
    assert canvas.on_scroll(wheel_ctrl, 0.0, -1.0) is True
    assert canvas.zoom == pytest.approx(SCROLL_ZOOM_BASE)


def test_canvas_pinch_tracks_cumulative_scale_without_exponential_blowup() -> None:
    _require_gtk_display()
    canvas = _make_canvas()
    ppi = getattr(canvas.config, "PIXELS_PER_INCH", 2.0)
    pinch_center = (410.0, 290.0)
    model_before = canvas.device_to_model(*pinch_center, ppi)
    pinch_ctrl = _make_pinch_controller(pinch_center)

    canvas.on_zoom_begin(pinch_ctrl)
    for scale in (1.1, 1.25, 1.5, 1.2):
        canvas.on_zoom_changed(pinch_ctrl, scale)
    canvas.on_zoom_end(pinch_ctrl)

    assert canvas.zoom == pytest.approx(1.2)
    assert canvas.device_to_model(*pinch_center, ppi) == pytest.approx(model_before)


def test_canvas_adjust_zoom_clamps_bounds_without_offset_drift() -> None:
    _require_gtk_display()
    canvas = _make_canvas()
    canvas.zoom = MAX_CANVAS_ZOOM
    canvas.offset_x = 123.0
    canvas.offset_y = 456.0
    canvas.adjust_zoom(1.5, 400.0, 300.0)
    assert canvas.zoom == pytest.approx(MAX_CANVAS_ZOOM)
    assert canvas.offset_x == pytest.approx(123.0)
    assert canvas.offset_y == pytest.approx(456.0)

    canvas.zoom = MIN_CANVAS_ZOOM
    canvas.adjust_zoom(0.5, 400.0, 300.0)
    assert canvas.zoom == pytest.approx(MIN_CANVAS_ZOOM)
    assert canvas.offset_x == pytest.approx(123.0)
    assert canvas.offset_y == pytest.approx(456.0)

    canvas.zoom = 1.0
    canvas.adjust_zoom(-2.0, 400.0, 300.0)
    canvas.adjust_zoom(math.nan, 400.0, 300.0)
    assert canvas.zoom == pytest.approx(1.0)


def test_viewport_3d_supports_pinch_and_surface_scroll() -> None:
    _require_gtk_display()
    canvas = _make_canvas()
    viewport = Viewport3DWidget(canvas)
    assert isinstance(viewport._pinch_gesture, Gtk.GestureZoom)
    flags = viewport._scroll_controller.get_flags()
    assert bool(flags & Gtk.EventControllerScrollFlags.VERTICAL)

    mock_session = MagicMock()
    viewport._session = mock_session

    surface_ctrl = _make_scroll_controller(surface=True)
    assert viewport._on_scroll(surface_ctrl, 0.0, -SCROLL_SURFACE_PIXELS_PER_STEP) is True
    mock_session.zoom_scroll.assert_called_once_with(pytest.approx(1.0))

    mock_session.reset_mock()
    pinch_ctrl = _make_pinch_controller((200.0, 150.0))
    viewport._on_pinch_begin(pinch_ctrl)
    viewport._on_pinch_scale_changed(pinch_ctrl, 1.2)
    viewport._on_pinch_scale_changed(pinch_ctrl, 1.44)
    viewport._on_pinch_scale_changed(pinch_ctrl, 1.2)
    viewport._on_pinch_end(pinch_ctrl)

    deltas = [call.args[0] for call in mock_session.zoom_scroll.call_args_list]
    assert len(deltas) == 3
    assert deltas[0] > 0.0
    assert deltas[1] == pytest.approx(deltas[0])
    assert deltas[2] == pytest.approx(-deltas[0])
