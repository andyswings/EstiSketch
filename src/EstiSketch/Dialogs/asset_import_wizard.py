"""4-step GTK4 wizard for importing `.glb`/`.gltf`/`.obj` models with zero Blender dependency."""

from __future__ import annotations

from pathlib import Path
from typing import Callable

import gi

gi.require_version("GdkPixbuf", "2.0")
gi.require_version("Gtk", "4.0")
from gi.repository import GdkPixbuf, GLib, Gtk  # noqa: E402

from .. import native_3d  # noqa: E402
from ..asset_packs import CANONICAL_MATERIAL_SLOTS  # noqa: E402
from ..fixtures_catalog import (  # noqa: E402
    FIXTURE_CATEGORIES,
    MOUNT_SURFACES,
    import_user_fixture_asset,
)
from ..material_library import get_all_materials  # noqa: E402
from .file_dialogs import open_file_dialog  # noqa: E402
from .material_importer import MaterialImporterDialog  # noqa: E402
from .unit_widgets import LengthSpinAdapter  # noqa: E402
from .window_utils import present_child_window  # noqa: E402

HIGH_POLY_WARNING_THRESHOLD = 25_000
_STEP_KEYS: tuple[str, ...] = ("step_file", "step_orient", "step_symbol", "step_meta")
_STEP_LABELS: tuple[str, ...] = (
    "1. File",
    "2. Orient & Scale",
    "3. 2D & Materials",
    "4. Metadata",
)

_UNIT_OPTIONS: tuple[tuple[str, str, float], ...] = (
    ("meters", "Meters (1.0)", 1.0),
    ("centimeters", "Centimeters (0.01)", 0.01),
    ("millimeters", "Millimeters (0.001)", 0.001),
    ("inches", "Inches (0.0254)", 0.0254),
    ("feet", "Feet (0.3048)", 0.3048),
)


