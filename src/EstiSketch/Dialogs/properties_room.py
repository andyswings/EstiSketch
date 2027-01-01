"""Room and floor-opening property editor widgets for PropertiesDock."""

from __future__ import annotations


import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gdk, GObject, Gtk  # noqa: E402

from ..Canvas.floor_patterns import floor_pattern_choices  # noqa: E402
from ..components import (  # noqa: E402
    CEILING_TYPES,
    FLOOR_OPENING_DEFAULT_LABELS,
    FLOOR_OPENING_TYPES,
    VAULT_DIRECTIONS,
)
from ..geometry.ceilings import (  # noqa: E402
    CEILING_PATTERNS,
    effective_dropped_height,
    normalize_ceiling_pattern,
    normalize_ceiling_type,
    normalize_vault_direction,
    resolve_vault_frame,
)
from ..geometry.moldings import (  # noqa: E402
    baseboard_profile_choices,
    chair_rail_profile_choices,
    crown_profile_choices,
    find_walls_bordering_room,
    normalize_baseboard_profile,
    normalize_chair_rail_profile,
    normalize_crown_profile,
)
from ..geometry.room_holes import (  # noqa: E402
    polygon_area,
    room_floor_area_sqft,
    sync_stair_holes,
)
from ..geometry.room_summary import room_perimeter_feet  # noqa: E402
from ..geometry.skids import (  # noqa: E402
    FOUNDATION_TYPES,
    SKID_DIRECTIONS,
    SKID_SIZES,
    normalize_foundation_type,
    normalize_skid_direction,
    normalize_skid_size,
)
from ..measurement_utils import (  # noqa: E402
    area_unit_label,
    format_area_sqft,
    format_length_compact,
    format_linear_ft,
    linear_unit_label,
)
from .unit_widgets import (  # noqa: E402
    LengthSpinAdapter,
    PitchSpinAdapter,
    repopulate_id_combo,
    repopulate_length_preset_combo,
)


