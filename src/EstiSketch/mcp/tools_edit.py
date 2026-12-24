"""MCP drafting, framing, layout, roof, cleanup, and building-unit edit tools.

All coordinates and dimensions default to **inches** unless a ``unit`` parameter
or formatted measurement string is provided. No ``gi``, ``Gtk``, ``cairo``, or
``bpy`` imports appear in this module.
"""

from __future__ import annotations

import contextlib
import io
import math

from EstiSketch.components import (
    Beam,
    Column,
    Dimension,
    Door,
    Fixture,
    FloorOpening,
    Railing,
    Room,
    Stair,
    Text,
    Wall,
    Window,
)
from EstiSketch.fixtures_catalog import generate_kitchen_or_vanity_layout, get_fixture_spec
from EstiSketch.geometry.wall_cleanup import (
    WallCleanupOptions,
    analyze_wall_topology,
    cleanup_and_heal_walls,
)
from EstiSketch.models.building_units import (
    add_building_unit,
    assign_unit,
    compute_unit_summaries,
    duplicate_unit_mirrored,
    remove_building_unit,
    sync_linked_units,
)

from .headless_canvas import McpSession
from .protocol import McpError, McpServer, McpToolSpec
from .tools import (
    assert_layer_unlocked,
    assert_object_unlocked,
    find_object_by_id,
    iter_all_walls,
    resolve_layer_id,
    serialize_object,
    to_inches,
    to_point,
)


def _create_wall_object(canvas: object, spec: dict[str, object], default_unit: str | None) -> Wall:
    """Validate parameters and construct a ``Wall`` in inches."""
    unit_raw = spec.get("unit")
    unit = str(unit_raw) if isinstance(unit_raw, str) and unit_raw else default_unit
    start = to_point(spec.get("start"), unit=unit)
    end = to_point(spec.get("end"), unit=unit)
    if math.hypot(end[0] - start[0], end[1] - start[1]) <= 1e-6:
        raise McpError("Wall start and end points must be distinct.")

    layer_id = resolve_layer_id(
        canvas,
        str(spec["layer_id"]) if isinstance(spec.get("layer_id"), str) else None,
    )
    assert_layer_unlocked(canvas, layer_id)

    cfg = getattr(canvas, "config", {}) or {}
    default_height = float(cfg.get("DEFAULT_WALL_HEIGHT", 96.0) or 96.0)
    exterior = bool(spec.get("exterior_wall", False))
    default_width = (
        float(cfg.get("DEFAULT_EXTERIOR_WALL_WIDTH", 6.0) or 6.0)
        if exterior
        else float(cfg.get("DEFAULT_INTERIOR_WALL_WIDTH", 4.5) or 4.5)
    )

    width_in = (
        to_inches(spec["width"], unit=unit) if spec.get("width") is not None else default_width
    )
    height_in = (
        to_inches(spec["height"], unit=unit) if spec.get("height") is not None else default_height
    )
    height_end_in = (
        to_inches(spec["height_at_end"], unit=unit)
        if spec.get("height_at_end") is not None
        else None
    )

    wall = Wall(
        start=start,
        end=end,
        width=width_in,
        height=height_in,
        exterior_wall=exterior,
        layer_id=layer_id,
        height_at_end=height_end_in,
        custom_name=str(spec.get("custom_name", "") or ""),
        comment=str(spec.get("comment", "") or ""),
    )
    if isinstance(spec.get("wall_type"), str) and spec["wall_type"]:
        wall.wall_type = str(spec["wall_type"])
    if spec.get("stud_spacing") is not None:
        wall.stud_spacing = int(round(to_inches(spec["stud_spacing"], unit=unit)))
    if isinstance(spec.get("stud_size"), str) and spec["stud_size"]:
        wall.stud_size = str(spec["stud_size"])
    if isinstance(spec.get("unit_id"), str):
        wall.unit_id = str(spec["unit_id"])
    return wall


def _append_wall_segment(canvas: object, wall: Wall) -> None:
    """Append ``wall`` into the canvas ``wall_sets`` list."""
    wall_sets = getattr(canvas, "wall_sets", None)
    if not isinstance(wall_sets, list):
        wall_sets = []
        canvas.wall_sets = wall_sets  # type: ignore[attr-defined]
    wall_sets.append([wall])


