"""Text, dimension, chain, leader, circle, and arc rendering mixin."""

from __future__ import annotations

import math
from typing import Any

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Pango, PangoCairo  # noqa: E402

from ..geometry.annotations import (  # noqa: E402
    format_dimension_label,
    normalize_dimension_type,
    radial_dimension_geometry,
)
from .canvas_themes import (  # noqa: E402
    canvas_accent_blue,
    canvas_label_bg,
)
from .stroke_utils import (  # noqa: E402
    apply_line_style_dash,
    resolve_line_style,
    resolve_object_color,
    resolve_stroke_width,
)


class CanvasAnnotationsDrawMixin:
    def draw_texts(self, cr):
        pixels_per_inch = getattr(self.config, "PIXELS_PER_INCH", 2.0)

        # Helper to check visibility
        def is_visible(obj):
            if hasattr(self, 'is_object_on_visible_layer'):
                return self.is_object_on_visible_layer(obj)
            return True

        for text in self.texts:
            if not is_visible(text):
                continue

            # Check if selected to draw frame/handles
            is_selected = any(
                item["type"] == "text" and item["object"] == text for item in self.selected_items)

            # Using model space drawing for positioning, but text rendering often needs careful scaling
            # Strategy: Render text at projected device location for sharpness,
            # scaled by zoom

            # Calculate device bounds
            device_x, device_y = self.model_to_device(
                text.x, text.y, pixels_per_inch)
            zoom_transform = self.zoom * pixels_per_inch

            cr.save()
            cr.identity_matrix()  # Reset to device pixels
            cr.new_path()  # Clear any leftover path state from window/door rendering
            cr.translate(device_x, device_y)

            # Apply rotation (convert degrees to radians)
            # Ensure rotation is a valid number
            rot = getattr(text, 'rotation', 0)
            rotation_radians = math.radians(rot)
            cr.rotate(rotation_radians)

            cr.scale(self.zoom, self.zoom)  # Scale text with zoom

            layout = PangoCairo.create_layout(cr)
            layout.set_text(text.content, -1)
            desc = Pango.FontDescription(
                f"{text.font_family} {text.font_size}")
            if text.bold:
                desc.set_weight(Pango.Weight.BOLD)
            if text.italic:
                desc.set_style(Pango.Style.ITALIC)
            layout.set_font_description(desc)

            attr_list = Pango.AttrList()
            if text.underline:
                attr = Pango.attr_underline_new(Pango.Underline.SINGLE)
                attr_list.insert(attr)
            layout.set_attributes(attr_list)

            palette = self.get_2d_palette(printing=bool(getattr(self, "_print_line_weights", None)))
            color = resolve_object_color(
                self, text, getattr(text, 'color', (0.0, 0.0, 0.0)), palette=palette
            )
            # Apply layer opacity
            opacity = 1.0
            if hasattr(self, 'get_object_opacity'):
                opacity = self.get_object_opacity(text)
            cr.set_source_rgba(color[0], color[1], color[2], opacity)
            PangoCairo.show_layout(cr, layout)

            # Measure layout for selection box
            if is_selected:
                # Get logical extents
                ink_rect, logical_rect = layout.get_extents()
                w = logical_rect.width / Pango.SCALE
                h = logical_rect.height / Pango.SCALE

                # Draw selection border
                cr.set_source_rgb(0, 0, 1)
                cr.set_line_width(1.0)
                cr.set_dash([4.0, 2.0])
                cr.rectangle(0, 0, w, h)
                cr.stroke()

                # Draw rotation handle (small circle at top-right corner) unless grouped
                if not (hasattr(self, "is_object_in_group") and self.is_object_in_group(text)):
                    handle_radius = 4.0
                    cr.set_source_rgb(0, 0.5, 1)
                    cr.set_dash([])
                    cr.arc(w, 0, handle_radius, 0, 2 * math.pi)
                    cr.fill()
                    cr.set_source_rgb(0, 0, 0)
                    cr.arc(w, 0, handle_radius, 0, 2 * math.pi)
                    cr.set_line_width(1.0)
                    cr.stroke()

            cr.restore()


    def draw_dimensions(self, cr):
        """Draw all dimension objects with extension lines, dimension lines, arrows, and measurement text."""
        from ..geometry.annotations import sync_associative_dimensions

        sync_associative_dimensions(self)
        pixels_per_inch = self.config.PIXELS_PER_INCH

        # Helper to check visibility
        def is_visible(obj):
            if hasattr(self, 'is_object_on_visible_layer'):
                return self.is_object_on_visible_layer(obj)
            return True

        for dim in self.dimensions:
            if not is_visible(dim):
                continue
            self._draw_single_dimension(cr, dim, pixels_per_inch)

        # Draw dimension preview during creation
        if self.drawing_dimension and self.dimension_start:
            if self.dimension_end:
                # After second click - show preview with current mouse position
                if self.dimension_offset_preview:
                    # Create temporary dimension for preview
                    offset = self._calculate_dimension_offset(
                        self.dimension_start,
                        self.dimension_end,
                        self.dimension_offset_preview
                    )
                    temp_dim = self.Dimension(
                        start=self.dimension_start,
                        end=self.dimension_end,
                        offset=offset,
                        text_size=12.0
                    )
                    self._draw_single_dimension(
                        cr, temp_dim, pixels_per_inch, is_preview=True)
            else:
                # After first click - show line from start to current mouse
                if hasattr(self, "_last_mouse_pos"):
                    cr.save()
                    cr.set_source_rgb(0.5, 0.5, 0.5)
                    cr.set_line_width(1.0 / (self.zoom * pixels_per_inch))
                    cr.set_dash([4.0 / (self.zoom * pixels_per_inch),
                                4.0 / (self.zoom * pixels_per_inch)])
                    dim_start: Any = self.dimension_start
                    mouse_pos: Any = self._last_mouse_pos
                    cr.move_to(
                        dim_start[0],
                        dim_start[1])
                    cr.line_to(
                        mouse_pos[0],
                        mouse_pos[1])
                    cr.stroke()
                    cr.restore()

        # Draw radial / diameter dimension preview during creation
        if getattr(self, "drawing_radial_dimension", False) and getattr(
            self, "radial_dim_center", None
        ):
            center = self.radial_dim_center
            mouse_pos = getattr(self, "_last_mouse_pos", None)
            if center is not None and mouse_pos is not None:
                stored_r = getattr(self, "radial_dim_radius", None)
                dist = math.hypot(mouse_pos[0] - center[0], mouse_pos[1] - center[1])
                radius = float(stored_r) if stored_r is not None else max(0.1, dist)
                theta = (
                    math.atan2(mouse_pos[1] - center[1], mouse_pos[0] - center[0])
                    if dist > 1e-4
                    else -math.pi / 4.0
                )
                end_pt = (
                    center[0] + radius * math.cos(theta),
                    center[1] + radius * math.sin(theta),
                )
                ext = max(0.0, dist - radius) if stored_r is not None and dist >= radius else 0.0
                temp_dim = self.Dimension(
                    start=center,
                    end=end_pt,
                    offset=ext,
                    text_size=12.0,
                    dimension_type=getattr(self, "radial_dim_mode", "radial"),
                    radius=radius,
                )
                if stored_r is None:
                    cr.save()
                    cr.set_source_rgba(0.3, 0.5, 0.85, 0.45)
                    cr.set_line_width(1.0 / (self.zoom * pixels_per_inch))
                    cr.set_dash([
                        4.0 / (self.zoom * pixels_per_inch),
                        4.0 / (self.zoom * pixels_per_inch),
                    ])
                    cr.arc(center[0], center[1], radius, 0.0, 2.0 * math.pi)
                    cr.stroke()
                    cr.restore()
                self._draw_single_dimension(
                    cr, temp_dim, pixels_per_inch, is_preview=True
                )


    def _draw_single_dimension(
            self,
            cr,
            dimension,
            pixels_per_inch,
            is_preview=False):
        """Draw a single linear, radial, or diameter dimension."""
        dim_type = normalize_dimension_type(getattr(dimension, "dimension_type", "linear"))
        if dim_type in ("radial", "diameter"):
            self._draw_radial_dimension(cr, dimension, pixels_per_inch, is_preview=is_preview)
            return

        start = dimension.start
        end = dimension.end
        offset = dimension.offset

        # Calculate dimension line position (parallel to measured line, offset
        # perpendicularly)
        dx = end[0] - start[0]
        dy = end[1] - start[1]
        length = math.hypot(dx, dy)

        if length == 0:
            return

        # Unit vector along the line
        ux = dx / length
        uy = dy / length

        # Perpendicular unit vector (rotate 90 degrees)
        px = -uy
        py = ux

        # Dimension line endpoints (offset from measured line)
        dim_start = (start[0] + offset * px, start[1] + offset * py)
        dim_end = (end[0] + offset * px, end[1] + offset * py)

        cr.save()

        # Check if this dimension is selected
        is_selected = any(
            item.get("type") == "dimension" and item.get("object") is dimension
            for item in self.selected_items
        )

        # Set color
        palette = self.get_2d_palette(printing=bool(getattr(self, "_print_line_weights", None)))
        color = resolve_object_color(
            self, dimension, getattr(dimension, 'color', (0.0, 0.0, 0.0)), palette=palette
        )
        if is_preview:
            # Semi-transparent for preview
            cr.set_source_rgba(color[0], color[1], color[2], 0.5)
        else:
            if is_selected:
                # Blue for selected (keep opaque)
                cr.set_source_rgb(*canvas_accent_blue(palette))
            else:
                opacity = 1.0
                if hasattr(self, 'get_object_opacity'):
                    opacity = self.get_object_opacity(dimension)
                cr.set_source_rgba(color[0], color[1], color[2], opacity)

        line_width = resolve_stroke_width(
            self, "dimensions", 1.0, self.zoom * pixels_per_inch, obj=dimension
        )
        if is_selected:
            line_width *= 2.5  # Thicker line for selected dimensions
        cr.set_line_width(line_width)

        # Set line style
        apply_line_style_dash(
            cr,
            resolve_line_style(self, dimension, getattr(dimension, 'line_style', 'solid')),
            self.zoom * pixels_per_inch,
        )

        # Draw Dimension Line
        cr.move_to(dim_start[0], dim_start[1])
        cr.line_to(dim_end[0], dim_end[1])
        cr.stroke()

        # Draw Extension Lines
        extension_gap = 4.0 / pixels_per_inch  # small gap from measurement point
        extension_overhang = 6.0 / \
            pixels_per_inch  # extend past dimension line

        # Extension vectors (from nominal point to past dimension line)
        # Vector P goes "up" (offset direction)
        # We start a bit off nominal point, go to dim line + overhang
        ext1_start_pt = (start[0] + extension_gap * px,
                         start[1] + extension_gap * py)
        ext1_end_pt = (start[0] + (offset + extension_overhang)
                       * px, start[1] + (offset + extension_overhang) * py)

        ext2_start_pt = (end[0] + extension_gap * px, end[1] + extension_gap * py)
        ext2_end_pt = (end[0] + (offset + extension_overhang) * px,
                       end[1] + (offset + extension_overhang) * py)

        cr.set_line_width(
            resolve_stroke_width(
                self, "dimensions", 0.5, self.zoom * pixels_per_inch, factor=0.5
            )
        )
        cr.move_to(ext1_start_pt[0], ext1_start_pt[1])
        cr.line_to(ext1_end_pt[0], ext1_end_pt[1])
        cr.move_to(ext2_start_pt[0], ext2_start_pt[1])
        cr.line_to(ext2_end_pt[0], ext2_end_pt[1])
        cr.stroke()

        # Draw Arrows (if enabled)
        show_arrows = getattr(dimension, 'show_arrows', True)
        if show_arrows:
            arrow_size = 10.0 / (self.zoom * pixels_per_inch)
            arrow_angle = 30 * math.pi / 180.0

            # Arrow at start (pointing towards start from inside)
            # Actually standard arrows point OUT from the dimension line end points
            # We want arrows at dim_start and dim_end pointing INWARDS or OUTWARDS depending on style
            # Simple tick style:
            # Draw arrow head at dim_start pointing to dim_end
            
            # Start Arrow
            angle_vec = math.atan2(dim_end[1] - dim_start[1], dim_end[0] - dim_start[0])
            cr.move_to(dim_start[0], dim_start[1])
            cr.line_to(dim_start[0] + arrow_size * math.cos(angle_vec + arrow_angle),
                       dim_start[1] + arrow_size * math.sin(angle_vec + arrow_angle))
            cr.move_to(dim_start[0], dim_start[1])
            cr.line_to(dim_start[0] + arrow_size * math.cos(angle_vec - arrow_angle),
                       dim_start[1] + arrow_size * math.sin(angle_vec - arrow_angle))
            cr.stroke()

            # End Arrow
            angle_vec_end = math.atan2(dim_start[1] - dim_end[1], dim_start[0] - dim_end[0])
            cr.move_to(dim_end[0], dim_end[1])
            cr.line_to(dim_end[0] + arrow_size * math.cos(angle_vec_end + arrow_angle),
                       dim_end[1] + arrow_size * math.sin(angle_vec_end + arrow_angle))
            cr.move_to(dim_end[0], dim_end[1])
            cr.line_to(dim_end[0] + arrow_size * math.cos(angle_vec_end - arrow_angle),
                       dim_end[1] + arrow_size * math.sin(angle_vec_end - arrow_angle))
            cr.stroke()

        # Draw measurement text
        # ... existing logic for text ...
        dx = dim_end[0] - dim_start[0]
        dy = dim_end[1] - dim_start[1]
        mid_x = (dim_start[0] + dim_end[0]) / 2
        mid_y = (dim_start[1] + dim_end[1]) / 2
        dim_angle = math.atan2(dy, dx)
        
        # Keep text readable (upright)
        deg = math.degrees(dim_angle) % 360
        if 90 < deg < 270:
            dim_angle += math.pi

        measurement_str = format_dimension_label(dimension, self.converter)
        text_size = getattr(dimension, 'text_size', 12.0)
        
        cr.save()
        cr.translate(mid_x, mid_y)
        cr.rotate(dim_angle)
        
        # Offset text slightly above line
        text_offset = 4.0 / (self.zoom * pixels_per_inch) + (text_size / (self.zoom * pixels_per_inch))
        cr.move_to(0, -text_offset)
        
        cr.set_source_rgba(color[0], color[1], color[2], 1.0) # Match dim color
        cr.select_font_face("Sans", 0, 0)
        cr.set_font_size(text_size / (self.zoom * pixels_per_inch))
        
        # Center align text
        extents = cr.text_extents(measurement_str)
        cr.rel_move_to(-extents.width / 2, 0)
        
        cr.show_text(measurement_str)
        cr.restore()
        
        cr.restore()


    def _draw_radial_dimension(
        self,
        cr,
        dimension,
        pixels_per_inch: float,
        *,
        is_preview: bool = False,
    ) -> None:
        """Render a radial (``R``) or diameter (``Ø``) dimension with leader and label."""
        center, start_pt, end_pt, leader_tip, _radius = radial_dimension_geometry(dimension)
        dim_type = normalize_dimension_type(getattr(dimension, "dimension_type", "radial"))
        scale = max(1e-6, self.zoom * pixels_per_inch)

        is_selected = any(
            item.get("type") == "dimension" and item.get("object") is dimension
            for item in self.selected_items
        )
        palette = self.get_2d_palette(printing=bool(getattr(self, "_print_line_weights", None)))
        color = resolve_object_color(
            self, dimension, getattr(dimension, "color", (0.0, 0.0, 0.0)), palette=palette
        )

        cr.save()
        try:
            if is_preview:
                cr.set_source_rgba(color[0], color[1], color[2], 0.55)
            elif is_selected:
                cr.set_source_rgb(*canvas_accent_blue(palette))
            else:
                opacity = (
                    self.get_object_opacity(dimension)
                    if hasattr(self, "get_object_opacity")
                    else 1.0
                )
                cr.set_source_rgba(color[0], color[1], color[2], opacity)

            line_width = resolve_stroke_width(
                self, "dimensions", 1.0, scale, obj=dimension
            )
            if is_selected:
                line_width *= 2.2
            cr.set_line_width(line_width)
            apply_line_style_dash(
                cr,
                resolve_line_style(self, dimension, getattr(dimension, "line_style", "solid")),
                scale,
            )

            # Main radial/diameter line plus optional outward leader extension.
            cr.move_to(start_pt[0], start_pt[1])
            cr.line_to(leader_tip[0], leader_tip[1])
            cr.stroke()

            # Center crosshair mark for quick visual anchoring.
            cross = 4.0 / scale
            cr.set_dash([])
            cr.set_line_width(resolve_stroke_width(self, "dimensions", 0.6, scale, factor=0.6))
            cr.move_to(center[0] - cross, center[1])
            cr.line_to(center[0] + cross, center[1])
            cr.move_to(center[0], center[1] - cross)
            cr.line_to(center[0], center[1] + cross)
            cr.stroke()

            # Arrowhead(s) at perimeter endpoint(s).
            if getattr(dimension, "show_arrows", True):
                arrow_size = 9.0 / scale
                arrow_angle = math.radians(28.0)
                ang_to_center = math.atan2(center[1] - end_pt[1], center[0] - end_pt[0])
                cr.set_line_width(line_width)
                for tip, back_ang in (
                    (end_pt, ang_to_center),
                    *(([(start_pt, ang_to_center + math.pi)]) if dim_type == "diameter" else []),
                ):
                    cr.move_to(tip[0], tip[1])
                    cr.line_to(
                        tip[0] + arrow_size * math.cos(back_ang + arrow_angle),
                        tip[1] + arrow_size * math.sin(back_ang + arrow_angle),
                    )
                    cr.move_to(tip[0], tip[1])
                    cr.line_to(
                        tip[0] + arrow_size * math.cos(back_ang - arrow_angle),
                        tip[1] + arrow_size * math.sin(back_ang - arrow_angle),
                    )
                    cr.stroke()

            # Upright measurement text positioned along the leader line.
            label = format_dimension_label(dimension, self.converter)
            text_size = float(getattr(dimension, "text_size", 12.0))
            dx = leader_tip[0] - center[0]
            dy = leader_tip[1] - center[1]
            dim_angle = math.atan2(dy, dx)
            deg = math.degrees(dim_angle) % 360.0
            if 90.0 < deg < 270.0:
                dim_angle += math.pi

            anchor_x = (
                (end_pt[0] + leader_tip[0]) / 2.0
                if math.hypot(leader_tip[0] - end_pt[0], leader_tip[1] - end_pt[1]) > 14.0 / scale
                else (center[0] + end_pt[0]) / 2.0
            )
            anchor_y = (
                (end_pt[1] + leader_tip[1]) / 2.0
                if math.hypot(leader_tip[0] - end_pt[0], leader_tip[1] - end_pt[1]) > 14.0 / scale
                else (center[1] + end_pt[1]) / 2.0
            )
            cr.save()
            try:
                cr.translate(anchor_x, anchor_y)
                cr.rotate(dim_angle)
                cr.move_to(0.0, -(4.0 + text_size * 0.45) / scale)
                cr.select_font_face("Sans", 0, 0)
                cr.set_font_size(text_size / scale)
                extents = cr.text_extents(label)
                cr.rel_move_to(-extents.width / 2.0, 0.0)
                cr.show_text(label)
            finally:
                cr.restore()
        finally:
            cr.restore()


    def draw_dimension_chains(self, cr):
        """Draw all continuous dimension chains and any in-progress creation preview."""
        pixels_per_inch = self.config.PIXELS_PER_INCH

        def is_visible(obj):
            if hasattr(self, 'is_object_on_visible_layer'):
                return self.is_object_on_visible_layer(obj)
            return True

        for chain in getattr(self, 'dimension_chains', []):
            if not is_visible(chain):
                continue
            self._draw_single_dimension_chain(cr, chain, pixels_per_inch)

        # Draw in-progress preview
        if getattr(self, 'drawing_dimension_chain', False) and getattr(self, 'dimension_chain_points', None):
            pts = list(self.dimension_chain_points)
            mouse_pos = getattr(self, '_last_mouse_pos', None)

            # Draw handle dots at all clicked points
            cr.save()
            for pt in pts:
                cr.arc(pt[0], pt[1], 4.0 / (self.zoom * pixels_per_inch), 0, 2 * math.pi)
                cr.set_source_rgba(0.15, 0.45, 0.9, 0.9)
                cr.fill_preserve()
                cr.set_source_rgba(1.0, 1.0, 1.0, 0.95)
                cr.set_line_width(1.5 / (self.zoom * pixels_per_inch))
                cr.stroke()
            cr.restore()

            hover = getattr(self, 'dimension_chain_hover', None)
            if len(pts) == 1 and hover and math.hypot(hover[0] - pts[0][0], hover[1] - pts[0][1]) > 0.5:
                # Live length of the baseline segment
                self._draw_chain_live_label(cr, pts[0], hover, pixels_per_inch)
            if len(pts) == 1 and mouse_pos:
                # 1st point clicked: draw dashed line to cursor
                cr.save()
                cr.set_source_rgba(0.2, 0.5, 0.9, 0.8)
                cr.set_line_width(1.5 / (self.zoom * pixels_per_inch))
                cr.set_dash([4.0 / (self.zoom * pixels_per_inch), 4.0 / (self.zoom * pixels_per_inch)])
                cr.move_to(pts[0][0], pts[0][1])
                cr.line_to(mouse_pos[0], mouse_pos[1])
                cr.stroke()
                cr.restore()
            elif len(pts) >= 2:
                # 2+ points: preview chain
                offset = self.dimension_chain_offset
                if offset is None and mouse_pos:
                    # Calculate preview offset from baseline
                    offset = self._calculate_dimension_offset(pts[0], pts[1], mouse_pos)
                if offset is None or abs(offset) < 1.0:
                    offset = 18.0
                preview_pts = list(pts)
                if hover and offset is not None and self.dimension_chain_offset is None \
                        and math.hypot(hover[0] - pts[-1][0], hover[1] - pts[-1][1]) > 0.5:
                    preview_pts.append(hover)
                preview_chain = self.DimensionChain(
                    points=preview_pts,
                    offset=offset,
                    summary_dimension=True,
                    summary_offset=16.0,
                    text_size=12.0
                )
                self._draw_single_dimension_chain(cr, preview_chain, pixels_per_inch, is_preview=True)


    def _draw_chain_live_label(self, cr, a, b, pixels_per_inch):
        """Draw a live length label at the midpoint of a→b while placing a chain."""
        length = math.hypot(b[0] - a[0], b[1] - a[1])
        ang = math.atan2(b[1] - a[1], b[0] - a[0])
        deg = math.degrees(ang) % 360
        if 90 < deg < 270:
            ang += math.pi
        text = self.converter.format_measurement(length, use_fraction=False)
        palette = self.get_2d_palette(printing=bool(getattr(self, "_print_line_weights", None)))
        cr.save()
        cr.translate((a[0] + b[0]) / 2.0, (a[1] + b[1]) / 2.0)
        cr.rotate(ang)
        cr.select_font_face("Sans", 0, 0)
        cr.set_font_size(12.0 / (self.zoom * pixels_per_inch))
        ext = cr.text_extents(text)
        pad = 2.0 / (self.zoom * pixels_per_inch)
        cr.set_source_rgba(*canvas_label_bg(palette, 0.88))
        cr.rectangle(-ext.width / 2.0 - pad, -ext.height - pad * 3, ext.width + 2 * pad, ext.height + 2 * pad)
        cr.fill()
        cr.set_source_rgb(*canvas_accent_blue(palette))
        cr.move_to(-ext.width / 2.0, -pad * 2)
        cr.show_text(text)
        cr.restore()


    def _draw_single_dimension_chain(self, cr, chain, pixels_per_inch, is_preview=False):
        """Draw a single continuous dimension chain with witness lines, ticks/arrows, and summary dimension."""
        points = getattr(chain, 'points', [])
        if len(points) < 2:
            return

        p0 = points[0]
        p1 = points[1]
        dx = p1[0] - p0[0]
        dy = p1[1] - p0[1]
        baseline_len = math.hypot(dx, dy)
        if baseline_len < 1e-4:
            return

        ux = dx / baseline_len
        uy = dy / baseline_len
        px = -uy
        py = ux

        # Project points onto baseline
        projected = []
        for pt in points:
            t = (pt[0] - p0[0]) * ux + (pt[1] - p0[1]) * uy
            projected.append((t, pt))

        # Sort by t
        projected.sort(key=lambda item: item[0])

        # Remove duplicate projections
        unique_proj = []
        for t, pt in projected:
            if not unique_proj or abs(t - unique_proj[-1][0]) > 0.01:
                unique_proj.append((t, pt))

        if len(unique_proj) < 2:
            return

        offset = getattr(chain, 'offset', 18.0)
        s_off = 1.0 if offset >= 0 else -1.0
        witness_gap = getattr(chain, 'witness_gap', 4.0)
        witness_overhang = getattr(chain, 'witness_overhang', 6.0)
        text_size = getattr(chain, 'text_size', 12.0)
        show_arrows = getattr(chain, 'show_arrows', True)
        arrow_style = getattr(chain, 'arrow_style', 'architectural_tick')
        summary_dimension = getattr(chain, 'summary_dimension', True)
        summary_offset = getattr(chain, 'summary_offset', 16.0)

        is_selected = False
        if not is_preview:
            is_selected = any(
                item.get("type") == "dimension_chain" and item.get("object") is chain
                for item in self.selected_items
            )

        palette = self.get_2d_palette(printing=bool(getattr(self, "_print_line_weights", None)))
        color = resolve_object_color(
            self, chain, getattr(chain, 'color', (0.0, 0.0, 0.0)), palette=palette
        )
        cr.save()

        if is_preview:
            cr.set_source_rgba(color[0], color[1], color[2], 0.5)
        elif is_selected:
            cr.set_source_rgb(*canvas_accent_blue(palette))
        else:
            opacity = 1.0
            if hasattr(self, 'get_object_opacity'):
                opacity = self.get_object_opacity(chain)
            cr.set_source_rgba(color[0], color[1], color[2], opacity)

        line_width = resolve_stroke_width(
            self, "dimensions", 1.0, self.zoom * pixels_per_inch, obj=chain
        )
        if is_selected:
            line_width *= 2.0
        cr.set_line_width(line_width)

        apply_line_style_dash(
            cr,
            resolve_line_style(self, chain, getattr(chain, 'line_style', 'solid')),
            self.zoom * pixels_per_inch,
        )

        def dim_pt(t, off=offset):
            return (p0[0] + t * ux + off * px, p0[1] + t * uy + off * py)

        t_min = unique_proj[0][0]
        t_max = unique_proj[-1][0]
        start_dim = dim_pt(t_min)
        end_dim = dim_pt(t_max)

        # 1. Continuous Dimension Line
        cr.move_to(start_dim[0], start_dim[1])
        cr.line_to(end_dim[0], end_dim[1])
        cr.stroke()

        # 2. Witness Lines
        cr.set_line_width(
            resolve_stroke_width(
                self, "dimensions", 0.5, self.zoom * pixels_per_inch, factor=0.5
            )
        )
        summary_active = summary_dimension and len(unique_proj) >= 2
        sum_off = offset + s_off * summary_offset

        for i, (t, pt) in enumerate(unique_proj):
            d_pt = dim_pt(t)
            w_start = (pt[0] + witness_gap * s_off * px, pt[1] + witness_gap * s_off * py)
            
            # The two extreme points extend out to the summary dimension line if enabled
            if summary_active and (i == 0 or i == len(unique_proj) - 1):
                w_end = (p0[0] + t * ux + (sum_off + witness_overhang * s_off) * px,
                         p0[1] + t * uy + (sum_off + witness_overhang * s_off) * py)
            else:
                w_end = (d_pt[0] + witness_overhang * s_off * px, d_pt[1] + witness_overhang * s_off * py)

            cr.move_to(w_start[0], w_start[1])
            cr.line_to(w_end[0], w_end[1])
            cr.stroke()

        # 3. Ticks or Arrows at each witness intersection
        slash_vec_x = 0.0
        slash_vec_y = 0.0
        if show_arrows:
            slash_len = 6.0 / (self.zoom * pixels_per_inch)
            slash_vec_x = (ux + px) * 0.7071 * slash_len
            slash_vec_y = (uy + py) * 0.7071 * slash_len

            if arrow_style == 'architectural_tick':
                cr.set_line_width(
                    resolve_stroke_width(
                        self, "dimensions", 1.8, self.zoom * pixels_per_inch, factor=1.5
                    )
                )
                for t, _ in unique_proj:
                    d_pt = dim_pt(t)
                    cr.move_to(d_pt[0] - slash_vec_x, d_pt[1] - slash_vec_y)
                    cr.line_to(d_pt[0] + slash_vec_x, d_pt[1] + slash_vec_y)
                    cr.stroke()
            else:
                # Standard arrows along segments
                arrow_size = 8.0 / (self.zoom * pixels_per_inch)
                arrow_angle = 25.0 * math.pi / 180.0
                for i in range(len(unique_proj) - 1):
                    t_a = unique_proj[i][0]
                    t_b = unique_proj[i+1][0]
                    pa = dim_pt(t_a)
                    pb = dim_pt(t_b)
                    seg_len = math.hypot(pb[0] - pa[0], pb[1] - pa[1])
                    if seg_len > arrow_size * 2:
                        ang = math.atan2(pb[1] - pa[1], pb[0] - pa[0])
                        # Arrow at pa pointing to pb
                        cr.move_to(pa[0], pa[1])
                        cr.line_to(pa[0] + arrow_size * math.cos(ang + arrow_angle),
                                   pa[1] + arrow_size * math.sin(ang + arrow_angle))
                        cr.move_to(pa[0], pa[1])
                        cr.line_to(pa[0] + arrow_size * math.cos(ang - arrow_angle),
                                   pa[1] + arrow_size * math.sin(ang - arrow_angle))
                        # Arrow at pb pointing to pa
                        cr.move_to(pb[0], pb[1])
                        cr.line_to(pb[0] - arrow_size * math.cos(ang + arrow_angle),
                                   pb[1] - arrow_size * math.sin(ang + arrow_angle))
                        cr.move_to(pb[0], pb[1])
                        cr.line_to(pb[0] - arrow_size * math.cos(ang - arrow_angle),
                                   pb[1] - arrow_size * math.sin(ang - arrow_angle))
                        cr.stroke()

        # 4. Segment Measurement Texts
        dim_angle = math.atan2(uy, ux)
        deg = math.degrees(dim_angle) % 360
        flip = (90 < deg < 270)
        text_rot = dim_angle + (math.pi if flip else 0.0)

        for i in range(len(unique_proj) - 1):
            t_a = unique_proj[i][0]
            t_b = unique_proj[i+1][0]
            seg_len = t_b - t_a
            if seg_len < 0.05:
                continue
            mid_t = (t_a + t_b) / 2.0
            mid_pt = dim_pt(mid_t)
            measurement_str = self.converter.format_measurement(seg_len, use_fraction=False)

            cr.save()
            cr.translate(mid_pt[0], mid_pt[1])
            cr.rotate(text_rot)
            cr.select_font_face("Sans", 0, 0)
            cr.set_font_size(text_size / (self.zoom * pixels_per_inch))
            extents = cr.text_extents(measurement_str)

            # Mask background behind text
            cr.save()
            pad = 2.0 / (self.zoom * pixels_per_inch)
            cr.set_source_rgba(*canvas_label_bg(palette, 0.88))
            cr.rectangle(-extents.width / 2.0 - pad, -extents.height - pad, extents.width + 2 * pad, extents.height + 2 * pad)
            cr.fill()
            cr.restore()

            if is_selected:
                cr.set_source_rgb(*canvas_accent_blue(palette))
            else:
                cr.set_source_rgba(color[0], color[1], color[2], 1.0)
            cr.move_to(-extents.width / 2.0, -extents.height * 0.1)
            cr.show_text(measurement_str)
            cr.restore()

        # 5. Summary Dimension
        if summary_active:
            sum_start = dim_pt(t_min, off=sum_off)
            sum_end = dim_pt(t_max, off=sum_off)

            cr.set_line_width(line_width)
            cr.move_to(sum_start[0], sum_start[1])
            cr.line_to(sum_end[0], sum_end[1])
            cr.stroke()

            # Summary ticks or arrows
            if show_arrows:
                if arrow_style == 'architectural_tick':
                    cr.set_line_width(
                        resolve_stroke_width(
                            self, "dimensions", 2.0, self.zoom * pixels_per_inch, factor=1.5
                        )
                    )
                    for pt_ in (sum_start, sum_end):
                        cr.move_to(pt_[0] - slash_vec_x, pt_[1] - slash_vec_y)
                        cr.line_to(pt_[0] + slash_vec_x, pt_[1] + slash_vec_y)
                        cr.stroke()

            # Summary Text
            tot_len = t_max - t_min
            sum_mid = dim_pt((t_min + t_max) / 2.0, off=sum_off)
            sum_text = self.converter.format_measurement(tot_len, use_fraction=False)

            cr.save()
            cr.translate(sum_mid[0], sum_mid[1])
            cr.rotate(text_rot)
            cr.select_font_face("Sans", 0, 0)
            cr.set_font_size((text_size + 1.0) / (self.zoom * pixels_per_inch))
            extents = cr.text_extents(sum_text)

            pad = 2.0 / (self.zoom * pixels_per_inch)
            cr.save()
            cr.set_source_rgba(*canvas_label_bg(palette, 0.88))
            cr.rectangle(-extents.width / 2.0 - pad, -extents.height - pad, extents.width + 2 * pad, extents.height + 2 * pad)
            cr.fill()
            cr.restore()

            if is_selected:
                cr.set_source_rgb(*canvas_accent_blue(palette))
            else:
                cr.set_source_rgba(color[0], color[1], color[2], 1.0)
            cr.move_to(-extents.width / 2.0, -extents.height * 0.1)
            cr.show_text(sum_text)
            cr.restore()

        # 6. Selected handles
        if is_selected and not (hasattr(self, "is_object_in_group") and self.is_object_in_group(chain)):
            handle_r = 4.0 / (self.zoom * pixels_per_inch)
            # Offset handle at center of chain
            mid_t = (t_min + t_max) / 2.0
            h_offset = dim_pt(mid_t)
            cr.arc(h_offset[0], h_offset[1], handle_r, 0, 2 * math.pi)
            cr.set_source_rgb(0.0, 0.6, 1.0)
            cr.fill_preserve()
            cr.set_source_rgb(1.0, 1.0, 1.0)
            cr.set_line_width(1.0 / (self.zoom * pixels_per_inch))
            cr.stroke()

            # Handles at each measured anchor point
            for _, pt in unique_proj:
                cr.arc(pt[0], pt[1], handle_r, 0, 2 * math.pi)
                cr.set_source_rgb(0.0, 0.4, 0.8)
                cr.fill_preserve()
                cr.set_source_rgb(1.0, 1.0, 1.0)
                cr.set_line_width(1.0 / (self.zoom * pixels_per_inch))
                cr.stroke()

        cr.restore()


    def draw_leader_callouts(self, cr):
        """Draw all leader callout annotations and in-progress creation preview."""
        pixels_per_inch = self.config.PIXELS_PER_INCH

        def is_visible(obj):
            if hasattr(self, 'is_object_on_visible_layer'):
                return self.is_object_on_visible_layer(obj)
            return True

        for callout in getattr(self, 'leader_callouts', []):
            if not is_visible(callout):
                continue
            self._draw_single_leader_callout(cr, callout, pixels_per_inch)

        # In-progress preview
        if getattr(self, 'drawing_leader', False) and getattr(self, 'leader_tip', None):
            tip = self.leader_tip
            elbow = getattr(self, 'leader_elbow', None)
            mouse_pos = getattr(self, '_last_mouse_pos', None)
            if elbow is None and mouse_pos:
                # 1st point clicked: draw line from tip to cursor
                cr.save()
                cr.set_source_rgba(0.2, 0.5, 0.9, 0.7)
                cr.set_line_width(1.0 / (self.zoom * pixels_per_inch))
                cr.set_dash([4.0 / (self.zoom * pixels_per_inch), 4.0 / (self.zoom * pixels_per_inch)])
                cr.move_to(tip[0], tip[1])
                cr.line_to(mouse_pos[0], mouse_pos[1])
                cr.stroke()
                cr.restore()
            elif elbow is not None and mouse_pos:
                # Tip and elbow set: preview leader to cursor
                preview_callout = self.LeaderCallout(
                    tip=tip,
                    elbow=elbow,
                    shoulder=mouse_pos,
                    text="Note",
                    text_size=12.0
                )
                self._draw_single_leader_callout(cr, preview_callout, pixels_per_inch, is_preview=True)


    def _draw_single_leader_callout(self, cr, callout, pixels_per_inch, is_preview=False):
        """Draw a single leader callout with arrowhead, elbow, landing shoulder, and multiline text."""
        tip = getattr(callout, 'tip', (0.0, 0.0))
        elbow = getattr(callout, 'elbow', tip)
        shoulder = getattr(callout, 'shoulder', elbow)
        text = getattr(callout, 'text', '')
        text_size = getattr(callout, 'text_size', 12.0)
        box_border = getattr(callout, 'box_border', False)
        arrow_type = getattr(callout, 'arrow_type', 'arrow')
        palette = self.get_2d_palette(printing=bool(getattr(self, "_print_line_weights", None)))
        color = resolve_object_color(
            self, callout, getattr(callout, 'color', (0.0, 0.0, 0.0)), palette=palette
        )

        is_selected = False
        if not is_preview:
            is_selected = any(
                item.get("type") == "leader_callout" and item.get("object") is callout
                for item in self.selected_items
            )

        cr.save()

        if is_preview:
            cr.set_source_rgba(color[0], color[1], color[2], 0.5)
        elif is_selected:
            cr.set_source_rgb(*canvas_accent_blue(palette))
        else:
            opacity = 1.0
            if hasattr(self, 'get_object_opacity'):
                opacity = self.get_object_opacity(callout)
            cr.set_source_rgba(color[0], color[1], color[2], opacity)

        line_width = resolve_stroke_width(
            self, "dimensions", 1.0, self.zoom * pixels_per_inch, obj=callout
        )
        if is_selected:
            line_width *= 2.0
        cr.set_line_width(line_width)

        apply_line_style_dash(
            cr,
            resolve_line_style(self, callout, getattr(callout, 'line_style', 'solid')),
            self.zoom * pixels_per_inch,
        )

        # Draw leader lines
        cr.move_to(tip[0], tip[1])
        cr.line_to(elbow[0], elbow[1])
        cr.line_to(shoulder[0], shoulder[1])
        cr.stroke()

        # Arrowhead / Tip marker
        dx = elbow[0] - tip[0]
        dy = elbow[1] - tip[1]
        dist = math.hypot(dx, dy)
        if dist > 1e-4:
            ang = math.atan2(dy, dx)
            if arrow_type == "arrow":
                arrow_len = 10.0 / (self.zoom * pixels_per_inch)
                arrow_w = 25.0 * math.pi / 180.0
                cr.move_to(tip[0], tip[1])
                cr.line_to(tip[0] + arrow_len * math.cos(ang + arrow_w),
                           tip[1] + arrow_len * math.sin(ang + arrow_w))
                cr.line_to(tip[0] + arrow_len * math.cos(ang - arrow_w),
                           tip[1] + arrow_len * math.sin(ang - arrow_w))
                cr.close_path()
                cr.fill()
            elif arrow_type == "dot":
                dot_r = 3.5 / (self.zoom * pixels_per_inch)
                cr.arc(tip[0], tip[1], dot_r, 0, 2 * math.pi)
                cr.fill()
            elif arrow_type == "slash":
                tick_len = 6.0 / (self.zoom * pixels_per_inch)
                slash_ang = ang + math.pi / 4.0
                cr.move_to(tip[0] - tick_len * math.cos(slash_ang), tip[1] - tick_len * math.sin(slash_ang))
                cr.line_to(tip[0] + tick_len * math.cos(slash_ang), tip[1] + tick_len * math.sin(slash_ang))
                cr.stroke()
            elif arrow_type == "open_arrow":
                arrow_len = 8.0 / (self.zoom * pixels_per_inch)
                arrow_w = 25.0 * math.pi / 180.0
                cr.move_to(tip[0] + arrow_len * math.cos(ang + arrow_w),
                           tip[1] + arrow_len * math.sin(ang + arrow_w))
                cr.line_to(tip[0], tip[1])
                cr.line_to(tip[0] + arrow_len * math.cos(ang - arrow_w),
                           tip[1] + arrow_len * math.sin(ang - arrow_w))
                cr.stroke()

        # Multiline text at shoulder
        lines = text.split("\n") if text else ["Note"]
        cr.select_font_face("Sans", 0, 0)
        cr.set_font_size(text_size / (self.zoom * pixels_per_inch))

        line_height = (text_size * 1.3) / (self.zoom * pixels_per_inch)
        max_w = 0.0
        for l in lines:
            ext = cr.text_extents(l)
            if ext.width > max_w:
                max_w = ext.width

        total_h = len(lines) * line_height
        pad = 4.0 / (self.zoom * pixels_per_inch)

        # Right-facing vs left-facing shoulder
        is_right = (shoulder[0] >= elbow[0])
        if is_right:
            box_x = shoulder[0] + pad
        else:
            box_x = shoulder[0] - max_w - pad * 3

        box_y = shoulder[1] - total_h / 2.0 - pad
        box_w = max_w + pad * 2
        box_h = total_h + pad * 2

        # Background backing matching active 2D canvas theme
        cr.save()
        cr.set_source_rgba(*canvas_label_bg(palette, 0.92))
        cr.rectangle(box_x, box_y, box_w, box_h)
        cr.fill()
        if box_border:
            if is_selected:
                cr.set_source_rgb(*canvas_accent_blue(palette))
            else:
                cr.set_source_rgba(color[0], color[1], color[2], 1.0)
            cr.set_line_width(1.0 / (self.zoom * pixels_per_inch))
            cr.rectangle(box_x, box_y, box_w, box_h)
            cr.stroke()
        cr.restore()

        # Render text lines
        if is_selected:
            cr.set_source_rgb(*canvas_accent_blue(palette))
        else:
            cr.set_source_rgba(color[0], color[1], color[2], 1.0)

        for idx, line_str in enumerate(lines):
            ty = box_y + pad + (idx + 0.85) * line_height
            cr.move_to(box_x + pad, ty)
            cr.show_text(line_str)

        # Selection handles
        if is_selected and not (hasattr(self, "is_object_in_group") and self.is_object_in_group(callout)):
            handle_r = 4.0 / (self.zoom * pixels_per_inch)
            for h_pt in (tip, elbow, shoulder):
                cr.arc(h_pt[0], h_pt[1], handle_r, 0, 2 * math.pi)
                cr.set_source_rgb(0.0, 0.4, 0.8)
                cr.fill_preserve()
                cr.set_source_rgb(1.0, 1.0, 1.0)
                cr.set_line_width(1.0 / (self.zoom * pixels_per_inch))
                cr.stroke()

        cr.restore()


    def _draw_circle(self, cr, circle, is_preview=False):
        """Draw a circle object."""
        if not circle.radius or circle.radius <= 0:
            return

        cx, cy = circle.center
        
        cr.save()
        cr.new_path()  # Clear any leftover path state from previous drawing operations
        
        # Selection check
        is_selected = False
        if not is_preview:
            is_selected = any(
                (item.get("type") == "circle" and item.get("object") is circle) or
                (item.get("type") == "circle_handle" and item.get("object")[0] is circle)
                for item in self.selected_items
            )

        pixels_per_inch = getattr(self.config, "PIXELS_PER_INCH", 2.0)
        palette = self.get_2d_palette(printing=bool(getattr(self, "_print_line_weights", None)))
        line_width = resolve_stroke_width(
            self, "drafting", 1.0, self.zoom * pixels_per_inch, obj=circle
        )
        
        if is_selected:
            cr.set_source_rgb(1, 0, 0)
            line_width *= 2.0
        else:
            color = resolve_object_color(
                self, circle, getattr(circle, 'color', (0, 0, 0)), palette=palette
            )
            opacity = 1.0
            if hasattr(self, 'get_object_opacity'):
                opacity = self.get_object_opacity(circle)
            cr.set_source_rgba(color[0], color[1], color[2], opacity)
        
        cr.set_line_width(line_width)
        
        apply_line_style_dash(
            cr,
            resolve_line_style(self, circle, getattr(circle, 'line_style', 'solid')),
            self.zoom * pixels_per_inch,
        )
            
        cr.arc(cx, cy, circle.radius, 0, 2 * math.pi)
        cr.stroke()

        if is_selected and not (hasattr(self, "is_object_in_group") and self.is_object_in_group(circle)):
            # Draw handle at 0 degrees (right side)
            handle_radius = (self.handle_radius - 7) / (self.zoom * pixels_per_inch)
            hx = cx + circle.radius
            hy = cy
            
            cr.set_source_rgba(1, 1, 0, 1.0)  # Yellow fill
            cr.arc(hx, hy, handle_radius, 0, 2 * math.pi)
            cr.fill()
            
            cr.set_source_rgba(0, 0, 0, 1.0)  # Black border
            cr.set_line_width(1.0 / (self.zoom * pixels_per_inch))
            cr.arc(hx, hy, handle_radius, 0, 2 * math.pi)
            cr.stroke()
        
        cr.restore()


    def _draw_arc(self, cr, arc, is_preview=False):
        """Draw an arc object."""
        if not arc.radius or arc.radius <= 0:
            return

        cx, cy = arc.center
        
        cr.save()
        cr.new_path()  # Clear any leftover path state from previous drawing operations
        
        # Selection check
        is_selected = False
        if not is_preview:
            is_selected = any(
                (item.get("type") == "arc" and item.get("object") is arc) or
                (item.get("type") == "arc_handle" and item.get("object")[0] is arc)
                for item in self.selected_items
            )

        pixels_per_inch = getattr(self.config, "PIXELS_PER_INCH", 2.0)
        palette = self.get_2d_palette(printing=bool(getattr(self, "_print_line_weights", None)))
        line_width = resolve_stroke_width(
            self, "drafting", 1.0, self.zoom * pixels_per_inch, obj=arc
        )
        
        if is_selected:
            cr.set_source_rgb(1, 0, 0)
            line_width *= 2.0
        else:
            color = resolve_object_color(
                self, arc, getattr(arc, 'color', (0, 0, 0)), palette=palette
            )
            opacity = 1.0
            if hasattr(self, 'get_object_opacity'):
                opacity = self.get_object_opacity(arc)
            cr.set_source_rgba(color[0], color[1], color[2], opacity)
        
        cr.set_line_width(line_width)
        
        apply_line_style_dash(
            cr,
            resolve_line_style(self, arc, getattr(arc, 'line_style', 'solid')),
            self.zoom * pixels_per_inch,
        )
            
        # Calculate angle difference to determine arc direction
        angle_diff = arc.end_angle - arc.start_angle
        # Normalize to -2π to 2π range
        while angle_diff > math.pi:
            angle_diff -= 2 * math.pi
        while angle_diff < -math.pi:
            angle_diff += 2 * math.pi
        
        # Use arc_negative for clockwise arcs (negative angle difference)
        if angle_diff < 0:
            cr.arc_negative(cx, cy, arc.radius, arc.start_angle, arc.end_angle)
        else:
            cr.arc(cx, cy, arc.radius, arc.start_angle, arc.end_angle)
        cr.stroke()

        if is_selected and not (hasattr(self, "is_object_in_group") and self.is_object_in_group(arc)):
            handle_radius = (self.handle_radius - 7) / (self.zoom * pixels_per_inch)

            # Start Handle
            sx = cx + arc.radius * math.cos(arc.start_angle)
            sy = cy + arc.radius * math.sin(arc.start_angle)
            
            # End Handle
            ex = cx + arc.radius * math.cos(arc.end_angle)
            ey = cy + arc.radius * math.sin(arc.end_angle)

            # Mid selection handle (strictly for radius adjustment)
            # Calculate mid angle. Handle wrap around logic for "mid"
            # If we draw from start to end CW/CCW? 
            # Cairo arc is Clockwise from start to end? No, Cairo is angle1 to angle2... 
            # actually cairo.arc adds path from current point to start of arc, then adds circle segment CW?
            # cairo.arc is clockwise by default? Wait.
            # `cairo_arc` adds a circular arc... from angle1 to angle2... 
            # Angles increase clockwise in cairo (y down).
            # So start_angle to end_angle is the "positive" direction (Clockwise).
            
            mid_angle = arc.start_angle + angle_diff / 2
            mx = cx + arc.radius * math.cos(mid_angle)
            my = cy + arc.radius * math.sin(mid_angle)

            handles = [(sx, sy), (ex, ey), (mx, my)]
            
            for hx, hy in handles:
                cr.set_source_rgba(1, 1, 0, 1.0)
                cr.arc(hx, hy, handle_radius, 0, 2 * math.pi)
                cr.fill()
                cr.set_source_rgba(0, 0, 0, 1.0)
                cr.set_line_width(1.0 / (self.zoom * pixels_per_inch))
                cr.arc(hx, hy, handle_radius, 0, 2 * math.pi)
                cr.stroke()
        
        cr.restore()

