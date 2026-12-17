"""Headless wall topology analysis, collinear cleanup, and near-miss auto-heal helpers.

All coordinates, dimensions, and tolerances are in model **inches**. Kept strictly free
of GTK/Cairo/bpy imports so topology analysis and cleanup can be unit-tested headlessly.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import math
from typing import Any, Literal

from ..measurement_utils import format_length_compact

Point = tuple[float, float]
Opening = tuple[Any, Any, float]

WallCleanupKind = Literal[
    "degenerate",
    "overlap",
    "collinear_split",
    "endpoint_gap",
    "t_junction_gap",
]


@dataclass(frozen=True)
class WallCleanupIssue:
    """Single detected wall topology defect reported before or during cleanup."""

    kind: WallCleanupKind
    level_id: str
    location: Point
    wall_ids: tuple[str, ...]
    measure_in: float
    description: str


@dataclass(frozen=True)
class WallCleanupOptions:
    """Configurable tolerances (inches) and pass toggles for wall cleanup & auto-heal."""

    remove_degenerate: bool = True
    min_wall_length_in: float = 0.5
    merge_overlaps: bool = True
    merge_contiguous: bool = True
    collinear_offset_tol_in: float = 0.5
    angle_sin_tol: float = 0.015
    heal_endpoint_gaps: bool = True
    gap_tolerance_in: float = 2.0
    heal_t_junctions: bool = True
    t_junction_tolerance_in: float = 2.0


@dataclass
class WallCleanupReport:
    """Summary counts and human-readable log entries produced by ``cleanup_and_heal_walls``."""

    degenerate_removed: int = 0
    overlaps_merged: int = 0
    contiguous_merged: int = 0
    endpoint_gaps_healed: int = 0
    t_junctions_healed: int = 0
    openings_rehomed: int = 0
    skipped_locked: int = 0
    details: list[str] = field(default_factory=list)

    @property
    def total_fixes(self) -> int:
        """Total count of walls removed, merged, or endpoint-healed."""
        return sum(
            (
                self.degenerate_removed,
                self.overlaps_merged,
                self.contiguous_merged,
                self.endpoint_gaps_healed,
                self.t_junctions_healed,
            )
        )


def _dist(a: Point, b: Point) -> float:
    return math.hypot(a[0] - b[0], a[1] - b[1])


def _wall_vec(wall: Any) -> tuple[float, float, float]:
    dx = float(wall.end[0]) - float(wall.start[0])
    dy = float(wall.end[1]) - float(wall.start[1])
    return dx, dy, math.hypot(dx, dy)


def _wall_unit(wall: Any) -> Point | None:
    dx, dy, length = _wall_vec(wall)
    if length <= 1e-6:
        return None
    return (dx / length, dy / length)


def _wall_id(wall: Any) -> str:
    return str(getattr(wall, "identifier", "") or f"wall-{id(wall)}")


def _layer_maps(canvas: object) -> tuple[dict[str, str], dict[str, bool]]:
    level_by_layer: dict[str, str] = {}
    locked_by_layer: dict[str, bool] = {}
    for layer in getattr(canvas, "layers", []) or []:
        lid = str(getattr(layer, "id", "") or "")
        if lid:
            level_by_layer[lid] = str(getattr(layer, "level_id", "") or "")
            locked_by_layer[lid] = bool(getattr(layer, "locked", False))
    return level_by_layer, locked_by_layer


def _wall_level_id(wall: Any, level_by_layer: dict[str, str]) -> str:
    lid = str(getattr(wall, "layer_id", "") or "")
    return level_by_layer.get(lid, "")


def _is_wall_locked(
    canvas: object, wall: Any, locked_by_layer: dict[str, bool]
) -> bool:
    if bool(getattr(wall, "locked", False)):
        return True
    checker = getattr(canvas, "is_object_on_locked_layer", None)
    if callable(checker):
        try:
            if checker(wall):
                return True
        except TypeError:
            pass
    lid = str(getattr(wall, "layer_id", "") or "")
    return locked_by_layer.get(lid, False)


def _wall_has_openings(wall: Any, doors: list[Opening], windows: list[Opening]) -> bool:
    return any(item[0] is wall for item in doors) or any(item[0] is wall for item in windows)


def _iter_straight_walls(
    canvas: object, level_by_layer: dict[str, str]
) -> list[tuple[Any, str]]:
    out: list[tuple[Any, str]] = []
    for wall_set in getattr(canvas, "wall_sets", []) or []:
        for wall in wall_set:
            if getattr(wall, "is_curved", False):
                continue
            out.append((wall, _wall_level_id(wall, level_by_layer)))
    return out


def _snapshot_wall_openings(
    walls: tuple[Any, ...],
    doors: list[Opening],
    windows: list[Opening],
) -> list[tuple[str, Any, Any, float, float]]:
    """Record world ``(x, y)`` positions (inches) of openings hosted on ``walls``."""
    target_ids = {id(w) for w in walls}
    snapshots: list[tuple[str, Any, Any, float, float]] = []
    for tag, coll in (("door", doors), ("window", windows)):
        for w, op_obj, ratio in coll:
            if id(w) not in target_ids:
                continue
            sx, sy = float(w.start[0]), float(w.start[1])
            ex, ey = float(w.end[0]), float(w.end[1])
            ox = sx + float(ratio) * (ex - sx)
            oy = sy + float(ratio) * (ey - sy)
            snapshots.append((tag, w, op_obj, ox, oy))
    return snapshots


def _reproject_wall_openings(
    target_wall: Any,
    source_walls: tuple[Any, ...],
    snapshots: list[tuple[str, Any, Any, float, float]],
    doors: list[Opening],
    windows: list[Opening],
) -> int:
    """Re-project saved opening world centers onto ``target_wall`` and return rehomed count."""
    if not snapshots:
        return 0
    sx, sy = float(target_wall.start[0]), float(target_wall.start[1])
    ex, ey = float(target_wall.end[0]), float(target_wall.end[1])
    dx, dy = ex - sx, ey - sy
    len_sq = dx * dx + dy * dy
    if len_sq <= 1e-9:
        return 0

    src_ids = {id(w) for w in source_walls}
    new_ratio_by_key: dict[tuple[str, int], float] = {}
    for tag, _w, op_obj, ox, oy in snapshots:
        ratio = ((ox - sx) * dx + (oy - sy) * dy) / len_sq
        ratio = max(0.01, min(0.99, ratio))
        new_ratio_by_key[(tag, id(op_obj))] = ratio

    rehomed = 0
    for tag, coll in (("door", doors), ("window", windows)):
        seen_ops: set[int] = set()
        updated: list[Opening] = []
        for w, op_obj, old_ratio in coll:
            if id(w) in src_ids:
                key = (tag, id(op_obj))
                if id(op_obj) in seen_ops:
                    continue
                seen_ops.add(id(op_obj))
                nr = new_ratio_by_key.get(key, old_ratio)
                updated.append((target_wall, op_obj, nr))
                rehomed += 1
            else:
                if w is target_wall:
                    seen_ops.add(id(op_obj))
                updated.append((w, op_obj, old_ratio))
        coll[:] = updated
    return rehomed


def _wall_endpoint(wall: Any, is_end: bool) -> Point:
    pt = wall.end if is_end else wall.start
    return (float(pt[0]), float(pt[1]))


def _set_wall_endpoint(wall: Any, is_end: bool, pt: Point) -> None:
    if is_end:
        wall.end = (float(pt[0]), float(pt[1]))
    else:
        wall.start = (float(pt[0]), float(pt[1]))


def _intersect_infinite_lines(
    p1: Point, d1: Point, p2: Point, d2: Point
) -> Point | None:
    denom = d1[0] * d2[1] - d1[1] * d2[0]
    if abs(denom) < 1e-6:
        return None
    vx, vy = p2[0] - p1[0], p2[1] - p1[1]
    t = (vx * d2[1] - vy * d2[0]) / denom
    return (p1[0] + t * d1[0], p1[1] + t * d1[1])


def _is_collinear_pair(
    a: Any, b: Any, offset_tol_in: float, angle_sin_tol: float
) -> tuple[bool, float, float, float, float, bool]:
    """Return ``(collinear, b_min_t, b_max_t, a_len, gap, same_dir)`` along ``a``."""
    ua = _wall_unit(a)
    ub = _wall_unit(b)
    if ua is None or ub is None:
        return (False, 0.0, 0.0, 0.0, 0.0, True)
    cross = ua[0] * ub[1] - ua[1] * ub[0]
    if abs(cross) > angle_sin_tol:
        return (False, 0.0, 0.0, 0.0, 0.0, True)

    ax0, ay0 = float(a.start[0]), float(a.start[1])
    _, _, a_len = _wall_vec(a)
    nx, ny = -ua[1], ua[0]

    bx0, by0 = float(b.start[0]), float(b.start[1])
    bx1, by1 = float(b.end[0]), float(b.end[1])
    off0 = abs((bx0 - ax0) * nx + (by0 - ay0) * ny)
    off1 = abs((bx1 - ax0) * nx + (by1 - ay0) * ny)
    if max(off0, off1) > offset_tol_in:
        return (False, 0.0, 0.0, a_len, 0.0, True)

    t0 = (bx0 - ax0) * ua[0] + (by0 - ay0) * ua[1]
    t1 = (bx1 - ax0) * ua[0] + (by1 - ay0) * ua[1]
    b_min, b_max = min(t0, t1), max(t0, t1)
    # Positive gap means separated; negative gap means overlap magnitude.
    if b_max < 0.0:
        gap = -b_max
    elif b_min > a_len:
        gap = b_min - a_len
    else:
        gap = -(min(a_len, b_max) - max(0.0, b_min))
    same_dir = (ua[0] * ub[0] + ua[1] * ub[1]) >= 0.0
    return (True, b_min, b_max, a_len, gap, same_dir)


def _finishes_match(
    a: Any, b: Any, *, same_dir: bool
) -> bool:
    al = (str(getattr(a, "left_finish", "Drywall") or "Drywall"), getattr(a, "left_color", None))
    ar = (str(getattr(a, "right_finish", "Drywall") or "Drywall"), getattr(a, "right_color", None))
    bl = (str(getattr(b, "left_finish", "Drywall") or "Drywall"), getattr(b, "left_color", None))
    br = (str(getattr(b, "right_finish", "Drywall") or "Drywall"), getattr(b, "right_color", None))
    if same_dir:
        return al == bl and ar == br
    return al == br and ar == bl


def _heights_contiguous_compatible(
    a: Any, b: Any, b_min: float, b_max: float, a_len: float, *, same_dir: bool
) -> bool:
    ha0 = float(getattr(a, "height", 96.0) or 96.0)
    ha1 = float(getattr(a, "height_at_end", ha0) or ha0)
    hb0 = float(getattr(b, "height", 96.0) or 96.0)
    hb1 = float(getattr(b, "height_at_end", hb0) or hb0)

    a_flat = abs(ha0 - ha1) <= 0.1
    b_flat = abs(hb0 - hb1) <= 0.1
    if a_flat and b_flat:
        return abs(ha0 - hb0) <= 0.1

    # Compare the shared junction height when one wall extends continuously past the other.
    hb_min, hb_max = (hb0, hb1) if same_dir else (hb1, hb0)
    if b_min >= a_len - 0.55:
        return abs(ha1 - hb_min) <= 0.15
    if b_max <= 0.55:
        return abs(ha0 - hb_max) <= 0.15
    return abs(ha0 - hb_min) <= 0.15 and abs(ha1 - hb_max) <= 0.15


def _walls_merge_compatible(
    a: Any,
    b: Any,
    b_min: float,
    b_max: float,
    a_len: float,
    *,
    same_dir: bool,
    require_full_match: bool,
) -> bool:
    if str(getattr(a, "layer_id", "") or "") != str(getattr(b, "layer_id", "") or ""):
        return False
    if abs(float(getattr(a, "width", 4.5)) - float(getattr(b, "width", 4.5))) > 0.05:
        return False
    if bool(getattr(a, "exterior_wall", False)) != bool(getattr(b, "exterior_wall", False)):
        return False
    if bool(getattr(a, "symbolic", False)) != bool(getattr(b, "symbolic", False)):
        return False
    if str(getattr(a, "unit_id", "") or "") != str(getattr(b, "unit_id", "") or ""):
        return False
    if not require_full_match:
        return True
    if not _heights_contiguous_compatible(a, b, b_min, b_max, a_len, same_dir=same_dir):
        return False
    return _finishes_match(a, b, same_dir=same_dir)


def _is_endpoint_free(
    pt: Point, owner_wall: Any, level_walls: list[Any], tol: float = 0.25
) -> bool:
    for other in level_walls:
        if other is owner_wall:
            continue
        if _dist(pt, other.start) <= tol or _dist(pt, other.end) <= tol:
            return False
    return True


def _find_best_t_junction_host(
    pt: Point,
    owner_unit: Point,
    owner_wall: Any,
    level_walls: list[Any],
    tol: float,
) -> tuple[Any, Point, Point, float] | None:
    """Return ``(host_wall, snap_pt, proj_pt, measure_in)`` for a near-miss T-junction."""
    best: tuple[float, Any, Point, Point] | None = None
    for host in level_walls:
        if host is owner_wall:
            continue
        hx0, hy0 = float(host.start[0]), float(host.start[1])
        hdx, hdy, h_len = _wall_vec(host)
        if h_len <= 1e-4:
            continue
        h_unit = (hdx / h_len, hdy / h_len)
        cross = owner_unit[0] * h_unit[1] - owner_unit[1] * h_unit[0]
        if abs(cross) < 0.15:
            continue

        t = ((pt[0] - hx0) * hdx + (pt[1] - hy0) * hdy) / (h_len * h_len)
        if not (0.02 < t < 0.98):
            continue
        proj = (hx0 + t * hdx, hy0 + t * hdy)
        d_cl = _dist(pt, proj)
        if d_cl <= 1e-3:
            continue

        half_w = float(getattr(host, "width", 4.5) or 4.5) * 0.5
        if d_cl < half_w - 0.1:
            if d_cl > tol:
                continue
            measure = d_cl
        else:
            face_gap = d_cl - half_w
            if face_gap <= 1e-3 or face_gap > tol:
                continue
            measure = face_gap

        inter = _intersect_infinite_lines(pt, owner_unit, (hx0, hy0), h_unit)
        snap_pt = proj
        if inter is not None:
            t_inter = ((inter[0] - hx0) * hdx + (inter[1] - hy0) * hdy) / (h_len * h_len)
            if 0.01 <= t_inter <= 0.99 and _dist(pt, inter) <= max(tol * 2.5, half_w + tol):
                snap_pt = inter

        if best is None or measure < best[0]:
            best = (measure, host, snap_pt, proj)

    if best is None:
        return None
    measure, host, snap_pt, proj = best
    return (host, snap_pt, proj, measure)


def analyze_wall_topology(
    canvas: object, options: WallCleanupOptions | None = None
) -> list[WallCleanupIssue]:
    """Scan ``canvas`` straight walls read-only and return detected topology issues."""
    opts = options or WallCleanupOptions()
    level_by_layer, _ = _layer_maps(canvas)
    doors: list[Opening] = getattr(canvas, "doors", []) or []
    windows: list[Opening] = getattr(canvas, "windows", []) or []
    walls_with_levels = _iter_straight_walls(canvas, level_by_layer)

    by_level: dict[str, list[Any]] = {}
    for w, lvl in walls_with_levels:
        by_level.setdefault(lvl, []).append(w)

    issues: list[WallCleanupIssue] = []

    for lvl, level_walls in by_level.items():
        # 1. Degenerate stubs
        active_walls: list[Any] = []
        for w in level_walls:
            _, _, length = _wall_vec(w)
            if length < opts.min_wall_length_in and not _wall_has_openings(w, doors, windows):
                if opts.remove_degenerate:
                    mid = (
                        0.5 * (float(w.start[0]) + float(w.end[0])),
                        0.5 * (float(w.start[1]) + float(w.end[1])),
                    )
                    issues.append(
                        WallCleanupIssue(
                            kind="degenerate",
                            level_id=lvl,
                            location=mid,
                            wall_ids=(_wall_id(w),),
                            measure_in=length,
                            description=(
                                f"Zero/short wall stub "
                                f"({format_length_compact(length, imperial_decimals=2)})"
                            ),
                        )
                    )
                continue
            active_walls.append(w)

        # 2 & 3. Overlapping and contiguous collinear splits
        n = len(active_walls)
        for i in range(n):
            wa = active_walls[i]
            for j in range(i + 1, n):
                wb = active_walls[j]
                collinear, b_min, b_max, a_len, gap, same_dir = _is_collinear_pair(
                    wa, wb, opts.collinear_offset_tol_in, opts.angle_sin_tol
                )
                if not collinear:
                    continue
                is_overlap = gap < -0.05
                is_contiguous = -0.05 <= gap <= 0.5
                if is_overlap and opts.merge_overlaps:
                    if _walls_merge_compatible(
                        wa, wb, b_min, b_max, a_len, same_dir=same_dir, require_full_match=False
                    ):
                        ov = -gap
                        ua = _wall_unit(wa) or (1.0, 0.0)
                        t_mid = 0.5 * (max(0.0, b_min) + min(a_len, b_max))
                        loc = (float(wa.start[0]) + t_mid * ua[0], float(wa.start[1]) + t_mid * ua[1])
                        issues.append(
                            WallCleanupIssue(
                                kind="overlap",
                                level_id=lvl,
                                location=loc,
                                wall_ids=(_wall_id(wa), _wall_id(wb)),
                                measure_in=ov,
                                description=(
                                    f"Overlapping collinear walls "
                                    f"({format_length_compact(ov, imperial_decimals=2)} overlap)"
                                ),
                            )
                        )
                elif is_contiguous and opts.merge_contiguous:
                    if _walls_merge_compatible(
                        wa, wb, b_min, b_max, a_len, same_dir=same_dir, require_full_match=True
                    ):
                        ua = _wall_unit(wa) or (1.0, 0.0)
                        t_junc = a_len if b_min >= a_len - 0.55 else 0.0
                        loc = (
                            float(wa.start[0]) + t_junc * ua[0],
                            float(wa.start[1]) + t_junc * ua[1],
                        )
                        issues.append(
                            WallCleanupIssue(
                                kind="collinear_split",
                                level_id=lvl,
                                location=loc,
                                wall_ids=(_wall_id(wa), _wall_id(wb)),
                                measure_in=max(0.0, gap),
                                description="Split collinear walls can be merged cleanly",
                            )
                        )

        # 4. Near-miss endpoint gaps
        healed_like_endpoints: set[tuple[int, bool]] = set()
        if opts.heal_endpoint_gaps:
            for i in range(n):
                wa = active_walls[i]
                for j in range(i + 1, n):
                    wb = active_walls[j]
                    best_ep: tuple[float, bool, bool, Point] | None = None
                    for a_end in (False, True):
                        pa = _wall_endpoint(wa, a_end)
                        for b_end in (False, True):
                            pb = _wall_endpoint(wb, b_end)
                            d = _dist(pa, pb)
                            if 1e-3 < d <= opts.gap_tolerance_in:
                                mid = (0.5 * (pa[0] + pb[0]), 0.5 * (pa[1] + pb[1]))
                                if best_ep is None or d < best_ep[0]:
                                    best_ep = (d, a_end, b_end, mid)
                    if best_ep is not None:
                        d, a_end, b_end, mid = best_ep
                        healed_like_endpoints.add((id(wa), a_end))
                        healed_like_endpoints.add((id(wb), b_end))
                        issues.append(
                            WallCleanupIssue(
                                kind="endpoint_gap",
                                level_id=lvl,
                                location=mid,
                                wall_ids=(_wall_id(wa), _wall_id(wb)),
                                measure_in=d,
                                description=(
                                    f"Near-miss endpoint gap "
                                    f"({format_length_compact(d, imperial_decimals=2)})"
                                ),
                            )
                        )

        # 5. Near-miss T-junction gaps
        if opts.heal_t_junctions:
            for w in active_walls:
                w_unit = _wall_unit(w)
                if w_unit is None:
                    continue
                for is_end in (False, True):
                    if (id(w), is_end) in healed_like_endpoints:
                        continue
                    pt = _wall_endpoint(w, is_end)
                    if not _is_endpoint_free(pt, w, active_walls, tol=0.25):
                        continue
                    match = _find_best_t_junction_host(
                        pt, w_unit, w, active_walls, opts.t_junction_tolerance_in
                    )
                    if match is not None:
                        host, _snap_pt, proj_pt, measure = match
                        issues.append(
                            WallCleanupIssue(
                                kind="t_junction_gap",
                                level_id=lvl,
                                location=proj_pt,
                                wall_ids=(_wall_id(w), _wall_id(host)),
                                measure_in=measure,
                                description=(
                                    f"Near-miss T-junction gap "
                                    f"({format_length_compact(measure, imperial_decimals=2)})"
                                ),
                            )
                        )

    return issues


def _remove_degenerate_stubs(
    canvas: object,
    opts: WallCleanupOptions,
    doors: list[Opening],
    windows: list[Opening],
    locked_by_layer: dict[str, bool],
    removed_walls: set[int],
    report: WallCleanupReport,
) -> None:
    for wall_set in getattr(canvas, "wall_sets", []) or []:
        kept: list[Any] = []
        for w in wall_set:
            if getattr(w, "is_curved", False):
                kept.append(w)
                continue
            _, _, length = _wall_vec(w)
            if length < opts.min_wall_length_in and not _wall_has_openings(w, doors, windows):
                if _is_wall_locked(canvas, w, locked_by_layer):
                    report.skipped_locked += 1
                    kept.append(w)
                else:
                    removed_walls.add(id(w))
                    report.degenerate_removed += 1
                    report.details.append(
                        f"Removed degenerate stub {_wall_id(w)} "
                        f"({format_length_compact(length, imperial_decimals=2)})"
                    )
            else:
                kept.append(w)
        wall_set[:] = kept


def _heal_endpoint_gaps_pass(
    canvas: object,
    opts: WallCleanupOptions,
    level_by_layer: dict[str, str],
    locked_by_layer: dict[str, bool],
    doors: list[Opening],
    windows: list[Opening],
    report: WallCleanupReport,
) -> set[tuple[int, bool]]:
    healed_eps: set[tuple[int, bool]] = set()
    by_level: dict[str, list[Any]] = {}
    for w, lvl in _iter_straight_walls(canvas, level_by_layer):
        by_level.setdefault(lvl, []).append(w)

    for level_walls in by_level.values():
        pairs: list[tuple[float, Any, bool, Any, bool]] = []
        n = len(level_walls)
        for i in range(n):
            wa = level_walls[i]
            for j in range(i + 1, n):
                wb = level_walls[j]
                for a_end in (False, True):
                    pa = _wall_endpoint(wa, a_end)
                    for b_end in (False, True):
                        pb = _wall_endpoint(wb, b_end)
                        d = _dist(pa, pb)
                        if 1e-3 < d <= opts.gap_tolerance_in:
                            pairs.append((d, wa, a_end, wb, b_end))
        pairs.sort(key=lambda item: item[0])

        for d, wa, a_end, wb, b_end in pairs:
            if (id(wa), a_end) in healed_eps or (id(wb), b_end) in healed_eps:
                continue
            pa = _wall_endpoint(wa, a_end)
            pb = _wall_endpoint(wb, b_end)
            cur_d = _dist(pa, pb)
            if cur_d <= 1e-3 or cur_d > opts.gap_tolerance_in:
                continue

            lock_a = _is_wall_locked(canvas, wa, locked_by_layer)
            lock_b = _is_wall_locked(canvas, wb, locked_by_layer)
            if lock_a and lock_b:
                report.skipped_locked += 1
                continue

            if lock_a:
                target = pa
            elif lock_b:
                target = pb
            else:
                ua = _wall_unit(wa)
                ub = _wall_unit(wb)
                target = (0.5 * (pa[0] + pb[0]), 0.5 * (pa[1] + pb[1]))
                if ua is not None and ub is not None and abs(ua[0] * ub[1] - ua[1] * ub[0]) >= 0.15:
                    inter = _intersect_infinite_lines(pa, ua, pb, ub)
                    max_reach = max(
                        opts.gap_tolerance_in * 2.5,
                        float(getattr(wa, "width", 4.5) or 4.5),
                        float(getattr(wb, "width", 4.5) or 4.5),
                    )
                    if inter is not None and max(_dist(pa, inter), _dist(pb, inter)) <= max_reach:
                        target = inter

            snap_a = _snapshot_wall_openings((wa,), doors, windows) if not lock_a else []
            snap_b = _snapshot_wall_openings((wb,), doors, windows) if not lock_b else []

            if not lock_a:
                _set_wall_endpoint(wa, a_end, target)
                report.openings_rehomed += _reproject_wall_openings(
                    wa, (wa,), snap_a, doors, windows
                )
            if not lock_b:
                _set_wall_endpoint(wb, b_end, target)
                report.openings_rehomed += _reproject_wall_openings(
                    wb, (wb,), snap_b, doors, windows
                )

            healed_eps.add((id(wa), a_end))
            healed_eps.add((id(wb), b_end))
            report.endpoint_gaps_healed += 1
            report.details.append(
                f"Healed {format_length_compact(d, imperial_decimals=2)} "
                f"endpoint gap between {_wall_id(wa)} and {_wall_id(wb)}"
            )
    return healed_eps


def _heal_t_junctions_pass(
    canvas: object,
    opts: WallCleanupOptions,
    level_by_layer: dict[str, bool] | dict[str, str],
    locked_by_layer: dict[str, bool],
    doors: list[Opening],
    windows: list[Opening],
    healed_eps: set[tuple[int, bool]],
    report: WallCleanupReport,
) -> None:
    by_level: dict[str, list[Any]] = {}
    for w, lvl in _iter_straight_walls(canvas, level_by_layer):  # type: ignore[arg-type]
        by_level.setdefault(lvl, []).append(w)

    for level_walls in by_level.values():
        for w in level_walls:
            w_unit = _wall_unit(w)
            if w_unit is None:
                continue
            for is_end in (False, True):
                if (id(w), is_end) in healed_eps:
                    continue
                pt = _wall_endpoint(w, is_end)
                if not _is_endpoint_free(pt, w, level_walls, tol=0.25):
                    continue
                match = _find_best_t_junction_host(
                    pt, w_unit, w, level_walls, opts.t_junction_tolerance_in
                )
                if match is None:
                    continue
                host, snap_pt, _proj, measure = match
                if _is_wall_locked(canvas, w, locked_by_layer):
                    report.skipped_locked += 1
                    continue
                snaps = _snapshot_wall_openings((w,), doors, windows)
                _set_wall_endpoint(w, is_end, snap_pt)
                report.openings_rehomed += _reproject_wall_openings(
                    w, (w,), snaps, doors, windows
                )
                healed_eps.add((id(w), is_end))
                report.t_junctions_healed += 1
                report.details.append(
                    f"Healed {format_length_compact(measure, imperial_decimals=2)} "
                    f"T-junction gap on {_wall_id(w)} onto {_wall_id(host)}"
                )


def _pick_survivor_pair(a: Any, b: Any, doors: list[Opening], windows: list[Opening]) -> tuple[Any, Any]:
    def _rank(w: Any) -> tuple[int, float, int]:
        return (
            1 if getattr(w, "exterior_wall", False) else 0,
            _wall_vec(w)[2],
            1 if _wall_has_openings(w, doors, windows) else 0,
        )

    return (a, b) if _rank(a) >= _rank(b) else (b, a)


def _merge_wall_pair_into_survivor(
    canvas: object,
    survivor: Any,
    absorbed: Any,
    is_overlap: bool,
    doors: list[Opening],
    windows: list[Opening],
    removed_walls: set[int],
    report: WallCleanupReport,
) -> None:
    u = _wall_unit(survivor)
    if u is None:
        return
    sx0, sy0 = float(survivor.start[0]), float(survivor.start[1])
    _, _, s_len = _wall_vec(survivor)

    def _proj(pt: Point) -> float:
        return (float(pt[0]) - sx0) * u[0] + (float(pt[1]) - sy0) * u[1]

    tb0 = _proj(absorbed.start)
    tb1 = _proj(absorbed.end)
    b_min, b_max = min(tb0, tb1), max(tb0, tb1)
    min_t = min(0.0, b_min)
    max_t = max(s_len, b_max)

    # Preserve endpoint height when extending continuously
    h_s0 = float(getattr(survivor, "height", 96.0) or 96.0)
    h_s1 = float(getattr(survivor, "height_at_end", h_s0) or h_s0)
    h_b0 = float(getattr(absorbed, "height", 96.0) or 96.0)
    h_b1 = float(getattr(absorbed, "height_at_end", h_b0) or h_b0)
    h_b_min, h_b_max = (h_b0, h_b1) if tb0 <= tb1 else (h_b1, h_b0)
    new_h0 = h_b_min if b_min < -1e-4 else h_s0
    new_h1 = h_b_max if b_max > s_len + 1e-4 else h_s1

    snapshots = _snapshot_wall_openings((survivor, absorbed), doors, windows)

    survivor.start = (sx0 + min_t * u[0], sy0 + min_t * u[1])
    survivor.end = (sx0 + max_t * u[0], sy0 + max_t * u[1])
    survivor.height = new_h0
    survivor.height_at_end = new_h1

    report.openings_rehomed += _reproject_wall_openings(
        survivor, (survivor, absorbed), snapshots, doors, windows
    )

    for wall_set in getattr(canvas, "wall_sets", []) or []:
        if absorbed in wall_set:
            wall_set.remove(absorbed)
            break
    removed_walls.add(id(absorbed))

    if is_overlap:
        report.overlaps_merged += 1
        report.details.append(f"Merged overlapping wall {_wall_id(absorbed)} into {_wall_id(survivor)}")
    else:
        report.contiguous_merged += 1
        report.details.append(f"Merged collinear split {_wall_id(absorbed)} into {_wall_id(survivor)}")


def _merge_collinear_walls_pass(
    canvas: object,
    opts: WallCleanupOptions,
    level_by_layer: dict[str, str],
    locked_by_layer: dict[str, bool],
    doors: list[Opening],
    windows: list[Opening],
    removed_walls: set[int],
    report: WallCleanupReport,
) -> None:
    skipped_pairs: set[tuple[int, int]] = set()
    while True:
        merged_any = False
        by_level: dict[str, list[Any]] = {}
        for w, lvl in _iter_straight_walls(canvas, level_by_layer):
            by_level.setdefault(lvl, []).append(w)

        for level_walls in by_level.values():
            n = len(level_walls)
            for i in range(n):
                wa = level_walls[i]
                for j in range(i + 1, n):
                    wb = level_walls[j]
                    pkey = (min(id(wa), id(wb)), max(id(wa), id(wb)))
                    if pkey in skipped_pairs:
                        continue
                    collinear, b_min, b_max, a_len, gap, same_dir = _is_collinear_pair(
                        wa, wb, opts.collinear_offset_tol_in, opts.angle_sin_tol
                    )
                    if not collinear:
                        continue
                    is_overlap = gap < -0.05
                    is_contiguous = -0.05 <= gap <= 0.5
                    if is_overlap and not opts.merge_overlaps:
                        continue
                    if is_contiguous and not opts.merge_contiguous:
                        continue
                    if not (is_overlap or is_contiguous):
                        continue
                    if not _walls_merge_compatible(
                        wa,
                        wb,
                        b_min,
                        b_max,
                        a_len,
                        same_dir=same_dir,
                        require_full_match=is_contiguous,
                    ):
                        continue

                    if _is_wall_locked(canvas, wa, locked_by_layer) or _is_wall_locked(
                        canvas, wb, locked_by_layer
                    ):
                        skipped_pairs.add(pkey)
                        report.skipped_locked += 1
                        continue

                    survivor, absorbed = _pick_survivor_pair(wa, wb, doors, windows)
                    _merge_wall_pair_into_survivor(
                        canvas,
                        survivor,
                        absorbed,
                        is_overlap,
                        doors,
                        windows,
                        removed_walls,
                        report,
                    )
                    merged_any = True
                    break
                if merged_any:
                    break
            if merged_any:
                break
        if not merged_any:
            break


def cleanup_and_heal_walls(
    canvas: object, options: WallCleanupOptions | None = None
) -> WallCleanupReport:
    """Clean up degenerate/overlapping/split collinear walls and auto-heal near-miss gaps.

    Executes non-destructively with respect to locked walls/layers and curved walls,
    preserves hosted doors/windows at their exact world coordinates, prunes empty
    ``wall_sets``, and strips removed walls from ``selected_items``.
    """
    opts = options or WallCleanupOptions()
    report = WallCleanupReport()
    level_by_layer, locked_by_layer = _layer_maps(canvas)
    doors: list[Opening] = getattr(canvas, "doors", []) or []
    windows: list[Opening] = getattr(canvas, "windows", []) or []
    removed_walls: set[int] = set()

    if opts.remove_degenerate:
        _remove_degenerate_stubs(
            canvas, opts, doors, windows, locked_by_layer, removed_walls, report
        )

    healed_eps: set[tuple[int, bool]] = set()
    if opts.heal_endpoint_gaps:
        healed_eps = _heal_endpoint_gaps_pass(
            canvas, opts, level_by_layer, locked_by_layer, doors, windows, report
        )

    if opts.heal_t_junctions:
        _heal_t_junctions_pass(
            canvas,
            opts,
            level_by_layer,
            locked_by_layer,
            doors,
            windows,
            healed_eps,
            report,
        )

    if opts.merge_overlaps or opts.merge_contiguous:
        _merge_collinear_walls_pass(
            canvas,
            opts,
            level_by_layer,
            locked_by_layer,
            doors,
            windows,
            removed_walls,
            report,
        )

    wall_sets = getattr(canvas, "wall_sets", None)
    if isinstance(wall_sets, list):
        wall_sets[:] = [ws for ws in wall_sets if ws]

    selected_items = getattr(canvas, "selected_items", None)
    if isinstance(selected_items, list) and removed_walls:
        selected_items[:] = [
            it
            for it in selected_items
            if not (it.get("type") == "wall" and id(it.get("object")) in removed_walls)
        ]

    return report
