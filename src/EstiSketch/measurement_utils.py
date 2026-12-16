"""Length parsing and formatting for imperial and metric unit systems.

All model lengths are stored in inches; the active unit system only affects how
lengths are displayed and how unit-less typed numbers are interpreted.
"""

from __future__ import annotations

import re

UNITS_FEET_INCHES = "feet_inches"
UNITS_METERS = "meters"
UNITS_CENTIMETERS = "centimeters"
UNITS_MILLIMETERS = "millimeters"

UNIT_SYSTEMS: tuple[str, ...] = (
    UNITS_FEET_INCHES,
    UNITS_METERS,
    UNITS_CENTIMETERS,
    UNITS_MILLIMETERS,
)

# Inches per metric unit (exact: 1 in == 25.4 mm).
_INCHES_PER_METRIC: dict[str, float] = {"mm": 1 / 25.4, "cm": 1 / 2.54, "m": 100 / 2.54}
# unit system -> (suffix, decimals shown)
_METRIC_SYSTEMS: dict[str, tuple[str, int]] = {
    UNITS_METERS: ("m", 3),
    UNITS_CENTIMETERS: ("cm", 1),
    UNITS_MILLIMETERS: ("mm", 0),
}
_METRIC_RE = re.compile(r"\s*(-?\d+(?:\.\d+)?)\s*(mm|cm|m)\s*")

_active_unit_system: str = UNITS_FEET_INCHES


def set_unit_system(unit_system: str) -> None:
    """Set the process-wide display unit system.

    Args:
        unit_system: One of ``UNIT_SYSTEMS``; unknown values raise ``ValueError``.
    """
    global _active_unit_system
    if unit_system not in UNIT_SYSTEMS:
        raise ValueError(f"Unknown unit system: {unit_system!r}")
    _active_unit_system = unit_system


def get_unit_system() -> str:
    """Return the active display unit system identifier."""
    return _active_unit_system


def is_metric() -> bool:
    """Return True when the active unit system is metric."""
    return _active_unit_system in _METRIC_SYSTEMS


def format_metric(inches: float, unit_system: str | None = None) -> str:
    """Format a length in inches in the given (or active) metric unit.

    Args:
        inches: Length in inches.
        unit_system: ``meters``/``centimeters``/``millimeters``; defaults to the active system.
    """
    system = unit_system or _active_unit_system
    suffix, decimals = _METRIC_SYSTEMS[system]
    value = float(inches) / _INCHES_PER_METRIC[suffix]
    text = f"{value:.{decimals}f}"
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    if text in ("-0", ""):
        text = "0"
    return f"{text} {suffix}"


def format_ruler_label(inches: float) -> str:
    """Return a compact ruler tick label for a length in inches in the active unit system."""
    if is_metric():
        suffix, _decimals = _METRIC_SYSTEMS[_active_unit_system]
        value = float(inches) / _INCHES_PER_METRIC[suffix]
        return f"{value:.{2 if suffix == 'm' else 0}f} {suffix}"
    return f"{int(inches / 12)} ft"


def format_length(inches: float) -> str:
    """Format a length in inches using the active unit system (no fractions)."""
    if is_metric():
        return format_metric(inches)
    return MeasurementConverter.format_measurement(inches, use_fraction=False)


class MeasurementConverter:
    """Parse and format lengths (inches internally) in the active unit system."""

    @staticmethod
    def parse_measurement(input_val):
        if isinstance(input_val, (int, float)):
            return float(input_val)
        if isinstance(input_val, str):
            metric = _METRIC_RE.fullmatch(input_val.lower())
            if metric:
                return float(metric.group(1)) * _INCHES_PER_METRIC[metric.group(2)]
            if is_metric() and "'" not in input_val:
                suffix = _METRIC_SYSTEMS[_active_unit_system][0]
                try:
                    return float(input_val) * _INCHES_PER_METRIC[suffix]
                except ValueError:
                    raise ValueError("Invalid measurement format.") from None
            if "'" in input_val:
                pattern = r"^\s*(\d+)\s*'\s*(?:(\d+(?:\.\d+)?)(?:\s*(\d+/\d+))?)?\s*(?:\"|$)"
                m = re.match(pattern, input_val)
                if m:
                    feet = float(m.group(1))
                    inches_val = float(m.group(2)) if m.group(2) else 0.0
                    if m.group(3):
                        num, den = m.group(3).split("/")
                        inches_val += float(num) / float(den)
                    return feet * 12 + inches_val
                numbers = re.findall(r"[\d\.]+", input_val)
                if numbers:
                    feet = float(numbers[0])
                    inches_val = float(numbers[1]) if len(numbers) > 1 else 0.0
                    return feet * 12 + inches_val
            else:
                try:
                    return float(input_val)
                except Exception:
                    raise ValueError("Invalid measurement format.")
        raise ValueError("Unsupported measurement input type.")

    @staticmethod
    def format_measurement(inches, use_fraction=False):
        if is_metric():
            return format_metric(inches)
        feet = int(inches // 12)
        remaining_inches = inches - (feet * 12)
        if use_fraction:
            frac_den = 8
            whole_inches = int(remaining_inches)
            frac = remaining_inches - whole_inches
            rounded_frac = round(frac * frac_den) / frac_den
            if rounded_frac >= 1.0:
                whole_inches += 1
                rounded_frac = 0.0
            if whole_inches >= 12:
                feet += whole_inches // 12
                whole_inches %= 12
            frac_str = ""
            if rounded_frac > 0:
                num = int(round(rounded_frac * frac_den))
                frac_str = f" {num}/{frac_den}"
            return f"{feet}' {whole_inches}{frac_str}\""
        else:
            rounded_inches = round(remaining_inches, 2)
            if rounded_inches >= 12.0:
                feet += 1
                rounded_inches = 0.0
            return f"{feet}' {rounded_inches}\""


def parse_distance(text: str) -> float:
    """Parse a user-typed distance into inches.

    Accepts imperial (``24' 0"``, ``24'``, ``288``, ``288"``) and metric
    (``7500 mm``, ``750 cm``, ``7.5 m``) input. Plain numbers are inches.
    Raises ``ValueError`` for empty, malformed or non-positive values.
    """
    if text is None or not text.strip():
        raise ValueError("Enter a distance.")
    s = text.strip().lower()
    m = re.fullmatch(r"(\d+(?:\.\d+)?)\s*(mm|cm|m)", s)
    if m:
        value = float(m.group(1)) * _INCHES_PER_METRIC[m.group(2)]
    else:
        if s.endswith('"') and "'" not in s:
            s = s[:-1].strip()
        value = MeasurementConverter.parse_measurement(s)
    if value <= 0:
        raise ValueError("Distance must be greater than zero.")
    return value


def format_ft_in(inches: float) -> str:
    """Format a length in inches as a feet-and-inches string (e.g. ``6' 2"``)."""
    total_inches = round(float(inches), 2)
    sign = "-" if total_inches < 0 else ""
    abs_inches = abs(total_inches)
    feet = int(abs_inches // 12.0)
    rem_inches = abs_inches % 12.0
    if abs(rem_inches - round(rem_inches)) < 0.05:
        rounded_rem = int(round(rem_inches))
        if rounded_rem >= 12:
            feet += 1
            rounded_rem = 0
        return f"{sign}{feet}' {rounded_rem}\""
    return f"{sign}{feet}' {rem_inches:.1f}\""
