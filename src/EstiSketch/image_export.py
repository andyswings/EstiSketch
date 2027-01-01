"""2D Cairo floor plan and 3D viewport PNG / JPG image export helpers."""

from __future__ import annotations

from pathlib import Path
import sys
from typing import Protocol

import cairo
import gi
import numpy as np

gi.require_version("GdkPixbuf", "2.0")
from gi.repository import GdkPixbuf, GLib  # noqa: E402

from . import native_3d  # noqa: E402
from .Canvas.compass import draw_north_arrow  # noqa: E402
from .Canvas.export_bounds import _ExportCanvas, _print_state, content_bounds  # noqa: E402


class Snapshot3DSource(Protocol):
    """Protocol for 3D viewport widgets capable of offscreen RGBA8 rendering."""

    def render_snapshot_rgba(self, width: int = 1280, height: int = 720) -> bytes:
        """Render the current 3D scene and return raw RGBA8 bytes."""


def resolve_image_format(
    output_path: str | Path,
    image_format: str | None = None,
) -> str:
    """Normalize an image format specifier or filename extension to ``'png'`` or ``'jpg'``."""
    fmt = (image_format or "").strip().lower().lstrip(".")
    if not fmt:
        fmt = Path(output_path).suffix.lower().lstrip(".")
    if fmt == "jpeg":
        fmt = "jpg"
    if fmt not in ("png", "jpg"):
        raise ValueError(f"Unsupported image format '{fmt}'. Expected 'png' or 'jpg'.")
    return fmt


def rgba_bytes_to_rgb_white_bg(rgba: bytes, width: int, height: int) -> bytes:
    """Composite straight RGBA8 pixel bytes over an opaque white RGB background."""
    expected = int(width) * int(height) * 4
    if width <= 0 or height <= 0 or len(rgba) != expected:
        raise ValueError(
            f"Expected {expected} RGBA bytes for {width}x{height}, got {len(rgba)}."
        )
    arr = np.frombuffer(rgba, dtype=np.uint8).reshape((height, width, 4))
    alpha = arr[:, :, 3:4].astype(np.float32) / 255.0
    rgb = arr[:, :, :3].astype(np.float32) * alpha + 255.0 * (1.0 - alpha)
    return np.clip(np.rint(rgb), 0, 255).astype(np.uint8).tobytes()


def cairo_surface_to_rgba(surface: cairo.ImageSurface) -> bytes:
    """Convert a Cairo ``FORMAT_ARGB32`` surface into straight RGBA8 bytes."""
    width = surface.get_width()
    height = surface.get_height()
    stride = surface.get_stride()
    raw = np.frombuffer(surface.get_data(), dtype=np.uint8).reshape((height, stride))
    pixels = raw[:, : width * 4].reshape((height, width, 4))

    if sys.byteorder == "little":
        b = pixels[:, :, 0]
        g = pixels[:, :, 1]
        r = pixels[:, :, 2]
        a = pixels[:, :, 3]
    else:
        a = pixels[:, :, 0]
        r = pixels[:, :, 1]
        g = pixels[:, :, 2]
        b = pixels[:, :, 3]

    out = np.zeros((height, width, 4), dtype=np.uint8)
    out[:, :, 3] = a
    nz = a > 0
    if np.any(nz):
        alpha_f = a[nz].astype(np.float32) / 255.0
        out[:, :, 0][nz] = np.clip(
            np.rint(r[nz].astype(np.float32) / alpha_f), 0, 255
        ).astype(np.uint8)
        out[:, :, 1][nz] = np.clip(
            np.rint(g[nz].astype(np.float32) / alpha_f), 0, 255
        ).astype(np.uint8)
        out[:, :, 2][nz] = np.clip(
            np.rint(b[nz].astype(np.float32) / alpha_f), 0, 255
        ).astype(np.uint8)
    return out.tobytes()


