"""MCP query, inspection, project, level/layer, and history tools & resources.

All dimensional inputs default to **inches** unless a ``unit`` parameter or
a formatted measurement string (for example ``"12' 6\\""`` or ``"3.5 m"``) is
supplied. This module contains no ``gi``, ``Gtk``, ``cairo``, or ``bpy``
imports so it runs both inside the GTK desktop app and headlessly.
"""

from __future__ import annotations

import json
import math
import re
from typing import Iterable
import warnings

from EstiSketch.components import Door, Wall, Window
from EstiSketch.fixtures_catalog import FIXTURE_CATALOG
from EstiSketch.geometry.design_checks import validate_project_layout_detailed
from EstiSketch.geometry.room_summary import compute_basic_project_summary
from EstiSketch.measurement_utils import (
    UNIT_SYSTEMS,
    MeasurementConverter,
    format_area_sqft,
    format_length,
    format_linear_ft,
    get_unit_system,
    set_unit_system,
    unit_to_inches,
)

from .headless_canvas import McpSession
from .protocol import McpError, McpResourceSpec, McpServer, McpToolSpec

_UNIT_ALIASES: dict[str, str] = {
    "in": "inches",
    "inch": "inches",
    "inches": "inches",
    "ft": "feet_inches",
    "foot": "feet_inches",
    "feet": "feet_inches",
    "feet_inches": "feet_inches",
    "m": "meters",
    "meter": "meters",
    "meters": "meters",
    "cm": "centimeters",
    "centimeter": "centimeters",
    "centimeters": "centimeters",
    "mm": "millimeters",
    "millimeter": "millimeters",
    "millimeters": "millimeters",
}


def normalize_unit_name(unit: str) -> str:
    """Normalize short/long unit strings into EstiSketch unit identifiers."""
    key = unit.strip().lower()
    if key not in _UNIT_ALIASES:
        raise McpError(
            f"Unsupported unit {unit!r}. Expected one of: "
            "in, ft, feet_inches, mm, cm, m."
        )
    return _UNIT_ALIASES[key]


def to_inches(value: object, unit: str | None = None) -> float:
    """Convert a numeric scalar or measurement string into **inches**.

    Args:
        value: Numeric scalar or formatted string (e.g. ``"12' 6\\""``,
            ``"3.5 m"``, ``"3000 mm"``, ``"10 ft"``, ``"36 in"``).
        unit: Optional explicit unit name for bare scalars (``"in"``, ``"ft"``,
            ``"mm"``, ``"cm"``, ``"m"``). Defaults to inches.

    Returns:
        Scalar length in model inches.
    """
    if isinstance(value, bool):
        raise McpError("Expected numeric length or measurement string, got bool.")

    if isinstance(value, (int, float)):
        num = float(value)
        if not math.isfinite(num):
            raise McpError("Length must be finite.")
        if unit is None:
            return num
        norm = normalize_unit_name(unit)
        if norm == "inches":
            return num
        if norm == "feet_inches":
            return num * 12.0
        return float(unit_to_inches(num, norm))

    if isinstance(value, str):
        text = value.strip()
        if not text:
            raise McpError("Measurement string cannot be empty.")
        # Plain numeric string uses `unit` if provided, else inches.
        try:
            bare = float(text)
        except ValueError:
            bare = None
        if bare is not None:
            return to_inches(bare, unit=unit)

        try:
            parsed = MeasurementConverter.parse_measurement(text)
            if parsed is not None and math.isfinite(float(parsed)):
                return float(parsed)
        except ValueError:
            pass

        match = re.fullmatch(
            r"([+-]?(?:\d+(?:\.\d*)?|\.\d+))\s*([a-zA-Z_]+)",
            text,
        )
        if match:
            num_val = float(match.group(1))
            unit_suffix = match.group(2)
            return to_inches(num_val, unit=unit_suffix)

        raise McpError(f"Could not parse measurement value: {value!r}")

    raise McpError(f"Expected number or measurement string, got {type(value).__name__}.")


def to_point(raw: object, unit: str | None = None) -> tuple[float, float]:
    """Convert ``[x, y]`` or ``{"x": ..., "y": ...}`` into ``(x_in, y_in)``."""
    if isinstance(raw, (list, tuple)) and len(raw) == 2:
        return (to_inches(raw[0], unit=unit), to_inches(raw[1], unit=unit))
    if isinstance(raw, dict) and "x" in raw and "y" in raw:
        return (to_inches(raw["x"], unit=unit), to_inches(raw["y"], unit=unit))
    raise McpError("Point must be a 2-element [x, y] array or {'x': ..., 'y': ...} object.")


def iter_all_walls(canvas: object) -> list[Wall]:
    """Return every wall across ``wall_sets`` and ungrouped ``walls`` once."""
    seen: set[int] = set()
    result: list[Wall] = []
    for wall_set in getattr(canvas, "wall_sets", []) or []:
        for wall in wall_set:
            if id(wall) not in seen:
                seen.add(id(wall))
                result.append(wall)
    for wall in getattr(canvas, "walls", []) or []:
        if id(wall) not in seen:
            seen.add(id(wall))
            result.append(wall)
    return result


def resolve_layer_id(canvas: object, layer_id: str | None = None) -> str:
    """Resolve and validate the target ``layer_id`` on ``canvas``."""
    layers = list(getattr(canvas, "layers", []) or [])
    if layer_id:
        for layer in layers:
            if getattr(layer, "id", "") == layer_id:
                return layer_id
        raise McpError(f"Unknown layer_id: {layer_id!r}")

    active = str(getattr(canvas, "active_layer_id", "") or "")
    if active and any(getattr(layer, "id", "") == active for layer in layers):
        return active
    if layers:
        return str(getattr(layers[0], "id", "") or "")
    return ""


