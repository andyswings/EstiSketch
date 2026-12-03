from __future__ import annotations

import math
from typing import Collection, List, Optional
import uuid

MIN_CANVAS_ZOOM: float = 0.05
MAX_CANVAS_ZOOM: float = 20.0
SCROLL_ZOOM_BASE: float = 1.12
SCROLL_SURFACE_PIXELS_PER_STEP: float = 60.0
MAX_SCROLL_STEPS_PER_EVENT: float = 5.0


def normalize_scroll_delta(dy: float, *, is_surface_unit: bool = False) -> float:
    """Normalize a scroll event's vertical delta into wheel-step units.

    Touchpad two-finger scroll events under GTK4 often report ``Gdk.ScrollUnit.SURFACE``
    deltas in logical surface pixels rather than discrete wheel ticks (~1.0 per notch).
    Converting pixel deltas to step units and clamping prevents extreme or inverted
    zoom jumps on high-resolution touchpads.

    Args:
        dy: Raw vertical scroll delta (wheel notches when ``is_surface_unit`` is False,
            surface pixels when True; positive scrolls down / zooms out).
        is_surface_unit: True when ``dy`` is measured in ``Gdk.ScrollUnit.SURFACE`` pixels.

    Returns:
        Normalized scroll delta in clamped wheel-step units (dimensionless).
    """
    if not math.isfinite(dy) or dy == 0.0:
        return 0.0
    steps = dy / SCROLL_SURFACE_PIXELS_PER_STEP if is_surface_unit else dy
    return float(max(-MAX_SCROLL_STEPS_PER_EVENT, min(MAX_SCROLL_STEPS_PER_EVENT, steps)))


def scroll_delta_to_zoom_factor(dy: float, *, is_surface_unit: bool = False) -> float:
    """Convert a vertical scroll delta into a multiplicative 2D canvas zoom factor.

    Uses an exponential curve ``SCROLL_ZOOM_BASE ** (-steps)`` so zooming in and out
    are exact multiplicative inverses and the factor always remains strictly positive.

    Args:
        dy: Raw vertical scroll delta (wheel steps or surface pixels).
        is_surface_unit: True when ``dy`` is measured in ``Gdk.ScrollUnit.SURFACE`` pixels.

    Returns:
        Multiplicative dimensionless zoom factor (> 1.0 zooms in, < 1.0 zooms out).
    """
    steps = normalize_scroll_delta(dy, is_surface_unit=is_surface_unit)
    if steps == 0.0:
        return 1.0
    return float(SCROLL_ZOOM_BASE ** (-steps))


def pinch_scale_to_3d_delta(factor: float, *, orbit_zoom_rate: float = 0.12) -> float:
    """Convert an incremental pinch scale factor to a 3D camera zoom_scroll delta.

    Matches the Rust orbit camera zoom curve ``factor = 1.0 - delta * orbit_zoom_rate``
    logarithmically so equal pinch scale ratios produce equal proportional distance
    changes in orbit view.

    Args:
        factor: Incremental dimensionless scale ratio (> 1.0 zooms in, < 1.0 zooms out).
        orbit_zoom_rate: Positive zoom sensitivity divisor matching 3D orbit camera rate.

    Returns:
        Clamped zoom delta in scroll-step units (positive zooms in, negative zooms out).
    """
    if not math.isfinite(factor) or factor <= 0.0 or orbit_zoom_rate <= 0.0:
        return 0.0
    delta = math.log(factor) / orbit_zoom_rate
    return float(max(-4.0, min(4.0, delta)))


def generate_identifier(
        component_type: str,
        existing_ids: Optional[Collection[str]] = None) -> str:
    """Generate a unique identifier for a component in Sweet Home 3D format.

    The identifier format matches Sweet Home 3D (HomeObject.createId):
        {component_type}-{8 hex}-{4 hex}-{4 hex}-{4 hex}-{12 hex}

    Example:
        wall-0f3253ce-86f9-4286-97df-beaae4a53ece

    Parameters:
        component_type (str): The type of component (e.g., "wall", "door").
        existing_ids (Optional[Collection[str]]): Existing identifiers to
            ensure uniqueness.
    """
    prefix = component_type.lower()
    existing = existing_ids if existing_ids is not None else ()
    while True:
        identifier = f"{prefix}-{uuid.uuid4()}"
        if identifier not in existing:
            return identifier


class UtilsMixin:
    def generate_identifier(
            self,
            component_type: str,
            existing_ids: Optional[List[str]] = None) -> str:
        """Generate a unique identifier for a component."""
        return generate_identifier(component_type, existing_ids)