def write_image_from_rgba(
    output_path: str | Path,
    width: int,
    height: int,
    rgba: bytes,
    *,
    image_format: str | None = None,
    jpeg_quality: int = 92,
) -> int:
    """Write straight RGBA8 image bytes as PNG or JPEG and return written file size."""
    expected = int(width) * int(height) * 4
    if width <= 0 or height <= 0 or len(rgba) != expected:
        raise ValueError(
            f"Expected {expected} RGBA bytes for {width}x{height}, got {len(rgba)}."
        )

    dest = Path(output_path)
    dest.parent.mkdir(parents=True, exist_ok=True)
    fmt = resolve_image_format(dest, image_format)

    if fmt == "png":
        if native_3d.is_native_3d_available():
            return int(native_3d.write_rgba_png(str(dest), width, height, rgba))
        pixbuf = GdkPixbuf.Pixbuf.new_from_bytes(
            GLib.Bytes.new(rgba),
            GdkPixbuf.Colorspace.RGB,
            True,
            8,
            width,
            height,
            width * 4,
        )
        pixbuf.savev(str(dest), "png", [], [])
        return dest.stat().st_size

    rgb = rgba_bytes_to_rgb_white_bg(rgba, width, height)
    q = max(1, min(100, int(jpeg_quality)))
    pixbuf = GdkPixbuf.Pixbuf.new_from_bytes(
        GLib.Bytes.new(rgb),
        GdkPixbuf.Colorspace.RGB,
        False,
        8,
        width,
        height,
        width * 3,
    )
    pixbuf.savev(str(dest), "jpeg", ["quality"], [str(q)])
    return dest.stat().st_size


def export_2d_plan_image(
    canvas: _ExportCanvas,
    output_path: str | Path,
    *,
    width: int = 2400,
    height: int = 1600,
    level_id: str | None = None,
    margin_px: int = 60,
    transparent_background: bool = False,
    include_compass: bool = True,
    jpeg_quality: int = 92,
) -> int:
    """Render the 2D floor plan for a level via Cairo and save as PNG or JPEG."""
    if width <= 0 or height <= 0:
        raise ValueError("Image width and height must be positive.")

    dest = Path(output_path)
    dest.parent.mkdir(parents=True, exist_ok=True)
    fmt = resolve_image_format(dest)

    target_level_id = (
        str(level_id)
        if level_id is not None
        else str(getattr(canvas, "active_level_id", "") or "")
    )
    bounds = content_bounds(canvas, target_level_id)
    if bounds is None:
        raise ValueError("The selected level has no visible drawing content to export.")

    x0, y0, x1, y1 = bounds
    content_w = max(1e-3, x1 - x0)
    content_h = max(1e-3, y1 - y0)

    pad = max(0, min(int(margin_px), min(width, height) // 4))
    avail_w = max(1.0, float(width - 2 * pad))
    avail_h = max(1.0, float(height - 2 * pad))
    scale = min(avail_w / content_w, avail_h / content_h)

    draw_w = content_w * scale
    draw_h = content_h * scale
    origin_x = (width - draw_w) * 0.5 - x0 * scale
    origin_y = (height - draw_h) * 0.5 - y0 * scale

    surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, int(width), int(height))
    cr = cairo.Context(surface)

    if not (transparent_background and fmt == "png"):
        cr.save()
        try:
            cr.set_source_rgb(1.0, 1.0, 1.0)
            cr.paint()
        finally:
            cr.restore()

    cr.save()
    try:
        cr.translate(origin_x, origin_y)
        cr.scale(scale, scale)
        with _print_state(canvas, target_level_id, (), scale) as ppi:
            canvas.draw_scene(cr, scale, ppi, printing=True)  # type: ignore[attr-defined]
    finally:
        cr.restore()

    if include_compass and width >= 180 and height >= 180:
        radius = max(18.0, min(32.0, min(width, height) * 0.028))
        cx = float(width) - max(24.0, float(pad) * 0.65) - radius
        cy = max(24.0, float(pad) * 0.65) + radius
        get_palette = getattr(canvas, "get_2d_palette", None)
        dark_compass = bool(
            callable(get_palette) and get_palette(printing=True).dark_canvas
        )
        draw_north_arrow(
            cr,
            cx,
            cy,
            radius,
            float(getattr(canvas, "north_angle", 0.0) or 0.0),
            dark_mode=dark_compass,
        )

    surface.flush()
    if fmt == "png":
        surface.write_to_png(str(dest))
        return dest.stat().st_size

    rgba = cairo_surface_to_rgba(surface)
    return write_image_from_rgba(
        dest,
        int(width),
        int(height),
        rgba,
        image_format="jpg",
        jpeg_quality=jpeg_quality,
    )


def export_3d_viewport_image(
    viewport_3d: Snapshot3DSource,
    output_path: str | Path,
    *,
    width: int = 1920,
    height: int = 1080,
    jpeg_quality: int = 92,
) -> int:
    """Render the 3D viewport offscreen and save as PNG or JPEG."""
    if width <= 0 or height <= 0:
        raise ValueError("Image width and height must be positive.")
    dest = Path(output_path)
    fmt = resolve_image_format(dest)
    rgba = viewport_3d.render_snapshot_rgba(int(width), int(height))
    return write_image_from_rgba(
        dest,
        int(width),
        int(height),
        rgba,
        image_format=fmt,
        jpeg_quality=jpeg_quality,
    )