def assert_layer_unlocked(canvas: object, layer_id: str) -> None:
    """Raise ``McpError`` if ``layer_id`` belongs to a locked layer."""
    if not layer_id:
        return
    get_layer = getattr(canvas, "get_layer_by_id", None)
    layer = get_layer(layer_id) if callable(get_layer) else None
    if layer is None:
        for candidate in getattr(canvas, "layers", []) or []:
            if getattr(candidate, "id", "") == layer_id:
                layer = candidate
                break
    if layer is not None and bool(getattr(layer, "locked", False)):
        raise McpError(
            f"Layer '{getattr(layer, 'name', layer_id)}' ({layer_id}) is locked."
        )


def assert_object_unlocked(canvas: object, obj: object) -> None:
    """Raise ``McpError`` if ``obj`` or its owning layer is locked."""
    if bool(getattr(obj, "locked", False)):
        ident = getattr(obj, "identifier", "") or getattr(obj, "id", "")
        raise McpError(f"Object '{ident}' is locked.")
    assert_layer_unlocked(canvas, str(getattr(obj, "layer_id", "") or ""))


def _layer_level_map(canvas: object) -> dict[str, str]:
    """Return ``layer_id -> level_id`` mapping for ``canvas``."""
    return {
        str(getattr(layer, "id", "")): str(getattr(layer, "level_id", "") or "")
        for layer in getattr(canvas, "layers", []) or []
    }


def find_object_by_id(
    canvas: object,
    identifier: str,
) -> tuple[str, object, object | None] | None:
    """Find a project object by its ``identifier``.

    Returns:
        ``(object_type, obj_or_entry, parent_context)`` or ``None``.
        For doors and windows, ``obj_or_entry`` is the ``Door`` / ``Window``
        instance and ``parent_context`` is the ``(wall, obj, ratio)`` tuple.
    """
    for wall in iter_all_walls(canvas):
        if getattr(wall, "identifier", "") == identifier:
            return ("wall", wall, None)

    for wall, door, ratio in getattr(canvas, "doors", []) or []:
        if getattr(door, "identifier", "") == identifier:
            return ("door", door, (wall, door, ratio))

    for wall, window, ratio in getattr(canvas, "windows", []) or []:
        if getattr(window, "identifier", "") == identifier:
            return ("window", window, (wall, window, ratio))

    collection_map: tuple[tuple[str, str], ...] = (
        ("room", "rooms"),
        ("fixture", "fixtures"),
        ("column", "columns"),
        ("beam", "beams"),
        ("railing", "railings"),
        ("stair", "stairs"),
        ("floor_opening", "floor_openings"),
        ("roof", "roofs"),
        ("text", "texts"),
        ("dimension", "dimensions"),
        ("circle", "circles"),
        ("arc", "arcs"),
        ("dimension_chain", "dimension_chains"),
        ("leader_callout", "leader_callouts"),
    )
    for obj_type, attr_name in collection_map:
        for obj in getattr(canvas, attr_name, []) or []:
            if getattr(obj, "identifier", "") == identifier:
                return (obj_type, obj, None)

    for poly_set in getattr(canvas, "polyline_sets", []) or []:
        for poly in poly_set:
            if getattr(poly, "identifier", "") == identifier:
                return ("polyline", poly, None)
    for poly in getattr(canvas, "polylines", []) or []:
        if getattr(poly, "identifier", "") == identifier:
            return ("polyline", poly, None)

    return None


