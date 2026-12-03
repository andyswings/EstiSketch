"""Headless helpers, validation, and manual guide renderer for QA test house plans.

All dimensions and coordinates are in **inches** (2D Y-down model space). This module
is strictly headless (no ``gi``, ``Gtk``, or ``cairo`` imports).
"""

from __future__ import annotations

from dataclasses import dataclass, field
import math
from pathlib import Path
from types import SimpleNamespace
from typing import Dict, List, Optional, Tuple

from EstiSketch import project_io
from EstiSketch.Canvas.events_roof import CanvasRoofEventsMixin
from EstiSketch.Canvas.utils import generate_identifier
from EstiSketch.components import (
    Arc,
    Circle,
    Dimension,
    DimensionChain,
    Door,
    Fixture,
    FloorOpening,
    Layer,
    LeaderCallout,
    Level,
    ObjectGroup,
    Polyline,
    Room,
    Stair,
    Text,
    Wall,
    Window,
    is_layer_on_ground_floor,
)
from EstiSketch.config import DEFAULT_SETTINGS
from EstiSketch.fixtures_catalog import pack_cabinet_run, resolve_fixture_surface
from EstiSketch.geometry.design_checks import LayoutIssue, validate_project_layout_detailed
from EstiSketch.geometry.room_holes import polygon_area, sync_stair_holes
from EstiSketch.measurement_utils import MeasurementConverter
from EstiSketch.scene_ir.builder import build_scene_ir_from_canvas


Point = Tuple[float, float]


@dataclass
class PlanMetadata:
    """Structured metadata and manual-drawing guide inputs for one QA house plan."""

    number: int
    slug: str
    title: str
    tier: str
    target_sqft: int
    stories: int
    roof_summary: str
    features_tested: List[str] = field(default_factory=list)
    manual_steps: List[Tuple[str, List[str]]] = field(default_factory=list)
    qa_checklist: List[str] = field(default_factory=list)


class QAPlanCanvas(CanvasRoofEventsMixin):
    """Minimal headless canvas matching ``project_io`` and ``CanvasRoofEventsMixin``."""

    def __init__(self, north_angle: float = 0.0) -> None:
        self.config = SimpleNamespace(**DEFAULT_SETTINGS)
        self.levels: List[Level] = []
        self.layers: List[Layer] = []
        self.active_level_id: str = ""
        self.active_layer_id: str = ""
        self.wall_sets: List[List[Wall]] = []
        self.walls: List[Wall] = []
        self.rooms: List[Room] = []
        self.doors: List[Tuple[Wall, Door, float]] = []
        self.windows: List[Tuple[Wall, Window, float]] = []
        self.texts: List[Text] = []
        self.dimensions: List[Dimension] = []
        self.dimension_chains: List[DimensionChain] = []
        self.leader_callouts: List[LeaderCallout] = []
        self.polyline_sets: List[List[Polyline]] = []
        self.circles: List[Circle] = []
        self.arcs: List[Arc] = []
        self.roofs: List[object] = []
        self.stairs: List[Stair] = []
        self.floor_openings: List[FloorOpening] = []
        self.fixtures: List[Fixture] = []
        self.blueprints: List[object] = []
        self.groups: List[ObjectGroup] = []
        self.custom_assets: List[object] = []
        self.selected_items: List[dict] = []
        self.existing_ids: List[str] = []
        self.cut_lower_ceiling_under_stairs: bool = False
        self.north_angle: float = float(north_angle)
        self.ghost_level_id: Optional[str] = None
        self.ghost_opacity: float = 0.25
        self._roof_edge_markings: Dict[str, str] = {}

    def generate_identifier(self, prefix: str, existing=None) -> str:
        """Generate a unique object identifier."""
        pool = existing if existing is not None else self.existing_ids
        return generate_identifier(prefix, pool)

    def new_id(self, prefix: str) -> str:
        """Generate and register a unique identifier on this canvas."""
        ident = self.generate_identifier(prefix, self.existing_ids)
        self.existing_ids.append(ident)
        return ident

    def get_layer_by_id(self, layer_id: str) -> Optional[Layer]:
        """Return the ``Layer`` matching ``layer_id`` or ``None``."""
        for layer in self.layers:
            if layer.id == layer_id:
                return layer
        return None

    @staticmethod
    def _points_close(p1: Point, p2: Point, tol: float = 0.5) -> bool:
        return math.hypot(p1[0] - p2[0], p1[1] - p2[1]) <= tol

    def queue_draw(self) -> None:
        """No-op headless draw trigger."""

    def save_state(self) -> None:
        """No-op headless undo snapshot trigger."""

    def update_hint(self, _msg: str) -> None:
        """No-op headless status hint trigger."""


