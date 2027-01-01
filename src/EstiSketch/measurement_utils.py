"""Length parsing and formatting for imperial and metric unit systems.

All model lengths are stored in inches; the active unit system only affects how
lengths are displayed and how unit-less typed numbers are interpreted.
"""

from __future__ import annotations

import locale
import math
import os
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
FT_TO_M: float = 0.3048
SQFT_TO_SQM: float = FT_TO_M * FT_TO_M
# unit system -> (suffix, decimals shown)
_METRIC_SYSTEMS: dict[str, tuple[str, int]] = {
    UNITS_METERS: ("m", 3),
    UNITS_CENTIMETERS: ("cm", 1),
    UNITS_MILLIMETERS: ("mm", 0),
}
_METRIC_RE = re.compile(r"\s*(-?\d+(?:\.\d+)?)\s*(mm|cm|m)\s*")
_IMPERIAL_TERRITORIES: frozenset[str] = frozenset({"US", "LR", "MM"})

_active_unit_system: str = UNITS_FEET_INCHES


def detect_locale_unit_system(locale_name: str | None = None) -> str:
    """Infer an initial unit system from ``locale_name`` or the process locale.

    Args:
        locale_name: Optional POSIX/BCP-47 locale string (e.g. ``"fr_FR.UTF-8"``).

    Returns:
        ``UNITS_FEET_INCHES`` for ``US``/``LR``/``MM`` or ambiguous/C locales, and
        ``UNITS_METERS`` for metric-territory locales.
    """
    raw = locale_name
    if raw is None:
        for env_key in ("LC_ALL", "LC_MEASUREMENT", "LANG"):
            val = os.environ.get(env_key, "").strip()
            if val:
                raw = val
                break
        if not raw:
            try:
                raw = locale.getlocale()[0] or ""
            except (ValueError, TypeError):
                raw = ""
    cleaned = raw.strip().split("@", 1)[0].split(".", 1)[0]
    if not cleaned or cleaned.upper() in ("C", "POSIX"):
        return UNITS_FEET_INCHES
    parts = [p for p in re.split(r"[_-]", cleaned) if p]
    if len(parts) < 2:
        return UNITS_FEET_INCHES
    territory = parts[-1].upper()
    if len(territory) != 2 or not territory.isalpha():
        return UNITS_FEET_INCHES
    return UNITS_FEET_INCHES if territory in _IMPERIAL_TERRITORIES else UNITS_METERS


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


def _resolve_unit_system(unit_system: str | None = None) -> str:
    """Return ``unit_system`` (or the active system if None), validating it."""
    system = _active_unit_system if unit_system is None else unit_system
    if system not in UNIT_SYSTEMS:
        raise ValueError(f"Unknown unit system: {system!r}")
    return system


def is_metric_system(unit_system: str | None = None) -> bool:
    """Return True when the given (or active) unit system is metric.

    Args:
        unit_system: Optional unit system identifier from ``UNIT_SYSTEMS``.
    """
    return _resolve_unit_system(unit_system) in _METRIC_SYSTEMS


def is_metric() -> bool:
    """Return True when the active unit system is metric."""
    return is_metric_system()


def unit_suffix(unit_system: str | None = None) -> str:
    """Return the short unit suffix (``'in'``, ``'m'``, ``'cm'``, or ``'mm'``).

    Args:
        unit_system: Optional unit system identifier from ``UNIT_SYSTEMS``.
    """
    system = _resolve_unit_system(unit_system)
    if system in _METRIC_SYSTEMS:
        return _METRIC_SYSTEMS[system][0]
    return "in"


def unit_label(unit_system: str | None = None) -> str:
    """Return the display label for scalar lengths (``'inches'``, ``'m'``, ``'cm'``, ``'mm'``).

    Args:
        unit_system: Optional unit system identifier from ``UNIT_SYSTEMS``.
    """
    system = _resolve_unit_system(unit_system)
    if system in _METRIC_SYSTEMS:
        return _METRIC_SYSTEMS[system][0]
    return "inches"


