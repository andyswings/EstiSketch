"""Automated 3-act promo demo choreography and playback engine for EstiSketch.

Drives EstiSketch's native 2D drafting tools, live summary/properties panels,
native Rust-accelerated 3D viewport, and native ``.glb`` export dialog via
non-blocking ``GLib.timeout_add`` ticks (~60 FPS).

All coordinates inside the 2D drafting phase are in **inches** (model space)
converted to widget pixels (device space) through ``CanvasArea.model_to_device``.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import copy
import math
from pathlib import Path
import time
from typing import Any, Callable, Sequence

from . import project_io
from .components import (
    Arc,
    Circle,
    CustomAsset,
    Dimension,
    DimensionChain,
    Door,
    Fixture,
    FloorOpening,
    Layer,
    LeaderCallout,
    Level,
    Polyline,
    Room,
    Stair,
    Text,
    Wall,
    Window,
)
from .geometry.room_holes import sync_stair_holes
from .roof_components import Roof, RoofEdge

DEFAULT_DEMO_REPLAY_PATH = "examples/demo_houses/simple_two_story_colonial.esk"

TARGET_ACT1_SEC = 36.8
TARGET_ACT2_SEC = 22.0
TARGET_ACT3_SEC = 8.5

SPEED_LADDER: tuple[float, ...] = (0.25, 0.5, 0.75, 1.0, 1.25, 1.5, 2.0, 3.0, 4.0)


def ease_in_out(u: float) -> float:
    """Return cubic smoothstep easing clamped to ``[0.0, 1.0]``."""
    t = max(0.0, min(1.0, float(u)))
    return t * t * (3.0 - 2.0 * t)


def resolve_demo_plan_path(raw_path: str | None) -> Path:
    """Resolve a demo ``.esk`` or ``.xml`` path from CWD or repository root.

    Args:
        raw_path: User-supplied project path, or ``None`` to use the default
            colonial demo plan.

    Returns:
        Existing ``Path`` to the target project file.

    Raises:
        FileNotFoundError: If no matching file exists at CWD or repo root.
    """
    target = (raw_path or "").strip() or DEFAULT_DEMO_REPLAY_PATH
    candidate = Path(target)
    if candidate.is_file():
        return candidate.resolve()
    repo_root = Path(__file__).resolve().parents[2]
    repo_candidate = repo_root / target
    if repo_candidate.is_file():
        return repo_candidate.resolve()
    raise FileNotFoundError(
        f"Demo replay plan not found: '{target}' "
        f"(checked '{candidate}' and '{repo_candidate}')"
    )


class _StagingCanvas:
    """Minimal headless canvas stub compatible with ``project_io.open_project``."""

    def __init__(self) -> None:
        self.Wall = Wall
        self.Room = Room
        self.FloorOpening = FloorOpening
        self.Fixture = Fixture
        self.Text = Text
        self.Dimension = Dimension
        self.DimensionChain = DimensionChain
        self.LeaderCallout = LeaderCallout
        self.Circle = Circle
        self.Arc = Arc

        self.existing_ids: list[str] = []
        self.levels: list[Level] = []
        self.layers: list[Layer] = []
        self.active_level_id: str = ""
        self.active_layer_id: str = ""
        self.show_all_levels: bool = False
        self.ghost_level_id: str | None = None
        self.ghost_opacity: float = 0.25
        self.cut_lower_ceiling_under_stairs: bool = False
        self.north_angle: float = 0.0

        self.wall_sets: list[list[Wall]] = []
        self.walls: list[Wall] = []
        self.rooms: list[Room] = []
        self.floor_openings: list[FloorOpening] = []
        self.fixtures: list[Fixture] = []
        self.doors: list[tuple[Wall, Door, float]] = []
        self.windows: list[tuple[Wall, Window, float]] = []
        self.texts: list[Text] = []
        self.dimensions: list[Dimension] = []
        self.dimension_chains: list[DimensionChain] = []
        self.leader_callouts: list[LeaderCallout] = []
        self.polyline_sets: list[list[Polyline]] = []
        self.circles: list[Circle] = []
        self.arcs: list[Arc] = []
        self.stairs: list[Stair] = []
        self.roofs: list[Roof] = []
        self.groups: list[object] = []
        self.custom_assets: list[CustomAsset] = []
        self.blueprints: list[object] = []
        self._blueprint_surfaces: dict[str, object] = {}

        self.views_3d: dict[str, object] = {}
        self.overrides_3d: dict[str, dict[str, object]] = {}
        self.blender_sync_state: dict[str, object] = {}
        self.takeoff_state: dict[str, object] = {}
        self.print_settings: dict[str, object] | None = None
        self.plugin_extensions: dict[str, dict[str, bytes]] = {}
        self.plugin_xml_extensions: dict[str, str] = {}

    def _ensure_valid_active_layer(self) -> None:
        if not self.layers:
            return
        for layer in self.layers:
            if layer.id == self.active_layer_id:
                return
        self.active_layer_id = self.layers[0].id


@dataclass
class WallStepPlan:
    """Ordered wall segment prepared for continuous chain drafting."""

    source_wall: Wall
    start: tuple[float, float]
    end: tuple[float, float]
    reversed_from_source: bool = False


@dataclass
class DemoProjectSnapshot:
    """Headless parsed snapshot of an ``.esk`` or ``.xml`` project for replay."""

    source_path: Path
    levels: list[Level]
    layers: list[Layer]
    wall_sets: list[list[Wall]]
    rooms: list[Room]
    floor_openings: list[FloorOpening]
    fixtures: list[Fixture]
    doors: list[tuple[Wall, Door, float]]
    windows: list[tuple[Wall, Window, float]]
    stairs: list[Stair]
    roofs: list[Roof]
    dimensions: list[Dimension]
    dimension_chains: list[DimensionChain]
    leader_callouts: list[LeaderCallout]
    texts: list[Text]
    polyline_sets: list[list[Polyline]]
    circles: list[Circle]
    arcs: list[Arc]
    custom_assets: list[CustomAsset]
    north_angle: float
    cut_lower_ceiling_under_stairs: bool
    views_3d: dict[str, object]


def load_demo_snapshot(filepath: str | Path) -> DemoProjectSnapshot:
    """Load an ``.esk`` or ``.xml`` project into a ``DemoProjectSnapshot`` headlessly."""
    resolved = resolve_demo_plan_path(str(filepath))
    staging = _StagingCanvas()
    project_io.open_project(staging, str(resolved))
    return DemoProjectSnapshot(
        source_path=resolved,
        levels=list(staging.levels),
        layers=list(staging.layers),
        wall_sets=list(staging.wall_sets),
        rooms=list(staging.rooms),
        floor_openings=list(staging.floor_openings),
        fixtures=list(staging.fixtures),
        doors=list(staging.doors),
        windows=list(staging.windows),
        stairs=list(staging.stairs),
        roofs=list(staging.roofs),
        dimensions=list(staging.dimensions),
        dimension_chains=list(staging.dimension_chains),
        leader_callouts=list(staging.leader_callouts),
        texts=list(staging.texts),
        polyline_sets=list(staging.polyline_sets),
        circles=list(staging.circles),
        arcs=list(staging.arcs),
        custom_assets=list(staging.custom_assets),
        north_angle=float(staging.north_angle),
        cut_lower_ceiling_under_stairs=bool(staging.cut_lower_ceiling_under_stairs),
        views_3d=dict(staging.views_3d),
    )


def _pts_close(
    p1: tuple[float, float], p2: tuple[float, float], tol: float = 1.5
) -> bool:
    return math.hypot(p1[0] - p2[0], p1[1] - p2[1]) <= tol


def _wall_length(wall: Wall) -> float:
    return math.hypot(wall.end[0] - wall.start[0], wall.end[1] - wall.start[1])


def _rotate_closed_chain(chain: list[WallStepPlan]) -> list[WallStepPlan]:
    """Rotate a closed loop so drafting starts at the top-leftmost vertex."""
    if len(chain) < 3 or not _pts_close(chain[-1].end, chain[0].start, tol=1.5):
        return chain
    best_idx = min(
        range(len(chain)),
        key=lambda i: (round(chain[i].start[1], 3), round(chain[i].start[0], 3)),
    )
    return chain[best_idx:] + chain[:best_idx]


def order_walls_into_chains(
    walls: Sequence[Wall], tol: float = 1.5
) -> list[list[WallStepPlan]]:
    """Order walls head-to-tail into continuous drafting chains.

    Closed perimeter loops are rotated to start at the top-leftmost corner and
    chains are sorted closed-first, longest total length first.

    Args:
        walls: Input wall objects (in inches).
        tol: Endpoint snap tolerance in **inches**.

    Returns:
        Ordered list of wall chains, each containing :class:`WallStepPlan` items.
    """
    remaining: list[WallStepPlan] = [
        WallStepPlan(
            source_wall=w,
            start=(float(w.start[0]), float(w.start[1])),
            end=(float(w.end[0]), float(w.end[1])),
            reversed_from_source=False,
        )
        for w in walls
        if _wall_length(w) > 1e-4
    ]
    chains: list[list[WallStepPlan]] = []

    while remaining:
        chain: list[WallStepPlan] = [remaining.pop(0)]
        changed = True
        while changed and remaining:
            changed = False
            tail = chain[-1].end
            for idx, cand in enumerate(remaining):
                if _pts_close(cand.start, tail, tol):
                    remaining.pop(idx)
                    chain.append(
                        WallStepPlan(
                            source_wall=cand.source_wall,
                            start=tail,
                            end=cand.end,
                            reversed_from_source=cand.reversed_from_source,
                        )
                    )
                    changed = True
                    break
                if _pts_close(cand.end, tail, tol):
                    remaining.pop(idx)
                    chain.append(
                        WallStepPlan(
                            source_wall=cand.source_wall,
                            start=tail,
                            end=cand.start,
                            reversed_from_source=not cand.reversed_from_source,
                        )
                    )
                    changed = True
                    break
            if changed:
                continue

            head = chain[0].start
            for idx, cand in enumerate(remaining):
                if _pts_close(cand.end, head, tol):
                    remaining.pop(idx)
                    chain.insert(
                        0,
                        WallStepPlan(
                            source_wall=cand.source_wall,
                            start=cand.start,
                            end=head,
                            reversed_from_source=cand.reversed_from_source,
                        ),
                    )
                    changed = True
                    break
                if _pts_close(cand.start, head, tol):
                    remaining.pop(idx)
                    chain.insert(
                        0,
                        WallStepPlan(
                            source_wall=cand.source_wall,
                            start=cand.end,
                            end=head,
                            reversed_from_source=not cand.reversed_from_source,
                        ),
                    )
                    changed = True
                    break

        chain = _rotate_closed_chain(chain)
        chains.append(chain)

    def _chain_sort_key(ch: list[WallStepPlan]) -> tuple[int, float]:
        is_closed = 1 if (len(ch) >= 3 and _pts_close(ch[-1].end, ch[0].start, tol)) else 0
        total_len = sum(math.hypot(s.end[0] - s.start[0], s.end[1] - s.start[1]) for s in ch)
        return (-is_closed, -total_len)

    chains.sort(key=_chain_sort_key)
    return chains


def _point_in_polygon(pt: tuple[float, float], poly: Sequence[tuple[float, float]]) -> bool:
    if len(poly) < 3:
        return False
    x, y = pt
    inside = False
    j = len(poly) - 1
    for i in range(len(poly)):
        xi, yi = poly[i]
        xj, yj = poly[j]
        if ((yi > y) != (yj > y)) and (
            x < (xj - xi) * (y - yi) / ((yj - yi) if abs(yj - yi) > 1e-12 else 1e-12) + xi
        ):
            inside = not inside
        j = i
    return inside


def order_fixtures_spatially(
    fixtures: Sequence[Fixture], rooms: Sequence[Room]
) -> list[Fixture]:
    """Group fixtures by enclosing room and order via nearest-neighbor traversal."""
    if not fixtures:
        return []

    buckets: dict[int, list[Fixture]] = {}
    for fx in fixtures:
        pos = (float(fx.x), float(fx.y))
        room_idx = -1
        for idx, rm in enumerate(rooms):
            if _point_in_polygon(pos, rm.points):
                room_idx = idx
                break
        buckets.setdefault(room_idx, []).append(fx)

    ordered: list[Fixture] = []
    cur_pos: tuple[float, float] = (0.0, 0.0)
    for bucket_idx in sorted(buckets.keys()):
        rem = list(buckets[bucket_idx])
        while rem:
            best_i = min(
                range(len(rem)),
                key=lambda i: math.hypot(rem[i].x - cur_pos[0], rem[i].y - cur_pos[1]),
            )
            chosen = rem.pop(best_i)
            ordered.append(chosen)
            cur_pos = (float(chosen.x), float(chosen.y))
    return ordered


def compute_plan_bounds(
    snapshot: DemoProjectSnapshot,
) -> tuple[float, float, float, float]:
    """Compute ``(min_x, min_y, max_x, max_y)`` in **inches** across all plan objects."""
    xs: list[float] = []
    ys: list[float] = []

    for ws in snapshot.wall_sets:
        for w in ws:
            xs.extend((float(w.start[0]), float(w.end[0])))
            ys.extend((float(w.start[1]), float(w.end[1])))
    for rm in snapshot.rooms:
        for pt in rm.points:
            xs.append(float(pt[0]))
            ys.append(float(pt[1]))
    for fx in snapshot.fixtures:
        xs.append(float(fx.x))
        ys.append(float(fx.y))
    for st in snapshot.stairs:
        xs.append(float(st.start_point[0]))
        ys.append(float(st.start_point[1]))
    for rf in snapshot.roofs:
        for pt in getattr(rf, "outline_points", []) or []:
            xs.append(float(pt[0]))
            ys.append(float(pt[1]))

    if not xs or not ys:
        return (0.0, 0.0, 480.0, 360.0)
    return (min(xs), min(ys), max(xs), max(ys))


def compute_canvas_fit(
    bounds: tuple[float, float, float, float],
    width_px: float,
    height_px: float,
    pixels_per_inch: float = 2.0,
) -> tuple[float, float, float]:
    """Compute ``(zoom, offset_x, offset_y)`` framing ``bounds`` inside ``width_px x height_px``.

    Leaves generous margin for top/left rulers, live dimension overlays, and the
    top-right compass rose.
    """
    min_x, min_y, max_x, max_y = bounds
    span_x = max(60.0, max_x - min_x)
    span_y = max(60.0, max_y - min_y)

    w = max(320.0, float(width_px))
    h = max(240.0, float(height_px))
    margin_left = 72.0
    margin_top = 72.0
    margin_right = 88.0
    margin_bottom = 56.0
    avail_w = max(120.0, w - margin_left - margin_right)
    avail_h = max(120.0, h - margin_top - margin_bottom)

    ppi = max(0.1, float(pixels_per_inch))
    zoom_x = avail_w / (span_x * ppi)
    zoom_y = avail_h / (span_y * ppi)
    zoom = max(0.2, min(2.0, min(zoom_x, zoom_y) * 0.88))

    t_scale = zoom * ppi
    cx_model = 0.5 * (min_x + max_x)
    cy_model = 0.5 * (min_y + max_y)
    cx_dev = margin_left + 0.5 * avail_w
    cy_dev = margin_top + 0.5 * avail_h
    offset_x = cx_dev - cx_model * t_scale
    offset_y = cy_dev - cy_model * t_scale
    return (zoom, offset_x, offset_y)


@dataclass
class DemoStep:
    """Single timed choreography step across Act 1, Act 2, or Act 3."""

    act: int
    phase: str
    kind: str
    duration: float
    payload: dict[str, Any] = field(default_factory=dict)


@dataclass
class DemoChoreography:
    """Complete ordered playback plan and act duration summary."""

    snapshot: DemoProjectSnapshot
    steps: list[DemoStep]
    act1_duration: float
    act2_duration: float
    act3_duration: float

    @property
    def total_duration(self) -> float:
        """Total planned demo duration in **seconds**."""
        return self.act1_duration + self.act2_duration + self.act3_duration


@dataclass(frozen=True)
class ActTimingRecord:
    """Observed or planned timing segment for timestamp reporting."""

    act: int
    label: str
    start_sec: float
    end_sec: float

    @property
    def duration_sec(self) -> float:
        """Elapsed duration in **seconds**."""
        return max(0.0, self.end_sec - self.start_sec)


def format_timestamp(seconds: float) -> str:
    """Format elapsed seconds as ``MM:SS.s``."""
    s = max(0.0, float(seconds))
    mins = int(s // 60)
    rem = s - mins * 60.0
    return f"{mins:02d}:{rem:04.1f}"


def format_timestamp_report(records: Sequence[ActTimingRecord]) -> str:
    """Format a readable timestamp breakdown across all recorded acts/phases."""
    lines = ["=== EstiSketch Automated Promo Demo — Timestamp Breakdown ==="]
    for rec in records:
        lines.append(
            f"  Act {rec.act} | {rec.label:<38s} "
            f"{format_timestamp(rec.start_sec)} -> {format_timestamp(rec.end_sec)} "
            f"({rec.duration_sec:5.2f}s)"
        )
    if records:
        total_end = max(r.end_sec for r in records)
        act_totals: dict[int, float] = {}
        for r in records:
            act_totals[r.act] = act_totals.get(r.act, 0.0) + r.duration_sec
        lines.append("  --- Act Totals ---")
        for act_num in sorted(act_totals):
            lines.append(f"  Act {act_num}: {act_totals[act_num]:5.2f}s")
        lines.append(f"  Total Runtime: {format_timestamp(total_end)} ({total_end:5.2f}s)")
    return "\n".join(lines)


def _layer_level_map(snapshot: DemoProjectSnapshot) -> dict[str, str]:
    return {
        layer.id: (layer.level_id or "")
        for layer in snapshot.layers
    }


def _obj_level_id(
    obj: object,
    layer_to_level: dict[str, str],
    default_level_id: str,
) -> str:
    lid = getattr(obj, "layer_id", "") or ""
    if lid and lid in layer_to_level and layer_to_level[lid]:
        return layer_to_level[lid]
    return default_level_id


def _opening_model_point(
    wall: Wall, ratio: float, reversed_from_source: bool = False
) -> tuple[float, float]:
    eff_ratio = (1.0 - float(ratio)) if reversed_from_source else float(ratio)
    eff_ratio = max(0.05, min(0.95, eff_ratio))
    return (
        float(wall.start[0]) + (float(wall.end[0]) - float(wall.start[0])) * eff_ratio,
        float(wall.start[1]) + (float(wall.end[1]) - float(wall.start[1])) * eff_ratio,
    )


def build_demo_choreography(snapshot: DemoProjectSnapshot) -> DemoChoreography:
    """Build a complete 3-act choreography plan from ``snapshot``.

    Target real-time budgets at ``1.0x`` speed:
    - Act 1 (2D Floor Plan Construction): ~37.0s (35–40s target)
    - Act 2 (Native 3D Exploration): ~22.0s (20–25s target)
    - Act 3 (``.glb`` Export Highlight & Outro): ~8.5s (8–10s target)
    """
    layer_to_level = _layer_level_map(snapshot)
    ordered_levels = sorted(
        snapshot.levels, key=lambda lv: (float(getattr(lv, "elevation", 0.0)), lv.id)
    )
    default_level_id = ordered_levels[0].id if ordered_levels else ""

    all_walls: list[Wall] = [w for ws in snapshot.wall_sets for w in ws]
    wall_level_by_id: dict[str, str] = {
        w.identifier: _obj_level_id(w, layer_to_level, default_level_id)
        for w in all_walls
    }

    act1_steps: list[DemoStep] = []

    if not ordered_levels:
        ordered_levels = [Level(id="level_0", name="Level 1", elevation=0.0)]

    # Build Act 1 steps level-by-level in natural architectural drafting order.
    for lvl_idx, level in enumerate(ordered_levels):
        lid = level.id
        if lvl_idx > 0:
            act1_steps.append(
                DemoStep(
                    act=1,
                    phase="2D Drafting — Upper Level",
                    kind="switch_level",
                    duration=0.65,
                    payload={"level_id": lid, "ghost_below": True},
                )
            )

        lvl_walls = [
            w for w in all_walls
            if _obj_level_id(w, layer_to_level, default_level_id) == lid
        ]
        ext_walls = [w for w in lvl_walls if bool(getattr(w, "exterior_wall", False))]
        int_walls = [w for w in lvl_walls if not bool(getattr(w, "exterior_wall", False))]

        for is_ext, wall_group, phase_label in (
            (True, ext_walls, "2D Drafting — Exterior Walls"),
            (False, int_walls, "2D Drafting — Interior Walls"),
        ):
            chains = order_walls_into_chains(wall_group)
            if not chains:
                continue
            act1_steps.append(
                DemoStep(
                    act=1,
                    phase=phase_label,
                    kind="select_tool",
                    duration=0.12,
                    payload={"tool": "draw_walls"},
                )
            )
            for chain in chains:
                act1_steps.append(
                    DemoStep(
                        act=1,
                        phase=phase_label,
                        kind="move_cursor",
                        duration=0.35,
                        payload={"target": chain[0].start},
                    )
                )
                act1_steps.append(
                    DemoStep(
                        act=1,
                        phase=phase_label,
                        kind="wall_start",
                        duration=0.22,
                        payload={
                            "point": chain[0].start,
                            "layer_id": chain[0].source_wall.layer_id,
                        },
                    )
                )
                for seg in chain:
                    seg_len = math.hypot(
                        seg.end[0] - seg.start[0], seg.end[1] - seg.start[1]
                    )
                    seg_dur = (0.85 if is_ext else 0.65) + min(0.45, seg_len / 480.0)
                    act1_steps.append(
                        DemoStep(
                            act=1,
                            phase=phase_label,
                            kind="wall_segment",
                            duration=seg_dur,
                            payload={"seg": seg},
                        )
                    )
                    act1_steps.append(
                        DemoStep(
                            act=1,
                            phase=phase_label,
                            kind="pause",
                            duration=0.28 if is_ext else 0.22,
                            payload={},
                        )
                    )
                act1_steps.append(
                    DemoStep(
                        act=1,
                        phase=phase_label,
                        kind="wall_finish_chain",
                        duration=0.24,
                        payload={"end": chain[-1].end},
                    )
                )

        # Openings on this level's walls (doors first, then windows)
        lvl_doors = [
            entry for entry in snapshot.doors
            if wall_level_by_id.get(getattr(entry[0], "identifier", ""), default_level_id) == lid
        ]
        if lvl_doors:
            act1_steps.append(
                DemoStep(
                    act=1,
                    phase="2D Drafting — Doors & Windows",
                    kind="select_tool",
                    duration=0.12,
                    payload={"tool": "add_doors"},
                )
            )
            for host_wall, door_obj, ratio in lvl_doors:
                target_pt = _opening_model_point(host_wall, ratio)
                act1_steps.append(
                    DemoStep(
                        act=1,
                        phase="2D Drafting — Doors & Windows",
                        kind="place_opening",
                        duration=0.55,
                        payload={
                            "kind": "door",
                            "source_wall": host_wall,
                            "opening": door_obj,
                            "ratio": float(ratio),
                            "target": target_pt,
                        },
                    )
                )
                act1_steps.append(
                    DemoStep(
                        act=1,
                        phase="2D Drafting — Doors & Windows",
                        kind="pause",
                        duration=0.18,
                        payload={},
                    )
                )

        lvl_windows = [
            entry for entry in snapshot.windows
            if wall_level_by_id.get(getattr(entry[0], "identifier", ""), default_level_id) == lid
        ]
        if lvl_windows:
            act1_steps.append(
                DemoStep(
                    act=1,
                    phase="2D Drafting — Doors & Windows",
                    kind="select_tool",
                    duration=0.12,
                    payload={"tool": "add_windows"},
                )
            )
            for host_wall, win_obj, ratio in lvl_windows:
                target_pt = _opening_model_point(host_wall, ratio)
                act1_steps.append(
                    DemoStep(
                        act=1,
                        phase="2D Drafting — Doors & Windows",
                        kind="place_opening",
                        duration=0.50,
                        payload={
                            "kind": "window",
                            "source_wall": host_wall,
                            "opening": win_obj,
                            "ratio": float(ratio),
                            "target": target_pt,
                        },
                    )
                )
                act1_steps.append(
                    DemoStep(
                        act=1,
                        phase="2D Drafting — Doors & Windows",
                        kind="pause",
                        duration=0.16,
                        payload={},
                    )
                )

        # Rooms & floor finishes
        lvl_rooms = [
            rm for rm in snapshot.rooms
            if _obj_level_id(rm, layer_to_level, default_level_id) == lid and (
                len(rm.points) >= 3
            )
        ]
        if lvl_rooms:
            act1_steps.append(
                DemoStep(
                    act=1,
                    phase="2D Drafting — Rooms & Finishes",
                    kind="select_tool",
                    duration=0.12,
                    payload={"tool": "draw_rooms"},
                )
            )
            for rm in lvl_rooms:
                act1_steps.append(
                    DemoStep(
                        act=1,
                        phase="2D Drafting — Rooms & Finishes",
                        kind="place_room",
                        duration=0.55 + 0.12 * min(8, len(rm.points)),
                        payload={"room": rm},
                    )
                )
                act1_steps.append(
                    DemoStep(
                        act=1,
                        phase="2D Drafting — Rooms & Finishes",
                        kind="pause",
                        duration=0.25,
                        payload={},
                    )
                )

        # Stairs starting on this level
        lvl_stairs = [
            st for st in snapshot.stairs
            if (getattr(st, "start_level_id", "") or default_level_id) == lid
        ]
        if lvl_stairs:
            act1_steps.append(
                DemoStep(
                    act=1,
                    phase="2D Drafting — Stairs",
                    kind="select_tool",
                    duration=0.12,
                    payload={"tool": "add_stair"},
                )
            )
            for st in lvl_stairs:
                act1_steps.append(
                    DemoStep(
                        act=1,
                        phase="2D Drafting — Stairs",
                        kind="place_stair",
                        duration=0.80,
                        payload={"stair": st},
                    )
                )

        # Fixtures & cabinetry (spatially ordered room-by-room)
        lvl_fixtures = order_fixtures_spatially(
            [
                fx for fx in snapshot.fixtures
                if _obj_level_id(fx, layer_to_level, default_level_id) == lid
            ],
            lvl_rooms,
        )
        if lvl_fixtures:
            act1_steps.append(
                DemoStep(
                    act=1,
                    phase="2D Drafting — Fixtures & Cabinetry",
                    kind="select_tool",
                    duration=0.12,
                    payload={"tool": "add_fixture"},
                )
            )
            for fx in lvl_fixtures:
                act1_steps.append(
                    DemoStep(
                        act=1,
                        phase="2D Drafting — Fixtures & Cabinetry",
                        kind="place_fixture",
                        duration=0.28,
                        payload={"fixture": fx},
                    )
                )

        # Floor openings, annotations, and auxiliary geometry on this level
        lvl_openings = [
            fo for fo in snapshot.floor_openings
            if _obj_level_id(fo, layer_to_level, default_level_id) == lid
        ]
        lvl_dim_chains = [
            dc for dc in snapshot.dimension_chains
            if _obj_level_id(dc, layer_to_level, default_level_id) == lid
        ]
        lvl_dims = [
            dm for dm in snapshot.dimensions
            if _obj_level_id(dm, layer_to_level, default_level_id) == lid
        ]
        lvl_leaders = [
            lc for lc in snapshot.leader_callouts
            if _obj_level_id(lc, layer_to_level, default_level_id) == lid
        ]
        lvl_texts = [
            tx for tx in snapshot.texts
            if _obj_level_id(tx, layer_to_level, default_level_id) == lid
        ]
        lvl_polys = [
            pl for ps in snapshot.polyline_sets for pl in ps
            if _obj_level_id(pl, layer_to_level, default_level_id) == lid
        ]
        lvl_circles = [
            c for c in snapshot.circles
            if _obj_level_id(c, layer_to_level, default_level_id) == lid
        ]
        lvl_arcs = [
            a for a in snapshot.arcs
            if _obj_level_id(a, layer_to_level, default_level_id) == lid
        ]
        lvl_assets = [
            ca for ca in snapshot.custom_assets
            if _obj_level_id(ca, layer_to_level, default_level_id) == lid
        ]
        if any((
            lvl_openings,
            lvl_dim_chains,
            lvl_dims,
            lvl_leaders,
            lvl_texts,
            lvl_polys,
            lvl_circles,
            lvl_arcs,
            lvl_assets,
        )):
            act1_steps.append(
                DemoStep(
                    act=1,
                    phase="2D Drafting — Dimensions & Callouts",
                    kind="place_annotations",
                    duration=0.75,
                    payload={
                        "floor_openings": lvl_openings,
                        "dimension_chains": lvl_dim_chains,
                        "dimensions": lvl_dims,
                        "leader_callouts": lvl_leaders,
                        "texts": lvl_texts,
                        "polylines": lvl_polys,
                        "circles": lvl_circles,
                        "arcs": lvl_arcs,
                        "custom_assets": lvl_assets,
                    },
                )
            )

    # Roof generation
    if snapshot.roofs:
        act1_steps.append(
            DemoStep(
                act=1,
                phase="2D Drafting — Roof Generation",
                kind="select_tool",
                duration=0.14,
                payload={"tool": "design_roof"},
            )
        )
        for roof in snapshot.roofs:
            roof_lvl = _obj_level_id(roof, layer_to_level, default_level_id)
            if getattr(roof, "edges", None):
                for edge in roof.edges:
                    act1_steps.append(
                        DemoStep(
                            act=1,
                            phase="2D Drafting — Roof Generation",
                            kind="mark_roof_edge",
                            duration=0.22,
                            payload={
                                "wall_id": edge.wall_identifier,
                                "edge_type": edge.edge_type,
                                "pitch_rise": edge.pitch_rise,
                                "level_id": roof_lvl,
                            },
                        )
                    )
            act1_steps.append(
                DemoStep(
                    act=1,
                    phase="2D Drafting — Roof Generation",
                    kind="generate_roof",
                    duration=0.65,
                    payload={"roof": roof, "level_id": roof_lvl},
                )
            )

    act1_steps.append(
        DemoStep(
            act=1,
            phase="2D Summary Review",
            kind="finalize_2d",
            duration=1.10,
            payload={},
        )
    )

    # Scale Act 1 step durations smoothly so total Act 1 lands cleanly at TARGET_ACT1_SEC.
    raw_act1 = sum(s.duration for s in act1_steps)
    if raw_act1 > 0.0:
        scale = TARGET_ACT1_SEC / raw_act1
        for step in act1_steps:
            step.duration = max(0.04, step.duration * scale)
        clamped_sum = sum(s.duration for s in act1_steps)
        if clamped_sum > 0.0:
            renorm = TARGET_ACT1_SEC / clamped_sum
            for step in act1_steps:
                step.duration *= renorm
    act1_total = sum(s.duration for s in act1_steps)

    # Act 2 — Native 3D View Exploration (~22.0s)
    level_ids_for_3d = [lv.id for lv in ordered_levels]
    act2_steps: list[DemoStep] = [
        DemoStep(
            act=2,
            phase="3D Switch & Framing",
            kind="enter_3d",
            duration=0.70,
            payload={"time_of_day": 13.5},
        ),
        DemoStep(
            act=2,
            phase="3D Exterior Orbit",
            kind="orbit_3d",
            duration=6.30,
            payload={
                "orbit_dx": 230.0,
                "orbit_dy": -14.0,
                "zoom_delta": 0.6,
                "sun_start": 13.5,
                "sun_end": 14.8,
                "hud": "Native 3D View — Textured PBR & Shadows",
            },
        ),
        DemoStep(
            act=2,
            phase="3D Interior Cutaway",
            kind="toggle_roofs_3d",
            duration=0.35,
            payload={
                "visible": False,
                "auto_hide": True,
                "hud": "Roofs Hidden — Interior Rooms & Cabinetry",
            },
        ),
        DemoStep(
            act=2,
            phase="3D Interior Cutaway",
            kind="orbit_3d",
            duration=4.20,
            payload={
                "orbit_dx": 140.0,
                "orbit_dy": 76.0,
                "pan_dx": 8.0,
                "pan_dy": 4.0,
                "zoom_delta": 2.4,
            },
        ),
        DemoStep(
            act=2,
            phase="3D Interior Cutaway",
            kind="dollhouse_slice_3d",
            duration=3.95,
            payload={
                "level_id": level_ids_for_3d[0] if len(level_ids_for_3d) > 1 else None,
                "orbit_dx": 120.0,
                "orbit_dy": 10.0,
                "zoom_delta": 0.4,
                "hud": (
                    f"Dollhouse Slice — {ordered_levels[0].name}"
                    if len(level_ids_for_3d) > 1
                    else "Interior Fixtures & Finishes"
                ),
            },
        ),
        DemoStep(
            act=2,
            phase="3D Roof Restore & Hero Shot",
            kind="toggle_roofs_3d",
            duration=0.35,
            payload={
                "visible": True,
                "auto_hide": False,
                "dollhouse_level_id": None,
                "hud": "Full Exterior — Three-Quarter Hero View",
            },
        ),
        DemoStep(
            act=2,
            phase="3D Roof Restore & Hero Shot",
            kind="orbit_3d",
            duration=6.15,
            payload={
                "orbit_dx": 155.0,
                "orbit_dy": -72.0,
                "pan_dx": -8.0,
                "pan_dy": -4.0,
                "zoom_delta": -2.6,
                "sun_start": 14.8,
                "sun_end": 14.0,
            },
        ),
    ]
    act2_total = sum(s.duration for s in act2_steps)

    # Act 3 — .glb Export Highlight & Outro (~8.5s)
    plan_stem = snapshot.source_path.stem or "house"
    act3_steps: list[DemoStep] = [
        DemoStep(
            act=3,
            phase="File / Export Menu Highlight",
            kind="open_file_menu",
            duration=1.80,
            payload={},
        ),
        DemoStep(
            act=3,
            phase="Native .glb Export Dialog",
            kind="open_glb_dialog",
            duration=3.40,
            payload={"initial_name": f"{plan_stem}.glb"},
        ),
        DemoStep(
            act=3,
            phase="Hero 3D Outro Hold",
            kind="close_glb_dialog",
            duration=0.60,
            payload={},
        ),
        DemoStep(
            act=3,
            phase="Hero 3D Outro Hold",
            kind="hero_hold",
            duration=2.70,
            payload={"orbit_dx": 32.0},
        ),
    ]
    act3_total = sum(s.duration for s in act3_steps)

    return DemoChoreography(
        snapshot=snapshot,
        steps=act1_steps + act2_steps + act3_steps,
        act1_duration=act1_total,
        act2_duration=act2_total,
        act3_duration=act3_total,
    )


def _copy_wall_properties(src: Wall, dst: Wall) -> None:
    """Copy exact architectural properties from ``src`` onto live ``dst``."""
    dst.width = float(src.width)
    dst.height = float(src.height)
    dst.height_at_end = float(getattr(src, "height_at_end", src.height))
    dst.exterior_wall = bool(src.exterior_wall)
    dst.material = src.material
    dst.interior_finish = src.interior_finish
    dst.exterior_finish = src.exterior_finish
    dst.left_finish = getattr(src, "left_finish", "Drywall")
    dst.right_finish = getattr(src, "right_finish", "Drywall")
    dst.left_color = getattr(src, "left_color", None)
    dst.right_color = getattr(src, "right_color", None)
    dst.left_baseboard = bool(getattr(src, "left_baseboard", False))
    dst.right_baseboard = bool(getattr(src, "right_baseboard", False))
    dst.stud_spacing = src.stud_spacing
    dst.insulation_type = src.insulation_type
    dst.fire_rating = src.fire_rating
    dst.footer = bool(src.footer)
    dst.footer_left_offset = float(src.footer_left_offset)
    dst.footer_right_offset = float(src.footer_right_offset)
    dst.footer_depth = float(src.footer_depth)
    dst.symbolic = bool(getattr(src, "symbolic", False))
    dst.is_curved = bool(getattr(src, "is_curved", False))
    dst.arc_center = getattr(src, "arc_center", None)
    dst.arc_radius = getattr(src, "arc_radius", None)
    dst.visible = bool(getattr(src, "visible", True))
    dst.locked = bool(getattr(src, "locked", False))
    dst.custom_name = getattr(src, "custom_name", "") or ""
    dst.comment = getattr(src, "comment", "") or ""


def _swap_wall_sides(wall: Wall) -> None:
    """Swap left/right finishes and footers when traversing a wall end->start."""
    wall.left_finish, wall.right_finish = wall.right_finish, wall.left_finish
    wall.left_color, wall.right_color = wall.right_color, wall.left_color
    wall.left_baseboard, wall.right_baseboard = (
        wall.right_baseboard,
        wall.left_baseboard,
    )
    wall.footer_left_offset, wall.footer_right_offset = (
        wall.footer_right_offset,
        wall.footer_left_offset,
    )


def _copy_room_properties(src: Room, dst: Room) -> None:
    """Copy exact room metadata, finishes, and tags from ``src`` to ``dst``."""
    dst.points = [tuple(pt) for pt in src.points]
    dst.height = float(src.height)
    dst.ceiling_type = getattr(src, "ceiling_type", "flat") or "flat"
    dst.floor_type = src.floor_type
    dst.floor_pattern = getattr(src, "floor_pattern", "none") or "none"
    dst.pattern_rotation = float(getattr(src, "pattern_rotation", 0.0))
    dst.pattern_scale = float(getattr(src, "pattern_scale", 1.0))
    dst.wall_finish = src.wall_finish
    dst.room_type = src.room_type
    dst.name = src.name
    dst.room_number = getattr(src, "room_number", "") or ""
    dst.show_tag = bool(getattr(src, "show_tag", True))
    dst.show_area = bool(getattr(src, "show_area", True))
    dst.show_perimeter = bool(getattr(src, "show_perimeter", False))
    dst.is_slab = bool(getattr(src, "is_slab", False))
    dst.slab_thickness = float(getattr(src, "slab_thickness", 4.0))
    dst.slab_reinforcement = getattr(src, "slab_reinforcement", "wire_mesh")
    dst.slab_edge_type = getattr(src, "slab_edge_type", "thickened")
    dst.visible = bool(getattr(src, "visible", True))
    dst.locked = bool(getattr(src, "locked", False))
    dst.custom_name = getattr(src, "custom_name", "") or ""
    dst.comment = getattr(src, "comment", "") or ""


def _copy_fixture_properties(src: Fixture, dst: Fixture) -> None:
    """Copy exact fixture geometry and finishes from ``src`` onto live ``dst``."""
    dst.symbol_type = src.symbol_type
    dst.category = src.category
    dst.x = float(src.x)
    dst.y = float(src.y)
    dst.width = float(src.width)
    dst.depth = float(src.depth)
    dst.height = float(src.height)
    dst.rotation = float(src.rotation) % 360.0
    dst.elevation = float(src.elevation)
    dst.mount_surface = src.mount_surface
    dst.base_elevation = float(src.base_elevation)
    dst.has_countertop = bool(src.has_countertop)
    dst.countertop_overhang = float(src.countertop_overhang)
    dst.countertop_thickness = float(src.countertop_thickness)
    dst.countertop_material = src.countertop_material
    dst.has_backsplash = bool(src.has_backsplash)
    dst.door_swing = src.door_swing
    dst.fill_color = src.fill_color
    dst.countertop_color = src.countertop_color
    dst.visible = bool(getattr(src, "visible", True))
    dst.locked = bool(getattr(src, "locked", False))
    dst.custom_name = getattr(src, "custom_name", "") or ""
    dst.comment = getattr(src, "comment", "") or ""


class DemoReplayController:
    """Non-blocking 60 FPS state machine driving the 3-act promo demo."""

    def __init__(
        self,
        app: Any,
        plan_path: str | Path | None = None,
        *,
        speed: float = 1.0,
        exit_on_finish: bool = False,
        on_finished: Callable[[list[ActTimingRecord]], None] | None = None,
    ) -> None:
        self.app = app
        self.canvas = app.canvas
        self.viewport_3d = app.viewport_3d
        self.plan_path = resolve_demo_plan_path(
            str(plan_path) if plan_path is not None else None
        )
        self.snapshot = load_demo_snapshot(self.plan_path)
        self.choreography = build_demo_choreography(self.snapshot)

        self._speed: float = max(0.25, min(8.0, float(speed)))
        self._exit_on_finish: bool = bool(exit_on_finish)
        self._on_finished = on_finished

        self._running: bool = False
        self._paused: bool = False
        self._aborted: bool = False
        self._timer_id: int | None = None
        self._last_wall_clock: float = 0.0
        self._demo_elapsed: float = 0.0

        self._step_index: int = -1
        self._step_elapsed: float = 0.0
        self._step_started_at: float = 0.0
        self._step_initialized: bool = False

        self._cursor_model: tuple[float, float] = (0.0, 0.0)
        self._cursor_start_model: tuple[float, float] = (0.0, 0.0)
        self._cursor_visible: bool = False
        self._click_pulse_age: float = 99.0

        self._wall_map: dict[str, tuple[Wall, bool]] = {}
        self._room_map: dict[str, Room] = {}
        self._layer_map: dict[str, str] = {}
        self._level_map: dict[str, str] = {}

        self._saved_config_vals: dict[str, object] = {}
        self._glb_cancellable: Any = None
        self._key_controller: Any = None

        self._phase_records: list[ActTimingRecord] = []
        self._active_phase_key: tuple[int, str] | None = None
        self._active_phase_start: float = 0.0

        # Per-step transient trackers for smooth interpolation
        self._orbit_applied: dict[str, float] = {}
        self._room_vertex_idx: int = 0
        self._stair_clicked_start: bool = False

    @property
    def speed(self) -> float:
        """Current playback speed multiplier."""
        return self._speed

    @property
    def paused(self) -> bool:
        """Whether playback is currently paused."""
        return self._paused

    def toggle_pause(self) -> bool:
        """Toggle pause/resume state and return the new ``paused`` state."""
        self._paused = not self._paused
        self._last_wall_clock = time.monotonic()
        if hasattr(self.canvas, "queue_draw"):
            self.canvas.queue_draw()
        return self._paused

    def adjust_speed(self, direction: int) -> float:
        """Step playback speed up (``+1``) or down (``-1``) along ``SPEED_LADDER``."""
        cur = self._speed
        if direction > 0:
            higher = [s for s in SPEED_LADDER if s > cur + 1e-6]
            self._speed = higher[0] if higher else SPEED_LADDER[-1]
        elif direction < 0:
            lower = [s for s in SPEED_LADDER if s < cur - 1e-6]
            self._speed = lower[-1] if lower else SPEED_LADDER[0]
        if hasattr(self.canvas, "queue_draw"):
            self.canvas.queue_draw()
        return self._speed

    def start(self) -> None:
        """Initialize workspace, attach shortcuts, and begin the 60 FPS replay loop."""
        if self._running:
            return
        self._running = True
        self._aborted = False
        self._prepare_workspace()
        self._attach_key_controller()
        self._last_wall_clock = time.monotonic()
        self._demo_elapsed = 0.0
        self._step_index = -1
        self._advance_to_next_step()

        from gi.repository import GLib  # noqa: WPS433

        self._timer_id = int(GLib.timeout_add(16, self._on_tick))

    def abort(self) -> None:
        """Cancel timers, close any modal dialog, restore config, and exit demo cleanly."""
        if self._aborted:
            return
        self._aborted = True
        self._running = False
        self._stop_timer()
        self._cancel_glb_dialog()
        self._close_file_menu_if_open()
        self._cleanup_ui_hooks()
        if hasattr(self.canvas, "update_hint"):
            self.canvas.update_hint("Demo replay cancelled — interactive mode restored")

    def _stop_timer(self) -> None:
        if self._timer_id is not None:
            from gi.repository import GLib  # noqa: WPS433

            try:
                GLib.source_remove(self._timer_id)
            except Exception:
                pass
            self._timer_id = None

    def _cancel_glb_dialog(self) -> None:
        if self._glb_cancellable is not None:
            try:
                self._glb_cancellable.cancel()
            except Exception:
                pass
            self._glb_cancellable = None

    def _close_file_menu_if_open(self) -> None:
        btn = getattr(self.app, "file_menu_button", None)
        if btn is not None and hasattr(btn, "popdown"):
            try:
                btn.popdown()
            except Exception:
                pass

    def _attach_key_controller(self) -> None:
        win = getattr(self.app, "window", None)
        if win is None:
            return
        from gi.repository import Gtk  # noqa: WPS433

        ctrl = Gtk.EventControllerKey.new()
        ctrl.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        ctrl.connect("key-pressed", self._on_key_pressed)
        win.add_controller(ctrl)
        self._key_controller = ctrl

    def _detach_key_controller(self) -> None:
        win = getattr(self.app, "window", None)
        if win is not None and self._key_controller is not None:
            try:
                win.remove_controller(self._key_controller)
            except Exception:
                pass
            self._key_controller = None

    def _on_key_pressed(
        self, _ctrl: object, keyval: int, _keycode: int, _state: object
    ) -> bool:
        from gi.repository import Gdk  # noqa: WPS433

        if keyval == Gdk.KEY_space:
            self.toggle_pause()
            return True
        if keyval == Gdk.KEY_Up:
            self.adjust_speed(+1)
            return True
        if keyval == Gdk.KEY_Down:
            self.adjust_speed(-1)
            return True
        if keyval == Gdk.KEY_Escape:
            self.abort()
            return True
        return False

    def _prepare_workspace(self) -> None:
        """Reset canvas, configure levels/layers, fit zoom, and override prompt settings."""
        cfg = self.canvas.config
        for key, demo_val in (
            ("WALL_NEAR_FOOT_BEHAVIOR", "auto"),
            ("WALL_AUTO_SNAP_NEAR_FOOT", False),
            ("WALL_QUANTIZE_INCH", 0.0),
        ):
            if hasattr(cfg, key):
                self._saved_config_vals[key] = getattr(cfg, key)
            setattr(cfg, key, demo_val)

        self.app.clear_canvas_and_reset()
        self.app.current_filepath = None
        self.app._project_display_name = self.snapshot.source_path.stem
        self.app._update_window_title()

        # Recreate levels and layers matching the target plan
        self._level_map.clear()
        self._layer_map.clear()
        self.canvas.levels = []
        for idx, src_lvl in enumerate(
            sorted(
                self.snapshot.levels,
                key=lambda lv: (float(getattr(lv, "elevation", 0.0)), lv.id),
            )
        ):
            lvl_copy = Level(
                id=src_lvl.id,
                name=src_lvl.name,
                elevation=float(src_lvl.elevation),
                height=float(src_lvl.height),
                floor_thickness=float(getattr(src_lvl, "floor_thickness", 10.0)),
            )
            self.canvas.levels.append(lvl_copy)
            self.canvas.existing_ids.append(lvl_copy.id)
            self._level_map[src_lvl.id] = lvl_copy.id
            if idx == 0:
                self.canvas.active_level_id = lvl_copy.id

        if not self.canvas.levels:
            fallback_lvl = Level(id="level_0", name="Level 1", elevation=0.0)
            self.canvas.levels.append(fallback_lvl)
            self.canvas.active_level_id = fallback_lvl.id
            self._level_map["level_0"] = fallback_lvl.id

        self.canvas.layers = []
        for idx, src_layer in enumerate(self.snapshot.layers):
            layer_copy = Layer(
                id=src_layer.id,
                name=src_layer.name,
                visible=True,
                locked=False,
                opacity=float(getattr(src_layer, "opacity", 1.0)),
                level_id=getattr(src_layer, "level_id", "") or "",
            )
            self.canvas.layers.append(layer_copy)
            self.canvas.existing_ids.append(layer_copy.id)
            self._layer_map[src_layer.id] = layer_copy.id
            if idx == 0:
                self.canvas.active_layer_id = layer_copy.id

        if not self.canvas.layers:
            default_layer = Layer(
                id="layer_0",
                name="Level 1 — Plan",
                visible=True,
                locked=False,
                opacity=1.0,
                level_id=self.canvas.active_level_id,
            )
            self.canvas.layers.append(default_layer)
            self.canvas.active_layer_id = default_layer.id

        self.canvas.cut_lower_ceiling_under_stairs = (
            self.snapshot.cut_lower_ceiling_under_stairs
        )
        self.canvas.north_angle = self.snapshot.north_angle
        self.canvas.show_all_levels = False
        self.canvas.set_active_level(self.canvas.active_level_id)

        if hasattr(self.app, "_refresh_sidebar_layers"):
            self.app._refresh_sidebar_layers()

        # Fit 2D viewport cleanly around the full plan
        bounds = compute_plan_bounds(self.snapshot)
        alloc_w = float(self.canvas.get_width() or getattr(cfg, "WINDOW_WIDTH", 1200))
        alloc_h = float(self.canvas.get_height() or getattr(cfg, "WINDOW_HEIGHT", 800))
        ppi = float(getattr(cfg, "PIXELS_PER_INCH", 2.0))
        zoom, ox, oy = compute_canvas_fit(bounds, alloc_w, alloc_h, ppi)
        self.canvas.zoom = zoom
        self.canvas.offset_x = ox
        self.canvas.offset_y = oy

        cx = 0.5 * (bounds[0] + bounds[2])
        cy = 0.5 * (bounds[1] + bounds[3])
        self._cursor_model = (cx, cy)
        self._cursor_visible = True
        self.canvas._demo_overlay_draw = self._draw_canvas_overlay

        # Ensure PropertiesDock shows live summary right away
        if hasattr(self.app, "properties_dock") and self.app.properties_dock:
            self.app.properties_dock.refresh_tabs([])
        self.canvas.queue_draw()

    def _cleanup_ui_hooks(self) -> None:
        cfg = self.canvas.config
        for key, orig_val in self._saved_config_vals.items():
            setattr(cfg, key, orig_val)
        self._saved_config_vals.clear()

        if hasattr(self.canvas, "_demo_overlay_draw"):
            self.canvas._demo_overlay_draw = None
        self._cursor_visible = False
        if hasattr(self.canvas, "queue_draw"):
            self.canvas.queue_draw()
        self._detach_key_controller()

    def _model_to_device(self, pt: tuple[float, float]) -> tuple[float, float]:
        ppi = float(getattr(self.canvas.config, "PIXELS_PER_INCH", 2.0))
        return self.canvas.model_to_device(pt[0], pt[1], ppi)

    def _emit_motion_at(self, model_pt: tuple[float, float]) -> None:
        self._cursor_model = (float(model_pt[0]), float(model_pt[1]))
        dx, dy = self._model_to_device(self._cursor_model)
        self.canvas.on_motion(None, dx, dy)

    def _emit_click_at(self, model_pt: tuple[float, float], n_press: int = 1) -> None:
        self._cursor_model = (float(model_pt[0]), float(model_pt[1]))
        self._click_pulse_age = 0.0
        dx, dy = self._model_to_device(self._cursor_model)
        self.canvas.on_click(None, n_press, dx, dy)

    def _set_active_layer_for_source(self, source_layer_id: str) -> None:
        if source_layer_id and source_layer_id in self._layer_map:
            self.canvas.active_layer_id = self._layer_map[source_layer_id]

    def _draw_canvas_overlay(self, cr: Any, _width: int, _height: int) -> None:
        """Render clean virtual pointer, click pulse, and snap badge in device space."""
        if not self._cursor_visible and not self._paused and abs(self._speed - 1.0) < 1e-3:
            return

        cr.new_path()
        if self._cursor_visible:
            cx, cy = self._model_to_device(self._cursor_model)

            # Expanding click ripple
            if self._click_pulse_age < 0.28:
                u = self._click_pulse_age / 0.28
                radius = 5.0 + 19.0 * u
                alpha = 0.75 * (1.0 - u)
                cr.save()
                cr.new_path()
                cr.set_source_rgba(0.10, 0.55, 0.92, alpha)
                cr.set_line_width(2.0)
                cr.arc(cx, cy, radius, 0, 2.0 * math.pi)
                cr.stroke()
                cr.restore()

            # Snap ring + compact badge when snapping is active
            snap_type = getattr(self.canvas, "snap_type", "none") or "none"
            if snap_type not in ("none", ""):
                badge_map = {
                    "endpoint": "Endpoint",
                    "midpoint": "Midpoint",
                    "wall_centerline": "Centerline",
                    "face_flush": "Flush",
                    "wall_edge": "Wall Edge",
                    "alignment": "Align",
                    "perpendicular": "90°",
                    "axis": "Ortho",
                    "angle": "Angle",
                    "grid": "Grid",
                    "tangent": "Tangent",
                }
                badge = badge_map.get(snap_type, snap_type.title())
                cr.save()
                cr.new_path()
                cr.set_source_rgba(0.08, 0.68, 0.48, 0.85)
                cr.set_line_width(2.0)
                cr.arc(cx, cy, 8.0, 0, 2.0 * math.pi)
                cr.stroke()
                cr.select_font_face("Sans", 0, 1)
                cr.set_font_size(11.0)
                ext = cr.text_extents(badge)
                bx = cx + 16.0
                by = cy - 14.0
                pad_x, pad_y = 6.0, 3.0
                cr.set_source_rgba(0.10, 0.14, 0.20, 0.82)
                cr.rectangle(
                    bx - pad_x,
                    by - ext.height - pad_y,
                    ext.width + 2.0 * pad_x,
                    ext.height + 2.0 * pad_y,
                )
                cr.fill()
                cr.set_source_rgb(0.95, 0.99, 0.98)
                cr.move_to(bx, by)
                cr.show_text(badge)
                cr.restore()

            # Crisp vector cursor arrow
            arrow = [
                (0.0, 0.0),
                (0.0, 17.0),
                (4.2, 13.4),
                (7.2, 20.0),
                (9.6, 18.8),
                (6.6, 12.2),
                (11.8, 12.2),
            ]
            cr.save()
            cr.translate(cx, cy)
            # Drop shadow
            cr.move_to(arrow[0][0] + 1.2, arrow[0][1] + 1.5)
            for ax, ay in arrow[1:]:
                cr.line_to(ax + 1.2, ay + 1.5)
            cr.close_path()
            cr.set_source_rgba(0.0, 0.0, 0.0, 0.28)
            cr.fill()

            cr.move_to(arrow[0][0], arrow[0][1])
            for ax, ay in arrow[1:]:
                cr.line_to(ax, ay)
            cr.close_path()
            cr.set_source_rgb(1.0, 1.0, 1.0)
            cr.fill_preserve()
            cr.set_source_rgb(0.12, 0.14, 0.18)
            cr.set_line_width(1.6)
            cr.stroke()
            cr.restore()

        # Subtle recording control pill only when paused or non-1.0x speed
        if self._paused or abs(self._speed - 1.0) > 1e-3:
            status_parts: list[str] = []
            if self._paused:
                status_parts.append("PAUSED (Space to resume)")
            if abs(self._speed - 1.0) > 1e-3:
                status_parts.append(f"{self._speed:g}x")
            label = "  •  ".join(status_parts)
            cr.save()
            cr.select_font_face("Sans", 0, 1)
            cr.set_font_size(12.0)
            ext = cr.text_extents(label)
            px, py = 42.0, float(_height) - 18.0
            cr.set_source_rgba(0.08, 0.10, 0.14, 0.80)
            cr.rectangle(px - 8.0, py - ext.height - 5.0, ext.width + 16.0, ext.height + 10.0)
            cr.fill()
            cr.set_source_rgb(1.0, 1.0, 1.0)
            cr.move_to(px, py)
            cr.show_text(label)
            cr.restore()

    def _on_tick(self) -> bool:
        if self._aborted or not self._running:
            self._timer_id = None
            return False

        now = time.monotonic()
        raw_dt = min(0.05, max(0.0, now - self._last_wall_clock))
        self._last_wall_clock = now
        if self._paused:
            return True

        dt = raw_dt * self._speed
        self._demo_elapsed += dt
        self._click_pulse_age += raw_dt

        while self._running and not self._aborted:
            if self._step_index >= len(self.choreography.steps):
                self._finish_replay()
                return False

            step = self.choreography.steps[self._step_index]
            if not self._step_initialized:
                self._step_initialized = True
                self._step_elapsed = 0.0
                self._begin_step(step)

            self._step_elapsed += dt
            u = 1.0 if step.duration <= 1e-6 else min(1.0, self._step_elapsed / step.duration)
            ready_to_finish = self._update_step(step, u, dt)

            if self._step_elapsed >= step.duration and ready_to_finish:
                overflow = max(0.0, self._step_elapsed - step.duration)
                boundary_elapsed = self._demo_elapsed - overflow
                self._end_step(step)
                self._advance_to_next_step(boundary_elapsed=boundary_elapsed)
                if overflow <= 1e-6:
                    break
                dt = overflow
                continue
            break

        return True

    def _advance_to_next_step(self, boundary_elapsed: float | None = None) -> None:
        stamp = self._demo_elapsed if boundary_elapsed is None else boundary_elapsed
        self._step_index += 1
        self._step_elapsed = 0.0
        self._step_initialized = False
        if self._step_index < len(self.choreography.steps):
            nxt = self.choreography.steps[self._step_index]
            key = (nxt.act, nxt.phase)
            if key != self._active_phase_key:
                if self._active_phase_key is not None:
                    self._phase_records.append(
                        ActTimingRecord(
                            act=self._active_phase_key[0],
                            label=self._active_phase_key[1],
                            start_sec=self._active_phase_start,
                            end_sec=stamp,
                        )
                    )
                self._active_phase_key = key
                self._active_phase_start = stamp
        else:
            if self._active_phase_key is not None:
                self._phase_records.append(
                    ActTimingRecord(
                        act=self._active_phase_key[0],
                        label=self._active_phase_key[1],
                        start_sec=self._active_phase_start,
                        end_sec=stamp,
                    )
                )
                self._active_phase_key = None

    def _finish_replay(self) -> None:
        self._running = False
        self._timer_id = None
        self._cleanup_ui_hooks()
        report = format_timestamp_report(self._phase_records)
        print(report)
        if self._on_finished is not None:
            self._on_finished(list(self._phase_records))
        if self._exit_on_finish:
            from gi.repository import GLib  # noqa: WPS433

            GLib.timeout_add(300, lambda: (self.app.quit(), False)[1])

    def _begin_step(self, step: DemoStep) -> None:
        kind = step.kind
        payload = step.payload
        self._cursor_start_model = self._cursor_model
        self._orbit_applied = {
            "orbit_dx": 0.0,
            "orbit_dy": 0.0,
            "pan_dx": 0.0,
            "pan_dy": 0.0,
            "zoom_delta": 0.0,
        }
        self._room_vertex_idx = 0
        self._stair_clicked_start = False

        if kind == "select_tool":
            self.app.select_tool_for_demo(str(payload["tool"]))
        elif kind == "switch_level":
            lid = str(payload["level_id"])
            self.canvas.set_active_level(lid)
            if payload.get("ghost_below"):
                if hasattr(self.canvas, "set_ghost_level"):
                    self.canvas.set_ghost_level("below")
                else:
                    self.canvas.ghost_level_id = "below"
            if hasattr(self.app, "_refresh_sidebar_layers"):
                self.app._refresh_sidebar_layers()
            self.canvas.queue_draw()
        elif kind == "wall_start":
            self._set_active_layer_for_source(str(payload.get("layer_id", "")))
            pt = payload["point"]
            self._emit_click_at(pt, n_press=1)
            if self.canvas.current_wall is not None:
                self.canvas.current_wall.start = pt
                self.canvas.current_wall.end = pt
        elif kind == "place_fixture":
            fx: Fixture = payload["fixture"]
            self._set_active_layer_for_source(fx.layer_id)
            self.canvas.active_fixture_type = fx.symbol_type
            self.canvas.active_fixture_rotation = fx.rotation
        elif kind == "enter_3d":
            self._cursor_visible = False
            self.canvas.queue_draw()
            btn_3d = getattr(self.app, "_view_mode_buttons", {}).get("3d")
            if btn_3d is not None:
                btn_3d.set_active(True)
            else:
                self.app.set_view_mode("3d")
            self.viewport_3d.mark_dirty()
            self._orbit_applied["configured"] = 0.0
        elif kind == "toggle_roofs_3d":
            if "dollhouse_level_id" in payload:
                self.viewport_3d.demo_set_dollhouse_level(payload["dollhouse_level_id"])
            self.viewport_3d.demo_set_roofs_visible(bool(payload.get("visible", True)))
            self.viewport_3d.demo_set_auto_hide_roofs(bool(payload.get("auto_hide", False)))
            if payload.get("hud"):
                self.viewport_3d.demo_set_hud_message(str(payload["hud"]))
        elif kind == "dollhouse_slice_3d":
            lvl_id = payload.get("level_id")
            if lvl_id:
                self.viewport_3d.demo_set_dollhouse_level(str(lvl_id))
            if payload.get("hud"):
                self.viewport_3d.demo_set_hud_message(str(payload["hud"]))
        elif kind == "orbit_3d" and payload.get("hud"):
            self.viewport_3d.demo_set_hud_message(str(payload["hud"]))
        elif kind == "open_file_menu":
            self.viewport_3d.demo_set_hud_message("")
            btn = getattr(self.app, "file_menu_button", None)
            if btn is not None and hasattr(btn, "popup"):
                btn.popup()
        elif kind == "open_glb_dialog":
            self._close_file_menu_if_open()
            from gi.repository import Gio  # noqa: WPS433

            self._glb_cancellable = Gio.Cancellable()
            self.app.show_export_glb_dialog(
                cancellable=self._glb_cancellable,
                initial_name=str(payload.get("initial_name", "house.glb")),
            )
        elif kind == "close_glb_dialog":
            self._cancel_glb_dialog()

    def _update_step(self, step: DemoStep, u: float, _dt: float) -> bool:
        kind = step.kind
        payload = step.payload
        eu = ease_in_out(u)

        if kind == "move_cursor":
            tx, ty = payload["target"]
            sx, sy = self._cursor_start_model
            self._emit_motion_at((sx + (tx - sx) * eu, sy + (ty - sy) * eu))
            return True

        if kind == "wall_segment":
            seg: WallStepPlan = payload["seg"]
            sx, sy = seg.start
            ex, ey = seg.end
            self._emit_motion_at((sx + (ex - sx) * eu, sy + (ey - sy) * eu))
            return True

        if kind in ("place_opening", "place_fixture", "mark_roof_edge"):
            if kind == "mark_roof_edge":
                entry = self._wall_map.get(str(payload["wall_id"]))
                if entry is None:
                    return True
                live_wall, _ = entry
                tx = 0.5 * (float(live_wall.start[0]) + float(live_wall.end[0]))
                ty = 0.5 * (float(live_wall.start[1]) + float(live_wall.end[1]))
            else:
                tx, ty = payload["target"] if kind == "place_opening" else (
                    float(payload["fixture"].x),
                    float(payload["fixture"].y),
                )
            sx, sy = self._cursor_start_model
            self._emit_motion_at((sx + (tx - sx) * eu, sy + (ty - sy) * eu))
            return True

        if kind == "place_room":
            rm: Room = payload["room"]
            pts = rm.points
            n_pts = len(pts)
            if n_pts < 3:
                return True
            target_idx = min(n_pts - 1, int(u * n_pts))
            while self._room_vertex_idx < target_idx:
                v_pt = pts[self._room_vertex_idx]
                self._emit_motion_at(v_pt)
                self._emit_click_at(v_pt, n_press=1)
                if self.canvas.current_room_points:
                    self.canvas.current_room_points[-1] = tuple(v_pt)
                self._room_vertex_idx += 1
            cur_target = pts[min(self._room_vertex_idx, n_pts - 1)]
            prev_pt = (
                pts[self._room_vertex_idx - 1]
                if self._room_vertex_idx > 0
                else self._cursor_start_model
            )
            local_u = (u * n_pts) - self._room_vertex_idx
            leu = ease_in_out(local_u)
            self._emit_motion_at((
                prev_pt[0] + (cur_target[0] - prev_pt[0]) * leu,
                prev_pt[1] + (cur_target[1] - prev_pt[1]) * leu,
            ))
            return True

        if kind == "place_stair":
            st: Stair = payload["stair"]
            if not self._stair_clicked_start:
                self._set_active_layer_for_source(st.layer_id)
                self._emit_motion_at(st.start_point)
                self._emit_click_at(st.start_point, n_press=1)
                self._stair_clicked_start = True
            run_dist = min(float(st.total_run), 72.0)
            ex = st.start_point[0] + run_dist * math.cos(st.direction_angle)
            ey = st.start_point[1] + run_dist * math.sin(st.direction_angle)
            self._emit_motion_at((
                st.start_point[0] + (ex - st.start_point[0]) * eu,
                st.start_point[1] + (ey - st.start_point[1]) * eu,
            ))
            return True

        if kind == "enter_3d":
            if not self.viewport_3d.is_ready_for_camera():
                return False
            if self._orbit_applied.get("configured", 0.0) < 0.5:
                self.viewport_3d.sync_from_canvas()
                self.viewport_3d.demo_reset_camera_preset("iso")
                self.viewport_3d.demo_set_render_style("textured")
                self.viewport_3d.demo_set_auto_hide_roofs(False)
                self.viewport_3d.demo_set_time_of_day(float(payload.get("time_of_day", 13.5)))
                self._orbit_applied["configured"] = 1.0
            return True

        if kind in ("orbit_3d", "dollhouse_slice_3d", "hero_hold"):
            if not self.viewport_3d.is_ready_for_camera():
                return True
            deltas: dict[str, float] = {}
            for key in ("orbit_dx", "orbit_dy", "pan_dx", "pan_dy", "zoom_delta"):
                total = float(payload.get(key, 0.0))
                target_val = total * eu
                step_val = target_val - self._orbit_applied.get(key, 0.0)
                self._orbit_applied[key] = target_val
                deltas[key] = step_val
            self.viewport_3d.demo_step_camera(**deltas)
            if "sun_start" in payload and "sun_end" in payload:
                s0 = float(payload["sun_start"])
                s1 = float(payload["sun_end"])
                self.viewport_3d.demo_set_time_of_day(s0 + (s1 - s0) * eu)
            return True

        return True

    def _end_step(self, step: DemoStep) -> None:
        kind = step.kind
        payload = step.payload

        if kind == "wall_segment":
            seg: WallStepPlan = payload["seg"]
            self._set_active_layer_for_source(seg.source_wall.layer_id)
            if self.canvas.current_wall is not None:
                self.canvas.current_wall.start = seg.start
            self._emit_motion_at(seg.end)
            self._emit_click_at(seg.end, n_press=1)

            if self.canvas.walls:
                live_wall = self.canvas.walls[-1]
                live_wall.start = seg.start
                live_wall.end = seg.end
                _copy_wall_properties(seg.source_wall, live_wall)
                if seg.reversed_from_source:
                    _swap_wall_sides(live_wall)
                live_wall.layer_id = self._layer_map.get(
                    seg.source_wall.layer_id, self.canvas.active_layer_id
                )
                self._wall_map[seg.source_wall.identifier] = (
                    live_wall,
                    seg.reversed_from_source,
                )
            if self.canvas.current_wall is not None:
                self.canvas.current_wall.start = seg.end
                self.canvas.current_wall.end = seg.end
            self.canvas.emit("content-changed")
            self.canvas.queue_draw()

        elif kind == "wall_finish_chain":
            end_pt = payload["end"]
            self._emit_click_at(end_pt, n_press=2)
            if getattr(self.canvas, "drawing_wall", False):
                if self.canvas.walls:
                    self.canvas.wall_sets.append(self.canvas.walls.copy())
                self.canvas.walls = []
                self.canvas.current_wall = None
                self.canvas.drawing_wall = False
                self.canvas.snap_type = "none"
                self.canvas.alignment_candidate = None
                self.canvas.raw_current_end = None
                self.canvas.save_state()
                self.canvas.emit("content-changed")
                self.canvas.queue_draw()

        elif kind == "place_opening":
            op_kind = str(payload["kind"])
            src_wall: Wall = payload["source_wall"]
            src_op = payload["opening"]
            ratio = float(payload["ratio"])
            entry = self._wall_map.get(src_wall.identifier)
            if entry is None:
                return
            live_wall, was_reversed = entry
            eff_ratio = (1.0 - ratio) if was_reversed else ratio
            target_pt = _opening_model_point(src_wall, ratio, reversed_from_source=False)
            self._set_active_layer_for_source(getattr(src_op, "layer_id", ""))
            self._emit_motion_at(target_pt)

            lst = self.canvas.doors if op_kind == "door" else self.canvas.windows
            before_len = len(lst)
            self._emit_click_at(target_pt, n_press=1)

            if len(lst) > before_len:
                _, live_op, _ = lst[-1]
                _copy_opening_properties(src_op, live_op)
                live_op.layer_id = self._layer_map.get(
                    getattr(src_op, "layer_id", ""), self.canvas.active_layer_id
                )
                lst[-1] = (live_wall, live_op, eff_ratio)
            else:
                cloned = copy.deepcopy(src_op)
                cloned.identifier = self.canvas.generate_identifier(
                    op_kind, self.canvas.existing_ids
                )
                self.canvas.existing_ids.append(cloned.identifier)
                cloned.layer_id = self._layer_map.get(
                    getattr(src_op, "layer_id", ""), self.canvas.active_layer_id
                )
                lst.append((live_wall, cloned, eff_ratio))
                self.canvas.save_state()
            self.canvas.emit("content-changed")
            self.canvas.queue_draw()

        elif kind == "place_room":
            rm: Room = payload["room"]
            self._set_active_layer_for_source(rm.layer_id)
            while self._room_vertex_idx < len(rm.points):
                v_pt = rm.points[self._room_vertex_idx]
                self._emit_motion_at(v_pt)
                self._emit_click_at(v_pt, n_press=1)
                if self.canvas.current_room_points:
                    self.canvas.current_room_points[-1] = tuple(v_pt)
                self._room_vertex_idx += 1

            before_rooms = len(self.canvas.rooms)
            self._emit_click_at(rm.points[-1], n_press=2)
            if len(self.canvas.rooms) == before_rooms and self.canvas.current_room_points:
                self.canvas.finalize_room()
            if len(self.canvas.rooms) > before_rooms:
                live_room = self.canvas.rooms[-1]
                _copy_room_properties(rm, live_room)
                live_room.layer_id = self._layer_map.get(
                    rm.layer_id, self.canvas.active_layer_id
                )
                self._room_map[rm.identifier] = live_room
                sync_stair_holes(self.canvas)
                self.canvas.emit("content-changed")
                self.canvas.queue_draw()

        elif kind == "place_stair":
            st: Stair = payload["stair"]
            self._set_active_layer_for_source(st.layer_id)
            run_dist = min(float(st.total_run), 72.0)
            ex = st.start_point[0] + run_dist * math.cos(st.direction_angle)
            ey = st.start_point[1] + run_dist * math.sin(st.direction_angle)
            before_stairs = len(self.canvas.stairs)
            self._emit_click_at((ex, ey), n_press=1)
            if len(self.canvas.stairs) > before_stairs:
                live_st = self.canvas.stairs[-1]
                _copy_stair_properties(st, live_st, self._level_map, self._layer_map)
                sync_stair_holes(self.canvas)
                self.canvas.emit("content-changed")
                self.canvas.queue_draw()

        elif kind == "place_fixture":
            fx: Fixture = payload["fixture"]
            self._set_active_layer_for_source(fx.layer_id)
            self.canvas.active_fixture_type = fx.symbol_type
            self.canvas.active_fixture_rotation = fx.rotation
            self._emit_motion_at((fx.x, fx.y))
            before_fx = len(self.canvas.fixtures)
            self._emit_click_at((fx.x, fx.y), n_press=1)
            if len(self.canvas.fixtures) > before_fx:
                live_fx = self.canvas.fixtures[-1]
                _copy_fixture_properties(fx, live_fx)
                live_fx.layer_id = self._layer_map.get(
                    fx.layer_id, self.canvas.active_layer_id
                )
                self.canvas.emit("content-changed")
                self.canvas.queue_draw()

        elif kind == "place_annotations":
            _place_level_annotations(
                self.canvas, payload, self._layer_map, self._level_map
            )
            self.canvas.emit("content-changed")
            self.canvas.queue_draw()

        elif kind == "mark_roof_edge":
            entry = self._wall_map.get(str(payload["wall_id"]))
            if entry is not None:
                live_wall, _ = entry
                etype = str(payload["edge_type"])
                markings = self.canvas.get_walls_marked_for_roof()
                markings[live_wall.identifier] = etype
                if payload.get("pitch_rise") is not None:
                    live_wall.pitch_rise = float(payload["pitch_rise"])
                self.canvas.queue_draw()

        elif kind == "generate_roof":
            src_roof: Roof = payload["roof"]
            _generate_roof_for_demo(
                self.canvas,
                src_roof,
                self._wall_map,
                self._room_map,
                self._layer_map,
            )

        elif kind == "finalize_2d":
            if hasattr(self.canvas, "set_ghost_level"):
                self.canvas.set_ghost_level(None)
            else:
                self.canvas.ghost_level_id = None
            self.canvas.selected_items = []
            self.app.select_tool_for_demo("pointer")
            self.canvas.emit("selection-changed", [])
            self.canvas.emit("content-changed")
            self.canvas.queue_draw()


def _copy_opening_properties(src: Any, dst: Any) -> None:
    if isinstance(src, Door):
        dst.door_type = src.door_type
        dst.swing = src.swing
        dst.orientation = src.orientation
    elif isinstance(src, Window):
        dst.window_type = src.window_type
    dst.width = float(src.width)
    dst.height = float(src.height)
    dst.visible = bool(getattr(src, "visible", True))
    dst.locked = bool(getattr(src, "locked", False))
    dst.custom_name = getattr(src, "custom_name", "") or ""
    dst.comment = getattr(src, "comment", "") or ""


def _copy_stair_properties(
    src: Stair,
    dst: Stair,
    level_map: dict[str, str],
    layer_map: dict[str, str],
) -> None:
    dst.start_point = tuple(src.start_point)
    dst.direction_angle = float(src.direction_angle)
    dst.stair_type = src.stair_type
    dst.width = float(src.width)
    dst.num_steps = int(src.num_steps)
    dst.riser_height = float(src.riser_height)
    dst.tread_depth = float(src.tread_depth)
    dst.total_rise = float(src.total_rise)
    dst.total_run = float(src.total_run)
    dst.start_level_id = level_map.get(src.start_level_id, src.start_level_id)
    dst.end_level_id = level_map.get(src.end_level_id, src.end_level_id)
    dst.has_opening_railing = bool(src.has_opening_railing)
    dst.rail_height = float(getattr(src, "rail_height", 36.0))
    dst.layer_id = layer_map.get(src.layer_id, dst.layer_id)
    dst.visible = bool(getattr(src, "visible", True))
    dst.locked = bool(getattr(src, "locked", False))
    dst.custom_name = getattr(src, "custom_name", "") or ""
    dst.comment = getattr(src, "comment", "") or ""


def _place_level_annotations(
    canvas: Any,
    payload: dict[str, Any],
    layer_map: dict[str, str],
    level_map: dict[str, str],
) -> None:
    """Copy floor openings, dimension chains, callouts, texts, and assets onto ``canvas``."""
    for fo in payload.get("floor_openings", ()):
        cloned = copy.deepcopy(fo)
        cloned.identifier = canvas.generate_identifier("opening", canvas.existing_ids)
        canvas.existing_ids.append(cloned.identifier)
        cloned.layer_id = layer_map.get(fo.layer_id, canvas.active_layer_id)
        canvas.floor_openings.append(cloned)

    for dc in payload.get("dimension_chains", ()):
        cloned = copy.deepcopy(dc)
        cloned.identifier = canvas.generate_identifier("dim_chain", canvas.existing_ids)
        canvas.existing_ids.append(cloned.identifier)
        cloned.layer_id = layer_map.get(dc.layer_id, canvas.active_layer_id)
        canvas.dimension_chains.append(cloned)

    for dm in payload.get("dimensions", ()):
        cloned = copy.deepcopy(dm)
        cloned.identifier = canvas.generate_identifier("dimension", canvas.existing_ids)
        canvas.existing_ids.append(cloned.identifier)
        cloned.layer_id = layer_map.get(dm.layer_id, canvas.active_layer_id)
        canvas.dimensions.append(cloned)

    for lc in payload.get("leader_callouts", ()):
        cloned = copy.deepcopy(lc)
        cloned.identifier = canvas.generate_identifier("leader", canvas.existing_ids)
        canvas.existing_ids.append(cloned.identifier)
        cloned.layer_id = layer_map.get(lc.layer_id, canvas.active_layer_id)
        canvas.leader_callouts.append(cloned)

    for tx in payload.get("texts", ()):
        cloned = copy.deepcopy(tx)
        cloned.identifier = canvas.generate_identifier("text", canvas.existing_ids)
        canvas.existing_ids.append(cloned.identifier)
        cloned.layer_id = layer_map.get(tx.layer_id, canvas.active_layer_id)
        canvas.texts.append(cloned)

    polys = payload.get("polylines", ())
    if polys:
        p_group: list[Polyline] = []
        for pl in polys:
            cloned = copy.deepcopy(pl)
            cloned.identifier = canvas.generate_identifier("polyline", canvas.existing_ids)
            canvas.existing_ids.append(cloned.identifier)
            cloned.layer_id = layer_map.get(pl.layer_id, canvas.active_layer_id)
            p_group.append(cloned)
        canvas.polyline_sets.append(p_group)

    for c in payload.get("circles", ()):
        cloned = copy.deepcopy(c)
        cloned.identifier = canvas.generate_identifier("circle", canvas.existing_ids)
        canvas.existing_ids.append(cloned.identifier)
        cloned.layer_id = layer_map.get(c.layer_id, canvas.active_layer_id)
        canvas.circles.append(cloned)

    for a in payload.get("arcs", ()):
        cloned = copy.deepcopy(a)
        cloned.identifier = canvas.generate_identifier("arc", canvas.existing_ids)
        canvas.existing_ids.append(cloned.identifier)
        cloned.layer_id = layer_map.get(a.layer_id, canvas.active_layer_id)
        canvas.arcs.append(cloned)

    for ca in payload.get("custom_assets", ()):
        cloned = copy.deepcopy(ca)
        cloned.identifier = canvas.generate_identifier("asset", canvas.existing_ids)
        canvas.existing_ids.append(cloned.identifier)
        cloned.layer_id = layer_map.get(ca.layer_id, canvas.active_layer_id)
        cloned.level_id = level_map.get(ca.level_id, ca.level_id)
        canvas.custom_assets.append(cloned)

    if payload.get("floor_openings"):
        sync_stair_holes(canvas)


def _generate_roof_for_demo(
    canvas: Any,
    src_roof: Roof,
    wall_map: dict[str, tuple[Wall, bool]],
    room_map: dict[str, Room],
    layer_map: dict[str, str],
) -> Roof | None:
    """Generate a live roof using EstiSketch's native roof solver and events."""
    live_roof: Roof | None = None
    if getattr(src_roof, "edges", None):
        markings = canvas.get_walls_marked_for_roof()
        markings.clear()
        for edge in src_roof.edges:
            entry = wall_map.get(edge.wall_identifier)
            if entry is not None:
                markings[entry[0].identifier] = edge.edge_type
        live_roof = canvas.generate_roof_from_marked_walls(
            pitch_rise=src_roof.pitch_rise,
            pitch_run=src_roof.pitch_run,
            overhang=float(src_roof.overhang),
            material=src_roof.material,
        )
    elif getattr(src_roof, "roof_type", "") == "shed" and getattr(
        src_roof, "source_room_id", ""
    ):
        live_room = room_map.get(src_roof.source_room_id)
        if live_room is not None and hasattr(canvas, "generate_shed_roof_from_room"):
            live_roof = canvas.generate_shed_roof_from_room(
                live_room,
                pitch_rise=float(src_roof.pitch_rise),
                pitch_run=float(src_roof.pitch_run),
                overhang=float(src_roof.overhang),
                material=src_roof.material,
                eave_height=src_roof.eave_height,
                eave_edge_index=int(getattr(src_roof, "shed_eave_edge_index", 0) or 0),
            )

    if live_roof is None:
        cloned = copy.deepcopy(src_roof)
        cloned.identifier = canvas.generate_identifier("roof", canvas.existing_ids)
        canvas.existing_ids.append(cloned.identifier)
        cloned.layer_id = layer_map.get(src_roof.layer_id, canvas.active_layer_id)
        cloned.edges = [
            RoofEdge(
                wall_identifier=(
                    wall_map[e.wall_identifier][0].identifier
                    if e.wall_identifier in wall_map
                    else e.wall_identifier
                ),
                edge_type=e.edge_type,
                pitch_rise=e.pitch_rise,
            )
            for e in getattr(src_roof, "edges", [])
        ]
        if getattr(src_roof, "source_room_id", "") in room_map:
            cloned.source_room_id = room_map[src_roof.source_room_id].identifier
        canvas.roofs.append(cloned)
        if hasattr(canvas, "solve_active_roof"):
            canvas.solve_active_roof(cloned)
        canvas.clear_roof_markings()
        live_roof = cloned

    if live_roof is not None:
        live_roof.material = src_roof.material
        live_roof.custom_name = getattr(src_roof, "custom_name", "") or ""
        live_roof.comment = getattr(src_roof, "comment", "") or ""
        canvas.emit("content-changed")
        canvas.queue_draw()
    return live_roof