def fmt_in(inches: float) -> str:
    """Format model inches as architectural feet-inches string."""
    return MeasurementConverter.format_measurement(float(inches), use_fraction=False)


def fmt_pt(pt: Point) -> str:
    """Format a 2D ``(x, y)`` coordinate in inches as feet-inches."""
    return f"({fmt_in(pt[0])}, {fmt_in(pt[1])})"


def add_level_and_layer(
    canvas: QAPlanCanvas,
    name: str,
    elevation: float = 0.0,
    height: float = 96.0,
    floor_thickness: float = 10.0,
    layer_name: Optional[str] = None,
) -> Tuple[Level, Layer]:
    """Create and register a ``Level`` and default ``Layer`` on ``canvas``."""
    lvl_id = f"level_{len(canvas.levels)}"
    lvl = Level(
        id=lvl_id,
        name=name,
        elevation=float(elevation),
        height=float(height),
        floor_thickness=float(floor_thickness),
    )
    canvas.levels.append(lvl)
    layer = Layer(
        id=canvas.new_id("layer"),
        name=layer_name or f"{name} — Plan",
        level_id=lvl.id,
    )
    canvas.layers.append(layer)
    if not canvas.active_level_id:
        canvas.active_level_id = lvl.id
        canvas.active_layer_id = layer.id
    return lvl, layer


def add_extra_layer(
    canvas: QAPlanCanvas,
    name: str,
    level_id: str,
) -> Layer:
    """Add an additional named layer attached to ``level_id``."""
    layer = Layer(id=canvas.new_id("layer"), name=name, level_id=level_id)
    canvas.layers.append(layer)
    return layer


def add_wall(
    canvas: QAPlanCanvas,
    start: Point,
    end: Point,
    width: float,
    height: float,
    layer_id: str,
    *,
    exterior: bool = False,
    footer: bool = False,
    height_at_end: Optional[float] = None,
    left_finish: str = "Drywall",
    right_finish: str = "Drywall",
    exterior_finish: str = "Hardie Lap Siding",
    left_color: Optional[Tuple[float, float, float]] = None,
    right_color: Optional[Tuple[float, float, float]] = None,
    left_baseboard: bool = True,
    right_baseboard: bool = True,
    symbolic: bool = False,
    is_curved: bool = False,
    arc_center: Optional[Point] = None,
    arc_radius: Optional[float] = None,
) -> Wall:
    """Create a configured ``Wall`` segment (not yet added to ``wall_sets``)."""
    w = Wall(
        start=start,
        end=end,
        width=float(width),
        height=float(height),
        height_at_end=height_at_end,
        exterior_wall=exterior,
        identifier=canvas.new_id("wall"),
        layer_id=layer_id,
        is_curved=is_curved,
        arc_center=arc_center,
        arc_radius=arc_radius,
    )
    w.footer = bool(
        footer and is_layer_on_ground_floor(layer_id, canvas.layers, canvas.levels)
    )
    w.symbolic = symbolic
    w.left_finish = left_finish
    w.right_finish = right_finish
    w.left_color = left_color
    w.right_color = right_color
    w.left_baseboard = left_baseboard
    w.right_baseboard = right_baseboard
    if exterior:
        w.exterior_finish = exterior_finish
    return w


