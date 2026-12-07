"""Regression test: 3D snapshot must not be blank after the live GLArea is realized."""

from __future__ import annotations

from pathlib import Path
import time
from types import SimpleNamespace

import gi
import pytest

gi.require_version("Gtk", "4.0")
from gi.repository import GLib, Gtk  # noqa: E402

from EstiSketch import config, native_3d  # noqa: E402
from EstiSketch.Canvas import canvas_area  # noqa: E402
from EstiSketch.View3D import Viewport3DWidget  # noqa: E402
from EstiSketch.project_io import open_project  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parent.parent
HOUSE_XML = (
    REPO_ROOT / "examples" / "demo_houses" / "house1_gable_2bed_1_5bath_1200sqft.xml"
)


def _pump(seconds: float) -> None:
    ctx = GLib.MainContext.default()
    end = time.time() + seconds
    while time.time() < end:
        while ctx.pending():
            ctx.iteration(False)
        time.sleep(0.02)


def _distinct_pixels(rgba: bytes) -> int:
    return len({rgba[i:i + 4] for i in range(0, len(rgba), 4)})


def test_first_snapshot_after_glarea_realize_is_not_blank() -> None:
    """Offscreen render must not delete the live GLArea's GPU objects (blank first PNG)."""
    if not Gtk.init_check():
        pytest.skip("GTK4 display not available")
    if not native_3d.is_native_3d_available():
        pytest.skip("native 3D engine unavailable")

    cfg = SimpleNamespace(**config.DEFAULT_SETTINGS)
    canvas = canvas_area.create_canvas_area(cfg)
    open_project(canvas, str(HOUSE_XML))

    widget = Viewport3DWidget(canvas)
    win = Gtk.Window()
    win.set_default_size(900, 700)
    win.set_child(widget)
    win.present()
    try:
        _pump(2.0)
        if widget._gl_error is not None:  # noqa: SLF001
            pytest.skip(f"GL unavailable: {widget._gl_error}")
        try:
            first = widget.render_snapshot_rgba(320, 240)
        except RuntimeError as exc:
            msg = str(exc)
            if any(
                tok in msg
                for tok in ("EGL", "libEGL", "surfaceless", "config", "context")
            ):
                pytest.skip(f"Headless EGL driver unavailable in environment: {msg}")
            raise
        assert _distinct_pixels(first) > 50
        _pump(0.5)
        second = widget.render_snapshot_rgba(320, 240)
        assert _distinct_pixels(second) > 50
    finally:
        win.destroy()
