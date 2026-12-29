"""GTK4 ``Gtk.GLArea`` 3D viewport backed by the Rust ``EstiSketch._native_3d`` engine."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
import math
import os
from pathlib import Path
import sys

import cairo
import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
from gi.repository import Gdk, GLib, Gtk  # noqa: E402
import numpy as np  # noqa: E402

from .. import native_3d  # noqa: E402
from ..Canvas.canvas_events import is_surface_scroll_unit  # noqa: E402
from ..Canvas.floor_patterns import FLOOR_PATTERNS  # noqa: E402
from ..Canvas.utils import (  # noqa: E402
    normalize_scroll_delta,
    pinch_scale_to_3d_delta,
)
from ..components import WALL_FINISH_OPTIONS  # noqa: E402
from ..config import get_config_dir, load_config, save_config  # noqa: E402
from ..geometry.ceilings import CEILING_PATTERNS  # noqa: E402
from ..geometry.moldings import (  # noqa: E402
    BASEBOARD_PROFILES,
    CASING_PROFILES,
    CHAIR_RAIL_PROFILES,
    CROWN_PROFILES,
    WALL_TILE_PATTERNS,
    WALL_TILE_ZONES,
)
from ..material_library import get_all_materials  # noqa: E402
from ..measurement_utils import format_length_compact  # noqa: E402
from ..scene_ir import (  # noqa: E402
    FramingMemberIR,
    SceneIR,
    build_scene_ir_from_canvas,
    diff_scene_ir,
)
from .camera_bookmarks import (  # noqa: E402
    delete_builtin_camera_bookmark,
    list_builtin_camera_bookmarks,
    normalize_saved_views,
    save_builtin_camera_bookmark,
)
from .editor import (  # noqa: E402
    ROOF_MATERIAL_OPTIONS,
    EditActionResult,
    Editor3DController,
    ndc_from_widget_xy,
    select_from_hit,
    selected_entity_ids_from_canvas,
)
from .section_cut import (  # noqa: E402
    SectionCutState,
    bounds_offset_range,
    ray_drag_offset_m,
    section_plane_quad_and_handle,
)

_SWATCH_PALETTE: tuple[str, ...] = (
    "#FFFFFF",
    "#EAE6DF",
    "#D7CEC2",
    "#B8C4CC",
    "#A8B5A2",
    "#C87D55",
    "#7D848B",
    "#3A424D",
)
_FLOOR_PATTERN_IDS: tuple[str, ...] = tuple(pid for pid, _label in FLOOR_PATTERNS)
_FLOOR_PATTERN_LABELS: list[str] = [label for _pid, label in FLOOR_PATTERNS]
_CEILING_PATTERN_IDS: tuple[str, ...] = tuple(pid for pid, _label in CEILING_PATTERNS)
_CEILING_PATTERN_LABELS: list[str] = [label for _pid, label in CEILING_PATTERNS]
_RENDER_QUALITY_PRESETS: tuple[tuple[str, str], ...] = (
    ("performance", "Performance"),
    ("standard", "Standard"),
    ("studio", "Studio"),
)
_RENDER_QUALITY_IDS: tuple[str, ...] = tuple(qid for qid, _label in _RENDER_QUALITY_PRESETS)
_RENDER_QUALITY_LABELS: list[str] = [label for _qid, label in _RENDER_QUALITY_PRESETS]
_SUN_TIME_MIN_HOUR: float = 5.0
_SUN_TIME_MAX_HOUR: float = 22.0


def _normalize_render_quality(raw: object) -> str:
    """Normalize a 3D render quality string to ``performance``, ``standard``, or ``studio``."""
    norm = str(raw or "studio").strip().lower()
    if norm in _RENDER_QUALITY_IDS:
        return norm
    return "studio"
_WALL_TILE_PATTERN_IDS: tuple[str, ...] = tuple(pid for pid, _label in WALL_TILE_PATTERNS)
_WALL_TILE_PATTERN_LABELS: list[str] = [label for _pid, label in WALL_TILE_PATTERNS]
_WALL_TILE_ZONE_IDS: tuple[str, ...] = tuple(zid for zid, _label in WALL_TILE_ZONES)
_WALL_TILE_ZONE_LABELS: list[str] = [label for _zid, label in WALL_TILE_ZONES]
_BASEBOARD_PROFILE_IDS: tuple[str, ...] = tuple(pid for pid, _label in BASEBOARD_PROFILES)
_BASEBOARD_PROFILE_LABELS: list[str] = [label for _pid, label in BASEBOARD_PROFILES]
_CROWN_PROFILE_IDS: tuple[str, ...] = tuple(pid for pid, _label in CROWN_PROFILES)
_CROWN_PROFILE_LABELS: list[str] = [label for _pid, label in CROWN_PROFILES]
_CHAIR_RAIL_PROFILE_IDS: tuple[str, ...] = tuple(pid for pid, _label in CHAIR_RAIL_PROFILES)
_CHAIR_RAIL_PROFILE_LABELS: list[str] = [label for _pid, label in CHAIR_RAIL_PROFILES]
_CASING_PROFILE_IDS: tuple[str, ...] = tuple(pid for pid, _label in CASING_PROFILES)
_CASING_PROFILE_LABELS: list[str] = [label for _pid, label in CASING_PROFILES]
_M_TO_IN = 39.37007874015748

_HUD_CSS = """
.viewport-hud-panel {
    background-color: @popover_bg_color;
    color: @popover_fg_color;
    border: 1px solid @borders;
    border-radius: 10px;
    box-shadow: 0 4px 16px rgba(0, 0, 0, 0.24);
}
"""
_INSTALLED_HUD_CSS_DISPLAYS: set[Gdk.Display] = set()


def _ensure_hud_css(display: Gdk.Display | None) -> None:
    """Register floating HUD panel CSS once per GDK display."""
    if display is None or display in _INSTALLED_HUD_CSS_DISPLAYS:
        return
    provider = Gtk.CssProvider()
    if hasattr(provider, "load_from_string"):
        provider.load_from_string(_HUD_CSS)
    else:
        provider.load_from_data(_HUD_CSS.encode("utf-8"))
    Gtk.StyleContext.add_provider_for_display(
        display,
        provider,
        Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION,
    )
    _INSTALLED_HUD_CSS_DISPLAYS.add(display)


def _is_widget_inside(widget: Gtk.Widget | None, container: Gtk.Widget) -> bool:
    """Return True when ``widget`` is ``container`` or one of its descendants."""
    return widget is not None and (widget is container or widget.is_ancestor(container))


class Viewport3DWidget(Gtk.Overlay):
    """Embedded live OpenGL 3.3 3D viewport with camera, editing tools, and Paint Brush."""

    def __init__(
        self,
        canvas: object,
        on_export_glb: Callable[[], None] | None = None,
        on_export_obj: Callable[[], None] | None = None,
        on_export_image: Callable[[], None] | None = None,
        on_render_image: Callable[[], None] | None = None,
        framing_provider: object | None = None,
        lighting_provider: object | None = None,
        camera_bookmark_provider: object | None = None,
    ) -> None:
        """Initialize the 3D overlay widget bound to an EstiSketch 2D ``canvas``.

        Args:
            canvas: Source ``CanvasArea`` instance read via ``build_scene_ir_from_canvas``.
            on_export_glb: Optional callback invoked when the user clicks ``Export .glb``.
            on_export_obj: Optional callback invoked when the user clicks ``Export .obj``.
            on_export_image: Optional callback invoked when the user clicks ``Snapshot``.
            on_render_image: Optional callback invoked when the user clicks ``Render``.
            framing_provider: Optional ``FramingViewProviderSpec`` enabling 3D framing mode.
            lighting_provider: Optional ``LightingProviderSpec`` providing sun/lighting presets.
            camera_bookmark_provider: Optional ``CameraBookmarkProviderSpec`` for saved views.
        """
        super().__init__()
        self._canvas = canvas
        self._on_export_glb = on_export_glb
        self._on_export_obj = on_export_obj
        self._on_export_image = on_export_image
        self._on_render_image = on_render_image
        self._framing_provider: object | None = framing_provider
        self._lighting_provider: object | None = lighting_provider
        self._lighting_presets: list[object] = list(
            getattr(lighting_provider, "presets", ()) or ()
        )
        self._active_lighting_preset_id: str = ""
        self._sun_angles_override: tuple[float, float] | None = None
        self._sky_turbidity: float = 2.5
        self._lighting_exposure_ev: float = 0.0
        self._lighting_tone_mapper: str = "aces"
        self._render_quality: str = self._read_configured_render_quality()
        self._crease_strength: float = 0.10
        self._two_point_perspective: bool = False
        self._on_lighting_changed: Callable[[dict[str, object]], None] | None = None
        self._camera_bookmark_provider: object | None = camera_bookmark_provider
        self._camera_bookmarks: list[dict[str, object]] = []
        self._on_bookmarks_changed: Callable[[], None] | None = None
        self._framing_enabled: bool = False
        self._framing_member_meta: dict[str, dict[str, str]] = {}
        self._framing_scene_needs_reload: bool = False
        self._saved_ground_plane_for_framing: bool | None = None
        self._session: native_3d.NativeSceneSessionProtocol | None = None
        self._editor = Editor3DController()
        self._last_ir: SceneIR | None = None
        self._dirty: bool = True
        self._sync_source_id: int | None = None
        self._syncing_from_3d: bool = False
        self._gl_error: str | None = None

        self._drag_last_x: float = 0.0
        self._drag_last_y: float = 0.0
        self._drag_start_x: float = 0.0
        self._drag_start_y: float = 0.0
        self._drag_max_px: float = 0.0
        self._drag_button: int = 0
        self._drag_editing: bool = False
        self._last_hover_key: tuple[str, str, bool] | None = None
        self._pinch_last_scale: float | None = None

        self._updating_dropdowns: bool = False
        self._hud_panel_buttons: dict[str, Gtk.ToggleButton] = {}
        self._active_hud_panel: str | None = None
        self._updating_hud_panels: bool = False
        self._root_widget: Gtk.Widget | None = None
        self._root_click_ctrl: Gtk.GestureClick | None = None
        self._root_key_ctrl: Gtk.EventControllerKey | None = None
        self._level_ids: list[str] = []
        self._room_centers: list[tuple[float, float, float]] = []
        self._registered_textures: set[str] = set()
        self._registered_asset_roots: set[str] = set()
        self._brush_mat_ids: list[str] = [""]
        self._pending_view_state: dict[str, object] = {}
        self._pending_fit_camera: bool = False
        self._section_state: SectionCutState = SectionCutState()
        self._section_handle_screen_xy: tuple[float, float] | None = None
        self._section_handle_hovered: bool = False
        self._dragging_section_handle: bool = False
        self._section_drag_origin_m: tuple[float, float, float] = (0.0, 0.0, 0.0)

        self._software_mode: bool = False
        self._software_fallback_reason: str | None = None
        self._sw_frame_dirty: bool = True
        self._sw_interactive: bool = False
        self._sw_refine_source_id: int | None = None
        self._sw_surface: cairo.ImageSurface | None = None
        self._sw_surface_buf: np.ndarray | None = None
        self._sw_surface_size: tuple[int, int] = (0, 0)

        self.set_hexpand(True)
        self.set_vexpand(True)

        self._surface_stack = Gtk.Stack()
        self._surface_stack.set_transition_type(Gtk.StackTransitionType.NONE)
        self._surface_stack.set_hexpand(True)
        self._surface_stack.set_vexpand(True)

        self._gl_area = Gtk.GLArea()
        self._gl_area.set_required_version(3, 3)
        if hasattr(self._gl_area, "set_allowed_apis") and hasattr(Gdk, "GLAPI"):
            self._gl_area.set_allowed_apis(Gdk.GLAPI.GL)
        self._gl_area.set_has_depth_buffer(True)
        self._gl_area.set_auto_render(False)
        self._gl_area.set_hexpand(True)
        self._gl_area.set_vexpand(True)
        self._gl_area.set_focusable(True)
        self._gl_area.connect("realize", self._on_gl_realize)
        self._gl_area.connect("resize", self._on_gl_resize)
        self._gl_area.connect("render", self._on_gl_render)
        self._gl_area.connect("unrealize", self._on_gl_unrealize)
        self._surface_stack.add_named(self._gl_area, "gl")

        self._sw_area = Gtk.DrawingArea()
        self._sw_area.set_hexpand(True)
        self._sw_area.set_vexpand(True)
        self._sw_area.set_focusable(True)
        self._sw_area.set_draw_func(self._on_sw_draw)
        self._sw_area.connect("resize", self._on_sw_resize)
        self._surface_stack.add_named(self._sw_area, "software")
        self._surface_stack.set_visible_child_name("gl")
        self.set_child(self._surface_stack)

        self._section_overlay = Gtk.DrawingArea()
        self._section_overlay.set_hexpand(True)
        self._section_overlay.set_vexpand(True)
        self._section_overlay.set_can_target(False)
        self._section_overlay.set_draw_func(self._on_section_overlay_draw)
        self.add_overlay(self._section_overlay)

        self._attach_input_controllers()
        self._build_fallback_banner()
        self._build_hud_bar()
        if self._framing_provider is not None:
            self._sync_framing_type_dropdown()
        self._build_status_pill()
        self.connect("notify::root", self._on_root_changed)
        self.connect("unmap", self._on_unmap)

        if not native_3d.is_native_3d_available():
            msg, cmd = native_3d.format_native_3d_unavailable_message(
                native_3d.native_3d_load_error()
            )
            self._show_fallback(msg, command=cmd)
        elif os.environ.get("ESTISKETCH_3D_BACKEND", "").strip().lower() == "software":
            self._activate_software_fallback(
                "Software rendering requested via ESTISKETCH_3D_BACKEND=software"
            )

    @property
    def is_software_mode(self) -> bool:
        """Return ``True`` when the viewport is rendering via the CPU software fallback."""
        return self._software_mode

    def _active_surface(self) -> Gtk.Widget:
        return self._sw_area if self._software_mode else self._gl_area

    def _queue_render(self, *, interactive: bool = False) -> None:
        if self._software_mode:
            self._sw_frame_dirty = True
            if interactive:
                self._sw_interactive = True
                if self._sw_refine_source_id is not None:
                    GLib.source_remove(self._sw_refine_source_id)
                self._sw_refine_source_id = GLib.timeout_add(
                    140, self._on_sw_refine_timeout
                )
            else:
                if self._sw_refine_source_id is not None:
                    GLib.source_remove(self._sw_refine_source_id)
                    self._sw_refine_source_id = None
                self._sw_interactive = False
            self._sw_area.queue_draw()
            if self._section_state.enabled and hasattr(self, "_section_overlay"):
                self._section_overlay.queue_draw()
            return
        if self._gl_error is None:
            self._gl_area.queue_render()
            if self._section_state.enabled and hasattr(self, "_section_overlay"):
                self._section_overlay.queue_draw()

    def _on_sw_refine_timeout(self) -> bool:
        self._sw_refine_source_id = None
        if self._software_mode:
            self._sw_interactive = False
            self._sw_frame_dirty = True
            self._sw_area.queue_draw()
        return GLib.SOURCE_REMOVE

    def _format_software_badge_tooltip(self, reason: str) -> str:
        hint = (
            "On VMs or Windows 11 without hardware OpenGL, install Microsoft's "
            '"OpenCL, OpenGL, and Vulkan Compatibility Pack" or update GPU drivers '
            "for hardware acceleration."
            if sys.platform == "win32"
            else "Update GPU drivers for OpenGL 3.3+ hardware acceleration."
        )
        return f"Using built-in CPU Software 3D renderer.\n\nReason: {reason}\n\n{hint}"

    def _activate_software_fallback(self, reason: str) -> bool:
        session = self._ensure_session()
        if session is None or not callable(getattr(session, "render_software_rgba", None)):
            return False
        self._software_mode = True
        self._software_fallback_reason = reason
        self._gl_error = None
        self._sw_frame_dirty = True
        self._sw_interactive = False
        self._fallback_box.set_visible(False)
        self._surface_stack.set_visible_child_name("software")
        self._sw_badge.set_tooltip_text(self._format_software_badge_tooltip(reason))
        self._sw_badge.set_visible(True)
        if self._last_ir is None or self._dirty:
            curr = build_scene_ir_from_canvas(self._canvas)
            self._last_ir = curr
            self._dirty = False
            self._refresh_hud_lists(curr)
            self.register_user_asset_roots()
            self._sync_scene_textures(session)
            session.load_scene(curr.to_json())
            session.set_selected_entities(selected_entity_ids_from_canvas(self._canvas))
            if self._pending_fit_camera:
                session.set_camera_preset("iso")
                self._pending_fit_camera = False
            if self._pending_view_state:
                pending = dict(self._pending_view_state)
                self._pending_view_state = {}
                self.apply_view_state(pending)
        self._queue_render(interactive=False)
        return True

    def _attach_input_controllers(self) -> None:
        drag = Gtk.GestureDrag()
        drag.set_button(0)
        drag.connect("drag-begin", self._on_drag_begin)
        drag.connect("drag-update", self._on_drag_update)
        drag.connect("drag-end", self._on_drag_end)
        self._surface_stack.add_controller(drag)

        motion = Gtk.EventControllerMotion()
        motion.connect("motion", self._on_pointer_motion)
        motion.connect("leave", self._on_pointer_leave)
        self._surface_stack.add_controller(motion)

        scroll = Gtk.EventControllerScroll.new(Gtk.EventControllerScrollFlags.VERTICAL)
        scroll.connect("scroll", self._on_scroll)
        self._surface_stack.add_controller(scroll)
        self._scroll_controller = scroll

        pinch = Gtk.GestureZoom.new()
        pinch.connect("begin", self._on_pinch_begin)
        pinch.connect("scale-changed", self._on_pinch_scale_changed)
        pinch.connect("end", self._on_pinch_end)
        pinch.connect("cancel", self._on_pinch_end)
        self._surface_stack.add_controller(pinch)
        self._pinch_gesture = pinch

        key_ctrl = Gtk.EventControllerKey.new()
        key_ctrl.connect("key-pressed", self._on_key_pressed)
        self._surface_stack.add_controller(key_ctrl)

    def _build_fallback_banner(self) -> None:
        self._fallback_command: str = ""
        self._fallback_full_text: str = ""

        self._fallback_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        self._fallback_box.set_halign(Gtk.Align.CENTER)
        self._fallback_box.set_valign(Gtk.Align.CENTER)
        self._fallback_box.set_margin_start(24)
        self._fallback_box.set_margin_end(24)
        self._fallback_box.set_margin_top(24)
        self._fallback_box.set_margin_bottom(24)
        self._fallback_box.set_visible(False)

        self._fallback_label = Gtk.Label()
        self._fallback_label.set_justify(Gtk.Justification.CENTER)
        self._fallback_label.set_wrap(True)
        self._fallback_label.set_max_width_chars(72)
        self._fallback_label.set_selectable(True)
        self._fallback_box.append(self._fallback_label)

        self._fallback_cmd_label = Gtk.Label()
        self._fallback_cmd_label.add_css_class("monospace")
        self._fallback_cmd_label.set_justify(Gtk.Justification.CENTER)
        self._fallback_cmd_label.set_wrap(True)
        self._fallback_cmd_label.set_selectable(True)
        self._fallback_cmd_label.set_visible(False)
        self._fallback_box.append(self._fallback_cmd_label)

        self._fallback_btn_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self._fallback_btn_box.set_halign(Gtk.Align.CENTER)

        self._fallback_copy_cmd_btn = Gtk.Button(label="Copy Command")
        self._fallback_copy_cmd_btn.set_visible(False)
        self._fallback_copy_cmd_btn.connect(
            "clicked",
            lambda btn: self._copy_fallback_text(
                self._fallback_command, btn, "Copy Command"
            ),
        )
        self._fallback_btn_box.append(self._fallback_copy_cmd_btn)

        self._fallback_copy_details_btn = Gtk.Button(label="Copy Details")
        self._fallback_copy_details_btn.connect(
            "clicked",
            lambda btn: self._copy_fallback_text(
                self._fallback_full_text, btn, "Copy Details"
            ),
        )
        self._fallback_btn_box.append(self._fallback_copy_details_btn)

        self._fallback_box.append(self._fallback_btn_box)
        self.add_overlay(self._fallback_box)

    def _copy_fallback_text(
        self,
        text: str,
        button: Gtk.Button,
        default_label: str,
    ) -> None:
        if not text:
            return
        display = self.get_display()
        if display is None:
            return
        display.get_clipboard().set(text)
        button.set_label("Copied!")
        GLib.timeout_add(
            1500,
            lambda: (button.set_label(default_label), GLib.SOURCE_REMOVE)[1],
        )

    def _show_fallback(self, message: str, *, command: str | None = None) -> None:
        self._gl_error = message
        self._fallback_command = (command or "").strip()
        self._fallback_full_text = (
            f"{message}\n\n{self._fallback_command}"
            if self._fallback_command
            else message
        )
        self._fallback_label.set_text(message)
        has_cmd = bool(self._fallback_command)
        self._fallback_cmd_label.set_text(self._fallback_command)
        self._fallback_cmd_label.set_visible(has_cmd)
        self._fallback_copy_cmd_btn.set_visible(has_cmd)
        self._fallback_box.set_visible(True)

    def _build_status_pill(self) -> None:
        pill = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        pill.set_halign(Gtk.Align.CENTER)
        pill.set_valign(Gtk.Align.END)
        pill.set_margin_bottom(12)
        pill.add_css_class("osd")
        pill.set_can_target(False)
        pill.set_visible(False)

        self._status_label = Gtk.Label()
        self._status_label.set_margin_start(10)
        self._status_label.set_margin_end(10)
        self._status_label.set_margin_top(4)
        self._status_label.set_margin_bottom(4)
        pill.append(self._status_label)
        self._status_pill = pill
        self.add_overlay(pill)

        badge = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        badge.set_halign(Gtk.Align.START)
        badge.set_valign(Gtk.Align.END)
        badge.set_margin_start(12)
        badge.set_margin_bottom(12)
        badge.add_css_class("osd")
        badge.set_visible(False)

        badge_label = Gtk.Label(label="Software 3D")
        badge_label.set_margin_start(8)
        badge_label.set_margin_end(8)
        badge_label.set_margin_top(3)
        badge_label.set_margin_bottom(3)
        badge.append(badge_label)
        self._sw_badge = badge
        self.add_overlay(badge)

    def _set_hud_message(self, message: str) -> None:
        text = message.strip()
        if not text:
            self._status_pill.set_visible(False)
            return
        self._status_label.set_text(text)
        self._status_pill.set_visible(True)

    @staticmethod
    def _make_panel_box() -> Gtk.Box:
        """Create a padded vertical ``Gtk.Box`` container for an in-overlay HUD panel."""
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        box.set_margin_top(10)
        box.set_margin_bottom(10)
        box.set_margin_start(10)
        box.set_margin_end(10)
        return box

    def _make_hud_menu_button(
        self,
        label: str,
        tooltip: str,
        panel_name: str,
    ) -> Gtk.ToggleButton:
        """Create a non-modal HUD toggle button that reveals an in-overlay panel."""
        btn = Gtk.ToggleButton()
        btn_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        btn_box.append(Gtk.Label(label=label))
        btn_box.append(Gtk.Image.new_from_icon_name("pan-down-symbolic"))
        btn.set_child(btn_box)
        btn.set_tooltip_text(tooltip)
        btn.connect(
            "toggled",
            lambda b, name=panel_name: self._on_hud_panel_toggled(name, b),
        )
        self._hud_panel_buttons[panel_name] = btn
        return btn

    def _is_hud_panel_open(self) -> bool:
        """Return True when an in-overlay HUD dropdown panel is currently visible."""
        return bool(self._hud_panel_frame.get_visible())

    def _close_hud_panel(self) -> None:
        """Hide the active in-overlay HUD panel and clear its button highlight."""
        if self._updating_hud_panels:
            return
        self._updating_hud_panels = True
        try:
            self._active_hud_panel = None
            self._hud_panel_frame.set_visible(False)
            for btn in self._hud_panel_buttons.values():
                if btn.get_active():
                    btn.set_active(False)
        finally:
            self._updating_hud_panels = False

    def _on_hud_panel_toggled(self, panel_name: str, btn: Gtk.ToggleButton) -> None:
        if self._updating_hud_panels:
            return
        if btn.get_active():
            self._updating_hud_panels = True
            try:
                for other_name, other_btn in self._hud_panel_buttons.items():
                    if other_name != panel_name and other_btn.get_active():
                        other_btn.set_active(False)
                self._hud_panel_stack.set_visible_child_name(panel_name)
                self._hud_panel_frame.set_visible(True)
                self._active_hud_panel = panel_name
                if panel_name == "framing":
                    self._sync_framing_type_dropdown()
            finally:
                self._updating_hud_panels = False
        elif self._active_hud_panel == panel_name:
            self._close_hud_panel()

    def _on_unmap(self, _widget: Gtk.Widget) -> None:
        if self._sw_refine_source_id is not None:
            GLib.source_remove(self._sw_refine_source_id)
            self._sw_refine_source_id = None
        self._close_hud_panel()

    def _detach_root_controllers(self) -> None:
        if self._root_widget is not None:
            if self._root_click_ctrl is not None:
                self._root_widget.remove_controller(self._root_click_ctrl)
            if self._root_key_ctrl is not None:
                self._root_widget.remove_controller(self._root_key_ctrl)
        self._root_widget = None
        self._root_click_ctrl = None
        self._root_key_ctrl = None

    def _on_root_changed(self, _widget: Gtk.Widget, _pspec: object) -> None:
        self._detach_root_controllers()
        self._close_hud_panel()
        root = self.get_root()
        if not isinstance(root, Gtk.Widget):
            return
        _ensure_hud_css(root.get_display())

        click_ctrl = Gtk.GestureClick()
        click_ctrl.set_button(0)
        click_ctrl.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        click_ctrl.connect("pressed", self._on_root_click_pressed)
        root.add_controller(click_ctrl)

        key_ctrl = Gtk.EventControllerKey.new()
        key_ctrl.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        key_ctrl.connect("key-pressed", self._on_root_key_pressed)
        root.add_controller(key_ctrl)

        self._root_widget = root
        self._root_click_ctrl = click_ctrl
        self._root_key_ctrl = key_ctrl

    def _dismiss_hud_panel_if_outside(self, picked: Gtk.Widget | None) -> bool:
        """Close the active HUD panel when ``picked`` lies outside the panel and buttons."""
        if not self._hud_panel_frame.get_visible():
            return False
        if _is_widget_inside(picked, self._hud_panel_frame):
            return False
        if any(_is_widget_inside(picked, btn) for btn in self._hud_panel_buttons.values()):
            return False
        self._close_hud_panel()
        return True

    def _on_root_click_pressed(
        self,
        _gesture: Gtk.GestureClick,
        _n_press: int,
        x: float,
        y: float,
    ) -> None:
        if not self._hud_panel_frame.get_visible():
            return
        root = self._root_widget
        if root is None:
            return
        picked = root.pick(x, y, Gtk.PickFlags.DEFAULT)
        self._dismiss_hud_panel_if_outside(picked)

    def _on_root_key_pressed(
        self,
        _ctrl: Gtk.EventControllerKey,
        keyval: int,
        _keycode: int,
        _state: Gdk.ModifierType,
    ) -> bool:
        if keyval != Gdk.KEY_Escape:
            return False
        if self.get_visible() and self._hud_panel_frame.get_visible():
            self._close_hud_panel()
            return True
        return False

    @staticmethod
    def _format_sun_time(hour: float) -> str:
        """Format fractional 24-hour clock value as ``HH:MM``."""
        whole_h = int(hour)
        mins = int(round((hour - whole_h) * 60.0))
        if mins >= 60:
            whole_h += 1
            mins = 0
        return f"{whole_h:02d}:{mins:02d}"

    def _build_hud_bar(self) -> None:
        hud = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        hud.set_halign(Gtk.Align.CENTER)
        hud.set_valign(Gtk.Align.START)
        hud.set_margin_top(8)
        hud.set_margin_start(8)
        hud.set_margin_end(8)
        hud.add_css_class("toolbar")

        mode_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        mode_box.add_css_class("linked")

        self._select_btn = Gtk.ToggleButton(label="Select")
        self._select_btn.set_active(True)
        self._select_btn.set_tooltip_text(
            "Select & Edit 3D objects (V) — Right-drag orbits camera"
        )
        self._select_btn.connect("toggled", self._on_mode_toggled)
        mode_box.append(self._select_btn)

        self._orbit_btn = Gtk.ToggleButton(label="Orbit")
        self._orbit_btn.set_group(self._select_btn)
        self._orbit_btn.set_tooltip_text("Orbit / Dollhouse navigation (O)")
        self._orbit_btn.connect("toggled", self._on_mode_toggled)
        mode_box.append(self._orbit_btn)

        self._paint_btn = Gtk.ToggleButton(label="Paint")
        self._paint_btn.set_group(self._select_btn)
        self._paint_btn.set_tooltip_text(
            "Paint Material Brush (B) — Shift+Click: Room walls | Alt+Click: Eyedropper"
        )
        self._paint_btn.connect("toggled", self._on_mode_toggled)
        mode_box.append(self._paint_btn)

        self._walk_btn = Gtk.ToggleButton(label="Walk")
        self._walk_btn.set_group(self._select_btn)
        self._walk_btn.set_tooltip_text("First-person Walkthrough (WASD + Drag look)")
        self._walk_btn.connect("toggled", self._on_mode_toggled)
        mode_box.append(self._walk_btn)
        hud.append(mode_box)

        self._brush_btn = self._make_hud_menu_button(
            "Brush",
            "Configure active 3D Paint Brush finishes & colors",
            "brush",
        )
        hud.append(self._brush_btn)

        hud.append(Gtk.Separator.new(Gtk.Orientation.VERTICAL))

        self._camera_btn = self._make_hud_menu_button(
            "Camera",
            "Camera presets, fit to view, and room jump",
            "camera",
        )
        hud.append(self._camera_btn)

        self._floors_btn = self._make_hud_menu_button(
            "Floors & Sections",
            "Level slicer, roof auto-hide, and section cut planes",
            "floors",
        )
        hud.append(self._floors_btn)

        self._framing_btn = self._make_hud_menu_button(
            "Framing",
            "Toggle 3D structural framing component view",
            "framing",
        )
        self._framing_btn.set_visible(self._framing_provider is not None)
        hud.append(self._framing_btn)

        self._display_btn = self._make_hud_menu_button(
            "Display",
            "Visual style, SSAO, and sun time of day",
            "display",
        )
        hud.append(self._display_btn)

        self._export_btn = self._make_hud_menu_button(
            "Export",
            "Export 3D model (.glb) or viewport snapshot",
            "export",
        )
        hud.append(self._export_btn)

        if self._on_render_image is not None:
            render_btn = Gtk.Button(label="Render")
            render_btn.set_tooltip_text(
                "Render a preview ray-traced image of the active 3D view"
            )
            render_btn.connect(
                "clicked",
                lambda _btn: (self._close_hud_panel(), self._trigger_render_image())[1],
            )
            hud.append(render_btn)

        self._hud_bar = hud
        self.add_overlay(hud)

        self._hud_panel_stack = Gtk.Stack()
        self._hud_panel_stack.set_hhomogeneous(False)
        self._hud_panel_stack.set_vhomogeneous(False)
        self._hud_panel_stack.set_transition_type(Gtk.StackTransitionType.NONE)
        self._hud_panel_stack.add_named(self._build_brush_panel(), "brush")
        self._hud_panel_stack.add_named(self._build_camera_panel(), "camera")
        self._hud_panel_stack.add_named(self._build_floors_panel(), "floors")
        self._hud_panel_stack.add_named(self._build_framing_panel(), "framing")
        self._hud_panel_stack.add_named(self._build_display_panel(), "display")
        self._hud_panel_stack.add_named(self._build_export_panel(), "export")

        self._hud_panel_frame = Gtk.Frame()
        self._hud_panel_frame.add_css_class("background")
        self._hud_panel_frame.add_css_class("viewport-hud-panel")
        self._hud_panel_frame.set_halign(Gtk.Align.CENTER)
        self._hud_panel_frame.set_valign(Gtk.Align.START)
        self._hud_panel_frame.set_margin_top(52)
        self._hud_panel_frame.set_visible(False)
        self._hud_panel_frame.set_child(self._hud_panel_stack)
        self.add_overlay(self._hud_panel_frame)
        _ensure_hud_css(self.get_display() or Gdk.Display.get_default())

    def _build_camera_panel(self) -> Gtk.Box:
        box = self._make_panel_box()
        views = ["Iso", "Top", "Front", "Back", "Left", "Right"]
        self._view_combo = Gtk.DropDown(model=Gtk.StringList.new(views))
        self._view_combo.set_hexpand(True)
        self._view_combo.set_tooltip_text("Camera Preset")
        self._view_combo.connect("notify::selected", self._on_view_preset_changed)
        box.append(self._labeled_row("View Preset:", self._view_combo))

        self._room_combo = Gtk.DropDown(
            model=Gtk.StringList.new(["Jump to Room..."])
        )
        self._room_combo.set_hexpand(True)
        self._room_combo.set_tooltip_text("Enter room in Walkthrough mode")
        self._room_combo.connect("notify::selected", self._on_room_jump_changed)
        box.append(self._labeled_row("Walk Room:", self._room_combo))

        fit_btn = Gtk.Button(label="Fit Entire Building")
        fit_btn.set_tooltip_text("Frame entire building in the 3D viewport")
        fit_btn.connect(
            "clicked", lambda b: (self._close_hud_panel(), self._on_fit_clicked(b))[1]
        )
        box.append(fit_btn)

        self._saved_views_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        self._saved_views_box.append(Gtk.Separator.new(Gtk.Orientation.HORIZONTAL))

        self._saved_views_combo = Gtk.DropDown(
            model=Gtk.StringList.new(["Jump to Saved View..."])
        )
        self._saved_views_combo.set_hexpand(True)
        self._saved_views_combo.set_tooltip_text("Restore a saved project camera bookmark")
        self._saved_views_combo.connect("notify::selected", self._on_saved_view_selected)
        self._saved_views_box.append(self._labeled_row("Saved Views:", self._saved_views_combo))

        save_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self._save_view_entry = Gtk.Entry()
        self._save_view_entry.set_placeholder_text("View name...")
        self._save_view_entry.set_hexpand(True)
        self._save_view_entry.connect("activate", lambda _e: self._on_save_bookmark_clicked())
        save_row.append(self._save_view_entry)

        self._save_view_btn = Gtk.Button(label="+ Save View")
        self._save_view_btn.set_tooltip_text("Save current camera view to this project")
        self._save_view_btn.connect("clicked", lambda _b: self._on_save_bookmark_clicked())
        save_row.append(self._save_view_btn)

        self._delete_view_btn = Gtk.Button(label="Delete")
        self._delete_view_btn.set_sensitive(False)
        self._delete_view_btn.set_tooltip_text("Delete the selected saved camera bookmark")
        self._delete_view_btn.connect("clicked", lambda _b: self._on_delete_bookmark_clicked())
        save_row.append(self._delete_view_btn)
        self._saved_views_box.append(save_row)

        self._render_all_views_btn = Gtk.Button(label="Render All Saved Views...")
        self._render_all_views_btn.add_css_class("flat")
        self._render_all_views_btn.set_sensitive(False)
        self._render_all_views_btn.set_tooltip_text(
            "Batch render all saved proposal camera views in Render Studio"
        )
        self._render_all_views_btn.connect(
            "clicked", lambda _b: self._on_render_all_bookmarks_clicked()
        )
        has_batch = callable(
            getattr(self._camera_bookmark_provider, "on_render_all_views", None)
        )
        self._render_all_views_btn.set_visible(has_batch)
        self._saved_views_box.append(self._render_all_views_btn)

        self._saved_views_box.set_visible(True)
        box.append(self._saved_views_box)
        self.refresh_camera_bookmarks()
        return box

    def _build_floors_panel(self) -> Gtk.Box:
        box = self._make_panel_box()
        self._level_combo = Gtk.DropDown(model=Gtk.StringList.new(["All Levels"]))
        self._level_combo.set_hexpand(True)
        self._level_combo.set_tooltip_text("Dollhouse level slicer")
        self._level_combo.connect("notify::selected", self._on_level_changed)
        box.append(self._labeled_row("Level Slice:", self._level_combo))

        self._auto_hide_btn = Gtk.CheckButton(label="Auto-Hide Roofs Looking Down")
        self._auto_hide_btn.set_active(True)
        self._auto_hide_btn.set_tooltip_text(
            "Auto-hide roofs & ceilings when looking down"
        )
        self._auto_hide_btn.connect("toggled", self._on_auto_hide_toggled)
        box.append(self._auto_hide_btn)

        box.append(Gtk.Separator.new(Gtk.Orientation.HORIZONTAL))

        self._section_enable_switch = Gtk.Switch()
        self._section_enable_switch.set_active(False)
        self._section_enable_switch.set_halign(Gtk.Align.START)
        self._section_enable_switch.connect("notify::active", self._on_section_toggled)
        box.append(self._labeled_row("Section Cut:", self._section_enable_switch))

        self._section_axis_combo = Gtk.DropDown(
            model=Gtk.StringList.new(
                ["North–South (X)", "East–West (Y)", "Angled / Custom"]
            )
        )
        self._section_axis_combo.set_hexpand(True)
        self._section_axis_combo.set_tooltip_text("Section cut plane orientation")
        self._section_axis_combo.connect("notify::selected", self._on_section_axis_changed)
        box.append(self._labeled_row("Orientation:", self._section_axis_combo))

        pos_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self._section_pos_scale = Gtk.Scale.new_with_range(
            Gtk.Orientation.HORIZONTAL, 0.0, 1.0, 0.01
        )
        self._section_pos_scale.set_value(0.5)
        self._section_pos_scale.set_size_request(140, -1)
        self._section_pos_scale.set_hexpand(True)
        self._section_pos_scale.set_draw_value(False)
        self._section_pos_scale.set_tooltip_text("Slide section plane across building bounds")
        self._section_pos_scale.connect("value-changed", self._on_section_pos_changed)
        pos_row.append(self._section_pos_scale)
        self._section_pos_label = Gtk.Label(label="0.0'")
        self._section_pos_label.add_css_class("monospace")
        self._section_pos_label.set_width_chars(8)
        pos_row.append(self._section_pos_label)
        box.append(self._labeled_row("Position:", pos_row))

        self._section_az_scale = Gtk.Scale.new_with_range(
            Gtk.Orientation.HORIZONTAL, 0.0, 360.0, 1.0
        )
        self._section_az_scale.set_value(0.0)
        self._section_az_scale.set_hexpand(True)
        self._section_az_scale.set_draw_value(True)
        self._section_az_scale.set_value_pos(Gtk.PositionType.RIGHT)
        self._section_az_scale.set_tooltip_text("Horizontal rotation angle (degrees)")
        self._section_az_scale.connect("value-changed", self._on_section_angle_changed)
        box.append(self._labeled_row("Angle (°):", self._section_az_scale))

        self._section_tilt_scale = Gtk.Scale.new_with_range(
            Gtk.Orientation.HORIZONTAL, -85.0, 85.0, 1.0
        )
        self._section_tilt_scale.set_value(0.0)
        self._section_tilt_scale.set_hexpand(True)
        self._section_tilt_scale.set_draw_value(True)
        self._section_tilt_scale.set_value_pos(Gtk.PositionType.RIGHT)
        self._section_tilt_scale.set_tooltip_text("Vertical tilt angle (0° = vertical cut)")
        self._section_tilt_scale.connect("value-changed", self._on_section_angle_changed)
        box.append(self._labeled_row("Tilt (°):", self._section_tilt_scale))

        sec_btn_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self._section_flip_btn = Gtk.Button(label="Flip Side")
        self._section_flip_btn.set_hexpand(True)
        self._section_flip_btn.connect("clicked", lambda _b: self.flip_section_cut())
        sec_btn_row.append(self._section_flip_btn)

        self._section_reset_btn = Gtk.Button(label="Reset")
        self._section_reset_btn.set_hexpand(True)
        self._section_reset_btn.connect("clicked", lambda _b: self.reset_section_cut())
        sec_btn_row.append(self._section_reset_btn)
        box.append(sec_btn_row)

        self._section_show_plane_btn = Gtk.CheckButton(label="Show Cut Plane & Handle")
        self._section_show_plane_btn.set_active(True)
        self._section_show_plane_btn.connect("toggled", self._on_section_show_plane_toggled)
        box.append(self._section_show_plane_btn)
        self._sync_section_controls_sensitivity()
        return box

    def _build_framing_panel(self) -> Gtk.Box:
        box = self._make_panel_box()

        self._framing_enable_switch = Gtk.Switch()
        self._framing_enable_switch.set_active(False)
        self._framing_enable_switch.set_halign(Gtk.Align.START)
        self._framing_enable_switch.connect("notify::active", self._on_framing_toggled)
        box.append(self._labeled_row("Show Framing:", self._framing_enable_switch))

        self._framing_type_combo = Gtk.DropDown(
            model=Gtk.StringList.new(["Stick-Frame", "Post-Frame (Pole Barn)"])
        )
        self._framing_type_combo.set_hexpand(True)
        self._framing_type_combo.connect("notify::selected", self._on_framing_type_changed)
        box.append(self._labeled_row("Building:", self._framing_type_combo))

        self._framing_roof_combo = Gtk.DropDown(
            model=Gtk.StringList.new(["Trusses", "Stick-Framed (Rafters)"])
        )
        self._framing_roof_combo.set_hexpand(True)
        self._framing_roof_combo.connect("notify::selected", self._on_framing_roof_method_changed)
        self._framing_roof_row = self._labeled_row("Roof Framing:", self._framing_roof_combo)
        box.append(self._framing_roof_row)

        self._framing_footing_choices: list[str] = [
            "Direct-Burial (Concrete Pad)",
            "Concrete Pier + Bracket",
            "Precast Perma-Column",
            "Concrete Slab (Post Brackets)",
        ]
        self._framing_footing_combo = Gtk.DropDown(
            model=Gtk.StringList.new(self._framing_footing_choices)
        )
        self._framing_footing_combo.set_hexpand(True)
        self._framing_footing_combo.connect(
            "notify::selected", self._on_framing_post_footing_changed
        )
        self._framing_footing_row = self._labeled_row(
            "Post Foundation:", self._framing_footing_combo
        )
        box.append(self._framing_footing_row)

        self._framing_shell_combo = Gtk.DropDown(
            model=Gtk.StringList.new(["Framing Only (Skeleton)", "Ghosted Shell (X-Ray)"])
        )
        self._framing_shell_combo.set_hexpand(True)
        self._framing_shell_combo.connect("notify::selected", self._on_framing_option_changed)
        box.append(self._labeled_row("Shell Mode:", self._framing_shell_combo))

        self._framing_color_combo = Gtk.DropDown(
            model=Gtk.StringList.new(["Natural Lumber", "Color-Coded by Role"])
        )
        self._framing_color_combo.set_hexpand(True)
        self._framing_color_combo.connect("notify::selected", self._on_framing_option_changed)
        box.append(self._labeled_row("Color Mode:", self._framing_color_combo))

        self._framing_chk_foundation = Gtk.CheckButton(label="Foundation / Footings")
        self._framing_chk_foundation.set_active(True)
        self._framing_chk_floors = Gtk.CheckButton(label="Floors")
        self._framing_chk_floors.set_active(True)
        self._framing_chk_walls = Gtk.CheckButton(label="Walls")
        self._framing_chk_walls.set_active(True)
        self._framing_chk_roof = Gtk.CheckButton(label="Roof")
        self._framing_chk_roof.set_active(True)
        for chk in (
            self._framing_chk_foundation,
            self._framing_chk_floors,
            self._framing_chk_walls,
            self._framing_chk_roof,
        ):
            chk.connect("toggled", self._on_framing_option_changed)
            box.append(chk)

        self._framing_summary_label = Gtk.Label(label="")
        self._framing_summary_label.set_xalign(0.0)
        self._framing_summary_label.set_wrap(True)
        self._framing_summary_label.add_css_class("dim-label")
        box.append(self._framing_summary_label)

        self._framing_edit_specs_btn = Gtk.Button(label="Edit Build Specs...")
        self._framing_edit_specs_btn.set_tooltip_text(
            "Open Project Build Specs & Materials to configure framing details"
        )
        self._framing_edit_specs_btn.connect("clicked", self._on_framing_edit_specs_clicked)
        self._framing_edit_specs_btn.set_visible(
            callable(getattr(self._framing_provider, "on_edit_build_specs", None))
        )
        box.append(self._framing_edit_specs_btn)
        return box

    def _on_framing_edit_specs_clicked(self, _btn: Gtk.Button) -> None:
        cb = getattr(self._framing_provider, "on_edit_build_specs", None)
        if callable(cb):
            self._close_hud_panel()
            cb()

    def set_framing_provider(self, provider: object | None) -> None:
        """Attach or detach the plugin-supplied 3D framing provider."""
        self._framing_provider = provider
        self._framing_btn.set_visible(provider is not None)
        if hasattr(self, "_framing_edit_specs_btn"):
            self._framing_edit_specs_btn.set_visible(
                callable(getattr(provider, "on_edit_build_specs", None))
            )
        if provider is None:
            if self._framing_enabled:
                self._framing_enabled = False
                self._updating_dropdowns = True
                try:
                    self._framing_enable_switch.set_active(False)
                finally:
                    self._updating_dropdowns = False
                self._framing_scene_needs_reload = True
                self._framing_member_meta.clear()
                self._framing_summary_label.set_text("")
                if self._session is not None:
                    self._session.set_ghost_shell(False)
                self._restore_ground_plane_after_framing()
                self.schedule_sync()
            return
        self._sync_framing_type_dropdown()
        if self._framing_enabled:
            self._framing_scene_needs_reload = True
            self.schedule_sync()

    def _sync_framing_type_dropdown(self) -> None:
        provider = self._framing_provider
        if provider is None:
            return
        get_fn = getattr(provider, "get_construction_type", None)
        if not callable(get_fn):
            return
        ctype = str(get_fn(self._canvas) or "stick_frame").strip().lower()
        get_rf = getattr(provider, "get_roof_framing_method", None)
        get_ft = getattr(provider, "get_post_footing_type", None)
        raw_choices = tuple(getattr(provider, "post_footing_choices", ()) or ())
        self._updating_dropdowns = True
        try:
            self._framing_type_combo.set_selected(1 if ctype == "post_frame" else 0)
            show_rf = ctype == "stick_frame" and callable(get_rf)
            self._framing_roof_row.set_visible(show_rf)
            if callable(get_rf):
                rf_val = str(get_rf(self._canvas) or "truss").strip().lower()
                self._framing_roof_combo.set_selected(1 if rf_val == "stick" else 0)
            if raw_choices and list(raw_choices) != self._framing_footing_choices:
                self._framing_footing_choices = list(raw_choices)
                self._framing_footing_combo.set_model(
                    Gtk.StringList.new(self._framing_footing_choices)
                )
            show_ft = ctype == "post_frame" and callable(get_ft)
            self._framing_footing_row.set_visible(show_ft)
            if callable(get_ft):
                cur_ft = str(get_ft(self._canvas) or "")
                idx = (
                    self._framing_footing_choices.index(cur_ft)
                    if cur_ft in self._framing_footing_choices
                    else 0
                )
                self._framing_footing_combo.set_selected(idx)
        finally:
            self._updating_dropdowns = False

    def _framing_options(self) -> dict[str, object]:
        return {
            "color_mode": "role" if int(self._framing_color_combo.get_selected()) == 1 else "natural",
            "shell_mode": "ghosted" if int(self._framing_shell_combo.get_selected()) == 1 else "skeleton",
            "show_foundation": bool(self._framing_chk_foundation.get_active()),
            "show_floors": bool(self._framing_chk_floors.get_active()),
            "show_walls": bool(self._framing_chk_walls.get_active()),
            "show_roof": bool(self._framing_chk_roof.get_active()),
        }

    def _restore_ground_plane_after_framing(self) -> None:
        if self._saved_ground_plane_for_framing is None:
            return
        saved = self._saved_ground_plane_for_framing
        self._saved_ground_plane_for_framing = None
        self._updating_dropdowns = True
        try:
            self._ground_plane_btn.set_active(saved)
        finally:
            self._updating_dropdowns = False
        if self._session is not None:
            self._session.set_ground_plane_enabled(saved)

    def _on_framing_toggled(self, switch: Gtk.Switch, _pspec: object) -> None:
        if self._updating_dropdowns:
            return
        want = bool(switch.get_active())
        provider = self._framing_provider
        if want and provider is not None:
            check_fn = getattr(provider, "check_access", None)
            if callable(check_fn) and not bool(check_fn()):
                self._updating_dropdowns = True
                try:
                    switch.set_active(False)
                finally:
                    self._updating_dropdowns = False
                return
            self._sync_framing_type_dropdown()
        self._framing_enabled = want
        self._framing_scene_needs_reload = True
        if not want:
            self._framing_member_meta.clear()
            self._framing_summary_label.set_text("")
            self._set_hud_message("")
            self._restore_ground_plane_after_framing()
        self.sync_from_canvas()

    def _on_framing_type_changed(self, combo: Gtk.DropDown, _pspec: object) -> None:
        if self._updating_dropdowns or self._framing_provider is None:
            return
        mode = "post_frame" if int(combo.get_selected()) == 1 else "stick_frame"
        set_fn = getattr(self._framing_provider, "set_construction_type", None)
        if callable(set_fn):
            set_fn(self._canvas, mode)
        self._sync_framing_type_dropdown()
        if self._framing_enabled:
            self._framing_scene_needs_reload = True
            self.sync_from_canvas()

    def _on_framing_roof_method_changed(self, combo: Gtk.DropDown, _pspec: object) -> None:
        if self._updating_dropdowns or self._framing_provider is None:
            return
        method = "stick" if int(combo.get_selected()) == 1 else "truss"
        set_fn = getattr(self._framing_provider, "set_roof_framing_method", None)
        if callable(set_fn):
            set_fn(self._canvas, method)
        if self._framing_enabled:
            self._framing_scene_needs_reload = True
            self.sync_from_canvas()

    def _on_framing_post_footing_changed(self, combo: Gtk.DropDown, _pspec: object) -> None:
        if self._updating_dropdowns or self._framing_provider is None:
            return
        idx = int(combo.get_selected())
        if 0 <= idx < len(self._framing_footing_choices):
            set_fn = getattr(self._framing_provider, "set_post_footing_type", None)
            if callable(set_fn):
                set_fn(self._canvas, self._framing_footing_choices[idx])
        if self._framing_enabled:
            self._framing_scene_needs_reload = True
            self.sync_from_canvas()

    def _on_framing_option_changed(self, *_args: object) -> None:
        if self._updating_dropdowns or not self._framing_enabled:
            return
        self._framing_scene_needs_reload = True
        self.sync_from_canvas()

    @staticmethod
    def _coerce_framing_members(raw_members: object) -> list[FramingMemberIR]:
        out: list[FramingMemberIR] = []
        if not isinstance(raw_members, list):
            return out
        for item in raw_members:
            if isinstance(item, FramingMemberIR):
                out.append(item)
            elif isinstance(item, dict):
                s = item.get("start_m", (0.0, 0.0, 0.0))
                e = item.get("end_m", (0.0, 0.0, 0.0))
                col = item.get("color")
                color_t = (
                    (float(col[0]), float(col[1]), float(col[2]))
                    if isinstance(col, (list, tuple)) and len(col) >= 3
                    else None
                )
                out.append(
                    FramingMemberIR(
                        id=str(item.get("id", "")),
                        level_id=str(item.get("level_id", "")),
                        system=str(item.get("system", "wall")),
                        role=str(item.get("role", "framing")),
                        label=str(item.get("label", "")),
                        start_m=(float(s[0]), float(s[1]), float(s[2])),
                        end_m=(float(e[0]), float(e[1]), float(e[2])),
                        width_m=float(item.get("width_m", 0.038)),
                        depth_m=float(item.get("depth_m", 0.089)),
                        roll_rad=float(item.get("roll_rad", 0.0)),
                        shape=str(item.get("shape", "box")),
                        material=str(item.get("material", "spf")),
                        color=color_t,
                    )
                )
        return out

    def _build_framing_display_scene(
        self,
        base_ir: SceneIR,
        session: native_3d.NativeSceneSessionProtocol,
    ) -> SceneIR:
        provider = self._framing_provider
        opts = self._framing_options()
        build_fn = getattr(provider, "build_members", None)
        payload = build_fn(self._canvas, base_ir, opts) if callable(build_fn) else {}
        members = self._coerce_framing_members(
            payload.get("members", []) if isinstance(payload, dict) else []
        )
        summary = str(payload.get("summary", "") if isinstance(payload, dict) else "")
        self._framing_summary_label.set_text(summary)
        self._framing_member_meta = {
            m.id: {"label": m.label, "system": m.system, "role": m.role}
            for m in members
        }

        has_below_grade = any(
            m.role != "slab" and min(m.start_m[2], m.end_m[2]) < -0.20
            for m in members
        )
        if has_below_grade:
            if self._saved_ground_plane_for_framing is None:
                self._saved_ground_plane_for_framing = bool(self._ground_plane_btn.get_active())
                self._updating_dropdowns = True
                try:
                    self._ground_plane_btn.set_active(False)
                finally:
                    self._updating_dropdowns = False
            session.set_ground_plane_enabled(False)
        else:
            self._restore_ground_plane_after_framing()

        is_ghosted = opts["shell_mode"] == "ghosted"
        session.set_ghost_shell(is_ghosted)
        if is_ghosted:
            return SceneIR(
                schema_version=base_ir.schema_version,
                plan_center_in=base_ir.plan_center_in,
                sun=base_ir.sun,
                levels=base_ir.levels,
                walls=base_ir.walls,
                openings=base_ir.openings,
                rooms=base_ir.rooms,
                roofs=base_ir.roofs,
                footers=base_ir.footers,
                rim_bands=base_ir.rim_bands,
                stairs=base_ir.stairs,
                fixtures=base_ir.fixtures,
                columns=base_ir.columns,
                beams=base_ir.beams,
                railings=base_ir.railings,
                custom_assets=base_ir.custom_assets,
                framing_members=members,
            )

        slab_ids = {
            str(getattr(r, "identifier", ""))
            for r in (getattr(self._canvas, "rooms", None) or [])
            if getattr(r, "is_slab", False)
        }
        show_found = bool(opts["show_foundation"])
        show_walls_or_floors = bool(opts["show_walls"]) or bool(opts["show_floors"])
        return SceneIR(
            schema_version=base_ir.schema_version,
            plan_center_in=base_ir.plan_center_in,
            sun=base_ir.sun,
            levels=base_ir.levels,
            walls=[],
            openings=[],
            rooms=[
                replace(
                    r,
                    ceiling_z_m=0.0,
                    ceiling_facets_m=[],
                    ceiling_holes_m=[],
                    ceiling_tray_inner_m=[],
                    ceiling_gable_walls_m=[],
                    guardrail_paths_m=[],
                )
                for r in base_ir.rooms
                if show_found and r.id in slab_ids
            ],
            roofs=[],
            footers=base_ir.footers if show_found else [],
            rim_bands=[],
            stairs=[],
            fixtures=[],
            columns=base_ir.columns if show_walls_or_floors else [],
            beams=base_ir.beams if show_walls_or_floors else [],
            railings=[],
            custom_assets=[],
            framing_members=members,
        )

    def _build_display_panel(self) -> Gtk.Box:
        box = self._make_panel_box()
        styles = ["Textured", "Clay", "Sketch", "X-Ray"]
        self._style_combo = Gtk.DropDown(model=Gtk.StringList.new(styles))
        self._style_combo.set_hexpand(True)
        self._style_combo.set_tooltip_text("3D Visual Style")
        self._style_combo.connect("notify::selected", self._on_style_changed)
        box.append(self._labeled_row("Visual Style:", self._style_combo))

        self._quality_combo = Gtk.DropDown(
            model=Gtk.StringList.new(_RENDER_QUALITY_LABELS)
        )
        self._quality_combo.set_selected(
            _RENDER_QUALITY_IDS.index(self._render_quality)
        )
        self._quality_combo.set_hexpand(True)
        self._quality_combo.set_tooltip_text(
            "3D shadow filter and post-processing quality preset (saved globally)"
        )
        self._quality_combo.connect("notify::selected", self._on_quality_changed)
        box.append(self._labeled_row("Quality:", self._quality_combo))

        self._ssao_btn = Gtk.CheckButton(label="Ambient Occlusion (SSAO)")
        self._ssao_btn.set_active(True)
        self._ssao_btn.set_tooltip_text(
            "Toggle Screen-Space Ambient Occlusion (SSAO)"
        )
        self._ssao_btn.connect("toggled", self._on_ssao_toggled)
        box.append(self._ssao_btn)

        self._ground_plane_btn = Gtk.CheckButton(label="Ground Plane")
        self._ground_plane_btn.set_active(True)
        self._ground_plane_btn.set_tooltip_text(
            "Toggle shadow-receiving lawn ground plane"
        )
        self._ground_plane_btn.connect("toggled", self._on_ground_plane_toggled)
        box.append(self._ground_plane_btn)

        self._two_point_btn = Gtk.CheckButton(
            label="2-Point Perspective (Straight Verticals)"
        )
        self._two_point_btn.set_active(self._two_point_perspective)
        self._two_point_btn.set_tooltip_text(
            "Keep vertical architectural edges parallel regardless of camera tilt"
        )
        self._two_point_btn.connect("toggled", self._on_two_point_toggled)
        box.append(self._two_point_btn)

        exp_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        exp_lbl = Gtk.Label(label="Exposure:")
        exp_lbl.set_xalign(0.0)
        exp_lbl.set_size_request(100, -1)
        exp_row.append(exp_lbl)

        self._exposure_scale = Gtk.Scale.new_with_range(
            Gtk.Orientation.HORIZONTAL, -2.5, 2.5, 0.1
        )
        self._exposure_scale.set_value(self._lighting_exposure_ev)
        self._exposure_scale.set_size_request(150, -1)
        self._exposure_scale.set_hexpand(True)
        self._exposure_scale.set_draw_value(False)
        self._exposure_scale.set_tooltip_text("Live exposure compensation (-2.5 to +2.5 EV)")
        self._exposure_scale.connect("value-changed", self._on_exposure_changed)
        exp_row.append(self._exposure_scale)

        self._exposure_label = Gtk.Label(
            label=f"{self._lighting_exposure_ev:+.1f} EV"
        )
        self._exposure_label.add_css_class("monospace")
        self._exposure_label.set_width_chars(7)
        exp_row.append(self._exposure_label)
        box.append(exp_row)

        crease_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        crease_lbl = Gtk.Label(label="Crease Ink:")
        crease_lbl.set_xalign(0.0)
        crease_lbl.set_size_request(100, -1)
        crease_row.append(crease_lbl)

        self._crease_scale = Gtk.Scale.new_with_range(
            Gtk.Orientation.HORIZONTAL, 0.0, 100.0, 5.0
        )
        self._crease_scale.set_value(round(self._crease_strength * 100.0))
        self._crease_scale.set_size_request(150, -1)
        self._crease_scale.set_hexpand(True)
        self._crease_scale.set_draw_value(False)
        self._crease_scale.set_tooltip_text(
            "Subtle architectural crease outline strength (0% = photorealistic)"
        )
        self._crease_scale.connect("value-changed", self._on_crease_changed)
        crease_row.append(self._crease_scale)

        self._crease_label = Gtk.Label(
            label=f"{int(round(self._crease_strength * 100.0))}%"
        )
        self._crease_label.add_css_class("monospace")
        self._crease_label.set_width_chars(5)
        crease_row.append(self._crease_label)
        box.append(crease_row)

        sun_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        sun_lbl = Gtk.Label(label="Sun Time:")
        sun_lbl.set_xalign(0.0)
        sun_lbl.set_size_request(100, -1)
        sun_row.append(sun_lbl)

        self._sun_scale = Gtk.Scale.new_with_range(
            Gtk.Orientation.HORIZONTAL,
            _SUN_TIME_MIN_HOUR,
            _SUN_TIME_MAX_HOUR,
            0.25,
        )
        self._sun_scale.set_value(13.5)
        self._sun_scale.set_size_request(150, -1)
        self._sun_scale.set_hexpand(True)
        self._sun_scale.set_draw_value(False)
        self._sun_scale.set_tooltip_text("Time of day (05:00 - 22:00)")
        self._sun_scale.connect("value-changed", self._on_sun_changed)
        sun_row.append(self._sun_scale)

        self._sun_time_label = Gtk.Label(label=self._format_sun_time(13.5))
        self._sun_time_label.add_css_class("monospace")
        sun_row.append(self._sun_time_label)

        preset_labels = ["Custom (Sun Slider)"] + [
            str(getattr(p, "label", "")) for p in self._lighting_presets
        ]
        self._lighting_preset_combo = Gtk.DropDown(
            model=Gtk.StringList.new(preset_labels)
        )
        self._lighting_preset_combo.set_selected(0)
        self._lighting_preset_combo.set_hexpand(True)
        self._lighting_preset_combo.set_tooltip_text(
            "Curated sun angle, time-of-day & exposure presets synced with compass north"
        )
        self._lighting_preset_combo.connect(
            "notify::selected", self._on_lighting_preset_changed
        )
        self._lighting_preset_row = self._labeled_row(
            "Lighting:", self._lighting_preset_combo
        )
        self._lighting_preset_row.set_visible(bool(self._lighting_presets))
        box.append(self._lighting_preset_row)

        box.append(sun_row)

        self._compass_sun_label = Gtk.Label(label="")
        self._compass_sun_label.set_xalign(0.0)
        self._compass_sun_label.add_css_class("caption")
        self._compass_sun_label.add_css_class("dim-label")
        box.append(self._compass_sun_label)
        self._update_compass_sun_label()
        return box

    def _build_export_panel(self) -> Gtk.Box:
        box = self._make_panel_box()
        export_btn = Gtk.Button(label="Export 3D Model (.glb)...")
        export_btn.add_css_class("flat")
        export_btn.set_tooltip_text(
            "Export current 3D scene to glTF 2.0 Binary (.glb)"
        )
        export_btn.connect(
            "clicked",
            lambda _btn: (self._close_hud_panel(), self._trigger_export_glb())[1],
        )
        box.append(export_btn)

        export_obj_btn = Gtk.Button(label="Export 3D Model (.obj)...")
        export_obj_btn.add_css_class("flat")
        export_obj_btn.set_tooltip_text(
            "Export current 3D scene to Wavefront OBJ (.obj + .mtl)"
        )
        export_obj_btn.connect(
            "clicked",
            lambda _btn: (self._close_hud_panel(), self._trigger_export_obj())[1],
        )
        box.append(export_obj_btn)

        if self._on_export_image is not None:
            snap_btn = Gtk.Button(label="Save 3D Snapshot (PNG / JPG)...")
            snap_btn.add_css_class("flat")
            snap_btn.set_tooltip_text("Export 3D viewport image (PNG / JPG)")
            snap_btn.connect(
                "clicked",
                lambda _btn: (self._close_hud_panel(), self._trigger_export_image())[1],
            )
            box.append(snap_btn)

        if self._on_render_image is not None:
            rt_btn = Gtk.Button(label="Render Image (Ray Trace)...")
            rt_btn.add_css_class("flat")
            rt_btn.set_tooltip_text(
                "Render a preview ray-traced image of the active 3D view"
            )
            rt_btn.connect(
                "clicked",
                lambda _btn: (self._close_hud_panel(), self._trigger_render_image())[1],
            )
            box.append(rt_btn)
        return box

    def _build_brush_panel(self) -> Gtk.Box:
        box = self._make_panel_box()

        box.append(self._labeled_row("Wall Finish:", self._make_wall_finish_combo()))

        tile_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        tile_row.append(self._make_wall_tile_pattern_combo())
        tile_row.append(self._make_wall_tile_zone_combo())
        box.append(self._labeled_row("Wall Tile:", tile_row))

        swatch_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        swatch_row.append(Gtk.Label(label="Wall Color:"))
        for hex_col in _SWATCH_PALETTE:
            btn = Gtk.Button(label=hex_col[-2:])
            btn.set_tooltip_text(f"Set wall color {hex_col}")
            btn.connect("clicked", self._make_wall_color_cb(hex_col))
            swatch_row.append(btn)
        self._wall_color_entry = Gtk.Entry()
        self._wall_color_entry.set_width_chars(8)
        self._wall_color_entry.set_text(self._editor.brush.wall_color)
        self._wall_color_entry.connect("activate", self._on_wall_color_entry)
        swatch_row.append(self._wall_color_entry)
        box.append(swatch_row)

        box.append(self._labeled_row("Floor Pattern:", self._make_floor_combo()))
        box.append(self._labeled_row("Ceiling Pattern:", self._make_ceiling_combo()))
        box.append(self._labeled_row("Roof Material:", self._make_roof_combo()))

        mold_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        mold_row.append(self._make_baseboard_profile_combo())
        mold_row.append(self._make_crown_profile_combo())
        mold_row.append(self._make_chair_rail_profile_combo())
        box.append(self._labeled_row("Moldings:", mold_row))
        box.append(self._labeled_row("Casing:", self._make_casing_profile_combo()))

        fx_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        fx_row.append(Gtk.Label(label="Cabinet/Top:"))
        for label, fx_col, ct_col in (
            ("Oak", "#C99F6D", "#EAE6DF"),
            ("White", "#F4F2EE", "#D4CFC7"),
            ("Slate", "#4A5562", "#3A424D"),
            ("Sage", "#8CA08E", "#E5E2DC"),
        ):
            btn = Gtk.Button(label=label)
            btn.connect("clicked", self._make_fixture_preset_cb(fx_col, ct_col))
            fx_row.append(btn)
        box.append(fx_row)

        mat_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        mat_row.append(self._make_brush_material_combo())
        import_mat_btn = Gtk.Button(label="Import Material...")
        import_mat_btn.set_tooltip_text(
            "Import a texture image, PBR folder, or .mtl material library"
        )
        import_mat_btn.connect("clicked", self._on_import_material_btn_clicked)
        mat_row.append(import_mat_btn)
        box.append(self._labeled_row("Fixture PBR:", mat_row))

        hint = Gtk.Label(
            label="Click: paint surface  |  Shift+Click: room walls  |  Alt+Click: sample"
        )
        hint.add_css_class("dim-label")
        box.append(hint)
        self._sync_brush_widgets()
        return box

    def _labeled_row(self, text: str, widget: Gtk.Widget) -> Gtk.Box:
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        lbl = Gtk.Label(label=text)
        lbl.set_xalign(0.0)
        lbl.set_size_request(100, -1)
        row.append(lbl)
        row.append(widget)
        return row

    def _make_wall_finish_combo(self) -> Gtk.DropDown:
        self._brush_wall_combo = Gtk.DropDown(
            model=Gtk.StringList.new(list(WALL_FINISH_OPTIONS))
        )
        self._brush_wall_combo.connect("notify::selected", self._on_brush_wall_changed)
        return self._brush_wall_combo

    def _make_wall_tile_pattern_combo(self) -> Gtk.DropDown:
        self._brush_wall_tile_combo = Gtk.DropDown(
            model=Gtk.StringList.new(_WALL_TILE_PATTERN_LABELS)
        )
        self._brush_wall_tile_combo.set_hexpand(True)
        self._brush_wall_tile_combo.connect(
            "notify::selected", self._on_brush_wall_tile_changed
        )
        return self._brush_wall_tile_combo

    def _make_wall_tile_zone_combo(self) -> Gtk.DropDown:
        self._brush_wall_tile_zone_combo = Gtk.DropDown(
            model=Gtk.StringList.new(_WALL_TILE_ZONE_LABELS)
        )
        self._brush_wall_tile_zone_combo.connect(
            "notify::selected", self._on_brush_wall_tile_zone_changed
        )
        return self._brush_wall_tile_zone_combo

    def _make_baseboard_profile_combo(self) -> Gtk.DropDown:
        self._brush_baseboard_combo = Gtk.DropDown(
            model=Gtk.StringList.new(_BASEBOARD_PROFILE_LABELS)
        )
        self._brush_baseboard_combo.set_tooltip_text("Baseboard profile")
        self._brush_baseboard_combo.connect(
            "notify::selected", self._on_brush_baseboard_changed
        )
        return self._brush_baseboard_combo

    def _make_crown_profile_combo(self) -> Gtk.DropDown:
        self._brush_crown_combo = Gtk.DropDown(
            model=Gtk.StringList.new(_CROWN_PROFILE_LABELS)
        )
        self._brush_crown_combo.set_tooltip_text("Crown molding profile")
        self._brush_crown_combo.connect("notify::selected", self._on_brush_crown_changed)
        return self._brush_crown_combo

    def _make_chair_rail_profile_combo(self) -> Gtk.DropDown:
        self._brush_chair_rail_combo = Gtk.DropDown(
            model=Gtk.StringList.new(_CHAIR_RAIL_PROFILE_LABELS)
        )
        self._brush_chair_rail_combo.set_tooltip_text("Chair rail profile")
        self._brush_chair_rail_combo.connect(
            "notify::selected", self._on_brush_chair_rail_changed
        )
        return self._brush_chair_rail_combo

    def _make_casing_profile_combo(self) -> Gtk.DropDown:
        self._brush_casing_combo = Gtk.DropDown(
            model=Gtk.StringList.new(_CASING_PROFILE_LABELS)
        )
        self._brush_casing_combo.set_tooltip_text("Door/window casing profile")
        self._brush_casing_combo.connect("notify::selected", self._on_brush_casing_changed)
        return self._brush_casing_combo

    def _make_floor_combo(self) -> Gtk.DropDown:
        self._brush_floor_combo = Gtk.DropDown(model=Gtk.StringList.new(_FLOOR_PATTERN_LABELS))
        self._brush_floor_combo.connect("notify::selected", self._on_brush_floor_changed)
        return self._brush_floor_combo

    def _make_ceiling_combo(self) -> Gtk.DropDown:
        self._brush_ceiling_combo = Gtk.DropDown(
            model=Gtk.StringList.new(_CEILING_PATTERN_LABELS)
        )
        self._brush_ceiling_combo.connect("notify::selected", self._on_brush_ceiling_changed)
        return self._brush_ceiling_combo

    def _make_roof_combo(self) -> Gtk.DropDown:
        self._brush_roof_combo = Gtk.DropDown(
            model=Gtk.StringList.new(list(ROOF_MATERIAL_OPTIONS))
        )
        self._brush_roof_combo.connect("notify::selected", self._on_brush_roof_changed)
        return self._brush_roof_combo

    def _make_brush_material_combo(self) -> Gtk.DropDown:
        self._brush_mat_combo = Gtk.DropDown(model=Gtk.StringList.new(["(Color Only)"]))
        self._brush_mat_combo.set_hexpand(True)
        self._brush_mat_combo.connect("notify::selected", self._on_brush_material_changed)
        self.refresh_material_presets()
        return self._brush_mat_combo

    def refresh_material_presets(self) -> None:
        """Reload built-in and user-imported PBR material presets into the 3D brush dropdown."""
        if not hasattr(self, "_brush_mat_combo"):
            return
        presets = sorted(
            get_all_materials().values(),
            key=lambda p: (p.category.lower(), p.name.lower()),
        )
        ids = [""] + [p.id for p in presets]
        labels = ["(Color Only)"] + [f"{p.name} ({p.category})" for p in presets]
        self._brush_mat_ids = ids
        was_upd = self._updating_dropdowns
        self._updating_dropdowns = True
        try:
            self._brush_mat_combo.set_model(Gtk.StringList.new(labels))
            active = str(getattr(self._editor.brush, "fixture_material_preset", "") or "")
            if active in ids:
                self._brush_mat_combo.set_selected(ids.index(active))
            else:
                self._brush_mat_combo.set_selected(0)
        finally:
            self._updating_dropdowns = was_upd

    def _on_import_material_btn_clicked(self, _btn: Gtk.Button) -> None:
        from ..Dialogs.material_importer import MaterialImporterDialog

        root = self.get_root()
        parent = root if isinstance(root, Gtk.Window) else None
        dlg = MaterialImporterDialog(
            parent,
            on_imported=lambda _presets: self.refresh_material_presets(),
        )
        dlg.present()

    def _make_wall_color_cb(self, hex_col: str) -> Callable[[Gtk.Button], None]:
        def _cb(_btn: Gtk.Button) -> None:
            self._editor.brush.wall_color = hex_col
            self._wall_color_entry.set_text(hex_col)
            self._paint_btn.set_active(True)
            self._set_hud_message(f"Brush wall: {self._editor.brush.wall_finish} ({hex_col})")

        return _cb

    def _make_fixture_preset_cb(
        self, fx_col: str, ct_col: str
    ) -> Callable[[Gtk.Button], None]:
        def _cb(_btn: Gtk.Button) -> None:
            self._editor.brush.fixture_color = fx_col
            self._editor.brush.countertop_color = ct_col
            self._editor.brush.fixture_material_preset = ""
            self._sync_brush_widgets()
            self._paint_btn.set_active(True)
            self._set_hud_message(f"Brush cabinet {fx_col} / top {ct_col}")

        return _cb

    def _on_brush_material_changed(self, combo: Gtk.DropDown, _pspec: object) -> None:
        if self._updating_dropdowns:
            return
        idx = int(combo.get_selected())
        if 0 <= idx < len(self._brush_mat_ids):
            pid = self._brush_mat_ids[idx]
            self._editor.brush.fixture_material_preset = pid
            if pid:
                self._paint_btn.set_active(True)
                self._set_hud_message(f"Brush fixture PBR: {pid}")

    def _on_wall_color_entry(self, entry: Gtk.Entry) -> None:
        val = entry.get_text().strip()
        if val.startswith("#") and len(val) in (4, 7):
            self._editor.brush.wall_color = val
            self._set_hud_message(f"Brush wall color: {val}")

    def _on_brush_wall_changed(self, combo: Gtk.DropDown, _pspec: object) -> None:
        if self._updating_dropdowns:
            return
        idx = int(combo.get_selected())
        if 0 <= idx < len(WALL_FINISH_OPTIONS):
            self._editor.brush.wall_finish = WALL_FINISH_OPTIONS[idx]

    def _on_brush_wall_tile_changed(self, combo: Gtk.DropDown, _pspec: object) -> None:
        if self._updating_dropdowns:
            return
        idx = int(combo.get_selected())
        if 0 <= idx < len(_WALL_TILE_PATTERN_IDS):
            pat = _WALL_TILE_PATTERN_IDS[idx]
            self._editor.brush.wall_tile_pattern = pat
            if hasattr(self, "_brush_wall_tile_zone_combo"):
                self._brush_wall_tile_zone_combo.set_sensitive(pat != "none")

    def _on_brush_wall_tile_zone_changed(self, combo: Gtk.DropDown, _pspec: object) -> None:
        if self._updating_dropdowns:
            return
        idx = int(combo.get_selected())
        if 0 <= idx < len(_WALL_TILE_ZONE_IDS):
            self._editor.brush.wall_tile_zone = _WALL_TILE_ZONE_IDS[idx]

    def _on_brush_baseboard_changed(self, combo: Gtk.DropDown, _pspec: object) -> None:
        if self._updating_dropdowns:
            return
        idx = int(combo.get_selected())
        if 0 <= idx < len(_BASEBOARD_PROFILE_IDS):
            self._editor.brush.baseboard_profile = _BASEBOARD_PROFILE_IDS[idx]

    def _on_brush_crown_changed(self, combo: Gtk.DropDown, _pspec: object) -> None:
        if self._updating_dropdowns:
            return
        idx = int(combo.get_selected())
        if 0 <= idx < len(_CROWN_PROFILE_IDS):
            self._editor.brush.crown_molding = _CROWN_PROFILE_IDS[idx]

    def _on_brush_chair_rail_changed(self, combo: Gtk.DropDown, _pspec: object) -> None:
        if self._updating_dropdowns:
            return
        idx = int(combo.get_selected())
        if 0 <= idx < len(_CHAIR_RAIL_PROFILE_IDS):
            self._editor.brush.chair_rail = _CHAIR_RAIL_PROFILE_IDS[idx]

    def _on_brush_casing_changed(self, combo: Gtk.DropDown, _pspec: object) -> None:
        if self._updating_dropdowns:
            return
        idx = int(combo.get_selected())
        if 0 <= idx < len(_CASING_PROFILE_IDS):
            self._editor.brush.casing_profile = _CASING_PROFILE_IDS[idx]

    def _on_brush_floor_changed(self, combo: Gtk.DropDown, _pspec: object) -> None:
        if self._updating_dropdowns:
            return
        idx = int(combo.get_selected())
        if 0 <= idx < len(_FLOOR_PATTERN_IDS):
            self._editor.brush.floor_pattern = _FLOOR_PATTERN_IDS[idx]

    def _on_brush_ceiling_changed(self, combo: Gtk.DropDown, _pspec: object) -> None:
        if self._updating_dropdowns:
            return
        idx = int(combo.get_selected())
        if 0 <= idx < len(_CEILING_PATTERN_IDS):
            self._editor.brush.ceiling_pattern = _CEILING_PATTERN_IDS[idx]

    def _on_brush_roof_changed(self, combo: Gtk.DropDown, _pspec: object) -> None:
        if self._updating_dropdowns:
            return
        idx = int(combo.get_selected())
        if 0 <= idx < len(ROOF_MATERIAL_OPTIONS):
            self._editor.brush.roof_material = ROOF_MATERIAL_OPTIONS[idx]

    def _sync_brush_widgets(self) -> None:
        self._updating_dropdowns = True
        try:
            brush = self._editor.brush
            if brush.wall_finish in WALL_FINISH_OPTIONS:
                self._brush_wall_combo.set_selected(
                    WALL_FINISH_OPTIONS.index(brush.wall_finish)
                )
            if hasattr(self, "_brush_wall_tile_combo"):
                if brush.wall_tile_pattern in _WALL_TILE_PATTERN_IDS:
                    self._brush_wall_tile_combo.set_selected(
                        _WALL_TILE_PATTERN_IDS.index(brush.wall_tile_pattern)
                    )
            if hasattr(self, "_brush_wall_tile_zone_combo"):
                if brush.wall_tile_zone in _WALL_TILE_ZONE_IDS:
                    self._brush_wall_tile_zone_combo.set_selected(
                        _WALL_TILE_ZONE_IDS.index(brush.wall_tile_zone)
                    )
                    self._brush_wall_tile_zone_combo.set_sensitive(
                        brush.wall_tile_pattern != "none"
                    )
            self._wall_color_entry.set_text(brush.wall_color)
            if hasattr(self, "_brush_baseboard_combo"):
                if brush.baseboard_profile in _BASEBOARD_PROFILE_IDS:
                    self._brush_baseboard_combo.set_selected(
                        _BASEBOARD_PROFILE_IDS.index(brush.baseboard_profile)
                    )
            if hasattr(self, "_brush_crown_combo"):
                if brush.crown_molding in _CROWN_PROFILE_IDS:
                    self._brush_crown_combo.set_selected(
                        _CROWN_PROFILE_IDS.index(brush.crown_molding)
                    )
            if hasattr(self, "_brush_chair_rail_combo"):
                if brush.chair_rail in _CHAIR_RAIL_PROFILE_IDS:
                    self._brush_chair_rail_combo.set_selected(
                        _CHAIR_RAIL_PROFILE_IDS.index(brush.chair_rail)
                    )
            if hasattr(self, "_brush_casing_combo"):
                if brush.casing_profile in _CASING_PROFILE_IDS:
                    self._brush_casing_combo.set_selected(
                        _CASING_PROFILE_IDS.index(brush.casing_profile)
                    )
            if brush.floor_pattern in _FLOOR_PATTERN_IDS:
                self._brush_floor_combo.set_selected(
                    _FLOOR_PATTERN_IDS.index(brush.floor_pattern)
                )
            if (
                hasattr(self, "_brush_ceiling_combo")
                and brush.ceiling_pattern in _CEILING_PATTERN_IDS
            ):
                self._brush_ceiling_combo.set_selected(
                    _CEILING_PATTERN_IDS.index(brush.ceiling_pattern)
                )
            if brush.roof_material in ROOF_MATERIAL_OPTIONS:
                self._brush_roof_combo.set_selected(
                    ROOF_MATERIAL_OPTIONS.index(brush.roof_material)
                )
            if hasattr(self, "_brush_mat_combo"):
                pid = brush.fixture_material_preset
                if pid in self._brush_mat_ids:
                    self._brush_mat_combo.set_selected(self._brush_mat_ids.index(pid))
        finally:
            self._updating_dropdowns = False

    def _trigger_export_glb(self) -> None:
        if self._on_export_glb is not None:
            self._on_export_glb()

    def _trigger_export_obj(self) -> None:
        if self._on_export_obj is not None:
            self._on_export_obj()

    def _ensure_session(self) -> native_3d.NativeSceneSessionProtocol | None:
        if not native_3d.is_native_3d_available():
            return None
        if self._session is None:
            self._session = native_3d.create_native_session()
            self._registered_textures.clear()
            self._registered_asset_roots.clear()
            user_dir = Path(get_config_dir()) / "assets_3d" / "user"
            if user_dir.is_dir():
                self._registered_asset_roots.add(str(user_dir))
            self._sync_render_polish_to_session(self._session)
        return self._session

    def _read_configured_render_quality(self) -> str:
        """Read ``RENDER_QUALITY_3D`` from canvas config or global user settings."""
        cfg_obj = getattr(self._canvas, "config", None)
        raw: object = None
        if isinstance(cfg_obj, dict) and "RENDER_QUALITY_3D" in cfg_obj:
            raw = cfg_obj.get("RENDER_QUALITY_3D")
        elif cfg_obj is not None and hasattr(cfg_obj, "RENDER_QUALITY_3D"):
            raw = getattr(cfg_obj, "RENDER_QUALITY_3D")
        else:
            raw = load_config().get("RENDER_QUALITY_3D", "studio")
        return _normalize_render_quality(raw)

    def _sync_render_polish_to_session(
        self, session: native_3d.NativeSceneSessionProtocol
    ) -> None:
        """Push active quality, tone mapping, exposure, crease ink, and 2-point state."""
        set_quality = getattr(session, "set_render_quality", None)
        if callable(set_quality):
            try:
                set_quality(self._render_quality)
            except (ValueError, RuntimeError):
                pass
        set_ev = getattr(session, "set_exposure_ev", None)
        if callable(set_ev):
            set_ev(float(self._lighting_exposure_ev))
        set_mapper = getattr(session, "set_tone_mapper", None)
        if callable(set_mapper):
            try:
                set_mapper(self._lighting_tone_mapper)
            except (ValueError, RuntimeError):
                pass
        set_crease = getattr(session, "set_crease_strength", None)
        if callable(set_crease):
            set_crease(float(self._crease_strength))
        set_two_point = getattr(session, "set_two_point_perspective", None)
        if callable(set_two_point):
            set_two_point(bool(self._two_point_perspective))

    def register_user_asset_roots(self, *, force: bool = False) -> None:
        """Register enabled `.esk-pack`, user-imported, and `.esk`-embedded fixture roots."""
        from ..asset_packs import enabled_pack_dirs

        session = self._ensure_session()
        if session is None:
            return
        if force:
            self._registered_asset_roots.clear()
            bundled_dir = Path(__file__).resolve().parent.parent / "assets_3d"
            if bundled_dir.is_dir():
                session.set_asset_root(str(bundled_dir))
                self._registered_asset_roots.add(str(bundled_dir))
        for pack_dir in enabled_pack_dirs():
            pack_str = str(pack_dir)
            if pack_str not in self._registered_asset_roots:
                session.add_asset_root(pack_str)
                self._registered_asset_roots.add(pack_str)
        user_dir = Path(get_config_dir()) / "assets_3d" / "user"
        if user_dir.is_dir():
            user_str = str(user_dir)
            if user_str not in self._registered_asset_roots:
                session.add_asset_root(user_str)
                self._registered_asset_roots.add(user_str)
        esk_dir = str(getattr(self._canvas, "_esk_user_fixtures_dir", "") or "").strip()
        if esk_dir and Path(esk_dir).is_dir() and esk_dir not in self._registered_asset_roots:
            session.add_asset_root(esk_dir)
            self._registered_asset_roots.add(esk_dir)
            self._registered_asset_roots.add(esk_dir)

    def _sync_scene_textures(
        self, session: native_3d.NativeSceneSessionProtocol
    ) -> None:
        """Upload RGBA8 pixel payloads for any textures referenced by fixture materials."""
        native_3d.register_canvas_textures(self._canvas, session, self._registered_textures)

    def reset_for_new_project(
        self, view_state: dict[str, object] | None = None
    ) -> None:
        """Reset 3D viewport session, camera, and dollhouse state for a newly loaded plan."""
        self._last_ir = None
        self._registered_textures.clear()
        self._registered_asset_roots.clear()
        self._pending_fit_camera = True
        self._pending_view_state = (
            dict(view_state) if isinstance(view_state, dict) and view_state else {}
        )
        self._updating_dropdowns = True
        try:
            self._level_combo.set_selected(0)
            self._view_combo.set_selected(0)
            self._auto_hide_btn.set_active(True)
        finally:
            self._updating_dropdowns = False

        if self._session is not None:
            self._session.set_dollhouse_level(None)
            self._session.set_auto_hide_roofs(True)
            self._session.clear_section_plane()
        self._section_state = SectionCutState()
        self._sync_section_widgets_from_state()
        self.refresh_camera_bookmarks()
        self.mark_dirty()

    def mark_dirty(self) -> None:
        """Schedule a lazy sync from the 2D canvas whenever the 3D view is visible."""
        if self._syncing_from_3d or self._editor.active_drag is not None:
            return
        self._dirty = True
        if not self.get_visible():
            return
        if self._sync_source_id is None:
            self._sync_source_id = GLib.idle_add(self._on_idle_sync)

    def _on_idle_sync(self) -> bool:
        self._sync_source_id = None
        if self.get_visible() and self._dirty:
            self.sync_from_canvas()
        return False

    def sync_selection_from_canvas(self) -> None:
        """Synchronize 2D ``canvas.selected_items`` highlight to the 3D renderer."""
        session = self._session
        if session is None:
            return
        ids = selected_entity_ids_from_canvas(self._canvas)
        session.set_selected_entities(ids)
        self._queue_render()

    def ensure_synced_for_display(self) -> None:
        """Sync lazily when dirty/unloaded, or just redraw immediately if already up to date."""
        if self._dirty or self._last_ir is None:
            self.mark_dirty()
            return
        self._queue_render()

    def _cancel_pending_sync(self) -> None:
        if self._sync_source_id is not None:
            GLib.source_remove(self._sync_source_id)
            self._sync_source_id = None

    def _sync_scene_to_session(
        self,
        session: native_3d.NativeSceneSessionProtocol | None,
        *,
        apply_pending_camera: bool = True,
    ) -> None:
        self._cancel_pending_sync()
        base_ir = build_scene_ir_from_canvas(self._canvas)
        self._dirty = False
        self._refresh_hud_lists(base_ir)
        self._update_compass_sun_label()
        self.refresh_camera_bookmarks()
        if self._framing_provider is not None:
            self._sync_framing_type_dropdown()

        if session is None:
            self._last_ir = base_ir
            return
        self.register_user_asset_roots()
        self._sync_scene_textures(session)

        if self._framing_enabled and self._framing_provider is not None:
            curr = self._build_framing_display_scene(base_ir, session)
        else:
            session.set_ghost_shell(False)
            curr = base_ir

        prev = self._last_ir
        self._last_ir = curr
        force_reload = self._framing_scene_needs_reload
        self._framing_scene_needs_reload = False

        if prev is None or force_reload:
            session.load_scene(curr.to_json())
            if apply_pending_camera and prev is None and self._pending_fit_camera:
                session.set_camera_preset("iso")
                self._pending_fit_camera = False
            if apply_pending_camera and prev is None and self._pending_view_state:
                pending = dict(self._pending_view_state)
                self._pending_view_state = {}
                self.apply_view_state(pending)
        else:
            delta = diff_scene_ir(prev, curr)
            session.upsert_entities(delta.to_json())
        session.set_selected_entities(selected_entity_ids_from_canvas(self._canvas))

    def sync_from_canvas(self) -> None:
        """Rebuild ``SceneIR`` from canvas, push incremental delta to Rust, and redraw."""
        session = self._ensure_session()
        self._sync_scene_to_session(session, apply_pending_camera=True)
        self._queue_render()

    def _refresh_hud_lists(self, scene: SceneIR) -> None:
        self._updating_dropdowns = True
        prev_idx = int(self._level_combo.get_selected())
        prev_level_id = (
            self._level_ids[prev_idx]
            if 0 <= prev_idx < len(self._level_ids)
            else ""
        )
        try:
            level_names = ["All Levels"] + [lvl.name for lvl in scene.levels]
            self._level_ids = [""] + [lvl.id for lvl in scene.levels]
            self._level_combo.set_model(Gtk.StringList.new(level_names))
            if prev_level_id and prev_level_id in self._level_ids:
                self._level_combo.set_selected(self._level_ids.index(prev_level_id))
            else:
                self._level_combo.set_selected(0)
                if self._session is not None:
                    self._session.set_dollhouse_level(None)

            level_z = {lvl.id: lvl.elevation_m for lvl in scene.levels}
            room_labels = ["Jump to Room..."]
            room_centers: list[tuple[float, float, float]] = [(0.0, 0.0, 0.0)]
            for r in scene.rooms:
                if not r.outer_m:
                    continue
                cx = sum(pt[0] for pt in r.outer_m) / len(r.outer_m)
                cy = sum(pt[1] for pt in r.outer_m) / len(r.outer_m)
                fz = level_z.get(r.level_id, r.z_top_m)
                room_labels.append(r.name or r.id)
                room_centers.append((cx, cy, fz))
            self._room_centers = room_centers
            self._room_combo.set_model(Gtk.StringList.new(room_labels))
        finally:
            self._updating_dropdowns = False

    def _on_gl_realize(self, area: Gtk.GLArea) -> None:
        if self._software_mode:
            return
        area.make_current()
        err = area.get_error()
        if err is not None:
            if self._activate_software_fallback(str(err)):
                return
            msg = f"OpenGL 3.3 context unavailable: {err}"
            if sys.platform == "win32":
                msg += (
                    "\n\nEnsure your GPU driver supports OpenGL 3.3+, or on VMs / Windows 11 "
                    "without hardware OpenGL install Microsoft's "
                    '"OpenCL, OpenGL, and Vulkan Compatibility Pack".'
                )
            elif sys.platform == "darwin":
                msg += (
                    "\n\nmacOS requires OpenGL 3.3 Core profile support from the active "
                    "display driver."
                )
            self._show_fallback(msg)
            return
        session = self._ensure_session()
        if session is None:
            return
        try:
            self._cancel_pending_sync()
            if self._last_ir is None or self._dirty:
                self._sync_scene_to_session(session, apply_pending_camera=False)
            scale = max(1, area.get_scale_factor())
            w = max(1, area.get_width() * scale)
            h = max(1, area.get_height() * scale)
            session.resize_gl(w, h)
            session.init_gl()
            if self._pending_fit_camera:
                session.set_camera_preset("iso")
                self._pending_fit_camera = False
            if self._pending_view_state:
                pending = dict(self._pending_view_state)
                self._pending_view_state = {}
                self.apply_view_state(pending)
            self._fallback_box.set_visible(False)
            self._gl_error = None
        except (OSError, RuntimeError, ValueError) as exc:
            session.destroy_gl()
            if self._activate_software_fallback(f"OpenGL initialization failed: {exc}"):
                return
            self._show_fallback(f"Failed to initialize 3D viewport: {exc}")

    def _on_gl_resize(self, _area: Gtk.GLArea, width: int, height: int) -> None:
        if self._software_mode:
            return
        session = self._session
        if session is not None and width > 0 and height > 0:
            session.resize_gl(width, height)

    def _on_gl_render(self, _area: Gtk.GLArea, _context: Gdk.GLContext) -> bool:
        if self._software_mode or self._gl_error is not None:
            return False
        session = self._session
        if session is None:
            return False
        try:
            session.render_gl()
            return True
        except (OSError, RuntimeError, ValueError) as exc:
            if self._activate_software_fallback(f"3D render error: {exc}"):
                return False
            self._show_fallback(f"3D render error: {exc}")
            return False

    def _on_gl_unrealize(self, area: Gtk.GLArea) -> None:
        session = self._session
        if session is None:
            return
        area.make_current()
        if area.get_error() is None:
            session.destroy_gl()

    def _on_sw_resize(self, _area: Gtk.DrawingArea, width: int, height: int) -> None:
        session = self._session
        if session is not None and width > 0 and height > 0:
            session.resize_gl(width, height)
        self._sw_frame_dirty = True

    def _on_sw_draw(
        self,
        _area: Gtk.DrawingArea,
        cr: cairo.Context,
        width: int,
        height: int,
    ) -> None:
        if width <= 0 or height <= 0:
            return
        session = self._session
        if session is None:
            return

        if self._sw_interactive:
            scale = 0.6
            max_dim = 800
            shadows = False
        else:
            scale = 1.0
            max_dim = 1600
            shadows = True

        target_w = max(1, int(round(width * scale)))
        target_h = max(1, int(round(height * scale)))
        longest = max(target_w, target_h)
        if longest > max_dim:
            clamp_ratio = max_dim / float(longest)
            target_w = max(1, int(round(target_w * clamp_ratio)))
            target_h = max(1, int(round(target_h * clamp_ratio)))

        need_render = any((
            self._sw_frame_dirty,
            self._sw_surface is None,
            self._sw_surface_size != (target_w, target_h),
        ))
        if need_render:
            session.resize_gl(width, height)
            rgba = session.render_software_rgba(target_w, target_h, shadows=shadows)
            arr = np.frombuffer(rgba, dtype=np.uint8).reshape((target_h, target_w, 4))
            bgra = np.empty((target_h, target_w, 4), dtype=np.uint8)
            if sys.byteorder == "little":
                bgra[:, :, 0] = arr[:, :, 2]
                bgra[:, :, 1] = arr[:, :, 1]
                bgra[:, :, 2] = arr[:, :, 0]
                bgra[:, :, 3] = 255
            else:
                bgra[:, :, 0] = 255
                bgra[:, :, 1] = arr[:, :, 0]
                bgra[:, :, 2] = arr[:, :, 1]
                bgra[:, :, 3] = arr[:, :, 2]
            surface = cairo.ImageSurface.create_for_data(
                bgra, cairo.FORMAT_ARGB32, target_w, target_h, target_w * 4
            )
            self._sw_surface_buf = bgra
            self._sw_surface = surface
            self._sw_surface_size = (target_w, target_h)
            self._sw_frame_dirty = False

        surface = self._sw_surface
        if surface is None:
            return
        rw, rh = self._sw_surface_size
        cr.save()
        try:
            if rw != width or rh != height:
                cr.scale(width / float(rw), height / float(rh))
            cr.set_source_surface(surface, 0.0, 0.0)
            if rw != width or rh != height:
                cr.get_source().set_filter(cairo.FILTER_BILINEAR)
            cr.paint()
        finally:
            cr.restore()

    def _pick_at_widget_xy(
        self, x: float, y: float
    ) -> tuple[native_3d.PickHit | None, tuple[float, float, float], tuple[float, float, float]]:
        session = self._session
        if session is None:
            return (None, (0.0, 0.0, 0.0), (0.0, 0.0, -1.0))
        surface = self._active_surface()
        ndc_x, ndc_y = ndc_from_widget_xy(
            x, y, float(surface.get_width()), float(surface.get_height())
        )
        origin, direction = session.screen_ray(ndc_x, ndc_y)
        raw_hit = session.pick_screen(ndc_x, ndc_y)
        return (native_3d.parse_pick_hit(raw_hit), origin, direction)

    def _apply_action_result(self, result: EditActionResult) -> None:
        session = self._session
        if result.hud_message:
            self._set_hud_message(result.hud_message)
        if result.brush_sampled:
            self._sync_brush_widgets()
        if session is None:
            return
        if result.selected_ids is not None:
            session.set_selected_entities(result.selected_ids)
        if result.clear_preview:
            session.clear_transform_preview()
        elif result.preview_transform is not None:
            ent_id, pivot_m, delta_m, drot_rad = result.preview_transform
            session.set_transform_preview(ent_id, pivot_m, delta_m, drot_rad)
        if result.needs_mesh_sync:
            self._syncing_from_3d = True
            try:
                self.sync_from_canvas()
            finally:
                self._syncing_from_3d = False
            return
        if result.needs_render:
            self._queue_render()

    def _on_pointer_motion(
        self, _ctrl: Gtk.EventControllerMotion, x: float, y: float
    ) -> None:
        session = self._session
        if session is None or self._drag_button != 0 or self._walk_btn.get_active():
            return
        hovered_handle = self._hit_test_section_handle(x, y)
        if hovered_handle != self._section_handle_hovered:
            self._section_handle_hovered = hovered_handle
            self._section_overlay.queue_draw()
        if hovered_handle:
            if self._last_hover_key is not None:
                self._last_hover_key = None
                session.set_hovered_entity(None, None, False)
                self._queue_render()
            return
        hit, _orig, _dir = self._pick_at_widget_xy(x, y)
        if hit is None:
            hover_key: tuple[str, str, bool] | None = None
        else:
            hover_key = (hit.entity_id, hit.sub_part, self._editor.tool == "paint")
        if hover_key != self._last_hover_key:
            self._last_hover_key = hover_key
            if hover_key is None:
                session.set_hovered_entity(None, None, False)
            else:
                session.set_hovered_entity(hover_key[0], hover_key[1], hover_key[2])
            self._queue_render()

    def _on_pointer_leave(self, _ctrl: Gtk.EventControllerMotion) -> None:
        if self._last_hover_key is not None and self._session is not None:
            self._last_hover_key = None
            self._session.set_hovered_entity(None, None, False)
            self._queue_render()

    def _on_drag_begin(self, gesture: Gtk.GestureDrag, x: float, y: float) -> None:
        self._close_hud_panel()
        self._active_surface().grab_focus()
        self._drag_last_x = 0.0
        self._drag_last_y = 0.0
        self._drag_start_x = x
        self._drag_start_y = y
        self._drag_max_px = 0.0
        self._drag_button = int(gesture.get_current_button())
        self._drag_editing = False

        if self._drag_button != 1 or self._walk_btn.get_active():
            return
        if self._session is not None and self._hit_test_section_handle(x, y):
            self._dragging_section_handle = True
            self._drag_editing = False
            bmin, bmax = self._session.scene_bounds()
            _quad, center, _tip = section_plane_quad_and_handle(
                self._section_state, bmin, bmax
            )
            self._section_drag_origin_m = center
            self._section_overlay.queue_draw()
            return
        if self._last_ir is None or self._session is None:
            return
        if self._editor.tool != "select":
            return

        state = gesture.get_current_event_state()
        shift = bool(state & Gdk.ModifierType.SHIFT_MASK)
        alt = bool(state & Gdk.ModifierType.ALT_MASK)
        hit, origin, direction = self._pick_at_widget_xy(x, y)
        if hit is not None and hit.entity_id.startswith("fm:"):
            self._drag_editing = False
            return
        res = self._editor.begin_drag(
            self._canvas,
            hit,
            origin,
            direction,
            self._last_ir.plan_center_in,
            shift=shift,
            alt=alt,
        )
        self._drag_editing = res.handled
        self._apply_action_result(res)

    def _on_drag_update(
        self, gesture: Gtk.GestureDrag, offset_x: float, offset_y: float
    ) -> None:
        dx = offset_x - self._drag_last_x
        dy = offset_y - self._drag_last_y
        self._drag_last_x = offset_x
        self._drag_last_y = offset_y
        self._drag_max_px = max(self._drag_max_px, math.hypot(offset_x, offset_y))

        session = self._session
        if session is None:
            return

        state = gesture.get_current_event_state()
        is_shift = bool(state & Gdk.ModifierType.SHIFT_MASK)

        if self._dragging_section_handle and self._section_state.enabled:
            surface = self._active_surface()
            ndc_x, ndc_y = ndc_from_widget_xy(
                self._drag_start_x + offset_x,
                self._drag_start_y + offset_y,
                float(surface.get_width()),
                float(surface.get_height()),
            )
            origin, direction = session.screen_ray(ndc_x, ndc_y)
            normal = self._section_state.normal_vector()
            new_off = ray_drag_offset_m(
                origin, direction, self._section_drag_origin_m, normal
            )
            if new_off is not None:
                bmin, bmax = session.scene_bounds()
                lo, hi = bounds_offset_range(normal, bmin, bmax)
                self._section_state.offset_m = max(lo, min(hi, new_off))
                self._apply_section_plane_to_session()
                self._sync_section_widgets_from_state()
                self._set_hud_message(
                    f"Section cut: {format_length_compact(self._section_state.offset_m * _M_TO_IN, imperial_decimals=1)}"
                )
            return

        if self._drag_editing and self._last_ir is not None:
            surface = self._active_surface()
            ndc_x, ndc_y = ndc_from_widget_xy(
                self._drag_start_x + offset_x,
                self._drag_start_y + offset_y,
                float(surface.get_width()),
                float(surface.get_height()),
            )
            origin, direction = session.screen_ray(ndc_x, ndc_y)
            res = self._editor.update_drag(
                self._canvas,
                origin,
                direction,
                self._last_ir.plan_center_in,
                shift=is_shift,
            )
            self._apply_action_result(res)
            return

        if self._drag_button == 3 or (self._drag_button == 2 and is_shift):
            session.pan_drag(dx, dy)
        elif self._drag_button in (1, 2):
            session.orbit_drag(dx, dy)
        self._queue_render(interactive=True)

    def _on_drag_end(
        self, gesture: Gtk.GestureDrag, offset_x: float, offset_y: float
    ) -> None:
        self._drag_max_px = max(self._drag_max_px, math.hypot(offset_x, offset_y))
        btn = self._drag_button
        self._drag_button = 0

        if self._dragging_section_handle:
            self._dragging_section_handle = False
            self._section_overlay.queue_draw()
            self._set_hud_message("")
            return

        if self._drag_editing:
            self._drag_editing = False
            self._syncing_from_3d = True
            try:
                res = self._editor.end_drag(self._canvas)
            finally:
                self._syncing_from_3d = False
            self._apply_action_result(res)
            return

        if btn == 1 and not self._walk_btn.get_active() and self._drag_max_px < 5.0:
            state = gesture.get_current_event_state()
            shift = bool(state & Gdk.ModifierType.SHIFT_MASK)
            alt = bool(state & Gdk.ModifierType.ALT_MASK)
            hit, _origin, _dir = self._pick_at_widget_xy(
                self._drag_start_x + offset_x,
                self._drag_start_y + offset_y,
            )
            if hit is not None and hit.entity_id.startswith("fm:"):
                meta = self._framing_member_meta.get(hit.entity_id, {})
                lbl = meta.get("label") or hit.entity_id
                role = meta.get("role") or ""
                msg = f"Framing: {lbl} [{role}]" if role else f"Framing: {lbl}"
                self._set_hud_message(msg)
                if self._session is not None:
                    self._session.set_selected_entities([hit.entity_id])
                self._queue_render()
                return
            self._syncing_from_3d = True
            try:
                res = self._editor.handle_click(self._canvas, hit, shift=shift, alt=alt)
            finally:
                self._syncing_from_3d = False
            if res.commit_undo:
                res.needs_mesh_sync = True
            self._apply_action_result(res)

    def _on_scroll(
        self, ctrl: Gtk.EventControllerScroll, _dx: float, dy: float
    ) -> bool:
        session = self._session
        if session is None or not math.isfinite(dy) or dy == 0.0:
            return False
        steps = normalize_scroll_delta(
            dy, is_surface_unit=is_surface_scroll_unit(ctrl)
        )
        if steps == 0.0:
            return False
        session.zoom_scroll(-steps)
        self._queue_render(interactive=True)
        return True

    def _on_pinch_begin(
        self, _ctrl: Gtk.GestureZoom, _sequence: object = None
    ) -> None:
        self._pinch_last_scale = 1.0

    def _on_pinch_scale_changed(
        self, _ctrl: Gtk.GestureZoom, scale: float
    ) -> None:
        if not math.isfinite(scale) or scale <= 0.0:
            return
        prev_scale = self._pinch_last_scale
        if prev_scale is None or not math.isfinite(prev_scale) or prev_scale <= 0.0:
            prev_scale = 1.0
        factor = scale / prev_scale
        self._pinch_last_scale = scale
        delta = pinch_scale_to_3d_delta(factor)
        session = self._session
        if session is not None and delta != 0.0:
            session.zoom_scroll(delta)
            self._queue_render(interactive=True)

    def _on_pinch_end(
        self, _ctrl: Gtk.GestureZoom, _sequence: object = None
    ) -> None:
        self._pinch_last_scale = None

    def _on_key_pressed(
        self,
        _ctrl: Gtk.EventControllerKey,
        keyval: int,
        _keycode: int,
        state: Gdk.ModifierType,
    ) -> bool:
        if keyval == Gdk.KEY_Escape and self._hud_panel_frame.get_visible():
            self._close_hud_panel()
            return True
        session = self._session
        if session is None:
            return False
        ctrl_mask = (
            Gdk.ModifierType.CONTROL_MASK | Gdk.ModifierType.META_MASK | Gdk.ModifierType.SUPER_MASK
        )
        if state & ctrl_mask:
            return False
        is_shift = bool(state & Gdk.ModifierType.SHIFT_MASK)
        is_alt = bool(state & Gdk.ModifierType.ALT_MASK)

        if keyval == Gdk.KEY_Escape:
            if self._editor.active_drag is not None:
                self._drag_editing = False
                res = self._editor.cancel_drag(self._canvas)
                self._apply_action_result(res)
                return True
            ids = select_from_hit(self._canvas, None, extend=False)
            session.set_selected_entities(ids)
            self._set_hud_message("")
            self._queue_render()
            return True

        if not self._walk_btn.get_active():
            if keyval in (Gdk.KEY_v, Gdk.KEY_V):
                self._select_btn.set_active(True)
                return True
            if keyval in (Gdk.KEY_o, Gdk.KEY_O):
                self._orbit_btn.set_active(True)
                return True
            if keyval in (Gdk.KEY_b, Gdk.KEY_B):
                self._paint_btn.set_active(True)
                return True
            if keyval in (Gdk.KEY_r, Gdk.KEY_R):
                step = 1.0 if is_alt else (-15.0 if is_shift else 15.0)
                self._syncing_from_3d = True
                try:
                    res = self._editor.rotate_selected_fixture(self._canvas, step)
                finally:
                    self._syncing_from_3d = False
                if res.handled or res.hud_message:
                    self._apply_action_result(res)
                    return True

        step = 0.45 if is_shift else 0.18
        moved = False
        if keyval in (Gdk.KEY_w, Gdk.KEY_W, Gdk.KEY_Up):
            session.walk_move(step, 0.0, 0.0)
            moved = True
        elif keyval in (Gdk.KEY_s, Gdk.KEY_S, Gdk.KEY_Down):
            session.walk_move(-step, 0.0, 0.0)
            moved = True
        elif keyval in (Gdk.KEY_a, Gdk.KEY_A, Gdk.KEY_Left):
            session.walk_move(0.0, -step, 0.0)
            moved = True
        elif keyval in (Gdk.KEY_d, Gdk.KEY_D, Gdk.KEY_Right):
            session.walk_move(0.0, step, 0.0)
            moved = True
        elif keyval in (Gdk.KEY_e, Gdk.KEY_E):
            session.walk_move(0.0, 0.0, step * 0.7)
            moved = True
        elif keyval in (Gdk.KEY_q, Gdk.KEY_Q):
            session.walk_move(0.0, 0.0, -step * 0.7)
            moved = True
        if moved:
            self._queue_render(interactive=True)
        return moved

    def _on_mode_toggled(self, btn: Gtk.ToggleButton) -> None:
        if not btn.get_active():
            return
        if self._walk_btn.get_active():
            cam_mode = "walkthrough"
            self._editor.set_tool("orbit")
            self._set_hud_message("Walkthrough: WASD move, Drag look")
        elif self._paint_btn.get_active():
            cam_mode = "orbit"
            self._editor.set_tool("paint")
            self._set_hud_message(
                f"Paint: {self._editor.brush.wall_finish} (Shift: Room | Alt: Sample)"
            )
        elif self._orbit_btn.get_active():
            cam_mode = "orbit"
            self._editor.set_tool("orbit")
            self._set_hud_message("Orbit mode: Left-drag orbits")
        else:
            cam_mode = "orbit"
            self._editor.set_tool("select")
            self._set_hud_message("Select / Edit mode (Right-drag orbits)")

        session = self._session
        if session is not None:
            session.set_camera_mode(cam_mode)
            self._queue_render()

    def _on_view_preset_changed(
        self, combo: Gtk.DropDown, _pspec: object
    ) -> None:
        if self._updating_dropdowns or self._session is None:
            return
        presets = ["iso", "top", "front", "back", "left", "right"]
        idx = int(combo.get_selected())
        if 0 <= idx < len(presets):
            if self._walk_btn.get_active():
                self._select_btn.set_active(True)
            self._session.set_camera_preset(presets[idx])
            self._queue_render()

    def _on_fit_clicked(self, _btn: Gtk.Button) -> None:
        if self._session is None:
            return
        if self._walk_btn.get_active():
            self._select_btn.set_active(True)
        self._session.fit_scene()
        self._queue_render()

    def _on_room_jump_changed(
        self, combo: Gtk.DropDown, _pspec: object
    ) -> None:
        if self._updating_dropdowns or self._session is None:
            return
        idx = int(combo.get_selected())
        if 1 <= idx < len(self._room_centers):
            cx, cy, fz = self._room_centers[idx]
            self._walk_btn.set_active(True)
            self._session.jump_to_room(cx, cy, fz)
            self._queue_render()

    def _on_level_changed(
        self, combo: Gtk.DropDown, _pspec: object
    ) -> None:
        if self._updating_dropdowns or self._session is None:
            return
        idx = int(combo.get_selected())
        if 0 <= idx < len(self._level_ids):
            lvl_id = self._level_ids[idx] or None
            self._session.set_dollhouse_level(lvl_id)
            self._queue_render()

    def _on_auto_hide_toggled(self, btn: Gtk.ToggleButton | Gtk.CheckButton) -> None:
        if self._session is not None:
            self._session.set_auto_hide_roofs(btn.get_active())
            self._queue_render()

    def _on_style_changed(
        self, combo: Gtk.DropDown, _pspec: object
    ) -> None:
        if self._updating_dropdowns or self._session is None:
            return
        styles = ["textured", "clay", "sketch", "xray"]
        idx = int(combo.get_selected())
        if 0 <= idx < len(styles):
            self._session.set_render_style(styles[idx])
            self._queue_render()

    def _on_ssao_toggled(self, btn: Gtk.ToggleButton | Gtk.CheckButton) -> None:
        if self._session is not None:
            self._session.set_ssao_enabled(btn.get_active())
            self._queue_render()

    def _on_ground_plane_toggled(
        self, btn: Gtk.ToggleButton | Gtk.CheckButton
    ) -> None:
        if self._session is not None:
            self._session.set_ground_plane_enabled(btn.get_active())
            self._queue_render()

    def _on_quality_changed(
        self, combo: Gtk.DropDown, _pspec: object
    ) -> None:
        if self._updating_dropdowns:
            return
        idx = int(combo.get_selected())
        if 0 <= idx < len(_RENDER_QUALITY_IDS):
            self.set_render_quality(_RENDER_QUALITY_IDS[idx], persist=True)

    def _on_exposure_changed(self, scale: Gtk.Scale) -> None:
        val = max(-2.5, min(2.5, float(scale.get_value())))
        if hasattr(self, "_exposure_label"):
            self._exposure_label.set_text(f"{val:+.1f} EV")
        if self._updating_dropdowns:
            return
        self._lighting_exposure_ev = val
        if self._session is not None:
            set_ev = getattr(self._session, "set_exposure_ev", None)
            if callable(set_ev):
                set_ev(val)
            self._queue_render()
        self._notify_lighting_changed()

    def _on_crease_changed(self, scale: Gtk.Scale) -> None:
        pct = max(0.0, min(100.0, float(scale.get_value())))
        if hasattr(self, "_crease_label"):
            self._crease_label.set_text(f"{int(round(pct))}%")
        if self._updating_dropdowns:
            return
        self._crease_strength = pct / 100.0
        if self._session is not None:
            set_crease = getattr(self._session, "set_crease_strength", None)
            if callable(set_crease):
                set_crease(self._crease_strength)
            self._queue_render()

    def _on_two_point_toggled(self, btn: Gtk.CheckButton) -> None:
        if self._updating_dropdowns:
            return
        self._two_point_perspective = bool(btn.get_active())
        if self._session is not None:
            set_two_point = getattr(self._session, "set_two_point_perspective", None)
            if callable(set_two_point):
                set_two_point(self._two_point_perspective)
            self._queue_render()

    def _on_sun_changed(self, scale: Gtk.Scale) -> None:
        val = float(scale.get_value())
        if hasattr(self, "_sun_time_label"):
            self._sun_time_label.set_text(self._format_sun_time(val))
        if not self._updating_dropdowns:
            self._active_lighting_preset_id = ""
            self._sun_angles_override = None
            if (
                hasattr(self, "_lighting_preset_combo")
                and int(self._lighting_preset_combo.get_selected()) != 0
            ):
                self._updating_dropdowns = True
                try:
                    self._lighting_preset_combo.set_selected(0)
                finally:
                    self._updating_dropdowns = False
        self._update_compass_sun_label()
        if self._session is not None:
            self._session.set_time_of_day(val)
            self._queue_render()
        if not self._updating_dropdowns:
            self._notify_lighting_changed()

    def _canvas_north_angle_deg(self) -> float:
        raw = getattr(self._canvas, "north_angle", 0.0)
        try:
            return float(raw or 0.0) % 360.0
        except (TypeError, ValueError):
            return 0.0

    def _update_compass_sun_label(self) -> None:
        if not hasattr(self, "_compass_sun_label"):
            return
        north = self._canvas_north_angle_deg()
        if self._sun_angles_override is not None:
            az, el = self._sun_angles_override
            bearing = (az + north) % 360.0
            self._compass_sun_label.set_text(
                f"Compass North: {north:.0f}° • Sun {bearing:.0f}° / {el:.0f}° elev"
            )
        else:
            hour = float(self._sun_scale.get_value()) if hasattr(self, "_sun_scale") else 13.5
            self._compass_sun_label.set_text(
                f"Compass North: {north:.0f}° • Time {self._format_sun_time(hour)}"
            )

    def _notify_lighting_changed(self) -> None:
        cb = self._on_lighting_changed
        if callable(cb):
            cb(self.get_lighting_state())

    def _sync_lighting_session(self) -> None:
        session = self._session
        if session is None:
            return
        set_turb = getattr(session, "set_sky_turbidity", None)
        if callable(set_turb):
            set_turb(self._sky_turbidity)
        set_angles = getattr(session, "set_sun_angles", None)
        if self._sun_angles_override is not None and callable(set_angles):
            az, el = self._sun_angles_override
            set_angles(az, el)
        else:
            if callable(set_angles):
                set_angles(None, None)
            session.set_time_of_day(float(self._sun_scale.get_value()))
        self._sync_render_polish_to_session(session)
        self._queue_render()

    def _find_lighting_preset_index(self, preset_id: str) -> int:
        for idx, preset in enumerate(self._lighting_presets):
            if str(getattr(preset, "preset_id", "")) == preset_id:
                return idx + 1
        return 0

    def set_lighting_provider(self, provider: object | None) -> None:
        """Attach or detach the plugin-supplied sun/lighting preset provider."""
        self._lighting_provider = provider
        self._lighting_presets = list(getattr(provider, "presets", ()) or ())
        if hasattr(self, "_lighting_preset_combo"):
            labels = ["Custom (Sun Slider)"] + [
                str(getattr(p, "label", "")) for p in self._lighting_presets
            ]
            self._updating_dropdowns = True
            try:
                self._lighting_preset_combo.set_model(Gtk.StringList.new(labels))
                idx = (
                    self._find_lighting_preset_index(self._active_lighting_preset_id)
                    if self._active_lighting_preset_id
                    else 0
                )
                self._lighting_preset_combo.set_selected(idx)
                if idx == 0:
                    self._active_lighting_preset_id = ""
                    self._sun_angles_override = None
                self._lighting_preset_row.set_visible(bool(self._lighting_presets))
            finally:
                self._updating_dropdowns = False
        self._update_compass_sun_label()
        self._sync_lighting_session()

    def set_on_lighting_changed(
        self,
        callback: Callable[[dict[str, object]], None] | None,
    ) -> None:
        """Register a listener invoked whenever Display HUD sun/lighting state changes."""
        self._on_lighting_changed = callback

    def get_lighting_state(self) -> dict[str, object]:
        """Return active sun/lighting state synced with project compass north."""
        az: float | None = None
        el: float | None = None
        if self._sun_angles_override is not None:
            az, el = self._sun_angles_override
        return {
            "lighting_preset_id": self._active_lighting_preset_id,
            "time_of_day": float(self._sun_scale.get_value()),
            "sun_azimuth_deg": az,
            "sun_elevation_deg": el,
            "sky_turbidity": float(self._sky_turbidity),
            "exposure_ev": float(self._lighting_exposure_ev),
            "tone_mapper": self._lighting_tone_mapper,
            "north_angle_deg": self._canvas_north_angle_deg(),
        }

    def apply_lighting_preset(
        self,
        preset_id: str,
        *,
        check_access: bool = False,
    ) -> bool:
        """Select a lighting preset by ID (or ``""`` for Custom) and sync live 3D."""
        target = str(preset_id or "")
        if not target:
            self._active_lighting_preset_id = ""
            self._sun_angles_override = None
            self._sky_turbidity = 2.5
            self._lighting_exposure_ev = 0.0
            self._lighting_tone_mapper = "aces"
            if hasattr(self, "_lighting_preset_combo"):
                self._updating_dropdowns = True
                try:
                    self._lighting_preset_combo.set_selected(0)
                finally:
                    self._updating_dropdowns = False
            self._update_compass_sun_label()
            self._sync_lighting_session()
            self._notify_lighting_changed()
            return True

        idx = self._find_lighting_preset_index(target)
        if idx <= 0:
            return False
        provider = self._lighting_provider
        if check_access and provider is not None:
            check_fn = getattr(provider, "check_access", None)
            if callable(check_fn) and not bool(check_fn()):
                return False

        preset = self._lighting_presets[idx - 1]
        hour = max(
            _SUN_TIME_MIN_HOUR,
            min(_SUN_TIME_MAX_HOUR, float(getattr(preset, "time_of_day_hour", 13.5))),
        )
        raw_az = getattr(preset, "sun_azimuth_deg", None)
        raw_el = getattr(preset, "sun_elevation_deg", None)
        if isinstance(raw_az, (int, float)) and isinstance(raw_el, (int, float)):
            self._sun_angles_override = (float(raw_az) % 360.0, max(-89.9, min(89.9, float(raw_el))))
        else:
            self._sun_angles_override = None
        self._active_lighting_preset_id = target
        self._sky_turbidity = max(1.7, min(10.0, float(getattr(preset, "sky_turbidity", 2.5))))
        self._lighting_exposure_ev = float(getattr(preset, "exposure_ev", 0.0))
        self._lighting_tone_mapper = str(getattr(preset, "tone_mapper", "aces") or "aces")

        self._updating_dropdowns = True
        try:
            self._lighting_preset_combo.set_selected(idx)
            self._sun_scale.set_value(hour)
            if hasattr(self, "_sun_time_label"):
                self._sun_time_label.set_text(self._format_sun_time(hour))
            if hasattr(self, "_exposure_scale"):
                self._exposure_scale.set_value(
                    max(-2.5, min(2.5, self._lighting_exposure_ev))
                )
            if hasattr(self, "_exposure_label"):
                self._exposure_label.set_text(f"{self._lighting_exposure_ev:+.1f} EV")
        finally:
            self._updating_dropdowns = False

        self._update_compass_sun_label()
        self._sync_lighting_session()
        self._notify_lighting_changed()
        return True

    def set_lighting_custom(
        self,
        *,
        time_of_day: float | None = None,
        sun_azimuth_deg: float | None = None,
        sun_elevation_deg: float | None = None,
        sky_turbidity: float | None = None,
    ) -> None:
        """Apply custom sun parameters without matching a named preset."""
        self._active_lighting_preset_id = ""
        if sun_azimuth_deg is not None and sun_elevation_deg is not None:
            self._sun_angles_override = (
                float(sun_azimuth_deg) % 360.0,
                max(-89.9, min(89.9, float(sun_elevation_deg))),
            )
        elif time_of_day is not None:
            self._sun_angles_override = None
        if sky_turbidity is not None:
            self._sky_turbidity = max(1.7, min(10.0, float(sky_turbidity)))
        self._updating_dropdowns = True
        try:
            if hasattr(self, "_lighting_preset_combo"):
                self._lighting_preset_combo.set_selected(0)
            if time_of_day is not None:
                clamped = max(
                    _SUN_TIME_MIN_HOUR,
                    min(_SUN_TIME_MAX_HOUR, float(time_of_day)),
                )
                self._sun_scale.set_value(clamped)
                if hasattr(self, "_sun_time_label"):
                    self._sun_time_label.set_text(self._format_sun_time(clamped))
        finally:
            self._updating_dropdowns = False
        self._update_compass_sun_label()
        self._sync_lighting_session()
        self._notify_lighting_changed()

    def _on_lighting_preset_changed(
        self,
        combo: Gtk.DropDown,
        _pspec: object,
    ) -> None:
        if self._updating_dropdowns:
            return
        idx = int(combo.get_selected())
        if idx <= 0:
            self.apply_lighting_preset("", check_access=False)
            return
        if idx - 1 >= len(self._lighting_presets):
            return
        preset_id = str(getattr(self._lighting_presets[idx - 1], "preset_id", ""))
        ok = self.apply_lighting_preset(preset_id, check_access=True)
        if not ok:
            self._updating_dropdowns = True
            try:
                prev_idx = (
                    self._find_lighting_preset_index(self._active_lighting_preset_id)
                    if self._active_lighting_preset_id
                    else 0
                )
                combo.set_selected(prev_idx)
            finally:
                self._updating_dropdowns = False

    def set_camera_bookmark_provider(self, provider: object | None) -> None:
        """Attach or detach the plugin-supplied saved camera bookmark provider."""
        self._camera_bookmark_provider = provider
        if hasattr(self, "_saved_views_box"):
            self._saved_views_box.set_visible(True)
        if hasattr(self, "_render_all_views_btn"):
            has_batch = callable(getattr(provider, "on_render_all_views", None))
            self._render_all_views_btn.set_visible(has_batch)
        self.refresh_camera_bookmarks()

    def set_on_bookmarks_changed(self, callback: Callable[[], None] | None) -> None:
        """Register a listener invoked when saved camera bookmarks change."""
        self._on_bookmarks_changed = callback

    def _notify_bookmarks_changed(self) -> None:
        cb = self._on_bookmarks_changed
        if callable(cb):
            cb()

    def list_saved_camera_views(self) -> list[dict[str, object]]:
        """Return currently loaded saved 3D camera bookmarks for this project."""
        if not self._camera_bookmarks:
            self.refresh_camera_bookmarks()
        return [dict(item) for item in self._camera_bookmarks]

    def open_save_camera_view_prompt(self) -> None:
        """Open the Camera HUD panel and focus the bookmark name input."""
        if hasattr(self, "_camera_btn"):
            self._camera_btn.set_active(True)
        if hasattr(self, "_save_view_entry"):
            self._save_view_entry.grab_focus()

    def refresh_camera_bookmarks(self) -> None:
        """Reload saved camera bookmarks from the active provider or built-in store."""
        provider = self._camera_bookmark_provider
        if provider is None:
            self._camera_bookmarks = list_builtin_camera_bookmarks(self._canvas)
        else:
            list_fn = getattr(provider, "list_views", None)
            raw = list_fn(self._canvas) if callable(list_fn) else []
            self._camera_bookmarks = [
                dict(item) for item in (raw or ()) if isinstance(item, dict)
            ]

        if not hasattr(self, "_saved_views_combo"):
            return
        labels = ["Jump to Saved View..."] + [
            str(bm.get("name") or "Saved View") for bm in self._camera_bookmarks
        ]
        prev_idx = int(self._saved_views_combo.get_selected())
        self._updating_dropdowns = True
        try:
            self._saved_views_combo.set_model(Gtk.StringList.new(labels))
            if 1 <= prev_idx <= len(self._camera_bookmarks):
                self._saved_views_combo.set_selected(prev_idx)
            else:
                self._saved_views_combo.set_selected(0)
        finally:
            self._updating_dropdowns = False
        has_views = bool(self._camera_bookmarks)
        if hasattr(self, "_delete_view_btn"):
            self._delete_view_btn.set_sensitive(
                has_views and int(self._saved_views_combo.get_selected()) > 0
            )
        if hasattr(self, "_render_all_views_btn"):
            batch_cb = (
                getattr(provider, "on_render_all_views", None)
                if provider is not None
                else None
            )
            self._render_all_views_btn.set_sensitive(has_views and callable(batch_cb))

    def capture_camera_bookmark_payload(self) -> dict[str, object]:
        """Snapshot the active 3D camera, lighting, and dollhouse state for bookmarking."""
        import json

        session = self.prepare_native_session()
        get_cam = getattr(session, "get_camera_state_json", None)
        if callable(get_cam):
            cam_json = str(get_cam())
        else:
            cam_json = json.dumps({"mode": "orbit"})
        l_idx = int(self._level_combo.get_selected())
        level_id = (
            self._level_ids[l_idx]
            if 0 <= l_idx < len(self._level_ids)
            else ""
        )
        lighting = self.get_lighting_state()
        styles = ["textured", "clay", "sketch", "xray"]
        s_idx = int(self._style_combo.get_selected())
        return {
            "camera_state_json": cam_json,
            "render_style": styles[s_idx] if 0 <= s_idx < len(styles) else "textured",
            "lighting_preset_id": lighting.get("lighting_preset_id", ""),
            "time_of_day": lighting.get("time_of_day"),
            "sun_azimuth_deg": lighting.get("sun_azimuth_deg"),
            "sun_elevation_deg": lighting.get("sun_elevation_deg"),
            "sky_turbidity": lighting.get("sky_turbidity"),
            "dollhouse_level": level_id,
            "auto_hide_roofs": bool(self._auto_hide_btn.get_active()),
            "section_cut": self._section_state.to_dict(),
        }

    def apply_camera_bookmark_payload(self, payload: dict[str, object]) -> bool:
        """Restore a camera bookmark's pose, lighting, and dollhouse slice onto the 3D view."""
        import json

        cam_json = str(payload.get("camera_state_json") or "")
        if not cam_json:
            return False
        session = self.prepare_native_session()
        set_cam = getattr(session, "set_camera_state_json", None)
        if callable(set_cam):
            set_cam(cam_json)
        try:
            cam_data = json.loads(cam_json)
            mode = str(cam_data.get("mode", "orbit")).lower()
            if mode in ("walk", "walkthrough"):
                self._walk_btn.set_active(True)
            elif self._walk_btn.get_active():
                self._select_btn.set_active(True)
        except (ValueError, TypeError, AttributeError):
            pass

        preset_id = str(payload.get("lighting_preset_id") or "")
        if preset_id:
            self.apply_lighting_preset(preset_id, check_access=False)
        else:
            raw_az = payload.get("sun_azimuth_deg")
            raw_el = payload.get("sun_elevation_deg")
            raw_time = payload.get("time_of_day")
            raw_turb = payload.get("sky_turbidity")
            if (
                isinstance(raw_az, (int, float))
                and isinstance(raw_el, (int, float))
            ) or isinstance(raw_time, (int, float)):
                self.set_lighting_custom(
                    time_of_day=float(raw_time) if isinstance(raw_time, (int, float)) else None,
                    sun_azimuth_deg=float(raw_az) if isinstance(raw_az, (int, float)) else None,
                    sun_elevation_deg=float(raw_el) if isinstance(raw_el, (int, float)) else None,
                    sky_turbidity=float(raw_turb) if isinstance(raw_turb, (int, float)) else None,
                )

        if "auto_hide_roofs" in payload:
            self._auto_hide_btn.set_active(bool(payload["auto_hide_roofs"]))
        if "render_style" in payload:
            self.set_render_style(str(payload["render_style"] or "textured"))
        if "section_cut" in payload and isinstance(payload["section_cut"], dict):
            self._section_state = SectionCutState.from_dict(payload["section_cut"])
            self._apply_section_plane_to_session()
            self._sync_section_widgets_from_state()
        level_id = str(payload.get("dollhouse_level") or "")
        if level_id in self._level_ids:
            self._updating_dropdowns = True
            try:
                self._level_combo.set_selected(self._level_ids.index(level_id))
            finally:
                self._updating_dropdowns = False
            session.set_dollhouse_level(level_id or None)
        self._queue_render()
        return True

    def save_current_camera_bookmark(
        self,
        name: str = "",
        *,
        check_access: bool = False,
    ) -> dict[str, object] | None:
        """Persist the active 3D camera state through the provider or built-in store."""
        provider = self._camera_bookmark_provider
        payload = self.capture_camera_bookmark_payload()
        if provider is None:
            saved: dict[str, object] | None = save_builtin_camera_bookmark(
                self._canvas, name, payload
            )
        else:
            if check_access:
                check_fn = getattr(provider, "check_access", None)
                if callable(check_fn) and not bool(check_fn()):
                    return None
            save_fn = getattr(provider, "save_view", None)
            if not callable(save_fn):
                return None
            saved = save_fn(self._canvas, name, payload)
        self.refresh_camera_bookmarks()
        if isinstance(saved, dict):
            saved_id = str(saved.get("view_id") or "")
            for idx, bm in enumerate(self._camera_bookmarks):
                if str(bm.get("view_id") or "") == saved_id:
                    self._updating_dropdowns = True
                    try:
                        self._saved_views_combo.set_selected(idx + 1)
                    finally:
                        self._updating_dropdowns = False
                    self._delete_view_btn.set_sensitive(True)
                    break
            self._set_hud_message(f"Saved view: {saved.get('name', 'Saved View')}")
        self._notify_bookmarks_changed()
        return saved if isinstance(saved, dict) else None

    def delete_camera_bookmark(
        self,
        view_id: str,
        *,
        check_access: bool = False,
    ) -> bool:
        """Delete a saved camera bookmark by ``view_id`` through the provider or built-in store."""
        if not view_id:
            return False
        provider = self._camera_bookmark_provider
        if provider is None:
            removed = delete_builtin_camera_bookmark(self._canvas, view_id)
        else:
            if check_access:
                check_fn = getattr(provider, "check_access", None)
                if callable(check_fn) and not bool(check_fn()):
                    return False
            del_fn = getattr(provider, "delete_view", None)
            if not callable(del_fn):
                return False
            removed = bool(del_fn(self._canvas, view_id))
        self.refresh_camera_bookmarks()
        if removed:
            self._notify_bookmarks_changed()
        return removed

    def jump_to_camera_bookmark(
        self,
        view_id: str,
        *,
        check_access: bool = False,
    ) -> bool:
        """Restore the saved camera bookmark matching ``view_id``."""
        if check_access and self._camera_bookmark_provider is not None:
            check_fn = getattr(self._camera_bookmark_provider, "check_access", None)
            if callable(check_fn) and not bool(check_fn()):
                return False
        for idx, bm in enumerate(self._camera_bookmarks):
            if str(bm.get("view_id") or "") == view_id:
                ok = self.apply_camera_bookmark_payload(bm)
                if ok and hasattr(self, "_saved_views_combo"):
                    self._updating_dropdowns = True
                    try:
                        self._saved_views_combo.set_selected(idx + 1)
                    finally:
                        self._updating_dropdowns = False
                    if hasattr(self, "_delete_view_btn"):
                        self._delete_view_btn.set_sensitive(True)
                return ok
        return False

    def _on_saved_view_selected(self, combo: Gtk.DropDown, _pspec: object) -> None:
        if self._updating_dropdowns:
            return
        idx = int(combo.get_selected())
        if hasattr(self, "_delete_view_btn"):
            self._delete_view_btn.set_sensitive(idx > 0)
        if idx <= 0 or idx - 1 >= len(self._camera_bookmarks):
            return
        bm = self._camera_bookmarks[idx - 1]
        self.apply_camera_bookmark_payload(bm)
        self._set_hud_message(f"Camera: {bm.get('name', 'Saved View')}")

    def _on_save_bookmark_clicked(self) -> None:
        raw_name = self._save_view_entry.get_text().strip()
        try:
            saved = self.save_current_camera_bookmark(raw_name, check_access=True)
        except (RuntimeError, ValueError, OSError) as exc:
            self._set_hud_message(f"Save view failed: {exc}")
            return
        if saved is not None:
            self._save_view_entry.set_text("")

    def _on_delete_bookmark_clicked(self) -> None:
        idx = int(self._saved_views_combo.get_selected())
        if idx <= 0 or idx - 1 >= len(self._camera_bookmarks):
            return
        view_id = str(self._camera_bookmarks[idx - 1].get("view_id") or "")
        if self.delete_camera_bookmark(view_id, check_access=True):
            self._set_hud_message("Deleted saved camera view")

    def _on_render_all_bookmarks_clicked(self) -> None:
        provider = self._camera_bookmark_provider
        cb = getattr(provider, "on_render_all_views", None) if provider is not None else None
        if callable(cb):
            self._close_hud_panel()
            cb()

    def is_ready_for_camera(self) -> bool:
        """Return True when the native 3D session is initialized without GL errors."""
        return self._session is not None and self._gl_error is None

    def has_framing_provider(self) -> bool:
        """Return True when a plugin 3D structural framing provider is active."""
        return self._framing_provider is not None

    def set_interaction_mode(self, mode: str) -> None:
        """Activate a 3D viewport interaction mode (``select``, ``orbit``, ``paint``, ``walk``)."""
        mode_buttons = {
            "select": self._select_btn,
            "orbit": self._orbit_btn,
            "paint": self._paint_btn,
            "walk": self._walk_btn,
            "walkthrough": self._walk_btn,
        }
        btn = mode_buttons.get(mode.lower())
        if btn is not None and not btn.get_active():
            btn.set_active(True)

    def apply_camera_preset(self, preset: str) -> None:
        """Apply a named 3D camera preset (``iso``, ``top``, ``front``, ``back``, ``left``, ``right``)."""
        presets = ["iso", "top", "front", "back", "left", "right"]
        norm = preset.lower()
        if norm not in presets:
            return
        idx = presets.index(norm)
        if self._walk_btn.get_active():
            self._select_btn.set_active(True)
        if int(self._view_combo.get_selected()) != idx:
            self._view_combo.set_selected(idx)
        elif self._session is not None:
            self._session.set_camera_preset(norm)
            self._queue_render()

    def fit_camera(self) -> None:
        """Frame the entire building inside the 3D viewport."""
        if self._session is None:
            self._pending_fit_camera = True
            return
        self._on_fit_clicked(self._select_btn)

    def set_render_style(self, style: str) -> None:
        """Switch 3D viewport render style (``textured``, ``clay``, ``sketch``, ``xray``)."""
        styles = ["textured", "clay", "sketch", "xray"]
        norm = style.lower()
        if norm not in styles:
            return
        idx = styles.index(norm)
        if int(self._style_combo.get_selected()) != idx:
            self._style_combo.set_selected(idx)
        elif self._session is not None:
            self._session.set_render_style(norm)
            self._queue_render()

    def toggle_auto_hide_roofs(self) -> None:
        """Toggle automatic roof hiding when looking downward in 3D."""
        self._auto_hide_btn.set_active(not self._auto_hide_btn.get_active())

    def toggle_ssao(self) -> None:
        """Toggle real-time screen-space ambient occlusion in 3D."""
        self._ssao_btn.set_active(not self._ssao_btn.get_active())

    def toggle_ground_plane(self) -> None:
        """Toggle the exterior ground/lawn plane in 3D."""
        self._ground_plane_btn.set_active(not self._ground_plane_btn.get_active())

    def toggle_framing_view(self) -> None:
        """Toggle the 3D structural framing component view when a provider is registered."""
        if self._framing_provider is None:
            return
        self._framing_enable_switch.set_active(
            not self._framing_enable_switch.get_active()
        )

    # ── Section Cut Plane Controls & Cairo Drag-Handle Overlay ──

    def _current_section_bounds(
        self,
    ) -> tuple[tuple[float, float, float], tuple[float, float, float]]:
        if self._session is not None:
            return self._session.scene_bounds()
        return ((-4.0, -4.0, 0.0), (4.0, 4.0, 3.5))

    def _sync_section_controls_sensitivity(self) -> None:
        if not hasattr(self, "_section_axis_combo"):
            return
        active = bool(self._section_state.enabled)
        self._section_axis_combo.set_sensitive(active)
        self._section_pos_scale.set_sensitive(active)
        self._section_az_scale.set_sensitive(active)
        self._section_tilt_scale.set_sensitive(active)
        self._section_flip_btn.set_sensitive(active)
        self._section_show_plane_btn.set_sensitive(active)

    def _sync_section_widgets_from_state(self) -> None:
        if not hasattr(self, "_section_enable_switch"):
            return
        st = self._section_state
        bmin, bmax = self._current_section_bounds()
        lo, hi = bounds_offset_range(st.normal_vector(), bmin, bmax)
        span = max(1e-4, hi - lo)
        frac = max(0.0, min(1.0, (st.offset_m - lo) / span))
        preset_idx = {"x": 0, "y": 1, "custom": 2}.get(st.preset, 2)

        was_upd = self._updating_dropdowns
        self._updating_dropdowns = True
        try:
            self._section_enable_switch.set_active(bool(st.enabled))
            self._section_axis_combo.set_selected(preset_idx)
            self._section_pos_scale.set_value(frac)
            self._section_az_scale.set_value(float(st.azimuth_deg) % 360.0)
            self._section_tilt_scale.set_value(max(-85.0, min(85.0, float(st.tilt_deg))))
            self._section_show_plane_btn.set_active(bool(st.show_plane))
            self._section_pos_label.set_text(
                format_length_compact(st.offset_m * _M_TO_IN, imperial_decimals=1)
            )
        finally:
            self._updating_dropdowns = was_upd
        self._sync_section_controls_sensitivity()

    def _apply_section_plane_to_session(self) -> None:
        session = self._session
        st = self._section_state
        if session is not None:
            if st.enabled:
                session.set_section_plane(
                    True, st.normal_vector(), float(st.offset_m), bool(st.show_plane)
                )
            else:
                session.clear_section_plane()
        self._queue_render()
        if hasattr(self, "_section_overlay"):
            self._section_overlay.queue_draw()

    def _on_section_toggled(self, switch: Gtk.Switch, _pspec: object) -> None:
        if self._updating_dropdowns:
            return
        self._section_state.enabled = bool(switch.get_active())
        if self._section_state.enabled:
            bmin, bmax = self._current_section_bounds()
            lo, hi = bounds_offset_range(self._section_state.normal_vector(), bmin, bmax)
            if not (lo <= self._section_state.offset_m <= hi):
                self._section_state.offset_m = 0.5 * (lo + hi)
        self._apply_section_plane_to_session()
        self._sync_section_widgets_from_state()

    def _on_section_axis_changed(self, combo: Gtk.DropDown, _pspec: object) -> None:
        if self._updating_dropdowns:
            return
        idx = int(combo.get_selected())
        if idx == 0:
            self.set_section_cut_preset("x")
        elif idx == 1:
            self.set_section_cut_preset("y")
        else:
            self._section_state.preset = "custom"
            self._sync_section_controls_sensitivity()

    def _on_section_pos_changed(self, scale: Gtk.Scale) -> None:
        if self._updating_dropdowns:
            return
        bmin, bmax = self._current_section_bounds()
        lo, hi = bounds_offset_range(self._section_state.normal_vector(), bmin, bmax)
        frac = max(0.0, min(1.0, float(scale.get_value())))
        self._section_state.offset_m = lo + frac * (hi - lo)
        if hasattr(self, "_section_pos_label"):
            self._section_pos_label.set_text(
                format_length_compact(self._section_state.offset_m * _M_TO_IN, imperial_decimals=1)
            )
        self._apply_section_plane_to_session()

    def _on_section_angle_changed(self, _scale: Gtk.Scale) -> None:
        if self._updating_dropdowns:
            return
        az = float(self._section_az_scale.get_value()) % 360.0
        tilt = max(-85.0, min(85.0, float(self._section_tilt_scale.get_value())))
        self._section_state.azimuth_deg = az
        self._section_state.tilt_deg = tilt
        if abs(tilt) > 0.5 or (abs(az) > 0.5 and abs(az - 90.0) > 0.5):
            self._section_state.preset = "custom"
        elif abs(az) <= 0.5:
            self._section_state.preset = "x"
        else:
            self._section_state.preset = "y"
        self._apply_section_plane_to_session()
        self._sync_section_widgets_from_state()

    def _on_section_show_plane_toggled(self, btn: Gtk.CheckButton) -> None:
        if self._updating_dropdowns:
            return
        self._section_state.show_plane = bool(btn.get_active())
        self._apply_section_plane_to_session()

    def toggle_section_cut(self) -> None:
        """Enable or disable the vertical/angled 3D section cutting plane."""
        self._section_state.enabled = not self._section_state.enabled
        if self._section_state.enabled:
            bmin, bmax = self._current_section_bounds()
            lo, hi = bounds_offset_range(self._section_state.normal_vector(), bmin, bmax)
            if not (lo <= self._section_state.offset_m <= hi):
                self._section_state.offset_m = 0.5 * (lo + hi)
        self._apply_section_plane_to_session()
        self._sync_section_widgets_from_state()

    def set_section_cut_preset(self, preset: str) -> None:
        """Orient and enable the section cut along ``"x"`` (N–S) or ``"y"`` (E–W)."""
        norm = str(preset or "x").strip().lower()
        if norm == "x":
            self._section_state.preset = "x"
            self._section_state.azimuth_deg = 0.0
            self._section_state.tilt_deg = 0.0
        elif norm == "y":
            self._section_state.preset = "y"
            self._section_state.azimuth_deg = 90.0
            self._section_state.tilt_deg = 0.0
        else:
            self._section_state.preset = "custom"
        self._section_state.enabled = True
        bmin, bmax = self._current_section_bounds()
        lo, hi = bounds_offset_range(self._section_state.normal_vector(), bmin, bmax)
        self._section_state.offset_m = 0.5 * (lo + hi)
        self._apply_section_plane_to_session()
        self._sync_section_widgets_from_state()

    def flip_section_cut(self) -> None:
        """Flip which side of the active section cut plane is hidden."""
        self._section_state.flipped = not self._section_state.flipped
        self._section_state.offset_m = -self._section_state.offset_m
        self._apply_section_plane_to_session()
        self._sync_section_widgets_from_state()

    def reset_section_cut(self) -> None:
        """Disable and reset the 3D section cutting plane to its default orientation."""
        self._section_state = SectionCutState()
        self._section_handle_screen_xy = None
        self._section_handle_hovered = False
        self._dragging_section_handle = False
        self._apply_section_plane_to_session()
        self._sync_section_widgets_from_state()

    def _project_world_to_widget(
        self, pos_m: tuple[float, float, float], width: float, height: float
    ) -> tuple[float, float] | None:
        session = self._session
        if session is None or width <= 0.0 or height <= 0.0:
            return None
        ndc = session.project_world_point(pos_m[0], pos_m[1], pos_m[2])
        if ndc is None:
            return None
        sx = (ndc[0] * 0.5 + 0.5) * width
        sy = (0.5 - ndc[1] * 0.5) * height
        return (sx, sy)

    def _hit_test_section_handle(self, x: float, y: float) -> bool:
        if not self._section_state.enabled or not self._section_state.show_plane:
            return False
        hx_hy = self._section_handle_screen_xy
        if hx_hy is None:
            return False
        return math.hypot(x - hx_hy[0], y - hx_hy[1]) <= 18.0

    def _on_section_overlay_draw(
        self,
        _area: Gtk.DrawingArea,
        cr: cairo.Context,
        width: int,
        height: int,
    ) -> None:
        if (
            not self._section_state.enabled
            or not self._section_state.show_plane
            or self._session is None
        ):
            self._section_handle_screen_xy = None
            return
        w_f = float(width)
        h_f = float(height)
        bmin, bmax = self._session.scene_bounds()
        quad_3d, center_3d, tip_3d = section_plane_quad_and_handle(
            self._section_state, bmin, bmax
        )
        proj_quad = [self._project_world_to_widget(pt, w_f, h_f) for pt in quad_3d]
        center_2d = self._project_world_to_widget(center_3d, w_f, h_f)
        tip_2d = self._project_world_to_widget(tip_3d, w_f, h_f)
        self._section_handle_screen_xy = center_2d

        cr.save()
        try:
            if all(p is not None for p in proj_quad):
                pts = [p for p in proj_quad if p is not None]
                cr.move_to(pts[0][0], pts[0][1])
                for px, py in pts[1:]:
                    cr.line_to(px, py)
                cr.close_path()
                cr.set_source_rgba(0.12, 0.58, 0.85, 0.08)
                cr.fill_preserve()
                cr.set_source_rgba(0.12, 0.58, 0.85, 0.72)
                cr.set_line_width(1.6)
                cr.set_dash([6.0, 4.0])
                cr.stroke()
                cr.set_dash([])

            if center_2d is not None and tip_2d is not None:
                cx, cy = center_2d
                tx, ty = tip_2d
                cr.move_to(cx, cy)
                cr.line_to(tx, ty)
                cr.set_source_rgba(0.08, 0.55, 0.86, 0.90)
                cr.set_line_width(2.2)
                cr.stroke()

                dx, dy = tx - cx, ty - cy
                dlen = math.hypot(dx, dy)
                if dlen > 6.0:
                    ux, uy = dx / dlen, dy / dlen
                    px_n, py_n = -uy, ux
                    cr.move_to(tx, ty)
                    cr.line_to(tx - ux * 9.0 + px_n * 5.0, ty - uy * 9.0 + py_n * 5.0)
                    cr.line_to(tx - ux * 9.0 - px_n * 5.0, ty - uy * 9.0 - py_n * 5.0)
                    cr.close_path()
                    cr.fill()

                radius = 11.0 if (self._section_handle_hovered or self._dragging_section_handle) else 9.0
                cr.arc(cx, cy, radius, 0.0, 2.0 * math.pi)
                if self._dragging_section_handle:
                    cr.set_source_rgba(0.98, 0.56, 0.14, 0.95)
                elif self._section_handle_hovered:
                    cr.set_source_rgba(0.18, 0.68, 0.96, 0.95)
                else:
                    cr.set_source_rgba(0.12, 0.58, 0.85, 0.88)
                cr.fill_preserve()
                cr.set_source_rgba(1.0, 1.0, 1.0, 0.95)
                cr.set_line_width(2.0)
                cr.stroke()
        finally:
            cr.restore()

    def demo_reset_camera_preset(self, preset: str = "iso") -> bool:
        """Reset camera to Orbit mode and apply a named preset for automated playback."""
        session = self._session
        if session is None or self._gl_error is not None:
            return False
        if self._walk_btn.get_active():
            self._select_btn.set_active(True)
        session.set_camera_mode("orbit")
        session.set_camera_preset(preset)
        self._queue_render()
        return True

    def demo_step_camera(
        self,
        *,
        orbit_dx: float = 0.0,
        orbit_dy: float = 0.0,
        pan_dx: float = 0.0,
        pan_dy: float = 0.0,
        zoom_delta: float = 0.0,
    ) -> bool:
        """Apply incremental orbit, pan, and zoom deltas (pixels / wheel steps) to 3D camera."""
        session = self._session
        if session is None or self._gl_error is not None:
            return False
        if orbit_dx != 0.0 or orbit_dy != 0.0:
            session.orbit_drag(float(orbit_dx), float(orbit_dy))
        if pan_dx != 0.0 or pan_dy != 0.0:
            session.pan_drag(float(pan_dx), float(pan_dy))
        if zoom_delta != 0.0:
            session.zoom_scroll(float(zoom_delta))
        self._queue_render()
        return True

    def demo_set_auto_hide_roofs(self, enabled: bool) -> None:
        """Toggle auto-hide roofs button and native renderer state."""
        flag = bool(enabled)
        if self._auto_hide_btn.get_active() != flag:
            self._auto_hide_btn.set_active(flag)
        if self._session is not None:
            self._session.set_auto_hide_roofs(flag)
            self._queue_render()

    def demo_set_dollhouse_level(self, level_id: str | None) -> None:
        """Select a dollhouse level filter (or ``None`` for all levels) in 3D view."""
        self._updating_dropdowns = True
        try:
            if level_id and level_id in self._level_ids:
                self._level_combo.set_selected(self._level_ids.index(level_id))
            elif self._level_ids:
                self._level_combo.set_selected(0)
        finally:
            self._updating_dropdowns = False
        if self._session is not None:
            self._session.set_dollhouse_level(level_id or None)
            self._queue_render()

    def demo_set_render_style(self, style: str = "textured") -> None:
        """Select visual render style (``textured``, ``clay``, ``sketch``, ``xray``)."""
        styles = ["textured", "clay", "sketch", "xray"]
        norm = style.lower()
        if norm in styles:
            self._updating_dropdowns = True
            try:
                self._style_combo.set_selected(styles.index(norm))
            finally:
                self._updating_dropdowns = False
            if self._session is not None:
                self._session.set_render_style(norm)
                self._queue_render()

    def demo_set_time_of_day(self, hour: float) -> None:
        """Set sun daylight hour (``5.0`` to ``22.0``) on the 3D HUD slider."""
        self.set_sun_time_hour(hour)

    def get_sun_time_hour(self) -> float:
        """Return the active 3D viewport solar hour (``5.0..22.0``)."""
        if hasattr(self, "_sun_scale"):
            return float(self._sun_scale.get_value())
        return 13.5

    def set_sun_time_hour(self, hour: float) -> None:
        """Set the 3D viewport solar hour (clamped to ``5.0..22.0``)."""
        clamped = max(_SUN_TIME_MIN_HOUR, min(_SUN_TIME_MAX_HOUR, float(hour)))
        if hasattr(self, "_sun_scale"):
            self._sun_scale.set_value(clamped)

    def get_exposure_ev(self) -> float:
        """Return the active 3D viewport exposure compensation in EV stops."""
        return float(self._lighting_exposure_ev)

    def set_exposure_ev(self, ev: float) -> None:
        """Set 3D viewport exposure compensation (clamped to ``-2.5..+2.5`` EV)."""
        clamped = max(-2.5, min(2.5, float(ev)))
        self._lighting_exposure_ev = clamped
        if hasattr(self, "_exposure_scale"):
            self._updating_dropdowns = True
            try:
                self._exposure_scale.set_value(clamped)
                if hasattr(self, "_exposure_label"):
                    self._exposure_label.set_text(f"{clamped:+.1f} EV")
            finally:
                self._updating_dropdowns = False
        if self._session is not None:
            set_ev = getattr(self._session, "set_exposure_ev", None)
            if callable(set_ev):
                set_ev(clamped)
            self._queue_render()
        self._notify_lighting_changed()

    def get_tone_mapper(self) -> str:
        """Return the active 3D tone-mapping curve ID (``aces``, ``agx``, ``reinhard``)."""
        return str(self._lighting_tone_mapper)

    def set_tone_mapper(self, mapper: str) -> None:
        """Set the active 3D tone-mapping curve ID and sync to the live session."""
        norm = str(mapper or "aces").strip().lower()
        if norm not in ("aces", "agx", "reinhard"):
            return
        self._lighting_tone_mapper = norm
        if self._session is not None:
            set_mapper = getattr(self._session, "set_tone_mapper", None)
            if callable(set_mapper):
                set_mapper(norm)
            self._queue_render()
        self._notify_lighting_changed()

    def get_crease_strength(self) -> float:
        """Return the active architectural crease ink strength (``0.0..1.0``)."""
        return float(self._crease_strength)

    def set_crease_strength(self, strength: float) -> None:
        """Set architectural crease ink strength (clamped to ``0.0..1.0``)."""
        clamped = max(0.0, min(1.0, float(strength)))
        self._crease_strength = clamped
        if hasattr(self, "_crease_scale"):
            self._updating_dropdowns = True
            try:
                pct = round(clamped * 100.0)
                self._crease_scale.set_value(pct)
                if hasattr(self, "_crease_label"):
                    self._crease_label.set_text(f"{int(pct)}%")
            finally:
                self._updating_dropdowns = False
        if self._session is not None:
            set_crease = getattr(self._session, "set_crease_strength", None)
            if callable(set_crease):
                set_crease(clamped)
            self._queue_render()

    def get_two_point_perspective(self) -> bool:
        """Return whether 2-point architectural perspective (straight verticals) is active."""
        return bool(self._two_point_perspective)

    def set_two_point_perspective(self, enabled: bool) -> None:
        """Enable or disable 2-point architectural perspective on the live 3D camera."""
        flag = bool(enabled)
        self._two_point_perspective = flag
        if hasattr(self, "_two_point_btn"):
            self._updating_dropdowns = True
            try:
                self._two_point_btn.set_active(flag)
            finally:
                self._updating_dropdowns = False
        if self._session is not None:
            set_two_point = getattr(self._session, "set_two_point_perspective", None)
            if callable(set_two_point):
                set_two_point(flag)
            self._queue_render()

    def get_render_quality(self) -> str:
        """Return the active 3D render quality preset ID."""
        return str(self._render_quality)

    def set_render_quality(self, quality: str, *, persist: bool = True) -> None:
        """Set the 3D render quality preset (``performance``, ``standard``, ``studio``)."""
        norm = _normalize_render_quality(quality)
        self._render_quality = norm
        if hasattr(self, "_quality_combo"):
            self._updating_dropdowns = True
            try:
                self._quality_combo.set_selected(_RENDER_QUALITY_IDS.index(norm))
            finally:
                self._updating_dropdowns = False
        cfg_obj = getattr(self._canvas, "config", None)
        if isinstance(cfg_obj, dict):
            cfg_obj["RENDER_QUALITY_3D"] = norm
        elif cfg_obj is not None and hasattr(cfg_obj, "RENDER_QUALITY_3D"):
            setattr(cfg_obj, "RENDER_QUALITY_3D", norm)
        if persist:
            saved_cfg = load_config()
            saved_cfg["RENDER_QUALITY_3D"] = norm
            save_config(saved_cfg)
        if self._session is not None:
            set_quality = getattr(self._session, "set_render_quality", None)
            if callable(set_quality):
                try:
                    set_quality(norm)
                except (ValueError, RuntimeError):
                    pass
            self._queue_render()

    def sync_render_quality_from_config(self) -> None:
        """Refresh the 3D quality dropdown and live session from global settings."""
        self.set_render_quality(self._read_configured_render_quality(), persist=False)

    def demo_set_roofs_visible(self, visible: bool) -> None:
        """Toggle visibility on all canvas roofs and immediately resync the 3D scene."""
        flag = bool(visible)
        for roof in getattr(self._canvas, "roofs", []) or []:
            roof.visible = flag
        if hasattr(self._canvas, "emit"):
            self._canvas.emit("content-changed")
        if hasattr(self._canvas, "queue_draw"):
            self._canvas.queue_draw()
        self.sync_from_canvas()

    def demo_set_hud_message(self, message: str) -> None:
        """Display a concise status pill message in the 3D viewport."""
        self._set_hud_message(message)

    def get_view_state(self) -> dict[str, object]:
        """Return serialized 3D viewport camera/style settings for `views.json`."""
        presets = ["iso", "top", "front", "back", "left", "right"]
        styles = ["textured", "clay", "sketch", "xray"]
        p_idx = int(self._view_combo.get_selected())
        s_idx = int(self._style_combo.get_selected())
        l_idx = int(self._level_combo.get_selected())
        level_id = (
            self._level_ids[l_idx]
            if 0 <= l_idx < len(self._level_ids)
            else ""
        )
        existing_views = getattr(self._canvas, "views_3d", None)
        saved_views = (
            normalize_saved_views(existing_views.get("saved_views"))
            if isinstance(existing_views, dict)
            else []
        )
        state: dict[str, object] = {
            "view_preset": presets[p_idx] if 0 <= p_idx < len(presets) else "iso",
            "dollhouse_level": level_id,
            "auto_hide_roofs": bool(self._auto_hide_btn.get_active()),
            "render_style": styles[s_idx] if 0 <= s_idx < len(styles) else "textured",
            "ssao_enabled": bool(self._ssao_btn.get_active()),
            "ground_plane_enabled": bool(self._ground_plane_btn.get_active()),
            "time_of_day": float(self._sun_scale.get_value()),
            "lighting_preset_id": self._active_lighting_preset_id,
            "sun_azimuth_deg": (
                self._sun_angles_override[0] if self._sun_angles_override is not None else None
            ),
            "sun_elevation_deg": (
                self._sun_angles_override[1] if self._sun_angles_override is not None else None
            ),
            "sky_turbidity": float(self._sky_turbidity),
            "exposure_ev": float(self._lighting_exposure_ev),
            "tone_mapper": str(self._lighting_tone_mapper),
            "crease_strength": float(self._crease_strength),
            "two_point_perspective": bool(self._two_point_perspective),
            "section_cut": self._section_state.to_dict(),
        }
        if saved_views:
            state["saved_views"] = saved_views
        if self._session is not None:
            get_cam = getattr(self._session, "get_camera_state_json", None)
            if callable(get_cam):
                state["camera_state_json"] = str(get_cam())
        return state

    def apply_view_state(self, state: dict[str, object]) -> None:
        """Apply saved 3D viewport settings from `views.json`."""
        if not isinstance(state, dict) or not state:
            return
        self._pending_view_state = dict(state)
        presets = ["iso", "top", "front", "back", "left", "right"]
        styles = ["textured", "clay", "sketch", "xray"]

        view_preset = str(state.get("view_preset", "iso"))
        render_style = str(state.get("render_style", "textured"))
        dollhouse_level = str(state.get("dollhouse_level", ""))
        auto_hide = bool(state.get("auto_hide_roofs", True))
        ssao = bool(state.get("ssao_enabled", True))
        ground_plane = bool(state.get("ground_plane_enabled", True))
        raw_time = state.get("time_of_day", 13.5)
        time_of_day = (
            max(_SUN_TIME_MIN_HOUR, min(_SUN_TIME_MAX_HOUR, float(raw_time)))
            if isinstance(raw_time, (int, float))
            else 13.5
        )
        raw_ev = state.get("exposure_ev", 0.0)
        exposure_ev = (
            max(-2.5, min(2.5, float(raw_ev)))
            if isinstance(raw_ev, (int, float)) and not isinstance(raw_ev, bool)
            else 0.0
        )
        raw_mapper = str(state.get("tone_mapper", "aces") or "aces").strip().lower()
        tone_mapper = raw_mapper if raw_mapper in ("aces", "agx", "reinhard") else "aces"
        raw_crease = state.get("crease_strength", 0.10)
        crease_strength = (
            max(0.0, min(1.0, float(raw_crease)))
            if isinstance(raw_crease, (int, float)) and not isinstance(raw_crease, bool)
            else 0.10
        )
        two_point = bool(state.get("two_point_perspective", False))
        self._lighting_exposure_ev = exposure_ev
        self._lighting_tone_mapper = tone_mapper
        self._crease_strength = crease_strength
        self._two_point_perspective = two_point
        raw_preset_id = str(state.get("lighting_preset_id", "") or "")
        raw_az = state.get("sun_azimuth_deg")
        raw_el = state.get("sun_elevation_deg")
        raw_turb = state.get("sky_turbidity", 2.5)
        if isinstance(raw_az, (int, float)) and isinstance(raw_el, (int, float)):
            self._sun_angles_override = (float(raw_az) % 360.0, max(-89.9, min(89.9, float(raw_el))))
        else:
            self._sun_angles_override = None
        self._active_lighting_preset_id = raw_preset_id
        self._sky_turbidity = (
            max(1.7, min(10.0, float(raw_turb)))
            if isinstance(raw_turb, (int, float))
            else 2.5
        )
        if "section_cut" in state and isinstance(state.get("section_cut"), dict):
            self._section_state = SectionCutState.from_dict(state["section_cut"])
        elif not state.get("section_cut"):
            self._section_state = SectionCutState()
        if "saved_views" in state and isinstance(getattr(self._canvas, "views_3d", None), dict):
            self._canvas.views_3d["saved_views"] = normalize_saved_views(
                state.get("saved_views")
            )

        self._updating_dropdowns = True
        try:
            if view_preset in presets:
                self._view_combo.set_selected(presets.index(view_preset))
            if render_style in styles:
                self._style_combo.set_selected(styles.index(render_style))
            if dollhouse_level in self._level_ids:
                self._level_combo.set_selected(
                    self._level_ids.index(dollhouse_level)
                )
            elif self._level_ids:
                self._level_combo.set_selected(0)
            self._auto_hide_btn.set_active(auto_hide)
            self._ssao_btn.set_active(ssao)
            self._ground_plane_btn.set_active(ground_plane)
            self._sun_scale.set_value(time_of_day)
            if hasattr(self, "_exposure_scale"):
                self._exposure_scale.set_value(exposure_ev)
            if hasattr(self, "_exposure_label"):
                self._exposure_label.set_text(f"{exposure_ev:+.1f} EV")
            if hasattr(self, "_crease_scale"):
                self._crease_scale.set_value(round(crease_strength * 100.0))
            if hasattr(self, "_crease_label"):
                self._crease_label.set_text(f"{int(round(crease_strength * 100.0))}%")
            if hasattr(self, "_two_point_btn"):
                self._two_point_btn.set_active(two_point)
            if hasattr(self, "_lighting_preset_combo"):
                p_idx = (
                    self._find_lighting_preset_index(raw_preset_id)
                    if raw_preset_id
                    else 0
                )
                self._lighting_preset_combo.set_selected(p_idx)
        finally:
            self._updating_dropdowns = False
        self._update_compass_sun_label()

        if self._session is not None:
            if view_preset in presets:
                self._session.set_camera_preset(view_preset)
            if render_style in styles:
                self._session.set_render_style(render_style)
            self._session.set_dollhouse_level(dollhouse_level or None)
            self._session.set_auto_hide_roofs(auto_hide)
            self._session.set_ssao_enabled(ssao)
            self._session.set_ground_plane_enabled(ground_plane)
            raw_cam_json = state.get("camera_state_json")
            if isinstance(raw_cam_json, str) and raw_cam_json.strip():
                set_cam = getattr(self._session, "set_camera_state_json", None)
                if callable(set_cam):
                    try:
                        set_cam(raw_cam_json)
                    except (ValueError, RuntimeError):
                        pass
            self._apply_section_plane_to_session()
            self._sync_lighting_session()
        self._sync_section_widgets_from_state()
        self.refresh_camera_bookmarks()

    def _trigger_export_image(self) -> None:
        if self._on_export_image is not None:
            self._on_export_image()

    def _trigger_render_image(self) -> None:
        if self._on_render_image is not None:
            self._on_render_image()

    def prepare_native_session(self) -> native_3d.NativeSceneSessionProtocol:
        """Compile/sync the current 3D scene and textures and return the native session."""
        session = self._ensure_session()
        if session is None:
            raise RuntimeError("Native 3D engine is unavailable")
        if self._dirty or self._last_ir is None:
            curr = build_scene_ir_from_canvas(self._canvas)
            self._last_ir = curr
            self._dirty = False
            self.register_user_asset_roots()
            self._sync_scene_textures(session)
            session.load_scene(curr.to_json())
        else:
            self._sync_scene_textures(session)
        return session

    def render_snapshot_rgba(self, width: int = 1280, height: int = 720) -> bytes:
        """Render current 3D scene headlessly via EGL and return straight RGBA8 bytes."""
        curr = build_scene_ir_from_canvas(self._canvas)
        self._last_ir = curr
        self._dirty = False
        session = self._ensure_session()
        if session is None:
            raise RuntimeError("Native 3D engine is unavailable")
        self.register_user_asset_roots()
        self._sync_scene_textures(session)
        session.load_scene(curr.to_json())
        return session.render_offscreen_rgba(width, height)

    def save_snapshot_png(
        self, output_path: str, width: int = 1280, height: int = 720
    ) -> int:
        """Render current 3D scene headlessly via EGL and write a PNG snapshot."""
        rgba = self.render_snapshot_rgba(width, height)
        return native_3d.write_rgba_png(output_path, width, height, rgba)

    def export_glb_to_path(self, output_path: str) -> int:
        """Compile current scene and export a `.glb` binary to ``output_path``."""
        curr = build_scene_ir_from_canvas(self._canvas)
        self._last_ir = curr
        self._dirty = False
        session = self._ensure_session()
        if session is not None:
            self.register_user_asset_roots()
            native_3d.register_builtin_encoded_textures(session)
            self._sync_scene_textures(session)
            session.load_scene(curr.to_json())
            return session.export_glb(output_path)
        return native_3d.export_scene_glb(curr, output_path)

    def export_obj_to_path(self, output_path: str) -> int:
        """Compile current scene and export Wavefront `.obj` + `.mtl` to ``output_path``."""
        curr = build_scene_ir_from_canvas(self._canvas)
        self._last_ir = curr
        self._dirty = False
        session = self._ensure_session()
        if session is not None:
            self.register_user_asset_roots()
            self._sync_scene_textures(session)
            session.load_scene(curr.to_json())
            return session.export_obj(output_path)
        return native_3d.export_scene_obj(curr, output_path)
