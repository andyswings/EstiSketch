"""Modal GTK 4 preview ray-trace dialog driven by ``estisketch_3d_rt``."""

from __future__ import annotations

from pathlib import Path
from typing import Protocol

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
from gi.repository import Gdk, Gio, GLib, Gtk  # noqa: E402

from .. import image_export, native_3d  # noqa: E402

MAX_PREVIEW_WIDTH: int = 1280
MAX_PREVIEW_HEIGHT: int = 720
MIN_PREVIEW_DIM: int = 64
POLL_INTERVAL_MS: int = 150

RESOLUTION_PRESETS: tuple[tuple[str, int, int], ...] = (
    ("854 × 480 (SD)", 854, 480),
    ("1024 × 576 (576p)", 1024, 576),
    ("1280 × 720 (720p HD)", 1280, 720),
)

SAMPLE_PRESETS: tuple[tuple[str, int], ...] = (
    ("Draft (32 spp)", 32),
    ("Standard (128 spp)", 128),
)

TONE_MAPPER_PRESETS: tuple[tuple[str, str], ...] = (
    ("ACES Filmic", "aces"),
    ("AgX", "agx"),
    ("Reinhard", "reinhard"),
)


class _SessionSource(Protocol):
    """Source providing a synchronized :class:`native_3d.NativeSceneSessionProtocol`."""

    def prepare_native_session(self) -> native_3d.NativeSceneSessionProtocol:
        """Compile/sync current scene and textures and return the native session."""
        ...


def clamp_preview_resolution(width: int, height: int) -> tuple[int, int]:
    """Clamp requested render dimensions to Free-tier preview bounds (`64..1280` × `64..720`)."""
    w = max(MIN_PREVIEW_DIM, min(MAX_PREVIEW_WIDTH, int(width)))
    h = max(MIN_PREVIEW_DIM, min(MAX_PREVIEW_HEIGHT, int(height)))
    return w, h


def format_render_status(progress: native_3d.RenderProgress) -> str:
    """Format a concise one-line status string from a :class:`native_3d.RenderProgress`."""
    elapsed_s = max(0.0, progress.elapsed_ms / 1000.0)
    if progress.error:
        return f"Error: {progress.error}"
    if progress.cancelled:
        return (
            f"Cancelled — {progress.completed_samples}/{progress.target_samples} spp "
            f"({elapsed_s:.1f}s)"
        )
    if progress.is_done:
        return (
            f"Completed — {progress.completed_samples}/{progress.target_samples} spp "
            f"in {elapsed_s:.1f}s"
        )
    total_tiles = max(1, progress.total_tiles)
    pct = min(99, int(round((progress.completed_tiles / total_tiles) * 100.0)))
    return (
        f"Rendering — {progress.completed_samples}/{progress.target_samples} spp "
        f"({pct}%) • {elapsed_s:.1f}s"
    )


