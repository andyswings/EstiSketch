"""Light multi-family (1-4 unit) tagging, mirroring, and takeoff model.

A ``BuildingUnit`` is a dwelling unit (duplex/triplex/quadplex) that canvas objects can be
tagged with through a string ``unit_id`` attribute. An empty ``unit_id`` means the object is
shared/common (e.g. party walls, corridors, roofs). Areas are in square feet and lengths in
feet; geometry input is in model inches. This module has no GTK/Cairo dependencies.
"""

from __future__ import annotations

import copy
from dataclasses import dataclass
import math
from typing import Iterable, Iterator, Sequence

from ..Canvas.utils import generate_identifier
from ..geometry.arc_wall import arc_wall_length, is_curved_wall
from ..geometry.room_holes import (
    room_floor_area_sqft,
    room_gross_area_sqft,
    sync_stair_holes,
)
from ..geometry.room_summary import room_perimeter_feet
from ..measurement_utils import (
    format_area_sqft,
    format_linear_ft,
    ft_to_display_linear,
    is_metric,
)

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
    linked_source_id: str = ""
    mirror_axis: str = ""
    mirror_coord: float = 0.0
    linked: bool = False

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


@dataclass(frozen=True)
class UnitTakeoffItem:
    """Detailed framing, drywall, and fixture takeoff quantities for one unit."""

    unit_id: str
    name: str
    room_count: int = 0
    net_floor_area_sqft: float = 0.0
    gross_floor_area_sqft: float = 0.0
    room_perimeter_ft: float = 0.0
    wall_count: int = 0
    exterior_wall_lf: float = 0.0
    interior_wall_lf: float = 0.0
    total_wall_lf: float = 0.0
    estimated_studs: int = 0
    plate_lf: float = 0.0
    drywall_sqft: float = 0.0
    door_count: int = 0
    window_count: int = 0
    fixture_count: int = 0
    stair_count: int = 0
    column_count: int = 0
    beam_lf: float = 0.0


@dataclass(frozen=True)
class MultiUnitTakeoffSummary:
    """Per-unit and combined building takeoff report."""

    units: tuple[UnitTakeoffItem, ...]
    total_room_count: int = 0
    total_net_floor_area_sqft: float = 0.0
    total_gross_floor_area_sqft: float = 0.0
    total_room_perimeter_ft: float = 0.0
    total_wall_count: int = 0
    total_exterior_wall_lf: float = 0.0
    total_interior_wall_lf: float = 0.0
    total_wall_lf: float = 0.0
    total_estimated_studs: int = 0
    total_plate_lf: float = 0.0
    total_drywall_sqft: float = 0.0
    total_door_count: int = 0
    total_window_count: int = 0
    total_fixture_count: int = 0
    total_stair_count: int = 0
    total_column_count: int = 0
    total_beam_lf: float = 0.0

    def format_text_report(self) -> str:
        """Render a human-readable plain-text multi-unit takeoff breakdown."""
        metric = is_metric()
        lin_dec = 2 if metric else 1
        drywall_dec = 1 if metric else 0
        lines: list[str] = ["Multi-Unit Takeoff Summary", "=" * 26]
        for item in self.units:
            ext_disp = ft_to_display_linear(item.exterior_wall_lf)
            int_disp = ft_to_display_linear(item.interior_wall_lf)
            lines.append(
                f"{item.name}: "
                f"{format_area_sqft(item.net_floor_area_sqft)} ({item.room_count} rooms) | "
                f"Walls {format_linear_ft(item.total_wall_lf, imperial_suffix='LF')} "
                f"(Ext {ext_disp:,.{lin_dec}f} / Int {int_disp:,.{lin_dec}f}) | "
                f"Studs ~{item.estimated_studs} | "
                f"Plates {format_linear_ft(item.plate_lf, imperial_suffix='LF')} | "
                f"Drywall {format_area_sqft(item.drywall_sqft, decimals=drywall_dec)} | "
                f"{item.door_count}D / {item.window_count}W / {item.fixture_count} fix"
            )
        lines.append("-" * 26)
        lines.append(
            f"Combined Total: "
            f"{format_area_sqft(self.total_net_floor_area_sqft)} "
            f"({self.total_room_count} rooms) | "
            f"Walls {format_linear_ft(self.total_wall_lf, imperial_suffix='LF')} | "
            f"Studs ~{self.total_estimated_studs} | "
            f"Plates {format_linear_ft(self.total_plate_lf, imperial_suffix='LF')} | "
            f"Drywall {format_area_sqft(self.total_drywall_sqft, decimals=drywall_dec)} | "
            f"{self.total_door_count}D / {self.total_window_count}W / "
            f"{self.total_fixture_count} fix"
        )
        return "\n".join(lines)


