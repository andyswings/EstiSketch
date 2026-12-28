"""GTK4 non-modal dialog for analyzing, auto-healing, and cleaning up walls."""

from __future__ import annotations

from typing import Callable, Optional

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gtk  # noqa: E402

from .window_utils import present_child_window  # noqa: E402
from ..geometry.wall_cleanup import (  # noqa: E402
    WallCleanupIssue,
    WallCleanupOptions,
    analyze_wall_topology,
    cleanup_and_heal_walls,
)
from .layout_checks_dialog import _pan_canvas_to  # noqa: E402
from .unit_widgets import LengthSpinAdapter  # noqa: E402

_ISSUE_LABELS: dict[str, str] = {
    "degenerate": "Stub",
    "overlap": "Overlap",
    "collinear_split": "Split",
    "endpoint_gap": "Endpoint Gap",
    "t_junction_gap": "T-Junction",
}


def _select_walls_by_ids(canvas: object, wall_ids: tuple[str, ...]) -> None:
    """Select any walls on ``canvas`` whose ``identifier`` matches ``wall_ids``."""
    target = set(wall_ids)
    selected: list[dict[str, object]] = []
    for wset in getattr(canvas, "wall_sets", []) or []:
        for wall in wset:
            if getattr(wall, "identifier", "") in target:
                selected.append({"type": "wall", "object": wall})
    if hasattr(canvas, "selected_items"):
        canvas.selected_items = selected  # type: ignore[attr-defined]


