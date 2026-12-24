"""GTK4 In-App Bug Reporter window with automatic current-view capture."""

from __future__ import annotations

import webbrowser

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gdk, Gio, GLib, Gtk  # noqa: E402

from ..bug_report import (  # noqa: E402
    BugReportInput,
    build_github_issue_url,
    collect_diagnostics,
    default_bundle_filename,
    format_bug_report_markdown,
    write_bug_report_bundle,
)
from ..bug_report_capture import (  # noqa: E402
    Canvas2DCaptureSource,
    capture_current_view_png,
)
from ..image_export import Snapshot3DSource  # noqa: E402


def _escape(text: str) -> str:
    return GLib.markup_escape_text(text or "")


def _read_text_view(text_view: Gtk.TextView) -> str:
    buf = text_view.get_buffer()
    start, end = buf.get_bounds()
    return buf.get_text(start, end, False).strip()


def _make_text_view(placeholder_text: str, height: int = 90) -> Gtk.TextView:
    tv = Gtk.TextView()
    tv.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
    tv.set_top_margin(6)
    tv.set_bottom_margin(6)
    tv.set_left_margin(8)
    tv.set_right_margin(8)
    tv.set_size_request(-1, height)
    tv.set_tooltip_text(placeholder_text)
    return tv


def create_bug_report_dialog(
    parent: Gtk.Window | None,
    *,
    canvas: Canvas2DCaptureSource,
    view_mode: str = "2d",
    viewport_3d: Snapshot3DSource | None = None,
    config: object | None = None,
    current_filepath: str = "",
    window_size: tuple[int, int] | None = None,
    initial_title: str = "",
    initial_description: str = "",
    initial_crash_log: str = "",
    window_title: str = "Report a Bug",
) -> Gtk.Window:
    """Create the EstiSketch Bug Reporter window with captured view & diagnostics.

    Automatically captures the active view (``2d``, ``3d``, or ``split``) and
    collects system, canvas, level, layer, and object diagnostics. Users can
    save a self-contained ``.zip`` bundle, copy GitHub-ready Markdown, or open
    GitHub Issues directly in their browser.
    """
    window = Gtk.Window(
        title=window_title,
        transient_for=parent,
        modal=True,
    )
    window.set_default_size(720, 740)
    window.set_resizable(True)

    diagnostics = collect_diagnostics(
        canvas,
        view_mode=view_mode,
        config=config,
        current_filepath=current_filepath,
        window_size=window_size,
    )
    captured_png: list[bytes | None] = [None]
    capture_warning: list[str | None] = [None]

    outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
    window.set_child(outer)

    scroll = Gtk.ScrolledWindow()
    scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
    scroll.set_vexpand(True)
    outer.append(scroll)

    body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
    body.set_margin_start(18)
    body.set_margin_end(18)
    body.set_margin_top(16)
    body.set_margin_bottom(14)
    scroll.set_child(body)

    header_lbl = Gtk.Label()
    header_lbl.set_markup(
        "<span size='large'><b>Report a Bug to EstiSketch</b></span>"
    )
    header_lbl.set_xalign(0.0)
    body.append(header_lbl)

    intro_lbl = Gtk.Label(
        label=(
            "EstiSketch automatically captures your current viewport, active layers, "
            "and diagnostic summary so issues are quick to reproduce. Save a Bug Bundle "
            "(.zip) to attach to a GitHub issue, or copy the Markdown summary."
        )
    )
    intro_lbl.set_xalign(0.0)
    intro_lbl.set_wrap(True)
    intro_lbl.add_css_class("dim-label")
    body.append(intro_lbl)

    # Screenshot preview card
    shot_frame = Gtk.Frame()
    shot_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
    shot_box.set_margin_start(10)
    shot_box.set_margin_end(10)
    shot_box.set_margin_top(8)
    shot_box.set_margin_bottom(8)
    shot_frame.set_child(shot_box)

    shot_header = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    include_shot_chk = Gtk.CheckButton(
        label=f"Include current view screenshot ({view_mode.upper()} mode)"
    )
    include_shot_chk.set_active(True)
    include_shot_chk.set_hexpand(True)
    shot_header.append(include_shot_chk)

    recapture_btn = Gtk.Button(label="Recapture View")
    shot_header.append(recapture_btn)
    shot_box.append(shot_header)

    preview_pic = Gtk.Picture()
    preview_pic.set_can_shrink(True)
    preview_pic.set_content_fit(Gtk.ContentFit.CONTAIN)
    preview_pic.set_size_request(-1, 200)
    shot_box.append(preview_pic)

    shot_status_lbl = Gtk.Label()
    shot_status_lbl.set_xalign(0.0)
    shot_status_lbl.set_wrap(True)
    shot_status_lbl.add_css_class("dim-label")
    shot_box.append(shot_status_lbl)

    body.append(shot_frame)

    # Summary title
    title_lbl = Gtk.Label()
    title_lbl.set_markup("<b>Short Summary *</b>")
    title_lbl.set_xalign(0.0)
    body.append(title_lbl)

    title_entry = Gtk.Entry()
    title_entry.set_placeholder_text("e.g., Moving interior wall disconnects corner room tag")
    if initial_title:
        title_entry.set_text(initial_title)
    body.append(title_entry)

    # Description
    desc_lbl = Gtk.Label()
    desc_lbl.set_markup("<b>What happened? (Observed vs. Expected) *</b>")
    desc_lbl.set_xalign(0.0)
    body.append(desc_lbl)

    desc_scroll = Gtk.ScrolledWindow()
    desc_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
    desc_scroll.set_min_content_height(90)
    desc_scroll.add_css_class("frame")
    desc_tv = _make_text_view("Describe what happened and what you expected to see.")
    if initial_description:
        desc_tv.get_buffer().set_text(initial_description)
    desc_scroll.set_child(desc_tv)
    body.append(desc_scroll)

    # Steps to reproduce
    steps_lbl = Gtk.Label()
    steps_lbl.set_markup("<b>Steps to Reproduce</b>")
    steps_lbl.set_xalign(0.0)
    body.append(steps_lbl)

    steps_scroll = Gtk.ScrolledWindow()
    steps_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
    steps_scroll.set_min_content_height(76)
    steps_scroll.add_css_class("frame")
    steps_tv = _make_text_view("1. Open project...\n2. Select tool...\n3. Observe issue.")
    steps_scroll.set_child(steps_tv)
    body.append(steps_scroll)

    # Optional project inclusion
    include_proj_chk = Gtk.CheckButton(
        label="Include a copy of the current project (.esk) in saved bug bundle"
    )
    include_proj_chk.set_active(False)
    include_proj_chk.set_tooltip_text(
        "Unchecked by default to protect private plans. Enable to attach project.esk."
    )
    body.append(include_proj_chk)

    # Expandable diagnostics preview
    diag_label = (
        "Included Diagnostics & Crash Log"
        if initial_crash_log.strip()
        else "Included Diagnostics (System, View, Levels & Layers)"
    )
    diag_expander = Gtk.Expander(label=diag_label)
    diag_scroll = Gtk.ScrolledWindow()
    diag_scroll.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
    diag_scroll.set_min_content_height(180)
    diag_tv = Gtk.TextView()
    diag_tv.set_editable(False)
    diag_tv.set_monospace(True)
    diag_tv.set_wrap_mode(Gtk.WrapMode.NONE)
    diag_tv.set_top_margin(6)
    diag_tv.set_bottom_margin(6)
    diag_tv.set_left_margin(8)
    diag_tv.set_right_margin(8)
    diag_scroll.set_child(diag_tv)
    diag_expander.set_child(diag_scroll)
    body.append(diag_expander)

    status_lbl = Gtk.Label()
    status_lbl.set_xalign(0.0)
    status_lbl.set_wrap(True)
    body.append(status_lbl)

    def _current_input() -> BugReportInput:
        return BugReportInput(
            title=title_entry.get_text().strip(),
            description=_read_text_view(desc_tv),
            steps_to_reproduce=_read_text_view(steps_tv),
            include_screenshot=include_shot_chk.get_active(),
            include_project=include_proj_chk.get_active(),
            crash_log=initial_crash_log,
        )

    def _refresh_diag_preview(*_args: object) -> None:
        md = format_bug_report_markdown(_current_input(), diagnostics)
        diag_tv.get_buffer().set_text(md)

    def _refresh_screenshot(*_args: object) -> None:
        png, warn = capture_current_view_png(
            canvas,
            view_mode=view_mode,
            viewport_3d=viewport_3d,
        )
        captured_png[0] = png
        capture_warning[0] = warn
        if png is not None:
            try:
                texture = Gdk.Texture.new_from_bytes(GLib.Bytes.new(png))
                preview_pic.set_paintable(texture)
                preview_pic.set_visible(include_shot_chk.get_active())
                kb = len(png) / 1024.0
                msg = f"Captured current view ({kb:.1f} KB PNG)."
                if warn:
                    msg = f"{msg} Note: {warn}"
                shot_status_lbl.set_text(msg)
            except Exception as exc:
                preview_pic.set_visible(False)
                shot_status_lbl.set_text(f"Screenshot preview unavailable: {exc}")
        else:
            preview_pic.set_paintable(None)
            preview_pic.set_visible(False)
            shot_status_lbl.set_text(warn or "Screenshot capture returned no image.")

    include_shot_chk.connect(
        "toggled",
        lambda _b: (
            preview_pic.set_visible(
                include_shot_chk.get_active() and captured_png[0] is not None
            ),
            _refresh_diag_preview(),
        ),
    )
    include_proj_chk.connect("toggled", lambda _b: _refresh_diag_preview())
    title_entry.connect("changed", _refresh_diag_preview)
    desc_tv.get_buffer().connect("changed", _refresh_diag_preview)
    steps_tv.get_buffer().connect("changed", _refresh_diag_preview)
    recapture_btn.connect("clicked", _refresh_screenshot)

    # Bottom action bar
    outer.append(Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL))
    footer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    footer.set_margin_start(14)
    footer.set_margin_end(14)
    footer.set_margin_top(10)
    footer.set_margin_bottom(10)
    outer.append(footer)

    copy_btn = Gtk.Button(label="Copy Markdown")
    footer.append(copy_btn)

    github_btn = Gtk.Button(label="Open GitHub Issues")
    footer.append(github_btn)

    spacer = Gtk.Box()
    spacer.set_hexpand(True)
    footer.append(spacer)

    save_btn = Gtk.Button(label="Save Bug Bundle (.zip)...")
    save_btn.add_css_class("suggested-action")
    footer.append(save_btn)

    close_btn = Gtk.Button(label="Close")
    close_btn.connect("clicked", lambda _b: window.close())
    footer.append(close_btn)

    def _set_status(msg: str, *, is_error: bool = False) -> None:
        if is_error:
            status_lbl.set_markup(f"<span foreground='#e01b24'>{_escape(msg)}</span>")
        else:
            status_lbl.set_markup(f"<span foreground='#2ec27e'>{_escape(msg)}</span>")

    def _on_copy_clicked(_btn: Gtk.Button) -> None:
        md = format_bug_report_markdown(_current_input(), diagnostics)
        display = Gdk.Display.get_default()
        if display is None:
            _set_status("Clipboard unavailable on current display.", is_error=True)
            return
        display.get_clipboard().set(md)
        _set_status("Bug report Markdown copied to clipboard.")

    def _on_github_clicked(_btn: Gtk.Button) -> None:
        url = build_github_issue_url(_current_input(), diagnostics)
        try:
            launcher = Gtk.UriLauncher.new(url)

            def _on_launch(
                src: Gtk.UriLauncher,
                res: Gio.AsyncResult,
                _data: object,
            ) -> None:
                try:
                    src.launch_finish(res)
                    _set_status(
                        "Opened GitHub Issues in browser. Attach your saved .zip bundle if needed."
                    )
                except Exception:
                    if webbrowser.open(url):
                        _set_status("Opened GitHub Issues in browser.")
                    else:
                        _set_status("Unable to open browser automatically.", is_error=True)

            launcher.launch(window, None, _on_launch, None)
        except Exception:
            if webbrowser.open(url):
                _set_status("Opened GitHub Issues in browser.")
            else:
                _set_status("Unable to open browser automatically.", is_error=True)

    def _on_save_clicked(_btn: Gtk.Button) -> None:
        report_input = _current_input()
        if not report_input.title:
            _set_status("Please enter a short summary before saving the bundle.", is_error=True)
            title_entry.grab_focus()
            return

        dlg = Gtk.FileDialog.new()
        dlg.set_title("Save EstiSketch Bug Report Bundle")
        dlg.set_modal(True)
        dlg.set_initial_name(default_bundle_filename())

        filt = Gtk.FileFilter()
        filt.set_name("ZIP Bug Bundle (*.zip)")
        filt.add_pattern("*.zip")
        store = Gio.ListStore.new(Gtk.FileFilter)
        store.append(filt)
        dlg.set_filters(store)
        dlg.set_default_filter(filt)

        fallback_size = window_size if window_size is not None else (1024, 900)

        def _on_save_done(
            file_dlg: Gtk.FileDialog,
            result: Gio.AsyncResult,
            _data: object,
        ) -> None:
            try:
                picked = file_dlg.save_finish(result)
            except Exception:
                return
            if picked is None:
                return
            out_path = picked.get_path()
            if not out_path:
                return
            try:
                saved = write_bug_report_bundle(
                    out_path,
                    report_input=report_input,
                    diagnostics=diagnostics,
                    screenshot_png=captured_png[0],
                    canvas=canvas,
                    window_size=fallback_size,
                )
                _set_status(f"Saved bug bundle to {saved}")
            except (OSError, ValueError, RuntimeError) as exc:
                _set_status(f"Failed to save bug bundle: {exc}", is_error=True)

        dlg.save(window, None, _on_save_done, None)

    copy_btn.connect("clicked", _on_copy_clicked)
    github_btn.connect("clicked", _on_github_clicked)
    save_btn.connect("clicked", _on_save_clicked)

    key_ctrl = Gtk.EventControllerKey.new()
    key_ctrl.connect(
        "key-pressed",
        lambda _c, kv, _kc, _st: (window.close(), True)[1] if kv == Gdk.KEY_Escape else False,
    )
    window.add_controller(key_ctrl)

    _refresh_screenshot()
    _refresh_diag_preview()
    return window
