"""Light multi-family (1-4 unit) tagging model and per-unit summaries.

A ``BuildingUnit`` is a dwelling unit (duplex/triplex/quadplex) that canvas objects can be
tagged with through a string ``unit_id`` attribute. An empty ``unit_id`` means the object is
shared/common (e.g. party walls, corridors, roofs). Areas are in square feet and lengths in
feet; geometry input is in model inches. This module has no GTK/Cairo dependencies.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Sequence

from ..Canvas.utils import generate_identifier
from ..geometry.arc_wall import arc_wall_length, is_curved_wall
from ..geometry.room_holes import room_floor_area_sqft

MAX_BUILDING_UNITS = 4
DEFAULT_UNIT_COLORS: tuple[tuple[float, float, float], ...] = (
    (0.20, 0.52, 0.89),
    (0.96, 0.47, 0.16),
    (0.25, 0.70, 0.35),
    (0.70, 0.35, 0.80),
)


@dataclass
class BuildingUnit:
    """A dwelling unit within a 1-4 unit building."""

    name: str = "Unit A"
    color: tuple[float, float, float] = DEFAULT_UNIT_COLORS[0]
    id: str = ""

    def __post_init__(self) -> None:
        if not self.id:
            self.id = generate_identifier("unit")

    @property
    def identifier(self) -> str:
        """Alias for ``id`` so all objects expose ``.identifier`` consistently."""
        return self.id


@dataclass(frozen=True)
class UnitSummary:
    """Aggregated quantities for one unit (``unit_id == ""`` is shared/common)."""

    unit_id: str
    name: str
    room_count: int = 0
    floor_area_sqft: float = 0.0
    wall_length_ft: float = 0.0
    door_count: int = 0
    window_count: int = 0
    fixture_count: int = 0


@dataclass
class _Totals:
    rooms: int = 0
    area: float = 0.0
    wall_lf: float = 0.0
    doors: int = 0
    windows: int = 0
    fixtures: int = 0


def unit_id_of(obj: object) -> str:
    """Return the unit tag of ``obj`` (empty string when untagged/shared)."""
    return str(getattr(obj, "unit_id", "") or "")


def add_building_unit(
    units: list[BuildingUnit], name: str | None = None
) -> BuildingUnit:
    """Append a new unit to ``units`` and return it.

    Raises:
        ValueError: If ``units`` already holds ``MAX_BUILDING_UNITS`` units.
    """
    if len(units) >= MAX_BUILDING_UNITS:
        raise ValueError(f"EstiSketch supports at most {MAX_BUILDING_UNITS} units per building.")
    index = len(units)
    unit = BuildingUnit(
        name=name or f"Unit {chr(ord('A') + index)}",
        color=DEFAULT_UNIT_COLORS[index % len(DEFAULT_UNIT_COLORS)],
    )
    units.append(unit)
    return unit


def assign_unit(objects: Iterable[object], unit_id: str, units: Sequence[BuildingUnit]) -> int:
    """Tag ``objects`` with ``unit_id`` (``""`` clears the tag) and return the count tagged.

    Raises:
        ValueError: If ``unit_id`` is non-empty and not in ``units``.
    """
    if unit_id and unit_id not in {u.id for u in units}:
        raise ValueError(f"Unknown unit id: {unit_id!r}")
    count = 0
    for obj in objects:
        obj.unit_id = unit_id  # type: ignore[attr-defined]
        count += 1
    return count


def remove_building_unit(
    units: list[BuildingUnit], unit_id: str, objects: Iterable[object]
) -> None:
    """Remove a unit and clear the tag from every object in ``objects`` that used it."""
    units[:] = [u for u in units if u.id != unit_id]
    for obj in objects:
        if unit_id_of(obj) == unit_id:
            obj.unit_id = ""  # type: ignore[attr-defined]


def _wall_length_ft(wall: object) -> float:
    if is_curved_wall(wall):
        return arc_wall_length(wall) / 12.0
    sx, sy = getattr(wall, "start")
    ex, ey = getattr(wall, "end")
    return ((ex - sx) ** 2 + (ey - sy) ** 2) ** 0.5 / 12.0


def compute_unit_summaries(
    canvas: object, units: Sequence[BuildingUnit]
) -> list[UnitSummary]:
    """Aggregate rooms, walls, openings and fixtures per unit.

    The returned list has one entry per unit in ``units`` order, followed by a
    shared/common entry (``unit_id == ""``) when any untagged object exists.
    Objects tagged with an unknown unit id are counted as shared.
    """
    known = {u.id for u in units}
    totals: dict[str, _Totals] = {u.id: _Totals() for u in units}
    totals[""] = _Totals()

    def _bucket(obj: object) -> _Totals:
        uid = unit_id_of(obj)
        return totals[uid if uid in known else ""]

    for room in getattr(canvas, "rooms", []) or []:
        t = _bucket(room)
        t.rooms += 1
        t.area += room_floor_area_sqft(room)
    for wall_set in getattr(canvas, "wall_sets", []) or []:
        for wall in wall_set:
            _bucket(wall).wall_lf += _wall_length_ft(wall)
    for door in getattr(canvas, "doors", []) or []:
        _bucket(door).doors += 1
    for window in getattr(canvas, "windows", []) or []:
        _bucket(window).windows += 1
    for fixture in getattr(canvas, "fixtures", []) or []:
        _bucket(fixture).fixtures += 1

    def _make(uid: str, name: str) -> UnitSummary:
        t = totals[uid]
        return UnitSummary(uid, name, t.rooms, t.area, t.wall_lf, t.doors, t.windows, t.fixtures)

    result = [_make(u.id, u.name) for u in units]
    shared = totals[""]
    if shared.rooms or shared.wall_lf or shared.doors or shared.windows or shared.fixtures:
        result.append(_make("", "Shared / Common"))
    return result
