"""Shared 2D stroke width resolution helper free of Printing/Pro dependencies."""

from __future__ import annotations


def resolve_stroke_width(
    canvas: object,
    category: str,
    screen_px: float,
    scale: float,
    factor: float = 1.0,
) -> float:
    """Return user-space stroke width (model inches) for interactive or print passes.

    During interactive drawing ``canvas._print_line_weights`` is ``None`` and this
    returns ``screen_px / scale`` unchanged. During ``printing=True`` it delegates to
    ``lw.width_pt(category, factor) / scale`` if a ``LineWeights``-compatible object
    exposing ``width_pt`` is attached.
    """
    denom = max(float(scale), 1e-6)
    lw = getattr(canvas, "_print_line_weights", None)
    width_pt = getattr(lw, "width_pt", None)
    if callable(width_pt):
        return float(width_pt(category, factor)) / denom
    return float(screen_px) / denom
