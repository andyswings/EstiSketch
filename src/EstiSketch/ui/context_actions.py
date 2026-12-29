"""Headless resolver for 2D Contextual Action Bar actions.

This module intentionally avoids ``gi``, ``Gtk``, and ``cairo`` imports so
contextual action discovery can be unit-tested headlessly and reused across
the Contextual Action Bar, Properties Dock quick actions, and the future
``Ctrl+K`` Command Palette.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
import math
from typing import Literal

from ..fixtures_catalog import resolve_fixture_surface, snap_fixture_to_walls
from ..geometry.columns import get_constraints_for_column
from ..geometry.room_holes import sync_stair_holes
from ..geometry.wall_merge import can_merge_walls
from ..measurement_utils import is_metric, major_unit_inches

ActionStyle = Literal["default", "suggested", "destructive"]


@dataclass(frozen=True)
class ContextActionSpec:
    """Declarative specification for one contextual canvas action."""

    action_id: str
    label: str
    tooltip: str
    category: str
    callback: Callable[[], None]
    style: ActionStyle = "default"
    enabled: bool = True
    active: bool = False
    is_toggle: bool = False
    separator_before: bool = False
    shortcut: str = ""


@dataclass(frozen=True)
class ContextBarState:
    """Current badge label and ordered actions for the Contextual Action Bar."""

    badge: str
    actions: tuple[ContextActionSpec, ...] = ()

    @property
    def visible(self) -> bool:
        """Return True when the bar has at least one contextual action to show."""
        return bool(self.actions)


def _call_if_present(target: object, method_name: str, *args: object) -> None:
    """Invoke ``target.<method_name>(*args)`` when present and callable."""
    fn = getattr(target, method_name, None)
    if callable(fn):
        fn(*args)


def _notify_mutation(canvas: object, *, emit_selection: bool = False) -> None:
    """Save undo state, emit mutation signals, and queue a canvas redraw."""
    _call_if_present(canvas, "save_state")
    emit_fn = getattr(canvas, "emit", None)
    if callable(emit_fn):
        if emit_selection:
            emit_fn("selection-changed", getattr(canvas, "selected_items", []))
        emit_fn("content-changed")
    _call_if_present(canvas, "queue_draw")


def _is_locked(canvas: object, obj: object) -> bool:
    """Return True when ``obj`` resides on a locked layer according to ``canvas``."""
    checker = getattr(canvas, "is_object_on_locked_layer", None)
    if callable(checker):
        return bool(checker(obj))
    return False


def _filter_ungrouped(
    canvas: object,
    selected_items: Sequence[dict[str, object]],
) -> dict[str, list[dict[str, object]]]:
    """Bucket ungrouped selected items by selection ``type``."""
    is_grouped = getattr(canvas, "is_selection_item_in_group", None)
    buckets: dict[str, list[dict[str, object]]] = {}
    for item in selected_items:
        if callable(is_grouped) and is_grouped(item):
            continue
        item_type = str(item.get("type", ""))
        if item_type:
            buckets.setdefault(item_type, []).append(item)
    return buckets


def _distinct_selected_ids(
    canvas: object,
    selected_items: Sequence[dict[str, object]],
) -> set[str]:
    """Collect unique object identifiers represented in ``selected_items``."""
    extractor = getattr(canvas, "extract_selection_object", None)
    distinct: set[str] = set()
    for item in selected_items:
        extracted = extractor(item) if callable(extractor) else None
        if isinstance(extracted, tuple) and len(extracted) >= 2:
            ident = getattr(extracted[1], "identifier", "")
            if ident:
                distinct.add(str(ident))
    return distinct


def _resolve_active_shed_roof(
    selected_roofs: Sequence[dict[str, object]],
    selected_roof_lines: Sequence[dict[str, object]],
) -> object | None:
    """Return the selected shed roof object, if any."""
    if selected_roofs:
        cand = selected_roofs[0].get("object")
        if getattr(cand, "roof_type", "") == "shed":
            return cand
    if selected_roof_lines:
        cand = selected_roof_lines[0].get("roof")
        if cand is not None and getattr(cand, "roof_type", "") == "shed":
            return cand
    return None


def _walls_span_multiple_sets(
    canvas: object,
    selected_walls: Sequence[dict[str, object]],
) -> bool:
    """Return True when ``selected_walls`` belong to at least two distinct wall sets."""
    wall_sets = getattr(canvas, "wall_sets", None) or ()
    found_sets: set[int] = set()
    for item in selected_walls:
        wall = item.get("object")
        for idx, ws in enumerate(wall_sets):
            if wall in ws:
                found_sets.add(idx)
                break
        if len(found_sets) >= 2:
            return True
    return False


def _any_wall_in_multi_wall_set(
    canvas: object,
    selected_walls: Sequence[dict[str, object]],
) -> bool:
    """Return True when any selected wall belongs to a wall set with two or more walls."""
    wall_sets = getattr(canvas, "wall_sets", None) or ()
    for item in selected_walls:
        wall = item.get("object")
        for ws in wall_sets:
            if wall in ws and len(ws) >= 2:
                return True
    return False


def _any_wall_off_major_unit(selected_walls: Sequence[dict[str, object]]) -> bool:
    """Return True when any selected wall length is not an exact whole major unit."""
    major_step = major_unit_inches()
    if major_step <= 0.0:
        return False
    for item in selected_walls:
        wall = item.get("object")
        start = getattr(wall, "start", None)
        end = getattr(wall, "end", None)
        if start is None or end is None:
            continue
        length = math.hypot(float(end[0]) - float(start[0]), float(end[1]) - float(start[1]))
        nearest_major = max(major_step, round(length / major_step) * major_step)
        if abs(length - nearest_major) > 1e-4:
            return True
    return False


def _format_count(count: int, singular: str, plural: str | None = None) -> str:
    """Format a count and noun with singular/plural agreement."""
    if count == 1:
        return singular
    return f"{count} {plural if plural is not None else singular + 's'}"


def _build_selection_badge(
    sel_groups: Sequence[object],
    buckets: dict[str, list[dict[str, object]]],
    distinct_count: int,
) -> str:
    """Build a concise human-readable label summarizing the active canvas selection."""
    if len(sel_groups) == 1 and not buckets:
        grp = sel_groups[0]
        g_name = str(
            getattr(grp, "custom_name", "") or getattr(grp, "name", "") or ""
        ).strip()
        return f"Group: {g_name}" if g_name else "Group"
    if len(sel_groups) > 1 and not buckets:
        return f"{len(sel_groups)} Groups"

    cols = buckets.get("column", [])
    doors = buckets.get("door", [])
    windows = buckets.get("window", [])
    if len(cols) == 2 and (len(doors) == 1 or len(windows) == 1) and distinct_count == 3:
        opening_lbl = "Door" if len(doors) == 1 else "Window"
        return f"2 Columns + {opening_lbl}"

    labels = {
        "wall": ("Wall", "Walls"),
        "room": ("Room", "Rooms"),
        "door": ("Door", "Doors"),
        "window": ("Window", "Windows"),
        "column": ("Column", "Columns"),
        "beam": ("Beam", "Beams"),
        "railing": ("Railing", "Railings"),
        "fixture": ("Fixture", "Fixtures"),
        "dimension": ("Dimension", "Dimensions"),
        "roof": ("Roof", "Roofs"),
        "roof_line": ("Roof Line", "Roof Lines"),
        "stair": ("Stair", "Stairs"),
        "floor_opening": ("Floor Opening", "Floor Openings"),
        "text": ("Text", "Texts"),
        "polyline": ("Polyline", "Polylines"),
        "circle": ("Circle", "Circles"),
        "arc": ("Arc", "Arcs"),
    }
    present = [(k, len(v)) for k, v in buckets.items() if v]
    if len(present) == 1 and not sel_groups:
        kind, count = present[0]
        if kind in labels:
            singular, plural = labels[kind]
            return _format_count(count, singular, plural)
        return _format_count(count, kind.replace("_", " ").title())
    if distinct_count >= 2:
        return f"{distinct_count} Objects"
    return "Selection"


def _resolve_blueprint_actions(tool_mode: str, canvas: object) -> ContextBarState | None:
    """Return contextual actions for active blueprint calibration/alignment tools."""
    if tool_mode == "straighten_blueprint":
        return ContextBarState(
            badge="Straighten Blueprint",
            actions=(
                ContextActionSpec(
                    action_id="blueprint.apply_straighten",
                    label="Apply Straighten",
                    tooltip="Apply perspective straightening to the blueprint underlay",
                    category="Blueprint",
                    style="suggested",
                    shortcut="Enter",
                    callback=lambda: _call_if_present(canvas, "apply_straighten"),
                ),
                ContextActionSpec(
                    action_id="blueprint.cancel",
                    label="Cancel",
                    tooltip="Cancel blueprint straightening",
                    category="Blueprint",
                    shortcut="Esc",
                    callback=lambda: _call_if_present(canvas, "cancel_blueprint_tool"),
                ),
            ),
        )
    if tool_mode == "calibrate_blueprint":
        return ContextBarState(
            badge="Calibrate Blueprint",
            actions=(
                ContextActionSpec(
                    action_id="blueprint.cancel",
                    label="Cancel",
                    tooltip="Cancel blueprint calibration",
                    category="Blueprint",
                    shortcut="Esc",
                    callback=lambda: _call_if_present(canvas, "cancel_blueprint_tool"),
                ),
            ),
        )
    if tool_mode == "move_blueprint":
        return ContextBarState(
            badge="Move Blueprint",
            actions=(
                ContextActionSpec(
                    action_id="blueprint.done_move",
                    label="Done",
                    tooltip="Finish repositioning the blueprint underlay",
                    category="Blueprint",
                    shortcut="Esc",
                    callback=lambda: _call_if_present(canvas, "cancel_blueprint_tool"),
                ),
            ),
        )
    return None


def _resolve_draw_roof_polygon_actions(canvas: object) -> ContextBarState:
    """Return contextual actions while drawing a polygon or rectangular roof footprint."""
    shape = str(getattr(canvas, "roof_polygon_draw_shape", "polygon") or "polygon").lower()
    style = str(getattr(canvas, "roof_polygon_default_style", "gable") or "gable").lower()
    pts = list(getattr(canvas, "current_roof_polygon_points", None) or ())
    rect_start = getattr(canvas, "roof_polygon_rect_start", None)
    badge = "Draw Roof Rectangle" if shape == "rectangle" else "Draw Roof Polygon"

    actions: list[ContextActionSpec] = [
        ContextActionSpec(
            action_id="roof_poly.shape_polygon",
            label="Polygon",
            tooltip="Click corner-by-corner to draw any roof polygon shape",
            category="Roof",
            active=(shape == "polygon"),
            is_toggle=True,
            callback=lambda: _call_if_present(
                canvas, "set_roof_polygon_draw_shape", "polygon"
            ),
        ),
        ContextActionSpec(
            action_id="roof_poly.shape_rectangle",
            label="Rectangle",
            tooltip="Click two opposite corners to draw a rectangular roof footprint",
            category="Roof",
            active=(shape == "rectangle"),
            is_toggle=True,
            callback=lambda: _call_if_present(
                canvas, "set_roof_polygon_draw_shape", "rectangle"
            ),
        ),
        ContextActionSpec(
            action_id="roof_poly.style_gable",
            label="Gable",
            tooltip="Initialize newly drawn roof edges as a Gable roof",
            category="Roof",
            active=(style == "gable"),
            is_toggle=True,
            separator_before=True,
            callback=lambda: _call_if_present(
                canvas, "set_roof_polygon_default_style", "gable"
            ),
        ),
        ContextActionSpec(
            action_id="roof_poly.style_hip",
            label="Hip",
            tooltip="Initialize newly drawn roof edges as a Hip roof",
            category="Roof",
            active=(style == "hip"),
            is_toggle=True,
            callback=lambda: _call_if_present(
                canvas, "set_roof_polygon_default_style", "hip"
            ),
        ),
        ContextActionSpec(
            action_id="roof_poly.style_shed",
            label="Shed",
            tooltip="Initialize newly drawn roof edges as a single-pitch Shed roof",
            category="Roof",
            active=(style == "shed"),
            is_toggle=True,
            callback=lambda: _call_if_present(
                canvas, "set_roof_polygon_default_style", "shed"
            ),
        ),
    ]

    if pts or rect_start is not None:
        if shape == "polygon":
            actions.append(
                ContextActionSpec(
                    action_id="roof_poly.undo_point",
                    label="Undo Point",
                    tooltip="Remove the last placed corner",
                    category="Roof",
                    shortcut="Backspace",
                    separator_before=True,
                    callback=lambda: _call_if_present(canvas, "undo_last_roof_polygon_vertex"),
                )
            )
            actions.append(
                ContextActionSpec(
                    action_id="roof_poly.close",
                    label="Close Roof",
                    tooltip="Close the polygon and generate the roof",
                    category="Roof",
                    shortcut="Enter",
                    style="suggested",
                    enabled=len(pts) >= 3,
                    callback=lambda: _call_if_present(canvas, "finalize_roof_polygon"),
                )
            )
        actions.append(
            ContextActionSpec(
                action_id="roof_poly.cancel",
                label="Cancel",
                tooltip="Cancel the in-progress roof polygon",
                category="Roof",
                shortcut="Esc",
                style="destructive",
                separator_before=(shape == "rectangle"),
                callback=lambda: _call_if_present(canvas, "cancel_roof_polygon_drawing"),
            )
        )

    return ContextBarState(badge=badge, actions=tuple(actions))


def _resolve_design_roof_actions(
    canvas: object,
    buckets: dict[str, list[dict[str, object]]],
) -> ContextBarState:
    """Return contextual roof-design actions whenever ``design_roof`` mode is active."""
    selected_walls = buckets.get("wall", [])
    selected_rooms = buckets.get("room", [])
    selected_roofs = buckets.get("roof", [])
    selected_roof_lines = buckets.get("roof_line", [])

    get_markings = getattr(canvas, "get_walls_marked_for_roof", None)
    markings = get_markings() if callable(get_markings) else {}
    markings_count = len(markings) if isinstance(markings, dict) else 0
    badge = f"Design Roof · {markings_count} marked" if markings_count else "Design Roof"

    has_walls = bool(selected_walls)
    wall_objs = [w["object"] for w in selected_walls]

    actions: list[ContextActionSpec] = [
        ContextActionSpec(
            action_id="roof.mark_eave",
            label="Mark Eave",
            tooltip="Mark selected walls as roof eave edges (select walls first)",
            category="Roof",
            enabled=has_walls,
            callback=lambda objs=wall_objs: _call_if_present(
                canvas, "mark_walls_as_eave", objs
            ),
        ),
        ContextActionSpec(
            action_id="roof.mark_gable",
            label="Mark Gable",
            tooltip="Mark selected walls as roof gable edges (select walls first)",
            category="Roof",
            enabled=has_walls,
            callback=lambda objs=wall_objs: _call_if_present(
                canvas, "mark_walls_as_gable", objs
            ),
        ),
        ContextActionSpec(
            action_id="roof.mark_tie_in",
            label="Mark Tie-In",
            tooltip="Mark selected walls as roof tie-in edges (select walls first)",
            category="Roof",
            enabled=has_walls,
            callback=lambda objs=wall_objs: _call_if_present(
                canvas, "mark_walls_as_tie_in", objs
            ),
        ),
    ]

    if selected_rooms:
        room_obj = selected_rooms[0]["object"]
        actions.append(
            ContextActionSpec(
                action_id="roof.shed_from_room",
                label="Shed Roof from Floor",
                tooltip="Generate a shed roof over the selected room or porch floor",
                category="Roof",
                style="suggested",
                separator_before=True,
                callback=lambda r=room_obj: _call_if_present(
                    canvas, "generate_shed_roof_from_room", r
                ),
            )
        )

    active_shed = _resolve_active_shed_roof(selected_roofs, selected_roof_lines)
    if active_shed is not None:
        actions.append(
            ContextActionSpec(
                action_id="roof.rotate_shed",
                label="Rotate Slope",
                tooltip="Rotate shed roof slope direction",
                category="Roof",
                separator_before=not selected_rooms,
                callback=lambda r=active_shed: _call_if_present(
                    canvas, "rotate_shed_roof_direction", r
                ),
            )
        )
        actions.append(
            ContextActionSpec(
                action_id="roof.flip_shed",
                label="Flip Slope",
                tooltip="Flip shed roof slope to the opposite direction",
                category="Roof",
                callback=lambda r=active_shed: _call_if_present(
                    canvas, "flip_shed_roof_direction", r
                ),
            )
        )

    if markings_count > 0:
        actions.append(
            ContextActionSpec(
                action_id="roof.generate",
                label=f"Generate Roof ({markings_count})",
                tooltip="Generate roof geometry from all marked wall edges",
                category="Roof",
                style="suggested",
                separator_before=True,
                callback=lambda: _call_if_present(canvas, "generate_roof_from_marked_walls"),
            )
        )
        actions.append(
            ContextActionSpec(
                action_id="roof.clear_markings",
                label="Clear",
                tooltip="Clear all roof eave, gable, and tie-in wall markings",
                category="Roof",
                style="destructive",
                callback=lambda: _call_if_present(canvas, "clear_roof_markings"),
            )
        )

    return ContextBarState(badge=badge, actions=tuple(actions))


def _resolve_draw_wall_actions(canvas: object) -> ContextBarState:
    """Return contextual actions while actively drawing a wall chain."""
    has_current_wall = getattr(canvas, "current_wall", None) is not None
    has_placed_wall = bool(getattr(canvas, "walls", None))
    curve_active = bool(getattr(canvas, "wall_curve_mode", False))

    return ContextBarState(
        badge="Draw Wall",
        actions=(
            ContextActionSpec(
                action_id="wall_draw.exact_length",
                label="Exact Length...",
                tooltip="Enter an exact length for the current wall segment",
                category="Walls",
                shortcut="Enter",
                enabled=has_current_wall,
                callback=lambda: _call_if_present(canvas, "enter_wall_length"),
            ),
            ContextActionSpec(
                action_id="wall_draw.curve_mode",
                label="Curved Wall",
                tooltip="Convert the just-placed wall segment to a 3-point curved wall",
                category="Walls",
                shortcut="Shift+C",
                enabled=has_placed_wall,
                active=curve_active,
                is_toggle=True,
                callback=lambda: _call_if_present(canvas, "toggle_wall_curve_mode"),
            ),
            ContextActionSpec(
                action_id="wall_draw.finish",
                label="Finish",
                tooltip="Finish the current wall chain",
                category="Walls",
                shortcut="Esc",
                separator_before=True,
                callback=lambda: _call_if_present(canvas, "finish_wall_chain"),
            ),
        ),
    )


def _rotate_fixtures(canvas: object, selected_fixtures: Sequence[dict[str, object]], delta: float) -> None:
    """Rotate unlocked selected fixtures by ``delta`` degrees."""
    for item in selected_fixtures:
        fx = item["object"]
        if not _is_locked(canvas, fx):
            fx.rotation = (float(fx.rotation) + delta) % 360.0
    _notify_mutation(canvas, emit_selection=True)


def _snap_fixtures_to_wall(canvas: object, selected_fixtures: Sequence[dict[str, object]]) -> None:
    """Snap unlocked selected fixtures flush to the nearest visible wall."""
    get_walls = getattr(canvas, "_get_visible_walls", None)
    walls = get_walls() if callable(get_walls) else []
    rooms = getattr(canvas, "rooms", [])
    for item in selected_fixtures:
        fx = item["object"]
        if not _is_locked(canvas, fx):
            sx, sy, rot, _ = snap_fixture_to_walls(
                fx.x,
                fx.y,
                fx.width,
                fx.depth,
                walls,
                snap_dist=36.0,
                current_rotation=fx.rotation,
                symbol_type=fx.symbol_type,
            )
            fx.x, fx.y, fx.rotation = sx, sy, rot
            resolve_fixture_surface(fx, rooms)
    _notify_mutation(canvas, emit_selection=True)


def _rotate_columns(canvas: object, selected_columns: Sequence[dict[str, object]], delta: float) -> None:
    """Rotate unlocked selected columns by ``delta`` degrees."""
    for item in selected_columns:
        col = item["object"]
        if not _is_locked(canvas, col):
            col.rotation = (float(col.rotation) + delta) % 360.0
    _notify_mutation(canvas, emit_selection=True)


def _toggle_stair_cutout_rail(
    canvas: object,
    selected_stairs: Sequence[dict[str, object]],
    enable: bool,
) -> None:
    """Toggle upper-floor cutout guardrail state on unlocked selected stairs."""
    for item in selected_stairs:
        st = item["object"]
        if not _is_locked(canvas, st):
            st.has_opening_railing = enable
    sync_stair_holes(canvas)
    _notify_mutation(canvas, emit_selection=True)


def _toggle_floor_opening_rail(
    canvas: object,
    selected_openings: Sequence[dict[str, object]],
    enable: bool,
) -> None:
    """Toggle guardrail state on unlocked non-ceiling floor openings."""
    for item in selected_openings:
        op = item["object"]
        if not _is_locked(canvas, op):
            op.has_railing = enable
    sync_stair_holes(canvas)
    _notify_mutation(canvas, emit_selection=True)


def _append_group_actions(
    canvas: object,
    actions: list[ContextActionSpec],
    sel_groups: Sequence[object],
) -> None:
    """Append rotate, scale, lock, and ungroup actions for selected object groups."""
    if not sel_groups:
        return
    if len(sel_groups) == 1:
        grp = sel_groups[0]
        locked = bool(getattr(grp, "locked", False))
        actions.extend(
            (
                ContextActionSpec(
                    action_id="group.rotate_ccw",
                    label="↺ 90°",
                    tooltip="Rotate group 90° counter-clockwise",
                    category="Group",
                    callback=lambda g=grp: _call_if_present(canvas, "rotate_group", g, -90.0),
                ),
                ContextActionSpec(
                    action_id="group.rotate_cw",
                    label="↻ 90°",
                    tooltip="Rotate group 90° clockwise",
                    category="Group",
                    callback=lambda g=grp: _call_if_present(canvas, "rotate_group", g, 90.0),
                ),
                ContextActionSpec(
                    action_id="group.rotate_custom",
                    label="Angle...",
                    tooltip="Rotate group by a custom angle",
                    category="Group",
                    callback=lambda g=grp: _call_if_present(
                        canvas, "show_rotate_group_dialog", g
                    ),
                ),
                ContextActionSpec(
                    action_id="group.scale",
                    label="Scale...",
                    tooltip="Scale group by percentage",
                    category="Group",
                    callback=lambda g=grp: _call_if_present(
                        canvas, "show_scale_group_dialog", g
                    ),
                ),
                ContextActionSpec(
                    action_id="group.toggle_lock",
                    label="Unlock" if locked else "Lock",
                    tooltip="Unlock this group" if locked else "Lock this group",
                    category="Group",
                    callback=lambda g=grp, target=not locked: _call_if_present(
                        canvas, "set_group_locked", g, target
                    ),
                ),
            )
        )
    actions.append(
        ContextActionSpec(
            action_id="group.ungroup",
            label="Ungroup",
            tooltip="Ungroup selected objects",
            category="Group",
            shortcut="Ctrl+Shift+G",
            callback=lambda: _call_if_present(canvas, "ungroup_selected"),
        )
    )


def _append_wall_actions(
    canvas: object,
    actions: list[ContextActionSpec],
    selected_walls: Sequence[dict[str, object]],
) -> None:
    """Append contextual modeling actions for selected walls."""
    if not selected_walls:
        return
    if len(selected_walls) == 1:
        actions.append(
            ContextActionSpec(
                action_id="wall.split",
                label="Split Wall",
                tooltip="Split the selected wall into two segments at its midpoint",
                category="Walls",
                callback=lambda: _call_if_present(canvas, "split_wall", None),
            )
        )
    if len(selected_walls) == 2 and can_merge_walls(
        selected_walls[0]["object"], selected_walls[1]["object"]
    ):
        actions.append(
            ContextActionSpec(
                action_id="wall.merge",
                label="Merge Walls",
                tooltip="Merge two collinear, touching walls into a single wall",
                category="Walls",
                style="suggested",
                callback=lambda: _call_if_present(canvas, "merge_selected_walls", None),
            )
        )
    if len(selected_walls) >= 2 and _walls_span_multiple_sets(canvas, selected_walls):
        actions.append(
            ContextActionSpec(
                action_id="wall.join",
                label="Join Walls",
                tooltip="Join selected wall chains into one connected wall set",
                category="Walls",
                callback=lambda: _call_if_present(canvas, "join_selected_walls", None),
            )
        )
    if _any_wall_in_multi_wall_set(canvas, selected_walls):
        actions.append(
            ContextActionSpec(
                action_id="wall.separate",
                label="Separate",
                tooltip="Detach selected walls into standalone wall sets",
                category="Walls",
                callback=lambda: _call_if_present(canvas, "separate_walls", None),
            )
        )
    if _any_wall_off_major_unit(selected_walls) and callable(
        getattr(canvas, "snap_selected_walls_to_nearest_foot", None)
    ):
        snap_lbl = "Snap to Nearest m" if is_metric() else "Snap to Nearest Ft"
        actions.append(
            ContextActionSpec(
                action_id="wall.snap_major",
                label=snap_lbl,
                tooltip="Snap selected wall lengths to the nearest whole unit",
                category="Walls",
                callback=lambda: _call_if_present(
                    canvas, "snap_selected_walls_to_nearest_foot", None
                ),
            )
        )
    if any(not getattr(w["object"], "is_curved", False) for w in selected_walls):
        wall_items = list(selected_walls)
        actions.append(
            ContextActionSpec(
                action_id="wall.to_curved",
                label="Curve",
                tooltip="Convert straight wall(s) to curved arc wall(s)",
                category="Walls",
                callback=lambda items=wall_items: _call_if_present(
                    canvas, "convert_walls_to_curved", items, None
                ),
            )
        )
    if any(getattr(w["object"], "is_curved", False) for w in selected_walls):
        wall_items = list(selected_walls)
        actions.append(
            ContextActionSpec(
                action_id="wall.to_straight",
                label="Straighten",
                tooltip="Convert curved wall(s) back to straight wall(s)",
                category="Walls",
                callback=lambda items=wall_items: _call_if_present(
                    canvas, "convert_walls_to_straight", items, None
                ),
            )
        )


def resolve_context_actions(
    canvas: object,
    on_activate_tool: Callable[[str], None] | None = None,
) -> ContextBarState:
    """Resolve the active Contextual Action Bar badge and action list for ``canvas``.

    Args:
        canvas: Host ``CanvasArea`` (or headless test stub) exposing tool and selection state.
        on_activate_tool: Optional callback that activates a tool mode through the host toolbar
            so toggle buttons stay synchronized.

    Returns:
        A :class:`ContextBarState` describing the badge label and ordered actions. When
        ``actions`` is empty, callers should hide the contextual bar.
    """
    tool_mode = str(getattr(canvas, "tool_mode", "") or "")
    selected_items = list(getattr(canvas, "selected_items", None) or ())

    bp_state = _resolve_blueprint_actions(tool_mode, canvas)
    if bp_state is not None:
        return bp_state

    buckets = _filter_ungrouped(canvas, selected_items)

    if tool_mode == "draw_roof_polygon":
        return _resolve_draw_roof_polygon_actions(canvas)

    if tool_mode == "design_roof":
        return _resolve_design_roof_actions(canvas, buckets)

    if tool_mode == "draw_walls" and bool(getattr(canvas, "drawing_wall", False)):
        return _resolve_draw_wall_actions(canvas)

    if tool_mode == "draw_rooms" and bool(getattr(canvas, "current_room_points", None)):
        pts = getattr(canvas, "current_room_points", ()) or ()
        return ContextBarState(
            badge="Draw Room",
            actions=(
                ContextActionSpec(
                    action_id="room_draw.finish",
                    label="Finish Room",
                    tooltip="Close and create the room polygon",
                    category="Rooms",
                    enabled=(len(pts) >= 3),
                    callback=lambda: _call_if_present(canvas, "finalize_room"),
                ),
            ),
        )

    if tool_mode == "add_polyline" and bool(getattr(canvas, "drawing_polyline", False)):
        return ContextBarState(
            badge="Polyline",
            actions=(
                ContextActionSpec(
                    action_id="polyline_draw.hint",
                    label="Finish (Dbl-Click)",
                    tooltip="Double-click to finalize polyline or type a length + Enter",
                    category="Annotations",
                    enabled=False,
                    callback=lambda: None,
                ),
            ),
        )

    if tool_mode == "add_beam" and bool(getattr(canvas, "drawing_beam", False)):
        return ContextBarState(
            badge="Draw Beam",
            actions=(
                ContextActionSpec(
                    action_id="beam_draw.cancel",
                    label="Cancel",
                    tooltip="Cancel beam placement (Esc)",
                    category="Structure",
                    shortcut="Esc",
                    callback=lambda: _call_if_present(canvas, "_reset_beam_interaction_state"),
                ),
            ),
        )

    if tool_mode == "add_railing" and bool(getattr(canvas, "drawing_railing", False)):
        return ContextBarState(
            badge="Draw Railing",
            actions=(
                ContextActionSpec(
                    action_id="railing_draw.finish",
                    label="Finish Run",
                    tooltip="Finish the railing run (Esc)",
                    category="Structure",
                    shortcut="Esc",
                    callback=lambda: _call_if_present(canvas, "_finish_railing_chain"),
                ),
            ),
        )

    if tool_mode in ("add_dimension", "add_radial_dimension") and not selected_items:
        radial_mode = str(getattr(canvas, "radial_dim_mode", "radial") or "radial")

        def _activate_linear() -> None:
            if callable(on_activate_tool):
                on_activate_tool("add_dimension")
            else:
                _call_if_present(canvas, "set_tool_mode", "add_dimension")

        def _activate_radial(mode: str) -> None:
            _call_if_present(canvas, "set_radial_dim_mode", mode)
            if callable(on_activate_tool):
                on_activate_tool("add_radial_dimension")

        return ContextBarState(
            badge="Dimension",
            actions=(
                ContextActionSpec(
                    action_id="dim.mode.linear",
                    label="Linear",
                    tooltip="Linear distance dimension (M)",
                    category="Dimensions",
                    is_toggle=True,
                    active=(tool_mode == "add_dimension"),
                    callback=_activate_linear,
                ),
                ContextActionSpec(
                    action_id="dim.mode.radial",
                    label="Radius (R)",
                    tooltip="Radial dimension on circle, arc, or curved wall (Shift+D)",
                    category="Dimensions",
                    is_toggle=True,
                    active=(tool_mode == "add_radial_dimension" and radial_mode == "radial"),
                    callback=lambda: _activate_radial("radial"),
                ),
                ContextActionSpec(
                    action_id="dim.mode.diameter",
                    label="Diameter (\u00d8)",
                    tooltip="Diameter dimension across circle, arc, or curved wall",
                    category="Dimensions",
                    is_toggle=True,
                    active=(tool_mode == "add_radial_dimension" and radial_mode == "diameter"),
                    callback=lambda: _activate_radial("diameter"),
                ),
            ),
        )

    if tool_mode == "add_text" and not selected_items:
        from ..geometry.text_styles import load_text_styles

        active_style = str(getattr(canvas, "active_text_style_id", "") or "")
        presets = load_text_styles()[:5]
        return ContextBarState(
            badge="Text Style",
            actions=tuple(
                ContextActionSpec(
                    action_id=f"text.style.{p.style_id}",
                    label=p.name,
                    tooltip=f"Use '{p.name}' ({p.font_family} {p.font_size:g}pt)",
                    category="Text",
                    is_toggle=True,
                    active=(active_style == p.style_id),
                    callback=lambda sid=p.style_id: _call_if_present(
                        canvas, "apply_text_style_to_selection", sid
                    ),
                )
                for p in presets
            ),
        )

    if not selected_items:
        return ContextBarState(badge="", actions=())

    get_sel_groups = getattr(canvas, "get_selected_groups", None)
    sel_groups = list(get_sel_groups()) if callable(get_sel_groups) else []
    distinct_ids = _distinct_selected_ids(canvas, selected_items)

    selected_walls = buckets.get("wall", [])
    selected_rooms = buckets.get("room", [])
    selected_columns = buckets.get("column", [])
    selected_doors = buckets.get("door", [])
    selected_windows = buckets.get("window", [])
    selected_beams = buckets.get("beam", [])
    selected_railings = buckets.get("railing", [])
    selected_fixtures = buckets.get("fixture", [])
    selected_dimensions = buckets.get("dimension", [])
    selected_roofs = buckets.get("roof", [])
    selected_roof_lines = buckets.get("roof_line", [])
    selected_roof_edges = buckets.get("roof_edge", [])
    selected_roof_vertices = buckets.get("roof_vertex", [])
    selected_stairs = buckets.get("stair", [])
    selected_openings = [
        it
        for it in buckets.get("floor_opening", [])
        if not getattr(it["object"], "ceiling_only", False)
    ]

    actions: list[ContextActionSpec] = []

    _append_group_actions(canvas, actions, sel_groups)

    if len(selected_columns) == 2 and (len(selected_doors) == 1 or len(selected_windows) == 1):
        anchor_item = selected_doors[0] if selected_doors else selected_windows[0]
        anchor_entry = anchor_item.get("object")
        anchor_obj = (
            anchor_entry[1]
            if isinstance(anchor_entry, tuple) and len(anchor_entry) >= 2
            else anchor_entry
        )
        anchor_id = str(getattr(anchor_obj, "identifier", "") or "")
        if anchor_id and callable(getattr(canvas, "center_selected_columns_on_door", None)):
            anchor_lbl = "Door" if selected_doors else "Window"
            col0 = selected_columns[0]["object"]
            col1 = selected_columns[1]["object"]
            actions.append(
                ContextActionSpec(
                    action_id="column.center_on_opening",
                    label=f"Center Columns on {anchor_lbl}",
                    tooltip=(
                        f"Symmetrically link and center both columns on the selected "
                        f"{anchor_lbl.lower()}"
                    ),
                    category="Columns",
                    style="suggested",
                    callback=lambda aid=anchor_id, c0=col0, c1=col1: _call_if_present(
                        canvas, "center_selected_columns_on_door", aid, c0, c1
                    ),
                )
            )

    _append_wall_actions(canvas, actions, selected_walls)

    if selected_rooms:
        if callable(getattr(canvas, "open_column_array_for_edge", None)):
            def _activate_column_array() -> None:
                if on_activate_tool is not None:
                    on_activate_tool("add_column_array")
                else:
                    _call_if_present(canvas, "set_tool_mode", "add_column_array")

            actions.append(
                ContextActionSpec(
                    action_id="room.columns_along_edge",
                    label="Columns Along Edge",
                    tooltip="Click a room edge to place evenly spaced columns",
                    category="Rooms",
                    shortcut="Shift+E",
                    callback=_activate_column_array,
                )
            )
        if callable(getattr(canvas, "generate_shed_roof_from_room", None)):
            room_obj = selected_rooms[0]["object"]
            actions.append(
                ContextActionSpec(
                    action_id="room.shed_roof",
                    label="Shed Roof from Floor",
                    tooltip="Generate a shed roof over the selected room or porch floor",
                    category="Rooms",
                    callback=lambda r=room_obj: _call_if_present(
                        canvas, "generate_shed_roof_from_room", r
                    ),
                )
            )

    if selected_columns:
        sel_col_ids = {
            str(getattr(it["object"], "identifier", ""))
            for it in selected_columns
            if getattr(it["object"], "identifier", "")
        }
        if any(get_constraints_for_column(canvas, cid) for cid in sel_col_ids):
            actions.append(
                ContextActionSpec(
                    action_id="column.remove_symmetry",
                    label="Remove Symmetry",
                    tooltip="Unlink symmetry constraint from the selected column(s)",
                    category="Columns",
                    callback=lambda ids=sel_col_ids: _call_if_present(
                        canvas, "remove_column_constraints_for", ids
                    ),
                )
            )
        col_items = list(selected_columns)
        actions.append(
            ContextActionSpec(
                action_id="column.rotate_cw",
                label="Rotate 90°",
                tooltip="Rotate selected column(s) 90° clockwise",
                category="Columns",
                callback=lambda items=col_items: _rotate_columns(canvas, items, 90.0),
            )
        )

    if selected_beams:
        if callable(getattr(canvas, "flip_selected_beam_cantilevers", None)):
            actions.append(
                ContextActionSpec(
                    action_id="beam.flip_cantilevers",
                    label="Flip Cantilevers",
                    tooltip="Flip beam cantilever overhangs / ends",
                    category="Beams",
                    callback=lambda: _call_if_present(canvas, "flip_selected_beam_cantilevers"),
                )
            )
        if callable(getattr(canvas, "align_selected_beams_to_ceiling", None)):
            actions.append(
                ContextActionSpec(
                    action_id="beam.flush_ceiling",
                    label="Flush to Ceiling",
                    tooltip="Align selected beam(s) flush with the ceiling",
                    category="Beams",
                    callback=lambda: _call_if_present(canvas, "align_selected_beams_to_ceiling"),
                )
            )

    if selected_railings and callable(getattr(canvas, "flip_selected_railings", None)):
        actions.append(
            ContextActionSpec(
                action_id="railing.flip_ends",
                label="Flip Ends",
                tooltip="Flip railing start/end post configuration",
                category="Railings",
                callback=lambda: _call_if_present(canvas, "flip_selected_railings"),
            )
        )

    if selected_fixtures:
        fx_items = list(selected_fixtures)
        actions.extend(
            (
                ContextActionSpec(
                    action_id="fixture.rotate_ccw",
                    label="↺ 90°",
                    tooltip="Rotate selected fixture(s) 90° counter-clockwise",
                    category="Fixtures",
                    callback=lambda items=fx_items: _rotate_fixtures(canvas, items, -90.0),
                ),
                ContextActionSpec(
                    action_id="fixture.rotate_cw",
                    label="↻ 90°",
                    tooltip="Rotate selected fixture(s) 90° clockwise",
                    category="Fixtures",
                    callback=lambda items=fx_items: _rotate_fixtures(canvas, items, 90.0),
                ),
                ContextActionSpec(
                    action_id="fixture.snap_wall",
                    label="Snap to Wall",
                    tooltip="Snap selected fixture(s) flush to the nearest wall",
                    category="Fixtures",
                    callback=lambda items=fx_items: _snap_fixtures_to_wall(canvas, items),
                ),
            )
        )

    if selected_doors:
        door_items = list(selected_doors)
        actions.extend(
            (
                ContextActionSpec(
                    action_id="door.flip_orientation",
                    label="Flip In/Out",
                    tooltip="Toggle selected door(s) between inswing and outswing",
                    category="Doors",
                    callback=lambda items=door_items: _call_if_present(
                        canvas, "toggle_door_orientation", items, None
                    ),
                ),
                ContextActionSpec(
                    action_id="door.flip_swing",
                    label="Flip Swing",
                    tooltip="Toggle door hinge swing between left and right",
                    category="Doors",
                    callback=lambda items=door_items: _call_if_present(
                        canvas, "toggle_door_swing", items, None
                    ),
                ),
            )
        )

    if selected_dimensions:
        dim_items = list(selected_dimensions)
        has_linear = any(
            str(getattr(it["object"], "dimension_type", "linear") or "linear") == "linear"
            for it in dim_items
        )
        has_radial = any(
            str(getattr(it["object"], "dimension_type", "linear") or "linear")
            in ("radial", "diameter")
            for it in dim_items
        )
        if has_linear:
            actions.append(
                ContextActionSpec(
                    action_id="dimension.mirror_offset",
                    label="Mirror Offset",
                    tooltip="Flip selected dimension line to the opposite side",
                    category="Dimensions",
                    callback=lambda items=dim_items: _call_if_present(
                        canvas, "mirror_dimension_offset", items, None
                    ),
                )
            )
        if has_radial:
            actions.append(
                ContextActionSpec(
                    action_id="dimension.toggle_radial_diameter",
                    label="R / \u00d8",
                    tooltip="Flip selected radial dimension between Radius and Diameter",
                    category="Dimensions",
                    callback=lambda items=dim_items: _call_if_present(
                        canvas, "toggle_dimension_radial_diameter", items
                    ),
                )
            )
        all_assoc = all(bool(getattr(it["object"], "associative", False)) for it in dim_items)
        actions.append(
            ContextActionSpec(
                action_id="dimension.toggle_associative",
                label="Associative",
                tooltip="Auto-update dimension when its linked wall, circle, or arc moves",
                category="Dimensions",
                is_toggle=True,
                active=all_assoc,
                callback=lambda items=dim_items: _call_if_present(
                    canvas, "toggle_dimension_associative", items
                ),
            )
        )

    selected_texts = buckets.get("text", [])
    if selected_texts:
        from ..geometry.text_styles import load_text_styles

        first_sid = str(getattr(selected_texts[0]["object"], "style_id", "") or "")
        for p in load_text_styles()[:5]:
            actions.append(
                ContextActionSpec(
                    action_id=f"text.style.{p.style_id}",
                    label=p.name,
                    tooltip=f"Apply '{p.name}' text style to selection",
                    category="Text",
                    is_toggle=True,
                    active=(first_sid == p.style_id),
                    callback=lambda sid=p.style_id: _call_if_present(
                        canvas, "apply_text_style_to_selection", sid
                    ),
                )
            )

    if selected_roofs or selected_roof_lines:
        active_shed = _resolve_active_shed_roof(selected_roofs, selected_roof_lines)
        if active_shed is not None:
            actions.extend(
                (
                    ContextActionSpec(
                        action_id="roof.rotate_shed",
                        label="Rotate Slope",
                        tooltip="Rotate shed roof slope direction",
                        category="Roof",
                        callback=lambda r=active_shed: _call_if_present(
                            canvas, "rotate_shed_roof_direction", r
                        ),
                    ),
                    ContextActionSpec(
                        action_id="roof.flip_shed",
                        label="Flip Slope",
                        tooltip="Flip shed roof slope to the opposite direction",
                        category="Roof",
                        callback=lambda r=active_shed: _call_if_present(
                            canvas, "flip_shed_roof_direction", r
                        ),
                    ),
                )
            )
        target_roof = (
            selected_roofs[0]["object"]
            if selected_roofs
            else selected_roof_lines[0].get("roof")
        )
        if target_roof is not None and not getattr(target_roof, "is_polygon_roof", False):
            if callable(getattr(canvas, "convert_roof_to_polygon", None)):
                actions.append(
                    ContextActionSpec(
                        action_id="roof.convert_to_polygon",
                        label="Convert to Editable Polygon",
                        tooltip="Detach this roof from walls so corners and edges can be edited freely",
                        category="Roof",
                        callback=lambda r=target_roof: _call_if_present(
                            canvas, "convert_roof_to_polygon", r
                        ),
                    )
                )
        if target_roof is not None and callable(getattr(canvas, "solve_active_roof", None)):
            actions.append(
                ContextActionSpec(
                    action_id="roof.solve",
                    label="Solve Roof",
                    tooltip="Solve and clean up roof line topology",
                    category="Roof",
                    callback=lambda r=target_roof: _call_if_present(
                        canvas, "solve_active_roof", r
                    ),
                )
            )

    if selected_roof_edges and not selected_roofs and not selected_roof_lines:
        r_obj, e_idx = selected_roof_edges[0]["object"]
        cur_edges = getattr(r_obj, "edges", [])
        cur_etype = cur_edges[e_idx].edge_type if 0 <= e_idx < len(cur_edges) else "eave"
        edge_actions: list[ContextActionSpec] = [
            ContextActionSpec(
                action_id="roof_edge.eave",
                label="Eave",
                tooltip="Set selected roof bearing edge to Eave",
                category="Roof",
                active=(cur_etype == "eave"),
                is_toggle=True,
                callback=lambda r=r_obj, idx=e_idx: _call_if_present(
                    canvas, "set_polygon_roof_edge_type", r, idx, "eave"
                ),
            ),
            ContextActionSpec(
                action_id="roof_edge.gable",
                label="Gable",
                tooltip="Set selected roof bearing edge to Gable",
                category="Roof",
                active=(cur_etype == "gable"),
                is_toggle=True,
                callback=lambda r=r_obj, idx=e_idx: _call_if_present(
                    canvas, "set_polygon_roof_edge_type", r, idx, "gable"
                ),
            ),
            ContextActionSpec(
                action_id="roof_edge.tie_in",
                label="Tie-In",
                tooltip="Set selected roof bearing edge to Tie-In (0\" overhang default)",
                category="Roof",
                active=(cur_etype == "tie_in"),
                is_toggle=True,
                callback=lambda r=r_obj, idx=e_idx: _call_if_present(
                    canvas, "set_polygon_roof_edge_type", r, idx, "tie_in"
                ),
            ),
            ContextActionSpec(
                action_id="roof_edge.insert_vertex",
                label="Insert Vertex",
                tooltip="Split this bearing edge by inserting a corner vertex at its midpoint",
                category="Roof",
                separator_before=True,
                callback=lambda r=r_obj, idx=e_idx: _call_if_present(
                    canvas, "insert_polygon_roof_vertex", r, idx
                ),
            ),
        ]
        if getattr(r_obj, "roof_type", "") == "shed":
            edge_actions.extend((
                ContextActionSpec(
                    action_id="roof.rotate_shed",
                    label="Rotate Slope",
                    tooltip="Rotate shed roof slope direction",
                    category="Roof",
                    callback=lambda r=r_obj: _call_if_present(
                        canvas, "rotate_shed_roof_direction", r
                    ),
                ),
                ContextActionSpec(
                    action_id="roof.flip_shed",
                    label="Flip Slope",
                    tooltip="Flip shed roof slope to the opposite direction",
                    category="Roof",
                    callback=lambda r=r_obj: _call_if_present(
                        canvas, "flip_shed_roof_direction", r
                    ),
                ),
            ))
        badge_lbl = f"Roof Edge #{e_idx + 1} · {cur_etype.replace('_', '-').title()}"
        return ContextBarState(badge=badge_lbl, actions=tuple(edge_actions))

    if selected_roof_vertices and not selected_roofs and not selected_roof_lines:
        r_obj, v_idx = selected_roof_vertices[0]["object"]
        can_del = len(getattr(r_obj, "footprint_points", [])) > 3
        return ContextBarState(
            badge=f"Roof Corner #{v_idx + 1}",
            actions=(
                ContextActionSpec(
                    action_id="roof_vertex.delete",
                    label="Delete Corner",
                    tooltip="Remove this corner vertex from the roof polygon",
                    category="Roof",
                    style="destructive",
                    enabled=can_del,
                    callback=lambda r=r_obj, idx=v_idx: _call_if_present(
                        canvas, "delete_polygon_roof_vertex", r, idx
                    ),
                ),
            ),
        )

    if selected_stairs:
        any_disabled = any(
            not getattr(it["object"], "has_opening_railing", False) for it in selected_stairs
        )
        stair_items = list(selected_stairs)
        actions.append(
            ContextActionSpec(
                action_id="stair.toggle_cutout_rail",
                label=(
                    "Enable Cutout Guardrail"
                    if any_disabled
                    else "Disable Cutout Guardrail"
                ),
                tooltip="Toggle guardrail around the upper-floor stair cutout",
                category="Stairs",
                callback=lambda items=stair_items, en=any_disabled: _toggle_stair_cutout_rail(
                    canvas, items, en
                ),
            )
        )

    if selected_openings:
        any_disabled = any(
            not getattr(it["object"], "has_railing", False) for it in selected_openings
        )
        op_items = list(selected_openings)
        actions.append(
            ContextActionSpec(
                action_id="opening.toggle_rail",
                label="Enable Guardrail" if any_disabled else "Disable Guardrail",
                tooltip="Toggle guardrail around the selected floor opening",
                category="Floor Openings",
                callback=lambda items=op_items, en=any_disabled: _toggle_floor_opening_rail(
                    canvas, items, en
                ),
            )
        )

    already_exact_group = len(sel_groups) == 1 and (
        set(getattr(sel_groups[0], "member_ids", ())) == distinct_ids
    )
    if len(distinct_ids) >= 2 and not already_exact_group:
        actions.append(
            ContextActionSpec(
                action_id="group.create",
                label="Group",
                tooltip="Group selected objects together",
                category="Group",
                shortcut="Ctrl+G",
                separator_before=bool(actions),
                callback=lambda: _call_if_present(canvas, "group_selected"),
            )
        )

    from ..geometry.constraints import (
        index_canvas_objects,
        is_object_sizable,
        selected_constrainable_ids,
    )

    constrain_ids = selected_constrainable_ids(selected_items)
    if len(constrain_ids) >= 2:
        obj_index = index_canvas_objects(canvas)
        sizable_count = sum(
            1
            for cid in constrain_ids
            if cid in obj_index and is_object_sizable(obj_index[cid][0], obj_index[cid][1])
        )
        constraint_specs: list[tuple[str, str, str, str]] = [
            (
                "constraint.align_x",
                "Align X",
                "Add a parametric rule keeping selected objects vertically aligned on X",
                "align_x",
            ),
            (
                "constraint.align_y",
                "Align Y",
                "Add a parametric rule keeping selected objects horizontally aligned on Y",
                "align_y",
            ),
        ]
        if len(constrain_ids) == 2:
            constraint_specs.append(
                (
                    "constraint.fixed_distance",
                    "Lock Distance",
                    "Lock the current center-to-center distance between these two objects",
                    "fixed_distance",
                )
            )
        if len(constrain_ids) >= 3:
            constraint_specs.extend((
                (
                    "constraint.equal_spacing_x",
                    "Equal Space X",
                    "Keep selected objects evenly spaced horizontally",
                    "equal_spacing_x",
                ),
                (
                    "constraint.equal_spacing_y",
                    "Equal Space Y",
                    "Keep selected objects evenly spaced vertically",
                    "equal_spacing_y",
                ),
            ))
        if sizable_count >= 2:
            constraint_specs.append(
                (
                    "constraint.equal_size",
                    "Match Size",
                    "Keep selected objects matched to the same width/depth",
                    "equal_size",
                )
            )
        for idx, (action_id, label, tooltip, rule_key) in enumerate(constraint_specs):
            actions.append(
                ContextActionSpec(
                    action_id=action_id,
                    label=label,
                    tooltip=tooltip,
                    category="Constraints",
                    separator_before=(idx == 0 and bool(actions)),
                    callback=lambda r=rule_key: _call_if_present(
                        canvas, "add_parametric_constraint_for_selection", r
                    ),
                )
            )

    if not actions:
        return ContextBarState(badge="", actions=())

    badge = _build_selection_badge(sel_groups, buckets, len(distinct_ids))
    return ContextBarState(badge=badge, actions=tuple(actions))


def resolve_context_menu_actions(
    canvas: object,
    *,
    exclude_ids: frozenset[str] = frozenset(),
    categories: frozenset[str] | None = None,
) -> tuple[ContextActionSpec, ...]:
    """Return enabled contextual actions suitable for right-click context menus.

    Bridges the shared :func:`resolve_context_actions` registry so right-click
    popovers stay synchronized with the Contextual Action Bar,
    ``ObjectQuickActionsBar``, and ``Ctrl+K`` Command Palette.
    """
    state = resolve_context_actions(canvas)
    out: list[ContextActionSpec] = []
    for spec in state.actions:
        if not spec.enabled or spec.action_id in exclude_ids:
            continue
        if categories is not None and spec.category not in categories:
            continue
        out.append(spec)
    return tuple(out)
