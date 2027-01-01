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

SUN_TIME_MIN_HOUR: float = 5.0
SUN_TIME_MAX_HOUR: float = 22.0


def _format_sun_time(hour: float) -> str:
    """Format a decimal solar hour (`5.0..22.0`) as ``HH:MM``."""
    clamped = max(SUN_TIME_MIN_HOUR, min(SUN_TIME_MAX_HOUR, float(hour)))
    total_mins = int(round(clamped * 60.0))
    hh = (total_mins // 60) % 24
    mm = total_mins % 60
    return f"{hh:02d}:{mm:02d}"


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
        self._init_sun_time: float = self._read_source_float(
            "get_sun_time_hour", 13.5, SUN_TIME_MIN_HOUR, SUN_TIME_MAX_HOUR
        )
        self._init_exposure_ev: float = self._read_source_float(
            "get_exposure_ev", 0.0, -3.0, 3.0
        )
        self._init_tone_mapper: str = self._read_source_tone_mapper()
        self._init_two_point: bool = self._read_source_bool(
            "get_two_point_perspective", False
        )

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

        setup_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        setup_row.set_halign(Gtk.Align.FILL)

        res_labels = [row[0] for row in RESOLUTION_PRESETS]
        self._res_combo = Gtk.DropDown(model=Gtk.StringList.new(res_labels))
        self._res_combo.set_selected(2)
        setup_row.append(self._labeled_control("Resolution:", self._res_combo))

        sample_labels = [row[0] for row in SAMPLE_PRESETS]
        self._samples_combo = Gtk.DropDown(model=Gtk.StringList.new(sample_labels))
        self._samples_combo.set_selected(0)
        setup_row.append(self._labeled_control("Quality:", self._samples_combo))

        sun_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        sun_lbl = Gtk.Label(label="Sun Time:")
        sun_lbl.set_xalign(0.0)
        sun_box.append(sun_lbl)
        self._sun_scale = Gtk.Scale.new_with_range(
            Gtk.Orientation.HORIZONTAL, SUN_TIME_MIN_HOUR, SUN_TIME_MAX_HOUR, 0.25
        )
        self._sun_scale.set_value(self._init_sun_time)
        self._sun_scale.set_size_request(110, -1)
        self._sun_scale.set_draw_value(False)
        self._sun_scale.set_tooltip_text(
            "Solar time for this render (05:00 - 22:00; non-destructive until Apply)"
        )
        self._sun_scale.connect("value-changed", self._on_sun_time_changed)
        sun_box.append(self._sun_scale)
        self._sun_time_label = Gtk.Label(label=_format_sun_time(self._init_sun_time))
        self._sun_time_label.add_css_class("monospace")
        self._sun_time_label.set_width_chars(5)
        sun_box.append(self._sun_time_label)
        setup_row.append(sun_box)

        lights_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        lights_lbl = Gtk.Label(label="Interior Lights:")
        lights_lbl.set_xalign(0.0)
        lights_box.append(lights_lbl)
        self._lights_scale = Gtk.Scale.new_with_range(
            Gtk.Orientation.HORIZONTAL, 0.0, 300.0, 10.0
        )
        self._lights_scale.set_value(100.0)
        self._lights_scale.set_size_request(95, -1)
        self._lights_scale.set_draw_value(False)
        self._lights_scale.set_tooltip_text(
            "Boost or dim interior emissive light fixtures (0% - 300%)"
        )
        self._lights_scale.connect("value-changed", self._on_lights_changed)
        lights_box.append(self._lights_scale)
        self._lights_value_label = Gtk.Label(label="100%")
        self._lights_value_label.add_css_class("monospace")
        self._lights_value_label.set_width_chars(4)
        lights_box.append(self._lights_value_label)
        setup_row.append(lights_box)

        self._two_point_btn = Gtk.CheckButton(label="2-Point")
        self._two_point_btn.set_active(self._init_two_point)
        self._two_point_btn.set_tooltip_text(
            "2-Point architectural perspective (keep vertical edges parallel)"
        )
        setup_row.append(self._two_point_btn)

        self._apply_viewport_btn = Gtk.Button(label="Apply to Viewport")
        self._apply_viewport_btn.set_halign(Gtk.Align.END)
        self._apply_viewport_btn.set_hexpand(True)
        self._apply_viewport_btn.set_tooltip_text(
            "Push Sun Time, Exposure, Tone Map, and 2-Point Perspective back to the live 3D view"
        )
        self._apply_viewport_btn.connect("clicked", self._on_apply_to_viewport_clicked)
        setup_row.append(self._apply_viewport_btn)
        root.append(setup_row)

        post_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        post_row.set_halign(Gtk.Align.FILL)

        mapper_labels = [row[0] for row in TONE_MAPPER_PRESETS]
        self._mapper_combo = Gtk.DropDown(model=Gtk.StringList.new(mapper_labels))
        mapper_ids = [row[1] for row in TONE_MAPPER_PRESETS]
        self._mapper_combo.set_selected(
            mapper_ids.index(self._init_tone_mapper)
            if self._init_tone_mapper in mapper_ids
            else 0
        )
        self._mapper_combo.connect("notify::selected", self._on_tonemap_changed)
        post_row.append(self._labeled_control("Tone Map:", self._mapper_combo))

        ev_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        ev_box.set_hexpand(True)
        ev_lbl = Gtk.Label(label="Exposure:")
        ev_lbl.set_xalign(0.0)
        ev_box.append(ev_lbl)

        self._ev_scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, -3.0, 3.0, 0.1)
        self._ev_scale.set_value(self._init_exposure_ev)
        self._ev_scale.set_hexpand(True)
        self._ev_scale.set_size_request(110, -1)
        self._ev_scale.set_draw_value(False)
        self._ev_scale.set_tooltip_text("Adjust photographic exposure (EV) without re-rendering")
        self._ev_scale.connect("value-changed", self._on_exposure_changed)
        ev_box.append(self._ev_scale)

        self._ev_value_label = Gtk.Label(label=f"{self._init_exposure_ev:+.1f} EV")
        self._ev_value_label.add_css_class("monospace")
        self._ev_value_label.set_width_chars(7)
        ev_box.append(self._ev_value_label)
        post_row.append(ev_box)

        bloom_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        bloom_lbl = Gtk.Label(label="Bloom:")
        bloom_lbl.set_xalign(0.0)
        bloom_box.append(bloom_lbl)
        self._bloom_scale = Gtk.Scale.new_with_range(
            Gtk.Orientation.HORIZONTAL, 0.0, 100.0, 5.0
        )
        self._bloom_scale.set_value(20.0)
        self._bloom_scale.set_size_request(95, -1)
        self._bloom_scale.set_draw_value(False)
        self._bloom_scale.set_tooltip_text("Soft HDR glow around bright fixtures without re-rendering")
        self._bloom_scale.connect("value-changed", self._on_post_grade_changed)
        bloom_box.append(self._bloom_scale)
        self._bloom_value_label = Gtk.Label(label="20%")
        self._bloom_value_label.add_css_class("monospace")
        self._bloom_value_label.set_width_chars(4)
        bloom_box.append(self._bloom_value_label)
        post_row.append(bloom_box)

        warmth_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        warmth_lbl = Gtk.Label(label="Warmth:")
        warmth_lbl.set_xalign(0.0)
        warmth_box.append(warmth_lbl)
        self._warmth_scale = Gtk.Scale.new_with_range(
            Gtk.Orientation.HORIZONTAL, -50.0, 50.0, 2.0
        )
        self._warmth_scale.set_value(0.0)
        self._warmth_scale.set_size_request(95, -1)
        self._warmth_scale.set_draw_value(False)
        self._warmth_scale.set_tooltip_text("Shift color balance cooler (-) or warmer (+) live")
        self._warmth_scale.connect("value-changed", self._on_post_grade_changed)
        warmth_box.append(self._warmth_scale)
        self._warmth_value_label = Gtk.Label(label="0")
        self._warmth_value_label.add_css_class("monospace")
        self._warmth_value_label.set_width_chars(4)
        warmth_box.append(self._warmth_value_label)
        post_row.append(warmth_box)

        contrast_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        contrast_lbl = Gtk.Label(label="Contrast:")
        contrast_lbl.set_xalign(0.0)
        contrast_box.append(contrast_lbl)
        self._contrast_scale = Gtk.Scale.new_with_range(
            Gtk.Orientation.HORIZONTAL, 75.0, 135.0, 5.0
        )
        self._contrast_scale.set_value(100.0)
        self._contrast_scale.set_size_request(95, -1)
        self._contrast_scale.set_draw_value(False)
        self._contrast_scale.set_tooltip_text("Adjust final contrast (75% - 135%) without re-rendering")
        self._contrast_scale.connect("value-changed", self._on_post_grade_changed)
        contrast_box.append(self._contrast_scale)
        self._contrast_value_label = Gtk.Label(label="100%")
        self._contrast_value_label.add_css_class("monospace")
        self._contrast_value_label.set_width_chars(4)
        contrast_box.append(self._contrast_value_label)
        post_row.append(contrast_box)

        root.append(post_row)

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

    def _read_source_float(
        self,
        method_name: str,
        default: float,
        lo: float,
        hi: float,
    ) -> float:
        getter = getattr(self._session_source, method_name, None)
        if callable(getter):
            try:
                return max(lo, min(hi, float(getter())))
            except (TypeError, ValueError):
                return default
        return default

    def _read_source_bool(self, method_name: str, default: bool) -> bool:
        getter = getattr(self._session_source, method_name, None)
        if callable(getter):
            return bool(getter())
        return default

    def _read_source_tone_mapper(self) -> str:
        getter = getattr(self._session_source, "get_tone_mapper", None)
        if callable(getter):
            val = str(getter() or "aces").strip().lower()
            if val in ("aces", "agx", "reinhard"):
                return val
        return "aces"

    def _selected_exposure_ev(self) -> float:
        return float(self._ev_scale.get_value())

    def _selected_sun_time(self) -> float:
        return float(self._sun_scale.get_value())

    def _selected_interior_light_boost(self) -> float:
        return max(0.0, min(3.0, float(self._lights_scale.get_value()) / 100.0))

    def _selected_two_point_perspective(self) -> bool:
        return bool(self._two_point_btn.get_active())

    def _selected_bloom_strength(self) -> float:
        return max(0.0, min(1.0, float(self._bloom_scale.get_value()) / 100.0))

    def _selected_warmth(self) -> float:
        return max(-0.5, min(0.5, float(self._warmth_scale.get_value()) / 100.0))

    def _selected_contrast(self) -> float:
        return max(0.75, min(1.35, float(self._contrast_scale.get_value()) / 100.0))

    def _set_running_ui(self, running: bool) -> None:
        self._render_btn.set_sensitive(not running)
        self._res_combo.set_sensitive(not running)
        self._samples_combo.set_sensitive(not running)
        self._sun_scale.set_sensitive(not running)
        self._lights_scale.set_sensitive(not running)
        self._two_point_btn.set_sensitive(not running)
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
            bloom_strength=self._selected_bloom_strength(),
            warmth=self._selected_warmth(),
            contrast=self._selected_contrast(),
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
                sun_time_of_day=self._selected_sun_time(),
                seed=0,
                max_threads=max_threads,
                interior_light_boost=self._selected_interior_light_boost(),
                two_point_perspective=self._selected_two_point_perspective(),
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

    def _on_sun_time_changed(self, _scale: Gtk.Scale) -> None:
        self._sun_time_label.set_text(_format_sun_time(self._selected_sun_time()))

    def _on_lights_changed(self, _scale: Gtk.Scale) -> None:
        pct = int(round(float(self._lights_scale.get_value())))
        self._lights_value_label.set_text(f"{pct}%")

    def _on_post_grade_changed(self, _scale: Gtk.Scale) -> None:
        bloom_pct = int(round(float(self._bloom_scale.get_value())))
        warmth_val = int(round(float(self._warmth_scale.get_value())))
        contrast_pct = int(round(float(self._contrast_scale.get_value())))
        self._bloom_value_label.set_text(f"{bloom_pct}%")
        self._warmth_value_label.set_text(f"{warmth_val:+d}" if warmth_val else "0")
        self._contrast_value_label.set_text(f"{contrast_pct}%")
        if self._job is not None:
            self._tonemap_dirty = True
            if not self._cancel_btn.get_sensitive():
                self._refresh_preview_texture()

    def _on_apply_to_viewport_clicked(self, _btn: Gtk.Button) -> None:
        src = self._session_source
        set_sun = getattr(src, "set_sun_time_hour", None)
        if callable(set_sun):
            set_sun(self._selected_sun_time())
        set_ev = getattr(src, "set_exposure_ev", None)
        if callable(set_ev):
            set_ev(self._selected_exposure_ev())
        set_mapper = getattr(src, "set_tone_mapper", None)
        if callable(set_mapper):
            set_mapper(self._selected_tone_mapper())
        set_two_point = getattr(src, "set_two_point_perspective", None)
        if callable(set_two_point):
            set_two_point(self._selected_two_point_perspective())
        self._status_label.set_text("Applied camera & lighting to 3D viewport")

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