class AssetImportWizard(Gtk.Window):
    """4-step guided importer turning `.glb`/`.gltf`/`.obj` meshes into catalog fixtures."""

    def __init__(
        self,
        parent: Gtk.Window | None,
        canvas: object | None = None,
        initial_path: str = "",
        on_imported: Callable[[str], None] | None = None,
    ) -> None:
        """Create the 4-step 3D Asset Import Wizard."""
        super().__init__(
            title="Import 3D Fixture / Model Wizard (.glb / .gltf / .obj)",
            transient_for=parent,
        )
        self.set_default_size(760, 620)
        self.canvas = canvas
        self.on_imported = on_imported
        self._source_path: str = str(initial_path or "").strip()
        self._inspection: native_3d.AssetInspection | None = None
        self._block_dim_sync: bool = False
        self._aspect_ratio_wd: float = 1.0
        self._rot_x_deg: float = 0.0
        self._rot_y_deg: float = 0.0
        self._rot_z_deg: float = 0.0
        self._current_step: int = 0
        self._preview_pixbuf: GdkPixbuf.Pixbuf | None = None
        self._slot_canonical_combos: dict[str, Gtk.ComboBoxText] = {}
        self._slot_preset_combos: dict[str, Gtk.ComboBoxText] = {}

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        root.set_margin_top(12)
        root.set_margin_bottom(12)
        root.set_margin_start(12)
        root.set_margin_end(12)
        self.set_child(root)

        # Step header bar
        step_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self._step_buttons: list[Gtk.Button] = []
        for idx, title in enumerate(_STEP_LABELS):
            btn = Gtk.Button(label=title)
            btn.add_css_class("flat")
            btn.connect("clicked", lambda _b, i=idx: self.go_to_step(i))
            self._step_buttons.append(btn)
            step_bar.append(btn)
            if idx < len(_STEP_LABELS) - 1:
                arrow = Gtk.Label(label="\u2192")
                arrow.add_css_class("dim-label")
                step_bar.append(arrow)
        root.append(step_bar)

        sep_top = Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL)
        root.append(sep_top)

        self.step_stack = Gtk.Stack(transition_type=Gtk.StackTransitionType.NONE)
        self.step_stack.set_vexpand(True)
        self.step_stack.set_hexpand(True)
        self.step_stack.add_named(self._build_step_file(), _STEP_KEYS[0])
        self.step_stack.add_named(self._build_step_orient(), _STEP_KEYS[1])
        self.step_stack.add_named(self._build_step_symbol_materials(), _STEP_KEYS[2])
        self.step_stack.add_named(self._build_step_metadata(), _STEP_KEYS[3])
        root.append(self.step_stack)

        # Footer navigation
        footer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.status_lbl = Gtk.Label(
            label="Zero Blender dependency: powered natively by EstiSketch Rust importer.",
            xalign=0.0,
        )
        self.status_lbl.add_css_class("dim-label")
        self.status_lbl.set_hexpand(True)
        self.status_lbl.set_wrap(True)
        footer.append(self.status_lbl)

        self.cancel_btn = Gtk.Button(label="Cancel")
        self.cancel_btn.connect("clicked", lambda _b: self.close())
        footer.append(self.cancel_btn)

        self.back_btn = Gtk.Button(label="\u2190 Back")
        self.back_btn.connect("clicked", lambda _b: self.go_to_step(self._current_step - 1))
        footer.append(self.back_btn)

        self.next_btn = Gtk.Button(label="Next \u2192")
        self.next_btn.add_css_class("suggested-action")
        self.next_btn.connect("clicked", lambda _b: self.go_to_step(self._current_step + 1))
        footer.append(self.next_btn)

        self.import_btn = Gtk.Button(label="Import & Place Fixture")
        self.import_btn.add_css_class("suggested-action")
        self.import_btn.connect("clicked", self._on_import_clicked)
        footer.append(self.import_btn)
        root.append(footer)

        self.go_to_step(0)
        if self._source_path:
            self._set_source_file(self._source_path)

    def _labeled_row(self, container: Gtk.Box, lbl_text: str, widget: Gtk.Widget) -> None:
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        lbl = Gtk.Label(label=lbl_text, xalign=0.0)
        lbl.set_size_request(145, -1)
        row.append(lbl)
        widget.set_hexpand(True)
        row.append(widget)
        container.append(row)

    def _build_step_file(self) -> Gtk.Widget:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        box.set_margin_top(6)

        intro = Gtk.Label(
            label="Select a .glb, .gltf, or .obj (+ optional .mtl) 3D model to inspect.",
            xalign=0.0,
        )
        intro.add_css_class("dim-label")
        box.append(intro)

        file_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self.file_entry = Gtk.Entry()
        self.file_entry.set_placeholder_text("Select an .obj (+ .mtl), .glb, or .gltf model...")
        self.file_entry.set_editable(False)
        self.file_entry.set_hexpand(True)
        file_row.append(self.file_entry)

        browse_btn = Gtk.Button(label="Browse 3D Model...")
        browse_btn.connect("clicked", self._on_browse_clicked)
        file_row.append(browse_btn)
        box.append(file_row)

        stats_frame = Gtk.Frame(label="Mesh Inspection")
        stats_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        stats_box.set_margin_top(8)
        stats_box.set_margin_bottom(8)
        stats_box.set_margin_start(10)
        stats_box.set_margin_end(10)
        stats_frame.set_child(stats_box)
        self.step1_stats_lbl = Gtk.Label(label="No model loaded yet.", xalign=0.0, wrap=True)
        stats_box.append(self.step1_stats_lbl)
        box.append(stats_frame)

        simp_frame = Gtk.Frame(label="Mesh Simplification (Optional)")
        simp_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        simp_box.set_margin_top(8)
        simp_box.set_margin_bottom(8)
        simp_box.set_margin_start(10)
        simp_box.set_margin_end(10)
        simp_frame.set_child(simp_box)

        self.poly_warning_lbl = Gtk.Label(
            label=(
                "High triangle count detected (> 25,000). Enable simplification "
                "for smoother 2D/3D viewport performance."
            ),
            xalign=0.0,
            wrap=True,
        )
        self.poly_warning_lbl.add_css_class("warning")
        self.poly_warning_lbl.set_visible(False)
        simp_box.append(self.poly_warning_lbl)

        self.simplify_check = Gtk.CheckButton(
            label="Simplify mesh using spatial vertex clustering"
        )
        self.simplify_check.connect("toggled", lambda _c: self._reinspect(reset_dims=False))
        simp_box.append(self.simplify_check)

        self.max_tris_spin = Gtk.SpinButton.new_with_range(200, 100_000, 500)
        self.max_tris_spin.set_value(12_000)
        self.max_tris_spin.connect("value-changed", lambda _s: self._on_max_tris_changed())
        self._labeled_row(simp_box, "Target Max Triangles:", self.max_tris_spin)
        box.append(simp_frame)

        return box

    def _build_step_orient(self) -> Gtk.Widget:
        body = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        body.set_margin_top(6)

        left = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        left.set_hexpand(True)
        body.append(left)

        xf_frame = Gtk.Frame(label="Units, Axis & Orientation")
        xf_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        xf_box.set_margin_top(8)
        xf_box.set_margin_bottom(8)
        xf_box.set_margin_start(10)
        xf_box.set_margin_end(10)
        xf_frame.set_child(xf_box)
        left.append(xf_frame)

        self.unit_combo = Gtk.ComboBoxText()
        for uid, ulabel, _scale in _UNIT_OPTIONS:
            self.unit_combo.append(uid, ulabel)
        self.unit_combo.set_active_id("meters")
        self.unit_combo.connect("changed", lambda _c: self._reinspect(reset_dims=True))
        self._labeled_row(xf_box, "Source Units:", self.unit_combo)

        self.z_up_check = Gtk.CheckButton(label="Source is Z-Up (Blender / CAD)")
        self.z_up_check.connect("toggled", lambda _c: self._reinspect(reset_dims=True))
        xf_box.append(self.z_up_check)

        rot_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        rot_x_btn = Gtk.Button(label="Rotate X +90\u00b0")
        rot_x_btn.connect("clicked", lambda _b: self._rotate_axis("x"))
        rot_y_btn = Gtk.Button(label="Rotate Y +90\u00b0")
        rot_y_btn.connect("clicked", lambda _b: self._rotate_axis("y"))
        rot_z_btn = Gtk.Button(label="Rotate Z +90\u00b0")
        rot_z_btn.connect("clicked", lambda _b: self._rotate_axis("z"))
        reset_rot_btn = Gtk.Button(label="Reset")
        reset_rot_btn.connect("clicked", self._on_reset_rotation)
        rot_row.append(rot_x_btn)
        rot_row.append(rot_y_btn)
        rot_row.append(rot_z_btn)
        rot_row.append(reset_rot_btn)
        xf_box.append(rot_row)

        self.rot_status_lbl = Gtk.Label(
            label="Rotation: X 0\u00b0, Y 0\u00b0, Z 0\u00b0  |  Anchor: bottom_center (grounded)",
            xalign=0.0,
        )
        self.rot_status_lbl.add_css_class("dim-label")
        xf_box.append(self.rot_status_lbl)

        scale_frame = Gtk.Frame(label="Physical Dimensions (Active Display Units)")
        scale_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        scale_box.set_margin_top(8)
        scale_box.set_margin_bottom(8)
        scale_box.set_margin_start(10)
        scale_box.set_margin_end(10)
        scale_frame.set_child(scale_box)
        left.append(scale_frame)

        self.width_spin = Gtk.SpinButton.new_with_range(2.0, 480.0, 0.5)
        self.width_adapter = LengthSpinAdapter(self.width_spin, 2.0, 480.0, 0.5, 1, initial_in=24.0)
        self.width_spin.connect("value-changed", self._on_width_changed)
        self._labeled_row(scale_box, "Width:", self.width_spin)

        self.depth_spin = Gtk.SpinButton.new_with_range(2.0, 480.0, 0.5)
        self.depth_adapter = LengthSpinAdapter(self.depth_spin, 2.0, 480.0, 0.5, 1, initial_in=24.0)
        self.depth_spin.connect("value-changed", self._on_depth_changed)
        self._labeled_row(scale_box, "Depth:", self.depth_spin)

        self.height_spin = Gtk.SpinButton.new_with_range(0.5, 240.0, 0.5)
        self.height_adapter = LengthSpinAdapter(
            self.height_spin, 0.5, 240.0, 0.5, 1, initial_in=30.0
        )
        self._labeled_row(scale_box, "Height:", self.height_spin)

        self.aspect_check = Gtk.CheckButton(label="Lock Width / Depth Aspect Ratio")
        self.aspect_check.set_active(True)
        scale_box.append(self.aspect_check)

        # Right: 3D isometric offscreen preview + 2D orientation arrow
        right = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        right.set_size_request(240, -1)
        body.append(right)

        prev_frame = Gtk.Frame(label="3D Preview & Front Arrow")
        prev_inner = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        prev_inner.set_margin_top(6)
        prev_inner.set_margin_bottom(6)
        prev_inner.set_margin_start(6)
        prev_inner.set_margin_end(6)
        prev_frame.set_child(prev_inner)

        self.orient_preview_da = Gtk.DrawingArea()
        self.orient_preview_da.set_content_width(216)
        self.orient_preview_da.set_content_height(216)
        self.orient_preview_da.set_draw_func(self._draw_orient_preview)
        prev_inner.append(self.orient_preview_da)

        self.orient_hint_lbl = Gtk.Label(
            label="Blue arrow = room-facing front (snaps back edge flush to wall).",
            xalign=0.0,
            wrap=True,
        )
        self.orient_hint_lbl.add_css_class("dim-label")
        prev_inner.append(self.orient_hint_lbl)
        right.append(prev_frame)
        return body

    def _build_step_symbol_materials(self) -> Gtk.Widget:
        body = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        body.set_margin_top(6)

        left = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        left.set_hexpand(True)
        body.append(left)

        detail_frame = Gtk.Frame(label="2D Plan Symbol Projection")
        detail_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        detail_box.set_margin_top(8)
        detail_box.set_margin_bottom(8)
        detail_box.set_margin_start(10)
        detail_box.set_margin_end(10)
        detail_frame.set_child(detail_box)

        self.crease_scale = Gtk.Scale.new_with_range(
            Gtk.Orientation.HORIZONTAL, 0.0, 200.0, 10.0
        )
        self.crease_scale.set_value(100.0)
        self.crease_scale.set_draw_value(True)
        self.crease_scale.connect("value-changed", lambda _s: self._reinspect(reset_dims=False))
        self._labeled_row(detail_box, "2D Crease Detail (%):", self.crease_scale)
        left.append(detail_frame)

        mat_frame = Gtk.Frame(label="Material Slot Mapping & Default Presets")
        mat_outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        mat_outer.set_margin_top(8)
        mat_outer.set_margin_bottom(8)
        mat_outer.set_margin_start(10)
        mat_outer.set_margin_end(10)
        mat_frame.set_child(mat_outer)

        slots_scroll = Gtk.ScrolledWindow()
        slots_scroll.set_vexpand(True)
        slots_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.slots_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        slots_scroll.set_child(self.slots_box)
        mat_outer.append(slots_scroll)

        imp_mat_btn = Gtk.Button(label="Import External PBR Material / Texture...")
        imp_mat_btn.connect("clicked", self._on_open_material_importer)
        mat_outer.append(imp_mat_btn)
        mat_frame.set_vexpand(True)
        left.append(mat_frame)

        right = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        right.set_size_request(230, -1)
        body.append(right)

        prev_frame = Gtk.Frame(label="Auto 2D Plan Symbol")
        prev_inner = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        prev_inner.set_margin_top(8)
        prev_inner.set_margin_bottom(8)
        prev_inner.set_margin_start(8)
        prev_inner.set_margin_end(8)
        prev_frame.set_child(prev_inner)

        self.preview_da = Gtk.DrawingArea()
        self.preview_da.set_content_width(204)
        self.preview_da.set_content_height(204)
        self.preview_da.set_draw_func(self._draw_2d_preview)
        prev_inner.append(self.preview_da)

        self.stats_lbl = Gtk.Label(label="No model loaded yet.", xalign=0.0, wrap=True)
        self.stats_lbl.add_css_class("dim-label")
        prev_inner.append(self.stats_lbl)
        right.append(prev_frame)
        return body

    def _build_step_metadata(self) -> Gtk.Widget:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        box.set_margin_top(6)

        meta_frame = Gtk.Frame(label="Fixture Catalog Metadata")
        meta_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        meta_box.set_margin_top(8)
        meta_box.set_margin_bottom(8)
        meta_box.set_margin_start(10)
        meta_box.set_margin_end(10)
        meta_frame.set_child(meta_box)

        self.label_entry = Gtk.Entry()
        self.label_entry.set_placeholder_text("e.g. Mid-Century Accent Chair")
        self._labeled_row(meta_box, "Display Name:", self.label_entry)

        self.cat_combo = Gtk.ComboBoxText()
        for cid, clabel in FIXTURE_CATEGORIES:
            self.cat_combo.append(cid, clabel)
        self.cat_combo.set_active_id("living_furniture")
        self._labeled_row(meta_box, "Category:", self.cat_combo)

        self.mount_combo = Gtk.ComboBoxText()
        for ms in MOUNT_SURFACES:
            self.mount_combo.append(ms, ms.title())
        self.mount_combo.set_active_id("auto")
        self._labeled_row(meta_box, "Mount Surface:", self.mount_combo)

        self.elev_spin = Gtk.SpinButton.new_with_range(0.0, 120.0, 1.0)
        self.elev_adapter = LengthSpinAdapter(self.elev_spin, 0.0, 120.0, 1.0, 1, initial_in=0.0)
        self._labeled_row(meta_box, "Default Elevation:", self.elev_spin)

        self.tags_entry = Gtk.Entry()
        self.tags_entry.set_placeholder_text("chair, modern, wood (comma-separated)")
        self._labeled_row(meta_box, "Search Tags:", self.tags_entry)
        box.append(meta_frame)

        sum_frame = Gtk.Frame(label="Import Summary")
        sum_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        sum_box.set_margin_top(8)
        sum_box.set_margin_bottom(8)
        sum_box.set_margin_start(10)
        sum_box.set_margin_end(10)
        sum_frame.set_child(sum_box)
        self.summary_lbl = Gtk.Label(label="", xalign=0.0, wrap=True)
        sum_box.append(self.summary_lbl)
        box.append(sum_frame)
        return box

    def go_to_step(self, step_idx: int) -> None:
        """Navigate to wizard step ``step_idx`` (clamped ``0..3``) and update controls."""
        target = max(0, min(len(_STEP_KEYS) - 1, int(step_idx)))
        self._current_step = target
        self.step_stack.set_visible_child_name(_STEP_KEYS[target])
        for idx, btn in enumerate(self._step_buttons):
            if idx == target:
                btn.add_css_class("suggested-action")
            else:
                btn.remove_css_class("suggested-action")
        self.back_btn.set_sensitive(target > 0)
        self.next_btn.set_visible(target < len(_STEP_KEYS) - 1)
        self.import_btn.set_visible(target == len(_STEP_KEYS) - 1)
        if target == 1:
            self._render_3d_preview()
        elif target == 3:
            self._refresh_summary()

    def _selected_unit_scale(self) -> float:
        uid = self.unit_combo.get_active_id() or "meters"
        for opt_id, _lbl, scale in _UNIT_OPTIONS:
            if opt_id == uid:
                return scale
        return 1.0

    def _current_crease_detail(self) -> float:
        return max(0.0, min(2.0, float(self.crease_scale.get_value()) / 100.0))

    def _current_max_triangles(self) -> int | None:
        if not self.simplify_check.get_active():
            return None
        return max(200, int(self.max_tris_spin.get_value()))

    def _current_slot_map(self) -> dict[str, str]:
        mapping: dict[str, str] = {}
        for slot_name, cb in self._slot_canonical_combos.items():
            chosen = cb.get_active_id() or ""
            if chosen:
                mapping[slot_name] = chosen
        return mapping

    def _on_max_tris_changed(self) -> None:
        if self.simplify_check.get_active():
            self._reinspect(reset_dims=False)

    def _rotate_axis(self, axis: str) -> None:
        if axis == "x":
            self._rot_x_deg = (self._rot_x_deg + 90.0) % 360.0
        elif axis == "y":
            self._rot_y_deg = (self._rot_y_deg + 90.0) % 360.0
        else:
            self._rot_z_deg = (self._rot_z_deg + 90.0) % 360.0
        self._reinspect(reset_dims=True)

    def _on_reset_rotation(self, _btn: Gtk.Button) -> None:
        self._rot_x_deg = 0.0
        self._rot_y_deg = 0.0
        self._rot_z_deg = 0.0
        self._reinspect(reset_dims=True)

    def _on_browse_clicked(self, _btn: Gtk.Button) -> None:
        filt = Gtk.FileFilter()
        filt.set_name("3D Models (*.glb, *.gltf, *.obj)")
        filt.add_pattern("*.glb")
        filt.add_pattern("*.gltf")
        filt.add_pattern("*.obj")
        open_file_dialog(
            self,
            "Select 3D Model (.glb / .gltf / .obj)",
            [filt],
            self._set_source_file,
            default_filter=filt,
        )

    def _set_source_file(self, path: str) -> None:
        self._source_path = str(path or "").strip()
        self.file_entry.set_text(self._source_path)
        if not self._source_path:
            return
        p = Path(self._source_path)
        self._rot_x_deg = 0.0
        self._rot_y_deg = 0.0
        self._rot_z_deg = 0.0
        if not self.label_entry.get_text().strip():
            self.label_entry.set_text(p.stem.replace("_", " ").replace("-", " ").title())
        self._reinspect(reset_dims=True)

    def _reinspect(self, *, reset_dims: bool = False) -> None:
        if not self._source_path or not Path(self._source_path).is_file():
            return
        if not native_3d.is_native_3d_available():
            self.step1_stats_lbl.set_text("Native 3D engine is not built.")
            return
        try:
            info = native_3d.inspect_3d_asset_with_options(
                self._source_path,
                unit_scale=self._selected_unit_scale(),
                z_up_input=bool(self.z_up_check.get_active()),
                rotate_x_deg=self._rot_x_deg,
                rotate_y_deg=self._rot_y_deg,
                rotate_z_deg=self._rot_z_deg,
                max_triangles=self._current_max_triangles(),
                crease_detail=self._current_crease_detail(),
            )
            self._inspection = info
        except (OSError, RuntimeError, ValueError) as exc:
            self._inspection = None
            msg = f"Error inspecting mesh: {exc}"
            self.step1_stats_lbl.set_text(msg)
            self.stats_lbl.set_text(msg)
            self.preview_da.queue_draw()
            self.orient_preview_da.queue_draw()
            return

        in_per_m = 1.0 / 0.0254
        w_in = max(2.0, info.size_m[0] * in_per_m)
        d_in = max(2.0, info.size_m[1] * in_per_m)
        h_in = max(0.5, info.size_m[2] * in_per_m)
        self._aspect_ratio_wd = w_in / max(d_in, 1e-3)
        if reset_dims:
            self._block_dim_sync = True
            try:
                self.width_adapter.set_inches(round(w_in, 1))
                self.depth_adapter.set_inches(round(d_in, 1))
                self.height_adapter.set_inches(round(h_in, 1))
            finally:
                self._block_dim_sync = False

        self.poly_warning_lbl.set_visible(info.triangle_count > HIGH_POLY_WARNING_THRESHOLD)
        summary = (
            f"File: {Path(self._source_path).name}\n"
            f"Triangles: {info.triangle_count:,}\n"
            f"Bounds: {w_in:.1f}\" \u00d7 {d_in:.1f}\" \u00d7 {h_in:.1f}\"\n"
            f"Material Slots: {len(info.material_slots)}\n"
            f"2D Creases: {len(info.symbol_2d_creases)}"
        )
        self.step1_stats_lbl.set_text(summary)
        self.stats_lbl.set_text(summary)
        self.rot_status_lbl.set_text(
            f"Rotation: X {self._rot_x_deg:.0f}\u00b0, Y {self._rot_y_deg:.0f}\u00b0, "
            f"Z {self._rot_z_deg:.0f}\u00b0  |  Anchor: bottom_center"
        )
        self._rebuild_slot_rows()
        if self._current_step == 1:
            self._render_3d_preview()
        self.preview_da.queue_draw()
        self.orient_preview_da.queue_draw()
        self._refresh_summary()

    def _render_3d_preview(self) -> None:
        self._preview_pixbuf = None
        if any((
            not self._source_path,
            self._inspection is None,
            not native_3d.is_native_3d_available(),
        )):
            return
        try:
            import tempfile
            from ..scene_ir import FixtureIR, LevelIR, SCENE_IR_SCHEMA_VERSION, SceneIR

            with tempfile.TemporaryDirectory(prefix="esk_wiz_prev_") as tmp:
                glb_tmp = Path(tmp) / "preview.glb"
                info = native_3d.import_3d_asset_with_options(
                    self._source_path,
                    glb_tmp,
                    unit_scale=self._selected_unit_scale(),
                    z_up_input=bool(self.z_up_check.get_active()),
                    rotate_x_deg=self._rot_x_deg,
                    rotate_y_deg=self._rot_y_deg,
                    rotate_z_deg=self._rot_z_deg,
                    max_triangles=self._current_max_triangles(),
                    crease_detail=self._current_crease_detail(),
                )
                sess = native_3d.create_native_session()
                w_m, d_m, h_m = info.size_m
                fx = FixtureIR(
                    id="wiz_preview",
                    level_id="lvl_0",
                    symbol_type="wiz_preview",
                    category="living_furniture",
                    loc_m=(0.0, 0.0, 0.0),
                    rot_z_rad=0.0,
                    width_m=float(w_m),
                    depth_m=float(d_m),
                    height_m=float(h_m),
                    has_countertop=False,
                    countertop_overhang_m=0.0,
                    countertop_thickness_m=0.038,
                    countertop_material="quartz",
                    has_backsplash=False,
                    custom_glb_path=str(glb_tmp),
                )
                sc = SceneIR(
                    schema_version=SCENE_IR_SCHEMA_VERSION,
                    levels=[
                        LevelIR(
                            id="lvl_0",
                            name="Level 1",
                            elevation_m=0.0,
                            height_m=2.74,
                            floor_thickness_m=0.254,
                        )
                    ],
                    fixtures=[fx],
                )
                sess.load_scene(sc.to_json())
                sess.set_camera_preset("iso")
                sess.fit_scene()
                rgba = sess.render_offscreen_rgba(200, 200)
                gbytes = GLib.Bytes.new(rgba)
                self._preview_pixbuf = GdkPixbuf.Pixbuf.new_from_bytes(
                    gbytes, GdkPixbuf.Colorspace.RGB, True, 8, 200, 200, 200 * 4
                )
        except (OSError, RuntimeError, ValueError):
            self._preview_pixbuf = None
        self.orient_preview_da.queue_draw()

    def _rebuild_slot_rows(self) -> None:
        while True:
            ch = self.slots_box.get_first_child()
            if ch is None:
                break
            self.slots_box.remove(ch)
        prev_canon = {k: cb.get_active_id() or "" for k, cb in self._slot_canonical_combos.items()}
        prev_preset = {k: cb.get_active_id() or "" for k, cb in self._slot_preset_combos.items()}
        self._slot_canonical_combos.clear()
        self._slot_preset_combos.clear()
        if self._inspection is None or not self._inspection.material_slots:
            return

        sorted_mats = sorted(get_all_materials().values(), key=lambda m: (m.category, m.name))
        for slot in self._inspection.material_slots:
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
            lbl = Gtk.Label(label=f"{slot.name}:", xalign=0.0)
            lbl.set_size_request(110, -1)
            row.append(lbl)

            canon_cb = Gtk.ComboBoxText()
            canon_cb.append("", "Keep Slot")
            for cname in CANONICAL_MATERIAL_SLOTS:
                canon_cb.append(cname, cname)
            chosen_c = prev_canon.get(slot.name, "")
            if not chosen_c and slot.name in CANONICAL_MATERIAL_SLOTS:
                chosen_c = slot.name
            canon_cb.set_active_id(chosen_c)
            if canon_cb.get_active_id() is None:
                canon_cb.set_active_id("")
            canon_cb.set_tooltip_text("Map to canonical recolorable material slot")
            row.append(canon_cb)

            preset_cb = Gtk.ComboBoxText()
            preset_cb.append("", "Keep Material")
            for mp in sorted_mats:
                preset_cb.append(mp.id, mp.name)
            preset_cb.set_active_id(prev_preset.get(slot.name, ""))
            if preset_cb.get_active_id() is None:
                preset_cb.set_active_id("")
            preset_cb.set_hexpand(True)
            row.append(preset_cb)

            self._slot_canonical_combos[slot.name] = canon_cb
            self._slot_preset_combos[slot.name] = preset_cb
            self.slots_box.append(row)

    def _on_width_changed(self, _spin: Gtk.SpinButton) -> None:
        if self._block_dim_sync or not self.aspect_check.get_active():
            return
        self._block_dim_sync = True
        try:
            new_w = self.width_adapter.read_inches()
            self.depth_adapter.set_inches(new_w / max(self._aspect_ratio_wd, 1e-3))
        finally:
            self._block_dim_sync = False

    def _on_depth_changed(self, _spin: Gtk.SpinButton) -> None:
        if self._block_dim_sync or not self.aspect_check.get_active():
            return
        self._block_dim_sync = True
        try:
            new_d = self.depth_adapter.read_inches()
            self.width_adapter.set_inches(new_d * self._aspect_ratio_wd)
        finally:
            self._block_dim_sync = False

    def _draw_orient_preview(
        self, _da: Gtk.DrawingArea, cr: object, width: int, height: int
    ) -> None:
        if self._preview_pixbuf is not None:
            from gi.repository import Gdk

            cr.save()  # type: ignore[attr-defined]
            try:
                cr.set_source_rgb(0.95, 0.95, 0.94)  # type: ignore[attr-defined]
                cr.paint()  # type: ignore[attr-defined]
                Gdk.cairo_set_source_pixbuf(cr, self._preview_pixbuf, 8.0, 4.0)
                cr.paint()  # type: ignore[attr-defined]
                # Draw compact front arrow indicator at bottom edge
                cr.set_source_rgb(0.05, 0.55, 0.72)  # type: ignore[attr-defined]
                cx = width * 0.5
                cy = height - 18.0
                cr.move_to(cx, cy + 10.0)  # type: ignore[attr-defined]
                cr.line_to(cx - 7.0, cy)  # type: ignore[attr-defined]
                cr.line_to(cx + 7.0, cy)  # type: ignore[attr-defined]
                cr.close_path()  # type: ignore[attr-defined]
                cr.fill()  # type: ignore[attr-defined]
            finally:
                cr.restore()  # type: ignore[attr-defined]
            return
        self._draw_2d_preview(_da, cr, width, height)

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

    def _refresh_summary(self) -> None:
        if not self._source_path or self._inspection is None:
            self.summary_lbl.set_text("Choose a 3D model file in Step 1 to begin.")
            return
        w_in = self.width_adapter.get_inches()
        d_in = self.depth_adapter.get_inches()
        h_in = self.height_adapter.get_inches()
        max_tris = self._current_max_triangles()
        simp_txt = f"Max {max_tris:,} tris" if max_tris is not None else "No simplification"
        mapped = len(self._current_slot_map())
        self.summary_lbl.set_text(
            f"Source: {Path(self._source_path).name}\n"
            f"Size: {w_in:.1f}\" W \u00d7 {d_in:.1f}\" D \u00d7 {h_in:.1f}\" H\n"
            f"Rotation: ({self._rot_x_deg:.0f}\u00b0, {self._rot_y_deg:.0f}\u00b0, "
            f"{self._rot_z_deg:.0f}\u00b0)\n"
            f"Simplification: {simp_txt}  |  2D Detail: {int(self.crease_scale.get_value())}%\n"
            f"Canonical Slot Mappings: {mapped}"
        )

    def _on_import_clicked(self, _btn: Gtk.Button) -> None:
        if not self._source_path or not Path(self._source_path).is_file():
            self.status_lbl.set_text("Please select a .glb, .gltf, or .obj file first.")
            self.go_to_step(0)
            return
        slot_map = self._current_slot_map()
        slot_presets: dict[str, dict[str, object]] = {}
        for slot_name, cb in self._slot_preset_combos.items():
            pid = cb.get_active_id() or ""
            if pid:
                target_key = slot_map.get(slot_name, slot_name)
                slot_presets[target_key] = {"preset": pid}
        raw_tags = [t.strip() for t in self.tags_entry.get_text().split(",") if t.strip()]
        try:
            sym_key = import_user_fixture_asset(
                self._source_path,
                label=self.label_entry.get_text().strip(),
                category=self.cat_combo.get_active_id() or "living_furniture",
                tags=raw_tags or None,
                mount_surface=self.mount_combo.get_active_id() or "auto",
                elevation_in=self.elev_adapter.read_inches(),
                unit_scale=self._selected_unit_scale(),
                z_up_input=bool(self.z_up_check.get_active()),
                rotate_x_deg=float(self._rot_x_deg),
                rotate_y_deg=float(self._rot_y_deg),
                rotate_z_deg=float(self._rot_z_deg),
                target_size_in=(
                    self.width_adapter.read_inches(),
                    self.depth_adapter.read_inches(),
                    self.height_adapter.read_inches(),
                ),
                aspect_lock=bool(self.aspect_check.get_active()),
                max_triangles=self._current_max_triangles(),
                crease_detail=self._current_crease_detail(),
                material_slot_map=slot_map or None,
                slot_presets=slot_presets,
            )
            if self.canvas is not None:
                self.canvas.active_fixture_type = sym_key  # type: ignore[attr-defined]
                if hasattr(self.canvas, "set_tool_mode"):
                    self.canvas.set_tool_mode("add_fixture")  # type: ignore[attr-defined]
                if hasattr(self.canvas, "update_hint"):
                    lbl = self.label_entry.get_text().strip() or sym_key
                    self.canvas.update_hint(  # type: ignore[attr-defined]
                        f"Imported '{lbl}' \u2014 click canvas to place"
                    )
            if callable(self.on_imported):
                self.on_imported(sym_key)
            self.close()
        except (OSError, RuntimeError, ValueError) as exc:
            self.status_lbl.set_text(f"Import error: {exc}")
