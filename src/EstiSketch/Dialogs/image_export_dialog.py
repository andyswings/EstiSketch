"""GTK4 dialog for exporting 2D floor plan and 3D viewport images (PNG / JPG)."""

from __future__ import annotations

from pathlib import Path
from typing import Callable

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gio, Gtk  # noqa: E402

from .window_utils import release_file_dialog, retain_file_dialog  # noqa: E402
from ..Canvas.export_bounds import _ExportCanvas  # noqa: E402
from ..image_export import (  # noqa: E402
    Snapshot3DSource,
    export_2d_plan_image,
    export_3d_viewport_image,
)

_PRESETS: tuple[tuple[str, int, int], ...] = (
    ("hd", 1920, 1080),
    ("print_2k", 2400, 1600),
    ("uhd_4k", 3840, 2160),
    ("custom", 0, 0),
)


def show_image_export_dialog(
    parent: Gtk.Window | None,
    canvas: _ExportCanvas,
    viewport_3d: Snapshot3DSource,
    *,
    default_stem: str = "project",
    initial_source: str = "2d",
    on_exported: Callable[[str, int], None] | None = None,
) -> Gtk.Dialog:
    """Present the PNG / JPG image export configuration dialog."""
    dialog = Gtk.Dialog(
        title="Export Image (PNG / JPG)",
        transient_for=parent,
        modal=True,
    )
    dialog.set_default_size(460, 380)
    dialog.add_buttons(
        "Cancel",
        Gtk.ResponseType.CANCEL,
        "Export...",
        Gtk.ResponseType.OK,
    )
    ok_btn = dialog.get_widget_for_response(Gtk.ResponseType.OK)
    if ok_btn is not None:
        ok_btn.add_css_class("suggested-action")

    content = dialog.get_content_area()
    content.set_spacing(12)
    content.set_margin_start(16)
    content.set_margin_end(16)
    content.set_margin_top(16)
    content.set_margin_bottom(12)

    grid = Gtk.Grid(column_spacing=14, row_spacing=10)
    content.append(grid)

    def _add_row(row: int, label_text: str, widget: Gtk.Widget) -> Gtk.Label:
        lbl = Gtk.Label(label=label_text)
        lbl.set_xalign(0.0)
        lbl.set_hexpand(True)
        grid.attach(lbl, 0, row, 1, 1)
        grid.attach(widget, 1, row, 1, 1)
        return lbl

    # 1. Source (2D / 3D)
    source_combo = Gtk.ComboBoxText()
    source_combo.append("2d", "2D Floor Plan")
    source_combo.append("3d", "3D Viewport Snapshot")
    source_combo.set_active_id("3d" if initial_source == "3d" else "2d")
    _add_row(0, "Export Source:", source_combo)

    # 2. Level selector (2D only)
    level_combo = Gtk.ComboBoxText()
    levels = list(getattr(canvas, "levels", []) or [])
    for lv in levels:
        lid = str(getattr(lv, "id", ""))
        lname = str(getattr(lv, "name", "Level"))
        if lid:
            level_combo.append(lid, lname)
    active_lid = str(getattr(canvas, "active_level_id", "") or "")
    if not level_combo.set_active_id(active_lid) and levels:
        first_lid = str(getattr(levels[0], "id", ""))
        if first_lid:
            level_combo.set_active_id(first_lid)
    level_lbl = _add_row(1, "Floor Plan Level:", level_combo)

    # 3. Image format (PNG / JPG)
    fmt_combo = Gtk.ComboBoxText()
    fmt_combo.append("png", "PNG (.png)")
    fmt_combo.append("jpg", "JPEG (.jpg)")
    fmt_combo.set_active_id("png")
    _add_row(2, "Image Format:", fmt_combo)

    # 4. Resolution preset
    preset_combo = Gtk.ComboBoxText()
    preset_combo.append("hd", "HD (1920 × 1080 px)")
    preset_combo.append("print_2k", "2K Print (2400 × 1600 px)")
    preset_combo.append("uhd_4k", "4K Ultra (3840 × 2160 px)")
    preset_combo.append("custom", "Custom")
    preset_combo.set_active_id("print_2k" if initial_source != "3d" else "hd")
    _add_row(3, "Resolution Preset:", preset_combo)

    # 5. Width / Height spin buttons
    width_spin = Gtk.SpinButton.new_with_range(320, 8192, 10)
    width_spin.set_digits(0)
    width_spin.set_value(2400 if initial_source != "3d" else 1920)
    _add_row(4, "Width (px):", width_spin)

    height_spin = Gtk.SpinButton.new_with_range(240, 8192, 10)
    height_spin.set_digits(0)
    height_spin.set_value(1600 if initial_source != "3d" else 1080)
    _add_row(5, "Height (px):", height_spin)

    # 6. Format & 2D options
    transparent_switch = Gtk.Switch()
    transparent_switch.set_active(False)
    transparent_switch.set_halign(Gtk.Align.END)
    transparent_lbl = _add_row(6, "Transparent background (PNG):", transparent_switch)

    compass_switch = Gtk.Switch()
    compass_switch.set_active(True)
    compass_switch.set_halign(Gtk.Align.END)
    compass_lbl = _add_row(7, "Include North compass (2D):", compass_switch)

    quality_spin = Gtk.SpinButton.new_with_range(60, 100, 1)
    quality_spin.set_digits(0)
    quality_spin.set_value(92)
    quality_lbl = _add_row(8, "JPEG Quality:", quality_spin)

    block_preset = False

    def _on_preset_changed(_c: Gtk.ComboBoxText) -> None:
        nonlocal block_preset
        if block_preset:
            return
        pid = preset_combo.get_active_id()
        for key, pw, ph in _PRESETS:
            if key == pid and pw > 0 and ph > 0:
                block_preset = True
                try:
                    width_spin.set_value(pw)
                    height_spin.set_value(ph)
                finally:
                    block_preset = False
                break

    def _on_dim_changed(_s: Gtk.SpinButton) -> None:
        nonlocal block_preset
        if block_preset:
            return
        cur_w = int(width_spin.get_value())
        cur_h = int(height_spin.get_value())
        matched = "custom"
        for key, pw, ph in _PRESETS:
            if pw == cur_w and ph == cur_h:
                matched = key
                break
        block_preset = True
        try:
            preset_combo.set_active_id(matched)
        finally:
            block_preset = False

    def _sync_sensitivity() -> None:
        is_2d = (source_combo.get_active_id() or "2d") == "2d"
        is_png = (fmt_combo.get_active_id() or "png") == "png"
        level_combo.set_sensitive(is_2d and len(levels) > 0)
        level_lbl.set_sensitive(is_2d and len(levels) > 0)
        compass_switch.set_sensitive(is_2d)
        compass_lbl.set_sensitive(is_2d)
        transparent_switch.set_sensitive(is_2d and is_png)
        transparent_lbl.set_sensitive(is_2d and is_png)
        quality_spin.set_sensitive(not is_png)
        quality_lbl.set_sensitive(not is_png)

    preset_combo.connect("changed", _on_preset_changed)
    width_spin.connect("value-changed", _on_dim_changed)
    height_spin.connect("value-changed", _on_dim_changed)
    source_combo.connect("changed", lambda _c: _sync_sensitivity())
    fmt_combo.connect("changed", lambda _c: _sync_sensitivity())
    _sync_sensitivity()

    def _show_error(title: str, msg: str) -> None:
        err = Gtk.MessageDialog(
            transient_for=parent,
            modal=True,
            message_type=Gtk.MessageType.ERROR,
            buttons=Gtk.ButtonsType.OK,
            text=title,
            secondary_text=msg,
        )
        err.connect("response", lambda d, _r: d.destroy())
        err.present()

    def _launch_file_save() -> None:
        src_mode = source_combo.get_active_id() or "2d"
        fmt = fmt_combo.get_active_id() or "png"
        ext = ".jpg" if fmt == "jpg" else ".png"
        width = int(width_spin.get_value())
        height = int(height_spin.get_value())
        selected_level = level_combo.get_active_id()
        transparent = bool(transparent_switch.get_active())
        include_compass = bool(compass_switch.get_active())
        jpeg_quality = int(quality_spin.get_value())

        dlg = Gtk.FileDialog.new()
        dlg.set_title("Save Exported Image")
        dlg.set_modal(True)
        suffix = "_3d" if src_mode == "3d" else "_2d"
        stem = Path(default_stem or "project").stem or "project"
        dlg.set_initial_name(f"{stem}{suffix}{ext}")

        filt = Gtk.FileFilter()
        if fmt == "jpg":
            filt.set_name("JPEG Image (*.jpg, *.jpeg)")
            filt.add_pattern("*.jpg")
            filt.add_pattern("*.jpeg")
        else:
            filt.set_name("PNG Image (*.png)")
            filt.add_pattern("*.png")
        store = Gio.ListStore.new(Gtk.FileFilter)
        store.append(filt)
        dlg.set_filters(store)
        dlg.set_default_filter(filt)

        def _on_save_done(
            file_dlg: Gtk.FileDialog,
            result: Gio.AsyncResult,
            _user_data: object,
        ) -> None:
            try:
                picked = file_dlg.save_finish(result)
            except Exception:
                return
            finally:
                release_file_dialog(file_dlg)
            if picked is None:
                return
            out_path = picked.get_path()
            if not out_path:
                return
            lower = out_path.lower()
            if fmt == "jpg" and not lower.endswith((".jpg", ".jpeg")):
                out_path += ".jpg"
            elif fmt == "png" and not lower.endswith(".png"):
                out_path += ".png"

            try:
                if src_mode == "3d":
                    nbytes = export_3d_viewport_image(
                        viewport_3d,
                        out_path,
                        width=width,
                        height=height,
                        jpeg_quality=jpeg_quality,
                    )
                else:
                    nbytes = export_2d_plan_image(
                        canvas,
                        out_path,
                        width=width,
                        height=height,
                        level_id=selected_level,
                        transparent_background=transparent,
                        include_compass=include_compass,
                        jpeg_quality=jpeg_quality,
                    )
                if on_exported is not None:
                    on_exported(out_path, nbytes)
            except (OSError, RuntimeError, ValueError) as exc:
                _show_error("Unable to Export Image", str(exc))

        retain_file_dialog(dlg)
        dlg.save(parent, None, _on_save_done, None)

    def _on_response(dlg: Gtk.Dialog, response: Gtk.ResponseType) -> None:
        dlg.destroy()
        if response == Gtk.ResponseType.OK:
            _launch_file_save()

    dialog.connect("response", _on_response)
    dialog.present()
    return dialog
