"""Beam properties widget for EstiSketch."""

from __future__ import annotations

from typing import Any

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gdk, GObject, Gtk  # noqa: E402

from ..components import (  # noqa: E402
    BEAM_MATERIALS,
    BEAM_PROFILES,
    BEAM_TYPES,
    Beam,
)
from ..geometry.beams import format_beam_callout  # noqa: E402
from ..measurement_utils import format_length_compact, unit_suffix  # noqa: E402
from .unit_widgets import LengthSpinAdapter  # noqa: E402


class BeamPropertiesWidget(Gtk.Box):
    """Inspector widget for viewing and editing selected :class:`Beam` objects."""

    __gsignals__ = {
        "property-changed": (GObject.SignalFlags.RUN_FIRST, None, ()),
    }

    def __init__(self) -> None:
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        self.current_beams: list[Beam] = []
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
            lbl.set_size_request(112, -1)
            if hasattr(widget, "set_hexpand"):
                widget.set_hexpand(True)
            row.append(lbl)
            row.append(widget)
            if extra is not None:
                row.append(extra)
            parent_box.append(row)
            return lbl

        # --- Beam Type & Material ---
        type_frame = Gtk.Frame(label="Beam Classification & Profile")
        type_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        type_box.set_margin_top(6)
        type_box.set_margin_bottom(6)
        type_box.set_margin_start(6)
        type_box.set_margin_end(6)
        type_frame.set_child(type_box)
        self.append(type_frame)

        self.type_combo = Gtk.ComboBoxText()
        for key, label in BEAM_TYPES:
            self.type_combo.append(key, label)
        self.type_combo.connect("changed", self._on_type_changed)
        _add_row(type_box, "Beam Type:", self.type_combo)

        self.material_combo = Gtk.ComboBoxText()
        for key, label in BEAM_MATERIALS:
            self.material_combo.append(key, label)
        self.material_combo.connect("changed", self._on_material_changed)
        _add_row(type_box, "Material:", self.material_combo)

        self.profile_combo = Gtk.ComboBoxText()
        for key, label in BEAM_PROFILES:
            self.profile_combo.append(key, label)
        self.profile_combo.connect("changed", self._on_profile_changed)
        _add_row(type_box, "3D Profile:", self.profile_combo)

        # --- Section Dimensions & Elevation ---
        dim_frame = Gtk.Frame(label="Dimensions & Elevation")
        dim_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        dim_box.set_margin_top(6)
        dim_box.set_margin_bottom(6)
        dim_box.set_margin_start(6)
        dim_box.set_margin_end(6)
        dim_frame.set_child(dim_box)
        self.append(dim_frame)

        self.width_spin = Gtk.SpinButton.new_with_range(1.0, 48.0, 0.25)
        self.width_spin.set_digits(2)
        self.width_spin.connect("value-changed", self._on_dim_changed)
        w_lbl = _add_row(dim_box, "Width (in):", self.width_spin)
        self._width_adapter = LengthSpinAdapter(
            self.width_spin, 1.0, 48.0, 0.25, 2, initial_in=5.5,
            label=w_lbl, label_template="Width ({unit}):",
        )

        self.depth_spin = Gtk.SpinButton.new_with_range(2.0, 60.0, 0.25)
        self.depth_spin.set_digits(2)
        self.depth_spin.connect("value-changed", self._on_dim_changed)
        d_lbl = _add_row(dim_box, "Depth (in):", self.depth_spin)
        self._depth_adapter = LengthSpinAdapter(
            self.depth_spin, 2.0, 60.0, 0.25, 2, initial_in=9.25,
            label=d_lbl, label_template="Depth ({unit}):",
        )

        flush_btn = Gtk.Button(label="Flush Ceiling")
        flush_btn.connect("clicked", self._on_flush_ceiling_clicked)
        self.elevation_spin = Gtk.SpinButton.new_with_range(-120.0, 360.0, 1.0)
        self.elevation_spin.set_digits(2)
        self.elevation_spin.connect("value-changed", self._on_dim_changed)
        el_lbl = _add_row(dim_box, "Bottom Elev (in):", self.elevation_spin, extra=flush_btn)
        self._elevation_adapter = LengthSpinAdapter(
            self.elevation_spin, -120.0, 360.0, 1.0, 2, initial_in=84.0,
            label=el_lbl, label_template="Bottom Elev ({unit}):",
        )

        self.top_elev_label = Gtk.Label(
            label=f"Top Elev: {format_length_compact(96.0, imperial_decimals=1)}", xalign=0.0
        )
        dim_box.append(self.top_elev_label)

        self.span_label = Gtk.Label(
            label=(
                f"Span: {format_length_compact(0.0, imperial_decimals=1)} "
                f"(Total: {format_length_compact(0.0, imperial_decimals=1)})"
            ),
            xalign=0.0,
        )
        dim_box.append(self.span_label)

        # --- Cantilever Overhangs ---
        cant_frame = Gtk.Frame(label="Cantilever Extensions")
        cant_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        cant_box.set_margin_top(6)
        cant_box.set_margin_bottom(6)
        cant_box.set_margin_start(6)
        cant_box.set_margin_end(6)
        cant_frame.set_child(cant_box)
        self.append(cant_frame)

        self.cant_start_spin = Gtk.SpinButton.new_with_range(0.0, 240.0, 1.0)
        self.cant_start_spin.set_digits(2)
        self.cant_start_spin.connect("value-changed", self._on_cantilever_changed)
        cs_lbl = _add_row(cant_box, "Start Overhang (in):", self.cant_start_spin)
        self._cant_start_adapter = LengthSpinAdapter(
            self.cant_start_spin, 0.0, 240.0, 1.0, 2, initial_in=0.0,
            label=cs_lbl, label_template="Start Overhang ({unit}):",
        )

        flip_btn = Gtk.Button(label="Flip")
        flip_btn.connect("clicked", self._on_flip_cantilever_clicked)
        self.cant_end_spin = Gtk.SpinButton.new_with_range(0.0, 240.0, 1.0)
        self.cant_end_spin.set_digits(2)
        self.cant_end_spin.connect("value-changed", self._on_cantilever_changed)
        ce_lbl = _add_row(cant_box, "End Overhang (in):", self.cant_end_spin, extra=flip_btn)
        self._cant_end_adapter = LengthSpinAdapter(
            self.cant_end_spin, 0.0, 240.0, 1.0, 2, initial_in=0.0,
            label=ce_lbl, label_template="End Overhang ({unit}):",
        )

        # --- Endpoints ---
        self.end_frame = Gtk.Frame(label=f"Bearing Endpoints ({unit_suffix()})")
        end_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        end_box.set_margin_top(6)
        end_box.set_margin_bottom(6)
        end_box.set_margin_start(6)
        end_box.set_margin_end(6)
        self.end_frame.set_child(end_box)
        self.append(self.end_frame)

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

        # --- Appearance ---
        app_frame = Gtk.Frame(label="Appearance")
        app_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        app_box.set_margin_top(6)
        app_box.set_margin_bottom(6)
        app_box.set_margin_start(6)
        app_box.set_margin_end(6)
        app_frame.set_child(app_box)
        self.append(app_frame)

        self.color_btn = Gtk.ColorButton()
        self.color_btn.connect("color-set", self._on_color_set)
        clear_color_btn = Gtk.Button(label="Default")
        clear_color_btn.connect("clicked", self._on_color_clear)
        _add_row(app_box, "Color Override:", self.color_btn, extra=clear_color_btn)

        self.show_label_check = Gtk.CheckButton(label="Show 2D Plan Callout")
        self.show_label_check.connect("toggled", self._on_show_label_changed)
        app_box.append(self.show_label_check)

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

    def _is_beam_locked(self, beam: Beam) -> bool:
        if self.canvas is not None and hasattr(self.canvas, "is_object_on_locked_layer"):
            return bool(self.canvas.is_object_on_locked_layer(beam))
        return bool(getattr(beam, "locked", False))

    def _editable_beams(self) -> list[Beam]:
        return [b for b in self.current_beams if not self._is_beam_locked(b)]

    def _refresh_readouts(self) -> None:
        if not self.current_beams:
            self.top_elev_label.set_text('Top Elev: —')
            self.span_label.set_text('Span: —')
            return
        first = self.current_beams[0]
        top_txt = format_length_compact(first.top_elevation, imperial_decimals=2)
        span_txt = format_length_compact(first.span_length, imperial_decimals=2)
        tot_txt = format_length_compact(first.total_length, imperial_decimals=2)
        self.top_elev_label.set_text(
            f"Top Elev: {top_txt} (Callout: {format_beam_callout(first)})"
        )
        self.span_label.set_text(
            f"Span: {span_txt}  |  Total: {tot_txt}"
        )

    def refresh_unit_labels(self) -> None:
        """Refresh all beam length spin adapters, frame label, and readouts."""
        was_blocked = self._block_updates
        self._block_updates = True
        try:
            for adapter in (
                self._width_adapter,
                self._depth_adapter,
                self._elevation_adapter,
                self._cant_start_adapter,
                self._cant_end_adapter,
                self._start_x_adapter,
                self._start_y_adapter,
                self._end_x_adapter,
                self._end_y_adapter,
            ):
                adapter.refresh_units()
        finally:
            self._block_updates = was_blocked
        self.end_frame.set_label(f"Bearing Endpoints ({unit_suffix()})")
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

    def set_beams(self, beams: list[Beam] | Beam) -> None:
        """Populate inspector controls from one or more :class:`Beam` objects."""
        self._block_updates = True
        try:
            self.current_beams = list(beams) if isinstance(beams, list) else [beams]
            if not self.current_beams:
                self._refresh_readouts()
                return
            first = self.current_beams[0]
            if not self.type_combo.set_active_id(first.beam_type):
                self.type_combo.set_active_id("load_bearing")
            if not self.material_combo.set_active_id(first.material):
                self.material_combo.set_active_id("wood")
            if not self.profile_combo.set_active_id(first.profile):
                self.profile_combo.set_active_id("rectangular")

            self._width_adapter.set_inches(float(first.width))
            self._depth_adapter.set_inches(float(first.depth))
            self._elevation_adapter.set_inches(float(first.elevation))
            self._cant_start_adapter.set_inches(float(first.cantilever_start))
            self._cant_end_adapter.set_inches(float(first.cantilever_end))

            self._start_x_adapter.set_inches(float(first.start[0]))
            self._start_y_adapter.set_inches(float(first.start[1]))
            self._end_x_adapter.set_inches(float(first.end[0]))
            self._end_y_adapter.set_inches(float(first.end[1]))
            single_end = len(self.current_beams) == 1
            self.start_x_spin.set_sensitive(single_end)
            self.start_y_spin.set_sensitive(single_end)
            self.end_x_spin.set_sensitive(single_end)
            self.end_y_spin.set_sensitive(single_end)

            rgba = Gdk.RGBA()
            if first.color is not None:
                rgba.red, rgba.green, rgba.blue, rgba.alpha = (
                    float(first.color[0]),
                    float(first.color[1]),
                    float(first.color[2]),
                    1.0,
                )
            else:
                rgba.red, rgba.green, rgba.blue, rgba.alpha = (0.76, 0.56, 0.34, 1.0)
            self.color_btn.set_rgba(rgba)

            self.show_label_check.set_active(bool(getattr(first, "show_label", True)))
            self.name_entry.set_text(str(getattr(first, "custom_name", "") or ""))
            self.comment_entry.set_text(str(getattr(first, "comment", "") or ""))
            self.visible_check.set_active(bool(getattr(first, "visible", True)))
            self.locked_check.set_active(bool(getattr(first, "locked", False)))
            self._refresh_layers_combo(str(getattr(first, "layer_id", "") or ""))
            self._refresh_readouts()
        finally:
            self._block_updates = False

    def _on_type_changed(self, combo: Gtk.ComboBoxText) -> None:
        if self._block_updates or not self.current_beams:
            return
        btype = combo.get_active_id() or "load_bearing"
        editable = self._editable_beams()
        if not editable:
            return
        for b in editable:
            b.beam_type = btype
        if self.canvas is not None:
            self.canvas.active_beam_type = btype
        self._commit()

    def _on_material_changed(self, combo: Gtk.ComboBoxText) -> None:
        if self._block_updates or not self.current_beams:
            return
        mat = combo.get_active_id() or "wood"
        editable = self._editable_beams()
        if not editable:
            return
        cur_profile = self.profile_combo.get_active_id() or "rectangular"
        new_profile = cur_profile
        if mat == "steel" and cur_profile == "rectangular":
            new_profile = "i_beam"
        elif mat != "steel" and cur_profile == "i_beam":
            new_profile = "rectangular"
        for b in editable:
            b.material = mat
            b.profile = new_profile
        if new_profile != cur_profile:
            self._block_updates = True
            self.profile_combo.set_active_id(new_profile)
            self._block_updates = False
        if self.canvas is not None:
            self.canvas.active_beam_material = mat
            self.canvas.active_beam_profile = new_profile
        self._commit()

    def _on_profile_changed(self, combo: Gtk.ComboBoxText) -> None:
        if self._block_updates or not self.current_beams:
            return
        prof = combo.get_active_id() or "rectangular"
        editable = self._editable_beams()
        if not editable:
            return
        for b in editable:
            b.profile = prof
        if self.canvas is not None:
            self.canvas.active_beam_profile = prof
        self._commit()

    def _on_dim_changed(self, _spin: Gtk.SpinButton) -> None:
        if self._block_updates or not self.current_beams:
            return
        w = max(1.0, float(self._width_adapter.read_inches()))
        d = max(1.0, float(self._depth_adapter.read_inches()))
        elev = float(self._elevation_adapter.read_inches())
        editable = self._editable_beams()
        if not editable:
            return
        for b in editable:
            b.width = w
            b.depth = d
            b.elevation = elev
        if self.canvas is not None:
            self.canvas.active_beam_width = w
            self.canvas.active_beam_depth = d
        self._commit()

    def _on_flush_ceiling_clicked(self, _btn: Gtk.Button) -> None:
        if self._block_updates or not self.current_beams:
            return
        lvl_h = (
            self.canvas._default_beam_level_height()
            if self.canvas is not None and hasattr(self.canvas, "_default_beam_level_height")
            else 96.0
        )
        d = max(1.0, float(self._depth_adapter.get_inches()))
        self._elevation_adapter.set_inches(max(0.0, lvl_h - d))
        self._on_dim_changed(self.elevation_spin)

    def _on_cantilever_changed(self, _spin: Gtk.SpinButton) -> None:
        if self._block_updates or not self.current_beams:
            return
        cs = max(0.0, float(self._cant_start_adapter.read_inches()))
        ce = max(0.0, float(self._cant_end_adapter.read_inches()))
        editable = self._editable_beams()
        if not editable:
            return
        for b in editable:
            b.cantilever_start = cs
            b.cantilever_end = ce
        if self.canvas is not None:
            self.canvas.active_beam_cantilever_start = cs
            self.canvas.active_beam_cantilever_end = ce
        self._commit()

    def _on_flip_cantilever_clicked(self, _btn: Gtk.Button) -> None:
        if self._block_updates or not self.current_beams:
            return
        cs = float(self._cant_start_adapter.get_inches())
        ce = float(self._cant_end_adapter.get_inches())
        self._block_updates = True
        self._cant_start_adapter.set_inches(ce)
        self._cant_end_adapter.set_inches(cs)
        self._block_updates = False
        self._on_cantilever_changed(self.cant_start_spin)

    def _on_endpoints_changed(self, _spin: Gtk.SpinButton) -> None:
        if self._block_updates or len(self.current_beams) != 1:
            return
        beam = self.current_beams[0]
        if self._is_beam_locked(beam):
            return
        beam.start = (
            float(self._start_x_adapter.read_inches()),
            float(self._start_y_adapter.read_inches()),
        )
        beam.end = (
            float(self._end_x_adapter.read_inches()),
            float(self._end_y_adapter.read_inches()),
        )
        self._commit()

    def _on_color_set(self, btn: Gtk.ColorButton) -> None:
        if self._block_updates or not self.current_beams:
            return
        editable = self._editable_beams()
        if not editable:
            return
        rgba = btn.get_rgba()
        rgb = (float(rgba.red), float(rgba.green), float(rgba.blue))
        for b in editable:
            b.color = rgb
        self._commit()

    def _on_color_clear(self, _btn: Gtk.Button) -> None:
        if self._block_updates or not self.current_beams:
            return
        editable = self._editable_beams()
        if not editable:
            return
        for b in editable:
            b.color = None
        self._commit()

    def _on_show_label_changed(self, btn: Gtk.CheckButton) -> None:
        if self._block_updates or not self.current_beams:
            return
        editable = self._editable_beams()
        if not editable:
            return
        show = bool(btn.get_active())
        for b in editable:
            b.show_label = show
        self._commit()

    def _on_meta_changed(self, _entry: Gtk.Entry) -> None:
        if self._block_updates or not self.current_beams:
            return
        editable = self._editable_beams()
        if not editable:
            return
        name = self.name_entry.get_text()
        comment = self.comment_entry.get_text()
        for b in editable:
            b.custom_name = name
            b.comment = comment
        self._commit(save_undo=False)

    def _on_layer_changed(self, combo: Gtk.ComboBoxText) -> None:
        if self._block_updates or not self.current_beams:
            return
        lid = combo.get_active_id() or ""
        if not lid:
            return
        editable = self._editable_beams()
        if not editable:
            return
        for b in editable:
            b.layer_id = lid
        self._commit()

    def _on_flags_changed(self, _btn: Gtk.CheckButton) -> None:
        if self._block_updates or not self.current_beams:
            return
        vis = bool(self.visible_check.get_active())
        locked = bool(self.locked_check.get_active())
        for b in self.current_beams:
            b.visible = vis
            b.locked = locked
        self._commit()
