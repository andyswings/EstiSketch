"""Basic fit-to-page Print and Print-to-PDF support for EstiSketch Free.

Uses PyCairo and GTK4 ``Gtk.PrintOperation`` with zero ``reportlab`` or Pro
``Printing`` dependencies. Advanced scaled/tiled PDF plan sets, line weights,
title blocks, and SVG exports live in ``estisketch-pro``.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import cairo

from .Canvas.export_bounds import Bounds, _print_state, content_bounds
from .Dialogs.window_utils import (
    present_child_window,
    release_file_dialog,
    retain_file_dialog,
)

_LETTER_PORTRAIT_PT: tuple[float, float] = (612.0, 792.0)  # 8.5 x 11 in at 72 pt/in


def _page_size_pt(landscape: bool) -> tuple[float, float]:
    w, h = _LETTER_PORTRAIT_PT
    return (h, w) if landscape else (w, h)


def _render_level_to_context(
    cr: cairo.Context,
    canvas: object,
    level: object,
    page_w_pt: float,
    page_h_pt: float,
    margin_in: float,
    bounds: Bounds | None = None,
) -> None:
    """Render one level centered and fit-to-page onto ``cr`` (in PostScript points)."""
    level_id = str(getattr(level, "id", "") or "")
    margin_pt = max(0.0, min(float(margin_in) * 72.0, min(page_w_pt, page_h_pt) * 0.25))
    draw_w = max(36.0, page_w_pt - 2.0 * margin_pt)
    draw_h = max(36.0, page_h_pt - 2.0 * margin_pt)

    cr.save()
    try:
        cr.set_source_rgb(1.0, 1.0, 1.0)
        cr.paint()

        if bounds is None:
            bounds = content_bounds(canvas, level_id)  # type: ignore[arg-type]
        if bounds is None:
            return

        x0, y0, x1, y1 = bounds
        span_x = max(1e-3, x1 - x0)
        span_y = max(1e-3, y1 - y0)
        pts_per_in = min(draw_w / span_x, draw_h / span_y)

        cx_in = 0.5 * (x0 + x1)
        cy_in = 0.5 * (y0 + y1)
        target_cx = margin_pt + 0.5 * draw_w
        target_cy = margin_pt + 0.5 * draw_h

        cr.rectangle(margin_pt, margin_pt, draw_w, draw_h)
        cr.clip()

        cr.translate(target_cx - cx_in * pts_per_in, target_cy - cy_in * pts_per_in)
        cr.scale(pts_per_in, pts_per_in)
        with _print_state(canvas, level_id, (), pts_per_in) as ppi:  # type: ignore[arg-type]
            canvas.draw_scene(cr, pts_per_in, ppi, printing=True)  # type: ignore[attr-defined]
    finally:
        cr.restore()


def export_basic_pdf(
    canvas: object,
    filepath: str | Path,
    *,
    landscape: bool = True,
    margin_in: float = 0.5,
) -> int:
    """Export one fit-to-page Letter PDF page per project level via PyCairo.

    Args:
        canvas: EstiSketch ``CanvasArea`` (or compatible mock).
        filepath: Output ``.pdf`` path.
        landscape: True for 11×8.5 in landscape, False for 8.5×11 in portrait.
        margin_in: Page margin in **inches**.

    Returns:
        Number of pages written to ``filepath``.
    """
    levels = list(getattr(canvas, "levels", []) or [])
    if not levels:
        raise ValueError("Project has no levels to export.")

    out_path = Path(filepath)
    if out_path.parent and not out_path.parent.exists():
        out_path.parent.mkdir(parents=True, exist_ok=True)

    page_w, page_h = _page_size_pt(landscape)
    surface = cairo.PDFSurface(str(out_path), page_w, page_h)
    try:
        cr = cairo.Context(surface)
        for idx, level in enumerate(levels):
            if idx > 0:
                surface.show_page()
            _render_level_to_context(cr, canvas, level, page_w, page_h, margin_in)
        surface.flush()
    finally:
        surface.finish()
    return len(levels)


def run_basic_print(
    parent: object,
    canvas: object,
    *,
    landscape: bool = True,
    margin_in: float = 0.5,
    job_name: str = "EstiSketch Plan",
) -> tuple[str, int]:
    """Open the system print dialog via GTK4 ``Gtk.PrintOperation``.

    Returns:
        ``(status_message, page_count)``.
    """
    import gi

    gi.require_version("Gtk", "4.0")
    from gi.repository import Gtk

    levels = list(getattr(canvas, "levels", []) or [])
    if not levels:
        return ("Nothing to print (no project levels).", 0)

    bounds_by_id: dict[str, Bounds | None] = {
        str(getattr(lvl, "id", "") or ""): content_bounds(
            canvas, str(getattr(lvl, "id", "") or "")  # type: ignore[arg-type]
        )
        for lvl in levels
    }

    setup = Gtk.PageSetup.new()
    setup.set_paper_size(Gtk.PaperSize.new(Gtk.PAPER_NAME_LETTER))
    setup.set_orientation(
        Gtk.PageOrientation.LANDSCAPE if landscape else Gtk.PageOrientation.PORTRAIT
    )
    setup.set_top_margin(0.0, Gtk.Unit.POINTS)
    setup.set_bottom_margin(0.0, Gtk.Unit.POINTS)
    setup.set_left_margin(0.0, Gtk.Unit.POINTS)
    setup.set_right_margin(0.0, Gtk.Unit.POINTS)

    op = Gtk.PrintOperation.new()
    op.set_unit(Gtk.Unit.POINTS)
    op.set_use_full_page(True)
    op.set_embed_page_setup(True)
    op.set_default_page_setup(setup)
    op.set_job_name(job_name or "EstiSketch Plan")

    def _on_begin_print(operation: Gtk.PrintOperation, _ctx: Gtk.PrintContext) -> None:
        operation.set_n_pages(len(levels))

    def _on_draw_page(
        _operation: Gtk.PrintOperation,
        context: Gtk.PrintContext,
        page_nr: int,
    ) -> None:
        if page_nr < 0 or page_nr >= len(levels):
            return
        level = levels[page_nr]
        ps = context.get_page_setup()
        pw = float(ps.get_paper_width(Gtk.Unit.POINTS))
        ph = float(ps.get_paper_height(Gtk.Unit.POINTS))
        lid = str(getattr(level, "id", "") or "")
        _render_level_to_context(
            context.get_cairo_context(),
            canvas,
            level,
            pw,
            ph,
            margin_in,
            bounds=bounds_by_id.get(lid),
        )

    op.connect("begin-print", _on_begin_print)
    op.connect("draw-page", _on_draw_page)
    parent_win = parent if isinstance(parent, Gtk.Window) else None
    try:
        result = op.run(Gtk.PrintOperationAction.PRINT_DIALOG, parent_win)
    except Exception as exc:
        return (f"Print failed: {exc}", 0)

    if result == Gtk.PrintOperationResult.APPLY:
        return (f"Sent {len(levels)} page(s) to printer.", len(levels))
    if result == Gtk.PrintOperationResult.IN_PROGRESS:
        return (f"Printing {len(levels)} page(s)...", len(levels))
    if result == Gtk.PrintOperationResult.CANCEL:
        return ("Print cancelled.", 0)
    return ("Print failed.", 0)


def show_basic_print_dialog(
    parent: object,
    canvas: object,
    default_name: str = "plan",
    **_ignored: Any,
) -> object:
    """Present the Free Basic Print / Fit-to-Page PDF dialog."""
    import gi

    gi.require_version("Gtk", "4.0")
    from gi.repository import Gio, GLib, Gtk

    from .Dialogs.unit_widgets import LengthSpinAdapter

    parent_win = parent if isinstance(parent, Gtk.Window) else None
    win = Gtk.Window(title="Print / Export PDF", transient_for=parent_win, modal=True)
    win.set_default_size(400, -1)

    root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
    root.set_margin_top(14)
    root.set_margin_bottom(14)
    root.set_margin_start(14)
    root.set_margin_end(14)
    win.set_child(root)

    orient_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    orient_lbl = Gtk.Label(label="Orientation:", xalign=0.0)
    orient_lbl.set_hexpand(True)
    orient_row.append(orient_lbl)
    orient_combo = Gtk.ComboBoxText()
    orient_combo.append("landscape", "Landscape (Letter)")
    orient_combo.append("portrait", "Portrait (Letter)")
    orient_combo.set_active_id("landscape")
    orient_row.append(orient_combo)
    root.append(orient_row)

    margin_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    margin_lbl = Gtk.Label(label="Margin (in):", xalign=0.0)
    margin_lbl.set_hexpand(True)
    margin_row.append(margin_lbl)
    margin_spin = Gtk.SpinButton.new_with_range(0.25, 1.5, 0.25)
    margin_spin.set_digits(2)
    margin_spin.set_value(0.5)
    margin_adapter = LengthSpinAdapter(
        margin_spin,
        0.25,
        1.5,
        0.25,
        2,
        initial_in=0.5,
        label=margin_lbl,
        label_template="Margin ({unit}):",
    )
    margin_row.append(margin_spin)
    root.append(margin_row)

    note = Gtk.Label(
        label=(
            "Fit-to-page Letter printing and PDF export. Scaled architectural sheets, "
            "tiling, title blocks, line weights, and SVG export are included in EstiSketch Pro."
        ),
        xalign=0.0,
        wrap=True,
    )
    note.add_css_class("dim-label")
    root.append(note)

    status_lbl = Gtk.Label(label="", xalign=0.0, wrap=True)
    status_lbl.add_css_class("dim-label")
    root.append(status_lbl)

    btn_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    btn_row.set_halign(Gtk.Align.END)

    close_btn = Gtk.Button(label="Close")
    close_btn.connect("clicked", lambda _b: win.close())
    btn_row.append(close_btn)

    pdf_btn = Gtk.Button(label="Export PDF...")
    print_btn = Gtk.Button(label="Print...")
    print_btn.add_css_class("suggested-action")
    btn_row.append(pdf_btn)
    btn_row.append(print_btn)
    root.append(btn_row)

    def _on_print(_btn: Gtk.Button) -> None:
        landscape = (orient_combo.get_active_id() or "landscape") == "landscape"
        msg, _count = run_basic_print(
            win,
            canvas,
            landscape=landscape,
            margin_in=margin_adapter.read_inches(),
            job_name=os.path.basename(default_name or "EstiSketch Plan"),
        )
        status_lbl.set_text(msg)

    def _on_export_pdf(_btn: Gtk.Button) -> None:
        dlg = Gtk.FileDialog()
        dlg.set_title("Export PDF")
        base = os.path.splitext(os.path.basename(default_name or "plan"))[0] or "plan"
        dlg.set_initial_name(f"{base}.pdf")
        flt = Gtk.FileFilter()
        flt.set_name("PDF files")
        flt.add_pattern("*.pdf")
        store = Gio.ListStore.new(Gtk.FileFilter)
        store.append(flt)
        dlg.set_filters(store)

        def _on_done(file_dlg: Gtk.FileDialog, result: Gio.AsyncResult) -> None:
            try:
                gfile = file_dlg.save_finish(result)
            except GLib.Error:
                return
            finally:
                release_file_dialog(file_dlg)
            if gfile is None:
                return
            path = gfile.get_path()
            if not path:
                return
            if not path.lower().endswith(".pdf"):
                path += ".pdf"
            landscape = (orient_combo.get_active_id() or "landscape") == "landscape"
            try:
                pages = export_basic_pdf(
                    canvas,
                    path,
                    landscape=landscape,
                    margin_in=margin_adapter.read_inches(),
                )
                status_lbl.set_text(f"Saved {pages} page(s) to {path}")
            except Exception as exc:
                status_lbl.set_text(f"Export failed: {exc}")

        retain_file_dialog(dlg)
        dlg.save(win, None, _on_done)

    print_btn.connect("clicked", _on_print)
    pdf_btn.connect("clicked", _on_export_pdf)
    present_child_window(win, parent_win)
    return win
