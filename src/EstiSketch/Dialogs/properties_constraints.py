"""Compact PropertiesDock section for viewing and editing active parametric constraints."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gtk  # noqa: E402

from ..geometry.constraints import (  # noqa: E402
    constraint_rule_label,
    get_constraints_for_ids,
    normalize_constraint_rule_type,
    remove_parametric_constraint,
    selected_constrainable_ids,
    solve_parametric_constraints,
)
from .unit_widgets import LengthSpinAdapter  # noqa: E402


class ConstraintsPropertiesSection(Gtk.Box):
    """Collapsible inspector block listing parametric rules touching the current selection."""

    def __init__(self, canvas: Any) -> None:
        """Initialize the section bound to ``canvas``."""
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        self.canvas = canvas
        self._block_updates = False
        self._last_selected_items: list[dict[str, Any]] = []
        self._spin_adapters: list[LengthSpinAdapter] = []
        self.active_constraints: list[Any] = []

        self.set_margin_start(6)
        self.set_margin_end(6)
        self.set_margin_bottom(4)

        self._frame = Gtk.Frame(label="Active Constraints")
        self._rows_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        self._rows_box.set_margin_top(4)
        self._rows_box.set_margin_bottom(4)
        self._rows_box.set_margin_start(6)
        self._rows_box.set_margin_end(6)
        self._frame.set_child(self._rows_box)
        self.append(self._frame)
        self.set_visible(False)

    def _clear_rows(self) -> None:
        child = self._rows_box.get_first_child()
        while child is not None:
            nxt = child.get_next_sibling()
            self._rows_box.remove(child)
            child = nxt
        self._spin_adapters.clear()

    def _notify_mutated(self) -> None:
        """Solve constraints, push an undo snapshot, redraw, and mark project dirty."""
        if hasattr(self.canvas, "save_state"):
            self.canvas.save_state()
        if hasattr(self.canvas, "queue_draw"):
            self.canvas.queue_draw()
        if hasattr(self.canvas, "emit"):
            self.canvas.emit("content-changed")

    def refresh_units(self, unit_system: str | None = None) -> None:
        """Refresh displayed units on all active distance/pitch spin controls."""
        for adapter in self._spin_adapters:
            adapter.refresh_units(unit_system)

    def set_targets(self, selected_items: Sequence[dict[str, Any]]) -> None:
        """Rebuild the constraint list for ``selected_items`` and auto-hide when empty."""
        self._last_selected_items = list(selected_items)
        self._clear_rows()

        sel_ids = selected_constrainable_ids(self._last_selected_items)
        constraints = get_constraints_for_ids(self.canvas, sel_ids) if sel_ids else []
        self.active_constraints = list(constraints)
        if not constraints:
            self.set_visible(False)
            return

        self._block_updates = True
        try:
            for constraint in constraints:
                row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
                row.set_hexpand(True)

                check = Gtk.CheckButton()
                check.set_active(bool(getattr(constraint, "enabled", True)))
                check.set_tooltip_text("Enable or temporarily disable this parametric rule")
                check.connect("toggled", self._on_enabled_toggled, constraint)
                row.append(check)

                rule_key = normalize_constraint_rule_type(
                    getattr(constraint, "rule_type", "align_x")
                )
                custom_label = str(getattr(constraint, "label", "") or "").strip()
                base_title = custom_label or constraint_rule_label(rule_key)
                n_targets = len(getattr(constraint, "target_ids", ()) or ())
                lbl = Gtk.Label(label=f"{base_title} ({n_targets})")
                lbl.set_xalign(0.0)
                lbl.set_hexpand(True)
                lbl.set_ellipsize(2)  # Pango.EllipsizeMode.MIDDLE
                row.append(lbl)

                if rule_key in ("fixed_distance", "equal_spacing_x", "equal_spacing_y"):
                    min_in = 0.1 if rule_key == "fixed_distance" else 0.0
                    spin = Gtk.SpinButton.new_with_range(min_in, 12000.0, 1.0)
                    spin.set_width_chars(6)
                    if rule_key != "fixed_distance":
                        spin.set_tooltip_text(
                            "Center-to-center pitch (0 = auto-distribute evenly between ends)"
                        )
                    else:
                        spin.set_tooltip_text("Locked center-to-center distance")
                    adapter = LengthSpinAdapter(
                        spin,
                        min_in,
                        12000.0,
                        1.0,
                        1,
                        initial_in=float(getattr(constraint, "value_in", 0.0) or 0.0),
                    )
                    self._spin_adapters.append(adapter)
                    spin.connect("value-changed", self._on_value_changed, constraint, adapter)
                    row.append(spin)

                remove_btn = Gtk.Button(label="\u00d7")
                remove_btn.add_css_class("flat")
                remove_btn.set_tooltip_text("Remove constraint")
                remove_btn.connect(
                    "clicked",
                    self._on_remove_clicked,
                    str(getattr(constraint, "identifier", "")),
                )
                row.append(remove_btn)

                self._rows_box.append(row)
        finally:
            self._block_updates = False

        self.set_visible(True)

    def _on_enabled_toggled(self, button: Gtk.CheckButton, constraint: Any) -> None:
        if self._block_updates:
            return
        constraint.enabled = bool(button.get_active())
        if constraint.enabled:
            solve_parametric_constraints(self.canvas)
        self._notify_mutated()

    def _on_value_changed(
        self,
        _spin: Gtk.SpinButton,
        constraint: Any,
        adapter: LengthSpinAdapter,
    ) -> None:
        if self._block_updates:
            return
        constraint.value_in = float(adapter.read_inches())
        if getattr(constraint, "enabled", True):
            solve_parametric_constraints(self.canvas)
        self._notify_mutated()

    def _on_remove_clicked(self, _button: Gtk.Button, constraint_id: str) -> None:
        if not remove_parametric_constraint(self.canvas, constraint_id):
            return
        self.set_targets(self._last_selected_items)
        self._notify_mutated()
