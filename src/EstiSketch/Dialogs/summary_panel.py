"""Free-tier Basic Project Summary panel and standalone Summary window."""

from __future__ import annotations

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gdk, GLib, Gtk  # noqa: E402

from ..geometry.room_summary import (  # noqa: E402
    ProjectBasicSummary,
    compute_basic_project_summary,
)
from ..measurement_utils import (  # noqa: E402
    format_area_sqft,
    format_linear_ft,
    ft_to_display_linear,
    is_metric,
    sqft_to_display_area,
)
from .window_utils import present_child_window  # noqa: E402
from ..models.building_units import compute_multi_unit_takeoff  # noqa: E402


def _escape(text: str) -> str:
    return GLib.markup_escape_text(text or "")


class BasicSummaryPanel(Gtk.Box):
    """Live summary panel displaying room sq ft, perimeters, wall LF, and counts."""

    def __init__(self, canvas: object, *, compact: bool = False) -> None:
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=8 if compact else 12)
        self.canvas = canvas
        self.compact = compact
        self._last_summary: ProjectBasicSummary | None = None
        self._block_filter = False
        self._known_level_ids: list[tuple[str, str]] = []

        if not compact:
            self.set_margin_start(14)
            self.set_margin_end(14)
            self.set_margin_top(12)
            self.set_margin_bottom(12)
        else:
            self.set_margin_start(6)
            self.set_margin_end(6)
            self.set_margin_top(4)
            self.set_margin_bottom(6)

        header = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        title_lbl = Gtk.Label()
        title_lbl.set_markup(
            "<b>Project Summary</b>" if compact else "<span size='large'><b>Project Summary</b></span>"
        )
        title_lbl.set_xalign(0.0)
        title_lbl.set_hexpand(True)
        header.append(title_lbl)

        self._level_combo = Gtk.ComboBoxText()
        self._level_combo.set_tooltip_text("Filter summary by building level")
        self._level_combo.connect("changed", lambda _c: self._on_filter_changed())
        header.append(self._level_combo)

        copy_btn = Gtk.Button(label="Copy" if compact else "Copy Summary")
        copy_btn.set_tooltip_text("Copy basic summary report to clipboard")
        copy_btn.connect("clicked", self._on_copy_clicked)
        header.append(copy_btn)
        self.append(header)

        # Metric summary grid
        metrics_frame = Gtk.Frame()
        metrics_grid = Gtk.Grid(column_spacing=12, row_spacing=4 if compact else 6)
        metrics_grid.set_margin_start(8)
        metrics_grid.set_margin_end(8)
        metrics_grid.set_margin_top(6)
        metrics_grid.set_margin_bottom(6)
        metrics_frame.set_child(metrics_grid)
        self.append(metrics_frame)

        self._area_val = self._add_metric_row(metrics_grid, 0, "Net Room Area:")
        self._perim_val = self._add_metric_row(metrics_grid, 1, "Room Perimeter:")
        self._wall_val = self._add_metric_row(metrics_grid, 2, "Total Walls:")
        self._open_val = self._add_metric_row(metrics_grid, 3, "Rooms / Openings:")

        rooms_heading = Gtk.Label()
        rooms_heading.set_markup(
            "<small><b>Rooms Breakdown</b></small>" if compact else "<b>Rooms Breakdown</b>"
        )
        rooms_heading.set_xalign(0.0)
        self.append(rooms_heading)

        scroll = Gtk.ScrolledWindow()
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroll.set_hexpand(True)
        scroll.set_vexpand(True)
        if compact:
            scroll.set_propagate_natural_height(False)
            scroll.set_min_content_height(110)
        else:
            scroll.set_min_content_height(200)

        self._rooms_list = Gtk.ListBox()
        self._rooms_list.set_selection_mode(Gtk.SelectionMode.NONE)
        self._rooms_list.add_css_class("boxed-list")
        scroll.set_child(self._rooms_list)
        self.append(scroll)

        self._units_heading = Gtk.Label()
        self._units_heading.set_markup(
            "<small><b>Multi-Unit Takeoff</b></small>"
            if compact
            else "<b>Multi-Unit Takeoff</b>"
        )
        self._units_heading.set_xalign(0.0)
        self._units_heading.set_visible(False)
        self.append(self._units_heading)

        self._units_list = Gtk.ListBox()
        self._units_list.set_selection_mode(Gtk.SelectionMode.NONE)
        self._units_list.add_css_class("boxed-list")
        self._units_list.set_visible(False)
        self.append(self._units_list)

        self.refresh()

    @staticmethod
    def _add_metric_row(grid: Gtk.Grid, row: int, label: str) -> Gtk.Label:
        key_lbl = Gtk.Label(label=label)
        key_lbl.set_xalign(0.0)
        key_lbl.add_css_class("dim-label")
        grid.attach(key_lbl, 0, row, 1, 1)

        val_lbl = Gtk.Label(label="—")
        val_lbl.set_xalign(1.0)
        val_lbl.set_hexpand(True)
        val_lbl.set_wrap(True)
        grid.attach(val_lbl, 1, row, 1, 1)
        return val_lbl

    def _sync_level_combo(self) -> None:
        levels = [
            (str(getattr(lv, "id", "")), str(getattr(lv, "name", "Level")))
            for lv in getattr(self.canvas, "levels", []) or []
            if getattr(lv, "id", "")
        ]
        if levels == self._known_level_ids and self._level_combo.get_active_id() is not None:
            return
        self._block_filter = True
        try:
            prev_id = self._level_combo.get_active_id() or "all"
            self._level_combo.remove_all()
            self._level_combo.append("all", "All Levels")
            for lid, lname in levels:
                self._level_combo.append(lid, lname)
            self._known_level_ids = levels
            if not self._level_combo.set_active_id(prev_id):
                self._level_combo.set_active_id("all")
        finally:
            self._block_filter = False

    def _on_filter_changed(self) -> None:
        if not self._block_filter:
            self.refresh()

    def _on_copy_clicked(self, _btn: Gtk.Button) -> None:
        if self._last_summary is None:
            self.refresh()
        if self._last_summary is None:
            return
        display = Gdk.Display.get_default()
        if display is None:
            return
        clipboard = display.get_clipboard()
        report = self._last_summary.format_text_report()
        if getattr(self.canvas, "building_units", None):
            report = f"{report}\n\n{compute_multi_unit_takeoff(self.canvas).format_text_report()}"
        clipboard.set(report)

    def refresh(self) -> None:
        """Recompute summary metrics from ``self.canvas`` and update widgets."""
        self._sync_level_combo()
        active_id = self._level_combo.get_active_id()
        filter_level = None if (not active_id or active_id == "all") else active_id

        summary = compute_basic_project_summary(self.canvas, level_id=filter_level)
        self._last_summary = summary

        dec = 2 if is_metric() else 1
        if abs(summary.total_room_gross_sqft - summary.total_room_net_sqft) > 0.05:
            gross_disp = sqft_to_display_area(summary.total_room_gross_sqft)
            self._area_val.set_text(
                f"{format_area_sqft(summary.total_room_net_sqft)} "
                f"(gross {gross_disp:,.{dec}f})"
            )
        else:
            self._area_val.set_text(format_area_sqft(summary.total_room_net_sqft))

        self._perim_val.set_text(format_linear_ft(summary.total_room_perimeter_ft))
        ext_disp = ft_to_display_linear(summary.exterior_wall_lf)
        int_disp = ft_to_display_linear(summary.interior_wall_lf)
        self._wall_val.set_text(
            f"{format_linear_ft(summary.total_wall_lf, imperial_suffix='LF')} "
            f"(Ext {ext_disp:,.{dec}f} | Int {int_disp:,.{dec}f})"
        )
        self._open_val.set_text(
            f"{len(summary.rooms)} rooms · {summary.door_count}D / {summary.window_count}W"
        )

        while True:
            child = self._rooms_list.get_first_child()
            if child is None:
                break
            self._rooms_list.remove(child)

        if not summary.rooms:
            empty_row = Gtk.ListBoxRow()
            empty_row.set_activatable(False)
            lbl = Gtk.Label(label="No rooms defined yet.")
            lbl.set_xalign(0.0)
            lbl.set_margin_start(8)
            lbl.set_margin_top(8)
            lbl.set_margin_bottom(8)
            lbl.add_css_class("dim-label")
            empty_row.set_child(lbl)
            self._rooms_list.append(empty_row)
        else:
            for rm in summary.rooms:
                row = Gtk.ListBoxRow()
                row.set_activatable(False)
                row_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
                row_box.set_margin_start(8)
                row_box.set_margin_end(8)
                row_box.set_margin_top(4)
                row_box.set_margin_bottom(4)

                title_prefix = f"{rm.room_number} · " if rm.room_number else ""
                left_lbl = Gtk.Label()
                left_lbl.set_markup(f"<b>{_escape(title_prefix + rm.name)}</b>")
                left_lbl.set_xalign(0.0)
                left_lbl.set_hexpand(True)
                left_lbl.set_wrap(True)
                row_box.append(left_lbl)

                deduct_disp = sqft_to_display_area(rm.hole_deduction_sqft)
                deduct_txt = (
                    f" (-{deduct_disp:,.{dec}f})"
                    if rm.hole_deduction_sqft > 0.05
                    else ""
                )
                right_lbl = Gtk.Label(
                    label=(
                        f"{format_area_sqft(rm.net_area_sqft)}{deduct_txt} · "
                        f"{format_linear_ft(rm.perimeter_ft)}"
                    )
                )
                right_lbl.set_xalign(1.0)
                right_lbl.add_css_class("dim-label")
                row_box.append(right_lbl)

                row.set_child(row_box)
                self._rooms_list.append(row)

        self._refresh_units_breakdown()

    def _refresh_units_breakdown(self) -> None:
        while True:
            child = self._units_list.get_first_child()
            if child is None:
                break
            self._units_list.remove(child)

        units = list(getattr(self.canvas, "building_units", []) or [])
        if not units:
            self._units_heading.set_visible(False)
            self._units_list.set_visible(False)
            return

        self._units_heading.set_visible(True)
        self._units_list.set_visible(True)
        takeoff = compute_multi_unit_takeoff(self.canvas, units)

        def _append_row(title: str, detail: str, *, bold: bool = False) -> None:
            row = Gtk.ListBoxRow()
            row.set_activatable(False)
            box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
            box.set_margin_start(8)
            box.set_margin_end(8)
            box.set_margin_top(4)
            box.set_margin_bottom(4)
            left = Gtk.Label()
            left.set_markup(f"<b>{_escape(title)}</b>" if bold else _escape(title))
            left.set_xalign(0.0)
            left.set_hexpand(True)
            box.append(left)
            right = Gtk.Label()
            right.set_markup(f"<b>{_escape(detail)}</b>" if bold else _escape(detail))
            right.set_xalign(1.0)
            if not bold:
                right.add_css_class("dim-label")
            box.append(right)
            row.set_child(box)
            self._units_list.append(row)

        for item in takeoff.units:
            _append_row(
                item.name,
                f"{format_area_sqft(item.net_floor_area_sqft)} · "
                f"{format_linear_ft(item.total_wall_lf, imperial_suffix='LF')} · "
                f"~{item.estimated_studs} studs · {item.door_count}D/{item.window_count}W",
            )
        _append_row(
            "Combined",
            f"{format_area_sqft(takeoff.total_net_floor_area_sqft)} · "
            f"{format_linear_ft(takeoff.total_wall_lf, imperial_suffix='LF')} · "
            f"~{takeoff.total_estimated_studs} studs · "
            f"{takeoff.total_door_count}D/{takeoff.total_window_count}W",
            bold=True,
        )


