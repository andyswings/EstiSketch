"""Regression tests for Stage 5 Favorites/Palette and Inline Modeless Measurement Input."""

from __future__ import annotations

import math
import os
import sys
from types import SimpleNamespace

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from EstiSketch import config  # noqa: E402
from EstiSketch.components import Wall  # noqa: E402
from EstiSketch.geometry.inline_measurement import (  # noqa: E402
    InlineMeasurementState,
    compute_segment_endpoint,
    parse_inline_length_inches,
)
from EstiSketch.plugins.api import CommandSpec  # noqa: E402
from EstiSketch.ui.command_registry import (  # noqa: E402
    build_command_catalog,
    filter_commands,
)


def _make_canvas() -> object:
    gi = pytest.importorskip("gi")
    gi.require_version("Gtk", "4.0")
    from EstiSketch.Canvas import canvas_area

    cfg = SimpleNamespace(**config.DEFAULT_SETTINGS)
    return canvas_area.create_canvas_area(cfg)


def test_inline_measurement_state_and_parsers() -> None:
    st = InlineMeasurementState()
    # Single-letter shortcuts must stay ignored before any digit is typed.
    assert st.feed_key("r", "r") == "ignored"
    assert st.feed_key("f", "f") == "ignored"
    assert st.feed_key("escape", "") == "ignored"
    assert st.feed_key("return", "") == "ignored"

    assert st.feed_key("1", "1") == "updated"
    assert st.feed_key("2", "2") == "updated"
    assert st.feed_key("apostrophe", "'") == "updated"
    assert st.feed_key("space", " ") == "updated"
    assert st.feed_key("6", "6") == "updated"
    assert st.feed_key("quotedbl", '"') == "updated"
    assert st.buffer == '12\' 6"'
    assert st.active is True

    assert st.feed_key("backspace", "") == "updated"
    assert st.buffer == "12' 6"
    assert st.feed_key("return", "") == "commit"
    assert st.feed_key("escape", "") == "cleared"
    assert st.buffer == ""
    assert st.active is False

    assert parse_inline_length_inches('12\' 6"') == pytest.approx(150.0)
    assert parse_inline_length_inches("3.0m") == pytest.approx(118.1102, abs=0.05)
    assert parse_inline_length_inches("0") is None
    assert parse_inline_length_inches("-5") is None
    assert parse_inline_length_inches("bogus") is None

    end_pt = compute_segment_endpoint((10.0, 20.0), (10.0, 50.0), 100.0)
    assert end_pt == pytest.approx((10.0, 120.0))
    fallback = compute_segment_endpoint((0.0, 0.0), (0.0, 0.0), 48.0, fallback_angle_rad=0.0)
    assert fallback == pytest.approx((48.0, 0.0))


def test_inline_measurement_applies_across_all_five_tools() -> None:
    canvas = _make_canvas()

    # 1. Wall tool preserves snapped direction on current_wall.end.
    canvas.set_tool_mode("draw_walls")
    canvas.drawing_wall = True
    canvas.current_wall = Wall((0.0, 0.0), (0.0, 25.0), width=5.5, height=96.0)
    canvas.mouse_x = 120.0  # intentionally off-axis
    canvas.mouse_y = 0.0
    assert canvas.is_inline_measurement_active() is True
    assert canvas.apply_inline_measurement("10'") is True
    assert len(canvas.walls) == 1
    assert canvas.walls[0].end == pytest.approx((0.0, 120.0), abs=1e-3)

    # 2. Room tool appends vertex along preview vector.
    canvas.set_tool_mode("draw_rooms")
    canvas.current_room_points = [(0.0, 0.0)]
    canvas.current_room_preview = (40.0, 0.0)
    assert canvas.apply_inline_measurement("120") is True
    assert canvas.current_room_points[-1] == pytest.approx((120.0, 0.0))

    # 3. Polyline tool commits segment and advances start.
    canvas.set_tool_mode("add_polyline")
    canvas.drawing_polyline = True
    canvas.current_polyline_start = (10.0, 10.0)
    canvas.current_polyline_preview = (10.0, 30.0)
    assert canvas.apply_inline_measurement("60") is True
    assert len(canvas.polylines) == 1
    assert canvas.polylines[0].end == pytest.approx((10.0, 70.0))
    assert canvas.current_polyline_start == pytest.approx((10.0, 70.0))

    # 4. Beam tool commits exact span and clears drawing state.
    canvas.set_tool_mode("add_beam")
    canvas.drawing_beam = True
    canvas.beam_start = (0.0, 0.0)
    canvas.beam_preview_end = (50.0, 50.0)
    assert canvas.apply_inline_measurement("144") is True
    assert len(canvas.beams) == 1
    span_b = math.hypot(
        canvas.beams[0].end[0] - canvas.beams[0].start[0],
        canvas.beams[0].end[1] - canvas.beams[0].start[1],
    )
    assert span_b == pytest.approx(144.0)
    assert canvas.drawing_beam is False

    # 5. Railing tool commits exact segment and advances chain.
    canvas.set_tool_mode("add_railing")
    canvas.drawing_railing = True
    canvas.railing_start = (0.0, 0.0)
    canvas.railing_preview_end = (80.0, 0.0)
    assert canvas.apply_inline_measurement("96") is True
    assert len(canvas.railings) == 1
    assert canvas.railings[0].end == pytest.approx((96.0, 0.0))
    assert canvas.railing_start == pytest.approx((96.0, 0.0))

    # Invalid input sets error and returns False without mutating geometry.
    assert canvas.apply_inline_measurement("xyz") is False
    assert canvas.inline_measure.error == "Invalid length"


