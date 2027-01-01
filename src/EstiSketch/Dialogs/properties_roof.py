"""Roof and roof-line property editor widgets for PropertiesDock."""

from __future__ import annotations


import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gtk  # noqa: E402

from ..components import (  # noqa: E402
    CEILING_TYPES,
)
from ..geometry.ceilings import (  # noqa: E402
    normalize_ceiling_type,
)
from ..measurement_utils import (  # noqa: E402
    format_area_sqft,
    format_pitch,
)
from .properties_chrome import (  # noqa: E402
    _notify_canvas_changed,
)
from .unit_widgets import LengthSpinAdapter, PitchSpinAdapter  # noqa: E402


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
                from ..geometry.roof_complex import group_opposite_eave_sides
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