class RoomPropertiesWidget(Gtk.Box):
    __gsignals__ = {
        'property-changed': (GObject.SignalFlags.RUN_FIRST, None, ()),
    }

    def __init__(self):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        self.current_rooms = []
        self._block_updates = False

        # Frame - Basic Properties
        basic_frame = Gtk.Frame(label="Room Properties")
        basic_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        basic_box.set_margin_top(6)
        basic_box.set_margin_bottom(6)
        basic_box.set_margin_start(6)
        basic_box.set_margin_end(6)
        basic_frame.set_child(basic_box)
        self.append(basic_frame)

        # Name
        name_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        name_row.append(Gtk.Label(label="Name:"))
        self.name_entry = Gtk.Entry()
        self.name_entry.set_hexpand(True)
        name_row.append(self.name_entry)
        basic_box.append(name_row)

        # Room Number
        num_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        num_row.append(Gtk.Label(label="Room #:"))
        self.room_number_entry = Gtk.Entry()
        self.room_number_entry.set_placeholder_text("e.g. 101")
        self.room_number_entry.set_hexpand(True)
        num_row.append(self.room_number_entry)
        basic_box.append(num_row)

        # On-canvas tag options & live metrics
        tag_frame = Gtk.Frame(label="Room Tag & Metrics")
        tag_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        tag_box.set_margin_top(6)
        tag_box.set_margin_bottom(6)
        tag_box.set_margin_start(6)
        tag_box.set_margin_end(6)
        tag_frame.set_child(tag_box)

        self.show_tag_check = Gtk.CheckButton(label="Show Room Tag on Plan")
        self.show_tag_check.set_active(True)
        tag_box.append(self.show_tag_check)

        self.show_area_check = Gtk.CheckButton(label=f"Show Net Area ({area_unit_label()})")
        self.show_area_check.set_active(True)
        tag_box.append(self.show_area_check)

        self.show_perimeter_check = Gtk.CheckButton(
            label=f"Show Perimeter ({linear_unit_label()})"
        )
        self.show_perimeter_check.set_active(False)
        tag_box.append(self.show_perimeter_check)

        self.metrics_label = Gtk.Label(label="Net Area: — | Perim: —")
        self.metrics_label.set_xalign(0.0)
        self.metrics_label.set_wrap(True)
        self.metrics_label.add_css_class("dim-label")
        tag_box.append(self.metrics_label)
        self.append(tag_frame)

        # Room Type
        type_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        type_row.append(Gtk.Label(label="Type:"))
        self.type_combo = Gtk.ComboBoxText()
        for t in [
            "undefined",
            "living",
            "bedroom",
            "bathroom",
            "kitchen",
            "dining",
            "office",
            "garage",
            "shed",
            "storage",
        ]:
            self.type_combo.append_text(t)
        self.type_combo.set_active(0)
        type_row.append(self.type_combo)
        basic_box.append(type_row)

        # Floor Type
        floor_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        floor_row.append(Gtk.Label(label="Floor:"))
        self.floor_combo = Gtk.ComboBoxText()
        for f in ["default", "hardwood", "tile", "carpet", "concrete", "laminate"]:
            self.floor_combo.append_text(f)
        self.floor_combo.set_active(0)
        floor_row.append(self.floor_combo)
        basic_box.append(floor_row)

        # Ceiling Type
        ceiling_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        ceiling_row.append(Gtk.Label(label="Ceiling:"))
        self.ceiling_type_combo = Gtk.ComboBoxText()
        for ckey, clabel in CEILING_TYPES:
            self.ceiling_type_combo.append(ckey, clabel)
        self.ceiling_type_combo.set_active_id("flat")
        ceiling_row.append(self.ceiling_type_combo)
        basic_box.append(ceiling_row)

        # Contextual Ceiling Geometry Parameters
        self.ceiling_params_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)

        self.ceiling_drop_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        drop_lbl = Gtk.Label(label="Ceiling Drop (in):")
        self.ceiling_drop_row.append(drop_lbl)
        self.ceiling_drop_spin = Gtk.SpinButton.new_with_range(1.0, 72.0, 1.0)
        self.ceiling_drop_spin.set_digits(1)
        self.ceiling_drop_spin.set_value(12.0)
        self.ceiling_drop_row.append(self.ceiling_drop_spin)
        self._ceiling_drop_adapter = LengthSpinAdapter(
            self.ceiling_drop_spin,
            1.0,
            72.0,
            1.0,
            1,
            initial_in=12.0,
            label=drop_lbl,
            label_template="Ceiling Drop ({unit}):",
        )
        self.ceiling_params_box.append(self.ceiling_drop_row)

        self.tray_border_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        tray_lbl = Gtk.Label(label="Tray Border Width (in):")
        self.tray_border_row.append(tray_lbl)
        self.tray_border_spin = Gtk.SpinButton.new_with_range(6.0, 72.0, 2.0)
        self.tray_border_spin.set_digits(1)
        self.tray_border_spin.set_value(24.0)
        self.tray_border_row.append(self.tray_border_spin)
        self._tray_border_adapter = LengthSpinAdapter(
            self.tray_border_spin,
            6.0,
            72.0,
            2.0,
            1,
            initial_in=24.0,
            label=tray_lbl,
            label_template="Tray Border Width ({unit}):",
        )
        self.ceiling_params_box.append(self.tray_border_row)

        self.vault_pitch_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        vpitch_lbl = Gtk.Label(label="Vault Pitch (/12):")
        self.vault_pitch_row.append(vpitch_lbl)
        self.vault_pitch_spin = Gtk.SpinButton.new_with_range(1.0, 12.0, 0.5)
        self.vault_pitch_spin.set_digits(1)
        self.vault_pitch_spin.set_value(4.0)
        self.vault_pitch_row.append(self.vault_pitch_spin)
        self._vault_pitch_adapter = PitchSpinAdapter(
            self.vault_pitch_spin,
            1.0,
            12.0,
            0.5,
            1,
            initial_rise=4.0,
            label=vpitch_lbl,
            imperial_label="Vault Pitch (/12):",
            metric_label="Vault Pitch (°):",
        )
        self.ceiling_params_box.append(self.vault_pitch_row)

        self.vault_dir_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self.vault_dir_row.append(Gtk.Label(label="Vault Slope:"))
        self.vault_dir_combo = Gtk.ComboBoxText()
        for vkey, vlabel in VAULT_DIRECTIONS:
            self.vault_dir_combo.append(vkey, vlabel)
        self.vault_dir_combo.set_active_id("auto")
        self.vault_dir_row.append(self.vault_dir_combo)
        self.ceiling_params_box.append(self.vault_dir_row)

        self.vault_peak_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        vpeak_lbl = Gtk.Label(label="Flat Peak Width (in):")
        self.vault_peak_row.append(vpeak_lbl)
        self.vault_peak_spin = Gtk.SpinButton.new_with_range(0.0, 120.0, 6.0)
        self.vault_peak_spin.set_digits(1)
        self.vault_peak_spin.set_value(0.0)
        self.vault_peak_row.append(self.vault_peak_spin)
        self._vault_peak_adapter = LengthSpinAdapter(
            self.vault_peak_spin,
            0.0,
            120.0,
            6.0,
            1,
            initial_in=0.0,
            label=vpeak_lbl,
            label_template="Flat Peak Width ({unit}):",
        )
        self.ceiling_params_box.append(self.vault_peak_row)

        self.ceiling_summary_label = Gtk.Label(label="")
        self.ceiling_summary_label.set_xalign(0.0)
        self.ceiling_summary_label.add_css_class("dim-label")
        self.ceiling_params_box.append(self.ceiling_summary_label)
        self.ceiling_params_box.set_visible(False)
        basic_box.append(self.ceiling_params_box)

        # Ceiling Pattern & Finish (3D)
        self.ceiling_finish_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)

        ceil_pat_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        ceil_pat_row.append(Gtk.Label(label="Ceiling Pattern:"))
        self.ceiling_pattern_combo = Gtk.ComboBoxText()
        for cpid, cplabel in CEILING_PATTERNS:
            self.ceiling_pattern_combo.append(cpid, cplabel)
        self.ceiling_pattern_combo.set_active_id("none")
        ceil_pat_row.append(self.ceiling_pattern_combo)
        self.ceiling_finish_box.append(ceil_pat_row)

        ceil_rot_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        ceil_rot_row.append(Gtk.Label(label="Ceiling Angle (°):"))
        self.ceiling_pattern_rotation_spin = Gtk.SpinButton.new_with_range(0.0, 360.0, 15.0)
        self.ceiling_pattern_rotation_spin.set_digits(0)
        self.ceiling_pattern_rotation_spin.set_value(0.0)
        self.ceiling_pattern_rotation_spin.set_sensitive(False)
        ceil_rot_row.append(self.ceiling_pattern_rotation_spin)
        self.ceiling_finish_box.append(ceil_rot_row)

        ceil_scale_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        ceil_scale_row.append(Gtk.Label(label="Ceiling Scale:"))
        self.ceiling_pattern_scale_spin = Gtk.SpinButton.new_with_range(0.25, 4.0, 0.1)
        self.ceiling_pattern_scale_spin.set_digits(2)
        self.ceiling_pattern_scale_spin.set_value(1.0)
        self.ceiling_pattern_scale_spin.set_sensitive(False)
        ceil_scale_row.append(self.ceiling_pattern_scale_spin)
        self.ceiling_finish_box.append(ceil_scale_row)

        ceil_col_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        ceil_col_row.append(Gtk.Label(label="Ceiling Color:"))
        self.ceiling_color_btn = Gtk.ColorButton()
        self.ceiling_color_btn.set_use_alpha(False)
        self.ceiling_color_btn.set_tooltip_text("Override 3D ceiling tint color")
        ceil_col_row.append(self.ceiling_color_btn)
        self.ceiling_color_reset_btn = Gtk.Button(label="Default")
        self.ceiling_color_reset_btn.set_tooltip_text("Reset ceiling color to pattern default")
        ceil_col_row.append(self.ceiling_color_reset_btn)
        self.ceiling_finish_box.append(ceil_col_row)

        basic_box.append(self.ceiling_finish_box)

        self.gen_shed_roof_btn = Gtk.Button(label="Generate Shed Roof")
        self.gen_shed_roof_btn.connect("clicked", self.on_generate_shed_roof_clicked)
        basic_box.append(self.gen_shed_roof_btn)

        self.shed_bare_studs_btn = Gtk.Button(label="Set Interior Walls to Bare Studs")
        self.shed_bare_studs_btn.set_tooltip_text(
            "Leave bordering interior walls uncovered as bare studs with no wall insulation "
            "(typical for sheds)"
        )
        self.shed_bare_studs_btn.connect("clicked", self.on_set_shed_bare_studs_clicked)
        self.shed_bare_studs_btn.set_visible(False)
        basic_box.append(self.shed_bare_studs_btn)

        # Floor Pattern
        pattern_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        pattern_row.append(Gtk.Label(label="Pattern:"))
        self.pattern_combo = Gtk.ComboBoxText()
        repopulate_id_combo(self.pattern_combo, floor_pattern_choices(), default_id="none")
        pattern_row.append(self.pattern_combo)
        basic_box.append(pattern_row)

        # Pattern Angle (degrees)
        rot_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        rot_row.append(Gtk.Label(label="Pattern Angle (°):"))
        self.pattern_rotation_spin = Gtk.SpinButton.new_with_range(0.0, 360.0, 15.0)
        self.pattern_rotation_spin.set_digits(0)
        self.pattern_rotation_spin.set_value(0.0)
        self.pattern_rotation_spin.set_sensitive(False)
        rot_row.append(self.pattern_rotation_spin)
        basic_box.append(rot_row)

        # Pattern Scale
        scale_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        scale_row.append(Gtk.Label(label="Pattern Scale:"))
        self.pattern_scale_spin = Gtk.SpinButton.new_with_range(0.25, 4.0, 0.1)
        self.pattern_scale_spin.set_digits(2)
        self.pattern_scale_spin.set_value(1.0)
        self.pattern_scale_spin.set_sensitive(False)
        scale_row.append(self.pattern_scale_spin)
        basic_box.append(scale_row)

        # Frame - Trim & Moldings (room-wide batch apply)
        room_trim_frame = Gtk.Frame(label="Trim & Moldings")
        room_trim_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        room_trim_box.set_margin_top(6)
        room_trim_box.set_margin_bottom(6)
        room_trim_box.set_margin_start(6)
        room_trim_box.set_margin_end(6)
        room_trim_frame.set_child(room_trim_box)
        self.append(room_trim_frame)

        room_bb_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self.room_baseboard_check = Gtk.CheckButton(label="Interior Baseboard")
        self.room_baseboard_check.set_active(True)
        room_bb_row.append(self.room_baseboard_check)
        self.room_baseboard_profile_combo = Gtk.ComboBoxText()
        repopulate_id_combo(
            self.room_baseboard_profile_combo,
            baseboard_profile_choices(),
            default_id="colonial",
        )
        self.room_baseboard_profile_combo.set_hexpand(True)
        room_bb_row.append(self.room_baseboard_profile_combo)
        room_trim_box.append(room_bb_row)

        room_crown_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        room_crown_row.append(Gtk.Label(label="Crown:"))
        self.room_crown_combo = Gtk.ComboBoxText()
        repopulate_id_combo(self.room_crown_combo, crown_profile_choices(), default_id="none")
        self.room_crown_combo.set_hexpand(True)
        room_crown_row.append(self.room_crown_combo)
        room_trim_box.append(room_crown_row)

        room_rail_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        room_rail_row.append(Gtk.Label(label="Chair Rail:"))
        self.room_chair_rail_combo = Gtk.ComboBoxText()
        repopulate_id_combo(
            self.room_chair_rail_combo, chair_rail_profile_choices(), default_id="none"
        )
        self.room_chair_rail_combo.set_hexpand(True)
        room_rail_row.append(self.room_chair_rail_combo)
        room_trim_box.append(room_rail_row)

        self.apply_room_moldings_btn = Gtk.Button(label="Apply to Room Walls")
        self.apply_room_moldings_btn.set_tooltip_text(
            "Apply selected baseboard, crown, and chair rail to unlocked interior walls of room"
        )
        room_trim_box.append(self.apply_room_moldings_btn)

        # Frame - Foundation Properties (None / Concrete Slab / Skids)
        slab_frame = Gtk.Frame(label="Foundation")
        slab_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        slab_box.set_margin_top(6)
        slab_box.set_margin_bottom(6)
        slab_box.set_margin_start(6)
        slab_box.set_margin_end(6)
        slab_frame.set_child(slab_box)
        self.append(slab_frame)

        ft_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        ft_row.append(Gtk.Label(label="Type:"))
        self.foundation_type_combo = Gtk.ComboBoxText()
        for ft_id, ft_label in FOUNDATION_TYPES:
            self.foundation_type_combo.append(ft_id, ft_label)
        self.foundation_type_combo.set_active_id("none")
        self.foundation_type_combo.set_hexpand(True)
        ft_row.append(self.foundation_type_combo)
        slab_box.append(ft_row)

        # Concrete Slab options
        self.slab_options_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)

        # Thickness
        self.available_slab_thicknesses = [4.0, 6.0, 8.0]
        thickness_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        thickness_row.append(Gtk.Label(label="Thickness:"))
        self.thickness_combo = Gtk.ComboBoxText()
        repopulate_length_preset_combo(
            self.thickness_combo,
            self.available_slab_thicknesses,
            include_custom=False,
            default_index=0,
        )
        thickness_row.append(self.thickness_combo)
        self.slab_options_box.append(thickness_row)

        # Reinforcement
        reinforce_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        reinforce_row.append(Gtk.Label(label="Reinforcement:"))
        self.reinforce_combo = Gtk.ComboBoxText()
        for r in ["wire_mesh", "rebar_grid", "fiber"]:
            self.reinforce_combo.append_text(r)
        self.reinforce_combo.set_active(0)
        reinforce_row.append(self.reinforce_combo)
        self.slab_options_box.append(reinforce_row)

        # Edge Type
        edge_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        edge_row.append(Gtk.Label(label="Edge Type:"))
        self.edge_combo = Gtk.ComboBoxText()
        for e in ["thickened", "monolithic", "floating"]:
            self.edge_combo.append_text(e)
        self.edge_combo.set_active(0)
        edge_row.append(self.edge_combo)
        self.slab_options_box.append(edge_row)
        self.slab_options_box.set_visible(False)
        slab_box.append(self.slab_options_box)

        # Skid (Runner) options
        self.skids_options_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)

        skid_size_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        skid_size_row.append(Gtk.Label(label="Skid Size:"))
        self.skid_size_combo = Gtk.ComboBoxText()
        for size_id, _dims in SKID_SIZES:
            self.skid_size_combo.append(size_id, f"{size_id} PT")
        self.skid_size_combo.set_active_id("4x6")
        self.skid_size_combo.set_hexpand(True)
        skid_size_row.append(self.skid_size_combo)
        self.skids_options_box.append(skid_size_row)

        skid_spacing_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        skid_spacing_lbl = Gtk.Label(label="Spacing (in):")
        skid_spacing_row.append(skid_spacing_lbl)
        self.skid_spacing_spin = Gtk.SpinButton.new_with_range(24.0, 96.0, 6.0)
        self.skid_spacing_spin.set_digits(1)
        self.skid_spacing_spin.set_value(48.0)
        skid_spacing_row.append(self.skid_spacing_spin)
        self._skid_spacing_adapter = LengthSpinAdapter(
            self.skid_spacing_spin,
            24.0,
            96.0,
            6.0,
            1,
            initial_in=48.0,
            label=skid_spacing_lbl,
            label_template="Spacing ({unit}):",
        )
        self.skids_options_box.append(skid_spacing_row)

        skid_dir_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        skid_dir_row.append(Gtk.Label(label="Direction:"))
        self.skid_direction_combo = Gtk.ComboBoxText()
        for dir_id, dir_label in SKID_DIRECTIONS:
            self.skid_direction_combo.append(dir_id, dir_label)
        self.skid_direction_combo.set_active_id("auto")
        self.skid_direction_combo.set_hexpand(True)
        skid_dir_row.append(self.skid_direction_combo)
        self.skids_options_box.append(skid_dir_row)

        self.skids_options_box.set_visible(False)
        slab_box.append(self.skids_options_box)

        # Wire signals
        self.name_entry.connect("changed", self.on_name_changed)
        self.room_number_entry.connect("changed", self.on_room_number_changed)
        self.show_tag_check.connect("toggled", self.on_show_tag_toggled)
        self.show_area_check.connect("toggled", self.on_show_area_toggled)
        self.show_perimeter_check.connect("toggled", self.on_show_perimeter_toggled)
        self.type_combo.connect("changed", self.on_type_changed)
        self.floor_combo.connect("changed", self.on_floor_changed)
        self.ceiling_type_combo.connect("changed", self.on_ceiling_type_changed)
        self.ceiling_drop_spin.connect("value-changed", self.on_ceiling_params_changed)
        self.tray_border_spin.connect("value-changed", self.on_ceiling_params_changed)
        self.vault_pitch_spin.connect("value-changed", self.on_ceiling_params_changed)
        self.vault_dir_combo.connect("changed", self.on_ceiling_params_changed)
        self.vault_peak_spin.connect("value-changed", self.on_ceiling_params_changed)
        self.ceiling_pattern_combo.connect("changed", self.on_ceiling_pattern_changed)
        self.ceiling_pattern_rotation_spin.connect(
            "value-changed", self.on_ceiling_pattern_rotation_changed
        )
        self.ceiling_pattern_scale_spin.connect(
            "value-changed", self.on_ceiling_pattern_scale_changed
        )
        self.ceiling_color_btn.connect("color-set", self.on_ceiling_color_set)
        self.ceiling_color_reset_btn.connect("clicked", self.on_ceiling_color_reset)
        self.pattern_combo.connect("changed", self.on_pattern_changed)
        self.pattern_rotation_spin.connect("value-changed", self.on_pattern_rotation_changed)
        self.pattern_scale_spin.connect("value-changed", self.on_pattern_scale_changed)
        self.foundation_type_combo.connect("changed", self.on_foundation_type_changed)
        self.thickness_combo.connect("changed", self.on_thickness_changed)
        self.reinforce_combo.connect("changed", self.on_reinforce_changed)
        self.edge_combo.connect("changed", self.on_edge_changed)
        self.skid_size_combo.connect("changed", self.on_skid_size_changed)
        self.skid_spacing_spin.connect("value-changed", self.on_skid_spacing_changed)
        self.skid_direction_combo.connect("changed", self.on_skid_direction_changed)
        self.apply_room_moldings_btn.connect("clicked", self.on_apply_room_moldings_clicked)

    def _find_combo_index(self, combo, value):
        model = combo.get_model()
        for i, row in enumerate(model):
            if row[0] == value:
                return i
        return 0

    def on_name_changed(self, entry):
        if self._block_updates or not self.current_rooms:
            return
        name = entry.get_text()
        for room in self.current_rooms:
            room.name = name
        self.emit_property_changed()

    def on_room_number_changed(self, entry):
        if self._block_updates or not self.current_rooms:
            return
        room_num = entry.get_text()
        for room in self.current_rooms:
            room.room_number = room_num
        self.emit_property_changed()

    def on_show_tag_toggled(self, button):
        active = bool(button.get_active())
        self.show_area_check.set_sensitive(active)
        self.show_perimeter_check.set_sensitive(active)
        if self._block_updates or not self.current_rooms:
            return
        for room in self.current_rooms:
            room.show_tag = active
        self.emit_property_changed()

    def on_show_area_toggled(self, button):
        if self._block_updates or not self.current_rooms:
            return
        active = bool(button.get_active())
        for room in self.current_rooms:
            room.show_area = active
        self.emit_property_changed()

    def on_show_perimeter_toggled(self, button):
        if self._block_updates or not self.current_rooms:
            return
        active = bool(button.get_active())
        for room in self.current_rooms:
            room.show_perimeter = active
        self.emit_property_changed()

    def on_type_changed(self, combo):
        if self._block_updates or not self.current_rooms:
            return
        room_type = combo.get_active_text()
        newly_shed_rooms = []
        for room in self.current_rooms:
            prev_type = str(getattr(room, "room_type", "") or "").strip().lower()
            room.room_type = room_type
            if (room_type or "").strip().lower() == "shed" and prev_type != "shed":
                newly_shed_rooms.append(room)
        self.shed_bare_studs_btn.set_visible(
            (room_type or "").strip().lower() == "shed"
        )
        if newly_shed_rooms:
            self._apply_bare_studs_to_rooms(newly_shed_rooms, only_default_drywall=True)
        self.emit_property_changed()

    def _apply_bare_studs_to_rooms(
        self, rooms, *, only_default_drywall: bool = False
    ) -> bool:
        """Set interior faces of unlocked same-level bordering walls to ``Bare Studs``."""
        canvas = getattr(self, "canvas", None)
        if not rooms or canvas is None:
            return False
        wall_sets = getattr(canvas, "wall_sets", None) or []
        is_layer_locked = getattr(canvas, "is_object_on_locked_layer", None)
        changed = False
        for room in rooms:
            room_level = self._level_id_for_obj(room)
            if room_level is not None:
                filtered_sets = [
                    [w for w in ws if self._level_id_for_obj(w) in (None, room_level)]
                    for ws in wall_sets
                ]
            else:
                filtered_sets = list(wall_sets)
            for wall, side in find_walls_bordering_room(room, filtered_sets):
                if bool(getattr(wall, "locked", False)):
                    continue
                if callable(is_layer_locked) and bool(is_layer_locked(wall)):
                    continue
                finish_attr = f"{side}_finish"
                cur_fin = str(getattr(wall, finish_attr, "Drywall") or "Drywall").strip().lower()
                if only_default_drywall and cur_fin not in ("drywall", "painted drywall"):
                    continue
                setattr(wall, finish_attr, "Bare Studs")
                setattr(wall, f"{side}_baseboard", False)
                wall.insulation_type = "None"
                changed = True
        return changed

    def on_set_shed_bare_studs_clicked(self, _btn: Gtk.Button) -> None:
        if not self.current_rooms:
            return
        if self._apply_bare_studs_to_rooms(self.current_rooms, only_default_drywall=False):
            self.emit_property_changed()

    def on_floor_changed(self, combo):
        if self._block_updates or not self.current_rooms:
            return
        floor_type = combo.get_active_text()
        for room in self.current_rooms:
            room.floor_type = floor_type
        self.emit_property_changed()

    def _update_ceiling_controls_visibility(self, ctype: str, first_room=None) -> None:
        norm = normalize_ceiling_type(ctype)
        is_drop = norm in ("dropped", "tray")
        is_tray = norm == "tray"
        is_vault = norm == "vaulted"
        self.ceiling_params_box.set_visible(is_drop or is_vault)
        if hasattr(self, "ceiling_finish_box"):
            self.ceiling_finish_box.set_visible(norm != "none")
        self.ceiling_drop_row.set_visible(is_drop)
        self.tray_border_row.set_visible(is_tray)
        self.vault_pitch_row.set_visible(is_vault)
        self.vault_dir_row.set_visible(is_vault)
        self.vault_peak_row.set_visible(is_vault)

        room = first_room or (self.current_rooms[0] if self.current_rooms else None)
        if room is None:
            self.ceiling_summary_label.set_text("")
            return
        h = float(getattr(room, "height", 96.0) or 96.0)
        if norm == "dropped":
            eff_h = effective_dropped_height(h, self._ceiling_drop_adapter.read_inches())
            eff_txt = format_length_compact(eff_h, imperial_decimals=1)
            self.ceiling_summary_label.set_text(f"Dropped ceiling height: {eff_txt}")
        elif norm == "tray":
            eff_h = effective_dropped_height(h, self._ceiling_drop_adapter.read_inches())
            h_txt = format_length_compact(h, imperial_decimals=1)
            eff_txt = format_length_compact(eff_h, imperial_decimals=1)
            self.ceiling_summary_label.set_text(
                f"Tray center: {h_txt} | Soffit border: {eff_txt}"
            )
        elif norm == "vaulted":
            pts = getattr(room, "points", ()) or ()
            vdir = normalize_vault_direction(self.vault_dir_combo.get_active_id() or "auto")
            _, _, s_min, s_max = resolve_vault_frame(pts, vdir)
            span = max(0.0, s_max - s_min)
            pitch = self._vault_pitch_adapter.read_rise()
            flat_w = self._vault_peak_adapter.read_inches()
            if vdir == "single_slope":
                rise = (pitch / 12.0) * span
            else:
                half_span = 0.5 * span
                half_flat = min(0.5 * flat_w, max(0.0, half_span - 2.0))
                rise = (pitch / 12.0) * max(0.0, half_span - half_flat)
            peak_txt = format_length_compact(h + rise, imperial_decimals=1)
            self.ceiling_summary_label.set_text(f"Vault peak: ~{peak_txt}")
        else:
            self.ceiling_summary_label.set_text("")

    def on_ceiling_type_changed(self, combo) -> None:
        ceiling_type = normalize_ceiling_type(combo.get_active_id() or "flat")
        if self._block_updates or not self.current_rooms:
            self._update_ceiling_controls_visibility(ceiling_type)
            return
        for room in self.current_rooms:
            room.ceiling_type = ceiling_type
        self._update_ceiling_controls_visibility(ceiling_type)
        self.emit_property_changed()

    def on_ceiling_params_changed(self, *_args) -> None:
        if self._block_updates or not self.current_rooms:
            return
        drop = self._ceiling_drop_adapter.read_inches()
        border = self._tray_border_adapter.read_inches()
        vpitch = self._vault_pitch_adapter.read_rise()
        vdir = normalize_vault_direction(self.vault_dir_combo.get_active_id() or "auto")
        vpeak = self._vault_peak_adapter.read_inches()
        for room in self.current_rooms:
            room.ceiling_drop = drop
            room.tray_border_width = border
            room.vault_pitch = vpitch
            room.vault_direction = vdir
            room.vault_flat_peak = vpeak
        ctype = self.ceiling_type_combo.get_active_id() or "flat"
        self._update_ceiling_controls_visibility(ctype)
        self.emit_property_changed()

    def on_ceiling_pattern_changed(self, combo: Gtk.ComboBoxText) -> None:
        cpat = normalize_ceiling_pattern(combo.get_active_id() or "none")
        has_pat = cpat != "none"
        self.ceiling_pattern_rotation_spin.set_sensitive(has_pat)
        self.ceiling_pattern_scale_spin.set_sensitive(has_pat)
        if self._block_updates or not self.current_rooms:
            return
        for room in self.current_rooms:
            room.ceiling_pattern = cpat
        self.emit_property_changed()

    def on_ceiling_pattern_rotation_changed(self, spin: Gtk.SpinButton) -> None:
        if self._block_updates or not self.current_rooms:
            return
        val = float(spin.get_value()) % 360.0
        for room in self.current_rooms:
            room.ceiling_pattern_rotation = val
        self.emit_property_changed()

    def on_ceiling_pattern_scale_changed(self, spin: Gtk.SpinButton) -> None:
        if self._block_updates or not self.current_rooms:
            return
        val = max(0.25, min(4.0, float(spin.get_value())))
        for room in self.current_rooms:
            room.ceiling_pattern_scale = val
        self.emit_property_changed()

    def on_ceiling_color_set(self, btn: Gtk.ColorButton) -> None:
        if self._block_updates or not self.current_rooms:
            return
        rgba = btn.get_rgba()
        rgb = (
            max(0.0, min(1.0, float(rgba.red))),
            max(0.0, min(1.0, float(rgba.green))),
            max(0.0, min(1.0, float(rgba.blue))),
        )
        for room in self.current_rooms:
            room.ceiling_color = rgb
        self.emit_property_changed()

    def on_ceiling_color_reset(self, _btn: Gtk.Button) -> None:
        if self._block_updates or not self.current_rooms:
            return
        for room in self.current_rooms:
            room.ceiling_color = None
        was_blocked = self._block_updates
        self._block_updates = True
        try:
            rgba = Gdk.RGBA()
            rgba.parse("#F0EDE8")
            self.ceiling_color_btn.set_rgba(rgba)
        finally:
            self._block_updates = was_blocked
        self.emit_property_changed()

    def on_generate_shed_roof_clicked(self, _btn: Gtk.Button) -> None:
        if not self.current_rooms or not hasattr(self, "canvas") or not self.canvas:
            return
        if hasattr(self.canvas, "generate_shed_roof_from_room"):
            self.canvas.generate_shed_roof_from_room(self.current_rooms[0])

    def on_pattern_changed(self, combo):
        pattern = combo.get_active_id() or "none"
        has_pattern = (pattern != "none")
        self.pattern_rotation_spin.set_sensitive(has_pattern)
        self.pattern_scale_spin.set_sensitive(has_pattern)
        if self._block_updates or not self.current_rooms:
            return
        for room in self.current_rooms:
            room.floor_pattern = pattern
        self.emit_property_changed()

    def on_pattern_rotation_changed(self, spin):
        if self._block_updates or not self.current_rooms:
            return
        val = float(spin.get_value()) % 360.0
        for room in self.current_rooms:
            room.pattern_rotation = val
        self.emit_property_changed()

    def on_pattern_scale_changed(self, spin):
        if self._block_updates or not self.current_rooms:
            return
        val = max(0.25, min(4.0, float(spin.get_value())))
        for room in self.current_rooms:
            room.pattern_scale = val
        self.emit_property_changed()

    def _update_foundation_visibility(self, ftype: str) -> None:
        self.slab_options_box.set_visible(ftype == "slab")
        self.skids_options_box.set_visible(ftype == "skids")

    def on_foundation_type_changed(self, combo: Gtk.ComboBoxText) -> None:
        ftype = normalize_foundation_type(combo.get_active_id() or "none")
        self._update_foundation_visibility(ftype)
        if self._block_updates or not self.current_rooms:
            return
        for room in self.current_rooms:
            room.foundation_type = ftype
        self.emit_property_changed()

    def on_skid_size_changed(self, combo: Gtk.ComboBoxText) -> None:
        if self._block_updates or not self.current_rooms:
            return
        size = normalize_skid_size(combo.get_active_id() or "4x6")
        for room in self.current_rooms:
            room.skid_size = size
        self.emit_property_changed()

    def on_skid_spacing_changed(self, spin: Gtk.SpinButton) -> None:
        if self._block_updates or not self.current_rooms:
            return
        val = max(12.0, float(self._skid_spacing_adapter.read_inches()))
        for room in self.current_rooms:
            room.skid_spacing = val
        self.emit_property_changed()

    def on_skid_direction_changed(self, combo: Gtk.ComboBoxText) -> None:
        if self._block_updates or not self.current_rooms:
            return
        direction = normalize_skid_direction(combo.get_active_id() or "auto")
        for room in self.current_rooms:
            room.skid_direction = direction
        self.emit_property_changed()

    def on_slab_toggled(self, button):
        if self._block_updates or not self.current_rooms:
            return
        is_slab = button.get_active()
        for room in self.current_rooms:
            room.is_slab = is_slab
        self.emit_property_changed()

    def on_thickness_changed(self, combo):
        if self._block_updates or not self.current_rooms:
            return
        idx = combo.get_active()
        if not (0 <= idx < len(self.available_slab_thicknesses)):
            return
        thickness = float(self.available_slab_thicknesses[idx])
        for room in self.current_rooms:
            room.slab_thickness = thickness
        self.emit_property_changed()

    def on_reinforce_changed(self, combo):
        if self._block_updates or not self.current_rooms:
            return
        reinforcement = combo.get_active_text()
        for room in self.current_rooms:
            room.slab_reinforcement = reinforcement
        self.emit_property_changed()

    def on_edge_changed(self, combo):
        if self._block_updates or not self.current_rooms:
            return
        edge_type = combo.get_active_text()
        for room in self.current_rooms:
            room.slab_edge_type = edge_type
        self.emit_property_changed()

    def _level_id_for_obj(self, obj: object) -> str | None:
        canvas = getattr(self, "canvas", None)
        layers = getattr(canvas, "layers", None)
        if not isinstance(layers, list):
            return None
        layer_id = str(getattr(obj, "layer_id", "") or "")
        for layer in layers:
            if getattr(layer, "id", None) == layer_id:
                return str(getattr(layer, "level_id", "level_0") or "level_0")
        return None

    def on_apply_room_moldings_clicked(self, _btn: Gtk.Button) -> None:
        """Apply room trim selections to interior faces of unlocked same-level bordering walls."""
        canvas = getattr(self, "canvas", None)
        if not self.current_rooms or canvas is None:
            return
        wall_sets = getattr(canvas, "wall_sets", None) or []
        bb_enabled = bool(self.room_baseboard_check.get_active())
        bb_profile = normalize_baseboard_profile(
            self.room_baseboard_profile_combo.get_active_id() or "colonial"
        )
        crown = normalize_crown_profile(self.room_crown_combo.get_active_id() or "none")
        chair_rail = normalize_chair_rail_profile(
            self.room_chair_rail_combo.get_active_id() or "none"
        )
        is_layer_locked = getattr(canvas, "is_object_on_locked_layer", None)
        changed = False
        for room in self.current_rooms:
            room_level = self._level_id_for_obj(room)
            if room_level is not None:
                filtered_sets = [
                    [w for w in ws if self._level_id_for_obj(w) in (None, room_level)]
                    for ws in wall_sets
                ]
            else:
                filtered_sets = list(wall_sets)
            for wall, side in find_walls_bordering_room(room, filtered_sets):
                if bool(getattr(wall, "locked", False)):
                    continue
                if callable(is_layer_locked) and bool(is_layer_locked(wall)):
                    continue
                wall.baseboard_profile = bb_profile
                setattr(wall, f"{side}_baseboard", bb_enabled)
                setattr(wall, f"{side}_crown", crown)
                setattr(wall, f"{side}_chair_rail", chair_rail)
                changed = True
        if changed:
            self.emit_property_changed()

    def emit_property_changed(self):
        self.emit('property-changed')
        if hasattr(self, 'canvas') and self.canvas:
            self.canvas.save_state()
            if hasattr(self.canvas, 'emit'):
                self.canvas.emit('content-changed')
            self.canvas.queue_draw()

    def set_room(self, room_objs):
        """Set room properties. Accepts either a single room or a list of rooms."""
        self._block_updates = True

        if not isinstance(room_objs, list):
            room_objs = [room_objs]

        self.current_rooms = room_objs

        if not room_objs:
            self._block_updates = False
            return

        first_room = room_objs[0]

        # Basic properties
        self.name_entry.set_text(first_room.name or "")
        self.room_number_entry.set_text(getattr(first_room, "room_number", "") or "")
        show_tag = bool(getattr(first_room, "show_tag", True))
        self.show_tag_check.set_active(show_tag)
        self.show_area_check.set_active(bool(getattr(first_room, "show_area", True)))
        self.show_perimeter_check.set_active(
            bool(getattr(first_room, "show_perimeter", False))
        )
        self.show_area_check.set_sensitive(show_tag)
        self.show_perimeter_check.set_sensitive(show_tag)

        if hasattr(self, "canvas") and self.canvas:
            sync_stair_holes(self.canvas)
        self.refresh_unit_labels()
        self.type_combo.set_active(self._find_combo_index(self.type_combo, first_room.room_type or "undefined"))
        self.shed_bare_studs_btn.set_visible(
            str(getattr(first_room, "room_type", "") or "").strip().lower() == "shed"
        )
        self.floor_combo.set_active(self._find_combo_index(self.floor_combo, first_room.floor_type or "default"))
        ctype = normalize_ceiling_type(getattr(first_room, "ceiling_type", "flat"))
        if not self.ceiling_type_combo.set_active_id(ctype):
            self.ceiling_type_combo.set_active_id("flat")
        self._ceiling_drop_adapter.set_inches(float(getattr(first_room, "ceiling_drop", 12.0) or 12.0))
        self._tray_border_adapter.set_inches(
            float(getattr(first_room, "tray_border_width", 24.0) or 24.0)
        )
        self._vault_pitch_adapter.set_rise(float(getattr(first_room, "vault_pitch", 4.0) or 4.0))
        vdir = normalize_vault_direction(getattr(first_room, "vault_direction", "auto"))
        if not self.vault_dir_combo.set_active_id(vdir):
            self.vault_dir_combo.set_active_id("auto")
        self._vault_peak_adapter.set_inches(float(getattr(first_room, "vault_flat_peak", 0.0) or 0.0))
        self._update_ceiling_controls_visibility(ctype, first_room=first_room)
        cpat = normalize_ceiling_pattern(getattr(first_room, "ceiling_pattern", "none"))
        if not self.ceiling_pattern_combo.set_active_id(cpat):
            self.ceiling_pattern_combo.set_active_id("none")
            cpat = "none"
        self.ceiling_pattern_rotation_spin.set_value(
            float(getattr(first_room, "ceiling_pattern_rotation", 0.0) or 0.0)
        )
        self.ceiling_pattern_scale_spin.set_value(
            float(getattr(first_room, "ceiling_pattern_scale", 1.0) or 1.0)
        )
        self.ceiling_pattern_rotation_spin.set_sensitive(cpat != "none")
        self.ceiling_pattern_scale_spin.set_sensitive(cpat != "none")
        raw_ceil_col = getattr(first_room, "ceiling_color", None)
        rgba = Gdk.RGBA()
        if isinstance(raw_ceil_col, (tuple, list)) and len(raw_ceil_col) >= 3:
            rgba.red = max(0.0, min(1.0, float(raw_ceil_col[0])))
            rgba.green = max(0.0, min(1.0, float(raw_ceil_col[1])))
            rgba.blue = max(0.0, min(1.0, float(raw_ceil_col[2])))
            rgba.alpha = 1.0
        else:
            rgba.parse("#F0EDE8")
        self.ceiling_color_btn.set_rgba(rgba)
        pat = getattr(first_room, "floor_pattern", "none") or "none"
        if not self.pattern_combo.set_active_id(pat):
            self.pattern_combo.set_active_id("none")
            pat = "none"
        self.pattern_rotation_spin.set_value(float(getattr(first_room, "pattern_rotation", 0.0)))
        self.pattern_scale_spin.set_value(float(getattr(first_room, "pattern_scale", 1.0)))
        self.pattern_rotation_spin.set_sensitive(pat != "none")
        self.pattern_scale_spin.set_sensitive(pat != "none")

        # Foundation properties (None / Slab / Skids)
        ftype = normalize_foundation_type(
            getattr(first_room, "foundation_type", None),
            is_slab=bool(getattr(first_room, "is_slab", False)),
        )
        self.foundation_type_combo.set_active_id(ftype)
        self._update_foundation_visibility(ftype)

        slab_thick = float(getattr(first_room, "slab_thickness", 4.0) or 4.0)
        slab_idx = 0
        for i, val in enumerate(self.available_slab_thicknesses):
            if abs(val - slab_thick) < 1e-4:
                slab_idx = i
                break
        self.thickness_combo.set_active(slab_idx)

        self.reinforce_combo.set_active(self._find_combo_index(
            self.reinforce_combo, getattr(first_room, 'slab_reinforcement', 'wire_mesh')))

        self.edge_combo.set_active(self._find_combo_index(
            self.edge_combo, getattr(first_room, 'slab_edge_type', 'thickened')))

        self.skid_size_combo.set_active_id(
            normalize_skid_size(getattr(first_room, "skid_size", "4x6"))
        )
        self._skid_spacing_adapter.set_inches(
            float(getattr(first_room, "skid_spacing", 48.0) or 48.0)
        )
        self.skid_direction_combo.set_active_id(
            normalize_skid_direction(getattr(first_room, "skid_direction", "auto"))
        )

        self._block_updates = False

    def refresh_unit_labels(self) -> None:
        """Refresh unit-dependent room checkboxes, ceiling inputs, and metrics."""
        was_blocked = self._block_updates
        self._block_updates = True
        try:
            self._ceiling_drop_adapter.refresh_units()
            self._tray_border_adapter.refresh_units()
            self._vault_pitch_adapter.refresh_units()
            self._vault_peak_adapter.refresh_units()
            self._skid_spacing_adapter.refresh_units()
            repopulate_length_preset_combo(
                self.thickness_combo,
                self.available_slab_thicknesses,
                include_custom=False,
                default_index=0,
            )
            repopulate_id_combo(self.pattern_combo, floor_pattern_choices(), default_id="none")
            repopulate_id_combo(
                self.room_baseboard_profile_combo,
                baseboard_profile_choices(),
                default_id="colonial",
            )
            repopulate_id_combo(self.room_crown_combo, crown_profile_choices(), default_id="none")
            repopulate_id_combo(
                self.room_chair_rail_combo, chair_rail_profile_choices(), default_id="none"
            )
        finally:
            self._block_updates = was_blocked
        self.show_area_check.set_label(f"Show Net Area ({area_unit_label()})")
        self.show_perimeter_check.set_label(f"Show Perimeter ({linear_unit_label()})")
        rooms = getattr(self, "current_rooms", None) or []
        if rooms:
            net_total = sum(room_floor_area_sqft(rm) for rm in rooms)
            perim_total = sum(room_perimeter_feet(rm) for rm in rooms)
            self.metrics_label.set_text(
                f"Net Area: {format_area_sqft(net_total)} | "
                f"Perim: {format_linear_ft(perim_total)}"
            )
            ctype = normalize_ceiling_type(self.ceiling_type_combo.get_active_id() or "flat")
            self._update_ceiling_controls_visibility(ctype, first_room=rooms[0])


