"""Headless geometry package for EstiSketch."""

from .roof_complex import (
    calculate_complex_roof_geometry,
    group_opposite_eave_sides,
    order_walls_into_loop,
)
from .roof_solver import (
    build_plane_equations,
    clip_facets_to_boundary,
    compute_polygon_area_3d,
    compute_polygon_signed_area_2d,
    intersect_planes,
    solve_junction_vertex,
    solve_roof_geometry,
)
from .roof_topology import (
    distance_point_to_segment,
    extract_3d_roof_planes,
    slope_multiplier,
    solve_and_clean_roof,
)

__all__ = [
    "build_plane_equations",
    "calculate_complex_roof_geometry",
    "clip_facets_to_boundary",
    "compute_polygon_area_3d",
    "compute_polygon_signed_area_2d",
    "distance_point_to_segment",
    "extract_3d_roof_planes",
    "group_opposite_eave_sides",
    "intersect_planes",
    "order_walls_into_loop",
    "slope_multiplier",
    "solve_and_clean_roof",
    "solve_junction_vertex",
    "solve_roof_geometry",
]
