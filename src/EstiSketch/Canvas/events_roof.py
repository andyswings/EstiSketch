"""
Roof event handlers for EstiSketch canvas.

This mixin provides methods for marking walls as roof edges (eave/gable)
and generating roof geometry from marked walls.
"""
import math
from typing import List, Optional, Tuple

from ..geometry.arc_wall import arc_wall_params
from ..geometry.shed_roof import (
    ShedRoofGeometry,
    choose_default_shed_eave_edge,
    clean_footprint_polygon,
    compute_shed_roof_geometry,
    detect_abutting_footprint_edges,
    detect_blocking_footprint_edges,
)
from ..roof_components import Roof, RoofEdge, RoofLine




class CanvasRoofEventsMixin:
    """Mixin for roof-related canvas events and operations."""

    def get_walls_marked_for_roof(self) -> dict:
        """
        Get all walls currently marked as roof edges.
        Returns dict mapping wall_identifier -> edge_type ("eave" or "gable").
        """
        if not hasattr(self, '_roof_edge_markings'):
            self._roof_edge_markings = {}
        return self._roof_edge_markings

    def _emit_tool_state_changed(self) -> None:
        """Emit ``tool-state-changed`` when the host canvas exposes GObject signals."""
        emit_fn = getattr(self, "emit", None)
        if callable(emit_fn):
            emit_fn("tool-state-changed")

    def mark_walls_as_eave(self, walls: Optional[list] = None):
        """
        Mark selected walls as eave edges for roof generation.
        If walls parameter is None, uses currently selected walls.
        """
        if walls is None:
            walls = [item["object"] for item in self.selected_items 
                     if item["type"] == "wall"]
        
        if not walls:
            print("No walls selected to mark as eave")
            return
        
        markings = self.get_walls_marked_for_roof()
        for wall in walls:
            markings[wall.identifier] = "eave"
        
        self._emit_tool_state_changed()
        self.queue_draw()
        print(f"Marked {len(walls)} wall(s) as eave")

    def mark_walls_as_gable(self, walls: Optional[list] = None):
        """
        Mark selected walls as gable edges for roof generation.
        If walls parameter is None, uses currently selected walls.
        """
        if walls is None:
            walls = [item["object"] for item in self.selected_items 
                     if item["type"] == "wall"]
        
        if not walls:
            print("No walls selected to mark as gable")
            return
        
        markings = self.get_walls_marked_for_roof()
        for wall in walls:
            markings[wall.identifier] = "gable"
        
        self._emit_tool_state_changed()
        self.queue_draw()
        print(f"Marked {len(walls)} wall(s) as gable")

    def clear_roof_markings(self):
        """Clear all roof edge markings."""
        self._roof_edge_markings = {}
        self._emit_tool_state_changed()
        self.queue_draw()

    def get_wall_by_identifier(self, identifier: str):
        """Find a wall by its identifier."""
        for wall_set in getattr(self, 'wall_sets', []):
            for wall in wall_set:
                if wall.identifier == identifier:
                    return wall
        return None

    def get_all_walls(self) -> list:
        """Return a flat list of all walls from all wall sets."""
        walls = []
        for wall_set in getattr(self, 'wall_sets', []):
            walls.extend(wall_set)
        return walls

    def validate_roof_configuration(self) -> Tuple[bool, str, str]:
        """
        Validate current roof markings for roof generation.
        Returns (is_valid, roof_type, error_message).
        
        Enhanced to support complex roof shapes:
        - Supports 3+ walls forming a closed loop
        - Handles non-90° corners
        - Allows asymmetric gable placement
        """
        markings = self.get_walls_marked_for_roof()
        
        if not markings:
            return False, "", "No walls marked for roof. Mark walls as eave or gable first."
        
        # Get marked walls
        eave_ids = [wid for wid, etype in markings.items() if etype == "eave"]
        gable_ids = [wid for wid, etype in markings.items() if etype == "gable"]
        tie_in_ids = [wid for wid, etype in markings.items() if etype == "tie_in"]

        marked_entries = [
            (wid, etype, self.get_wall_by_identifier(wid))
            for wid, etype in markings.items()
        ]
        curved_entries = [
            (wid, etype, w)
            for wid, etype, w in marked_entries
            if w and getattr(w, "is_curved", False)
        ]
        if curved_entries:
            if len(curved_entries) == 1 and curved_entries[0][1] == "eave":
                other_entries = [
                    (wid, etype, w)
                    for wid, etype, w in marked_entries
                    if wid != curved_entries[0][0]
                ]
                one_straight_tie = (
                    len(other_entries) == 1 and (
                        other_entries[0][1] in ("tie_in", "gable")
                    ) and not getattr(other_entries[0][2], "is_curved", False)
                )
                if (len(marked_entries) == 1 or one_straight_tie) and (
                    arc_wall_params(curved_entries[0][2]) is not None
                ):
                    return True, "hip", ""
            return (
                False,
                "",
                "Curved walls are only supported as a standalone eave or with one straight tie-in wall. "
                f"Wall: {curved_entries[0][0]}",
            )

        total_marked = len(eave_ids) + len(gable_ids) + len(tie_in_ids)

        # Need at least 3 walls to form a roof
        if total_marked < 3:
            return False, "", f"Need at least 3 walls for a roof. Currently marked: {total_marked}"

        # Check that walls form a closed loop
        if not self._walls_form_closed_loop(list(markings.keys())):
            return False, "", "Marked walls must form a closed loop (connected polygon)"

        # Determine roof type
        if len(gable_ids) == 0 and len(eave_ids) >= 3 and len(tie_in_ids) == 0:
            # All eaves - hip roof (works for any polygon)
            return True, "hip", ""
        elif len(eave_ids) == 1 and total_marked >= 3:
            # Single low eave + tie-in / gable edges - single-pitch shed roof
            return True, "shed", ""
        elif (len(gable_ids) + len(tie_in_ids)) >= 1 and len(eave_ids) >= 2:
            # Mixed gable/eave - hybrid roof
            return True, "gable", ""
        elif len(gable_ids) >= 3 and len(eave_ids) == 0:
            # All gables - would need special handling (future)
            return False, "", "All gables (no eaves) - not yet supported"
        else:
            return False, "", f"Invalid configuration: {len(eave_ids)} eaves, {len(gable_ids)} gables"

    def _walls_form_closed_loop(self, wall_ids: List[str]) -> bool:
        """
        Verify that the given walls form a closed polygon loop.
        Returns True if walls connect end-to-end and form a closed shape.
        """
        walls = [self.get_wall_by_identifier(wid) for wid in wall_ids]
        walls = [w for w in walls if w is not None]  # Filter out None
        
        if len(walls) < 3:
            return False
        
        # Try to order walls into a connected loop
        segments = [(w.start, w.end) for w in walls]
        ordered = self._order_segments_into_loop(segments)
        
        # Check if we got all segments and it's closed
        if len(ordered) != len(segments):
            return False
        
        # Check if last segment connects back to first
        return self._points_close(ordered[-1][1], ordered[0][0], 0.5)

    def _get_wall_midpoint(self, wall) -> Tuple[float, float]:
        """Get the midpoint of a wall."""
        return (
            (wall.start[0] + wall.end[0]) / 2,
            (wall.start[1] + wall.end[1]) / 2
        )

    def _get_wall_length(self, wall) -> float:
        """Get the length of a wall."""
        dx = wall.end[0] - wall.start[0]
        dy = wall.end[1] - wall.start[1]
        return math.sqrt(dx * dx + dy * dy)

    def _normalize(self, vector: Tuple[float, float]) -> Tuple[float, float]:
        """Normalize a 2D vector to unit length."""
        vx, vy = vector
        length = math.sqrt(vx * vx + vy * vy)
        if length > 0:
            return (vx / length, vy / length)
        return (0, 0)

    def get_wall_top_elevations(self, wall) -> Tuple[float, float]:
        """
        Calculate the top elevation at start and end of a wall including level elevation.
        Returns (z_start, z_end) in inches.
        """
        base = 0.0
        layer_id = getattr(wall, 'layer_id', None)
        if layer_id and hasattr(self, 'get_layer_by_id'):
            layer = self.get_layer_by_id(layer_id)
            if layer and hasattr(layer, 'level_id') and hasattr(self, 'levels'):
                level = next((l for l in self.levels if l.id == layer.level_id), None)
                if level and hasattr(level, 'elevation'):
                    base = float(level.elevation or 0.0)

        h_start = float(getattr(wall, 'height', 96.0) or 96.0)
        h_end = float(getattr(wall, 'height_at_end', h_start) or h_start)
        return (base + h_start, base + h_end)

    def _get_wall_base_elevation(self, wall) -> float:
        """Return the base elevation (inches) of ``wall``'s level, or ``0.0``."""
        layer_id = getattr(wall, 'layer_id', None)
        if layer_id and hasattr(self, 'get_layer_by_id'):
            layer = self.get_layer_by_id(layer_id)
            if layer and hasattr(layer, 'level_id') and hasattr(self, 'levels'):
                level = next((lv for lv in self.levels if lv.id == layer.level_id), None)
                if level and hasattr(level, 'elevation'):
                    return float(level.elevation or 0.0)
        return 0.0

    def _find_abutting_taller_wall_ids(self, candidate_walls: list) -> set[str]:
        """Return identifiers of ``candidate_walls`` that abut a collinear taller wall."""
        all_project_walls: list = []
        seen_ids: set[int] = set()
        for ws in getattr(self, 'wall_sets', []):
            for w in ws:
                if id(w) not in seen_ids:
                    seen_ids.add(id(w))
                    all_project_walls.append(w)
        for w in getattr(self, 'walls', []):
            if id(w) not in seen_ids:
                seen_ids.add(id(w))
                all_project_walls.append(w)

        abutting: set[str] = set()
        for pw in candidate_walls:
            if getattr(pw, 'is_curved', False) or getattr(pw, 'symbolic', False):
                continue
            p_top = max(self.get_wall_top_elevations(pw))
            ax, ay = float(pw.start[0]), float(pw.start[1])
            wdx = float(pw.end[0]) - ax
            wdy = float(pw.end[1]) - ay
            wlen = math.hypot(wdx, wdy)
            if wlen < 1.0:
                continue
            wux, wuy = wdx / wlen, wdy / wlen
            pw_width = float(getattr(pw, 'width', 6.0) or 6.0)

            for ow in all_project_walls:
                if ow is pw or getattr(ow, 'is_curved', False) or getattr(ow, 'symbolic', False):
                    continue
                o_base = self._get_wall_base_elevation(ow)
                o_top = max(self.get_wall_top_elevations(ow))
                if o_top <= p_top + 12.0 or o_base > p_top + 24.0:
                    continue
                odx = float(ow.end[0]) - float(ow.start[0])
                ody = float(ow.end[1]) - float(ow.start[1])
                olen = math.hypot(odx, ody)
                if olen < 1.0:
                    continue
                if abs((odx / olen) * wux + (ody / olen) * wuy) < 0.98:
                    continue
                ow_width = float(getattr(ow, 'width', 6.0) or 6.0)
                perp = abs((float(ow.start[0]) - ax) * (-wuy) + (float(ow.start[1]) - ay) * wux)
                if perp > max(pw_width, ow_width) + 2.0:
                    continue
                p0 = (float(ow.start[0]) - ax) * wux + (float(ow.start[1]) - ay) * wuy
                p1 = (float(ow.end[0]) - ax) * wux + (float(ow.end[1]) - ay) * wuy
                if min(wlen, max(p0, p1)) - max(0.0, min(p0, p1)) >= 12.0:
                    wid = getattr(pw, 'identifier', '')
                    if wid:
                        abutting.add(wid)
                    break
        return abutting

    def _get_level_elevation(self, level_id: str) -> float:
        """Return base elevation (inches) for ``level_id``, or ``0.0``."""
        if not level_id:
            return 0.0
        for lvl in getattr(self, "levels", []):
            if getattr(lvl, "id", "") == level_id:
                return float(getattr(lvl, "elevation", 0.0) or 0.0)
        return 0.0

    def _detect_shed_blocking_edges(
        self,
        footprint: list[tuple[float, float]],
        eave_idx: int,
        z_eave: float,
        pitch_rise: float,
        pitch_run: float,
        overhang: float,
        exclude_roof: Optional[Roof] = None,
    ) -> set[int]:
        """Return footprint edge indices blocked by a wall or gable infill above the shed plane."""
        gable_peak_by_wid: dict[str, float] = {}
        for other in getattr(self, "roofs", []):
            if other is exclude_roof:
                continue
            r_run = float(getattr(other, "pitch_run", 12.0) or 12.0)
            r_slope = float(getattr(other, "pitch_rise", 0.0) or 0.0) / r_run
            factor = 1.0 if getattr(other, "roof_type", "") == "shed" else 0.5
            for edge in getattr(other, "edges", []) or []:
                if getattr(edge, "edge_type", "") != "gable":
                    continue
                wid = getattr(edge, "wall_identifier", "") or ""
                if not wid:
                    continue
                w = self.get_wall_by_identifier(wid)
                if w is None:
                    continue
                w_len = math.hypot(
                    float(w.end[0]) - float(w.start[0]),
                    float(w.end[1]) - float(w.start[1]),
                )
                w_top = max(self.get_wall_top_elevations(w))
                peak_z = w_top + factor * w_len * r_slope
                if peak_z > gable_peak_by_wid.get(wid, -1e9):
                    gable_peak_by_wid[wid] = peak_z

        def _wall_top_with_gable(wall: object) -> float:
            w_top = max(self.get_wall_top_elevations(wall))
            wid = getattr(wall, "identifier", "") or ""
            return max(w_top, gable_peak_by_wid.get(wid, -1e9))

        return detect_blocking_footprint_edges(
            footprint,
            self.get_all_walls(),
            eave_edge_index=eave_idx,
            z_eave=z_eave,
            pitch_rise=pitch_rise,
            pitch_run=pitch_run,
            overhang=overhang,
            wall_base_lookup=self._get_wall_base_elevation,
            wall_top_lookup=_wall_top_with_gable,
        )

    def _calculate_gable_roof_geometry(self, eave_walls, gable_walls, overhang: float, ratio: float = 0.5):
        """
        Calculate ridge line for a gable roof.
        
        The ridge runs parallel to the eave walls at the specified ratio across the span (default 0.5).
        Ridge endpoints extend beyond gable walls by the overhang distance.
        Supports rectangular, L-shaped, T-shaped, and complex footprints.
        """
        if len(eave_walls) == 2 and len(gable_walls) == 2:
            e1_wall = eave_walls[0]
            from ..geometry.roof_topology import distance_point_to_segment
            ridge_pts = []
            for g_wall in gable_walls[:2]:
                d_start = distance_point_to_segment(g_wall.start, e1_wall.start, e1_wall.end)[0]
                d_end = distance_point_to_segment(g_wall.end, e1_wall.start, e1_wall.end)[0]
                if d_start <= d_end:
                    p_from, p_to = g_wall.start, g_wall.end
                else:
                    p_from, p_to = g_wall.end, g_wall.start
                r_pt = (p_from[0] + ratio * (p_to[0] - p_from[0]), p_from[1] + ratio * (p_to[1] - p_from[1]))
                ridge_pts.append(r_pt)
            
            if len(ridge_pts) < 2:
                gable1_mid = self._get_wall_midpoint(gable_walls[0])
                gable2_mid = self._get_wall_midpoint(gable_walls[1])
                ridge_pts = [gable1_mid, gable2_mid]

            # Calculate ridge direction vector
            ridge_dx = ridge_pts[1][0] - ridge_pts[0][0]
            ridge_dy = ridge_pts[1][1] - ridge_pts[0][1]
            ridge_len = math.sqrt(ridge_dx * ridge_dx + ridge_dy * ridge_dy)
            
            if ridge_len > 0:
                ridge_ux = ridge_dx / ridge_len
                ridge_uy = ridge_dy / ridge_len
                gw0_w = float(getattr(gable_walls[0], 'width', 0.0) or 0.0)
                gw1_w = float(getattr(gable_walls[1], 'width', 0.0) or 0.0)
                ridge_start = (ridge_pts[0][0] - ridge_ux * (overhang + 0.5 * gw0_w), 
                              ridge_pts[0][1] - ridge_uy * (overhang + 0.5 * gw0_w))
                ridge_end = (ridge_pts[1][0] + ridge_ux * (overhang + 0.5 * gw1_w), 
                            ridge_pts[1][1] + ridge_uy * (overhang + 0.5 * gw1_w))
            else:
                ridge_start = ridge_pts[0]
                ridge_end = ridge_pts[1]
            
            ridge_lines = [(ridge_start, ridge_end)]
            hip_lines = []
            valley_lines = []
            return ridge_lines, hip_lines, valley_lines

        # Complex gable / hybrid roof (e.g. L-shape, T-shape)
        all_walls = eave_walls + gable_walls
        markings = {}
        for w in eave_walls:
            markings[w.identifier] = "eave"
        for w in gable_walls:
            markings[w.identifier] = "gable"
        from ..geometry.roof_complex import calculate_complex_roof_geometry
        r_lines, h_lines, v_lines, _, _, _ = calculate_complex_roof_geometry(
            all_walls, markings, overhang, ratio=ratio
        )
        return r_lines, h_lines, v_lines

    def _calculate_hip_roof_geometry(self, eave_walls, overhang: float):
        """
        Calculate ridge and hip lines for a hip roof.
        
        Supports 4-wall rectangles, L-shapes, T-shapes, and arbitrary multisided homes.
        """
        markings = {w.identifier: "eave" for w in eave_walls}
        from ..geometry.roof_complex import calculate_complex_roof_geometry
        r_lines, h_lines, v_lines, _, _, _ = calculate_complex_roof_geometry(
            eave_walls, markings, overhang
        )
        return r_lines, h_lines, v_lines

    def _is_approximate_rectangle(self, walls) -> bool:
        """Check if 4 walls form an approximate rectangle (all ~90° corners)."""
        if len(walls) != 4:
            return False
        
        # Order walls into loop
        segments = [(w.start, w.end) for w in walls]
        ordered = self._order_segments_into_loop(segments)
        if len(ordered) != 4:
            return False
        
        # Check angles at each corner
        for i in range(4):
            seg1 = ordered[i]
            seg2 = ordered[(i + 1) % 4]
            
            # Vector directions
            v1 = (seg1[1][0] - seg1[0][0], seg1[1][1] - seg1[0][1])
            v2 = (seg2[1][0] - seg2[0][0], seg2[1][1] - seg2[0][1])
            
            v1 = self._normalize(v1)
            v2 = self._normalize(v2)
            
            # Dot product to find angle
            dot = v1[0] * v2[0] + v1[1] * v2[1]
            angle = math.acos(max(-1, min(1, dot)))
            angle_deg = math.degrees(angle)
            
            # Check if close to 90° (allow 15° tolerance)
            if not (75 < angle_deg < 105):
                return False
        
        return True

    def _calculate_hip_roof_rectangle(self, eave_walls, overhang: float):
        """
        Calculate ridge and hip lines for a simple hip roof.
        
        For a rectangular hip roof:
        - Ridge runs along the longer axis
        - 4 hip lines connect ridge endpoints to corners
        """
        if len(eave_walls) != 4:
            return [], [], []
        
        # Identify opposite wall pairs
        # We assume 4 walls forming a closed loop
        
        # Helper to check if walls share a vertex
        def share_vertex(w1, w2):
             tol = 1.0
             return (self._points_close(w1.start, w2.start, tol) or 
                     self._points_close(w1.start, w2.end, tol) or 
                     self._points_close(w1.end, w2.start, tol) or 
                     self._points_close(w1.end, w2.end, tol))
        
        wall0 = eave_walls[0]
        opposite_to_0 = None
        other_pair = []
        
        for w in eave_walls[1:]:
             if not share_vertex(wall0, w):
                  opposite_to_0 = w
             else:
                  other_pair.append(w)
        
        # Fallback if topology is weird (should show error, but handled robustly)
        if not opposite_to_0:
             # Just take the last one if fails
             opposite_to_0 = eave_walls[-1]
             other_pair = eave_walls[1:-1]
             
        pair1 = [wall0, opposite_to_0]
        pair2 = other_pair
        
        # Determine which pair is "long" (ridge runs parallel) and "short" (ridge ends point to)
        # Compare average lengths
        len1 = (self._get_wall_length(pair1[0]) + self._get_wall_length(pair1[1])) / 2
        len2 = (self._get_wall_length(pair2[0]) + self._get_wall_length(pair2[1])) / 2
        
        if len1 >= len2:
             long_walls = pair1
             short_walls = pair2
        else:
             long_walls = pair2
             short_walls = pair1
        
        # Get width (length of short walls)
        width = self._get_wall_length(short_walls[0])
        inset = width / 2.0
        
        # Get midpoints of shorter walls (base ridge endpoints)
        short1_mid = self._get_wall_midpoint(short_walls[0])
        short2_mid = self._get_wall_midpoint(short_walls[1])
        
        # Calculate ridge direction vector
        dx = short2_mid[0] - short1_mid[0]
        dy = short2_mid[1] - short1_mid[1]
        dist = math.sqrt(dx * dx + dy * dy)
        
        ridge_lines = []
        hip_lines = []
        
        if dist > 0:
            ux = dx / dist
            uy = dy / dist
            
            # Calculate actual ridge endpoints by insetting from the Short walls
            # The hips normally rise at 45 degrees in plan view (equal pitch), 
            # so the ridge starts at distance = width/2 from the end.
            
            if dist <= width:
                 # Square or "tall" rectangle where hips meet at a point or overlap
                 # For a perfect square, dist should be approx width (actually dist is length, so dist = width)
                 # Ridge is a single point at the center
                 center_x = (short1_mid[0] + short2_mid[0]) / 2
                 center_y = (short1_mid[1] + short2_mid[1]) / 2
                 ridge_start = (center_x, center_y)
                 ridge_end = (center_x, center_y)
                 # No ridge line, just a point (pyramid roof)
            else:
                 # Normal rectangular hip roof
                 ridge_start = (short1_mid[0] + ux * inset, short1_mid[1] + uy * inset)
                 ridge_end = (short2_mid[0] - ux * inset, short2_mid[1] - uy * inset)
                 ridge_lines.append((ridge_start, ridge_end))
            
            # Hip lines connect ridge endpoints to OUTLINE corners
            # We need to find which outline corners correspond to the wall corners
            
            # Helper to find closest point in a list to a target point
            def find_closest_point(target, points):
                best_p = None
                min_d = float('inf')
                for p in points:
                    d = math.hypot(p[0] - target[0], p[1] - target[1])
                    if d < min_d:
                        min_d = d
                        best_p = p
                return best_p

            # We need to pass the outline points to this function or calculate them
            # Since outline is calculated later, we can estimate the corner position
            # by offsetting the wall corner outward along the corner bisector.
            # But simpler: calculate outline first in generate_roof and pass it here?
            # Or just calculate the offset corner locally.
            
            # Local calculation of offset corners for hip lines
            # For a 90 degree corner, the offset distance to the corner is overhang * sqrt(2)
            # The direction is the vector from building center to corner (approx)
            
            # Better approach: pass outline points to this function
            # But changing signature requires update in call site.
            # Let's try to find the corresponding outline corners if we had them.
            
            # Alternative: calculate vector from ridge end to wall corner, and extend it?
            # No, that changes pitch.
            
            # Correct vector: The hip line in plan view is the bisector of the corner angle.
            # For a rectangle, it's 45 degrees.
            # So we can just extend the line from ridge_end through wall_corner by overhang * sqrt(2)
            
            extension = overhang * math.sqrt(2)
            
            # Helper to get corners of a wall
            def get_wall_corners(wall):
                return [wall.start, wall.end]
            
            # Helper to extend point
            def extend_corner(start, corner):
                vx = corner[0] - start[0]
                vy = corner[1] - start[1]
                vlen = math.sqrt(vx*vx + vy*vy)
                if vlen > 0:
                    ux = vx / vlen
                    uy = vy / vlen
                    return (corner[0] + ux * extension, corner[1] + uy * extension)
                return corner

            # Corners for first hip end
            for corner in get_wall_corners(short_walls[0]):
                extended = extend_corner(ridge_start, corner)
                hip_lines.append((ridge_start, extended))
                
            # Corners for second hip end
            for corner in get_wall_corners(short_walls[1]):
                extended = extend_corner(ridge_end, corner)
                hip_lines.append((ridge_end, extended))
        
        valley_lines = []
        
        return ridge_lines, hip_lines, valley_lines

    def _calculate_hip_roof_general(self, eave_walls, overhang: float):
        """
        Calculate hip roof for arbitrary polygon using simplified skeleton algorithm.
        
        Works for any polygon (L-shapes, pentagons, non-90° corners, etc.)
        Uses angle-bisector method to create inset polygon for ridge lines.
        """
        if len(eave_walls) < 3:
            return [], [], []
        
        # Order walls into connected loop
        segments = [(w.start, w.end) for w in eave_walls]
        ordered = self._order_segments_into_loop(segments)
        
        if len(ordered) < 3:
            return [], [], []
        
        # Calculate skeleton points (simplified inset polygon)
        skeleton_points = self._calculate_polygon_skeleton(ordered)
        
        if not skeleton_points or len(skeleton_points) < 2:
            # Degenerate case - might be very small polygon
            # Return single point (pyramid roof)
            center = self._calculate_centroid([seg[0] for seg in ordered])
            return [], [(center, center)], []
        
        # For convex polygons with all eaves, create a pyramid roof
        # All hip lines converge at the building centroid
        ridge_lines = []
        
        # Calculate centroid of the building footprint (not skeleton)
        building_corners = [seg[1] for seg in ordered]
        peak = self._calculate_centroid(building_corners)
        
        is_pyramid = True  # Always pyramid for convex all-eave roofs
        
        
        # Generate hip lines from corners to skeleton
        hip_lines = []
        
        if is_pyramid:
            # All corners connect to the same peak point
            for corner in building_corners:
                vx = corner[0] - peak[0]
                vy = corner[1] - peak[1]
                vlen = math.sqrt(vx * vx + vy * vy)
                
                if vlen > 0.1:
                    extension = overhang * math.sqrt(2)
                    ux = vx / vlen
                    uy = vy / vlen
                    extended_corner = (corner[0] + ux * extension,
                                      corner[1] + uy * extension)
                    hip_lines.append((peak, extended_corner))
        else:
            # Normal case with ridge - each corner connects to corresponding skeleton point
            # (This path is currently unused since we always do pyramid for convex polygons)
            corners = building_corners
            for i, corner in enumerate(corners):
                skeleton_pt = skeleton_points[i]
                
                vx = corner[0] - skeleton_pt[0]
                vy = corner[1] - skeleton_pt[1]
                vlen = math.sqrt(vx * vx + vy * vy)
                
                if vlen > 0.1:
                    extension = overhang * math.sqrt(2)
                    ux = vx / vlen
                    uy = vy / vlen
                    extended_corner = (corner[0] + ux * extension,
                                      corner[1] + uy * extension)
                    hip_lines.append((skeleton_pt, extended_corner))
        
        valley_lines = []  # TODO: Detect concave corners for valleys
        
        return ridge_lines, hip_lines, valley_lines


    def _calculate_centroid(self, points: List[Tuple[float, float]]) -> Tuple[float, float]:
        """Calculate the centroid of a set of points."""
        if not points:
            return (0, 0)
        cx = sum(p[0] for p in points) / len(points)
        cy = sum(p[1] for p in points) / len(points)
        return (cx, cy)

    def _calculate_polygon_skeleton(self, ordered_segments: List[Tuple[Tuple[float, float], Tuple[float, float]]]):
        """
        Calculate simplified polygon skeleton using angle bisector method.
        
        For each vertex, offset inward along the angle bisector.
        Returns list of skeleton points (inset polygon vertices).
        """
        n = len(ordered_segments)
        if n < 3:
            return []
        
        skeleton_points = []
        
        for i in range(n):
            seg_curr = ordered_segments[i]
            seg_next = ordered_segments[(i + 1) % n]
            
            # Vertex where these two segments meet
            vertex = seg_curr[1]
            
            # Direction vectors FROM the vertex along each edge
            # Back along the incoming edge (reverse direction)
            dir_back = self._normalize((seg_curr[0][0] - vertex[0],
                                       seg_curr[0][1] - vertex[1]))
            
            # Forward along the outgoing edge
            dir_forward = self._normalize((seg_next[1][0] - vertex[0],
                                          seg_next[1][1] - vertex[1]))
            
            # The angle bisector is the normalized sum of these two unit vectors
            # This bisector points INTO the interior angle
            bisector = self._normalize((dir_back[0] + dir_forward[0],
                                       dir_back[1] + dir_forward[1]))
            
            # Calculate the interior angle using dot product
            # dot = dir_back · dir_forward
            dot = dir_back[0] * dir_forward[0] + dir_back[1] * dir_forward[1]
            
            # angle = arccos(dot)
            # This is the angle between the two directions (0 to π)
            angle = math.acos(max(-1, min(1, dot)))
            
            # Avoid division by zero for very small angles
            if angle < math.radians(10):
                angle = math.radians(10)
            
            # Calculate inset distance along bisector
            # For perpendicular offset distance h, the bisector distance is: h / sin(angle/2)
            base_inset = 40.0  # Desired perpendicular offset from walls
            inset = base_inset / math.sin(angle / 2)
            
            # Cap maximum inset for very acute angles
            inset = min(inset, 500.0)
            
            # Calculate skeleton point by moving along bisector
            skeleton_point = (vertex[0] + bisector[0] * inset,
                            vertex[1] + bisector[1] * inset)
            
            skeleton_points.append(skeleton_point)
        
        return skeleton_points

    def _calculate_roof_outline(self, walls, overhang: float) -> List[Tuple[float, float]]:
        """
        Calculate the roof outline with uniform overhang.
        Each wall edge is offset outward perpendicular to its direction.
        Corner points are calculated from the intersection of adjacent offset edges.
        """
        if len(walls) < 3:
            return []
        
        # Build ordered list of wall segments forming a closed polygon
        # Collect wall segments as (start, end) tuples
        segments = [(wall.start, wall.end) for wall in walls]
        
        # Order segments into a connected loop
        ordered_segments = self._order_segments_into_loop(segments)
        if not ordered_segments:
            # Fallback: use simple points ordering
            points = []
            for wall in walls:
                if wall.start not in points:
                    points.append(wall.start)
                if wall.end not in points:
                    points.append(wall.end)
            # Simple centroid expansion fallback
            if len(points) < 3:
                return points
            cx = sum(p[0] for p in points) / len(points)
            cy = sum(p[1] for p in points) / len(points)
            outline = []
            for px, py in points:
                dx = px - cx
                dy = py - cy
                dist = math.sqrt(dx * dx + dy * dy) or 1
                outline.append((px + dx/dist * overhang, py + dy/dist * overhang))
            return outline
        
        # Determine polygon winding direction using signed area
        # Positive = counterclockwise, Negative = clockwise
        signed_area = 0.0
        for i in range(len(ordered_segments)):
            start, end = ordered_segments[i]
            signed_area += (end[0] - start[0]) * (end[1] + start[1])
        
        # If clockwise (positive signed area in screen coords where Y increases downward),
        # we need to flip the normal direction
        # Note: In screen coordinates, Y increases downward, so clockwise has positive signed area
        winding_flip = 1.0 if signed_area > 0 else -1.0
        
        # Calculate offset lines for each segment
        def _get_wall_width_for_seg(s, e):
            for w in walls:
                ws = (float(w.start[0]), float(w.start[1]))
                we = (float(w.end[0]), float(w.end[1]))
                if (math.hypot(ws[0]-s[0], ws[1]-s[1]) < 1.0 and math.hypot(we[0]-e[0], we[1]-e[1]) < 1.0) or \
                   (math.hypot(ws[0]-e[0], ws[1]-e[1]) < 1.0 and math.hypot(we[0]-s[0], we[1]-s[1]) < 1.0):
                    return float(getattr(w, 'width', 0.0) or 0.0)
            return 0.0

        offset_lines = []
        for start, end in ordered_segments:
            dx = end[0] - start[0]
            dy = end[1] - start[1]
            length = math.sqrt(dx * dx + dy * dy)
            if length > 0:
                # Calculate normal (perpendicular to edge)
                # For counterclockwise: (-dy, dx) points outward
                # Apply winding flip to ensure outward direction
                nx = (-dy / length) * winding_flip
                ny = (dx / length) * winding_flip
                # Offset the segment by overhang + half wall width
                wall_w = _get_wall_width_for_seg(start, end)
                seg_oh = overhang + 0.5 * wall_w
                offset_start = (start[0] + nx * seg_oh, start[1] + ny * seg_oh)
                offset_end = (end[0] + nx * seg_oh, end[1] + ny * seg_oh)
                offset_lines.append((offset_start, offset_end))
            else:
                offset_lines.append((start, end))
        
        # Calculate outline points from intersections of adjacent offset lines
        outline = []
        n = len(offset_lines)
        for i in range(n):
            line1 = offset_lines[i]
            line2 = offset_lines[(i + 1) % n]
            intersection = self._line_intersection(line1[0], line1[1], line2[0], line2[1])
            if intersection:
                outline.append(intersection)
            else:
                # Lines are parallel, use the endpoint
                outline.append(line1[1])
        
        return outline

    def _order_segments_into_loop(self, segments):
        """Order wall segments into a connected loop."""
        if not segments:
            return []
        
        ordered = [segments[0]]
        remaining = list(segments[1:])
        
        # Build chain from start
        while remaining:
            last_end = ordered[-1][1]
            found = False
            for i, seg in enumerate(remaining):
                if self._points_close(seg[0], last_end, 0.5):
                    ordered.append(seg)
                    remaining.pop(i)
                    found = True
                    break
                elif self._points_close(seg[1], last_end, 0.5):
                    # Reverse segment
                    ordered.append((seg[1], seg[0]))
                    remaining.pop(i)
                    found = True
                    break
            if not found:
                break
        
        # Check if it's closed
        if len(ordered) >= 3:
            if self._points_close(ordered[-1][1], ordered[0][0], 0.5):
                return ordered
        
        return ordered if len(ordered) >= 3 else []

    def _line_intersection(self, p1, p2, p3, p4):
        """Calculate intersection point of two lines defined by points."""
        x1, y1 = p1
        x2, y2 = p2
        x3, y3 = p3
        x4, y4 = p4
        
        denom = (x1 - x2) * (y3 - y4) - (y1 - y2) * (x3 - x4)
        if abs(denom) < 1e-10:
            return None  # Lines are parallel
        
        t = ((x1 - x3) * (y3 - y4) - (y1 - y3) * (x3 - x4)) / denom
        
        ix = x1 + t * (x2 - x1)
        iy = y1 + t * (y2 - y1)
        
        return (ix, iy)

    def generate_roof_from_marked_walls(self, pitch_rise: int = 6, pitch_run: int = 12, 
                                         overhang: float = 12.0, material: str = "asphalt_shingle"):
        """
        Generate a roof object from the currently marked walls.
        
        Args:
            pitch_rise: Rise value (e.g., 6 in 6/12)
            pitch_run: Run value (always 12 for standard notation)
            overhang: Eave overhang in inches
            material: Roof material type
        
        Returns:
            The created Roof object, or None if validation fails.
        """
        if pitch_run != 12:
            print("Warning: Non-standard pitch run. Using normalized pitch.")
        
        # Infer missing markings if user only marked 2 walls
        self._infer_missing_roof_markings()
        
        # Validate configuration
        is_valid, roof_type, error = self.validate_roof_configuration()
        if not is_valid:
            print(f"Cannot generate roof: {error}")
            return None
        
        markings = self.get_walls_marked_for_roof()
        
        # Get wall objects
        eave_walls = []
        gable_walls = []
        all_walls = []
        
        for wall_id, edge_type in markings.items():
            wall = self.get_wall_by_identifier(wall_id)
            if wall:
                all_walls.append(wall)
                if edge_type == "eave":
                    eave_walls.append(wall)
                else:
                    gable_walls.append(wall)
        
        # Determine pitch ratio based on opposite eave walls if per-edge pitches/heights differ
        from ..geometry.roof_complex import calculate_complex_roof_geometry, group_opposite_eave_sides
        edge_pitches = {
            w.identifier: float(getattr(w, 'pitch_rise', None) or pitch_rise)
            for w in all_walls
        }
        edge_elevations = {}
        for w in all_walls:
            zs, ze = self.get_wall_top_elevations(w)
            edge_elevations[w.identifier] = (zs + ze) / 2.0

        ratio = 0.5
        side_a_ids, side_b_ids = group_opposite_eave_sides(all_walls, markings)
        if side_a_ids and side_b_ids:
            wa = next((w for w in eave_walls if w.identifier == side_a_ids[0]), eave_walls[0])
            wb = next((w for w in eave_walls if w.identifier == side_b_ids[0]), eave_walls[-1])
            s1 = edge_pitches.get(wa.identifier, pitch_rise) / float(pitch_run or 12.0)
            s2 = edge_pitches.get(wb.identifier, pitch_rise) / float(pitch_run or 12.0)
            z1 = edge_elevations.get(wa.identifier, 0.0)
            z2 = edge_elevations.get(wb.identifier, 0.0)
            from ..geometry.roof_topology import distance_point_to_segment
            mid1 = ((wa.start[0] + wa.end[0]) / 2.0, (wa.start[1] + wa.end[1]) / 2.0)
            span = distance_point_to_segment(mid1, wb.start, wb.end)[0] or 1.0
            if s1 + s2 > 0:
                raw_ratio = (s2 + (z2 - z1) / span) / (s1 + s2)
                ratio = max(0.05, min(0.95, raw_ratio))

        abutting_ids = self._find_abutting_taller_wall_ids(all_walls)
        if roof_type == "shed":
            from ..geometry.roof_complex import order_walls_into_loop

            ordered = order_walls_into_loop(all_walls, markings)
            footprint_pts = [item["start"] for item in ordered] if ordered else []
            eave_idx = next(
                (i for i, item in enumerate(ordered) if item.get("edge_type") == "eave"),
                0,
            )
            p_run = float(pitch_run or 12.0)
            eave_wall = ordered[eave_idx].get("wall") if ordered else None
            z_eave = min(self.get_wall_top_elevations(eave_wall)) if eave_wall is not None else 0.0
            zero_edges = (
                self._detect_shed_blocking_edges(
                    footprint_pts,
                    eave_idx,
                    z_eave,
                    float(pitch_rise),
                    p_run,
                    float(overhang),
                )
                if len(footprint_pts) >= 3
                else set()
            )
            geom = compute_shed_roof_geometry(
                footprint_pts,
                eave_edge_index=eave_idx,
                pitch_rise=float(pitch_rise),
                pitch_run=p_run,
                overhang=float(overhang),
                zero_overhang_edges=zero_edges,
            )
            edges = [
                RoofEdge(wall_identifier=wall_id, edge_type=edge_type)
                for wall_id, edge_type in markings.items()
            ]
            roof_id = self.generate_identifier("roof", self.existing_ids)
            self.existing_ids.append(roof_id)
            roof_layer_id = self._resolve_roof_layer_id(all_walls)
            roof = Roof(
                identifier=roof_id,
                layer_id=roof_layer_id,
                edges=edges,
                roof_type="shed",
                pitch_rise=pitch_rise,
                pitch_run=pitch_run,
                overhang=overhang,
                shed_eave_edge_index=geom.eave_edge_index,
                eave_lines=list(geom.eave_lines),
                rake_lines=list(geom.rake_lines),
                tie_in_lines=list(geom.tie_in_lines),
                outline_points=list(geom.outline_points),
                roof_planes=[geom.roof_plane],
                material=material,
            )
            roof.manual_lines = self._build_shed_manual_lines(
                geom, float(pitch_rise), float(overhang)
            )
            self.roofs.append(roof)
            self.solve_active_roof(roof, force_auto_geometry=True)
            self.clear_roof_markings()
            self.save_state()
            if hasattr(self, "emit"):
                self.emit("content-changed")
            self.queue_draw()
            print(f"Generated shed roof: {roof_id}")
            return roof

        edge_offsets = {
            wid: 0.0 for wid in abutting_ids if markings.get(wid) != "eave"
        }

        # Calculate geometry using complex roof solver
        ridge_lines, hip_lines, valley_lines, rake_lines, eave_lines, outline = \
            calculate_complex_roof_geometry(
                all_walls,
                markings,
                overhang,
                pitch_rise,
                pitch_run,
                ratio=ratio,
                edge_pitches=edge_pitches,
                edge_elevations=edge_elevations,
                edge_offsets=edge_offsets or None,
            )
        
        # Fallback outline if empty
        if not outline:
            outline = self._calculate_roof_outline(all_walls, overhang)
        
        # Create RoofEdge objects
        edges = []
        for wall_id, edge_type in markings.items():
            edges.append(RoofEdge(wall_identifier=wall_id, edge_type=edge_type))
        
        # Generate identifier
        roof_id = self.generate_identifier("roof", self.existing_ids)
        self.existing_ids.append(roof_id)

        # Resolve roof layer_id from bound walls (picking highest-elevation wall level).
        roof_layer_id = self._resolve_roof_layer_id(all_walls)

        # Create Roof object
        roof = Roof(
            identifier=roof_id,
            layer_id=roof_layer_id,
            edges=edges,
            roof_type=roof_type,
            pitch_rise=pitch_rise,
            pitch_run=pitch_run,
            overhang=overhang,
            ridge_lines=ridge_lines,
            hip_lines=hip_lines,
            valley_lines=valley_lines,
            rake_lines=rake_lines,
            eave_lines=eave_lines,
            outline_points=outline,
            material=material
        )
        
        # Populate initial manual_lines with auto-generated lines
        auto_lines = []
        for ltype, seg_list in (
            ("ridge", ridge_lines),
            ("hip", hip_lines),
            ("valley", valley_lines),
            ("rake", rake_lines),
            ("eave", eave_lines),
        ):
            for s, e in seg_list:
                line_id = self.generate_identifier(
                    "roof_line", self.existing_ids
                )
                self.existing_ids.append(line_id)
                auto_lines.append(RoofLine(
                    identifier=line_id,
                    start=s,
                    end=e,
                    line_type=ltype,
                    pitch_rise=pitch_rise,
                    overhang=overhang,
                    is_auto_generated=True,
                ))
        roof.manual_lines = auto_lines

        # Add to canvas
        self.roofs.append(roof)

        # Automatically solve and populate RoofLine topology
        self.solve_active_roof(roof)

        # Clear markings after successful generation
        self.clear_roof_markings()
        
        # Save state for undo
        self.save_state()
        
        self.queue_draw()
        print(f"Generated {roof_type} roof: {roof_id}")
        
        return roof

    def _resolve_level_id_for_obj(self, obj: object) -> str:
        """Return ``level_id`` for ``obj`` by resolving its ``layer_id``."""
        layer_id = getattr(obj, "layer_id", "") or ""
        if layer_id and hasattr(self, "get_layer_by_id"):
            layer = self.get_layer_by_id(layer_id)
            if layer is not None:
                return getattr(layer, "level_id", "") or ""
        return ""

    def _resolve_roof_layer_id(self, walls: list) -> str:
        """Pick the highest-elevation wall layer_id for a newly generated roof."""
        roof_layer_id = self.active_layer_id
        best_elev = -1e9
        first_wall_layer = ""
        levels_by_id = {
            lvl.id: float(getattr(lvl, "elevation", 0.0) or 0.0)
            for lvl in getattr(self, "levels", [])
        }
        for wall in walls:
            w_lid = getattr(wall, "layer_id", "") or ""
            if not w_lid:
                continue
            if not first_wall_layer:
                first_wall_layer = w_lid
            lvl_id = self._resolve_level_id_for_obj(wall)
            if lvl_id in levels_by_id and levels_by_id[lvl_id] > best_elev:
                best_elev = levels_by_id[lvl_id]
                roof_layer_id = w_lid
        if best_elev <= -1e8 and first_wall_layer:
            roof_layer_id = first_wall_layer
        return roof_layer_id

    def _build_shed_manual_lines(
        self,
        geom: ShedRoofGeometry,
        pitch_rise: float,
        overhang: float,
    ) -> list[RoofLine]:
        """Create auto-generated perimeter RoofLine segments for a shed roof."""
        lines: list[RoofLine] = []
        existing = getattr(self, "existing_ids", [])
        for ltype, seg_list in (
            ("eave", geom.eave_lines),
            ("rake", geom.rake_lines),
            ("tie_in", geom.tie_in_lines),
        ):
            for s, e in seg_list:
                line_id = self.generate_identifier("roof_line", existing)
                if isinstance(existing, list):
                    existing.append(line_id)
                elif isinstance(existing, set):
                    existing.add(line_id)
                lines.append(
                    RoofLine(
                        identifier=line_id,
                        start=s,
                        end=e,
                        line_type=ltype,
                        pitch_rise=pitch_rise,
                        overhang=overhang,
                        is_auto_generated=True,
                    )
                )
        return lines

    def _shed_footprint_for_roof(
        self,
        roof: Roof,
    ) -> tuple[list[tuple[float, float]], int, set[int], float]:
        """Resolve source polygon, eave index, zero-overhang edges, and effective overhang."""
        p_rise = float(getattr(roof, "pitch_rise", 3.0) or 3.0)
        p_run = float(getattr(roof, "pitch_run", 12.0) or 12.0)
        eff_oh = float(getattr(roof, "overhang", 12.0) or 0.0)
        if getattr(roof, "is_polygon_roof", False):
            pts = clean_footprint_polygon(getattr(roof, "footprint_points", []) or [])
            if len(pts) >= 3:
                eave_idx = next(
                    (
                        i for i, e in enumerate(getattr(roof, "edges", []))
                        if e.edge_type == "eave"
                    ),
                    int(getattr(roof, "shed_eave_edge_index", 0) or 0) % len(pts),
                )
                zero_edges = {
                    i for i, e in enumerate(getattr(roof, "edges", []))
                    if (e.overhang == 0.0) or (e.overhang is None and e.edge_type == "tie_in")
                }
                return pts, eave_idx, zero_edges, eff_oh

        src_room_id = getattr(roof, "source_room_id", "") or ""
        if src_room_id:
            room = next(
                (r for r in getattr(self, "rooms", []) if getattr(r, "identifier", "") == src_room_id),
                None,
            )
            if room is not None:
                pts = clean_footprint_polygon(getattr(room, "points", []) or [])
                if len(pts) >= 3:
                    room_lvl = self._resolve_level_id_for_obj(room)
                    lvl_elev = self._get_level_elevation(room_lvl)
                    raw_eh = getattr(roof, "eave_height", None)
                    eh = float(raw_eh) if raw_eh is not None else float(
                        getattr(room, "height", 96.0) or 96.0
                    )
                    z_eave = lvl_elev + eh
                    eave_idx = int(getattr(roof, "shed_eave_edge_index", 0) or 0) % len(pts)
                    zero_edges = self._detect_shed_blocking_edges(
                        pts,
                        eave_idx,
                        z_eave,
                        p_rise,
                        p_run,
                        eff_oh,
                        exclude_roof=roof,
                    )
                    return pts, eave_idx, zero_edges, eff_oh

        if getattr(roof, "edges", None):
            from ..geometry.roof_complex import order_walls_into_loop

            all_walls = []
            markings: dict[str, str] = {}
            for edge in roof.edges:
                if not edge.wall_identifier:
                    continue
                wall = self.get_wall_by_identifier(edge.wall_identifier)
                if wall is not None:
                    all_walls.append(wall)
                    markings[edge.wall_identifier] = edge.edge_type
            ordered = order_walls_into_loop(all_walls, markings)
            if len(ordered) >= 3:
                pts = [item["start"] for item in ordered]
                raw_eave = next(
                    (i for i, item in enumerate(ordered) if item.get("edge_type") == "eave"),
                    int(getattr(roof, "shed_eave_edge_index", 0) or 0),
                )
                eave_idx = raw_eave % len(pts)
                roof_lvl = self._resolve_level_id_for_obj(roof)
                raw_eh = getattr(roof, "eave_height", None)
                if raw_eh is not None:
                    z_eave = self._get_level_elevation(roof_lvl) + float(raw_eh)
                else:
                    eave_wall = ordered[eave_idx].get("wall")
                    z_eave = (
                        min(self.get_wall_top_elevations(eave_wall))
                        if eave_wall is not None
                        else self._get_level_elevation(roof_lvl)
                    )
                zero_edges = self._detect_shed_blocking_edges(
                    pts,
                    eave_idx,
                    z_eave,
                    p_rise,
                    p_run,
                    eff_oh,
                    exclude_roof=roof,
                )
                return pts, eave_idx, zero_edges, eff_oh

        outline = clean_footprint_polygon(getattr(roof, "outline_points", []) or [])
        if len(outline) >= 3:
            eave_idx = int(getattr(roof, "shed_eave_edge_index", 0) or 0) % len(outline)
            # Without a bound room/wall footprint, rotating or changing pitch keeps outline size.
            return outline, eave_idx, set(), 0.0
        return [], 0, set(), 0.0

    def generate_shed_roof_from_room(
        self,
        room: object,
        pitch_rise: float = 3.0,
        pitch_run: float = 12.0,
        overhang: float = 12.0,
        material: str = "asphalt_shingle",
        eave_height: Optional[float] = None,
        eave_edge_index: Optional[int] = None,
    ) -> Optional[Roof]:
        """Generate a single-pitch shed roof directly from a drawn floor/porch ``room``.

        Works with or without exterior walls around the porch. Edges blocked by taller
        or abutting upper walls receive 0-inch overhang; unobstructed edges (including
        freestanding upper edges) receive the configured overhang. For open porches
        (0-2 abutting walls), sets ``ceiling_type`` to ``"none"`` so no flat ceiling
        hovers above the porch slab.
        """
        if room is None:
            return None
        if hasattr(self, "is_object_on_locked_layer") and self.is_object_on_locked_layer(room):
            if hasattr(self, "update_hint"):
                self.update_hint("Cannot generate roof: floor layer is locked.")
            return None

        clean_pts = clean_footprint_polygon(getattr(room, "points", []) or [])
        if len(clean_pts) < 3:
            if hasattr(self, "update_hint"):
                self.update_hint("Floor polygon must have at least 3 valid corners.")
            return None

        room_lvl = self._resolve_level_id_for_obj(room)
        abutting = detect_abutting_footprint_edges(
            clean_pts,
            self.get_all_walls(),
            level_id=room_lvl,
            wall_level_lookup=self._resolve_level_id_for_obj,
        )
        if eave_edge_index is None:
            eave_idx = choose_default_shed_eave_edge(clean_pts, abutting)
        else:
            eave_idx = int(eave_edge_index) % len(clean_pts)

        if eave_height is not None:
            resolved_eave_h = float(eave_height)
        else:
            resolved_eave_h = float(getattr(room, "height", 96.0) or 96.0)

        p_run = float(pitch_run or 12.0)
        z_eave = self._get_level_elevation(room_lvl) + resolved_eave_h
        zero_edges = self._detect_shed_blocking_edges(
            clean_pts,
            eave_idx,
            z_eave,
            float(pitch_rise),
            p_run,
            float(overhang),
        )
        geom = compute_shed_roof_geometry(
            clean_pts,
            eave_edge_index=eave_idx,
            pitch_rise=float(pitch_rise),
            pitch_run=p_run,
            overhang=float(overhang),
            zero_overhang_edges=zero_edges,
        )

        # Open porches should not emit a flat drywall ceiling slab underneath the shed roof.
        cur_ceil = (getattr(room, "ceiling_type", "flat") or "flat").strip().lower()
        if len(abutting) <= 2 and len(abutting) < len(clean_pts) - 1 and cur_ceil == "flat":
            room.ceiling_type = "none"

        roof_id = self.generate_identifier("roof", self.existing_ids)
        if isinstance(self.existing_ids, list):
            self.existing_ids.append(roof_id)
        elif isinstance(self.existing_ids, set):
            self.existing_ids.add(roof_id)
        roof_layer_id = getattr(room, "layer_id", "") or self.active_layer_id

        roof = Roof(
            identifier=roof_id,
            layer_id=roof_layer_id,
            edges=[],
            roof_type="shed",
            pitch_rise=float(pitch_rise),
            pitch_run=float(pitch_run or 12.0),
            overhang=float(overhang),
            eave_height=resolved_eave_h,
            source_room_id=getattr(room, "identifier", "") or "",
            shed_eave_edge_index=geom.eave_edge_index,
            eave_lines=list(geom.eave_lines),
            rake_lines=list(geom.rake_lines),
            tie_in_lines=list(geom.tie_in_lines),
            outline_points=list(geom.outline_points),
            roof_planes=[geom.roof_plane],
            material=material,
        )
        roof.manual_lines = self._build_shed_manual_lines(
            geom, float(pitch_rise), float(overhang)
        )
        if not hasattr(self, "roofs"):
            self.roofs = []
        self.roofs.append(roof)
        self.solve_active_roof(roof, force_auto_geometry=True)
        self.selected_items = [{"type": "roof", "object": roof}]
        self.save_state()
        if hasattr(self, "emit"):
            self.emit("selection-changed", self.selected_items)
            self.emit("content-changed")
        if hasattr(self, "update_hint"):
            self.update_hint(
                "Generated shed roof from floor — adjust Pitch, Eave Height, or Slope Direction in Properties"
            )
        self.queue_draw()
        return roof

    def rotate_shed_roof_direction(self, roof: Roof, step: int = 1) -> bool:
        """Rotate the low-eave slope direction of a shed roof around its perimeter edges."""
        if roof is None or getattr(roof, "roof_type", "") != "shed":
            return False
        if hasattr(self, "is_object_on_locked_layer") and self.is_object_on_locked_layer(roof):
            if hasattr(self, "update_hint"):
                self.update_hint("Cannot modify roof on a locked layer.")
            return False

        pts, cur_eave_idx, _zero_edges, _eff_oh = self._shed_footprint_for_roof(roof)
        n = len(pts)
        if n < 3:
            return False
        new_eave_idx = (cur_eave_idx + int(step)) % n
        roof.shed_eave_edge_index = new_eave_idx

        if getattr(roof, "is_polygon_roof", False) and getattr(roof, "edges", None):
            from ..geometry.shed_roof import polygon_edge_outward_normals

            out_normals = polygon_edge_outward_normals(pts)
            eave_in = (-out_normals[new_eave_idx][0], -out_normals[new_eave_idx][1])
            for i, edge in enumerate(roof.edges):
                if i >= n:
                    break
                if i == new_eave_idx:
                    edge.edge_type = "eave"
                    if edge.overhang == 0.0:
                        edge.overhang = None
                elif out_normals[i][0] * eave_in[0] + out_normals[i][1] * eave_in[1] > 0.5:
                    if edge.edge_type == "eave":
                        edge.edge_type = "gable"
                elif edge.edge_type == "eave":
                    edge.edge_type = "gable"
        elif getattr(roof, "edges", None):
            from ..geometry.roof_complex import order_walls_into_loop
            from ..geometry.shed_roof import polygon_edge_outward_normals

            all_walls = []
            markings: dict[str, str] = {}
            for edge in roof.edges:
                wid = edge.wall_identifier
                if not wid:
                    continue
                wall = self.get_wall_by_identifier(wid)
                if wall is not None:
                    all_walls.append(wall)
                    markings[wid] = edge.edge_type
            ordered = order_walls_into_loop(all_walls, markings)
            if len(ordered) == n:
                out_normals = polygon_edge_outward_normals([item["start"] for item in ordered])
                eave_in = (-out_normals[new_eave_idx][0], -out_normals[new_eave_idx][1])
                wid_to_edge = {e.wall_identifier: e for e in roof.edges}
                for i, item in enumerate(ordered):
                    wall = item.get("wall")
                    edge = wid_to_edge.get(getattr(wall, "identifier", ""))
                    if edge is None:
                        continue
                    if i == new_eave_idx:
                        edge.edge_type = "eave"
                    elif out_normals[i][0] * eave_in[0] + out_normals[i][1] * eave_in[1] > 0.5:
                        edge.edge_type = "tie_in"
                    else:
                        edge.edge_type = "gable"

        self.recalculate_roof(roof, force_auto_geometry=True)
        self.save_state()
        if hasattr(self, "emit"):
            self.emit("content-changed")
            self.emit("selection-changed", self.selected_items)
        self.queue_draw()
        return True

    def flip_shed_roof_direction(self, roof: Roof) -> bool:
        """Flip a shed roof's low-eave slope direction to the opposite edge."""
        if roof is None or getattr(roof, "roof_type", "") != "shed":
            return False
        pts, _cur_idx, _zero_edges, _eff_oh = self._shed_footprint_for_roof(roof)
        n = len(pts)
        if n < 3:
            return False
        return self.rotate_shed_roof_direction(roof, step=max(1, n // 2))

    def recalculate_roofs_for_room(self, room_identifier: str) -> None:
        """Recalculate all shed roofs linked to ``room_identifier``."""
        if not room_identifier:
            return
        for roof in getattr(self, "roofs", []):
            if getattr(roof, "source_room_id", "") == room_identifier:
                self.recalculate_roof(roof, force_auto_geometry=True)

    def recalculate_roof(self, roof: Roof, force_auto_geometry: bool = False):
        """
        Recalculate roof geometry when linked walls or source floors change.
        Called automatically when a linked wall/room is modified or when roof
        pitch settings change.
        """
        if getattr(roof, "is_polygon_roof", False):
            from ..geometry.roof_polygon import solve_polygon_roof_2d

            res = solve_polygon_roof_2d(
                roof.footprint_points,
                roof.edges,
                roof_type=roof.roof_type,
                pitch_rise=float(roof.pitch_rise),
                pitch_run=float(roof.pitch_run or 12.0),
                overhang=float(roof.overhang),
                shed_eave_edge_index=int(getattr(roof, "shed_eave_edge_index", 0) or 0),
            )
            roof.footprint_points = list(res.footprint_points)
            roof.edges = list(res.edges)
            roof.roof_type = res.roof_type
            roof.shed_eave_edge_index = res.shed_eave_edge_index
            roof.outline_points = list(res.outline_points)
            roof.ridge_lines = list(res.ridge_lines)
            roof.hip_lines = list(res.hip_lines)
            roof.valley_lines = list(res.valley_lines)
            roof.rake_lines = list(res.rake_lines)
            roof.eave_lines = list(res.eave_lines)
            roof.tie_in_lines = list(res.tie_in_lines)
            roof.roof_planes = list(res.roof_planes)
            self._populate_auto_roof_lines(roof)
            self.queue_draw()
            return

        if getattr(roof, "roof_type", "") == "shed":
            pts, eave_idx, zero_edges, eff_overhang = self._shed_footprint_for_roof(roof)
            if len(pts) >= 3:
                geom = compute_shed_roof_geometry(
                    pts,
                    eave_edge_index=eave_idx,
                    pitch_rise=float(roof.pitch_rise),
                    pitch_run=float(roof.pitch_run or 12.0),
                    overhang=eff_overhang,
                    zero_overhang_edges=zero_edges,
                )
                roof.shed_eave_edge_index = geom.eave_edge_index
                roof.outline_points = list(geom.outline_points)
                roof.eave_lines = list(geom.eave_lines)
                roof.rake_lines = list(geom.rake_lines)
                roof.tie_in_lines = list(geom.tie_in_lines)
                roof.ridge_lines = []
                roof.hip_lines = []
                roof.valley_lines = []
                roof.roof_planes = [geom.roof_plane]
                roof.manual_lines = self._build_shed_manual_lines(
                    geom, float(roof.pitch_rise), float(roof.overhang)
                )
                self.solve_active_roof(roof, force_auto_geometry=True)
            self.queue_draw()
            return

        # Get current walls from edges
        eave_walls = []
        gable_walls = []
        all_walls = []
        
        for edge in roof.edges:
            if not edge.wall_identifier:
                continue
            wall = self.get_wall_by_identifier(edge.wall_identifier)
            if wall:
                all_walls.append(wall)
                if edge.edge_type == "eave":
                    eave_walls.append(wall)
                else:
                    gable_walls.append(wall)
        
        # Calculate pitch ratio across opposite eave sides and collect per-edge overrides
        from ..geometry.roof_complex import calculate_complex_roof_geometry, group_opposite_eave_sides
        markings = {
            edge.wall_identifier: edge.edge_type
            for edge in roof.edges
            if edge.wall_identifier
        }
        edge_pitches = {
            edge.wall_identifier: float(
                edge.pitch_rise if edge.pitch_rise is not None else roof.pitch_rise
            )
            for edge in roof.edges
            if edge.wall_identifier
        }
        edge_elevations = {}
        for wall in all_walls:
            zs, ze = self.get_wall_top_elevations(wall)
            edge_elevations[wall.identifier] = (zs + ze) / 2.0

        ratio = 0.5
        side_a_ids, side_b_ids = group_opposite_eave_sides(all_walls, markings)
        if side_a_ids and side_b_ids:
            wa = next((w for w in eave_walls if w.identifier == side_a_ids[0]), eave_walls[0])
            wb = next((w for w in eave_walls if w.identifier == side_b_ids[0]), eave_walls[-1])
            s1 = edge_pitches.get(wa.identifier, roof.pitch_rise) / float(roof.pitch_run or 12.0)
            s2 = edge_pitches.get(wb.identifier, roof.pitch_rise) / float(roof.pitch_run or 12.0)
            z1 = edge_elevations.get(wa.identifier, 0.0)
            z2 = edge_elevations.get(wb.identifier, 0.0)
            from ..geometry.roof_topology import distance_point_to_segment
            mid1 = ((wa.start[0] + wa.end[0]) / 2.0, (wa.start[1] + wa.end[1]) / 2.0)
            span = distance_point_to_segment(mid1, wb.start, wb.end)[0] or 1.0
            if s1 + s2 > 0:
                raw_ratio = (s2 + (z2 - z1) / span) / (s1 + s2)
                ratio = max(0.05, min(0.95, raw_ratio))

        abutting_ids = self._find_abutting_taller_wall_ids(all_walls)
        edge_offsets = {
            wid: 0.0 for wid in abutting_ids if markings.get(wid) != "eave"
        }

        # Recalculate geometry
        ridge_lines, hip_lines, valley_lines, rake_lines, eave_lines, outline = \
            calculate_complex_roof_geometry(
                all_walls,
                markings,
                roof.overhang,
                roof.pitch_rise,
                roof.pitch_run,
                ratio=ratio,
                edge_pitches=edge_pitches,
                edge_elevations=edge_elevations,
                edge_offsets=edge_offsets or None,
            )
        roof.ridge_lines = ridge_lines
        roof.hip_lines = hip_lines
        roof.valley_lines = valley_lines
        roof.rake_lines = rake_lines
        roof.eave_lines = eave_lines
        if outline:
            roof.outline_points = outline

        # Update manual_lines if auto-generated or if pitch recalculation forced regeneration
        has_custom_lines = (
            False
            if force_auto_geometry
            else any(not getattr(l, 'is_auto_generated', False) for l in roof.manual_lines)
        )
        if not has_custom_lines:
            auto_lines = []
            for ltype, seg_list in (
                ("ridge", roof.ridge_lines),
                ("hip", roof.hip_lines),
                ("valley", roof.valley_lines),
                ("rake", roof.rake_lines),
                ("eave", roof.eave_lines),
            ):
                for s, e in seg_list:
                    line_id = self.generate_identifier(
                        "roof_line", self.existing_ids
                    )
                    self.existing_ids.append(line_id)
                    auto_lines.append(RoofLine(
                        identifier=line_id,
                        start=s,
                        end=e,
                        line_type=ltype,
                        pitch_rise=roof.pitch_rise,
                        overhang=roof.overhang,
                        is_auto_generated=True,
                    ))
            roof.manual_lines = auto_lines
        else:
            # Overhang tracking for customized ridge lines
            new_ridge = roof.ridge_lines[0] if roof.ridge_lines else None
            for line in roof.manual_lines:
                if line.line_type == "ridge":
                    if getattr(line, "is_auto_generated", False) and new_ridge:
                        line.start = new_ridge[0]
                        line.end = new_ridge[1]
                        line.overhang = roof.overhang
                    else:
                        ldx = line.end[0] - line.start[0]
                        ldy = line.end[1] - line.start[1]
                        llen = math.hypot(ldx, ldy)
                        if llen > 0:
                            lux = ldx / llen
                            luy = ldy / llen
                            old_oh = line.overhang if line.overhang is not None else 12.0
                            delta_oh = roof.overhang - old_oh
                            line.start = (line.start[0] - lux * delta_oh, line.start[1] - luy * delta_oh)
                            line.end = (line.end[0] + lux * delta_oh, line.end[1] + luy * delta_oh)
                            line.overhang = roof.overhang
                elif getattr(line, "is_auto_generated", False):
                    line.overhang = roof.overhang

        # Re-solve topology lines
        self.solve_active_roof(roof, force_auto_geometry=force_auto_geometry)
        
        self.queue_draw()

    def get_roof_for_line(self, line) -> Optional[Roof]:
        """Find the Roof object that contains the given RoofLine."""
        if not hasattr(self, 'roofs'):
            return None
        for r in self.roofs:
            if line in getattr(r, 'manual_lines', []) or line in getattr(r, 'solved_lines', []):
                return r
            line_id = getattr(line, 'identifier', None)
            if line_id:
                for ml in getattr(r, 'manual_lines', []):
                    if ml.identifier == line_id:
                        return r
                for sl in getattr(r, 'solved_lines', []):
                    if sl.identifier == line_id:
                        return r
        return self.roofs[0] if self.roofs else None


    def recalculate_roofs_for_wall(self, wall_identifier: str):
        """
        Find and recalculate all roofs that contain the specified wall.
        Called when a wall is modified.
        """
        for roof in self.roofs:
            for edge in roof.edges:
                if edge.wall_identifier == wall_identifier:
                    self.recalculate_roof(roof)
                    break  # Only need to recalculate once per roof

    def delete_roof(self, roof: Roof):
        """Remove a roof from the canvas."""
        if roof in self.roofs:
            self.roofs.remove(roof)
            self.queue_draw()
    def _infer_missing_roof_markings(self):
        """
        Attempt to infer missing roof markings.
        - If user marked 2 opposite walls in a 4-wall loop, mark the other two as alternate type.
        - If user marked 2+ walls as gable in a loop of >=3 walls, infer remaining walls as eave.
        """
        markings = self.get_walls_marked_for_roof()
        if not markings or len(markings) < 2:
            return

        marked_ids = list(markings.keys())
        marked_walls = [self.get_wall_by_identifier(wid) for wid in marked_ids]
        marked_walls = [w for w in marked_walls if w]

        # Find target wall set containing the marked walls
        target_wall_set = None
        for wall_set in getattr(self, 'wall_sets', []):
            if all(w in wall_set for w in marked_walls):
                target_wall_set = wall_set
                break

        if not target_wall_set:
            return

        # Case 1: 4-wall loop with 2 marked walls (existing behavior)
        if len(target_wall_set) == 4 and len(marked_walls) == 2:
            w1 = marked_walls[0]
            w2 = marked_walls[1]

            def share_vertex(wa, wb):
                tol = 1.0
                return (self._points_close(wa.start, wb.start, tol) or 
                        self._points_close(wa.start, wb.end, tol) or 
                        self._points_close(wa.end, wb.start, tol) or 
                        self._points_close(wa.end, wb.end, tol))

            if share_vertex(w1, w2):
                self.update_hint("Warning: Marked walls are adjacent. Cannot infer complex roof.")
                return

            type1 = markings[w1.identifier]
            type2 = markings[w2.identifier]
            if type1 == type2:
                target_type = "gable" if type1 == "eave" else "eave"
                missing_walls = [w for w in target_wall_set if w not in [w1, w2]]
                count = 0
                for w in missing_walls:
                    markings[w.identifier] = target_type
                    count += 1
                if count > 0:
                    print(f"Inferred {count} walls as {target_type} based on 2 {type1} walls.")
                    self.queue_draw()
            return

        # Case 2: Loop of >= 3 walls where user marked 2+ walls as gable and others are unmarked
        if len(target_wall_set) >= 3 and len(marked_walls) < len(target_wall_set):
            all_marked_are_gable = all(markings.get(w.identifier) == 'gable' for w in marked_walls)
            if all_marked_are_gable and len(marked_walls) >= 2:
                missing_walls = [w for w in target_wall_set if w not in marked_walls]
                for w in missing_walls:
                    markings[w.identifier] = "eave"
                if missing_walls:
                    print(f"Inferred {len(missing_walls)} wall(s) as eave based on gable markings.")
                    self.queue_draw()

    def mark_walls_as_tie_in(self, walls: Optional[list] = None):
        """
        Mark selected walls as tie-in edges (where lower roof abuts wall).
        If walls parameter is None, uses currently selected walls.
        """
        if walls is None:
            walls = [item["object"] for item in self.selected_items 
                     if item["type"] == "wall"]
        
        if not walls:
            print("No walls selected to mark as tie-in")
            return
        
        markings = self.get_walls_marked_for_roof()
        for wall in walls:
            markings[wall.identifier] = "tie_in"
        
        self._emit_tool_state_changed()
        self.queue_draw()
        print(f"Marked {len(walls)} wall(s) as tie-in")

    def solve_active_roof(
        self,
        roof: Optional[Roof] = None,
        force_auto_geometry: bool = False,
    ) -> Roof:
        """
        Solve geometry, snap endpoints, and clean roof topology for active roof.
        """
        if not hasattr(self, 'roofs'):
            self.roofs = []
            
        if roof is None:
            if self.roofs:
                roof = self.roofs[0]
            else:
                existing_ids = getattr(self, 'existing_ids', [])
                roof_id = self.generate_identifier("roof", existing_ids)
                if isinstance(existing_ids, list):
                    existing_ids.append(roof_id)
                elif isinstance(existing_ids, set):
                    existing_ids.add(roof_id)
                roof = Roof(identifier=roof_id)
                self.roofs.append(roof)

        from ..geometry.roof_topology import solve_and_clean_roof
        all_walls = self.get_all_walls() if hasattr(self, 'get_all_walls') else []
        
        solve_and_clean_roof(
            roof,
            all_walls,
            canvas=self,
            force_auto_geometry=force_auto_geometry,
        )
        self.queue_draw()
        print(f"Solved roof topology for {roof.identifier}: {len(roof.solved_lines)} lines, {len(roof.roof_planes)} planes.")
        return roof

    def _handle_roof_line_click(self, n_press: int, x: float, y: float):
        """Handle mouse clicks while drawing manual roof lines (ridge/hip/valley/eave/rake/tie_in)."""
        pixels_per_inch = getattr(self.config, "PIXELS_PER_INCH", 2.0)
        canvas_x, canvas_y = self.device_to_model(x, y, pixels_per_inch)

        # Apply snapping against wall corners & existing roof line endpoints
        all_walls = self.get_all_walls() if hasattr(self, 'get_all_walls') else []
        snap_targets = []
        for wall in all_walls:
            snap_targets.append(wall.start)
            snap_targets.append(wall.end)
        if hasattr(self, 'roofs'):
            for r in self.roofs:
                for line in (r.solved_lines or r.manual_lines):
                    snap_targets.append(line.start)
                    snap_targets.append(line.end)

        from ..geometry.roof_topology import snap_point
        snapped_x, snapped_y = snap_point((canvas_x, canvas_y), snap_targets, tolerance=18.0)

        from ..Resources.tool_hints import TOOL_HINTS

        if not getattr(self, 'drawing_roof_line', False):
            # First click: start drawing line
            self.drawing_roof_line = True
            self.roof_line_start = (snapped_x, snapped_y)
            self.roof_line_preview = (snapped_x, snapped_y)
            self.update_hint(TOOL_HINTS.get("add_roof_line_active", "Click end point to finalize line | Edit type & pitch in Properties Dock | Esc to cancel"))
            self.queue_draw()
        else:
            # Second click: finalize roof line
            start_pt = getattr(self, 'roof_line_start', None)
            if start_pt is None:
                return
            end_pt = (snapped_x, snapped_y)

            dx = end_pt[0] - start_pt[0]
            dy = end_pt[1] - start_pt[1]
            if math.hypot(dx, dy) > 1.0:
                existing_ids = getattr(self, 'existing_ids', [])
                if not hasattr(self, 'roofs') or not self.roofs:
                    roof_id = self.generate_identifier("roof", existing_ids)
                    if isinstance(existing_ids, list):
                        existing_ids.append(roof_id)
                    elif isinstance(existing_ids, set):
                        existing_ids.add(roof_id)
                    active_roof = Roof(identifier=roof_id)
                    self.roofs.append(active_roof)
                else:
                    active_roof = self.roofs[0]

                line_id = self.generate_identifier("roof_line", existing_ids)
                if isinstance(existing_ids, list):
                    existing_ids.append(line_id)
                elif isinstance(existing_ids, set):
                    existing_ids.add(line_id)
                default_type = getattr(
                    active_roof,
                    'last_line_type',
                    getattr(self, 'active_roof_line_type', 'ridge'),
                )
                new_line = RoofLine(
                    identifier=line_id,
                    start=start_pt,
                    end=end_pt,
                    line_type=default_type,
                    pitch_rise=active_roof.pitch_rise
                )
                active_roof.manual_lines.append(new_line)

                # Auto-solve roof topology
                self.solve_active_roof(active_roof)

                # Save canvas state for Undo/Redo
                self.save_state()

                # Select newly added roof line and trigger properties dock update
                self.selected_items = [{"type": "roof_line", "object": new_line, "roof": active_roof}]
                if hasattr(self, 'emit'):
                    self.emit("selection-changed", self.selected_items)

                print(f"Added manual RoofLine ({new_line.line_type}) from {start_pt} to {end_pt}")

            # Reset state for next line drawing
            self.drawing_roof_line = False
            self.roof_line_start = None
            self.roof_line_preview = None
            self.update_hint(TOOL_HINTS.get("add_roof_line", "Click to start drawing roof line (ridge/hip/valley/eave)"))
            self.queue_draw()

    def _handle_roof_line_motion(self, x: float, y: float):
        """Update live preview during roof line drawing."""
        if not getattr(self, 'drawing_roof_line', False):
            return

        pixels_per_inch = getattr(self.config, "PIXELS_PER_INCH", 2.0)
        canvas_x, canvas_y = self.device_to_model(x, y, pixels_per_inch)

        all_walls = self.get_all_walls() if hasattr(self, 'get_all_walls') else []
        snap_targets = []
        for wall in all_walls:
            snap_targets.append(wall.start)
            snap_targets.append(wall.end)
        if hasattr(self, 'roofs'):
            for r in self.roofs:
                for line in (r.solved_lines or r.manual_lines):
                    snap_targets.append(line.start)
                    snap_targets.append(line.end)

        from ..geometry.roof_topology import snap_point
        snapped_x, snapped_y = snap_point((canvas_x, canvas_y), snap_targets, tolerance=18.0)
        self.roof_line_preview = (snapped_x, snapped_y)
        self.queue_draw()

    # ─────────────────────────────────────────────────────────────────────────
    # Polygon Roof Drawing & Direct Editing
    # ─────────────────────────────────────────────────────────────────────────

    def _populate_auto_roof_lines(self, roof: Roof) -> None:
        """Populate ``manual_lines`` and ``solved_lines`` from a roof's solved segment lists."""
        existing_ids = getattr(self, "existing_ids", [])
        auto_lines: list[RoofLine] = []
        for ltype, seg_list in (
            ("ridge", roof.ridge_lines),
            ("hip", roof.hip_lines),
            ("valley", roof.valley_lines),
            ("rake", roof.rake_lines),
            ("eave", roof.eave_lines),
            ("tie_in", roof.tie_in_lines),
        ):
            for s, e in seg_list:
                if math.hypot(e[0] - s[0], e[1] - s[1]) <= 0.25:
                    continue
                line_id = self.generate_identifier("roof_line", existing_ids)
                if isinstance(existing_ids, list):
                    existing_ids.append(line_id)
                elif isinstance(existing_ids, set):
                    existing_ids.add(line_id)
                auto_lines.append(
                    RoofLine(
                        identifier=line_id,
                        start=(float(s[0]), float(s[1])),
                        end=(float(e[0]), float(e[1])),
                        line_type=ltype,
                        pitch_rise=float(roof.pitch_rise),
                        overhang=float(roof.overhang),
                        is_auto_generated=True,
                    )
                )
        roof.manual_lines = list(auto_lines)
        roof.solved_lines = list(auto_lines)

    def set_roof_polygon_draw_shape(self, shape: str) -> None:
        """Set active draw shape for ``draw_roof_polygon`` (``polygon`` or ``rectangle``)."""
        norm = (shape or "polygon").strip().lower()
        if norm not in ("polygon", "rectangle"):
            norm = "polygon"
        self.roof_polygon_draw_shape = norm
        self.current_roof_polygon_points = []
        self.current_roof_polygon_preview = None
        self.roof_polygon_rect_start = None
        from ..Resources.tool_hints import TOOL_HINTS

        hint_key = "draw_roof_polygon_rect" if norm == "rectangle" else "draw_roof_polygon"
        if hasattr(self, "update_hint"):
            self.update_hint(TOOL_HINTS.get(hint_key, ""))
        if hasattr(self, "_emit_tool_state_changed"):
            self._emit_tool_state_changed()
        self.queue_draw()

    def set_roof_polygon_default_style(self, style: str) -> None:
        """Set default style for newly drawn polygon roofs (``gable``, ``hip``, ``shed``)."""
        norm = (style or "gable").strip().lower()
        if norm not in ("gable", "hip", "shed"):
            norm = "gable"
        self.roof_polygon_default_style = norm
        if hasattr(self, "_emit_tool_state_changed"):
            self._emit_tool_state_changed()
        self.queue_draw()

    def _compute_roof_polygon_snap(
        self,
        canvas_x: float,
        canvas_y: float,
        anchor: tuple[float, float] | None = None,
    ) -> tuple[tuple[float, float], str]:
        """Snap a roof polygon vertex (inches) to walls, beams, columns, rooms, and grid."""
        pts = list(getattr(self, "current_roof_polygon_points", []) or [])
        base_pt = anchor if anchor is not None else (pts[-1] if pts else (canvas_x, canvas_y))
        base_x, base_y = float(base_pt[0]), float(base_pt[1])

        candidate_points = (
            list(self._get_candidate_points())
            if hasattr(self, "_get_candidate_points")
            else []
        )
        candidate_points.extend(pts)

        # Add structural beam endpoints/midpoints and column centers so open porches snap cleanly.
        for beam in getattr(self, "beams", []) or []:
            if not getattr(beam, "visible", True):
                continue
            bs = getattr(beam, "start", None)
            be = getattr(beam, "end", None)
            if bs is not None and be is not None:
                candidate_points.append((float(bs[0]), float(bs[1])))
                candidate_points.append((float(be[0]), float(be[1])))
                candidate_points.append(
                    (0.5 * (float(bs[0]) + float(be[0])), 0.5 * (float(bs[1]) + float(be[1])))
                )
        for col in getattr(self, "columns", []) or []:
            if not getattr(col, "visible", True):
                continue
            candidate_points.append((float(col.x), float(col.y)))
        for rf in getattr(self, "roofs", []) or []:
            if getattr(rf, "visible", True):
                candidate_points.extend(getattr(rf, "footprint_points", []) or [])

        polylines = [
            pl for poly_set in getattr(self, "polyline_sets", []) for pl in poly_set
        ]
        snap_manager = getattr(self, "snap_manager", None)
        if snap_manager is None:
            return (float(canvas_x), float(canvas_y)), "none"

        alloc = self.get_allocation() if hasattr(self, "get_allocation") else None
        canvas_width = (alloc.width if alloc and alloc.width else 0) or self.config.WINDOW_WIDTH
        snap_walls = self._get_snap_walls() if hasattr(self, "_get_snap_walls") else []
        (sx, sy), snap_type = snap_manager.snap_point(
            canvas_x,
            canvas_y,
            base_x,
            base_y,
            snap_walls,
            getattr(self, "rooms", []),
            current_wall=None,
            last_wall=None,
            in_progress_points=candidate_points,
            canvas_width=canvas_width,
            zoom=getattr(self, "zoom", 1.0),
            polylines=polylines,
        )
        if (
            getattr(snap_manager, "snap_enabled", False)
            and snap_type not in (
                "endpoint", "wall_corner", "midpoint", "wall_centerline",
                "face_flush", "wall_edge",
            )
            and hasattr(self, "_apply_alignment_snapping")
        ):
            ax, ay, candidate = self._apply_alignment_snapping(sx, sy)
            if candidate is not None:
                sx, sy = ax, ay
                if snap_type in ("none", "grid", "distance"):
                    snap_type = "alignment"
        return (float(sx), float(sy)), snap_type

    def _handle_roof_polygon_click(self, n_press: int, x: float, y: float) -> None:
        """Handle mouse clicks for the ``draw_roof_polygon`` tool."""
        pixels_per_inch = getattr(self.config, "PIXELS_PER_INCH", 2.0)
        canvas_x, canvas_y = self.device_to_model(x, y, pixels_per_inch)
        shape = getattr(self, "roof_polygon_draw_shape", "polygon")

        if shape == "rectangle":
            rect_start = getattr(self, "roof_polygon_rect_start", None)
            (sx, sy), _ = self._compute_roof_polygon_snap(
                canvas_x, canvas_y, anchor=rect_start
            )
            if rect_start is None:
                self.roof_polygon_rect_start = (sx, sy)
                self.current_roof_polygon_preview = (sx, sy)
                self.current_roof_polygon_points = [(sx, sy)]
                if hasattr(self, "_emit_tool_state_changed"):
                    self._emit_tool_state_changed()
                self.queue_draw()
                return
            x0, y0 = rect_start
            if abs(sx - x0) > 2.0 and abs(sy - y0) > 2.0:
                rect_pts = [(x0, y0), (sx, y0), (sx, sy), (x0, sy)]
                self.roof_polygon_rect_start = None
                self.current_roof_polygon_points = []
                self.current_roof_polygon_preview = None
                self.create_polygon_roof(rect_pts)
                return
            self.roof_polygon_rect_start = None
            self.current_roof_polygon_points = []
            self.current_roof_polygon_preview = None
            self.queue_draw()
            return

        # Polygon click-by-click mode.
        pts = list(getattr(self, "current_roof_polygon_points", []) or [])
        (sx, sy), _ = self._compute_roof_polygon_snap(canvas_x, canvas_y)
        from ..Resources.tool_hints import TOOL_HINTS

        if n_press == 2:
            if len(pts) >= 3:
                self.finalize_roof_polygon()
            return

        # Clicking near the first vertex closes the polygon.
        if len(pts) >= 3:
            zoom_t = max(0.01, float(getattr(self, "zoom", 1.0)) * pixels_per_inch)
            close_tol = max(12.0 / zoom_t, 3.0)
            if math.hypot(sx - pts[0][0], sy - pts[0][1]) <= close_tol:
                self.finalize_roof_polygon()
                return

        if not pts or math.hypot(sx - pts[-1][0], sy - pts[-1][1]) > 0.5:
            pts.append((sx, sy))
            self.current_roof_polygon_points = pts
            self.current_roof_polygon_preview = (sx, sy)
            if hasattr(self, "update_hint"):
                self.update_hint(TOOL_HINTS.get("draw_roof_polygon_active", ""))
            if hasattr(self, "_emit_tool_state_changed"):
                self._emit_tool_state_changed()
            self.queue_draw()

    def _handle_roof_polygon_motion(self, x: float, y: float) -> None:
        """Update snapped preview point while drawing a roof polygon or rectangle."""
        pixels_per_inch = getattr(self.config, "PIXELS_PER_INCH", 2.0)
        canvas_x, canvas_y = self.device_to_model(x, y, pixels_per_inch)
        rect_start = getattr(self, "roof_polygon_rect_start", None)
        (sx, sy), _ = self._compute_roof_polygon_snap(
            canvas_x, canvas_y, anchor=rect_start
        )
        self.current_roof_polygon_preview = (sx, sy)
        self.queue_draw()

    def undo_last_roof_polygon_vertex(self) -> bool:
        """Remove the last placed corner while drawing a roof polygon."""
        pts = list(getattr(self, "current_roof_polygon_points", []) or [])
        if not pts:
            return False
        pts.pop()
        self.current_roof_polygon_points = pts
        if not pts:
            self.roof_polygon_rect_start = None
        if hasattr(self, "_emit_tool_state_changed"):
            self._emit_tool_state_changed()
        self.queue_draw()
        return True

    def cancel_roof_polygon_drawing(self) -> None:
        """Cancel the in-progress roof polygon or rectangle preview."""
        self.current_roof_polygon_points = []
        self.current_roof_polygon_preview = None
        self.roof_polygon_rect_start = None
        from ..Resources.tool_hints import TOOL_HINTS

        shape = getattr(self, "roof_polygon_draw_shape", "polygon")
        hint_key = "draw_roof_polygon_rect" if shape == "rectangle" else "draw_roof_polygon"
        if hasattr(self, "update_hint"):
            self.update_hint(TOOL_HINTS.get(hint_key, ""))
        if hasattr(self, "_emit_tool_state_changed"):
            self._emit_tool_state_changed()
        self.queue_draw()

    def finalize_roof_polygon(self) -> Roof | None:
        """Close the in-progress roof polygon and create a new ``Roof`` object."""
        pts = list(getattr(self, "current_roof_polygon_points", []) or [])
        self.current_roof_polygon_points = []
        self.current_roof_polygon_preview = None
        self.roof_polygon_rect_start = None
        if len(pts) < 3:
            self.queue_draw()
            return None
        return self.create_polygon_roof(pts)

    def create_polygon_roof(
        self,
        points: list[tuple[float, float]],
        *,
        style: str | None = None,
        pitch_rise: float | None = None,
        pitch_run: float = 12.0,
        overhang: float = 12.0,
        material: str = "asphalt_shingle",
    ) -> Roof | None:
        """Create an independent polygon ``Roof`` from bearing/plate-line ``points`` (inches)."""
        active_layer = (
            self.get_layer_by_id(self.active_layer_id)
            if hasattr(self, "get_layer_by_id")
            else None
        )
        if active_layer is not None and getattr(active_layer, "locked", False):
            if hasattr(self, "update_hint"):
                self.update_hint("Cannot create roof: active layer is locked.")
            return None

        from ..geometry.roof_polygon import (
            detect_bearing_height_in,
            detect_polygon_tie_in_edges,
            initialize_polygon_roof_edges,
            solve_polygon_roof_2d,
        )

        clean_pts = clean_footprint_polygon(points)
        if len(clean_pts) < 3:
            if hasattr(self, "update_hint"):
                self.update_hint("Roof polygon must have at least 3 valid corners.")
            return None

        chosen_style = (
            style if style is not None else getattr(self, "roof_polygon_default_style", "gable")
        )
        chosen_style = (chosen_style or "gable").strip().lower()
        if pitch_rise is None:
            eff_pitch = 3.0 if chosen_style == "shed" else 6.0
        else:
            eff_pitch = float(pitch_rise)

        active_level_id = ""
        if active_layer is not None:
            active_level_id = getattr(active_layer, "level_id", "") or ""
        lvl_elev = self._get_level_elevation(active_level_id) if active_level_id else 0.0
        lvl_obj = next(
            (lv for lv in getattr(self, "levels", []) if lv.id == active_level_id),
            None,
        )
        lvl_h = float(getattr(lvl_obj, "height", 96.0) or 96.0) if lvl_obj is not None else 96.0

        all_walls = self.get_all_walls() if hasattr(self, "get_all_walls") else []
        bearing_h = detect_bearing_height_in(
            clean_pts,
            walls=all_walls,
            beams=getattr(self, "beams", []) or [],
            columns=getattr(self, "columns", []) or [],
            level_id=active_level_id or None,
            obj_level_lookup=self._resolve_level_id_for_obj,
            level_height_in=lvl_h,
        )
        tie_in_indices = detect_polygon_tie_in_edges(
            clean_pts,
            walls=all_walls,
            rooms=getattr(self, "rooms", []) or [],
            other_roofs=getattr(self, "roofs", []) or [],
            bearing_z_in=lvl_elev + bearing_h,
            wall_base_lookup=lambda w: self._get_level_elevation(
                self._resolve_level_id_for_obj(w)
            ),
            wall_top_lookup=lambda w: max(self.get_wall_top_elevations(w)),
        )
        edges, shed_eave_idx = initialize_polygon_roof_edges(
            clean_pts, style=chosen_style, tie_in_indices=tie_in_indices
        )
        res = solve_polygon_roof_2d(
            clean_pts,
            edges,
            roof_type=chosen_style,
            pitch_rise=eff_pitch,
            pitch_run=float(pitch_run or 12.0),
            overhang=float(overhang),
            shed_eave_edge_index=shed_eave_idx,
        )

        existing_ids = getattr(self, "existing_ids", [])
        roof_id = self.generate_identifier("roof", existing_ids)
        if isinstance(existing_ids, list):
            existing_ids.append(roof_id)
        elif isinstance(existing_ids, set):
            existing_ids.add(roof_id)

        roof = Roof(
            identifier=roof_id,
            layer_id=self.active_layer_id,
            edges=list(res.edges),
            roof_type=res.roof_type,
            pitch_rise=eff_pitch,
            pitch_run=float(pitch_run or 12.0),
            overhang=float(overhang),
            eave_height=bearing_h,
            shed_eave_edge_index=res.shed_eave_edge_index,
            ridge_lines=list(res.ridge_lines),
            hip_lines=list(res.hip_lines),
            valley_lines=list(res.valley_lines),
            rake_lines=list(res.rake_lines),
            eave_lines=list(res.eave_lines),
            tie_in_lines=list(res.tie_in_lines),
            outline_points=list(res.outline_points),
            footprint_points=list(res.footprint_points),
            roof_planes=list(res.roof_planes),
            material=material,
        )
        self._populate_auto_roof_lines(roof)
        if not hasattr(self, "roofs"):
            self.roofs = []
        self.roofs.append(roof)
        self.selected_items = [{"type": "roof", "object": roof}]
        self.save_state()
        if hasattr(self, "emit"):
            self.emit("selection-changed", self.selected_items)
            self.emit("content-changed")
        from ..Resources.tool_hints import TOOL_HINTS

        if hasattr(self, "update_hint"):
            self.update_hint(TOOL_HINTS.get("select_roof_polygon", ""))
        self.queue_draw()
        return roof

    def set_polygon_roof_edge_type(
        self,
        roof: Roof,
        edge_idx: int,
        edge_type: str,
    ) -> bool:
        """Change a polygon roof edge's role (``eave``, ``gable``, or ``tie_in``)."""
        if roof is None or not getattr(roof, "is_polygon_roof", False):
            return False
        if hasattr(self, "is_object_on_locked_layer") and self.is_object_on_locked_layer(roof):
            return False
        norm = (edge_type or "").strip().lower()
        if norm not in ("eave", "gable", "tie_in"):
            return False
        if not (0 <= edge_idx < len(roof.edges)):
            return False
        edge = roof.edges[edge_idx]
        old_type = edge.edge_type
        edge.edge_type = norm
        if norm == "tie_in" and edge.overhang is None:
            edge.overhang = 0.0
        elif old_type == "tie_in" and norm != "tie_in" and edge.overhang == 0.0:
            edge.overhang = None
        if roof.roof_type == "shed" and norm == "eave":
            roof.shed_eave_edge_index = edge_idx
        self.recalculate_roof(roof, force_auto_geometry=True)
        self.save_state()
        if hasattr(self, "emit"):
            self.emit("content-changed")
            self.emit("selection-changed", self.selected_items)
        self.queue_draw()
        return True

    def set_polygon_roof_edge_pitch(
        self,
        roof: Roof,
        edge_idx: int,
        pitch_rise: float | None,
    ) -> bool:
        """Set or clear per-edge pitch override (inches per pitch_run) on a polygon roof."""
        if roof is None or not getattr(roof, "is_polygon_roof", False):
            return False
        if hasattr(self, "is_object_on_locked_layer") and self.is_object_on_locked_layer(roof):
            return False
        if not (0 <= edge_idx < len(roof.edges)):
            return False
        roof.edges[edge_idx].pitch_rise = None if pitch_rise is None else float(pitch_rise)
        self.recalculate_roof(roof, force_auto_geometry=True)
        self.save_state()
        if hasattr(self, "emit"):
            self.emit("content-changed")
        self.queue_draw()
        return True

    def set_polygon_roof_edge_overhang(
        self,
        roof: Roof,
        edge_idx: int,
        overhang: float | None,
    ) -> bool:
        """Set or clear per-edge overhang override (inches) on a polygon roof."""
        if roof is None or not getattr(roof, "is_polygon_roof", False):
            return False
        if hasattr(self, "is_object_on_locked_layer") and self.is_object_on_locked_layer(roof):
            return False
        if not (0 <= edge_idx < len(roof.edges)):
            return False
        roof.edges[edge_idx].overhang = None if overhang is None else max(0.0, float(overhang))
        self.recalculate_roof(roof, force_auto_geometry=True)
        self.save_state()
        if hasattr(self, "emit"):
            self.emit("content-changed")
        self.queue_draw()
        return True

    def insert_polygon_roof_vertex(
        self,
        roof: Roof,
        edge_idx: int,
        point: tuple[float, float] | None = None,
    ) -> bool:
        """Insert a corner vertex on edge ``edge_idx`` of a polygon roof."""
        if roof is None or not getattr(roof, "is_polygon_roof", False):
            return False
        if hasattr(self, "is_object_on_locked_layer") and self.is_object_on_locked_layer(roof):
            return False
        n = len(roof.footprint_points)
        if not (0 <= edge_idx < n):
            return False
        pa = roof.footprint_points[edge_idx]
        pb = roof.footprint_points[(edge_idx + 1) % n]
        new_pt = (
            (float(point[0]), float(point[1]))
            if point is not None
            else (0.5 * (pa[0] + pb[0]), 0.5 * (pa[1] + pb[1]))
        )
        src_edge = roof.edges[edge_idx]
        new_edge = RoofEdge(
            wall_identifier="",
            edge_type=src_edge.edge_type,
            pitch_rise=src_edge.pitch_rise,
            overhang=src_edge.overhang,
        )
        insert_at = edge_idx + 1
        roof.footprint_points.insert(insert_at, new_pt)
        roof.edges.insert(insert_at, new_edge)
        self.selected_items = [
            {"type": "roof_vertex", "object": (roof, insert_at), "roof": roof}
        ]
        self.recalculate_roof(roof, force_auto_geometry=True)
        self.save_state()
        if hasattr(self, "emit"):
            self.emit("selection-changed", self.selected_items)
            self.emit("content-changed")
        self.queue_draw()
        return True

    def delete_polygon_roof_vertex(self, roof: Roof, vertex_idx: int) -> bool:
        """Delete corner vertex ``vertex_idx`` from a polygon roof (minimum 3 corners)."""
        if roof is None or not getattr(roof, "is_polygon_roof", False):
            return False
        if hasattr(self, "is_object_on_locked_layer") and self.is_object_on_locked_layer(roof):
            return False
        n = len(roof.footprint_points)
        if n <= 3 or not (0 <= vertex_idx < n):
            return False
        roof.footprint_points.pop(vertex_idx)
        if vertex_idx < len(roof.edges):
            roof.edges.pop(vertex_idx)
        self.selected_items = [{"type": "roof", "object": roof}]
        self.recalculate_roof(roof, force_auto_geometry=True)
        self.save_state()
        if hasattr(self, "emit"):
            self.emit("selection-changed", self.selected_items)
            self.emit("content-changed")
        self.queue_draw()
        return True

    def convert_roof_to_polygon(self, roof: Roof) -> bool:
        """Convert a wall-marked straight-wall roof into an independent editable polygon roof."""
        if roof is None or getattr(roof, "is_polygon_roof", False):
            return False
        if hasattr(self, "is_object_on_locked_layer") and self.is_object_on_locked_layer(roof):
            if hasattr(self, "update_hint"):
                self.update_hint("Cannot convert roof on a locked layer.")
            return False
        from ..geometry.roof_polygon import convert_wall_roof_to_polygon

        all_walls = self.get_all_walls() if hasattr(self, "get_all_walls") else []
        ok = convert_wall_roof_to_polygon(roof, all_walls)
        if not ok:
            if hasattr(self, "update_hint"):
                self.update_hint(
                    "Cannot convert this roof to a polygon (curved-wall roofs stay wall-bound)."
                )
            return False
        self.recalculate_roof(roof, force_auto_geometry=True)
        self.selected_items = [{"type": "roof", "object": roof}]
        self.save_state()
        if hasattr(self, "emit"):
            self.emit("selection-changed", self.selected_items)
            self.emit("content-changed")
        self.queue_draw()
        return True


