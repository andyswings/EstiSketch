from collections.abc import Sequence
import math

from .geometry.smart_guides import (
    Bounds2D,
    EqualSpacingGuide,
    PolarTrackGuide,
    PolarTracker,
    SmartGuideSnapResult,
    compute_equal_spacing_snap,
)

from .geometry.wall_joins import (
    WallJoinSegment,
    collect_wall_corner_points,
    face_flush_offsets,
)
from .measurement_utils import major_unit_inches
from .geometry.arc_wall import (
    angle_in_arc,
    arc_arc_intersections,
    arc_wall_params,
    arc_wall_point,
    arc_wall_project,
    arc_wall_tangent,
    is_curved_wall,
    line_arc_intersections,
    tangent_continuation_snap,
    tangent_points_from_point,
)


def build_allowed_angles(increment_deg: float) -> list[float]:
    """Return evenly spaced snap angles in ``[0, 360)`` for ``increment_deg`` degrees."""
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
        angle = idx * inc
        if angle >= 360.0 - 1e-9:
            break
        angles.append(angle)
        idx += 1
    return angles


class SnappingManager:
    # Lower number means higher priority.
    SNAP_PRIORITY = {
        "endpoint": 1,
        "wall_corner": 1,
        "midpoint": 2,
        "tangent": 2.2,         # Tangent point or tangent continuation off arc wall
        "wall_centerline": 2.5,  # Snap to wall centerline
        "face_flush": 3,        # Parallel wall face/center alignment
        "wall_edge": 3.5,       # Wall outer/inner face edge
        "polar_intersect": 3.8,  # Intersection of two tracked polar rays
        "alignment_cross": 4,   # Snapped to both H and V alignment with points
        "smart_guide": 4.2,     # Equal-spacing / distribution smart guide
        "alignment_vertical": 5,
        "alignment_horizontal": 5,
        "polar_track": 5.5,     # Polar ray tracking off acquired snap point
        "angle": 6,
        "axis": 7,
        "perpendicular": 8,
        "grid": 5.8,
        "distance": 10,
        "none": 100,
    }

    def __init__(
            self,
            snap_enabled=True,
            snap_threshold=4,
            config=None,
            zoom=1.0):
        self.snap_enabled = snap_enabled
        # Distance in model units (inches) for snap detection
        self.snap_threshold = snap_threshold
        self.config = config
        self._last_angle_increment: float | None = None
        self.allowed_angles = build_allowed_angles(22.5)
        self._sync_allowed_angles_from_config()
        self.angle_tolerance = 10  # Increased from 5 to 10
        # Guide for the face-flush snap chosen by the last snap_point call:
        # (line_start, line_end, kind) or None.
        self.face_flush_guide = None
        self._face_guides = {}
        # Guide for the tangent snap chosen by the last snap_point call:
        # (guide_start, guide_end, kind) or None.
        self.tangent_guide = None
        self._tangent_guides = {}
        self.smart_guides_enabled: bool = (
            bool(getattr(config, "ENABLE_SMART_GUIDES", True)) if config is not None else True
        )
        self.polar_tracking_enabled: bool = (
            bool(getattr(config, "ENABLE_POLAR_TRACKING", True)) if config is not None else True
        )
        self.snap_to_grid_enabled: bool = (
            bool(getattr(config, "SNAP_TO_GRID", False)) if config is not None else False
        )
        self.polar_tracker = PolarTracker()
        self.polar_track_guide: PolarTrackGuide | None = None
        self.smart_guides: tuple[EqualSpacingGuide, ...] = ()
        self._polar_guides: dict[tuple[float, float], PolarTrackGuide] = {}

    @staticmethod
    def _curved_endpoint_and_mid_edge_points(wall):
        """Return ``(mid_pt, radial_edge_pts)`` along a curved wall at start, mid, end."""
        mid_pt = arc_wall_point(wall, 0.5)
        edge_pts = []
        hw = float(getattr(wall, "width", 0.0) or 0.0) / 2.0
        if hw > 1e-6:
            cx, cy = wall.arc_center
            for pt in (wall.start, wall.end, mid_pt):
                rx, ry = pt[0] - cx, pt[1] - cy
                r = math.hypot(rx, ry)
                if r > 1e-9:
                    ux, uy = rx / r, ry / r
                    edge_pts.append((pt[0] + ux * hw, pt[1] + uy * hw))
                    edge_pts.append((pt[0] - ux * hw, pt[1] - uy * hw))
        return mid_pt, edge_pts

    def collect_points_of_interest(
            self,
            walls,
            rooms,
            current_wall=None,
            in_progress_points=None,
            polylines=None):
        points = []
        for wall in walls:
            # Add centerline endpoints
            points.extend([wall.start, wall.end])

            if is_curved_wall(wall):
                mid_pt, edge_pts = self._curved_endpoint_and_mid_edge_points(wall)
                points.extend(edge_pts)
                points.append(mid_pt)
            else:
                dx = wall.end[0] - wall.start[0]
                dy = wall.end[1] - wall.start[1]
                length = math.sqrt(dx * dx + dy * dy)

                if length > 0:
                    perp_x = -dy / length
                    perp_y = dx / length
                    offset = wall.width / 2.0

                    # Add edge points at start
                    points.append((wall.start[0] + perp_x * offset,
                                  wall.start[1] + perp_y * offset))
                    points.append((wall.start[0] - perp_x * offset,
                                  wall.start[1] - perp_y * offset))

                    # Add edge points at end
                    points.append((wall.end[0] + perp_x * offset,
                                  wall.end[1] + perp_y * offset))
                    points.append((wall.end[0] - perp_x * offset,
                                  wall.end[1] - perp_y * offset))

                # Add straight midpoint
                mid_x = (wall.start[0] + wall.end[0]) / 2
                mid_y = (wall.start[1] + wall.end[1]) / 2
                points.append((mid_x, mid_y))
            
        for room in rooms:
            points.extend(room.points)
        if current_wall and current_wall.start != current_wall.end:
            points.append(current_wall.start)
        if in_progress_points:
            points.extend(in_progress_points)
        # Add polyline endpoints
        if polylines:
            for poly in polylines:
                points.extend([poly.start, poly.end])
        if self.config and self.config.ENABLE_CENTERLINE_SNAPPING:
            points.extend(self.find_intersections(walls))
        # print(f"Collected points: {points}")
        return points

    def collect_alignment_points(
            self,
            walls,
            rooms,
            in_progress_points=None,
            polylines=None,
            exclude_point=None):
        """Collect centerline vertices for H/V alignment (excluding wall edge thickness offsets)."""
        points = []
        for wall in walls:
            points.extend([wall.start, wall.end])
        for room in rooms:
            points.extend(room.points)
        if in_progress_points:
            points.extend(in_progress_points)
        if polylines:
            for poly in polylines:
                points.extend([poly.start, poly.end])
        if exclude_point is not None:
            ex, ey = exclude_point
            points = [
                (px, py) for (px, py) in points
                if math.hypot(px - ex, py - ey) > 1e-4
            ]
        return points

    def snap_to_points(self, x, y, points, walls):
        best_candidate = (x, y)
        best_dist_sq = self.snap_threshold ** 2
        best_type = "none"

        wall_endpoints = {w.start for w in walls} | {w.end for w in walls}
        wall_midpoints = set()
        edge_points = set()
        for w in walls:
            if is_curved_wall(w):
                mid_pt, curved_edges = self._curved_endpoint_and_mid_edge_points(w)
                wall_midpoints.add(mid_pt)
                edge_points.update(curved_edges)
            elif not getattr(w, 'is_curved', False):
                wall_midpoints.add(((w.start[0] + w.end[0]) / 2.0, (w.start[1] + w.end[1]) / 2.0))
                dx = w.end[0] - w.start[0]
                dy = w.end[1] - w.start[1]
                length = math.hypot(dx, dy)
                if length > 0:
                    perp_x = -dy / length
                    perp_y = dx / length
                    offset = w.width / 2.0
                    edge_points.add((w.start[0] + perp_x * offset, w.start[1] + perp_y * offset))
                    edge_points.add((w.start[0] - perp_x * offset, w.start[1] - perp_y * offset))
                    edge_points.add((w.end[0] + perp_x * offset, w.end[1] + perp_y * offset))
                    edge_points.add((w.end[0] - perp_x * offset, w.end[1] - perp_y * offset))

        for px, py in points:
            d_sq = (x - px) ** 2 + (y - py) ** 2
            if d_sq < best_dist_sq:
                best_candidate = (px, py)
                best_dist_sq = d_sq
                if (px, py) in wall_endpoints:
                    best_type = "endpoint"
                elif (px, py) in wall_midpoints:
                    best_type = "midpoint"
                elif (px, py) in edge_points:
                    best_type = "wall_edge"
                else:
                    best_type = "endpoint"
        return best_candidate, best_type

    def get_wall_edge_lines(self, wall):
        """Calculate the two parallel edge lines for a wall.
        
        Returns a list of tuples: [(edge1_start, edge1_end), (edge2_start, edge2_end)]
        Each edge is a line segment parallel to the wall centerline, offset by half width.
        """
        # Skip curved walls for now
        if getattr(wall, 'is_curved', False):
            return []
        
        dx = wall.end[0] - wall.start[0]
        dy = wall.end[1] - wall.start[1]
        length = math.sqrt(dx * dx + dy * dy)
        
        if length == 0:
            return []
        
        # Unit perpendicular vector (rotated 90 degrees)
        perp_x = -dy / length
        perp_y = dx / length
        
        # Offset by half width for each edge
        offset = wall.width / 2.0
        
        # Edge 1 (left side)
        edge1_start = (wall.start[0] + perp_x * offset, 
                      wall.start[1] + perp_y * offset)
        edge1_end = (wall.end[0] + perp_x * offset, 
                    wall.end[1] + perp_y * offset)
        
        # Edge 2 (right side)
        edge2_start = (wall.start[0] - perp_x * offset, 
                      wall.start[1] - perp_y * offset)
        edge2_end = (wall.end[0] - perp_x * offset, 
                    wall.end[1] - perp_y * offset)
        
        return [(edge1_start, edge1_end), (edge2_start, edge2_end)]

    def closest_point_on_line(self, px, py, line_start, line_end):
        """Find the closest point on a line segment to a given point.
        
        Projects the point onto the line and clamps to the segment bounds.
        """
        x1, y1 = line_start
        x2, y2 = line_end
        
        dx = x2 - x1
        dy = y2 - y1
        
        if dx == 0 and dy == 0:
            return line_start
        
        # Calculate parameter t for the projection
        # t=0 means at line_start, t=1 means at line_end
        t = ((px - x1) * dx + (py - y1) * dy) / (dx * dx + dy * dy)
        
        # Clamp t to [0, 1] to stay within the line segment
        t = max(0, min(1, t))
        
        return (x1 + t * dx, y1 + t * dy)

    def snap_to_wall_edge(self, x, y, walls):
        """Snap to nearby wall edges (faces), including concentric arcs of curved walls.
        
        Finds the closest point on any wall edge line or arc and snaps if within threshold.
        """
        best_point = (x, y)
        best_dist_sq = self.snap_threshold ** 2
        
        for wall in walls:
            if is_curved_wall(wall):
                hw = float(getattr(wall, "width", 0.0) or 0.0) / 2.0
                if hw > 1e-6:
                    for off in (hw, -hw):
                        _, dist, closest = arc_wall_project(wall, (x, y), radial_offset=off)
                        dist_sq = dist * dist
                        if dist_sq < best_dist_sq:
                            best_point = closest
                            best_dist_sq = dist_sq
                continue
            edges = self.get_wall_edge_lines(wall)
            for edge_start, edge_end in edges:
                # Find closest point on this edge line
                closest = self.closest_point_on_line(x, y, edge_start, edge_end)
                dist_sq = (x - closest[0]) ** 2 + (y - closest[1]) ** 2
                
                if dist_sq < best_dist_sq:
                    best_point = closest
                    best_dist_sq = dist_sq
        
        if best_dist_sq < self.snap_threshold ** 2:
            return best_point, "wall_edge"
        return (x, y), "none"

    def snap_to_wall_corners(
        self,
        x: float,
        y: float,
        walls: list,
    ) -> tuple[tuple[float, float], str]:
        """Snap to exact inside/outside mitered wall corner and T/X-junction vertices."""
        segments: list[WallJoinSegment] = []
        for wall in walls or ():
            if is_curved_wall(wall):
                continue
            width = float(getattr(wall, "width", 0.0) or 0.0)
            if width <= 0.0:
                continue
            segments.append(
                WallJoinSegment(
                    wall_id=id(wall),
                    start=(float(wall.start[0]), float(wall.start[1])),
                    end=(float(wall.end[0]), float(wall.end[1])),
                    width=width,
                    level_id=str(getattr(wall, "level_id", "") or ""),
                )
            )
        if len(segments) < 2:
            return (x, y), "none"

        best_point = (x, y)
        best_dist_sq = self.snap_threshold ** 2
        for cx, cy in collect_wall_corner_points(segments):
            dist_sq = (x - cx) ** 2 + (y - cy) ** 2
            if dist_sq < best_dist_sq:
                best_point = (cx, cy)
                best_dist_sq = dist_sq

        if best_dist_sq < self.snap_threshold ** 2:
            return best_point, "wall_corner"
        return (x, y), "none"

    def snap_to_wall_centerline(self, x, y, walls):
        """Snap to nearby wall centerlines.

        Finds the closest point on any wall centerline segment (or arc centerline for curved walls)
        and snaps if within threshold.
        """
        best_point = (x, y)
        best_dist_sq = self.snap_threshold ** 2

        for wall in walls:
            if is_curved_wall(wall):
                _, dist, pt_arc = arc_wall_project(wall, (x, y), radial_offset=0.0)
                dist_sq = dist * dist
                if dist_sq < best_dist_sq:
                    best_point = pt_arc
                    best_dist_sq = dist_sq
            else:
                closest = self.closest_point_on_line(x, y, wall.start, wall.end)
                dist_sq = (x - closest[0]) ** 2 + (y - closest[1]) ** 2
                if dist_sq < best_dist_sq:
                    best_point = closest
                    best_dist_sq = dist_sq

        if best_dist_sq < self.snap_threshold ** 2:
            return best_point, "wall_centerline"
        return (x, y), "none"

    def snap_to_face_flush(self, x, y, base_x, base_y, walls, new_width,
                           max_extension=240.0, direction=None):
        """Snap so a new wall of ``new_width`` sits face-flush with an existing wall.

        For each straight wall parallel to the new wall's direction (or any
        wall when no direction is known yet), the new centerline is offset so
        one of its faces is coplanar with a face of the existing wall, either
        overlapping on the same side ("flush") or touching alongside ("abut").

        ``direction`` (unit vector) overrides the base->cursor direction; use it
        when the wall's orientation is already known (e.g. moving a wall).
        """
        self._face_guides = {}
        best = None
        best_d = self.snap_threshold

        if direction is None:
            bdx, bdy = x - base_x, y - base_y
            blen = math.hypot(bdx, bdy)
            if blen > self.snap_threshold * 2:
                direction = (bdx / blen, bdy / blen)

        for wall in walls:
            if getattr(wall, 'is_curved', False):
                continue
            dx = wall.end[0] - wall.start[0]
            dy = wall.end[1] - wall.start[1]
            length = math.hypot(dx, dy)
            if length < 1e-9:
                continue
            ux, uy = dx / length, dy / length
            if direction is not None:
                # Require the new wall to run (nearly) parallel to this wall.
                if abs(ux * direction[1] - uy * direction[0]) > 0.0872:
                    continue
            nx, ny = -uy, ux

            # Position of the cursor relative to this wall's frame.
            rx, ry = x - wall.start[0], y - wall.start[1]
            along = rx * ux + ry * uy
            if along < -max_extension or along > length + max_extension:
                continue
            across = rx * nx + ry * ny

            for offset, side, kind in face_flush_offsets(wall.width, new_width):
                d = abs(across - offset)
                if d < best_d:
                    best_d = d
                    px = x - (across - offset) * nx
                    py = y - (across - offset) * ny
                    face = side * wall.width / 2.0
                    g0 = (wall.start[0] + nx * face - ux * max_extension,
                          wall.start[1] + ny * face - uy * max_extension)
                    g1 = (wall.end[0] + nx * face + ux * max_extension,
                          wall.end[1] + ny * face + uy * max_extension)
                    best = ((px, py), (g0, g1, kind))

        if best is None:
            return (x, y), "none"
        point, guide = best
        self._face_guides[point] = guide
        return point, "face_flush"

    def snap_face_flush_for_edit(self, x, y, base_x, base_y, walls, width,
                                 direction=None):
        """snap_to_face_flush for editing existing walls; also publishes the
        guide in ``face_flush_guide`` (None when nothing snapped)."""
        pt, kind = self.snap_to_face_flush(
            x, y, base_x, base_y, walls, width, direction=direction)
        self.face_flush_guide = (
            self._face_guides.get(pt) if kind == "face_flush" else None)
        return pt, kind

    def snap_to_axis(self, x, y, base_x, base_y):
        if abs(x - base_x) < self.snap_threshold:
            # print(f"Snapped to vertical axis: ({base_x}, {y})")
            return (base_x, y), "axis"
        if abs(y - base_y) < self.snap_threshold:
            # print(f"Snapped to horizontal axis: ({x}, {base_y})")
            return (x, base_y), "axis"
        return (x, y), "none"

    def snap_to_alignment(self, x, y, points):
        """
        Snap to alignment with any point of interest.
        Returns the point snapped to vertical and/or horizontal alignment.
        If aligned with multiple points, prioritizes the closest alignment.
        Can snap to both axes simultaneously if aligned with 2+ different points.
        """
        vertical_snap_x = None
        vertical_dist = float('inf')
        horizontal_snap_y = None
        horizontal_dist = float('inf')

        for px, py in points:
            # Check vertical alignment (same X - point directly above/below)
            x_diff = abs(x - px)
            if x_diff < self.snap_threshold and x_diff < vertical_dist:
                vertical_snap_x = px
                vertical_dist = x_diff

            # Check horizontal alignment (same Y - point directly left/right)
            y_diff = abs(y - py)
            if y_diff < self.snap_threshold and y_diff < horizontal_dist:
                horizontal_snap_y = py
                horizontal_dist = y_diff

        # Apply both snaps if both found (intersection snap)
        if vertical_snap_x is not None and horizontal_snap_y is not None:
            return (vertical_snap_x, horizontal_snap_y), "alignment_cross"
        elif vertical_snap_x is not None:
            return (vertical_snap_x, y), "alignment_vertical"
        elif horizontal_snap_y is not None:
            return (x, horizontal_snap_y), "alignment_horizontal"

        return (x, y), "none"

    def _sync_allowed_angles_from_config(self) -> float:
        """Refresh ``allowed_angles`` from ``config.SNAP_TO_ANGLE_INCREMENT``."""
        raw_inc = (
            getattr(self.config, "SNAP_TO_ANGLE_INCREMENT", 22.5)
            if self.config is not None
            else 22.5
        )
        try:
            inc = float(raw_inc)
        except (TypeError, ValueError):
            inc = 22.5
        if not math.isfinite(inc) or inc <= 0.0:
            inc = 22.5
        inc = max(1.0, min(90.0, inc))
        if self._last_angle_increment != inc:
            self.allowed_angles = build_allowed_angles(inc)
            self._last_angle_increment = inc
        return inc

    def sync_from_config(self) -> None:
        """Synchronize snap toggles, threshold, and angle increment from ``self.config``."""
        if self.config is None:
            return
        self.snap_enabled = bool(getattr(self.config, "SNAP_ENABLED", self.snap_enabled))
        self.smart_guides_enabled = bool(
            getattr(self.config, "ENABLE_SMART_GUIDES", self.smart_guides_enabled)
        )
        self.polar_tracking_enabled = bool(
            getattr(self.config, "ENABLE_POLAR_TRACKING", self.polar_tracking_enabled)
        )
        self.snap_to_grid_enabled = bool(
            getattr(self.config, "SNAP_TO_GRID", self.snap_to_grid_enabled)
        )
        try:
            self.snap_threshold = float(
                getattr(self.config, "SNAP_THRESHOLD", self.snap_threshold)
            )
        except (TypeError, ValueError):
            pass
        self._sync_allowed_angles_from_config()

    def clear_tracking(self) -> None:
        """Clear acquired polar tracking anchors and active visual smart/polar guides."""
        self.polar_tracker.clear()
        self.polar_track_guide = None
        self._polar_guides.clear()
        self.smart_guides = ()

    def snap_to_polar_tracking(
        self,
        x: float,
        y: float,
        base_x: float,
        base_y: float,
    ) -> tuple[tuple[float, float], str]:
        """Snap to polar tracking rays or two-ray intersections from acquired anchors."""
        self._polar_guides.clear()
        if not self.polar_tracking_enabled:
            return (x, y), "none"
        inc = self._sync_allowed_angles_from_config()
        base_pt = (
            (float(base_x), float(base_y))
            if math.hypot(x - base_x, y - base_y) > 1e-4
            else None
        )
        pt, kind, guide = self.polar_tracker.track_point(
            float(x),
            float(y),
            base_pt,
            inc,
            float(self.snap_threshold),
        )
        if guide is not None:
            self._polar_guides[pt] = guide
        return pt, kind

    def snap_smart_guides(
        self,
        cx: float,
        cy: float,
        width: float,
        height: float,
        peer_bounds: Sequence[Bounds2D],
        tolerance: float | None = None,
        *,
        allow_x: bool = True,
        allow_y: bool = True,
    ) -> SmartGuideSnapResult:
        """Evaluate equal-spacing smart guides against ``peer_bounds`` in inches."""
        if not self.snap_enabled or not self.smart_guides_enabled:
            self.smart_guides = ()
            return SmartGuideSnapResult((cx, cy), False, ())
        tol = float(self.snap_threshold) if tolerance is None else float(tolerance)
        result = compute_equal_spacing_snap(
            cx,
            cy,
            width,
            height,
            peer_bounds,
            tolerance_in=tol,
            allow_x=allow_x,
            allow_y=allow_y,
        )
        self.smart_guides = result.guides
        return result

    def snap_to_angle(self, x, y, base_x, base_y):
        dx, dy = x - base_x, y - base_y
        if dx == 0 and dy == 0:
            return (x, y), "none"
        if self.config is not None:
            inc = self._sync_allowed_angles_from_config()
            tol = min(float(self.angle_tolerance), inc / 2.0)
        else:
            tol = float(self.angle_tolerance)
        current_angle = math.degrees(math.atan2(dy, dx)) % 360.0
        best_angle: float | None = None
        best_diff = tol + 1e-9
        for allowed_angle in self.allowed_angles:
            angle_diff = min(
                (current_angle - allowed_angle) % 360.0,
                (allowed_angle - current_angle) % 360.0,
            )
            if angle_diff <= tol and angle_diff < best_diff:
                best_diff = angle_diff
                best_angle = allowed_angle
        if best_angle is not None:
            rad = math.radians(best_angle)
            dist = math.hypot(dx, dy)
            snapped = (
                base_x + dist * math.cos(rad),
                base_y + dist * math.sin(rad),
            )
            return snapped, "angle"
        return (x, y), "none"

    def snap_to_perpendicular(self, x, y, base_x, base_y, last_wall=None):
        if not (
                self.config and self.config.ENABLE_PERPENDICULAR_SNAPPING and last_wall):
            return (x, y), "none"
        if is_curved_wall(last_wall):
            dx, dy = arc_wall_tangent(last_wall, 1.0)
        else:
            dx = last_wall.end[0] - last_wall.start[0]
            dy = last_wall.end[1] - last_wall.start[1]
        if dx == 0 and dy == 0:
            return (x, y), "none"
        angle = math.degrees(math.atan2(dy, dx)) % 360
        dist = math.sqrt((x - base_x) ** 2 + (y - base_y) ** 2)
        best_pt = None
        best_d = self.snap_threshold
        for offset_deg in (90.0, -90.0):
            rad = math.radians((angle + offset_deg) % 360)
            cand = (base_x + dist * math.cos(rad), base_y + dist * math.sin(rad))
            d = math.hypot(x - cand[0], y - cand[1])
            if d < best_d:
                best_d = d
                best_pt = cand
        if best_pt is not None:
            return best_pt, "perpendicular"
        return (x, y), "none"

    def find_intersections(self, walls):
        intersections = []
        for i, wall1 in enumerate(walls):
            c1 = is_curved_wall(wall1)
            for wall2 in walls[i + 1:]:
                c2 = is_curved_wall(wall2)
                if not c1 and not c2:
                    intersect = self.line_intersection(
                        wall1.start, wall1.end, wall2.start, wall2.end)
                    if intersect:
                        intersections.append(intersect)
                elif c1 and not c2:
                    intersections.extend(line_arc_intersections(wall2.start, wall2.end, wall1))
                elif not c1 and c2:
                    intersections.extend(line_arc_intersections(wall1.start, wall1.end, wall2))
                else:
                    intersections.extend(arc_arc_intersections(wall1, wall2))
        return intersections

    def line_intersection(self, p1, p2, p3, p4):
        x1, y1 = p1
        x2, y2 = p2
        x3, y3 = p3
        x4, y4 = p4
        denom = (x1 - x2) * (y3 - y4) - (y1 - y2) * (x3 - x4)
        if denom == 0:
            return None
        t = ((x1 - x3) * (y3 - y4) - (y1 - y3) * (x3 - x4)) / denom
        u = -((x1 - x2) * (y1 - y3) - (y1 - y2) * (x1 - x3)) / denom
        if 0 <= t <= 1 and 0 <= u <= 1:
            x = x1 + t * (x2 - x1)
            y = y1 + t * (y2 - y1)
            return (x, y)
        return None

    def snap_to_grid(self, x, y, grid_spacing=None, canvas_width=1024, zoom=1.0):
        from .measurement_utils import grid_spacings_inches

        if grid_spacing is not None and float(grid_spacing) > 0.0:
            spacing = float(grid_spacing)
        else:
            spacing = grid_spacings_inches()[0]
        snapped_x = round(x / spacing) * spacing
        snapped_y = round(y / spacing) * spacing
        if self.snap_to_grid_enabled:
            return (snapped_x, snapped_y), "grid"
        if math.hypot(x - snapped_x, y - snapped_y) <= self.snap_threshold:
            return (snapped_x, snapped_y), "grid"
        return (x, y), "none"

    def snap_to_distance(self, x, y, base_x, base_y,
                         distance_increment=None):
        if distance_increment is None:
            distance_increment = (
                float(getattr(self.config, "WALL_LENGTH_SNAP_INCREMENT", 0.25) or 0.25)
                if self.config else 0.25
            )
        dx = x - base_x
        dy = y - base_y
        current_dist = math.sqrt(dx ** 2 + dy ** 2)
        if distance_increment <= 0:
            return (x, y), "none"
        target_dist = round(
            current_dist / distance_increment) * distance_increment
        if abs(current_dist - target_dist) < self.snap_threshold:
            angle = math.atan2(dy, dx)
            snapped = (
                base_x +
                target_dist *
                math.cos(angle),
                base_y +
                target_dist *
                math.sin(angle))
            # print(f"Snapped to distance {target_dist}: {snapped}")
            return snapped, "distance"
        return (x, y), "none"

    def quantize_wall_length(
            self,
            base_x: float,
            base_y: float,
            target_x: float,
            target_y: float,
            apply_near_foot_auto: bool = True):
        """Quantize the distance from (base_x, base_y) to (target_x, target_y) along its angle.

        Applies ``WALL_LENGTH_SNAP_INCREMENT`` (default 0.25") when snapping is enabled,
        and checks ``WALL_NEAR_FOOT_TOLERANCE`` (default 0.5") for proximity to a whole
        major unit (12" in imperial, 1 m in metric). When
        ``WALL_NEAR_FOOT_BEHAVIOR == "auto"`` and ``apply_near_foot_auto`` is True,
        lengths within the tolerance of a whole major unit (>= 1 major unit)
        automatically snap to that value.

        Returns:
            tuple: ((qx, qy), final_length, near_foot_info)
            where ``near_foot_info`` is ``None`` or a dict
            ``{"nearest_foot": float, "raw_length": float, "snapped_length": float,
            "auto_applied": bool}``.
        """
        dx = target_x - base_x
        dy = target_y - base_y
        raw_len = math.hypot(dx, dy)
        if raw_len <= 1e-6:
            return (target_x, target_y), 0.0, None

        angle = math.atan2(dy, dx)
        inc = float(getattr(self.config, "WALL_LENGTH_SNAP_INCREMENT", 0.25) or 0.0) if self.config else 0.25
        if self.snap_enabled and inc > 0:
            snapped_len = round(raw_len / inc) * inc
            if snapped_len <= 0 and raw_len > 0:
                snapped_len = inc
        else:
            snapped_len = raw_len

        tol = float(getattr(self.config, "WALL_NEAR_FOOT_TOLERANCE", 0.5) or 0.0) if self.config else 0.5
        behavior = getattr(self.config, "WALL_NEAR_FOOT_BEHAVIOR", "auto") if self.config else "auto"

        major_step = major_unit_inches()
        nearest_foot = round(raw_len / major_step) * major_step
        is_near_foot = (
            nearest_foot >= major_step and
            tol > 0 and
            (abs(raw_len - nearest_foot) <= tol or abs(snapped_len - nearest_foot) <= tol)
        )

        near_foot_info = None
        if is_near_foot and behavior in ("auto", "prompt"):
            if behavior == "auto" and apply_near_foot_auto:
                final_len = nearest_foot
                near_foot_info = {
                    "nearest_foot": nearest_foot,
                    "raw_length": raw_len,
                    "snapped_length": snapped_len,
                    "auto_applied": abs(snapped_len - nearest_foot) > 1e-4 or abs(raw_len - nearest_foot) > 1e-4,
                }
            else:
                final_len = snapped_len
                if abs(final_len - nearest_foot) > 1e-4:
                    near_foot_info = {
                        "nearest_foot": nearest_foot,
                        "raw_length": raw_len,
                        "snapped_length": snapped_len,
                        "auto_applied": False,
                    }
        else:
            final_len = snapped_len

        qx = base_x + final_len * math.cos(angle)
        qy = base_y + final_len * math.sin(angle)
        return (qx, qy), final_len, near_foot_info

    def snap_to_tangent(self, x, y, curve_center, radius):
        if not (self.config and self.config.ALLOW_CURVED_WALLS):
            return (x, y), "none"
        dx = x - curve_center[0]
        dy = y - curve_center[1]
        dist = math.sqrt(dx ** 2 + dy ** 2)
        if abs(dist - radius) < self.snap_threshold:
            angle = math.atan2(dy, dx)
            snapped = (
                curve_center[0] +
                radius *
                math.cos(angle),
                curve_center[1] +
                radius *
                math.sin(angle))
            # print(f"Snapped to tangent: {snapped}")
            return snapped, "tangent"
        return (x, y), "none"

    def snap_to_arc_tangent(self, x, y, base_x, base_y, walls, last_wall=None):
        """Snap to true tangent points on curved walls from ``(base_x, base_y)`` or tangent continuations off curved wall ends."""
        self._tangent_guides = {}
        if math.hypot(base_x - x, base_y - y) < 1e-6:
            return (x, y), "none"

        base = (base_x, base_y)
        best_pt = None
        best_guide = None
        best_dist = self.snap_threshold

        wall_pool = list(walls or [])
        if last_wall is not None and last_wall not in wall_pool:
            wall_pool.append(last_wall)

        for wall in wall_pool:
            if not is_curved_wall(wall):
                continue
            for pt, _kind in tangent_points_from_point(base, wall, include_faces=True):
                d = math.hypot(x - pt[0], y - pt[1])
                if d < best_dist:
                    best_dist = d
                    best_pt = pt
                    best_guide = (base, pt, "tangent_point")

            cont = tangent_continuation_snap((x, y), base, wall, best_dist)
            if cont is not None:
                c_pt, c_seg = cont
                d = math.hypot(x - c_pt[0], y - c_pt[1])
                if d < best_dist:
                    best_dist = d
                    best_pt = c_pt
                    best_guide = (c_seg[0], c_seg[1], "tangent_continue")

        if best_pt is not None:
            self._tangent_guides[best_pt] = best_guide
            return best_pt, "tangent"
        return (x, y), "none"

    @staticmethod
    def _ray_segment_intersection(
        base_x: float,
        base_y: float,
        ux: float,
        uy: float,
        p1: tuple[float, float],
        p2: tuple[float, float],
    ) -> tuple[float, float, tuple[float, float]] | None:
        """Intersect ray ``base + t * u`` (``t > 0``) with segment ``p1 -> p2`` in inches."""
        wx = p2[0] - p1[0]
        wy = p2[1] - p1[1]
        wlen = math.hypot(wx, wy)
        if wlen <= 1e-9:
            return None
        denom = ux * wy - uy * wx
        if abs(denom) <= 1e-6 * wlen:
            return None
        rx = p1[0] - base_x
        ry = p1[1] - base_y
        t = (rx * wy - ry * wx) / denom
        s = (rx * uy - ry * ux) / denom
        if t <= 1e-4 or s < -1e-6 or s > 1.0 + 1e-6:
            return None
        s = max(0.0, min(1.0, s))
        return (t, s, (base_x + t * ux, base_y + t * uy))

    @staticmethod
    def _ray_arc_intersections(
        base_x: float,
        base_y: float,
        ux: float,
        uy: float,
        wall: object,
        radial_offset: float = 0.0,
    ) -> list[tuple[float, tuple[float, float]]]:
        """Intersect ray ``base + t * u`` (``t > 0``) with a curved wall arc in inches."""
        params = arc_wall_params(wall)
        if params is None:
            return []
        cx, cy, radius, start_angle, span = params
        r = radius + radial_offset
        if r <= 1e-6:
            return []
        ox = base_x - cx
        oy = base_y - cy
        b = ox * ux + oy * uy
        c = ox * ox + oy * oy - r * r
        disc = b * b - c
        if disc < 0.0:
            return []
        sqrt_disc = math.sqrt(disc)
        hits: list[tuple[float, tuple[float, float]]] = []
        candidates = (-b - sqrt_disc, -b + sqrt_disc) if sqrt_disc > 1e-9 else (-b,)
        for t in candidates:
            if t <= 1e-4:
                continue
            ix = base_x + t * ux
            iy = base_y + t * uy
            if angle_in_arc(math.atan2(iy - cy, ix - cx), start_angle, span):
                hits.append((t, (ix, iy)))
        return hits

    def snap_ray_to_walls(
        self,
        base_x: float,
        base_y: float,
        ux: float,
        uy: float,
        t_cursor: float,
        walls: list,
    ) -> tuple[tuple[float, float], str] | None:
        """Intersect a snapped ray ``base + t * (ux, uy)`` with nearby target walls.

        Args:
            base_x: Ray origin X in inches.
            base_y: Ray origin Y in inches.
            ux: Unit ray direction X component.
            uy: Unit ray direction Y component.
            t_cursor: Cursor distance projected onto the ray in inches.
            walls: Candidate straight or curved walls to intersect.

        Returns:
            ``((x, y), snap_type)`` where ``snap_type`` is ``"midpoint"``,
            ``"wall_centerline"``, or ``"wall_edge"``, or ``None`` if no wall is within
            snap range along the ray.
        """
        if t_cursor <= 1e-4 or not walls:
            return None

        ray_x = base_x + t_cursor * ux
        ray_y = base_y + t_cursor * uy
        max_dt = self.snap_threshold * 3.0

        def _min_ray_distance(wall: object) -> tuple[float, float]:
            hw = float(getattr(wall, "width", 0.0) or 0.0) / 2.0
            if is_curved_wall(wall):
                _, base_dist, _ = arc_wall_project(wall, (base_x, base_y), radial_offset=0.0)
            else:
                closest_base = self.closest_point_on_line(
                    base_x, base_y, wall.start, wall.end
                )
                base_dist = math.hypot(base_x - closest_base[0], base_y - closest_base[1])
            # Ignore intersections inside the starting wall's own thickness near t=0.
            min_t = (hw + 1e-3) if base_dist <= hw + 1e-3 else 1e-4
            return min_t, hw

        best_cl: tuple[float, tuple[float, float], str] | None = None
        for wall in walls:
            min_t, _ = _min_ray_distance(wall)
            if is_curved_wall(wall):
                _, dist_ray, _ = arc_wall_project(wall, (ray_x, ray_y), radial_offset=0.0)
                if dist_ray > self.snap_threshold:
                    continue
                mid_pt = arc_wall_point(wall, 0.5)
                for t, hit_pt in self._ray_arc_intersections(
                    base_x, base_y, ux, uy, wall, radial_offset=0.0
                ):
                    dt = abs(t - t_cursor)
                    if t <= min_t or dt > max_dt:
                        continue
                    kind = (
                        "midpoint"
                        if math.hypot(hit_pt[0] - mid_pt[0], hit_pt[1] - mid_pt[1]) <= 1e-3
                        else "wall_centerline"
                    )
                    if best_cl is None or dt < best_cl[0]:
                        best_cl = (dt, hit_pt, kind)
            else:
                closest_ray = self.closest_point_on_line(
                    ray_x, ray_y, wall.start, wall.end
                )
                dist_ray = math.hypot(ray_x - closest_ray[0], ray_y - closest_ray[1])
                if dist_ray > self.snap_threshold:
                    continue
                hit = self._ray_segment_intersection(
                    base_x, base_y, ux, uy, wall.start, wall.end
                )
                if hit is None:
                    continue
                t, _, hit_pt = hit
                dt = abs(t - t_cursor)
                if t <= min_t or dt > max_dt:
                    continue
                mid_x = (wall.start[0] + wall.end[0]) / 2.0
                mid_y = (wall.start[1] + wall.end[1]) / 2.0
                kind = (
                    "midpoint"
                    if math.hypot(hit_pt[0] - mid_x, hit_pt[1] - mid_y) <= 1e-3
                    else "wall_centerline"
                )
                if best_cl is None or dt < best_cl[0]:
                    best_cl = (dt, hit_pt, kind)

        if best_cl is not None:
            return (best_cl[1], best_cl[2])

        best_edge: tuple[float, tuple[float, float]] | None = None
        for wall in walls:
            min_t, hw = _min_ray_distance(wall)
            if is_curved_wall(wall):
                if hw <= 1e-6:
                    continue
                for off in (hw, -hw):
                    _, dist_ray, _ = arc_wall_project(wall, (ray_x, ray_y), radial_offset=off)
                    if dist_ray > self.snap_threshold:
                        continue
                    for t, hit_pt in self._ray_arc_intersections(
                        base_x, base_y, ux, uy, wall, radial_offset=off
                    ):
                        dt = abs(t - t_cursor)
                        if t <= min_t or dt > max_dt:
                            continue
                        if best_edge is None or dt < best_edge[0]:
                            best_edge = (dt, hit_pt)
            else:
                for edge_start, edge_end in self.get_wall_edge_lines(wall):
                    closest_ray = self.closest_point_on_line(
                        ray_x, ray_y, edge_start, edge_end
                    )
                    dist_ray = math.hypot(ray_x - closest_ray[0], ray_y - closest_ray[1])
                    if dist_ray > self.snap_threshold:
                        continue
                    hit = self._ray_segment_intersection(
                        base_x, base_y, ux, uy, edge_start, edge_end
                    )
                    if hit is None:
                        continue
                    t, _, hit_pt = hit
                    dt = abs(t - t_cursor)
                    if t <= min_t or dt > max_dt:
                        continue
                    if best_edge is None or dt < best_edge[0]:
                        best_edge = (dt, hit_pt)

        if best_edge is not None:
            return (best_edge[1], "wall_edge")
        return None

    def snap_point(
            self,
            x,
            y,
            base_x,
            base_y,
            walls,
            rooms,
            current_wall=None,
            in_progress_points=None,
            last_wall=None,
            canvas_width=1024,
            zoom=1.0,
            polylines=None,
            new_wall_width=None,
            wall_direction=None):
        self.face_flush_guide = None
        self.tangent_guide = None
        self.polar_track_guide = None
        if not self.snap_enabled:
            print("Snapping disabled")
            return (x, y), "none"

        # print(f"Snapping point ({x}, {y}) from base ({base_x}, {base_y}), zoom: {zoom}, canvas_width: {canvas_width}")
        points = self.collect_points_of_interest(
            walls, rooms, current_wall, in_progress_points, polylines)
        alignment_points = self.collect_alignment_points(
            walls, rooms, in_progress_points, polylines,
            exclude_point=(base_x, base_y) if current_wall is not None else None)
        candidates = [
            self.snap_to_points(x, y, points, walls),  # Endpoint/midpoint
            self.snap_to_wall_corners(x, y, walls),  # Exact mitered wall corners
            self.snap_to_wall_centerline(x, y, walls),  # Snap to wall centerline
            (self.snap_to_face_flush(x, y, base_x, base_y, walls, new_wall_width,
                                     direction=wall_direction)
             if new_wall_width else self.snap_to_wall_edge(x, y, walls)),
            self.snap_to_wall_edge(x, y, walls),  # Wall outer/inner face edge
            # Multi-direction alignment with any centerline point
            self.snap_to_alignment(x, y, alignment_points),
            self.snap_to_angle(x, y, base_x, base_y),    # Angle
            self.snap_to_axis(x, y, base_x, base_y),
            self.snap_to_perpendicular(x, y, base_x, base_y, last_wall),
            self.snap_to_distance(x, y, base_x, base_y),
            self.snap_to_arc_tangent(x, y, base_x, base_y, walls, last_wall=last_wall),
        ]
        if self.snap_to_grid_enabled:
            candidates.append(self.snap_to_grid(x, y))
        if self.polar_tracking_enabled:
            candidates.append(self.snap_to_polar_tracking(x, y, base_x, base_y))

        # Define priority: lower number means higher priority.
        priority_map = self.SNAP_PRIORITY
        valid_candidates = []
        for (snap_candidate, snap_type) in candidates:
            dist = math.sqrt(
                (x - snap_candidate[0])**2 + (y - snap_candidate[1])**2)
            # print(f"Candidate: ({snap_candidate[0]}, {snap_candidate[1]}), type: {snap_type}, distance: {dist}")
            if snap_type != "none" and (dist <= self.snap_threshold or snap_type == "grid"):
                valid_candidates.append(
                    (snap_candidate,
                     snap_type,
                     dist,
                     priority_map.get(
                         snap_type,
                         100)))

        if valid_candidates:
            # sort by priority then distance
            valid_candidates.sort(key=lambda item: (item[3], item[2]))
            best_candidate, best_type, best_dist, _ = valid_candidates[0]
            wall_snap_types = ("wall_centerline", "wall_edge", "midpoint")
            if best_type in wall_snap_types and math.hypot(x - base_x, y - base_y) > 1e-4:
                dir_cands = [
                    item for item in valid_candidates
                    if item[1] in ("angle", "axis", "perpendicular")
                ]
                if dir_cands:
                    dir_pt = dir_cands[0][0]
                    dx_r = dir_pt[0] - base_x
                    dy_r = dir_pt[1] - base_y
                    rlen = math.hypot(dx_r, dy_r)
                    if rlen > 1e-6:
                        ux, uy = dx_r / rlen, dy_r / rlen
                        keep_midpoint = False
                        if best_type == "midpoint":
                            vx = best_candidate[0] - base_x
                            vy = best_candidate[1] - base_y
                            along = vx * ux + vy * uy
                            perp_dist = abs(vx * (-uy) + vy * ux)
                            if perp_dist <= 1e-3 and along > 1e-4:
                                keep_midpoint = True
                        if not keep_midpoint:
                            t_cursor = (x - base_x) * ux + (y - base_y) * uy
                            ray_hit = self.snap_ray_to_walls(
                                base_x, base_y, ux, uy, t_cursor, walls
                            )
                            if ray_hit is not None:
                                best_candidate, best_type = ray_hit
        else:
            best_candidate, best_type = (x, y), "none"

        if best_type == "face_flush":
            self.face_flush_guide = self._face_guides.get(best_candidate)
        elif best_type == "tangent":
            self.tangent_guide = self._tangent_guides.get(best_candidate)
        elif best_type in ("polar_intersect", "polar_track"):
            self.polar_track_guide = self._polar_guides.get(best_candidate)
        elif all((
            best_type in ("angle", "axis"),
            self.polar_tracking_enabled,
            math.hypot(best_candidate[0] - base_x, best_candidate[1] - base_y) > 1e-4,
        )):
            dx_a = best_candidate[0] - base_x
            dy_a = best_candidate[1] - base_y
            dist_a = math.hypot(dx_a, dy_a)
            ang_deg = math.degrees(math.atan2(dy_a, dx_a)) % 360.0
            ux_a, uy_a = dx_a / dist_a, dy_a / dist_a
            self.polar_track_guide = PolarTrackGuide(
                anchor=(float(base_x), float(base_y)),
                target=best_candidate,
                ray_end=(
                    best_candidate[0] + ux_a * 120.0,
                    best_candidate[1] + uy_a * 120.0,
                ),
                angle_deg=ang_deg,
                distance_in=dist_a,
                kind="polar",
            )

        if best_type in ("endpoint", "wall_corner", "midpoint") and self.polar_tracking_enabled:
            self.polar_tracker.acquire_point(best_candidate)

        # print(f"Final snap: {best_candidate}, type: {best_type}")
        return best_candidate, best_type