def serialize_object(
    canvas: object,
    obj_type: str,
    obj: object,
    parent_context: object | None = None,
) -> dict[str, object]:
    """Serialize any supported EstiSketch component to JSON-friendly fields."""
    layer_to_level = _layer_level_map(canvas)
    layer_id = str(getattr(obj, "layer_id", "") or "")
    level_id = layer_to_level.get(layer_id, "")

    if obj_type in ("door", "window") and isinstance(parent_context, tuple):
        wall_ref = parent_context[0]
        if not layer_id and wall_ref is not None:
            layer_id = str(getattr(wall_ref, "layer_id", "") or "")
            level_id = layer_to_level.get(layer_id, "")

    base: dict[str, object] = {
        "object_type": obj_type,
        "identifier": str(getattr(obj, "identifier", "") or ""),
        "layer_id": layer_id,
        "level_id": level_id,
        "visible": bool(getattr(obj, "visible", True)),
        "locked": bool(getattr(obj, "locked", False)),
        "custom_name": str(getattr(obj, "custom_name", "") or ""),
        "comment": str(getattr(obj, "comment", "") or ""),
    }
    if hasattr(obj, "unit_id"):
        base["unit_id"] = str(getattr(obj, "unit_id", "") or "")

    if obj_type == "wall" and isinstance(obj, Wall):
        dx = float(obj.end[0]) - float(obj.start[0])
        dy = float(obj.end[1]) - float(obj.start[1])
        length_in = math.hypot(dx, dy)
        base.update(
            {
                "start_in": [float(obj.start[0]), float(obj.start[1])],
                "end_in": [float(obj.end[0]), float(obj.end[1])],
                "length_in": round(length_in, 4),
                "length_display": format_length(length_in),
                "width_in": float(obj.width),
                "height_in": float(obj.height),
                "height_at_end_in": obj.height_at_end,
                "exterior_wall": bool(obj.exterior_wall),
                "wall_type": str(getattr(obj, "wall_type", "standard") or "standard"),
                "is_curved": bool(getattr(obj, "is_curved", False)),
                "stud_spacing_in": float(getattr(obj, "stud_spacing", 16.0)),
                "stud_size": str(getattr(obj, "stud_size", "2x4") or "2x4"),
            }
        )
    elif obj_type == "room":
        pts = [[float(p[0]), float(p[1])] for p in getattr(obj, "points", []) or []]
        base.update(
            {
                "name": str(getattr(obj, "name", "") or ""),
                "room_number": str(getattr(obj, "room_number", "") or ""),
                "room_type": str(getattr(obj, "room_type", "living") or "living"),
                "points_in": pts,
                "height_in": float(getattr(obj, "height", 96.0)),
                "floor_type": str(getattr(obj, "floor_type", "") or ""),
                "floor_finish": str(getattr(obj, "floor_type", "") or ""),
                "wall_finish": str(getattr(obj, "wall_finish", "") or ""),
                "is_slab": bool(getattr(obj, "is_slab", False)),
            }
        )
    elif obj_type == "door" and isinstance(obj, Door):
        wall_ref, _, ratio = parent_context if isinstance(parent_context, tuple) else (None, obj, 0.5)
        base.update(
            {
                "wall_id": str(getattr(wall_ref, "identifier", "") or ""),
                "position_ratio": float(ratio),
                "door_type": str(obj.door_type),
                "width_in": float(obj.width),
                "height_in": float(obj.height),
                "swing": str(obj.swing),
                "orientation": str(obj.orientation),
            }
        )
    elif obj_type == "window" and isinstance(obj, Window):
        wall_ref, _, ratio = parent_context if isinstance(parent_context, tuple) else (None, obj, 0.5)
        base.update(
            {
                "wall_id": str(getattr(wall_ref, "identifier", "") or ""),
                "position_ratio": float(ratio),
                "window_type": str(obj.window_type),
                "width_in": float(obj.width),
                "height_in": float(obj.height),
                "sill_height_in": float(getattr(obj, "sill_height", 36.0)),
            }
        )
    elif obj_type == "fixture":
        base.update(
            {
                "symbol_type": str(getattr(obj, "symbol_type", "")),
                "label": str(getattr(obj, "label", "")),
                "category": str(getattr(obj, "category", "")),
                "x_in": float(getattr(obj, "x", 0.0)),
                "y_in": float(getattr(obj, "y", 0.0)),
                "width_in": float(getattr(obj, "width", 0.0)),
                "depth_in": float(getattr(obj, "depth", 0.0)),
                "height_in": float(getattr(obj, "height", 0.0)),
                "elevation_in": float(getattr(obj, "elevation", 0.0)),
                "rotation_deg": float(getattr(obj, "rotation", 0.0)),
            }
        )
    elif obj_type == "column":
        base.update(
            {
                "x_in": float(getattr(obj, "x", 0.0)),
                "y_in": float(getattr(obj, "y", 0.0)),
                "shape": str(getattr(obj, "shape", "square")),
                "width_in": float(getattr(obj, "width", 5.5)),
                "depth_in": float(getattr(obj, "depth", 5.5)),
                "height_in": float(getattr(obj, "height", 96.0)),
                "base_elevation_in": float(getattr(obj, "base_elevation", 0.0)),
                "material": str(getattr(obj, "material", "wood")),
            }
        )
    elif obj_type in ("beam", "railing", "dimension"):
        s = getattr(obj, "start", (0.0, 0.0))
        e = getattr(obj, "end", (0.0, 0.0))
        base.update(
            {
                "start_in": [float(s[0]), float(s[1])],
                "end_in": [float(e[0]), float(e[1])],
            }
        )
        if obj_type == "beam":
            base.update(
                {
                    "width_in": float(getattr(obj, "width", 5.5)),
                    "depth_in": float(getattr(obj, "depth", 11.25)),
                    "elevation_in": float(getattr(obj, "elevation", 84.75)),
                    "beam_type": str(getattr(obj, "beam_type", "load_bearing")),
                    "material": str(getattr(obj, "material", "wood")),
                }
            )
        elif obj_type == "railing":
            base.update(
                {
                    "height_in": float(getattr(obj, "height", 36.0)),
                    "elevation_in": float(getattr(obj, "elevation", 0.0)),
                    "style": str(getattr(obj, "style", "baluster")),
                    "material": str(getattr(obj, "material", "wood")),
                }
            )
        else:
            base["offset_in"] = float(getattr(obj, "offset", 12.0))
    elif obj_type == "stair":
        sp = getattr(obj, "start_point", (0.0, 0.0))
        base.update(
            {
                "start_point_in": [float(sp[0]), float(sp[1])],
                "direction_angle_rad": float(getattr(obj, "direction_angle", 0.0)),
                "stair_type": str(getattr(obj, "stair_type", "straight")),
                "width_in": float(getattr(obj, "width", 36.0)),
                "total_rise_in": float(getattr(obj, "total_rise", 106.0)),
                "num_steps": int(getattr(obj, "num_steps", 14)),
                "tread_depth_in": float(getattr(obj, "tread_depth", 11.0)),
            }
        )
    elif obj_type == "floor_opening":
        base.update(
            {
                "points_in": [
                    [float(p[0]), float(p[1])] for p in getattr(obj, "points", []) or []
                ],
                "opening_type": str(getattr(obj, "opening_type", "opening")),
                "label": str(getattr(obj, "label", "")),
                "ceiling_only": bool(getattr(obj, "ceiling_only", False)),
            }
        )
    elif obj_type == "roof":
        base.update(
            {
                "pitch_rise": float(getattr(obj, "pitch_rise", 6)),
                "pitch_run": float(getattr(obj, "pitch_run", 12)),
                "overhang_in": float(getattr(obj, "overhang", 12.0)),
                "material": str(getattr(obj, "material", "asphalt_shingle")),
                "roof_type": str(getattr(obj, "roof_type", "")),
                "edge_count": len(getattr(obj, "edges", []) or []),
                "line_count": len(getattr(obj, "manual_lines", []) or []),
            }
        )
    elif obj_type == "text":
        base.update(
            {
                "x_in": float(getattr(obj, "x", 0.0)),
                "y_in": float(getattr(obj, "y", 0.0)),
                "content": str(getattr(obj, "content", "")),
                "font_size": float(getattr(obj, "font_size", 12.0)),
                "rotation_deg": float(getattr(obj, "rotation", 0.0)),
            }
        )

    return base


