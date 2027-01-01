"""Fixture, appliance, and cabinet property editor widget for PropertiesDock."""

from __future__ import annotations


import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gdk, GObject, Gtk  # noqa: E402

from ..fixtures_catalog import (  # noqa: E402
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
from ..material_library import get_all_materials  # noqa: E402
from ..measurement_utils import format_length_compact  # noqa: E402
from .unit_widgets import LengthSpinAdapter  # noqa: E402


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
            return lbl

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
        w_lbl = add_row(box, "Width (in):", self.width_spin)
        self._width_adapter = LengthSpinAdapter(
            self.width_spin, 2.0, 240.0, 1.0, 2, initial_in=24.0,
            label=w_lbl, label_template="Width ({unit}):",
        )

        self.depth_spin = Gtk.SpinButton.new_with_range(2.0, 120.0, 1.0)
        _bind_spin(self.depth_spin, self.on_depth_changed)
        d_lbl = add_row(box, "Depth (in):", self.depth_spin)
        self._depth_adapter = LengthSpinAdapter(
            self.depth_spin, 2.0, 120.0, 1.0, 2, initial_in=24.0,
            label=d_lbl, label_template="Depth ({unit}):",
        )

        self.aspect_lock_check = Gtk.CheckButton(label="Lock W/D Aspect Ratio")
        self.aspect_lock_check.connect("toggled", self._on_aspect_lock_toggled)
        box.append(self.aspect_lock_check)

        self.height_spin = Gtk.SpinButton.new_with_range(0.5, 120.0, 0.5)
        _bind_spin(self.height_spin, self.on_height_changed)
        h_lbl = add_row(box, "Height (in):", self.height_spin)
        self._height_adapter = LengthSpinAdapter(
            self.height_spin, 0.5, 120.0, 0.5, 2, initial_in=34.5,
            label=h_lbl, label_template="Height ({unit}):",
        )

        self.elev_spin = Gtk.SpinButton.new_with_range(0.0, 120.0, 1.0)
        _bind_spin(self.elev_spin, self.on_elev_changed)
        el_lbl = add_row(box, "Elevation (in):", self.elev_spin)
        self._elev_adapter = LengthSpinAdapter(
            self.elev_spin, 0.0, 120.0, 1.0, 2, initial_in=0.0,
            label=el_lbl, label_template="Elevation ({unit}):",
        )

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
        oh_lbl = add_row(ct_box, "Overhang (in):", self.ct_overhang_spin)
        self._ct_overhang_adapter = LengthSpinAdapter(
            self.ct_overhang_spin, 0.0, 24.0, 0.5, 2, initial_in=1.0,
            label=oh_lbl, label_template="Overhang ({unit}):",
        )

        self.ct_thick_spin = Gtk.SpinButton.new_with_range(0.5, 6.0, 0.25)
        self.ct_thick_spin.connect("value-changed", self.on_ct_changed)
        th_lbl = add_row(ct_box, "Thickness (in):", self.ct_thick_spin)
        self._ct_thick_adapter = LengthSpinAdapter(
            self.ct_thick_spin, 0.5, 6.0, 0.25, 2, initial_in=1.5,
            label=th_lbl, label_template="Thickness ({unit}):",
        )

        self.backsplash_check = Gtk.CheckButton(
            label=f"Include {format_length_compact(4.0)} Backsplash"
        )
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
        sh_lbl = add_row(sh_box, "Tile Height (in):", self.sh_tile_h_spin)
        self._sh_tile_h_adapter = LengthSpinAdapter(
            self.sh_tile_h_spin, 36.0, 120.0, 1.0, 1, initial_in=84.0,
            label=sh_lbl, label_template="Tile Height ({unit}):",
        )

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
        top_txt = format_length_compact(first.total_top_elevation, imperial_decimals=1)
        if base_z > 0.0:
            base_txt = format_length_compact(base_z, imperial_decimals=1)
            self.surface_status_lbl.set_label(
                f"Surface: Concrete Slab (+{base_txt}) | Top: {top_txt}"
            )
        else:
            zero_txt = format_length_compact(0.0, imperial_decimals=1)
            self.surface_status_lbl.set_label(
                f"Surface: Floor ({zero_txt}) | Top: {top_txt}"
            )

    def refresh_unit_labels(self) -> None:
        """Refresh all fixture length spin adapters, backsplash label, and surface readout."""
        was_blocked = self._block_updates
        self._block_updates = True
        try:
            for adapter in (
                self._width_adapter,
                self._depth_adapter,
                self._height_adapter,
                self._elev_adapter,
                self._ct_overhang_adapter,
                self._ct_thick_adapter,
                self._sh_tile_h_adapter,
            ):
                adapter.refresh_units()
        finally:
            self._block_updates = was_blocked
        self.backsplash_check.set_label(f"Include {format_length_compact(4.0)} Backsplash")
        self._refresh_surface_label()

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
        if check.get_active() and self._depth_adapter.get_inches() > 0.01:
            self._aspect_ratio_wd = float(self._width_adapter.get_inches()) / float(
                self._depth_adapter.get_inches()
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
            self._width_adapter.set_inches(w_in)
            self._depth_adapter.set_inches(d_in)
            self._height_adapter.set_inches(h_in)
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
        self.sh_tile_h_adapter_val = float(ss["tile_height_in"])  # type: ignore[arg-type]
        self._sh_tile_h_adapter.set_inches(self.sh_tile_h_adapter_val)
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
        tile_h = float(self._sh_tile_h_adapter.read_inches())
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
                self._height_adapter.set_inches(tile_h)
            finally:
                self._block_updates = False
        self._commit()

    def on_width_changed(self, _spin):
        if self._block_updates or not self.current_fixtures:
            return
        w = float(self._width_adapter.read_inches())
        new_d: float | None = None
        if self.aspect_lock_check.get_active() and self._aspect_ratio_wd > 0.01:
            new_d = max(2.0, min(120.0, round(w / self._aspect_ratio_wd, 2)))
            self._block_updates = True
            try:
                self._depth_adapter.set_inches(new_d)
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
        d = float(self._depth_adapter.read_inches())
        new_w: float | None = None
        if self.aspect_lock_check.get_active() and self._aspect_ratio_wd > 0.01:
            new_w = max(2.0, min(240.0, round(d * self._aspect_ratio_wd, 2)))
            self._block_updates = True
            try:
                self._width_adapter.set_inches(new_w)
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
        h = float(self._height_adapter.read_inches())
        for f in self.current_fixtures:
            f.height = h
        self._commit()

    def on_elev_changed(self, _spin):
        if self._block_updates or not self.current_fixtures:
            return
        el = float(self._elev_adapter.read_inches())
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
        w = float(self._width_adapter.read_inches())
        d = float(self._depth_adapter.read_inches())
        h = float(self._height_adapter.read_inches())
        el = float(self._elev_adapter.read_inches())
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
        oh = float(self._ct_overhang_adapter.read_inches())
        th = float(self._ct_thick_adapter.read_inches())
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
        self._width_adapter.set_inches(float(first.width))
        self._depth_adapter.set_inches(float(first.depth))
        self._height_adapter.set_inches(float(first.height))
        self._elev_adapter.set_inches(float(first.elevation))
        self.rot_spin.set_value(float(first.rotation) % 360.0)
        if not self.mount_combo.set_active_id(first.mount_surface or "auto"):
            self.mount_combo.set_active_id("auto")
        if not self.swing_combo.set_active_id(getattr(first, "door_swing", "left") or "left"):
            self.swing_combo.set_active_id("left")
        self.has_ct_check.set_active(bool(first.has_countertop))
        if not self.ct_mat_combo.set_active_id(first.countertop_material or "quartz"):
            self.ct_mat_combo.set_active_id("quartz")
        self._ct_overhang_adapter.set_inches(float(first.countertop_overhang))
        self._ct_thick_adapter.set_inches(float(first.countertop_thickness))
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

