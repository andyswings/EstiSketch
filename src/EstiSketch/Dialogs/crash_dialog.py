"""GTK4 dialog offering to inspect or submit a captured crash report."""

from __future__ import annotations

from typing import Callable

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gdk, GLib, Gtk  # noqa: E402

from ..crash_handler import CrashReport, scrub_user_paths  # noqa: E402


def create_crash_dialog(
    parent: Gtk.Window | None,
    report: CrashReport,
    *,
    on_report: Callable[[CrashReport], None],
    on_quit: Callable[[], None] | None = None,
) -> Gtk.Window:
    """Create a modal GTK4 crash prompt window for a live or previous-session crash.

    Args:
        parent: Parent window for modality.
        report: Scrubbed :class:`CrashReport` to summarize and attach on submit.
        on_report: Invoked with ``report`` when the user chooses ``Report Crash...``.
        on_quit: Optional callback invoked when the user chooses ``Quit``.

    Returns:
        Configured ``Gtk.Window`` ready to ``present()``.
    """
    window = Gtk.Window(
        title="EstiSketch Encountered an Error",
        transient_for=parent,
        modal=True,
    )
    window.set_default_size(540, 360)
    window.set_resizable(True)

    outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
    window.set_child(outer)

    body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
    body.set_margin_start(18)
    body.set_margin_end(18)
    body.set_margin_top(16)
    body.set_margin_bottom(14)
    body.set_vexpand(True)
    outer.append(body)

    heading = Gtk.Label()
    heading_text = (
        "EstiSketch closed unexpectedly during your previous session"
        if report.is_previous_session
        else "EstiSketch encountered an unexpected error"
    )
    heading.set_markup(
        f"<span size='large'><b>{GLib.markup_escape_text(heading_text)}</b></span>"
    )
    heading.set_xalign(0.0)
    heading.set_wrap(True)
    body.append(heading)

    lead_text = (
        "A crash trace was saved before the app exited. You can submit a bug report "
        "with this trace attached, or dismiss this notice."
        if report.is_previous_session
        else "An error log has been saved. You can report this crash so it can be "
        "fixed, save your work, or continue using EstiSketch."
    )
    lead_lbl = Gtk.Label(label=lead_text)
    lead_lbl.set_xalign(0.0)
    lead_lbl.set_wrap(True)
    body.append(lead_lbl)

    summary_lbl = Gtk.Label(label=report.summary)
    summary_lbl.set_xalign(0.0)
    summary_lbl.set_wrap(True)
    summary_lbl.set_selectable(True)
    summary_lbl.add_css_class("monospace")
    body.append(summary_lbl)

    if report.log_path is not None:
        log_lbl = Gtk.Label(
            label=f"Saved crash log: {scrub_user_paths(str(report.log_path))}"
        )
        log_lbl.set_xalign(0.0)
        log_lbl.set_wrap(True)
        log_lbl.add_css_class("dim-label")
        body.append(log_lbl)

    expander = Gtk.Expander(label="Show technical details")
    expander.set_vexpand(True)
    scroll = Gtk.ScrolledWindow()
    scroll.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
    scroll.set_min_content_height(180)
    scroll.set_vexpand(True)

    details_tv = Gtk.TextView()
    details_tv.set_editable(False)
    details_tv.set_monospace(True)
    details_tv.set_wrap_mode(Gtk.WrapMode.NONE)
    details_tv.set_top_margin(6)
    details_tv.set_bottom_margin(6)
    details_tv.set_left_margin(8)
    details_tv.set_right_margin(8)
    details_tv.get_buffer().set_text(report.traceback_text)
    scroll.set_child(details_tv)
    expander.set_child(scroll)
    body.append(expander)

    copy_status = Gtk.Label()
    copy_status.set_xalign(0.0)
    copy_status.add_css_class("dim-label")
    body.append(copy_status)

    outer.append(Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL))
    footer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    footer.set_margin_start(14)
    footer.set_margin_end(14)
    footer.set_margin_top(10)
    footer.set_margin_bottom(10)
    outer.append(footer)

    copy_btn = Gtk.Button(label="Copy Details")
    footer.append(copy_btn)

    spacer = Gtk.Box()
    spacer.set_hexpand(True)
    footer.append(spacer)

    if not report.is_previous_session and on_quit is not None:
        quit_btn = Gtk.Button(label="Quit")
        quit_btn.add_css_class("destructive-action")

        def _on_quit_clicked(_btn: Gtk.Button) -> None:
            window.close()
            on_quit()

        quit_btn.connect("clicked", _on_quit_clicked)
        footer.append(quit_btn)

    dismiss_label = "Dismiss" if report.is_previous_session else "Continue"
    dismiss_btn = Gtk.Button(label=dismiss_label)
    dismiss_btn.connect("clicked", lambda _b: window.close())
    footer.append(dismiss_btn)

    report_btn = Gtk.Button(label="Report Crash...")
    report_btn.add_css_class("suggested-action")

    def _on_report_clicked(_btn: Gtk.Button) -> None:
        window.close()
        on_report(report)

    report_btn.connect("clicked", _on_report_clicked)
    footer.append(report_btn)

    def _on_copy_clicked(_btn: Gtk.Button) -> None:
        display = Gdk.Display.get_default()
        if display is None:
            copy_status.set_text("Clipboard unavailable on current display.")
            return
        display.get_clipboard().set(report.traceback_text)
        copy_status.set_text("Copied crash details to clipboard.")

    copy_btn.connect("clicked", _on_copy_clicked)

    key_ctrl = Gtk.EventControllerKey.new()
    key_ctrl.connect(
        "key-pressed",
        lambda _c, kv, _kc, _st: (
            (window.close(), True)[1] if kv == Gdk.KEY_Escape else False
        ),
    )
    window.add_controller(key_ctrl)

    return window
