"""Headless foundation skid runner geometry and normalizers for EstiSketch.

All coordinates, dimensions, spacings, and lengths are in **inches** in
EstiSketch 2D Y-down model space. This module intentionally imports no GTK,
Cairo, or UI packages so it can be unit-tested headlessly.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Sequence

Point2D = tuple[float, float]

FOUNDATION_TYPES: tuple[tuple[str, str], ...] = (
    ("none", "None (Framed Floor)"),
    ("slab", "Concrete Slab"),
    ("skids", "Skids (Runners)"),
)

SKID_SIZES: tuple[tuple[str, tuple[float, float]], ...] = (
    ("4x4", (3.5, 3.5)),
    ("4x6", (3.5, 5.5)),
    ("6x6", (5.5, 5.5)),
)

_SKID_SIZE_MAP: dict[str, tuple[float, float]] = dict(SKID_SIZES)

SKID_DIRECTIONS: tuple[tuple[str, str], ...] = (
    ("auto", "Auto (Long Axis)"),
    ("x", "Horizontal (X)"),
    ("y", "Vertical (Y)"),
)


@dataclass(frozen=True)
class SkidRunner:
    """Single foundation skid timber runner clipped to a room footprint (inches)."""

    start: Point2D
    end: Point2D
    width_in: float
    depth_in: float
    length_in: float


def normalize_foundation_type(
    value: str | None, *, is_slab: bool = False
) -> str:
    """Normalize a room foundation type to ``"none"``, ``"slab"``, or ``"skids"``."""
    raw = (value or "").strip().lower()
    if raw in ("none", "slab", "skids"):
        return raw
    if is_slab:
        return "slab"
    return "none"


def normalize_skid_size(value: str | None) -> str:
    """Normalize a nominal skid timber size to ``"4x4"``, ``"4x6"``, or ``"6x6"``."""
    raw = (value or "").strip().lower().replace(" ", "")
    if raw in _SKID_SIZE_MAP:
        return raw
    return "4x6"


def skid_dimensions_in(size: str) -> tuple[float, float]:
    """Return actual ``(width_in, depth_in)`` in inches for a nominal skid timber size."""
    return _SKID_SIZE_MAP[normalize_skid_size(size)]


def normalize_skid_direction(value: str | None) -> str:
    """Normalize skid runner direction to ``"auto"``, ``"x"``, or ``"y"``."""
    raw = (value or "").strip().lower()
    if raw in ("auto", "x", "y"):
        return raw
    return "auto"


def _clip_scanline_to_polygon(
    coord: float,
    polygon: Sequence[Point2D],
    *,
    horizontal: bool,
) -> list[tuple[float, float]]:
    """Return sorted ``(lo, hi)`` intervals where an axis-aligned line lies inside ``polygon``."""
    n = len(polygon)
    if n < 3:
        return []
    hits: list[float] = []
    for i in range(n):
        p0 = polygon[i]
        p1 = polygon[(i + 1) % n]
        if horizontal:
            a_perp, b_perp = p0[1], p1[1]
            a_par, b_par = p0[0], p1[0]
        else:
            a_perp, b_perp = p0[0], p1[0]
            a_par, b_par = p0[1], p1[1]
        if (a_perp <= coord < b_perp) or (b_perp <= coord < a_perp):
            denom = b_perp - a_perp
            if abs(denom) > 1e-12:
                t = (coord - a_perp) / denom
                hits.append(a_par + t * (b_par - a_par))
    hits.sort()
    intervals: list[tuple[float, float]] = []
    for idx in range(0, len(hits) - 1, 2):
        lo = hits[idx]
        hi = hits[idx + 1]
        if hi - lo > 1e-3:
            intervals.append((lo, hi))
    return intervals


def compute_room_skid_runners(
    points: Sequence[Point2D],
    *,
    skid_size: str = "4x6",
    skid_spacing_in: float = 48.0,
    skid_direction: str = "auto",
    inset_in: float = 12.0,
) -> list[SkidRunner]:
    """Compute foundation skid runner segments clipped to a room polygon.

    Args:
        points: Room polygon vertices in inches (2D Y-down model space).
        skid_size: Nominal skid size (``"4x4"``, ``"4x6"``, or ``"6x6"``).
        skid_spacing_in: Maximum on-center spacing between adjacent skids in inches.
        skid_direction: Runner orientation (``"auto"``, ``"x"``, or ``"y"``).
        inset_in: Edge inset distance from outer perpendicular bounds in inches.

    Returns:
        List of :class:`SkidRunner` instances ordered from low to high perpendicular offset.
    """
    if len(points) < 3:
        return []

    xs = [float(p[0]) for p in points]
    ys = [float(p[1]) for p in points]
    min_x, max_x = min(xs), max(xs)
    min_y, max_y = min(ys), max(ys)
    span_x = max_x - min_x
    span_y = max_y - min_y
    if span_x <= 1.0 or span_y <= 1.0:
        return []

    direction = normalize_skid_direction(skid_direction)
    if direction == "auto":
        horizontal = span_x >= span_y
    else:
        horizontal = direction == "x"

    width_in, depth_in = skid_dimensions_in(skid_size)
    spacing = max(12.0, float(skid_spacing_in or 48.0))

    perp_min, perp_max = (min_y, max_y) if horizontal else (min_x, max_x)
    perp_span = perp_max - perp_min
    eff_inset = min(max(0.0, float(inset_in)), 0.2 * perp_span)
    first_c = perp_min + eff_inset
    last_c = perp_max - eff_inset
    usable = max(0.0, last_c - first_c)

    if usable <= 1e-3:
        coords = [0.5 * (perp_min + perp_max)]
    else:
        n_runners = max(2, math.ceil(usable / spacing - 1e-9) + 1)
        step = usable / float(n_runners - 1)
        coords = [first_c + i * step for i in range(n_runners)]

    clean_poly: list[Point2D] = [(float(p[0]), float(p[1])) for p in points]
    runners: list[SkidRunner] = []
    for c in coords:
        for lo, hi in _clip_scanline_to_polygon(c, clean_poly, horizontal=horizontal):
            length_in = hi - lo
            if length_in < 6.0:
                continue
            if horizontal:
                start: Point2D = (lo, c)
                end: Point2D = (hi, c)
            else:
                start = (c, lo)
                end = (c, hi)
            runners.append(
                SkidRunner(
                    start=start,
                    end=end,
                    width_in=width_in,
                    depth_in=depth_in,
                    length_in=length_in,
                )
            )
    return runners
