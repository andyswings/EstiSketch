"""Unit-aware GTK4 spinbutton adapters backed by canonical inch/rise storage."""

from __future__ import annotations

from collections.abc import Callable, Sequence

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gtk  # noqa: E402

from ..measurement_utils import (  # noqa: E402
    degrees_to_pitch_rise,
    format_length_compact,
    get_unit_system,
    inches_to_unit,
    is_metric_system,
    metric_spin_step_digits,
    pitch_rise_to_degrees,
    unit_suffix,
    unit_to_inches,
)


def repopulate_length_preset_combo(
    combo: Gtk.ComboBoxText,
    presets_in: Sequence[float],
    *,
    format_item: Callable[[float], str] | None = None,
    include_custom: bool = True,
    default_index: int = 0,
    unit_system: str | None = None,
) -> None:
    """Repopulate a ``Gtk.ComboBoxText`` of length presets in the active unit system.

    Preserves the active index (including the trailing ``Custom`` option when present).
    """
    prev_idx = combo.get_active()
    if prev_idx < 0:
        prev_idx = int(default_index)
    combo.remove_all()
    formatter = format_item or (lambda val: format_length_compact(val, unit_system))
    for preset_in in presets_in:
        combo.append_text(formatter(float(preset_in)))
    total = len(presets_in)
    if include_custom:
        combo.append_text("Custom")
        total += 1
    if total > 0:
        combo.set_active(max(0, min(prev_idx, total - 1)))


def repopulate_id_combo(
    combo: Gtk.ComboBoxText,
    choices: Sequence[tuple[str, str]],
    *,
    default_id: str | None = None,
) -> None:
    """Repopulate a keyed ``Gtk.ComboBoxText`` while preserving its active ID."""
    prev_id = combo.get_active_id() or default_id
    combo.remove_all()
    for cid, label in choices:
        combo.append(str(cid), str(label))
    if prev_id is not None and combo.set_active_id(str(prev_id)):
        return
    if default_id is not None and combo.set_active_id(str(default_id)):
        return
    if choices:
        combo.set_active(0)


class LengthSpinAdapter:
    """Adapt a ``Gtk.SpinButton`` storing inches to display/edit in the active unit."""

    def __init__(
        self,
        spin: Gtk.SpinButton,
        min_in: float,
        max_in: float,
        step_in: float = 1.0,
        digits_in: int = 1,
        *,
        initial_in: float | None = None,
        label: Gtk.Label | None = None,
        label_template: str = "{unit}",
        unit_system: str | None = None,
    ) -> None:
        self.spin = spin
        self.min_in = float(min_in)
        self.max_in = float(max_in)
        self.step_in = float(step_in)
        self.digits_in = int(digits_in)
        self.label = label
        self.label_template = label_template
        raw_init = float(initial_in) if initial_in is not None else float(spin.get_value())
        self._canonical_inches = max(self.min_in, min(self.max_in, raw_init))
        self._current_unit = unit_system or get_unit_system()
        self._updating = False
        self.refresh_units(self._current_unit)

    def set_inches(self, value_in: float) -> None:
        """Set the canonical length in inches and update the displayed spin value."""
        self._canonical_inches = max(self.min_in, min(self.max_in, float(value_in)))
        disp = inches_to_unit(self._canonical_inches, self._current_unit)
        self._updating = True
        try:
            self.spin.set_value(disp)
        finally:
            self._updating = False

    def read_inches(self) -> float:
        """Read the current spin value, convert to inches, and store canonically."""
        if self._updating:
            return self._canonical_inches
        raw_in = unit_to_inches(float(self.spin.get_value()), self._current_unit)
        self._canonical_inches = max(self.min_in, min(self.max_in, raw_in))
        return self._canonical_inches

    def get_inches(self) -> float:
        """Return the last stored canonical length in inches without rounding drift."""
        return self._canonical_inches

    def refresh_units(self, unit_system: str | None = None) -> None:
        """Reconfigure spin bounds, digits, value, and label for ``unit_system``."""
        target = unit_system or get_unit_system()
        if is_metric_system(target):
            lo = inches_to_unit(self.min_in, target)
            hi = inches_to_unit(self.max_in, target)
            step, digits = metric_spin_step_digits(self.step_in, target)
        else:
            lo = self.min_in
            hi = self.max_in
            step = self.step_in
            digits = self.digits_in

        disp = inches_to_unit(self._canonical_inches, target)
        self._updating = True
        try:
            self.spin.set_digits(digits)
            self.spin.set_climb_rate(step)
            self.spin.get_adjustment().configure(disp, lo, hi, step, step * 5.0, 0.0)
            self._current_unit = target
        finally:
            self._updating = False

        if self.label is not None:
            self.label.set_label(self.label_template.format(unit=unit_suffix(target)))


