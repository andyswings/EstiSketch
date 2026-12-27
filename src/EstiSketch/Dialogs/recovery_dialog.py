"""GTK4 startup crash-recovery prompt dialog."""

from __future__ import annotations

from datetime import datetime
from typing import Callable

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import GLib, Gtk  # noqa: E402

from .window_utils import present_child_window  # noqa: E402
from ..autosave import RecoveryEntry  # noqa: E402


def _format_local_timestamp(iso_utc: str) -> str:
    """Format an ISO-8601 UTC timestamp for display in local time."""
    if not iso_utc:
        return "Unknown time"
    try:
        dt = datetime.fromisoformat(iso_utc.replace("Z", "+00:00"))
        local_dt = dt.astimezone()
        return local_dt.strftime("%Y-%m-%d %H:%M:%S")
    except ValueError:
        return iso_utc


def _format_size(size_bytes: int) -> str:
    """Format a byte size in human-readable KB/MB."""
    if size_bytes < 1024:
        return f"{size_bytes} B"
    kb = size_bytes / 1024.0
    if kb < 1024.0:
        return f"{kb:.1f} KB"
    return f"{kb / 1024.0:.2f} MB"


def show_recovery_dialog(
    parent: Gtk.Window | None,
    entries: list[RecoveryEntry],
    on_recover: Callable[[RecoveryEntry], None],
    on_discard_all: Callable[[list[RecoveryEntry]], None],
) -> Gtk.Dialog:
    """Present recoverable auto-saved sessions and invoke the chosen callback."""
    dialog = Gtk.Dialog(
        title="Recover Unsaved Work",
        transient_for=parent,
        modal=True,
    )
    dialog.set_default_size(560, 360)
    dialog.add_buttons(
        "Discard All",
        Gtk.ResponseType.REJECT,
        "Decide Later",
        Gtk.ResponseType.CANCEL,
        "Recover Selected",
        Gtk.ResponseType.ACCEPT,
    )

    recover_btn = dialog.get_widget_for_response(Gtk.ResponseType.ACCEPT)
    if recover_btn is not None:
        recover_btn.add_css_class("suggested-action")
    discard_btn = dialog.get_widget_for_response(Gtk.ResponseType.REJECT)
    if discard_btn is not None:
        discard_btn.add_css_class("destructive-action")

    content = dialog.get_content_area()
    content.set_spacing(12)
    content.set_margin_start(16)
    content.set_margin_end(16)
    content.set_margin_top(16)
    content.set_margin_bottom(12)

    header = Gtk.Label(
        label=(
            "EstiSketch found unsaved auto-recovery snapshot(s) from a previous "
            "session that did not close cleanly. Choose a snapshot to restore:"
        )
    )
    header.set_xalign(0.0)
    header.set_wrap(True)
    content.append(header)

    scrolled = Gtk.ScrolledWindow()
    scrolled.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
    scrolled.set_hexpand(True)
    scrolled.set_vexpand(True)
    content.append(scrolled)

    listbox = Gtk.ListBox()
    listbox.set_selection_mode(Gtk.SelectionMode.SINGLE)
    listbox.add_css_class("boxed-list")
    scrolled.set_child(listbox)

    row_to_entry: dict[Gtk.ListBoxRow, RecoveryEntry] = {}
    for entry in entries:
        row = Gtk.ListBoxRow()
        row_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        row_box.set_margin_start(10)
        row_box.set_margin_end(10)
        row_box.set_margin_top(8)
        row_box.set_margin_bottom(8)

        title_lbl = Gtk.Label()
        title_lbl.set_markup(f"<b>{GLib.markup_escape_text(entry.project_name)}</b>")
        title_lbl.set_xalign(0.0)
        row_box.append(title_lbl)

        location = entry.source_filepath if entry.source_filepath else "Unsaved new project"
        meta_lbl = Gtk.Label(
            label=(
                f"{location}  •  {_format_local_timestamp(entry.saved_utc)}  "
                f"•  {_format_size(entry.size_bytes)}"
            )
        )
        meta_lbl.set_xalign(0.0)
        meta_lbl.set_wrap(True)
        meta_lbl.add_css_class("dim-label")
        row_box.append(meta_lbl)

        row.set_child(row_box)
        listbox.append(row)
        row_to_entry[row] = entry

    first_row = listbox.get_row_at_index(0)
    if first_row is not None:
        listbox.select_row(first_row)

    def _on_response(dlg: Gtk.Dialog, response: Gtk.ResponseType) -> None:
        selected_row = listbox.get_selected_row()
        selected_entry = (
            row_to_entry.get(selected_row) if selected_row is not None else None
        )
        dlg.destroy()
        if response == Gtk.ResponseType.ACCEPT and selected_entry is not None:
            on_recover(selected_entry)
        elif response == Gtk.ResponseType.REJECT:
            on_discard_all(list(entries))

    dialog.connect("response", _on_response)
    present_child_window(dialog, parent)
    return dialog