class WallCleanupDialog(Gtk.Window):
    """Non-modal window to scan and clean/auto-heal straight wall topology."""

    def __init__(
        self,
        parent: Optional[Gtk.Window],
        canvas: object,
        on_changed: Optional[Callable[[], None]] = None,
    ) -> None:
        super().__init__(
            title="Clean Up & Heal Walls",
            transient_for=parent,
            modal=False,
        )
        self.canvas = canvas
        self.on_changed = on_changed
        self._issues: list[WallCleanupIssue] = []

        self.set_default_size(640, 520)

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        root.set_margin_top(12)
        root.set_margin_bottom(12)
        root.set_margin_start(12)
        root.set_margin_end(12)
        self.set_child(root)

        # Options & tolerances frame
        opts_frame = Gtk.Frame(label="Cleanup & Auto-Heal Options")
        opts_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        opts_box.set_margin_top(8)
        opts_box.set_margin_bottom(8)
        opts_box.set_margin_start(8)
        opts_box.set_margin_end(8)
        opts_frame.set_child(opts_box)
        root.append(opts_frame)

        self.remove_degenerate_chk = Gtk.CheckButton(label="Remove degenerate zero/short stubs")
        self.remove_degenerate_chk.set_active(True)
        self.merge_overlaps_chk = Gtk.CheckButton(
            label="Merge overlapping & duplicate collinear walls"
        )
        self.merge_overlaps_chk.set_active(True)
        self.merge_contiguous_chk = Gtk.CheckButton(
            label="Merge split contiguous collinear walls"
        )
        self.merge_contiguous_chk.set_active(True)
        self.heal_endpoints_chk = Gtk.CheckButton(
            label="Auto-heal near-miss endpoint gaps"
        )
        self.heal_endpoints_chk.set_active(True)
        self.heal_t_junctions_chk = Gtk.CheckButton(
            label="Auto-heal near-miss T-junction gaps"
        )
        self.heal_t_junctions_chk.set_active(True)

        for chk in (
            self.remove_degenerate_chk,
            self.merge_overlaps_chk,
            self.merge_contiguous_chk,
            self.heal_endpoints_chk,
            self.heal_t_junctions_chk,
        ):
            chk.connect("toggled", lambda _b: self.refresh())
            opts_box.append(chk)

        tol_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        tol_row.set_margin_top(4)

        ep_lbl = Gtk.Label(label="Endpoint gap tol (in):")
        self.endpoint_tol_spin = Gtk.SpinButton.new_with_range(0.25, 12.0, 0.25)
        self.endpoint_tol_spin.set_digits(2)
        self.endpoint_tol_spin.set_value(2.0)
        self._endpoint_tol_adapter = LengthSpinAdapter(
            self.endpoint_tol_spin,
            0.25,
            12.0,
            0.25,
            2,
            initial_in=2.0,
            label=ep_lbl,
            label_template="Endpoint gap tol ({unit}):",
        )
        self.endpoint_tol_spin.connect("value-changed", lambda _s: self.refresh())

        tj_lbl = Gtk.Label(label="T-junction tol (in):")
        self.tjunc_tol_spin = Gtk.SpinButton.new_with_range(0.25, 12.0, 0.25)
        self.tjunc_tol_spin.set_digits(2)
        self.tjunc_tol_spin.set_value(2.0)
        self._tjunc_tol_adapter = LengthSpinAdapter(
            self.tjunc_tol_spin,
            0.25,
            12.0,
            0.25,
            2,
            initial_in=2.0,
            label=tj_lbl,
            label_template="T-junction tol ({unit}):",
        )
        self.tjunc_tol_spin.connect("value-changed", lambda _s: self.refresh())

        for w in (ep_lbl, self.endpoint_tol_spin, tj_lbl, self.tjunc_tol_spin):
            tol_row.append(w)
        opts_box.append(tol_row)

        self.summary_label = Gtk.Label(label="")
        self.summary_label.set_xalign(0.0)
        root.append(self.summary_label)

        scrolled = Gtk.ScrolledWindow()
        scrolled.set_vexpand(True)
        scrolled.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.listbox = Gtk.ListBox()
        self.listbox.set_selection_mode(Gtk.SelectionMode.SINGLE)
        self.listbox.connect("row-activated", self._on_row_activated)
        scrolled.set_child(self.listbox)
        root.append(scrolled)

        hint_lbl = Gtk.Label(
            label="Double-click or press Enter on an item to focus its level and wall(s)."
        )
        hint_lbl.set_xalign(0.0)
        hint_lbl.add_css_class("dim-label")
        root.append(hint_lbl)

        btn_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        btn_row.set_halign(Gtk.Align.END)

        self.rescan_btn = Gtk.Button(label="Re-scan")
        self.rescan_btn.connect("clicked", lambda _b: self.refresh())
        btn_row.append(self.rescan_btn)

        self.apply_btn = Gtk.Button(label="Clean & Heal Walls")
        self.apply_btn.add_css_class("suggested-action")
        self.apply_btn.connect("clicked", lambda _b: self.apply_cleanup())
        btn_row.append(self.apply_btn)

        close_btn = Gtk.Button(label="Close")
        close_btn.connect("clicked", lambda _b: self.close())
        btn_row.append(close_btn)

        root.append(btn_row)
        self.refresh()

    def build_options(self) -> WallCleanupOptions:
        """Build a :class:`WallCleanupOptions` snapshot from current UI widgets."""
        return WallCleanupOptions(
            remove_degenerate=bool(self.remove_degenerate_chk.get_active()),
            merge_overlaps=bool(self.merge_overlaps_chk.get_active()),
            merge_contiguous=bool(self.merge_contiguous_chk.get_active()),
            heal_endpoint_gaps=bool(self.heal_endpoints_chk.get_active()),
            gap_tolerance_in=self._endpoint_tol_adapter.read_inches(),
            heal_t_junctions=bool(self.heal_t_junctions_chk.get_active()),
            t_junction_tolerance_in=self._tjunc_tol_adapter.read_inches(),
        )

    def refresh(self) -> None:
        """Re-scan ``canvas`` wall topology and populate the issue list."""
        self._issues = analyze_wall_topology(self.canvas, self.build_options())
        if not self._issues:
            self.summary_label.set_markup(
                "<b>Wall topology clean</b> — 0 issues detected."
            )
        else:
            self.summary_label.set_markup(
                f"<b>{len(self._issues)} wall topology issue(s) detected</b>"
            )
        self._populate_rows()

    def _populate_rows(self) -> None:
        child = self.listbox.get_first_child()
        while child is not None:
            nxt = child.get_next_sibling()
            self.listbox.remove(child)
            child = nxt

        if not self._issues:
            empty_row = Gtk.ListBoxRow()
            empty_row.set_selectable(False)
            lbl = Gtk.Label(label="No wall overlaps, splits, stubs, or near-miss gaps found.")
            lbl.set_margin_top(16)
            lbl.set_margin_bottom(16)
            empty_row.set_child(lbl)
            self.listbox.append(empty_row)
            return

        for issue in self._issues:
            row = Gtk.ListBoxRow()
            box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            box.set_margin_top(5)
            box.set_margin_bottom(5)
            box.set_margin_start(8)
            box.set_margin_end(8)

            badge = Gtk.Label(label=f"[{_ISSUE_LABELS.get(issue.kind, issue.kind)}]")
            badge.set_xalign(0.0)
            badge.add_css_class("dim-label")
            box.append(badge)

            desc = Gtk.Label(label=issue.description)
            desc.set_xalign(0.0)
            desc.set_wrap(True)
            desc.set_hexpand(True)
            box.append(desc)

            row.set_child(box)
            self.listbox.append(row)

    def _on_row_activated(self, _listbox: Gtk.ListBox, row: Gtk.ListBoxRow) -> None:
        idx = row.get_index()
        if idx < 0 or idx >= len(self._issues):
            return
        issue = self._issues[idx]
        if issue.level_id and hasattr(self.canvas, "set_active_level"):
            self.canvas.set_active_level(issue.level_id)  # type: ignore[attr-defined]
        _select_walls_by_ids(self.canvas, issue.wall_ids)
        _pan_canvas_to(self.canvas, issue.location)
        if hasattr(self.canvas, "emit"):
            self.canvas.emit(  # type: ignore[attr-defined]
                "selection-changed", getattr(self.canvas, "selected_items", [])
            )
        if hasattr(self.canvas, "queue_draw"):
            self.canvas.queue_draw()  # type: ignore[attr-defined]
        if self.on_changed is not None:
            self.on_changed()

    def apply_cleanup(self) -> None:
        """Execute cleanup & auto-heal with baseline/post-mutation undo snapshot."""
        undo_stack = getattr(self.canvas, "undo_stack", None)
        if isinstance(undo_stack, list) and not undo_stack and hasattr(self.canvas, "save_state"):
            self.canvas.save_state()  # type: ignore[attr-defined]

        report = cleanup_and_heal_walls(self.canvas, self.build_options())

        if report.total_fixes > 0:
            if hasattr(self.canvas, "save_state"):
                self.canvas.save_state()  # type: ignore[attr-defined]
            if hasattr(self.canvas, "emit"):
                self.canvas.emit(  # type: ignore[attr-defined]
                    "selection-changed", getattr(self.canvas, "selected_items", [])
                )
                self.canvas.emit("content-changed")  # type: ignore[attr-defined]
            if hasattr(self.canvas, "queue_draw"):
                self.canvas.queue_draw()  # type: ignore[attr-defined]
            if self.on_changed is not None:
                self.on_changed()

        self.refresh()
        summary = (
            f"<b>Applied {report.total_fixes} fix(es)</b> "
            f"(stubs: {report.degenerate_removed}, overlaps: {report.overlaps_merged}, "
            f"splits: {report.contiguous_merged}, endpoint gaps: {report.endpoint_gaps_healed}, "
            f"T-junctions: {report.t_junctions_healed}"
        )
        if report.skipped_locked:
            summary += f", skipped locked: {report.skipped_locked}"
        summary += ")"
        self.summary_label.set_markup(summary)


def show_wall_cleanup_dialog(
    parent: Optional[Gtk.Window],
    canvas: object,
    on_changed: Optional[Callable[[], None]] = None,
) -> WallCleanupDialog:
    """Create and present the non-modal Wall Cleanup & Auto-Heal window."""
    dlg = WallCleanupDialog(parent, canvas, on_changed=on_changed)
    present_child_window(dlg, parent)
    return dlg