@dataclass
class _Totals:
    rooms: int = 0
    area: float = 0.0
    wall_lf: float = 0.0
    doors: int = 0
    windows: int = 0
    fixtures: int = 0


@dataclass
class _TakeoffAccumulator:
    room_count: int = 0
    net_area_sqft: float = 0.0
    gross_area_sqft: float = 0.0
    room_perimeter_ft: float = 0.0
    wall_count: int = 0
    ext_wall_lf: float = 0.0
    int_wall_lf: float = 0.0
    total_wall_lf: float = 0.0
    estimated_studs: int = 0
    plate_lf: float = 0.0
    drywall_sqft: float = 0.0
    door_count: int = 0
    window_count: int = 0
    fixture_count: int = 0
    stair_count: int = 0
    column_count: int = 0
    beam_lf: float = 0.0

    def has_any(self) -> bool:
        """Return True when any architectural element was accumulated."""
        return any((
            self.room_count,
            self.wall_count,
            self.door_count,
            self.window_count,
            self.fixture_count,
            self.stair_count,
            self.column_count,
            self.beam_lf > 0.0,
        ))


def unit_id_of(obj: object) -> str:
    """Return the unit tag of ``obj`` (empty string when untagged/shared)."""
    return str(getattr(obj, "unit_id", "") or "")


def _unpack_opening(entry: object) -> tuple[object | None, object]:
    """Unpack a ``(host_wall, opening_obj, ratio)`` tuple or plain opening object."""
    if isinstance(entry, tuple) and len(entry) >= 2:
        return entry[0], entry[1]
    return None, entry


def _resolve_opening_unit_id(entry: object) -> str:
    """Return the opening's explicit ``unit_id``, falling back to its host wall."""
    host_wall, opening_obj = _unpack_opening(entry)
    uid = unit_id_of(opening_obj)
    if uid:
        return uid
    if host_wall is not None:
        return unit_id_of(host_wall)
    return ""


def iter_unit_taggable_objects(canvas: object) -> Iterator[object]:
    """Yield every canvas object that supports ``unit_id`` tagging."""
    for wall_set in getattr(canvas, "wall_sets", []) or []:
        for wall in wall_set:
            yield wall
    for room in getattr(canvas, "rooms", []) or []:
        yield room
    for door_entry in getattr(canvas, "doors", []) or []:
        _host, door_obj = _unpack_opening(door_entry)
        yield door_obj
    for win_entry in getattr(canvas, "windows", []) or []:
        _host, win_obj = _unpack_opening(win_entry)
        yield win_obj
    for attr in ("fixtures", "stairs", "columns", "beams", "railings", "floor_openings", "roofs"):
        for obj in getattr(canvas, attr, []) or []:
            yield obj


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
    """Remove a unit, clear its tags on ``objects``, and unlink dependent units."""
    units[:] = [u for u in units if u.id != unit_id]
    for unit in units:
        if unit.linked_source_id == unit_id:
            unit.linked_source_id = ""
            unit.linked = False
    for obj in objects:
        if unit_id_of(obj) == unit_id:
            obj.unit_id = ""  # type: ignore[attr-defined]


def _wall_length_inches(wall: object) -> float:
    if is_curved_wall(wall):
        return float(arc_wall_length(wall))
    sx, sy = getattr(wall, "start")
    ex, ey = getattr(wall, "end")
    return math.hypot(float(ex) - float(sx), float(ey) - float(sy))


def _wall_length_ft(wall: object) -> float:
    return _wall_length_inches(wall) / 12.0