class FloorOpeningPropertiesWidget(Gtk.Box):
    """Widget for viewing and editing selected manual FloorOpening properties."""

    __gsignals__ = {
        'property-changed': (GObject.SignalFlags.RUN_FIRST, None, ()),
    }

    def __init__(self):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        self.current_openings = []
        self.canvas = None
        self._block_updates = False

        frame = Gtk.Frame(label="Floor Opening Properties")
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        box.set_margin_top(8)
        box.set_margin_bottom(8)
        box.set_margin_start(8)
        box.set_margin_end(8)
        frame.set_child(box)
        self.append(frame)

        # Opening Type
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        row.append(Gtk.Label(label="Type:"))
        self.type_combo = Gtk.ComboBoxText()
        self._type_keys = [key for key, _ in FLOOR_OPENING_TYPES]
        for key, display in FLOOR_OPENING_TYPES:
            self.type_combo.append(key, display)
        self.type_combo.set_hexpand(True)
        self.type_combo.connect("changed", self.on_type_changed)
        row.append(self.type_combo)
        box.append(row)

        # Custom Label
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        row.append(Gtk.Label(label="Label:"))
        self.label_entry = Gtk.Entry()
        self.label_entry.set_hexpand(True)
        self.label_entry.set_placeholder_text("OPEN TO BELOW")
        self.label_entry.connect("changed", self.on_label_changed)
        row.append(self.label_entry)
        box.append(row)

        # Architectural X-cross
        self.show_cross_check = Gtk.CheckButton(label="Show architectural X-cross")
        self.show_cross_check.set_active(True)
        self.show_cross_check.connect("toggled", self.on_show_cross_toggled)
        box.append(self.show_cross_check)

        # Show label
        self.show_label_check = Gtk.CheckButton(label="Show label")
        self.show_label_check.set_active(True)
        self.show_label_check.connect("toggled", self.on_show_label_toggled)
        box.append(self.show_label_check)

        # Ceiling-only cutout toggle
        self.ceiling_only_check = Gtk.CheckButton(
            label="Ceiling-only opening (keep floor & slab)"
        )
        self.ceiling_only_check.set_active(False)
        self.ceiling_only_check.connect("toggled", self.on_ceiling_only_toggled)
        box.append(self.ceiling_only_check)

        # Guardrail toggle & height
        self.railing_check = Gtk.CheckButton(label="Guardrail around opening")
        self.railing_check.set_active(False)
        self.railing_check.set_tooltip_text(
            "Draw 2D/3D guardrails around open edges (automatically leaves walls "
            "and stair landings unobstructed)"
        )
        self.railing_check.connect("toggled", self.on_railing_toggled)
        box.append(self.railing_check)

        rail_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        rail_h_lbl = Gtk.Label(label="Railing height (in):")
        rail_row.append(rail_h_lbl)
        self.rail_height_spin = Gtk.SpinButton.new_with_range(24.0, 60.0, 1.0)
        self.rail_height_spin.set_value(36.0)
        self.rail_height_spin.set_hexpand(True)
        self.rail_height_spin.connect("value-changed", self.on_rail_height_changed)
        rail_row.append(self.rail_height_spin)
        self._rail_height_adapter = LengthSpinAdapter(
            self.rail_height_spin,
            24.0,
            60.0,
            1.0,
            1,
            initial_in=36.0,
            label=rail_h_lbl,
            label_template="Railing height ({unit}):",
        )
        box.append(rail_row)

        # Read-only area readout
        self.area_label = Gtk.Label(label=f"Area: {format_area_sqft(0.0)}", xalign=0)
        self.area_label.add_css_class("dim-label")
        box.append(self.area_label)

    def _commit_changes(self, save_undo=True):
        if self.canvas:
            sync_stair_holes(self.canvas)
            if save_undo and hasattr(self.canvas, "save_state"):
                self.canvas.save_state()
            if hasattr(self.canvas, "emit"):
                self.canvas.emit("content-changed")
            self.canvas.queue_draw()
        self.emit("property-changed")

    def on_type_changed(self, combo):
        if self._block_updates or not self.current_openings:
            return
        otype = combo.get_active_id() or "opening"
        for op in self.current_openings:
            op.opening_type = otype
        self.label_entry.set_placeholder_text(
            FLOOR_OPENING_DEFAULT_LABELS.get(otype, "OPEN TO BELOW")
        )
        self._commit_changes()

    def on_label_changed(self, entry):
        if self._block_updates or not self.current_openings:
            return
        text = entry.get_text()
        for op in self.current_openings:
            op.label = text
        self._commit_changes(save_undo=False)

    def on_show_cross_toggled(self, check):
        if self._block_updates or not self.current_openings:
            return
        val = check.get_active()
        for op in self.current_openings:
            op.show_cross = val
        self._commit_changes()

    def on_show_label_toggled(self, check):
        if self._block_updates or not self.current_openings:
            return
        val = check.get_active()
        for op in self.current_openings:
            op.show_label = val
        self._commit_changes()

    def on_ceiling_only_toggled(self, check):
        if self._block_updates or not self.current_openings:
            return
        val = check.get_active()
        for op in self.current_openings:
            op.ceiling_only = val
        self.railing_check.set_sensitive(not val)
        self.rail_height_spin.set_sensitive((not val) and self.railing_check.get_active())
        self._commit_changes()

    def on_railing_toggled(self, check):
        if self._block_updates or not self.current_openings:
            return
        val = bool(check.get_active())
        for op in self.current_openings:
            op.has_railing = val
        self.rail_height_spin.set_sensitive(val and not self.ceiling_only_check.get_active())
        self._commit_changes()

    def on_rail_height_changed(self, _spin):
        if self._block_updates or not self.current_openings:
            return
        val = float(self._rail_height_adapter.read_inches())
        for op in self.current_openings:
            op.rail_height = val
        self._commit_changes()

    def refresh_unit_labels(self) -> None:
        """Refresh opening railing height adapter and area readout for active units."""
        was_blocked = self._block_updates
        self._block_updates = True
        try:
            self._rail_height_adapter.refresh_units()
        finally:
            self._block_updates = was_blocked
        openings = getattr(self, "current_openings", None) or []
        if openings:
            total_sqin = sum(polygon_area(getattr(op, "points", [])) for op in openings)
            self.area_label.set_label(f"Area: {format_area_sqft(total_sqin / 144.0)}")
        else:
            self.area_label.set_label(f"Area: {format_area_sqft(0.0)}")

    def set_opening(self, openings):
        """Populate UI widgets from one or more FloorOpening objects."""
        self._block_updates = True
        if not isinstance(openings, list):
            openings = [openings]
        self.current_openings = openings
        if not openings:
            self._block_updates = False
            return
        first = openings[0]
        otype = getattr(first, "opening_type", "opening") or "opening"
        if not self.type_combo.set_active_id(otype):
            self.type_combo.set_active_id("opening")
            otype = "opening"
        self.label_entry.set_placeholder_text(
            FLOOR_OPENING_DEFAULT_LABELS.get(otype, "OPEN TO BELOW")
        )
        self.label_entry.set_text(getattr(first, "label", "") or "")
        self.show_cross_check.set_active(bool(getattr(first, "show_cross", True)))
        self.show_label_check.set_active(bool(getattr(first, "show_label", True)))
        ceil_only = bool(getattr(first, "ceiling_only", False))
        has_rail = bool(getattr(first, "has_railing", False))
        rail_h = float(getattr(first, "rail_height", 36.0) or 36.0)
        self.ceiling_only_check.set_active(ceil_only)
        self.railing_check.set_active(has_rail)
        self._rail_height_adapter.set_inches(rail_h)
        self.railing_check.set_sensitive(not ceil_only)
        self.rail_height_spin.set_sensitive((not ceil_only) and has_rail)
        total_sqin = sum(polygon_area(getattr(op, "points", [])) for op in openings)
        self.area_label.set_label(f"Area: {format_area_sqft(total_sqin / 144.0)}")
        self._block_updates = False

