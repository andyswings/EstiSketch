"""Wall property editor widget for PropertiesDock."""

from __future__ import annotations

import math

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gdk, Gtk  # noqa: E402

from ..components import (  # noqa: E402
    WALL_FINISH_OPTIONS,
    is_layer_on_ground_floor,
)
from ..geometry.moldings import (  # noqa: E402
    WALL_TILE_PATTERNS,
    baseboard_profile_choices,
    chair_rail_profile_choices,
    crown_profile_choices,
    normalize_baseboard_profile,
    normalize_chair_rail_profile,
    normalize_crown_profile,
    normalize_wall_tile_pattern,
    normalize_wall_tile_zone,
    wall_tile_zone_choices,
)
from ..measurement_utils import (  # noqa: E402
    MeasurementConverter,
    format_length_compact,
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


class WallPropertiesWidget(Gtk.Box):
    def __init__(self):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=12)

        # ─── Initialize state fields ───
        self.current_walls = []  # Changed to list for multi-editing
        self._block_updates = False

        # ─────────── Geometry ───────────
        geo_frame = Gtk.Frame(label="Geometry")
        geo_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        geo_box.set_margin_top(6)
        geo_box.set_margin_bottom(6)
        geo_box.set_margin_start(6)
        geo_box.set_margin_end(6)
        geo_frame.set_child(geo_box)
        self.append(geo_frame)

        # Thickness dropdown
        self.available_thicknesses = [3.5, 5.5, 7.25]
        self._thickness_stud_labels = ("2x4 wall", "2x6 wall", "2x8 wall")
        thickness_row = Gtk.Box(
            orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        thickness_row.append(Gtk.Label(label="Thickness:"))
        self.thickness_combo = Gtk.ComboBoxText()
        self.thickness_handler_id = self.thickness_combo.connect(
            "changed", self.on_thickness_changed)
        repopulate_length_preset_combo(
            self.thickness_combo,
            self.available_thicknesses,
            format_item=self._format_thickness_preset,
            include_custom=True,
            default_index=1,
        )
        thickness_row.append(self.thickness_combo)
        geo_box.append(thickness_row)

        # Custom Thickness spin button (Visible when thickness_combo is "Custom")
        self.custom_thickness_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self.custom_thickness_row.append(Gtk.Label(label="Custom Thickness:"))
        self.custom_thickness_spin = Gtk.SpinButton.new_with_range(1.0, 48.0, 0.25)
        self.custom_thickness_spin.set_digits(2)
        self.custom_thickness_spin.set_numeric(True)
        self.custom_thickness_spin.set_value(5.5)
        self.custom_thickness_handler_id = self.custom_thickness_spin.connect(
            "value-changed", self.on_custom_thickness_changed)
        self.custom_thickness_row.append(self.custom_thickness_spin)
        self.custom_thickness_unit_label = Gtk.Label(label="in")
        self.custom_thickness_row.append(self.custom_thickness_unit_label)
        self._custom_thickness_adapter = LengthSpinAdapter(
            self.custom_thickness_spin,
            1.0,
            48.0,
            0.25,
            2,
            initial_in=5.5,
            label=self.custom_thickness_unit_label,
            label_template="{unit}",
        )
        self.custom_thickness_row.set_visible(False)
        geo_box.append(self.custom_thickness_row)

        # Multi-select variation warning label
        self.warning_label = Gtk.Label()
        self.warning_label.set_use_markup(True)
        self.warning_label.set_visible(False)
        geo_box.append(self.warning_label)

        # Height dropdown (Start Height / Uniform Height)
        self.available_heights = [8, 9, 10, 12, 14, 16]
        height_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self.height_label = Gtk.Label(label="Height:")
        height_row.append(self.height_label)
        self.height_combo = Gtk.ComboBoxText()
        self.height_handler_id = self.height_combo.connect(
            "changed", self.on_height_changed)
        repopulate_length_preset_combo(
            self.height_combo,
            [float(h) * 12.0 for h in self.available_heights],
            format_item=self._format_height_preset,
            include_custom=True,
            default_index=0,
        )
        height_row.append(self.height_combo)
        geo_box.append(height_row)

        # Custom Height spin button (Visible when height_combo is "Custom")
        self.custom_height_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self.custom_height_row.append(Gtk.Label(label="Custom Height:"))
        self.custom_height_spin = Gtk.SpinButton.new_with_range(1.0, 1200.0, 1.0)
        self.custom_height_spin.set_digits(2)
        self.custom_height_spin.set_numeric(True)
        self.custom_height_spin.set_value(96.0)
        self.custom_height_handler_id = self.custom_height_spin.connect(
            "value-changed", self.on_custom_height_changed)
        self.custom_height_row.append(self.custom_height_spin)
        self.custom_height_unit_label = Gtk.Label(label="in")
        self.custom_height_row.append(self.custom_height_unit_label)
        self._custom_height_adapter = LengthSpinAdapter(
            self.custom_height_spin,
            1.0,
            1200.0,
            1.0,
            2,
            initial_in=96.0,
            label=self.custom_height_unit_label,
            label_template="{unit}",
        )
        self.custom_height_row.set_visible(False)
        geo_box.append(self.custom_height_row)

        # Variable Height Toggle
        self.sloped_check = Gtk.CheckButton(label="Variable Height (Sloped Wall)")
        self.sloped_handler_id = self.sloped_check.connect("toggled", self.on_sloped_toggled)
        geo_box.append(self.sloped_check)

        # End Height dropdown (Visible when sloped_check is active)
        self.height_end_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self.height_end_row.append(Gtk.Label(label="End Height:"))
        self.height_end_combo = Gtk.ComboBoxText()
        self.height_end_handler_id = self.height_end_combo.connect(
            "changed", self.on_height_end_changed)
        repopulate_length_preset_combo(
            self.height_end_combo,
            [float(h) * 12.0 for h in self.available_heights],
            format_item=self._format_height_preset,
            include_custom=True,
            default_index=0,
        )
        self.height_end_row.append(self.height_end_combo)
        self.height_end_row.set_visible(False)
        geo_box.append(self.height_end_row)

        # Custom End Height spin button (Visible when sloped_check is active and height_end_combo is "Custom")
        self.custom_height_end_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self.custom_height_end_row.append(Gtk.Label(label="Custom End Height:"))
        self.custom_height_end_spin = Gtk.SpinButton.new_with_range(1.0, 1200.0, 1.0)
        self.custom_height_end_spin.set_digits(2)
        self.custom_height_end_spin.set_numeric(True)
        self.custom_height_end_spin.set_value(96.0)
        self.custom_height_end_handler_id = self.custom_height_end_spin.connect(
            "value-changed", self.on_custom_height_end_changed)
        self.custom_height_end_row.append(self.custom_height_end_spin)
        self.custom_height_end_unit_label = Gtk.Label(label="in")
        self.custom_height_end_row.append(self.custom_height_end_unit_label)
        self._custom_height_end_adapter = LengthSpinAdapter(
            self.custom_height_end_spin,
            1.0,
            1200.0,
            1.0,
            2,
            initial_in=96.0,
            label=self.custom_height_end_unit_label,
            label_template="{unit}",
        )
        self.custom_height_end_row.set_visible(False)
        geo_box.append(self.custom_height_end_row)

        # ─────────── Wall Type ───────────
        type_frame = Gtk.Frame(label="Wall Type")
        type_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        type_box.set_margin_top(6)
        type_box.set_margin_bottom(6)
        type_box.set_margin_start(6)
        type_box.set_margin_end(6)

        type_frame.set_child(type_box)
        self.append(type_frame)

        type_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        type_row.append(Gtk.Label(label="Exterior Wall:"))
        self.exterior_switch = Gtk.Switch()
        type_row.append(self.exterior_switch)
        type_box.append(type_row)

        # ─────────── Footer (Foundation) ───────────
        foot_frame = Gtk.Frame(label="Footer (Foundation)")
        foot_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        foot_box.set_margin_top(6)
        foot_box.set_margin_bottom(6)
        foot_box.set_margin_start(6)
        foot_box.set_margin_end(6)

        foot_frame.set_child(foot_box)
        self.append(foot_frame)

        # Enable Footer checkbox
        self.footer_check = Gtk.CheckButton(label="Enable Footer")
        foot_box.append(self.footer_check)

        # Symbolic (Footer Only) checkbox
        self.symbolic_check = Gtk.CheckButton(label="Symbolic (Footer Only)")
        foot_box.append(self.symbolic_check)

        # Left Offset
        self.available_footer_offsets = [1.0, 2.0, 3.0, 4.0, 5.0, 6.0]
        left_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        left_row.append(Gtk.Label(label="Left Offset:"))
        self.footer_left_combo = Gtk.ComboBoxText()
        repopulate_length_preset_combo(
            self.footer_left_combo,
            self.available_footer_offsets,
            include_custom=True,
            default_index=5,
        )
        left_row.append(self.footer_left_combo)
        foot_box.append(left_row)

        self.custom_footer_left_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self.custom_footer_left_row.append(Gtk.Label(label="Custom Left Offset:"))
        self.custom_footer_left_spin = Gtk.SpinButton.new_with_range(0.0, 72.0, 0.5)
        self.custom_footer_left_spin.set_digits(2)
        self.custom_footer_left_spin.set_numeric(True)
        self.custom_footer_left_spin.set_value(6.0)
        self.custom_footer_left_handler_id = self.custom_footer_left_spin.connect(
            "value-changed", self.on_custom_footer_left_changed)
        self.custom_footer_left_row.append(self.custom_footer_left_spin)
        self.custom_footer_left_unit_label = Gtk.Label(label="in")
        self.custom_footer_left_row.append(self.custom_footer_left_unit_label)
        self._custom_footer_left_adapter = LengthSpinAdapter(
            self.custom_footer_left_spin,
            0.0,
            72.0,
            0.5,
            2,
            initial_in=6.0,
            label=self.custom_footer_left_unit_label,
            label_template="{unit}",
        )
        self.custom_footer_left_row.set_visible(False)
        foot_box.append(self.custom_footer_left_row)

        # Right Offset
        right_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        right_row.append(Gtk.Label(label="Right Offset:"))
        self.footer_right_combo = Gtk.ComboBoxText()
        repopulate_length_preset_combo(
            self.footer_right_combo,
            self.available_footer_offsets,
            include_custom=True,
            default_index=5,
        )
        right_row.append(self.footer_right_combo)
        foot_box.append(right_row)

        self.custom_footer_right_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self.custom_footer_right_row.append(Gtk.Label(label="Custom Right Offset:"))
        self.custom_footer_right_spin = Gtk.SpinButton.new_with_range(0.0, 72.0, 0.5)
        self.custom_footer_right_spin.set_digits(2)
        self.custom_footer_right_spin.set_numeric(True)
        self.custom_footer_right_spin.set_value(6.0)
        self.custom_footer_right_handler_id = self.custom_footer_right_spin.connect(
            "value-changed", self.on_custom_footer_right_changed)
        self.custom_footer_right_row.append(self.custom_footer_right_spin)
        self.custom_footer_right_unit_label = Gtk.Label(label="in")
        self.custom_footer_right_row.append(self.custom_footer_right_unit_label)
        self._custom_footer_right_adapter = LengthSpinAdapter(
            self.custom_footer_right_spin,
            0.0,
            72.0,
            0.5,
            2,
            initial_in=6.0,
            label=self.custom_footer_right_unit_label,
            label_template="{unit}",
        )
        self.custom_footer_right_row.set_visible(False)
        foot_box.append(self.custom_footer_right_row)

        # Depth
        self.available_footer_depths = [8.0, 10.0, 12.0]
        depth_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        depth_row.append(Gtk.Label(label="Depth:"))
        self.footer_depth_combo = Gtk.ComboBoxText()
        repopulate_length_preset_combo(
            self.footer_depth_combo,
            self.available_footer_depths,
            include_custom=True,
            default_index=0,
        )
        depth_row.append(self.footer_depth_combo)
        foot_box.append(depth_row)

        self.custom_footer_depth_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self.custom_footer_depth_row.append(Gtk.Label(label="Custom Depth:"))
        self.custom_footer_depth_spin = Gtk.SpinButton.new_with_range(2.0, 120.0, 1.0)
        self.custom_footer_depth_spin.set_digits(2)
        self.custom_footer_depth_spin.set_numeric(True)
        self.custom_footer_depth_spin.set_value(8.0)
        self.custom_footer_depth_handler_id = self.custom_footer_depth_spin.connect(
            "value-changed", self.on_custom_footer_depth_changed)
        self.custom_footer_depth_row.append(self.custom_footer_depth_spin)
        self.custom_footer_depth_unit_label = Gtk.Label(label="in")
        self.custom_footer_depth_row.append(self.custom_footer_depth_unit_label)
        self._custom_footer_depth_adapter = LengthSpinAdapter(
            self.custom_footer_depth_spin,
            2.0,
            120.0,
            1.0,
            2,
            initial_in=8.0,
            label=self.custom_footer_depth_unit_label,
            label_template="{unit}",
        )
        self.custom_footer_depth_row.set_visible(False)
        foot_box.append(self.custom_footer_depth_row)

        # ─────────── Materials & Finishes ───────────
        mat_frame = Gtk.Frame(label="Materials & Finishes")
        mat_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        mat_box.set_margin_top(6)
        mat_box.set_margin_bottom(6)
        mat_box.set_margin_start(6)
        mat_box.set_margin_end(6)

        mat_frame.set_child(mat_box)
        self.append(mat_frame)

        # Primary Material
        mat_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        mat_row.append(Gtk.Label(label="Primary Material:"))
        self.material_combo = Gtk.ComboBoxText()
        for val in ["wood", "block", "poured concrete", "steel"]:
            self.material_combo.append_text(val)
        self.material_combo.set_active(0)
        mat_row.append(self.material_combo)
        mat_box.append(mat_row)

        # Left side
        left_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        left_row.append(Gtk.Label(label="Left:"))
        self.left_finish_combo = Gtk.ComboBoxText()
        for val in WALL_FINISH_OPTIONS:
            self.left_finish_combo.append_text(val)
        self.left_finish_combo.set_active(0)
        self.left_finish_combo.set_hexpand(True)
        left_row.append(self.left_finish_combo)
        self.left_color_btn = Gtk.ColorButton()
        self.left_color_btn.set_tooltip_text("Left side accent color")
        left_row.append(self.left_color_btn)
        self.left_color_clear_btn = Gtk.Button(label="×")
        self.left_color_clear_btn.set_tooltip_text("Clear left side color")
        left_row.append(self.left_color_clear_btn)
        mat_box.append(left_row)

        self.left_baseboard_check = Gtk.CheckButton(label="Left Baseboard")
        mat_box.append(self.left_baseboard_check)

        left_tile_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        left_tile_row.append(Gtk.Label(label="Left Tile:"))
        self.left_tile_pattern_combo = Gtk.ComboBoxText()
        for tid, tlabel in WALL_TILE_PATTERNS:
            self.left_tile_pattern_combo.append(tid, tlabel)
        self.left_tile_pattern_combo.set_active_id("none")
        self.left_tile_pattern_combo.set_hexpand(True)
        left_tile_row.append(self.left_tile_pattern_combo)
        self.left_tile_zone_combo = Gtk.ComboBoxText()
        repopulate_id_combo(self.left_tile_zone_combo, wall_tile_zone_choices(), default_id="full")
        self.left_tile_zone_combo.set_sensitive(False)
        left_tile_row.append(self.left_tile_zone_combo)
        mat_box.append(left_tile_row)

        # Right side
        right_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        right_row.append(Gtk.Label(label="Right:"))
        self.right_finish_combo = Gtk.ComboBoxText()
        for val in WALL_FINISH_OPTIONS:
            self.right_finish_combo.append_text(val)
        self.right_finish_combo.set_active(0)
        self.right_finish_combo.set_hexpand(True)
        right_row.append(self.right_finish_combo)
        self.right_color_btn = Gtk.ColorButton()
        self.right_color_btn.set_tooltip_text("Right side accent color")
        right_row.append(self.right_color_btn)
        self.right_color_clear_btn = Gtk.Button(label="×")
        self.right_color_clear_btn.set_tooltip_text("Clear right side color")
        right_row.append(self.right_color_clear_btn)
        mat_box.append(right_row)

        self.right_baseboard_check = Gtk.CheckButton(label="Right Baseboard")
        mat_box.append(self.right_baseboard_check)

        right_tile_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        right_tile_row.append(Gtk.Label(label="Right Tile:"))
        self.right_tile_pattern_combo = Gtk.ComboBoxText()
        for tid, tlabel in WALL_TILE_PATTERNS:
            self.right_tile_pattern_combo.append(tid, tlabel)
        self.right_tile_pattern_combo.set_active_id("none")
        self.right_tile_pattern_combo.set_hexpand(True)
        right_tile_row.append(self.right_tile_pattern_combo)
        self.right_tile_zone_combo = Gtk.ComboBoxText()
        repopulate_id_combo(self.right_tile_zone_combo, wall_tile_zone_choices(), default_id="full")
        self.right_tile_zone_combo.set_sensitive(False)
        right_tile_row.append(self.right_tile_zone_combo)
        mat_box.append(right_tile_row)

        self.swap_sides_btn = Gtk.Button(label="⇄ Swap Left / Right")
        self.swap_sides_btn.set_tooltip_text(
            "Swap left and right wall finishes, colors, tile layouts, and moldings"
        )
        mat_box.append(self.swap_sides_btn)

        # ─────────── Trim & Moldings ───────────
        trim_frame = Gtk.Frame(label="Trim & Moldings")
        trim_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        trim_box.set_margin_top(6)
        trim_box.set_margin_bottom(6)
        trim_box.set_margin_start(6)
        trim_box.set_margin_end(6)
        trim_frame.set_child(trim_box)
        self.append(trim_frame)

        bb_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        bb_row.append(Gtk.Label(label="Baseboard Profile:"))
        self.baseboard_profile_combo = Gtk.ComboBoxText()
        repopulate_id_combo(
            self.baseboard_profile_combo, baseboard_profile_choices(), default_id="colonial"
        )
        self.baseboard_profile_combo.set_hexpand(True)
        bb_row.append(self.baseboard_profile_combo)
        trim_box.append(bb_row)

        lcrown_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        lcrown_row.append(Gtk.Label(label="Left Crown:"))
        self.left_crown_combo = Gtk.ComboBoxText()
        repopulate_id_combo(self.left_crown_combo, crown_profile_choices(), default_id="none")
        self.left_crown_combo.set_hexpand(True)
        lcrown_row.append(self.left_crown_combo)
        trim_box.append(lcrown_row)

        rcrown_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        rcrown_row.append(Gtk.Label(label="Right Crown:"))
        self.right_crown_combo = Gtk.ComboBoxText()
        repopulate_id_combo(self.right_crown_combo, crown_profile_choices(), default_id="none")
        self.right_crown_combo.set_hexpand(True)
        rcrown_row.append(self.right_crown_combo)
        trim_box.append(rcrown_row)

        lrail_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        lrail_row.append(Gtk.Label(label="Left Chair Rail:"))
        self.left_chair_rail_combo = Gtk.ComboBoxText()
        repopulate_id_combo(
            self.left_chair_rail_combo, chair_rail_profile_choices(), default_id="none"
        )
        self.left_chair_rail_combo.set_hexpand(True)
        lrail_row.append(self.left_chair_rail_combo)
        trim_box.append(lrail_row)

        rrail_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        rrail_row.append(Gtk.Label(label="Right Chair Rail:"))
        self.right_chair_rail_combo = Gtk.ComboBoxText()
        repopulate_id_combo(
            self.right_chair_rail_combo, chair_rail_profile_choices(), default_id="none"
        )
        self.right_chair_rail_combo.set_hexpand(True)
        rrail_row.append(self.right_chair_rail_combo)
        trim_box.append(rrail_row)

        tcol_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        tcol_row.append(Gtk.Label(label="Trim Color:"))
        self.trim_color_btn = Gtk.ColorButton()
        self.trim_color_btn.set_tooltip_text("Override baseboard, crown, and chair rail color")
        tcol_row.append(self.trim_color_btn)
        self.trim_color_clear_btn = Gtk.Button(label="×")
        self.trim_color_clear_btn.set_tooltip_text("Reset trim color to default")
        tcol_row.append(self.trim_color_clear_btn)
        trim_box.append(tcol_row)

        # ─────────── Structural Details ───────────
        struct_frame = Gtk.Frame(label="Structural Details")
        struct_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        struct_box.set_margin_top(6)
        struct_box.set_margin_bottom(6)
        struct_box.set_margin_start(6)
        struct_box.set_margin_end(6)

        struct_frame.set_child(struct_box)
        self.append(struct_frame)

        # Stud Spacing
        self.available_stud_spacings = [12.0, 16.0, 24.0]
        stud_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        stud_row.append(Gtk.Label(label="Stud Spacing:"))
        self.stud_combo = Gtk.ComboBoxText()
        repopulate_length_preset_combo(
            self.stud_combo,
            self.available_stud_spacings,
            include_custom=True,
            default_index=1,
        )
        stud_row.append(self.stud_combo)
        struct_box.append(stud_row)

        self.custom_stud_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self.custom_stud_row.append(Gtk.Label(label="Custom Stud Spacing:"))
        self.custom_stud_spin = Gtk.SpinButton.new_with_range(4.0, 96.0, 1.0)
        self.custom_stud_spin.set_digits(2)
        self.custom_stud_spin.set_numeric(True)
        self.custom_stud_spin.set_value(16.0)
        self.custom_stud_handler_id = self.custom_stud_spin.connect(
            "value-changed", self.on_custom_stud_spacing_changed)
        self.custom_stud_row.append(self.custom_stud_spin)
        self.custom_stud_unit_label = Gtk.Label(label="in")
        self.custom_stud_row.append(self.custom_stud_unit_label)
        self._custom_stud_adapter = LengthSpinAdapter(
            self.custom_stud_spin,
            4.0,
            96.0,
            1.0,
            2,
            initial_in=16.0,
            label=self.custom_stud_unit_label,
            label_template="{unit}",
        )
        self.custom_stud_row.set_visible(False)
        struct_box.append(self.custom_stud_row)

        # Insulation Type
        ins_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        ins_row.append(Gtk.Label(label="Insulation Type:"))
        self.insulation_combo = Gtk.ComboBoxText()
        for val in ["None", "Fiberglass", "Spray-in", "Rockwool"]:
            self.insulation_combo.append_text(val)
        self.insulation_combo.set_active(1)  # default Fiberglass
        ins_row.append(self.insulation_combo)
        struct_box.append(ins_row)

        # Fire Rating
        fire_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        fire_row.append(Gtk.Label(label="Fire Rating:"))
        self.fire_combo = Gtk.ComboBoxText()
        for val in ["1", "2"]:
            self.fire_combo.append_text(val)
        self.fire_combo.set_active(0)
        fire_row.append(self.fire_combo)
        struct_box.append(fire_row)

        # ─────────── Curve Properties ───────────
        curve_frame = Gtk.Frame(label="Curve Properties")
        curve_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        curve_box.set_margin_top(6)
        curve_box.set_margin_bottom(6)
        curve_box.set_margin_start(6)
        curve_box.set_margin_end(6)
        curve_frame.set_child(curve_box)
        self.append(curve_frame)
        self.curve_frame = curve_frame  # Store reference for visibility control

        # Is Curved toggle
        curved_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        curved_row.append(Gtk.Label(label="Curved Wall:"))
        self.curved_switch = Gtk.Switch()
        curved_row.append(self.curved_switch)
        curve_box.append(curved_row)

        # Radius control
        radius_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        radius_row.append(Gtk.Label(label="Radius:"))
        self.radius_spin = Gtk.SpinButton.new_with_range(1, 10000, 1)
        self.radius_spin.set_digits(1)
        radius_row.append(self.radius_spin)
        self.radius_unit_label = Gtk.Label(label="in")
        radius_row.append(self.radius_unit_label)
        self._radius_adapter = LengthSpinAdapter(
            self.radius_spin,
            1.0,
            10000.0,
            1.0,
            1,
            initial_in=1.0,
            label=self.radius_unit_label,
            label_template="{unit}",
        )
        curve_box.append(radius_row)

        # Arc Length display (read-only)
        arc_len_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        arc_len_row.append(Gtk.Label(label="Arc Length:"))
        self.arc_length_label = Gtk.Label(label="—")
        self.arc_length_label.set_halign(Gtk.Align.START)
        arc_len_row.append(self.arc_length_label)
        curve_box.append(arc_len_row)

        # Sagitta/Bulge control
        sagitta_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        sagitta_row.append(Gtk.Label(label="Bulge:"))
        self.sagitta_spin = Gtk.SpinButton.new_with_range(-1000, 1000, 0.5)
        self.sagitta_spin.set_digits(1)
        sagitta_row.append(self.sagitta_spin)
        self.sagitta_unit_label = Gtk.Label(label="in")
        sagitta_row.append(self.sagitta_unit_label)
        self._sagitta_adapter = LengthSpinAdapter(
            self.sagitta_spin,
            -1000.0,
            1000.0,
            0.5,
            1,
            initial_in=0.0,
            label=self.sagitta_unit_label,
            label_template="{unit}",
        )
        curve_box.append(sagitta_row)

        # ───── wire signals ─────
        self.exterior_switch.connect("state-set", self.on_exterior_toggled)
        self.footer_check.connect("toggled", self.on_footer_toggled)
        self.symbolic_check.connect("toggled", self.on_symbolic_toggled)
        self.footer_left_combo.connect("changed", self.on_footer_left_changed)
        self.footer_right_combo.connect(
            "changed", self.on_footer_right_changed)
        self.footer_depth_combo.connect(
            "changed", self.on_footer_depth_changed)
        self.material_combo.connect("changed", self.on_material_changed)
        self.left_finish_combo.connect("changed", self.on_left_finish_changed)
        self.right_finish_combo.connect("changed", self.on_right_finish_changed)
        self.left_color_btn.connect("color-set", self.on_left_color_changed)
        self.right_color_btn.connect("color-set", self.on_right_color_changed)
        self.left_color_clear_btn.connect("clicked", self.on_clear_left_color)
        self.right_color_clear_btn.connect("clicked", self.on_clear_right_color)
        self.left_baseboard_check.connect("toggled", self.on_left_baseboard_toggled)
        self.right_baseboard_check.connect("toggled", self.on_right_baseboard_toggled)
        self.left_tile_pattern_combo.connect("changed", self.on_left_tile_pattern_changed)
        self.left_tile_zone_combo.connect("changed", self.on_left_tile_zone_changed)
        self.right_tile_pattern_combo.connect("changed", self.on_right_tile_pattern_changed)
        self.right_tile_zone_combo.connect("changed", self.on_right_tile_zone_changed)
        self.baseboard_profile_combo.connect("changed", self.on_baseboard_profile_changed)
        self.left_crown_combo.connect("changed", self.on_left_crown_changed)
        self.right_crown_combo.connect("changed", self.on_right_crown_changed)
        self.left_chair_rail_combo.connect("changed", self.on_left_chair_rail_changed)
        self.right_chair_rail_combo.connect("changed", self.on_right_chair_rail_changed)
        self.trim_color_btn.connect("color-set", self.on_trim_color_changed)
        self.trim_color_clear_btn.connect("clicked", self.on_clear_trim_color)
        self.swap_sides_btn.connect("clicked", self.on_swap_wall_sides)
        self.stud_combo.connect("changed", self.on_stud_spacing_changed)
        self.insulation_combo.connect("changed", self.on_insulation_changed)
        self.fire_combo.connect("changed", self.on_fire_rating_changed)
        self.curved_switch.connect("state-set", self.on_curved_toggled)
        self.radius_spin.connect("value-changed", self.on_radius_changed)
        self.sagitta_spin.connect("value-changed", self.on_sagitta_changed)

    # ───── helpers ─────

    def _find_combo_index(self, combo, value):
        """Return the index of the item in combo whose text matches value, or 0 if not found."""
        model = combo.get_model()
        for i, row in enumerate(model):
            # row[0] is the text for Gtk.ComboBoxText
            if row[0] == value:
                return i
        return 0

    def _format_thickness_preset(self, value_in: float) -> str:
        idx = self._match_float_preset(self.available_thicknesses, value_in)
        stud = (
            self._thickness_stud_labels[idx]
            if 0 <= idx < len(self._thickness_stud_labels)
            else ""
        )
        dim = format_length_compact(value_in)
        return f"{dim} ({stud})" if stud else dim

    def _format_height_preset(self, value_in: float) -> str:
        if is_metric():
            return format_length_compact(value_in)
        return f"{int(round(value_in / 12.0))}'"

    def _match_float_preset(self, presets: list[float], value: float) -> int:
        """Return matching preset index within tolerance, or ``len(presets)`` for Custom."""
        target = float(value)
        for i, preset in enumerate(presets):
            if abs(preset - target) < 1e-4:
                return i
        return len(presets)

    # ───── handlers ─────
    def on_thickness_changed(self, combo):
        if self._block_updates or not self.current_walls:
            return

        idx = combo.get_active()
        if idx < 0:
            return

        if idx >= len(self.available_thicknesses):
            self._block_updates = True
            try:
                self.custom_thickness_spin.handler_block(self.custom_thickness_handler_id)
                try:
                    self._custom_thickness_adapter.set_inches(float(self.current_walls[0].width))
                finally:
                    self.custom_thickness_spin.handler_unblock(self.custom_thickness_handler_id)
            finally:
                self._block_updates = False
            self.custom_thickness_row.set_visible(True)
            return

        value = float(self.available_thicknesses[idx])
        self.custom_thickness_row.set_visible(False)
        self._block_updates = True
        try:
            self.custom_thickness_spin.handler_block(self.custom_thickness_handler_id)
            try:
                self._custom_thickness_adapter.set_inches(value)
            finally:
                self.custom_thickness_spin.handler_unblock(self.custom_thickness_handler_id)
        finally:
            self._block_updates = False

        # Apply to all selected walls
        for wall in self.current_walls:
            wall.width = value
        self.emit_property_changed()

    def on_custom_thickness_changed(self, _spin):
        if self._block_updates or not self.current_walls:
            return
        value = float(self._custom_thickness_adapter.read_inches())
        for wall in self.current_walls:
            wall.width = value
        self.emit_property_changed()

    def _recalculate_attached_roofs(self):
        if hasattr(self, "canvas") and self.canvas and hasattr(self.canvas, "recalculate_roofs_for_wall"):
            for wall in self.current_walls:
                if getattr(wall, "identifier", None):
                    self.canvas.recalculate_roofs_for_wall(wall.identifier)

    def on_sloped_toggled(self, check):
        if self._block_updates or not self.current_walls:
            return
        is_sloped = check.get_active()
        self.height_label.set_label("Start Height:" if is_sloped else "Height:")
        self.height_end_row.set_visible(is_sloped)
        end_txt = (self.height_end_combo.get_active_text() or "").strip().lower()
        self.custom_height_end_row.set_visible(is_sloped and end_txt.startswith("custom"))
        for wall in self.current_walls:
            if not is_sloped:
                wall.height_at_end = wall.height
        self._recalculate_attached_roofs()
        self.emit_property_changed()

    def on_height_changed(self, combo):
        if self._block_updates or not self.current_walls:
            return
        idx = combo.get_active()
        if idx < 0:
            return
        if idx >= len(self.available_heights):
            self.custom_height_row.set_visible(True)
            height_inches = float(self._custom_height_adapter.read_inches())
            for wall in self.current_walls:
                wall.height = height_inches
                if not self.sloped_check.get_active():
                    wall.height_at_end = height_inches
        else:
            self.custom_height_row.set_visible(False)
            height_inches = float(self.available_heights[idx]) * 12.0
            self.custom_height_spin.handler_block(self.custom_height_handler_id)
            try:
                self._custom_height_adapter.set_inches(height_inches)
            finally:
                self.custom_height_spin.handler_unblock(self.custom_height_handler_id)
            for wall in self.current_walls:
                wall.height = height_inches
                if not self.sloped_check.get_active():
                    wall.height_at_end = height_inches
        self._recalculate_attached_roofs()
        self.emit_property_changed()

    def on_custom_height_changed(self, _spin):
        if self._block_updates or not self.current_walls:
            return
        height_inches = float(self._custom_height_adapter.read_inches())
        for wall in self.current_walls:
            wall.height = height_inches
            if not self.sloped_check.get_active():
                wall.height_at_end = height_inches
        self._recalculate_attached_roofs()
        self.emit_property_changed()

    def on_height_end_changed(self, combo):
        if self._block_updates or not self.current_walls:
            return
        idx = combo.get_active()
        if idx < 0:
            return
        if idx >= len(self.available_heights):
            self.custom_height_end_row.set_visible(self.sloped_check.get_active())
            height_inches = float(self._custom_height_end_adapter.read_inches())
            for wall in self.current_walls:
                wall.height_at_end = height_inches
        else:
            self.custom_height_end_row.set_visible(False)
            height_inches = float(self.available_heights[idx]) * 12.0
            self.custom_height_end_spin.handler_block(self.custom_height_end_handler_id)
            try:
                self._custom_height_end_adapter.set_inches(height_inches)
            finally:
                self.custom_height_end_spin.handler_unblock(self.custom_height_end_handler_id)
            for wall in self.current_walls:
                wall.height_at_end = height_inches
        self._recalculate_attached_roofs()
        self.emit_property_changed()

    def on_custom_height_end_changed(self, _spin):
        if self._block_updates or not self.current_walls:
            return
        height_inches = float(self._custom_height_end_adapter.read_inches())
        for wall in self.current_walls:
            wall.height_at_end = height_inches
        self._recalculate_attached_roofs()
        self.emit_property_changed()

    def on_exterior_toggled(self, switch, gparam):
        if self._block_updates or not self.current_walls:
            return
        is_exterior = switch.get_active()
        for wall in self.current_walls:
            wall.exterior_wall = is_exterior
        self.emit_property_changed()

    def _wall_allows_footer(self, wall: object) -> bool:
        """Return True if ``wall`` resides on the ground-floor level."""
        if self.canvas is None:
            return True
        return is_layer_on_ground_floor(
            getattr(wall, "layer_id", ""),
            getattr(self.canvas, "layers", ()),
            getattr(self.canvas, "levels", ()),
        )

    def on_footer_toggled(self, button):
        if self._block_updates or not self.current_walls:
            return
        has_footer = button.get_active()
        changed = False
        for wall in self.current_walls:
            if has_footer and not self._wall_allows_footer(wall):
                continue
            wall.footer = has_footer
            changed = True
        if has_footer and not changed:
            self._block_updates = True
            button.set_active(False)
            self._block_updates = False
            return
        self.emit_property_changed()

    def on_symbolic_toggled(self, button):
        if self._block_updates or not self.current_walls:
            return
        is_symbolic = button.get_active()
        changed = False
        for wall in self.current_walls:
            if is_symbolic and not self._wall_allows_footer(wall):
                continue
            wall.symbolic = is_symbolic
            changed = True
            # If making symbolic, also enable footer automatically
            if is_symbolic and not wall.footer:
                wall.footer = True
                self._block_updates = True
                self.footer_check.set_active(True)
                self._block_updates = False
        if is_symbolic and not changed:
            self._block_updates = True
            button.set_active(False)
            self._block_updates = False
            return
        self.emit_property_changed()

    def on_footer_left_changed(self, combo):
        if self._block_updates or not self.current_walls:
            return
        idx = combo.get_active()
        if idx < 0:
            return
        if idx >= len(self.available_footer_offsets):
            self._block_updates = True
            try:
                self.custom_footer_left_spin.handler_block(self.custom_footer_left_handler_id)
                try:
                    self._custom_footer_left_adapter.set_inches(
                        float(self.current_walls[0].footer_left_offset)
                    )
                finally:
                    self.custom_footer_left_spin.handler_unblock(self.custom_footer_left_handler_id)
            finally:
                self._block_updates = False
            self.custom_footer_left_row.set_visible(True)
            return
        offset = float(self.available_footer_offsets[idx])
        self.custom_footer_left_row.set_visible(False)
        self._block_updates = True
        try:
            self.custom_footer_left_spin.handler_block(self.custom_footer_left_handler_id)
            try:
                self._custom_footer_left_adapter.set_inches(offset)
            finally:
                self.custom_footer_left_spin.handler_unblock(self.custom_footer_left_handler_id)
        finally:
            self._block_updates = False
        for wall in self.current_walls:
            wall.footer_left_offset = offset
        self.emit_property_changed()

    def on_custom_footer_left_changed(self, _spin):
        if self._block_updates or not self.current_walls:
            return
        offset = float(self._custom_footer_left_adapter.read_inches())
        for wall in self.current_walls:
            wall.footer_left_offset = offset
        self.emit_property_changed()

    def on_footer_right_changed(self, combo):
        if self._block_updates or not self.current_walls:
            return
        idx = combo.get_active()
        if idx < 0:
            return
        if idx >= len(self.available_footer_offsets):
            self._block_updates = True
            try:
                self.custom_footer_right_spin.handler_block(self.custom_footer_right_handler_id)
                try:
                    self._custom_footer_right_adapter.set_inches(
                        float(self.current_walls[0].footer_right_offset)
                    )
                finally:
                    self.custom_footer_right_spin.handler_unblock(
                        self.custom_footer_right_handler_id
                    )
            finally:
                self._block_updates = False
            self.custom_footer_right_row.set_visible(True)
            return
        offset = float(self.available_footer_offsets[idx])
        self.custom_footer_right_row.set_visible(False)
        self._block_updates = True
        try:
            self.custom_footer_right_spin.handler_block(self.custom_footer_right_handler_id)
            try:
                self._custom_footer_right_adapter.set_inches(offset)
            finally:
                self.custom_footer_right_spin.handler_unblock(self.custom_footer_right_handler_id)
        finally:
            self._block_updates = False
        for wall in self.current_walls:
            wall.footer_right_offset = offset
        self.emit_property_changed()

    def on_custom_footer_right_changed(self, _spin):
        if self._block_updates or not self.current_walls:
            return
        offset = float(self._custom_footer_right_adapter.read_inches())
        for wall in self.current_walls:
            wall.footer_right_offset = offset
        self.emit_property_changed()

    def on_footer_depth_changed(self, combo):
        if self._block_updates or not self.current_walls:
            return
        idx = combo.get_active()
        if idx < 0:
            return
        if idx >= len(self.available_footer_depths):
            self._block_updates = True
            try:
                self.custom_footer_depth_spin.handler_block(self.custom_footer_depth_handler_id)
                try:
                    self._custom_footer_depth_adapter.set_inches(
                        float(self.current_walls[0].footer_depth)
                    )
                finally:
                    self.custom_footer_depth_spin.handler_unblock(
                        self.custom_footer_depth_handler_id
                    )
            finally:
                self._block_updates = False
            self.custom_footer_depth_row.set_visible(True)
            return
        depth = float(self.available_footer_depths[idx])
        self.custom_footer_depth_row.set_visible(False)
        self._block_updates = True
        try:
            self.custom_footer_depth_spin.handler_block(self.custom_footer_depth_handler_id)
            try:
                self._custom_footer_depth_adapter.set_inches(depth)
            finally:
                self.custom_footer_depth_spin.handler_unblock(self.custom_footer_depth_handler_id)
        finally:
            self._block_updates = False
        for wall in self.current_walls:
            wall.footer_depth = depth
        self.emit_property_changed()

    def on_custom_footer_depth_changed(self, _spin):
        if self._block_updates or not self.current_walls:
            return
        depth = float(self._custom_footer_depth_adapter.read_inches())
        for wall in self.current_walls:
            wall.footer_depth = depth
        self.emit_property_changed()

    def on_material_changed(self, combo):
        if self._block_updates or not self.current_walls:
            return
        text = combo.get_active_text()
        if text:
            for wall in self.current_walls:
                wall.material = text
        self.emit_property_changed()

    def on_left_finish_changed(self, combo):
        if self._block_updates or not self.current_walls:
            return
        text = combo.get_active_text()
        if text:
            for wall in self.current_walls:
                wall.left_finish = text
        self.emit_property_changed()

    def on_right_finish_changed(self, combo):
        if self._block_updates or not self.current_walls:
            return
        text = combo.get_active_text()
        if text:
            for wall in self.current_walls:
                wall.right_finish = text
        self.emit_property_changed()

    def on_left_color_changed(self, btn):
        if self._block_updates or not self.current_walls:
            return
        rgba = btn.get_rgba()
        rgb = (float(rgba.red), float(rgba.green), float(rgba.blue))
        for wall in self.current_walls:
            wall.left_color = rgb
        self.emit_property_changed()

    def on_right_color_changed(self, btn):
        if self._block_updates or not self.current_walls:
            return
        rgba = btn.get_rgba()
        rgb = (float(rgba.red), float(rgba.green), float(rgba.blue))
        for wall in self.current_walls:
            wall.right_color = rgb
        self.emit_property_changed()

    def on_clear_left_color(self, btn):
        if not self.current_walls:
            return
        for wall in self.current_walls:
            wall.left_color = None
        self._set_color_button(self.left_color_btn, None)
        self.emit_property_changed()

    def on_clear_right_color(self, btn):
        if not self.current_walls:
            return
        for wall in self.current_walls:
            wall.right_color = None
        self._set_color_button(self.right_color_btn, None)
        self.emit_property_changed()

    def on_left_baseboard_toggled(self, check):
        if self._block_updates or not self.current_walls:
            return
        active = bool(check.get_active())
        for wall in self.current_walls:
            wall.left_baseboard = active
        self.emit_property_changed()

    def on_right_baseboard_toggled(self, check):
        if self._block_updates or not self.current_walls:
            return
        active = bool(check.get_active())
        for wall in self.current_walls:
            wall.right_baseboard = active
        self.emit_property_changed()

    def on_left_tile_pattern_changed(self, combo: Gtk.ComboBoxText) -> None:
        pat = normalize_wall_tile_pattern(combo.get_active_id() or "none")
        self.left_tile_zone_combo.set_sensitive(pat != "none")
        if self._block_updates or not self.current_walls:
            return
        for wall in self.current_walls:
            wall.left_tile_pattern = pat
        self.emit_property_changed()

    def on_left_tile_zone_changed(self, combo: Gtk.ComboBoxText) -> None:
        if self._block_updates or not self.current_walls:
            return
        zone = normalize_wall_tile_zone(combo.get_active_id() or "full")
        for wall in self.current_walls:
            wall.left_tile_zone = zone
        self.emit_property_changed()

    def on_right_tile_pattern_changed(self, combo: Gtk.ComboBoxText) -> None:
        pat = normalize_wall_tile_pattern(combo.get_active_id() or "none")
        self.right_tile_zone_combo.set_sensitive(pat != "none")
        if self._block_updates or not self.current_walls:
            return
        for wall in self.current_walls:
            wall.right_tile_pattern = pat
        self.emit_property_changed()

    def on_right_tile_zone_changed(self, combo: Gtk.ComboBoxText) -> None:
        if self._block_updates or not self.current_walls:
            return
        zone = normalize_wall_tile_zone(combo.get_active_id() or "full")
        for wall in self.current_walls:
            wall.right_tile_zone = zone
        self.emit_property_changed()

    def on_baseboard_profile_changed(self, combo: Gtk.ComboBoxText) -> None:
        if self._block_updates or not self.current_walls:
            return
        profile = normalize_baseboard_profile(combo.get_active_id() or "colonial")
        for wall in self.current_walls:
            wall.baseboard_profile = profile
        self.emit_property_changed()

    def on_left_crown_changed(self, combo: Gtk.ComboBoxText) -> None:
        if self._block_updates or not self.current_walls:
            return
        profile = normalize_crown_profile(combo.get_active_id() or "none")
        for wall in self.current_walls:
            wall.left_crown = profile
        self.emit_property_changed()

    def on_right_crown_changed(self, combo: Gtk.ComboBoxText) -> None:
        if self._block_updates or not self.current_walls:
            return
        profile = normalize_crown_profile(combo.get_active_id() or "none")
        for wall in self.current_walls:
            wall.right_crown = profile
        self.emit_property_changed()

    def on_left_chair_rail_changed(self, combo: Gtk.ComboBoxText) -> None:
        if self._block_updates or not self.current_walls:
            return
        profile = normalize_chair_rail_profile(combo.get_active_id() or "none")
        for wall in self.current_walls:
            wall.left_chair_rail = profile
        self.emit_property_changed()

    def on_right_chair_rail_changed(self, combo: Gtk.ComboBoxText) -> None:
        if self._block_updates or not self.current_walls:
            return
        profile = normalize_chair_rail_profile(combo.get_active_id() or "none")
        for wall in self.current_walls:
            wall.right_chair_rail = profile
        self.emit_property_changed()

    def on_trim_color_changed(self, btn: Gtk.ColorButton) -> None:
        if self._block_updates or not self.current_walls:
            return
        rgba = btn.get_rgba()
        rgb = (float(rgba.red), float(rgba.green), float(rgba.blue))
        for wall in self.current_walls:
            wall.trim_color = rgb
        self.emit_property_changed()

    def on_clear_trim_color(self, _btn: Gtk.Button) -> None:
        if not self.current_walls:
            return
        for wall in self.current_walls:
            wall.trim_color = None
        self._set_color_button(self.trim_color_btn, None)
        self.emit_property_changed()

    def on_swap_wall_sides(self, btn):
        if not self.current_walls:
            return
        for wall in self.current_walls:
            wall.left_finish, wall.right_finish = (
                getattr(wall, "right_finish", "Drywall"),
                getattr(wall, "left_finish", "Drywall"),
            )
            wall.left_color, wall.right_color = (
                getattr(wall, "right_color", None),
                getattr(wall, "left_color", None),
            )
            wall.left_baseboard, wall.right_baseboard = (
                bool(getattr(wall, "right_baseboard", False)),
                bool(getattr(wall, "left_baseboard", False)),
            )
            wall.left_crown, wall.right_crown = (
                getattr(wall, "right_crown", "none"),
                getattr(wall, "left_crown", "none"),
            )
            wall.left_chair_rail, wall.right_chair_rail = (
                getattr(wall, "right_chair_rail", "none"),
                getattr(wall, "left_chair_rail", "none"),
            )
            wall.left_tile_pattern, wall.right_tile_pattern = (
                getattr(wall, "right_tile_pattern", "none"),
                getattr(wall, "left_tile_pattern", "none"),
            )
            wall.left_tile_zone, wall.right_tile_zone = (
                getattr(wall, "right_tile_zone", "full"),
                getattr(wall, "left_tile_zone", "full"),
            )
            wall.left_tile_scale, wall.right_tile_scale = (
                getattr(wall, "right_tile_scale", 1.0),
                getattr(wall, "left_tile_scale", 1.0),
            )
            wall.left_tile_color, wall.right_tile_color = (
                getattr(wall, "right_tile_color", None),
                getattr(wall, "left_tile_color", None),
            )
        self.set_wall(self.current_walls)
        self.emit_property_changed()

    @staticmethod
    def _set_color_button(btn, color):
        rgba = Gdk.RGBA()
        if isinstance(color, (tuple, list)) and len(color) >= 3:
            rgba.red, rgba.green, rgba.blue, rgba.alpha = (
                float(color[0]), float(color[1]), float(color[2]), 1.0
            )
        else:
            rgba.red, rgba.green, rgba.blue, rgba.alpha = (0.85, 0.85, 0.85, 1.0)
        btn.set_rgba(rgba)

    def on_stud_spacing_changed(self, combo):
        if self._block_updates or not self.current_walls:
            return
        idx = combo.get_active()
        if idx < 0:
            return
        if idx >= len(self.available_stud_spacings):
            self._block_updates = True
            try:
                self.custom_stud_spin.handler_block(self.custom_stud_handler_id)
                try:
                    self._custom_stud_adapter.set_inches(float(self.current_walls[0].stud_spacing))
                finally:
                    self.custom_stud_spin.handler_unblock(self.custom_stud_handler_id)
            finally:
                self._block_updates = False
            self.custom_stud_row.set_visible(True)
            return
        spacing = float(self.available_stud_spacings[idx])
        self.custom_stud_row.set_visible(False)
        self._block_updates = True
        try:
            self.custom_stud_spin.handler_block(self.custom_stud_handler_id)
            try:
                self._custom_stud_adapter.set_inches(spacing)
            finally:
                self.custom_stud_spin.handler_unblock(self.custom_stud_handler_id)
        finally:
            self._block_updates = False
        for wall in self.current_walls:
            wall.stud_spacing = spacing
        self.emit_property_changed()

    def on_custom_stud_spacing_changed(self, _spin):
        if self._block_updates or not self.current_walls:
            return
        spacing = float(self._custom_stud_adapter.read_inches())
        for wall in self.current_walls:
            wall.stud_spacing = spacing
        self.emit_property_changed()

    def refresh_unit_labels(self) -> None:
        """Refresh all wall preset combos, molding choices, and length spin adapters."""
        was_blocked = self._block_updates
        self._block_updates = True
        try:
            for adapter in (
                self._custom_thickness_adapter,
                self._custom_height_adapter,
                self._custom_height_end_adapter,
                self._custom_footer_left_adapter,
                self._custom_footer_right_adapter,
                self._custom_footer_depth_adapter,
                self._custom_stud_adapter,
                self._radius_adapter,
                self._sagitta_adapter,
            ):
                adapter.refresh_units()

            heights_in = [float(h) * 12.0 for h in self.available_heights]
            repopulate_length_preset_combo(
                self.thickness_combo,
                self.available_thicknesses,
                format_item=self._format_thickness_preset,
                include_custom=True,
                default_index=1,
            )
            repopulate_length_preset_combo(
                self.height_combo,
                heights_in,
                format_item=self._format_height_preset,
                include_custom=True,
                default_index=0,
            )
            repopulate_length_preset_combo(
                self.height_end_combo,
                heights_in,
                format_item=self._format_height_preset,
                include_custom=True,
                default_index=0,
            )
            repopulate_length_preset_combo(
                self.footer_left_combo,
                self.available_footer_offsets,
                include_custom=True,
                default_index=5,
            )
            repopulate_length_preset_combo(
                self.footer_right_combo,
                self.available_footer_offsets,
                include_custom=True,
                default_index=5,
            )
            repopulate_length_preset_combo(
                self.footer_depth_combo,
                self.available_footer_depths,
                include_custom=True,
                default_index=0,
            )
            repopulate_length_preset_combo(
                self.stud_combo,
                self.available_stud_spacings,
                include_custom=True,
                default_index=1,
            )

            zones = wall_tile_zone_choices()
            crowns = crown_profile_choices()
            rails = chair_rail_profile_choices()
            repopulate_id_combo(self.left_tile_zone_combo, zones, default_id="full")
            repopulate_id_combo(self.right_tile_zone_combo, zones, default_id="full")
            repopulate_id_combo(
                self.baseboard_profile_combo, baseboard_profile_choices(), default_id="colonial"
            )
            repopulate_id_combo(self.left_crown_combo, crowns, default_id="none")
            repopulate_id_combo(self.right_crown_combo, crowns, default_id="none")
            repopulate_id_combo(self.left_chair_rail_combo, rails, default_id="none")
            repopulate_id_combo(self.right_chair_rail_combo, rails, default_id="none")
            self._update_arc_length_display()
        finally:
            self._block_updates = was_blocked

    def on_insulation_changed(self, combo):
        if self._block_updates or not self.current_walls:
            return
        text = combo.get_active_text()
        if text:
            for wall in self.current_walls:
                wall.insulation_type = text
        self.emit_property_changed()

    def on_fire_rating_changed(self, combo):
        if self._block_updates or not self.current_walls:
            return
        text = combo.get_active_text()
        if text.lower() != "custom":
            # Extract the numeric part and convert to float
            rating = float(text.split()[0])
            for wall in self.current_walls:
                wall.fire_rating = rating
        self.emit_property_changed()

    def on_curved_toggled(self, switch, gparam):
        """Handle curved wall toggle."""
        if self._block_updates or not self.current_walls:
            return
        import math
        
        is_curved = switch.get_active()
        for wall in self.current_walls:
            if is_curved and not wall.is_curved:
                # Convert straight to curved - create default bulge
                mid_x = (wall.start[0] + wall.end[0]) / 2
                mid_y = (wall.start[1] + wall.end[1]) / 2
                
                dx = wall.end[0] - wall.start[0]
                dy = wall.end[1] - wall.start[1]
                length = math.hypot(dx, dy)
                
                if length > 0:
                    # Default bulge at 1/4 wall length perpendicular
                    bulge_x = mid_x - dy / 4
                    bulge_y = mid_y + dx / 4
                    
                    # Calculate arc geometry using canvas method if available
                    if hasattr(self.canvas, 'get_circle_from_3_points'):
                        geom = self.canvas.get_circle_from_3_points(
                            wall.start, wall.end, (bulge_x, bulge_y))
                        if geom:
                            (cx, cy), radius = geom
                            wall.is_curved = True
                            wall.arc_center = (cx, cy)
                            wall.arc_radius = radius
            elif not is_curved and wall.is_curved:
                # Convert curved to straight
                wall.is_curved = False
                wall.arc_center = None
                wall.arc_radius = None
        
        self._update_curve_controls()
        self.emit_property_changed()

    def on_radius_changed(self, spin):
        """Handle radius value change - adjust arc while maintaining sagitta direction."""
        if self._block_updates or not self.current_walls:
            return
        import math
        
        new_radius = float(self._radius_adapter.read_inches())
        
        for wall in self.current_walls:
            if not wall.is_curved or not wall.arc_center:
                continue
            
            # Calculate chord geometry
            start_x, start_y = wall.start
            end_x, end_y = wall.end
            chord_mid_x = (start_x + end_x) / 2
            chord_mid_y = (start_y + end_y) / 2
            half_chord = math.hypot(end_x - start_x, end_y - start_y) / 2
            
            # Can't have radius smaller than half chord
            if new_radius < half_chord:
                new_radius = half_chord + 0.1
                self._block_updates = True
                self._radius_adapter.set_inches(new_radius)
                self._block_updates = False
            
            # Get current arc direction (which side of chord is center)
            old_cx, old_cy = wall.arc_center
            chord_dx = end_x - start_x
            chord_dy = end_y - start_y
            chord_len = math.hypot(chord_dx, chord_dy)
            
            if chord_len > 0:
                # Perpendicular direction
                perp_x = -chord_dy / chord_len
                perp_y = chord_dx / chord_len
                
                # Determine which side center is on
                to_center_x = old_cx - chord_mid_x
                to_center_y = old_cy - chord_mid_y
                center_side = perp_x * to_center_x + perp_y * to_center_y
                
                # Calculate new center position with new radius
                # Distance from chord midpoint to center = sqrt(r² - half_chord²)
                if new_radius >= half_chord:
                    center_dist = math.sqrt(new_radius**2 - half_chord**2)
                    
                    # Keep same side as before
                    if center_side >= 0:
                        new_cx = chord_mid_x + perp_x * center_dist
                        new_cy = chord_mid_y + perp_y * center_dist
                    else:
                        new_cx = chord_mid_x - perp_x * center_dist
                        new_cy = chord_mid_y - perp_y * center_dist
                    
                    wall.arc_center = (new_cx, new_cy)
                    wall.arc_radius = new_radius
        
        self._update_arc_length_display()
        self.emit_property_changed()

    def on_sagitta_changed(self, spin):
        """Handle sagitta/bulge value change."""
        if self._block_updates or not self.current_walls:
            return
        import math
        
        sagitta = float(self._sagitta_adapter.read_inches())
        
        for wall in self.current_walls:
            if not wall.is_curved:
                continue
            
            # Calculate chord geometry
            start_x, start_y = wall.start
            end_x, end_y = wall.end
            chord_mid_x = (start_x + end_x) / 2
            chord_mid_y = (start_y + end_y) / 2
            half_chord = math.hypot(end_x - start_x, end_y - start_y) / 2
            
            chord_dx = end_x - start_x
            chord_dy = end_y - start_y
            chord_len = math.hypot(chord_dx, chord_dy)
            
            if chord_len > 0 and abs(sagitta) > 0.1:
                # Perpendicular unit vector
                perp_x = -chord_dy / chord_len
                perp_y = chord_dx / chord_len
                
                # Calculate radius from sagitta: r = (s² + c²) / (2|s|)
                new_radius = (sagitta**2 + half_chord**2) / (2 * abs(sagitta))
                
                # Distance from chord midpoint to center
                center_dist = new_radius - abs(sagitta)
                
                # Position center based on sagitta sign
                if sagitta > 0:
                    new_cx = chord_mid_x - perp_x * center_dist
                    new_cy = chord_mid_y - perp_y * center_dist
                else:
                    new_cx = chord_mid_x + perp_x * center_dist
                    new_cy = chord_mid_y + perp_y * center_dist
                
                wall.arc_center = (new_cx, new_cy)
                wall.arc_radius = new_radius
        
        self._update_radius_display()
        self._update_arc_length_display()
        self.emit_property_changed()

    def _update_curve_controls(self):
        """Update curve control values from current walls."""
        if not self.current_walls:
            return
        
        import math
        first_wall = self.current_walls[0]
        
        self._block_updates = True
        
        # Update radius and sagitta sensitivity based on curved state
        is_curved = first_wall.is_curved if first_wall else False
        self.radius_spin.set_sensitive(is_curved)
        self.sagitta_spin.set_sensitive(is_curved)
        
        if is_curved and first_wall.arc_radius:
            self._radius_adapter.set_inches(float(first_wall.arc_radius))
            
            # Calculate sagitta
            start_x, start_y = first_wall.start
            end_x, end_y = first_wall.end
            chord_mid_x = (start_x + end_x) / 2
            chord_mid_y = (start_y + end_y) / 2
            half_chord = math.hypot(end_x - start_x, end_y - start_y) / 2
            
            if first_wall.arc_center:
                cx, cy = first_wall.arc_center
                chord_dx = end_x - start_x
                chord_dy = end_y - start_y
                chord_len = math.hypot(chord_dx, chord_dy)
                
                if chord_len > 0:
                    perp_x = -chord_dy / chord_len
                    perp_y = chord_dx / chord_len
                    
                    # Sagitta = radius - center_dist (with sign based on direction)
                    to_center_x = cx - chord_mid_x
                    to_center_y = cy - chord_mid_y
                    center_dist = math.hypot(to_center_x, to_center_y)
                    
                    # Determine sign based on which side of chord
                    center_side = perp_x * to_center_x + perp_y * to_center_y
                    sagitta = first_wall.arc_radius - center_dist
                    if center_side < 0:
                        sagitta = -sagitta
                    
                    self._sagitta_adapter.set_inches(float(sagitta))
        else:
            self._radius_adapter.set_inches(1.0)
            self._sagitta_adapter.set_inches(0.0)
        
        self._update_arc_length_display()
        self._block_updates = False

    def _update_radius_display(self):
        """Update radius spin from current wall."""
        if not self.current_walls:
            return
        first_wall = self.current_walls[0]
        if first_wall.is_curved and first_wall.arc_radius:
            self._block_updates = True
            self._radius_adapter.set_inches(float(first_wall.arc_radius))
            self._block_updates = False

    def _update_arc_length_display(self):
        """Update arc length label from current wall geometry."""
        import math
        
        if not self.current_walls:
            self.arc_length_label.set_text("—")
            return
        
        first_wall = self.current_walls[0]
        if not first_wall.is_curved or not first_wall.arc_center or not first_wall.arc_radius:
            self.arc_length_label.set_text("—")
            return
        
        cx, cy = first_wall.arc_center
        radius = first_wall.arc_radius
        
        # Calculate arc angle
        start_angle = math.atan2(first_wall.start[1] - cy, first_wall.start[0] - cx)
        end_angle = math.atan2(first_wall.end[1] - cy, first_wall.end[0] - cx)
        
        angle_diff = end_angle - start_angle
        while angle_diff > math.pi:
            angle_diff -= 2 * math.pi
        while angle_diff < -math.pi:
            angle_diff += 2 * math.pi
        
        arc_length = abs(angle_diff) * radius
        
        # Format display
        arc_str = MeasurementConverter.format_measurement(arc_length, use_fraction=False)
        self.arc_length_label.set_text(arc_str)


    def emit_property_changed(self):
        """Notify the rest of the app that the model changed."""
        _notify_canvas_changed(getattr(self, "canvas", None))

    # ───── populate UI from a Wall instance ─────
    def set_wall(self, wall_objs):
        """Set wall properties. Accepts either a single wall or a list of walls."""
        # Block change handlers while we sync the UI
        self._block_updates = True

        # Normalize to list
        if not isinstance(wall_objs, list):
            wall_objs = [wall_objs]

        self.current_walls = wall_objs

        if not wall_objs:
            self._block_updates = False
            return

        # Use first wall as reference for displaying values
        first_wall = wall_objs[0]

        # Check for multi-selection variations
        has_mixed_heights = False
        if len(wall_objs) > 1:
            ref_h = first_wall.height
            ref_h_end = getattr(first_wall, 'height_at_end', ref_h)
            for w in wall_objs[1:]:
                w_end = getattr(w, 'height_at_end', w.height)
                if abs(w.height - ref_h) > 0.01 or abs(w_end - ref_h_end) > 0.01:
                    has_mixed_heights = True
                    break

        if has_mixed_heights:
            self.warning_label.set_markup('<span foreground="#d97706"><b>⚠ Selected walls have varying heights</b></span>')
            self.warning_label.set_visible(True)
        else:
            self.warning_label.set_visible(False)

        #
        # Thickness (wall.width is in inches, matches self.available_thicknesses)
        #
        raw_thickness = float(first_wall.width)
        thickness_index = self._match_float_preset(self.available_thicknesses, raw_thickness)

        self.thickness_combo.handler_block(self.thickness_handler_id)
        self.thickness_combo.set_active(thickness_index)
        self.thickness_combo.handler_unblock(self.thickness_handler_id)
        self.custom_thickness_spin.handler_block(self.custom_thickness_handler_id)
        try:
            self._custom_thickness_adapter.set_inches(raw_thickness)
        finally:
            self.custom_thickness_spin.handler_unblock(self.custom_thickness_handler_id)
        self.custom_thickness_row.set_visible(thickness_index == len(self.available_thicknesses))

        # Sloped Toggle
        is_sloped = first_wall.is_sloped
        self.sloped_check.handler_block(self.sloped_handler_id)
        self.sloped_check.set_active(is_sloped)
        self.sloped_check.handler_unblock(self.sloped_handler_id)
        self.height_label.set_label("Start Height:" if is_sloped else "Height:")
        self.height_end_row.set_visible(is_sloped)

        # Height / Start Height (wall.height is in inches, UI matches self.available_heights in feet)
        raw_height = float(first_wall.height) if first_wall.height is not None else 96.0
        height_feet = raw_height / 12.0
        height_index = len(self.available_heights)  # Default to "Custom" if not a preset
        for i, ft in enumerate(self.available_heights):
            if abs(ft - height_feet) < 1e-4:
                height_index = i
                break

        self.height_combo.handler_block(self.height_handler_id)
        self.height_combo.set_active(height_index)
        self.height_combo.handler_unblock(self.height_handler_id)
        self.custom_height_spin.handler_block(self.custom_height_handler_id)
        try:
            self._custom_height_adapter.set_inches(raw_height)
        finally:
            self.custom_height_spin.handler_unblock(self.custom_height_handler_id)
        self.custom_height_row.set_visible(height_index == len(self.available_heights))

        # End Height
        raw_height_end = float(first_wall.height_at_end) if first_wall.height_at_end is not None else raw_height
        height_end_feet = raw_height_end / 12.0
        height_end_index = len(self.available_heights)  # Default to "Custom" if not a preset
        for i, ft in enumerate(self.available_heights):
            if abs(ft - height_end_feet) < 1e-4:
                height_end_index = i
                break

        self.height_end_combo.handler_block(self.height_end_handler_id)
        self.height_end_combo.set_active(height_end_index)
        self.height_end_combo.handler_unblock(self.height_end_handler_id)
        self.custom_height_end_spin.handler_block(self.custom_height_end_handler_id)
        try:
            self._custom_height_end_adapter.set_inches(raw_height_end)
        finally:
            self.custom_height_end_spin.handler_unblock(self.custom_height_end_handler_id)
        self.custom_height_end_row.set_visible(is_sloped and height_end_index == len(self.available_heights))

        #
        # Exterior
        #
        self.exterior_switch.set_active(first_wall.exterior_wall)

        #
        # Footer fields (restricted to ground-floor level)
        #
        allow_footer = any(self._wall_allows_footer(w) for w in wall_objs)
        self.footer_check.set_active(first_wall.footer)
        self.footer_check.set_sensitive(allow_footer or bool(first_wall.footer))
        self.symbolic_check.set_sensitive(allow_footer)
        self.footer_left_combo.set_sensitive(allow_footer)
        self.footer_right_combo.set_sensitive(allow_footer)
        self.footer_depth_combo.set_sensitive(allow_footer)
        self.custom_footer_left_spin.set_sensitive(allow_footer)
        self.custom_footer_right_spin.set_sensitive(allow_footer)
        self.custom_footer_depth_spin.set_sensitive(allow_footer)
        footer_tip = (
            None
            if allow_footer
            else "Wall footers are only available on the ground-floor level."
        )
        self.footer_check.set_tooltip_text(footer_tip)
        self.symbolic_check.set_tooltip_text(footer_tip)
        self.footer_left_combo.set_tooltip_text(footer_tip)
        self.footer_right_combo.set_tooltip_text(footer_tip)
        self.footer_depth_combo.set_tooltip_text(footer_tip)
        self.custom_footer_left_spin.set_tooltip_text(footer_tip)
        self.custom_footer_right_spin.set_tooltip_text(footer_tip)
        self.custom_footer_depth_spin.set_tooltip_text(footer_tip)

        raw_fl = float(first_wall.footer_left_offset)
        fl_idx = self._match_float_preset(self.available_footer_offsets, raw_fl)
        self.footer_left_combo.set_active(fl_idx)
        self.custom_footer_left_spin.handler_block(self.custom_footer_left_handler_id)
        try:
            self._custom_footer_left_adapter.set_inches(raw_fl)
        finally:
            self.custom_footer_left_spin.handler_unblock(self.custom_footer_left_handler_id)
        self.custom_footer_left_row.set_visible(fl_idx == len(self.available_footer_offsets))

        raw_fr = float(first_wall.footer_right_offset)
        fr_idx = self._match_float_preset(self.available_footer_offsets, raw_fr)
        self.footer_right_combo.set_active(fr_idx)
        self.custom_footer_right_spin.handler_block(self.custom_footer_right_handler_id)
        try:
            self._custom_footer_right_adapter.set_inches(raw_fr)
        finally:
            self.custom_footer_right_spin.handler_unblock(self.custom_footer_right_handler_id)
        self.custom_footer_right_row.set_visible(fr_idx == len(self.available_footer_offsets))

        raw_fd = float(first_wall.footer_depth)
        fd_idx = self._match_float_preset(self.available_footer_depths, raw_fd)
        self.footer_depth_combo.set_active(fd_idx)
        self.custom_footer_depth_spin.handler_block(self.custom_footer_depth_handler_id)
        try:
            self._custom_footer_depth_adapter.set_inches(raw_fd)
        finally:
            self.custom_footer_depth_spin.handler_unblock(self.custom_footer_depth_handler_id)
        self.custom_footer_depth_row.set_visible(fd_idx == len(self.available_footer_depths))
        self.symbolic_check.set_active(getattr(first_wall, 'symbolic', False))

        #
        # Materials & finishes
        #
        self.material_combo.set_active(
            self._find_combo_index(self.material_combo, first_wall.material)
        )

        # Per-side finishes & baseboards
        self.left_finish_combo.set_active(
            self._find_combo_index(
                self.left_finish_combo,
                getattr(first_wall, "left_finish", "Drywall"),
            )
        )
        self.right_finish_combo.set_active(
            self._find_combo_index(
                self.right_finish_combo,
                getattr(first_wall, "right_finish", "Drywall"),
            )
        )
        self._set_color_button(self.left_color_btn, getattr(first_wall, "left_color", None))
        self._set_color_button(self.right_color_btn, getattr(first_wall, "right_color", None))
        self.left_baseboard_check.set_active(bool(getattr(first_wall, "left_baseboard", False)))
        self.right_baseboard_check.set_active(bool(getattr(first_wall, "right_baseboard", False)))
        l_pat = normalize_wall_tile_pattern(getattr(first_wall, "left_tile_pattern", "none"))
        l_zone = normalize_wall_tile_zone(getattr(first_wall, "left_tile_zone", "full"))
        r_pat = normalize_wall_tile_pattern(getattr(first_wall, "right_tile_pattern", "none"))
        r_zone = normalize_wall_tile_zone(getattr(first_wall, "right_tile_zone", "full"))
        self.left_tile_pattern_combo.set_active_id(l_pat)
        self.left_tile_zone_combo.set_active_id(l_zone)
        self.left_tile_zone_combo.set_sensitive(l_pat != "none")
        self.right_tile_pattern_combo.set_active_id(r_pat)
        self.right_tile_zone_combo.set_active_id(r_zone)
        self.right_tile_zone_combo.set_sensitive(r_pat != "none")
        self.baseboard_profile_combo.set_active_id(
            normalize_baseboard_profile(getattr(first_wall, "baseboard_profile", "colonial"))
        )
        self.left_crown_combo.set_active_id(
            normalize_crown_profile(getattr(first_wall, "left_crown", "none"))
        )
        self.right_crown_combo.set_active_id(
            normalize_crown_profile(getattr(first_wall, "right_crown", "none"))
        )
        self.left_chair_rail_combo.set_active_id(
            normalize_chair_rail_profile(getattr(first_wall, "left_chair_rail", "none"))
        )
        self.right_chair_rail_combo.set_active_id(
            normalize_chair_rail_profile(getattr(first_wall, "right_chair_rail", "none"))
        )
        self._set_color_button(self.trim_color_btn, getattr(first_wall, "trim_color", None))

        #
        # Structural details
        #
        raw_stud = float(first_wall.stud_spacing)
        stud_idx = self._match_float_preset(self.available_stud_spacings, raw_stud)
        self.stud_combo.set_active(stud_idx)
        self.custom_stud_spin.handler_block(self.custom_stud_handler_id)
        try:
            self._custom_stud_adapter.set_inches(raw_stud)
        finally:
            self.custom_stud_spin.handler_unblock(self.custom_stud_handler_id)
        self.custom_stud_row.set_visible(stud_idx == len(self.available_stud_spacings))
        raw_ins = str(getattr(first_wall, "insulation_type", "") or "").strip().lower()
        if raw_ins in ("", "none"):
            ins_label = "None"
        elif "fiberglass" in raw_ins:
            ins_label = "Fiberglass"
        elif "spray" in raw_ins:
            ins_label = "Spray-in"
        elif "rockwool" in raw_ins:
            ins_label = "Rockwool"
        else:
            ins_label = "None"
        self.insulation_combo.set_active(
            self._find_combo_index(self.insulation_combo, ins_label)
        )
        self.fire_combo.set_active(self._find_combo_index(
            self.fire_combo, f"{int(first_wall.fire_rating)}"))

        #
        # Curved wall properties
        #
        is_curved = getattr(first_wall, 'is_curved', False)
        self.curved_switch.set_active(is_curved)
        self.radius_spin.set_sensitive(is_curved)
        self.sagitta_spin.set_sensitive(is_curved)
        
        if is_curved and first_wall.arc_radius:
            self._radius_adapter.set_inches(float(first_wall.arc_radius))
            
            # Calculate and display sagitta
            import math
            start_x, start_y = first_wall.start
            end_x, end_y = first_wall.end
            chord_mid_x = (start_x + end_x) / 2
            chord_mid_y = (start_y + end_y) / 2
            
            if first_wall.arc_center:
                cx, cy = first_wall.arc_center
                chord_dx = end_x - start_x
                chord_dy = end_y - start_y
                chord_len = math.hypot(chord_dx, chord_dy)
                
                if chord_len > 0:
                    perp_x = -chord_dy / chord_len
                    perp_y = chord_dx / chord_len
                    
                    to_center_x = cx - chord_mid_x
                    to_center_y = cy - chord_mid_y
                    center_dist = math.hypot(to_center_x, to_center_y)
                    
                    center_side = perp_x * to_center_x + perp_y * to_center_y
                    sagitta = first_wall.arc_radius - center_dist
                    if center_side < 0:
                        sagitta = -sagitta
                    
                    self._sagitta_adapter.set_inches(float(sagitta))
        else:
            self._radius_adapter.set_inches(1.0)
            self._sagitta_adapter.set_inches(0.0)
        
        self._update_arc_length_display()

        # Done syncing, let change handlers run again
        self._block_updates = False

