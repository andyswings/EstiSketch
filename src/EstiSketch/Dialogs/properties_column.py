"""Column / post properties widget for EstiSketch."""

from __future__ import annotations

from typing import Any

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gdk, GObject, Gtk  # noqa: E402

from ..components import COLUMN_MATERIALS, Column  # noqa: E402
from ..geometry.columns import (  # noqa: E402
    create_door_centered_constraint,
    get_constraints_for_column,
    solve_column_constraints,
)
from ..measurement_utils import format_metric, is_metric  # noqa: E402
from .unit_widgets import LengthSpinAdapter  # noqa: E402


class ColumnPropertiesWidget(Gtk.Box):
    """Inspector widget for viewing and editing selected :class:`Column` objects."""

    __gsignals__ = {
        "property-changed": (GObject.SignalFlags.RUN_FIRST, None, ()),
    }

    def __init__(self) -> None:
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        self.current_columns: list[Column] = []
        self.canvas: Any = None
        self._block_updates = False
        self._active_constraint: Any = None
        self._door_options: list[tuple[str, str]] = []
        self._layer_ids: list[str] = []

        def _add_row(
            parent_box: Gtk.Box,
            label_text: str,
            widget: Gtk.Widget,
            extra: Gtk.Widget | None = None,
        ) -> Gtk.Label:
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
            lbl = Gtk.Label(label=label_text, xalign=0.0)
            lbl.set_size_request(105, -1)
            if hasattr(widget, "set_hexpand"):
                widget.set_hexpand(True)
            row.append(lbl)
            row.append(widget)
            if extra is not None:
                row.append(extra)
            parent_box.append(row)
            return lbl

        # --- Geometry & Position ---
        geom_frame = Gtk.Frame(label="Column / Post Geometry")
        geom_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        geom_box.set_margin_top(6)
        geom_box.set_margin_bottom(6)
        geom_box.set_margin_start(6)
        geom_box.set_margin_end(6)
        geom_frame.set_child(geom_box)
        self.append(geom_frame)

        self.shape_combo = Gtk.ComboBoxText()
        self.shape_combo.append("square", "Square")
        self.shape_combo.append("rectangular", "Rectangular")
        self.shape_combo.append("round", "Round")
        self.shape_combo.connect("changed", self._on_shape_changed)
        _add_row(geom_box, "Shape:", self.shape_combo)

        self.width_spin = Gtk.SpinButton.new_with_range(0.5, 60.0, 0.5)
        self.width_spin.set_digits(2)
        self.width_spin.connect("value-changed", self._on_dim_changed)
        w_lbl = _add_row(geom_box, "Width / Dia (in):", self.width_spin)
        self._width_adapter = LengthSpinAdapter(
            self.width_spin, 0.5, 60.0, 0.5, 2, initial_in=5.5,
            label=w_lbl, label_template="Width / Dia ({unit}):",
        )

        self.depth_spin = Gtk.SpinButton.new_with_range(0.5, 60.0, 0.5)
        self.depth_spin.set_digits(2)
        self.depth_spin.connect("value-changed", self._on_dim_changed)
        d_lbl = _add_row(geom_box, "Depth (in):", self.depth_spin)
        self._depth_adapter = LengthSpinAdapter(
            self.depth_spin, 0.5, 60.0, 0.5, 2, initial_in=5.5,
            label=d_lbl, label_template="Depth ({unit}):",
        )

        self.height_spin = Gtk.SpinButton.new_with_range(6.0, 360.0, 1.0)
        self.height_spin.set_digits(2)
        self.height_spin.connect("value-changed", self._on_dim_changed)
        h_lbl = _add_row(geom_box, "Height (in):", self.height_spin)
        self._height_adapter = LengthSpinAdapter(
            self.height_spin, 6.0, 360.0, 1.0, 2, initial_in=96.0,
            label=h_lbl, label_template="Height ({unit}):",
        )

        self.base_elev_spin = Gtk.SpinButton.new_with_range(-120.0, 360.0, 1.0)
        self.base_elev_spin.set_digits(2)
        self.base_elev_spin.connect("value-changed", self._on_dim_changed)
        be_lbl = _add_row(geom_box, "Base Elev (in):", self.base_elev_spin)
        self._base_elev_adapter = LengthSpinAdapter(
            self.base_elev_spin, -120.0, 360.0, 1.0, 2, initial_in=0.0,
            label=be_lbl, label_template="Base Elev ({unit}):",
        )

        rot_btn = Gtk.Button(label="↻ 90°")
        rot_btn.connect("clicked", self._on_rotate_90_clicked)
        self.rot_spin = Gtk.SpinButton.new_with_range(0.0, 359.0, 15.0)
        self.rot_spin.set_wrap(True)
        self.rot_spin.connect("value-changed", self._on_dim_changed)
        _add_row(geom_box, "Rotation (°):", self.rot_spin, extra=rot_btn)

        self.pos_x_spin = Gtk.SpinButton.new_with_range(-100000.0, 100000.0, 1.0)
        self.pos_x_spin.set_digits(2)
        self.pos_x_spin.connect("value-changed", self._on_position_changed)
        px_lbl = _add_row(geom_box, "Center X (in):", self.pos_x_spin)
        self._pos_x_adapter = LengthSpinAdapter(
            self.pos_x_spin, -100000.0, 100000.0, 1.0, 2, initial_in=0.0,
            label=px_lbl, label_template="Center X ({unit}):",
        )

        self.pos_y_spin = Gtk.SpinButton.new_with_range(-100000.0, 100000.0, 1.0)
        self.pos_y_spin.set_digits(2)
        self.pos_y_spin.connect("value-changed", self._on_position_changed)
        py_lbl = _add_row(geom_box, "Center Y (in):", self.pos_y_spin)
        self._pos_y_adapter = LengthSpinAdapter(
            self.pos_y_spin, -100000.0, 100000.0, 1.0, 2, initial_in=0.0,
            label=py_lbl, label_template="Center Y ({unit}):",
        )

        # --- Appearance ---
        app_frame = Gtk.Frame(label="Material & Trim")
        app_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        app_box.set_margin_top(6)
        app_box.set_margin_bottom(6)
        app_box.set_margin_start(6)
        app_box.set_margin_end(6)
        app_frame.set_child(app_box)
        self.append(app_frame)

        self.material_combo = Gtk.ComboBoxText()
        for mat_key, mat_label in COLUMN_MATERIALS:
            self.material_combo.append(mat_key, mat_label)
        self.material_combo.connect("changed", self._on_material_changed)
        _add_row(app_box, "Material:", self.material_combo)

        self.color_btn = Gtk.ColorButton()
        self.color_btn.connect("color-set", self._on_color_set)
        clear_color_btn = Gtk.Button(label="Default")
        clear_color_btn.connect("clicked", self._on_color_clear)
        _add_row(app_box, "Color Override:", self.color_btn, extra=clear_color_btn)

        trim_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        self.base_trim_check = Gtk.CheckButton(label="Base Trim")
        self.base_trim_check.connect("toggled", self._on_trim_changed)
        self.capital_check = Gtk.CheckButton(label="Capital")
        self.capital_check.connect("toggled", self._on_trim_changed)
        self.fit_to_roof_check = Gtk.CheckButton(label="Fit Top to Roof")
        self.fit_to_roof_check.connect("toggled", self._on_trim_changed)
        trim_row.append(self.base_trim_check)
        trim_row.append(self.capital_check)
        trim_row.append(self.fit_to_roof_check)
        app_box.append(trim_row)

        # --- Symmetry Constraint ---
        self.constraint_frame = Gtk.Frame(label="Symmetry Constraint")
        c_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        c_box.set_margin_top(6)
        c_box.set_margin_bottom(6)
        c_box.set_margin_start(6)
        c_box.set_margin_end(6)
        self.constraint_frame.set_child(c_box)
        self.append(self.constraint_frame)

        self.constraint_status_lbl = Gtk.Label(label="No active symmetry constraint", xalign=0.0)
        self.constraint_status_lbl.set_wrap(True)
        c_box.append(self.constraint_status_lbl)

        self.active_constraint_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        self.half_span_spin = Gtk.SpinButton.new_with_range(1.0, 600.0, 1.0)
        self.half_span_spin.set_digits(2)
        self.half_span_spin.connect("value-changed", self._on_constraint_offsets_changed)
        hs_lbl = _add_row(self.active_constraint_box, "Half-Spacing (in):", self.half_span_spin)
        self._half_span_adapter = LengthSpinAdapter(
            self.half_span_spin, 1.0, 600.0, 1.0, 2, initial_in=24.0,
            label=hs_lbl, label_template="Half-Spacing ({unit}):",
        )

        self.perp_offset_spin = Gtk.SpinButton.new_with_range(-240.0, 240.0, 1.0)
        self.perp_offset_spin.set_digits(2)
        self.perp_offset_spin.connect("value-changed", self._on_constraint_offsets_changed)
        po_lbl = _add_row(self.active_constraint_box, "Wall Offset (in):", self.perp_offset_spin)
        self._perp_offset_adapter = LengthSpinAdapter(
            self.perp_offset_spin, -240.0, 240.0, 1.0, 2, initial_in=0.0,
            label=po_lbl, label_template="Wall Offset ({unit}):",
        )

        self.remove_constraint_btn = Gtk.Button(label="Remove Symmetry Constraint")
        self.remove_constraint_btn.connect("clicked", self._on_remove_constraint_clicked)
        self.active_constraint_box.append(self.remove_constraint_btn)
        c_box.append(self.active_constraint_box)

        self.create_constraint_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        self.door_combo = Gtk.ComboBoxText()
        _add_row(self.create_constraint_box, "Anchor Door:", self.door_combo)
        self.center_door_btn = Gtk.Button(label="Center Selected Columns on Door")
        self.center_door_btn.connect("clicked", self._on_center_on_door_clicked)
        self.create_constraint_box.append(self.center_door_btn)
        c_box.append(self.create_constraint_box)

        # --- Metadata ---
        meta_frame = Gtk.Frame(label="Metadata")
        meta_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        meta_box.set_margin_top(6)
        meta_box.set_margin_bottom(6)
        meta_box.set_margin_start(6)
        meta_box.set_margin_end(6)
        meta_frame.set_child(meta_box)
        self.append(meta_frame)

        self.name_entry = Gtk.Entry()
        self.name_entry.connect("changed", self._on_meta_changed)
        _add_row(meta_box, "Custom Name:", self.name_entry)

        self.comment_entry = Gtk.Entry()
        self.comment_entry.connect("changed", self._on_meta_changed)
        _add_row(meta_box, "Comment:", self.comment_entry)

        self.layer_combo = Gtk.ComboBoxText()
        self.layer_combo.connect("changed", self._on_layer_changed)
        _add_row(meta_box, "Layer:", self.layer_combo)

        flags_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        self.visible_check = Gtk.CheckButton(label="Visible")
        self.visible_check.connect("toggled", self._on_flags_changed)
        self.locked_check = Gtk.CheckButton(label="Locked")
        self.locked_check.connect("toggled", self._on_flags_changed)
        flags_row.append(self.visible_check)
        flags_row.append(self.locked_check)
        meta_box.append(flags_row)

    def _commit(self, *, save_undo: bool = True) -> None:
        if self.canvas is not None:
            if save_undo and hasattr(self.canvas, "save_state"):
                self.canvas.save_state()
            if hasattr(self.canvas, "emit"):
                self.canvas.emit("content-changed")
            self.canvas.queue_draw()
        self.emit("property-changed")

    def _refresh_constraint_ui(self) -> None:
        self._active_constraint = None
        self._door_options = []
        if not self.current_columns or self.canvas is None:
            self.active_constraint_box.set_visible(False)
            self.create_constraint_box.set_visible(False)
            self.constraint_status_lbl.set_text("No active symmetry constraint")
            return

        first = self.current_columns[0]
        constraints = get_constraints_for_column(self.canvas, first.identifier)
        if constraints:
            c = constraints[0]
            self._active_constraint = c
            self.constraint_status_lbl.set_text(
                f"Centered on anchor '{c.anchor_id}'"
            )
            self._half_span_adapter.set_inches(abs(float(c.along_offset)))
            self._perp_offset_adapter.set_inches(float(c.perp_offset))
            self.active_constraint_box.set_visible(True)
            self.create_constraint_box.set_visible(False)
            return

        self.active_constraint_box.set_visible(False)
        if len(self.current_columns) == 2:
            self.door_combo.remove_all()
            for idx, entry in enumerate(getattr(self.canvas, "doors", []) or []):
                if not isinstance(entry, tuple) or len(entry) < 2:
                    continue
                door = entry[1]
                did = getattr(door, "identifier", "")
                if not did:
                    continue
                w_in = float(getattr(door, "width", 36) or 36)
                w_txt = format_metric(w_in) if is_metric() else f'{int(w_in)}"'
                cname = getattr(door, "custom_name", "") or f"Door #{idx + 1} ({w_txt})"
                self._door_options.append((did, cname))
                self.door_combo.append(did, cname)
            for idx, entry in enumerate(getattr(self.canvas, "windows", []) or []):
                if not isinstance(entry, tuple) or len(entry) < 2:
                    continue
                win = entry[1]
                wid = getattr(win, "identifier", "")
                if not wid:
                    continue
                w_in = float(getattr(win, "width", 36) or 36)
                w_txt = format_metric(w_in) if is_metric() else f'{int(w_in)}"'
                cname = getattr(win, "custom_name", "") or f"Window #{idx + 1} ({w_txt})"
                self._door_options.append((wid, cname))
                self.door_combo.append(wid, cname)

            if self._door_options:
                self.door_combo.set_active(0)
                self.constraint_status_lbl.set_text(
                    "2 columns selected — link symmetrically to a door:"
                )
                self.create_constraint_box.set_visible(True)
            else:
                self.constraint_status_lbl.set_text(
                    "Add a door to center these 2 columns around it."
                )
                self.create_constraint_box.set_visible(False)
        else:
            self.constraint_status_lbl.set_text(
                "Select 2 columns to center them symmetrically on a door."
            )
            self.create_constraint_box.set_visible(False)

    def refresh_unit_labels(self) -> None:
        """Refresh all column length spin adapters and symmetry constraint UI."""
        was_blocked = self._block_updates
        self._block_updates = True
        try:
            for adapter in (
                self._width_adapter,
                self._depth_adapter,
                self._height_adapter,
                self._base_elev_adapter,
                self._pos_x_adapter,
                self._pos_y_adapter,
                self._half_span_adapter,
                self._perp_offset_adapter,
            ):
                adapter.refresh_units()
            self._refresh_constraint_ui()
        finally:
            self._block_updates = was_blocked

    def _refresh_layers_combo(self, active_layer_id: str) -> None:
        self.layer_combo.remove_all()
        self._layer_ids = []
        for layer in getattr(self.canvas, "layers", []) or []:
            lid = str(getattr(layer, "id", "") or "")
            lname = str(getattr(layer, "name", lid) or lid)
            if lid:
                self._layer_ids.append(lid)
                self.layer_combo.append(lid, lname)
        if active_layer_id and active_layer_id in self._layer_ids:
            self.layer_combo.set_active_id(active_layer_id)
        elif self._layer_ids:
            self.layer_combo.set_active(0)

    def set_columns(self, columns: list[Column] | Column) -> None:
        """Populate inspector controls from one or more :class:`Column` objects."""
        self._block_updates = True
        try:
            self.current_columns = list(columns) if isinstance(columns, list) else [columns]
            if not self.current_columns:
                self._refresh_constraint_ui()
                return
            first = self.current_columns[0]
            if not self.shape_combo.set_active_id(first.shape):
                self.shape_combo.set_active_id("square")
            self._width_adapter.set_inches(float(first.width))
            self._depth_adapter.set_inches(float(first.effective_depth))
            self.depth_spin.set_sensitive(first.shape == "rectangular")
            self._height_adapter.set_inches(float(first.height))
            self._base_elev_adapter.set_inches(float(first.base_elevation))
            self.rot_spin.set_value(float(first.rotation) % 360.0)
            self._pos_x_adapter.set_inches(float(first.x))
            self._pos_y_adapter.set_inches(float(first.y))
            single_pos = len(self.current_columns) == 1
            self.pos_x_spin.set_sensitive(single_pos)
            self.pos_y_spin.set_sensitive(single_pos)

            if not self.material_combo.set_active_id(first.material):
                self.material_combo.set_active_id("wood")
            rgba = Gdk.RGBA()
            if first.color is not None:
                rgba.red, rgba.green, rgba.blue, rgba.alpha = (
                    float(first.color[0]),
                    float(first.color[1]),
                    float(first.color[2]),
                    1.0,
                )
            else:
                rgba.red, rgba.green, rgba.blue, rgba.alpha = (0.76, 0.58, 0.36, 1.0)
            self.color_btn.set_rgba(rgba)

            self.base_trim_check.set_active(bool(first.has_base_trim))
            self.capital_check.set_active(bool(first.has_capital))
            self.fit_to_roof_check.set_active(bool(getattr(first, "fit_to_roof", True)))
            self.name_entry.set_text(str(getattr(first, "custom_name", "") or ""))
            self.comment_entry.set_text(str(getattr(first, "comment", "") or ""))
            self.visible_check.set_active(bool(getattr(first, "visible", True)))
            self.locked_check.set_active(bool(getattr(first, "locked", False)))
            self._refresh_layers_combo(str(getattr(first, "layer_id", "") or ""))
            self._refresh_constraint_ui()
        finally:
            self._block_updates = False

    def _on_shape_changed(self, combo: Gtk.ComboBoxText) -> None:
        if self._block_updates or not self.current_columns:
            return
        shape = combo.get_active_id() or "square"
        self.depth_spin.set_sensitive(shape == "rectangular")
        for col in self.current_columns:
            col.shape = shape
            if shape in ("square", "round"):
                col.depth = col.width
        if shape in ("square", "round"):
            self._block_updates = True
            self._depth_adapter.set_inches(float(self._width_adapter.get_inches()))
            self._block_updates = False
        self._commit()

    def _on_dim_changed(self, spin: Gtk.SpinButton) -> None:
        if self._block_updates or not self.current_columns:
            return
        w = float(self._width_adapter.read_inches())
        d = float(self._depth_adapter.read_inches())
        h = float(self._height_adapter.read_inches())
        be = float(self._base_elev_adapter.read_inches())
        rot = float(self.rot_spin.get_value()) % 360.0
        clear_fit = spin is self.height_spin and any(
            getattr(col, "fit_to_roof", True) for col in self.current_columns
        )
        for col in self.current_columns:
            col.width = w
            col.depth = w if col.shape in ("square", "round") else d
            col.height = h
            col.base_elevation = be
            col.rotation = rot
            if clear_fit:
                col.fit_to_roof = False
        if clear_fit:
            self._block_updates = True
            try:
                self.fit_to_roof_check.set_active(False)
            finally:
                self._block_updates = False
        self._commit()

    def _on_rotate_90_clicked(self, _btn: Gtk.Button) -> None:
        if self._block_updates or not self.current_columns:
            return
        self.rot_spin.set_value((float(self.rot_spin.get_value()) + 90.0) % 360.0)

    def _on_position_changed(self, _spin: Gtk.SpinButton) -> None:
        if self._block_updates or len(self.current_columns) != 1:
            return
        col = self.current_columns[0]
        col.x = float(self._pos_x_adapter.read_inches())
        col.y = float(self._pos_y_adapter.read_inches())
        if self.canvas is not None and col.identifier:
            solve_column_constraints(self.canvas, moved_ids={col.identifier})
        self._commit()

    def _on_material_changed(self, combo: Gtk.ComboBoxText) -> None:
        if self._block_updates or not self.current_columns:
            return
        mat = combo.get_active_id() or "wood"
        for col in self.current_columns:
            col.material = mat
        self._commit()

    def _on_color_set(self, btn: Gtk.ColorButton) -> None:
        if self._block_updates or not self.current_columns:
            return
        rgba = btn.get_rgba()
        rgb = (float(rgba.red), float(rgba.green), float(rgba.blue))
        for col in self.current_columns:
            col.color = rgb
        self._commit()

    def _on_color_clear(self, _btn: Gtk.Button) -> None:
        if self._block_updates or not self.current_columns:
            return
        for col in self.current_columns:
            col.color = None
        self._commit()

    def _on_trim_changed(self, _btn: Gtk.CheckButton) -> None:
        if self._block_updates or not self.current_columns:
            return
        bt = bool(self.base_trim_check.get_active())
        cap = bool(self.capital_check.get_active())
        ftr = bool(self.fit_to_roof_check.get_active())
        for col in self.current_columns:
            col.has_base_trim = bt
            col.has_capital = cap
            col.fit_to_roof = ftr
        self._commit()

    def _on_constraint_offsets_changed(self, _spin: Gtk.SpinButton) -> None:
        if self._block_updates or self._active_constraint is None or self.canvas is None:
            return
        sign = -1.0 if float(self._active_constraint.along_offset) < 0.0 else 1.0
        self._active_constraint.along_offset = sign * float(self._half_span_adapter.read_inches())
        self._active_constraint.perp_offset = float(self._perp_offset_adapter.read_inches())
        solve_column_constraints(self.canvas, moved_ids={self._active_constraint.anchor_id})
        if self.current_columns:
            self._block_updates = True
            self._pos_x_adapter.set_inches(float(self.current_columns[0].x))
            self._pos_y_adapter.set_inches(float(self.current_columns[0].y))
            self._block_updates = False
        self._commit()

    def _on_remove_constraint_clicked(self, _btn: Gtk.Button) -> None:
        if not self.current_columns or self.canvas is None:
            return
        ids = {c.identifier for c in self.current_columns if getattr(c, "identifier", "")}
        if hasattr(self.canvas, "remove_column_constraints_for"):
            self.canvas.remove_column_constraints_for(ids)
        self._block_updates = True
        self._refresh_constraint_ui()
        self._block_updates = False
        self.emit("property-changed")

    def _on_center_on_door_clicked(self, _btn: Gtk.Button) -> None:
        if len(self.current_columns) != 2 or self.canvas is None:
            return
        anchor_id = self.door_combo.get_active_id()
        if not anchor_id:
            return
        create_door_centered_constraint(
            self.canvas,
            anchor_id,
            self.current_columns[0],
            self.current_columns[1],
            existing_ids=getattr(self.canvas, "existing_ids", None),
        )
        self._block_updates = True
        self._refresh_constraint_ui()
        self._block_updates = False
        self._commit()

    def _on_meta_changed(self, _entry: Gtk.Entry) -> None:
        if self._block_updates or not self.current_columns:
            return
        name = self.name_entry.get_text()
        comment = self.comment_entry.get_text()
        for col in self.current_columns:
            col.custom_name = name
            col.comment = comment
        self._commit(save_undo=False)

    def _on_layer_changed(self, combo: Gtk.ComboBoxText) -> None:
        if self._block_updates or not self.current_columns:
            return
        lid = combo.get_active_id() or ""
        if not lid:
            return
        for col in self.current_columns:
            col.layer_id = lid
        self._commit()

    def _on_flags_changed(self, _btn: Gtk.CheckButton) -> None:
        if self._block_updates or not self.current_columns:
            return
        vis = bool(self.visible_check.get_active())
        locked = bool(self.locked_check.get_active())
        for col in self.current_columns:
            col.visible = vis
            col.locked = locked
        self._commit()
