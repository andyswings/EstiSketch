import math
import os
import json
import gi
gi.require_version('Gtk', '4.0')
from gi.repository import Gtk, Gdk, GObject, GLib
from .layers_panel import LayersPanel
from .building_units_dialog import show_building_units_dialog  # noqa: E402
from .properties_beam import BeamPropertiesWidget  # noqa: E402
from .properties_railing import RailingPropertiesWidget  # noqa: E402
from .properties_column import ColumnPropertiesWidget
from .properties_constraints import ConstraintsPropertiesSection  # noqa: E402
from .properties_chrome import (  # noqa: E402
    ObjectIdentityBar,
    ObjectQuickActionsBar,
    ProjectOverviewCardsBox,
    ensure_properties_chrome_css,
)
from .properties_stair import StairPropertiesWidget
from .summary_panel import BasicSummaryPanel
from .unit_widgets import LengthSpinAdapter, PitchSpinAdapter  # noqa: E402
from ..measurement_utils import (  # noqa: E402
    area_unit_label,
    format_area_sqft,
    format_length_compact,
    format_linear_ft,
    format_metric,
    format_pitch,
    is_metric,
    linear_unit_label,
)
from ..models.building_units import assign_unit, unit_id_of  # noqa: E402
from ..ui.icons import create_ui_icon, ensure_icon_theme_registered
from ..ui.properties_panel import bind_roof_overhang, bind_plane_pitch
from ..Canvas.floor_patterns import FLOOR_PATTERNS
from ..components import (
    CEILING_TYPES,
    WALL_FINISH_OPTIONS,
    FLOOR_OPENING_TYPES,
    FLOOR_OPENING_DEFAULT_LABELS,
    VAULT_DIRECTIONS,
    is_layer_on_ground_floor,
)
from ..geometry.ceilings import (
    CEILING_PATTERNS,
    effective_dropped_height,
    normalize_ceiling_pattern,
    normalize_ceiling_type,
    normalize_vault_direction,
    resolve_vault_frame,
)
from ..geometry.moldings import (  # noqa: E402
    BASEBOARD_PROFILES,
    CASING_PROFILES,
    CHAIR_RAIL_PROFILES,
    CROWN_PROFILES,
    WALL_TILE_PATTERNS,
    WALL_TILE_ZONES,
    find_walls_bordering_room,
    normalize_baseboard_profile,
    normalize_casing_profile,
    normalize_chair_rail_profile,
    normalize_crown_profile,
    normalize_wall_tile_pattern,
    normalize_wall_tile_zone,
)
from ..fixtures_catalog import (
    COUNTERTOP_MATERIALS,
    FIXTURE_CATALOG,
    MOUNT_SURFACES,
    SHOWER_CURB_TYPES,
    SHOWER_DRAIN_TYPES,
    SHOWER_FLOOR_TILE_TYPES,
    SHOWER_GLASS_ENCLOSURES,
    SHOWER_PAN_TYPES,
    SHOWER_TILED_WALL_CHOICES,
    SHOWER_WALL_TILE_TYPES,
    SHOWER_WATERPROOFING_SYSTEMS,
    get_fixture_spec,
    normalize_shower_specs,
    resolve_fixture_surface,
)
from ..geometry.room_holes import polygon_area, room_floor_area_sqft, sync_stair_holes
from ..geometry.room_summary import room_perimeter_feet
from ..material_library import get_all_materials

# Stub widgets—you can flesh these out with real controls


def _notify_canvas_changed(canvas: object | None) -> None:
    """Sync associative dimensions, emit ``content-changed``, and queue a redraw."""
    if canvas is None:
        return
    from ..geometry.annotations import sync_associative_dimensions

    sync_associative_dimensions(canvas)
    emit_fn = getattr(canvas, "emit", None)
    if callable(emit_fn):
        emit_fn("content-changed")
    queue_fn = getattr(canvas, "queue_draw", None)
    if callable(queue_fn):
        queue_fn()



class RoofLinePropertiesWidget(Gtk.Box):
    """Widget for viewing and editing selected individual roof line properties."""
    def __init__(self):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        self.current_lines = []
        self.canvas = None
        self._block_updates = False

        frame = Gtk.Frame(label="Roof Line Properties")
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        box.set_margin_top(6)
        box.set_margin_bottom(6)
        box.set_margin_start(6)
        box.set_margin_end(6)
        frame.set_child(box)
        self.append(frame)

        # Line Type Combo
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        row.append(Gtk.Label(label="Type:"))
        self.type_combo = Gtk.ComboBoxText()
        self.line_types = ["ridge", "hip", "valley", "rake", "eave", "tie_in"]
        for t in self.line_types:
            self.type_combo.append_text(t.replace('_', ' ').capitalize())
        self.type_combo.set_active(0)
        self.type_combo.connect("changed", self.on_type_changed)
        row.append(self.type_combo)
        box.append(row)

        # Pitch Rise Override
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        row.append(Gtk.Label(label="Pitch Rise:"))
        self.pitch_spin = Gtk.SpinButton.new_with_range(0, 24, 1)
        self.pitch_spin.connect("value-changed", self.on_pitch_changed)
        row.append(self.pitch_spin)
        pitch_unit_lbl = Gtk.Label(label="/12")
        row.append(pitch_unit_lbl)
        self._pitch_adapter = PitchSpinAdapter(
            self.pitch_spin,
            0.0,
            24.0,
            1.0,
            0,
            label=pitch_unit_lbl,
            imperial_label="/12",
            metric_label="°",
        )
        box.append(row)

        # Overhang Override
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        row.append(Gtk.Label(label="Overhang:"))
        self.overhang_spin = Gtk.SpinButton.new_with_range(0, 100, 1)
        self.overhang_spin.connect("value-changed", self.on_overhang_changed)
        row.append(self.overhang_spin)
        overhang_unit_lbl = Gtk.Label(label="in")
        row.append(overhang_unit_lbl)
        self._overhang_adapter = LengthSpinAdapter(
            self.overhang_spin,
            0.0,
            100.0,
            1.0,
            0,
            label=overhang_unit_lbl,
            label_template="{unit}",
        )
        box.append(row)

    def refresh_unit_labels(self) -> None:
        """Refresh roof-line pitch and overhang controls for the active unit system."""
        was_blocked = self._block_updates
        self._block_updates = True
        try:
            self._pitch_adapter.refresh_units()
            self._overhang_adapter.refresh_units()
        finally:
            self._block_updates = was_blocked

    def set_lines(self, lines, canvas=None):
        self._block_updates = True
        self.canvas = canvas
        self.current_lines = lines if isinstance(lines, list) else [lines]
        if not self.current_lines or not self.current_lines[0]:
            self._block_updates = False
            return
        
        first = self.current_lines[0]
        if hasattr(first, 'line_type') and first.line_type in self.line_types:
            self.type_combo.set_active(self.line_types.index(first.line_type))
        if hasattr(first, 'pitch_rise') and first.pitch_rise is not None:
            self._pitch_adapter.set_rise(float(first.pitch_rise))
        if hasattr(first, 'overhang') and first.overhang is not None:
            self._overhang_adapter.set_inches(float(first.overhang))
        self._block_updates = False

    def on_type_changed(self, combo):
        if self._block_updates or not self.current_lines:
            return
        idx = combo.get_active()
        if 0 <= idx < len(self.line_types):
            new_type = self.line_types[idx]
            for line in self.current_lines:
                if hasattr(line, 'line_type'):
                    line.line_type = new_type

            if self.canvas and hasattr(self.canvas, 'roofs') and self.canvas.roofs:
                roof = self.canvas.get_roof_for_line(self.current_lines[0]) if hasattr(self.canvas, 'get_roof_for_line') else self.canvas.roofs[0]
                if not roof:
                    roof = self.canvas.roofs[0]
                roof.last_line_type = new_type
                setattr(self.canvas, 'active_roof_line_type', new_type)

                for selected in self.current_lines:
                    line_id = getattr(selected, 'identifier', None)
                    if line_id:
                        for ml in roof.manual_lines:
                            if ml.identifier == line_id:
                                ml.line_type = new_type
                                ml.is_auto_generated = False
                        for sl in roof.solved_lines:
                            if sl.identifier == line_id:
                                sl.line_type = new_type
                                sl.is_auto_generated = False

                self.canvas.solve_active_roof(roof)
                self.canvas.save_state()
                _notify_canvas_changed(self.canvas)
            elif self.canvas:
                _notify_canvas_changed(self.canvas)

    def on_pitch_changed(self, spin):
        if self._block_updates or not self.current_lines:
            return
        val = self._pitch_adapter.read_rise()
        for line in self.current_lines:
            if hasattr(line, 'pitch_rise'):
                line.pitch_rise = val

        if self.canvas and hasattr(self.canvas, 'roofs') and self.canvas.roofs:
            roof = self.canvas.get_roof_for_line(self.current_lines[0]) if hasattr(self.canvas, 'get_roof_for_line') else self.canvas.roofs[0]
            if not roof:
                roof = self.canvas.roofs[0]
            for selected in self.current_lines:
                line_id = getattr(selected, 'identifier', None)
                if line_id:
                    for ml in getattr(roof, 'manual_lines', []):
                        if ml.identifier == line_id:
                            ml.pitch_rise = val
                            ml.is_auto_generated = False
                    for sl in getattr(roof, 'solved_lines', []):
                        if sl.identifier == line_id:
                            sl.pitch_rise = val
                            sl.is_auto_generated = False
                    # Sync to roof edge if applicable
                    selected_wall_id = getattr(selected, "wall_identifier", "")
                    for edge in getattr(roof, 'edges', []):
                        if (
                            (selected_wall_id and selected_wall_id == edge.wall_identifier)
                            or f"auto_{edge.edge_type}_{edge.wall_identifier}" == line_id
                            or (edge.wall_identifier and line_id.endswith(edge.wall_identifier))
                        ):
                            edge.pitch_rise = val

            if roof.roof_type == "gable" and hasattr(self.canvas, "recalculate_roof"):
                self.canvas.recalculate_roof(roof)
            else:
                self.canvas.solve_active_roof(roof)
            self.canvas.save_state()
            _notify_canvas_changed(self.canvas)
        elif self.canvas:
            _notify_canvas_changed(self.canvas)

    def on_overhang_changed(self, spin):
        if self._block_updates or not self.current_lines:
            return
        val = self._overhang_adapter.read_inches()
        for line in self.current_lines:
            if hasattr(line, 'overhang'):
                line.overhang = val

        if self.canvas and hasattr(self.canvas, 'roofs') and self.canvas.roofs:
            roof = self.canvas.get_roof_for_line(self.current_lines[0]) if hasattr(self.canvas, 'get_roof_for_line') else self.canvas.roofs[0]
            if not roof:
                roof = self.canvas.roofs[0]
            for selected in self.current_lines:
                line_id = getattr(selected, 'identifier', None)
                if line_id:
                    for ml in getattr(roof, 'manual_lines', []):
                        if ml.identifier == line_id:
                            ml.overhang = val
                            ml.is_auto_generated = False
                    for sl in getattr(roof, 'solved_lines', []):
                        if sl.identifier == line_id:
                            sl.overhang = val
                            sl.is_auto_generated = False

            self.canvas.solve_active_roof(roof)
            self.canvas.save_state()
            _notify_canvas_changed(self.canvas)
        elif self.canvas:
            _notify_canvas_changed(self.canvas)