def test_inline_measurement_hud_and_context_action_bar() -> None:
    gi = pytest.importorskip("gi")
    gi.require_version("Gtk", "4.0")
    import cairo

    from EstiSketch.ui.context_action_bar import ContextActionBar

    canvas = _make_canvas()
    canvas.set_tool_mode("draw_walls")
    canvas.drawing_wall = True
    canvas.current_wall = Wall((20.0, 40.0), (140.0, 40.0), width=5.5, height=96.0)
    canvas.handle_inline_measurement_key("1", "1")
    canvas.handle_inline_measurement_key("0", "0")
    canvas.handle_inline_measurement_key("apostrophe", "'")
    assert canvas.inline_measure.buffer == "10'"

    surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, 480, 240)
    cr = cairo.Context(surf)
    canvas.draw_inline_measurement_hud(cr, 2.0, printing=False)
    assert any(b != 0 for b in bytes(surf.get_data()))

    print_surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, 480, 240)
    pcr = cairo.Context(print_surf)
    canvas.draw_inline_measurement_hud(pcr, 2.0, printing=True)
    assert all(b == 0 for b in bytes(print_surf.get_data()))

    bar = ContextActionBar(canvas)
    assert bar.get_visible() is True
    assert bar._inline_length_entry is not None
    assert bar._inline_length_entry.get_text() == "10'"

    bar._inline_length_entry.set_text("12'")
    bar._on_inline_length_submit()
    assert len(canvas.walls) == 1
    assert canvas.walls[0].end == pytest.approx((164.0, 40.0), abs=1e-3)


def test_favorites_registry_palette_and_fixture_browser(monkeypatch: pytest.MonkeyPatch) -> None:
    gi = pytest.importorskip("gi")
    gi.require_version("Gtk", "4.0")
    from EstiSketch.Dialogs import fixture_browser as fb_mod
    from EstiSketch.ui.command_palette import CommandPaletteDialog

    assert config.DEFAULT_SETTINGS["FAVORITE_COMMANDS"] == []

    # Avoid writing real user settings.json during test.
    saved: dict[str, list[str]] = {}
    monkeypatch.setattr(fb_mod, "_load_fixture_pref_list", lambda k: list(saved.get(k, [])))
    monkeypatch.setattr(
        fb_mod, "_save_fixture_pref_list", lambda k, items: saved.__setitem__(k, list(items))
    )

    cfg = SimpleNamespace(**config.DEFAULT_SETTINGS)
    cfg.FAVORITE_FIXTURES = ["base_cabinet"]
    app = SimpleNamespace(
        view_mode="2d",
        config=cfg,
        canvas=SimpleNamespace(tool_mode="pointer", selected_items=[], config=cfg),
        viewport_3d=None,
    )
    catalog = build_command_catalog(app)
    by_id = {c.command_id: c for c in catalog}
    assert "fixture.place.base_cabinet" in by_id

    # Empty query pins favorite_ids before Contextual/other commands.
    ctx_cmd = CommandSpec(
        command_id="ctx.sample",
        label="Context Sample",
        category="Contextual",
        callback=lambda: None,
    )
    ranked = filter_commands(
        [ctx_cmd] + catalog,
        "",
        favorite_ids=["fixture.place.base_cabinet"],
    )
    assert ranked[0].command.command_id == "fixture.place.base_cabinet"
    assert ranked[0].is_favorite is True

    # Palette renders pinned section and toggles star cleanly.
    favs = ["fixture.place.base_cabinet"]

    def _toggle_fav(cmd: CommandSpec) -> bool:
        if cmd.command_id in favs:
            favs.remove(cmd.command_id)
            return False
        favs.insert(0, cmd.command_id)
        return True

    dlg = CommandPaletteDialog(
        None,
        [ctx_cmd] + catalog,
        favorite_ids=favs,
        on_toggle_favorite=_toggle_fav,
    )
    assert dlg.get_visible_command_ids()[0] == "fixture.place.base_cabinet"
    assert dlg.toggle_selected_favorite() is False
    assert "fixture.place.base_cabinet" not in favs
    dlg.close_palette()

    # FixtureBrowser 1-click ★ Favorites button syncs with source_combo and canvas.config.
    browser = fb_mod.FixtureBrowserDialog(None, app.canvas)
    browser._toggle_favorite("base_cabinet")
    assert "base_cabinet" in browser._favorites
    assert "base_cabinet" in app.canvas.config.FAVORITE_FIXTURES
    browser.favorites_only_btn.set_active(True)
    assert browser.source_combo.get_active_id() == "favorites"
    filtered_syms = [s for s, _spec in browser._filtered_items()]
    assert filtered_syms == ["base_cabinet"]
    browser.close()
