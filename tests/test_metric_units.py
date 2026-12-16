"""Headless tests for metric/imperial unit support in ``measurement_utils``."""

from __future__ import annotations

from collections.abc import Iterator

import pytest

from EstiSketch import config
from EstiSketch.measurement_utils import (
    MeasurementConverter,
    format_length,
    format_ruler_label,
    parse_distance,
    set_unit_system,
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