def _iter_typed_objects(
    canvas: object,
    object_type: str | None = None,
) -> Iterable[tuple[str, object, object | None]]:
    """Yield ``(object_type, obj, parent_context)`` pairs across the canvas."""
    want = object_type.strip().lower() if object_type else None
    if want in (None, "wall"):
        for wall in iter_all_walls(canvas):
            yield ("wall", wall, None)
    if want in (None, "room"):
        for room in getattr(canvas, "rooms", []) or []:
            yield ("room", room, None)
    if want in (None, "door"):
        for entry in getattr(canvas, "doors", []) or []:
            yield ("door", entry[1], entry)
    if want in (None, "window"):
        for entry in getattr(canvas, "windows", []) or []:
            yield ("window", entry[1], entry)
    if want in (None, "fixture"):
        for item in getattr(canvas, "fixtures", []) or []:
            yield ("fixture", item, None)
    if want in (None, "column"):
        for item in getattr(canvas, "columns", []) or []:
            yield ("column", item, None)
    if want in (None, "beam"):
        for item in getattr(canvas, "beams", []) or []:
            yield ("beam", item, None)
    if want in (None, "railing"):
        for item in getattr(canvas, "railings", []) or []:
            yield ("railing", item, None)
    if want in (None, "stair"):
        for item in getattr(canvas, "stairs", []) or []:
            yield ("stair", item, None)
    if want in (None, "floor_opening"):
        for item in getattr(canvas, "floor_openings", []) or []:
            yield ("floor_opening", item, None)
    if want in (None, "roof"):
        for item in getattr(canvas, "roofs", []) or []:
            yield ("roof", item, None)
    if want in (None, "text"):
        for item in getattr(canvas, "texts", []) or []:
            yield ("text", item, None)
    if want in (None, "dimension"):
        for item in getattr(canvas, "dimensions", []) or []:
            yield ("dimension", item, None)


def _build_project_info_payload(session: McpSession) -> dict[str, object]:
    """Build a snapshot dict describing project structure, levels, and layers."""
    canvas = session.canvas
    walls = iter_all_walls(canvas)
    levels = [
        {
            "id": str(getattr(lvl, "id", "")),
            "name": str(getattr(lvl, "name", "")),
            "elevation_in": float(getattr(lvl, "elevation", 0.0)),
        }
        for lvl in getattr(canvas, "levels", []) or []
    ]
    layers = [
        {
            "id": str(getattr(layer, "id", "")),
            "name": str(getattr(layer, "name", "")),
            "level_id": str(getattr(layer, "level_id", "")),
            "visible": bool(getattr(layer, "visible", True)),
            "locked": bool(getattr(layer, "locked", False)),
            "opacity": float(getattr(layer, "opacity", 1.0)),
        }
        for layer in getattr(canvas, "layers", []) or []
    ]
    units = [
        {
            "id": str(getattr(u, "id", "")),
            "name": str(getattr(u, "name", "")),
            "linked": bool(getattr(u, "linked", False)),
            "linked_source_id": str(getattr(u, "linked_source_id", "")),
        }
        for u in getattr(canvas, "building_units", []) or []
    ]
    return {
        "project_path": session.get_current_project_path(),
        "unit_system": get_unit_system(),
        "active_level_id": str(getattr(canvas, "active_level_id", "") or ""),
        "active_layer_id": str(getattr(canvas, "active_layer_id", "") or ""),
        "north_angle_deg": float(getattr(canvas, "north_angle", 0.0) or 0.0),
        "levels": levels,
        "layers": layers,
        "building_units": units,
        "counts": {
            "walls": len(walls),
            "rooms": len(getattr(canvas, "rooms", []) or []),
            "doors": len(getattr(canvas, "doors", []) or []),
            "windows": len(getattr(canvas, "windows", []) or []),
            "fixtures": len(getattr(canvas, "fixtures", []) or []),
            "columns": len(getattr(canvas, "columns", []) or []),
            "beams": len(getattr(canvas, "beams", []) or []),
            "railings": len(getattr(canvas, "railings", []) or []),
            "stairs": len(getattr(canvas, "stairs", []) or []),
            "floor_openings": len(getattr(canvas, "floor_openings", []) or []),
            "roofs": len(getattr(canvas, "roofs", []) or []),
            "texts": len(getattr(canvas, "texts", []) or []),
            "dimensions": len(getattr(canvas, "dimensions", []) or []),
        },
        "history": {
            "undo_depth": len(getattr(canvas, "undo_stack", []) or []),
            "redo_depth": len(getattr(canvas, "redo_stack", []) or []),
        },
    }


