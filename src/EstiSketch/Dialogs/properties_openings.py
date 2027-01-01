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
    casing_profile_choices,
    normalize_casing_profile,
)
from ..measurement_utils import (  # noqa: E402
    format_metric,
    is_metric,
)
from .properties_chrome import (  # noqa: E402
    _notify_canvas_changed,
)
from .unit_widgets import (  # noqa: E402
    LengthSpinAdapter,
    repopulate_id_combo,
    repopulate_length_preset_combo,
)


def _parse_numeric_presets(items: list[str]) -> list[float]:
    """Parse numeric inch values from combo box option strings, skipping 'Custom'."""
    values: list[float] = []
    for item in items:
        text = str(item).strip()
        if not text or text.lower() == "custom":
            continue
        try:
            values.append(float(text.strip('"')))
        except ValueError:
            continue
    return values


def _find_custom_index(combo: Gtk.ComboBoxText) -> int:
    """Return the index of the 'Custom' entry in ``combo``, or the last item index."""
    model = combo.get_model()
    for i, row in enumerate(model):
        if str(row[0] or "").strip().lower() == "custom":
            return i
    return max(0, len(model) - 1)


def _match_preset_index(presets: list[float], value: float) -> int | None:
    """Return the index of the preset matching ``value`` within tolerance, or ``None``."""
    target = float(value)
    for i, preset in enumerate(presets):
        if abs(preset - target) < 1e-4:
            return i
    return None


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
        width_options = config.get(
            'window_widths', [
                '24"', '30"', '36"', 'Custom'])
        self.available_widths = _parse_numeric_presets(width_options)
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        row.append(Gtk.Label(label="Width:"))
        self.width_combo = Gtk.ComboBoxText()
        repopulate_length_preset_combo(
            self.width_combo,
            self.available_widths,
            include_custom=True,
            default_index=0,
        )
        self.width_combo.connect("changed", self.on_width_changed)
        row.append(self.width_combo)
        box.append(row)

        # Custom Width spin button (visible when width_combo is "Custom")
        self.custom_width_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self.custom_width_row.append(Gtk.Label(label="Custom Width:"))
        self.custom_width_spin = Gtk.SpinButton.new_with_range(6.0, 240.0, 1.0)
        self.custom_width_spin.set_digits(2)
        self.custom_width_spin.set_numeric(True)
        self.custom_width_spin.set_value(36.0)
        self.custom_width_spin.connect("value-changed", self.on_custom_width_changed)
        self.custom_width_row.append(self.custom_width_spin)
        self.custom_width_unit_label = Gtk.Label(label="in")
        self.custom_width_row.append(self.custom_width_unit_label)
        self._custom_width_adapter = LengthSpinAdapter(
            self.custom_width_spin,
            6.0,
            240.0,
            1.0,
            2,
            initial_in=36.0,
            label=self.custom_width_unit_label,
            label_template="{unit}",
        )
        self.custom_width_row.set_visible(False)
        box.append(self.custom_width_row)

        # Height
        height_options = config.get(
            'window_heights', [
                '36"', '48"', '60"', 'Custom'])
        self.available_heights = _parse_numeric_presets(height_options)
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        row.append(Gtk.Label(label="Height:"))
        self.height_combo = Gtk.ComboBoxText()
        repopulate_length_preset_combo(
            self.height_combo,
            self.available_heights,
            include_custom=True,
            default_index=0,
        )
        self.height_combo.connect("changed", self.on_height_changed)
        row.append(self.height_combo)
        box.append(row)

        # Custom Height spin button (visible when height_combo is "Custom")
        self.custom_height_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self.custom_height_row.append(Gtk.Label(label="Custom Height:"))
        self.custom_height_spin = Gtk.SpinButton.new_with_range(6.0, 240.0, 1.0)
        self.custom_height_spin.set_digits(2)
        self.custom_height_spin.set_numeric(True)
        self.custom_height_spin.set_value(48.0)
        self.custom_height_spin.connect("value-changed", self.on_custom_height_changed)
        self.custom_height_row.append(self.custom_height_spin)
        self.custom_height_unit_label = Gtk.Label(label="in")
        self.custom_height_row.append(self.custom_height_unit_label)
        self._custom_height_adapter = LengthSpinAdapter(
            self.custom_height_spin,
            6.0,
            240.0,
            1.0,
            2,
            initial_in=48.0,
            label=self.custom_height_unit_label,
            label_template="{unit}",
        )
        self.custom_height_row.set_visible(False)
        box.append(self.custom_height_row)

        # Elevation (height above floor)
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        row.append(Gtk.Label(label="Elevation:"))
        self.elevation_spin = Gtk.SpinButton.new_with_range(0, 120, 1)
        self.elevation_spin.set_digits(1)
        self.elevation_spin.connect("value-changed", self.on_elevation_changed)
        row.append(self.elevation_spin)
        self.elevation_unit_label = Gtk.Label(label="in")
        row.append(self.elevation_unit_label)
        self._elevation_adapter = LengthSpinAdapter(
            self.elevation_spin,
            0.0,
            120.0,
            1.0,
            1,
            initial_in=36.0,
            label=self.elevation_unit_label,
            label_template="{unit}",
        )
        box.append(row)

        # Casing Profile
        casing_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        casing_row.append(Gtk.Label(label="Casing:"))
        self.casing_profile_combo = Gtk.ComboBoxText()
        repopulate_id_combo(
            self.casing_profile_combo, casing_profile_choices(), default_id="standard"
        )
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
        idx = combo.get_active()
        if idx < 0:
            return
        if idx >= len(self.available_widths):
            self._block_updates = True
            try:
                self._custom_width_adapter.set_inches(float(self.current_windows[0][1].width))
            finally:
                self._block_updates = False
            self.custom_width_row.set_visible(True)
            return

        width = float(self.available_widths[idx])
        self.custom_width_row.set_visible(False)
        self._block_updates = True
        try:
            self._custom_width_adapter.set_inches(width)
        finally:
            self._block_updates = False
        for wall, window, ratio in self.current_windows:
            window.width = width
        self.emit_property_changed()

    def on_custom_width_changed(self, _spin):
        if self._block_updates or not self.current_windows:
            return
        width = float(self._custom_width_adapter.read_inches())
        for wall, window, ratio in self.current_windows:
            window.width = width
        self.emit_property_changed()

    def on_height_changed(self, combo):
        if self._block_updates or not self.current_windows:
            return
        idx = combo.get_active()
        if idx < 0:
            return
        if idx >= len(self.available_heights):
            self._block_updates = True
            try:
                self._custom_height_adapter.set_inches(float(self.current_windows[0][1].height))
            finally:
                self._block_updates = False
            self.custom_height_row.set_visible(True)
            return

        height = float(self.available_heights[idx])
        self.custom_height_row.set_visible(False)
        self._block_updates = True
        try:
            self._custom_height_adapter.set_inches(height)
        finally:
            self._block_updates = False
        for wall, window, ratio in self.current_windows:
            window.height = height
        self.emit_property_changed()

    def on_custom_height_changed(self, _spin):
        if self._block_updates or not self.current_windows:
            return
        height = float(self._custom_height_adapter.read_inches())
        for wall, window, ratio in self.current_windows:
            window.height = height
        self.emit_property_changed()

    def refresh_unit_labels(self) -> None:
        """Refresh window preset combos, casing choices, and length spin adapters."""
        was_blocked = self._block_updates
        self._block_updates = True
        try:
            self._custom_width_adapter.refresh_units()
            self._custom_height_adapter.refresh_units()
            self._elevation_adapter.refresh_units()
            repopulate_length_preset_combo(
                self.width_combo,
                self.available_widths,
                include_custom=True,
                default_index=0,
            )
            repopulate_length_preset_combo(
                self.height_combo,
                self.available_heights,
                include_custom=True,
                default_index=0,
            )
            repopulate_id_combo(
                self.casing_profile_combo, casing_profile_choices(), default_id="standard"
            )
        finally:
            self._block_updates = was_blocked

    def on_elevation_changed(self, _spin):
        if self._block_updates or not self.current_windows:
            return
        elevation = float(self._elevation_adapter.read_inches())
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
        raw_w = float(first_window.width)
        w_idx = _match_preset_index(self.available_widths, raw_w)
        self._custom_width_adapter.set_inches(raw_w)
        if w_idx is not None:
            self.width_combo.set_active(w_idx)
            self.custom_width_row.set_visible(False)
        else:
            self.width_combo.set_active(_find_custom_index(self.width_combo))
            self.custom_width_row.set_visible(True)

        # Height
        raw_h = float(first_window.height)
        h_idx = _match_preset_index(self.available_heights, raw_h)
        self._custom_height_adapter.set_inches(raw_h)
        if h_idx is not None:
            self.height_combo.set_active(h_idx)
            self.custom_height_row.set_visible(False)
        else:
            self.height_combo.set_active(_find_custom_index(self.height_combo))
            self.custom_height_row.set_visible(True)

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

        self._elevation_adapter.set_inches(float(elevation))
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
        width_options = config.get(
            'door_widths', [
                '30"', '32"', '36"', 'Custom'])
        self.available_widths = _parse_numeric_presets(width_options)
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        row.append(Gtk.Label(label="Width:"))
        self.width_combo = Gtk.ComboBoxText()
        repopulate_length_preset_combo(
            self.width_combo,
            self.available_widths,
            include_custom=True,
            default_index=0,
        )
        self.width_combo.connect("changed", self.on_width_changed)
        row.append(self.width_combo)
        box.append(row)

        # Custom Width spin button (visible when width_combo is "Custom")
        self.custom_width_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self.custom_width_row.append(Gtk.Label(label="Custom Width:"))
        self.custom_width_spin = Gtk.SpinButton.new_with_range(12.0, 360.0, 1.0)
        self.custom_width_spin.set_digits(2)
        self.custom_width_spin.set_numeric(True)
        self.custom_width_spin.set_value(36.0)
        self.custom_width_spin.connect("value-changed", self.on_custom_width_changed)
        self.custom_width_row.append(self.custom_width_spin)
        self.custom_width_unit_label = Gtk.Label(label="in")
        self.custom_width_row.append(self.custom_width_unit_label)
        self._custom_width_adapter = LengthSpinAdapter(
            self.custom_width_spin,
            12.0,
            360.0,
            1.0,
            2,
            initial_in=36.0,
            label=self.custom_width_unit_label,
            label_template="{unit}",
        )
        self.custom_width_row.set_visible(False)
        box.append(self.custom_width_row)

        # Pocket door rough frame width readout (2 * callout + 2")
        self.pocket_width_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self.pocket_width_row.append(Gtk.Label(label="Pocket Frame Width:"))
        self.pocket_width_label = Gtk.Label(label="")
        self.pocket_width_row.append(self.pocket_width_label)
        self.pocket_width_row.set_visible(False)
        box.append(self.pocket_width_row)

        # Height
        height_options = config.get(
            'door_heights', [
                '78"', '80"', '84"', 'Custom'])
        self.available_heights = _parse_numeric_presets(height_options)
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        row.append(Gtk.Label(label="Height:"))
        self.height_combo = Gtk.ComboBoxText()
        repopulate_length_preset_combo(
            self.height_combo,
            self.available_heights,
            include_custom=True,
            default_index=0,
        )
        self.height_combo.connect("changed", self.on_height_changed)
        row.append(self.height_combo)
        box.append(row)

        # Custom Height spin button (visible when height_combo is "Custom")
        self.custom_height_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self.custom_height_row.append(Gtk.Label(label="Custom Height:"))
        self.custom_height_spin = Gtk.SpinButton.new_with_range(24.0, 240.0, 1.0)
        self.custom_height_spin.set_digits(2)
        self.custom_height_spin.set_numeric(True)
        self.custom_height_spin.set_value(80.0)
        self.custom_height_spin.connect("value-changed", self.on_custom_height_changed)
        self.custom_height_row.append(self.custom_height_spin)
        self.custom_height_unit_label = Gtk.Label(label="in")
        self.custom_height_row.append(self.custom_height_unit_label)
        self._custom_height_adapter = LengthSpinAdapter(
            self.custom_height_spin,
            24.0,
            240.0,
            1.0,
            2,
            initial_in=80.0,
            label=self.custom_height_unit_label,
            label_template="{unit}",
        )
        self.custom_height_row.set_visible(False)
        box.append(self.custom_height_row)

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
        repopulate_id_combo(
            self.casing_profile_combo, casing_profile_choices(), default_id="standard"
        )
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
        idx = combo.get_active()
        if idx < 0:
            return
        if idx >= len(self.available_widths):
            self._block_updates = True
            try:
                self._custom_width_adapter.set_inches(float(self.current_doors[0][1].width))
            finally:
                self._block_updates = False
            self.custom_width_row.set_visible(True)
            return

        width = float(self.available_widths[idx])
        self.custom_width_row.set_visible(False)
        self._block_updates = True
        try:
            self._custom_width_adapter.set_inches(width)
        finally:
            self._block_updates = False
        for wall, door, ratio in self.current_doors:
            door.width = width
        self._update_pocket_width_label()
        self.emit_property_changed()

    def on_custom_width_changed(self, _spin):
        if self._block_updates or not self.current_doors:
            return
        width = float(self._custom_width_adapter.read_inches())
        for wall, door, ratio in self.current_doors:
            door.width = width
        self._update_pocket_width_label()
        self.emit_property_changed()

    def on_height_changed(self, combo):
        if self._block_updates or not self.current_doors:
            return
        idx = combo.get_active()
        if idx < 0:
            return
        if idx >= len(self.available_heights):
            self._block_updates = True
            try:
                self._custom_height_adapter.set_inches(float(self.current_doors[0][1].height))
            finally:
                self._block_updates = False
            self.custom_height_row.set_visible(True)
            return

        height = float(self.available_heights[idx])
        self.custom_height_row.set_visible(False)
        self._block_updates = True
        try:
            self._custom_height_adapter.set_inches(height)
        finally:
            self._block_updates = False
        for wall, door, ratio in self.current_doors:
            door.height = height
        self.emit_property_changed()

    def on_custom_height_changed(self, _spin):
        if self._block_updates or not self.current_doors:
            return
        height = float(self._custom_height_adapter.read_inches())
        for wall, door, ratio in self.current_doors:
            door.height = height
        self.emit_property_changed()

    def refresh_unit_labels(self) -> None:
        """Refresh door preset combos, casing choices, adapters, and pocket readout."""
        was_blocked = self._block_updates
        self._block_updates = True
        try:
            self._custom_width_adapter.refresh_units()
            self._custom_height_adapter.refresh_units()
            repopulate_length_preset_combo(
                self.width_combo,
                self.available_widths,
                include_custom=True,
                default_index=0,
            )
            repopulate_length_preset_combo(
                self.height_combo,
                self.available_heights,
                include_custom=True,
                default_index=0,
            )
            repopulate_id_combo(
                self.casing_profile_combo, casing_profile_choices(), default_id="standard"
            )
        finally:
            self._block_updates = was_blocked
        self._update_pocket_width_label()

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
        raw_w = float(first_door.width)
        w_idx = _match_preset_index(self.available_widths, raw_w)
        self._custom_width_adapter.set_inches(raw_w)
        if w_idx is not None:
            self.width_combo.set_active(w_idx)
            self.custom_width_row.set_visible(False)
        else:
            self.width_combo.set_active(_find_custom_index(self.width_combo))
            self.custom_width_row.set_visible(True)

        # Height
        raw_h = float(first_door.height)
        h_idx = _match_preset_index(self.available_heights, raw_h)
        self._custom_height_adapter.set_inches(raw_h)
        if h_idx is not None:
            self.height_combo.set_active(h_idx)
            self.custom_height_row.set_visible(False)
        else:
            self.height_combo.set_active(_find_custom_index(self.height_combo))
            self.custom_height_row.set_visible(True)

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