def inches_to_unit(inches: float, unit_system: str | None = None) -> float:
    """Convert an internal length in inches into the target unit system.

    Args:
        inches: Length in inches.
        unit_system: Target unit system identifier; defaults to the active system.

    Returns:
        Length expressed in inches (imperial) or meters/centimeters/millimeters.
    """
    system = _resolve_unit_system(unit_system)
    if system in _METRIC_SYSTEMS:
        suffix = _METRIC_SYSTEMS[system][0]
        return float(inches) / _INCHES_PER_METRIC[suffix]
    return float(inches)


def unit_to_inches(value: float, unit_system: str | None = None) -> float:
    """Convert a scalar length in the given unit system back into inches.

    Args:
        value: Length in inches (imperial) or meters/centimeters/millimeters.
        unit_system: Source unit system identifier; defaults to the active system.

    Returns:
        Equivalent length in inches.
    """
    system = _resolve_unit_system(unit_system)
    if system in _METRIC_SYSTEMS:
        suffix = _METRIC_SYSTEMS[system][0]
        return float(value) * _INCHES_PER_METRIC[suffix]
    return float(value)


def major_unit_inches(unit_system: str | None = None) -> float:
    """Return one major drafting unit in inches (12.0 in = 1 ft, or 1 m in metric).

    Args:
        unit_system: Optional unit system identifier from ``UNIT_SYSTEMS``.
    """
    if is_metric_system(unit_system):
        return _INCHES_PER_METRIC["m"]
    return 12.0


def major_unit_name(unit_system: str | None = None) -> str:
    """Return the singular name of the major drafting unit (``'foot'`` or ``'meter'``).

    Args:
        unit_system: Optional unit system identifier from ``UNIT_SYSTEMS``.
    """
    return "meter" if is_metric_system(unit_system) else "foot"


def area_unit_label(unit_system: str | None = None) -> str:
    """Return the architectural area unit suffix (``'m²'`` in metric, ``'sq ft'`` in imperial).

    Args:
        unit_system: Optional unit system identifier from ``UNIT_SYSTEMS``.
    """
    return "m²" if is_metric_system(unit_system) else "sq ft"


def linear_unit_label(unit_system: str | None = None, *, imperial: str = "ft") -> str:
    """Return the architectural summary linear unit suffix (``'m'`` in metric).

    Args:
        unit_system: Optional unit system identifier from ``UNIT_SYSTEMS``.
        imperial: Suffix used in imperial mode (typically ``'ft'`` or ``'LF'``).
    """
    return "m" if is_metric_system(unit_system) else imperial


def sqft_to_display_area(sqft: float, unit_system: str | None = None) -> float:
    """Convert an area in square feet into square meters (metric) or square feet (imperial).

    Args:
        sqft: Area in square feet.
        unit_system: Optional unit system identifier from ``UNIT_SYSTEMS``.
    """
    if is_metric_system(unit_system):
        return float(sqft) * SQFT_TO_SQM
    return float(sqft)


def ft_to_display_linear(feet: float, unit_system: str | None = None) -> float:
    """Convert a length in feet into meters (metric) or feet (imperial).

    Args:
        feet: Length in feet.
        unit_system: Optional unit system identifier from ``UNIT_SYSTEMS``.
    """
    if is_metric_system(unit_system):
        return float(feet) * FT_TO_M
    return float(feet)


def format_area_sqft(
    sqft: float,
    unit_system: str | None = None,
    *,
    decimals: int | None = None,
) -> str:
    """Format an area stored in square feet using the active or specified unit system.

    Args:
        sqft: Area in square feet.
        unit_system: Optional unit system identifier from ``UNIT_SYSTEMS``.
        decimals: Optional decimal precision override (defaults to 2 for metric, 1 for imperial).
    """
    metric = is_metric_system(unit_system)
    d = (2 if metric else 1) if decimals is None else decimals
    val = sqft_to_display_area(sqft, unit_system)
    return f"{val:,.{d}f} {area_unit_label(unit_system)}"


def format_linear_ft(
    feet: float,
    unit_system: str | None = None,
    *,
    imperial_suffix: str = "ft",
    decimals: int | None = None,
) -> str:
    """Format a length stored in feet as ``ft``/``LF`` (imperial) or ``m`` (metric).

    Args:
        feet: Length in feet.
        unit_system: Optional unit system identifier from ``UNIT_SYSTEMS``.
        imperial_suffix: Suffix used in imperial mode (e.g. ``'ft'`` or ``'LF'``).
        decimals: Optional decimal precision override (defaults to 2 for metric, 1 for imperial).
    """
    metric = is_metric_system(unit_system)
    d = (2 if metric else 1) if decimals is None else decimals
    val = ft_to_display_linear(feet, unit_system)
    return f"{val:,.{d}f} {linear_unit_label(unit_system, imperial=imperial_suffix)}"


