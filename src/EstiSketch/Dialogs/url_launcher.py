"""Shared helper for opening external website URLs in GTK4 dialogs."""

from __future__ import annotations

import webbrowser

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gio", "2.0")
from gi.repository import Gio, GLib, Gtk  # noqa: E402


def open_external_url(url: str, parent: Gtk.Window | None = None) -> bool:
    """Open ``url`` in the user's default browser via GTK4 URI launcher or fallback.

    Args:
        url: Target HTTP/HTTPS URL to open.
        parent: Optional transient parent window for portal URI confirmation.

    Returns:
        ``True`` if launching the browser request succeeded or was dispatched,
        ``False`` when ``url`` is empty or all launch paths failed.
    """
    target = url.strip()
    if not target:
        return False

    if hasattr(Gtk, "UriLauncher"):
        try:
            launcher = Gtk.UriLauncher.new(target)

            def _on_launch(
                src: Gtk.UriLauncher,
                res: Gio.AsyncResult,
                _data: object,
            ) -> None:
                try:
                    src.launch_finish(res)
                except (GLib.Error, OSError):
                    webbrowser.open(target)

            launcher.launch(parent, None, _on_launch, None)
            return True
        except (GLib.Error, OSError, TypeError):
            pass

    try:
        if Gio.AppInfo.launch_default_for_uri(target, None):
            return True
    except (GLib.Error, OSError):
        pass

    return bool(webbrowser.open(target))
