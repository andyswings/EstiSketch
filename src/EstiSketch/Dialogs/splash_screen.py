"""Startup splash screen dialog displaying EstiSketch branding and loading progress."""

from __future__ import annotations

from pathlib import Path

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gdk, Gio, Gtk  # noqa: E402

from ..plugins.api import BrandingSpec  # noqa: E402
from ..version import APP_DESCRIPTION, __version__  # noqa: E402


def get_splash_image_path(override_path: Path | str | None = None) -> Path:
    """Return the filesystem path to the active startup splash image."""
    if override_path:
        candidate = Path(override_path)
        if candidate.is_file():
            return candidate
    return Path(__file__).resolve().parent.parent / "Resources" / "splash.jpeg"


_SPLASH_CSS = b"""
.splash-window {
    background-color: #1e242b;
    color: #f2f5f8;
    border-radius: 12px;
    border: 1px solid rgba(255, 255, 255, 0.14);
}
.splash-body {
    padding: 16px 20px 18px 20px;
}
.splash-title {
    font-size: 22px;
    font-weight: 700;
    color: #ffffff;
}
.splash-version {
    font-size: 12px;
    font-weight: 600;
    color: #9bc4ff;
    background-color: rgba(88, 148, 255, 0.18);
    border-radius: 6px;
    padding: 3px 8px;
}
.splash-description {
    font-size: 13px;
    color: #cfd8e3;
}
.splash-status {
    font-size: 12px;
    color: #9aa7b8;
}
.splash-progress progressbar trough {
    min-height: 8px;
    border-radius: 4px;
    background-color: rgba(255, 255, 255, 0.12);
}
.splash-progress progressbar progress {
    min-height: 8px;
    border-radius: 4px;
    background-color: #4b94ff;
}
"""


class SplashScreen(Gtk.Window):
    """Undecorated startup splash window showing image, metadata, and progress bar."""

    def __init__(
        self,
        application: Gtk.Application | None = None,
        *,
        branding: BrandingSpec | None = None,
    ) -> None:
        """Create the splash window.

        Args:
            application: Optional owning ``Gtk.Application`` instance.
            branding: Optional plugin branding override (title, splash image, icon).
        """
        super().__init__(application=application)
        app_title = (
            branding.app_title.strip()
            if branding is not None and branding.app_title and branding.app_title.strip()
            else "EstiSketch"
        )
        self._app_title: str = app_title
        self.set_title(app_title)
        self.set_decorated(False)
        self.set_resizable(False)
        self.set_default_size(560, -1)
        self.add_css_class("splash-window")

        self._fraction: float = 0.0
        self._status_text: str = f"Starting {app_title}..."

        display = Gdk.Display.get_default()
        if display is not None:
            provider = Gtk.CssProvider()
            provider.load_from_data(_SPLASH_CSS)
            Gtk.StyleContext.add_provider_for_display(
                display,
                provider,
                Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION,
            )
            if branding is not None and branding.app_icon_path:
                icon_file = Path(branding.app_icon_path)
                if icon_file.is_file():
                    icon_theme = Gtk.IconTheme.get_for_display(display)
                    search_paths = set(icon_theme.get_search_path() or ())
                    icon_dir = str(icon_file.parent)
                    if icon_dir not in search_paths:
                        icon_theme.add_search_path(icon_dir)
                    icon_name = (branding.app_icon_name or icon_file.stem).strip()
                    if icon_name:
                        self.set_icon_name(icon_name)

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self.set_child(root)

        img_path = get_splash_image_path(
            branding.splash_image_path if branding is not None else None
        )
        self._splash_image_path: Path = img_path
        if img_path.is_file():
            picture = Gtk.Picture.new_for_file(Gio.File.new_for_path(str(img_path)))
            picture.set_can_shrink(True)
            if hasattr(picture, "set_content_fit") and hasattr(Gtk, "ContentFit"):
                picture.set_content_fit(Gtk.ContentFit.COVER)
            picture.set_size_request(560, 320)
            root.append(picture)

        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        body.add_css_class("splash-body")
        root.append(body)

        header = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        header.set_valign(Gtk.Align.CENTER)
        title_label = Gtk.Label(label=app_title)
        title_label.set_xalign(0.0)
        title_label.set_hexpand(True)
        title_label.add_css_class("splash-title")
        header.append(title_label)

        version_label = Gtk.Label(label=f"v{__version__}")
        version_label.add_css_class("splash-version")
        header.append(version_label)
        body.append(header)

        desc_label = Gtk.Label(label=APP_DESCRIPTION)
        desc_label.set_xalign(0.0)
        desc_label.set_wrap(True)
        desc_label.set_max_width_chars(64)
        desc_label.add_css_class("splash-description")
        body.append(desc_label)

        self._status_label = Gtk.Label(label=self._status_text)
        self._status_label.set_xalign(0.0)
        self._status_label.set_margin_top(6)
        self._status_label.add_css_class("splash-status")
        body.append(self._status_label)

        self._progress_bar = Gtk.ProgressBar()
        self._progress_bar.add_css_class("splash-progress")
        self._progress_bar.set_fraction(0.0)
        body.append(self._progress_bar)

    @property
    def app_title(self) -> str:
        """Active application title shown on the splash window."""
        return self._app_title

    @property
    def splash_image_path(self) -> Path:
        """Resolved filesystem path of the rendered splash image."""
        return self._splash_image_path

    @property
    def progress(self) -> float:
        """Current clamped progress fraction in ``[0.0, 1.0]``."""
        return self._fraction

    @property
    def status_text(self) -> str:
        """Current loading status text displayed above the progress bar."""
        return self._status_text

    def set_progress(self, fraction: float, status: str) -> None:
        """Update the loading progress bar fraction and status message.

        Args:
            fraction: Progress value in ``[0.0, 1.0]`` (clamped automatically).
            status: Human-readable status text describing the current startup step.
        """
        clamped = max(0.0, min(1.0, float(fraction)))
        self._fraction = clamped
        self._status_text = str(status)
        self._progress_bar.set_fraction(clamped)
        self._status_label.set_label(self._status_text)
