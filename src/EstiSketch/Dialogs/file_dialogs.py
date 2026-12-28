"""Cross-platform GTK4 file chooser helpers with double-click activation on Linux."""

from __future__ import annotations

import os
import sys
import warnings
from typing import Callable

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gio, Gtk  # noqa: E402

from .window_utils import release_file_dialog, retain_file_dialog  # noqa: E402


def find_activatable_file_views(root: Gtk.Widget) -> list[Gtk.Widget]:
    """Return nested ``ColumnView`` or ``GridView`` widgets inside a GTK4 chooser."""
    views: list[Gtk.Widget] = []
    child = root.get_first_child()
    while child is not None:
        if isinstance(child, (Gtk.ColumnView, Gtk.GridView)):
            views.append(child)
        views.extend(find_activatable_file_views(child))
        child = child.get_next_sibling()
    return views


def _selected_regular_file(chooser: object) -> str | None:
    """Return path if the chooser's current selection is an existing regular file."""
    gfile = chooser.get_file() if hasattr(chooser, "get_file") else None
    path = gfile.get_path() if gfile is not None else None
    if path and os.path.isfile(path):
        return path
    return None


def _attach_filters_to_chooser(
    dialog: Gtk.FileChooserDialog,
    filters: list[Gtk.FileFilter],
    default_filter: Gtk.FileFilter | None,
) -> None:
    """Attach GTK file filters and active filter onto ``Gtk.FileChooserDialog``."""
    for flt in filters:
        dialog.add_filter(flt)
    target = default_filter if default_filter is not None else (filters[0] if filters else None)
    if target is not None:
        dialog.set_filter(target)


def _open_via_native_file_dialog(
    parent: Gtk.Window | None,
    title: str,
    filters: list[Gtk.FileFilter],
    on_selected: Callable[[str], None],
    *,
    default_filter: Gtk.FileFilter | None = None,
    initial_folder: str | os.PathLike[str] | None = None,
) -> Gtk.FileDialog:
    """Open file using ``Gtk.FileDialog`` (used on Windows where double-click is native)."""
    dlg = Gtk.FileDialog.new()
    dlg.set_title(title)
    dlg.set_modal(True)
    if initial_folder and os.path.isdir(initial_folder):
        dlg.set_initial_folder(Gio.File.new_for_path(os.fspath(initial_folder)))
    if filters:
        store = Gio.ListStore.new(Gtk.FileFilter)
        for flt in filters:
            store.append(flt)
        dlg.set_filters(store)
        dlg.set_default_filter(default_filter or filters[0])

    def _on_done(obj: Gtk.FileDialog, result: Gio.AsyncResult, _user_data: object) -> None:
        try:
            gfile = obj.open_finish(result)
        except Exception:
            return
        finally:
            release_file_dialog(obj)
        path = gfile.get_path() if gfile is not None else None
        if path:
            on_selected(path)

    retain_file_dialog(dlg)
    dlg.open(parent, None, _on_done, None)
    return dlg


def open_file_dialog(
    parent: Gtk.Window | None,
    title: str,
    filters: list[Gtk.FileFilter],
    on_selected: Callable[[str], None],
    *,
    default_filter: Gtk.FileFilter | None = None,
    initial_folder: str | os.PathLike[str] | None = None,
) -> Gtk.FileChooserDialog | Gtk.FileDialog:
    """Open an existing file with reliable double-click activation on Linux.

    On Windows and macOS, native file dialogs launched via ``Gtk.FileDialog``
    already open files on double-click. On Linux/GTK4 (e.g.
    ``xdg-desktop-portal-gnome`` under Ubuntu/GNOME), ``Gtk.FileDialog`` often
    leaves double-click selection unhandled, so we present an in-process
    ``Gtk.FileChooserDialog`` with default ``ACCEPT`` response and bind
    ``activate`` on its internal file list/grid views.
    """
    folder_str = os.fspath(initial_folder) if initial_folder else None
    if sys.platform in ("win32", "darwin"):
        return _open_via_native_file_dialog(
            parent,
            title,
            filters,
            on_selected,
            default_filter=default_filter,
            initial_folder=folder_str,
        )

    with warnings.catch_warnings():
        warnings.simplefilter("ignore", DeprecationWarning)
        dialog = Gtk.FileChooserDialog(
            title=title,
            transient_for=parent,
            modal=True,
            action=Gtk.FileChooserAction.OPEN,
        )
        dialog.add_button("Cancel", Gtk.ResponseType.CANCEL)
        dialog.add_button("Open", Gtk.ResponseType.ACCEPT)
        dialog.set_default_response(Gtk.ResponseType.ACCEPT)
        if folder_str and os.path.isdir(folder_str):
            dialog.set_current_folder(Gio.File.new_for_path(folder_str))
        if filters:
            _attach_filters_to_chooser(dialog, filters, default_filter)

    handled = False
    connected_views: set[int] = set()
    connected_stacks: set[int] = set()

    def _finish(path: str | None) -> None:
        nonlocal handled
        if handled:
            return
        handled = True
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", DeprecationWarning)
            dialog.destroy()
        if path:
            on_selected(path)

    def _on_view_activated(_view: Gtk.Widget, _pos: int) -> None:
        if handled:
            return
        path = _selected_regular_file(dialog)
        if path is not None:
            _finish(path)

    def _find_stacks(root: Gtk.Widget) -> list[Gtk.Stack]:
        stacks: list[Gtk.Stack] = []
        child = root.get_first_child()
        while child is not None:
            if isinstance(child, Gtk.Stack):
                stacks.append(child)
            stacks.extend(_find_stacks(child))
            child = child.get_next_sibling()
        return stacks

    def _hook_views(*_args: object) -> None:
        for view in find_activatable_file_views(dialog):
            vid = id(view)
            if vid not in connected_views:
                connected_views.add(vid)
                view.connect_after("activate", _on_view_activated)
        for stack in _find_stacks(dialog):
            sid = id(stack)
            if sid not in connected_stacks:
                connected_stacks.add(sid)
                stack.connect("notify::visible-child", _hook_views)

    _hook_views()
    dialog.connect("map", _hook_views)

    def _on_response(dlg: Gtk.FileChooserDialog, response: Gtk.ResponseType) -> None:
        path: str | None = None
        if response in (Gtk.ResponseType.ACCEPT, Gtk.ResponseType.OK):
            gfile = dlg.get_file()
            path = gfile.get_path() if gfile is not None else None
        _finish(path)

    dialog.connect("response", _on_response)
    dialog.present()
    _hook_views()
    return dialog
