"""Hit-testing and stacked-object selection helpers for CanvasArea."""

from __future__ import annotations

import math
from typing import Any, Callable, Dict, List, Optional, Tuple

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gtk  # noqa: E402

from ..measurement_utils import is_metric  # noqa: E402
from .door_window_renderer import get_point_on_wall, get_wall_direction  # noqa: E402


class CanvasSelectionHitTestMixin:
    def _hit_test_wall_widget(
        self,
        click_pt: Tuple[float, float],
        wall: Any,
        scale_t: float,
        fixed_threshold: float,
    ) -> Optional[float]:
        """Return centerline pixel distance if ``click_pt`` hits ``wall``, else ``None``.

        Scales the hit zone with the rendered wall width (``wall.width * scale_t``)
        while preserving ``fixed_threshold`` pixels as a minimum pick target when
        zoomed far out.
        """
        start_widget = (
            (wall.start[0] * scale_t) + self.offset_x,
            (wall.start[1] * scale_t) + self.offset_y,
        )
        end_widget = (
            (wall.end[0] * scale_t) + self.offset_x,
            (wall.end[1] * scale_t) + self.offset_y,
        )
        wall_width_in = float(getattr(wall, "width", 5.5) or 5.5)
        half_wall_px = 0.5 * wall_width_in * scale_t
        eff_threshold = max(fixed_threshold, half_wall_px)

        if (
            getattr(wall, "is_curved", False)
            and getattr(wall, "arc_center", None)
            and getattr(wall, "arc_radius", None)
        ):
            center_widget = (
                (wall.arc_center[0] * scale_t) + self.offset_x,
                (wall.arc_center[1] * scale_t) + self.offset_y,
            )
            radius_widget = wall.arc_radius * scale_t
            start_angle = math.atan2(
                start_widget[1] - center_widget[1],
                start_widget[0] - center_widget[0],
            )
            end_angle = math.atan2(
                end_widget[1] - center_widget[1],
                end_widget[0] - center_widget[0],
            )
            dist_arc = self.distance_point_to_arc(
                click_pt, center_widget, radius_widget, start_angle, end_angle
            )
            return dist_arc if dist_arc < eff_threshold else None

        dist_seg = self.distance_point_to_segment(
            click_pt, start_widget, end_widget
        )
        if dist_seg < fixed_threshold:
            return dist_seg

        dx = end_widget[0] - start_widget[0]
        dy = end_widget[1] - start_widget[1]
        seg_len = math.hypot(dx, dy)
        if seg_len > 1e-6:
            ux = dx / seg_len
            uy = dy / seg_len
            vx = click_pt[0] - start_widget[0]
            vy = click_pt[1] - start_widget[1]
            along = vx * ux + vy * uy
            perp = abs(-vx * uy + vy * ux)
            if perp <= half_wall_px and -half_wall_px <= along <= seg_len + half_wall_px:
                return dist_seg
        elif dist_seg <= half_wall_px:
            return dist_seg
        return None


    @staticmethod
    def _hit_test_stair_at_point(stair: Any, mx: float, my: float) -> bool:
        """Return True if model-space point ``(mx, my)`` hits ``stair``."""
        start_x, start_y = stair.start_point
        angle = stair.direction_angle
        width = stair.width
        stair_type = getattr(stair, 'stair_type', 'straight')

        cos_a = math.cos(-angle)
        sin_a = math.sin(-angle)
        dx = mx - start_x
        dy = my - start_y
        local_x = dx * cos_a - dy * sin_a
        local_y = dx * sin_a + dy * cos_a
        half_width = width / 2.0

        if stair_type == 'straight':
            run = stair.total_run
            return 0 <= local_x <= run and -half_width <= local_y <= half_width

        if stair_type == 'L-shaped':
            from .winder_geometry import l_stair_layout
            lay = l_stair_layout(
                stair.num_steps,
                getattr(stair, 'steps_before_landing', 0),
                stair.tread_depth,
                getattr(stair, 'landing_depth', 36.0),
                width,
                getattr(stair, 'winder_count', 0),
            )
            run_before = lay["run_before"]
            run_after = lay["run_after"]
            landing_depth = lay["landing_depth"]
            turn_dir = getattr(stair, 'turn_direction', 'left')

            if 0 <= local_x <= run_before and -half_width <= local_y <= half_width:
                return True
            landing_x = run_before
            if landing_x <= local_x <= landing_x + landing_depth and -half_width <= local_y <= half_width:
                return True
            if turn_dir == 'left':
                ox = landing_x + landing_depth - half_width
                oy = -half_width
                dx2 = local_x - ox
                dy2 = local_y - oy
                f2_x = -dy2
                f2_y = dx2
            else:
                ox = landing_x + landing_depth - half_width
                oy = half_width
                dx2 = local_x - ox
                dy2 = local_y - oy
                f2_x = dy2
                f2_y = -dx2
            return 0 <= f2_x <= run_after and -half_width <= f2_y <= half_width

        if stair_type == 'U-shaped':
            total_steps = stair.num_steps
            steps_before_landing = getattr(stair, 'steps_before_landing', 0)
            if steps_before_landing <= 0 or steps_before_landing >= total_steps:
                steps_before = total_steps // 2
            else:
                steps_before = steps_before_landing
            tread_depth = stair.tread_depth
            run_before = (steps_before - 1) * tread_depth
            run_after = (total_steps - steps_before - 1) * tread_depth
            landing_depth = getattr(stair, 'landing_depth', 36.0)
            turn_dir = getattr(stair, 'turn_direction', 'left')
            well = getattr(stair, 'inner_radius', 0.0)

            if 0 <= local_x <= run_before and -half_width <= local_y <= half_width:
                return True
            lx_min = run_before
            lx_max = run_before + landing_depth
            if turn_dir == 'left':
                ly_min = -half_width - well - width
                ly_max = half_width
            else:
                ly_min = -half_width
                ly_max = half_width + well + width
            if lx_min <= local_x <= lx_max and ly_min <= local_y <= ly_max:
                return True
            fx_max = run_before
            fx_min = run_before - run_after
            fy_c = -(width + well) if turn_dir == 'left' else (width + well)
            return fx_min <= local_x <= fx_max and (fy_c - half_width) <= local_y <= (fy_c + half_width)

        if stair_type == 'spiral':
            inner = getattr(stair, 'inner_radius', 6.0)
            outer = inner + width
            dist_sq = local_x * local_x + local_y * local_y
            if inner * inner <= dist_sq <= outer * outer:
                pt_angle = math.atan2(local_y, local_x)
                rot_rad = math.radians(getattr(stair, 'rotation_degrees', 270.0))
                turn_dir = getattr(stair, 'turn_direction', 'left')
                if turn_dir == 'left':
                    if pt_angle > 0:
                        pt_angle -= 2 * math.pi
                    return -rot_rad <= pt_angle <= 0.1
                if pt_angle < 0:
                    pt_angle += 2 * math.pi
                return -0.1 <= pt_angle <= rot_rad

        return False


    def _selection_contains_item(self, candidate: dict) -> bool:
        """Return True if ``candidate`` (or its enclosing room/opening vertices) is selected."""
        ctype = candidate.get("type")
        cobj = candidate.get("object")
        for existing in self.selected_items:
            if existing.get("type") == ctype and self.same_selection(existing.get("object"), cobj):
                return True
        if ctype == "room" and getattr(cobj, "points", None):
            verts = [
                it["object"][1]
                for it in self.selected_items
                if it.get("type") == "vertex" and it["object"][0] is cobj
            ]
            if len(verts) >= len(cobj.points):
                return True
        if ctype == "floor_opening" and getattr(cobj, "points", None):
            verts = [
                it["object"][1]
                for it in self.selected_items
                if it.get("type") == "opening_vertex" and it["object"][0] is cobj
            ]
            if len(verts) >= len(cobj.points):
                return True
        return False


    def same_selection(self, a, b):
        # compare by identity first
        if a is b:
            return True
        if isinstance(a, tuple) and isinstance(b, tuple):
            # (wall, door/window, ratio) 3-tuples: compare opening object by identity or identifier
            if len(a) == 3 and len(b) == 3:
                if a[1] is b[1]:
                    return True
                ida = getattr(a[1], "identifier", None)
                idb = getattr(b[1], "identifier", None)
                if ida and idb:
                    return ida == idb
            return a == b
        # fall back to identifier match if available
        ida = getattr(a, "identifier", None)
        idb = getattr(b, "identifier", None)
        if ida and idb:
            return ida == idb
        return False


    def get_selectable_items_at_point(
        self,
        x: float,
        y: float,
        *,
        include_vertices: bool = True,
    ) -> List[Dict[str, Any]]:
        """Collect all visible, unlocked selectable objects under device point ``(x, y)``.

        Candidates are ordered front-to-back and deduplicated cleanly so both Tab-cycling
        and the SH3D-style right-click ``Select Object`` submenu share identical hit-testing.
        """
        pixels_per_inch = getattr(self.config, "PIXELS_PER_INCH", 2.0)
        T = self.zoom * pixels_per_inch
        click_pt = (x, y)
        if hasattr(self, "device_to_model"):
            model_pt = self.device_to_model(x, y, pixels_per_inch)
        else:
            model_pt = ((x - self.offset_x) / T, (y - self.offset_y) / T)
        mx, my = model_pt
        fixed_threshold = 10.0
        handle_hit_r = max(getattr(self, "handle_radius", 10), 12)

        candidates: List[Dict[str, Any]] = []
        seen_keys: set[tuple[Any, ...]] = set()

        def _add_candidate(item: Dict[str, Any]) -> None:
            itype = item.get("type")
            obj = item.get("object")
            if itype in ("vertex", "opening_vertex") and isinstance(obj, tuple) and len(obj) == 2:
                key: tuple[Any, ...] = (itype, id(obj[0]), int(obj[1]))
            elif itype in ("door", "window") and isinstance(obj, tuple) and len(obj) == 3:
                key = (itype, id(obj[1]))
            else:
                key = (itype, id(obj))
            if key not in seen_keys:
                seen_keys.add(key)
                candidates.append(item)

        # 1. Doors & Windows
        for door_item in getattr(self, "doors", []):
            wall, door, ratio = door_item
            if wall is None or self.is_object_on_locked_layer(door) or not self.is_object_on_visible_layer(door) or not self.is_object_on_visible_layer(wall):
                continue
            H = get_point_on_wall(wall, ratio)
            d = get_wall_direction(wall, ratio)
            length = math.hypot(d[0], d[1])
            if length > 1e-6:
                du = (d[0] / length, d[1] / length)
                pu = (-du[1], du[0])
                w = float(getattr(door, "width", 36.0) or 36.0)
                t = float(getattr(wall, "width", None) or getattr(self.config, "DEFAULT_WALL_WIDTH", 6.0))
                hs = (H[0] - (w / 2.0) * du[0], H[1] - (w / 2.0) * du[1])
                he = (H[0] + (w / 2.0) * du[0], H[1] + (w / 2.0) * du[1])
                poly_dev = [
                    self.model_to_device(pt[0], pt[1], pixels_per_inch)
                    for pt in (
                        (hs[0] - (t / 2.0) * pu[0], hs[1] - (t / 2.0) * pu[1]),
                        (hs[0] + (t / 2.0) * pu[0], hs[1] + (t / 2.0) * pu[1]),
                        (he[0] + (t / 2.0) * pu[0], he[1] + (t / 2.0) * pu[1]),
                        (he[0] - (t / 2.0) * pu[0], he[1] - (t / 2.0) * pu[1]),
                    )
                ]
                if self._point_in_polygon(click_pt, poly_dev):
                    _add_candidate({"type": "door", "object": door_item})
            else:
                dc = self.model_to_device(H[0], H[1], pixels_per_inch)
                if math.hypot(click_pt[0] - dc[0], click_pt[1] - dc[1]) < fixed_threshold * 2:
                    _add_candidate({"type": "door", "object": door_item})

        for window_item in getattr(self, "windows", []):
            wall, window, ratio = window_item
            if wall is None or self.is_object_on_locked_layer(window) or not self.is_object_on_visible_layer(window) or not self.is_object_on_visible_layer(wall):
                continue
            H = get_point_on_wall(wall, ratio)
            d = get_wall_direction(wall, ratio)
            length = math.hypot(d[0], d[1])
            if length > 1e-6:
                du = (d[0] / length, d[1] / length)
                pu = (-du[1], du[0])
                w = float(getattr(window, "width", 36.0) or 36.0)
                t = float(getattr(wall, "width", None) or getattr(self.config, "DEFAULT_WALL_WIDTH", 6.0))
                hs = (H[0] - (w / 2.0) * du[0], H[1] - (w / 2.0) * du[1])
                he = (H[0] + (w / 2.0) * du[0], H[1] + (w / 2.0) * du[1])
                poly_dev = [
                    self.model_to_device(pt[0], pt[1], pixels_per_inch)
                    for pt in (
                        (hs[0] - (t / 2.0) * pu[0], hs[1] - (t / 2.0) * pu[1]),
                        (hs[0] + (t / 2.0) * pu[0], hs[1] + (t / 2.0) * pu[1]),
                        (he[0] + (t / 2.0) * pu[0], he[1] + (t / 2.0) * pu[1]),
                        (he[0] - (t / 2.0) * pu[0], he[1] - (t / 2.0) * pu[1]),
                    )
                ]
                if self._point_in_polygon(click_pt, poly_dev):
                    _add_candidate({"type": "window", "object": window_item})
            else:
                wc = self.model_to_device(H[0], H[1], pixels_per_inch)
                if math.hypot(click_pt[0] - wc[0], click_pt[1] - wc[1]) < fixed_threshold * 2:
                    _add_candidate({"type": "window", "object": window_item})

        # 2. Columns, Beams & Fixtures (upper/countertop first)
        col_tol = 4.0 / max(0.1, T)
        for col in getattr(self, "columns", []):
            if self.is_object_on_locked_layer(col) or not self.is_object_on_visible_layer(col):
                continue
            if hasattr(col, "point_inside") and col.point_inside(mx, my, tolerance=col_tol):
                _add_candidate({"type": "column", "object": col})

        beam_tol = max(3.0, 6.0 / max(0.1, T))
        for beam in getattr(self, "beams", []):
            if self.is_object_on_locked_layer(beam) or not self.is_object_on_visible_layer(beam):
                continue
            if hasattr(beam, "point_inside") and beam.point_inside(mx, my, tolerance=beam_tol):
                _add_candidate({"type": "beam", "object": beam})

        rail_tol = max(3.0, 6.0 / max(0.1, T))
        for rail in getattr(self, "railings", []):
            if self.is_object_on_locked_layer(rail) or not self.is_object_on_visible_layer(rail):
                continue
            if hasattr(rail, "point_inside") and rail.point_inside(mx, my, tolerance=rail_tol):
                _add_candidate({"type": "railing", "object": rail})

        ordered_fixtures = sorted(
            getattr(self, "fixtures", []),
            key=lambda f: (2 if getattr(f, "is_upper", False) else (1 if getattr(f, "mount_surface", "") == "countertop" else 0)),
            reverse=True,
        )
        for fix in ordered_fixtures:
            if self.is_object_on_locked_layer(fix) or not self.is_object_on_visible_layer(fix):
                continue
            if hasattr(fix, "point_inside") and fix.point_inside(mx, my):
                _add_candidate({"type": "fixture", "object": fix})

        # 3. Stairs
        for stair in getattr(self, "stairs", []):
            if self.is_object_on_locked_layer(stair) or not self.is_object_on_visible_layer(stair):
                continue
            if self._hit_test_stair_at_point(stair, mx, my):
                _add_candidate({"type": "stair", "object": stair})

        # 4. Texts, Dimensions, Dimension Chains, Callouts, Polylines, Circles, Arcs
        for text in getattr(self, "texts", []):
            if self.is_object_on_locked_layer(text) or not self.is_object_on_visible_layer(text):
                continue
            text_widget = self.model_to_device(text.x, text.y, pixels_per_inch)
            text_width = getattr(text, 'width', 100) * T
            text_height = getattr(text, 'height', 30) * T
            if (text_widget[0] <= click_pt[0] <= text_widget[0] + text_width and
                    text_widget[1] <= click_pt[1] <= text_widget[1] + text_height):
                _add_candidate({"type": "text", "object": text})

        for dimension in getattr(self, "dimensions", []):
            if self.is_object_on_locked_layer(dimension) or not self.is_object_on_visible_layer(dimension):
                continue
            start, end, offset = dimension.start, dimension.end, dimension.offset
            dx, dy = end[0] - start[0], end[1] - start[1]
            length = math.hypot(dx, dy)
            if length == 0:
                continue
            ux, uy = dx / length, dy / length
            px, py = -uy, ux
            dim_start = (start[0] + offset * px, start[1] + offset * py)
            dim_end = (end[0] + offset * px, end[1] + offset * py)
            dim_start_dev = self.model_to_device(dim_start[0], dim_start[1], pixels_per_inch)
            dim_end_dev = self.model_to_device(dim_end[0], dim_end[1], pixels_per_inch)
            if self.distance_point_to_segment(click_pt, dim_start_dev, dim_end_dev) < fixed_threshold:
                _add_candidate({"type": "dimension", "object": dimension})

        for chain in getattr(self, "dimension_chains", []):
            if self.is_object_on_locked_layer(chain) or not self.is_object_on_visible_layer(chain):
                continue
            pts = getattr(chain, "points", [])
            if len(pts) >= 2:
                p0, p1 = pts[0], pts[1]
                dx, dy = p1[0] - p0[0], p1[1] - p0[1]
                blen = math.hypot(dx, dy)
                if blen > 1e-4:
                    ux, uy = dx / blen, dy / blen
                    px, py = -uy, ux
                    projs = [(p[0] - p0[0]) * ux + (p[1] - p0[1]) * uy for p in pts]
                    c_start = (p0[0] + min(projs) * ux + chain.offset * px, p0[1] + min(projs) * uy + chain.offset * py)
                    c_end = (p0[0] + max(projs) * ux + chain.offset * px, p0[1] + max(projs) * uy + chain.offset * py)
                    c_start_dev = self.model_to_device(c_start[0], c_start[1], pixels_per_inch)
                    c_end_dev = self.model_to_device(c_end[0], c_end[1], pixels_per_inch)
                    if self.distance_point_to_segment(click_pt, c_start_dev, c_end_dev) < fixed_threshold:
                        _add_candidate({"type": "dimension_chain", "object": chain})

        for callout in getattr(self, "leader_callouts", []):
            if self.is_object_on_locked_layer(callout) or not self.is_object_on_visible_layer(callout):
                continue
            tip_dev = self.model_to_device(callout.tip[0], callout.tip[1], pixels_per_inch)
            elbow_dev = self.model_to_device(callout.elbow[0], callout.elbow[1], pixels_per_inch)
            shoulder_dev = self.model_to_device(callout.shoulder[0], callout.shoulder[1], pixels_per_inch)
            if (self.distance_point_to_segment(click_pt, tip_dev, elbow_dev) < fixed_threshold or
                    self.distance_point_to_segment(click_pt, elbow_dev, shoulder_dev) < fixed_threshold):
                _add_candidate({"type": "leader_callout", "object": callout})

        for poly_list in getattr(self, "polyline_sets", []):
            for pl in poly_list:
                if self.is_object_on_locked_layer(pl) or not self.is_object_on_visible_layer(pl):
                    continue
                p1 = self.model_to_device(pl.start[0], pl.start[1], pixels_per_inch)
                p2 = self.model_to_device(pl.end[0], pl.end[1], pixels_per_inch)
                if self.distance_point_to_segment(click_pt, p1, p2) < fixed_threshold:
                    _add_candidate({
                        "type": "polyline",
                        "object": pl,
                        "identifier": getattr(pl, "identifier", None),
                        "_obj_id": id(pl),
                    })

        for circle in getattr(self, "circles", []):
            if self.is_object_on_locked_layer(circle) or not self.is_object_on_visible_layer(circle):
                continue
            center_widget = self.model_to_device(circle.center[0], circle.center[1], pixels_per_inch)
            radius_widget = circle.radius * T
            dist = math.hypot(click_pt[0] - center_widget[0], click_pt[1] - center_widget[1])
            if abs(dist - radius_widget) < fixed_threshold:
                _add_candidate({"type": "circle", "object": circle})

        for arc in getattr(self, "arcs", []):
            if self.is_object_on_locked_layer(arc) or not self.is_object_on_visible_layer(arc):
                continue
            center_widget = self.model_to_device(arc.center[0], arc.center[1], pixels_per_inch)
            radius_widget = arc.radius * T
            dist = math.hypot(click_pt[0] - center_widget[0], click_pt[1] - center_widget[1])
            if abs(dist - radius_widget) < fixed_threshold:
                angle = math.atan2(click_pt[1] - center_widget[1], click_pt[0] - center_widget[0])
                angle_norm = self.normalize_angle(angle)
                start_norm = self.normalize_angle(arc.start_angle)
                end_norm = self.normalize_angle(arc.end_angle)
                if start_norm < end_norm:
                    in_angle = start_norm <= angle_norm <= end_norm
                else:
                    in_angle = angle_norm >= start_norm or angle_norm <= end_norm
                if in_angle:
                    _add_candidate({"type": "arc", "object": arc})

        # 5. Walls (straight and curved)
        for wall_set in getattr(self, "wall_sets", []):
            for wall in wall_set:
                if self.is_object_on_locked_layer(wall) or not self.is_object_on_visible_layer(wall):
                    continue
                if self._hit_test_wall_widget(click_pt, wall, T, fixed_threshold) is not None:
                    _add_candidate({"type": "wall", "object": wall})

        # 6. Floor Opening corners & Floor Openings
        if include_vertices:
            for opening in getattr(self, "floor_openings", []):
                if self.is_object_on_locked_layer(opening) or not self.is_object_on_visible_layer(opening):
                    continue
                for idx, pt in enumerate(getattr(opening, "points", [])):
                    pt_w = ((pt[0] * T) + self.offset_x, (pt[1] * T) + self.offset_y)
                    if math.hypot(click_pt[0] - pt_w[0], click_pt[1] - pt_w[1]) < handle_hit_r:
                        _add_candidate({"type": "opening_vertex", "object": (opening, idx)})

        for opening in getattr(self, "floor_openings", []):
            if self.is_object_on_locked_layer(opening) or not self.is_object_on_visible_layer(opening):
                continue
            poly_widget = [((p[0] * T) + self.offset_x, (p[1] * T) + self.offset_y) for p in opening.points]
            if len(poly_widget) >= 3 and self._point_in_polygon(click_pt, poly_widget):
                _add_candidate({"type": "floor_opening", "object": opening})

        # 7. Room corners & Rooms
        if include_vertices:
            for room in getattr(self, "rooms", []):
                if self.is_object_on_locked_layer(room) or not self.is_object_on_visible_layer(room):
                    continue
                for idx, pt in enumerate(getattr(room, "points", [])):
                    pt_w = ((pt[0] * T) + self.offset_x, (pt[1] * T) + self.offset_y)
                    if math.hypot(click_pt[0] - pt_w[0], click_pt[1] - pt_w[1]) < handle_hit_r:
                        _add_candidate({"type": "vertex", "object": (room, idx)})

        for room in getattr(self, "rooms", []):
            if self.is_object_on_locked_layer(room) or not self.is_object_on_visible_layer(room):
                continue
            poly_widget = [((p[0] * T) + self.offset_x, (p[1] * T) + self.offset_y) for p in room.points]
            if len(poly_widget) >= 3 and self._point_in_polygon(click_pt, poly_widget):
                _add_candidate({"type": "room", "object": room})

        # 8. Roof lines & Roofs
        for roof in getattr(self, "roofs", []):
            if self.is_object_on_locked_layer(roof) or not self.is_object_on_visible_layer(roof):
                continue
            for rline in (getattr(roof, "solved_lines", None) or []) + (getattr(roof, "manual_lines", None) or []):
                p1_dev = self.model_to_device(rline.start[0], rline.start[1], pixels_per_inch)
                p2_dev = self.model_to_device(rline.end[0], rline.end[1], pixels_per_inch)
                if self.distance_point_to_segment(click_pt, p1_dev, p2_dev) < fixed_threshold:
                    _add_candidate({"type": "roof_line", "object": rline, "roof": roof})
            outline = getattr(roof, "outline_points", None)
            if outline and len(outline) >= 3:
                poly_dev = [self.model_to_device(pt[0], pt[1], pixels_per_inch) for pt in outline]
                if self._point_in_polygon(click_pt, poly_dev):
                    _add_candidate({"type": "roof", "object": roof})

        return candidates


    def _format_selectable_item_label(self, item: Dict[str, Any]) -> str:
        """Return a concise human-readable label for a candidate in the Select Object menu."""
        from ..measurement_utils import (
            MeasurementConverter,
            format_metric,
            format_pitch,
            is_metric,
        )
        itype = item.get("type", "")
        obj = item.get("object")
        prefix = "\u2713 " if self._selection_contains_item(item) else ""

        if itype == "door" and isinstance(obj, tuple) and len(obj) == 3:
            door = obj[1]
            cname = getattr(door, "custom_name", "") or ""
            dtype = getattr(door, "door_type", "door") or "door"
            w = float(getattr(door, "width", 36.0) or 36.0)
            w_txt = format_metric(w) if is_metric() else f'{w:.0f}"'
            label = f"Door: {cname}" if cname else f"Door ({dtype}, {w_txt})"
        elif itype == "window" and isinstance(obj, tuple) and len(obj) == 3:
            win = obj[1]
            cname = getattr(win, "custom_name", "") or ""
            wtype = getattr(win, "window_type", "window") or "window"
            w = float(getattr(win, "width", 36.0) or 36.0)
            h = float(getattr(win, "height", 48.0) or 48.0)
            dim_txt = (
                f"{format_metric(w)}\u00d7{format_metric(h)}"
                if is_metric()
                else f'{w:.0f}"\u00d7{h:.0f}"'
            )
            label = f"Window: {cname}" if cname else f"Window ({wtype}, {dim_txt})"
        elif itype == "fixture":
            name = getattr(obj, "custom_name", "") or getattr(obj, "name", "") or getattr(obj, "symbol_type", "Fixture")
            label = f"Fixture: {name}"
        elif itype == "column":
            cname = getattr(obj, "custom_name", "") or ""
            shape = getattr(obj, "shape", "square") or "square"
            col_w = float(getattr(obj, "width", 5.5) or 5.5)
            w_txt = format_metric(col_w) if is_metric() else f'{col_w:.1f}"'
            label = f"Column: {cname}" if cname else f"Column ({shape}, {w_txt})"
        elif itype == "beam":
            from ..geometry.beams import format_beam_callout
            label = f"Beam: {format_beam_callout(obj)}" if obj is not None else "Beam"
        elif itype == "railing":
            from ..geometry.railings import format_railing_callout
            label = f"Railing: {format_railing_callout(obj)}" if obj is not None else "Railing"
        elif itype == "stair":
            cname = getattr(obj, "custom_name", "") or ""
            stype = getattr(obj, "stair_type", "straight") or "straight"
            label = f"Stair: {cname} ({stype})" if cname else f"Stair ({stype})"
        elif itype == "text":
            content = (getattr(obj, "content", "") or "").replace("\n", " ").strip()
            snippet = (content[:22] + "\u2026") if len(content) > 22 else content
            label = f'Text: "{snippet}"' if snippet else "Text"
        elif itype == "dimension":
            length = math.hypot(obj.end[0] - obj.start[0], obj.end[1] - obj.start[1])
            label = f"Dimension ({MeasurementConverter.format_measurement(length)})"
        elif itype == "dimension_chain":
            segs = max(1, len(getattr(obj, "points", [])) - 1)
            label = f"Dimension Chain ({segs} segs)"
        elif itype == "leader_callout":
            txt = (getattr(obj, "text", "") or "").replace("\n", " ").strip()
            snippet = (txt[:22] + "\u2026") if len(txt) > 22 else txt
            label = f'Callout: "{snippet}"' if snippet else "Callout"
        elif itype == "polyline":
            length = math.hypot(obj.end[0] - obj.start[0], obj.end[1] - obj.start[1])
            style = getattr(obj, "style", "solid") or "solid"
            label = f"Polyline ({style}, {MeasurementConverter.format_measurement(length)})"
        elif itype == "circle":
            r_val = float(getattr(obj, "radius", 0.0) or 0.0)
            r_txt = format_metric(r_val) if is_metric() else f'{r_val:.1f}"'
            label = f"Circle (r={r_txt})"
        elif itype == "arc":
            r_val = float(getattr(obj, "radius", 0.0) or 0.0)
            r_txt = format_metric(r_val) if is_metric() else f'{r_val:.1f}"'
            label = f"Arc (r={r_txt})"
        elif itype == "wall":
            cname = getattr(obj, "custom_name", "") or ""
            length = math.hypot(obj.end[0] - obj.start[0], obj.end[1] - obj.start[1])
            kind = "Curved" if getattr(obj, "is_curved", False) else ("Exterior" if getattr(obj, "exterior_wall", False) else "Interior")
            tag = cname or kind
            label = f"Wall ({tag}, {MeasurementConverter.format_measurement(length)})"
        elif itype == "opening_vertex" and isinstance(obj, tuple) and len(obj) == 2:
            op, idx = obj
            oname = getattr(op, "custom_name", "") or getattr(op, "display_label", "") or "Opening"
            label = f"Opening Corner #{idx + 1} ({oname})"
        elif itype == "floor_opening":
            oname = getattr(obj, "custom_name", "") or getattr(obj, "display_label", "") or getattr(obj, "opening_type", "Opening")
            label = f"Floor Opening: {oname}"
        elif itype == "vertex" and isinstance(obj, tuple) and len(obj) == 2:
            room, idx = obj
            rname = getattr(room, "custom_name", "") or getattr(room, "name", "") or ""
            label = f"Room Corner #{idx + 1} ({rname})" if rname else f"Room Corner #{idx + 1}"
        elif itype == "room":
            rname = getattr(obj, "custom_name", "") or getattr(obj, "name", "") or "Room"
            kind = "Slab" if getattr(obj, "is_slab", False) else "Room"
            label = f"{kind}: {rname}"
        elif itype == "roof_line":
            ltype = getattr(obj, "line_type", "line") or "line"
            label = f"Roof Line ({ltype})"
        elif itype == "roof":
            rtype = getattr(obj, "roof_type", "roof") or "roof"
            pitch = float(getattr(obj, "pitch_rise", 6.0) or 6.0)
            pitch_run = float(getattr(obj, "pitch_run", 12.0) or 12.0)
            pitch_txt = format_pitch(pitch, pitch_run) if is_metric() else f"{pitch:.0f}/12"
            label = f"Roof ({rtype}, {pitch_txt})"
        else:
            label = str(itype).replace("_", " ").title()
        return f"{prefix}{label}"


    def show_select_object_submenu(
        self,
        widget: Gtk.Widget,
        candidates: List[Dict[str, Any]],
        parent_popover: Gtk.Popover,
    ) -> None:
        """Display a submenu popover listing stacked objects at the right-click point."""

        def _build(close_fn: Callable[[], None]) -> List[Gtk.Widget]:
            buttons: List[Gtk.Widget] = []
            for cand in candidates:
                btn = Gtk.Button(label=self._format_selectable_item_label(cand))

                def _pick(_b: Gtk.Button, c: Dict[str, Any] = cand) -> None:
                    self.selected_items = [c]
                    self.emit("selection-changed", self.selected_items)
                    self.queue_draw()
                    close_fn()

                btn.connect("clicked", _pick)
                buttons.append(btn)
            return buttons

        self._present_context_submenu(
            widget,
            parent_popover,
            "Select Object",
            _build,
            position=Gtk.PositionType.RIGHT,
        )


    def cycle_selection_at_mouse(self):
        """
        Cycle through overlapping objects at the current mouse position.

        When multiple objects overlap at the mouse position, pressing Tab
        will cycle through them, selecting the next one in the list.
        """
        if not hasattr(self, '_last_mouse_pos') or self._last_mouse_pos is None:
            return

        # _last_mouse_pos is stored in Model Coordinates (inches) by canvas_events.py
        mx, my = self._last_mouse_pos
        pixels_per_inch = getattr(self.config, "PIXELS_PER_INCH", 2.0)
        click_pt = self.model_to_device(mx, my, pixels_per_inch)
        candidates = self.get_selectable_items_at_point(
            click_pt[0], click_pt[1], include_vertices=False
        )
        if not candidates:
            return

        current_idx = -1
        if self.selected_items:
            current_obj = self.selected_items[0].get("object")
            for i, cand in enumerate(candidates):
                if self.same_selection(cand["object"], current_obj):
                    current_idx = i
                    break

        next_idx = (current_idx + 1) % len(candidates)
        self.selected_items = [candidates[next_idx]]
        self.emit('selection-changed', self.selected_items)
        self.queue_draw()
        print(f"Cycled to: {candidates[next_idx]['type']}")

