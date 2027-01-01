"""Startup Welcome Panel dialog styled to match the EstiSketch splash screen."""

from __future__ import annotations

from pathlib import Path
import sys
from typing import Callable, Sequence
import weakref

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gdk, Gio, GLib, Gtk, Pango  # noqa: E402

from ..plugins.api import BrandingSpec, WelcomeTemplateSpec  # noqa: E402
from ..version import VIDEO_TUTORIALS_URL, WEBSITE_URL, __version__  # noqa: E402
from .url_launcher import open_external_url  # noqa: E402
from .window_utils import defer_after_popover, is_macos, present_child_window  # noqa: E402
from ..welcome_content import (  # noqa: E402
    RecentProjectItem,
    ReleaseInfo,
    ResolvedBranding,
    WelcomePanelGeometry,
    WelcomeTemplateItem,
    collect_welcome_templates,
    compute_welcome_panel_geometry,
    filter_existing_recent_files,
    load_release_info,
    resolve_branding,
)

_INSTALLED_CSS_DISPLAYS: weakref.WeakSet[Gdk.Display] = weakref.WeakSet()

_WELCOME_CSS = b"""
.welcome-window {
    background-color: #1e242b;
    background-image: none;
    color: #f2f5f8;
    border-radius: 12px;
    border: 1px solid rgba(255, 255, 255, 0.14);
}
.welcome-window label {
    color: #f2f5f8;
}
.welcome-window separator {
    background-color: rgba(255, 255, 255, 0.10);
    min-height: 1px;
}
.welcome-hero-overlay {
    background-color: #0c1a30;
    border-top-left-radius: 12px;
    border-top-right-radius: 12px;
}
.welcome-hero-fallback {
    background-color: #171c22;
    background-image: none;
    padding: 18px 22px 14px 22px;
}
.welcome-release-bar {
    background-color: #161c24;
    border-top: 1px solid rgba(255, 255, 255, 0.08);
    border-bottom: 1px solid rgba(255, 255, 255, 0.09);
    padding: 8px 20px;
}
.welcome-release-title {
    font-size: 14px;
    font-weight: 700;
    color: #ffffff;
}
.welcome-release-desc {
    font-size: 12px;
    color: #aeb9c7;
}
.welcome-title {
    font-size: 23px;
    font-weight: 700;
    color: #ffffff;
}
.welcome-version {
    font-size: 12px;
    font-weight: 600;
    color: #9bc4ff;
    background-color: rgba(88, 148, 255, 0.22);
    border-radius: 6px;
    padding: 3px 9px;
}
.welcome-date-pill {
    font-size: 11px;
    font-weight: 500;
    color: #cfd8e3;
    background-color: rgba(255, 255, 255, 0.10);
    border-radius: 6px;
    padding: 3px 8px;
}
.welcome-subtitle {
    font-size: 13px;
    color: #cfd8e3;
}
.welcome-close-btn {
    background-color: rgba(18, 22, 28, 0.68);
    background-image: none;
    color: #f2f5f8;
    border: 1px solid rgba(255, 255, 255, 0.18);
    border-radius: 999px;
    min-width: 30px;
    min-height: 30px;
    padding: 4px;
    margin: 10px;
}
.welcome-close-btn:hover {
    background-color: rgba(45, 55, 68, 0.92);
}
.welcome-body {
    padding: 16px 20px 14px 20px;
}
.welcome-section-label {
    font-size: 11px;
    font-weight: 700;
    letter-spacing: 0.6px;
    color: #9aa7b8;
}
.welcome-action-btn {
    background-color: rgba(255, 255, 255, 0.05);
    background-image: none;
    color: #f2f5f8;
    border: 1px solid rgba(255, 255, 255, 0.10);
    border-radius: 8px;
    padding: 9px 12px;
}
.welcome-action-btn:hover {
    background-color: rgba(255, 255, 255, 0.11);
    border-color: rgba(155, 196, 255, 0.35);
}
.welcome-primary-btn {
    background-color: rgba(75, 148, 255, 0.22);
    background-image: none;
    color: #ffffff;
    border: 1px solid rgba(75, 148, 255, 0.55);
    border-radius: 8px;
    padding: 10px 12px;
}
.welcome-primary-btn:hover {
    background-color: rgba(75, 148, 255, 0.34);
    border-color: #7ab3ff;
}
.welcome-compact-btn {
    background-color: rgba(255, 255, 255, 0.05);
    background-image: none;
    color: #f2f5f8;
    border: 1px solid rgba(255, 255, 255, 0.10);
    border-radius: 7px;
    padding: 6px 10px;
}
.welcome-compact-btn:hover {
    background-color: rgba(255, 255, 255, 0.11);
    border-color: rgba(155, 196, 255, 0.35);
}
.welcome-template-scroll {
    background-color: rgba(16, 20, 25, 0.45);
    border: 1px solid rgba(255, 255, 255, 0.09);
    border-radius: 8px;
}
.welcome-template-scroll viewport {
    background-color: transparent;
}
.welcome-body-scroll {
    background-color: transparent;
}
.welcome-body-scroll viewport {
    background-color: transparent;
}
.welcome-body-scroll scrollbar slider {
    background-color: rgba(255, 255, 255, 0.22);
    border-radius: 999px;
    min-width: 6px;
}
.welcome-body-scroll scrollbar slider:hover {
    background-color: rgba(255, 255, 255, 0.36);
}
.welcome-template-btn {
    background-color: rgba(255, 255, 255, 0.04);
    background-image: none;
    color: #f2f5f8;
    border: 1px solid rgba(255, 255, 255, 0.07);
    border-radius: 7px;
    padding: 7px 10px;
}
.welcome-template-btn:hover {
    background-color: rgba(75, 148, 255, 0.16);
    border-color: rgba(155, 196, 255, 0.38);
}
.welcome-badge {
    font-size: 10px;
    font-weight: 600;
    color: #9bc4ff;
    background-color: rgba(88, 148, 255, 0.18);
    border-radius: 5px;
    padding: 2px 6px;
}
.welcome-muted {
    font-size: 11.5px;
    color: #9aa7b8;
}
.welcome-highlights-card {
    background-color: rgba(16, 20, 25, 0.55);
    border: 1px solid rgba(255, 255, 255, 0.09);
    border-radius: 8px;
    padding: 10px 12px;
}
.welcome-highlight-item {
    font-size: 12px;
    color: #d6dee8;
}
.welcome-footer {
    background-color: rgba(15, 19, 24, 0.65);
    border-top: 1px solid rgba(255, 255, 255, 0.09);
    border-bottom-left-radius: 12px;
    border-bottom-right-radius: 12px;
    padding: 10px 20px;
}
.welcome-window checkbutton {
    color: #cfd8e3;
}
.welcome-window checkbutton check {
    background-color: rgba(255, 255, 255, 0.08);
    background-image: none;
    border: 1px solid rgba(255, 255, 255, 0.32);
    border-radius: 4px;
    color: #ffffff;
}
.welcome-window checkbutton:checked check {
    background-color: #4b94ff;
    border-color: #4b94ff;
}
.welcome-footer-close {
    background-color: rgba(255, 255, 255, 0.08);
    background-image: none;
    color: #f2f5f8;
    border: 1px solid rgba(255, 255, 255, 0.16);
    border-radius: 7px;
    padding: 5px 14px;
}
.welcome-footer-close:hover {
    background-color: rgba(255, 255, 255, 0.15);
}
"""