class PhotoRenderDialog(Gtk.Window):
    """Modal foreground dialog displaying progressive CPU ray-traced preview renders."""

    def __init__(
        self,
        parent: Gtk.Window | None,
        session_source: _SessionSource,
        *,
        default_stem: str = "estisketch_render",
    ) -> None:
        """Initialize the modal Photo Render window bound to ``session_source``."""
        super().__init__(title="Render Image (Preview)")
        self._session_source = session_source
        self._default_stem = default_stem or "estisketch_render"
        self._job: native_3d.PyRenderJobProtocol | None = None
        self._poll_source_id: int | None = None
        self._tonemap_dirty: bool = False
        self._latest_rgba: bytes = b""
        self._latest_size: tuple[int, int] = (0, 0)

        self.set_modal(True)
        self.set_default_size(980, 680)
        if parent is not None:
            self.set_transient_for(parent)
            self.set_destroy_with_parent(True)

        self.connect("close-request", self._on_close_request)
        self._build_ui()

    def _build_ui(self) -> None:
        header = Gtk.HeaderBar()
        self._render_btn = Gtk.Button(label="Render")
        self._render_btn.add_css_class("suggested-action")
        self._render_btn.set_tooltip_text("Path-trace the active 3D view")
        self._render_btn.connect("clicked", self._on_render_clicked)
        header.pack_start(self._render_btn)

        self._cancel_btn = Gtk.Button(label="Cancel")
        self._cancel_btn.add_css_class("destructive-action")
        self._cancel_btn.set_sensitive(False)
        self._cancel_btn.connect("clicked", self._on_cancel_clicked)
        header.pack_start(self._cancel_btn)

        self._save_btn = Gtk.Button(label="Save Image...")
        self._save_btn.set_sensitive(False)
        self._save_btn.connect("clicked", self._on_save_clicked)
        header.pack_end(self._save_btn)
        self.set_titlebar(header)

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        root.set_margin_top(12)
        root.set_margin_bottom(12)
        root.set_margin_start(12)
        root.set_margin_end(12)

        controls = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        controls.set_halign(Gtk.Align.FILL)

        res_labels = [row[0] for row in RESOLUTION_PRESETS]
        self._res_combo = Gtk.DropDown(model=Gtk.StringList.new(res_labels))
        self._res_combo.set_selected(2)
        controls.append(self._labeled_control("Resolution:", self._res_combo))

        sample_labels = [row[0] for row in SAMPLE_PRESETS]
        self._samples_combo = Gtk.DropDown(model=Gtk.StringList.new(sample_labels))
        self._samples_combo.set_selected(0)
        controls.append(self._labeled_control("Quality:", self._samples_combo))

        mapper_labels = [row[0] for row in TONE_MAPPER_PRESETS]
        self._mapper_combo = Gtk.DropDown(model=Gtk.StringList.new(mapper_labels))
        self._mapper_combo.set_selected(0)
        self._mapper_combo.connect("notify::selected", self._on_tonemap_changed)
        controls.append(self._labeled_control("Tone Map:", self._mapper_combo))

        ev_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        ev_box.set_hexpand(True)
        ev_lbl = Gtk.Label(label="Exposure:")
        ev_lbl.set_xalign(0.0)
        ev_box.append(ev_lbl)

        self._ev_scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, -3.0, 3.0, 0.1)
        self._ev_scale.set_value(0.0)
        self._ev_scale.set_hexpand(True)
        self._ev_scale.set_size_request(140, -1)
        self._ev_scale.set_draw_value(False)
        self._ev_scale.set_tooltip_text("Adjust photographic exposure (EV) without re-rendering")
        self._ev_scale.connect("value-changed", self._on_exposure_changed)
        ev_box.append(self._ev_scale)

        self._ev_value_label = Gtk.Label(label="+0.0 EV")
        self._ev_value_label.add_css_class("monospace")
        self._ev_value_label.set_width_chars(7)
        ev_box.append(self._ev_value_label)
        controls.append(ev_box)
        root.append(controls)

        preview_frame = Gtk.Frame()
        preview_frame.set_hexpand(True)
        preview_frame.set_vexpand(True)

        self._preview_stack = Gtk.Stack()
        self._preview_stack.set_hexpand(True)
        self._preview_stack.set_vexpand(True)

        placeholder = Gtk.Label(
            label="Click Render to path-trace a preview image of the active 3D view."
        )
        placeholder.add_css_class("dim-label")
        placeholder.set_margin_top(24)
        placeholder.set_margin_bottom(24)
        self._preview_stack.add_named(placeholder, "empty")

        self._picture = Gtk.Picture()
        self._picture.set_content_fit(Gtk.ContentFit.CONTAIN)
        self._picture.set_can_shrink(True)
        self._picture.set_hexpand(True)
        self._picture.set_vexpand(True)
        self._preview_stack.add_named(self._picture, "image")
        self._preview_stack.set_visible_child_name("empty")

        preview_frame.set_child(self._preview_stack)
        root.append(preview_frame)

        status_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        self._progress_bar = Gtk.ProgressBar()
        self._progress_bar.set_hexpand(True)
        self._progress_bar.set_valign(Gtk.Align.CENTER)
        status_row.append(self._progress_bar)

        self._status_label = Gtk.Label(label="Ready")
        self._status_label.add_css_class("monospace")
        self._status_label.set_xalign(1.0)
        self._status_label.set_width_chars(38)
        status_row.append(self._status_label)
        root.append(status_row)

        self.set_child(root)

    @staticmethod
    def _labeled_control(text: str, widget: Gtk.Widget) -> Gtk.Box:
        box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        lbl = Gtk.Label(label=text)
        lbl.set_xalign(0.0)
        box.append(lbl)
        box.append(widget)
        return box

    def _selected_resolution(self) -> tuple[int, int]:
        idx = int(self._res_combo.get_selected())
        if 0 <= idx < len(RESOLUTION_PRESETS):
            _, w, h = RESOLUTION_PRESETS[idx]
            return clamp_preview_resolution(w, h)
        return MAX_PREVIEW_WIDTH, MAX_PREVIEW_HEIGHT

    def _selected_samples(self) -> int:
        idx = int(self._samples_combo.get_selected())
        if 0 <= idx < len(SAMPLE_PRESETS):
            return int(SAMPLE_PRESETS[idx][1])
        return 32

    def _selected_tone_mapper(self) -> str:
        idx = int(self._mapper_combo.get_selected())
        if 0 <= idx < len(TONE_MAPPER_PRESETS):
            return TONE_MAPPER_PRESETS[idx][1]
        return "aces"

    def _selected_exposure_ev(self) -> float:
        return float(self._ev_scale.get_value())

    def _set_running_ui(self, running: bool) -> None:
        self._render_btn.set_sensitive(not running)
        self._res_combo.set_sensitive(not running)
        self._samples_combo.set_sensitive(not running)
        self._cancel_btn.set_sensitive(running)

    def _stop_polling(self) -> None:
        if self._poll_source_id is not None:
            GLib.source_remove(self._poll_source_id)
            self._poll_source_id = None

    def _refresh_preview_texture(self) -> None:
        if self._job is None:
            return
        w = self._job.width()
        h = self._job.height()
        rgba = self._job.copy_tonemapped_rgba(
            exposure_ev=self._selected_exposure_ev(),
            tone_mapper=self._selected_tone_mapper(),
        )
        if len(rgba) != w * h * 4:
            return
        self._latest_rgba = rgba
        self._latest_size = (w, h)
        texture = Gdk.MemoryTexture.new(
            w,
            h,
            Gdk.MemoryFormat.R8G8B8A8,
            GLib.Bytes.new(rgba),
            w * 4,
        )
        self._picture.set_paintable(texture)
        self._preview_stack.set_visible_child_name("image")
        self._save_btn.set_sensitive(True)
        self._tonemap_dirty = False

    def _on_render_clicked(self, _btn: Gtk.Button) -> None:
        self._stop_polling()
        if self._job is not None:
            self._job.cancel()
            self._job.wait_json()
            self._job = None

        try:
            session = self._session_source.prepare_native_session()
            width, height = self._selected_resolution()
            samples = self._selected_samples()
            canvas_obj = getattr(self._session_source, "canvas", None)
            cfg_obj = getattr(canvas_obj, "config", None) if canvas_obj is not None else None
            raw_threads = (
                cfg_obj.get("RT_MAX_THREADS")
                if isinstance(cfg_obj, dict)
                else getattr(cfg_obj, "RT_MAX_THREADS", None)
            )
            max_threads: int | None = None
            if isinstance(raw_threads, (int, float)) and not isinstance(raw_threads, bool):
                parsed_threads = int(raw_threads)
                if parsed_threads > 0:
                    max_threads = parsed_threads
            job = session.start_photo_render(
                width,
                height,
                samples=samples,
                max_bounces=4,
                tile_size=32,
                exposure_ev=self._selected_exposure_ev(),
                tone_mapper=self._selected_tone_mapper(),
                seed=0,
                max_threads=max_threads,
            )
        except (RuntimeError, ValueError) as exc:
            self._show_error("Render Failed", str(exc))
            return

        self._job = job
        self._tonemap_dirty = False
        self._progress_bar.set_fraction(0.0)
        self._status_label.set_text(f"Rendering — 0/{samples} spp (0%) • 0.0s")
        self._set_running_ui(True)
        self._poll_source_id = GLib.timeout_add(POLL_INTERVAL_MS, self._on_poll_tick)

    def _on_cancel_clicked(self, _btn: Gtk.Button) -> None:
        if self._job is not None:
            self._job.cancel()
            self._cancel_btn.set_sensitive(False)
            self._status_label.set_text("Cancelling render...")

    def _on_exposure_changed(self, _scale: Gtk.Scale) -> None:
        ev = self._selected_exposure_ev()
        self._ev_value_label.set_text(f"{ev:+.1f} EV")
        if self._job is not None:
            self._tonemap_dirty = True
            if not self._cancel_btn.get_sensitive():
                self._refresh_preview_texture()

    def _on_tonemap_changed(self, _dropdown: Gtk.DropDown, _pspec: object) -> None:
        if self._job is not None:
            self._tonemap_dirty = True
            if not self._cancel_btn.get_sensitive():
                self._refresh_preview_texture()

    def _on_poll_tick(self) -> bool:
        if self._job is None:
            self._poll_source_id = None
            return False

        progress = native_3d.parse_render_progress(self._job.poll_json())
        if progress.dirty or self._tonemap_dirty:
            self._refresh_preview_texture()

        total_tiles = max(1, progress.total_tiles)
        frac = 1.0 if progress.is_done else min(1.0, progress.completed_tiles / total_tiles)
        self._progress_bar.set_fraction(frac)
        self._status_label.set_text(format_render_status(progress))

        if progress.is_done:
            self._job.wait_json()
            self._refresh_preview_texture()
            self._set_running_ui(False)
            self._poll_source_id = None
            return False
        return True

    def _on_save_clicked(self, _btn: Gtk.Button) -> None:
        if not self._latest_rgba or self._latest_size[0] <= 0:
            return
        dlg = Gtk.FileDialog.new()
        dlg.set_title("Save Rendered Image")
        dlg.set_modal(True)
        dlg.set_initial_name(f"{self._default_stem}.png")

        png_filter = Gtk.FileFilter()
        png_filter.set_name("PNG Image (*.png)")
        png_filter.add_pattern("*.png")

        jpg_filter = Gtk.FileFilter()
        jpg_filter.set_name("JPEG Image (*.jpg, *.jpeg)")
        jpg_filter.add_pattern("*.jpg")
        jpg_filter.add_pattern("*.jpeg")

        filters = Gio.ListStore.new(Gtk.FileFilter)
        filters.append(png_filter)
        filters.append(jpg_filter)
        dlg.set_filters(filters)
        dlg.set_default_filter(png_filter)
        dlg.save(self, None, self._on_save_file_chosen, None)

    def _on_save_file_chosen(
        self,
        dlg: Gtk.FileDialog,
        result: Gio.AsyncResult,
        _user_data: object,
    ) -> None:
        try:
            gfile = dlg.save_finish(result)
        except GLib.Error:
            return
        if gfile is None:
            return
        raw_path = gfile.get_path()
        if not raw_path:
            return
        path = Path(raw_path)
        if not path.suffix:
            path = path.with_suffix(".png")
        w, h = self._latest_size
        try:
            written = image_export.write_image_from_rgba(path, w, h, self._latest_rgba)
        except (OSError, ValueError, RuntimeError) as exc:
            self._show_error("Save Image Failed", str(exc))
            return
        self._status_label.set_text(f"Saved {path.name} ({written // 1024} KB)")

    def _show_error(self, heading: str, message: str) -> None:
        alert = Gtk.AlertDialog.new(heading)
        alert.set_detail(message)
        alert.set_buttons(["OK"])
        alert.show(self)

    def _on_close_request(self, _win: Gtk.Window) -> bool:
        self._stop_polling()
        if self._job is not None:
            self._job.cancel()
            self._job.wait_json()
            self._job = None
        return False