def add_closed_wall_loop(
    canvas: QAPlanCanvas,
    points: List[Point],
    width: float,
    height: float,
    layer_id: str,
    *,
    exterior: bool = True,
    footer: bool = True,
    exterior_finish: str = "Hardie Lap Siding",
    left_finish: str = "Drywall",
    right_finish: Optional[str] = None,
    left_baseboard: bool = True,
    right_baseboard: bool = False,
) -> List[Wall]:
    """Create a closed chain of straight walls from ordered polygon vertices."""
    chain: List[Wall] = []
    rf = right_finish if right_finish is not None else exterior_finish
    n = len(points)
    for i in range(n):
        w = add_wall(
            canvas,
            points[i],
            points[(i + 1) % n],
            width,
            height,
            layer_id,
            exterior=exterior,
            footer=footer,
            left_finish=left_finish,
            right_finish=rf,
            exterior_finish=exterior_finish,
            left_baseboard=left_baseboard,
            right_baseboard=right_baseboard,
        )
        chain.append(w)
    canvas.wall_sets.append(chain)
    return chain


def add_interior_wall(
    canvas: QAPlanCanvas,
    start: Point,
    end: Point,
    width: float,
    height: float,
    layer_id: str,
    *,
    height_at_end: Optional[float] = None,
    left_finish: str = "Drywall",
    right_finish: str = "Drywall",
    left_color: Optional[Tuple[float, float, float]] = None,
    right_color: Optional[Tuple[float, float, float]] = None,
    left_baseboard: bool = True,
    right_baseboard: bool = True,
) -> Wall:
    """Create an interior partition wall and append it to ``canvas.wall_sets``."""
    w = add_wall(
        canvas,
        start,
        end,
        width,
        height,
        layer_id,
        exterior=False,
        footer=False,
        height_at_end=height_at_end,
        left_finish=left_finish,
        right_finish=right_finish,
        left_color=left_color,
        right_color=right_color,
        left_baseboard=left_baseboard,
        right_baseboard=right_baseboard,
    )
    canvas.wall_sets.append([w])
    return w


def add_room(
    canvas: QAPlanCanvas,
    name: str,
    points: List[Point],
    height: float,
    layer_id: str,
    *,
    room_type: str = "living",
    floor_type: str = "hardwood",
    floor_pattern: str = "wood_plank",
    is_slab: bool = False,
    slab_thickness: float = 4.0,
    room_number: str = "",
    show_tag: bool = True,
    show_area: bool = True,
    show_perimeter: bool = False,
    ceiling_type: str = "flat",
) -> Room:
    """Create and append a ``Room`` polygon with tag metadata."""
    r = Room(
        points=points,
        height=float(height),
        identifier=canvas.new_id("room"),
        layer_id=layer_id,
    )
    r.name = name
    r.room_type = room_type
    r.ceiling_type = ceiling_type
    r.floor_type = floor_type
    r.floor_pattern = floor_pattern
    r.is_slab = is_slab
    r.slab_thickness = float(slab_thickness)
    r.room_number = room_number
    r.show_tag = show_tag
    r.show_area = show_area
    r.show_perimeter = show_perimeter
    canvas.rooms.append(r)
    return r


def _ratio_for_coord(wall: Wall, coord_or_ratio: float, axis: Optional[str]) -> float:
    if axis is None:
        return float(coord_or_ratio)
    idx = 0 if axis == "x" else 1
    s = float(wall.start[idx])
    e = float(wall.end[idx])
    if abs(e - s) < 1e-6:
        return 0.5
    return (float(coord_or_ratio) - s) / (e - s)


