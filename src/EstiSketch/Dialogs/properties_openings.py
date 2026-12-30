"""Window and door property editor widgets for PropertiesDock."""

from __future__ import annotations

import json
import os

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gtk  # noqa: E402

from ..components import (  # noqa: E402
    BARN_DOOR_TYPES,
    DOOR_PANEL_MATERIALS,
    normalize_door_panel_material,
)
from ..geometry.moldings import (  # noqa: E402
    CASING_PROFILES,
    normalize_casing_profile,
)
from ..measurement_utils import (  # noqa: E402
    format_metric,
    is_metric,
)
from .properties_chrome import (  # noqa: E402
    _notify_canvas_changed,
)


class WindowPropertiesWidget(Gtk.Box):
    def __init__(self):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        # List of (wall, window, ratio) tuples for multi-editing
        self.current_windows = []
        self._block_updates = False

        # Load window sizes from config file
        # Go up one level from Dialogs to root, then into Resources
        config_path = os.path.join(
            os.path.dirname(
                os.path.dirname(__file__)),
            'Resources',
            'window_door_sizes.json')
        with open(config_path, 'r') as f:
            config = json.load(f)

        # Properties frame
        frame = Gtk.Frame(label="Window Properties")
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        box.set_margin_top(6)
        box.set_margin_bottom(6)
        box.set_margin_start(6)
        box.set_margin_end(6)
        frame.set_child(box)
        self.append(frame)

        # Window Type
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        row.append(Gtk.Label(label="Type:"))
        self.type_combo = Gtk.ComboBoxText()
        for window_type in config.get(
            'window_types', [
                "double-hung", "sliding", "fixed"]):
            self.type_combo.append_text(window_type)
        self.type_combo.connect("changed", self.on_type_changed)
        row.append(self.type_combo)
        box.append(row)

        # Width
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        row.append(Gtk.Label(label="Width:"))
        self.width_combo = Gtk.ComboBoxText()
        for width in config.get(
            'window_widths', [
                '24"', '30"', '36"', 'Custom']):
            self.width_combo.append_text(width)
        self.width_combo.connect("changed", self.on_width_changed)
        row.append(self.width_combo)
        box.append(row)

        # Height
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        row.append(Gtk.Label(label="Height:"))
        self.height_combo = Gtk.ComboBoxText()
        for height in config.get(
            'window_heights', [
                '36"', '48"', '60"', 'Custom']):
            self.height_combo.append_text(height)
        self.height_combo.connect("changed", self.on_height_changed)
        row.append(self.height_combo)
        box.append(row)

        # Elevation (height above floor)
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        row.append(Gtk.Label(label="Elevation:"))
        self.elevation_spin = Gtk.SpinButton.new_with_range(0, 120, 1)
        self.elevation_spin.set_digits(1)
        self.elevation_spin.connect("value-changed", self.on_elevation_changed)
        row.append(self.elevation_spin)
        label = Gtk.Label(label='inches')
        row.append(label)
        box.append(row)

        # Casing Profile
        casing_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        casing_row.append(Gtk.Label(label="Casing:"))
        self.casing_profile_combo = Gtk.ComboBoxText()
        for cid, clabel in CASING_PROFILES:
            self.casing_profile_combo.append(cid, clabel)
        self.casing_profile_combo.set_active_id("standard")
        self.casing_profile_combo.set_hexpand(True)
        self.casing_profile_combo.connect("changed", self.on_casing_profile_changed)
        casing_row.append(self.casing_profile_combo)
        box.append(casing_row)

    def on_type_changed(self, combo):
        if self._block_updates or not self.current_windows:
            return
        window_type = combo.get_active_text()
        if window_type:
            for wall, window, ratio in self.current_windows:
                window.window_type = window_type
        self.emit_property_changed()

    def on_width_changed(self, combo):
        if self._block_updates or not self.current_windows:
            return
        text = combo.get_active_text()
        if not text or text.lower() == "custom":
            return

        try:
            width = float(text.strip('"'))
            for wall, window, ratio in self.current_windows:
                window.width = width
            self.emit_property_changed()
        except ValueError:
            pass

    def on_height_changed(self, combo):
        if self._block_updates or not self.current_windows:
            return
        text = combo.get_active_text()
        if not text or text.lower() == "custom":
            return

        try:
            height = float(text.strip('"'))
            for wall, window, ratio in self.current_windows:
                window.height = height
            self.emit_property_changed()
        except ValueError:
            pass

    def on_elevation_changed(self, spin):
        if self._block_updates or not self.current_windows:
            return
        elevation = spin.get_value()
        for wall, window, ratio in self.current_windows:
            # Store elevation on window object
            window.elevation = elevation
        self.emit_property_changed()

    def on_casing_profile_changed(self, combo: Gtk.ComboBoxText) -> None:
        if self._block_updates or not self.current_windows:
            return
        profile = normalize_casing_profile(combo.get_active_id() or "standard")
        for _wall, window, _ratio in self.current_windows:
            window.casing_profile = profile
        self.emit_property_changed()

    def emit_property_changed(self):
        if hasattr(self, "canvas") and self.canvas:
            self.canvas.save_state()
            _notify_canvas_changed(self.canvas)

    def _find_combo_index(self, combo, value):
        """Find index of value in combo box"""
        model = combo.get_model()
        for i, row in enumerate(model):
            if row[0] == value:
                return i
        return 0

    def set_window(self, window_items):
        """Set window properties. Accepts either a single (wall, window, ratio) tuple or a list of them."""
        self._block_updates = True

        # Normalize to list
        if not isinstance(window_items, list):
            window_items = [window_items]

        self.current_windows = window_items

        if not window_items:
            self._block_updates = False
            return

        # Use first window as reference for displaying values
        wall, first_window, ratio = window_items[0]

        # Window Type
        idx = self._find_combo_index(self.type_combo, first_window.window_type)
        self.type_combo.set_active(idx)

        # Width
        width_str = f'{int(first_window.width)}"'
        idx = self._find_combo_index(self.width_combo, width_str)
        self.width_combo.set_active(idx if idx > 0 else 0)

        # Height
        height_str = f'{int(first_window.height)}"'
        idx = self._find_combo_index(self.height_combo, height_str)
        self.height_combo.set_active(idx if idx > 0 else 0)

        # Elevation
        # Calculate default elevation if not set
        elevation = getattr(first_window, 'elevation', None)
        if elevation is None:
            # Default: wall_height - header_height - window_height
            # Assuming 8' wall and 12" header for now
            wall_height = 96.0  # 8 feet in inches
            header_height = 12.0  # 12 inches
            elevation = wall_height - header_height - first_window.height
            first_window.elevation = elevation

        self.elevation_spin.set_value(elevation)
        self.casing_profile_combo.set_active_id(
            normalize_casing_profile(getattr(first_window, "casing_profile", "standard"))
        )

        self._block_updates = False