class RoofPropertiesWidget(Gtk.Box):
    def __init__(self):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        self.current_roofs = []
        self._block_updates = False

        # Frame
        frame = Gtk.Frame(label="Roof Properties")
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        box.set_margin_top(6)
        box.set_margin_bottom(6)
        box.set_margin_start(6)
        box.set_margin_end(6)
        frame.set_child(box)
        self.append(frame)

        # Pitch Rise
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        row.append(Gtk.Label(label="Pitch:"))
        self.pitch_rise_spin = Gtk.SpinButton.new_with_range(0.5, 24.0, 0.5)
        self.pitch_rise_spin.connect("value-changed", self.on_pitch_changed)
        row.append(self.pitch_rise_spin)
        pitch_slash_lbl = Gtk.Label(label="/")
        row.append(pitch_slash_lbl)

        # Pitch Run (12 or 10)
        self.pitch_run_combo = Gtk.ComboBoxText()
        self.pitch_run_combo.append_text("12")
        self.pitch_run_combo.append_text("10")
        self.pitch_run_combo.set_active(0)  # Default to 12
        self.pitch_run_combo.connect("changed", self.on_pitch_changed)
        row.append(self.pitch_run_combo)
        pitch_deg_lbl = Gtk.Label(label="°")
        row.append(pitch_deg_lbl)
        self._pitch_adapter = PitchSpinAdapter(
            self.pitch_rise_spin,
            0.5,
            24.0,
            0.5,
            1,
            imperial_only_widgets=(pitch_slash_lbl, self.pitch_run_combo),
            metric_only_widgets=(pitch_deg_lbl,),
        )
        box.append(row)

        # Pitch Distribution Mode (Uniform vs Asymmetric)
        self.pitch_mode_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self.pitch_mode_row.append(Gtk.Label(label="Pitch Mode:"))
        self.pitch_mode_combo = Gtk.ComboBoxText()
        self.pitch_mode_combo.append_text("Uniform Pitch")
        self.pitch_mode_combo.append_text("Asymmetric (Dual Pitch)")
        self.pitch_mode_combo.set_active(0)
        self.pitch_mode_combo.connect("changed", self.on_pitch_mode_changed)
        self.pitch_mode_row.append(self.pitch_mode_combo)
        box.append(self.pitch_mode_row)

        # Bearing / Eave Height (available for polygon roofs, shed roofs, and overrides)
        eave_h_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        eave_h_row.append(Gtk.Label(label="Bearing / Eave Height:"))
        self.eave_height_spin = Gtk.SpinButton.new_with_range(24.0, 360.0, 1.0)
        self.eave_height_spin.connect("value-changed", self.on_eave_height_changed)
        eave_h_row.append(self.eave_height_spin)
        eave_h_unit_lbl = Gtk.Label(label="in")
        eave_h_row.append(eave_h_unit_lbl)
        self._eave_height_adapter = LengthSpinAdapter(
            self.eave_height_spin,
            24.0,
            360.0,
            1.0,
            1,
            initial_in=96.0,
            label=eave_h_unit_lbl,
            label_template="{unit}",
        )
        box.append(eave_h_row)

        # Shed / Porch Roof Controls (visible when roof_type == "shed")
        self.shed_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)

        shed_dir_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self.rotate_shed_btn = Gtk.Button(label="Rotate Slope")
        self.rotate_shed_btn.connect("clicked", self.on_rotate_shed_clicked)
        shed_dir_row.append(self.rotate_shed_btn)
        self.flip_shed_btn = Gtk.Button(label="Flip Slope")
        self.flip_shed_btn.connect("clicked", self.on_flip_shed_clicked)
        shed_dir_row.append(self.flip_shed_btn)
        self.shed_box.append(shed_dir_row)

        self.shed_ceiling_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self.shed_ceiling_row.append(Gtk.Label(label="Ceiling:"))
        self.shed_ceiling_combo = Gtk.ComboBoxText()
        for ckey, clabel in CEILING_TYPES:
            self.shed_ceiling_combo.append(ckey, clabel)
        self.shed_ceiling_combo.set_active_id("none")
        self.shed_ceiling_combo.connect("changed", self.on_shed_ceiling_changed)
        self.shed_ceiling_row.append(self.shed_ceiling_combo)
        self.shed_ceiling_row.set_visible(False)
        self.shed_box.append(self.shed_ceiling_row)

        self.shed_ceiling_height_row = Gtk.Box(
            orientation=Gtk.Orientation.HORIZONTAL, spacing=6
        )
        self.shed_ceiling_height_row.append(Gtk.Label(label="Ceiling Height:"))
        self.shed_ceiling_height_spin = Gtk.SpinButton.new_with_range(48.0, 360.0, 1.0)
        self.shed_ceiling_height_spin.connect("value-changed", self.on_shed_ceiling_height_changed)
        self.shed_ceiling_height_row.append(self.shed_ceiling_height_spin)
        shed_ceil_unit_lbl = Gtk.Label(label="in")
        self.shed_ceiling_height_row.append(shed_ceil_unit_lbl)
        self._shed_ceiling_height_adapter = LengthSpinAdapter(
            self.shed_ceiling_height_spin,
            48.0,
            360.0,
            1.0,
            1,
            initial_in=96.0,
            label=shed_ceil_unit_lbl,
            label_template="{unit}",
        )
        self.shed_ceiling_height_row.set_visible(False)
        self.shed_box.append(self.shed_ceiling_height_row)

        self.shed_box.set_visible(False)
        box.append(self.shed_box)

        # Dual / Asymmetric Pitch Controls
        self.asym_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)

        row_a = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        row_a.append(Gtk.Label(label="Side A (Eave 1) Pitch:"))
        self.pitch_a_spin = Gtk.SpinButton.new_with_range(0.5, 24.0, 0.5)
        self.pitch_a_spin.connect("value-changed", self.on_side_pitch_changed)
        row_a.append(self.pitch_a_spin)
        pitch_a_lbl = Gtk.Label(label="/12")
        row_a.append(pitch_a_lbl)
        self._pitch_a_adapter = PitchSpinAdapter(
            self.pitch_a_spin,
            0.5,
            24.0,
            0.5,
            1,
            label=pitch_a_lbl,
            imperial_label="/12",
            metric_label="°",
        )
        self.asym_box.append(row_a)

        row_b = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        row_b.append(Gtk.Label(label="Side B (Eave 2) Pitch:"))
        self.pitch_b_spin = Gtk.SpinButton.new_with_range(0.5, 24.0, 0.5)
        self.pitch_b_spin.connect("value-changed", self.on_side_pitch_changed)
        row_b.append(self.pitch_b_spin)
        pitch_b_lbl = Gtk.Label(label="/12")
        row_b.append(pitch_b_lbl)
        self._pitch_b_adapter = PitchSpinAdapter(
            self.pitch_b_spin,
            0.5,
            24.0,
            0.5,
            1,
            label=pitch_b_lbl,
            imperial_label="/12",
            metric_label="°",
        )
        self.asym_box.append(row_b)

        self.asym_box.set_visible(False)
        box.append(self.asym_box)

        # Overhang
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        row.append(Gtk.Label(label="Overhang:"))
        self.overhang_spin = Gtk.SpinButton.new_with_range(0, 100, 1)  # Inches
        self.overhang_spin.connect("value-changed", self.on_overhang_changed)
        row.append(self.overhang_spin)
        overhang_unit_lbl = Gtk.Label(label="in")
        row.append(overhang_unit_lbl)
        self._overhang_adapter = LengthSpinAdapter(
            self.overhang_spin,
            0.0,
            100.0,
            1.0,
            0,
            label=overhang_unit_lbl,
            label_template="{unit}",
        )
        box.append(row)
        
        # Material
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        row.append(Gtk.Label(label="Material:"))
        self.material_combo = Gtk.ComboBoxText()
        for mat in ["asphalt_shingle", "metal", "tile", "slate"]:
            self.material_combo.append_text(mat)
        self.material_combo.connect("changed", self.on_material_changed)
        row.append(self.material_combo)
        box.append(row)

        # Solve Geometry Button
        self.solve_btn = Gtk.Button(label="Solve / Clean Roof Geometry")
        self.solve_btn.connect("clicked", self.on_solve_clicked)
        box.append(self.solve_btn)

        # Convert wall-marked roof to editable independent polygon roof
        self.convert_poly_btn = Gtk.Button(label="Convert to Editable Polygon")
        self.convert_poly_btn.connect("clicked", self.on_convert_to_polygon_clicked)
        self.convert_poly_btn.set_visible(False)
        box.append(self.convert_poly_btn)

        # Summary Info Label
        self.summary_label = Gtk.Label(label="No solved lines yet.")
        self.summary_label.set_wrap(True)
        box.append(self.summary_label)

        # Selected Bearing Edge Sub-Frame (visible when a polygon roof edge is selected)
        self._selected_edge: tuple[object, int] | None = None
        self.edge_frame = Gtk.Frame(label="Selected Edge")
        edge_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        edge_box.set_margin_top(6)
        edge_box.set_margin_bottom(6)
        edge_box.set_margin_start(6)
        edge_box.set_margin_end(6)

        etype_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        etype_row.append(Gtk.Label(label="Edge Type:"))
        self.edge_type_combo = Gtk.ComboBoxText()
        self.edge_type_combo.append("eave", "Eave")
        self.edge_type_combo.append("gable", "Gable")
        self.edge_type_combo.append("tie_in", "Tie-In")
        self.edge_type_combo.connect("changed", self.on_edge_type_changed)
        etype_row.append(self.edge_type_combo)
        edge_box.append(etype_row)

        epitch_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        epitch_row.append(Gtk.Label(label="Edge Pitch:"))
        self.edge_pitch_spin = Gtk.SpinButton.new_with_range(0.5, 24.0, 0.5)
        self.edge_pitch_spin.connect("value-changed", self.on_edge_pitch_changed)
        epitch_row.append(self.edge_pitch_spin)
        epitch_lbl = Gtk.Label(label="/12")
        epitch_row.append(epitch_lbl)
        self._edge_pitch_adapter = PitchSpinAdapter(
            self.edge_pitch_spin,
            0.5,
            24.0,
            0.5,
            1,
            label=epitch_lbl,
            imperial_label="/12",
            metric_label="°",
        )
        edge_box.append(epitch_row)

        eoh_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        eoh_row.append(Gtk.Label(label="Edge Overhang:"))
        self.edge_overhang_spin = Gtk.SpinButton.new_with_range(0.0, 100.0, 1.0)
        self.edge_overhang_spin.connect("value-changed", self.on_edge_overhang_changed)
        eoh_row.append(self.edge_overhang_spin)
        eoh_unit_lbl = Gtk.Label(label="in")
        eoh_row.append(eoh_unit_lbl)
        self._edge_overhang_adapter = LengthSpinAdapter(
            self.edge_overhang_spin,
            0.0,
            100.0,
            1.0,
            0,
            label=eoh_unit_lbl,
            label_template="{unit}",
        )
        edge_box.append(eoh_row)

        self.edge_frame.set_child(edge_box)
        self.edge_frame.set_visible(False)
        self.append(self.edge_frame)

        # Roof Slopes & Facets Frame
        self.slopes_frame = Gtk.Frame(label="Roof Slopes & Pitches")
        self.slopes_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        self.slopes_box.set_margin_top(6)
        self.slopes_box.set_margin_bottom(6)
        self.slopes_box.set_margin_start(6)
        self.slopes_box.set_margin_end(6)
        self.slopes_frame.set_child(self.slopes_box)
        self.append(self.slopes_frame)

        # Embedded Roof Line Properties Sub-Widget (hidden unless individual line selected)
        self.line_widget = RoofLinePropertiesWidget()
        self.line_widget.set_visible(False)
        self.append(self.line_widget)

    def on_solve_clicked(self, btn):
        if hasattr(self, "canvas") and self.canvas:
            roof = self.current_roofs[0] if self.current_roofs else None
            solved = self.canvas.solve_active_roof(roof)
            if solved:
                total_area = sum(p.get("area_3d_sqft", 0.0) for p in solved.roof_planes)
                lines_cnt = len(getattr(solved, "solved_lines", []))
                self.summary_label.set_text(
                    f"Solved: {lines_cnt} lines, {format_area_sqft(total_area)} 3D area"
                )
                self.refresh_slopes_list(solved)

    def _get_asymmetric_eave_groups(self, roof):
        """Return ``(side_a_edges, side_b_edges)`` for the two opposite primary eaves."""
        eaves = [e for e in getattr(roof, 'edges', []) if e.edge_type == 'eave']
        if len(eaves) < 2:
            return eaves, []
        canvas = getattr(self, "canvas", None)
        if canvas is not None and hasattr(canvas, "get_wall_by_identifier"):
            walls = [canvas.get_wall_by_identifier(e.wall_identifier) for e in roof.edges]
            walls = [w for w in walls if w is not None]
            if len(walls) >= 3:
                from ..Canvas.complex_roof import group_opposite_eave_sides
                markings = {e.wall_identifier: e.edge_type for e in roof.edges}
                a_ids, b_ids = group_opposite_eave_sides(walls, markings)
                if a_ids and b_ids:
                    a_set, b_set = set(a_ids), set(b_ids)
                    side_a = [e for e in eaves if e.wall_identifier in a_set]
                    side_b = [e for e in eaves if e.wall_identifier in b_set]
                    if side_a and side_b:
                        return side_a, side_b
        return [eaves[0]], [eaves[1]]

    def on_pitch_changed(self, widget):
        if self._block_updates or not self.current_roofs:
            return

        run_text = self.pitch_run_combo.get_active_text()
        run = float(run_text) if run_text else 12.0
        rise = self._pitch_adapter.read_rise(run)
        
        mode = self.pitch_mode_combo.get_active() # 0: Uniform, 1: Asymmetric
        
        for roof in self.current_roofs:
            roof.pitch_rise = rise
            roof.pitch_run = run
            
            if mode == 0:
                # Update all eave edges to match uniform pitch
                for edge in getattr(roof, 'edges', []):
                    if edge.edge_type == 'eave':
                        edge.pitch_rise = rise
                for ml in getattr(roof, 'manual_lines', []):
                    if ml.line_type == 'eave' and getattr(ml, 'is_auto_generated', False):
                        ml.pitch_rise = rise

            if hasattr(self, "canvas") and self.canvas:
                if hasattr(self.canvas, "recalculate_roof"):
                    self.canvas.recalculate_roof(roof, force_auto_geometry=(mode == 0))
                else:
                    self.canvas.solve_active_roof(roof)
            
        if hasattr(self, "canvas") and self.canvas:
            self.canvas.save_state()
            self.emit_property_changed()
        if self.current_roofs:
            first = self.current_roofs[0]
            if hasattr(first, 'roof_planes') and first.roof_planes:
                total_area = sum(p.get("area_3d_sqft", 0.0) for p in first.roof_planes)
                lines_cnt = len(getattr(first, "solved_lines", []))
                self.summary_label.set_text(
                    f"Solved: {lines_cnt} lines, {format_area_sqft(total_area)} 3D area"
                )
            self.refresh_slopes_list(first)

    def on_pitch_mode_changed(self, combo):
        if self._block_updates or not self.current_roofs:
            return
        is_asym = (combo.get_active() == 1)
        self.asym_box.set_visible(is_asym)
        
        if not is_asym:
            # Revert to uniform base pitch
            run_text = self.pitch_run_combo.get_active_text()
            run = float(run_text) if run_text else 12.0
            base_pitch = self._pitch_adapter.read_rise(run)
            self._block_updates = True
            self._pitch_a_adapter.set_rise(base_pitch, run)
            self._pitch_b_adapter.set_rise(base_pitch, run)
            self._block_updates = False
            for roof in self.current_roofs:
                for edge in getattr(roof, 'edges', []):
                    if edge.edge_type == 'eave':
                        edge.pitch_rise = base_pitch
                if hasattr(self, "canvas") and self.canvas:
                    self.canvas.recalculate_roof(roof, force_auto_geometry=True)
            if hasattr(self, "canvas") and self.canvas:
                self.canvas.save_state()
                self.emit_property_changed()
            if self.current_roofs:
                first = self.current_roofs[0]
                if hasattr(first, 'roof_planes') and first.roof_planes:
                    total_area = sum(p.get("area_3d_sqft", 0.0) for p in first.roof_planes)
                    lines_cnt = len(getattr(first, "solved_lines", []))
                    self.summary_label.set_text(
                        f"Solved: {lines_cnt} lines, {format_area_sqft(total_area)} 3D area"
                    )
                self.refresh_slopes_list(first)
        else:
            self.on_side_pitch_changed(None)

    def on_side_pitch_changed(self, widget):
        if self._block_updates or not self.current_roofs:
            return
        pitch_a = self._pitch_a_adapter.read_rise()
        pitch_b = self._pitch_b_adapter.read_rise()

        for roof in self.current_roofs:
            side_a, side_b = self._get_asymmetric_eave_groups(roof)
            for edge in side_a:
                edge.pitch_rise = pitch_a
            for edge in side_b:
                edge.pitch_rise = pitch_b

            # Sync to manual_lines matching those eave walls if present
            side_a_ids = {e.wall_identifier for e in side_a}
            side_b_ids = {e.wall_identifier for e in side_b}
            for ml in getattr(roof, 'manual_lines', []):
                if ml.line_type == 'eave':
                    wid = getattr(ml, 'wall_identifier', '')
                    if wid in side_a_ids:
                        ml.pitch_rise = pitch_a
                    elif wid in side_b_ids:
                        ml.pitch_rise = pitch_b

            if hasattr(self, "canvas") and self.canvas:
                self.canvas.recalculate_roof(roof, force_auto_geometry=True)

        if hasattr(self, "canvas") and self.canvas:
            self.canvas.save_state()
            self.emit_property_changed()
        if self.current_roofs:
            first = self.current_roofs[0]
            if hasattr(first, 'roof_planes') and first.roof_planes:
                total_area = sum(p.get("area_3d_sqft", 0.0) for p in first.roof_planes)
                lines_cnt = len(getattr(first, "solved_lines", []))
                self.summary_label.set_text(
                    f"Solved: {lines_cnt} lines, {format_area_sqft(total_area)} 3D area"
                )
            self.refresh_slopes_list(first)

    def refresh_slopes_list(self, roof=None):
        if not roof and self.current_roofs:
            roof = self.current_roofs[0]
        if not roof:
            return

        # Clear existing children in slopes_box
        while True:
            child = self.slopes_box.get_first_child()
            if not child:
                break
            self.slopes_box.remove(child)

        planes = getattr(roof, 'roof_planes', [])
        if not planes:
            lbl = Gtk.Label(label="No solved roof planes yet.")
            self.slopes_box.append(lbl)
            return

        for idx, plane in enumerate(planes):
            p_name = plane.get("name", f"Slope #{idx + 1}")
            p_pitch = float(plane.get("pitch", roof.pitch_rise))
            p_area = float(plane.get("area_3d_sqft", 0.0))

            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
            row.set_margin_top(2)
            row.set_margin_bottom(2)

            name_lbl = Gtk.Label(label=f"{p_name.split('(')[0].strip()}:")
            name_lbl.set_xalign(0.0)
            name_lbl.set_hexpand(True)
            row.append(name_lbl)

            pitch_run = float(getattr(roof, "pitch_run", 12.0) or 12.0)
            pitch_txt = format_pitch(p_pitch, pitch_run)
            detail_lbl = Gtk.Label(label=f"{pitch_txt} pitch  •  {format_area_sqft(p_area)}")
            detail_lbl.set_xalign(1.0)
            row.append(detail_lbl)

            self.slopes_box.append(row)

    def on_overhang_changed(self, spin):
        if self._block_updates or not self.current_roofs:
            return

        overhang = self._overhang_adapter.read_inches()
        for roof in self.current_roofs:
            roof.overhang = overhang
            if hasattr(self, "canvas") and self.canvas:
                self.canvas.recalculate_roof(roof)
                self.canvas.solve_active_roof(roof)
                
        if hasattr(self, "canvas") and self.canvas:
            self.canvas.save_state()
            self.emit_property_changed()
        if self.current_roofs:
            first = self.current_roofs[0]
            if hasattr(first, 'roof_planes') and first.roof_planes:
                total_area = sum(p.get("area_3d_sqft", 0.0) for p in first.roof_planes)
                lines_cnt = len(getattr(first, "solved_lines", []))
                self.summary_label.set_text(
                    f"Solved: {lines_cnt} lines, {format_area_sqft(total_area)} 3D area"
                )
            self.refresh_slopes_list(first)

    def on_material_changed(self, combo):
        if self._block_updates or not self.current_roofs:
            return
            
        material = combo.get_active_text()
        if material:
            for roof in self.current_roofs:
                roof.material = material
        if hasattr(self, "canvas") and self.canvas:
            self.canvas.save_state()
            self.emit_property_changed()

    def on_eave_height_changed(self, spin: Gtk.SpinButton) -> None:
        if self._block_updates or not self.current_roofs:
            return
        eave_h = self._eave_height_adapter.read_inches()
        for roof in self.current_roofs:
            roof.eave_height = eave_h
        if hasattr(self, "canvas") and self.canvas:
            self.canvas.save_state()
            self.emit_property_changed()

    def _linked_shed_room(self, roof: object) -> object | None:
        """Return the ``Room``/slab referenced by ``roof.source_room_id``, if any."""
        src_id = getattr(roof, "source_room_id", "") or ""
        canvas = getattr(self, "canvas", None)
        if not src_id or canvas is None:
            return None
        for room in getattr(canvas, "rooms", []) or []:
            if getattr(room, "identifier", "") == src_id:
                return room
        return None

    def on_shed_ceiling_changed(self, combo: Gtk.ComboBoxText) -> None:
        if self._block_updates or not self.current_roofs:
            return
        ctype = normalize_ceiling_type(combo.get_active_id() or "none")
        canvas = getattr(self, "canvas", None)
        is_locked_fn = getattr(canvas, "is_object_on_locked_layer", None) if canvas else None
        changed = False
        for roof in self.current_roofs:
            room = self._linked_shed_room(roof)
            if room is None or getattr(room, "locked", False):
                continue
            if callable(is_locked_fn) and is_locked_fn(room):
                continue
            room.ceiling_type = ctype
            changed = True
        self.shed_ceiling_height_row.set_visible(ctype != "none")
        if changed and canvas is not None:
            if hasattr(canvas, "save_state"):
                canvas.save_state()
            self.emit_property_changed()

    def on_shed_ceiling_height_changed(self, _spin: Gtk.SpinButton) -> None:
        if self._block_updates or not self.current_roofs:
            return
        h_in = max(48.0, float(self._shed_ceiling_height_adapter.read_inches()))
        canvas = getattr(self, "canvas", None)
        is_locked_fn = getattr(canvas, "is_object_on_locked_layer", None) if canvas else None
        changed = False
        for roof in self.current_roofs:
            room = self._linked_shed_room(roof)
            if room is None or getattr(room, "locked", False):
                continue
            if callable(is_locked_fn) and is_locked_fn(room):
                continue
            room.height = h_in
            changed = True
        if changed and canvas is not None:
            if hasattr(canvas, "save_state"):
                canvas.save_state()
            self.emit_property_changed()

    def on_rotate_shed_clicked(self, _btn: Gtk.Button) -> None:
        if not self.current_roofs or not hasattr(self, "canvas") or not self.canvas:
            return
        changed = False
        for roof in self.current_roofs:
            if getattr(roof, "roof_type", "") == "shed":
                changed = self.canvas.rotate_shed_roof_direction(roof, step=1) or changed
        if changed:
            self.refresh_slopes_list(self.current_roofs[0])

    def on_flip_shed_clicked(self, _btn: Gtk.Button) -> None:
        if not self.current_roofs or not hasattr(self, "canvas") or not self.canvas:
            return
        changed = False
        for roof in self.current_roofs:
            if getattr(roof, "roof_type", "") == "shed":
                changed = self.canvas.flip_shed_roof_direction(roof) or changed
        if changed:
            self.refresh_slopes_list(self.current_roofs[0])

    def on_convert_to_polygon_clicked(self, _btn: Gtk.Button) -> None:
        if not self.current_roofs or not hasattr(self, "canvas") or not self.canvas:
            return
        self.canvas.convert_roof_to_polygon(self.current_roofs[0])

    def on_edge_type_changed(self, combo: Gtk.ComboBoxText) -> None:
        if self._block_updates or self._selected_edge is None:
            return
        canvas = getattr(self, "canvas", None)
        if canvas is None:
            return
        roof, idx = self._selected_edge
        etype = combo.get_active_id()
        if etype:
            canvas.set_polygon_roof_edge_type(roof, idx, etype)

    def on_edge_pitch_changed(self, _spin: Gtk.SpinButton) -> None:
        if self._block_updates or self._selected_edge is None:
            return
        canvas = getattr(self, "canvas", None)
        if canvas is None:
            return
        roof, idx = self._selected_edge
        run = float(getattr(roof, "pitch_run", 12.0) or 12.0)
        canvas.set_polygon_roof_edge_pitch(roof, idx, self._edge_pitch_adapter.read_rise(run))

    def on_edge_overhang_changed(self, _spin: Gtk.SpinButton) -> None:
        if self._block_updates or self._selected_edge is None:
            return
        canvas = getattr(self, "canvas", None)
        if canvas is None:
            return
        roof, idx = self._selected_edge
        canvas.set_polygon_roof_edge_overhang(
            roof, idx, self._edge_overhang_adapter.read_inches()
        )

    def emit_property_changed(self):
        _notify_canvas_changed(getattr(self, "canvas", None))

    def set_roof(self, roofs, roof_lines=None, selected_edge=None):
        self._block_updates = True
        first = None
        try:
            if not isinstance(roofs, list):
                roofs = [roofs] if roofs else []
            self.current_roofs = roofs

            if roof_lines:
                self.line_widget.set_lines(roof_lines, canvas=getattr(self, 'canvas', None))
                self.line_widget.set_visible(True)
            else:
                self.line_widget.set_visible(False)

            if not roofs:
                return

            first = roofs[0]

            # Pitch
            pitch_run = float(getattr(first, "pitch_run", 12.0) or 12.0)
            self._pitch_adapter.set_rise(float(first.pitch_rise), pitch_run)

            run_str = str(first.pitch_run)
            found = False
            model = self.pitch_run_combo.get_model()
            for i, row in enumerate(model):
                if row[0] == run_str:
                    self.pitch_run_combo.set_active(i)
                    found = True
                    break
            if not found:
                self.pitch_run_combo.set_active(0)  # Default 12

            is_shed = (getattr(first, "roof_type", "") == "shed")
            is_poly = bool(getattr(first, "is_polygon_roof", False))
            self.convert_poly_btn.set_visible(not is_poly)
            eave_h = getattr(first, "eave_height", None)
            self._eave_height_adapter.set_inches(float(eave_h if eave_h is not None else 96.0))
            self.pitch_mode_row.set_visible(not is_shed)
            self.shed_box.set_visible(is_shed)
            if is_shed:
                self.asym_box.set_visible(False)
                linked = self._linked_shed_room(first)
                if linked is not None:
                    ctype = normalize_ceiling_type(getattr(linked, "ceiling_type", "none"))
                    self.shed_ceiling_row.set_visible(True)
                    if not self.shed_ceiling_combo.set_active_id(ctype):
                        self.shed_ceiling_combo.set_active_id("none")
                        ctype = "none"
                    self.shed_ceiling_height_row.set_visible(ctype != "none")
                    self._shed_ceiling_height_adapter.set_inches(
                        float(getattr(linked, "height", 96.0) or 96.0)
                    )
                else:
                    self.shed_ceiling_row.set_visible(False)
                    self.shed_ceiling_height_row.set_visible(False)
            else:
                # Check for asymmetric pitch on opposite eave sides
                side_a, side_b = self._get_asymmetric_eave_groups(first)
                p_a = (
                    side_a[0].pitch_rise
                    if (side_a and side_a[0].pitch_rise is not None)
                    else first.pitch_rise
                )
                p_b = (
                    side_b[0].pitch_rise
                    if (side_b and side_b[0].pitch_rise is not None)
                    else first.pitch_rise
                )
                self._pitch_a_adapter.set_rise(float(p_a), pitch_run)
                self._pitch_b_adapter.set_rise(float(p_b), pitch_run)

                if abs(p_a - p_b) > 0.01:
                    self.pitch_mode_combo.set_active(1)  # Asymmetric
                    self.asym_box.set_visible(True)
                else:
                    self.pitch_mode_combo.set_active(0)  # Uniform
                    self.asym_box.set_visible(False)

            # Overhang
            self._overhang_adapter.set_inches(float(first.overhang))

            # Material
            mat = getattr(first, 'material', 'asphalt_shingle')
            found = False
            model = self.material_combo.get_model()
            for i, row in enumerate(model):
                if row[0] == mat:
                    self.material_combo.set_active(i)
                    found = True
                    break
            if not found:
                self.material_combo.set_active(0)

            # Update summary label
            if hasattr(first, 'roof_planes') and first.roof_planes:
                total_area = sum(p.get("area_3d_sqft", 0.0) for p in first.roof_planes)
                lines_cnt = len(getattr(first, "solved_lines", []))
                self.summary_label.set_text(
                    f"Solved: {lines_cnt} lines, {format_area_sqft(total_area)} 3D area"
                )
            else:
                self.summary_label.set_text("Click Solve to compute roof topology.")

            # Update selected polygon edge sub-frame
            self._selected_edge = None
            if (
                selected_edge is not None
                and getattr(selected_edge[0], "is_polygon_roof", False)
            ):
                s_roof, s_idx = selected_edge
                if 0 <= s_idx < len(getattr(s_roof, "edges", [])):
                    self._selected_edge = (s_roof, s_idx)
                    edge = s_roof.edges[s_idx]
                    self.edge_frame.set_label(f"Selected Edge #{s_idx + 1}")
                    self.edge_type_combo.set_active_id(edge.edge_type)
                    s_run = float(getattr(s_roof, "pitch_run", 12.0) or 12.0)
                    ep = (
                        float(edge.pitch_rise)
                        if edge.pitch_rise is not None
                        else float(s_roof.pitch_rise)
                    )
                    self._edge_pitch_adapter.set_rise(ep, s_run)
                    eoh = (
                        float(edge.overhang)
                        if edge.overhang is not None
                        else (0.0 if edge.edge_type == "tie_in" else float(s_roof.overhang))
                    )
                    self._edge_overhang_adapter.set_inches(eoh)
                    self.edge_frame.set_visible(True)
                else:
                    self.edge_frame.set_visible(False)
            else:
                self.edge_frame.set_visible(False)
        finally:
            self._block_updates = False

        if first is not None:
            self.refresh_slopes_list(first)

    def refresh_unit_labels(self) -> None:
        """Refresh roof pitch/length spinbuttons, slope readouts, and summary labels."""
        was_blocked = self._block_updates
        self._block_updates = True
        try:
            first = self.current_roofs[0] if self.current_roofs else None
            run = float(getattr(first, "pitch_run", 12.0) or 12.0) if first else 12.0
            self._pitch_adapter.refresh_units(run=run)
            self._pitch_a_adapter.refresh_units(run=run)
            self._pitch_b_adapter.refresh_units(run=run)
            self._eave_height_adapter.refresh_units()
            self._shed_ceiling_height_adapter.refresh_units()
            self._overhang_adapter.refresh_units()
            self._edge_pitch_adapter.refresh_units(run=run)
            self._edge_overhang_adapter.refresh_units()
            self.line_widget.refresh_unit_labels()
        finally:
            self._block_updates = was_blocked
        if self.current_roofs:
            first = self.current_roofs[0]
            if getattr(first, "roof_planes", None):
                total_area = sum(p.get("area_3d_sqft", 0.0) for p in first.roof_planes)
                lines_cnt = len(getattr(first, "solved_lines", []))
                self.summary_label.set_text(
                    f"Solved: {lines_cnt} lines, {format_area_sqft(total_area)} 3D area"
                )
            self.refresh_slopes_list(first)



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
        thickness_row = Gtk.Box(
            orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        thickness_row.append(Gtk.Label(label="Thickness:"))
        self.thickness_combo = Gtk.ComboBoxText()
        self.thickness_handler_id = self.thickness_combo.connect(
            "changed", self.on_thickness_changed)
        for val in ['3.5" (2x4 wall)', '5.5" (2x6 wall)', '7.25" (2x8 wall)']:
            self.thickness_combo.append_text(val)
        self.thickness_combo.set_active(1)  # default 5.5"
        thickness_row.append(self.thickness_combo)
        geo_box.append(thickness_row)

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
        for val in ["8'", "9'", "10'", "12'", "14'", "16'", "Custom"]:
            self.height_combo.append_text(val)
        self.height_combo.set_active(0)  # default 8'
        height_row.append(self.height_combo)
        geo_box.append(height_row)

        # Custom Height spin button (Visible when height_combo is "Custom")
        self.custom_height_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self.custom_height_row.append(Gtk.Label(label="Custom Height:"))
        self.custom_height_spin = Gtk.SpinButton.new_with_range(1.0, 1200.0, 1.0)
        self.custom_height_spin.set_digits(2)
        self.custom_height_spin.set_value(96.0)
        self.custom_height_handler_id = self.custom_height_spin.connect(
            "value-changed", self.on_custom_height_changed)
        self.custom_height_row.append(self.custom_height_spin)
        self.custom_height_row.append(Gtk.Label(label="in"))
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
        for val in ["8'", "9'", "10'", "12'", "14'", "16'", "Custom"]:
            self.height_end_combo.append_text(val)
        self.height_end_combo.set_active(0)  # default 8'
        self.height_end_row.append(self.height_end_combo)
        self.height_end_row.set_visible(False)
        geo_box.append(self.height_end_row)

        # Custom End Height spin button (Visible when sloped_check is active and height_end_combo is "Custom")
        self.custom_height_end_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self.custom_height_end_row.append(Gtk.Label(label="Custom End Height:"))
        self.custom_height_end_spin = Gtk.SpinButton.new_with_range(1.0, 1200.0, 1.0)
        self.custom_height_end_spin.set_digits(2)
        self.custom_height_end_spin.set_value(96.0)
        self.custom_height_end_handler_id = self.custom_height_end_spin.connect(
            "value-changed", self.on_custom_height_end_changed)
        self.custom_height_end_row.append(self.custom_height_end_spin)
        self.custom_height_end_row.append(Gtk.Label(label="in"))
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
        left_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        left_row.append(Gtk.Label(label="Left Offset:"))
        self.footer_left_combo = Gtk.ComboBoxText()
        for val in ['1"', '2"', '3"', '4"', '5"', '6"', 'Custom']:
            self.footer_left_combo.append_text(val)
        self.footer_left_combo.set_active(5)  # default 6"
        left_row.append(self.footer_left_combo)
        foot_box.append(left_row)

        # Right Offset
        right_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        right_row.append(Gtk.Label(label="Right Offset:"))
        self.footer_right_combo = Gtk.ComboBoxText()
        for val in ['1"', '2"', '3"', '4"', '5"', '6"', 'Custom']:
            self.footer_right_combo.append_text(val)
        self.footer_right_combo.set_active(5)
        right_row.append(self.footer_right_combo)
        foot_box.append(right_row)

        # Depth
        depth_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        depth_row.append(Gtk.Label(label="Depth:"))
        self.footer_depth_combo = Gtk.ComboBoxText()
        for val in ['8"', '10"', '12"', 'Custom']:
            self.footer_depth_combo.append_text(val)
        self.footer_depth_combo.set_active(0)  # default 8"
        depth_row.append(self.footer_depth_combo)
        foot_box.append(depth_row)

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
        for zid, zlabel in WALL_TILE_ZONES:
            self.left_tile_zone_combo.append(zid, zlabel)
        self.left_tile_zone_combo.set_active_id("full")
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
        for zid, zlabel in WALL_TILE_ZONES:
            self.right_tile_zone_combo.append(zid, zlabel)
        self.right_tile_zone_combo.set_active_id("full")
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
        for pid, plabel in BASEBOARD_PROFILES:
            self.baseboard_profile_combo.append(pid, plabel)
        self.baseboard_profile_combo.set_active_id("colonial")
        self.baseboard_profile_combo.set_hexpand(True)
        bb_row.append(self.baseboard_profile_combo)
        trim_box.append(bb_row)

        lcrown_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        lcrown_row.append(Gtk.Label(label="Left Crown:"))
        self.left_crown_combo = Gtk.ComboBoxText()
        for cid, clabel in CROWN_PROFILES:
            self.left_crown_combo.append(cid, clabel)
        self.left_crown_combo.set_active_id("none")
        self.left_crown_combo.set_hexpand(True)
        lcrown_row.append(self.left_crown_combo)
        trim_box.append(lcrown_row)

        rcrown_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        rcrown_row.append(Gtk.Label(label="Right Crown:"))
        self.right_crown_combo = Gtk.ComboBoxText()
        for cid, clabel in CROWN_PROFILES:
            self.right_crown_combo.append(cid, clabel)
        self.right_crown_combo.set_active_id("none")
        self.right_crown_combo.set_hexpand(True)
        rcrown_row.append(self.right_crown_combo)
        trim_box.append(rcrown_row)

        lrail_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        lrail_row.append(Gtk.Label(label="Left Chair Rail:"))
        self.left_chair_rail_combo = Gtk.ComboBoxText()
        for rid, rlabel in CHAIR_RAIL_PROFILES:
            self.left_chair_rail_combo.append(rid, rlabel)
        self.left_chair_rail_combo.set_active_id("none")
        self.left_chair_rail_combo.set_hexpand(True)
        lrail_row.append(self.left_chair_rail_combo)
        trim_box.append(lrail_row)

        rrail_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        rrail_row.append(Gtk.Label(label="Right Chair Rail:"))
        self.right_chair_rail_combo = Gtk.ComboBoxText()
        for rid, rlabel in CHAIR_RAIL_PROFILES:
            self.right_chair_rail_combo.append(rid, rlabel)
        self.right_chair_rail_combo.set_active_id("none")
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
        stud_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        stud_row.append(Gtk.Label(label="Stud Spacing:"))
        self.stud_combo = Gtk.ComboBoxText()
        for val in ['12"', '16"', '24"', 'Custom']:
            self.stud_combo.append_text(val)
        self.stud_combo.set_active(1)  # default 16"
        stud_row.append(self.stud_combo)
        struct_box.append(stud_row)

        # Insulation Type
        ins_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        ins_row.append(Gtk.Label(label="Insulation Type:"))
        self.insulation_combo = Gtk.ComboBoxText()
        for val in ["Fiberglass", "Spray-in", "Rockwool"]:
            self.insulation_combo.append_text(val)
        self.insulation_combo.set_active(0)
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
        radius_row.append(Gtk.Label(label="in"))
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
        sagitta_row.append(Gtk.Label(label="in"))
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

    # ───── handlers ─────
    def on_thickness_changed(self, combo):
        if self._block_updates or not self.current_walls:
            return

        text = combo.get_active_text()
        if not text:
            return

        token = text.split()[0]

        if token.lower().startswith("custom"):
            return

        try:
            value = float(token.split('"')[0])
        except ValueError:
            return

        # Apply to all selected walls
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
        txt = combo.get_active_text()
        if txt is not None:
            txt = txt.split()[0]
        else:
            return
        if txt.lower() == "custom":
            self.custom_height_row.set_visible(True)
            height_inches = float(self.custom_height_spin.get_value())
            for wall in self.current_walls:
                wall.height = height_inches
                if not self.sloped_check.get_active():
                    wall.height_at_end = height_inches
        else:
            self.custom_height_row.set_visible(False)
            height_feet = float(txt.split("'")[0])
            # Wall.height is stored in inches, UI shows feet, so convert
            height_inches = height_feet * 12.0
            self.custom_height_spin.handler_block(self.custom_height_handler_id)
            self.custom_height_spin.set_value(height_inches)
            self.custom_height_spin.handler_unblock(self.custom_height_handler_id)
            for wall in self.current_walls:
                wall.height = height_inches
                if not self.sloped_check.get_active():
                    wall.height_at_end = height_inches
        self._recalculate_attached_roofs()
        self.emit_property_changed()

    def on_custom_height_changed(self, spin):
        if self._block_updates or not self.current_walls:
            return
        height_inches = float(spin.get_value())
        for wall in self.current_walls:
            wall.height = height_inches
            if not self.sloped_check.get_active():
                wall.height_at_end = height_inches
        self._recalculate_attached_roofs()
        self.emit_property_changed()

    def on_height_end_changed(self, combo):
        if self._block_updates or not self.current_walls:
            return
        txt = combo.get_active_text()
        if txt is not None:
            txt = txt.split()[0]
        else:
            return
        if txt.lower() == "custom":
            self.custom_height_end_row.set_visible(self.sloped_check.get_active())
            height_inches = float(self.custom_height_end_spin.get_value())
            for wall in self.current_walls:
                wall.height_at_end = height_inches
        else:
            self.custom_height_end_row.set_visible(False)
            height_feet = float(txt.split("'")[0])
            height_inches = height_feet * 12.0
            self.custom_height_end_spin.handler_block(self.custom_height_end_handler_id)
            self.custom_height_end_spin.set_value(height_inches)
            self.custom_height_end_spin.handler_unblock(self.custom_height_end_handler_id)
            for wall in self.current_walls:
                wall.height_at_end = height_inches
        self._recalculate_attached_roofs()
        self.emit_property_changed()

    def on_custom_height_end_changed(self, spin):
        if self._block_updates or not self.current_walls:
            return
        height_inches = float(spin.get_value())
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
        text = combo.get_active_text().strip('"')
        if text.lower() != "custom":
            offset = float(text)
            for wall in self.current_walls:
                wall.footer_left_offset = offset
        self.emit_property_changed()

    def on_footer_right_changed(self, combo):
        if self._block_updates or not self.current_walls:
            return
        text = combo.get_active_text().strip('"')
        if text.lower() != "custom":
            offset = float(text)
            for wall in self.current_walls:
                wall.footer_right_offset = offset
        self.emit_property_changed()

    def on_footer_depth_changed(self, combo):
        if self._block_updates or not self.current_walls:
            return
        text = combo.get_active_text().strip('"')
        if text.lower() != "custom":
            depth = float(text)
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
        text = combo.get_active_text().strip('"')
        if text.lower() != "custom":
            spacing = float(text)
            for wall in self.current_walls:
                wall.stud_spacing = spacing
        self.emit_property_changed()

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
        
        new_radius = spin.get_value()
        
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
                spin.set_value(new_radius)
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
        
        sagitta = spin.get_value()
        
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
            self.radius_spin.set_value(first_wall.arc_radius)
            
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
                    
                    self.sagitta_spin.set_value(sagitta)
        else:
            self.radius_spin.set_value(0)
            self.sagitta_spin.set_value(0)
        
        self._update_arc_length_display()
        self._block_updates = False

    def _update_radius_display(self):
        """Update radius spin from current wall."""
        if not self.current_walls:
            return
        first_wall = self.current_walls[0]
        if first_wall.is_curved and first_wall.arc_radius:
            self._block_updates = True
            self.radius_spin.set_value(first_wall.arc_radius)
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
        if hasattr(self, 'canvas') and hasattr(self.canvas, 'converter'):
            arc_str = self.canvas.converter.format_measurement(arc_length, use_fraction=False)
        else:
            arc_str = f"{arc_length:.1f}\""
        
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
        thickness_index = 0  # fallback if no match
        for i, val in enumerate(self.available_thicknesses):
            if abs(val - float(first_wall.width)) < 1e-6:
                thickness_index = i
                break

        self.thickness_combo.handler_block(self.thickness_handler_id)
        self.thickness_combo.set_active(thickness_index)
        self.thickness_combo.handler_unblock(self.thickness_handler_id)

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
        self.custom_height_spin.set_value(raw_height)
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
        self.custom_height_end_spin.set_value(raw_height_end)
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
        self.footer_left_combo.set_active(self._find_combo_index(self.footer_left_combo, f'{first_wall.footer_left_offset:.0f}"'))
        self.footer_right_combo.set_active(self._find_combo_index(self.footer_right_combo, f'{first_wall.footer_right_offset:.0f}"'))
        self.footer_depth_combo.set_active(self._find_combo_index(self.footer_depth_combo, f'{first_wall.footer_depth:.0f}"'))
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
        self.stud_combo.set_active(self._find_combo_index(
            self.stud_combo, f'{int(first_wall.stud_spacing)}"'))
        self.insulation_combo.set_active(
            self._find_combo_index(
                self.insulation_combo,
                first_wall.insulation_type))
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
            self.radius_spin.set_value(first_wall.arc_radius)
            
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
                    
                    self.sagitta_spin.set_value(sagitta)
        else:
            self.radius_spin.set_value(0)
            self.sagitta_spin.set_value(0)
        
        self._update_arc_length_display()

        # Done syncing, let change handlers run again
        self._block_updates = False


class TextPropertiesWidget(Gtk.Box):
    def __init__(self):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        self.current_texts = []  # Changed to list to support multi-editing
        self._block_updates = False

        # Geometry
        frame = Gtk.Frame(label="Text Properties")
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        box.set_margin_top(6)
        box.set_margin_bottom(6)
        box.set_margin_start(6)
        box.set_margin_end(6)
        frame.set_child(box)
        self.append(frame)

        # Text Style Preset picker + Save/Delete
        style_preset_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        style_preset_row.append(Gtk.Label(label="Style:"))
        self._style_ids: list[str] = [""]
        self.style_combo = Gtk.ComboBoxText()
        self.style_combo.set_hexpand(True)
        self.style_combo.connect("changed", self.on_style_preset_changed)
        style_preset_row.append(self.style_combo)

        self.save_style_btn = Gtk.MenuButton(label="Save")
        self.save_style_btn.set_tooltip_text("Save current formatting as a reusable text style")
        save_pop = Gtk.Popover()
        save_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        save_box.set_margin_start(8)
        save_box.set_margin_end(8)
        save_box.set_margin_top(8)
        save_box.set_margin_bottom(8)
        self._save_style_entry = Gtk.Entry()
        self._save_style_entry.set_placeholder_text("Style name...")
        self._save_style_entry.connect("activate", lambda _e: self._commit_save_style(save_pop))
        save_box.append(self._save_style_entry)
        confirm_btn = Gtk.Button(label="Save Style")
        confirm_btn.add_css_class("suggested-action")
        confirm_btn.connect("clicked", lambda _b: self._commit_save_style(save_pop))
        save_box.append(confirm_btn)
        save_pop.set_child(save_box)
        self.save_style_btn.set_popover(save_pop)
        style_preset_row.append(self.save_style_btn)

        self.delete_style_btn = Gtk.Button(label="×")
        self.delete_style_btn.set_tooltip_text("Delete selected custom text style")
        self.delete_style_btn.set_sensitive(False)
        self.delete_style_btn.connect("clicked", self.on_delete_style_clicked)
        style_preset_row.append(self.delete_style_btn)
        box.append(style_preset_row)
        self._refresh_style_presets()

        # Content
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        row.append(Gtk.Label(label="Content:"))
        self.content_entry = Gtk.Entry()
        self.content_entry.connect("changed", self.on_content_changed)
        row.append(self.content_entry)
        box.append(row)

        # Font Size
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        row.append(Gtk.Label(label="Font Size:"))
        self.size_spin = Gtk.SpinButton.new_with_range(6, 72, 1)
        self.size_spin.connect("value-changed", self.on_size_changed)
        row.append(self.size_spin)
        box.append(row)

        # Font Family
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        row.append(Gtk.Label(label="Font:"))
        self.font_combo = Gtk.ComboBoxText()
        for font in [
            "Sans",
            "Serif",
            "Monospace",
            "Arial",
            "Times New Roman",
                "Courier New"]:
            self.font_combo.append_text(font)
        self.font_combo.connect("changed", self.on_font_changed)
        row.append(self.font_combo)
        box.append(row)

        # Color
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        row.append(Gtk.Label(label="Color:"))
        self.color_button = Gtk.ColorButton()
        self.color_button.connect("color-set", self.on_color_changed)
        row.append(self.color_button)
        box.append(row)

        # Rotation
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        row.append(Gtk.Label(label="Rotation (°):"))
        self.rotation_spin = Gtk.SpinButton.new_with_range(-180, 180, 1)
        self.rotation_spin.connect("value-changed", self.on_rotation_changed)
        row.append(self.rotation_spin)
        box.append(row)

        # Styles
        style_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self.bold_check = Gtk.CheckButton(label="Bold")
        self.bold_check.connect("toggled", self.on_style_toggled)
        style_box.append(self.bold_check)

        self.italic_check = Gtk.CheckButton(label="Italic")
        self.italic_check.connect("toggled", self.on_style_toggled)
        style_box.append(self.italic_check)

        self.underline_check = Gtk.CheckButton(label="Underline")
        self.underline_check.connect("toggled", self.on_style_toggled)
        style_box.append(self.underline_check)

        box.append(style_box)

    def _refresh_style_presets(self, select_id: str | None = None) -> None:
        from ..geometry.text_styles import load_text_styles

        was_blocked = self._block_updates
        self._block_updates = True
        try:
            presets = load_text_styles()
            self.style_combo.remove_all()
            self.style_combo.append_text("Custom")
            self._style_ids = [""]
            active_idx = 0
            for idx, preset in enumerate(presets, start=1):
                suffix = "" if preset.builtin else " ★"
                self.style_combo.append_text(f"{preset.name}{suffix}")
                self._style_ids.append(preset.style_id)
                if select_id and preset.style_id == select_id:
                    active_idx = idx
            self.style_combo.set_active(active_idx)
            self._update_delete_style_sensitivity()
        finally:
            self._block_updates = was_blocked

    def _update_delete_style_sensitivity(self) -> None:
        from ..geometry.text_styles import get_text_style

        idx = self.style_combo.get_active()
        if 0 < idx < len(self._style_ids):
            preset = get_text_style(self._style_ids[idx])
            self.delete_style_btn.set_sensitive(preset is not None and not preset.builtin)
        else:
            self.delete_style_btn.set_sensitive(False)

    def on_style_preset_changed(self, combo):
        if self._block_updates:
            return
        idx = combo.get_active()
        self._update_delete_style_sensitivity()
        if idx <= 0 or idx >= len(self._style_ids):
            for text in self.current_texts:
                text.style_id = ""
            return
        from ..geometry.text_styles import apply_text_style, get_text_style

        preset = get_text_style(self._style_ids[idx])
        if preset is None:
            return
        canvas = getattr(self, "canvas", None)
        if canvas is not None:
            canvas.active_text_style_id = preset.style_id
        for text in self.current_texts:
            apply_text_style(text, preset)
        if self.current_texts:
            self.set_text(self.current_texts)
            self.emit_property_changed()

    def _commit_save_style(self, popover: Gtk.Popover) -> None:
        from ..geometry.text_styles import TextStylePreset, save_user_text_style

        name = self._save_style_entry.get_text().strip()
        if not name:
            return
        rgba = self.color_button.get_rgba()
        saved = save_user_text_style(
            TextStylePreset(
                style_id="",
                name=name,
                font_family=self.font_combo.get_active_text() or "Sans",
                font_size=float(self.size_spin.get_value()),
                bold=bool(self.bold_check.get_active()),
                italic=bool(self.italic_check.get_active()),
                underline=bool(self.underline_check.get_active()),
                color=(float(rgba.red), float(rgba.green), float(rgba.blue)),
            )
        )
        self._save_style_entry.set_text("")
        popover.popdown()
        for text in self.current_texts:
            text.style_id = saved.style_id
        canvas = getattr(self, "canvas", None)
        if canvas is not None:
            canvas.active_text_style_id = saved.style_id
        self._refresh_style_presets(select_id=saved.style_id)
        if self.current_texts:
            self.emit_property_changed()

    def on_delete_style_clicked(self, _button: Gtk.Button) -> None:
        from ..geometry.text_styles import delete_user_text_style

        idx = self.style_combo.get_active()
        if idx <= 0 or idx >= len(self._style_ids):
            return
        style_id = self._style_ids[idx]
        if delete_user_text_style(style_id):
            for text in self.current_texts:
                if getattr(text, "style_id", "") == style_id:
                    text.style_id = ""
            self._refresh_style_presets(select_id="")
            self.emit_property_changed()

    def on_content_changed(self, entry):
        if self._block_updates or not self.current_texts:
            return
        for text in self.current_texts:
            text.content = entry.get_text()
        self.emit_property_changed()

    def on_size_changed(self, spin):
        if self._block_updates or not self.current_texts:
            return
        for text in self.current_texts:
            text.font_size = spin.get_value()
        self.emit_property_changed()

    def on_font_changed(self, combo):
        if self._block_updates or not self.current_texts:
            return
        font_family = combo.get_active_text()
        for text in self.current_texts:
            text.font_family = font_family
        self.emit_property_changed()

    def on_rotation_changed(self, spin):
        if self._block_updates or not self.current_texts:
            return
        rotation = spin.get_value()
        for text in self.current_texts:
            text.rotation = rotation
        self.emit_property_changed()

    def on_color_changed(self, color_button):
        if self._block_updates or not self.current_texts:
            return
        rgba = color_button.get_rgba()
        # Convert RGBA to RGB tuple (0.0-1.0 range)
        color = (rgba.red, rgba.green, rgba.blue)
        for text in self.current_texts:
            text.color = color
        self.emit_property_changed()

    def on_style_toggled(self, check):
        if self._block_updates or not self.current_texts:
            return
        bold = self.bold_check.get_active()
        italic = self.italic_check.get_active()
        underline = self.underline_check.get_active()
        for text in self.current_texts:
            text.bold = bold
            text.italic = italic
            text.underline = underline
        self.emit_property_changed()

    def emit_property_changed(self):
        _notify_canvas_changed(getattr(self, "canvas", None))

    def set_text(self, text_objs):
        """Set text properties. Accepts either a single text object or a list of text objects."""
        self._block_updates = True

        # Normalize to list
        if not isinstance(text_objs, list):
            text_objs = [text_objs]

        self.current_texts = text_objs

        if not text_objs:
            self._block_updates = False
            return

        # Use first text as reference for displaying values
        first_text = text_objs[0]

        # Sync style dropdown
        first_style = str(getattr(first_text, "style_id", "") or "")
        all_same_style = all(
            str(getattr(t, "style_id", "") or "") == first_style for t in text_objs
        )
        self._refresh_style_presets(select_id=first_style if all_same_style else "")

        # For multi-selection, check if all values are the same
        # If not, show placeholder or first value

        # Content - show first text's content (or could show "<Multiple>" if
        # different)
        all_same_content = all(
            t.content == first_text.content for t in text_objs)
        if all_same_content:
            self.content_entry.set_text(first_text.content)
        else:
            self.content_entry.set_text("<Multiple>")

        # Font Size
        all_same_size = all(
            t.font_size == first_text.font_size for t in text_objs)
        if all_same_size:
            self.size_spin.set_value(first_text.font_size)
        else:
            self.size_spin.set_value(first_text.font_size)  # Show first value

        # Font Family
        all_same_font = all(
            t.font_family == first_text.font_family for t in text_objs)
        idx = 0
        model = self.font_combo.get_model()
        for i, row in enumerate(model):
            if row[0] == first_text.font_family:
                idx = i
                break
        self.font_combo.set_active(idx)

        # Color
        color = getattr(first_text, 'color', (0.0, 0.0, 0.0))
        from gi.repository import Gdk
        rgba = Gdk.RGBA()
        rgba.red, rgba.green, rgba.blue, rgba.alpha = color[0], color[1], color[2], 1.0
        self.color_button.set_rgba(rgba)

        # Rotation
        all_same_rotation = all(
            t.rotation == first_text.rotation for t in text_objs)
        if all_same_rotation:
            self.rotation_spin.set_value(first_text.rotation)
        else:
            self.rotation_spin.set_value(
                first_text.rotation)  # Show first value

        # Styles
        all_same_bold = all(t.bold == first_text.bold for t in text_objs)
        all_same_italic = all(t.italic == first_text.italic for t in text_objs)
        all_same_underline = all(
            t.underline == first_text.underline for t in text_objs)

        self.bold_check.set_active(first_text.bold)
        self.italic_check.set_active(first_text.italic)
        self.underline_check.set_active(first_text.underline)

        # Note: For checkboxes, GTK4 doesn't have an "inconsistent" state by default
        # We show the first item's value for now

        self._block_updates = False


class DimensionPropertiesWidget(Gtk.Box):
    def __init__(self):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        self.current_dimension = None
        self._block_updates = False

        # Properties frame
        frame = Gtk.Frame(label="Dimension Properties")
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        box.set_margin_top(6)
        box.set_margin_bottom(6)
        box.set_margin_start(6)
        box.set_margin_end(6)
        frame.set_child(box)
        self.append(frame)

        # Measurement display (read-only)
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        row.append(Gtk.Label(label="Measurement:"))
        self.measurement_label = Gtk.Label(label="0' 0\"")
        self.measurement_label.set_halign(Gtk.Align.START)
        row.append(self.measurement_label)
        box.append(row)

        # Text Size
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        row.append(Gtk.Label(label="Text Size:"))
        self.text_size_spin = Gtk.SpinButton.new_with_range(6, 72, 1)
        self.text_size_spin.connect("value-changed", self.on_text_size_changed)
        row.append(self.text_size_spin)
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

        # Radial vs Diameter selector (shown for radial/diameter dimensions)
        self.dim_type_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self.dim_type_row.append(Gtk.Label(label="Type:"))
        self.dim_type_combo = Gtk.ComboBoxText()
        self.dim_type_combo.append_text("Radius (R)")
        self.dim_type_combo.append_text("Diameter (\u00d8)")
        self.dim_type_combo.connect("changed", self.on_dim_type_changed)
        self.dim_type_row.append(self.dim_type_combo)
        self.dim_type_row.set_visible(False)
        box.append(self.dim_type_row)

        # Show Arrows
        self.show_arrows_check = Gtk.CheckButton(label="Show Arrows")
        self.show_arrows_check.connect("toggled", self.on_show_arrows_toggled)
        box.append(self.show_arrows_check)

        # Associative live-update toggle + link status
        self.associative_check = Gtk.CheckButton(label="Associative (Auto-Update)")
        self.associative_check.set_tooltip_text(
            "Automatically update this dimension when its linked wall, circle, or arc changes"
        )
        self.associative_check.connect("toggled", self.on_associative_toggled)
        box.append(self.associative_check)

        self.assoc_status_label = Gtk.Label(label="Unlinked")
        self.assoc_status_label.set_xalign(0.0)
        self.assoc_status_label.add_css_class("dim-label")
        box.append(self.assoc_status_label)

    def _refresh_assoc_status(self, dimension) -> None:
        target_id = str(getattr(dimension, "target_id", "") or "")
        target_type = str(getattr(dimension, "target_type", "") or "")
        if target_id and target_type:
            state = "linked" if getattr(dimension, "associative", False) else "frozen"
            self.assoc_status_label.set_text(f"{state.title()}: {target_type.title()}")
        else:
            self.assoc_status_label.set_text("Unlinked (manual)")

    def on_dim_type_changed(self, combo) -> None:
        if self._block_updates or not self.current_dimension:
            return
        idx = combo.get_active()
        self.current_dimension.dimension_type = "diameter" if idx == 1 else "radial"
        self.set_dimension(self.current_dimension)
        self.emit_property_changed()

    def on_associative_toggled(self, check) -> None:
        if self._block_updates or not self.current_dimension:
            return
        enable = bool(check.get_active())
        dim = self.current_dimension
        dim.associative = enable
        canvas = getattr(self, "canvas", None)
        if enable and not getattr(dim, "target_id", "") and canvas is not None:
            from ..geometry.annotations import find_wall_endpoint_link, normalize_dimension_type

            if normalize_dimension_type(getattr(dim, "dimension_type", "linear")) == "linear":
                link = find_wall_endpoint_link(canvas, dim.start, dim.end)
                if link is not None:
                    dim.target_type = "wall"
                    dim.target_id = link[0]
                    dim.target_side = link[1]
        self._refresh_assoc_status(dim)
        self.emit_property_changed()

    def on_text_size_changed(self, spin):
        if self._block_updates or not self.current_dimension:
            return
        self.current_dimension.text_size = spin.get_value()
        self.emit_property_changed()

    def on_line_style_changed(self, combo):
        if self._block_updates or not self.current_dimension:
            return
        self.current_dimension.line_style = combo.get_active_text()
        self.emit_property_changed()

    def on_color_changed(self, color_button):
        if self._block_updates or not self.current_dimension:
            return
        rgba = color_button.get_rgba()
        color = (rgba.red, rgba.green, rgba.blue)
        self.current_dimension.color = color
        self.emit_property_changed()

    def on_show_arrows_toggled(self, check):
        if self._block_updates or not self.current_dimension:
            return
        self.current_dimension.show_arrows = check.get_active()
        self.emit_property_changed()

    def emit_property_changed(self):
        _notify_canvas_changed(getattr(self, "canvas", None))

    def set_dimension(self, dimension):
        """Set dimension to edit"""
        self._block_updates = True
        self.current_dimension = dimension

        if not dimension:
            self._block_updates = False
            return

        # Calculate and display measurement (supports linear, radial R, diameter Ø)
        from ..geometry.annotations import format_dimension_label, normalize_dimension_type

        converter = getattr(getattr(self, "canvas", None), "converter", None)
        measurement_str = format_dimension_label(dimension, converter)
        self.measurement_label.set_text(measurement_str)

        dim_type = normalize_dimension_type(getattr(dimension, "dimension_type", "linear"))
        is_radial = dim_type in ("radial", "diameter")
        self.dim_type_row.set_visible(is_radial)
        if is_radial:
            self.dim_type_combo.set_active(1 if dim_type == "diameter" else 0)

        # Text size
        self.text_size_spin.set_value(dimension.text_size)

        # Line style
        if dimension.line_style == "solid":
            self.line_style_combo.set_active(0)
        else:
            self.line_style_combo.set_active(1)

        # Color
        color = getattr(dimension, 'color', (0.0, 0.0, 0.0))
        from gi.repository import Gdk
        rgba = Gdk.RGBA()
        rgba.red, rgba.green, rgba.blue, rgba.alpha = color[0], color[1], color[2], 1.0
        self.color_button.set_rgba(rgba)

        # Show arrows
        self.show_arrows_check.set_active(dimension.show_arrows)

        # Associative state
        self.associative_check.set_active(bool(getattr(dimension, "associative", False)))
        self._refresh_assoc_status(dimension)

        self._block_updates = False


class DimensionChainPropertiesWidget(Gtk.Box):
    def __init__(self, canvas=None):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        self.canvas = canvas
        self.current_chain = None
        self._block_updates = False

        frame = Gtk.Frame(label="Dimension Chain Properties")
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        box.set_margin_top(6)
        box.set_margin_bottom(6)
        box.set_margin_start(6)
        box.set_margin_end(6)
        frame.set_child(box)
        self.append(frame)

        # Segments & Measurement display
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        row.append(Gtk.Label(label="Segments:"))
        self.segments_label = Gtk.Label(label="0 segments")
        self.segments_label.set_halign(Gtk.Align.START)
        row.append(self.segments_label)
        box.append(row)

        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        row.append(Gtk.Label(label="Total Length:"))
        self.measurement_label = Gtk.Label(label="0' 0\"")
        self.measurement_label.set_halign(Gtk.Align.START)
        row.append(self.measurement_label)
        box.append(row)

        # Text Size
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        row.append(Gtk.Label(label="Text Size:"))
        self.text_size_spin = Gtk.SpinButton.new_with_range(6, 72, 1)
        self.text_size_spin.connect("value-changed", self.on_text_size_changed)
        row.append(self.text_size_spin)
        box.append(row)

        # Arrow / Tick Style
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        row.append(Gtk.Label(label="Mark Style:"))
        self.arrow_style_combo = Gtk.ComboBoxText()
        self.arrow_style_combo.append("architectural_tick", "Architectural Tick (45°)")
        self.arrow_style_combo.append("arrow", "Arrows")
        self.arrow_style_combo.connect("changed", self.on_arrow_style_changed)
        row.append(self.arrow_style_combo)
        box.append(row)

        # Line Style
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        row.append(Gtk.Label(label="Line Style:"))
        self.line_style_combo = Gtk.ComboBoxText()
        self.line_style_combo.append("solid", "Solid")
        self.line_style_combo.append("dashed", "Dashed")
        self.line_style_combo.connect("changed", self.on_line_style_changed)
        row.append(self.line_style_combo)
        box.append(row)

        # Summary Dimension toggle
        self.summary_check = Gtk.CheckButton(label="Summary Dimension")
        self.summary_check.connect("toggled", self.on_summary_toggled)
        box.append(self.summary_check)

        # Summary Offset
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        row.append(Gtk.Label(label="Summary Offset:"))
        self.summary_offset_spin = Gtk.SpinButton.new_with_range(6, 120, 1)
        self.summary_offset_spin.connect("value-changed", self.on_summary_offset_changed)
        row.append(self.summary_offset_spin)
        box.append(row)

        # Offset
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        row.append(Gtk.Label(label="Offset:"))
        self.offset_spin = Gtk.SpinButton.new_with_range(-240, 240, 1)
        self.offset_spin.connect("value-changed", self.on_offset_changed)
        row.append(self.offset_spin)
        box.append(row)

        # Color
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        row.append(Gtk.Label(label="Color:"))
        self.color_button = Gtk.ColorButton()
        self.color_button.connect("color-set", self.on_color_changed)
        row.append(self.color_button)
        box.append(row)

    def on_offset_changed(self, spin):
        if self._block_updates or not self.current_chain:
            return
        self.current_chain.offset = spin.get_value()
        self.emit_property_changed()

    def on_text_size_changed(self, spin):
        if self._block_updates or not self.current_chain:
            return
        self.current_chain.text_size = spin.get_value()
        self.emit_property_changed()

    def on_arrow_style_changed(self, combo):
        if self._block_updates or not self.current_chain:
            return
        self.current_chain.arrow_style = combo.get_active_id() or "architectural_tick"
        self.emit_property_changed()

    def on_line_style_changed(self, combo):
        if self._block_updates or not self.current_chain:
            return
        self.current_chain.line_style = combo.get_active_id() or "solid"
        self.emit_property_changed()

    def on_summary_toggled(self, check):
        if self._block_updates or not self.current_chain:
            return
        self.current_chain.summary_dimension = check.get_active()
        self.emit_property_changed()

    def on_summary_offset_changed(self, spin):
        if self._block_updates or not self.current_chain:
            return
        self.current_chain.summary_offset = spin.get_value()
        self.emit_property_changed()

    def on_color_changed(self, color_button):
        if self._block_updates or not self.current_chain:
            return
        rgba = color_button.get_rgba()
        self.current_chain.color = (rgba.red, rgba.green, rgba.blue)
        self.emit_property_changed()

    def emit_property_changed(self):
        if hasattr(self, "canvas") and self.canvas:
            self.canvas.save_state()
            _notify_canvas_changed(self.canvas)

    def set_chain(self, chain):
        self._block_updates = True
        self.current_chain = chain
        if not chain:
            self._block_updates = False
            return

        pts = getattr(chain, "points", [])
        seg_count = max(0, len(pts) - 1)
        self.segments_label.set_text(f"{seg_count} segment{'s' if seg_count != 1 else ''}")

        total_l = getattr(chain, "total_length", 0.0)
        if hasattr(self, "canvas") and hasattr(self.canvas, "converter"):
            measurement_str = self.canvas.converter.format_measurement(total_l, use_fraction=False)
        else:
            measurement_str = f"{total_l:.2f}\""
        self.measurement_label.set_text(measurement_str)

        self.offset_spin.set_value(getattr(chain, "offset", 18.0))
        self.text_size_spin.set_value(getattr(chain, "text_size", 12.0))
        self.arrow_style_combo.set_active_id(getattr(chain, "arrow_style", "architectural_tick"))
        self.line_style_combo.set_active_id(getattr(chain, "line_style", "solid"))
        self.summary_check.set_active(getattr(chain, "summary_dimension", True))
        self.summary_offset_spin.set_value(getattr(chain, "summary_offset", 16.0))

        color = getattr(chain, "color", (0.0, 0.0, 0.0))
        from gi.repository import Gdk
        rgba = Gdk.RGBA()
        rgba.red, rgba.green, rgba.blue, rgba.alpha = color[0], color[1], color[2], 1.0
        self.color_button.set_rgba(rgba)

        self._block_updates = False


class LeaderCalloutPropertiesWidget(Gtk.Box):
    def __init__(self, canvas=None):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        self.canvas = canvas
        self.current_leader = None
        self._block_updates = False

        frame = Gtk.Frame(label="Leader Callout Properties")
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        box.set_margin_top(6)
        box.set_margin_bottom(6)
        box.set_margin_start(6)
        box.set_margin_end(6)
        frame.set_child(box)
        self.append(frame)

        # Note Text
        lbl = Gtk.Label(label="Note Text:")
        lbl.set_halign(Gtk.Align.START)
        box.append(lbl)

        scrolled = Gtk.ScrolledWindow()
        scrolled.set_min_content_height(80)
        self.text_view = Gtk.TextView()
        self.text_view.set_wrap_mode(Gtk.WrapMode.WORD)
        self.text_buffer = self.text_view.get_buffer()
        self.text_buffer.connect("changed", self.on_text_changed)
        scrolled.set_child(self.text_view)
        box.append(scrolled)

        # Text Size
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        row.append(Gtk.Label(label="Text Size:"))
        self.text_size_spin = Gtk.SpinButton.new_with_range(6, 72, 1)
        self.text_size_spin.connect("value-changed", self.on_text_size_changed)
        row.append(self.text_size_spin)
        box.append(row)

        # Arrow Type
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        row.append(Gtk.Label(label="Arrow Type:"))
        self.arrow_type_combo = Gtk.ComboBoxText()
        self.arrow_type_combo.append("arrow", "Filled Arrow")
        self.arrow_type_combo.append("dot", "Dot")
        self.arrow_type_combo.append("slash", "45° Slash")
        self.arrow_type_combo.append("open_arrow", "Open Arrow")
        self.arrow_type_combo.connect("changed", self.on_arrow_type_changed)
        row.append(self.arrow_type_combo)
        box.append(row)

        # Border Box
        self.border_box_check = Gtk.CheckButton(label="Enclose in Border Box")
        self.border_box_check.connect("toggled", self.on_border_box_toggled)
        box.append(self.border_box_check)

        # Line Style
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        row.append(Gtk.Label(label="Line Style:"))
        self.line_style_combo = Gtk.ComboBoxText()
        self.line_style_combo.append("solid", "Solid")
        self.line_style_combo.append("dashed", "Dashed")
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

    def on_text_changed(self, buffer):
        if self._block_updates or not self.current_leader:
            return
        start = buffer.get_start_iter()
        end = buffer.get_end_iter()
        self.current_leader.text = buffer.get_text(start, end, False)
        self.emit_property_changed()

    def on_text_size_changed(self, spin):
        if self._block_updates or not self.current_leader:
            return
        self.current_leader.text_size = spin.get_value()
        self.emit_property_changed()

    def on_arrow_type_changed(self, combo):
        if self._block_updates or not self.current_leader:
            return
        self.current_leader.arrow_type = combo.get_active_id() or "arrow"
        self.emit_property_changed()

    def on_border_box_toggled(self, check):
        if self._block_updates or not self.current_leader:
            return
        self.current_leader.box_border = check.get_active()
        self.emit_property_changed()

    def on_line_style_changed(self, combo):
        if self._block_updates or not self.current_leader:
            return
        self.current_leader.line_style = combo.get_active_id() or "solid"
        self.emit_property_changed()

    def on_color_changed(self, color_button):
        if self._block_updates or not self.current_leader:
            return
        rgba = color_button.get_rgba()
        self.current_leader.color = (rgba.red, rgba.green, rgba.blue)
        self.emit_property_changed()

    def emit_property_changed(self):
        _notify_canvas_changed(getattr(self, "canvas", None))

    def set_leader(self, leader):
        self._block_updates = True
        self.current_leader = leader
        if not leader:
            self._block_updates = False
            return

        self.text_buffer.set_text(getattr(leader, "text", ""))
        self.text_size_spin.set_value(getattr(leader, "text_size", 12.0))
        self.arrow_type_combo.set_active_id(getattr(leader, "arrow_type", "arrow"))
        self.border_box_check.set_active(getattr(leader, "box_border", False))
        self.line_style_combo.set_active_id(getattr(leader, "line_style", "solid"))

        color = getattr(leader, "color", (0.0, 0.0, 0.0))
        from gi.repository import Gdk
        rgba = Gdk.RGBA()
        rgba.red, rgba.green, rgba.blue, rgba.alpha = color[0], color[1], color[2], 1.0
        self.color_button.set_rgba(rgba)

        self._block_updates = False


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

    def on_type_changed(self, combo):
        if self._block_updates or not self.current_doors:
            return
        door_type = combo.get_active_text()
        if door_type:
            for wall, door, ratio in self.current_doors:
                door.door_type = door_type
        self._update_pocket_width_label()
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

        self._update_pocket_width_label()
        self._block_updates = False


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

        # Radius (displayed in inches)
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        row.append(Gtk.Label(label="Radius:"))
        self.radius_spin = Gtk.SpinButton.new_with_range(1, 10000, 1)
        self.radius_spin.set_digits(2)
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
        radius = spin.get_value()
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
        self.radius_spin.set_value(first.radius)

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
        row.append(Gtk.Label(label="Radius:"))
        self.radius_spin = Gtk.SpinButton.new_with_range(1, 10000, 1)
        self.radius_spin.set_digits(2)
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
        radius = spin.get_value()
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
        self.radius_spin.set_value(first.radius)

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
        for t in ["undefined", "living", "bedroom", "bathroom", "kitchen", "dining", "office", "garage", "storage"]:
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

        # Floor Pattern
        pattern_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        pattern_row.append(Gtk.Label(label="Pattern:"))
        self.pattern_combo = Gtk.ComboBoxText()
        for pid, plabel in FLOOR_PATTERNS:
            self.pattern_combo.append(pid, plabel)
        self.pattern_combo.set_active_id("none")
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
        for pid, plabel in BASEBOARD_PROFILES:
            self.room_baseboard_profile_combo.append(pid, plabel)
        self.room_baseboard_profile_combo.set_active_id("colonial")
        self.room_baseboard_profile_combo.set_hexpand(True)
        room_bb_row.append(self.room_baseboard_profile_combo)
        room_trim_box.append(room_bb_row)

        room_crown_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        room_crown_row.append(Gtk.Label(label="Crown:"))
        self.room_crown_combo = Gtk.ComboBoxText()
        for cid, clabel in CROWN_PROFILES:
            self.room_crown_combo.append(cid, clabel)
        self.room_crown_combo.set_active_id("none")
        self.room_crown_combo.set_hexpand(True)
        room_crown_row.append(self.room_crown_combo)
        room_trim_box.append(room_crown_row)

        room_rail_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        room_rail_row.append(Gtk.Label(label="Chair Rail:"))
        self.room_chair_rail_combo = Gtk.ComboBoxText()
        for rid, rlabel in CHAIR_RAIL_PROFILES:
            self.room_chair_rail_combo.append(rid, rlabel)
        self.room_chair_rail_combo.set_active_id("none")
        self.room_chair_rail_combo.set_hexpand(True)
        room_rail_row.append(self.room_chair_rail_combo)
        room_trim_box.append(room_rail_row)

        self.apply_room_moldings_btn = Gtk.Button(label="Apply to Room Walls")
        self.apply_room_moldings_btn.set_tooltip_text(
            "Apply selected baseboard, crown, and chair rail to unlocked interior walls of room"
        )
        room_trim_box.append(self.apply_room_moldings_btn)

        # Frame - Foundation/Slab Properties
        slab_frame = Gtk.Frame(label="Foundation (Slab)")
        slab_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        slab_box.set_margin_top(6)
        slab_box.set_margin_bottom(6)
        slab_box.set_margin_start(6)
        slab_box.set_margin_end(6)
        slab_frame.set_child(slab_box)
        self.append(slab_frame)

        # Use as Slab checkbox
        self.slab_check = Gtk.CheckButton(label="Use as Slab")
        slab_box.append(self.slab_check)

        # Thickness
        thickness_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        thickness_row.append(Gtk.Label(label="Thickness:"))
        self.thickness_combo = Gtk.ComboBoxText()
        for t in ['4"', '6"', '8"']:
            self.thickness_combo.append_text(t)
        self.thickness_combo.set_active(0)
        thickness_row.append(self.thickness_combo)
        slab_box.append(thickness_row)

        # Reinforcement
        reinforce_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        reinforce_row.append(Gtk.Label(label="Reinforcement:"))
        self.reinforce_combo = Gtk.ComboBoxText()
        for r in ["wire_mesh", "rebar_grid", "fiber"]:
            self.reinforce_combo.append_text(r)
        self.reinforce_combo.set_active(0)
        reinforce_row.append(self.reinforce_combo)
        slab_box.append(reinforce_row)

        # Edge Type
        edge_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        edge_row.append(Gtk.Label(label="Edge Type:"))
        self.edge_combo = Gtk.ComboBoxText()
        for e in ["thickened", "monolithic", "floating"]:
            self.edge_combo.append_text(e)
        self.edge_combo.set_active(0)
        edge_row.append(self.edge_combo)
        slab_box.append(edge_row)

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
        self.slab_check.connect("toggled", self.on_slab_toggled)
        self.thickness_combo.connect("changed", self.on_thickness_changed)
        self.reinforce_combo.connect("changed", self.on_reinforce_changed)
        self.edge_combo.connect("changed", self.on_edge_changed)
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
        for room in self.current_rooms:
            room.room_type = room_type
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
        text = combo.get_active_text().strip('"')
        thickness = float(text)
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

        # Slab properties
        self.slab_check.set_active(getattr(first_room, 'is_slab', False))
        
        thickness_str = f'{int(getattr(first_room, "slab_thickness", 4.0))}"'
        self.thickness_combo.set_active(self._find_combo_index(self.thickness_combo, thickness_str))
        
        self.reinforce_combo.set_active(self._find_combo_index(
            self.reinforce_combo, getattr(first_room, 'slab_reinforcement', 'wire_mesh')))
        
        self.edge_combo.set_active(self._find_combo_index(
            self.edge_combo, getattr(first_room, 'slab_edge_type', 'thickened')))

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
        rail_row.append(Gtk.Label(label="Railing height (in):"))
        self.rail_height_spin = Gtk.SpinButton.new_with_range(24.0, 60.0, 1.0)
        self.rail_height_spin.set_value(36.0)
        self.rail_height_spin.set_hexpand(True)
        self.rail_height_spin.connect("value-changed", self.on_rail_height_changed)
        rail_row.append(self.rail_height_spin)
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

    def on_rail_height_changed(self, spin):
        if self._block_updates or not self.current_openings:
            return
        val = float(spin.get_value())
        for op in self.current_openings:
            op.rail_height = val
        self._commit_changes()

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
        self.rail_height_spin.set_value(rail_h)
        self.railing_check.set_sensitive(not ceil_only)
        self.rail_height_spin.set_sensitive((not ceil_only) and has_rail)
        total_sqin = sum(polygon_area(getattr(op, "points", [])) for op in openings)
        self.area_label.set_label(f"Area: {format_area_sqft(total_sqin / 144.0)}")
        self._block_updates = False


class FixturePropertiesWidget(Gtk.Box):
    """Widget for viewing and editing selected architectural Fixture(s), cabinetry & countertops."""

    __gsignals__ = {
        "property-changed": (GObject.SignalFlags.RUN_FIRST, None, ()),
    }

    def __init__(self):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        self.current_fixtures = []
        self.canvas = None
        self._block_updates = False

        # Symbol & Geometry frame
        frame = Gtk.Frame(label="Fixture / Cabinet Geometry")
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        box.set_margin_top(6)
        box.set_margin_bottom(6)
        box.set_margin_start(6)
        box.set_margin_end(6)
        frame.set_child(box)
        self.append(frame)

        def add_row(parent_box, label_text, widget, extra=None):
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
            lbl = Gtk.Label(label=label_text, xalign=0)
            lbl.set_hexpand(True)
            row.append(lbl)
            row.append(widget)
            if extra is not None:
                row.append(extra)
            parent_box.append(row)

        self.symbol_combo = Gtk.ComboBoxText()
        self.refresh_catalog_choices()
        self.symbol_combo.connect("changed", self.on_symbol_changed)
        add_row(box, "Symbol:", self.symbol_combo)

        def _bind_spin(spin, handler):
            spin.connect("value-changed", handler)
            spin.connect("activate", lambda s: s.update())
            fc = Gtk.EventControllerFocus()
            fc.connect("leave", lambda _c, s=spin: s.update())
            spin.add_controller(fc)

        self._aspect_ratio_wd = 1.0

        self.width_spin = Gtk.SpinButton.new_with_range(2.0, 240.0, 1.0)
        _bind_spin(self.width_spin, self.on_width_changed)
        add_row(box, "Width (in):", self.width_spin)

        self.depth_spin = Gtk.SpinButton.new_with_range(2.0, 120.0, 1.0)
        _bind_spin(self.depth_spin, self.on_depth_changed)
        add_row(box, "Depth (in):", self.depth_spin)

        self.aspect_lock_check = Gtk.CheckButton(label="Lock W/D Aspect Ratio")
        self.aspect_lock_check.connect("toggled", self._on_aspect_lock_toggled)
        box.append(self.aspect_lock_check)

        self.height_spin = Gtk.SpinButton.new_with_range(0.5, 120.0, 0.5)
        _bind_spin(self.height_spin, self.on_height_changed)
        add_row(box, "Height (in):", self.height_spin)

        self.elev_spin = Gtk.SpinButton.new_with_range(0.0, 120.0, 1.0)
        _bind_spin(self.elev_spin, self.on_elev_changed)
        add_row(box, "Elevation (in):", self.elev_spin)

        rot_btn = Gtk.Button(label="↻ 90°")
        rot_btn.connect("clicked", self.on_rotate_90_clicked)
        self.rot_spin = Gtk.SpinButton.new_with_range(0.0, 359.0, 15.0)
        self.rot_spin.set_wrap(True)
        _bind_spin(self.rot_spin, self.on_rot_changed)
        add_row(box, "Rotation (°):", self.rot_spin, extra=rot_btn)

        self.mount_combo = Gtk.ComboBoxText()
        for ms in MOUNT_SURFACES:
            self.mount_combo.append(ms, ms.title())
        self.mount_combo.connect("changed", self.on_mount_changed)
        add_row(box, "Mount Surface:", self.mount_combo)

        self.surface_status_lbl = Gtk.Label(label="Surface: Floor (0.0\")", xalign=0)
        self.surface_status_lbl.add_css_class("dim-label")
        box.append(self.surface_status_lbl)

        self.swing_combo = Gtk.ComboBoxText()
        for sw in ("left", "right", "double"):
            self.swing_combo.append(sw, sw.title())
        self.swing_combo.connect("changed", self.on_swing_changed)
        add_row(box, "Cabinet Swing:", self.swing_combo)

        self.imported_tools_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        reset_size_btn = Gtk.Button(label="Reset Native Size")
        reset_size_btn.connect("clicked", self._on_reset_native_size)
        self.imported_tools_box.append(reset_size_btn)
        box.append(self.imported_tools_box)

        # Materials & Finishes (Per-Part) frame
        mat_frame = Gtk.Frame(label="Materials & Finishes (Per-Part)")
        mat_outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        mat_outer.set_margin_top(6)
        mat_outer.set_margin_bottom(6)
        mat_outer.set_margin_start(6)
        mat_outer.set_margin_end(6)
        mat_frame.set_child(mat_outer)
        self.append(mat_frame)

        mat_actions = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        import_mat_btn = Gtk.Button(label="Import Material...")
        import_mat_btn.connect("clicked", self._on_import_material_clicked)
        mat_actions.append(import_mat_btn)
        reset_mats_btn = Gtk.Button(label="Reset Finishes")
        reset_mats_btn.connect("clicked", self._reset_all_overrides)
        mat_actions.append(reset_mats_btn)
        mat_outer.append(mat_actions)

        self.mat_slots_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        mat_outer.append(self.mat_slots_box)

        # Countertop frame
        ct_frame = Gtk.Frame(label="Countertop")
        self.ct_frame = ct_frame
        ct_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        ct_box.set_margin_top(6)
        ct_box.set_margin_bottom(6)
        ct_box.set_margin_start(6)
        ct_box.set_margin_end(6)
        ct_frame.set_child(ct_box)
        self.append(ct_frame)

        self.has_ct_check = Gtk.CheckButton(label="Has Countertop")
        self.has_ct_check.connect("toggled", self.on_ct_changed)
        ct_box.append(self.has_ct_check)

        self.ct_mat_combo = Gtk.ComboBoxText()
        for mat in COUNTERTOP_MATERIALS:
            self.ct_mat_combo.append(mat, mat.replace("_", " ").title())
        self.ct_mat_combo.connect("changed", self.on_ct_changed)
        add_row(ct_box, "Material:", self.ct_mat_combo)

        self.ct_overhang_spin = Gtk.SpinButton.new_with_range(0.0, 24.0, 0.5)
        self.ct_overhang_spin.connect("value-changed", self.on_ct_changed)
        add_row(ct_box, "Overhang (in):", self.ct_overhang_spin)

        self.ct_thick_spin = Gtk.SpinButton.new_with_range(0.5, 6.0, 0.25)
        self.ct_thick_spin.connect("value-changed", self.on_ct_changed)
        add_row(ct_box, "Thickness (in):", self.ct_thick_spin)

        self.backsplash_check = Gtk.CheckButton(label="Include 4\" Backsplash")
        self.backsplash_check.connect("toggled", self.on_ct_changed)
        ct_box.append(self.backsplash_check)

        # Custom Tile Shower frame
        shower_frame = Gtk.Frame(label="Custom Tile Shower")
        self.shower_frame = shower_frame
        sh_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        sh_box.set_margin_top(6)
        sh_box.set_margin_bottom(6)
        sh_box.set_margin_start(6)
        sh_box.set_margin_end(6)
        shower_frame.set_child(sh_box)
        shower_frame.set_visible(False)
        self.append(shower_frame)

        def _make_combo(choices):
            cb = Gtk.ComboBoxText()
            for cid, clabel in choices:
                cb.append(cid, clabel)
            cb.connect("changed", self.on_shower_specs_changed)
            return cb

        self.sh_walls_combo = _make_combo(SHOWER_TILED_WALL_CHOICES)
        add_row(sh_box, "Tiled Walls:", self.sh_walls_combo)

        self.sh_tile_h_spin = Gtk.SpinButton.new_with_range(36.0, 120.0, 1.0)
        _bind_spin(self.sh_tile_h_spin, self.on_shower_specs_changed)
        add_row(sh_box, "Tile Height (in):", self.sh_tile_h_spin)

        self.sh_tile_ceil_check = Gtk.CheckButton(label="Tile Ceiling")
        self.sh_tile_ceil_check.connect("toggled", self.on_shower_specs_changed)
        sh_box.append(self.sh_tile_ceil_check)

        self.sh_pan_combo = _make_combo(SHOWER_PAN_TYPES)
        add_row(sh_box, "Pan System:", self.sh_pan_combo)

        self.sh_wp_combo = _make_combo(SHOWER_WATERPROOFING_SYSTEMS)
        add_row(sh_box, "Waterproofing:", self.sh_wp_combo)

        self.sh_curb_combo = _make_combo(SHOWER_CURB_TYPES)
        add_row(sh_box, "Entry / Curb:", self.sh_curb_combo)

        self.sh_drain_combo = _make_combo(SHOWER_DRAIN_TYPES)
        add_row(sh_box, "Drain Type:", self.sh_drain_combo)

        self.sh_glass_combo = _make_combo(SHOWER_GLASS_ENCLOSURES)
        add_row(sh_box, "Glass Enclosure:", self.sh_glass_combo)

        self.sh_niche_spin = Gtk.SpinButton.new_with_range(0.0, 4.0, 1.0)
        self.sh_niche_spin.set_digits(0)
        _bind_spin(self.sh_niche_spin, self.on_shower_specs_changed)
        add_row(sh_box, "Recessed Niches:", self.sh_niche_spin)

        self.sh_bench_check = Gtk.CheckButton(label="Built-In Tiled Bench")
        self.sh_bench_check.connect("toggled", self.on_shower_specs_changed)
        sh_box.append(self.sh_bench_check)

        self.sh_wall_tile_combo = _make_combo(SHOWER_WALL_TILE_TYPES)
        add_row(sh_box, "Wall Tile:", self.sh_wall_tile_combo)

        self.sh_floor_tile_combo = _make_combo(SHOWER_FLOOR_TILE_TYPES)
        add_row(sh_box, "Floor Tile:", self.sh_floor_tile_combo)

    def _commit(self):
        if self.canvas:
            rooms = getattr(self.canvas, "rooms", [])
            for f in self.current_fixtures:
                resolve_fixture_surface(f, rooms)
            self._refresh_surface_label()
            if hasattr(self.canvas, "save_state"):
                self.canvas.save_state()
            if hasattr(self.canvas, "emit"):
                self.canvas.emit("content-changed")
            self.canvas.queue_draw()
        self.emit("property-changed")

    def _refresh_surface_label(self):
        if not self.current_fixtures:
            return
        first = self.current_fixtures[0]
        base_z = float(getattr(first, "base_elevation", 0.0) or 0.0)
        if base_z > 0.0:
            self.surface_status_lbl.set_label(
                f"Surface: Concrete Slab (+{base_z:.1f}\") | Top: {first.total_top_elevation:.1f}\""
            )
        else:
            self.surface_status_lbl.set_label(
                f"Surface: Floor (0.0\") | Top: {first.total_top_elevation:.1f}\""
            )

    def refresh_catalog_choices(self) -> None:
        """Repopulate ``symbol_combo`` and material slots after a catalog/material import."""
        was_blocked = self._block_updates
        self._block_updates = True
        try:
            active = self.symbol_combo.get_active_id()
            self.symbol_combo.remove_all()
            for sym, spec in FIXTURE_CATALOG.items():
                self.symbol_combo.append(sym, spec["label"])
            if active and active in FIXTURE_CATALOG:
                self.symbol_combo.set_active_id(active)
        finally:
            self._block_updates = was_blocked
        if self.current_fixtures:
            self._rebuild_material_slots()

    def _on_aspect_lock_toggled(self, check: Gtk.CheckButton) -> None:
        if check.get_active() and self.depth_spin.get_value() > 0.01:
            self._aspect_ratio_wd = float(self.width_spin.get_value()) / float(
                self.depth_spin.get_value()
            )

    def _on_reset_native_size(self, _btn: Gtk.Button) -> None:
        if not self.current_fixtures:
            return
        first = self.current_fixtures[0]
        spec = get_fixture_spec(first.symbol_type)
        native = spec.get("native_size_m")
        if isinstance(native, (list, tuple)) and len(native) >= 3:
            in_per_m = 1.0 / 0.0254
            w_in = max(2.0, round(float(native[0]) * in_per_m, 2))
            d_in = max(2.0, round(float(native[1]) * in_per_m, 2))
            h_in = max(0.5, round(float(native[2]) * in_per_m, 2))
        else:
            w_in = float(spec.get("width", first.width))
            d_in = float(spec.get("depth", first.depth))
            h_in = float(spec.get("height", first.height))
        self._block_updates = True
        try:
            self.width_spin.set_value(w_in)
            self.depth_spin.set_value(d_in)
            self.height_spin.set_value(h_in)
            self._aspect_ratio_wd = w_in / max(0.5, d_in)
        finally:
            self._block_updates = False
        for f in self.current_fixtures:
            f.width = w_in
            f.depth = d_in
            f.height = h_in
        self._commit()

    def _on_import_material_clicked(self, _btn: Gtk.Button) -> None:
        from .material_importer import MaterialImporterDialog

        root_win = self.get_root()
        parent = root_win if isinstance(root_win, Gtk.Window) else None
        dlg = MaterialImporterDialog(
            parent,
            on_imported=lambda _presets: self._rebuild_material_slots(),
        )
        dlg.present()

    def _resolve_slot_names(self, fx, spec: dict) -> list[str]:
        slots: list[str] = []
        for s in spec.get("recolor_slots") or []:
            name = str(s).strip()
            if name and name not in slots:
                slots.append(name)
        if not slots:
            cat = str(spec.get("category") or "")
            sym_low = str(fx.symbol_type).lower()
            if cat == "kitchen_cabinet" or any(
                k in sym_low for k in ("cabinet", "vanity", "pantry")
            ):
                slots.extend(["CabinetBody", "Doors", "Hardware"])
            elif cat in ("bathroom_plumbing", "plumbing"):
                slots.extend(["Body", "Trim", "Hardware"])
            elif cat in ("appliances", "kitchen_appliance"):
                slots.extend(["Body", "Trim", "Glass"])
            elif cat in ("lighting", "electrical"):
                slots.extend(["Body", "Shade", "Hardware"])
            else:
                slots.extend(["Body", "Trim", "Hardware"])
        if getattr(fx, "has_countertop", False):
            sym_low = str(fx.symbol_type).lower()
            ct_slot = (
                "CornerCountertop"
                if "corner" in sym_low and "cabinet" in sym_low
                else "RunCountertop"
            )
            if ct_slot not in slots:
                slots.append(ct_slot)
        overrides = getattr(fx, "material_overrides", None)
        if isinstance(overrides, dict):
            for k in overrides:
                if k and k not in slots:
                    slots.append(str(k))
        return slots[:6]

    def _rebuild_material_slots(self) -> None:
        while True:
            ch = self.mat_slots_box.get_first_child()
            if ch is None:
                break
            self.mat_slots_box.remove(ch)
        if not self.current_fixtures:
            return
        first = self.current_fixtures[0]
        spec = get_fixture_spec(first.symbol_type)
        slots = self._resolve_slot_names(first, spec)
        presets = get_all_materials()
        sorted_presets = sorted(
            presets.values(), key=lambda p: (p.category.lower(), p.name.lower())
        )
        overrides = getattr(first, "material_overrides", None) or {}
        base_col = getattr(first, "fill_color", None) or (0.85, 0.85, 0.85)

        for slot in slots:
            ov = overrides.get(slot, {}) if isinstance(overrides, dict) else {}
            if not isinstance(ov, dict):
                ov = {}

            slot_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
            hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
            lbl = Gtk.Label(label=slot, xalign=0.0)
            lbl.add_css_class("heading")
            lbl.set_hexpand(True)
            hdr.append(lbl)

            preset_combo = Gtk.ComboBoxText()
            preset_combo.append("", "(Default)")
            for p in sorted_presets:
                preset_combo.append(p.id, f"{p.name} ({p.category})")
            active_pid = str(ov.get("preset") or "")
            if not preset_combo.set_active_id(active_pid):
                preset_combo.set_active_id("")
            preset_combo.connect(
                "changed", lambda c, s=slot: self._apply_slot_preset(s, c)
            )
            hdr.append(preset_combo)

            reset_btn = Gtk.Button(label="↺")
            reset_btn.add_css_class("flat")
            reset_btn.set_tooltip_text(f"Reset {slot} material")
            reset_btn.connect("clicked", lambda _b, s=slot: self._reset_slot_override(s))
            hdr.append(reset_btn)
            slot_box.append(hdr)

            ctrl = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
            color_btn = Gtk.ColorButton()
            rgba = Gdk.RGBA()
            col_val = ov.get("color")
            if (
                isinstance(col_val, (list, tuple))
                and len(col_val) >= 3
            ):
                rgba.red, rgba.green, rgba.blue, rgba.alpha = (
                    float(col_val[0]),
                    float(col_val[1]),
                    float(col_val[2]),
                    1.0,
                )
                color_btn.set_rgba(rgba)
            elif isinstance(col_val, str) and rgba.parse(col_val):
                color_btn.set_rgba(rgba)
            else:
                rgba.red, rgba.green, rgba.blue, rgba.alpha = (
                    float(base_col[0]),
                    float(base_col[1]),
                    float(base_col[2]),
                    1.0,
                )
                color_btn.set_rgba(rgba)
            color_btn.connect(
                "color-set", lambda b, s=slot: self._apply_slot_color(s, b)
            )
            ctrl.append(color_btn)

            r_lbl = Gtk.Label(label="Rough:", xalign=0.0)
            r_lbl.add_css_class("dim-label")
            ctrl.append(r_lbl)

            r_spin = Gtk.SpinButton.new_with_range(0.05, 1.0, 0.05)
            r_spin.set_digits(2)
            r_val = ov.get("roughness")
            r_spin.set_value(float(r_val) if r_val is not None else 0.45)
            r_spin.connect(
                "value-changed", lambda sp, s=slot: self._apply_slot_roughness(s, sp)
            )
            ctrl.append(r_spin)
            slot_box.append(ctrl)
            self.mat_slots_box.append(slot_box)

    def _apply_slot_preset(self, slot: str, combo: Gtk.ComboBoxText) -> None:
        if self._block_updates or not self.current_fixtures:
            return
        pid = combo.get_active_id() or ""
        if not pid:
            self._reset_slot_override(slot)
            return
        presets = get_all_materials()
        p = presets.get(pid)
        if p is None:
            return
        entry: dict[str, object] = {
            "preset": p.id,
            "color": [float(c) for c in p.color_rgb],
            "roughness": float(p.roughness),
            "metallic": float(p.metallic),
            "style": p.style,
            "pattern_scale": float(p.pattern_scale),
        }
        if p.albedo_texture_path:
            entry["texture_path"] = p.albedo_texture_path
            entry["texture_id"] = f"mat_{p.id}"
        for f in self.current_fixtures:
            if not isinstance(getattr(f, "material_overrides", None), dict):
                f.material_overrides = {}
            f.material_overrides[slot] = dict(entry)
        self._block_updates = True
        try:
            self._rebuild_material_slots()
        finally:
            self._block_updates = False
        self._commit()

    def _apply_slot_color(self, slot: str, btn: Gtk.ColorButton) -> None:
        if self._block_updates or not self.current_fixtures:
            return
        rgba = btn.get_rgba()
        rgb = [
            round(float(rgba.red), 4),
            round(float(rgba.green), 4),
            round(float(rgba.blue), 4),
        ]
        for f in self.current_fixtures:
            if not isinstance(getattr(f, "material_overrides", None), dict):
                f.material_overrides = {}
            cur = dict(f.material_overrides.get(slot) or {})
            cur["color"] = rgb
            f.material_overrides[slot] = cur
        self._commit()

    def _apply_slot_roughness(self, slot: str, spin: Gtk.SpinButton) -> None:
        if self._block_updates or not self.current_fixtures:
            return
        rough = round(float(spin.get_value()), 2)
        for f in self.current_fixtures:
            if not isinstance(getattr(f, "material_overrides", None), dict):
                f.material_overrides = {}
            cur = dict(f.material_overrides.get(slot) or {})
            cur["roughness"] = rough
            f.material_overrides[slot] = cur
        self._commit()

    def _reset_slot_override(self, slot: str) -> None:
        if not self.current_fixtures:
            return
        for f in self.current_fixtures:
            ov = getattr(f, "material_overrides", None)
            if isinstance(ov, dict) and slot in ov:
                del ov[slot]
        self._block_updates = True
        try:
            self._rebuild_material_slots()
        finally:
            self._block_updates = False
        self._commit()

    def _reset_all_overrides(self, _btn: Gtk.Button) -> None:
        if not self.current_fixtures:
            return
        for f in self.current_fixtures:
            f.material_overrides = {}
        self._block_updates = True
        try:
            self._rebuild_material_slots()
        finally:
            self._block_updates = False
        self._commit()

    def on_symbol_changed(self, combo):
        if self._block_updates or not self.current_fixtures:
            return
        sym = combo.get_active_id()
        if not sym:
            return
        spec = get_fixture_spec(sym)
        for f in self.current_fixtures:
            f.symbol_type = sym
            f.category = spec["category"]
            if sym == "custom_tile_shower":
                f.shower_specs = normalize_shower_specs(getattr(f, "shower_specs", None))
        is_tile_shower = sym == "custom_tile_shower"
        self.shower_frame.set_visible(is_tile_shower)
        self.ct_frame.set_visible(not is_tile_shower)
        self._block_updates = True
        try:
            if is_tile_shower:
                self._sync_shower_widgets(self.current_fixtures[0])
            self._rebuild_material_slots()
        finally:
            self._block_updates = False
        self._commit()

    def _sync_shower_widgets(self, fx) -> None:
        ss = normalize_shower_specs(getattr(fx, "shower_specs", None))
        self.sh_walls_combo.set_active_id(str(ss["tiled_walls"]))
        self.sh_tile_h_spin.set_value(float(ss["tile_height_in"]))  # type: ignore[arg-type]
        self.sh_tile_ceil_check.set_active(bool(ss["tile_ceiling"]))
        self.sh_pan_combo.set_active_id(str(ss["pan_type"]))
        self.sh_wp_combo.set_active_id(str(ss["waterproofing_system"]))
        self.sh_curb_combo.set_active_id(str(ss["curb_type"]))
        self.sh_drain_combo.set_active_id(str(ss["drain_type"]))
        self.sh_glass_combo.set_active_id(str(ss["glass_enclosure"]))
        self.sh_niche_spin.set_value(float(ss["niche_count"]))  # type: ignore[arg-type]
        self.sh_bench_check.set_active(bool(ss["has_bench"]))
        self.sh_wall_tile_combo.set_active_id(str(ss["wall_tile_type"]))
        self.sh_floor_tile_combo.set_active_id(str(ss["floor_tile_type"]))

    def on_shower_specs_changed(self, widget) -> None:
        if self._block_updates or not self.current_fixtures:
            return
        tile_h = float(self.sh_tile_h_spin.get_value())
        updated = normalize_shower_specs({
            "tiled_walls": int(self.sh_walls_combo.get_active_id() or 3),
            "tile_height_in": tile_h,
            "tile_ceiling": bool(self.sh_tile_ceil_check.get_active()),
            "pan_type": self.sh_pan_combo.get_active_id() or "foam_kit",
            "waterproofing_system": self.sh_wp_combo.get_active_id() or "sheet_membrane",
            "curb_type": self.sh_curb_combo.get_active_id() or "curbed",
            "drain_type": self.sh_drain_combo.get_active_id() or "center",
            "glass_enclosure": self.sh_glass_combo.get_active_id() or "frameless_hinged",
            "niche_count": int(self.sh_niche_spin.get_value()),
            "has_bench": bool(self.sh_bench_check.get_active()),
            "wall_tile_type": self.sh_wall_tile_combo.get_active_id() or "porcelain",
            "floor_tile_type": self.sh_floor_tile_combo.get_active_id() or "mosaic_porcelain",
        })
        sync_height = widget is self.sh_tile_h_spin
        for f in self.current_fixtures:
            if f.symbol_type == "custom_tile_shower":
                cur = normalize_shower_specs(getattr(f, "shower_specs", None))
                updated_copy = dict(updated)
                updated_copy["bench_width_in"] = cur.get("bench_width_in", 0.0)
                f.shower_specs = updated_copy
                if sync_height:
                    f.height = tile_h
        if sync_height:
            self._block_updates = True
            try:
                self.height_spin.set_value(tile_h)
            finally:
                self._block_updates = False
        self._commit()

    def on_width_changed(self, _spin):
        if self._block_updates or not self.current_fixtures:
            return
        w = float(self.width_spin.get_value())
        new_d: float | None = None
        if self.aspect_lock_check.get_active() and self._aspect_ratio_wd > 0.01:
            new_d = max(2.0, min(120.0, round(w / self._aspect_ratio_wd, 2)))
            self._block_updates = True
            try:
                self.depth_spin.set_value(new_d)
            finally:
                self._block_updates = False
        for f in self.current_fixtures:
            f.width = w
            if new_d is not None:
                f.depth = new_d
        self._commit()

    def on_depth_changed(self, _spin):
        if self._block_updates or not self.current_fixtures:
            return
        d = float(self.depth_spin.get_value())
        new_w: float | None = None
        if self.aspect_lock_check.get_active() and self._aspect_ratio_wd > 0.01:
            new_w = max(2.0, min(240.0, round(d * self._aspect_ratio_wd, 2)))
            self._block_updates = True
            try:
                self.width_spin.set_value(new_w)
            finally:
                self._block_updates = False
        for f in self.current_fixtures:
            f.depth = d
            if new_w is not None:
                f.width = new_w
        self._commit()

    def on_height_changed(self, _spin):
        if self._block_updates or not self.current_fixtures:
            return
        h = float(self.height_spin.get_value())
        for f in self.current_fixtures:
            f.height = h
        self._commit()

    def on_elev_changed(self, _spin):
        if self._block_updates or not self.current_fixtures:
            return
        el = float(self.elev_spin.get_value())
        for f in self.current_fixtures:
            f.elevation = el
        self._commit()

    def on_rot_changed(self, _spin):
        if self._block_updates or not self.current_fixtures:
            return
        rot = float(self.rot_spin.get_value()) % 360.0
        for f in self.current_fixtures:
            f.rotation = rot
        self._commit()

    def on_dim_changed(self, _spin):
        if self._block_updates or not self.current_fixtures:
            return
        w = float(self.width_spin.get_value())
        d = float(self.depth_spin.get_value())
        h = float(self.height_spin.get_value())
        el = float(self.elev_spin.get_value())
        rot = float(self.rot_spin.get_value()) % 360.0
        for f in self.current_fixtures:
            f.width = w
            f.depth = d
            f.height = h
            f.elevation = el
            f.rotation = rot
        self._commit()

    def on_rotate_90_clicked(self, _btn):
        if self._block_updates or not self.current_fixtures:
            return
        new_rot = (float(self.rot_spin.get_value()) + 90.0) % 360.0
        self.rot_spin.set_value(new_rot)

    def on_mount_changed(self, combo):
        if self._block_updates or not self.current_fixtures:
            return
        ms = combo.get_active_id() or "auto"
        for f in self.current_fixtures:
            f.mount_surface = ms
        self._commit()

    def on_swing_changed(self, combo):
        if self._block_updates or not self.current_fixtures:
            return
        sw = combo.get_active_id() or "left"
        for f in self.current_fixtures:
            f.door_swing = sw
        self._commit()

    def on_ct_changed(self, _widget):
        if self._block_updates or not self.current_fixtures:
            return
        has_ct = bool(self.has_ct_check.get_active())
        mat = self.ct_mat_combo.get_active_id() or "quartz"
        oh = float(self.ct_overhang_spin.get_value())
        th = float(self.ct_thick_spin.get_value())
        bs = bool(self.backsplash_check.get_active())
        prev_has_ct = any(
            bool(getattr(f, "has_countertop", False)) for f in self.current_fixtures
        )
        ct_changed_combo = _widget is self.ct_mat_combo
        for f in self.current_fixtures:
            f.has_countertop = has_ct
            f.countertop_material = mat
            f.countertop_overhang = oh
            f.countertop_thickness = th
            f.has_backsplash = bs
            if ct_changed_combo:
                f.countertop_color = None
                ov = getattr(f, "material_overrides", None)
                if isinstance(ov, dict):
                    for k in [
                        k
                        for k in list(ov.keys())
                        if k.lower() in ("runcountertop", "cornercountertop", "countertop")
                    ]:
                        del ov[k]
        if has_ct != prev_has_ct or ct_changed_combo:
            self._block_updates = True
            try:
                self._rebuild_material_slots()
            finally:
                self._block_updates = False
        self._commit()

    def set_fixtures(self, fixtures):
        """Populate UI widgets from one or more Fixture objects."""
        self._block_updates = True
        if not isinstance(fixtures, list):
            fixtures = [fixtures]
        self.current_fixtures = fixtures
        if not fixtures:
            self._block_updates = False
            return
        first = fixtures[0]
        if not self.symbol_combo.set_active_id(first.symbol_type):
            self.symbol_combo.set_active_id("base_cabinet")
        self.width_spin.set_value(float(first.width))
        self.depth_spin.set_value(float(first.depth))
        self.height_spin.set_value(float(first.height))
        self.elev_spin.set_value(float(first.elevation))
        self.rot_spin.set_value(float(first.rotation) % 360.0)
        if not self.mount_combo.set_active_id(first.mount_surface or "auto"):
            self.mount_combo.set_active_id("auto")
        if not self.swing_combo.set_active_id(getattr(first, "door_swing", "left") or "left"):
            self.swing_combo.set_active_id("left")
        self.has_ct_check.set_active(bool(first.has_countertop))
        if not self.ct_mat_combo.set_active_id(first.countertop_material or "quartz"):
            self.ct_mat_combo.set_active_id("quartz")
        self.ct_overhang_spin.set_value(float(first.countertop_overhang))
        self.ct_thick_spin.set_value(float(first.countertop_thickness))
        self.backsplash_check.set_active(bool(getattr(first, "has_backsplash", True)))
        spec = get_fixture_spec(first.symbol_type)
        self._aspect_ratio_wd = float(first.width) / max(0.5, float(first.depth))
        self.aspect_lock_check.set_active(bool(spec.get("aspect_lock", False)))
        is_custom = bool(
            getattr(first, "custom_glb_path", "")
            or spec.get("source_type") == "user"
            or spec.get("native_size_m")
        )
        self.imported_tools_box.set_visible(is_custom)
        is_tile_shower = first.symbol_type == "custom_tile_shower"
        self.shower_frame.set_visible(is_tile_shower)
        self.ct_frame.set_visible(not is_tile_shower)
        if is_tile_shower:
            self._sync_shower_widgets(first)
        self._rebuild_material_slots()
        self._refresh_surface_label()
        self._block_updates = False


class GroupPropertiesWidget(Gtk.Box):
    """Inspector and whole-group transform controls for selected ObjectGroups."""

    def __init__(self) -> None:
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.current_groups: list[object] = []
        self.canvas = None
        self._block_updates = False
        self.set_margin_top(6)
        self.set_margin_bottom(6)
        self.set_margin_start(6)
        self.set_margin_end(6)

        frame = Gtk.Frame(label="Group Properties")
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        box.set_margin_top(6)
        box.set_margin_bottom(6)
        box.set_margin_start(6)
        box.set_margin_end(6)
        frame.set_child(box)
        self.append(frame)

        self.info_label = Gtk.Label(
            label=(
                "Objects in a group cannot be edited individually. "
                "Move, rotate, or scale the group as a whole, or ungroup to edit pieces."
            ),
            xalign=0.0,
        )
        self.info_label.set_wrap(True)
        self.info_label.add_css_class("dim-label")
        box.append(self.info_label)

        self.members_label = Gtk.Label(label="", xalign=0.0)
        self.members_label.set_wrap(True)
        box.append(self.members_label)

        # Group Name
        name_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        name_row.append(Gtk.Label(label="Name:"))
        self.name_entry = Gtk.Entry()
        self.name_entry.set_hexpand(True)
        self.name_entry.connect("activate", self._on_name_apply)
        name_row.append(self.name_entry)
        self.name_apply_btn = Gtk.Button(label="Set")
        self.name_apply_btn.connect("clicked", self._on_name_apply)
        name_row.append(self.name_apply_btn)
        box.append(name_row)

        box.append(Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL))

        # Move (inches)
        move_hdr = Gtk.Label(label="Move Group (in)", xalign=0.0)
        move_hdr.add_css_class("heading")
        box.append(move_hdr)

        move_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        move_row.append(Gtk.Label(label="ΔX:"))
        self.dx_spin = Gtk.SpinButton.new_with_range(-10000.0, 10000.0, 1.0)
        self.dx_spin.set_digits(2)
        self.dx_spin.set_hexpand(True)
        move_row.append(self.dx_spin)
        move_row.append(Gtk.Label(label="ΔY:"))
        self.dy_spin = Gtk.SpinButton.new_with_range(-10000.0, 10000.0, 1.0)
        self.dy_spin.set_digits(2)
        self.dy_spin.set_hexpand(True)
        move_row.append(self.dy_spin)
        self.move_btn = Gtk.Button(label="Move")
        self.move_btn.connect("clicked", self._on_move_clicked)
        move_row.append(self.move_btn)
        box.append(move_row)

        # Rotate (degrees)
        rot_hdr = Gtk.Label(label="Rotate Group (°)", xalign=0.0)
        rot_hdr.add_css_class("heading")
        box.append(rot_hdr)

        self.rot_quick_buttons: list[Gtk.Button] = []
        rot_quick = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        for lbl, deg in [("↺ 90°", -90.0), ("↻ 90°", 90.0), ("180°", 180.0)]:
            btn = Gtk.Button(label=lbl)
            btn.set_hexpand(True)
            btn.connect("clicked", lambda _b, d=deg: self._apply_rotate(d))
            rot_quick.append(btn)
            self.rot_quick_buttons.append(btn)
        box.append(rot_quick)

        rot_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        rot_row.append(Gtk.Label(label="Angle:"))
        self.angle_spin = Gtk.SpinButton.new_with_range(-360.0, 360.0, 5.0)
        self.angle_spin.set_digits(1)
        self.angle_spin.set_value(90.0)
        self.angle_spin.set_hexpand(True)
        rot_row.append(self.angle_spin)
        self.rotate_btn = Gtk.Button(label="Rotate")
        self.rotate_btn.connect("clicked", lambda _b: self._apply_rotate(self.angle_spin.get_value()))
        rot_row.append(self.rotate_btn)
        box.append(rot_row)

        # Scale (%)
        scale_hdr = Gtk.Label(label="Scale Group (%)", xalign=0.0)
        scale_hdr.add_css_class("heading")
        box.append(scale_hdr)

        self.scale_quick_buttons: list[Gtk.Button] = []
        scale_quick = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        for lbl, factor in [("50%", 0.5), ("150%", 1.5), ("200%", 2.0)]:
            btn = Gtk.Button(label=lbl)
            btn.set_hexpand(True)
            btn.connect("clicked", lambda _b, f=factor: self._apply_scale(f))
            scale_quick.append(btn)
            self.scale_quick_buttons.append(btn)
        box.append(scale_quick)

        scale_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        scale_row.append(Gtk.Label(label="Scale:"))
        self.scale_spin = Gtk.SpinButton.new_with_range(10.0, 1000.0, 10.0)
        self.scale_spin.set_digits(1)
        self.scale_spin.set_value(100.0)
        self.scale_spin.set_hexpand(True)
        scale_row.append(self.scale_spin)
        self.scale_btn = Gtk.Button(label="Scale")
        self.scale_btn.connect(
            "clicked", lambda _b: self._apply_scale(self.scale_spin.get_value() / 100.0)
        )
        scale_row.append(self.scale_btn)
        box.append(scale_row)

        box.append(Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL))

        # Actions: Lock, Ungroup, Delete
        action_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        self.lock_btn = Gtk.ToggleButton(label="Lock")
        self.lock_btn.set_hexpand(True)
        self.lock_btn.connect("toggled", self._on_lock_toggled)
        action_row.append(self.lock_btn)

        self.ungroup_btn = Gtk.Button(label="Ungroup")
        self.ungroup_btn.set_hexpand(True)
        self.ungroup_btn.connect("clicked", self._on_ungroup_clicked)
        action_row.append(self.ungroup_btn)

        self.delete_btn = Gtk.Button(label="Delete Group")
        self.delete_btn.add_css_class("destructive-action")
        self.delete_btn.set_hexpand(True)
        self.delete_btn.connect("clicked", self._on_delete_clicked)
        action_row.append(self.delete_btn)
        box.append(action_row)

    def set_groups(self, groups: list[object], canvas=None) -> None:
        """Bind selected ``ObjectGroup`` instance(s) to the group inspector."""
        self._block_updates = True
        try:
            self.canvas = canvas
            self.current_groups = list(groups)
            if not self.current_groups:
                return
            first = self.current_groups[0]
            single = len(self.current_groups) == 1
            self.name_entry.set_sensitive(single)
            self.name_apply_btn.set_sensitive(single)
            if single:
                name = getattr(first, "custom_name", "") or getattr(first, "name", "") or "Group"
                self.name_entry.set_text(name)
                members = (
                    canvas.get_group_members(first)
                    if canvas and hasattr(canvas, "get_group_members")
                    else []
                )
                self.members_label.set_text(f"Members: {len(members)} locked together")
            else:
                self.name_entry.set_text(f"({len(self.current_groups)} groups selected)")
                total = sum(
                    len(canvas.get_group_members(g))
                    if canvas and hasattr(canvas, "get_group_members")
                    else len(getattr(g, "member_ids", []))
                    for g in self.current_groups
                )
                self.members_label.set_text(
                    f"Groups: {len(self.current_groups)} ({total} total members)"
                )

            all_locked = all(bool(getattr(g, "locked", False)) for g in self.current_groups)
            self.lock_btn.set_active(all_locked)
            self.lock_btn.set_label("Unlock" if all_locked else "Lock")

            any_locked = any(bool(getattr(g, "locked", False)) for g in self.current_groups)
            for widget in (
                self.dx_spin,
                self.dy_spin,
                self.move_btn,
                self.angle_spin,
                self.rotate_btn,
                self.scale_spin,
                self.scale_btn,
                self.delete_btn,
                *self.rot_quick_buttons,
                *self.scale_quick_buttons,
            ):
                widget.set_sensitive(not any_locked)
        finally:
            self._block_updates = False

    def _on_name_apply(self, *_args: object) -> None:
        if self._block_updates or len(self.current_groups) != 1 or not self.canvas:
            return
        new_name = self.name_entry.get_text().strip()
        if not new_name:
            return
        grp = self.current_groups[0]
        grp.custom_name = new_name
        grp.name = new_name
        if hasattr(self.canvas, "save_state"):
            self.canvas.save_state()
        if hasattr(self.canvas, "emit"):
            self.canvas.emit("content-changed")
        self.canvas.queue_draw()

    def _on_move_clicked(self, _btn: object) -> None:
        if self._block_updates or not self.current_groups or not self.canvas:
            return
        dx = float(self.dx_spin.get_value())
        dy = float(self.dy_spin.get_value())
        if abs(dx) <= 1e-9 and abs(dy) <= 1e-9:
            return
        moved_any = False
        for grp in self.current_groups:
            if self.canvas.translate_group(grp, dx, dy, save_undo=False):
                moved_any = True
        if moved_any:
            if hasattr(self.canvas, "save_state"):
                self.canvas.save_state()
            if hasattr(self.canvas, "emit"):
                self.canvas.emit("content-changed")

    def _apply_rotate(self, angle_deg: float) -> None:
        if self._block_updates or not self.current_groups or not self.canvas:
            return
        last_idx = len(self.current_groups) - 1
        for idx, grp in enumerate(self.current_groups):
            self.canvas.rotate_group(grp, angle_deg, save_undo=(idx == last_idx))

    def _apply_scale(self, factor: float) -> None:
        if self._block_updates or not self.current_groups or not self.canvas:
            return
        last_idx = len(self.current_groups) - 1
        for idx, grp in enumerate(self.current_groups):
            self.canvas.scale_group(grp, factor, save_undo=(idx == last_idx))

    def _on_lock_toggled(self, btn: Gtk.ToggleButton) -> None:
        if self._block_updates or not self.current_groups or not self.canvas:
            return
        locked = btn.get_active()
        for grp in list(self.current_groups):
            self.canvas.set_group_locked(grp, locked)

    def _on_ungroup_clicked(self, _btn: object) -> None:
        if self._block_updates or not self.current_groups or not self.canvas:
            return
        for grp in list(self.current_groups):
            self.canvas.ungroup(grp)

    def _on_delete_clicked(self, _btn: object) -> None:
        if self._block_updates or not self.current_groups or not self.canvas:
            return
        for grp in list(self.current_groups):
            self.canvas.delete_group(grp)


