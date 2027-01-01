"""Text, dimension, chain, and leader callout property widgets for PropertiesDock."""

from __future__ import annotations


import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gdk, Gtk  # noqa: E402

from ..measurement_utils import MeasurementConverter  # noqa: E402
from .properties_chrome import (  # noqa: E402
    _notify_canvas_changed,
)
from .unit_widgets import LengthSpinAdapter  # noqa: E402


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
        self.measurement_label = Gtk.Label(
            label=MeasurementConverter.format_measurement(0.0, use_fraction=False)
        )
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

    def refresh_unit_labels(self) -> None:
        prev_block = self._block_updates
        self._block_updates = True
        try:
            if self.current_dimension is not None:
                from ..geometry.annotations import format_dimension_label

                converter = getattr(getattr(self, "canvas", None), "converter", None)
                self.measurement_label.set_text(
                    format_dimension_label(self.current_dimension, converter)
                )
            else:
                self.measurement_label.set_text(
                    MeasurementConverter.format_measurement(0.0, use_fraction=False)
                )
        finally:
            self._block_updates = prev_block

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
        self.measurement_label = Gtk.Label(
            label=MeasurementConverter.format_measurement(0.0, use_fraction=False)
        )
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
        sum_off_lbl = Gtk.Label(label="Summary Offset:")
        row.append(sum_off_lbl)
        self.summary_offset_spin = Gtk.SpinButton.new_with_range(6, 120, 1)
        self._summary_offset_adapter = LengthSpinAdapter(
            self.summary_offset_spin,
            6.0,
            120.0,
            1.0,
            1,
            initial_in=16.0,
            label=sum_off_lbl,
            label_template="Summary Offset ({unit}):",
        )
        self.summary_offset_spin.connect("value-changed", self.on_summary_offset_changed)
        row.append(self.summary_offset_spin)
        box.append(row)

        # Offset
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        off_lbl = Gtk.Label(label="Offset:")
        row.append(off_lbl)
        self.offset_spin = Gtk.SpinButton.new_with_range(-240, 240, 1)
        self._offset_adapter = LengthSpinAdapter(
            self.offset_spin,
            -240.0,
            240.0,
            1.0,
            1,
            initial_in=18.0,
            label=off_lbl,
            label_template="Offset ({unit}):",
        )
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
        self.current_chain.offset = self._offset_adapter.read_inches()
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
        self.current_chain.summary_offset = self._summary_offset_adapter.read_inches()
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

    def refresh_unit_labels(self) -> None:
        prev_block = self._block_updates
        self._block_updates = True
        try:
            self._summary_offset_adapter.refresh_units()
            self._offset_adapter.refresh_units()
            total_l = getattr(self.current_chain, "total_length", 0.0) if self.current_chain else 0.0
            if hasattr(self, "canvas") and hasattr(self.canvas, "converter"):
                measurement_str = self.canvas.converter.format_measurement(total_l, use_fraction=False)
            else:
                measurement_str = MeasurementConverter.format_measurement(total_l, use_fraction=False)
            self.measurement_label.set_text(measurement_str)
        finally:
            self._block_updates = prev_block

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
            measurement_str = MeasurementConverter.format_measurement(total_l, use_fraction=False)
        self.measurement_label.set_text(measurement_str)

        self._offset_adapter.set_inches(float(getattr(chain, "offset", 18.0)))
        self.text_size_spin.set_value(getattr(chain, "text_size", 12.0))
        self.arrow_style_combo.set_active_id(getattr(chain, "arrow_style", "architectural_tick"))
        self.line_style_combo.set_active_id(getattr(chain, "line_style", "solid"))
        self.summary_check.set_active(getattr(chain, "summary_dimension", True))
        self._summary_offset_adapter.set_inches(float(getattr(chain, "summary_offset", 16.0)))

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