def mirror_point(
    pt: tuple[float, float], axis: str, coord: float
) -> tuple[float, float]:
    """Reflect a 2D point (inches) across ``x = coord`` (``axis='x'``) or ``y = coord``.

    Raises:
        ValueError: If ``axis`` is not ``"x"`` or ``"y"``.
    """
    x, y = float(pt[0]), float(pt[1])
    c = float(coord)
    if axis == "x":
        return (2.0 * c - x, y)
    if axis == "y":
        return (x, 2.0 * c - y)
    raise ValueError(f"Mirror axis must be 'x' or 'y', got {axis!r}")


def mirror_angle_deg(angle_deg: float, axis: str) -> float:
    """Reflect an orientation angle (degrees) across ``axis`` (``'x'`` or ``'y'``)."""
    ang = float(angle_deg)
    if axis == "x":
        return (180.0 - ang) % 360.0
    if axis == "y":
        return (-ang) % 360.0
    raise ValueError(f"Mirror axis must be 'x' or 'y', got {axis!r}")


def mirror_angle_rad(angle_rad: float, axis: str) -> float:
    """Reflect an orientation angle (radians) across ``axis`` (``'x'`` or ``'y'``)."""
    ang = float(angle_rad)
    if axis == "x":
        return (math.pi - ang) % (2.0 * math.pi)
    if axis == "y":
        return (-ang) % (2.0 * math.pi)
    raise ValueError(f"Mirror axis must be 'x' or 'y', got {axis!r}")


def _flip_side(side: str) -> str:
    norm = str(side or "").strip().lower()
    if norm == "left":
        return "right"
    if norm == "right":
        return "left"
    return str(side or "")


def suggest_mirror_coord(canvas: object, source_unit_id: str, axis: str = "x") -> float:
    """Suggest a reflection coordinate (inches) along the outer edge of ``source_unit_id``.

    Returns the maximum X (when ``axis == 'x'``) or maximum Y (when ``axis == 'y'``) across
    all walls, rooms, fixtures, columns, beams, and stairs tagged with ``source_unit_id``,
    or ``0.0`` when no tagged geometry exists.
    """
    if axis not in ("x", "y"):
        raise ValueError(f"Mirror axis must be 'x' or 'y', got {axis!r}")
    idx = 0 if axis == "x" else 1
    coords: list[float] = []

    for wall_set in getattr(canvas, "wall_sets", []) or []:
        for wall in wall_set:
            if unit_id_of(wall) == source_unit_id:
                coords.append(float(wall.start[idx]))
                coords.append(float(wall.end[idx]))

    for room in getattr(canvas, "rooms", []) or []:
        if unit_id_of(room) == source_unit_id:
            for pt in getattr(room, "points", []) or []:
                coords.append(float(pt[idx]))

    for fx in getattr(canvas, "fixtures", []) or []:
        if unit_id_of(fx) == source_unit_id:
            coords.append(float(getattr(fx, "x", 0.0)))

    for col in getattr(canvas, "columns", []) or []:
        if unit_id_of(col) == source_unit_id:
            coords.append(float(getattr(col, "x", 0.0)))

    for beam in getattr(canvas, "beams", []) or []:
        if unit_id_of(beam) == source_unit_id:
            coords.append(float(beam.start[idx]))
            coords.append(float(beam.end[idx]))

    for rail in getattr(canvas, "railings", []) or []:
        if unit_id_of(rail) == source_unit_id:
            coords.append(float(rail.start[idx]))
            coords.append(float(rail.end[idx]))

    for stair in getattr(canvas, "stairs", []) or []:
        if unit_id_of(stair) == source_unit_id:
            sp = getattr(stair, "start_point", (0.0, 0.0))
            coords.append(float(sp[idx]))

    return max(coords) if coords else 0.0


def _alloc_id(canvas: object, kind: str) -> str:
    existing = getattr(canvas, "existing_ids", None)
    new_id = generate_identifier(kind, existing if isinstance(existing, list) else None)
    if isinstance(existing, list):
        existing.append(new_id)
    return new_id