def pitch_rise_to_degrees(rise: float, run: float = 12.0) -> float:
    """Convert a roof pitch ``rise / run`` into slope angle in degrees.

    Args:
        rise: Vertical rise per ``run`` units (e.g. ``6.0`` in ``6/12``).
        run: Horizontal run base (defaults to ``12.0``; non-positive falls back to ``12.0``).
    """
    effective_run = float(run) if float(run) > 0.0 else 12.0
    return math.degrees(math.atan2(float(rise), effective_run))


def degrees_to_pitch_rise(degrees: float, run: float = 12.0) -> float:
    """Convert a roof slope angle in degrees back into ``rise`` over ``run``.

    Args:
        degrees: Slope angle in degrees (clamped to ``[0.0, 89.0]``).
        run: Horizontal run base (defaults to ``12.0``; non-positive falls back to ``12.0``).
    """
    clamped = max(0.0, min(89.0, float(degrees)))
    effective_run = float(run) if float(run) > 0.0 else 12.0
    return effective_run * math.tan(math.radians(clamped))


def format_pitch(
    rise: float,
    run: float = 12.0,
    unit_system: str | None = None,
) -> str:
    """Format a roof pitch as ``rise/run`` (imperial) or degrees (metric).

    Args:
        rise: Vertical rise per ``run`` units.
        run: Horizontal run base (defaults to ``12.0``).
        unit_system: Optional unit system identifier from ``UNIT_SYSTEMS``.
    """
    if is_metric_system(unit_system):
        return f"{pitch_rise_to_degrees(rise, run):.1f}°"
    effective_run = float(run) if float(run) > 0.0 else 12.0
    return f"{float(rise):g}/{effective_run:.0f}"


def format_length_compact(
    inches: float,
    unit_system: str | None = None,
    *,
    imperial_decimals: int | None = None,
) -> str:
    """Format a compact dimension in inches using ``\"`` (imperial) or active metric unit.

    Args:
        inches: Length in inches.
        unit_system: Optional unit system identifier from ``UNIT_SYSTEMS``.
        imperial_decimals: Fixed decimal places in imperial mode; when ``None``,
            trailing zeros up to 2 decimal places are stripped (e.g. ``6\"`` or ``5.5\"``).
    """
    system = _resolve_unit_system(unit_system)
    if is_metric_system(system):
        return format_metric(inches, system)
    if imperial_decimals is not None:
        return f'{float(inches):.{imperial_decimals}f}"'
    rounded = round(float(inches), 2)
    if abs(rounded - round(rounded)) < 1e-3:
        return f'{int(round(rounded))}"'
    return f'{rounded:g}"'


def metric_spin_step_digits(base_step_in: float, unit_system: str) -> tuple[float, int]:
    """Return ``(step_display, digits)`` for a metric spinbutton given its imperial step.

    Args:
        base_step_in: Nominal step increment in inches.
        unit_system: Target metric unit system identifier.
    """
    if unit_system == UNITS_MILLIMETERS:
        if base_step_in >= 1.0:
            return (10.0, 0)
        if base_step_in >= 0.5:
            return (5.0, 0)
        return (1.0, 1)
    if unit_system == UNITS_CENTIMETERS:
        if base_step_in >= 1.0:
            return (1.0, 1)
        if base_step_in >= 0.5:
            return (0.5, 1)
        return (0.5, 2)
    if unit_system == UNITS_METERS:
        if base_step_in >= 1.0:
            return (0.05, 3)
        if base_step_in >= 0.5:
            return (0.01, 3)
        return (0.005, 3)
    return (float(base_step_in), 2)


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


def grid_spacings_inches(unit_system: str | None = None) -> tuple[float, float]:
    """Return ``(minor_in, major_in)`` background grid spacings in model inches."""
    if is_metric_system(unit_system):
        return (25.0 / 2.54, 200.0 / 2.54)  # 0.25 m minor, 2.0 m major
    return (12.0, 96.0)  # 1 ft minor, 8 ft major