def _build_project_summary_payload(
    session: McpSession,
    level_id: str | None = None,
) -> dict[str, object]:
    """Build a structured JSON project summary via ``compute_basic_project_summary``."""
    summary = compute_basic_project_summary(session.canvas, level_id=level_id)
    return {
        "unit_system": get_unit_system(),
        "totals": {
            "net_room_area_sqft": round(summary.total_room_net_sqft, 4),
            "net_room_area_display": format_area_sqft(summary.total_room_net_sqft),
            "gross_room_area_sqft": round(summary.total_room_gross_sqft, 4),
            "gross_room_area_display": format_area_sqft(summary.total_room_gross_sqft),
            "room_perimeter_ft": round(summary.total_room_perimeter_ft, 4),
            "room_perimeter_display": format_linear_ft(summary.total_room_perimeter_ft),
            "total_wall_lf": round(summary.total_wall_lf, 4),
            "total_wall_display": format_linear_ft(summary.total_wall_lf, imperial_suffix="LF"),
            "exterior_wall_lf": round(summary.exterior_wall_lf, 4),
            "interior_wall_lf": round(summary.interior_wall_lf, 4),
            "door_count": summary.door_count,
            "window_count": summary.window_count,
        },
        "levels": [
            {
                "level_id": item.level_id,
                "level_name": item.level_name,
                "room_count": item.room_count,
                "total_room_net_sqft": round(item.total_room_net_sqft, 4),
                "wall_count": item.wall_count,
                "total_wall_lf": round(item.total_wall_lf, 4),
                "door_count": item.door_count,
                "window_count": item.window_count,
            }
            for item in summary.levels
        ],
        "rooms": [
            {
                "identifier": room.identifier,
                "room_number": room.room_number,
                "name": room.name,
                "room_type": room.room_type,
                "level_id": room.level_id,
                "net_area_sqft": round(room.net_area_sqft, 4),
                "net_area_display": format_area_sqft(room.net_area_sqft),
                "gross_area_sqft": round(room.gross_area_sqft, 4),
                "perimeter_ft": round(room.perimeter_ft, 4),
                "is_slab": room.is_slab,
            }
            for room in summary.rooms
        ],
        "text_report": summary.format_text_report(),
    }


def _build_layout_checks_payload(session: McpSession) -> dict[str, object]:
    """Run headless architectural layout validation and return structured issues."""
    issues = validate_project_layout_detailed(session.canvas)
    return {
        "issue_count": len(issues),
        "issues": [
            {
                "category": issue.category,
                "severity": issue.severity,
                "message": issue.message,
                "level_id": issue.level_id,
                "location_in": (
                    [round(issue.location_in[0], 4), round(issue.location_in[1], 4)]
                    if issue.location_in is not None
                    else None
                ),
                "object_id": issue.object_id,
            }
            for issue in issues
        ],
    }