def _clone_mirrored_unit_objects(
    canvas: object,
    source_unit_id: str,
    target_unit_id: str,
    axis: str,
    coord: float,
) -> int:
    """Deep-clone and reflect all objects tagged ``source_unit_id`` into ``target_unit_id``."""
    cloned_count = 0
    wall_map_by_ident: dict[str, object] = {}
    wall_map_by_id: dict[int, object] = {}

    wall_sets = getattr(canvas, "wall_sets", None)
    if isinstance(wall_sets, list):
        new_wall_sets: list[list[object]] = []
        for wall_set in list(wall_sets):
            mirrored_set: list[object] = []
            for wall in wall_set:
                if unit_id_of(wall) != source_unit_id:
                    continue
                new_wall = copy.deepcopy(wall)
                new_wall.identifier = _alloc_id(canvas, "wall")
                new_wall.start = mirror_point(wall.start, axis, coord)
                new_wall.end = mirror_point(wall.end, axis, coord)
                if getattr(wall, "is_curved", False) and getattr(wall, "arc_center", None):
                    new_wall.arc_center = mirror_point(wall.arc_center, axis, coord)
                new_wall.left_finish, new_wall.right_finish = (
                    getattr(wall, "right_finish", "Drywall"),
                    getattr(wall, "left_finish", "Drywall"),
                )
                new_wall.left_color, new_wall.right_color = (
                    getattr(wall, "right_color", None),
                    getattr(wall, "left_color", None),
                )
                new_wall.left_baseboard, new_wall.right_baseboard = (
                    bool(getattr(wall, "right_baseboard", False)),
                    bool(getattr(wall, "left_baseboard", False)),
                )
                new_wall.footer_left_offset, new_wall.footer_right_offset = (
                    float(getattr(wall, "footer_right_offset", 6.0)),
                    float(getattr(wall, "footer_left_offset", 6.0)),
                )
                new_wall.unit_id = target_unit_id
                old_ident = str(getattr(wall, "identifier", "") or "")
                if old_ident:
                    wall_map_by_ident[old_ident] = new_wall
                wall_map_by_id[id(wall)] = new_wall
                mirrored_set.append(new_wall)
                cloned_count += 1
            if mirrored_set:
                new_wall_sets.append(mirrored_set)
        wall_sets.extend(new_wall_sets)

    def _resolve_mirrored_wall(host_wall: object | None) -> object | None:
        if host_wall is None:
            return None
        wid = str(getattr(host_wall, "identifier", "") or "")
        if wid and wid in wall_map_by_ident:
            return wall_map_by_ident[wid]
        return wall_map_by_id.get(id(host_wall))

    doors = getattr(canvas, "doors", None)
    if isinstance(doors, list):
        new_doors: list[object] = []
        for entry in list(doors):
            host_wall, door_obj = _unpack_opening(entry)
            door_uid = unit_id_of(door_obj)
            host_uid = unit_id_of(host_wall) if host_wall is not None else ""
            if not (door_uid == source_unit_id or (not door_uid and host_uid == source_unit_id)):
                continue
            new_door = copy.deepcopy(door_obj)
            new_door.identifier = _alloc_id(canvas, "door")
            if hasattr(new_door, "swing"):
                new_door.swing = _flip_side(getattr(new_door, "swing", "left"))
            if getattr(new_door, "floating_pos", None) is not None:
                new_door.floating_pos = mirror_point(new_door.floating_pos, axis, coord)
            new_door.unit_id = target_unit_id
            if isinstance(entry, tuple) and len(entry) >= 3:
                target_wall = _resolve_mirrored_wall(host_wall) or host_wall
                new_doors.append((target_wall, new_door, entry[2]))
            else:
                new_doors.append(new_door)
            cloned_count += 1
        doors.extend(new_doors)

    windows = getattr(canvas, "windows", None)
    if isinstance(windows, list):
        new_windows: list[object] = []
        for entry in list(windows):
            host_wall, win_obj = _unpack_opening(entry)
            win_uid = unit_id_of(win_obj)
            host_uid = unit_id_of(host_wall) if host_wall is not None else ""
            if not (win_uid == source_unit_id or (not win_uid and host_uid == source_unit_id)):
                continue
            new_win = copy.deepcopy(win_obj)
            new_win.identifier = _alloc_id(canvas, "window")
            if getattr(new_win, "floating_pos", None) is not None:
                new_win.floating_pos = mirror_point(new_win.floating_pos, axis, coord)
            new_win.unit_id = target_unit_id
            if isinstance(entry, tuple) and len(entry) >= 3:
                target_wall = _resolve_mirrored_wall(host_wall) or host_wall
                new_windows.append((target_wall, new_win, entry[2]))
            else:
                new_windows.append(new_win)
            cloned_count += 1
        windows.extend(new_windows)

    rooms = getattr(canvas, "rooms", None)
    if isinstance(rooms, list):
        new_rooms: list[object] = []
        for room in list(rooms):
            if unit_id_of(room) != source_unit_id:
                continue
            new_room = copy.deepcopy(room)
            new_room.identifier = _alloc_id(canvas, "room")
            new_room.points = list(
                reversed([mirror_point(pt, axis, coord) for pt in getattr(room, "points", [])])
            )
            new_room.holes = []
            new_room.unit_id = target_unit_id
            new_rooms.append(new_room)
            cloned_count += 1
        rooms.extend(new_rooms)

    floor_openings = getattr(canvas, "floor_openings", None)
    if isinstance(floor_openings, list):
        new_openings: list[object] = []
        for fo in list(floor_openings):
            if unit_id_of(fo) != source_unit_id:
                continue
            new_fo = copy.deepcopy(fo)
            new_fo.identifier = _alloc_id(canvas, "opening")
            new_fo.points = list(
                reversed([mirror_point(pt, axis, coord) for pt in getattr(fo, "points", [])])
            )
            new_fo.unit_id = target_unit_id
            new_openings.append(new_fo)
            cloned_count += 1
        floor_openings.extend(new_openings)

    fixtures = getattr(canvas, "fixtures", None)
    if isinstance(fixtures, list):
        new_fixtures: list[object] = []
        for fx in list(fixtures):
            if unit_id_of(fx) != source_unit_id:
                continue
            new_fx = copy.deepcopy(fx)
            new_fx.identifier = _alloc_id(canvas, "fixture")
            mx, my = mirror_point((fx.x, fx.y), axis, coord)
            new_fx.x = mx
            new_fx.y = my
            new_fx.rotation = mirror_angle_deg(getattr(fx, "rotation", 0.0), axis)
            if hasattr(new_fx, "door_swing"):
                new_fx.door_swing = _flip_side(getattr(new_fx, "door_swing", "left"))
            new_fx.unit_id = target_unit_id
            new_fixtures.append(new_fx)
            cloned_count += 1
        fixtures.extend(new_fixtures)

    columns = getattr(canvas, "columns", None)
    if isinstance(columns, list):
        new_columns: list[object] = []
        for col in list(columns):
            if unit_id_of(col) != source_unit_id:
                continue
            new_col = copy.deepcopy(col)
            new_col.identifier = _alloc_id(canvas, "column")
            mx, my = mirror_point((col.x, col.y), axis, coord)
            new_col.x = mx
            new_col.y = my
            new_col.rotation = mirror_angle_deg(getattr(col, "rotation", 0.0), axis)
            new_col.unit_id = target_unit_id
            new_columns.append(new_col)
            cloned_count += 1
        columns.extend(new_columns)

    beams = getattr(canvas, "beams", None)
    if isinstance(beams, list):
        new_beams: list[object] = []
        for beam in list(beams):
            if unit_id_of(beam) != source_unit_id:
                continue
            new_beam = copy.deepcopy(beam)
            new_beam.identifier = _alloc_id(canvas, "beam")
            new_beam.start = mirror_point(beam.start, axis, coord)
            new_beam.end = mirror_point(beam.end, axis, coord)
            new_beam.unit_id = target_unit_id
            new_beams.append(new_beam)
            cloned_count += 1
        beams.extend(new_beams)

    railings = getattr(canvas, "railings", None)
    if isinstance(railings, list):
        new_railings: list[object] = []
        for rail in list(railings):
            if unit_id_of(rail) != source_unit_id:
                continue
            new_rail = copy.deepcopy(rail)
            new_rail.identifier = _alloc_id(canvas, "railing")
            new_rail.start = mirror_point(rail.start, axis, coord)
            new_rail.end = mirror_point(rail.end, axis, coord)
            new_rail.unit_id = target_unit_id
            new_railings.append(new_rail)
            cloned_count += 1
        railings.extend(new_railings)

    stairs = getattr(canvas, "stairs", None)
    if isinstance(stairs, list):
        new_stairs: list[object] = []
        for stair in list(stairs):
            if unit_id_of(stair) != source_unit_id:
                continue
            new_stair = copy.deepcopy(stair)
            new_stair.identifier = _alloc_id(canvas, "stair")
            new_stair.start_point = mirror_point(stair.start_point, axis, coord)
            new_stair.direction_angle = mirror_angle_rad(
                getattr(stair, "direction_angle", 0.0), axis
            )
            new_stair.has_left_rail, new_stair.has_right_rail = (
                bool(getattr(stair, "has_right_rail", True)),
                bool(getattr(stair, "has_left_rail", True)),
            )
            new_stair.turn_direction = _flip_side(getattr(stair, "turn_direction", "left"))
            new_stair.unit_id = target_unit_id
            new_stairs.append(new_stair)
            cloned_count += 1
        stairs.extend(new_stairs)

    sync_stair_holes(canvas)
    return cloned_count


