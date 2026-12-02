"""Current-view screenshot capture helpers for EstiSketch bug reporting.

Captures the exact visible 2D canvas viewport (preserving pan, zoom, grid,
rulers, layer visibility, and selection), 3D viewport snapshots, or side-by-side
split view composites as PNG byte payloads.
"""

from __future__ import annotations

import io
from typing import Protocol

import cairo
import gi

gi.require_version("GdkPixbuf", "2.0")
from gi.repository import GdkPixbuf, GLib  # noqa: E402

from .image_export import Snapshot3DSource  # noqa: E402

_MIN_WIDTH = 320
_MAX_WIDTH = 1920
_MIN_HEIGHT = 240
_MAX_HEIGHT = 1200


class Canvas2DCaptureSource(Protocol):
    """Protocol for 2D canvases exposing ``on_draw(widget, cr, width, height)``."""

    def on_draw(
        self,
        widget: object,
        cr: cairo.Context,
        width: int,
        height: int,
    ) -> None:
        """Render the current 2D viewport into ``cr`` at ``width x height`` px."""


def clamp_capture_dimensions(width: int, height: int) -> tuple[int, int]:
    """Clamp screenshot dimensions in pixels to safe thumbnail/preview bounds."""
    w = max(_MIN_WIDTH, min(_MAX_WIDTH, int(width)))
    h = max(_MIN_HEIGHT, min(_MAX_HEIGHT, int(height)))
    return w, h


def resolve_canvas_dimensions(
    canvas: object,
    fallback: tuple[int, int] = (1280, 800),
) -> tuple[int, int]:
    """Return clamped pixel dimensions from ``canvas.get_width/get_height`` or fallback."""
    get_w = getattr(canvas, "get_width", None)
    get_h = getattr(canvas, "get_height", None)
    raw_w = int(get_w()) if callable(get_w) else 0
    raw_h = int(get_h()) if callable(get_h) else 0
    if raw_w <= 0 or raw_h <= 0:
        raw_w, raw_h = fallback
    return clamp_capture_dimensions(raw_w, raw_h)


def capture_2d_view_png(
    canvas: Canvas2DCaptureSource,
    width: int = 1280,
    height: int = 800,
) -> bytes:
    """Render the current 2D canvas viewport exactly as displayed and return PNG bytes."""
    w, h = clamp_capture_dimensions(width, height)
    surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, w, h)
    cr = cairo.Context(surface)
    cr.save()
    try:
        canvas.on_draw(None, cr, w, h)
    finally:
        cr.restore()
    buf = io.BytesIO()
    surface.write_to_png(buf)
    return buf.getvalue()


def rgba_to_png_bytes(rgba: bytes, width: int, height: int) -> bytes:
    """Encode tightly packed RGBA8 bytes into an in-memory PNG byte buffer."""
    expected = int(width) * int(height) * 4
    if width <= 0 or height <= 0 or len(rgba) != expected:
        raise ValueError(
            f"Expected {expected} RGBA bytes for {width}x{height}, got {len(rgba)}."
        )
    pixbuf = GdkPixbuf.Pixbuf.new_from_bytes(
        GLib.Bytes.new(rgba),
        GdkPixbuf.Colorspace.RGB,
        True,
        8,
        width,
        height,
        width * 4,
    )
    ok, png_bytes = pixbuf.save_to_bufferv("png", [], [])
    if not ok or not png_bytes:
        raise RuntimeError("Failed to encode 3D RGBA snapshot as PNG.")
    return bytes(png_bytes)


def capture_3d_view_png(
    viewport_3d: Snapshot3DSource,
    width: int = 1280,
    height: int = 800,
) -> bytes:
    """Capture the current 3D viewport scene and return PNG bytes."""
    w, h = clamp_capture_dimensions(width, height)
    rgba = viewport_3d.render_snapshot_rgba(w, h)
    return rgba_to_png_bytes(rgba, w, h)


def _composite_split_png(left_png: bytes, right_png: bytes, width: int, height: int) -> bytes:
    """Combine left (2D) and right (3D) PNGs side-by-side into one PNG image."""
    left_surface = cairo.ImageSurface.create_from_png(io.BytesIO(left_png))
    right_surface = cairo.ImageSurface.create_from_png(io.BytesIO(right_png))
    out_surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, width, height)
    cr = cairo.Context(out_surface)
    cr.save()
    try:
        cr.set_source_rgb(1.0, 1.0, 1.0)
        cr.paint()

        left_w = left_surface.get_width()
        cr.set_source_surface(left_surface, 0.0, 0.0)
        cr.paint()

        cr.set_source_surface(right_surface, float(left_w), 0.0)
        cr.paint()

        cr.set_source_rgb(0.65, 0.65, 0.65)
        cr.set_line_width(2.0)
        cr.move_to(float(left_w), 0.0)
        cr.line_to(float(left_w), float(height))
        cr.stroke()
    finally:
        cr.restore()

    buf = io.BytesIO()
    out_surface.write_to_png(buf)
    return buf.getvalue()


def capture_current_view_png(
    canvas: Canvas2DCaptureSource,
    *,
    view_mode: str = "2d",
    viewport_3d: Snapshot3DSource | None = None,
    width: int | None = None,
    height: int | None = None,
) -> tuple[bytes | None, str | None]:
    """Capture a screenshot of the active view mode (``'2d'``, ``'3d'``, or ``'split'``).

    Returns:
        ``(png_bytes, warning_message)``. When capture succeeds cleanly,
        ``warning_message`` is ``None``. If the 3D snapshot fails or is
        unavailable, a clear warning message is returned instead of raising.
    """
    if width is not None and height is not None:
        w, h = clamp_capture_dimensions(width, height)
    else:
        w, h = resolve_canvas_dimensions(canvas)

    mode = (view_mode or "2d").strip().lower()
    if mode == "3d":
        if viewport_3d is None:
            return None, "3D viewport is unavailable; capture skipped."
        try:
            return capture_3d_view_png(viewport_3d, w, h), None
        except Exception as exc:
            return None, f"3D screenshot capture failed: {exc}"

    if mode == "split":
        left_w = max(160, w // 2)
        right_w = max(160, w - left_w)
        try:
            left_png = capture_2d_view_png(canvas, w, h)
        except Exception as exc:
            return None, f"2D screenshot capture failed: {exc}"

        if viewport_3d is None:
            return left_png, "3D viewport unavailable; captured 2D view only."

        try:
            left_half_surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, left_w, h)
            cr = cairo.Context(left_half_surface)
            cr.save()
            try:
                canvas.on_draw(None, cr, left_w, h)
            finally:
                cr.restore()
            left_buf = io.BytesIO()
            left_half_surface.write_to_png(left_buf)
            rgba_3d = viewport_3d.render_snapshot_rgba(right_w, h)
            right_png = rgba_to_png_bytes(rgba_3d, right_w, h)
            return _composite_split_png(left_buf.getvalue(), right_png, left_w + right_w, h), None
        except Exception as exc:
            return left_png, f"3D split capture failed ({exc}); captured 2D view only."

    try:
        return capture_2d_view_png(canvas, w, h), None
    except Exception as exc:
        return None, f"2D screenshot capture failed: {exc}"
