"""Unit tests for core EstiSketch CLI demo hooks and Cairo compass path hygiene."""

from __future__ import annotations

import cairo
import pytest

from EstiSketch.Canvas.compass import draw_north_arrow
from EstiSketch.main import DEFAULT_DEMO_REPLAY_PATH, parse_cli_args


def test_parse_cli_args_variants() -> None:
    """Verify CLI parsing for bare, space-separated, and ``=`` flag forms."""
    bare = parse_cli_args(["--demo-replay"])
    assert bare.demo_replay_path == DEFAULT_DEMO_REPLAY_PATH
    assert bare.demo_speed == pytest.approx(1.0)
    assert bare.demo_exit_on_finish is False

    custom = parse_cli_args(
        ["--demo-replay", "qa_test_plans/15_t_shaped_farmhouse_porch.esk", "--demo-speed", "2.5"]
    )
    assert custom.demo_replay_path == "qa_test_plans/15_t_shaped_farmhouse_porch.esk"
    assert custom.demo_speed == pytest.approx(2.5)

    eq_form = parse_cli_args(
        ["--demo-replay=custom.esk", "--demo-speed=0.5", "--demo-exit-on-finish"]
    )
    assert eq_form.demo_replay_path == "custom.esk"
    assert eq_form.demo_speed == pytest.approx(0.5)
    assert eq_form.demo_exit_on_finish is True

    bare_before_flag = parse_cli_args(["--demo-replay", "--demo-exit-on-finish"])
    assert bare_before_flag.demo_replay_path == DEFAULT_DEMO_REPLAY_PATH
    assert bare_before_flag.demo_exit_on_finish is True

    plain = parse_cli_args(["--version"])
    assert plain.show_version is True
    assert plain.demo_replay_path is None


def test_draw_north_arrow_clears_cairo_current_point() -> None:
    """Compass rose rendering must not leave a trailing current point for overlays."""
    surface = cairo.ImageSurface(cairo.Format.ARGB32, 400, 300)
    cr = cairo.Context(surface)
    draw_north_arrow(cr, 352.0, 64.0, 28.0, 0.0, show_degree_label=True)
    assert cr.has_current_point() is False
