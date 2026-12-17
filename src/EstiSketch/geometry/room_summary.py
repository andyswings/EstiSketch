"""Headless room tag placement, formatting, and basic project summary calculations.

All input geometry is in EstiSketch model inches. Output summaries express
areas in square feet (``sq ft``) and linear lengths/perimeters in feet
(``ft`` / ``LF``). This module has zero GTK or Cairo dependencies.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Sequence

from ..measurement_utils import (
    format_area_sqft,
    format_linear_ft,
    is_metric,
    sqft_to_display_area,
)
from .arc_wall import arc_wall_length, is_curved_wall
from .room_holes import (
    room_floor_area_sqft,
    room_gross_area_sqft,
    sync_stair_holes,
)

Point = tuple[float, float]


@dataclass(frozen=True)
class RoomSummaryItem:
    """Summary metrics for a single room (area in sq ft, perimeter in ft)."""

    identifier: str
    room_number: str
    name: str
    room_type: str
    level_id: str
    level_name: str
    gross_area_sqft: float
    net_area_sqft: float
    hole_deduction_sqft: float
    perimeter_ft: float
    is_slab: bool


@dataclass(frozen=True)
class LevelSummaryItem:
    """Aggregated basic metrics for one building level (sq ft and linear ft)."""

    level_id: str
    level_name: str
    room_count: int
    total_room_net_sqft: float
    total_room_gross_sqft: float
    total_room_perimeter_ft: float
    wall_count: int
    total_wall_lf: float
    exterior_wall_lf: float
    interior_wall_lf: float
    door_count: int
    window_count: int


@dataclass(frozen=True)
class ProjectBasicSummary:
    """Free-tier basic project summary across levels and rooms."""

    rooms: tuple[RoomSummaryItem, ...]
    levels: tuple[LevelSummaryItem, ...]
    total_room_net_sqft: float
    total_room_gross_sqft: float
    total_room_perimeter_ft: float
    total_wall_lf: float
    exterior_wall_lf: float
    interior_wall_lf: float
    door_count: int
    window_count: int

    def format_text_report(self) -> str:
        """Render a plain-text summary suitable for clipboard copy."""
        dec = 2 if is_metric() else 1
        lines = [
            "EstiSketch Basic Project Summary",
            "=" * 34,
            f"Net Room Area:   {format_area_sqft(self.total_room_net_sqft)} "
            f"(Gross: {format_area_sqft(self.total_room_gross_sqft)})",
            f"Room Perimeter:  {format_linear_ft(self.total_room_perimeter_ft)}",
            f"Total Walls:     {format_linear_ft(self.total_wall_lf, imperial_suffix='LF')} "
            f"(Ext: {format_linear_ft(self.exterior_wall_lf, imperial_suffix='LF')} | "
            f"Int: {format_linear_ft(self.interior_wall_lf, imperial_suffix='LF')})",
            f"Openings:        {self.door_count} doors, {self.window_count} windows",
        ]
        if self.levels:
            lines.append("")
            lines.append("By Level:")
            for lv in self.levels:
                lines.append(
                    f"  - {lv.level_name}: {lv.room_count} rooms, "
                    f"{format_area_sqft(lv.total_room_net_sqft)}, "
                    f"{format_linear_ft(lv.total_wall_lf, imperial_suffix='LF')} walls, "
                    f"{lv.door_count}D / {lv.window_count}W"
                )
        if self.rooms:
            lines.append("")
            lines.append("Rooms:")
            for rm in self.rooms:
                prefix = f"{rm.room_number} " if rm.room_number else ""
                gross_disp = sqft_to_display_area(rm.gross_area_sqft)
                deduct_disp = sqft_to_display_area(rm.hole_deduction_sqft)
                deduct = (
                    f" (gross {gross_disp:,.{dec}f}, -{deduct_disp:,.{dec}f} cutout)"
                    if rm.hole_deduction_sqft > 0.05
                    else ""
                )
                lines.append(
                    f"  - {prefix}{rm.name} [{rm.level_name}]: "
                    f"{format_area_sqft(rm.net_area_sqft)}{deduct}, "
                    f"Perim {format_linear_ft(rm.perimeter_ft)}"
                )
        return "\n".join(lines)


def room_perimeter_inches(room: object) -> float:
    """Return the closed polygon perimeter of ``room.points`` in inches."""
    pts = list(getattr(room, "points", []) or [])
    n = len(pts)
    if n < 2:
        return 0.0
    total = 0.0
    for idx in range(n):
        x1, y1 = pts[idx]
        x2, y2 = pts[(idx + 1) % n]
        total += math.hypot(float(x2) - float(x1), float(y2) - float(y1))
    return total


def room_perimeter_feet(room: object) -> float:
    """Return the closed polygon perimeter of ``room.points`` in feet."""
    return room_perimeter_inches(room) / 12.0


def _point_in_polygon(pt: Point, poly: Sequence[Point]) -> bool:
    """Return True if ``pt`` lies strictly inside simple polygon ``poly``."""
    n = len(poly)
    if n < 3:
        return False
    px, py = pt
    inside = False
    for idx in range(n):
        x1, y1 = poly[idx]
        x2, y2 = poly[(idx + 1) % n]
        if (y1 > py) != (y2 > py):
            denom = y2 - y1
            if abs(denom) > 1e-12:
                x_intersect = x1 + (py - y1) * (x2 - x1) / denom
                if px < x_intersect:
                    inside = not inside
    return inside


def _point_to_segment_distance(pt: Point, a: Point, b: Point) -> float:
    """Return Euclidean distance in inches from ``pt`` to segment ``a-b``."""
    px, py = pt
    ax, ay = a
    bx, by = b
    dx = bx - ax
    dy = by - ay
    len_sq = dx * dx + dy * dy
    if len_sq <= 1e-12:
        return math.hypot(px - ax, py - ay)
    t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / len_sq))
    proj_x = ax + t * dx
    proj_y = ay + t * dy
    return math.hypot(px - proj_x, py - proj_y)


def _min_distance_to_edges(pt: Point, polys: Sequence[Sequence[Point]]) -> float:
    """Return minimum Euclidean distance in inches from ``pt`` to any polygon edge."""
    best = float("inf")
    for poly in polys:
        n = len(poly)
        if n < 2:
            continue
        for idx in range(n):
            dist = _point_to_segment_distance(pt, poly[idx], poly[(idx + 1) % n])
            if dist < best:
                best = dist
    return best


def _polygon_centroid(points: Sequence[Point]) -> Point:
    """Return area-weighted centroid of ``points`` in inches."""
    n = len(points)
    if n == 0:
        return (0.0, 0.0)
    if n < 3:
        sx = sum(p[0] for p in points) / n
        sy = sum(p[1] for p in points) / n
        return (sx, sy)

    area2 = 0.0
    cx_sum = 0.0
    cy_sum = 0.0
    for idx in range(n):
        x1, y1 = points[idx]
        x2, y2 = points[(idx + 1) % n]
        cross = x1 * y2 - x2 * y1
        area2 += cross
        cx_sum += (x1 + x2) * cross
        cy_sum += (y1 + y2) * cross
    if abs(area2) <= 1e-9:
        sx = sum(p[0] for p in points) / n
        sy = sum(p[1] for p in points) / n
        return (sx, sy)
    factor = 1.0 / (3.0 * area2)
    return (cx_sum * factor, cy_sum * factor)


def polygon_label_anchor(
    points: Sequence[Point],
    holes: Sequence[Sequence[Point]] = (),
) -> Point:
    """Return a visual label anchor inside ``points`` and outside all ``holes`` (inches)."""
    pts = [(float(p[0]), float(p[1])) for p in points]
    if not pts:
        return (0.0, 0.0)
    if len(pts) < 3:
        return (sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts))

    valid_holes = [
        [(float(q[0]), float(q[1])) for q in h]
        for h in holes
        if len(h) >= 3
    ]
    all_polys: list[Sequence[Point]] = [pts, *valid_holes]

    centroid = _polygon_centroid(pts)
    centroid_inside = _point_in_polygon(centroid, pts) and not any(
        _point_in_polygon(centroid, hole) for hole in valid_holes
    )
    if centroid_inside and _min_distance_to_edges(centroid, all_polys) > 1.0:
        return centroid

    min_x = min(p[0] for p in pts)
    max_x = max(p[0] for p in pts)
    min_y = min(p[1] for p in pts)
    max_y = max(p[1] for p in pts)
    span_x = max_x - min_x
    span_y = max_y - min_y
    if span_x <= 1e-6 or span_y <= 1e-6:
        return centroid

    best_pt: Point | None = None
    best_clearance = -1.0
    grid_steps = 9
    for ix in range(1, grid_steps + 1):
        gx = min_x + span_x * (ix / (grid_steps + 1))
        for iy in range(1, grid_steps + 1):
            gy = min_y + span_y * (iy / (grid_steps + 1))
            cand = (gx, gy)
            if not _point_in_polygon(cand, pts):
                continue
            if any(_point_in_polygon(cand, hole) for hole in valid_holes):
                continue
            clearance = _min_distance_to_edges(cand, all_polys)
            if clearance > best_clearance:
                best_clearance = clearance
                best_pt = cand

    if best_pt is not None:
        return best_pt
    if centroid_inside:
        return centroid
    return (sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts))


def room_display_name(room: object) -> str:
    """Return the preferred human-readable display name for ``room``."""
    name = str(getattr(room, "name", "") or "").strip()
    if name:
        return name
    custom_name = str(getattr(room, "custom_name", "") or "").strip()
    if custom_name:
        return custom_name
    room_type = str(getattr(room, "room_type", "") or "").strip()
    if room_type and room_type.lower() != "undefined":
        return room_type.replace("_", " ").title()
    return "Room"


def format_room_tag_lines(
    room: object,
    *,
    show_name: bool = True,
    show_number: bool = True,
    show_area: bool = True,
    show_perimeter: bool = False,
) -> list[str]:
    """Format multi-line room tag text for on-canvas and print rendering."""
    lines: list[str] = []
    room_num = str(getattr(room, "room_number", "") or "").strip() if show_number else ""
    disp_name = room_display_name(room) if show_name else ""

    if room_num and disp_name:
        lines.append(f"{room_num} · {disp_name}")
    elif disp_name:
        lines.append(disp_name)
    elif room_num:
        lines.append(room_num)

    if show_area:
        net_sqft = room_floor_area_sqft(room)
        lines.append(format_area_sqft(net_sqft))

    if show_perimeter:
        perim_ft = room_perimeter_feet(room)
        lines.append(f"Perim: {format_linear_ft(perim_ft)}")

    return lines


def _wall_length_feet(wall: object) -> float:
    """Return centerline length of a straight or curved wall in linear feet."""
    if is_curved_wall(wall):
        return arc_wall_length(wall) / 12.0
    start = getattr(wall, "start", (0.0, 0.0))
    end = getattr(wall, "end", (0.0, 0.0))
    return math.hypot(float(end[0]) - float(start[0]), float(end[1]) - float(start[1])) / 12.0


def compute_basic_project_summary(
    canvas: object,
    *,
    level_id: str | None = None,
) -> ProjectBasicSummary:
    """Compute hole-deducted room sq ft, perimeters, wall LF, and opening counts."""
    sync_stair_holes(canvas)

    layers = list(getattr(canvas, "layers", []) or [])
    levels = list(getattr(canvas, "levels", []) or [])

    layer_to_level: dict[str, str] = {
        str(getattr(layer, "id", "")): str(getattr(layer, "level_id", "") or "")
        for layer in layers
    }
    level_names: dict[str, str] = {
        str(getattr(lv, "id", "")): str(getattr(lv, "name", "Level"))
        for lv in levels
    }
    default_level_id = str(getattr(levels[0], "id", "")) if levels else ""

    def _resolve_level_id(obj: object) -> str:
        lay_id = str(getattr(obj, "layer_id", "") or "")
        mapped = layer_to_level.get(lay_id, "")
        if mapped and mapped in level_names:
            return mapped
        if level_id is not None:
            return level_id
        return default_level_id

    def _matches_filter(resolved_lv: str, obj_layer_id: str) -> bool:
        if level_id is None:
            return True
        raw_lv = layer_to_level.get(obj_layer_id, "")
        return raw_lv == level_id or raw_lv == "" or resolved_lv == level_id

    # Pre-initialize level buckets in project order
    ordered_level_ids: list[str] = []
    if level_id is not None:
        ordered_level_ids.append(level_id)
    else:
        for lv in levels:
            lid = str(getattr(lv, "id", ""))
            if lid and lid not in ordered_level_ids:
                ordered_level_ids.append(lid)
        if not ordered_level_ids:
            ordered_level_ids.append("")

    room_counts: dict[str, int] = {lid: 0 for lid in ordered_level_ids}
    room_net: dict[str, float] = {lid: 0.0 for lid in ordered_level_ids}
    room_gross: dict[str, float] = {lid: 0.0 for lid in ordered_level_ids}
    room_perim: dict[str, float] = {lid: 0.0 for lid in ordered_level_ids}
    wall_counts: dict[str, int] = {lid: 0 for lid in ordered_level_ids}
    wall_lf_total: dict[str, float] = {lid: 0.0 for lid in ordered_level_ids}
    wall_lf_ext: dict[str, float] = {lid: 0.0 for lid in ordered_level_ids}
    wall_lf_int: dict[str, float] = {lid: 0.0 for lid in ordered_level_ids}
    door_counts: dict[str, int] = {lid: 0 for lid in ordered_level_ids}
    window_counts: dict[str, int] = {lid: 0 for lid in ordered_level_ids}

    def _ensure_bucket(lid: str) -> str:
        if lid not in room_counts:
            ordered_level_ids.append(lid)
            room_counts[lid] = 0
            room_net[lid] = 0.0
            room_gross[lid] = 0.0
            room_perim[lid] = 0.0
            wall_counts[lid] = 0
            wall_lf_total[lid] = 0.0
            wall_lf_ext[lid] = 0.0
            wall_lf_int[lid] = 0.0
            door_counts[lid] = 0
            window_counts[lid] = 0
        return lid

    room_items: list[RoomSummaryItem] = []
    for room in getattr(canvas, "rooms", []) or []:
        lay_id = str(getattr(room, "layer_id", "") or "")
        resolved_lv = _resolve_level_id(room)
        if not _matches_filter(resolved_lv, lay_id):
            continue
        bucket = _ensure_bucket(level_id if level_id is not None else resolved_lv)
        gross = room_gross_area_sqft(room)
        net = room_floor_area_sqft(room)
        deduct = max(0.0, gross - net)
        perim = room_perimeter_feet(room)
        lv_name = level_names.get(bucket, "Global" if not bucket else bucket)

        room_counts[bucket] += 1
        room_net[bucket] += net
        room_gross[bucket] += gross
        room_perim[bucket] += perim

        room_items.append(
            RoomSummaryItem(
                identifier=str(getattr(room, "identifier", "") or ""),
                room_number=str(getattr(room, "room_number", "") or "").strip(),
                name=room_display_name(room),
                room_type=str(getattr(room, "room_type", "undefined") or "undefined"),
                level_id=bucket,
                level_name=lv_name,
                gross_area_sqft=gross,
                net_area_sqft=net,
                hole_deduction_sqft=deduct,
                perimeter_ft=perim,
                is_slab=bool(getattr(room, "is_slab", False)),
            )
        )

    for wall_set in getattr(canvas, "wall_sets", []) or []:
        for wall in wall_set:
            if getattr(wall, "symbolic", False):
                continue
            lay_id = str(getattr(wall, "layer_id", "") or "")
            resolved_lv = _resolve_level_id(wall)
            if not _matches_filter(resolved_lv, lay_id):
                continue
            bucket = _ensure_bucket(level_id if level_id is not None else resolved_lv)
            length_ft = _wall_length_feet(wall)
            wall_counts[bucket] += 1
            wall_lf_total[bucket] += length_ft
            if bool(getattr(wall, "exterior_wall", False)):
                wall_lf_ext[bucket] += length_ft
            else:
                wall_lf_int[bucket] += length_ft

    for host_wall, _door, _ratio in getattr(canvas, "doors", []) or []:
        lay_id = str(getattr(host_wall, "layer_id", "") or "")
        resolved_lv = _resolve_level_id(host_wall)
        if not _matches_filter(resolved_lv, lay_id):
            continue
        bucket = _ensure_bucket(level_id if level_id is not None else resolved_lv)
        door_counts[bucket] += 1

    for host_wall, _win, _ratio in getattr(canvas, "windows", []) or []:
        lay_id = str(getattr(host_wall, "layer_id", "") or "")
        resolved_lv = _resolve_level_id(host_wall)
        if not _matches_filter(resolved_lv, lay_id):
            continue
        bucket = _ensure_bucket(level_id if level_id is not None else resolved_lv)
        window_counts[bucket] += 1

    level_items = tuple(
        LevelSummaryItem(
            level_id=lid,
            level_name=level_names.get(lid, "Project" if not lid else lid),
            room_count=room_counts[lid],
            total_room_net_sqft=room_net[lid],
            total_room_gross_sqft=room_gross[lid],
            total_room_perimeter_ft=room_perim[lid],
            wall_count=wall_counts[lid],
            total_wall_lf=wall_lf_total[lid],
            exterior_wall_lf=wall_lf_ext[lid],
            interior_wall_lf=wall_lf_int[lid],
            door_count=door_counts[lid],
            window_count=window_counts[lid],
        )
        for lid in ordered_level_ids
    )

    return ProjectBasicSummary(
        rooms=tuple(room_items),
        levels=level_items,
        total_room_net_sqft=sum(lv.total_room_net_sqft for lv in level_items),
        total_room_gross_sqft=sum(lv.total_room_gross_sqft for lv in level_items),
        total_room_perimeter_ft=sum(lv.total_room_perimeter_ft for lv in level_items),
        total_wall_lf=sum(lv.total_wall_lf for lv in level_items),
        exterior_wall_lf=sum(lv.exterior_wall_lf for lv in level_items),
        interior_wall_lf=sum(lv.interior_wall_lf for lv in level_items),
        door_count=sum(lv.door_count for lv in level_items),
        window_count=sum(lv.window_count for lv in level_items),
    )