def duplicate_unit_mirrored(
    canvas: object,
    source_unit_id: str,
    *,
    axis: str = "x",
    coord: float | None = None,
    name: str | None = None,
    linked: bool = True,
) -> tuple[BuildingUnit, int]:
    """Create a new mirrored (and optionally linked) unit from ``source_unit_id``.

    Args:
        canvas: Target ``CanvasArea`` (or compatible object).
        source_unit_id: Existing unit ID whose tagged objects are mirrored.
        axis: Reflection axis (``"x"`` mirrors horizontally across ``x = coord``;
            ``"y"`` mirrors vertically across ``y = coord``).
        coord: Reflection coordinate in inches; defaults to ``suggest_mirror_coord``.
        name: Optional display name for the created unit.
        linked: Whether the created unit stays linked for future ``sync_linked_unit`` calls.

    Returns:
        Tuple of ``(created_unit, cloned_object_count)``.
    """
    if axis not in ("x", "y"):
        raise ValueError(f"Mirror axis must be 'x' or 'y', got {axis!r}")
    units: list[BuildingUnit] = getattr(canvas, "building_units", [])
    if not any(u.id == source_unit_id for u in units):
        raise ValueError(f"Unknown source unit id: {source_unit_id!r}")
    if len(units) >= MAX_BUILDING_UNITS:
        raise ValueError(f"EstiSketch supports at most {MAX_BUILDING_UNITS} units per building.")

    resolved_coord = (
        float(coord)
        if coord is not None
        else suggest_mirror_coord(canvas, source_unit_id, axis=axis)
    )
    target_unit = add_building_unit(units, name=name)
    target_unit.linked_source_id = source_unit_id
    target_unit.mirror_axis = axis
    target_unit.mirror_coord = resolved_coord
    target_unit.linked = bool(linked)

    count = _clone_mirrored_unit_objects(
        canvas, source_unit_id, target_unit.id, axis, resolved_coord
    )
    return target_unit, count