def add_door(
    canvas: QAPlanCanvas,
    wall: Wall,
    coord_or_ratio: float,
    door_type: str,
    width: float,
    height: float,
    layer_id: str,
    *,
    axis: Optional[str] = None,
    swing: str = "left",
    orientation: str = "inswing",
) -> Door:
    """Attach a ``Door`` onto ``wall`` by ratio or model X/Y coordinate."""
    ratio = _ratio_for_coord(wall, coord_or_ratio, axis)
    d = Door(
        door_type=door_type,
        width=float(width),
        height=float(height),
        swing=swing,
        orientation=orientation,
        identifier=canvas.new_id("door"),
        layer_id=layer_id,
    )
    canvas.doors.append((wall, d, ratio))
    return d


def add_window(
    canvas: QAPlanCanvas,
    wall: Wall,
    coord_or_ratio: float,
    window_type: str,
    width: float,
    height: float,
    layer_id: str,
    *,
    axis: Optional[str] = None,
) -> Window:
    """Attach a ``Window`` onto ``wall`` by ratio or model X/Y coordinate."""
    ratio = _ratio_for_coord(wall, coord_or_ratio, axis)
    win = Window(
        width=float(width),
        height=float(height),
        window_type=window_type,
        identifier=canvas.new_id("window"),
        layer_id=layer_id,
    )
    canvas.windows.append((wall, win, ratio))
    return win


def add_fixture(
    canvas: QAPlanCanvas,
    symbol_type: str,
    x: float,
    y: float,
    rotation: float,
    layer_id: str,
    *,
    width: Optional[float] = None,
    depth: Optional[float] = None,
    countertop_material: str = "quartz",
    custom_name: str = "",
    comment: str = "",
) -> Fixture:
    """Create and append a catalog ``Fixture`` instance."""
    fx = Fixture(
        symbol_type=symbol_type,
        x=float(x),
        y=float(y),
        width=width,
        depth=depth,
        rotation=float(rotation) % 360.0,
        countertop_material=countertop_material,
        identifier=canvas.new_id("fixture"),
        layer_id=layer_id,
        custom_name=custom_name,
        comment=comment,
    )
    canvas.fixtures.append(fx)
    return fx


def add_cabinet_run(
    canvas: QAPlanCanvas,
    start: Point,
    end: Point,
    layer_id: str,
    *,
    include_uppers: bool = True,
    side: float = 1.0,
    countertop_material: str = "quartz",
) -> List[Fixture]:
    """Generate and append a modular cabinet run along ``start -> end``."""
    items = pack_cabinet_run(
        start,
        end,
        include_uppers=include_uppers,
        countertop_material=countertop_material,
        layer_id=layer_id,
        side=side,
        existing_ids=canvas.existing_ids,
    )
    canvas.fixtures.extend(items)
    return items


def add_dining_set(
    canvas: QAPlanCanvas,
    cx: float,
    cy: float,
    vertical: bool,
    layer_id: str,
) -> None:
    """Place a 72\"x36\" dining table with 6 chairs around ``(cx, cy)``."""
    if vertical:
        add_fixture(canvas, "dining_table", cx, cy, 90.0, layer_id)
        for dy in (-20.0, 20.0):
            add_fixture(canvas, "dining_chair", cx - 28.0, cy + dy, 270.0, layer_id)
            add_fixture(canvas, "dining_chair", cx + 28.0, cy + dy, 90.0, layer_id)
        add_fixture(canvas, "dining_chair", cx, cy - 46.0, 0.0, layer_id)
        add_fixture(canvas, "dining_chair", cx, cy + 46.0, 180.0, layer_id)
    else:
        add_fixture(canvas, "dining_table", cx, cy, 0.0, layer_id)
        for dx in (-20.0, 20.0):
            add_fixture(canvas, "dining_chair", cx + dx, cy - 28.0, 0.0, layer_id)
            add_fixture(canvas, "dining_chair", cx + dx, cy + 28.0, 180.0, layer_id)
        add_fixture(canvas, "dining_chair", cx - 46.0, cy, 270.0, layer_id)
        add_fixture(canvas, "dining_chair", cx + 46.0, cy, 90.0, layer_id)