class PitchSpinAdapter:
    """Adapt a roof/vault pitch ``Gtk.SpinButton`` between ``rise/run`` and degrees."""

    def __init__(
        self,
        spin: Gtk.SpinButton,
        min_rise: float,
        max_rise: float,
        step_rise: float = 0.5,
        digits_rise: int = 1,
        *,
        initial_rise: float | None = None,
        initial_run: float = 12.0,
        label: Gtk.Label | None = None,
        imperial_label: str = "/12",
        metric_label: str = "°",
        imperial_only_widgets: tuple[Gtk.Widget, ...] = (),
        metric_only_widgets: tuple[Gtk.Widget, ...] = (),
        unit_system: str | None = None,
    ) -> None:
        self.spin = spin
        self.min_rise = float(min_rise)
        self.max_rise = float(max_rise)
        self.step_rise = float(step_rise)
        self.digits_rise = int(digits_rise)
        self.label = label
        self.imperial_label = imperial_label
        self.metric_label = metric_label
        self.imperial_only_widgets = imperial_only_widgets
        self.metric_only_widgets = metric_only_widgets

        raw_init = float(initial_rise) if initial_rise is not None else float(spin.get_value())
        self._canonical_rise = max(self.min_rise, min(self.max_rise, raw_init))
        self._canonical_run = float(initial_run) if float(initial_run) > 0.0 else 12.0
        self._is_metric = is_metric_system(unit_system)
        self._updating = False
        self.refresh_units(unit_system, run=self._canonical_run)

    def set_rise(self, rise: float, run: float = 12.0) -> None:
        """Set canonical pitch ``rise`` over ``run`` and update displayed spin value."""
        self._canonical_rise = max(self.min_rise, min(self.max_rise, float(rise)))
        self._canonical_run = float(run) if float(run) > 0.0 else 12.0
        disp = (
            pitch_rise_to_degrees(self._canonical_rise, self._canonical_run)
            if self._is_metric
            else self._canonical_rise
        )
        self._updating = True
        try:
            self.spin.set_value(disp)
        finally:
            self._updating = False

    def read_rise(self, run: float | None = None) -> float:
        """Read displayed spin value (degrees or rise) and return canonical ``rise``."""
        if run is not None and float(run) > 0.0:
            self._canonical_run = float(run)
        if self._updating:
            return self._canonical_rise
        raw = float(self.spin.get_value())
        rise = (
            degrees_to_pitch_rise(raw, self._canonical_run)
            if self._is_metric
            else raw
        )
        self._canonical_rise = max(self.min_rise, min(self.max_rise, rise))
        return self._canonical_rise

    def get_rise(self) -> float:
        """Return the last stored canonical pitch rise without rounding drift."""
        return self._canonical_rise

    def refresh_units(
        self,
        unit_system: str | None = None,
        run: float | None = None,
    ) -> None:
        """Reconfigure pitch spin bounds, step, label, and visibility for ``unit_system``."""
        if run is not None and float(run) > 0.0:
            self._canonical_run = float(run)
        metric = is_metric_system(unit_system)
        if metric:
            lo = round(pitch_rise_to_degrees(self.min_rise, self._canonical_run), 1)
            hi = round(pitch_rise_to_degrees(self.max_rise, self._canonical_run), 1)
            step = 0.5
            digits = 1
            disp = pitch_rise_to_degrees(self._canonical_rise, self._canonical_run)
        else:
            lo = self.min_rise
            hi = self.max_rise
            step = self.step_rise
            digits = self.digits_rise
            disp = self._canonical_rise

        self._updating = True
        try:
            self.spin.set_digits(digits)
            self.spin.set_climb_rate(step)
            self.spin.get_adjustment().configure(disp, lo, hi, step, step * 5.0, 0.0)
            self._is_metric = metric
        finally:
            self._updating = False

        if self.label is not None:
            self.label.set_label(self.metric_label if metric else self.imperial_label)
        for widget in self.imperial_only_widgets:
            widget.set_visible(not metric)
        for widget in self.metric_only_widgets:
            widget.set_visible(metric)