def _ensure_welcome_css(display: Gdk.Display | None) -> None:
    """Register dark-card Welcome Panel CSS once per display."""
    if display is None or display in _INSTALLED_CSS_DISPLAYS:
        return
    provider = Gtk.CssProvider()
    provider.load_from_data(_WELCOME_CSS)
    Gtk.StyleContext.add_provider_for_display(
        display,
        provider,
        Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION,
    )
    _INSTALLED_CSS_DISPLAYS.add(display)


def _apply_window_icon(window: Gtk.Window, resolved: ResolvedBranding) -> None:
    """Attach the active Free or plugin-overridden icon to ``window``."""
    display = Gdk.Display.get_default()
    if display is not None and resolved.app_icon_path is not None:
        icon_theme = Gtk.IconTheme.get_for_display(display)
        search_paths = set(icon_theme.get_search_path() or ())
        icon_dir = str(resolved.app_icon_path.parent)
        if icon_dir not in search_paths:
            icon_theme.add_search_path(icon_dir)
    if resolved.app_icon_name:
        window.set_icon_name(resolved.app_icon_name)


def _detect_available_bounds(
    parent: Gtk.Window | None,
) -> tuple[int | None, int | None]:
    """Detect logical display bounds for sizing the Welcome Panel within screen limits."""
    display = Gdk.Display.get_default()
    if display is not None:
        monitor = None
        if parent is not None:
            surface = parent.get_surface()
            if surface is not None:
                monitor = display.get_monitor_at_surface(surface)
        if monitor is None:
            monitors = display.get_monitors()
            if monitors is not None and monitors.get_n_items() > 0:
                monitor = monitors.get_item(0)
        if monitor is not None:
            geom = monitor.get_geometry()
            if geom.width > 0 and geom.height > 0:
                return int(geom.width), int(geom.height)

    if parent is not None:
        pw = int(parent.get_width() or 0)
        ph = int(parent.get_height() or 0)
        if pw > 0 and ph > 0:
            return pw, ph
    return None, None