def add_stair(
    canvas: QAPlanCanvas,
    start_point: Point,
    direction_angle: float,
    start_level_id: str,
    end_level_id: str,
    layer_id: str,
    *,
    stair_type: str = "straight",
    width: float = 36.0,
    total_rise: float = 106.0,
    num_steps: int = 14,
    tread_depth: float = 10.5,
    landing_depth: float = 36.0,
    turn_direction: str = "left",
    steps_before_landing: int = 7,
    winder_count: int = 0,
    inner_radius: float = 6.0,
    rotation_degrees: float = 270.0,
    has_left_rail: bool = True,
    has_right_rail: bool = True,
) -> Stair:
    """Create and append a ``Stair`` spanning ``start_level_id -> end_level_id``."""
    riser_h = total_rise / max(1, num_steps)
    if stair_type == "spiral":
        total_run = float(inner_radius + width + 2.0)
    else:
        total_run = max(0, num_steps - 1) * tread_depth
    st = Stair(
        identifier=canvas.new_id("stair"),
        layer_id=layer_id,
        start_point=start_point,
        direction_angle=float(direction_angle),
        start_level_id=start_level_id,
        end_level_id=end_level_id,
        stair_type=stair_type,
        width=float(width),
        total_rise=float(total_rise),
        riser_height=float(riser_h),
        num_steps=int(num_steps),
        tread_depth=float(tread_depth),
        total_run=float(total_run),
        landing_depth=float(landing_depth),
        turn_direction=turn_direction,
        steps_before_landing=int(steps_before_landing),
        winder_count=int(winder_count),
        inner_radius=float(inner_radius),
        rotation_degrees=float(rotation_degrees),
        has_left_rail=has_left_rail,
        has_right_rail=has_right_rail,
    )
    canvas.stairs.append(st)
    return st


def add_floor_opening(
    canvas: QAPlanCanvas,
    points: List[Point],
    layer_id: str,
    *,
    opening_type: str = "double_height",
    label: str = "OPEN TO BELOW",
) -> FloorOpening:
    """Create and append a manual ``FloorOpening`` polygon."""
    fo = FloorOpening(
        points=points,
        opening_type=opening_type,
        label=label,
        identifier=canvas.new_id("opening"),
        layer_id=layer_id,
    )
    canvas.floor_openings.append(fo)
    return fo


def add_roof(
    canvas: QAPlanCanvas,
    eave_walls: List[Wall],
    gable_walls: List[Wall],
    *,
    pitch_rise: int = 6,
    overhang: float = 18.0,
    material: str = "asphalt_shingle",
) -> object:
    """Mark eave/gable walls and solve a roof onto ``canvas.roofs``."""
    canvas._roof_edge_markings = {}
    for w in eave_walls:
        canvas._roof_edge_markings[w.identifier] = "eave"
    for w in gable_walls:
        canvas._roof_edge_markings[w.identifier] = "gable"
    roof = canvas.generate_roof_from_marked_walls(
        pitch_rise=pitch_rise,
        pitch_run=12,
        overhang=overhang,
        material=material,
    )
    if roof is None:
        raise RuntimeError("Roof generation failed for marked walls")
    canvas._roof_edge_markings = {}
    return roof


def add_dimension_chain(
    canvas: QAPlanCanvas,
    points: List[Point],
    offset: float,
    layer_id: str,
) -> DimensionChain:
    """Create and append an aligned ``DimensionChain``."""
    dc = DimensionChain(
        points=list(points),
        offset=float(offset),
        identifier=canvas.new_id("dim_chain"),
        layer_id=layer_id,
    )
    canvas.dimension_chains.append(dc)
    return dc