def register_edit_tools(server: McpServer, session: McpSession) -> None:
    """Register drafting, modeling, framing, roof, and cleanup tools on ``server``."""

    def _add_wall(args: dict[str, object]) -> dict[str, object]:
        unit = str(args["unit"]) if isinstance(args.get("unit"), str) else None
        session.begin_mutation()
        wall = _create_wall_object(session.canvas, args, unit)
        _append_wall_segment(session.canvas, wall)
        session.commit_mutation(save_undo=True)
        return serialize_object(session.canvas, "wall", wall)

    server.register_tool(
        McpToolSpec(
            name="add_wall",
            description="Create a straight wall segment between start and end points.",
            input_schema={
                "type": "object",
                "properties": {
                    "start": {"type": ["array", "object"]},
                    "end": {"type": ["array", "object"]},
                    "width": {"type": ["number", "string"]},
                    "height": {"type": ["number", "string"]},
                    "height_at_end": {"type": ["number", "string"]},
                    "exterior_wall": {"type": "boolean", "default": False},
                    "wall_type": {"type": "string"},
                    "stud_spacing": {"type": ["number", "string"]},
                    "stud_size": {"type": "string"},
                    "layer_id": {"type": "string"},
                    "custom_name": {"type": "string"},
                    "comment": {"type": "string"},
                    "unit_id": {"type": "string"},
                    "unit": {"type": "string"},
                },
                "required": ["start", "end"],
            },
            handler=_add_wall,
            mutating=True,
            read_only_hint=False,
        )
    )

    def _add_walls(args: dict[str, object]) -> dict[str, object]:
        raw_walls = args.get("walls")
        if not isinstance(raw_walls, list) or not raw_walls:
            raise McpError("walls must be a non-empty list of wall specifications.")
        default_unit = str(args["unit"]) if isinstance(args.get("unit"), str) else None
        canvas = session.canvas
        created: list[Wall] = []
        session.begin_mutation()
        for entry in raw_walls:
            if not isinstance(entry, dict):
                raise McpError("Each wall entry in walls must be an object.")
            created.append(_create_wall_object(canvas, entry, default_unit))

        wall_sets = getattr(canvas, "wall_sets", None)
        if not isinstance(wall_sets, list):
            wall_sets = []
            canvas.wall_sets = wall_sets  # type: ignore[attr-defined]
        wall_sets.append(created)
        session.commit_mutation(save_undo=True)
        return {
            "count": len(created),
            "walls": [serialize_object(canvas, "wall", w) for w in created],
        }

    server.register_tool(
        McpToolSpec(
            name="add_walls",
            description="Create a batch of connected or framing walls as a single undoable step.",
            input_schema={
                "type": "object",
                "properties": {
                    "walls": {"type": "array", "items": {"type": "object"}},
                    "unit": {"type": "string"},
                },
                "required": ["walls"],
            },
            handler=_add_walls,
            mutating=True,
            read_only_hint=False,
        )
    )

    def _add_room(args: dict[str, object]) -> dict[str, object]:
        raw_points = args.get("points")
        if not isinstance(raw_points, list) or len(raw_points) < 3:
            raise McpError("points must contain at least 3 polygon vertices.")
        unit = str(args["unit"]) if isinstance(args.get("unit"), str) else None
        canvas = session.canvas
        layer_id = resolve_layer_id(
            canvas,
            str(args["layer_id"]) if isinstance(args.get("layer_id"), str) else None,
        )
        assert_layer_unlocked(canvas, layer_id)

        pts = [to_point(pt, unit=unit) for pt in raw_points]
        cfg = getattr(canvas, "config", {}) or {}
        default_height = float(cfg.get("DEFAULT_WALL_HEIGHT", 96.0) or 96.0)
        height_in = (
            to_inches(args["height"], unit=unit) if args.get("height") is not None else default_height
        )

        session.begin_mutation()
        room = Room(
            points=pts,
            height=height_in,
            layer_id=layer_id,
            custom_name=str(args.get("custom_name", "") or ""),
            comment=str(args.get("comment", "") or ""),
        )
        room.name = str(args.get("name", "") or "")
        room.room_number = str(args.get("room_number", "") or "")
        room.room_type = str(args.get("room_type", "living") or "living")
        floor_type = args.get("floor_type") or args.get("floor_finish") or ""
        if floor_type:
            room.floor_type = str(floor_type)
        if args.get("wall_finish"):
            room.wall_finish = str(args["wall_finish"])
        room.is_slab = bool(args.get("is_slab", False))
        if isinstance(args.get("unit_id"), str) and args["unit_id"]:
            room.unit_id = str(args["unit_id"])  # type: ignore[attr-defined]
        canvas.rooms.append(room)
        session.commit_mutation(save_undo=True)
        return serialize_object(canvas, "room", room)

    server.register_tool(
        McpToolSpec(
            name="add_room",
            description="Create a polygonal Room (or slab/foundation) from vertex coordinates.",
            input_schema={
                "type": "object",
                "properties": {
                    "points": {"type": "array", "items": {"type": ["array", "object"]}},
                    "name": {"type": "string"},
                    "room_number": {"type": "string"},
                    "room_type": {"type": "string"},
                    "height": {"type": ["number", "string"]},
                    "floor_finish": {"type": "string"},
                    "wall_finish": {"type": "string"},
                    "is_slab": {"type": "boolean"},
                    "is_foundation": {"type": "boolean"},
                    "layer_id": {"type": "string"},
                    "unit_id": {"type": "string"},
                    "unit": {"type": "string"},
                },
                "required": ["points"],
            },
            handler=_add_room,
            mutating=True,
            read_only_hint=False,
        )
    )

    def _create_rectangular_room(args: dict[str, object]) -> dict[str, object]:
        unit = str(args["unit"]) if isinstance(args.get("unit"), str) else None
        canvas = session.canvas
        layer_id = resolve_layer_id(
            canvas,
            str(args["layer_id"]) if isinstance(args.get("layer_id"), str) else None,
        )
        assert_layer_unlocked(canvas, layer_id)

        origin = to_point(args.get("origin", [0.0, 0.0]), unit=unit)
        width_in = to_inches(args.get("width"), unit=unit)
        depth_in = to_inches(args.get("depth"), unit=unit)
        if width_in <= 0.0 or depth_in <= 0.0:
            raise McpError("width and depth must be positive.")

        cfg = getattr(canvas, "config", {}) or {}
        default_height = float(cfg.get("DEFAULT_WALL_HEIGHT", 96.0) or 96.0)
        exterior = bool(args.get("exterior", True))
        default_thickness = (
            float(cfg.get("DEFAULT_EXTERIOR_WALL_WIDTH", 6.0) or 6.0)
            if exterior
            else float(cfg.get("DEFAULT_INTERIOR_WALL_WIDTH", 4.5) or 4.5)
        )
        wall_thickness_in = (
            to_inches(args["wall_thickness"], unit=unit)
            if args.get("wall_thickness") is not None
            else default_thickness
        )
        wall_height_in = (
            to_inches(args["wall_height"], unit=unit)
            if args.get("wall_height") is not None
            else default_height
        )

        x0, y0 = origin
        corners = [
            (x0, y0),
            (x0 + width_in, y0),
            (x0 + width_in, y0 + depth_in),
            (x0, y0 + depth_in),
        ]
        unit_id = str(args.get("unit_id", "") or "")

        session.begin_mutation()
        walls: list[Wall] = []
        for idx in range(4):
            w = Wall(
                start=corners[idx],
                end=corners[(idx + 1) % 4],
                width=wall_thickness_in,
                height=wall_height_in,
                exterior_wall=exterior,
                layer_id=layer_id,
            )
            if unit_id:
                w.unit_id = unit_id
            walls.append(w)

        wall_sets = getattr(canvas, "wall_sets", None)
        if not isinstance(wall_sets, list):
            wall_sets = []
            canvas.wall_sets = wall_sets  # type: ignore[attr-defined]
        wall_sets.append(walls)

        room = Room(
            points=corners,
            height=wall_height_in,
            layer_id=layer_id,
        )
        room.name = str(args.get("name", "") or "")
        room.room_number = str(args.get("room_number", "") or "")
        room.room_type = str(args.get("room_type", "living") or "living")
        if unit_id:
            room.unit_id = unit_id  # type: ignore[attr-defined]
        canvas.rooms.append(room)
        session.commit_mutation(save_undo=True)
        return {
            "room": serialize_object(canvas, "room", room),
            "walls": [serialize_object(canvas, "wall", w) for w in walls],
        }

    server.register_tool(
        McpToolSpec(
            name="create_rectangular_room",
            description=(
                "Create a rectangular 4-wall enclosure and matching Room polygon "
                "from origin, width, and depth in one atomic undoable operation."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "origin": {"type": ["array", "object"], "default": [0, 0]},
                    "width": {"type": ["number", "string"]},
                    "depth": {"type": ["number", "string"]},
                    "name": {"type": "string"},
                    "room_number": {"type": "string"},
                    "room_type": {"type": "string"},
                    "wall_thickness": {"type": ["number", "string"]},
                    "wall_height": {"type": ["number", "string"]},
                    "exterior": {"type": "boolean", "default": True},
                    "layer_id": {"type": "string"},
                    "unit_id": {"type": "string"},
                    "unit": {"type": "string"},
                },
                "required": ["width", "depth"],
            },
            handler=_create_rectangular_room,
            mutating=True,
            read_only_hint=False,
        )
    )

    def _find_host_wall(wall_id: str) -> Wall:
        for wall in iter_all_walls(session.canvas):
            if wall.identifier == wall_id:
                assert_object_unlocked(session.canvas, wall)
                return wall
        raise McpError(f"Host wall not found: {wall_id!r}")

    def _add_door(args: dict[str, object]) -> dict[str, object]:
        wall_id = args.get("wall_id")
        if not isinstance(wall_id, str) or not wall_id:
            raise McpError("wall_id is required.")
        wall = _find_host_wall(wall_id)
        unit = str(args["unit"]) if isinstance(args.get("unit"), str) else None
        width_in = to_inches(args.get("width", 36.0), unit=unit)
        height_in = to_inches(args.get("height", 80.0), unit=unit)
        ratio = float(args.get("position_ratio", 0.5))  # type: ignore[arg-type]
        if not (0.0 < ratio < 1.0):
            raise McpError("position_ratio must be strictly between 0.0 and 1.0.")

        session.begin_mutation()
        door = Door(
            door_type=str(args.get("door_type", "single") or "single"),
            width=width_in,
            height=height_in,
            swing=str(args.get("swing", "left") or "left"),
            orientation=str(args.get("orientation", "inswing") or "inswing"),
            layer_id=wall.layer_id,
            custom_name=str(args.get("custom_name", "") or ""),
            comment=str(args.get("comment", "") or ""),
        )
        entry = (wall, door, ratio)
        session.canvas.doors.append(entry)
        session.commit_mutation(save_undo=True)
        return serialize_object(session.canvas, "door", door, entry)

    server.register_tool(
        McpToolSpec(
            name="add_door",
            description="Place a Door along a host wall at position_ratio (0..1).",
            input_schema={
                "type": "object",
                "properties": {
                    "wall_id": {"type": "string"},
                    "position_ratio": {"type": "number", "default": 0.5},
                    "door_type": {"type": "string", "default": "single"},
                    "width": {"type": ["number", "string"], "default": 36.0},
                    "height": {"type": ["number", "string"], "default": 80.0},
                    "swing": {"type": "string", "default": "left"},
                    "orientation": {"type": "string", "default": "inswing"},
                    "unit": {"type": "string"},
                },
                "required": ["wall_id"],
            },
            handler=_add_door,
            mutating=True,
            read_only_hint=False,
        )
    )

    def _add_window(args: dict[str, object]) -> dict[str, object]:
        wall_id = args.get("wall_id")
        if not isinstance(wall_id, str) or not wall_id:
            raise McpError("wall_id is required.")
        wall = _find_host_wall(wall_id)
        unit = str(args["unit"]) if isinstance(args.get("unit"), str) else None
        width_in = to_inches(args.get("width", 36.0), unit=unit)
        height_in = to_inches(args.get("height", 48.0), unit=unit)
        sill_in = to_inches(args.get("sill_height", 36.0), unit=unit)
        ratio = float(args.get("position_ratio", 0.5))  # type: ignore[arg-type]
        if not (0.0 < ratio < 1.0):
            raise McpError("position_ratio must be strictly between 0.0 and 1.0.")

        session.begin_mutation()
        window = Window(
            width_in,
            height_in,
            str(args.get("window_type", "double_hung") or "double_hung"),
            layer_id=wall.layer_id,
            custom_name=str(args.get("custom_name", "") or ""),
            comment=str(args.get("comment", "") or ""),
        )
        window.sill_height = sill_in  # type: ignore[attr-defined]
        entry = (wall, window, ratio)
        session.canvas.windows.append(entry)
        session.commit_mutation(save_undo=True)
        return serialize_object(session.canvas, "window", window, entry)

    server.register_tool(
        McpToolSpec(
            name="add_window",
            description="Place a Window along a host wall at position_ratio (0..1).",
            input_schema={
                "type": "object",
                "properties": {
                    "wall_id": {"type": "string"},
                    "position_ratio": {"type": "number", "default": 0.5},
                    "window_type": {"type": "string", "default": "double_hung"},
                    "width": {"type": ["number", "string"], "default": 36.0},
                    "height": {"type": ["number", "string"], "default": 48.0},
                    "sill_height": {"type": ["number", "string"], "default": 36.0},
                    "unit": {"type": "string"},
                },
                "required": ["wall_id"],
            },
            handler=_add_window,
            mutating=True,
            read_only_hint=False,
        )
    )

    def _add_fixture(args: dict[str, object]) -> dict[str, object]:
        symbol_type = str(args.get("symbol_type", "") or "").strip()
        if not symbol_type:
            raise McpError("symbol_type is required.")
        try:
            get_fixture_spec(symbol_type)
        except KeyError as exc:
            raise McpError(f"Unknown fixture symbol_type: {symbol_type!r}") from exc

        unit = str(args["unit"]) if isinstance(args.get("unit"), str) else None
        canvas = session.canvas
        layer_id = resolve_layer_id(
            canvas,
            str(args["layer_id"]) if isinstance(args.get("layer_id"), str) else None,
        )
        assert_layer_unlocked(canvas, layer_id)
        pt = to_point(args.get("position", [0.0, 0.0]), unit=unit)

        session.begin_mutation()
        fixture = Fixture(
            symbol_type=symbol_type,
            x=pt[0],
            y=pt[1],
            width=(
                to_inches(args["width"], unit=unit) if args.get("width") is not None else None
            ),
            depth=(
                to_inches(args["depth"], unit=unit) if args.get("depth") is not None else None
            ),
            height=(
                to_inches(args["height"], unit=unit) if args.get("height") is not None else None
            ),
            elevation=(
                to_inches(args["elevation"], unit=unit)
                if args.get("elevation") is not None
                else None
            ),
            rotation=float(args.get("rotation_deg", 0.0)),  # type: ignore[arg-type]
            layer_id=layer_id,
            custom_name=str(args.get("custom_name", "") or ""),
            comment=str(args.get("comment", "") or ""),
        )
        unit_id = str(args.get("unit_id", "") or "")
        if unit_id:
            fixture.unit_id = unit_id  # type: ignore[attr-defined]
        canvas.fixtures.append(fixture)
        session.commit_mutation(save_undo=True)
        return serialize_object(canvas, "fixture", fixture)

    server.register_tool(
        McpToolSpec(
            name="add_fixture",
            description="Place a catalog fixture, cabinet, plumbing item, or appliance at position.",
            input_schema={
                "type": "object",
                "properties": {
                    "symbol_type": {"type": "string"},
                    "position": {"type": ["array", "object"]},
                    "rotation_deg": {"type": "number", "default": 0.0},
                    "width": {"type": ["number", "string"]},
                    "depth": {"type": ["number", "string"]},
                    "height": {"type": ["number", "string"]},
                    "elevation": {"type": ["number", "string"]},
                    "layer_id": {"type": "string"},
                    "unit_id": {"type": "string"},
                    "unit": {"type": "string"},
                },
                "required": ["symbol_type", "position"],
            },
            handler=_add_fixture,
            mutating=True,
            read_only_hint=False,
        )
    )

    def _add_kitchen_or_vanity_layout(args: dict[str, object]) -> dict[str, object]:
        layout_type = str(args.get("layout_type", "l_kitchen") or "l_kitchen")
        unit = str(args["unit"]) if isinstance(args.get("unit"), str) else None
        canvas = session.canvas
        layer_id = resolve_layer_id(
            canvas,
            str(args["layer_id"]) if isinstance(args.get("layer_id"), str) else None,
        )
        assert_layer_unlocked(canvas, layer_id)

        origin = to_point(args.get("origin", [0.0, 0.0]), unit=unit)
        run_a = to_inches(args.get("run_a", 120.0), unit=unit)
        run_b = to_inches(args.get("run_b", 108.0), unit=unit)
        existing_ids = [
            str(getattr(item, "identifier", "")) for item in getattr(canvas, "fixtures", []) or []
        ]
        session.begin_mutation()
        fixtures = generate_kitchen_or_vanity_layout(
            layout_type=layout_type,
            origin=origin,
            rotation_deg=float(args.get("rotation_deg", 0.0)),  # type: ignore[arg-type]
            run_a=run_a,
            run_b=run_b,
            include_uppers=bool(args.get("include_uppers", True)),
            include_appliances=bool(args.get("include_appliances", True)),
            countertop_material=str(args.get("countertop_material", "quartz") or "quartz"),
            layer_id=layer_id,
            existing_ids=existing_ids,
        )
        unit_id = str(args.get("unit_id", "") or "")
        for fx in fixtures:
            if unit_id:
                fx.unit_id = unit_id
            canvas.fixtures.append(fx)
        session.commit_mutation(save_undo=True)
        return {
            "count": len(fixtures),
            "fixtures": [serialize_object(canvas, "fixture", fx) for fx in fixtures],
        }

    server.register_tool(
        McpToolSpec(
            name="add_kitchen_or_vanity_layout",
            description="Generate an editable kitchen or bath vanity cabinet/appliance layout.",
            input_schema={
                "type": "object",
                "properties": {
                    "layout_type": {"type": "string", "default": "l_kitchen"},
                    "origin": {"type": ["array", "object"]},
                    "rotation_deg": {"type": "number", "default": 0.0},
                    "run_a": {"type": ["number", "string"], "default": 120.0},
                    "run_b": {"type": ["number", "string"], "default": 108.0},
                    "include_uppers": {"type": "boolean", "default": True},
                    "include_appliances": {"type": "boolean", "default": True},
                    "countertop_material": {"type": "string", "default": "quartz"},
                    "layer_id": {"type": "string"},
                    "unit_id": {"type": "string"},
                    "unit": {"type": "string"},
                },
                "required": ["origin"],
            },
            handler=_add_kitchen_or_vanity_layout,
            mutating=True,
            read_only_hint=False,
        )
    )

    def _add_column(args: dict[str, object]) -> dict[str, object]:
        unit = str(args["unit"]) if isinstance(args.get("unit"), str) else None
        canvas = session.canvas
        layer_id = resolve_layer_id(
            canvas,
            str(args["layer_id"]) if isinstance(args.get("layer_id"), str) else None,
        )
        assert_layer_unlocked(canvas, layer_id)
        pt = to_point(args.get("position", [0.0, 0.0]), unit=unit)

        session.begin_mutation()
        column = Column(
            x=pt[0],
            y=pt[1],
            shape=str(args.get("shape", "square") or "square"),
            width=to_inches(args.get("width", 5.5), unit=unit),
            depth=to_inches(args.get("depth", 5.5), unit=unit),
            height=to_inches(args.get("height", 96.0), unit=unit),
            base_elevation=to_inches(args.get("base_elevation", 0.0), unit=unit),
            rotation=float(args.get("rotation_deg", 0.0)),  # type: ignore[arg-type]
            material=str(args.get("material", "wood") or "wood"),
            layer_id=layer_id,
            custom_name=str(args.get("custom_name", "") or ""),
            comment=str(args.get("comment", "") or ""),
        )
        canvas.columns.append(column)
        session.commit_mutation(save_undo=True)
        return serialize_object(canvas, "column", column)

    server.register_tool(
        McpToolSpec(
            name="add_column",
            description="Place a structural or architectural column/post at position.",
            input_schema={
                "type": "object",
                "properties": {
                    "position": {"type": ["array", "object"]},
                    "shape": {"type": "string", "default": "square"},
                    "width": {"type": ["number", "string"], "default": 5.5},
                    "depth": {"type": ["number", "string"], "default": 5.5},
                    "height": {"type": ["number", "string"], "default": 96.0},
                    "base_elevation": {"type": ["number", "string"], "default": 0.0},
                    "rotation_deg": {"type": "number", "default": 0.0},
                    "material": {"type": "string", "default": "wood"},
                    "layer_id": {"type": "string"},
                    "unit": {"type": "string"},
                },
                "required": ["position"],
            },
            handler=_add_column,
            mutating=True,
            read_only_hint=False,
        )
    )

    def _add_beam(args: dict[str, object]) -> dict[str, object]:
        unit = str(args["unit"]) if isinstance(args.get("unit"), str) else None
        canvas = session.canvas
        layer_id = resolve_layer_id(
            canvas,
            str(args["layer_id"]) if isinstance(args.get("layer_id"), str) else None,
        )
        assert_layer_unlocked(canvas, layer_id)
        start = to_point(args.get("start"), unit=unit)
        end = to_point(args.get("end"), unit=unit)

        session.begin_mutation()
        beam = Beam(
            start=start,
            end=end,
            width=to_inches(args.get("width", 5.5), unit=unit),
            depth=to_inches(args.get("depth", 11.25), unit=unit),
            elevation=to_inches(args.get("elevation", 84.75), unit=unit),
            beam_type=str(args.get("beam_type", "load_bearing") or "load_bearing"),
            material=str(args.get("material", "wood") or "wood"),
            profile=str(args.get("profile", "rectangular") or "rectangular"),
            layer_id=layer_id,
            custom_name=str(args.get("custom_name", "") or ""),
            comment=str(args.get("comment", "") or ""),
        )
        canvas.beams.append(beam)
        session.commit_mutation(save_undo=True)
        return serialize_object(canvas, "beam", beam)

    server.register_tool(
        McpToolSpec(
            name="add_beam",
            description="Create a structural or decorative beam between start and end bearing points.",
            input_schema={
                "type": "object",
                "properties": {
                    "start": {"type": ["array", "object"]},
                    "end": {"type": ["array", "object"]},
                    "width": {"type": ["number", "string"], "default": 5.5},
                    "depth": {"type": ["number", "string"], "default": 11.25},
                    "elevation": {"type": ["number", "string"], "default": 84.75},
                    "beam_type": {"type": "string", "default": "load_bearing"},
                    "material": {"type": "string", "default": "wood"},
                    "profile": {"type": "string", "default": "rectangular"},
                    "layer_id": {"type": "string"},
                    "unit": {"type": "string"},
                },
                "required": ["start", "end"],
            },
            handler=_add_beam,
            mutating=True,
            read_only_hint=False,
        )
    )

    def _add_railing(args: dict[str, object]) -> dict[str, object]:
        unit = str(args["unit"]) if isinstance(args.get("unit"), str) else None
        canvas = session.canvas
        layer_id = resolve_layer_id(
            canvas,
            str(args["layer_id"]) if isinstance(args.get("layer_id"), str) else None,
        )
        assert_layer_unlocked(canvas, layer_id)
        start = to_point(args.get("start"), unit=unit)
        end = to_point(args.get("end"), unit=unit)

        session.begin_mutation()
        railing = Railing(
            start=start,
            end=end,
            height=to_inches(args.get("height", 36.0), unit=unit),
            elevation=to_inches(args.get("elevation", 0.0), unit=unit),
            style=str(args.get("style", "baluster") or "baluster"),
            material=str(args.get("material", "wood") or "wood"),
            layer_id=layer_id,
            unit_id=str(args.get("unit_id", "") or ""),
            custom_name=str(args.get("custom_name", "") or ""),
            comment=str(args.get("comment", "") or ""),
        )
        canvas.railings.append(railing)
        session.commit_mutation(save_undo=True)
        return serialize_object(canvas, "railing", railing)

    server.register_tool(
        McpToolSpec(
            name="add_railing",
            description="Create a guardrail/railing between start and end points.",
            input_schema={
                "type": "object",
                "properties": {
                    "start": {"type": ["array", "object"]},
                    "end": {"type": ["array", "object"]},
                    "height": {"type": ["number", "string"], "default": 36.0},
                    "elevation": {"type": ["number", "string"], "default": 0.0},
                    "style": {"type": "string", "default": "baluster"},
                    "material": {"type": "string", "default": "wood"},
                    "layer_id": {"type": "string"},
                    "unit_id": {"type": "string"},
                    "unit": {"type": "string"},
                },
                "required": ["start", "end"],
            },
            handler=_add_railing,
            mutating=True,
            read_only_hint=False,
        )
    )

    def _add_stair(args: dict[str, object]) -> dict[str, object]:
        unit = str(args["unit"]) if isinstance(args.get("unit"), str) else None
        canvas = session.canvas
        layer_id = resolve_layer_id(
            canvas,
            str(args["layer_id"]) if isinstance(args.get("layer_id"), str) else None,
        )
        assert_layer_unlocked(canvas, layer_id)
        start_pt = to_point(args.get("start_point", [0.0, 0.0]), unit=unit)
        direction_deg = float(args.get("direction_deg", 0.0))  # type: ignore[arg-type]
        total_rise = to_inches(args.get("total_rise", 106.0), unit=unit)
        num_steps = int(args.get("num_steps", 14))  # type: ignore[arg-type]
        tread_depth = to_inches(args.get("tread_depth", 11.0), unit=unit)
        width_in = to_inches(args.get("width", 36.0), unit=unit)
        if num_steps < 2:
            raise McpError("num_steps must be at least 2.")

        session.begin_mutation()
        stair = Stair(
            layer_id=layer_id,
            start_point=start_pt,
            direction_angle=math.radians(direction_deg),
            start_level_id=str(
                args.get("start_level_id") or getattr(canvas, "active_level_id", "") or ""
            ),
            end_level_id=str(args.get("end_level_id", "") or ""),
            stair_type=str(args.get("stair_type", "straight") or "straight"),
            width=width_in,
            total_rise=total_rise,
            riser_height=total_rise / float(num_steps),
            num_steps=num_steps,
            tread_depth=tread_depth,
            total_run=float(num_steps - 1) * tread_depth,
            custom_name=str(args.get("custom_name", "") or ""),
            comment=str(args.get("comment", "") or ""),
        )
        canvas.stairs.append(stair)
        session.commit_mutation(save_undo=True)
        return serialize_object(canvas, "stair", stair)

    server.register_tool(
        McpToolSpec(
            name="add_stair",
            description="Create a staircase starting at start_point oriented along direction_deg.",
            input_schema={
                "type": "object",
                "properties": {
                    "start_point": {"type": ["array", "object"]},
                    "direction_deg": {"type": "number", "default": 0.0},
                    "stair_type": {"type": "string", "default": "straight"},
                    "width": {"type": ["number", "string"], "default": 36.0},
                    "total_rise": {"type": ["number", "string"], "default": 106.0},
                    "num_steps": {"type": "integer", "default": 14},
                    "tread_depth": {"type": ["number", "string"], "default": 11.0},
                    "start_level_id": {"type": "string"},
                    "end_level_id": {"type": "string"},
                    "layer_id": {"type": "string"},
                    "unit": {"type": "string"},
                },
                "required": ["start_point"],
            },
            handler=_add_stair,
            mutating=True,
            read_only_hint=False,
        )
    )

    def _add_floor_opening(args: dict[str, object]) -> dict[str, object]:
        raw_points = args.get("points")
        if not isinstance(raw_points, list) or len(raw_points) < 3:
            raise McpError("points must contain at least 3 polygon vertices.")
        unit = str(args["unit"]) if isinstance(args.get("unit"), str) else None
        canvas = session.canvas
        layer_id = resolve_layer_id(
            canvas,
            str(args["layer_id"]) if isinstance(args.get("layer_id"), str) else None,
        )
        assert_layer_unlocked(canvas, layer_id)
        pts = [to_point(pt, unit=unit) for pt in raw_points]

        session.begin_mutation()
        opening = FloorOpening(
            points=pts,
            opening_type=str(args.get("opening_type", "opening") or "opening"),
            label=str(args.get("label", "") or ""),
            ceiling_only=bool(args.get("ceiling_only", False)),
            has_railing=bool(args.get("has_railing", False)),
            layer_id=layer_id,
            custom_name=str(args.get("custom_name", "") or ""),
            comment=str(args.get("comment", "") or ""),
        )
        canvas.floor_openings.append(opening)
        session.commit_mutation(save_undo=True)
        return serialize_object(canvas, "floor_opening", opening)

    server.register_tool(
        McpToolSpec(
            name="add_floor_opening",
            description="Create a polygonal floor or ceiling opening.",
            input_schema={
                "type": "object",
                "properties": {
                    "points": {"type": "array", "items": {"type": ["array", "object"]}},
                    "opening_type": {"type": "string", "default": "opening"},
                    "label": {"type": "string"},
                    "ceiling_only": {"type": "boolean", "default": False},
                    "has_railing": {"type": "boolean", "default": False},
                    "layer_id": {"type": "string"},
                    "unit": {"type": "string"},
                },
                "required": ["points"],
            },
            handler=_add_floor_opening,
            mutating=True,
            read_only_hint=False,
        )
    )

    def _add_text(args: dict[str, object]) -> dict[str, object]:
        content = str(args.get("content", "") or "")
        if not content:
            raise McpError("content is required.")
        unit = str(args["unit"]) if isinstance(args.get("unit"), str) else None
        canvas = session.canvas
        layer_id = resolve_layer_id(
            canvas,
            str(args["layer_id"]) if isinstance(args.get("layer_id"), str) else None,
        )
        assert_layer_unlocked(canvas, layer_id)
        pt = to_point(args.get("position", [0.0, 0.0]), unit=unit)

        session.begin_mutation()
        text_obj = Text(
            x=pt[0],
            y=pt[1],
            content=content,
            font_size=float(args.get("font_size", 12.0)),  # type: ignore[arg-type]
            rotation=float(args.get("rotation_deg", 0.0)),  # type: ignore[arg-type]
            layer_id=layer_id,
            custom_name=str(args.get("custom_name", "") or ""),
            comment=str(args.get("comment", "") or ""),
        )
        canvas.texts.append(text_obj)
        session.commit_mutation(save_undo=True)
        return serialize_object(canvas, "text", text_obj)

    server.register_tool(
        McpToolSpec(
            name="add_text",
            description="Place an annotation text label at position.",
            input_schema={
                "type": "object",
                "properties": {
                    "position": {"type": ["array", "object"]},
                    "content": {"type": "string"},
                    "font_size": {"type": "number", "default": 12.0},
                    "rotation_deg": {"type": "number", "default": 0.0},
                    "layer_id": {"type": "string"},
                    "unit": {"type": "string"},
                },
                "required": ["position", "content"],
            },
            handler=_add_text,
            mutating=True,
            read_only_hint=False,
        )
    )

    def _add_dimension(args: dict[str, object]) -> dict[str, object]:
        unit = str(args["unit"]) if isinstance(args.get("unit"), str) else None
        canvas = session.canvas
        layer_id = resolve_layer_id(
            canvas,
            str(args["layer_id"]) if isinstance(args.get("layer_id"), str) else None,
        )
        assert_layer_unlocked(canvas, layer_id)
        start = to_point(args.get("start"), unit=unit)
        end = to_point(args.get("end"), unit=unit)
        offset_in = to_inches(args.get("offset", 12.0), unit=unit)

        session.begin_mutation()
        dim = Dimension(
            start=start,
            end=end,
            offset=offset_in,
            layer_id=layer_id,
            text_size=float(args.get("text_size", 12.0)),  # type: ignore[arg-type]
            custom_name=str(args.get("custom_name", "") or ""),
            comment=str(args.get("comment", "") or ""),
        )
        canvas.dimensions.append(dim)
        session.commit_mutation(save_undo=True)
        return serialize_object(canvas, "dimension", dim)

    server.register_tool(
        McpToolSpec(
            name="add_dimension",
            description="Create a linear dimension callout between start and end.",
            input_schema={
                "type": "object",
                "properties": {
                    "start": {"type": ["array", "object"]},
                    "end": {"type": ["array", "object"]},
                    "offset": {"type": ["number", "string"], "default": 12.0},
                    "text_size": {"type": "number", "default": 12.0},
                    "layer_id": {"type": "string"},
                    "unit": {"type": "string"},
                },
                "required": ["start", "end"],
            },
            handler=_add_dimension,
            mutating=True,
            read_only_hint=False,
        )
    )

    def _update_object(args: dict[str, object]) -> dict[str, object]:
        identifier = args.get("identifier")
        properties = args.get("properties")
        if not isinstance(identifier, str) or not identifier:
            raise McpError("identifier is required.")
        if not isinstance(properties, dict) or not properties:
            raise McpError("properties must be a non-empty object.")

        canvas = session.canvas
        found = find_object_by_id(canvas, identifier)
        if found is None:
            raise McpError(f"Object not found: {identifier!r}")
        otype, obj, parent_ctx = found
        assert_object_unlocked(canvas, obj)
        if otype in ("door", "window") and isinstance(parent_ctx, tuple) and parent_ctx[0] is not None:
            assert_object_unlocked(canvas, parent_ctx[0])

        unit = str(args["unit"]) if isinstance(args.get("unit"), str) else None
        length_fields = {
            "width",
            "height",
            "height_at_end",
            "depth",
            "elevation",
            "base_elevation",
            "sill_height",
            "offset",
            "stud_spacing",
        }
        point_fields = {"start", "end", "start_point"}

        session.begin_mutation()
        for key, value in properties.items():
            if key == "identifier":
                continue
            if key in length_fields:
                setattr(obj, key, None if value is None else to_inches(value, unit=unit))
            elif key in point_fields:
                setattr(obj, key, to_point(value, unit=unit))
            elif key == "position" and hasattr(obj, "x") and hasattr(obj, "y"):
                px, py = to_point(value, unit=unit)
                obj.x = px  # type: ignore[attr-defined]
                obj.y = py  # type: ignore[attr-defined]
            elif key == "points" and hasattr(obj, "points"):
                if not isinstance(value, list) or len(value) < 3:
                    raise McpError("points must contain at least 3 vertices.")
                obj.points = [to_point(pt, unit=unit) for pt in value]  # type: ignore[attr-defined]
            elif key == "rotation_deg" and hasattr(obj, "rotation"):
                obj.rotation = float(value)  # type: ignore[attr-defined, arg-type]
            elif key == "position_ratio" and otype in ("door", "window"):
                ratio = float(value)  # type: ignore[arg-type]
                if not (0.0 < ratio < 1.0):
                    raise McpError("position_ratio must be strictly between 0.0 and 1.0.")
                wall_ref, target_obj, _ = parent_ctx  # type: ignore[misc]
                collection = canvas.doors if otype == "door" else canvas.windows
                for idx, entry in enumerate(collection):
                    if entry[1] is target_obj:
                        collection[idx] = (wall_ref, target_obj, ratio)
                        parent_ctx = collection[idx]
                        break
            elif hasattr(obj, key):
                setattr(obj, key, value)
            else:
                raise McpError(f"Unsupported property {key!r} on {otype}.")

        session.commit_mutation(save_undo=True)
        return serialize_object(canvas, otype, obj, parent_ctx)

    server.register_tool(
        McpToolSpec(
            name="update_object",
            description="Modify fields of any object identified by its identifier.",
            input_schema={
                "type": "object",
                "properties": {
                    "identifier": {"type": "string"},
                    "properties": {"type": "object"},
                    "unit": {"type": "string"},
                },
                "required": ["identifier", "properties"],
            },
            handler=_update_object,
            mutating=True,
            read_only_hint=False,
        )
    )

    def _delete_object(args: dict[str, object]) -> dict[str, object]:
        identifier = args.get("identifier")
        if not isinstance(identifier, str) or not identifier:
            raise McpError("identifier is required.")

        canvas = session.canvas
        found = find_object_by_id(canvas, identifier)
        if found is None:
            raise McpError(f"Object not found: {identifier!r}")
        otype, obj, parent_ctx = found
        assert_object_unlocked(canvas, obj)
        if otype in ("door", "window") and isinstance(parent_ctx, tuple) and parent_ctx[0] is not None:
            assert_object_unlocked(canvas, parent_ctx[0])

        session.begin_mutation()
        removed_openings: list[str] = []
        if otype == "wall":
            for wall_set in getattr(canvas, "wall_sets", []) or []:
                wall_set[:] = [w for w in wall_set if w is not obj]
            canvas.wall_sets = [ws for ws in getattr(canvas, "wall_sets", []) if ws]
            if hasattr(canvas, "walls"):
                canvas.walls = [w for w in canvas.walls if w is not obj]
            kept_doors = []
            for entry in getattr(canvas, "doors", []) or []:
                if entry[0] is obj:
                    removed_openings.append(entry[1].identifier)
                else:
                    kept_doors.append(entry)
            canvas.doors = kept_doors
            kept_windows = []
            for entry in getattr(canvas, "windows", []) or []:
                if entry[0] is obj:
                    removed_openings.append(entry[1].identifier)
                else:
                    kept_windows.append(entry)
            canvas.windows = kept_windows
        elif otype == "door":
            canvas.doors = [e for e in canvas.doors if e[1] is not obj]
        elif otype == "window":
            canvas.windows = [e for e in canvas.windows if e[1] is not obj]
        elif otype == "polyline":
            for poly_set in getattr(canvas, "polyline_sets", []) or []:
                poly_set[:] = [p for p in poly_set if p is not obj]
            canvas.polyline_sets = [ps for ps in getattr(canvas, "polyline_sets", []) if ps]
            if hasattr(canvas, "polylines"):
                canvas.polylines = [p for p in canvas.polylines if p is not obj]
        else:
            attr_map = {
                "room": "rooms",
                "fixture": "fixtures",
                "column": "columns",
                "beam": "beams",
                "railing": "railings",
                "stair": "stairs",
                "floor_opening": "floor_openings",
                "roof": "roofs",
                "text": "texts",
                "dimension": "dimensions",
                "circle": "circles",
                "arc": "arcs",
                "dimension_chain": "dimension_chains",
                "leader_callout": "leader_callouts",
            }
            attr = attr_map.get(otype)
            if not attr:
                raise McpError(f"Unsupported deletion type: {otype!r}")
            items = list(getattr(canvas, attr, []) or [])
            setattr(canvas, attr, [item for item in items if item is not obj])

        session.commit_mutation(save_undo=True)
        return {
            "deleted": True,
            "identifier": identifier,
            "object_type": otype,
            "cascade_removed_openings": removed_openings,
        }

    server.register_tool(
        McpToolSpec(
            name="delete_object",
            description="Delete an object by identifier (removing hosted openings if deleting a wall).",
            input_schema={
                "type": "object",
                "properties": {"identifier": {"type": "string"}},
                "required": ["identifier"],
            },
            handler=_delete_object,
            mutating=True,
            read_only_hint=False,
            destructive_hint=True,
        )
    )

    def _cleanup_walls(args: dict[str, object]) -> dict[str, object]:
        dry_run = bool(args.get("dry_run", False))
        unit = str(args["unit"]) if isinstance(args.get("unit"), str) else None
        gap_tol = (
            to_inches(args["gap_tolerance"], unit=unit)
            if args.get("gap_tolerance") is not None
            else 2.0
        )
        opts = WallCleanupOptions(
            remove_degenerate=bool(args.get("remove_degenerate", True)),
            merge_overlaps=bool(args.get("merge_overlaps", True)),
            merge_contiguous=bool(args.get("merge_contiguous", True)),
            heal_endpoint_gaps=bool(args.get("heal_endpoint_gaps", True)),
            gap_tolerance_in=gap_tol,
            heal_t_junctions=bool(args.get("heal_t_junctions", True)),
            t_junction_tolerance_in=gap_tol,
        )
        buf = io.StringIO()
        if dry_run:
            with contextlib.redirect_stdout(buf):
                issues = analyze_wall_topology(session.canvas, opts)
            return {
                "dry_run": True,
                "issue_count": len(issues),
                "issues": [
                    {
                        "kind": issue.kind,
                        "level_id": issue.level_id,
                        "location_in": [round(issue.location[0], 4), round(issue.location[1], 4)],
                        "wall_ids": list(issue.wall_ids),
                        "measure_in": round(float(issue.measure_in), 4),
                        "description": issue.description,
                    }
                    for issue in issues
                ],
            }

        session.begin_mutation()
        with contextlib.redirect_stdout(buf):
            report = cleanup_and_heal_walls(session.canvas, opts)
        session.commit_mutation(save_undo=True)
        return {
            "dry_run": False,
            "degenerate_removed": report.degenerate_removed,
            "overlaps_merged": report.overlaps_merged,
            "contiguous_merged": report.contiguous_merged,
            "endpoint_gaps_healed": report.endpoint_gaps_healed,
            "t_junctions_healed": report.t_junctions_healed,
            "openings_rehomed": report.openings_rehomed,
            "skipped_locked": report.skipped_locked,
            "total_fixes": report.total_fixes,
            "details": list(report.details),
        }

    server.register_tool(
        McpToolSpec(
            name="cleanup_walls",
            description="Analyze or clean up overlapping, collinear, or near-miss wall gaps.",
            input_schema={
                "type": "object",
                "properties": {
                    "dry_run": {"type": "boolean", "default": False},
                    "gap_tolerance": {"type": ["number", "string"]},
                    "remove_degenerate": {"type": "boolean", "default": True},
                    "merge_overlaps": {"type": "boolean", "default": True},
                    "merge_contiguous": {"type": "boolean", "default": True},
                    "heal_endpoint_gaps": {"type": "boolean", "default": True},
                    "heal_t_junctions": {"type": "boolean", "default": True},
                    "unit": {"type": "string"},
                },
            },
            handler=_cleanup_walls,
            mutating=True,
            read_only_hint=False,
        )
    )

    def _generate_roof(args: dict[str, object]) -> dict[str, object]:
        eave_ids = args.get("eave_wall_ids") or []
        gable_ids = args.get("gable_wall_ids") or []
        if not isinstance(eave_ids, list) or not isinstance(gable_ids, list):
            raise McpError("eave_wall_ids and gable_wall_ids must be lists of wall identifiers.")

        canvas = session.canvas
        walls_by_id = {w.identifier: w for w in iter_all_walls(canvas)}
        eave_walls: list[Wall] = []
        gable_walls: list[Wall] = []
        for wid in eave_ids:
            if wid not in walls_by_id:
                raise McpError(f"Unknown eave wall_id: {wid!r}")
            eave_walls.append(walls_by_id[str(wid)])
        for wid in gable_ids:
            if wid not in walls_by_id:
                raise McpError(f"Unknown gable wall_id: {wid!r}")
            gable_walls.append(walls_by_id[str(wid)])

        if not eave_walls and not gable_walls:
            eave_walls = [w for w in walls_by_id.values() if getattr(w, "exterior_wall", False)]
            if not eave_walls:
                eave_walls = list(walls_by_id.values())
        if not eave_walls and not gable_walls:
            raise McpError("No walls available to generate a roof.")

        unit = str(args["unit"]) if isinstance(args.get("unit"), str) else None
        overhang_in = to_inches(args.get("overhang", 12.0), unit=unit)
        pitch_rise = int(args.get("pitch_rise", 6))  # type: ignore[arg-type]
        pitch_run = int(args.get("pitch_run", 12))  # type: ignore[arg-type]
        material = str(args.get("material", "asphalt_shingle") or "asphalt_shingle")

        session.begin_mutation()
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            canvas.clear_roof_markings()
            if eave_walls:
                canvas.mark_walls_as_eave(eave_walls)
            if gable_walls:
                canvas.mark_walls_as_gable(gable_walls)
            is_valid, _roof_type, err = canvas.validate_roof_configuration()
            if not is_valid:
                canvas.clear_roof_markings()
                raise McpError(f"Invalid roof wall configuration: {err}")
            roof = canvas.generate_roof_from_marked_walls(
                pitch_rise=pitch_rise,
                pitch_run=pitch_run,
                overhang=overhang_in,
                material=material,
            )
        if roof is None:
            raise McpError("Failed to generate roof from marked walls.")
        session.commit_mutation(save_undo=False)
        return serialize_object(canvas, "roof", roof)

    server.register_tool(
        McpToolSpec(
            name="generate_roof",
            description=(
                "Mark eave/gable walls (or auto-use exterior walls) and generate a Roof."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "eave_wall_ids": {"type": "array", "items": {"type": "string"}},
                    "gable_wall_ids": {"type": "array", "items": {"type": "string"}},
                    "pitch_rise": {"type": "integer", "default": 6},
                    "pitch_run": {"type": "integer", "default": 12},
                    "overhang": {"type": ["number", "string"], "default": 12.0},
                    "material": {"type": "string", "default": "asphalt_shingle"},
                    "unit": {"type": "string"},
                },
            },
            handler=_generate_roof,
            mutating=True,
            read_only_hint=False,
        )
    )

    def _manage_building_units(args: dict[str, object]) -> dict[str, object]:
        action = str(args.get("action", "") or "").strip().lower()
        canvas = session.canvas
        units = getattr(canvas, "building_units", None)
        if units is None:
            units = []
            canvas.building_units = units  # type: ignore[attr-defined]

        if action == "list":
            summaries = compute_unit_summaries(canvas, units)
            return {
                "units": [
                    {
                        "id": u.id,
                        "name": u.name,
                        "linked": u.linked,
                        "linked_source_id": u.linked_source_id,
                    }
                    for u in units
                ],
                "summaries": [
                    {
                        "unit_id": s.unit_id,
                        "name": s.name,
                        "room_count": s.room_count,
                        "floor_area_sqft": round(s.floor_area_sqft, 4),
                        "wall_length_ft": round(s.wall_length_ft, 4),
                        "door_count": s.door_count,
                        "window_count": s.window_count,
                    }
                    for s in summaries
                ],
            }

        if action == "add":
            session.begin_mutation()
            created_unit = add_building_unit(
                units,
                name=str(args["name"]) if isinstance(args.get("name"), str) else None,
            )
            session.commit_mutation(save_undo=True)
            return {"id": created_unit.id, "name": created_unit.name}

        if action == "assign":
            unit_id = str(args.get("unit_id", "") or "")
            obj_ids = args.get("object_ids")
            if not isinstance(obj_ids, list) or not obj_ids:
                raise McpError("object_ids must be a non-empty list.")
            targets: list[object] = []
            for oid in obj_ids:
                found = find_object_by_id(canvas, str(oid))
                if found is None:
                    raise McpError(f"Object not found: {oid!r}")
                targets.append(found[1])
            session.begin_mutation()
            count = assign_unit(targets, unit_id, units)
            session.commit_mutation(save_undo=True)
            return {"assigned_count": count, "unit_id": unit_id}

        if action == "duplicate_mirrored":
            src = str(args.get("source_unit_id", "") or "")
            if not src:
                raise McpError("source_unit_id is required.")
            unit_str = str(args["unit"]) if isinstance(args.get("unit"), str) else None
            coord = (
                to_inches(args["coord"], unit=unit_str)
                if args.get("coord") is not None
                else None
            )
            session.begin_mutation()
            new_unit, cloned_count = duplicate_unit_mirrored(
                canvas,
                src,
                axis=str(args.get("axis", "x") or "x"),
                coord=coord,
                name=str(args["name"]) if isinstance(args.get("name"), str) else None,
                linked=bool(args.get("linked", True)),
            )
            session.commit_mutation(save_undo=True)
            return {
                "id": new_unit.id,
                "name": new_unit.name,
                "cloned_count": cloned_count,
            }

        if action == "sync_linked":
            session.begin_mutation()
            synced = sync_linked_units(
                canvas,
                source_unit_id=(
                    str(args["source_unit_id"])
                    if isinstance(args.get("source_unit_id"), str) and args["source_unit_id"]
                    else None
                ),
            )
            session.commit_mutation(save_undo=True)
            return {"synced_count": synced}

        if action == "remove":
            unit_id = str(args.get("unit_id", "") or "")
            if not unit_id:
                raise McpError("unit_id is required.")
            all_objs: list[object] = list(iter_all_walls(canvas))
            for attr in ("rooms", "fixtures", "columns", "beams", "railings", "stairs"):
                all_objs.extend(getattr(canvas, attr, []) or [])
            session.begin_mutation()
            remove_building_unit(units, unit_id, all_objs)
            session.commit_mutation(save_undo=True)
            return {"removed": unit_id}

        raise McpError(
            f"Unsupported building unit action: {action!r}. "
            "Use one of: list, add, assign, duplicate_mirrored, sync_linked, remove."
        )

    server.register_tool(
        McpToolSpec(
            name="manage_building_units",
            description=(
                "List, create, assign, mirror-duplicate, sync, or remove multi-family "
                "building units."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "action": {
                        "type": "string",
                        "enum": [
                            "list",
                            "add",
                            "assign",
                            "duplicate_mirrored",
                            "sync_linked",
                            "remove",
                        ],
                    },
                    "name": {"type": "string"},
                    "unit_id": {"type": "string"},
                    "source_unit_id": {"type": "string"},
                    "object_ids": {"type": "array", "items": {"type": "string"}},
                    "axis": {"type": "string", "enum": ["x", "y"]},
                    "coord": {"type": ["number", "string"]},
                    "linked": {"type": "boolean"},
                    "unit": {"type": "string"},
                },
                "required": ["action"],
            },
            handler=_manage_building_units,
            mutating=True,
            read_only_hint=False,
        )
    )