def build_mcp_server(
    session: McpSession,
    read_only: bool = False,
    executor: object | None = None,
    mcp_providers: Iterable[object] | None = None,
) -> McpServer:
    """Create and populate a complete ``McpServer`` bound to ``session``.

    Args:
        session: Bound ``McpSession`` wrapping either a live GUI window or
            ``HeadlessCanvas``.
        read_only: When ``True``, mutating tool invocations are rejected at
            dispatch time.
        executor: Optional thread-dispatch callback for GTK main-loop safety.
        mcp_providers: Optional iterable of plugin ``McpProviderSpec`` objects
            (or callables ``(server, session) -> None``) to extend the server.

    Returns:
        Configured ``McpServer`` ready to serve ``stdio`` or HTTP requests.
    """
    from .tools_edit import register_edit_tools

    server = McpServer(read_only=read_only, executor=executor)  # type: ignore[arg-type]

    def _get_project_info(_args: dict[str, object]) -> dict[str, object]:
        return _build_project_info_payload(session)

    server.register_tool(
        McpToolSpec(
            name="get_project_info",
            description=(
                "Inspect active EstiSketch project metadata, unit system, levels, "
                "layers, building units, object counts, and undo history depth."
            ),
            input_schema={"type": "object", "properties": {}},
            handler=_get_project_info,
            mutating=False,
            read_only_hint=True,
        )
    )

    def _get_project_summary(args: dict[str, object]) -> dict[str, object]:
        level_id = args.get("level_id")
        if level_id is not None and not isinstance(level_id, str):
            raise McpError("level_id must be a string.")
        return _build_project_summary_payload(session, level_id=level_id)

    server.register_tool(
        McpToolSpec(
            name="get_project_summary",
            description=(
                "Compute room areas, perimeters, exterior/interior wall linear "
                "footage, and door/window counts (optionally filtered by level_id)."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "level_id": {"type": "string", "description": "Optional level ID filter."},
                },
            },
            handler=_get_project_summary,
            mutating=False,
            read_only_hint=True,
        )
    )

    def _list_objects(args: dict[str, object]) -> dict[str, object]:
        canvas = session.canvas
        object_type = args.get("object_type")
        level_id = args.get("level_id")
        layer_id = args.get("layer_id")
        unit_id = args.get("unit_id")
        limit = int(args.get("limit", 250))  # type: ignore[arg-type]
        if limit <= 0:
            raise McpError("limit must be positive.")

        items: list[dict[str, object]] = []
        for otype, obj, parent_ctx in _iter_typed_objects(
            canvas,
            str(object_type) if isinstance(object_type, str) and object_type else None,
        ):
            payload = serialize_object(canvas, otype, obj, parent_ctx)
            if isinstance(layer_id, str) and layer_id and payload.get("layer_id") != layer_id:
                continue
            if isinstance(level_id, str) and level_id and payload.get("level_id") != level_id:
                continue
            if isinstance(unit_id, str) and unit_id and payload.get("unit_id") != unit_id:
                continue
            items.append(payload)
            if len(items) >= limit:
                break

        return {"count": len(items), "objects": items}

    server.register_tool(
        McpToolSpec(
            name="list_objects",
            description=(
                "List modeled objects filtered by object_type (wall, room, door, "
                "window, fixture, column, beam, railing, stair, floor_opening, "
                "roof, text, dimension), level_id, layer_id, or unit_id."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "object_type": {"type": "string"},
                    "level_id": {"type": "string"},
                    "layer_id": {"type": "string"},
                    "unit_id": {"type": "string"},
                    "limit": {"type": "integer", "default": 250},
                },
            },
            handler=_list_objects,
            mutating=False,
            read_only_hint=True,
        )
    )

    def _get_object(args: dict[str, object]) -> dict[str, object]:
        identifier = args.get("identifier")
        if not isinstance(identifier, str) or not identifier:
            raise McpError("identifier is required.")
        found = find_object_by_id(session.canvas, identifier)
        if found is None:
            raise McpError(f"Object not found: {identifier!r}")
        otype, obj, parent_ctx = found
        return serialize_object(session.canvas, otype, obj, parent_ctx)

    server.register_tool(
        McpToolSpec(
            name="get_object",
            description="Return full geometric and metadata details for a single identifier.",
            input_schema={
                "type": "object",
                "properties": {"identifier": {"type": "string"}},
                "required": ["identifier"],
            },
            handler=_get_object,
            mutating=False,
            read_only_hint=True,
        )
    )

    def _query_model(args: dict[str, object]) -> dict[str, object]:
        query = str(args.get("query", "") or "").strip().lower()
        object_type = args.get("object_type")
        level_id = args.get("level_id")
        layer_id = args.get("layer_id")
        limit = int(args.get("limit", 100))  # type: ignore[arg-type]
        if not query:
            raise McpError("query string cannot be empty.")

        tokens = [tok for tok in query.split() if tok]
        matches: list[dict[str, object]] = []
        for otype, obj, parent_ctx in _iter_typed_objects(
            session.canvas,
            str(object_type) if isinstance(object_type, str) and object_type else None,
        ):
            payload = serialize_object(session.canvas, otype, obj, parent_ctx)
            if isinstance(layer_id, str) and layer_id and payload.get("layer_id") != layer_id:
                continue
            if isinstance(level_id, str) and level_id and payload.get("level_id") != level_id:
                continue
            haystack = json.dumps(payload).lower()
            if all(tok in haystack for tok in tokens):
                matches.append(payload)
                if len(matches) >= limit:
                    break

        return {"query": query, "count": len(matches), "matches": matches}

    server.register_tool(
        McpToolSpec(
            name="query_model",
            description=(
                "Search walls, rooms, openings, fixtures, framing members, and "
                "annotations matching all whitespace-separated query keywords."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "query": {"type": "string"},
                    "object_type": {"type": "string"},
                    "level_id": {"type": "string"},
                    "layer_id": {"type": "string"},
                    "limit": {"type": "integer", "default": 100},
                },
                "required": ["query"],
            },
            handler=_query_model,
            mutating=False,
            read_only_hint=True,
        )
    )

    def _run_layout_checks(_args: dict[str, object]) -> dict[str, object]:
        return _build_layout_checks_payload(session)

    server.register_tool(
        McpToolSpec(
            name="run_layout_checks",
            description=(
                "Validate architectural layout (overlapping walls, floating openings, "
                "clearance issues, room loops) and return structured LayoutIssue items."
            ),
            input_schema={"type": "object", "properties": {}},
            handler=_run_layout_checks,
            mutating=False,
            read_only_hint=True,
        )
    )

    def _list_catalog_fixtures(args: dict[str, object]) -> dict[str, object]:
        category = str(args.get("category", "") or "").strip().lower()
        query = str(args.get("query", "") or "").strip().lower()
        matches: list[dict[str, object]] = []
        for sym, spec in FIXTURE_CATALOG.items():
            item_cat = str(spec.get("category", "")).lower()
            label = str(spec.get("label", ""))
            if category and item_cat != category:
                continue
            if query and query not in sym.lower() and query not in label.lower():
                continue
            matches.append(
                {
                    "symbol_type": sym,
                    "label": label,
                    "category": spec.get("category", ""),
                    "width_in": spec.get("width", 0.0),
                    "depth_in": spec.get("depth", 0.0),
                    "height_in": spec.get("height", 0.0),
                }
            )
        return {"count": len(matches), "fixtures": matches}

    server.register_tool(
        McpToolSpec(
            name="list_catalog_fixtures",
            description="Search the built-in fixture, cabinet, plumbing, and appliance catalog.",
            input_schema={
                "type": "object",
                "properties": {
                    "category": {"type": "string"},
                    "query": {"type": "string"},
                },
            },
            handler=_list_catalog_fixtures,
            mutating=False,
            read_only_hint=True,
        )
    )

    # Project file & session tools
    def _new_project(_args: dict[str, object]) -> dict[str, object]:
        return session.new_project()

    server.register_tool(
        McpToolSpec(
            name="new_project",
            description="Reset the active project workspace to an empty plan.",
            input_schema={"type": "object", "properties": {}},
            handler=_new_project,
            mutating=True,
            read_only_hint=False,
            destructive_hint=True,
        )
    )

    def _open_project(args: dict[str, object]) -> dict[str, object]:
        filepath = args.get("filepath")
        if not isinstance(filepath, str) or not filepath.strip():
            raise McpError("filepath is required.")
        return session.load_project_file(filepath)

    server.register_tool(
        McpToolSpec(
            name="open_project",
            description="Load an existing .esk or .xml EstiSketch project file.",
            input_schema={
                "type": "object",
                "properties": {"filepath": {"type": "string"}},
                "required": ["filepath"],
            },
            handler=_open_project,
            mutating=True,
            read_only_hint=False,
        )
    )

    def _save_project(args: dict[str, object]) -> dict[str, object]:
        filepath = args.get("filepath")
        if filepath is not None and not isinstance(filepath, str):
            raise McpError("filepath must be a string.")
        return session.save_project_file(filepath=filepath)

    server.register_tool(
        McpToolSpec(
            name="save_project",
            description="Save the current project to filepath (or active project_path).",
            input_schema={
                "type": "object",
                "properties": {"filepath": {"type": "string"}},
            },
            handler=_save_project,
            mutating=True,
            read_only_hint=False,
        )
    )

    def _add_level(args: dict[str, object]) -> dict[str, object]:
        name = args.get("name")
        elev_raw = args.get("elevation")
        unit = args.get("unit")
        elev_in = (
            to_inches(elev_raw, unit=str(unit) if isinstance(unit, str) else None)
            if elev_raw is not None
            else None
        )
        session.begin_mutation()
        level = session.canvas.add_level(
            name=str(name) if isinstance(name, str) and name else None,
            elevation=elev_in,
        )
        session.commit_mutation(save_undo=False)
        return {
            "id": level.id,
            "name": level.name,
            "elevation_in": float(level.elevation),
            "active_layer_id": getattr(session.canvas, "active_layer_id", ""),
        }

    server.register_tool(
        McpToolSpec(
            name="add_level",
            description="Create a new story level (with optional name and elevation).",
            input_schema={
                "type": "object",
                "properties": {
                    "name": {"type": "string"},
                    "elevation": {"type": ["number", "string"]},
                    "unit": {"type": "string"},
                },
            },
            handler=_add_level,
            mutating=True,
            read_only_hint=False,
        )
    )

    def _set_active_level(args: dict[str, object]) -> dict[str, object]:
        level_id = args.get("level_id")
        if not isinstance(level_id, str) or not level_id:
            raise McpError("level_id is required.")
        canvas = session.canvas
        levels = list(getattr(canvas, "levels", []) or [])
        if not any(getattr(lvl, "id", "") == level_id for lvl in levels):
            raise McpError(f"Unknown level_id: {level_id!r}")
        canvas.active_level_id = level_id
        for layer in getattr(canvas, "layers", []) or []:
            if getattr(layer, "level_id", "") == level_id:
                canvas.active_layer_id = layer.id
                break
        session.commit_mutation(save_undo=False)
        return {
            "active_level_id": canvas.active_level_id,
            "active_layer_id": getattr(canvas, "active_layer_id", ""),
        }

    server.register_tool(
        McpToolSpec(
            name="set_active_level",
            description="Switch active_level_id and focus a matching layer.",
            input_schema={
                "type": "object",
                "properties": {"level_id": {"type": "string"}},
                "required": ["level_id"],
            },
            handler=_set_active_level,
            mutating=True,
            read_only_hint=False,
        )
    )

    def _add_layer(args: dict[str, object]) -> dict[str, object]:
        name = args.get("name")
        level_id = args.get("level_id")
        session.begin_mutation()
        layer = session.canvas.add_layer(
            name=str(name) if isinstance(name, str) and name else None,
            level_id=str(level_id) if isinstance(level_id, str) and level_id else None,
        )
        session.commit_mutation(save_undo=False)
        return {
            "id": layer.id,
            "name": layer.name,
            "level_id": layer.level_id,
            "visible": layer.visible,
            "locked": layer.locked,
        }

    server.register_tool(
        McpToolSpec(
            name="add_layer",
            description="Add a drawing layer on the target or active level.",
            input_schema={
                "type": "object",
                "properties": {
                    "name": {"type": "string"},
                    "level_id": {"type": "string"},
                },
            },
            handler=_add_layer,
            mutating=True,
            read_only_hint=False,
        )
    )

    def _set_layer_properties(args: dict[str, object]) -> dict[str, object]:
        layer_id = args.get("layer_id")
        if not isinstance(layer_id, str) or not layer_id:
            raise McpError("layer_id is required.")
        canvas = session.canvas
        layer = canvas.get_layer_by_id(layer_id)
        if layer is None:
            raise McpError(f"Unknown layer_id: {layer_id!r}")
        session.begin_mutation()
        if isinstance(args.get("name"), str):
            layer.name = str(args["name"])
        if isinstance(args.get("visible"), bool):
            layer.visible = bool(args["visible"])
        if isinstance(args.get("locked"), bool):
            layer.locked = bool(args["locked"])
        if isinstance(args.get("opacity"), (int, float)):
            layer.opacity = max(0.0, min(1.0, float(args["opacity"])))
        if args.get("active") is True:
            canvas.active_layer_id = layer.id
        session.commit_mutation(save_undo=True)
        return {
            "id": layer.id,
            "name": layer.name,
            "visible": layer.visible,
            "locked": layer.locked,
            "opacity": layer.opacity,
            "active_layer_id": getattr(canvas, "active_layer_id", ""),
        }

    server.register_tool(
        McpToolSpec(
            name="set_layer_properties",
            description="Update layer name, visibility, lock state, opacity, or active status.",
            input_schema={
                "type": "object",
                "properties": {
                    "layer_id": {"type": "string"},
                    "name": {"type": "string"},
                    "visible": {"type": "boolean"},
                    "locked": {"type": "boolean"},
                    "opacity": {"type": "number"},
                    "active": {"type": "boolean"},
                },
                "required": ["layer_id"],
            },
            handler=_set_layer_properties,
            mutating=True,
            read_only_hint=False,
        )
    )

    def _set_unit_system(args: dict[str, object]) -> dict[str, object]:
        raw = args.get("unit_system")
        if not isinstance(raw, str) or raw not in UNIT_SYSTEMS:
            raise McpError(f"unit_system must be one of: {', '.join(UNIT_SYSTEMS)}")
        set_unit_system(raw)
        cfg = getattr(session.canvas, "config", None)
        if isinstance(cfg, dict):
            cfg["UNIT_SYSTEM"] = raw
        session.commit_mutation(save_undo=False)
        return {"unit_system": get_unit_system()}

    server.register_tool(
        McpToolSpec(
            name="set_unit_system",
            description="Switch active display unit system (feet_inches, meters, centimeters, millimeters).",
            input_schema={
                "type": "object",
                "properties": {
                    "unit_system": {"type": "string", "enum": list(UNIT_SYSTEMS)},
                },
                "required": ["unit_system"],
            },
            handler=_set_unit_system,
            mutating=True,
            read_only_hint=False,
        )
    )

    def _undo(_args: dict[str, object]) -> dict[str, object]:
        canvas = session.canvas
        before = len(getattr(canvas, "undo_stack", []) or [])
        canvas.undo()
        after = len(getattr(canvas, "undo_stack", []) or [])
        session.commit_mutation(save_undo=False)
        return {
            "undone": after < before,
            "undo_depth": after,
            "redo_depth": len(getattr(canvas, "redo_stack", []) or []),
        }

    server.register_tool(
        McpToolSpec(
            name="undo",
            description="Undo the last project change on the canvas history stack.",
            input_schema={"type": "object", "properties": {}},
            handler=_undo,
            mutating=True,
            read_only_hint=False,
        )
    )

    def _redo(_args: dict[str, object]) -> dict[str, object]:
        canvas = session.canvas
        before = len(getattr(canvas, "redo_stack", []) or [])
        canvas.redo()
        after = len(getattr(canvas, "redo_stack", []) or [])
        session.commit_mutation(save_undo=False)
        return {
            "redone": after < before,
            "undo_depth": len(getattr(canvas, "undo_stack", []) or []),
            "redo_depth": after,
        }

    server.register_tool(
        McpToolSpec(
            name="redo",
            description="Redo the most recently undone project change.",
            input_schema={"type": "object", "properties": {}},
            handler=_redo,
            mutating=True,
            read_only_hint=False,
        )
    )

    # Register read-only MCP resources
    server.register_resource(
        McpResourceSpec(
            uri="estisketch://project/summary",
            name="Project Summary",
            description="Areas, wall linear lengths, opening counts, and level breakdown.",
            mime_type="application/json",
            reader=lambda _uri: (
                "application/json",
                json.dumps(_build_project_summary_payload(session), indent=2),
            ),
        )
    )
    server.register_resource(
        McpResourceSpec(
            uri="estisketch://project/objects",
            name="Project Objects",
            description="Serialized walls, rooms, openings, fixtures, framing, and annotations.",
            mime_type="application/json",
            reader=lambda _uri: (
                "application/json",
                json.dumps(_list_objects({"limit": 1000}), indent=2),
            ),
        )
    )
    server.register_resource(
        McpResourceSpec(
            uri="estisketch://project/layout-checks",
            name="Layout Checks",
            description="Architectural validation warnings and errors.",
            mime_type="application/json",
            reader=lambda _uri: (
                "application/json",
                json.dumps(_build_layout_checks_payload(session), indent=2),
            ),
        )
    )
    server.register_resource(
        McpResourceSpec(
            uri="estisketch://catalog/fixtures",
            name="Fixture Catalog",
            description="Built-in cabinetry, bathroom, kitchen, and equipment catalog.",
            mime_type="application/json",
            reader=lambda _uri: (
                "application/json",
                json.dumps(_list_catalog_fixtures({}), indent=2),
            ),
        )
    )

    register_edit_tools(server, session)
    if mcp_providers is not None:
        ordered = sorted(
            list(mcp_providers),
            key=lambda item: (
                -int(getattr(item, "priority", 0) or 0),
                str(getattr(item, "provider_id", "")),
            ),
        )
        for provider in ordered:
            provider_id = str(getattr(provider, "provider_id", provider))
            register_fn = getattr(provider, "register_mcp", None)
            if register_fn is None and callable(provider):
                register_fn = provider
            if not callable(register_fn):
                continue
            try:
                register_fn(server, session)
            except Exception as exc:  # noqa: BLE001 - isolate third-party plugins
                warnings.warn(
                    f"MCP provider '{provider_id}' failed to register: {exc}",
                    UserWarning,
                    stacklevel=2,
                )
    return server
