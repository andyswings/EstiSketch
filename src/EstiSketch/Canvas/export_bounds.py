"""Shared offscreen canvas print-state and content-extents helpers."""

from __future__ import annotations

from contextlib import contextmanager
from typing import Iterable, Iterator, Protocol

import cairo

Bounds = tuple[float, float, float, float]  # x0, y0, x1, y1 (model inches)
_BOUNDS_PTS_PER_IN: float = 20.0


class _ExportCanvas(Protocol):
    """Minimal canvas interface required for level-isolated offscreen rendering."""

    layers: list[object]
    active_level_id: str
    show_all_levels: bool
    zoom: float
    config: object

    def draw_scene(
        self,
        cr: cairo.Context,
        zoom_transform: float,
        pixels_per_inch: float,
        printing: bool = False,
    ) -> None:
        ...


@contextmanager
def _print_state(
    canvas: _ExportCanvas,
    level_id: str,
    hidden_layer_ids: Iterable[str],
    pts_per_in: float,
    line_weights: object | None = None,
) -> Iterator[float]:
    """Temporarily show only ``level_id`` (minus hidden layers) at print scale."""
    layers = list(getattr(canvas, "layers", []))
    saved_layers = [(layer, getattr(layer, "visible", True)) for layer in layers]
    saved = (canvas.active_level_id, canvas.show_all_levels, canvas.zoom)
    saved_lw = getattr(canvas, "_print_line_weights", None)
    ppi = float(getattr(canvas.config, "PIXELS_PER_INCH", 2.0))
    try:
        canvas.active_level_id = level_id
        canvas.show_all_levels = False
        hidden = set(hidden_layer_ids)
        for layer in layers:
            if getattr(layer, "id", None) in hidden:
                setattr(layer, "visible", False)
        # draw_scene sizes strokes as 1/zoom, so zoom must match the export
        # scale: zoom * PIXELS_PER_INCH == points per model inch.
        canvas.zoom = pts_per_in / ppi
        setattr(canvas, "_print_line_weights", line_weights)
        yield ppi
    finally:
        canvas.active_level_id, canvas.show_all_levels, canvas.zoom = saved
        setattr(canvas, "_print_line_weights", saved_lw)
        for layer, vis in saved_layers:
            setattr(layer, "visible", vis)


def content_bounds(
    canvas: _ExportCanvas,
    level_id: str,
    hidden_layer_ids: Iterable[str] = (),
    line_weights: object | None = None,
) -> Bounds | None:
    """Measure the bounding box of everything drawn for ``level_id`` in model inches."""
    surf = cairo.RecordingSurface(cairo.CONTENT_COLOR_ALPHA, None)  # type: ignore[arg-type]
    cr = cairo.Context(surf)
    with _print_state(
        canvas,
        level_id,
        hidden_layer_ids,
        _BOUNDS_PTS_PER_IN,
        line_weights=line_weights,
    ) as ppi:
        cr.scale(_BOUNDS_PTS_PER_IN, _BOUNDS_PTS_PER_IN)
        canvas.draw_scene(cr, _BOUNDS_PTS_PER_IN, ppi, printing=True)
    x, y, w, h = surf.ink_extents()
    if w <= 0 or h <= 0:
        return None
    k = _BOUNDS_PTS_PER_IN
    return (x / k, y / k, (x + w) / k, (y + h) / k)