def sync_linked_unit(canvas: object, target_unit_id: str) -> int:
    """Re-mirror unlocked objects from ``linked_source_id`` into ``target_unit_id``.

    Returns:
        Number of newly mirrored objects, or ``0`` if the unit is not linked or invalid.
    """
    units: list[BuildingUnit] = getattr(canvas, "building_units", []) or []
    target = next((u for u in units if u.id == target_unit_id), None)
    if target is None or not target.linked:
        return 0
    src_id = target.linked_source_id
    if not src_id or src_id == target_unit_id:
        return 0
    if not any(u.id == src_id for u in units):
        return 0
    if target.mirror_axis not in ("x", "y"):
        return 0

    removed_wall_ids: set[int] = set()
    removed_wall_idents: set[str] = set()
    wall_sets = getattr(canvas, "wall_sets", None)
    if isinstance(wall_sets, list):
        kept_sets: list[list[object]] = []
        for ws in wall_sets:
            kept_ws: list[object] = []
            for wall in ws:
                if unit_id_of(wall) == target_unit_id and not getattr(wall, "locked", False):
                    removed_wall_ids.add(id(wall))
                    wid = str(getattr(wall, "identifier", "") or "")
                    if wid:
                        removed_wall_idents.add(wid)
                else:
                    kept_ws.append(wall)
            if kept_ws:
                kept_sets.append(kept_ws)
        wall_sets[:] = kept_sets

    def _is_removed_wall(host_wall: object | None) -> bool:
        if host_wall is None:
            return False
        if id(host_wall) in removed_wall_ids:
            return True
        wid = str(getattr(host_wall, "identifier", "") or "")
        return bool(wid and wid in removed_wall_idents)

    for opening_attr in ("doors", "windows"):
        entries = getattr(canvas, opening_attr, None)
        if isinstance(entries, list):
            kept_entries: list[object] = []
            for entry in entries:
                host_wall, opening_obj = _unpack_opening(entry)
                if getattr(opening_obj, "locked", False):
                    kept_entries.append(entry)
                    continue
                if unit_id_of(opening_obj) == target_unit_id or (
                    not unit_id_of(opening_obj) and _is_removed_wall(host_wall)
                ):
                    continue
                kept_entries.append(entry)
            entries[:] = kept_entries

    for attr in ("rooms", "floor_openings", "fixtures", "columns", "beams", "railings", "stairs"):
        items = getattr(canvas, attr, None)
        if isinstance(items, list):
            items[:] = [
                obj
                for obj in items
                if not (
                    unit_id_of(obj) == target_unit_id and not getattr(obj, "locked", False)
                )
            ]

    return _clone_mirrored_unit_objects(
        canvas, src_id, target.id, target.mirror_axis, float(target.mirror_coord)
    )