def show_summary_dialog(
    parent: Gtk.Window | None,
    canvas: object,
) -> Gtk.Window:
    """Open a non-modal Project Summary window synced with ``canvas`` changes."""
    win = Gtk.Window(
        title="Project Summary",
        transient_for=parent,
        modal=False,
    )
    win.set_default_size(560, 520)
    win.set_resizable(True)

    root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
    win.set_child(root)

    panel = BasicSummaryPanel(canvas, compact=False)
    panel.set_hexpand(True)
    panel.set_vexpand(True)
    root.append(panel)

    root.append(Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL))
    footer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    footer.set_margin_start(14)
    footer.set_margin_end(14)
    footer.set_margin_top(8)
    footer.set_margin_bottom(8)

    spacer = Gtk.Box()
    spacer.set_hexpand(True)
    footer.append(spacer)

    close_btn = Gtk.Button(label="Close")
    close_btn.add_css_class("suggested-action")
    close_btn.connect("clicked", lambda _b: win.close())
    footer.append(close_btn)
    root.append(footer)

    handler_ids: list[int] = []
    if hasattr(canvas, "connect"):
        handler_ids.append(canvas.connect("content-changed", lambda _c: panel.refresh()))
        handler_ids.append(canvas.connect("config-changed", lambda _c: panel.refresh()))

    def _on_close(_w: Gtk.Window) -> bool:
        if hasattr(canvas, "disconnect"):
            for hid in handler_ids:
                try:
                    canvas.disconnect(hid)
                except (TypeError, ValueError):
                    pass
        return False

    win.connect("close-request", _on_close)

    key_ctrl = Gtk.EventControllerKey.new()
    key_ctrl.connect(
        "key-pressed",
        lambda _c, kv, _kc, _st: (win.close(), True)[1] if kv == Gdk.KEY_Escape else False,
    )
    win.add_controller(key_ctrl)

    present_child_window(win, parent)
    return win
