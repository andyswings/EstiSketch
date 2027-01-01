"""Modal GTK 4 dialog for auto-placing evenly spaced columns along a room edge."""

from __future__ import annotations

from typing import Any, Callable

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gdk, Gtk  # noqa: E402

from ..components import COLUMN_MATERIALS  # noqa: E402
from ..geometry.columns import compute_edge_column_positions  # noqa: E402
from ..measurement_utils import MeasurementConverter  # noqa: E402
from .unit_widgets import LengthSpinAdapter  # noqa: E402


class ColumnArrayDialog(Gtk.Window):
    """Configure evenly spaced columns along a selected room edge."""

    def __init__(
        self,
        parent: Gtk.Window | None,
        *,
        edge_length: float,
        default_height: float = 96.0,
        default_shape: str = "square",
        default_width: float = 5.5,
        default_depth: float = 5.5,
        default_material: str = "wood",
        converter: MeasurementConverter | None = None,
        on_accept: Callable[[dict[str, Any]], None] | None = None,
    ) -> None:
        super().__init__(
            title="Place Columns Along Edge",
            transient_for=parent,
            modal=True,
        )
        self.set_default_size(400, 480)
        self.set_resizable(False)
        self._edge_length = max(1.0, float(edge_length))
        self._converter = converter or MeasurementConverter()
        self._on_accept = on_accept

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        root.set_margin_top(14)
        root.set_margin_bottom(14)
        root.set_margin_start(14)
        root.set_margin_end(14)
        self.set_child(root)

        len_str = self._converter.format_measurement(self._edge_length, use_fraction=False)
        hdr = Gtk.Label(label=f"Detected Edge Length: {len_str}", xalign=0.0)
        hdr.add_css_class("heading")
        root.append(hdr)

        # --- Spacing / Count ---
        grid = Gtk.Grid(column_spacing=10, row_spacing=8)
        root.append(grid)

        grid.attach(Gtk.Label(label="Placement Mode:", xalign=0.0), 0, 0, 1, 1)
        self.mode_combo = Gtk.ComboBoxText()
        self.mode_combo.append("spacing", "Approximate Spacing")
        self.mode_combo.append("count", "Number of Posts")
        self.mode_combo.set_active_id("spacing")
        self.mode_combo.set_hexpand(True)
        self.mode_combo.connect("changed", self._on_param_changed)
        grid.attach(self.mode_combo, 1, 0, 1, 1)

        spacing_lbl = Gtk.Label(label="Target Spacing (in):", xalign=0.0)
        grid.attach(spacing_lbl, 0, 1, 1, 1)
        self.spacing_spin = Gtk.SpinButton.new_with_range(6.0, 600.0, 6.0)
        self.spacing_spin.set_digits(1)
        self.spacing_spin.set_value(72.0)
        self.spacing_spin.connect("value-changed", self._on_param_changed)
        grid.attach(self.spacing_spin, 1, 1, 1, 1)
        self._spacing_adapter = LengthSpinAdapter(
            self.spacing_spin, 6.0, 600.0, 6.0, 1, initial_in=72.0,
            label=spacing_lbl, label_template="Target Spacing ({unit}):",
        )

        grid.attach(Gtk.Label(label="Post Count:", xalign=0.0), 0, 2, 1, 1)
        self.count_spin = Gtk.SpinButton.new_with_range(1, 50, 1)
        self.count_spin.set_value(3)
        self.count_spin.set_sensitive(False)
        self.count_spin.connect("value-changed", self._on_param_changed)
        grid.attach(self.count_spin, 1, 2, 1, 1)

        self.include_ends_check = Gtk.CheckButton(label="Include End Posts")
        self.include_ends_check.set_active(True)
        self.include_ends_check.connect("toggled", self._on_param_changed)
        grid.attach(self.include_ends_check, 0, 3, 2, 1)

        eff_depth = (
            float(default_width)
            if default_shape in ("square", "round")
            else float(default_depth)
        )
        self._last_auto_inset = 0.5 * float(default_width)
        self._last_auto_offset = 0.5 * eff_depth

        inset_lbl = Gtk.Label(label="End Inset (in):", xalign=0.0)
        grid.attach(inset_lbl, 0, 4, 1, 1)
        self.inset_spin = Gtk.SpinButton.new_with_range(0.0, 240.0, 0.5)
        self.inset_spin.set_digits(2)
        self.inset_spin.set_value(self._last_auto_inset)
        self.inset_spin.connect("value-changed", self._on_param_changed)
        grid.attach(self.inset_spin, 1, 4, 1, 1)
        self._inset_adapter = LengthSpinAdapter(
            self.inset_spin, 0.0, 240.0, 0.5, 2, initial_in=self._last_auto_inset,
            label=inset_lbl, label_template="End Inset ({unit}):",
        )

        offset_lbl = Gtk.Label(label="Edge Offset (in, +inward):", xalign=0.0)
        grid.attach(offset_lbl, 0, 5, 1, 1)
        self.offset_spin = Gtk.SpinButton.new_with_range(-60.0, 240.0, 0.5)
        self.offset_spin.set_digits(2)
        self.offset_spin.set_value(self._last_auto_offset)
        grid.attach(self.offset_spin, 1, 5, 1, 1)
        self._offset_adapter = LengthSpinAdapter(
            self.offset_spin, -60.0, 240.0, 0.5, 2, initial_in=self._last_auto_offset,
            label=offset_lbl, label_template="Edge Offset ({unit}, +inward):",
        )

        self.summary_label = Gtk.Label(label="", xalign=0.0)
        self.summary_label.add_css_class("accent")
        root.append(self.summary_label)

        root.append(Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL))

        # --- Post Geometry & Material ---
        pgrid = Gtk.Grid(column_spacing=10, row_spacing=8)
        root.append(pgrid)

        pgrid.attach(Gtk.Label(label="Shape:", xalign=0.0), 0, 0, 1, 1)
        self.shape_combo = Gtk.ComboBoxText()
        self.shape_combo.append("square", "Square")
        self.shape_combo.append("rectangular", "Rectangular")
        self.shape_combo.append("round", "Round")
        if not self.shape_combo.set_active_id(default_shape):
            self.shape_combo.set_active_id("square")
        self.shape_combo.set_hexpand(True)
        self.shape_combo.connect("changed", self._on_shape_changed)
        pgrid.attach(self.shape_combo, 1, 0, 1, 1)

        width_lbl = Gtk.Label(label="Width / Dia (in):", xalign=0.0)
        pgrid.attach(width_lbl, 0, 1, 1, 1)
        self.width_spin = Gtk.SpinButton.new_with_range(1.0, 60.0, 0.5)
        self.width_spin.set_digits(2)
        self.width_spin.set_value(float(default_width))
        self.width_spin.connect("value-changed", self._on_dim_changed)
        pgrid.attach(self.width_spin, 1, 1, 1, 1)
        self._width_adapter = LengthSpinAdapter(
            self.width_spin, 1.0, 60.0, 0.5, 2, initial_in=float(default_width),
            label=width_lbl, label_template="Width / Dia ({unit}):",
        )

        depth_lbl = Gtk.Label(label="Depth (in):", xalign=0.0)
        pgrid.attach(depth_lbl, 0, 2, 1, 1)
        self.depth_spin = Gtk.SpinButton.new_with_range(1.0, 60.0, 0.5)
        self.depth_spin.set_digits(2)
        self.depth_spin.set_value(float(default_depth))
        self.depth_spin.set_sensitive(self.shape_combo.get_active_id() == "rectangular")
        self.depth_spin.connect("value-changed", self._on_dim_changed)
        pgrid.attach(self.depth_spin, 1, 2, 1, 1)
        self._depth_adapter = LengthSpinAdapter(
            self.depth_spin, 1.0, 60.0, 0.5, 2, initial_in=float(default_depth),
            label=depth_lbl, label_template="Depth ({unit}):",
        )

        height_lbl = Gtk.Label(label="Height (in):", xalign=0.0)
        pgrid.attach(height_lbl, 0, 3, 1, 1)
        self.height_spin = Gtk.SpinButton.new_with_range(6.0, 360.0, 1.0)
        self.height_spin.set_digits(2)
        self.height_spin.set_value(float(default_height))
        pgrid.attach(self.height_spin, 1, 3, 1, 1)
        self._height_adapter = LengthSpinAdapter(
            self.height_spin, 6.0, 360.0, 1.0, 2, initial_in=float(default_height),
            label=height_lbl, label_template="Height ({unit}):",
        )

        pgrid.attach(Gtk.Label(label="Material:", xalign=0.0), 0, 4, 1, 1)
        self.material_combo = Gtk.ComboBoxText()
        for mat_key, mat_label in COLUMN_MATERIALS:
            self.material_combo.append(mat_key, mat_label)
        if not self.material_combo.set_active_id(default_material):
            self.material_combo.set_active_id("wood")
        pgrid.attach(self.material_combo, 1, 4, 1, 1)

        trim_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        self.base_trim_check = Gtk.CheckButton(label="Base Trim")
        self.capital_check = Gtk.CheckButton(label="Capital")
        self.align_rot_check = Gtk.CheckButton(label="Align to Edge")
        self.align_rot_check.set_active(True)
        trim_row.append(self.base_trim_check)
        trim_row.append(self.capital_check)
        trim_row.append(self.align_rot_check)
        root.append(trim_row)

        # --- Actions ---
        btn_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        btn_row.set_halign(Gtk.Align.END)
        btn_row.set_margin_top(6)
        cancel_btn = Gtk.Button(label="Cancel")
        cancel_btn.connect("clicked", lambda _b: self.close())
        apply_btn = Gtk.Button(label="Place Columns")
        apply_btn.add_css_class("suggested-action")
        apply_btn.connect("clicked", self._on_place_clicked)
        btn_row.append(cancel_btn)
        btn_row.append(apply_btn)
        root.append(btn_row)

        key_ctrl = Gtk.EventControllerKey()
        key_ctrl.connect("key-pressed", self._on_key_pressed)
        self.add_controller(key_ctrl)

        self._refresh_summary()

    def _on_key_pressed(
        self,
        _ctrl: Gtk.EventControllerKey,
        keyval: int,
        _kc: int,
        _st: int,
    ) -> bool:
        if keyval == Gdk.KEY_Escape:
            self.close()
            return True
        if keyval in (Gdk.KEY_Return, Gdk.KEY_KP_Enter):
            self._on_place_clicked(None)
            return True
        return False

    def _sync_flush_defaults(self) -> None:
        """Keep automatic end_inset / edge_offset flush inside the slab when dimensions change."""
        shape = self.shape_combo.get_active_id() or "square"
        w = float(self._width_adapter.read_inches())
        d = float(self._depth_adapter.read_inches()) if shape == "rectangular" else w
        new_inset = 0.5 * w
        new_offset = 0.5 * d
        if abs(float(self._inset_adapter.read_inches()) - self._last_auto_inset) <= 1e-3:
            self._inset_adapter.set_inches(new_inset)
        if abs(float(self._offset_adapter.read_inches()) - self._last_auto_offset) <= 1e-3:
            self._offset_adapter.set_inches(new_offset)
        self._last_auto_inset = new_inset
        self._last_auto_offset = new_offset

    def _on_shape_changed(self, _combo: Gtk.ComboBoxText) -> None:
        is_rect = self.shape_combo.get_active_id() == "rectangular"
        self.depth_spin.set_sensitive(is_rect)
        if not is_rect:
            self._depth_adapter.set_inches(float(self._width_adapter.read_inches()))
        self._sync_flush_defaults()

    def _on_dim_changed(self, _spin: Gtk.SpinButton) -> None:
        if self.shape_combo.get_active_id() != "rectangular":
            self._depth_adapter.set_inches(float(self._width_adapter.read_inches()))
        self._sync_flush_defaults()

    def _on_param_changed(self, _widget: Gtk.Widget) -> None:
        is_spacing = self.mode_combo.get_active_id() == "spacing"
        self.spacing_spin.set_sensitive(is_spacing)
        self.count_spin.set_sensitive(not is_spacing)
        self._refresh_summary()

    def _refresh_summary(self) -> None:
        mode = self.mode_combo.get_active_id() or "spacing"
        positions, actual_spacing, _ = compute_edge_column_positions(
            (0.0, 0.0),
            (self._edge_length, 0.0),
            (0.0, 1.0),
            mode=mode,
            spacing=float(self._spacing_adapter.read_inches()),
            count=int(self.count_spin.get_value()),
            include_ends=bool(self.include_ends_check.get_active()),
            end_inset=float(self._inset_adapter.read_inches()),
            edge_offset=0.0,
        )
        n = len(positions)
        if n >= 2:
            sp_str = self._converter.format_measurement(actual_spacing, use_fraction=False)
            self.summary_label.set_text(f"Result: {n} posts at {sp_str} on center")
        else:
            self.summary_label.set_text(f"Result: {n} post centered along edge")

    def _on_place_clicked(self, _btn: Gtk.Button | None) -> None:
        shape = self.shape_combo.get_active_id() or "square"
        width = float(self._width_adapter.read_inches())
        depth = float(self._depth_adapter.read_inches()) if shape == "rectangular" else width
        params: dict[str, Any] = {
            "mode": self.mode_combo.get_active_id() or "spacing",
            "spacing": float(self._spacing_adapter.read_inches()),
            "count": int(self.count_spin.get_value()),
            "include_ends": bool(self.include_ends_check.get_active()),
            "end_inset": float(self._inset_adapter.read_inches()),
            "edge_offset": float(self._offset_adapter.read_inches()),
            "shape": shape,
            "width": width,
            "depth": depth,
            "height": float(self._height_adapter.read_inches()),
            "material": self.material_combo.get_active_id() or "wood",
            "has_base_trim": bool(self.base_trim_check.get_active()),
            "has_capital": bool(self.capital_check.get_active()),
            "align_rotation": bool(self.align_rot_check.get_active()),
        }
        if callable(self._on_accept):
            self._on_accept(params)
        self.close()