def sync_linked_units(canvas: object, source_unit_id: str | None = None) -> int:
    """Refresh all linked units (or those mirroring ``source_unit_id``).

    Returns:
        Total number of cloned objects written across refreshed units.
    """
    units: list[BuildingUnit] = getattr(canvas, "building_units", []) or []
    total = 0
    for unit in list(units):
        if not unit.linked:
            continue
        if source_unit_id is not None and unit.linked_source_id != source_unit_id:
            continue
        total += sync_linked_unit(canvas, unit.id)
    return total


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

    def _bucket_id(uid: str) -> _Totals:
        return totals[uid if uid in known else ""]

    for room in getattr(canvas, "rooms", []) or []:
        t = _bucket_id(unit_id_of(room))
        t.rooms += 1
        t.area += room_floor_area_sqft(room)
    for wall_set in getattr(canvas, "wall_sets", []) or []:
        for wall in wall_set:
            _bucket_id(unit_id_of(wall)).wall_lf += _wall_length_ft(wall)
    for door_entry in getattr(canvas, "doors", []) or []:
        _bucket_id(_resolve_opening_unit_id(door_entry)).doors += 1
    for win_entry in getattr(canvas, "windows", []) or []:
        _bucket_id(_resolve_opening_unit_id(win_entry)).windows += 1
    for fixture in getattr(canvas, "fixtures", []) or []:
        _bucket_id(unit_id_of(fixture)).fixtures += 1

    def _make(uid: str, name: str) -> UnitSummary:
        t = totals[uid]
        return UnitSummary(uid, name, t.rooms, t.area, t.wall_lf, t.doors, t.windows, t.fixtures)

    result = [_make(u.id, u.name) for u in units]
    shared = totals[""]
    if shared.rooms or shared.wall_lf or shared.doors or shared.windows or shared.fixtures:
        result.append(_make("", "Shared / Common"))
    return result