class PropertiesDock(Gtk.Box):

    __gsignals__ = {
        'sidebar-toggled': (GObject.SignalFlags.RUN_FIRST, None, (bool,)),
    }

    _TYPE_LABELS: dict[str, tuple[str, str]] = {
        "wall": ("Wall", "Walls"),
        "room": ("Room", "Rooms"),
        "floor_opening": ("Opening", "Openings"),
        "fixture": ("Fixture", "Fixtures"),
        "column": ("Column", "Columns"),
        "beam": ("Beam", "Beams"),
        "railing": ("Railing", "Railings"),
        "text": ("Text", "Texts"),
        "dimension": ("Dimension", "Dimensions"),
        "dimension_chain": ("Dim Chain", "Dim Chains"),
        "leader": ("Leader", "Leaders"),
        "window": ("Window", "Windows"),
        "door": ("Door", "Doors"),
        "circle": ("Circle", "Circles"),
        "arc": ("Arc", "Arcs"),
        "polyline": ("Polyline", "Polylines"),
        "roof": ("Roof", "Roofs"),
        "stair": ("Stair", "Stairs"),
    }

    def __init__(
        self,
        canvas,
        config=None,
        *,
        overview_cards=(),
        on_activate_tool=None,
    ):
        super().__init__(orientation=Gtk.Orientation.HORIZONTAL)

        self.canvas = canvas
        self.config = config
        self._on_activate_tool = on_activate_tool

        display = self.get_display() or Gdk.Display.get_default()
        ensure_properties_chrome_css(display)
        ensure_icon_theme_registered(display)

        def _on_dock_realize(widget: Gtk.Widget) -> None:
            realized_display = widget.get_display()
            ensure_properties_chrome_css(realized_display)
            ensure_icon_theme_registered(realized_display)

        self.connect("realize", _on_dock_realize)

        # Kept for internal signature compatibility with _register_tab_pill/_make_tab_button.
        icon_dir = os.path.join(
            os.path.dirname(
                os.path.dirname(__file__)),
            "Icons")

        # Slim collapse/expand rail (toggle button only — no permanent 18-icon strip)
        self.icon_bar = Gtk.Box(
            orientation=Gtk.Orientation.VERTICAL, spacing=4)
        self.icon_bar.set_margin_top(6)
        self.icon_bar.set_size_request(32, -1)
        self.icon_bar.set_vexpand(True)
        self.append(self.icon_bar)

        # Add toggle button at the top
        self.toggle_button = Gtk.Button()
        self.toggle_button.add_css_class("flat")
        self.toggle_open_image = create_ui_icon("right_panel_open", pixel_size=20)
        self.toggle_close_image = create_ui_icon("right_panel_close", pixel_size=20)
        self.toggle_button.set_child(self.toggle_open_image)
        self.toggle_button.set_tooltip_text("Toggle Sidebar")
        self.toggle_button.connect('clicked', self._on_toggle_sidebar)
        self.icon_bar.append(self.toggle_button)

        # ─── Main Content Area (Paned for resizable split) ───
        self.content_paned = Gtk.Paned(orientation=Gtk.Orientation.VERTICAL)
        self.content_paned.set_size_request(280, -1)
        self.content_paned.set_wide_handle(True)
        self.append(self.content_paned)

        # ─── Layers & Objects Section (Top) ───
        layers_frame = Gtk.Frame(label="Layers & Objects")
        layers_frame.set_vexpand(True)
        self.layers_page = LayersPanel(canvas)

        layers_scroll = Gtk.ScrolledWindow()
        layers_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        layers_scroll.set_child(self.layers_page)
        layers_frame.set_child(layers_scroll)

        self.content_paned.set_start_child(layers_frame)
        self.content_paned.set_resize_start_child(True)
        self.content_paned.set_shrink_start_child(False)

        # ─── Properties Section (Bottom) ───
        properties_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        properties_box.set_vexpand(True)

        # Clean selection header
        properties_header = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        properties_header.set_margin_start(6)
        properties_header.set_margin_end(4)
        properties_header.set_margin_top(6)
        properties_header.set_margin_bottom(4)

        self.selection_header_label = Gtk.Label(label="Project Overview")
        self.selection_header_label.add_css_class("props-selection-header")
        self.selection_header_label.set_xalign(0.0)
        self.selection_header_label.set_hexpand(True)
        properties_header.append(self.selection_header_label)

        self.manage_units_btn = Gtk.Button(label="Building Units...")
        self.manage_units_btn.add_css_class("flat")
        self.manage_units_btn.set_tooltip_text(
            "Manage multi-family building units / apartments (1–4). "
            "Change measurement units (imperial/metric) in Settings."
        )
        self.manage_units_btn.connect("clicked", self._on_manage_units_clicked)
        self.manage_units_btn.set_visible(False)
        properties_header.append(self.manage_units_btn)

        properties_box.append(properties_header)

        # Compact horizontal pill switcher — shown ONLY on mixed-type selections
        self.tab_scroll = Gtk.ScrolledWindow()
        self.tab_scroll.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.NEVER)
        self.tab_scroll.set_propagate_natural_height(True)
        self.tab_scroll.set_margin_start(4)
        self.tab_scroll.set_margin_end(4)
        self.tab_scroll.set_margin_bottom(4)
        self.tab_scroll.set_visible(False)
        self.type_switcher_scroll = self.tab_scroll

        self.tab_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        self.tab_scroll.set_child(self.tab_bar)
        self.type_switcher_bar = self.tab_bar
        properties_box.append(self.tab_scroll)

        # Scrollable inspector body: Quick Actions + Inline Identity + Unit bar + Page Stack
        props_inner = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        props_inner.set_hexpand(True)
        props_inner.set_vexpand(True)

        self.quick_actions_bar = ObjectQuickActionsBar(
            canvas,
            on_activate_tool=self._on_activate_tool,
            on_after_action=self._on_quick_action_executed,
        )
        props_inner.append(self.quick_actions_bar)

        self.identity_bar = ObjectIdentityBar(
            canvas,
            on_mutated=self._on_identity_mutated,
        )
        props_inner.append(self.identity_bar)

        self.constraints_section = ConstraintsPropertiesSection(canvas)
        props_inner.append(self.constraints_section)

        self.unit_assign_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        self.unit_assign_bar.set_margin_start(6)
        self.unit_assign_bar.set_margin_end(6)
        self.unit_assign_bar.set_margin_bottom(4)
        unit_lbl = Gtk.Label(label="Building unit:")
        unit_lbl.set_xalign(0.0)
        unit_lbl.add_css_class("dim-label")
        self.unit_assign_bar.append(unit_lbl)

        self._block_unit_updates = False
        self.unit_assign_combo = Gtk.ComboBoxText()
        self.unit_assign_combo.set_hexpand(True)
        self.unit_assign_combo.set_tooltip_text("Assign selected object(s) to a Building Unit")
        self.unit_assign_combo.connect("changed", self._on_unit_assign_changed)
        self.unit_assign_bar.append(self.unit_assign_combo)
        self.unit_assign_bar.set_visible(False)
        props_inner.append(self.unit_assign_bar)

        self.stack = Gtk.Stack(transition_type=Gtk.StackTransitionType.NONE)
        self.stack.set_vhomogeneous(False)
        self.stack.set_vexpand(True)
        self.stack.set_hexpand(True)
        props_inner.append(self.stack)

        props_scroll = Gtk.ScrolledWindow()
        props_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        props_scroll.set_vexpand(True)
        props_scroll.set_hexpand(True)
        props_scroll.set_child(props_inner)
        self.props_scroll = props_scroll
        properties_box.append(props_scroll)

        self.content_paned.set_end_child(properties_box)
        self.content_paned.set_resize_end_child(True)
        self.content_paned.set_shrink_end_child(False)

        raw_split = int(getattr(self.config, 'LAYERS_PROPERTIES_SPLIT', 200)) if self.config else 200
        initial_split = max(120, min(raw_split, 450))
        self.content_paned.set_position(initial_split)
        self.content_paned.connect('map', self._on_paned_mapped)

        # Track per-type pill buttons (keyed in canonical order)
        self.tabs = {}
        self._tab_labels = {}

        # ─── Empty state: Plugin Project Overview Cards + BasicSummaryPanel ───
        empty_page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        empty_page.set_margin_top(4)
        empty_page.set_margin_bottom(6)

        self.overview_cards_box = ProjectOverviewCardsBox(canvas, cards=overview_cards)
        empty_page.append(self.overview_cards_box)

        empty_hint = Gtk.Label(label="Select an object to inspect properties")
        empty_hint.set_xalign(0.0)
        empty_hint.set_margin_start(6)
        empty_hint.add_css_class("dim-label")
        empty_page.append(empty_hint)

        self.summary_panel = BasicSummaryPanel(canvas, compact=True)
        self.summary_panel.set_vexpand(True)
        empty_page.append(self.summary_panel)

        if hasattr(canvas, "connect"):
            canvas.connect("content-changed", lambda _c: self._on_canvas_content_updated())
            canvas.connect("config-changed", lambda _c: self._refresh_unit_labels())

        self.stack.add_titled(empty_page, "empty", "Project Summary")

        # ─── Pre-create all property pages and mixed-selection pill buttons ───
        self.wall_page = WallPropertiesWidget()
        self.wall_page.canvas = canvas
        self.stack.add_titled(self.wall_page, "wall", "Wall Properties")
        self._register_tab_pill("wall", icon_dir, "wall_properties", "Wall")

        self.room_page = RoomPropertiesWidget()
        self.room_page.canvas = canvas
        self.stack.add_titled(self.room_page, "room", "Room Properties")
        self._register_tab_pill("room", icon_dir, "draw_rooms", "Room")

        self.floor_opening_page = FloorOpeningPropertiesWidget()
        self.floor_opening_page.canvas = canvas
        self.stack.add_titled(self.floor_opening_page, "floor_opening", "Floor Opening Properties")
        self._register_tab_pill(
            "floor_opening", icon_dir, "add_floor_opening", "Opening", tooltip="Floor Opening"
        )

        self.fixture_page = FixturePropertiesWidget()
        self.fixture_page.canvas = canvas
        self.stack.add_titled(self.fixture_page, "fixture", "Fixture & Cabinet Properties")
        self._register_tab_pill(
            "fixture", icon_dir, "add_fixture", "Fixture", tooltip="Fixtures & Cabinets"
        )

        self.column_page = ColumnPropertiesWidget()
        self.column_page.canvas = canvas
        self.stack.add_titled(self.column_page, "column", "Column / Post Properties")
        self._register_tab_pill(
            "column", icon_dir, "add_column", "Column", tooltip="Columns / Posts"
        )

        self.beam_page = BeamPropertiesWidget()
        self.beam_page.canvas = canvas
        self.stack.add_titled(self.beam_page, "beam", "Beam Properties")
        self._register_tab_pill("beam", icon_dir, "add_beam", "Beam", tooltip="Beams")

        self.railing_page = RailingPropertiesWidget()
        self.railing_page.canvas = canvas
        self.stack.add_titled(self.railing_page, "railing", "Railing Properties")
        self._register_tab_pill(
            "railing", icon_dir, "add_railing", "Railing", tooltip="Railings / Guardrails"
        )

        self.text_page = TextPropertiesWidget()
        self.text_page.canvas = canvas
        self.stack.add_titled(self.text_page, "text", "Text Properties")
        self._register_tab_pill("text", icon_dir, "add_text", "Text")

        self.dimension_page = DimensionPropertiesWidget()
        self.dimension_page.canvas = canvas
        self.stack.add_titled(self.dimension_page, "dimension", "Dimension Properties")
        self._register_tab_pill("dimension", icon_dir, "add_dimension", "Dim")

        self.dimension_chain_page = DimensionChainPropertiesWidget()
        self.dimension_chain_page.canvas = canvas
        self.stack.add_titled(
            self.dimension_chain_page, "dimension_chain", "Dimension Chain Properties"
        )
        self._register_tab_pill(
            "dimension_chain", icon_dir, "add_dimension_chain", "Chain", tooltip="Dimension Chain"
        )

        self.leader_page = LeaderCalloutPropertiesWidget()
        self.leader_page.canvas = canvas
        self.stack.add_titled(self.leader_page, "leader", "Leader Callout Properties")
        self._register_tab_pill(
            "leader", icon_dir, "add_leader", "Leader", tooltip="Leader Callout"
        )

        self.window_page = WindowPropertiesWidget()
        self.window_page.canvas = canvas
        self.stack.add_titled(self.window_page, "window", "Window Properties")
        self._register_tab_pill("window", icon_dir, "add_windows", "Window")

        self.door_page = DoorPropertiesWidget()
        self.door_page.canvas = canvas
        self.stack.add_titled(self.door_page, "door", "Door Properties")
        self._register_tab_pill("door", icon_dir, "add_doors", "Door")

        self.circle_page = CirclePropertiesWidget()
        self.circle_page.canvas = canvas
        self.stack.add_titled(self.circle_page, "circle", "Circle Properties")
        self._register_tab_pill("circle", icon_dir, "add_circle", "Circle")

        self.arc_page = ArcPropertiesWidget()
        self.arc_page.canvas = canvas
        self.stack.add_titled(self.arc_page, "arc", "Arc Properties")
        self._register_tab_pill("arc", icon_dir, "add_arc", "Arc")

        self.polyline_page = PolylinePropertiesWidget()
        self.polyline_page.canvas = canvas
        self.stack.add_titled(self.polyline_page, "polyline", "Polyline Properties")
        self._register_tab_pill("polyline", icon_dir, "add_polyline", "Polyline")

        self.roof_page = RoofPropertiesWidget()
        self.roof_page.canvas = canvas
        self.stack.add_titled(self.roof_page, "roof", "Roof Properties")
        self._register_tab_pill("roof", icon_dir, "roof", "Roof")

        self.stair_page = StairPropertiesWidget()
        self.stair_page.canvas = canvas
        self.stack.add_titled(self.stair_page, "stair", "Stair Properties")
        self._register_tab_pill("stair", icon_dir, "stairs", "Stair")

        # Group inspector stack page (shown when selected items belong to a group;
        # kept out of self.tabs so the pill switcher lists individual object types).
        self.group_page = GroupPropertiesWidget()
        self.group_page.canvas = canvas
        self.stack.add_titled(self.group_page, "group", "Group Properties")

        self._sync_unit_assign_bar([])
        self.stack.set_visible_child_name("empty")

    def _register_tab_pill(
        self,
        name: str,
        icon_dir: str,
        icon_name: str,
        short_label: str,
        *,
        tooltip: str | None = None,
    ) -> Gtk.ToggleButton:
        btn = self._make_tab_button(
            name, icon_dir, icon_name, short_label=short_label, tooltip=tooltip
        )
        self.tab_bar.append(btn)
        self.tabs[name] = btn
        return btn

    def _make_tab_button(
        self,
        name: str,
        icon_dir: str,
        icon_name: str,
        *,
        short_label: str = "",
        tooltip: str | None = None,
    ) -> Gtk.ToggleButton:
        btn = Gtk.ToggleButton()
        btn.add_css_class("props-type-pill")

        pill_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        image = create_ui_icon(icon_name, pixel_size=16)
        pill_box.append(image)

        lbl = Gtk.Label(label=short_label or name.replace("_", " ").title())
        pill_box.append(lbl)
        btn.set_child(pill_box)

        btn.set_tooltip_text(tooltip or name.replace("_", " ").title())
        btn.set_sensitive(False)
        btn.set_visible(False)
        handler_id = btn.connect('toggled', lambda b: self._on_tab_toggled(b, name))
        btn.handler_id = handler_id
        self._tab_labels[name] = lbl
        return btn

    def set_overview_cards(self, cards) -> None:
        """Replace plugin Project Overview Cards shown in the empty state."""
        if hasattr(self, "overview_cards_box"):
            self.overview_cards_box.set_cards(cards)

    def refresh_overview_cards(self) -> None:
        """Refresh plugin Project Overview Cards from current project state."""
        if hasattr(self, "overview_cards_box"):
            self.overview_cards_box.refresh()

    def _on_canvas_content_updated(self) -> None:
        """Refresh empty-state summary, overview cards, and Building Units visibility."""
        if hasattr(self, "summary_panel"):
            self.summary_panel.refresh()
        if hasattr(self, "overview_cards_box"):
            self.overview_cards_box.refresh()
        self._sync_unit_assign_bar()

    def _on_identity_mutated(self) -> None:
        """Keep LayersPanel and selection header synced after inline Name/Notes/Layer edits."""
        if hasattr(self, "layers_page") and hasattr(self.layers_page, "refresh_layer_contents"):
            self.layers_page.refresh_layer_contents()
        selected = getattr(self.canvas, "selected_items", None) or []
        self._update_selection_header_only(selected)

    def _on_quick_action_executed(self) -> None:
        """Refresh dock widgets after a Quick Action executes."""
        selected = getattr(self.canvas, "selected_items", None) or []
        self.refresh_tabs(selected)

    def _format_type_header(self, type_name: str, count: int) -> str:
        singular, plural = self._TYPE_LABELS.get(
            type_name,
            (type_name.replace("_", " ").title(), type_name.replace("_", " ").title() + "s"),
        )
        if count == 1:
            return singular
        return f"{count} {plural}"

    def _update_selection_header_only(self, selected_items) -> None:
        """Update the selection header label (e.g. after renaming a selected group)."""
        get_group_fn = getattr(self.canvas, "get_group_for_selection_item", None)
        if callable(get_group_fn) and selected_items:
            groups = []
            seen_gids = set()
            has_ungrouped = False
            for item in selected_items:
                grp = get_group_fn(item)
                if grp is not None:
                    if grp.identifier not in seen_gids:
                        seen_gids.add(grp.identifier)
                        groups.append(grp)
                else:
                    has_ungrouped = True
            if groups and not has_ungrouped:
                if len(groups) == 1:
                    g_name = str(
                        getattr(groups[0], "custom_name", "")
                        or getattr(groups[0], "name", "")
                        or ""
                    ).strip()
                    self.selection_header_label.set_text(
                        f"Group: {g_name}" if g_name else "Group"
                    )
                else:
                    self.selection_header_label.set_text(f"{len(groups)} Groups")

    def refresh_tabs(self, selected_items):
        """Update properties panel based on selection. Does NOT auto-open/close sidebar."""
        self._sync_unit_assign_bar(selected_items)
        # Detect what types are selected
        wall_items = []
        text_items = []
        dimension_items = []
        dimension_chain_items = []
        leader_items = []
        window_items = []
        door_items = []
        circle_items = []
        arc_items = []
        polyline_items = []
        roof_items = []
        roof_line_items = []
        stair_items = []
        room_items = []
        opening_items = []
        fixture_items = []
        column_items = []
        beam_items = []
        railing_items = []

        selected_groups = []
        seen_group_ids = set()
        get_group_fn = getattr(self.canvas, "get_group_for_selection_item", None)

        for item in selected_items:
            if callable(get_group_fn):
                grp = get_group_fn(item)
                if grp is not None:
                    if grp.identifier not in seen_group_ids:
                        seen_group_ids.add(grp.identifier)
                        selected_groups.append(grp)
                    # Grouped pieces must not be edited individually in PropertiesDock.
                    continue

            item_type = item["type"]
            if item_type == "wall":
                wall_items.append(item)
            elif item_type == "text":
                text_items.append(item)
            elif item_type == "dimension":
                dimension_items.append(item)
            elif item_type == "dimension_chain":
                dimension_chain_items.append(item)
            elif item_type == "leader_callout":
                leader_items.append(item)
            elif item_type == "door":
                door_items.append(item)
            elif item_type == "window":
                window_items.append(item)
            elif item_type == "circle":
                circle_items.append(item)
            elif item_type == "arc":
                arc_items.append(item)
            elif item_type == "polyline":
                polyline_items.append(item)
            elif item_type == "roof":
                roof_items.append(item)
            elif item_type in ("roof_edge", "roof_vertex"):
                r_obj = item.get("roof")
                if r_obj is not None and r_obj not in [r["object"] for r in roof_items]:
                    roof_items.append({"type": "roof", "object": r_obj})
            elif item_type == "roof_line":
                roof_line_items.append(item)
                if item.get("roof") and item["roof"] not in [r["object"] for r in roof_items]:
                    roof_items.append({"type": "roof", "object": item["roof"]})
            elif item_type == "stair":
                stair_items.append(item)
            elif item_type == "room":
                room_items.append(item)
            elif item_type == "floor_opening":
                opening_items.append(item)
            elif item_type == "fixture":
                fixture_items.append(item)
            elif item_type == "column":
                column_items.append(item)
            elif item_type == "beam":
                beam_items.append(item)
            elif item_type == "railing":
                railing_items.append(item)
            elif item_type == "opening_vertex":
                obj = item["object"]
                if isinstance(obj, tuple) and len(obj) == 2:
                    op, _idx = obj
                    if hasattr(op, 'points'):
                        opening_items.append({"type": "floor_opening", "object": op})
            elif item_type == "vertex":
                obj = item["object"]
                if isinstance(obj, tuple) and len(obj) == 2:
                    room, _idx = obj
                    if hasattr(room, 'points'):
                        room_items.append({"type": "room", "object": room})

        def _dedupe(items):
            seen = set()
            unique = []
            for it in items:
                raw = it["object"]
                if id(raw) not in seen:
                    seen.add(id(raw))
                    unique.append(raw)
            return unique

        unique_rooms = _dedupe(room_items)
        unique_openings = _dedupe(opening_items)
        unique_fixtures = _dedupe(fixture_items)
        unique_columns = _dedupe(column_items)
        unique_beams = _dedupe(beam_items)
        unique_railings = _dedupe(railing_items)

        type_counts: dict[str, int] = {
            "wall": len(wall_items),
            "room": len(unique_rooms),
            "floor_opening": len(unique_openings),
            "fixture": len(unique_fixtures),
            "column": len(unique_columns),
            "beam": len(unique_beams),
            "railing": len(unique_railings),
            "text": len(text_items),
            "dimension": len(dimension_items),
            "dimension_chain": len(dimension_chain_items),
            "leader": len(leader_items),
            "window": len(window_items),
            "door": len(door_items),
            "circle": len(circle_items),
            "arc": len(arc_items),
            "polyline": len(polyline_items),
            "roof": len(roof_items) or len(roof_line_items),
            "stair": len(stair_items),
        }

        active_types = [t for t, cnt in type_counts.items() if cnt > 0]
        is_mixed_selection = len(active_types) > 1

        # Update per-type pill buttons: only active types are sensitive and visible;
        # the horizontal pill strip itself is visible ONLY on mixed-type selections.
        for tname, btn in self.tabs.items():
            cnt = type_counts[tname]
            wants = cnt > 0
            btn.set_sensitive(wants)
            btn.set_visible(wants)
            lbl = self._tab_labels.get(tname)
            if lbl is not None:
                singular, plural = self._TYPE_LABELS.get(
                    tname, (tname.title(), tname.title() + "s")
                )
                lbl.set_text(f"{plural} ({cnt})" if cnt > 1 else singular)
        self.tab_scroll.set_visible(is_mixed_selection)

        # Update content for each type
        if type_counts["wall"]:
            self.wall_page.set_wall([item["object"] for item in wall_items])
        if type_counts["text"]:
            self.text_page.set_text([item["object"] for item in text_items])
        if type_counts["dimension"]:
            self.dimension_page.set_dimension(dimension_items[0]["object"])
        if type_counts["dimension_chain"]:
            self.dimension_chain_page.set_chain(dimension_chain_items[0]["object"])
        if type_counts["leader"]:
            self.leader_page.set_leader(leader_items[0]["object"])
        if type_counts["window"]:
            self.window_page.set_window(window_items[0]["object"])
        if type_counts["door"]:
            self.door_page.set_door(door_items[0]["object"])
        if type_counts["circle"]:
            self.circle_page.set_circle([item["object"] for item in circle_items])
        if type_counts["arc"]:
            self.arc_page.set_arc([item["object"] for item in arc_items])
        if type_counts["polyline"]:
            self.polyline_page.set_polyline([item["object"] for item in polyline_items])
        if type_counts["roof"]:
            selected_roofs = [item["object"] for item in roof_items]
            selected_roof_lines = [item["object"] for item in roof_line_items]
            selected_edge = next(
                (it["object"] for it in selected_items if it.get("type") == "roof_edge"),
                None,
            )
            self.roof_page.set_roof(
                selected_roofs,
                roof_lines=selected_roof_lines,
                selected_edge=selected_edge,
            )
        if type_counts["stair"]:
            self.stair_page.set_stairs([item["object"] for item in stair_items])
        if type_counts["room"]:
            self.room_page.set_room(unique_rooms)
        if type_counts["floor_opening"]:
            self.floor_opening_page.set_opening(unique_openings)
        if type_counts["fixture"]:
            self.fixture_page.set_fixtures(unique_fixtures)
        if type_counts["column"]:
            self.column_page.set_columns(unique_columns)
        if type_counts["beam"]:
            self.beam_page.set_beams(unique_beams)
        if type_counts["railing"]:
            self.railing_page.set_railings(unique_railings)

        has_selection = bool(active_types)
        from_layers_panel = getattr(self.canvas, '_selection_from_layers_panel', False)

        # Update inline Identity block, Quick Actions row, and clean selection header
        if has_selection:
            identity_targets = self._selected_unit_taggable_objects(selected_items)
            self.identity_bar.set_targets(identity_targets)
            self.constraints_section.set_targets(selected_items)
            self.quick_actions_bar.refresh(selected_items)
            if len(active_types) == 1:
                only_type = active_types[0]
                self.selection_header_label.set_text(
                    self._format_type_header(only_type, type_counts[only_type])
                )
            else:
                total_objs = sum(type_counts.values())
                self.selection_header_label.set_text(f"{total_objs} Objects")
        elif selected_groups:
            self.identity_bar.set_targets(selected_groups)
            self.constraints_section.set_targets(())
            self.quick_actions_bar.refresh(selected_items)
            if len(selected_groups) == 1:
                g_name = str(
                    getattr(selected_groups[0], "custom_name", "")
                    or getattr(selected_groups[0], "name", "")
                    or ""
                ).strip()
                self.selection_header_label.set_text(
                    f"Group: {g_name}" if g_name else "Group"
                )
            else:
                self.selection_header_label.set_text(f"{len(selected_groups)} Groups")
        else:
            self.identity_bar.set_targets(())
            self.constraints_section.set_targets(())
            self.quick_actions_bar.refresh(())
            self.selection_header_label.set_text("Project Overview")

        if has_selection:
            if from_layers_panel:
                return
            current_tab = self.stack.get_visible_child_name()
            keep_current = bool(current_tab and type_counts.get(current_tab, 0) > 0)

            if not keep_current:
                priority_order = (
                    "wall",
                    "text",
                    "dimension_chain",
                    "leader",
                    "dimension",
                    "window",
                    "door",
                    "circle",
                    "arc",
                    "polyline",
                    "roof",
                    "stair",
                    "fixture",
                    "column",
                    "beam",
                    "railing",
                    "floor_opening",
                    "room",
                )
                for candidate in priority_order:
                    if type_counts.get(candidate, 0) > 0:
                        self._set_active_tab(candidate)
                        self.stack.set_visible_child_name(candidate)
                        break
                self._reset_properties_scroll()
            elif not self.tabs[current_tab].get_active():
                self._set_active_tab(current_tab)
        else:
            prev_tab = self.stack.get_visible_child_name()
            for btn in self.tabs.values():
                btn.handler_block(btn.handler_id)
                btn.set_active(False)
                btn.handler_unblock(btn.handler_id)
            if selected_groups:
                self.group_page.set_groups(selected_groups, self.canvas)
                self.stack.set_visible_child_name("group")
                if prev_tab != "group":
                    self._reset_properties_scroll()
            else:
                if hasattr(self, "overview_cards_box"):
                    self.overview_cards_box.refresh()
                if hasattr(self, "summary_panel"):
                    self.summary_panel.refresh()
                self.stack.set_visible_child_name("empty")
                if prev_tab != "empty":
                    self._reset_properties_scroll()

    def _selected_unit_taggable_objects(
        self, selected_items=None
    ) -> list[object]:
        """Extract unique selected objects that can carry a ``unit_id`` tag."""
        items = (
            selected_items
            if selected_items is not None
            else getattr(self.canvas, "selected_items", []) or []
        )
        extract = getattr(self.canvas, "extract_selection_object", None)
        objs: list[object] = []
        seen: set[int] = set()
        for item in items:
            obj = None
            if callable(extract):
                ext = extract(item)
                if ext is not None:
                    obj = ext[1]
            elif isinstance(item, dict):
                raw = item.get("object")
                if isinstance(raw, tuple) and len(raw) >= 2 and item.get("type") in (
                    "door", "window"
                ):
                    obj = raw[1]
                else:
                    obj = raw
            if obj is None or id(obj) in seen:
                continue
            seen.add(id(obj))
            objs.append(obj)
        return objs

    def _sync_unit_assign_bar(self, selected_items=None) -> None:
        """Synchronize Building Units header button and assignment dropdown.

        Both the header ``Building Units...`` button and the inline ``Building unit:``
        selector stay hidden unless multi-family units are active in the project,
        avoiding confusion with imperial/metric measurement units while keeping
        ``Tools -> Building Units (Multi-Family)...`` always accessible.
        """
        units = list(getattr(self.canvas, "building_units", []) or [])
        has_units = bool(units)
        if hasattr(self, "manage_units_btn"):
            self.manage_units_btn.set_visible(has_units)

        objs = self._selected_unit_taggable_objects(selected_items)
        if not has_units or not objs:
            self.unit_assign_bar.set_visible(False)
            return
        self.unit_assign_bar.set_visible(True)

        known_ids = {u.id for u in units}
        tag_vals = {
            uid if uid in known_ids else ""
            for uid in (unit_id_of(o) for o in objs)
        }
        self._block_unit_updates = True
        try:
            self.unit_assign_combo.remove_all()
            self.unit_assign_combo.append("", "Shared / Common")
            for unit in units:
                self.unit_assign_combo.append(unit.id, unit.name)
            if len(tag_vals) == 1:
                self.unit_assign_combo.set_active_id(next(iter(tag_vals)))
            else:
                self.unit_assign_combo.append("__mixed__", "— Mixed —")
                self.unit_assign_combo.set_active_id("__mixed__")
        finally:
            self._block_unit_updates = False

    def _on_unit_assign_changed(self, combo: Gtk.ComboBoxText) -> None:
        if getattr(self, "_block_unit_updates", False):
            return
        target_id = combo.get_active_id()
        if target_id is None or target_id == "__mixed__":
            return
        objs = self._selected_unit_taggable_objects()
        is_locked = getattr(self.canvas, "is_object_on_locked_layer", None)
        unlocked = [
            o for o in objs
            if all((
                not getattr(o, "locked", False),
                not (callable(is_locked) and is_locked(o)),
            ))
        ]
        if not unlocked:
            self._sync_unit_assign_bar()
            return
        units = list(getattr(self.canvas, "building_units", []) or [])
        if hasattr(self.canvas, "save_state") and not getattr(self.canvas, "undo_stack", None):
            self.canvas.save_state()
        assign_unit(unlocked, target_id, units)
        if hasattr(self.canvas, "save_state"):
            self.canvas.save_state()
        if hasattr(self.canvas, "queue_draw"):
            self.canvas.queue_draw()
        if hasattr(self.canvas, "emit"):
            self.canvas.emit("content-changed")
        if hasattr(self, "layers_page") and hasattr(self.layers_page, "refresh_layer_contents"):
            self.layers_page.refresh_layer_contents()

    def _on_manage_units_clicked(self, _btn: Gtk.Button) -> None:
        root = self.get_root() if hasattr(self, "get_root") else None
        parent = root if isinstance(root, Gtk.Window) else None
        show_building_units_dialog(parent, self.canvas)

    def _refresh_unit_labels(self) -> None:
        """Refresh summary, overview cards, and active property page readouts."""
        if hasattr(self, "overview_cards_box"):
            self.overview_cards_box.refresh()
        if hasattr(self, "summary_panel"):
            self.summary_panel.refresh()
        if hasattr(self, "room_page") and hasattr(self.room_page, "refresh_unit_labels"):
            self.room_page.refresh_unit_labels()
        if hasattr(self, "floor_opening_page"):
            openings = getattr(self.floor_opening_page, "current_openings", None) or []
            if openings:
                total_sqin = sum(polygon_area(getattr(op, "points", [])) for op in openings)
                self.floor_opening_page.area_label.set_label(
                    f"Area: {format_area_sqft(total_sqin / 144.0)}"
                )
            else:
                self.floor_opening_page.area_label.set_label(f"Area: {format_area_sqft(0.0)}")
        if hasattr(self, "door_page") and hasattr(self.door_page, "_update_pocket_width_label"):
            self.door_page._update_pocket_width_label()
        if hasattr(self, "roof_page") and hasattr(self.roof_page, "refresh_unit_labels"):
            self.roof_page.refresh_unit_labels()
        if hasattr(self, "beam_page") and hasattr(self.beam_page, "_refresh_readouts"):
            self.beam_page._refresh_readouts()
        if hasattr(self, "railing_page"):
            if hasattr(self.railing_page, "refresh_unit_labels"):
                self.railing_page.refresh_unit_labels()
            elif hasattr(self.railing_page, "_refresh_readouts"):
                self.railing_page._refresh_readouts()
        if hasattr(self, "column_page") and hasattr(self.column_page, "_refresh_constraint_ui"):
            self.column_page._refresh_constraint_ui()
        if hasattr(self, "stair_page"):
            stairs = getattr(self.stair_page, "current_stairs", None) or []
            if stairs and hasattr(self.stair_page, "_update_compliance_display"):
                self.stair_page._update_compliance_display(stairs[0])

    def _reset_properties_scroll(self) -> None:
        """Reset vertical scroll position to top when switching property pages."""
        scroll = getattr(self, "props_scroll", None)
        if scroll is None:
            return
        vadj = scroll.get_vadjustment()
        if vadj is not None:
            vadj.set_value(0.0)

    def _set_active_tab(self, active_name):
        """Set the active tab while blocking signal handlers to prevent recursion."""
        for name, tab_btn in self.tabs.items():
            tab_btn.handler_block(tab_btn.handler_id)
            tab_btn.set_active(name == active_name)
            tab_btn.handler_unblock(tab_btn.handler_id)

    def _on_tab_toggled(self, button, name):
        if button.get_active():
            self.stack.set_visible_child_name(name)
            self._reset_properties_scroll()
            for n, b in self.tabs.items():
                if n != name:
                    b.handler_block(b.handler_id)
                    b.set_active(False)
                    b.handler_unblock(b.handler_id)
        else:
            button.handler_block(button.handler_id)
            button.set_active(True)
            button.handler_unblock(button.handler_id)

    def _on_toggle_sidebar(self, button):
        """Toggle the visibility of the sidebar content."""
        is_visible = self.content_paned.get_visible()
        self.content_paned.set_visible(not is_visible)

        if not is_visible:
            self.toggle_button.set_child(self.toggle_open_image)
        else:
            self.toggle_button.set_child(self.toggle_close_image)

        self.emit('sidebar-toggled', not is_visible)

    def _on_paned_mapped(self, paned):
        """Re-clamp paned position once actual widget height is known."""
        def _clamp():
            paned_h = self.content_paned.get_height()
            if paned_h > 0:
                max_pos = max(120, paned_h - 220)
                pos = self.content_paned.get_position()
                if pos > max_pos:
                    self.content_paned.set_position(max_pos)
                elif pos < 120:
                    self.content_paned.set_position(120)
            return False

        GLib.idle_add(_clamp)
