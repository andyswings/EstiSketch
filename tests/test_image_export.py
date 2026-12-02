"""Headless unit tests for 2D and 3D PNG / JPG image export."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import gi

gi.require_version("GdkPixbuf", "2.0")
from gi.repository import GdkPixbuf  # noqa: E402
import numpy as np  # noqa: E402
import pytest  # noqa: E402

from EstiSketch import config, native_3d  # noqa: E402
from EstiSketch.Canvas.canvas_area import CanvasArea  # noqa: E402
from EstiSketch.components import Room, Wall  # noqa: E402
from EstiSketch.image_export import (  # noqa: E402
    export_2d_plan_image,
    export_3d_viewport_image,
    rgba_bytes_to_rgb_white_bg,
)


def _sample_canvas() -> CanvasArea:
    canvas = CanvasArea(SimpleNamespace(**config.DEFAULT_SETTINGS))
    w1 = Wall((0.0, 0.0), (144.0, 0.0), 5.5, 96.0, exterior_wall=True, layer_id=canvas.active_layer_id)
    w2 = Wall((144.0, 0.0), (144.0, 120.0), 5.5, 96.0, exterior_wall=True, layer_id=canvas.active_layer_id)
    w3 = Wall((144.0, 120.0), (0.0, 120.0), 5.5, 96.0, exterior_wall=True, layer_id=canvas.active_layer_id)
    w4 = Wall((0.0, 120.0), (0.0, 0.0), 5.5, 96.0, exterior_wall=True, layer_id=canvas.active_layer_id)
    canvas.wall_sets.append([w1, w2, w3, w4])

    rm = Room(
        [(0.0, 0.0), (144.0, 0.0), (144.0, 120.0), (0.0, 120.0)],
        layer_id=canvas.active_layer_id,
    )
    rm.name = "Studio"
    canvas.rooms.append(rm)
    return canvas


def test_rgba_bytes_to_rgb_white_bg_blending() -> None:
    # 3 pixels: opaque red, fully transparent, 50% black (alpha=128)
    rgba = bytes([
        255, 0, 0, 255,
        10, 20, 30, 0,
        0, 0, 0, 128,
    ])
    rgb = rgba_bytes_to_rgb_white_bg(rgba, 3, 1)
    assert len(rgb) == 9
    assert list(rgb[0:3]) == [255, 0, 0]
    assert list(rgb[3:6]) == [255, 255, 255]
    # 255 * (1 - 128/255) = 127
    assert 125 <= rgb[6] <= 129


def test_export_2d_plan_image_png_and_jpg(tmp_path: Path) -> None:
    canvas = _sample_canvas()

    png_path = tmp_path / "plan.png"
    n_png = export_2d_plan_image(canvas, png_path, width=640, height=480)
    assert n_png > 0 and png_path.is_file()
    assert png_path.read_bytes().startswith(b"\x89PNG\r\n\x1a\n")
    pb_png = GdkPixbuf.Pixbuf.new_from_file(str(png_path))
    assert (pb_png.get_width(), pb_png.get_height()) == (640, 480)
    arr_png = np.frombuffer(pb_png.get_pixels(), dtype=np.uint8)
    assert arr_png.min() < 200  # non-blank drawing ink present

    # Transparent PNG variant
    trans_path = tmp_path / "plan_transparent.png"
    export_2d_plan_image(
        canvas,
        trans_path,
        width=400,
        height=300,
        transparent_background=True,
        include_compass=False,
    )
    pb_trans = GdkPixbuf.Pixbuf.new_from_file(str(trans_path))
    assert pb_trans.get_has_alpha() is True

    # JPEG variant
    jpg_path = tmp_path / "plan.jpg"
    n_jpg = export_2d_plan_image(
        canvas, jpg_path, width=640, height=480, jpeg_quality=90
    )
    assert n_jpg > 0 and jpg_path.is_file()
    assert jpg_path.read_bytes().startswith(b"\xff\xd8\xff")
    pb_jpg = GdkPixbuf.Pixbuf.new_from_file(str(jpg_path))
    assert (pb_jpg.get_width(), pb_jpg.get_height()) == (640, 480)


def test_export_2d_plan_image_empty_canvas_raises(tmp_path: Path) -> None:
    empty_canvas = CanvasArea(SimpleNamespace(**config.DEFAULT_SETTINGS))
    with pytest.raises(ValueError, match="no visible drawing content"):
        export_2d_plan_image(empty_canvas, tmp_path / "empty.png", width=400, height=300)


class _Mock3DViewport:
    def render_snapshot_rgba(self, width: int = 1280, height: int = 720) -> bytes:
        arr = np.zeros((height, width, 4), dtype=np.uint8)
        arr[:, :, 0] = 40
        arr[:, :, 1] = 120
        arr[:, :, 2] = 200
        arr[:, :, 3] = 255
        return arr.tobytes()


def test_export_3d_viewport_image_png_and_jpg(tmp_path: Path) -> None:
    vp = _Mock3DViewport()
    png_out = tmp_path / "view3d.png"
    jpg_out = tmp_path / "view3d.jpg"

    n1 = export_3d_viewport_image(vp, png_out, width=320, height=240)
    n2 = export_3d_viewport_image(vp, jpg_out, width=320, height=240, jpeg_quality=85)
    assert n1 > 0 and png_out.read_bytes().startswith(b"\x89PNG\r\n\x1a\n")
    assert n2 > 0 and jpg_out.read_bytes().startswith(b"\xff\xd8\xff")

    pb = GdkPixbuf.Pixbuf.new_from_file(str(jpg_out))
    assert (pb.get_width(), pb.get_height()) == (320, 240)


def test_export_3d_viewport_image_live_egl_if_available(tmp_path: Path) -> None:
    if not native_3d.is_native_3d_available():
        pytest.skip("_native_3d not built")
    from EstiSketch.View3D import Viewport3DWidget

    vp = Viewport3DWidget(_sample_canvas())
    try:
        out_jpg = tmp_path / "live_3d.jpg"
        nbytes = export_3d_viewport_image(vp, out_jpg, width=320, height=240)
        assert nbytes > 0 and out_jpg.read_bytes().startswith(b"\xff\xd8\xff")
    except RuntimeError as exc:
        # Headless CI without EGL display may raise RuntimeError cleanly
        pytest.skip(f"EGL offscreen context unavailable: {exc}")
