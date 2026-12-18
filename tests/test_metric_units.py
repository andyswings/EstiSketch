"""Headless tests for metric/imperial unit support in ``measurement_utils``."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest

from EstiSketch import config
from EstiSketch.measurement_utils import (
    FT_TO_M,
    MeasurementConverter,
    SQFT_TO_SQM,
    area_unit_label,
    degrees_to_pitch_rise,
    detect_locale_unit_system,
    format_area_sqft,
    format_length,
    format_length_compact,
    format_linear_ft,
    format_pitch,
    format_ruler_label,
    ft_to_display_linear,
    inches_to_unit,
    is_metric_system,
    linear_unit_label,
    major_unit_inches,
    major_unit_name,
    metric_spin_step_digits,
    parse_distance,
    pitch_rise_to_degrees,
    set_unit_system,
    sqft_to_display_area,
    unit_label,
    unit_suffix,
    unit_to_inches,
)
from EstiSketch.settings_schema import normalize_settings


@pytest.fixture(autouse=True)
def _reset_units() -> Iterator[None]:
    set_unit_system("feet_inches")
    yield
    set_unit_system("feet_inches")


def test_imperial_default_unchanged() -> None:
    assert MeasurementConverter.format_measurement(30.0) == "2' 6.0\""
    assert MeasurementConverter.parse_measurement("2' 6\"") == 30.0
    assert MeasurementConverter.parse_measurement("24") == 24.0


@pytest.mark.parametrize(
    ("system", "expected"),
    [("meters", "1 m"), ("centimeters", "100 cm"), ("millimeters", "1000 mm")],
)
def test_format_metric(system: str, expected: str) -> None:
    set_unit_system(system)
    assert format_length(100 / 2.54) == expected
    assert MeasurementConverter.format_measurement(100 / 2.54) == expected


def test_format_metric_rounding_and_zero() -> None:
    set_unit_system("meters")
    assert format_length(144.0) == "3.658 m"
    assert format_length(0.0) == "0 m"


def test_parse_unitless_uses_active_metric_unit() -> None:
    set_unit_system("centimeters")
    assert MeasurementConverter.parse_measurement("254") == pytest.approx(100.0)
    set_unit_system("millimeters")
    assert MeasurementConverter.parse_measurement("254") == pytest.approx(10.0)
    set_unit_system("meters")
    assert MeasurementConverter.parse_measurement("2.54") == pytest.approx(100.0)
    assert parse_distance("2.54") == pytest.approx(100.0)


def test_explicit_suffixes_accepted_in_any_mode() -> None:
    assert MeasurementConverter.parse_measurement("2.54 m") == pytest.approx(100.0)
    assert MeasurementConverter.parse_measurement("25.4mm") == pytest.approx(1.0)
    set_unit_system("meters")
    assert MeasurementConverter.parse_measurement("2' 6\"") == 30.0
    with pytest.raises(ValueError):
        MeasurementConverter.parse_measurement("abc")


def test_unknown_unit_system_rejected() -> None:
    with pytest.raises(ValueError):
        set_unit_system("furlongs")


def test_ruler_label() -> None:
    assert format_ruler_label(96.0) == "8 ft"
    set_unit_system("meters")
    assert format_ruler_label(96.0) == "2.44 m"
    set_unit_system("millimeters")
    assert format_ruler_label(96.0) == "2438 mm"


def test_units_setting_normalizes() -> None:
    assert config.DEFAULT_SETTINGS["UNITS"] == "feet_inches"
    assert normalize_settings({"UNITS": "meters"}, config.DEFAULT_SETTINGS)["UNITS"] == "meters"
    assert normalize_settings({"UNITS": "bogus"}, config.DEFAULT_SETTINGS)["UNITS"] == "feet_inches"


def test_scalar_unit_helpers_and_round_trips() -> None:
    assert not is_metric_system("feet_inches")
    assert unit_suffix("feet_inches") == "in"
    assert unit_label("feet_inches") == "inches"
    assert major_unit_inches("feet_inches") == pytest.approx(12.0)
    assert major_unit_name("feet_inches") == "foot"
    assert inches_to_unit(96.0, "feet_inches") == pytest.approx(96.0)
    assert unit_to_inches(96.0, "feet_inches") == pytest.approx(96.0)

    expected = [
        ("millimeters", "mm", 96.0 * 25.4),
        ("centimeters", "cm", 96.0 * 2.54),
        ("meters", "m", 96.0 * 0.0254),
    ]
    for system, suffix, converted in expected:
        assert is_metric_system(system)
        assert unit_suffix(system) == suffix
        assert unit_label(system) == suffix
        assert major_unit_inches(system) == pytest.approx(100.0 / 2.54)
        assert major_unit_name(system) == "meter"
        assert inches_to_unit(96.0, system) == pytest.approx(converted)
        assert unit_to_inches(converted, system) == pytest.approx(96.0)

    for fn in (
        is_metric_system,
        unit_suffix,
        unit_label,
        major_unit_inches,
        major_unit_name,
    ):
        with pytest.raises(ValueError):
            fn("furlongs")
    with pytest.raises(ValueError):
        inches_to_unit(12.0, "furlongs")
    with pytest.raises(ValueError):
        unit_to_inches(12.0, "furlongs")


def test_area_and_summary_linear_helpers() -> None:
    assert area_unit_label("feet_inches") == "sq ft"
    assert linear_unit_label("feet_inches") == "ft"
    assert linear_unit_label("feet_inches", imperial="LF") == "LF"
    assert sqft_to_display_area(100.0, "feet_inches") == pytest.approx(100.0)
    assert ft_to_display_linear(40.0, "feet_inches") == pytest.approx(40.0)
    assert format_area_sqft(100.0, "feet_inches") == "100.0 sq ft"
    assert format_linear_ft(40.0, "feet_inches") == "40.0 ft"
    assert format_linear_ft(40.0, "feet_inches", imperial_suffix="LF") == "40.0 LF"

    for system in ("meters", "centimeters", "millimeters"):
        assert area_unit_label(system) == "m²"
        assert linear_unit_label(system) == "m"
        assert linear_unit_label(system, imperial="LF") == "m"
        assert sqft_to_display_area(100.0, system) == pytest.approx(100.0 * SQFT_TO_SQM)
        assert ft_to_display_linear(40.0, system) == pytest.approx(40.0 * FT_TO_M)
        assert format_area_sqft(100.0, system) == "9.29 m²"
        assert format_linear_ft(40.0, system) == "12.19 m"
        assert format_linear_ft(40.0, system, imperial_suffix="LF") == "12.19 m"
        assert format_area_sqft(100.0, system, decimals=1) == "9.3 m²"


def test_pitch_compact_length_and_spin_step_helpers() -> None:
    assert pitch_rise_to_degrees(4.0, 12.0) == pytest.approx(18.4349488, rel=1e-5)
    assert pitch_rise_to_degrees(6.0, 12.0) == pytest.approx(26.5650512, rel=1e-5)
    assert pitch_rise_to_degrees(12.0, 12.0) == pytest.approx(45.0, abs=1e-6)
    assert degrees_to_pitch_rise(45.0, 12.0) == pytest.approx(12.0, abs=1e-6)
    assert degrees_to_pitch_rise(26.5650512, 12.0) == pytest.approx(6.0, rel=1e-5)

    assert format_pitch(6.0, 12.0, "feet_inches") == "6/12"
    assert format_pitch(6.0, 12.0, "millimeters") == "26.6°"
    assert format_pitch(12.0, 12.0, "meters") == "45.0°"

    assert format_length_compact(6.0, "feet_inches") == '6"'
    assert format_length_compact(5.5, "feet_inches") == '5.5"'
    assert format_length_compact(5.5, "feet_inches", imperial_decimals=2) == '5.50"'
    assert format_length_compact(6.0, "millimeters") == "152 mm"
    assert format_length_compact(6.0, "centimeters") == "15.2 cm"
    assert format_length_compact(6.0, "meters") == "0.152 m"

    assert metric_spin_step_digits(1.0, "millimeters") == (10.0, 0)
    assert metric_spin_step_digits(0.5, "millimeters") == (5.0, 0)
    assert metric_spin_step_digits(0.25, "millimeters") == (1.0, 1)
    assert metric_spin_step_digits(1.0, "centimeters") == (1.0, 1)
    assert metric_spin_step_digits(1.0, "meters") == (0.05, 3)


def test_detect_locale_unit_system_and_first_run_config(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """First-run config infers metric units for non-US locales while preserving saved configs."""
    assert detect_locale_unit_system("en_US.UTF-8") == "feet_inches"
    assert detect_locale_unit_system("fr_FR.UTF-8") == "meters"
    assert detect_locale_unit_system("de_DE.UTF-8") == "meters"
    assert detect_locale_unit_system("en_GB.UTF-8") == "meters"
    assert detect_locale_unit_system("en-CA") == "meters"
    assert detect_locale_unit_system("C") == "feet_inches"
    assert detect_locale_unit_system("POSIX") == "feet_inches"
    assert detect_locale_unit_system("") == "feet_inches"

    missing_cfg = tmp_path / "settings.json"
    monkeypatch.setattr(config, "CONFIG_FILE", str(missing_cfg))
    monkeypatch.setenv("LC_ALL", "fr_FR.UTF-8")
    assert config.load_config()["UNITS"] == "meters"

    # Existing config without UNITS preserves DEFAULT_SETTINGS["UNITS"] ("feet_inches")
    missing_cfg.write_text('{"SHOW_GRID": true}', encoding="utf-8")
    assert config.load_config()["UNITS"] == "feet_inches"
