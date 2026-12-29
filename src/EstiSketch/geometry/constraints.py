"""Headless general parametric rules and multi-object constraint solver.

All coordinates, dimensions, and distances are in **inches** (2D Y-down model space).
This module contains no ``gi``, ``Gtk``, ``cairo``, or ``bpy`` imports so it can be
unit-tested headlessly under standard ``pytest``.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
import math
from typing import Protocol

from ..components import ParametricConstraint

Point = tuple[float, float]

CONSTRAINT_RULE_TYPES: tuple[tuple[str, str], ...] = (
    ("align_x", "Align X (Vertical)"),
    ("align_y", "Align Y (Horizontal)"),
    ("equal_spacing_x", "Equal Spacing (Horizontal)"),
    ("equal_spacing_y", "Equal Spacing (Vertical)"),
    ("fixed_distance", "Lock Distance"),
    ("equal_size", "Match Size"),
)

_RULE_TYPE_LABELS: dict[str, str] = dict(CONSTRAINT_RULE_TYPES)
_VALID_RULE_TYPES: frozenset[str] = frozenset(_RULE_TYPE_LABELS.keys())
_CONSTRAINABLE_KINDS: frozenset[str] = frozenset(
    ("fixture", "column", "beam", "railing", "wall", "room", "circle", "text")
)
_SIZABLE_KINDS: frozenset[str] = frozenset(("fixture", "column", "beam", "circle", "wall"))
_EPSILON = 1e-4


class _SelectionEntry(Protocol):
    """Minimal protocol for canvas selection dictionary items."""

    def get(self, key: str, default: object = None) -> object:
        """Return a value for ``key`` or ``default`` when absent."""
        ...


def normalize_constraint_rule_type(raw: object) -> str:
    """Normalize a constraint rule key, defaulting unknown values to ``"align_x"``.

    Args:
        raw: Candidate rule type string or object.

    Returns:
        Canonical rule type key present in ``CONSTRAINT_RULE_TYPES``.
    """
    key = str(raw or "").strip().lower()
    return key if key in _VALID_RULE_TYPES else "align_x"


def constraint_rule_label(rule_type: str) -> str:
    """Return the human-readable display label for ``rule_type``."""
    return _RULE_TYPE_LABELS.get(normalize_constraint_rule_type(rule_type), "Align X (Vertical)")


def min_targets_for_rule(rule_type: str) -> int:
    """Return the minimum number of target objects required for ``rule_type``."""
    key = normalize_constraint_rule_type(rule_type)
    if key in ("equal_spacing_x", "equal_spacing_y"):
        return 3
    return 2


def _is_locked(canvas: object, obj: object) -> bool:
    """Return ``True`` if ``obj`` or its layer is locked."""
    if bool(getattr(obj, "locked", False)):
        return True
    layer_check = getattr(canvas, "is_object_on_locked_layer", None)
    if callable(layer_check):
        return bool(layer_check(obj))
    return False


def index_canvas_objects(canvas: object) -> dict[str, tuple[str, object]]:
    """Build a mapping from object identifier to ``(kind, object)`` on ``canvas``.

    Covers ``fixtures``, ``columns``, ``beams``, ``railings``, ``wall_sets``,
    ``rooms``, ``circles``, and ``texts``.
    """
    index: dict[str, tuple[str, object]] = {}

    def _add(kind: str, items: object) -> None:
        if not items:
            return
        for obj in items:  # type: ignore[union-attr]
            ident = str(getattr(obj, "identifier", "") or "")
            if ident:
                index[ident] = (kind, obj)

    _add("fixture", getattr(canvas, "fixtures", ()))
    _add("column", getattr(canvas, "columns", ()))
    _add("beam", getattr(canvas, "beams", ()))
    _add("railing", getattr(canvas, "railings", ()))
    _add("room", getattr(canvas, "rooms", ()))
    _add("circle", getattr(canvas, "circles", ()))
    _add("text", getattr(canvas, "texts", ()))

    for wall_set in getattr(canvas, "wall_sets", ()) or ():
        _add("wall", wall_set)

    return index


def get_object_center(kind: str, obj: object) -> Point | None:
    """Return the 2D center ``(x, y)`` in inches for ``obj``, or ``None`` if unavailable."""
    if kind in ("fixture", "column", "text"):
        return (float(getattr(obj, "x", 0.0)), float(getattr(obj, "y", 0.0)))
    if kind in ("beam", "railing", "wall"):
        start = getattr(obj, "start", None)
        end = getattr(obj, "end", None)
        if not start or not end:
            return None
        return (
            0.5 * (float(start[0]) + float(end[0])),
            0.5 * (float(start[1]) + float(end[1])),
        )
    if kind == "room":
        pts = list(getattr(obj, "points", ()) or ())
        if not pts:
            return None
        inv = 1.0 / float(len(pts))
        return (
            sum(float(p[0]) for p in pts) * inv,
            sum(float(p[1]) for p in pts) * inv,
        )
    if kind == "circle":
        center = getattr(obj, "center", None)
        if not center or len(center) < 2:
            return None
        return (float(center[0]), float(center[1]))
    return None


def translate_object(canvas: object, kind: str, obj: object, dx: float, dy: float) -> bool:
    """Translate ``obj`` by ``(dx, dy)`` inches while respecting object and layer locks.

    Args:
        canvas: Host canvas exposing optional ``is_object_on_locked_layer``.
        kind: Canonical object kind string.
        obj: Target model object.
        dx: Horizontal shift in inches.
        dy: Vertical shift in inches.

    Returns:
        ``True`` if the object moved by more than ``1e-4`` inches.
    """
    if math.hypot(dx, dy) <= _EPSILON:
        return False
    if _is_locked(canvas, obj):
        return False

    if kind in ("fixture", "column", "text"):
        obj.x = float(getattr(obj, "x", 0.0)) + dx  # type: ignore[attr-defined]
        obj.y = float(getattr(obj, "y", 0.0)) + dy  # type: ignore[attr-defined]
        return True
    if kind in ("beam", "railing", "wall"):
        start = getattr(obj, "start", None)
        end = getattr(obj, "end", None)
        if not start or not end:
            return False
        obj.start = (float(start[0]) + dx, float(start[1]) + dy)  # type: ignore[attr-defined]
        obj.end = (float(end[0]) + dx, float(end[1]) + dy)  # type: ignore[attr-defined]
        if kind == "wall":
            arc_center = getattr(obj, "arc_center", None)
            if arc_center is not None and len(arc_center) >= 2:
                obj.arc_center = (  # type: ignore[attr-defined]
                    float(arc_center[0]) + dx,
                    float(arc_center[1]) + dy,
                )
        return True
    if kind == "room":
        pts = list(getattr(obj, "points", ()) or ())
        if not pts:
            return False
        obj.points = [(float(p[0]) + dx, float(p[1]) + dy) for p in pts]  # type: ignore[attr-defined]
        return True
    if kind == "circle":
        center = getattr(obj, "center", None)
        if not center or len(center) < 2:
            return False
        obj.center = (float(center[0]) + dx, float(center[1]) + dy)  # type: ignore[attr-defined]
        return True
    return False


def is_object_sizable(kind: str, obj: object) -> bool:
    """Return ``True`` if ``obj`` supports ``equal_size`` matching."""
    return kind in _SIZABLE_KINDS and obj is not None


def get_object_size(kind: str, obj: object) -> tuple[float, float] | None:
    """Return ``(width, depth)`` in inches for sizable objects, else ``None``."""
    if not is_object_sizable(kind, obj):
        return None
    if kind == "fixture":
        w = float(getattr(obj, "width", 0.0) or 0.0)
        d = float(getattr(obj, "depth", w) or w)
        return (w, d)
    if kind == "column":
        w = float(getattr(obj, "width", 5.5) or 5.5)
        shape = str(getattr(obj, "shape", "square") or "square").lower()
        d = w if shape in ("square", "round") else float(getattr(obj, "depth", w) or w)
        return (w, d)
    if kind == "beam":
        w = float(getattr(obj, "width", 5.5) or 5.5)
        d = float(getattr(obj, "depth", 11.25) or 11.25)
        return (w, d)
    if kind == "circle":
        dia = max(0.0, 2.0 * float(getattr(obj, "radius", 0.0) or 0.0))
        return (dia, dia)
    if kind == "wall":
        w = float(getattr(obj, "width", 5.5) or 5.5)
        return (w, w)
    return None


def set_object_size(
    canvas: object,
    kind: str,
    obj: object,
    width: float,
    depth: float,
) -> bool:
    """Apply ``(width, depth)`` in inches to a sizable object, respecting locks.

    Returns:
        ``True`` if at least one dimension changed by more than ``1e-4`` inches.
    """
    if not is_object_sizable(kind, obj) or _is_locked(canvas, obj):
        return False
    cur = get_object_size(kind, obj)
    if cur is None:
        return False
    w = max(0.5, float(width))
    d = max(0.5, float(depth))

    if kind == "fixture":
        if abs(cur[0] - w) <= _EPSILON and abs(cur[1] - d) <= _EPSILON:
            return False
        obj.width = w  # type: ignore[attr-defined]
        obj.depth = d  # type: ignore[attr-defined]
        return True
    if kind == "column":
        shape = str(getattr(obj, "shape", "square") or "square").lower()
        target_d = w if shape in ("square", "round") else d
        if abs(cur[0] - w) <= _EPSILON and abs(cur[1] - target_d) <= _EPSILON:
            return False
        obj.width = w  # type: ignore[attr-defined]
        obj.depth = target_d  # type: ignore[attr-defined]
        return True
    if kind == "beam":
        if abs(cur[0] - w) <= _EPSILON and abs(cur[1] - d) <= _EPSILON:
            return False
        obj.width = w  # type: ignore[attr-defined]
        obj.depth = d  # type: ignore[attr-defined]
        return True
    if kind == "circle":
        new_r = max(0.25, 0.5 * w)
        cur_r = float(getattr(obj, "radius", 0.0) or 0.0)
        if abs(cur_r - new_r) <= _EPSILON:
            return False
        obj.radius = new_r  # type: ignore[attr-defined]
        return True
    if kind == "wall":
        if abs(cur[0] - w) <= _EPSILON:
            return False
        obj.width = w  # type: ignore[attr-defined]
        return True
    return False


def _pick_anchor(
    items: Sequence[tuple[str, str, object]],
    moved_ids: set[str],
) -> tuple[str, str, object]:
    """Choose the anchor tuple: first member in ``moved_ids``, else ``items[0]``."""
    if moved_ids:
        for item in items:
            if item[0] in moved_ids:
                return item
    return items[0]


def _apply_align(
    canvas: object,
    items: list[tuple[str, str, object]],
    moved_ids: set[str],
    axis: str,
    modified: set[str],
) -> float:
    """Align all unlocked targets to the anchor center along ``axis`` (``"x"`` or ``"y"``)."""
    anchor_id, anchor_kind, anchor_obj = _pick_anchor(items, moved_ids)
    anchor_pt = get_object_center(anchor_kind, anchor_obj)
    if anchor_pt is None:
        return 0.0
    max_delta = 0.0
    for ident, kind, obj in items:
        if ident == anchor_id:
            continue
        pt = get_object_center(kind, obj)
        if pt is None:
            continue
        dx = (anchor_pt[0] - pt[0]) if axis == "x" else 0.0
        dy = (anchor_pt[1] - pt[1]) if axis == "y" else 0.0
        if translate_object(canvas, kind, obj, dx, dy):
            modified.add(ident)
            max_delta = max(max_delta, math.hypot(dx, dy))
    return max_delta


def _apply_equal_spacing(
    canvas: object,
    items: list[tuple[str, str, object]],
    moved_ids: set[str],
    axis: str,
    value_in: float,
    modified: set[str],
) -> float:
    """Distribute targets evenly along ``axis`` (auto span or explicit ``value_in`` pitch)."""
    coord_idx = 0 if axis == "x" else 1
    positioned: list[tuple[float, int, str, str, object, Point]] = []
    for orig_idx, (ident, kind, obj) in enumerate(items):
        pt = get_object_center(kind, obj)
        if pt is not None:
            positioned.append((pt[coord_idx], orig_idx, ident, kind, obj, pt))
    if len(positioned) < 3:
        return 0.0
    positioned.sort(key=lambda row: (row[0], row[1]))

    max_delta = 0.0
    if value_in > _EPSILON:
        anchor_pos_idx = 0
        if moved_ids:
            for idx, row in enumerate(positioned):
                if row[2] in moved_ids:
                    anchor_pos_idx = idx
                    break
        anchor_coord = positioned[anchor_pos_idx][0]
        for idx, (_coord, _orig, ident, kind, obj, pt) in enumerate(positioned):
            if idx == anchor_pos_idx:
                continue
            target_coord = anchor_coord + float(idx - anchor_pos_idx) * value_in
            shift = target_coord - pt[coord_idx]
            dx = shift if axis == "x" else 0.0
            dy = shift if axis == "y" else 0.0
            if translate_object(canvas, kind, obj, dx, dy):
                modified.add(ident)
                max_delta = max(max_delta, abs(shift))
        return max_delta

    start_coord = positioned[0][0]
    end_coord = positioned[-1][0]
    step = (end_coord - start_coord) / float(len(positioned) - 1)
    for idx in range(1, len(positioned) - 1):
        _coord, _orig, ident, kind, obj, pt = positioned[idx]
        target_coord = start_coord + float(idx) * step
        shift = target_coord - pt[coord_idx]
        dx = shift if axis == "x" else 0.0
        dy = shift if axis == "y" else 0.0
        if translate_object(canvas, kind, obj, dx, dy):
            modified.add(ident)
            max_delta = max(max_delta, abs(shift))
    return max_delta


def _apply_fixed_distance(
    canvas: object,
    items: list[tuple[str, str, object]],
    moved_ids: set[str],
    value_in: float,
    modified: set[str],
) -> float:
    """Keep center-to-center distance between the first two targets equal to ``value_in``."""
    if len(items) < 2 or value_in <= _EPSILON:
        return 0.0
    id_a, kind_a, obj_a = items[0]
    id_b, kind_b, obj_b = items[1]
    pt_a = get_object_center(kind_a, obj_a)
    pt_b = get_object_center(kind_b, obj_b)
    if pt_a is None or pt_b is None:
        return 0.0

    if id_b in moved_ids and id_a not in moved_ids:
        anchor = (id_b, kind_b, obj_b, pt_b)
        follower = (id_a, kind_a, obj_a, pt_a)
    else:
        anchor = (id_a, kind_a, obj_a, pt_a)
        follower = (id_b, kind_b, obj_b, pt_b)

    if _is_locked(canvas, follower[2]) and not _is_locked(canvas, anchor[2]):
        anchor, follower = follower, anchor

    vx = follower[3][0] - anchor[3][0]
    vy = follower[3][1] - anchor[3][1]
    dist = math.hypot(vx, vy)
    if dist <= 1e-6:
        ux, uy = 1.0, 0.0
    else:
        ux, uy = vx / dist, vy / dist

    if abs(dist - value_in) <= _EPSILON:
        return 0.0
    target_x = anchor[3][0] + ux * value_in
    target_y = anchor[3][1] + uy * value_in
    dx = target_x - follower[3][0]
    dy = target_y - follower[3][1]
    if translate_object(canvas, follower[1], follower[2], dx, dy):
        modified.add(follower[0])
        return math.hypot(dx, dy)
    return 0.0


def _apply_equal_size(
    canvas: object,
    items: list[tuple[str, str, object]],
    moved_ids: set[str],
    modified: set[str],
) -> float:
    """Match ``(width, depth)`` of all unlocked sizable targets to the anchor object."""
    sizable = [(ident, kind, obj) for ident, kind, obj in items if is_object_sizable(kind, obj)]
    if len(sizable) < 2:
        return 0.0
    anchor_id, anchor_kind, anchor_obj = _pick_anchor(sizable, moved_ids)
    anchor_size = get_object_size(anchor_kind, anchor_obj)
    if anchor_size is None:
        return 0.0
    aw, ad = anchor_size
    max_delta = 0.0
    for ident, kind, obj in sizable:
        if ident == anchor_id:
            continue
        cur = get_object_size(kind, obj)
        if cur is None:
            continue
        if set_object_size(canvas, kind, obj, aw, ad):
            modified.add(ident)
            max_delta = max(max_delta, abs(aw - cur[0]), abs(ad - cur[1]))
    return max_delta


def solve_parametric_constraints(
    canvas: object,
    *,
    moved_ids: Iterable[str] | None = None,
    max_passes: int = 3,
) -> int:
    """Iteratively solve enabled parametric constraints on ``canvas``.

    Fast-outs immediately in ``O(1)`` when ``canvas.parametric_constraints`` is empty.

    Args:
        canvas: Canvas containing ``parametric_constraints`` and model object lists.
        moved_ids: Identifiers of objects that initiated the change (used as anchors).
        max_passes: Maximum solver relaxation iterations.

    Returns:
        Number of distinct objects modified during solving.
    """
    constraints = getattr(canvas, "parametric_constraints", None)
    if not constraints:
        return 0

    obj_index = index_canvas_objects(canvas)
    if not obj_index:
        return 0

    active_moved = {str(i) for i in (moved_ids or ()) if i}
    modified: set[str] = set()
    passes = max(1, int(max_passes))

    for _pass in range(passes):
        pass_max_delta = 0.0
        for constraint in constraints:
            if not getattr(constraint, "enabled", True):
                continue
            rule = normalize_constraint_rule_type(getattr(constraint, "rule_type", "align_x"))
            items: list[tuple[str, str, object]] = []
            seen: set[str] = set()
            for tid in getattr(constraint, "target_ids", ()) or ():
                sid = str(tid or "")
                if not sid or sid in seen:
                    continue
                hit = obj_index.get(sid)
                if hit is not None:
                    seen.add(sid)
                    items.append((sid, hit[0], hit[1]))
            if len(items) < min_targets_for_rule(rule):
                continue

            val = float(getattr(constraint, "value_in", 0.0) or 0.0)
            if rule == "align_x":
                delta = _apply_align(canvas, items, active_moved, "x", modified)
            elif rule == "align_y":
                delta = _apply_align(canvas, items, active_moved, "y", modified)
            elif rule == "equal_spacing_x":
                delta = _apply_equal_spacing(canvas, items, active_moved, "x", val, modified)
            elif rule == "equal_spacing_y":
                delta = _apply_equal_spacing(canvas, items, active_moved, "y", val, modified)
            elif rule == "fixed_distance":
                delta = _apply_fixed_distance(canvas, items, active_moved, val, modified)
            elif rule == "equal_size":
                delta = _apply_equal_size(canvas, items, active_moved, modified)
            else:
                delta = 0.0
            if delta > pass_max_delta:
                pass_max_delta = delta

        if pass_max_delta <= _EPSILON:
            break

    return len(modified)


def create_parametric_constraint(
    canvas: object,
    rule_type: str,
    target_ids: Sequence[str],
    *,
    value_in: float | None = None,
    label: str = "",
) -> ParametricConstraint:
    """Create, register, and immediately solve a new :class:`ParametricConstraint`.

    Args:
        canvas: Target canvas holding ``parametric_constraints``.
        rule_type: Rule key from ``CONSTRAINT_RULE_TYPES``.
        target_ids: Ordered sequence of target object identifiers.
        value_in: Optional distance/spacing value in inches. When omitted for
            ``"fixed_distance"``, captures the current Euclidean center distance.
        label: Optional human-readable label for the rule.

    Returns:
        The newly created and appended :class:`ParametricConstraint`.

    Raises:
        ValueError: If ``rule_type`` is invalid or fewer than the required live
            targets exist on ``canvas``.
    """
    raw_key = str(rule_type or "").strip().lower()
    if raw_key not in _VALID_RULE_TYPES:
        raise ValueError(f"Unknown constraint rule_type: {rule_type!r}")

    deduped: list[str] = []
    seen: set[str] = set()
    for raw_id in target_ids:
        sid = str(raw_id or "").strip()
        if sid and sid not in seen:
            seen.add(sid)
            deduped.append(sid)

    obj_index = index_canvas_objects(canvas)
    live_ids = [sid for sid in deduped if sid in obj_index]
    min_req = min_targets_for_rule(raw_key)
    if len(live_ids) < min_req:
        raise ValueError(
            f"Constraint '{raw_key}' requires at least {min_req} live objects, "
            f"got {len(live_ids)}."
        )

    if value_in is None:
        if raw_key == "fixed_distance":
            k0, o0 = obj_index[live_ids[0]]
            k1, o1 = obj_index[live_ids[1]]
            c0 = get_object_center(k0, o0)
            c1 = get_object_center(k1, o1)
            resolved_val = math.hypot(c1[0] - c0[0], c1[1] - c0[1]) if (c0 and c1) else 0.0
        else:
            resolved_val = 0.0
    else:
        resolved_val = max(0.0, float(value_in))

    constraint = ParametricConstraint(
        rule_type=raw_key,
        target_ids=live_ids,
        value_in=resolved_val,
        label=str(label or "").strip(),
        enabled=True,
    )
    constraints = getattr(canvas, "parametric_constraints", None)
    if constraints is None:
        constraints = []
        canvas.parametric_constraints = constraints  # type: ignore[attr-defined]
    constraints.append(constraint)
    solve_parametric_constraints(canvas, moved_ids={live_ids[0]})
    return constraint


def prune_parametric_constraints(canvas: object) -> int:
    """Strip deleted target IDs and drop rules that fall below their minimum count.

    Returns:
        Number of constraint objects removed.
    """
    constraints = getattr(canvas, "parametric_constraints", None)
    if not constraints:
        return 0

    obj_index = index_canvas_objects(canvas)
    kept: list[ParametricConstraint] = []
    removed = 0
    for constraint in constraints:
        rule = normalize_constraint_rule_type(getattr(constraint, "rule_type", "align_x"))
        live_ids: list[str] = []
        seen: set[str] = set()
        for tid in getattr(constraint, "target_ids", ()) or ():
            sid = str(tid or "")
            if sid and sid not in seen and sid in obj_index:
                seen.add(sid)
                live_ids.append(sid)
        if len(live_ids) >= min_targets_for_rule(rule):
            constraint.target_ids = live_ids
            kept.append(constraint)
        else:
            removed += 1

    if removed > 0:
        constraints[:] = kept
    return removed


def get_constraints_for_ids(
    canvas: object,
    ids: Iterable[str],
) -> list[ParametricConstraint]:
    """Return all parametric constraints referencing at least one ID in ``ids``."""
    id_set = {str(i) for i in ids if i}
    if not id_set:
        return []
    constraints = getattr(canvas, "parametric_constraints", None) or ()
    return [
        c
        for c in constraints
        if any(str(tid) in id_set for tid in getattr(c, "target_ids", ()) or ())
    ]


def remove_parametric_constraint(canvas: object, constraint_id: str) -> bool:
    """Remove the constraint matching ``constraint_id`` from ``canvas``."""
    constraints = getattr(canvas, "parametric_constraints", None)
    if not constraints or not constraint_id:
        return False
    for idx, constraint in enumerate(constraints):
        if getattr(constraint, "identifier", "") == constraint_id:
            del constraints[idx]
            return True
    return False


def selected_constrainable_ids(selected_items: Sequence[_SelectionEntry]) -> list[str]:
    """Extract deduplicated constrainable object IDs from canvas selection entries."""
    out: list[str] = []
    seen: set[str] = set()
    for item in selected_items:
        item_type = str(item.get("type", "") or "")
        if item_type not in _CONSTRAINABLE_KINDS:
            continue
        obj = item.get("object")
        if obj is None:
            continue
        ident = str(getattr(obj, "identifier", "") or "")
        if ident and ident not in seen:
            seen.add(ident)
            out.append(ident)
    return out
