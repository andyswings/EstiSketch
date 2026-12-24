import dataclasses
import inspect
from pathlib import Path
from types import SimpleNamespace

import gi

gi.require_version("Gtk", "4.0")
import pytest  # noqa: E402

from EstiSketch import components, config  # noqa: E402
from EstiSketch.Canvas.canvas_area import CanvasArea  # noqa: E402
from EstiSketch.components import Door, Polyline, Room, Wall, Window  # noqa: E402
from EstiSketch.project_io import open_project  # noqa: E402


@pytest.fixture
def canvas():
    cfg = SimpleNamespace(**config.load_config())
    return CanvasArea(cfg)


def test_room_deletion(canvas):
    room = Room([(0, 0), (100, 0), (100, 100), (0, 100)])
    room.name = "Test Room"
    canvas.rooms.append(room)
    assert len(canvas.rooms) == 1

    # Select whole room
    canvas.selected_items = [{"type": "room", "object": room}]

    # Delete selected
    canvas.delete_selected()

    # Room should be removed from canvas.rooms
    assert len(canvas.rooms) == 0
    assert len(canvas.selected_items) == 0


def test_room_vertex_deletion(canvas):
    room = Room([(0, 0), (100, 0), (100, 100), (0, 100)])
    room.name = "Test Room"
    canvas.rooms.append(room)
    assert len(canvas.rooms) == 1

    # Select single vertex (index 2)
    canvas.selected_items = [{"type": "vertex", "object": (room, 2)}]

    # Delete selected vertex
    canvas.delete_selected()

    # Room should remain with 3 points
    assert len(canvas.rooms) == 1
    assert len(room.points) == 3

    # Select another vertex, reducing points to 2 (<3)
    canvas.selected_items = [{"type": "vertex", "object": (room, 0)}]
    canvas.delete_selected()

    # Room with < 3 points should be removed automatically
    assert len(canvas.rooms) == 0


def test_handle_polyline_click_hints(canvas):
    # Verify _handle_polyline_click does not raise UnboundLocalError for TOOL_HINTS
    canvas.tool_mode = "add_polyline"
    canvas._handle_polyline_click(1, 10.0, 10.0)
    assert canvas.drawing_polyline is True
    canvas._handle_polyline_click(1, 50.0, 50.0)
    assert len(canvas.polylines) == 1
    canvas._handle_polyline_click(2, 50.0, 50.0)
    assert canvas.drawing_polyline is False


def test_entity_dataclasses_use_identity_equality() -> None:
    r1 = Room([(0.0, 0.0), (100.0, 0.0), (100.0, 100.0), (0.0, 100.0)])
    r2 = Room([(200.0, 0.0), (300.0, 0.0), (300.0, 100.0), (200.0, 100.0)])
    assert r1 == r1
    assert r1 != r2

    d1 = Door("single", 36.0, 80.0, "left", "inswing")
    d2 = Door("single", 36.0, 80.0, "left", "inswing")
    assert d1 == d1
    assert d1 != d2

    w1 = Window(36.0, 48.0, "double_hung")
    w2 = Window(36.0, 48.0, "double_hung")
    assert w1 == w1
    assert w1 != w2

    p1 = Polyline((0.0, 0.0), (10.0, 0.0))
    p2 = Polyline((0.0, 0.0), (10.0, 0.0))
    assert p1 == p1
    assert p1 != p2

    for _name, cls in inspect.getmembers(components, inspect.isclass):
        is_zero_field = (
            dataclasses.is_dataclass(cls)
            and cls.__module__ == components.__name__  # noqa: W503
            and not dataclasses.fields(cls)  # noqa: W503
        )
        if is_zero_field:
            assert cls.__dataclass_params__.eq is False


def test_delete_upstairs_room_in_house2_deletes_only_selected_room(canvas) -> None:
    fixtures_dir = Path(__file__).resolve().parent / "fixtures"
    fixture = fixtures_dir / "house2_two_story_3bed_2bath_garage_1800sqft.xml"
    open_project(canvas, str(fixture))
    orig_count = len(canvas.rooms)
    first_id = canvas.rooms[0].identifier
    bedroom2 = next(r for r in canvas.rooms if r.name == "Bedroom 2")

    canvas.selected_items = [{"type": "room", "object": bedroom2}]
    canvas.delete_selected()

    remaining_ids = [r.identifier for r in canvas.rooms]
    remaining_names = [r.name for r in canvas.rooms]
    assert len(canvas.rooms) == orig_count - 1
    assert bedroom2.identifier not in remaining_ids
    assert first_id in remaining_ids
    for expected_name in ("Dining Room", "Kitchen", "Living Room"):
        assert expected_name in remaining_names


def test_delete_non_first_door_window_and_polyline_removes_exact_target(canvas) -> None:
    w = Wall((0.0, 0.0), (200.0, 0.0), 6.0, 96.0)
    canvas.wall_sets.append([w])

    d1 = Door("single", 36.0, 80.0, "left", "inswing")
    d2 = Door("single", 36.0, 80.0, "left", "inswing")
    canvas.doors = [(w, d1, 0.5), (w, d2, 0.5)]

    win1 = Window(36.0, 48.0, "double_hung")
    win2 = Window(36.0, 48.0, "double_hung")
    canvas.windows = [(w, win1, 0.5), (w, win2, 0.5)]

    p1 = Polyline((0.0, 0.0), (50.0, 0.0))
    p2 = Polyline((0.0, 10.0), (50.0, 10.0))
    canvas.polyline_sets = [[p1], [p2]]

    canvas.selected_items = [
        {"type": "door", "object": canvas.doors[1]},
        {"type": "window", "object": canvas.windows[1]},
        {"type": "polyline", "object": p2},
    ]
    canvas.delete_selected()

    assert [d.identifier for _, d, _ in canvas.doors] == [d1.identifier]
    assert [win.identifier for _, win, _ in canvas.windows] == [win1.identifier]
    assert [seg.identifier for pl in canvas.polyline_sets for seg in pl] == [p1.identifier]
