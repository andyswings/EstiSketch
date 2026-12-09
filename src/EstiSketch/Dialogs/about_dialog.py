"""GTK4 About dialog and runtime version information for EstiSketch."""

from __future__ import annotations

from pathlib import Path
import os
import platform
import sys

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gdk, Gio, GLib, Gtk  # noqa: E402

from .. import native_3d  # noqa: E402
from ..version import (  # noqa: E402
    APP_AUTHORS,
    APP_COPYRIGHT,
    APP_DESCRIPTION,
    WEBSITE_URL,
    __version__,
)

_REPO_URL = "https://github.com/andyswings/EstiSketch"


def build_system_information() -> str:
    """Build a multi-line runtime and environment summary for the About dialog.

    Returns:
        Human-readable summary containing the EstiSketch version, Python
        version, host OS/architecture, GTK4 version, and native 3D status.
    """
    gtk_ver = (
        f"{Gtk.get_major_version()}."
        f"{Gtk.get_minor_version()}."
        f"{Gtk.get_micro_version()}"
    )
    native_status = (
        "Available"
        if native_3d.is_native_3d_available()
        else f"Unavailable ({native_3d.native_3d_load_error() or 'not loaded'})"
    )
    lines = [
        f"EstiSketch Version: {__version__}",
        f"Python: {sys.version.split()[0]} ({platform.machine()})",
        f"Platform: {platform.system()} {platform.release()}",
        f"GTK: {gtk_ver}",
        f"Native 3D Engine: {native_status}",
    ]
    return "\n".join(lines)


def create_about_dialog(parent: Gtk.Window | None) -> Gtk.AboutDialog:
    """Create and configure the modal GTK4 About EstiSketch dialog.

    Args:
        parent: Optional parent window to attach as transient parent.

    Returns:
        Configured ``Gtk.AboutDialog`` displaying version, description,
        license, website, and runtime system information.
    """
    dialog = Gtk.AboutDialog(
        transient_for=parent,
        modal=True,
        program_name="EstiSketch",
        version=__version__,
        comments=APP_DESCRIPTION,
        website=WEBSITE_URL,
        website_label="estisketch.com",
        authors=list(APP_AUTHORS),
        copyright=APP_COPYRIGHT,
        license_type=Gtk.License.MIT_X11,
        system_information=build_system_information(),
    )
    if hasattr(dialog, "add_credit_section"):
        dialog.add_credit_section("Source Code", [f"GitHub {_REPO_URL}"])

    fallback_icon = os.environ.get("FLATPAK_ID") or "estisketch"
    icon_path = Path(__file__).resolve().parent.parent / "Icons" / "estisketch.png"
    if icon_path.is_file():
        try:
            texture = Gdk.Texture.new_from_file(
                Gio.File.new_for_path(str(icon_path))
            )
            dialog.set_logo(texture)
        except (GLib.Error, OSError):
            dialog.set_logo_icon_name(fallback_icon)
    else:
        dialog.set_logo_icon_name(fallback_icon)

    return dialog
