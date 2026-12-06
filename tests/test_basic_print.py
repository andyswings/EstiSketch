"""Tests for Free basic fit-to-page print/PDF export and shared print/bounds helpers."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import gi
import pytest

gi.require_version("Gtk", "4.0")
from gi.repository import Gtk  # noqa: E402

from EstiSketch import config  # noqa: E402
from EstiSketch.Canvas.canvas_area import CanvasArea  # noqa: E402
from EstiSketch.Canvas.export_bounds import _print_state, content_bounds  # noqa: E402
from EstiSketch.Canvas.stroke_utils import resolve_stroke_width  # noqa: E402
from EstiSketch.basic_print import export_basic_pdf, show_basic_print_dialog  # noqa: E402
from EstiSketch.components import Layer, Level, Room, Wall  # noqa: E402


def _make_canvas() -> CanvasArea:
    return CanvasArea(SimpleNamespace(**config.DEFAULT_SETTINGS))


def test_resolve_stroke_width_screen_and_print_modes() -> None:
    """resolve_stroke_width uses screen_px interactively and duck-types _print_line_weights."""
    canvas = _make_canvas()
    assert abs(resolve_stroke_width(canvas, "wall", 2.0, 4.0) - 0.5) < 1e-9
    # Very small scale is clamped cleanly to avoid division by zero.
    assert abs(resolve_stroke_width(canvas, "wall", 1.5, 0.0) - 1.5e6) < 1e-3

    calls: list[tuple[str, float]] = []

    class _FakeWeights:
        def width_pt(self, category: str, factor: float = 1.0) -> float:
            calls.append((category, factor))
            return 3.0 * factor

    canvas._print_line_weights = _FakeWeights()  # type: ignore[attr-defined]
    w = resolve_stroke_width(canvas, "wall_outline", 2.0, 2.0, factor=0.5)
    assert calls == [("wall_outline", 0.5)]
    assert abs(w - 0.75) < 1e-9


def test_export_bounds_empty_and_populated_and_print_state_restores() -> None:
    """content_bounds measures level geometry and _print_state restores canvas attributes."""
    canvas = _make_canvas()
    lvl1 = canvas.levels[0]
    assert content_bounds(canvas, lvl1.id) is None

    lvl2 = Level(id="lvl-2", name="Level 2", elevation=108.0, height=96.0)
    lyr2 = Layer(id="lyr-2", name="Level 2 Main", visible=True, level_id=lvl2.id)
    canvas.levels.append(lvl2)
    canvas.layers.append(lyr2)

    canvas.wall_sets = [
        [Wall((12.0, 24.0), (132.0, 24.0), 5.5, 96.0, layer_id=canvas.active_layer_id)]
    ]
    canvas.rooms = [
        Room(
            [(0.0, 0.0), (120.0, 0.0), (120.0, 96.0), (0.0, 96.0)],
            layer_id=lyr2.id,
        )
    ]

    orig_level = canvas.active_level_id
    orig_show_all = canvas.show_all_levels
    orig_zoom = canvas.zoom

    b1 = content_bounds(canvas, lvl1.id)
    assert b1 is not None
    assert b1[0] <= 12.5 and b1[2] >= 131.5

    b2 = content_bounds(canvas, lvl2.id)
    assert b2 is not None
    assert abs(b2[0] - 0.0) < 1.5 and abs(b2[2] - 120.0) < 1.5

    with _print_state(canvas, lvl2.id, [lyr2.id], 12.0, line_weights="lw") as ppi:
        assert ppi == float(canvas.config.PIXELS_PER_INCH)
        assert canvas.active_level_id == lvl2.id
        assert canvas.show_all_levels is False
        assert lyr2.visible is False
        assert abs(canvas.zoom - (12.0 / ppi)) < 1e-9
        assert getattr(canvas, "_print_line_weights", None) == "lw"

    assert canvas.active_level_id == orig_level
    assert canvas.show_all_levels == orig_show_all
    assert canvas.zoom == orig_zoom
    assert lyr2.visible is True
    assert getattr(canvas, "_print_line_weights", None) is None


def test_export_basic_pdf_single_and_multi_level(tmp_path: Path) -> None:
    """export_basic_pdf generates multi-page PDF without reportlab and guards empty levels."""
    canvas = _make_canvas()
    lvl1 = canvas.levels[0]
    lvl2 = Level(id="lvl-2", name="Upper", elevation=108.0, height=96.0)
    lyr2 = Layer(id="lyr-2", name="Upper Layer", visible=True, level_id=lvl2.id)
    canvas.levels.append(lvl2)
    canvas.layers.append(lyr2)
    canvas.wall_sets = [
        [
            Wall((0.0, 0.0), (120.0, 0.0), 5.5, 96.0, layer_id=canvas.active_layer_id),
            Wall((120.0, 0.0), (120.0, 96.0), 5.5, 96.0, layer_id=lyr2.id),
        ]
    ]

    pdf_landscape = tmp_path / "out_landscape.pdf"
    pages = export_basic_pdf(canvas, pdf_landscape, landscape=True, margin_in=0.5)
    assert pages == 2
    data_land = pdf_landscape.read_bytes()
    assert data_land.startswith(b"%PDF-")
    assert len(data_land) > 500

    pdf_portrait = tmp_path / "out_portrait.pdf"
    assert export_basic_pdf(canvas, pdf_portrait, landscape=False) == 2
    assert pdf_portrait.read_bytes().startswith(b"%PDF-")

    canvas.levels = []
    with pytest.raises(ValueError, match="no levels"):
        export_basic_pdf(canvas, tmp_path / "empty.pdf")
    assert lvl1.id  # keeps explicit reference


def test_show_basic_print_dialog_headless() -> None:
    """Basic Print dialog constructs and closes cleanly under GTK4."""
    if not Gtk.init_check():
        pytest.skip("No display available for GTK widget instantiation")

    canvas = _make_canvas()
    win = show_basic_print_dialog(None, canvas, default_name="sample_house")
    assert isinstance(win, Gtk.Window)
    assert win.get_title() == "Print / Export PDF"
    win.close()
