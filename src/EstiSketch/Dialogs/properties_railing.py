"""Railing / Guardrail properties widget for EstiSketch."""

from __future__ import annotations

from typing import Any

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gdk, GObject, Gtk  # noqa: E402

from ..components import (  # noqa: E402
    RAILING_MATERIALS,
    RAILING_STYLES,
    Railing,
)
from ..geometry.railings import (  # noqa: E402
    compute_railing_post_positions,
    format_railing_callout,
)
from ..measurement_utils import MeasurementConverter, format_length_compact  # noqa: E402
from .unit_widgets import LengthSpinAdapter  # noqa: E402


class RailingPropertiesWidget(Gtk.Box):
    """Inspector widget for viewing and editing selected :class:`Railing` objects."""

    __gsignals__ = {
        "property-changed": (GObject.SignalFlags.RUN_FIRST, None, ()),
    }

    def __init__(self) -> None:
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        self.current_railings: list[Railing] = []
        self.canvas: Any = None
        self._block_updates = False
        self._layer_ids: list[str] = []

        def _add_row(
            parent_box: Gtk.Box,
            label_text: str,
            widget: Gtk.Widget,
            extra: Gtk.Widget | None = None,
        ) -> Gtk.Label:
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
            lbl = Gtk.Label(label=label_text, xalign=0.0)
            lbl.set_size_request(116, -1)
            if hasattr(widget, "set_hexpand"):
                widget.set_hexpand(True)
            row.append(lbl)
            row.append(widget)
            if extra is not None:
                row.append(extra)
            parent_box.append(row)
            return lbl

        def _make_section(title: str) -> Gtk.Box:
            frame = Gtk.Frame(label=title)
            box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
            for setter in (
                box.set_margin_top,
                box.set_margin_bottom,
                box.set_margin_start,
                box.set_margin_end,
            ):
                setter(6)
            frame.set_child(box)
            self.append(frame)
            return box

        # --- Style & Material ---
        style_box = _make_section("Guardrail Style & Material")

        self.style_combo = Gtk.ComboBoxText()
        for key, label in RAILING_STYLES:
            self.style_combo.append(key, label)
        self.style_combo.connect("changed", self._on_style_changed)
        _add_row(style_box, "Style:", self.style_combo)

        self.material_combo = Gtk.ComboBoxText()
        for key, label in RAILING_MATERIALS:
            self.material_combo.append(key, label)
        self.material_combo.connect("changed", self._on_material_changed)
        _add_row(style_box, "Material:", self.material_combo)

        self.color_btn = Gtk.ColorButton()
        self.color_btn.connect("color-set", self._on_color_set)
        clear_color_btn = Gtk.Button(label="Default")
        clear_color_btn.connect("clicked", self._on_color_clear)
        _add_row(style_box, "Color Override:", self.color_btn, extra=clear_color_btn)

        # --- Height, Elevation & Dimensions ---
        dim_box = _make_section("Height, Elevation & Dimensions")

        preset_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        self._preset_36_btn = Gtk.Button(label=f"{format_length_compact(36.0)} (Res.)")
        self._preset_36_btn.connect("clicked", lambda _b: self._apply_height_preset(36.0))
        self._preset_42_btn = Gtk.Button(label=f"{format_length_compact(42.0)} (Deck)")
        self._preset_42_btn.connect("clicked", lambda _b: self._apply_height_preset(42.0))
        preset_row.append(self._preset_36_btn)
        preset_row.append(self._preset_42_btn)
        _add_row(dim_box, "Height Presets:", preset_row)

        self.height_spin = Gtk.SpinButton.new_with_range(12.0, 84.0, 1.0)
        self.height_spin.set_digits(1)
        self.height_spin.connect("value-changed", self._on_dim_changed)
        h_lbl = _add_row(dim_box, "Height (in):", self.height_spin)
        self._height_adapter = LengthSpinAdapter(
            self.height_spin, 12.0, 84.0, 1.0, 1, initial_in=36.0,
            label=h_lbl, label_template="Height ({unit}):",
        )

        self.elevation_spin = Gtk.SpinButton.new_with_range(-120.0, 360.0, 1.0)
        self.elevation_spin.set_digits(2)
        self.elevation_spin.connect("value-changed", self._on_dim_changed)
        el_lbl = _add_row(dim_box, "Base Elev (in):", self.elevation_spin)
        self._elevation_adapter = LengthSpinAdapter(
            self.elevation_spin, -120.0, 360.0, 1.0, 2, initial_in=0.0,
            label=el_lbl, label_template="Base Elev ({unit}):",
        )

        self.rail_width_spin = Gtk.SpinButton.new_with_range(1.5, 12.0, 0.25)
        self.rail_width_spin.set_digits(2)
        self.rail_width_spin.connect("value-changed", self._on_dim_changed)
        rw_lbl = _add_row(dim_box, "Rail Width (in):", self.rail_width_spin)
        self._rail_width_adapter = LengthSpinAdapter(
            self.rail_width_spin, 1.5, 12.0, 0.25, 2, initial_in=3.5,
            label=rw_lbl, label_template="Rail Width ({unit}):",
        )

        self.post_size_spin = Gtk.SpinButton.new_with_range(1.5, 12.0, 0.25)
        self.post_size_spin.set_digits(2)
        self.post_size_spin.connect("value-changed", self._on_dim_changed)
        ps_lbl = _add_row(dim_box, "Post Size (in):", self.post_size_spin)
        self._post_size_adapter = LengthSpinAdapter(
            self.post_size_spin, 1.5, 12.0, 0.25, 2, initial_in=3.5,
            label=ps_lbl, label_template="Post Size ({unit}):",
        )

        self.post_spacing_spin = Gtk.SpinButton.new_with_range(12.0, 144.0, 2.0)
        self.post_spacing_spin.set_digits(1)
        self.post_spacing_spin.connect("value-changed", self._on_dim_changed)
        psp_lbl = _add_row(dim_box, "Max Post Spc (in):", self.post_spacing_spin)
        self._post_spacing_adapter = LengthSpinAdapter(
            self.post_spacing_spin, 12.0, 144.0, 2.0, 1, initial_in=72.0,
            label=psp_lbl, label_template="Max Post Spc ({unit}):",
        )

        self.baluster_spacing_spin = Gtk.SpinButton.new_with_range(1.5, 18.0, 0.5)
        self.baluster_spacing_spin.set_digits(1)
        self.baluster_spacing_spin.connect("value-changed", self._on_dim_changed)
        bsp_lbl = _add_row(dim_box, "Infill Spc (in):", self.baluster_spacing_spin)
        self._baluster_spacing_adapter = LengthSpinAdapter(
            self.baluster_spacing_spin, 1.5, 18.0, 0.5, 1, initial_in=4.0,
            label=bsp_lbl, label_template="Infill Spc ({unit}):",
        )

        self.bottom_clear_spin = Gtk.SpinButton.new_with_range(0.0, 12.0, 0.25)
        self.bottom_clear_spin.set_digits(2)
        self.bottom_clear_spin.connect("value-changed", self._on_dim_changed)
        bc_lbl = _add_row(dim_box, "Bottom Gap (in):", self.bottom_clear_spin)
        self._bottom_clear_adapter = LengthSpinAdapter(
            self.bottom_clear_spin, 0.0, 12.0, 0.25, 2, initial_in=2.0,
            label=bc_lbl, label_template="Bottom Gap ({unit}):",
        )

        self.summary_label = Gtk.Label(label="Length: —", xalign=0.0)
        dim_box.append(self.summary_label)

        # --- Posts & Endpoints ---
        end_box = _make_section("Posts & Endpoints")

        posts_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        self.start_post_check = Gtk.CheckButton(label="Start Post")
        self.start_post_check.connect("toggled", self._on_posts_toggled)
        self.end_post_check = Gtk.CheckButton(label="End Post")
        self.end_post_check.connect("toggled", self._on_posts_toggled)
        posts_row.append(self.start_post_check)
        posts_row.append(self.end_post_check)
        end_box.append(posts_row)

        self.start_x_spin = Gtk.SpinButton.new_with_range(-100000.0, 100000.0, 1.0)
        self.start_x_spin.set_digits(2)
        self.start_x_spin.connect("value-changed", self._on_endpoints_changed)
        sx_lbl = _add_row(end_box, "Start X (in):", self.start_x_spin)
        self._start_x_adapter = LengthSpinAdapter(
            self.start_x_spin, -100000.0, 100000.0, 1.0, 2, initial_in=0.0,
            label=sx_lbl, label_template="Start X ({unit}):",
        )

        self.start_y_spin = Gtk.SpinButton.new_with_range(-100000.0, 100000.0, 1.0)
        self.start_y_spin.set_digits(2)
        self.start_y_spin.connect("value-changed", self._on_endpoints_changed)
        sy_lbl = _add_row(end_box, "Start Y (in):", self.start_y_spin)
        self._start_y_adapter = LengthSpinAdapter(
            self.start_y_spin, -100000.0, 100000.0, 1.0, 2, initial_in=0.0,
            label=sy_lbl, label_template="Start Y ({unit}):",
        )

        self.end_x_spin = Gtk.SpinButton.new_with_range(-100000.0, 100000.0, 1.0)
        self.end_x_spin.set_digits(2)
        self.end_x_spin.connect("value-changed", self._on_endpoints_changed)
        ex_lbl = _add_row(end_box, "End X (in):", self.end_x_spin)
        self._end_x_adapter = LengthSpinAdapter(
            self.end_x_spin, -100000.0, 100000.0, 1.0, 2, initial_in=0.0,
            label=ex_lbl, label_template="End X ({unit}):",
        )

        self.end_y_spin = Gtk.SpinButton.new_with_range(-100000.0, 100000.0, 1.0)
        self.end_y_spin.set_digits(2)
        self.end_y_spin.connect("value-changed", self._on_endpoints_changed)
        ey_lbl = _add_row(end_box, "End Y (in):", self.end_y_spin)
        self._end_y_adapter = LengthSpinAdapter(
            self.end_y_spin, -100000.0, 100000.0, 1.0, 2, initial_in=0.0,
            label=ey_lbl, label_template="End Y ({unit}):",
        )

        flip_btn = Gtk.Button(label="Flip Start / End")
        flip_btn.connect("clicked", self._on_flip_clicked)
        end_box.append(flip_btn)

        # --- Metadata ---
        meta_box = _make_section("Appearance & Metadata")

        self.show_label_check = Gtk.CheckButton(label="Show 2D Plan Callout")
        self.show_label_check.connect("toggled", self._on_show_label_changed)
        meta_box.append(self.show_label_check)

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

    def _is_railing_locked(self, rail: Railing) -> bool:
        if self.canvas is not None and hasattr(self.canvas, "is_object_on_locked_layer"):
            return bool(self.canvas.is_object_on_locked_layer(rail))
        return bool(getattr(rail, "locked", False))

    def _editable_railings(self) -> list[Railing]:
        return [r for r in self.current_railings if not self._is_railing_locked(r)]

    def _refresh_readouts(self) -> None:
        if not self.current_railings:
            self.summary_label.set_text("Length: —")
            return
        first = self.current_railings[0]
        len_str = MeasurementConverter.format_measurement(first.length, use_fraction=False)
        n_posts = len(compute_railing_post_positions(first))
        self.summary_label.set_text(
            f"Length: {len_str}  |  Posts: {n_posts}  |  {format_railing_callout(first)}"
        )

    def refresh_unit_labels(self) -> None:
        """Refresh railing preset buttons, length spin adapters, and summary readout."""
        was_blocked = self._block_updates
        self._block_updates = True
        try:
            for adapter in (
                self._height_adapter,
                self._elevation_adapter,
                self._rail_width_adapter,
                self._post_size_adapter,
                self._post_spacing_adapter,
                self._baluster_spacing_adapter,
                self._bottom_clear_adapter,
                self._start_x_adapter,
                self._start_y_adapter,
                self._end_x_adapter,
                self._end_y_adapter,
            ):
                adapter.refresh_units()
        finally:
            self._block_updates = was_blocked
        self._preset_36_btn.set_label(f"{format_length_compact(36.0)} (Res.)")
        self._preset_42_btn.set_label(f"{format_length_compact(42.0)} (Deck)")
        self._refresh_readouts()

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

    def _commit(self, *, save_undo: bool = True) -> None:
        self._refresh_readouts()
        if self.canvas is not None:
            if save_undo and hasattr(self.canvas, "save_state"):
                self.canvas.save_state()
            if hasattr(self.canvas, "emit"):
                self.canvas.emit("content-changed")
            self.canvas.queue_draw()
        self.emit("property-changed")

    def _ensure_undo_baseline(self) -> None:
        if all((
            self.canvas is not None,
            hasattr(self.canvas, "save_state"),
            not getattr(self.canvas, "undo_stack", None),
        )):
            self.canvas.save_state()

    def set_railings(self, railings: list[Railing] | Railing) -> None:
        """Populate inspector controls from one or more :class:`Railing` objects."""
        self._block_updates = True
        try:
            self.current_railings = (
                list(railings) if isinstance(railings, list) else [railings]
            )
            if not self.current_railings:
                self._refresh_readouts()
                return
            first = self.current_railings[0]
            if not self.style_combo.set_active_id(first.style):
                self.style_combo.set_active_id("baluster")
            if not self.material_combo.set_active_id(first.material):
                self.material_combo.set_active_id("wood")

            self._height_adapter.set_inches(float(first.height))
            self._elevation_adapter.set_inches(float(first.elevation))
            self._rail_width_adapter.set_inches(float(first.rail_width))
            self._post_size_adapter.set_inches(float(first.post_size))
            self._post_spacing_adapter.set_inches(float(first.post_spacing))
            self._baluster_spacing_adapter.set_inches(float(first.baluster_spacing))
            self._bottom_clear_adapter.set_inches(float(first.bottom_clearance))

            self.start_post_check.set_active(bool(first.include_start_post))
            self.end_post_check.set_active(bool(first.include_end_post))

            self._start_x_adapter.set_inches(float(first.start[0]))
            self._start_y_adapter.set_inches(float(first.start[1]))
            self._end_x_adapter.set_inches(float(first.end[0]))
            self._end_y_adapter.set_inches(float(first.end[1]))
            single = len(self.current_railings) == 1
            for sp in (self.start_x_spin, self.start_y_spin, self.end_x_spin, self.end_y_spin):
                sp.set_sensitive(single)

            rgba = Gdk.RGBA()
            if first.color is not None:
                rgba.red, rgba.green, rgba.blue, rgba.alpha = (
                    float(first.color[0]),
                    float(first.color[1]),
                    float(first.color[2]),
                    1.0,
                )
            else:
                rgba.red, rgba.green, rgba.blue, rgba.alpha = (0.72, 0.52, 0.32, 1.0)
            self.color_btn.set_rgba(rgba)

            self.show_label_check.set_active(bool(getattr(first, "show_label", False)))
            self.name_entry.set_text(str(getattr(first, "custom_name", "") or ""))
            self.comment_entry.set_text(str(getattr(first, "comment", "") or ""))
            self.visible_check.set_active(bool(getattr(first, "visible", True)))
            self.locked_check.set_active(bool(getattr(first, "locked", False)))
            self._refresh_layers_combo(str(getattr(first, "layer_id", "") or ""))
            self._refresh_readouts()
        finally:
            self._block_updates = False

    def _on_style_changed(self, combo: Gtk.ComboBoxText) -> None:
        if self._block_updates or not self.current_railings:
            return
        style = combo.get_active_id() or "baluster"
        editable = self._editable_railings()
        if not editable:
            return
        self._ensure_undo_baseline()
        for r in editable:
            r.style = style
        if self.canvas is not None:
            self.canvas.active_railing_style = style
        self._commit()

    def _on_material_changed(self, combo: Gtk.ComboBoxText) -> None:
        if self._block_updates or not self.current_railings:
            return
        mat = combo.get_active_id() or "wood"
        editable = self._editable_railings()
        if not editable:
            return
        self._ensure_undo_baseline()
        for r in editable:
            r.material = mat
        if self.canvas is not None:
            self.canvas.active_railing_material = mat
        self._commit()

    def _apply_height_preset(self, height_in: float) -> None:
        if self._block_updates or not self.current_railings:
            return
        self._height_adapter.set_inches(height_in)
        self._on_dim_changed(self.height_spin)

    def _on_dim_changed(self, _spin: Gtk.SpinButton) -> None:
        if self._block_updates or not self.current_railings:
            return
        editable = self._editable_railings()
        if not editable:
            return
        h = max(12.0, min(84.0, float(self._height_adapter.read_inches())))
        elev = float(self._elevation_adapter.read_inches())
        rw = max(1.5, float(self._rail_width_adapter.read_inches()))
        ps = max(1.5, float(self._post_size_adapter.read_inches()))
        psp = max(12.0, float(self._post_spacing_adapter.read_inches()))
        bsp = max(1.5, float(self._baluster_spacing_adapter.read_inches()))
        bc = max(0.0, float(self._bottom_clear_adapter.read_inches()))
        self._ensure_undo_baseline()
        for r in editable:
            r.height = h
            r.elevation = elev
            r.rail_width = rw
            r.post_size = ps
            r.post_spacing = psp
            r.baluster_spacing = bsp
            r.bottom_clearance = bc
        if self.canvas is not None:
            self.canvas.active_railing_height = h
            self.canvas.active_railing_elevation = elev
            self.canvas.active_railing_width = rw
            self.canvas.active_railing_post_size = ps
            self.canvas.active_railing_post_spacing = psp
            self.canvas.active_railing_baluster_spacing = bsp
            self.canvas.active_railing_bottom_clearance = bc
        self._commit()

    def _on_posts_toggled(self, _btn: Gtk.CheckButton) -> None:
        if self._block_updates or not self.current_railings:
            return
        editable = self._editable_railings()
        if not editable:
            return
        inc_s = bool(self.start_post_check.get_active())
        inc_e = bool(self.end_post_check.get_active())
        self._ensure_undo_baseline()
        for r in editable:
            r.include_start_post = inc_s
            r.include_end_post = inc_e
        self._commit()

    def _on_endpoints_changed(self, _spin: Gtk.SpinButton) -> None:
        if self._block_updates or len(self.current_railings) != 1:
            return
        rail = self.current_railings[0]
        if self._is_railing_locked(rail):
            return
        self._ensure_undo_baseline()
        rail.start = (
            float(self._start_x_adapter.read_inches()),
            float(self._start_y_adapter.read_inches()),
        )
        rail.end = (
            float(self._end_x_adapter.read_inches()),
            float(self._end_y_adapter.read_inches()),
        )
        self._commit()

    def _on_flip_clicked(self, _btn: Gtk.Button) -> None:
        if self._block_updates or not self.current_railings:
            return
        if self.canvas is not None and hasattr(self.canvas, "flip_selected_railings"):
            if self.canvas.flip_selected_railings():
                self.set_railings(self.current_railings)
                self.emit("property-changed")
            return
        editable = self._editable_railings()
        if not editable:
            return
        self._ensure_undo_baseline()
        for r in editable:
            r.start, r.end = r.end, r.start
            r.include_start_post, r.include_end_post = r.include_end_post, r.include_start_post
        self.set_railings(self.current_railings)
        self._commit()

    def _on_color_set(self, btn: Gtk.ColorButton) -> None:
        if self._block_updates or not self.current_railings:
            return
        editable = self._editable_railings()
        if not editable:
            return
        rgba = btn.get_rgba()
        rgb = (float(rgba.red), float(rgba.green), float(rgba.blue))
        self._ensure_undo_baseline()
        for r in editable:
            r.color = rgb
        self._commit()

    def _on_color_clear(self, _btn: Gtk.Button) -> None:
        if self._block_updates or not self.current_railings:
            return
        editable = self._editable_railings()
        if not editable:
            return
        self._ensure_undo_baseline()
        for r in editable:
            r.color = None
        self._commit()

    def _on_show_label_changed(self, btn: Gtk.CheckButton) -> None:
        if self._block_updates or not self.current_railings:
            return
        editable = self._editable_railings()
        if not editable:
            return
        show = bool(btn.get_active())
        self._ensure_undo_baseline()
        for r in editable:
            r.show_label = show
        self._commit()

    def _on_meta_changed(self, _entry: Gtk.Entry) -> None:
        if self._block_updates or not self.current_railings:
            return
        editable = self._editable_railings()
        if not editable:
            return
        name = self.name_entry.get_text()
        comment = self.comment_entry.get_text()
        for r in editable:
            r.custom_name = name
            r.comment = comment
        self._commit(save_undo=False)

    def _on_layer_changed(self, combo: Gtk.ComboBoxText) -> None:
        if self._block_updates or not self.current_railings:
            return
        lid = combo.get_active_id() or ""
        if not lid:
            return
        editable = self._editable_railings()
        if not editable:
            return
        self._ensure_undo_baseline()
        for r in editable:
            r.layer_id = lid
        self._commit()

    def _on_flags_changed(self, _btn: Gtk.CheckButton) -> None:
        if self._block_updates or not self.current_railings:
            return
        vis = bool(self.visible_check.get_active())
        locked = bool(self.locked_check.get_active())
        self._ensure_undo_baseline()
        for r in self.current_railings:
            r.visible = vis
            r.locked = locked
        self._commit()
