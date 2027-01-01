"""Circle, arc, and polyline property editor widgets for PropertiesDock."""

from __future__ import annotations

import math

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gdk, Gtk  # noqa: E402

from .properties_chrome import (  # noqa: E402
    _notify_canvas_changed,
)
from .unit_widgets import LengthSpinAdapter  # noqa: E402


class CirclePropertiesWidget(Gtk.Box):
    def __init__(self):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        self.current_circles = []
        self._block_updates = False

        # Frame
        frame = Gtk.Frame(label="Circle Properties")
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        box.set_margin_top(6)
        box.set_margin_bottom(6)
        box.set_margin_start(6)
        box.set_margin_end(6)
        frame.set_child(box)
        self.append(frame)

        # Radius
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        r_lbl = Gtk.Label(label="Radius:")
        row.append(r_lbl)
        self.radius_spin = Gtk.SpinButton.new_with_range(1, 10000, 1)
        self.radius_spin.set_digits(2)
        self._radius_adapter = LengthSpinAdapter(
            self.radius_spin,
            1.0,
            10000.0,
            1.0,
            2,
            initial_in=12.0,
            label=r_lbl,
            label_template="Radius ({unit}):",
        )
        self.radius_spin.connect("value-changed", self.on_radius_changed)
        row.append(self.radius_spin)
        box.append(row)

        # Line Style
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        row.append(Gtk.Label(label="Line Style:"))
        self.line_style_combo = Gtk.ComboBoxText()
        self.line_style_combo.append_text("solid")
        self.line_style_combo.append_text("dashed")
        self.line_style_combo.connect("changed", self.on_line_style_changed)
        row.append(self.line_style_combo)
        box.append(row)

        # Color
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        row.append(Gtk.Label(label="Color:"))
        self.color_button = Gtk.ColorButton()
        self.color_button.connect("color-set", self.on_color_changed)
        row.append(self.color_button)
        box.append(row)

    def on_radius_changed(self, spin):
        if self._block_updates or not self.current_circles:
            return
        radius = self._radius_adapter.read_inches()
        for circle in self.current_circles:
            circle.radius = radius
        self.emit_property_changed()

    def on_line_style_changed(self, combo):
        if self._block_updates or not self.current_circles:
            return
        style = combo.get_active_text()
        if style:
            for circle in self.current_circles:
                circle.line_style = style
        self.emit_property_changed()

    def on_color_changed(self, color_button):
        if self._block_updates or not self.current_circles:
            return
        rgba = color_button.get_rgba()
        color = (rgba.red, rgba.green, rgba.blue)
        for circle in self.current_circles:
            circle.color = color
        self.emit_property_changed()

    def emit_property_changed(self):
        _notify_canvas_changed(getattr(self, "canvas", None))

    def refresh_unit_labels(self) -> None:
        prev_block = self._block_updates
        self._block_updates = True
        try:
            self._radius_adapter.refresh_units()
        finally:
            self._block_updates = prev_block

    def set_circle(self, circles):
        self._block_updates = True
        if not isinstance(circles, list):
            circles = [circles]
        self.current_circles = circles

        if not circles:
            self._block_updates = False
            return

        first = circles[0]

        # Radius
        # Check if all same
        self._radius_adapter.set_inches(float(first.radius))

        # Line Style
        style = getattr(first, 'line_style', 'solid')
        if style == 'dashed':
            self.line_style_combo.set_active(1)
        else:
            self.line_style_combo.set_active(0)

        # Color
        color = getattr(first, 'color', (0.0, 0.0, 0.0))
        from gi.repository import Gdk
        rgba = Gdk.RGBA()
        rgba.red, rgba.green, rgba.blue, rgba.alpha = color[0], color[1], color[2], 1.0
        self.color_button.set_rgba(rgba)

        self._block_updates = False


