"""Backwards-compatible re-export shim for :mod:`EstiSketch.geometry.roof_topology`."""

from __future__ import annotations

from ..geometry.roof_topology import (
    _order_points_polygon,
    _polygon_area_2d,
    cluster_and_snap_endpoints,
    distance_point_to_segment,
    extract_3d_roof_planes,
    intersect_and_clean_lines,
    line_intersection,
    pt_distance,
    slope_multiplier,
    snap_point,
    snap_point_to_line_segments,
    solve_and_clean_roof,
    solve_asymmetric_ridge_offset,
    straighten_line_angle,
)

__all__ = [
    "_order_points_polygon",
    "_polygon_area_2d",
    "cluster_and_snap_endpoints",
    "distance_point_to_segment",
    "extract_3d_roof_planes",
    "intersect_and_clean_lines",
    "line_intersection",
    "pt_distance",
    "slope_multiplier",
    "snap_point",
    "snap_point_to_line_segments",
    "solve_and_clean_roof",
    "solve_asymmetric_ridge_offset",
    "straighten_line_angle",
]
