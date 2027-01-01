"""Headless equal-spacing smart guides and polar object snap tracking math.

All coordinates and dimensions in this module are in **inches** (2D Y-down model space).
This module intentionally avoids ``gi``, ``Gtk``, ``cairo``, and ``bpy`` imports so all
guide calculations can be unit-tested headlessly under standard ``pytest``.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
import math
from typing import Literal

from ..measurement_utils import format_length_compact

Point2D = tuple[float, float]
Bounds2D = tuple[float, float, float, float]

POLAR_ANGLE_PRESETS: tuple[float, ...] = (5.0, 10.0, 15.0, 22.5, 30.0, 45.0, 90.0)
MAX_TRACK_ANCHORS: int = 3


@dataclass(frozen=True)
class EqualSpacingGuide:
    """Visual bracket guide showing an equal-spacing match along one axis."""

    axis: Literal["x", "y"]
    gap_in: float
    segments: tuple[tuple[Point2D, Point2D], ...]
    label: str


@dataclass(frozen=True)
class SmartGuideSnapResult:
    """Result returned by :func:`compute_equal_spacing_snap`."""

    snapped_pos: Point2D
    snapped: bool
    guides: tuple[EqualSpacingGuide, ...]


@dataclass(frozen=True)
class PolarTrackGuide:
    """Visual ray guide emitted by :class:`PolarTracker` for rendering overlays."""

    anchor: Point2D
    target: Point2D
    ray_end: Point2D
    angle_deg: float
    distance_in: float
    kind: Literal["polar", "polar_intersect"] = "polar"
    secondary_anchor: Point2D | None = None
    secondary_ray_end: Point2D | None = None
    secondary_angle_deg: float | None = None


def rotated_aabb(
    cx: float,
    cy: float,
    width: float,
    depth: float,
    rotation_deg: float = 0.0,
) -> Bounds2D:
    """Return axis-aligned ``(x0, y0, x1, y1)`` bounds in inches for a rotated box.

    Args:
        cx: Box center X in inches.
        cy: Box center Y in inches.
        width: Local box width in inches.
        depth: Local box depth in inches.
        rotation_deg: Rotation angle in degrees.

    Returns:
        Axis-aligned bounding box ``(x0, y0, x1, y1)`` in inches.
    """
    w = max(0.0, float(width))
    d = max(0.0, float(depth))
    if w <= 0.0 and d <= 0.0:
        return (float(cx), float(cy), float(cx), float(cy))
    rad = math.radians(float(rotation_deg))
    c = abs(math.cos(rad))
    s = abs(math.sin(rad))
    half_w = 0.5 * (w * c + d * s)
    half_h = 0.5 * (w * s + d * c)
    return (cx - half_w, cy - half_h, cx + half_w, cy + half_h)


def _format_gap_label(gap_in: float) -> str:
    return f"= {format_length_compact(max(0.0, gap_in))}"


def _best_axis_equal_spacing(
    axis: Literal["x", "y"],
    center_main: float,
    center_cross: float,
    size_main: float,
    size_cross: float,
    peer_bounds: Sequence[Bounds2D],
    tolerance_in: float,
) -> tuple[float, EqualSpacingGuide] | None:
    """Find the closest equal-spacing snap candidate along ``axis``."""
    # Convert peer bounds to (m0, m1, c0, c1) in axis-aligned (main, cross) coordinates.
    relevant: list[tuple[float, float, float, float]] = []
    for x0, y0, x1, y1 in peer_bounds:
        if axis == "x":
            m0, m1, c0, c1 = float(x0), float(x1), float(y0), float(y1)
        else:
            m0, m1, c0, c1 = float(y0), float(y1), float(x0), float(x1)
        peer_c = 0.5 * (c0 + c1)
        peer_h = max(0.0, c1 - c0)
        band = max(size_cross, peer_h, 24.0) * 1.5
        if abs(peer_c - center_cross) <= band:
            relevant.append((m0, m1, c0, c1))

    if len(relevant) < 2:
        return None

    relevant.sort(key=lambda item: (item[0], item[1]))
    half_m = 0.5 * max(0.0, size_main)
    best: tuple[float, float, EqualSpacingGuide] | None = None

    def _consider(target_m: float, gap: float, segs: tuple[tuple[Point2D, Point2D], ...]) -> None:
        nonlocal best
        err = abs(center_main - target_m)
        if err > tolerance_in or gap < -1e-3:
            return
        clamped_gap = max(0.0, gap)
        if best is None or err < best[0] - 1e-6:
            guide = EqualSpacingGuide(
                axis=axis,
                gap_in=clamped_gap,
                segments=segs,
                label=_format_gap_label(clamped_gap),
            )
            best = (err, target_m, guide)

    def _pt(m: float, c: float) -> Point2D:
        return (m, c) if axis == "x" else (c, m)

    for idx in range(len(relevant) - 1):
        a0, a1, ac0, ac1 = relevant[idx]
        b0, b1, bc0, bc1 = relevant[idx + 1]
        bar_c = (center_cross + 0.5 * (ac0 + ac1) + 0.5 * (bc0 + bc1)) / 3.0
        span = b0 - a1

        # 1. Between A and B: A — [item] — B
        if span >= size_main - 1e-3:
            target_m = 0.5 * (a1 + b0)
            gap = 0.5 * (span - size_main)
            if gap > 0.5:
                segs = (
                    (_pt(a1, bar_c), _pt(target_m - half_m, bar_c)),
                    (_pt(target_m + half_m, bar_c), _pt(b0, bar_c)),
                )
                _consider(target_m, gap, segs)

        # 2. Repeat after B: A — B — [item]
        if span > 1.0:
            target_r = b1 + span + half_m
            segs_r = (
                (_pt(a1, bar_c), _pt(b0, bar_c)),
                (_pt(b1, bar_c), _pt(target_r - half_m, bar_c)),
            )
            _consider(target_r, span, segs_r)

            # 3. Repeat before A: [item] — A — B
            target_l = a0 - span - half_m
            segs_l = (
                (_pt(target_l + half_m, bar_c), _pt(a0, bar_c)),
                (_pt(a1, bar_c), _pt(b0, bar_c)),
            )
            _consider(target_l, span, segs_l)

    if best is None:
        return None
    return (best[1], best[2])


def compute_equal_spacing_snap(
    cx: float,
    cy: float,
    width: float,
    height: float,
    peer_bounds: Sequence[Bounds2D],
    tolerance_in: float = 4.0,
    *,
    allow_x: bool = True,
    allow_y: bool = True,
) -> SmartGuideSnapResult:
    """Suggest equal-spacing snap positions relative to nearby peer bounds.

    Checks between-pair centering (``A — [item] — B``) as well as repeating spacing
    before/after adjacent peers (``[item] — A — B`` and ``A — B — [item]``).

    Args:
        cx: Candidate object center X in inches.
        cy: Candidate object center Y in inches.
        width: Candidate axis-aligned width in inches.
        height: Candidate axis-aligned height in inches.
        peer_bounds: Axis-aligned ``(x0, y0, x1, y1)`` bounds of other objects in inches.
        tolerance_in: Maximum snap capture distance in inches.
        allow_x: Whether horizontal equal-spacing snapping is enabled.
        allow_y: Whether vertical equal-spacing snapping is enabled.

    Returns:
        :class:`SmartGuideSnapResult` with snapped position and active guide segments.
    """
    if len(peer_bounds) < 2 or tolerance_in <= 0.0 or (not allow_x and not allow_y):
        return SmartGuideSnapResult((cx, cy), False, ())

    sx = float(cx)
    sy = float(cy)
    guides: list[EqualSpacingGuide] = []

    if allow_x:
        hit_x = _best_axis_equal_spacing("x", sx, sy, width, height, peer_bounds, tolerance_in)
        if hit_x is not None:
            sx, guide_x = hit_x
            guides.append(guide_x)

    if allow_y:
        hit_y = _best_axis_equal_spacing("y", sy, sx, height, width, peer_bounds, tolerance_in)
        if hit_y is not None:
            sy, guide_y = hit_y
            guides.append(guide_y)

    return SmartGuideSnapResult((sx, sy), bool(guides), tuple(guides))


def _polar_angles(increment_deg: float) -> list[float]:
    try:
        inc = float(increment_deg)
    except (TypeError, ValueError):
        inc = 22.5
    if not math.isfinite(inc) or inc <= 0.0:
        inc = 22.5
    inc = max(1.0, min(90.0, inc))
    angles: list[float] = []
    idx = 0
    while True:
        ang = idx * inc
        if ang >= 360.0 - 1e-9:
            break
        angles.append(ang)
        idx += 1
    return angles


@dataclass(frozen=True)
class _RayMatch:
    anchor: Point2D
    is_acquired: bool
    angle_deg: float
    ux: float
    uy: float
    proj_pt: Point2D
    perp_dist: float
    along_dist: float


class PolarTracker:
    """Tracks polar angle rays and two-ray intersections from acquired snap anchors."""

    def __init__(self, max_anchors: int = MAX_TRACK_ANCHORS) -> None:
        self._max_anchors = max(1, int(max_anchors))
        self._anchors: list[Point2D] = []

    @property
    def anchors(self) -> tuple[Point2D, ...]:
        """Return currently acquired tracking anchor points (oldest to most recent)."""
        return tuple(self._anchors)

    def acquire_point(self, pt: Point2D, dedup_tol: float = 0.5) -> None:
        """Record ``pt`` as a tracking anchor, moving duplicates to most-recent."""
        px, py = float(pt[0]), float(pt[1])
        self._anchors = [
            a for a in self._anchors if math.hypot(a[0] - px, a[1] - py) > dedup_tol
        ]
        self._anchors.append((px, py))
        if len(self._anchors) > self._max_anchors:
            self._anchors = self._anchors[-self._max_anchors:]

    def clear(self) -> None:
        """Discard all acquired tracking anchor points."""
        self._anchors.clear()

    def track_point(
        self,
        x: float,
        y: float,
        base_pt: Point2D | None,
        increment_deg: float,
        tolerance_in: float,
        angle_tolerance_deg: float = 4.0,
        ray_extend_in: float = 120.0,
    ) -> tuple[Point2D, str, PolarTrackGuide | None]:
        """Evaluate polar tracking rays and intersections near ``(x, y)`` in inches.

        Args:
            x: Cursor X in inches.
            y: Cursor Y in inches.
            base_pt: Active segment start point in inches, or ``None`` when not chaining.
            increment_deg: Polar angle increment in degrees (clamped to ``[1.0, 90.0]``).
            tolerance_in: Perpendicular capture tolerance in inches.
            angle_tolerance_deg: Maximum angular deviation from a polar ray in degrees.
            ray_extend_in: Extra length beyond the cursor to draw visual ray guides.

        Returns:
            Tuple ``(snapped_point, snap_type, guide)`` where ``snap_type`` is
            ``"polar_intersect"``, ``"polar_track"``, or ``"none"``.
        """
        if tolerance_in <= 0.0:
            return (x, y), "none", None

        pool: list[tuple[Point2D, bool]] = []
        for anc in self._anchors:
            if base_pt is not None and math.hypot(anc[0] - base_pt[0], anc[1] - base_pt[1]) <= 1e-3:
                continue
            pool.append((anc, True))
        if base_pt is not None:
            pool.append(((float(base_pt[0]), float(base_pt[1])), False))

        if not pool:
            return (x, y), "none", None

        angles = _polar_angles(increment_deg)
        eff_inc = max(1.0, min(90.0, float(increment_deg) if increment_deg > 0 else 22.5))
        max_ang_diff = min(float(angle_tolerance_deg), eff_inc * 0.5)
        min_anchor_dist = max(1.0, tolerance_in * 0.5)

        matches: list[_RayMatch] = []
        for anchor, is_acquired in pool:
            dx = x - anchor[0]
            dy = y - anchor[1]
            dist = math.hypot(dx, dy)
            if dist <= min_anchor_dist:
                continue
            cur_deg = math.degrees(math.atan2(dy, dx)) % 360.0
            best_ray: _RayMatch | None = None
            for ang in angles:
                diff = min((cur_deg - ang) % 360.0, (ang - cur_deg) % 360.0)
                if diff > max_ang_diff:
                    continue
                rad = math.radians(ang)
                ux, uy = math.cos(rad), math.sin(rad)
                along = dx * ux + dy * uy
                if along <= min_anchor_dist * 0.5:
                    continue
                perp = abs(dx * (-uy) + dy * ux)
                if perp > tolerance_in:
                    continue
                if best_ray is None or perp < best_ray.perp_dist:
                    proj = (anchor[0] + along * ux, anchor[1] + along * uy)
                    best_ray = _RayMatch(
                        anchor=anchor,
                        is_acquired=is_acquired,
                        angle_deg=ang,
                        ux=ux,
                        uy=uy,
                        proj_pt=proj,
                        perp_dist=perp,
                        along_dist=along,
                    )
            if best_ray is not None:
                matches.append(best_ray)

        if not matches:
            return (x, y), "none", None

        # Check two-ray polar intersection across distinct anchors first.
        best_inter: tuple[float, Point2D, _RayMatch, _RayMatch, float, float] | None = None
        for i in range(len(matches)):
            m1 = matches[i]
            for j in range(i + 1, len(matches)):
                m2 = matches[j]
                cross = m1.ux * m2.uy - m1.uy * m2.ux
                if abs(cross) <= 0.1:
                    continue
                rx = m2.anchor[0] - m1.anchor[0]
                ry = m2.anchor[1] - m1.anchor[1]
                t1 = (rx * m2.uy - ry * m2.ux) / cross
                t2 = (rx * m1.uy - ry * m1.ux) / cross
                if t1 <= 1e-3 or t2 <= 1e-3:
                    continue
                px = m1.anchor[0] + t1 * m1.ux
                py = m1.anchor[1] + t1 * m1.uy
                err = math.hypot(px - x, py - y)
                if err <= tolerance_in * 1.5:
                    if best_inter is None or err < best_inter[0]:
                        best_inter = (err, (px, py), m1, m2, t1, t2)

        if best_inter is not None:
            _err, ipt, m1, m2, t1, t2 = best_inter
            r1_end = (
                m1.anchor[0] + (t1 + ray_extend_in) * m1.ux,
                m1.anchor[1] + (t1 + ray_extend_in) * m1.uy,
            )
            r2_end = (
                m2.anchor[0] + (t2 + ray_extend_in) * m2.ux,
                m2.anchor[1] + (t2 + ray_extend_in) * m2.uy,
            )
            guide = PolarTrackGuide(
                anchor=m1.anchor,
                target=ipt,
                ray_end=r1_end,
                angle_deg=m1.angle_deg,
                distance_in=t1,
                kind="polar_intersect",
                secondary_anchor=m2.anchor,
                secondary_ray_end=r2_end,
                secondary_angle_deg=m2.angle_deg,
            )
            return ipt, "polar_intersect", guide

        # Prefer acquired object-snap anchors when within tolerance; break ties by perp distance.
        matches.sort(key=lambda m: (0 if m.is_acquired else 1, m.perp_dist))
        chosen = matches[0]
        ray_end = (
            chosen.anchor[0] + (chosen.along_dist + ray_extend_in) * chosen.ux,
            chosen.anchor[1] + (chosen.along_dist + ray_extend_in) * chosen.uy,
        )
        guide = PolarTrackGuide(
            anchor=chosen.anchor,
            target=chosen.proj_pt,
            ray_end=ray_end,
            angle_deg=chosen.angle_deg,
            distance_in=chosen.along_dist,
            kind="polar",
        )
        return chosen.proj_pt, "polar_track", guide