class ArcPropertiesWidget(Gtk.Box):
    def __init__(self):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        self.current_arcs = []
        self._block_updates = False

        # Frame
        frame = Gtk.Frame(label="Arc Properties")
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        box.set_margin_top(6)
        box.set_margin_bottom(6)
        box.set_margin_start(6)
        box.set_margin_end(6)
        frame.set_child(box)
        self.append(frame)

        # Radius
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        r_lbl = Gtk.Label(label="Radius:")
        row.append(r_lbl)
        self.radius_spin = Gtk.SpinButton.new_with_range(1, 10000, 1)
        self.radius_spin.set_digits(2)
        self._radius_adapter = LengthSpinAdapter(
            self.radius_spin,
            1.0,
            10000.0,
            1.0,
            2,
            initial_in=12.0,
            label=r_lbl,
            label_template="Radius ({unit}):",
        )
        self.radius_spin.connect("value-changed", self.on_radius_changed)
        row.append(self.radius_spin)
        box.append(row)

        # Start Angle (degrees)
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        row.append(Gtk.Label(label="Start Angle (°):"))
        self.start_angle_spin = Gtk.SpinButton.new_with_range(-360, 360, 1)
        self.start_angle_spin.connect("value-changed", self.on_angles_changed)
        row.append(self.start_angle_spin)
        box.append(row)

        # End Angle (degrees)
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        row.append(Gtk.Label(label="End Angle (°):"))
        self.end_angle_spin = Gtk.SpinButton.new_with_range(-360, 360, 1)
        self.end_angle_spin.connect("value-changed", self.on_angles_changed)
        row.append(self.end_angle_spin)
        box.append(row)

        # Line Style
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        row.append(Gtk.Label(label="Line Style:"))
        self.line_style_combo = Gtk.ComboBoxText()
        self.line_style_combo.append_text("solid")
        self.line_style_combo.append_text("dashed")
        self.line_style_combo.connect("changed", self.on_line_style_changed)
        row.append(self.line_style_combo)
        box.append(row)

        # Color
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        row.append(Gtk.Label(label="Color:"))
        self.color_button = Gtk.ColorButton()
        self.color_button.connect("color-set", self.on_color_changed)
        row.append(self.color_button)
        box.append(row)

    def on_radius_changed(self, spin):
        if self._block_updates or not self.current_arcs:
            return
        radius = self._radius_adapter.read_inches()
        for arc in self.current_arcs:
            arc.radius = radius
        self.emit_property_changed()

    def on_angles_changed(self, spin):
        if self._block_updates or not self.current_arcs:
            return
        # Convert degrees to radians
        start_deg = self.start_angle_spin.get_value()
        end_deg = self.end_angle_spin.get_value()
        
        # Ensure end > start? Not necessarily required by math, but usually arc is CCW
        
        for arc in self.current_arcs:
            arc.start_angle = math.radians(start_deg)
            arc.end_angle = math.radians(end_deg)
        self.emit_property_changed()

    def on_line_style_changed(self, combo):
        if self._block_updates or not self.current_arcs:
            return
        style = combo.get_active_text()
        if style:
            for arc in self.current_arcs:
                arc.line_style = style
        self.emit_property_changed()

    def on_color_changed(self, color_button):
        if self._block_updates or not self.current_arcs:
            return
        rgba = color_button.get_rgba()
        color = (rgba.red, rgba.green, rgba.blue)
        for arc in self.current_arcs:
            arc.color = color
        self.emit_property_changed()

    def emit_property_changed(self):
        _notify_canvas_changed(getattr(self, "canvas", None))

    def refresh_unit_labels(self) -> None:
        prev_block = self._block_updates
        self._block_updates = True
        try:
            self._radius_adapter.refresh_units()
        finally:
            self._block_updates = prev_block

    def set_arc(self, arcs):
        self._block_updates = True
        if not isinstance(arcs, list):
            arcs = [arcs]
        self.current_arcs = arcs

        if not arcs:
            self._block_updates = False
            return

        first = arcs[0]

        # Radius
        self._radius_adapter.set_inches(float(first.radius))

        # Angles (radians to degrees)
        import math
        self.start_angle_spin.set_value(math.degrees(first.start_angle))
        self.end_angle_spin.set_value(math.degrees(first.end_angle))

        # Line Style
        style = getattr(first, 'line_style', 'solid')
        if style == 'dashed':
            self.line_style_combo.set_active(1)
        else:
            self.line_style_combo.set_active(0)

        # Color
        color = getattr(first, 'color', (0.0, 0.0, 0.0))
        from gi.repository import Gdk
        rgba = Gdk.RGBA()
        rgba.red, rgba.green, rgba.blue, rgba.alpha = color[0], color[1], color[2], 1.0
        self.color_button.set_rgba(rgba)

        self._block_updates = False


class PolylinePropertiesWidget(Gtk.Box):
    def __init__(self):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        self.current_polylines = []
        self._block_updates = False

        # Frame
        frame = Gtk.Frame(label="Polyline Properties")
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        box.set_margin_top(6)
        box.set_margin_bottom(6)
        box.set_margin_start(6)
        box.set_margin_end(6)
        frame.set_child(box)
        self.append(frame)

        # Line Style
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        row.append(Gtk.Label(label="Line Style:"))
        self.line_style_combo = Gtk.ComboBoxText()
        self.line_style_combo.append_text("solid")
        self.line_style_combo.append_text("dashed")
        self.line_style_combo.connect("changed", self.on_line_style_changed)
        row.append(self.line_style_combo)
        box.append(row)

        # Color
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        row.append(Gtk.Label(label="Color:"))
        self.color_button = Gtk.ColorButton()
        self.color_button.connect("color-set", self.on_color_changed)
        row.append(self.color_button)
        box.append(row)

    def on_line_style_changed(self, combo):
        if self._block_updates or not self.current_polylines:
            return
        style = combo.get_active_text()
        if style:
            for pl in self.current_polylines:
                pl.style = style
        self.emit_property_changed()

    def on_color_changed(self, color_button):
        if self._block_updates or not self.current_polylines:
            return
        rgba = color_button.get_rgba()
        color = (rgba.red, rgba.green, rgba.blue)
        for pl in self.current_polylines:
            pl.color = color
        self.emit_property_changed()

    def emit_property_changed(self):
        _notify_canvas_changed(getattr(self, "canvas", None))

    def set_polyline(self, polylines):
        self._block_updates = True
        if not isinstance(polylines, list):
            polylines = [polylines]
        self.current_polylines = polylines

        if not polylines:
            self._block_updates = False
            return

        first = polylines[0]

        # Line Style
        style = getattr(first, 'style', 'solid')
        if style == 'dashed':
            self.line_style_combo.set_active(1)
        else:
            self.line_style_combo.set_active(0)

        # Color
        color = getattr(first, 'color', (0.0, 0.0, 0.0))
        from gi.repository import Gdk
        rgba = Gdk.RGBA()
        rgba.red, rgba.green, rgba.blue, rgba.alpha = color[0], color[1], color[2], 1.0
        self.color_button.set_rgba(rgba)

        self._block_updates = False