class DoorPropertiesWidget(Gtk.Box):
    def __init__(self):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        # List of (wall, door, ratio) tuples for multi-editing
        self.current_doors = []
        self._block_updates = False

        # Load door sizes from config file
        # Go up one level from Dialogs to root, then into Resources
        config_path = os.path.join(
            os.path.dirname(
                os.path.dirname(__file__)),
            'Resources',
            'window_door_sizes.json')
        with open(config_path, 'r') as f:
            config = json.load(f)

        # Properties frame
        frame = Gtk.Frame(label="Door Properties")
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        box.set_margin_top(6)
        box.set_margin_bottom(6)
        box.set_margin_start(6)
        box.set_margin_end(6)
        frame.set_child(box)
        self.append(frame)

        # Door Type
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        row.append(Gtk.Label(label="Type:"))
        self.type_combo = Gtk.ComboBoxText()
        for door_type in config.get(
            'door_types', [
                "single", "double", "sliding"]):
            self.type_combo.append_text(door_type)
        self.type_combo.connect("changed", self.on_type_changed)
        row.append(self.type_combo)
        box.append(row)

        # Width
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        row.append(Gtk.Label(label="Width:"))
        self.width_combo = Gtk.ComboBoxText()
        for width in config.get(
            'door_widths', [
                '30"', '32"', '36"', 'Custom']):
            self.width_combo.append_text(width)
        self.width_combo.connect("changed", self.on_width_changed)
        row.append(self.width_combo)
        box.append(row)

        # Pocket door rough frame width readout (2 * callout + 2")
        self.pocket_width_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self.pocket_width_row.append(Gtk.Label(label="Pocket Frame Width:"))
        self.pocket_width_label = Gtk.Label(label="")
        self.pocket_width_row.append(self.pocket_width_label)
        self.pocket_width_row.set_visible(False)
        box.append(self.pocket_width_row)

        # Height
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        row.append(Gtk.Label(label="Height:"))
        self.height_combo = Gtk.ComboBoxText()
        for height in config.get(
            'door_heights', [
                '78"', '80"', '84"', 'Custom']):
            self.height_combo.append_text(height)
        self.height_combo.connect("changed", self.on_height_changed)
        row.append(self.height_combo)
        box.append(row)

        # Swing
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        row.append(Gtk.Label(label="Swing:"))
        self.swing_combo = Gtk.ComboBoxText()
        for swing in ["left", "right"]:
            self.swing_combo.append_text(swing)
        self.swing_combo.connect("changed", self.on_swing_changed)
        row.append(self.swing_combo)
        box.append(row)

        # Orientation
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        row.append(Gtk.Label(label="Orientation:"))
        self.orientation_combo = Gtk.ComboBoxText()
        for orientation in ["inswing", "outswing"]:
            self.orientation_combo.append_text(orientation)
        self.orientation_combo.connect("changed", self.on_orientation_changed)
        row.append(self.orientation_combo)
        box.append(row)

        # Panel Material (for site-built barn swing doors)
        self.panel_material_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self.panel_material_row.append(Gtk.Label(label="Panel Material:"))
        self.panel_material_combo = Gtk.ComboBoxText()
        for mat in DOOR_PANEL_MATERIALS:
            self.panel_material_combo.append(mat, mat)
        self.panel_material_combo.set_active_id("T-111")
        self.panel_material_combo.set_hexpand(True)
        self.panel_material_combo.connect("changed", self.on_panel_material_changed)
        self.panel_material_row.append(self.panel_material_combo)
        self.panel_material_row.set_visible(False)
        box.append(self.panel_material_row)

        # Casing Profile
        casing_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        casing_row.append(Gtk.Label(label="Casing:"))
        self.casing_profile_combo = Gtk.ComboBoxText()
        for cid, clabel in CASING_PROFILES:
            self.casing_profile_combo.append(cid, clabel)
        self.casing_profile_combo.set_active_id("standard")
        self.casing_profile_combo.set_hexpand(True)
        self.casing_profile_combo.connect("changed", self.on_casing_profile_changed)
        casing_row.append(self.casing_profile_combo)
        box.append(casing_row)

    def _update_pocket_width_label(self) -> None:
        """Display the pocket rough-frame width (``2 * w + 2``) when a pocket door is selected."""
        if not self.current_doors:
            self.pocket_width_row.set_visible(False)
            return
        pocket_doors = [
            d for _w, d, _r in self.current_doors if getattr(d, "door_type", "") == "pocket"
        ]
        if not pocket_doors:
            self.pocket_width_row.set_visible(False)
            return
        from ..geometry.wall_chain import pocket_door_total_width
        from ..measurement_utils import format_ft_in
        total_w = pocket_door_total_width(pocket_doors[0].width)
        if is_metric():
            self.pocket_width_label.set_text(format_metric(total_w))
        else:
            self.pocket_width_label.set_text(f'{format_ft_in(total_w)} ({total_w:g}")')
        self.pocket_width_row.set_visible(True)

    def _update_panel_material_visibility(self) -> None:
        """Show the panel material selector when a site-built barn swing door is selected."""
        if not self.current_doors:
            self.panel_material_row.set_visible(False)
            return
        has_barn = any(
            (getattr(d, "door_type", "") or "").strip().lower().replace("_", " ")
            in BARN_DOOR_TYPES
            for _w, d, _r in self.current_doors
        )
        self.panel_material_row.set_visible(has_barn)

    def on_panel_material_changed(self, combo: Gtk.ComboBoxText) -> None:
        if self._block_updates or not self.current_doors:
            return
        mat = normalize_door_panel_material(combo.get_active_id() or "T-111")
        for _wall, door, _ratio in self.current_doors:
            door.panel_material = mat
        self.emit_property_changed()

    def on_type_changed(self, combo):
        if self._block_updates or not self.current_doors:
            return
        door_type = combo.get_active_text()
        if door_type:
            norm_new = door_type.strip().lower().replace("_", " ")
            switched_to_barn = False
            for wall, door, ratio in self.current_doors:
                prev_norm = (getattr(door, "door_type", "") or "").strip().lower().replace("_", " ")
                door.door_type = door_type
                if norm_new in BARN_DOOR_TYPES and prev_norm not in BARN_DOOR_TYPES:
                    door.orientation = "outswing"
                    switched_to_barn = True
            if switched_to_barn:
                was_blocked = self._block_updates
                self._block_updates = True
                try:
                    self.orientation_combo.set_active(
                        self._find_combo_index(self.orientation_combo, "outswing")
                    )
                finally:
                    self._block_updates = was_blocked
        self._update_pocket_width_label()
        self._update_panel_material_visibility()
        self.emit_property_changed()

    def on_width_changed(self, combo):
        if self._block_updates or not self.current_doors:
            return
        text = combo.get_active_text()
        if not text or text.lower() == "custom":
            return

        try:
            width = float(text.strip('"'))
            for wall, door, ratio in self.current_doors:
                door.width = width
            self._update_pocket_width_label()
            self.emit_property_changed()
        except ValueError:
            pass

    def on_height_changed(self, combo):
        if self._block_updates or not self.current_doors:
            return
        text = combo.get_active_text()
        if not text or text.lower() == "custom":
            return

        try:
            height = float(text.strip('"'))
            for wall, door, ratio in self.current_doors:
                door.height = height
            self.emit_property_changed()
        except ValueError:
            pass

    def on_swing_changed(self, combo):
        if self._block_updates or not self.current_doors:
            return
        swing = combo.get_active_text()
        if swing:
            for wall, door, ratio in self.current_doors:
                door.swing = swing
        self.emit_property_changed()

    def on_orientation_changed(self, combo):
        if self._block_updates or not self.current_doors:
            return
        orientation = combo.get_active_text()
        if orientation:
            for wall, door, ratio in self.current_doors:
                door.orientation = orientation
        self.emit_property_changed()

    def on_casing_profile_changed(self, combo: Gtk.ComboBoxText) -> None:
        if self._block_updates or not self.current_doors:
            return
        profile = normalize_casing_profile(combo.get_active_id() or "standard")
        for _wall, door, _ratio in self.current_doors:
            door.casing_profile = profile
        self.emit_property_changed()

    def emit_property_changed(self):
        if hasattr(self, "canvas") and self.canvas:
            self.canvas.save_state()
            _notify_canvas_changed(self.canvas)

    def _find_combo_index(self, combo, value):
        """Find index of value in combo box"""
        model = combo.get_model()
        for i, row in enumerate(model):
            if row[0] == value:
                return i
        return 0

    def set_door(self, door_items):
        """Set door properties. Accepts either a single (wall, door, ratio) tuple or a list of them."""
        self._block_updates = True

        # Normalize to list
        if not isinstance(door_items, list):
            door_items = [door_items]

        self.current_doors = door_items

        if not door_items:
            self._block_updates = False
            return

        # Use first door as reference for displaying values
        wall, first_door, ratio = door_items[0]

        # Door Type (normalize legacy underscore variants such as double_bi-fold)
        door_type = (getattr(first_door, "door_type", "single") or "single").strip().replace("_", " ")
        if door_type.lower() == "door frame":
            door_type = "frame"
        idx = self._find_combo_index(self.type_combo, door_type)
        self.type_combo.set_active(idx)

        # Width
        width_str = f'{int(first_door.width)}"'
        idx = self._find_combo_index(self.width_combo, width_str)
        self.width_combo.set_active(idx if idx > 0 else 0)

        # Height
        height_str = f'{int(first_door.height)}"'
        idx = self._find_combo_index(self.height_combo, height_str)
        self.height_combo.set_active(idx if idx > 0 else 0)

        # Swing
        idx = self._find_combo_index(self.swing_combo, first_door.swing)
        self.swing_combo.set_active(idx)

        # Orientation
        idx = self._find_combo_index(
            self.orientation_combo,
            first_door.orientation)
        self.orientation_combo.set_active(idx)
        self.casing_profile_combo.set_active_id(
            normalize_casing_profile(getattr(first_door, "casing_profile", "standard"))
        )
        self.panel_material_combo.set_active_id(
            normalize_door_panel_material(getattr(first_door, "panel_material", "T-111"))
        )

        self._update_pocket_width_label()
        self._update_panel_material_visibility()
        self._block_updates = False