def _make_section_heading(text: str) -> Gtk.Label:
    """Create a compact uppercase section heading label."""
    label = Gtk.Label(label=text)
    label.set_xalign(0.0)
    label.add_css_class("welcome-section-label")
    return label


class WelcomePanel(Gtk.Window):
    """Splash-styled startup Welcome Panel with quick actions, templates, and release info."""

    def __init__(
        self,
        parent: Gtk.Window | None = None,
        *,
        application: Gtk.Application | None = None,
        branding: BrandingSpec | None = None,
        recent_files: Sequence[str] = (),
        plugin_templates: Sequence[WelcomeTemplateSpec] = (),
        examples_root: Path | str | None = None,
        release_notes_path: Path | str | None = None,
        show_on_startup: bool = True,
        available_size: tuple[int, int] | None = None,
        on_new_plan: Callable[[], None] | None = None,
        on_open_plan: Callable[[], None] | None = None,
        on_open_recent: Callable[[str], None] | None = None,
        on_import_blueprint: Callable[[], None] | None = None,
        on_import_sh3d: Callable[[], None] | None = None,
        on_select_template: Callable[[WelcomeTemplateItem], None] | None = None,
        on_browse_examples: Callable[[], None] | None = None,
        on_guided_tour: Callable[[], None] | None = None,
        on_video_tutorials: Callable[[], None] | None = None,
        on_help_center: Callable[[], None] | None = None,
        on_about: Callable[[], None] | None = None,
        on_visit_website: Callable[[], None] | None = None,
        on_toggle_show_on_startup: Callable[[bool], None] | None = None,
    ) -> None:
        """Create the Welcome Panel window.

        Args:
            parent: Optional transient parent window.
            application: Optional owning ``Gtk.Application``.
            branding: Optional active plugin branding override matching splash screen.
            recent_files: Ordered recent project paths from configuration.
            plugin_templates: Starter templates registered by active plugins.
            examples_root: Optional override directory for bundled sample projects.
            release_notes_path: Optional override path for ``RELEASE_NOTES.md``.
            show_on_startup: Initial state of the startup visibility checkbox.
            available_size: Optional ``(width, height)`` bounds override for sizing.
            on_new_plan: Callback invoked after closing when starting a new plan.
            on_open_plan: Callback invoked after closing when opening an existing plan.
            on_open_recent: Callback receiving the chosen recent file path.
            on_import_blueprint: Callback invoked when importing a blueprint image.
            on_import_sh3d: Callback invoked when importing a Sweet Home 3D file.
            on_select_template: Callback receiving the selected ``WelcomeTemplateItem``.
            on_video_tutorials: Callback invoked for Video Tutorials.
            on_help_center: Callback invoked for Help Center.
            on_about: Callback invoked for About dialog.
            on_visit_website: Callback invoked when opening ``estisketch.com``.
            on_toggle_show_on_startup: Callback receiving updated startup toggle state.
        """
        super().__init__(
            application=application,
            transient_for=None if is_macos() else parent,
            modal=not is_macos(),
        )
        self._parent_window: Gtk.Window | None = parent
        self._suppress_parent_refocus: bool = False
        self.dismiss_reason: str = "closed"
        self.connect("close-request", self._on_close_request)
        self._resolved_branding: ResolvedBranding = resolve_branding(branding)
        self._release_info: ReleaseInfo = load_release_info(
            version=__version__,
            release_notes_path=release_notes_path,
        )
        self._recent_items: list[RecentProjectItem] = filter_existing_recent_files(
            recent_files,
            max_items=4,
        )
        self._templates: list[WelcomeTemplateItem] = collect_welcome_templates(
            plugin_templates=plugin_templates,
            examples_root=examples_root,
        )
        self._show_on_startup: bool = bool(show_on_startup)
        self._on_toggle_show_on_startup = on_toggle_show_on_startup
        self._on_open_recent = on_open_recent
        self._on_select_template = on_select_template

        if available_size is not None:
            avail_w, avail_h = available_size
        else:
            avail_w, avail_h = _detect_available_bounds(parent)
        self._geometry: WelcomePanelGeometry = compute_welcome_panel_geometry(
            avail_w,
            avail_h,
        )

        self.set_title(f"Welcome — {self._resolved_branding.app_title}")
        self.set_decorated(is_macos())
        self.set_resizable(True)
        self.set_default_size(self._geometry.width, self._geometry.height)
        self.add_css_class("welcome-window")

        _ensure_welcome_css(Gdk.Display.get_default())
        _apply_window_icon(self, self._resolved_branding)

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self.set_child(root)

        root.append(self._build_hero_banner())
        root.append(self._build_release_bar())
        self._body_scroll = Gtk.ScrolledWindow()
        self._body_scroll.add_css_class("welcome-body-scroll")
        self._body_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self._body_scroll.set_hexpand(True)
        self._body_scroll.set_vexpand(True)
        self._body_scroll.set_propagate_natural_height(False)
        self._body_scroll.set_min_content_height(
            min(220, max(140, self._geometry.height - self._geometry.hero_height - 70))
        )
        self._body_scroll.set_child(
            self._build_body(
                on_new_plan=on_new_plan,
                on_open_plan=on_open_plan,
                on_import_blueprint=on_import_blueprint,
                on_import_sh3d=on_import_sh3d,
                on_guided_tour=on_guided_tour,
                on_video_tutorials=on_video_tutorials,
                on_help_center=on_help_center,
                on_about=on_about,
                on_visit_website=on_visit_website,
                on_browse_examples=on_browse_examples,
            )
        )
        root.append(self._body_scroll)
        root.append(self._build_footer())

        key_ctrl = Gtk.EventControllerKey.new()
        key_ctrl.connect("key-pressed", self._on_key_pressed)
        self.add_controller(key_ctrl)

    @property
    def app_title(self) -> str:
        """Active application title displayed on the Welcome Panel."""
        return self._resolved_branding.app_title

    @property
    def splash_image_path(self) -> Path:
        """Resolved startup splash image path for the active branding."""
        return self._resolved_branding.splash_image_path

    @property
    def welcome_banner_path(self) -> Path:
        """Resolved hero banner image path displayed in the Welcome Panel."""
        return self._resolved_branding.welcome_banner_path

    @property
    def show_on_startup(self) -> bool:
        """Current state of the Show Welcome Panel on startup checkbox."""
        return self._show_on_startup

    @property
    def release_info(self) -> ReleaseInfo:
        """Parsed release metadata and highlights shown in the panel."""
        return self._release_info

    @property
    def templates(self) -> list[WelcomeTemplateItem]:
        """Starter templates listed in the Welcome Panel."""
        return list(self._templates)

    @property
    def recent_items(self) -> list[RecentProjectItem]:
        """Filtered existing recent project entries displayed in the panel."""
        return list(self._recent_items)

    @property
    def panel_geometry(self) -> WelcomePanelGeometry:
        """Responsive window and section dimensions computed for this panel."""
        return self._geometry

    def _on_key_pressed(
        self,
        _ctrl: Gtk.EventControllerKey,
        keyval: int,
        _keycode: int,
        state: Gdk.ModifierType,
    ) -> bool:
        if keyval == Gdk.KEY_Escape:
            self.close()
            return True
        primary = bool(state & Gdk.ModifierType.CONTROL_MASK) or (
            sys.platform == "darwin" and bool(state & Gdk.ModifierType.META_MASK)
        )
        if primary and keyval in (Gdk.KEY_q, Gdk.KEY_Q):
            app = self.get_application()
            if app is not None:
                self.close()
                app.activate_action("quit", None)
                return True
        return False

    def _restore_parent_focus(self) -> bool:
        """Restore focus to the parent window after closing on Win32/GTK4."""
        if self._parent_window is not None and self._parent_window.get_visible():
            self._parent_window.present()
        return False

    def _on_close_request(self, _window: Gtk.Window) -> bool:
        """Detach modality and transient relationship cleanly before closing."""
        self.set_modal(False)
        self.set_transient_for(None)
        if self._parent_window is not None and not self._suppress_parent_refocus:
            GLib.idle_add(self._restore_parent_focus)
        return False

    def _trigger_action(
        self,
        callback: Callable[[], None] | None,
        *,
        reason: str = "action",
    ) -> None:
        """Close the Welcome Panel first so modal child dialogs stack cleanly."""
        if callable(callback):
            self._suppress_parent_refocus = True
            self.dismiss_reason = reason
        self.close()
        if callable(callback):
            defer_after_popover(callback)

    def _build_hero_banner(self) -> Gtk.Widget:
        """Build the unobstructed top hero artwork with a subtle close button."""
        overlay = Gtk.Overlay()
        overlay.add_css_class("welcome-hero-overlay")
        overlay.set_overflow(Gtk.Overflow.HIDDEN)
        self._hero_overlay = overlay

        banner_path = self._resolved_branding.welcome_banner_path
        has_picture = banner_path.is_file()
        if has_picture:
            # Keep a plain box as the overlay's sizing child so Gtk.Picture's
            # aspect-ratio measurement does not expand the banner vertically.
            spacer = Gtk.Box()
            spacer.set_hexpand(True)
            spacer.set_size_request(-1, self._geometry.hero_height)
            overlay.set_child(spacer)

            picture: Gtk.Picture
            content_fit = Gtk.ContentFit.COVER if hasattr(Gtk, "ContentFit") else None
            try:
                texture = Gdk.Texture.new_from_file(
                    Gio.File.new_for_path(str(banner_path))
                )
                picture = Gtk.Picture.new_for_paintable(texture)
                tex_w = texture.get_width()
                tex_h = max(1, texture.get_height())
                if content_fit is not None and (tex_w / tex_h) < 1.8:
                    content_fit = Gtk.ContentFit.CONTAIN
            except (GLib.Error, OSError):
                picture = Gtk.Picture.new_for_file(
                    Gio.File.new_for_path(str(banner_path))
                )

            picture.set_can_shrink(True)
            if content_fit is not None and hasattr(picture, "set_content_fit"):
                picture.set_content_fit(content_fit)
            picture.set_hexpand(True)
            picture.set_vexpand(True)
            overlay.add_overlay(picture)
            overlay.set_clip_overlay(picture, True)
        else:
            fallback_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
            fallback_box.add_css_class("welcome-hero-fallback")
            fallback_box.set_hexpand(True)
            title_lbl = Gtk.Label(label=self._resolved_branding.app_title)
            title_lbl.set_xalign(0.0)
            title_lbl.add_css_class("welcome-title")
            fallback_box.append(title_lbl)
            overlay.set_child(fallback_box)

        close_btn = Gtk.Button()
        close_btn.set_icon_name("window-close-symbolic")
        close_btn.set_tooltip_text("Close Welcome Panel (Esc)")
        close_btn.add_css_class("welcome-close-btn")
        close_btn.set_halign(Gtk.Align.END)
        close_btn.set_valign(Gtk.Align.START)
        close_btn.connect("clicked", lambda _b: self.close())
        overlay.add_overlay(close_btn)
        self._hero_close_btn = close_btn

        return overlay

    def _build_release_bar(self) -> Gtk.Widget:
        """Build the slim release info strip directly below the hero banner."""
        bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        bar.add_css_class("welcome-release-bar")
        bar.set_valign(Gtk.Align.CENTER)
        self._release_bar = bar

        title_lbl = Gtk.Label(label=self._resolved_branding.app_title)
        title_lbl.add_css_class("welcome-release-title")
        bar.append(title_lbl)

        sep_lbl = Gtk.Label(label="·")
        sep_lbl.add_css_class("welcome-muted")
        bar.append(sep_lbl)

        desc_lbl = Gtk.Label(label=self._release_info.description)
        desc_lbl.set_xalign(0.0)
        desc_lbl.set_hexpand(True)
        desc_lbl.set_ellipsize(Pango.EllipsizeMode.END)
        desc_lbl.set_tooltip_text(self._release_info.description)
        desc_lbl.add_css_class("welcome-release-desc")
        bar.append(desc_lbl)

        ver_lbl = Gtk.Label(label=f"v{self._release_info.version}")
        ver_lbl.add_css_class("welcome-version")
        bar.append(ver_lbl)

        if self._release_info.release_date:
            date_lbl = Gtk.Label(label=self._release_info.release_date)
            date_lbl.add_css_class("welcome-date-pill")
            bar.append(date_lbl)

        return bar

    def _make_action_button(
        self,
        icon_name: str,
        title: str,
        subtitle: str,
        callback: Callable[[], None] | None,
        *,
        primary: bool = False,
        reason: str = "action",
    ) -> Gtk.Button:
        """Create a styled action button with icon, bold label, and subtitle."""
        btn = Gtk.Button()
        btn.add_css_class("welcome-primary-btn" if primary else "welcome-action-btn")

        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        row.set_valign(Gtk.Align.CENTER)

        icon = Gtk.Image.new_from_icon_name(icon_name)
        icon.set_pixel_size(20)
        row.append(icon)

        text_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        text_col.set_hexpand(True)

        title_lbl = Gtk.Label(label=title)
        title_lbl.set_xalign(0.0)
        title_lbl.set_markup(f"<b>{self._escape(title)}</b>")
        text_col.append(title_lbl)

        sub_lbl = Gtk.Label(label=subtitle)
        sub_lbl.set_xalign(0.0)
        sub_lbl.add_css_class("welcome-muted")
        text_col.append(sub_lbl)

        row.append(text_col)
        btn.set_child(row)
        btn.connect(
            "clicked",
            lambda _b, cb=callback, r=reason: self._trigger_action(cb, reason=r),
        )
        return btn

    @staticmethod
    def _escape(text: str) -> str:
        return GLib.markup_escape_text(text or "")

    def _build_body(
        self,
        *,
        on_new_plan: Callable[[], None] | None,
        on_open_plan: Callable[[], None] | None,
        on_import_blueprint: Callable[[], None] | None,
        on_import_sh3d: Callable[[], None] | None,
        on_guided_tour: Callable[[], None] | None = None,
        on_video_tutorials: Callable[[], None] | None,
        on_help_center: Callable[[], None] | None,
        on_about: Callable[[], None] | None,
        on_visit_website: Callable[[], None] | None = None,
        on_browse_examples: Callable[[], None] | None = None,
    ) -> Gtk.Widget:
        """Build the responsive body (two-column or stacked on narrow viewports)."""
        body_orientation = (
            Gtk.Orientation.VERTICAL
            if self._geometry.stacked
            else Gtk.Orientation.HORIZONTAL
        )
        body = Gtk.Box(orientation=body_orientation, spacing=18)
        body.add_css_class("welcome-body")
        self._body_box = body

        left = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        if self._geometry.stacked:
            left.set_hexpand(True)
        else:
            left.set_size_request(self._geometry.left_column_width, -1)

        left.append(_make_section_heading("GET STARTED"))
        self._new_plan_btn = self._make_action_button(
            "document-new-symbolic",
            "New Blank Plan",
            "Start a fresh 2D/3D floor plan",
            on_new_plan,
            primary=True,
            reason="new_plan",
        )
        left.append(self._new_plan_btn)

        self._open_plan_btn = self._make_action_button(
            "document-open-symbolic",
            "Open Existing Plan...",
            "Open a .esk or .xml project",
            on_open_plan,
            reason="open_file",
        )
        left.append(self._open_plan_btn)

        left.append(_make_section_heading("IMPORT PLAN"))
        import_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self._import_blueprint_btn = Gtk.Button(label="Blueprint Image...")
        self._import_blueprint_btn.add_css_class("welcome-compact-btn")
        self._import_blueprint_btn.set_hexpand(True)
        self._import_blueprint_btn.connect(
            "clicked",
            lambda _b: self._trigger_action(on_import_blueprint, reason="import_blueprint"),
        )
        import_row.append(self._import_blueprint_btn)

        self._import_sh3d_btn = Gtk.Button(label="Sweet Home 3D...")
        self._import_sh3d_btn.add_css_class("welcome-compact-btn")
        self._import_sh3d_btn.set_hexpand(True)
        self._import_sh3d_btn.connect(
            "clicked",
            lambda _b: self._trigger_action(on_import_sh3d, reason="import_sh3d"),
        )
        import_row.append(self._import_sh3d_btn)
        left.append(import_row)

        left.append(_make_section_heading("RECENT PLANS"))
        self._recent_buttons: list[Gtk.Button] = []
        if not self._recent_items:
            empty_recent = Gtk.Label(label="No recent plans yet")
            empty_recent.set_xalign(0.0)
            empty_recent.add_css_class("welcome-muted")
            left.append(empty_recent)
        else:
            for item in self._recent_items:
                rbtn = Gtk.Button()
                rbtn.add_css_class("welcome-compact-btn")
                rbtn.set_tooltip_text(item.path)
                rbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
                rtitle = Gtk.Label(label=item.name)
                rtitle.set_xalign(0.0)
                rtitle.set_ellipsize(Pango.EllipsizeMode.END)
                rbox.append(rtitle)

                rparent = Gtk.Label(label=item.parent_display)
                rparent.set_xalign(0.0)
                rparent.set_ellipsize(Pango.EllipsizeMode.MIDDLE)
                rparent.add_css_class("welcome-muted")
                rbox.append(rparent)
                rbtn.set_child(rbox)
                rbtn.connect(
                    "clicked",
                    lambda _b, path=item.path: self._trigger_action(
                        (lambda p=path: self._on_open_recent(p))
                        if callable(self._on_open_recent)
                        else None,
                        reason="open_recent",
                    ),
                )
                left.append(rbtn)
                self._recent_buttons.append(rbtn)

        left.append(_make_section_heading("LEARN & RESOURCES"))
        learn_grid = Gtk.Grid(column_spacing=8, row_spacing=8)
        learn_grid.set_column_homogeneous(True)

        self._guided_tour_btn = self._make_icon_compact_btn(
            "dialog-question-symbolic",
            "Guided Tour",
            lambda: self._trigger_action(on_guided_tour, reason="guided_tour"),
        )
        self._guided_tour_btn.set_tooltip_text(
            "Take an 8-step interactive beginner tour of EstiSketch"
        )
        self._video_tutorials_btn = self._make_icon_compact_btn(
            "media-playback-start-symbolic",
            "Video Tutorials",
            lambda: self._trigger_action(on_video_tutorials, reason="video_tutorials"),
        )
        self._video_tutorials_btn.set_tooltip_text(
            "Watch the EstiSketch Core Tutorial Series on YouTube"
            if VIDEO_TUTORIALS_URL
            else "Open in-app Starter Tutorials"
        )
        self._help_center_btn = self._make_icon_compact_btn(
            "help-browser-symbolic",
            "Help Center",
            lambda: self._trigger_action(on_help_center, reason="help_center"),
        )
        self._release_notes_btn = self._make_icon_compact_btn(
            "text-x-generic-symbolic",
            "Release Notes",
            self._open_release_notes_modal,
        )
        self._about_btn = self._make_icon_compact_btn(
            "dialog-information-symbolic",
            "About",
            lambda: self._trigger_action(on_about, reason="about"),
        )
        learn_grid.attach(self._guided_tour_btn, 0, 0, 2, 1)
        learn_grid.attach(self._video_tutorials_btn, 0, 1, 1, 1)
        learn_grid.attach(self._help_center_btn, 1, 1, 1, 1)
        learn_grid.attach(self._release_notes_btn, 0, 2, 1, 1)
        learn_grid.attach(self._about_btn, 1, 2, 1, 1)

        def _visit_website() -> None:
            if callable(on_visit_website):
                on_visit_website()
            else:
                open_external_url(WEBSITE_URL, self)

        self._website_btn = self._make_icon_compact_btn(
            "web-browser-symbolic",
            "EstiSketch Website (estisketch.com)",
            _visit_website,
        )
        self._website_btn.set_tooltip_text(
            "Visit https://estisketch.com for add-ons, updates, and EstiSketch Pro"
        )
        learn_grid.attach(self._website_btn, 0, 3, 2, 1)
        left.append(learn_grid)

        body.append(left)

        right = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        right.set_hexpand(True)

        right.append(_make_section_heading("EXAMPLE PROJECTS & TEMPLATES"))
        scrolled = Gtk.ScrolledWindow()
        scrolled.add_css_class("welcome-template-scroll")
        scrolled.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scrolled.set_min_content_height(min(150, self._geometry.template_max_height))
        scrolled.set_max_content_height(self._geometry.template_max_height)
        scrolled.set_propagate_natural_height(True)

        tpl_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        tpl_box.set_margin_top(8)
        tpl_box.set_margin_bottom(8)
        tpl_box.set_margin_start(8)
        tpl_box.set_margin_end(8)

        self._template_buttons: list[Gtk.Button] = []
        if not self._templates:
            no_tpl = Gtk.Label(label="No templates available")
            no_tpl.set_xalign(0.0)
            no_tpl.add_css_class("welcome-muted")
            tpl_box.append(no_tpl)
        else:
            for item in self._templates:
                tbtn = Gtk.Button()
                tbtn.add_css_class("welcome-template-btn")
                tbtn.set_tooltip_text(item.description)

                tcol = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
                top_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)

                ttitle = Gtk.Label()
                ttitle.set_markup(f"<b>{self._escape(item.title)}</b>")
                ttitle.set_xalign(0.0)
                ttitle.set_hexpand(True)
                ttitle.set_ellipsize(Pango.EllipsizeMode.END)
                top_row.append(ttitle)

                badge_text = item.badge or item.category
                if badge_text:
                    badge = Gtk.Label(label=badge_text)
                    badge.add_css_class("welcome-badge")
                    top_row.append(badge)
                tcol.append(top_row)

                tdesc = Gtk.Label(label=item.description)
                tdesc.set_xalign(0.0)
                tdesc.set_ellipsize(Pango.EllipsizeMode.END)
                tdesc.add_css_class("welcome-muted")
                tcol.append(tdesc)

                tbtn.set_child(tcol)
                tbtn.connect(
                    "clicked",
                    lambda _b, tpl=item: self._trigger_action(
                        (lambda t=tpl: self._on_select_template(t))
                        if callable(self._on_select_template)
                        else None,
                        reason="sample",
                    ),
                )
                tpl_box.append(tbtn)
                self._template_buttons.append(tbtn)

        scrolled.set_child(tpl_box)
        right.append(scrolled)

        if callable(on_browse_examples):
            self._browse_examples_btn = Gtk.Button(label="Browse All Example Projects...")
            self._browse_examples_btn.add_css_class("welcome-compact-btn")
            self._browse_examples_btn.set_tooltip_text(
                "Open the searchable Example Projects Gallery"
            )
            self._browse_examples_btn.connect(
                "clicked",
                lambda _b: self._trigger_action(on_browse_examples, reason="open_file"),
            )
            right.append(self._browse_examples_btn)

        right.append(
            _make_section_heading(f"WHAT'S NEW IN v{self._release_info.version}")
        )
        highlights_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=5)
        highlights_card.add_css_class("welcome-highlights-card")
        for bullet in self._release_info.highlights:
            hl_lbl = Gtk.Label(label=f"• {bullet}")
            hl_lbl.set_xalign(0.0)
            hl_lbl.set_wrap(True)
            hl_lbl.set_max_width_chars(56)
            hl_lbl.add_css_class("welcome-highlight-item")
            highlights_card.append(hl_lbl)
        right.append(highlights_card)

        body.append(right)
        return body

    def _make_icon_compact_btn(
        self,
        icon_name: str,
        label: str,
        on_click: Callable[[], None],
    ) -> Gtk.Button:
        """Create a compact button with a leading symbolic icon."""
        btn = Gtk.Button()
        btn.add_css_class("welcome-compact-btn")
        box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        img = Gtk.Image.new_from_icon_name(icon_name)
        img.set_pixel_size(15)
        box.append(img)
        lbl = Gtk.Label(label=label)
        lbl.set_xalign(0.0)
        box.append(lbl)
        btn.set_child(box)
        btn.connect("clicked", lambda _b: on_click())
        return btn

    def _build_footer(self) -> Gtk.Widget:
        """Build the bottom bar with startup checkbox and Close button."""
        footer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        footer.add_css_class("welcome-footer")

        self._startup_check = Gtk.CheckButton(
            label="Show Welcome Panel on startup"
        )
        self._startup_check.set_active(self._show_on_startup)
        self._startup_check.set_hexpand(True)
        self._startup_check.connect("toggled", self._on_startup_check_toggled)
        footer.append(self._startup_check)

        close_btn = Gtk.Button(label="Close")
        close_btn.add_css_class("welcome-footer-close")
        close_btn.connect("clicked", lambda _b: self.close())
        footer.append(close_btn)
        self._footer_close_btn = close_btn

        return footer

    def _on_startup_check_toggled(self, check: Gtk.CheckButton) -> None:
        self._show_on_startup = bool(check.get_active())
        if callable(self._on_toggle_show_on_startup):
            self._on_toggle_show_on_startup(self._show_on_startup)

    def _open_release_notes_modal(self) -> None:
        """Open a clean scrollable modal window displaying full release notes."""
        notes_win = Gtk.Window(
            title=f"{self._resolved_branding.app_title} v{self._release_info.version} — Release Notes",
            transient_for=self,
            modal=True,
        )
        notes_win.set_default_size(640, 480)
        _apply_window_icon(notes_win, self._resolved_branding)

        vbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        vbox.set_margin_top(14)
        vbox.set_margin_bottom(14)
        vbox.set_margin_start(14)
        vbox.set_margin_end(14)

        scrolled = Gtk.ScrolledWindow()
        scrolled.set_vexpand(True)
        text_view = Gtk.TextView()
        text_view.set_editable(False)
        text_view.set_cursor_visible(False)
        text_view.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
        text_view.set_left_margin(10)
        text_view.set_right_margin(10)
        text_view.set_top_margin(10)
        text_view.set_bottom_margin(10)
        text_view.get_buffer().set_text(
            self._release_info.raw_notes or "\n".join(self._release_info.highlights)
        )
        scrolled.set_child(text_view)
        vbox.append(scrolled)

        close_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        close_row.set_halign(Gtk.Align.END)
        done_btn = Gtk.Button(label="Close")
        done_btn.add_css_class("suggested-action")
        done_btn.connect("clicked", lambda _b: notes_win.close())
        close_row.append(done_btn)
        vbox.append(close_row)

        key_ctrl = Gtk.EventControllerKey.new()
        key_ctrl.connect(
            "key-pressed",
            lambda _c, kv, _kc, _st: (notes_win.close(), True)[1]
            if kv == Gdk.KEY_Escape
            else False,
        )
        notes_win.add_controller(key_ctrl)

        def _on_notes_close(_win: Gtk.Window) -> bool:
            notes_win.set_modal(False)
            notes_win.set_transient_for(None)
            GLib.idle_add(lambda: (self.present() if self.get_visible() else None, False)[1])
            return False

        notes_win.connect("close-request", _on_notes_close)
        notes_win.set_child(vbox)
        present_child_window(notes_win, self)
