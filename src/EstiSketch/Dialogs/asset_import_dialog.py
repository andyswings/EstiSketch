"""GTK4 Import Dialog for turning `.obj`/`.glb`/`.gltf` models into editable fixtures."""

from __future__ import annotations

import math
from pathlib import Path
from typing import Callable

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gtk  # noqa: E402

from .. import native_3d  # noqa: E402
from ..fixtures_catalog import (  # noqa: E402
    FIXTURE_CATEGORIES,
    MOUNT_SURFACES,
    import_user_fixture_asset,
)
from ..material_library import get_all_materials  # noqa: E402
from .file_dialogs import open_file_dialog  # noqa: E402
from .material_importer import MaterialImporterDialog  # noqa: E402
from .window_utils import present_child_window  # noqa: E402

_UNIT_OPTIONS: tuple[tuple[str, str, float | None], ...] = (
    ("meters", "Meters (1.0)", 1.0),
    ("centimeters", "Centimeters (0.01)", 0.01),
    ("millimeters", "Millimeters (0.001)", 0.001),
    ("inches", "Inches (0.0254)", 0.0254),
    ("feet", "Feet (0.3048)", 0.3048),
)


class AssetImportDialog(Gtk.Window):
    """Import an `.obj`/`.glb`/`.gltf` mesh as an editable EstiSketch Fixture."""

    def __init__(
        self,
        parent: Gtk.Window | None,
        canvas: object | None = None,
        initial_path: str = "",
        on_imported: Callable[[str], None] | None = None,
    ) -> None:
        super().__init__(
            title="Import Editable 3D Fixture (.obj / .glb / .gltf)",
            transient_for=parent,
        )
        self.set_default_size(680, 640)
        self.canvas = canvas
        self.on_imported = on_imported
        self._source_path: str = str(initial_path or "").strip()
        self._inspection: native_3d.AssetInspection | None = None
        self._block_dim_sync: bool = False
        self._aspect_ratio_wd: float = 1.0
        self._slot_combos: dict[str, Gtk.ComboBoxText] = {}
        self._rot_deg: float = 0.0

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        root.set_margin_top(12)
        root.set_margin_bottom(12)
        root.set_margin_start(12)
        root.set_margin_end(12)
        self.set_child(root)

        # File selector row
        file_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self.file_entry = Gtk.Entry()
        self.file_entry.set_placeholder_text("Select an .obj (+ .mtl), .glb, or .gltf model...")
        self.file_entry.set_editable(False)
        self.file_entry.set_hexpand(True)
        file_row.append(self.file_entry)

        browse_btn = Gtk.Button(label="Browse 3D Model...")
        browse_btn.connect("clicked", self._on_browse_clicked)
        file_row.append(browse_btn)
        root.append(file_row)

        # Middle split: Left = Transform/Metadata/Materials, Right = Live 2D Plan Symbol Preview
        body = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        body.set_vexpand(True)
        root.append(body)

        left_scroll = Gtk.ScrolledWindow()
        left_scroll.set_hexpand(True)
        left_scroll.set_vexpand(True)
        left_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        left_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        left_scroll.set_child(left_box)
        body.append(left_scroll)

        def _row(container: Gtk.Box, lbl_text: str, widget: Gtk.Widget) -> None:
            r = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            lbl = Gtk.Label(label=lbl_text, xalign=0.0)
            lbl.set_size_request(125, -1)
            r.append(lbl)
            widget.set_hexpand(True)
            r.append(widget)
            container.append(r)

        # ── 1. Orient & Scale ──
        xf_frame = Gtk.Frame(label="Orient & Scale")
        xf_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        xf_box.set_margin_top(6)
        xf_box.set_margin_bottom(6)
        xf_box.set_margin_start(8)
        xf_box.set_margin_end(8)
        xf_frame.set_child(xf_box)
        left_box.append(xf_frame)

        self.unit_combo = Gtk.ComboBoxText()
        for uid, ulabel, _scale in _UNIT_OPTIONS:
            self.unit_combo.append(uid, ulabel)
        self.unit_combo.set_active_id("meters")
        self.unit_combo.connect("changed", lambda _c: self._reinspect(reset_dims=True))
        _row(xf_box, "Source Units:", self.unit_combo)

        axis_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.z_up_check = Gtk.CheckButton(label="Source is Z-Up (Blender/CAD)")
        self.z_up_check.connect("toggled", lambda _c: self._reinspect(reset_dims=True))
        axis_row.append(self.z_up_check)
        rot_btn = Gtk.Button(label="Rotate Front 90°")
        rot_btn.connect("clicked", self._on_rotate_90)
        axis_row.append(rot_btn)
        xf_box.append(axis_row)

        self.width_spin = Gtk.SpinButton.new_with_range(2.0, 480.0, 0.5)
        self.width_spin.set_digits(1)
        self.width_spin.set_value(24.0)
        self.width_spin.connect("value-changed", self._on_width_changed)
        _row(xf_box, "Width (in):", self.width_spin)

        self.depth_spin = Gtk.SpinButton.new_with_range(2.0, 480.0, 0.5)
        self.depth_spin.set_digits(1)
        self.depth_spin.set_value(24.0)
        self.depth_spin.connect("value-changed", self._on_depth_changed)
        _row(xf_box, "Depth (in):", self.depth_spin)

        self.height_spin = Gtk.SpinButton.new_with_range(0.5, 240.0, 0.5)
        self.height_spin.set_digits(1)
        self.height_spin.set_value(30.0)
        _row(xf_box, "Height (in):", self.height_spin)

        self.aspect_check = Gtk.CheckButton(label="Lock Width/Depth Aspect Ratio")
        self.aspect_check.set_active(True)
        xf_box.append(self.aspect_check)

        # ── 2. Catalog Metadata ──
        meta_frame = Gtk.Frame(label="Fixture Catalog Metadata")
        meta_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        meta_box.set_margin_top(6)
        meta_box.set_margin_bottom(6)
        meta_box.set_margin_start(8)
        meta_box.set_margin_end(8)
        meta_frame.set_child(meta_box)
        left_box.append(meta_frame)

        self.label_entry = Gtk.Entry()
        self.label_entry.set_placeholder_text("e.g. Mid-Century Accent Chair")
        _row(meta_box, "Name:", self.label_entry)

        self.cat_combo = Gtk.ComboBoxText()
        for cid, clabel in FIXTURE_CATEGORIES:
            self.cat_combo.append(cid, clabel)
        self.cat_combo.set_active_id("living_furniture")
        _row(meta_box, "Category:", self.cat_combo)

        self.mount_combo = Gtk.ComboBoxText()
        for ms in MOUNT_SURFACES:
            self.mount_combo.append(ms, ms.title())
        self.mount_combo.set_active_id("auto")
        _row(meta_box, "Mount Surface:", self.mount_combo)

        self.elev_spin = Gtk.SpinButton.new_with_range(0.0, 120.0, 1.0)
        _row(meta_box, "Elevation (in):", self.elev_spin)

        self.tags_entry = Gtk.Entry()
        self.tags_entry.set_placeholder_text("chair, modern, wood (comma-separated)")
        _row(meta_box, "Search Tags:", self.tags_entry)

        # ── 3. Material Slots Remapping ──
        mat_frame = Gtk.Frame(label="Detected Material Slots (Editable in App)")
        mat_outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        mat_outer.set_margin_top(6)
        mat_outer.set_margin_bottom(6)
        mat_outer.set_margin_start(8)
        mat_outer.set_margin_end(8)
        mat_frame.set_child(mat_outer)

        self.slots_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        mat_outer.append(self.slots_box)

        imp_mat_btn = Gtk.Button(label="Import External PBR Material / Texture...")
        imp_mat_btn.connect("clicked", self._on_open_material_importer)
        mat_outer.append(imp_mat_btn)
        left_box.append(mat_frame)

        # Right panel: Live 2D Plan Symbol preview + triangle stats
        right_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        right_box.set_size_request(220, -1)
        body.append(right_box)

        prev_frame = Gtk.Frame(label="Auto 2D Plan Symbol")
        prev_inner = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        prev_inner.set_margin_top(8)
        prev_inner.set_margin_bottom(8)
        prev_inner.set_margin_start(8)
        prev_inner.set_margin_end(8)
        prev_frame.set_child(prev_inner)

        self.preview_da = Gtk.DrawingArea()
        self.preview_da.set_content_width(196)
        self.preview_da.set_content_height(196)
        self.preview_da.set_draw_func(self._draw_2d_preview)
        prev_inner.append(self.preview_da)

        self.stats_lbl = Gtk.Label(label="No model loaded yet.", xalign=0.0, wrap=True)
        self.stats_lbl.add_css_class("dim-label")
        prev_inner.append(self.stats_lbl)
        right_box.append(prev_frame)

        # Footer buttons
        footer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.status_lbl = Gtk.Label(
            label="Imported fixtures remain fully editable in Properties & 3D Paint.",
            xalign=0.0,
        )
        self.status_lbl.add_css_class("dim-label")
        self.status_lbl.set_hexpand(True)
        footer.append(self.status_lbl)

        cancel_btn = Gtk.Button(label="Cancel")
        cancel_btn.connect("clicked", lambda _b: self.close())
        footer.append(cancel_btn)

        self.import_btn = Gtk.Button(label="Import & Place Fixture")
        self.import_btn.add_css_class("suggested-action")
        self.import_btn.connect("clicked", self._on_import_clicked)
        footer.append(self.import_btn)
        root.append(footer)

        if self._source_path:
            self._set_source_file(self._source_path)

    def _selected_unit_scale(self) -> float:
        uid = self.unit_combo.get_active_id() or "meters"
        for opt_id, _lbl, scale in _UNIT_OPTIONS:
            if opt_id == uid and scale is not None:
                return scale
        return 1.0

    def _on_browse_clicked(self, _btn: Gtk.Button) -> None:
        filt = Gtk.FileFilter()
        filt.set_name("3D Models (*.obj, *.glb, *.gltf)")
        filt.add_pattern("*.obj")
        filt.add_pattern("*.glb")
        filt.add_pattern("*.gltf")
        open_file_dialog(
            self,
            "Select 3D Model (.obj / .glb / .gltf)",
            [filt],
            self._set_source_file,
            default_filter=filt,
        )

    def _set_source_file(self, path: str) -> None:
        self._source_path = str(path or "").strip()
        self.file_entry.set_text(self._source_path)
        if self._source_path:
            p = Path(self._source_path)
            self._rot_deg = 0.0
            if not self.label_entry.get_text().strip():
                self.label_entry.set_text(
                    p.stem.replace("_", " ").replace("-", " ").title()
                )
            self._reinspect(reset_dims=True)

    def _on_rotate_90(self, _btn: Gtk.Button) -> None:
        self._rot_deg = (self._rot_deg + 90.0) % 360.0
        self._reinspect(reset_dims=True)

    def _reinspect(self, *, reset_dims: bool = False) -> None:
        if not self._source_path or not Path(self._source_path).is_file():
            return
        if not native_3d.is_native_3d_available():
            self.stats_lbl.set_text("Native 3D engine is not built.")
            return
        try:
            info = native_3d.inspect_3d_asset_with_options(
                self._source_path,
                unit_scale=self._selected_unit_scale(),
                z_up_input=bool(self.z_up_check.get_active()),
                rotate_z_deg=self._rot_deg,
            )
            self._inspection = info
        except (OSError, RuntimeError, ValueError) as exc:
            self._inspection = None
            self.stats_lbl.set_text(f"Error inspecting mesh: {exc}")
            self.preview_da.queue_draw()
            return

        in_per_m = 1.0 / 0.0254
        w_in = max(2.0, info.size_m[0] * in_per_m)
        d_in = max(2.0, info.size_m[1] * in_per_m)
        h_in = max(0.5, info.size_m[2] * in_per_m)
        self._aspect_ratio_wd = w_in / max(d_in, 1e-3)
        if reset_dims:
            self._block_dim_sync = True
            self.width_spin.set_value(round(w_in, 1))
            self.depth_spin.set_value(round(d_in, 1))
            self.height_spin.set_value(round(h_in, 1))
            self._block_dim_sync = False

        self.stats_lbl.set_text(
            f"Triangles: {info.triangle_count:,}\n"
            f"Native: {w_in:.1f}\" × {d_in:.1f}\" × {h_in:.1f}\"\n"
            f"Material Slots: {len(info.material_slots)}\n"
            f"Rotation: {self._rot_deg:.0f}°  (Arrow = Room Front)"
        )
        self._rebuild_slot_rows()
        self.preview_da.queue_draw()

    def _rebuild_slot_rows(self) -> None:
        while True:
            ch = self.slots_box.get_first_child()
            if ch is None:
                break
            self.slots_box.remove(ch)
        prev_choices = {
            k: cb.get_active_id() or "" for k, cb in self._slot_combos.items()
        }
        self._slot_combos.clear()
        if self._inspection is None or not self._inspection.material_slots:
            return
        all_mats = get_all_materials()
        sorted_mats = sorted(all_mats.values(), key=lambda m: (m.category, m.name))
        for slot in self._inspection.material_slots:
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
            lbl = Gtk.Label(label=f"{slot.name} ({slot.style}):", xalign=0.0)
            lbl.set_size_request(145, -1)
            row.append(lbl)
            cb = Gtk.ComboBoxText()
            cb.append("", "Keep Original (.mtl / .glb)")
            for mp in sorted_mats:
                cb.append(mp.id, f"{mp.name} ({mp.category})")
            cb.set_active_id(prev_choices.get(slot.name, ""))
            if cb.get_active_id() is None:
                cb.set_active_id("")
            cb.set_hexpand(True)
            row.append(cb)
            self._slot_combos[slot.name] = cb
            self.slots_box.append(row)

    def _on_width_changed(self, _spin: Gtk.SpinButton) -> None:
        if self._block_dim_sync or not self.aspect_check.get_active():
            return
        self._block_dim_sync = True
        new_d = float(self.width_spin.get_value()) / max(self._aspect_ratio_wd, 1e-3)
        self.depth_spin.set_value(max(2.0, min(480.0, new_d)))
        self._block_dim_sync = False

    def _on_depth_changed(self, _spin: Gtk.SpinButton) -> None:
        if self._block_dim_sync or not self.aspect_check.get_active():
            return
        self._block_dim_sync = True
        new_w = float(self.depth_spin.get_value()) * self._aspect_ratio_wd
        self.width_spin.set_value(max(2.0, min(480.0, new_w)))
        self._block_dim_sync = False

    def _draw_2d_preview(
        self, _da: Gtk.DrawingArea, cr: object, width: int, height: int
    ) -> None:
        cr.save()  # type: ignore[attr-defined]
        try:
            cr.set_source_rgb(0.97, 0.97, 0.96)  # type: ignore[attr-defined]
            cr.paint()  # type: ignore[attr-defined]
            if self._inspection is None:
                return
            span = min(float(width), float(height)) - 34.0
            scale = max(10.0, span)
            cr.translate(width * 0.5, height * 0.5)  # type: ignore[attr-defined]
            outer = self._inspection.symbol_2d_outer
            if len(outer) >= 3:
                cr.move_to(outer[0][0] * scale, outer[0][1] * scale)  # type: ignore[attr-defined]
                for px, py in outer[1:]:
                    cr.line_to(px * scale, py * scale)  # type: ignore[attr-defined]
                cr.close_path()  # type: ignore[attr-defined]
                cr.set_source_rgba(0.86, 0.91, 0.95, 0.95)  # type: ignore[attr-defined]
                cr.fill_preserve()  # type: ignore[attr-defined]
                cr.set_source_rgb(0.16, 0.22, 0.28)  # type: ignore[attr-defined]
                cr.set_line_width(1.6)  # type: ignore[attr-defined]
                cr.stroke()  # type: ignore[attr-defined]
            creases = self._inspection.symbol_2d_creases
            if creases:
                cr.set_source_rgb(0.28, 0.34, 0.42)  # type: ignore[attr-defined]
                cr.set_line_width(0.9)  # type: ignore[attr-defined]
                for p0, p1 in creases:
                    cr.move_to(p0[0] * scale, p0[1] * scale)  # type: ignore[attr-defined]
                    cr.line_to(p1[0] * scale, p1[1] * scale)  # type: ignore[attr-defined]
                cr.stroke()  # type: ignore[attr-defined]
            # Front direction arrow pointing toward +Y (room side in 2D plan)
            ay = scale * 0.52
            cr.set_source_rgb(0.05, 0.55, 0.72)  # type: ignore[attr-defined]
            cr.move_to(0.0, ay + 9.0)  # type: ignore[attr-defined]
            cr.line_to(-6.0, ay)  # type: ignore[attr-defined]
            cr.line_to(6.0, ay)  # type: ignore[attr-defined]
            cr.close_path()  # type: ignore[attr-defined]
            cr.fill()  # type: ignore[attr-defined]
        finally:
            cr.restore()  # type: ignore[attr-defined]

    def _on_open_material_importer(self, _btn: Gtk.Button) -> None:
        dlg = MaterialImporterDialog(self, on_imported=lambda _m: self._rebuild_slot_rows())
        present_child_window(dlg, self)

    def _on_import_clicked(self, _btn: Gtk.Button) -> None:
        if not self._source_path or not Path(self._source_path).is_file():
            self.status_lbl.set_text("Please choose an .obj, .glb, or .gltf file first.")
            return
        slot_presets: dict[str, dict[str, object]] = {}
        for slot_name, cb in self._slot_combos.items():
            pid = cb.get_active_id() or ""
            if pid:
                slot_presets[slot_name] = {"preset": pid}
        raw_tags = [t.strip() for t in self.tags_entry.get_text().split(",") if t.strip()]
        try:
            sym_key = import_user_fixture_asset(
                self._source_path,
                label=self.label_entry.get_text().strip(),
                category=self.cat_combo.get_active_id() or "living_furniture",
                tags=raw_tags or None,
                mount_surface=self.mount_combo.get_active_id() or "auto",
                elevation_in=float(self.elev_spin.get_value()),
                unit_scale=self._selected_unit_scale(),
                z_up_input=bool(self.z_up_check.get_active()),
                rotate_z_deg=float(self._rot_deg),
                target_size_in=(
                    float(self.width_spin.get_value()),
                    float(self.depth_spin.get_value()),
                    float(self.height_spin.get_value()),
                ),
                aspect_lock=bool(self.aspect_check.get_active()),
                slot_presets=slot_presets,
            )
            if self.canvas is not None:
                self.canvas.active_fixture_type = sym_key  # type: ignore[attr-defined]
                if hasattr(self.canvas, "set_tool_mode"):
                    self.canvas.set_tool_mode("add_fixture")  # type: ignore[attr-defined]
                if hasattr(self.canvas, "update_hint"):
                    self.canvas.update_hint(  # type: ignore[attr-defined]
                        f"Imported '{self.label_entry.get_text().strip() or sym_key}' — click canvas to place"
                    )
            if callable(self.on_imported):
                self.on_imported(sym_key)
            self.close()
        except (OSError, RuntimeError, ValueError) as exc:
            self.status_lbl.set_text(f"Import error: {exc}")