def add_leader(
    canvas: QAPlanCanvas,
    tip: Point,
    elbow: Point,
    shoulder: Point,
    text: str,
    layer_id: str,
) -> LeaderCallout:
    """Create and append a ``LeaderCallout`` annotation."""
    lc = LeaderCallout(
        tip=tip,
        elbow=elbow,
        shoulder=shoulder,
        text=text,
        identifier=canvas.new_id("leader"),
        layer_id=layer_id,
    )
    canvas.leader_callouts.append(lc)
    return lc


def finalize_and_validate(canvas: QAPlanCanvas, plan_name: str) -> List[LayoutIssue]:
    """Sync stair cutouts, resolve fixture surfaces, validate layout & 3D SceneIR."""
    if canvas.stairs or canvas.floor_openings:
        sync_stair_holes(canvas)

    layer_to_level = {layer.id: layer.level_id for layer in canvas.layers}
    for fx in canvas.fixtures:
        lvl_id = layer_to_level.get(fx.layer_id, "")
        lvl_rooms = [r for r in canvas.rooms if layer_to_level.get(r.layer_id, "") == lvl_id]
        resolve_fixture_surface(fx, lvl_rooms)

    issues = validate_project_layout_detailed(canvas)
    errors = [issue for issue in issues if issue.severity == "error"]
    if errors:
        detail = "\n".join(f"  [{i.category}] {i.message}" for i in errors)
        raise ValueError(f"{plan_name} failed architectural layout checks:\n{detail}")

    scene = build_scene_ir_from_canvas(canvas)
    if not scene.walls:
        raise ValueError(f"{plan_name} generated empty 3D SceneIR walls")
    return issues


