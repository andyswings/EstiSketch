"""GTK4 dialog for importing external PBR textures, folders, and ``.mtl`` libraries."""

from __future__ import annotations

from pathlib import Path
from typing import Callable

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gdk, Gio, Gtk  # noqa: E402

from ..material_library import (  # noqa: E402
    MaterialPreset,
    delete_user_material,
    import_mtl_library,
    import_pbr_folder,
    import_texture_material,
    load_user_materials,
)
from .file_dialogs import open_file_dialog  # noqa: E402

_STYLE_CHOICES: tuple[tuple[str, str], ...] = (
    ("solid", "Painted / Satin Solid"),
    ("wood_fine", "Fine Furniture Wood"),
    ("fabric_woven", "Woven Upholstery / Linen"),
    ("leather", "Full-Grain Leather"),
    ("marble", "Veined Marble"),
    ("granite", "Granite / Quartz"),
    ("brushed_metal", "Brushed Metal"),
    ("porcelain", "Vitreous Porcelain"),
    ("stone", "Natural Stone / Clay"),
    ("concrete", "Architectural Concrete"),
)


class MaterialImporterDialog(Gtk.Window):
    """Import external image textures, PBR folders, or ``.mtl`` libraries into EstiSketch."""

    def __init__(
        self,
        parent: Gtk.Window | None,
        on_imported: Callable[[list[MaterialPreset]], None] | None = None,
    ) -> None:
        super().__init__(
            title="Import PBR Material / Texture",
            transient_for=parent,
        )
        self.set_default_size(580, 560)
        self.on_imported = on_imported
        self._selected_path: str = ""

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        root.set_margin_top(12)
        root.set_margin_bottom(12)
        root.set_margin_start(12)
        root.set_margin_end(12)
        self.set_child(root)

        intro = Gtk.Label(
            label=(
                "Import diffuse/albedo PNG/JPEG textures, Poly Haven / AmbientCG / Blender PBR "
                "folders, or Wavefront .mtl material libraries to use on fixtures and 3D paint."
            ),
            xalign=0.0,
            wrap=True,
        )
        intro.add_css_class("dim-label")
        root.append(intro)

        # Source type mode selector
        mode_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        mode_row.append(Gtk.Label(label="Source Format:", xalign=0.0))
        self.mode_combo = Gtk.ComboBoxText()
        self.mode_combo.append("image", "Image Texture (.png / .jpg / .webp)")
        self.mode_combo.append("pbr_folder", "PBR Texture Folder (Poly Haven / AmbientCG)")
        self.mode_combo.append("mtl", "Wavefront Material Library (.mtl)")
        self.mode_combo.set_active_id("image")
        self.mode_combo.connect("changed", self._on_mode_changed)
        self.mode_combo.set_hexpand(True)
        mode_row.append(self.mode_combo)
        root.append(mode_row)

        # Path picker row
        path_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self.path_entry = Gtk.Entry()
        self.path_entry.set_placeholder_text("Select an image texture, PBR folder, or .mtl file...")
        self.path_entry.set_hexpand(True)
        self.path_entry.set_editable(False)
        path_row.append(self.path_entry)

        browse_btn = Gtk.Button(label="Browse...")
        browse_btn.connect("clicked", self._on_browse_clicked)
        path_row.append(browse_btn)
        root.append(path_row)

        # PBR Properties Frame
        prop_frame = Gtk.Frame(label="Material Properties")
        prop_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        prop_box.set_margin_top(8)
        prop_box.set_margin_bottom(8)
        prop_box.set_margin_start(8)
        prop_box.set_margin_end(8)
        prop_frame.set_child(prop_box)
        root.append(prop_frame)

        def _row(label_text: str, widget: Gtk.Widget) -> None:
            r = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            lbl = Gtk.Label(label=label_text, xalign=0.0)
            lbl.set_size_request(140, -1)
            r.append(lbl)
            widget.set_hexpand(True)
            r.append(widget)
            prop_box.append(r)

        self.name_entry = Gtk.Entry()
        self.name_entry.set_placeholder_text("Material display name (optional)")
        _row("Name:", self.name_entry)

        self.category_combo = Gtk.ComboBoxText()
        for cat in ("Imported", "Wood", "Fabric & Leather", "Stone & Countertop", "Metal", "Ceramic & Glass"):
            self.category_combo.append(cat, cat)
        self.category_combo.set_active_id("Imported")
        _row("Category:", self.category_combo)

        self.style_combo = Gtk.ComboBoxText()
        for sid, slabel in _STYLE_CHOICES:
            self.style_combo.append(sid, slabel)
        self.style_combo.set_active_id("solid")
        _row("Shader Finish:", self.style_combo)

        self.color_btn = Gtk.ColorButton()
        default_rgba = Gdk.RGBA()
        default_rgba.parse("#FFFFFF")
        self.color_btn.set_rgba(default_rgba)
        _row("Base Color / Tint:", self.color_btn)

        self.rough_spin = Gtk.SpinButton.new_with_range(0.05, 1.0, 0.05)
        self.rough_spin.set_digits(2)
        self.rough_spin.set_value(0.55)
        _row("Roughness (0-1):", self.rough_spin)

        self.metal_spin = Gtk.SpinButton.new_with_range(0.0, 1.0, 0.05)
        self.metal_spin.set_digits(2)
        self.metal_spin.set_value(0.0)
        _row("Metallic (0-1):", self.metal_spin)

        self.scale_spin = Gtk.SpinButton.new_with_range(0.1, 10.0, 0.1)
        self.scale_spin.set_digits(2)
        self.scale_spin.set_value(1.0)
        _row("Tile Scale (m):", self.scale_spin)

        # User Materials List
        list_frame = Gtk.Frame(label="Installed User Materials")
        list_scroll = Gtk.ScrolledWindow()
        list_scroll.set_vexpand(True)
        list_scroll.set_min_content_height(140)
        list_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.user_list = Gtk.ListBox()
        self.user_list.set_selection_mode(Gtk.SelectionMode.NONE)
        list_scroll.set_child(self.user_list)
        list_frame.set_child(list_scroll)
        root.append(list_frame)

        # Footer buttons
        footer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.status_lbl = Gtk.Label(label="", xalign=0.0)
        self.status_lbl.add_css_class("dim-label")
        self.status_lbl.set_hexpand(True)
        footer.append(self.status_lbl)

        close_btn = Gtk.Button(label="Close")
        close_btn.connect("clicked", lambda _b: self.close())
        footer.append(close_btn)

        self.import_btn = Gtk.Button(label="Import Material")
        self.import_btn.add_css_class("suggested-action")
        self.import_btn.connect("clicked", self._on_import_clicked)
        footer.append(self.import_btn)
        root.append(footer)

        self._refresh_user_list()

    def _on_mode_changed(self, _combo: Gtk.ComboBoxText) -> None:
        mode = self.mode_combo.get_active_id() or "image"
        is_image = mode == "image"
        self.style_combo.set_sensitive(is_image)
        self.color_btn.set_sensitive(is_image)
        self.rough_spin.set_sensitive(is_image)
        self.metal_spin.set_sensitive(is_image)

    def _on_browse_clicked(self, _btn: Gtk.Button) -> None:
        mode = self.mode_combo.get_active_id() or "image"
        if mode == "pbr_folder":
            dlg = Gtk.FileDialog()
            dlg.set_title("Select PBR Material Folder")

            def _done(d: Gtk.FileDialog, res: Gio.AsyncResult) -> None:
                try:
                    folder = d.select_folder_finish(res)
                except Exception:
                    folder = None
                if folder is not None and folder.get_path():
                    self._set_selected_path(str(folder.get_path()))

            dlg.select_folder(self, None, _done)
            return

        filt = Gtk.FileFilter()
        if mode == "mtl":
            filt.set_name("Wavefront MTL (*.mtl)")
            filt.add_pattern("*.mtl")
            title = "Select Wavefront Material Library (.mtl)"
        else:
            filt.set_name("Images (*.png, *.jpg, *.jpeg, *.webp, *.bmp)")
            for pat in ("*.png", "*.jpg", "*.jpeg", "*.webp", "*.bmp"):
                filt.add_pattern(pat)
            title = "Select Texture Image"

        open_file_dialog(
            self,
            title,
            [filt],
            self._set_selected_path,
            default_filter=filt,
        )

    def _set_selected_path(self, path: str) -> None:
        self._selected_path = str(path or "").strip()
        self.path_entry.set_text(self._selected_path)
        if self._selected_path and not self.name_entry.get_text().strip():
            stem = Path(self._selected_path).stem or Path(self._selected_path).name
            self.name_entry.set_text(stem.replace("_", " ").replace("-", " ").title())

    def _refresh_user_list(self) -> None:
        while True:
            ch = self.user_list.get_first_child()
            if ch is None:
                break
            self.user_list.remove(ch)

        mats = load_user_materials()
        if not mats:
            row = Gtk.ListBoxRow()
            lbl = Gtk.Label(label="No custom user materials imported yet.", xalign=0.0)
            lbl.add_css_class("dim-label")
            lbl.set_margin_top(6)
            lbl.set_margin_bottom(6)
            lbl.set_margin_start(8)
            row.set_child(lbl)
            self.user_list.append(row)
            return

        for mid, preset in sorted(mats.items(), key=lambda kv: kv[1].name.lower()):
            row = Gtk.ListBoxRow()
            hbox = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            hbox.set_margin_top(4)
            hbox.set_margin_bottom(4)
            hbox.set_margin_start(8)
            hbox.set_margin_end(8)

            swatch = Gtk.DrawingArea()
            swatch.set_content_width(24)
            swatch.set_content_height(24)

            def _draw_sw(_da: Gtk.DrawingArea, cr: object, _w: int, _h: int, p: MaterialPreset = preset) -> None:
                cr.set_source_rgb(p.color_rgb[0], p.color_rgb[1], p.color_rgb[2])  # type: ignore[attr-defined]
                cr.paint()

            swatch.set_draw_func(_draw_sw)
            hbox.append(swatch)

            info_lbl = Gtk.Label(
                label=f"{preset.name}  ({preset.category}, {preset.style})",
                xalign=0.0,
            )
            info_lbl.set_hexpand(True)
            hbox.append(info_lbl)

            del_btn = Gtk.Button(label="Delete")
            del_btn.connect("clicked", lambda _b, mat_id=mid: self._on_delete_clicked(mat_id))
            hbox.append(del_btn)
            row.set_child(hbox)
            self.user_list.append(row)

    def _on_delete_clicked(self, mat_id: str) -> None:
        if delete_user_material(mat_id):
            self._refresh_user_list()
            if callable(self.on_imported):
                self.on_imported([])

    def _on_import_clicked(self, _btn: Gtk.Button) -> None:
        src = self._selected_path.strip()
        if not src:
            self.status_lbl.set_text("Please select a texture file, folder, or .mtl first.")
            return
        mode = self.mode_combo.get_active_id() or "image"
        name = self.name_entry.get_text().strip()
        category = self.category_combo.get_active_id() or "Imported"
        scale = float(self.scale_spin.get_value())

        try:
            imported: list[MaterialPreset] = []
            if mode == "pbr_folder":
                imported.append(
                    import_pbr_folder(
                        src,
                        name=name,
                        category=category,
                        pattern_scale=scale,
                    )
                )
            elif mode == "mtl":
                imported.extend(
                    import_mtl_library(
                        src,
                        category=category,
                        pattern_scale=scale,
                    )
                )
            else:
                rgba = self.color_btn.get_rgba()
                imported.append(
                    import_texture_material(
                        src,
                        name=name,
                        category=category,
                        style=self.style_combo.get_active_id() or "solid",
                        roughness=float(self.rough_spin.get_value()),
                        metallic=float(self.metal_spin.get_value()),
                        pattern_scale=scale,
                        color_rgb=(float(rgba.red), float(rgba.green), float(rgba.blue)),
                    )
                )
            self._refresh_user_list()
            self.status_lbl.set_text(
                f"Imported {len(imported)} material(s): {', '.join(m.name for m in imported)}"
            )
            if callable(self.on_imported):
                self.on_imported(imported)
        except (OSError, ValueError) as exc:
            self.status_lbl.set_text(f"Import failed: {exc}")
