"""Headless tests for light multi-family unit tagging, persistence and summaries."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from EstiSketch import config
from EstiSketch.Canvas.canvas_area import CanvasArea
from EstiSketch.components import Room, Wall
from EstiSketch.models.building_units import (
    MAX_BUILDING_UNITS,
    add_building_unit,
    assign_unit,
    compute_unit_summaries,
    remove_building_unit,
    unit_id_of,
)
from EstiSketch.project_io import open_project, save_project


def _canvas() -> CanvasArea:
    return CanvasArea(SimpleNamespace(**config.DEFAULT_SETTINGS))


def _room(x0: float) -> Room:
    return Room([(x0, 0.0), (x0 + 120.0, 0.0), (x0 + 120.0, 120.0), (x0, 120.0)])


def test_add_assign_remove_and_limit() -> None:
    units: list = []
    a = add_building_unit(units)
    b = add_building_unit(units, "Upstairs")
    assert (a.name, b.name) == ("Unit A", "Upstairs")
    assert a.id != b.id
    room = _room(0)
    assert unit_id_of(room) == ""
    assert assign_unit([room], a.id, units) == 1
    assert unit_id_of(room) == a.id
    with pytest.raises(ValueError):
        assign_unit([room], "nope", units)
    remove_building_unit(units, a.id, [room])
    assert unit_id_of(room) == ""
    assert [u.id for u in units] == [b.id]
    for _ in range(MAX_BUILDING_UNITS - 1):
        add_building_unit(units)
    with pytest.raises(ValueError):
        add_building_unit(units)


def test_unit_summaries_split_by_tag() -> None:
    canvas = _canvas()
    units = canvas.building_units
    a, b = add_building_unit(units), add_building_unit(units)
    r1, r2, r3 = _room(0), _room(200), _room(400)
    canvas.rooms.extend([r1, r2, r3])
    w1 = Wall((0, 0), (120, 0), 4.5, 96)
    w2 = Wall((200, 0), (440, 0), 4.5, 96)
    canvas.wall_sets = [[w1], [w2]]
    assign_unit([r1, w1], a.id, units)
    assign_unit([r2, w2], b.id, units)
    summaries = {s.unit_id: s for s in compute_unit_summaries(canvas, units)}
    assert summaries[a.id].room_count == 1
    assert summaries[a.id].floor_area_sqft == pytest.approx(100.0)
    assert summaries[a.id].wall_length_ft == pytest.approx(10.0)
    assert summaries[b.id].wall_length_ft == pytest.approx(20.0)
    assert summaries[""].room_count == 1


def test_unit_tags_round_trip_and_legacy_default(tmp_path: Path) -> None:
    canvas = _canvas()
    a = add_building_unit(canvas.building_units, "Left Half")
    room = _room(0)
    wall = Wall((0, 0), (120, 0), 4.5, 96)
    canvas.rooms.append(room)
    canvas.wall_sets = [[wall]]
    assign_unit([room, wall], a.id, canvas.building_units)
    path = tmp_path / "duplex.xml"
    save_project(canvas, 800, 600, str(path))

    loaded = _canvas()
    open_project(loaded, str(path))
    assert [(u.id, u.name) for u in loaded.building_units] == [(a.id, "Left Half")]
    assert loaded.building_units[0].color == pytest.approx(a.color, abs=1 / 255)
    assert unit_id_of(loaded.rooms[0]) == a.id
    assert unit_id_of(loaded.wall_sets[0][0]) == a.id

    plain = _canvas()
    plain.rooms.append(_room(0))
    legacy = tmp_path / "single.xml"
    save_project(plain, 800, 600, str(legacy))
    assert "BuildingUnits" not in legacy.read_text(encoding="utf-8")
    reloaded = _canvas()
    reloaded.building_units.append(a)
    open_project(reloaded, str(legacy))
    assert reloaded.building_units == []
    assert unit_id_of(reloaded.rooms[0]) == ""