def compute_multi_unit_takeoff(
    canvas: object,
    units: Sequence[BuildingUnit] | None = None,
) -> MultiUnitTakeoffSummary:
    """Compute per-unit and combined framing, drywall, and fixture takeoffs."""
    sync_stair_holes(canvas)

    unit_list = list(units if units is not None else getattr(canvas, "building_units", []) or [])
    known = {u.id for u in unit_list}
    acc: dict[str, _TakeoffAccumulator] = {u.id: _TakeoffAccumulator() for u in unit_list}
    acc[""] = _TakeoffAccumulator()

    def _bucket(uid: str) -> _TakeoffAccumulator:
        return acc[uid if uid in known else ""]

    for room in getattr(canvas, "rooms", []) or []:
        b = _bucket(unit_id_of(room))
        b.room_count += 1
        b.net_area_sqft += room_floor_area_sqft(room)
        b.gross_area_sqft += room_gross_area_sqft(room)
        b.room_perimeter_ft += room_perimeter_feet(room)

    for wall_set in getattr(canvas, "wall_sets", []) or []:
        for wall in wall_set:
            if getattr(wall, "symbolic", False):
                continue
            b = _bucket(unit_id_of(wall))
            length_in = _wall_length_inches(wall)
            length_ft = length_in / 12.0
            h_start = float(getattr(wall, "height", 96.0) or 96.0)
            h_end = float(getattr(wall, "height_at_end", h_start) or h_start)
            avg_height_ft = ((h_start + h_end) * 0.5) / 12.0
            spacing = max(8.0, float(getattr(wall, "stud_spacing", 16) or 16))
            is_ext = bool(getattr(wall, "exterior_wall", False))

            b.wall_count += 1
            b.total_wall_lf += length_ft
            if is_ext:
                b.ext_wall_lf += length_ft
            else:
                b.int_wall_lf += length_ft
            b.estimated_studs += (math.ceil(length_in / spacing) + 3) if length_in > 0 else 0
            b.plate_lf += 3.0 * length_ft
            b.drywall_sqft += (length_ft * avg_height_ft) * (1.0 if is_ext else 2.0)

    for door_entry in getattr(canvas, "doors", []) or []:
        _bucket(_resolve_opening_unit_id(door_entry)).door_count += 1

    for win_entry in getattr(canvas, "windows", []) or []:
        _bucket(_resolve_opening_unit_id(win_entry)).window_count += 1

    for fx in getattr(canvas, "fixtures", []) or []:
        _bucket(unit_id_of(fx)).fixture_count += 1

    for stair in getattr(canvas, "stairs", []) or []:
        _bucket(unit_id_of(stair)).stair_count += 1

    for col in getattr(canvas, "columns", []) or []:
        _bucket(unit_id_of(col)).column_count += 1

    for beam in getattr(canvas, "beams", []) or []:
        sx, sy = getattr(beam, "start", (0.0, 0.0))
        ex, ey = getattr(beam, "end", (0.0, 0.0))
        _bucket(unit_id_of(beam)).beam_lf += (
            math.hypot(float(ex) - float(sx), float(ey) - float(sy)) / 12.0
        )

    def _to_item(uid: str, name: str) -> UnitTakeoffItem:
        a = acc[uid]
        return UnitTakeoffItem(
            unit_id=uid,
            name=name,
            room_count=a.room_count,
            net_floor_area_sqft=a.net_area_sqft,
            gross_floor_area_sqft=a.gross_area_sqft,
            room_perimeter_ft=a.room_perimeter_ft,
            wall_count=a.wall_count,
            exterior_wall_lf=a.ext_wall_lf,
            interior_wall_lf=a.int_wall_lf,
            total_wall_lf=a.total_wall_lf,
            estimated_studs=a.estimated_studs,
            plate_lf=a.plate_lf,
            drywall_sqft=a.drywall_sqft,
            door_count=a.door_count,
            window_count=a.window_count,
            fixture_count=a.fixture_count,
            stair_count=a.stair_count,
            column_count=a.column_count,
            beam_lf=a.beam_lf,
        )

    items = [_to_item(u.id, u.name) for u in unit_list]
    if acc[""].has_any():
        items.append(_to_item("", "Shared / Common"))

    return MultiUnitTakeoffSummary(
        units=tuple(items),
        total_room_count=sum(i.room_count for i in items),
        total_net_floor_area_sqft=sum(i.net_floor_area_sqft for i in items),
        total_gross_floor_area_sqft=sum(i.gross_floor_area_sqft for i in items),
        total_room_perimeter_ft=sum(i.room_perimeter_ft for i in items),
        total_wall_count=sum(i.wall_count for i in items),
        total_exterior_wall_lf=sum(i.exterior_wall_lf for i in items),
        total_interior_wall_lf=sum(i.interior_wall_lf for i in items),
        total_wall_lf=sum(i.total_wall_lf for i in items),
        total_estimated_studs=sum(i.estimated_studs for i in items),
        total_plate_lf=sum(i.plate_lf for i in items),
        total_drywall_sqft=sum(i.drywall_sqft for i in items),
        total_door_count=sum(i.door_count for i in items),
        total_window_count=sum(i.window_count for i in items),
        total_fixture_count=sum(i.fixture_count for i in items),
        total_stair_count=sum(i.stair_count for i in items),
        total_column_count=sum(i.column_count for i in items),
        total_beam_lf=sum(i.beam_lf for i in items),
    )
