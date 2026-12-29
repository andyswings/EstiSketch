"""Cross-platform GTK4 window presentation and popover-deferral helpers.

On macOS (GTK4's Quartz backend), two recurring issues affect menus and child windows:
1. Presenting a dialog or daughter window synchronously while a ``Gtk.Popover`` /
   ``Gtk.PopoverMenu`` still holds an active grab can suppress or immediately hide the
   new window.
2. Attaching a dialog as ``transient_for`` a main window (or omitting its owning
   ``Gtk.Application``) can leave the window trapped behind or suppressed by AppKit's
   ``addChildWindow:`` layering, especially when the parent is maximized or borderless.

The helpers here apply macOS-only mitigations while keeping Linux and Windows behavior
completely unchanged.
"""

from __future__ import annotations

import sys
from typing import Callable

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gio", "2.0")
from gi.repository import Gio, GLib, Gtk  # noqa: E402

_ACTIVE_FILE_DIALOGS: set[object] = set()


def retain_file_dialog(dialog: object) -> None:
    """Keep a strong Python reference to an active async ``Gtk.FileDialog``.

    Prevents premature garbage collection on macOS/PyGObject before the native
    panel finishes and invokes its completion callback.
    """
    _ACTIVE_FILE_DIALOGS.add(dialog)


def release_file_dialog(dialog: object) -> None:
    """Release a previously retained ``Gtk.FileDialog`` once its callback completes."""
    _ACTIVE_FILE_DIALOGS.discard(dialog)


def is_macos() -> bool:
    """Return ``True`` when running on macOS (``sys.platform == 'darwin'``)."""
    return sys.platform == "darwin"


def defer_after_popover(
    callback: Callable[..., object],
    *args: object,
    **kwargs: object,
) -> None:
    """Invoke ``callback`` immediately on Linux/Windows or on idle on macOS.

    Deferring via ``GLib.idle_add`` on macOS gives an open ``Gtk.PopoverMenu`` or
    ``Gtk.Popover`` time to finish popping down and releasing its Quartz grab before
    a dialog or child window is presented.
    """
    if is_macos():
        def _run() -> bool:
            callback(*args, **kwargs)
            return False

        GLib.idle_add(_run)
        return
    callback(*args, **kwargs)


def _resolve_application(parent: Gtk.Window | None) -> Gtk.Application | None:
    """Find the owning ``Gtk.Application`` from ``parent`` or the default app."""
    if parent is not None:
        get_app = getattr(parent, "get_application", None)
        if callable(get_app):
            app = get_app()
            if isinstance(app, Gtk.Application):
                return app
    default_app = Gio.Application.get_default()
    if isinstance(default_app, Gtk.Application):
        return default_app
    return None


def find_active_modal_window(
    parent: Gtk.Window | None = None,
    *,
    exclude: Gtk.Window | None = None,
) -> Gtk.Window | None:
    """Return the active visible modal ``Gtk.Window``, if any.

    When a non-modal child window is presented while another dialog (such as
    ``Settings``) holds a GTK4 modal grab, input and close buttons on the child
    window are blocked. Callers can promote the child window to be modal and
    transient for the returned window so GTK4 transfers the modal grab cleanly.
    """
    app = _resolve_application(parent)
    candidates: list[Gtk.Window] = []
    if app is not None:
        get_active = getattr(app, "get_active_window", None)
        if callable(get_active):
            active = get_active()
            if isinstance(active, Gtk.Window):
                candidates.append(active)
        get_windows = getattr(app, "get_windows", None)
        if callable(get_windows):
            for win in get_windows():
                if isinstance(win, Gtk.Window):
                    candidates.append(win)

    get_toplevels = getattr(Gtk.Window, "get_toplevels", None)
    if callable(get_toplevels):
        model = get_toplevels()
        n_items = model.get_n_items() if hasattr(model, "get_n_items") else 0
        for idx in range(n_items):
            item = model.get_item(idx)
            if isinstance(item, Gtk.Window):
                candidates.append(item)

    seen: set[int] = set()
    for win in candidates:
        if win is exclude or id(win) in seen:
            continue
        seen.add(id(win))
        if bool(win.get_visible()) and bool(win.get_modal()):
            return win
    return None


def present_child_window(
    window: Gtk.Window,
    parent: Gtk.Window | None = None,
    *,
    modal: bool | None = None,
) -> None:
    """Present a dialog or daughter window reliably across Linux, Windows, and macOS.

    On macOS, ensures the window is attached to the owning ``Gtk.Application``,
    clears ``transient_for`` to avoid Quartz ``addChildWindow:`` suppression/layering
    bugs, makes the window visible and presented, and schedules a follow-up idle
    ``present()`` so AppKit raises the window after any menu/popover grab tears down.

    On Linux and Windows, when ``modal`` is ``None`` and a visible modal dialog is
    already open, promotes ``window`` to be modal and transient for that active modal
    dialog so GTK4 transfers the modal grab cleanly instead of trapping input.
    """
    if modal is None:
        active_modal = find_active_modal_window(parent, exclude=window)
        if active_modal is not None:
            parent = active_modal
            modal = True

    app = _resolve_application(parent)
    if all((
        app is not None,
        hasattr(window, "get_application"),
        hasattr(window, "set_application"),
    )):
        if window.get_application() is None:
            window.set_application(app)

    if is_macos():
        if hasattr(window, "set_transient_for"):
            window.set_transient_for(None)
        if modal is not None and hasattr(window, "set_modal"):
            window.set_modal(bool(modal))
        if hasattr(window, "set_visible"):
            window.set_visible(True)
        window.present()

        def _raise_again() -> bool:
            try:
                get_vis = getattr(window, "get_visible", None)
                if not callable(get_vis) or get_vis():
                    window.present()
            except (AttributeError, RuntimeError):
                pass
            return False

        GLib.idle_add(_raise_again)
        return

    if all((
        parent is not None,
        hasattr(window, "set_transient_for"),
    )):
        if modal is True or window.get_transient_for() is None:
            window.set_transient_for(parent)
    if modal is not None and hasattr(window, "set_modal"):
        window.set_modal(bool(modal))
    window.present()