def render_manual_guide(meta: PlanMetadata, canvas: QAPlanCanvas) -> str:
    """Generate a detailed step-by-step manual drawing Markdown guide for ``canvas``."""
    wall_count = sum(len(ws) for ws in canvas.wall_sets) + len(canvas.walls)
    lines: List[str] = [
        f"# Plan {meta.number:02d}: {meta.title}",
        "",
        f"- **Difficulty Tier:** {meta.tier}",
        f"- **Reference Archive:** `{meta.number:02d}_{meta.slug}.esk`",
        f"- **Target Living/Footprint Area:** ~{meta.target_sqft:,} sq ft",
        f"- **Stories / Levels:** {meta.stories}",
        f"- **Roof System:** {meta.roof_summary}",
        (
            f"- **Object Counts:** {wall_count} walls | {len(canvas.rooms)} rooms | "
            f"{len(canvas.doors)} doors | {len(canvas.windows)} windows | "
            f"{len(canvas.fixtures)} fixtures | {len(canvas.stairs)} stairs | "
            f"{len(canvas.roofs)} roofs"
        ),
        "",
        "## Features Exercised",
    ]
    for feat in meta.features_tested:
        lines.append(f"- {feat}")

    lines.extend(["", "## Step-by-Step Manual Drawing Instructions", ""])
    lines.append(
        "> **Coordinate & Unit Tip:** All dimensions below are in **feet and inches**. "
        "Start a **New Project** (`Ctrl+N`), verify **Snap** is enabled, and use the "
        "length-entry dialog (`L` while drawing a wall) or ruler readouts to hit exact spans."
    )
    lines.append("")
    for idx, (section_title, steps) in enumerate(meta.manual_steps, start=1):
        lines.append(f"### Phase {idx}: {section_title}")
        for step_num, step in enumerate(steps, start=1):
            lines.append(f"{step_num}. {step}")
        lines.append("")

    # Auto-generated exact reference tables from the validated canvas
    level_names = {lvl.id: lvl.name for lvl in canvas.levels}
    layer_to_level = {layer.id: layer.level_id for layer in canvas.layers}

    lines.extend([
        "## Exact Reference Geometry Schedule",
        "",
        "### Rooms",
        "| Room # | Name | Level | Type | Floor Pattern | Area (sq ft) |",
        "| :--- | :--- | :--- | :--- | :--- | ---: |",
    ])
    for room in canvas.rooms:
        lvl_name = level_names.get(layer_to_level.get(room.layer_id, ""), "Level 1")
        sqft = abs(polygon_area(room.points)) / 144.0
        slab_tag = " (Slab)" if getattr(room, "is_slab", False) else ""
        rnum = getattr(room, "room_number", "") or "-"
        lines.append(
            f"| {rnum} | {room.name} | {lvl_name} | {room.room_type}{slab_tag} | "
            f"{room.floor_pattern} | {sqft:.1f} |"
        )

    lines.extend([
        "",
        "### Walls",
        "| # | Level | Kind | Start | End | Thick | Height | Notes |",
        "| ---: | :--- | :--- | :--- | :--- | ---: | ---: | :--- |",
    ])
    all_walls = [w for ws in canvas.wall_sets for w in ws] + list(canvas.walls)
    for idx, w in enumerate(all_walls, start=1):
        lvl_name = level_names.get(layer_to_level.get(w.layer_id, ""), "Level 1")
        kind = "Exterior" if getattr(w, "exterior_wall", False) else "Interior"
        h_end = getattr(w, "height_at_end", w.height)
        h_str = (
            f"{fmt_in(w.height)} -> {fmt_in(h_end)}"
            if abs(h_end - w.height) > 0.1
            else fmt_in(w.height)
        )
        notes: List[str] = []
        if getattr(w, "is_curved", False):
            notes.append(f"Curved R={fmt_in(w.arc_radius or 0.0)}")
        if getattr(w, "footer", False):
            notes.append("Footer")
        if getattr(w, "symbolic", False):
            notes.append("Symbolic")
        if getattr(w, "exterior_wall", False):
            notes.append(getattr(w, "exterior_finish", "Siding"))
        lines.append(
            f"| {idx} | {lvl_name} | {kind} | {fmt_pt(w.start)} | {fmt_pt(w.end)} | "
            f"{w.width:.1f}\" | {h_str} | {', '.join(notes) or '-'} |"
        )

    lines.extend([
        "",
        "### Doors & Windows",
        "| Kind | Subtype | Width | Height | Wall Span |",
        "| :--- | :--- | ---: | ---: | :--- |",
    ])
    for wall, door, _ratio in canvas.doors:
        lines.append(
            f"| Door | {door.door_type} ({door.swing}, {door.orientation}) | "
            f"{fmt_in(door.width)} | {fmt_in(door.height)} | "
            f"{fmt_pt(wall.start)} -> {fmt_pt(wall.end)} |"
        )
    for wall, win, _ratio in canvas.windows:
        lines.append(
            f"| Window | {win.window_type} | {fmt_in(win.width)} | {fmt_in(win.height)} | "
            f"{fmt_pt(wall.start)} -> {fmt_pt(wall.end)} |"
        )

    lines.extend(["", "## Manual QA Bug-Hunt Checklist"])
    for item in meta.qa_checklist:
        lines.append(f"- [ ] {item}")
    lines.append("")
    return "\n".join(lines)


def write_plan_artifacts(
    out_dir: Path,
    meta: PlanMetadata,
    canvas: QAPlanCanvas,
) -> Tuple[Path, Path]:
    """Validate, write ``.esk`` archive, and write manual guide Markdown into ``out_dir``."""
    finalize_and_validate(canvas, f"{meta.number:02d}_{meta.slug}")
    esk_path = out_dir / f"{meta.number:02d}_{meta.slug}.esk"
    guide_path = out_dir / f"{meta.number:02d}_{meta.slug}_manual_guide.md"
    project_io.save_project(canvas, 1280, 900, str(esk_path))
    guide_path.write_text(render_manual_guide(meta, canvas), encoding="utf-8")
    return esk_path, guide_path
