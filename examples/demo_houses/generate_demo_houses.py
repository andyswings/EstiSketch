"""Generate 3 complete, architecturally verified EstiSketch demo house XML files.

Usage:
    python examples/demo_houses/generate_demo_houses.py

Outputs in ``examples/demo_houses/``:
    1. house1_gable_2bed_1_5bath_1200sqft.xml
    2. house2_two_story_3bed_2bath_garage_1800sqft.xml
    3. house3_l_shape_2bed_2bath_office_1500sqft.xml
"""

from __future__ import annotations

import math
import os
import sys
from types import SimpleNamespace
from typing import Dict, List, Optional, Tuple

PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
SRC_ROOT = os.path.join(PROJECT_ROOT, "src")
if SRC_ROOT not in sys.path:
    sys.path.insert(0, SRC_ROOT)

from EstiSketch import project_io
from EstiSketch.Canvas.events_roof import CanvasRoofEventsMixin
from EstiSketch.Canvas.utils import generate_identifier
from EstiSketch.components import (
    Door,
    Fixture,
    Layer,
    Level,
    Room,
    Stair,
    Text,
    Wall,
    Window,
)
from EstiSketch.config import DEFAULT_SETTINGS
from EstiSketch.fixtures_catalog import FURNITURE_CATEGORIES, resolve_fixture_surface
from EstiSketch.geometry.design_checks import validate_project_layout
from EstiSketch.geometry.room_holes import polygon_area, sync_stair_holes


class _HeadlessCanvas(CanvasRoofEventsMixin):
    """Minimal headless canvas implementing the interface needed by roof & project I/O."""

    def __init__(self, north_angle: float = 0.0):
        self.config = SimpleNamespace(**DEFAULT_SETTINGS)
        self.levels: List[Level] = []
        self.layers: List[Layer] = []
        self.active_level_id: str = ""
        self.active_layer_id: str = ""
        self.wall_sets: List[List[Wall]] = []
        self.rooms: List[Room] = []
        self.doors: List[Tuple[Wall, Door, float]] = []
        self.windows: List[Tuple[Wall, Window, float]] = []
        self.texts: List[Text] = []
        self.dimensions = []
        self.dimension_chains = []
        self.leader_callouts = []
        self.polyline_sets = []
        self.circles = []
        self.arcs = []
        self.roofs = []
        self.stairs: List[Stair] = []
        self.floor_openings = []
        self.fixtures: List[Fixture] = []
        self.blueprints = []
        self.groups = []
        self.selected_items = []
        self.existing_ids: List[str] = []
        self.cut_lower_ceiling_under_stairs = False
        self.north_angle = float(north_angle)
        self.ghost_level_id = None
        self.ghost_opacity = 0.25
        self._roof_edge_markings: Dict[str, str] = {}

    def generate_identifier(self, prefix: str, existing=None) -> str:
        return generate_identifier(prefix, existing if existing is not None else self.existing_ids)

    def new_id(self, prefix: str) -> str:
        ident = self.generate_identifier(prefix, self.existing_ids)
        self.existing_ids.append(ident)
        return ident

    def get_layer_by_id(self, layer_id: str) -> Optional[Layer]:
        for layer in self.layers:
            if layer.id == layer_id:
                return layer
        return None

    def _points_close(self, p1, p2, tol: float = 0.5) -> bool:
        return math.hypot(p1[0] - p2[0], p1[1] - p2[1]) <= tol

    def queue_draw(self) -> None:
        pass

    def save_state(self) -> None:
        pass

    def update_hint(self, _msg: str) -> None:
        pass


def _make_wall(
    canvas: _HeadlessCanvas,
    start: Tuple[float, float],
    end: Tuple[float, float],
    width: float,
    height: float,
    layer_id: str,
    exterior: bool = False,
    footer: bool = False,
    left_finish: str = "Drywall",
    right_finish: str = "Drywall",
    left_baseboard: bool = True,
    right_baseboard: bool = True,
) -> Wall:
    w = Wall(
        start=start,
        end=end,
        width=width,
        height=height,
        exterior_wall=exterior,
        identifier=canvas.new_id("wall"),
        layer_id=layer_id,
    )
    w.footer = footer
    w.left_finish = left_finish
    w.right_finish = right_finish
    w.left_baseboard = left_baseboard
    w.right_baseboard = right_baseboard
    if exterior:
        w.exterior_finish = right_finish if right_finish != "Drywall" else "Hardie Lap Siding"
    return w


def _add_room(
    canvas: _HeadlessCanvas,
    name: str,
    points: List[Tuple[float, float]],
    height: float,
    layer_id: str,
    floor_type: str,
    floor_pattern: str,
    room_type: str,
    is_slab: bool = True,
    slab_thickness: float = 4.0,
    label_pos: Optional[Tuple[float, float]] = None,
) -> Room:
    r = Room(
        points=points,
        height=height,
        identifier=canvas.new_id("room"),
        layer_id=layer_id,
    )
    r.name = name
    r.floor_type = floor_type
    r.floor_pattern = floor_pattern
    r.room_type = room_type
    r.is_slab = is_slab
    r.slab_thickness = slab_thickness
    canvas.rooms.append(r)

    if label_pos is None:
        lx = sum(p[0] for p in points) / len(points)
        ly = sum(p[1] for p in points) / len(points)
    else:
        lx, ly = label_pos
    txt = Text(
        x=lx - 36.0,
        y=ly - 10.0,
        content=name,
        width=72.0,
        height=20.0,
        identifier=canvas.new_id("text"),
        layer_id=layer_id,
        font_size=11.0,
        bold=True,
    )
    canvas.texts.append(txt)
    return r


def _ratio_for_point(wall: Wall, target_coord: float, axis: str) -> float:
    """Compute wall attachment ratio (0..1) corresponding to ``target_coord`` along X or Y."""
    idx = 0 if axis == "x" else 1
    s = wall.start[idx]
    e = wall.end[idx]
    if abs(e - s) < 1e-6:
        return 0.5
    return (target_coord - s) / (e - s)


def _add_door(
    canvas: _HeadlessCanvas,
    wall: Wall,
    ratio: float,
    door_type: str,
    width: float,
    height: float,
    layer_id: str,
    swing: str = "left",
    orientation: str = "inswing",
) -> Door:
    d = Door(
        door_type=door_type,
        width=width,
        height=height,
        swing=swing,
        orientation=orientation,
        identifier=canvas.new_id("door"),
        layer_id=layer_id,
    )
    canvas.doors.append((wall, d, ratio))
    return d


def _add_window(
    canvas: _HeadlessCanvas,
    wall: Wall,
    ratio: float,
    window_type: str,
    width: float,
    height: float,
    layer_id: str,
) -> Window:
    win = Window(
        width=width,
        height=height,
        window_type=window_type,
        identifier=canvas.new_id("window"),
        layer_id=layer_id,
    )
    canvas.windows.append((wall, win, ratio))
    return win


def _add_fx(
    canvas: _HeadlessCanvas,
    symbol_type: str,
    x: float,
    y: float,
    rotation: float,
    layer_id: str,
    width: Optional[float] = None,
    depth: Optional[float] = None,
    countertop_material: str = "quartz",
) -> Fixture:
    fx = Fixture(
        symbol_type=symbol_type,
        x=x,
        y=y,
        width=width,
        depth=depth,
        rotation=rotation,
        countertop_material=countertop_material,
        identifier=canvas.new_id("fixture"),
        layer_id=layer_id,
    )
    canvas.fixtures.append(fx)
    return fx


def _add_dining_set(
    canvas: _HeadlessCanvas,
    cx: float,
    cy: float,
    vertical: bool,
    layer_id: str,
) -> None:
    """Place a 72x36 dining table with 6 chairs around it without overlaps."""
    if vertical:
        # Table is 36" wide (X) by 72" tall (Y)
        _add_fx(canvas, "dining_table", cx, cy, 90.0, layer_id)
        for dy in (-20.0, 20.0):
            _add_fx(canvas, "dining_chair", cx - 28.0, cy + dy, 270.0, layer_id)
            _add_fx(canvas, "dining_chair", cx + 28.0, cy + dy, 90.0, layer_id)
        _add_fx(canvas, "dining_chair", cx, cy - 46.0, 0.0, layer_id)
        _add_fx(canvas, "dining_chair", cx, cy + 46.0, 180.0, layer_id)
    else:
        # Table is 72" wide (X) by 36" deep (Y)
        _add_fx(canvas, "dining_table", cx, cy, 0.0, layer_id)
        for dx in (-20.0, 20.0):
            _add_fx(canvas, "dining_chair", cx + dx, cy - 28.0, 0.0, layer_id)
            _add_fx(canvas, "dining_chair", cx + dx, cy + 28.0, 180.0, layer_id)
        _add_fx(canvas, "dining_chair", cx - 46.0, cy, 270.0, layer_id)
        _add_fx(canvas, "dining_chair", cx + 46.0, cy, 90.0, layer_id)


def _fx_aabb(fx: Fixture) -> Tuple[float, float, float, float]:
    pts = fx.world_corners(include_overhang=False)
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    return (min(xs), min(ys), max(xs), max(ys))


def validate_demo_canvas(canvas: _HeadlessCanvas, name: str) -> None:
    """Assert opening bounds/non-overlap, fixture surface resolution, and roof validity."""
    # 1. Resolve all fixture surfaces
    layer_to_level = {l.id: l.level_id for l in canvas.layers}
    for fx in canvas.fixtures:
        lvl_id = layer_to_level.get(fx.layer_id, "")
        lvl_rooms = [r for r in canvas.rooms if layer_to_level.get(r.layer_id, "") == lvl_id]
        resolve_fixture_surface(fx, lvl_rooms)

    # 2. Validate doors & windows fit on walls without overlaps
    openings_by_wall: Dict[str, List[Tuple[float, float, str]]] = {}
    for wall, door, ratio in canvas.doors:
        assert wall is not None, f"{name}: orphaned door {door.identifier}"
        wlen = math.hypot(wall.end[0] - wall.start[0], wall.end[1] - wall.start[1])
        pos = ratio * wlen
        lo, hi = pos - door.width / 2.0, pos + door.width / 2.0
        assert lo >= 2.0 and hi <= wlen - 2.0, (
            f"{name}: door {door.door_type} ({door.width}\") out of wall bounds [{lo:.1f}, {hi:.1f}] on len {wlen:.1f}"
        )
        openings_by_wall.setdefault(wall.identifier, []).append((lo, hi, f"door:{door.door_type}"))

    for wall, win, ratio in canvas.windows:
        assert wall is not None, f"{name}: orphaned window {win.identifier}"
        wlen = math.hypot(wall.end[0] - wall.start[0], wall.end[1] - wall.start[1])
        pos = ratio * wlen
        lo, hi = pos - win.width / 2.0, pos + win.width / 2.0
        assert lo >= 2.0 and hi <= wlen - 2.0, (
            f"{name}: window {win.window_type} ({win.width}\") out of wall bounds [{lo:.1f}, {hi:.1f}] on len {wlen:.1f}"
        )
        openings_by_wall.setdefault(wall.identifier, []).append((lo, hi, f"win:{win.window_type}"))

    for wid, spans in openings_by_wall.items():
        spans.sort(key=lambda s: s[0])
        for i in range(len(spans) - 1):
            assert spans[i][1] <= spans[i + 1][0] - 2.0, (
                f"{name}: overlapping openings on {wid}: {spans[i]} vs {spans[i+1]}"
            )

    # 3. Validate non-upper floor-standing fixtures don't overlap each other on the same level
    floor_fx = [
        fx for fx in canvas.fixtures
        if not fx.is_upper and fx.mount_surface != "countertop" and fx.symbol_type != "wall_oven"
    ]
    for i in range(len(floor_fx)):
        a = floor_fx[i]
        ax0, ay0, ax1, ay1 = _fx_aabb(a)
        alvl = layer_to_level.get(a.layer_id, "")
        for j in range(i + 1, len(floor_fx)):
            b = floor_fx[j]
            if layer_to_level.get(b.layer_id, "") != alvl:
                continue
            bx0, by0, bx1, by1 = _fx_aabb(b)
            ox = min(ax1, bx1) - max(ax0, bx0)
            oy = min(ay1, by1) - max(ay0, by0)
            # Allow tiny 0.5" touch tolerance
            assert ox <= 0.5 or oy <= 0.5, (
                f"{name}: fixture overlap between {a.symbol_type}@{a.x:.1f},{a.y:.1f} and "
                f"{b.symbol_type}@{b.x:.1f},{b.y:.1f} (overlap {ox:.1f}\" x {oy:.1f}\")"
            )

    # 4. Validate roofs
    assert len(canvas.roofs) >= 1, f"{name}: no roof generated"
    for roof in canvas.roofs:
        assert len(roof.outline_points) >= 4, f"{name}: roof {roof.identifier} missing outline"
        assert len(roof.ridge_lines) >= 1, f"{name}: roof {roof.identifier} missing ridges"

    # 5. Validate architectural layout checks (walls, door swings, stair landings/access)
    layout_violations = validate_project_layout(canvas)
    assert not layout_violations, f"{name} layout violations:\n" + "\n".join(layout_violations)


# ---------------------------------------------------------------------------
# House 1: 1,200 sq ft | 2 Bed | 1.5 Bath | Straight Gable Roof
# ---------------------------------------------------------------------------

def build_house1() -> _HeadlessCanvas:
    canvas = _HeadlessCanvas(north_angle=15.0)
    lvl1 = Level(id=canvas.new_id("level"), name="Level 1", elevation=0.0, height=96.0, floor_thickness=10.0)
    canvas.levels.append(lvl1)
    canvas.active_level_id = lvl1.id

    layer1 = Layer(id=canvas.new_id("layer"), name="Level 1 - Floor Plan", level_id=lvl1.id)
    canvas.layers.append(layer1)
    canvas.active_layer_id = layer1.id
    lid = layer1.id

    # 40' x 30' = 480" x 360" = 1,200 sq ft
    w_n = _make_wall(canvas, (0.0, 0.0), (480.0, 0.0), 6.0, 96.0, lid, exterior=True, footer=True, left_finish="Drywall", right_finish="Hardie Lap Siding", left_baseboard=True, right_baseboard=False)
    w_e = _make_wall(canvas, (480.0, 0.0), (480.0, 360.0), 6.0, 96.0, lid, exterior=True, footer=True, left_finish="Drywall", right_finish="Hardie Lap Siding", left_baseboard=True, right_baseboard=False)
    w_s = _make_wall(canvas, (480.0, 360.0), (0.0, 360.0), 6.0, 96.0, lid, exterior=True, footer=True, left_finish="Drywall", right_finish="Hardie Lap Siding", left_baseboard=True, right_baseboard=False)
    w_w = _make_wall(canvas, (0.0, 360.0), (0.0, 0.0), 6.0, 96.0, lid, exterior=True, footer=True, left_finish="Drywall", right_finish="Hardie Lap Siding", left_baseboard=True, right_baseboard=False)
    canvas.wall_sets.append([w_n, w_e, w_s, w_w])

    # Interior partitions (4.5")
    w_hall_w = _make_wall(canvas, (240.0, 0.0), (240.0, 360.0), 4.5, 96.0, lid)
    w_hall_e = _make_wall(canvas, (312.0, 0.0), (312.0, 360.0), 4.5, 96.0, lid)
    w_laundry_s = _make_wall(canvas, (240.0, 112.0), (312.0, 112.0), 4.5, 96.0, lid)
    w_half_n = _make_wall(canvas, (240.0, 276.0), (312.0, 276.0), 4.5, 96.0, lid)
    w_pbed_s = _make_wall(canvas, (312.0, 156.0), (480.0, 156.0), 4.5, 96.0, lid)
    w_bath_s = _make_wall(canvas, (312.0, 228.0), (480.0, 228.0), 4.5, 96.0, lid)
    canvas.wall_sets.append([w_hall_w, w_hall_e, w_laundry_s, w_half_n, w_pbed_s, w_bath_s])

    # Rooms (all slab=True, 4" thick)
    _add_room(canvas, "Kitchen & Dining", [(0, 0), (240, 0), (240, 168), (0, 168)], 96.0, lid, "tile", "tile_18", "kitchen", label_pos=(188, 30))
    _add_room(canvas, "Living Room", [(0, 168), (240, 168), (240, 360), (0, 360)], 96.0, lid, "hardwood", "wood_plank", "living", label_pos=(118, 305))
    _add_room(canvas, "Laundry", [(240, 0), (312, 0), (312, 112), (240, 112)], 96.0, lid, "tile", "tile_12", "utility", label_pos=(288, 56))
    _add_room(canvas, "Hallway", [(240, 112), (312, 112), (312, 276), (240, 276)], 96.0, lid, "hardwood", "wood_plank", "hallway", label_pos=(276, 194))
    _add_room(canvas, "Half Bath", [(240, 276), (312, 276), (312, 360), (240, 360)], 96.0, lid, "tile", "tile_12", "bathroom", label_pos=(288, 336))
    _add_room(canvas, "Primary Bedroom", [(312, 0), (480, 0), (480, 156), (312, 156)], 96.0, lid, "carpet", "carpet_stipple", "bedroom", label_pos=(362, 108))
    _add_room(canvas, "Full Bath", [(312, 156), (480, 156), (480, 228), (312, 228)], 96.0, lid, "tile", "tile_hex", "bathroom", label_pos=(366, 204))
    _add_room(canvas, "Bedroom 2", [(312, 228), (480, 228), (480, 360), (312, 360)], 96.0, lid, "carpet", "carpet_weave", "bedroom", label_pos=(360, 278))

    # Doors
    _add_door(canvas, w_s, _ratio_for_point(w_s, 210.0, "x"), "single", 36.0, 80.0, lid, swing="right", orientation="inswing")
    _add_door(canvas, w_n, _ratio_for_point(w_n, 196.0, "x"), "sliding", 72.0, 80.0, lid)
    _add_door(canvas, w_hall_w, _ratio_for_point(w_hall_w, 192.0, "y"), "frame", 60.0, 80.0, lid)
    _add_door(canvas, w_laundry_s, _ratio_for_point(w_laundry_s, 290.0, "x"), "bi-fold", 40.0, 80.0, lid, orientation="outswing")
    _add_door(canvas, w_half_n, _ratio_for_point(w_half_n, 290.0, "x"), "pocket", 28.0, 80.0, lid, swing="left")
    _add_door(canvas, w_hall_e, _ratio_for_point(w_hall_e, 134.0, "y"), "single", 32.0, 80.0, lid, swing="left", orientation="outswing")
    _add_door(canvas, w_hall_e, _ratio_for_point(w_hall_e, 192.0, "y"), "single", 30.0, 80.0, lid, swing="right", orientation="outswing")
    _add_door(canvas, w_hall_e, _ratio_for_point(w_hall_e, 260.0, "y"), "single", 32.0, 80.0, lid, swing="right", orientation="outswing")

    # Windows (all 5 types)
    _add_window(canvas, w_n, _ratio_for_point(w_n, 57.0, "x"), "awning", 48.0, 24.0, lid)
    _add_window(canvas, w_n, _ratio_for_point(w_n, 396.0, "x"), "casement", 48.0, 48.0, lid)
    _add_window(canvas, w_e, _ratio_for_point(w_e, 78.0, "y"), "double-hung", 48.0, 48.0, lid)
    _add_window(canvas, w_e, _ratio_for_point(w_e, 192.0, "y"), "awning", 24.0, 24.0, lid)
    _add_window(canvas, w_e, _ratio_for_point(w_e, 294.0, "y"), "sliding", 48.0, 48.0, lid)
    _add_window(canvas, w_s, _ratio_for_point(w_s, 396.0, "x"), "double-hung", 48.0, 48.0, lid)
    _add_window(canvas, w_s, _ratio_for_point(w_s, 276.0, "x"), "awning", 24.0, 24.0, lid)
    _add_window(canvas, w_s, _ratio_for_point(w_s, 54.0, "x"), "fixed", 60.0, 60.0, lid)
    _add_window(canvas, w_w, _ratio_for_point(w_w, 264.0, "y"), "double-hung", 48.0, 54.0, lid)

    # Kitchen L-shaped Cabinetry + Island (inside x >= 3.0, y >= 3.0)
    _add_fx(canvas, "corner_base_cabinet", 21.0, 21.0, 0.0, lid)
    _add_fx(canvas, "corner_upper_cabinet", 15.0, 15.0, 0.0, lid)
    _add_fx(canvas, "sink_base_cabinet", 57.0, 15.0, 0.0, lid, width=36.0)
    _add_fx(canvas, "dishwasher", 87.0, 15.0, 0.0, lid)
    _add_fx(canvas, "base_drawer_cabinet", 111.0, 15.0, 0.0, lid, width=24.0)
    _add_fx(canvas, "upper_cabinet", 111.0, 9.0, 0.0, lid, width=24.0)
    _add_fx(canvas, "base_cabinet", 135.0, 15.0, 0.0, lid, width=24.0)
    _add_fx(canvas, "upper_cabinet", 135.0, 9.0, 0.0, lid, width=24.0)

    # West leg of kitchen
    _add_fx(canvas, "base_cabinet", 15.0, 51.0, 270.0, lid, width=24.0)
    _add_fx(canvas, "upper_cabinet", 9.0, 51.0, 270.0, lid, width=24.0)
    _add_fx(canvas, "range_stove", 16.0, 78.0, 270.0, lid)
    _add_fx(canvas, "range_hood", 13.0, 78.0, 270.0, lid)
    _add_fx(canvas, "base_drawer_cabinet", 15.0, 105.0, 270.0, lid, width=24.0)
    _add_fx(canvas, "upper_cabinet", 9.0, 105.0, 270.0, lid, width=24.0)
    _add_fx(canvas, "refrigerator", 18.0, 135.0, 270.0, lid)

    # Island & Dining Set (island 37"+ clear on all 4 sides)
    _add_fx(canvas, "island_cabinet", 97.0, 79.0, 0.0, lid, width=54.0, depth=28.0)
    _add_dining_set(canvas, 198.0, 96.0, vertical=True, layer_id=lid)

    # Living Room Furniture
    _add_fx(canvas, "sofa", 114.0, 204.0, 0.0, lid)
    _add_fx(canvas, "end_table", 58.0, 198.0, 0.0, lid)
    _add_fx(canvas, "end_table", 170.0, 198.0, 0.0, lid)
    _add_fx(canvas, "coffee_table", 114.0, 254.0, 0.0, lid)
    _add_fx(canvas, "loveseat", 21.0, 266.0, 270.0, lid)
    _add_fx(canvas, "armchair", 206.0, 258.0, 90.0, lid)
    _add_fx(canvas, "tv_console", 136.0, 348.0, 180.0, lid)

    # Laundry / Mechanical (against West wall, 37"+ clear access to East wall)
    _add_fx(canvas, "washer", 257.5, 17.0, 270.0, lid)
    _add_fx(canvas, "dryer", 257.5, 45.0, 270.0, lid)
    _add_fx(canvas, "water_heater", 253.5, 71.0, 270.0, lid)
    _add_fx(canvas, "furnace", 256.5, 96.5, 270.0, lid)

    # Half Bath (pocket door at x=276..304, clear ingress on y=278..302)
    _add_fx(canvas, "toilet", 258.5, 321.0, 270.0, lid)
    _add_fx(canvas, "pedestal_sink", 252.0, 345.0, 270.0, lid)

    # Primary Bedroom
    _add_fx(canvas, "bed_queen", 437.0, 78.0, 90.0, lid)
    _add_fx(canvas, "nightstand", 468.0, 32.0, 90.0, lid)
    _add_fx(canvas, "nightstand", 468.0, 124.0, 90.0, lid)
    _add_fx(canvas, "dresser", 396.0, 143.5, 180.0, lid)
    _add_fx(canvas, "armchair", 342.0, 38.0, 315.0, lid)

    # Full Bath (tub drain on North wet wall w_pbed_s; clear vanity/toilet/door)
    _add_fx(canvas, "bathtub", 461.5, 188.5, 90.0, lid)
    _add_fx(canvas, "vanity_double", 376.0, 169.5, 0.0, lid)
    _add_fx(canvas, "toilet", 426.0, 173.0, 0.0, lid)

    # Bedroom 2
    _add_fx(canvas, "bed_queen", 437.0, 294.0, 90.0, lid)
    _add_fx(canvas, "nightstand", 468.0, 246.0, 90.0, lid)
    _add_fx(canvas, "dresser", 378.0, 240.5, 0.0, lid)
    _add_fx(canvas, "desk", 358.0, 342.0, 180.0, lid)
    _add_fx(canvas, "office_chair", 358.0, 312.0, 0.0, lid)

    # Straight Gable Roof (6/12, 18" overhang)
    canvas.mark_walls_as_eave([w_n, w_s])
    canvas.mark_walls_as_gable([w_e, w_w])
    canvas.generate_roof_from_marked_walls(pitch_rise=6, pitch_run=12, overhang=18.0, material="asphalt_shingle")

    validate_demo_canvas(canvas, "House 1 (1,200 sq ft Gable)")
    return canvas


# ---------------------------------------------------------------------------
# House 2: ~1,836 sq ft | 2 Levels | 3 Bed | 2 Bath | Attached 2-Car Garage
# ---------------------------------------------------------------------------

def build_house2() -> _HeadlessCanvas:
    canvas = _HeadlessCanvas(north_angle=330.0)
    lvl1 = Level(id=canvas.new_id("level"), name="Level 1", elevation=0.0, height=96.0, floor_thickness=10.0)
    lvl2 = Level(id=canvas.new_id("level"), name="Level 2", elevation=106.0, height=96.0, floor_thickness=10.0)
    canvas.levels.extend([lvl1, lvl2])
    canvas.active_level_id = lvl1.id

    l1 = Layer(id=canvas.new_id("layer"), name="Level 1 - Main & Garage", level_id=lvl1.id)
    l2 = Layer(id=canvas.new_id("layer"), name="Level 2 - Upper Floor", level_id=lvl2.id)
    canvas.layers.extend([l1, l2])
    canvas.active_layer_id = l1.id

    # --- Level 1 Perimeter (34' x 27' = 408" x 324" = 918 sq ft) + Garage (22' x 22' = 264" x 264") ---
    w1_n = _make_wall(canvas, (0.0, 0.0), (408.0, 0.0), 6.0, 96.0, l1.id, exterior=True, footer=True, left_finish="Drywall", right_finish="Hardie Lap Siding", left_baseboard=True, right_baseboard=False)
    w1_e_top = _make_wall(canvas, (408.0, 0.0), (408.0, 60.0), 6.0, 96.0, l1.id, exterior=True, footer=True, left_finish="Drywall", right_finish="Hardie Lap Siding", left_baseboard=True, right_baseboard=False)
    w1_e_gar = _make_wall(canvas, (408.0, 60.0), (408.0, 324.0), 6.0, 96.0, l1.id, exterior=True, footer=True, left_finish="Drywall", right_finish="Drywall", left_baseboard=True, right_baseboard=False)
    w1_s = _make_wall(canvas, (408.0, 324.0), (0.0, 324.0), 6.0, 96.0, l1.id, exterior=True, footer=True, left_finish="Drywall", right_finish="Hardie Lap Siding", left_baseboard=True, right_baseboard=False)
    w1_w = _make_wall(canvas, (0.0, 324.0), (0.0, 0.0), 6.0, 96.0, l1.id, exterior=True, footer=True, left_finish="Drywall", right_finish="Hardie Lap Siding", left_baseboard=True, right_baseboard=False)
    canvas.wall_sets.append([w1_n, w1_e_top, w1_e_gar, w1_s, w1_w])

    # Garage 3 outer walls forming a closed 4-wall loop with w1_e_gar
    wg_n = _make_wall(canvas, (408.0, 60.0), (672.0, 60.0), 6.0, 96.0, l1.id, exterior=True, footer=True, left_finish="Drywall", right_finish="Hardie Lap Siding", left_baseboard=False, right_baseboard=False)
    wg_e = _make_wall(canvas, (672.0, 60.0), (672.0, 324.0), 6.0, 96.0, l1.id, exterior=True, footer=True, left_finish="Drywall", right_finish="Hardie Lap Siding", left_baseboard=False, right_baseboard=False)
    wg_s = _make_wall(canvas, (672.0, 324.0), (408.0, 324.0), 6.0, 96.0, l1.id, exterior=True, footer=True, left_finish="Drywall", right_finish="Hardie Lap Siding", left_baseboard=False, right_baseboard=False)
    canvas.wall_sets.append([wg_n, wg_e, wg_s, w1_e_gar])

    # Level 1 interior walls
    w1_kit_w = _make_wall(canvas, (180.0, 0.0), (180.0, 156.0), 4.5, 96.0, l1.id)
    w1_liv_n = _make_wall(canvas, (0.0, 156.0), (180.0, 156.0), 4.5, 96.0, l1.id)
    w1_foyer_w = _make_wall(canvas, (228.0, 192.0), (228.0, 324.0), 4.5, 96.0, l1.id)
    w1_kit_s = _make_wall(canvas, (228.0, 192.0), (408.0, 192.0), 4.5, 96.0, l1.id)
    canvas.wall_sets.append([w1_kit_w, w1_liv_n, w1_foyer_w, w1_kit_s])

    # Level 1 Rooms
    _add_room(canvas, "Dining Room", [(0, 0), (180, 0), (180, 156), (0, 156)], 96.0, l1.id, "hardwood", "herringbone", "dining", label_pos=(90, 22))
    _add_room(canvas, "Kitchen", [(180, 0), (408, 0), (408, 192), (180, 192)], 96.0, l1.id, "tile", "tile_24", "kitchen", label_pos=(294, 42))
    _add_room(canvas, "Living Room", [(0, 156), (180, 156), (180, 192), (228, 192), (228, 324), (0, 324)], 96.0, l1.id, "hardwood", "wood_plank", "living", label_pos=(114, 240))
    _add_room(canvas, "Foyer & Stair Hall", [(228, 192), (408, 192), (408, 324), (228, 324)], 96.0, l1.id, "hardwood", "wood_plank", "hallway", label_pos=(318, 224))
    _add_room(canvas, "2-Car Garage", [(408, 60), (672, 60), (672, 324), (408, 324)], 96.0, l1.id, "concrete", "concrete_stipple", "garage", is_slab=True, slab_thickness=6.0, label_pos=(540, 180))

    # Level 1 Doors
    _add_door(canvas, w1_s, _ratio_for_point(w1_s, 250.0, "x"), "single", 36.0, 80.0, l1.id, swing="left", orientation="inswing")
    _add_door(canvas, w1_e_gar, _ratio_for_point(w1_e_gar, 214.0, "y"), "single", 34.0, 80.0, l1.id, swing="right", orientation="inswing")
    _add_door(canvas, w1_kit_w, 0.5, "frame", 60.0, 80.0, l1.id)
    _add_door(canvas, w1_foyer_w, _ratio_for_point(w1_foyer_w, 228.0, "y"), "frame", 60.0, 80.0, l1.id)
    _add_door(canvas, w1_kit_s, _ratio_for_point(w1_kit_s, 276.0, "x"), "frame", 48.0, 80.0, l1.id)
    _add_door(canvas, wg_s, 0.5, "garage", 192.0, 84.0, l1.id)
    _add_door(canvas, wg_e, _ratio_for_point(wg_e, 140.0, "y"), "single", 36.0, 80.0, l1.id, swing="left", orientation="inswing")

    # Level 1 Windows
    _add_window(canvas, w1_n, _ratio_for_point(w1_n, 90.0, "x"), "casement", 48.0, 48.0, l1.id)
    _add_window(canvas, w1_n, _ratio_for_point(w1_n, 303.0, "x"), "awning", 36.0, 24.0, l1.id)
    _add_window(canvas, w1_w, _ratio_for_point(w1_w, 78.0, "y"), "double-hung", 48.0, 48.0, l1.id)
    _add_window(canvas, w1_w, _ratio_for_point(w1_w, 240.0, "y"), "fixed", 72.0, 60.0, l1.id)
    _add_window(canvas, w1_s, _ratio_for_point(w1_s, 54.0, "x"), "double-hung", 48.0, 54.0, l1.id)
    _add_window(canvas, wg_n, 0.5, "sliding", 48.0, 36.0, l1.id)
    _add_window(canvas, wg_e, _ratio_for_point(wg_e, 240.0, "y"), "sliding", 48.0, 36.0, l1.id)

    # Level 1 Kitchen Cabinetry & Appliances
    _add_fx(canvas, "corner_base_cabinet", 405.0 - 18.0, 21.0, 90.0, l1.id)
    _add_fx(canvas, "corner_upper_cabinet", 405.0 - 12.0, 15.0, 90.0, l1.id)
    _add_fx(canvas, "base_cabinet", 357.0, 15.0, 0.0, l1.id, width=24.0)
    _add_fx(canvas, "upper_cabinet", 357.0, 9.0, 0.0, l1.id, width=24.0)
    _add_fx(canvas, "dishwasher", 333.0, 15.0, 0.0, l1.id)
    _add_fx(canvas, "sink_base_cabinet", 303.0, 15.0, 0.0, l1.id, width=36.0)
    _add_fx(canvas, "base_drawer_cabinet", 273.0, 15.0, 0.0, l1.id, width=24.0)
    _add_fx(canvas, "upper_cabinet", 273.0, 9.0, 0.0, l1.id, width=24.0)
    _add_fx(canvas, "tall_pantry", 249.0, 15.0, 0.0, l1.id, width=24.0)

    # East leg of kitchen (against x=405, facing West)
    _add_fx(canvas, "base_cabinet", 393.0, 51.0, 90.0, l1.id, width=24.0)
    _add_fx(canvas, "upper_cabinet", 399.0, 51.0, 90.0, l1.id, width=24.0)
    _add_fx(canvas, "range_stove", 392.0, 78.0, 90.0, l1.id)
    _add_fx(canvas, "range_hood", 395.0, 78.0, 90.0, l1.id)
    _add_fx(canvas, "base_cabinet", 393.0, 105.0, 90.0, l1.id, width=24.0)
    _add_fx(canvas, "upper_cabinet", 399.0, 105.0, 90.0, l1.id, width=24.0)
    _add_fx(canvas, "refrigerator", 390.0, 135.0, 90.0, l1.id)
    _add_fx(canvas, "island_cabinet", 300.0, 96.0, 0.0, l1.id, width=72.0, depth=36.0)

    # Level 1 Dining, Living, Laundry & Garage Utilities
    _add_dining_set(canvas, 90.0, 78.0, vertical=False, layer_id=l1.id)
    _add_fx(canvas, "sofa", 114.0, 178.0, 0.0, l1.id)
    _add_fx(canvas, "end_table", 56.0, 172.0, 0.0, l1.id)
    _add_fx(canvas, "end_table", 172.0, 172.0, 0.0, l1.id)
    _add_fx(canvas, "coffee_table", 114.0, 232.0, 0.0, l1.id)
    _add_fx(canvas, "loveseat", 30.0, 238.0, 270.0, l1.id)
    _add_fx(canvas, "armchair", 182.0, 290.0, 135.0, l1.id)
    _add_fx(canvas, "tv_console", 126.0, 310.0, 180.0, l1.id)

    # Garage Mechanical & Laundry along North garage wall (y=63)
    _add_fx(canvas, "water_heater", 432.0, 76.0, 0.0, l1.id)
    _add_fx(canvas, "furnace", 460.0, 79.0, 0.0, l1.id)
    _add_fx(canvas, "utility_sink", 492.0, 76.0, 0.0, l1.id)
    _add_fx(canvas, "washer", 530.0, 78.0, 0.0, l1.id)
    _add_fx(canvas, "dryer", 562.0, 78.0, 0.0, l1.id)

    # U-shaped switchback staircase (Level 1 -> Level 2) with 36"+ clear top & bottom landings
    stair = Stair(
        identifier=canvas.new_id("stair"),
        layer_id=l1.id,
        start_point=(304.0, 300.0),
        direction_angle=0.0,
        start_level_id=lvl1.id,
        end_level_id=lvl2.id,
        stair_type="U-shaped",
        width=36.0,
        total_rise=106.0,
        riser_height=106.0 / 14.0,
        num_steps=14,
        steps_before_landing=7,
        tread_depth=10.0,
        total_run=120.0,
        landing_depth=38.0,
        inner_radius=2.0,
        turn_direction="left",
        nosing=1.0,
        opening_clearance=2.0,
        has_left_rail=True,
        has_right_rail=True,
        rail_height=36.0,
    )
    canvas.stairs.append(stair)

    # --- Level 2 Perimeter (34' x 27' = 408" x 324" = 918 sq ft) ---
    w2_n = _make_wall(canvas, (0.0, 0.0), (408.0, 0.0), 6.0, 96.0, l2.id, exterior=True, left_finish="Drywall", right_finish="Hardie Lap Siding", left_baseboard=True, right_baseboard=False)
    w2_e = _make_wall(canvas, (408.0, 0.0), (408.0, 324.0), 6.0, 96.0, l2.id, exterior=True, left_finish="Drywall", right_finish="Hardie Lap Siding", left_baseboard=True, right_baseboard=False)
    w2_s = _make_wall(canvas, (408.0, 324.0), (0.0, 324.0), 6.0, 96.0, l2.id, exterior=True, left_finish="Drywall", right_finish="Hardie Lap Siding", left_baseboard=True, right_baseboard=False)
    w2_w = _make_wall(canvas, (0.0, 324.0), (0.0, 0.0), 6.0, 96.0, l2.id, exterior=True, left_finish="Drywall", right_finish="Hardie Lap Siding", left_baseboard=True, right_baseboard=False)
    canvas.wall_sets.append([w2_n, w2_e, w2_s, w2_w])

    # Level 2 interior walls
    w2_north_s = _make_wall(canvas, (0.0, 156.0), (408.0, 156.0), 4.5, 96.0, l2.id)
    w2_pbed_e = _make_wall(canvas, (192.0, 0.0), (192.0, 156.0), 4.5, 96.0, l2.id)
    w2_pbath_e = _make_wall(canvas, (288.0, 0.0), (288.0, 156.0), 4.5, 96.0, l2.id)
    w2_bed2_e = _make_wall(canvas, (156.0, 156.0), (156.0, 324.0), 4.5, 96.0, l2.id)
    w2_hbath_n = _make_wall(canvas, (156.0, 204.0), (240.0, 204.0), 4.5, 96.0, l2.id)
    w2_hbath_e = _make_wall(canvas, (240.0, 204.0), (240.0, 324.0), 4.5, 96.0, l2.id)
    canvas.wall_sets.append([w2_north_s, w2_pbed_e, w2_pbath_e, w2_bed2_e, w2_hbath_n, w2_hbath_e])

    # Level 2 Rooms (is_slab=False)
    _add_room(canvas, "Primary Bedroom", [(0, 0), (192, 0), (192, 156), (0, 156)], 96.0, l2.id, "carpet", "carpet_stipple", "bedroom", is_slab=False, label_pos=(96, 132))
    _add_room(canvas, "Primary Bath", [(192, 0), (288, 0), (288, 156), (192, 156)], 96.0, l2.id, "tile", "tile_offset_half", "bathroom", is_slab=False, label_pos=(240, 82))
    _add_room(canvas, "Bedroom 3", [(288, 0), (408, 0), (408, 156), (288, 156)], 96.0, l2.id, "carpet", "carpet_weave", "bedroom", is_slab=False, label_pos=(348, 134))
    _add_room(canvas, "Bedroom 2", [(0, 156), (156, 156), (156, 324), (0, 324)], 96.0, l2.id, "carpet", "carpet_weave", "bedroom", is_slab=False, label_pos=(78, 286))
    _add_room(canvas, "Hall Bath 2", [(156, 204), (240, 204), (240, 324), (156, 324)], 96.0, l2.id, "tile", "tile_12", "bathroom", is_slab=False, label_pos=(198, 250))
    _add_room(
        canvas,
        "Upper Hall",
        [(156, 156), (408, 156), (408, 324), (240, 324), (240, 204), (156, 204)],
        96.0,
        l2.id,
        "hardwood",
        "wood_plank",
        "hallway",
        is_slab=False,
        label_pos=(288, 180),
    )

    # Level 2 Doors
    _add_door(canvas, w2_north_s, _ratio_for_point(w2_north_s, 174.0, "x"), "single", 32.0, 80.0, l2.id, swing="left", orientation="outswing")
    _add_door(canvas, w2_pbed_e, _ratio_for_point(w2_pbed_e, 128.0, "y"), "single", 30.0, 80.0, l2.id, swing="right", orientation="inswing")
    _add_door(canvas, w2_north_s, _ratio_for_point(w2_north_s, 324.0, "x"), "single", 32.0, 80.0, l2.id, swing="right", orientation="outswing")
    _add_door(canvas, w2_bed2_e, _ratio_for_point(w2_bed2_e, 180.0, "y"), "single", 32.0, 80.0, l2.id, swing="left", orientation="inswing")
    _add_door(canvas, w2_hbath_n, 0.5, "single", 30.0, 80.0, l2.id, swing="left", orientation="inswing")

    # Level 2 Windows
    _add_window(canvas, w2_n, _ratio_for_point(w2_n, 96.0, "x"), "casement", 60.0, 48.0, l2.id)
    _add_window(canvas, w2_n, _ratio_for_point(w2_n, 240.0, "x"), "awning", 30.0, 24.0, l2.id)
    _add_window(canvas, w2_n, _ratio_for_point(w2_n, 348.0, "x"), "double-hung", 48.0, 48.0, l2.id)
    _add_window(canvas, w2_e, _ratio_for_point(w2_e, 78.0, "y"), "sliding", 48.0, 48.0, l2.id)
    _add_window(canvas, w2_e, _ratio_for_point(w2_e, 240.0, "y"), "fixed", 42.0, 48.0, l2.id)
    _add_window(canvas, w2_s, _ratio_for_point(w2_s, 78.0, "x"), "double-hung", 48.0, 48.0, l2.id)
    _add_window(canvas, w2_s, _ratio_for_point(w2_s, 198.0, "x"), "awning", 24.0, 24.0, l2.id)
    _add_window(canvas, w2_w, _ratio_for_point(w2_w, 78.0, "y"), "double-hung", 48.0, 48.0, l2.id)
    _add_window(canvas, w2_w, _ratio_for_point(w2_w, 240.0, "y"), "casement", 48.0, 48.0, l2.id)

    # Level 2 Furniture & Fixtures
    # Primary Bedroom (0..192, 0..156)
    _add_fx(canvas, "bed_king", 96.0, 43.0, 0.0, l2.id)
    _add_fx(canvas, "nightstand", 42.0, 12.0, 0.0, l2.id)
    _add_fx(canvas, "nightstand", 150.0, 12.0, 0.0, l2.id)
    _add_fx(canvas, "dresser", 13.0, 68.0, 270.0, l2.id)
    _add_fx(canvas, "armchair", 22.0, 134.0, 270.0, l2.id)

    # Primary Bath (192..288, 0..156; 21"+ clear in front of vanity)
    _add_fx(canvas, "vanity_double", 225.0, 13.8, 0.0, l2.id)
    _add_fx(canvas, "shower_square", 267.5, 67.0, 90.0, l2.id)
    _add_fx(canvas, "bathtub", 255.0, 138.0, 180.0, l2.id)
    _add_fx(canvas, "toilet", 208.5, 86.0, 270.0, l2.id)

    # Bedroom 3 (288..408, 0..156)
    _add_fx(canvas, "bed_twin", 367.0, 40.5, 90.0, l2.id)
    _add_fx(canvas, "nightstand", 396.0, 74.0, 90.0, l2.id)
    _add_fx(canvas, "dresser", 300.5, 58.0, 270.0, l2.id)
    _add_fx(canvas, "desk", 388.0, 118.0, 90.0, l2.id)
    _add_fx(canvas, "office_chair", 358.0, 118.0, 270.0, l2.id)

    # Bedroom 2 (0..156, 156..324)
    _add_fx(canvas, "bed_queen", 43.0, 240.0, 270.0, l2.id)
    _add_fx(canvas, "nightstand", 12.0, 194.0, 270.0, l2.id)
    _add_fx(canvas, "dresser", 78.0, 311.0, 180.0, l2.id)

    # Hall Bath 2 (156..240, 204..324; tub drain flush against East wall w2_hbath_e)
    _add_fx(canvas, "bathtub", 207.2, 305.5, 180.0, l2.id)
    _add_fx(canvas, "toilet", 224.0, 266.0, 90.0, l2.id)
    _add_fx(canvas, "vanity_single", 226.5, 229.0, 90.0, l2.id)

    # Sync stair holes into Level 2 Hall
    sync_stair_holes(canvas)

    # Roof 1: Garage Gable Roof on Level 1
    canvas.active_layer_id = l1.id
    canvas.mark_walls_as_eave([wg_n, wg_s])
    canvas.mark_walls_as_gable([wg_e, w1_e_gar])
    canvas.generate_roof_from_marked_walls(pitch_rise=5, pitch_run=12, overhang=12.0, material="asphalt_shingle")

    # Roof 2: Main 2nd-Story Hip Roof on Level 2
    canvas.active_layer_id = l2.id
    canvas.mark_walls_as_eave([w2_n, w2_e, w2_s, w2_w])
    canvas.generate_roof_from_marked_walls(pitch_rise=6, pitch_run=12, overhang=18.0, material="asphalt_shingle")

    validate_demo_canvas(canvas, "House 2 (1,836 sq ft 2-Story + Garage)")
    return canvas


# ---------------------------------------------------------------------------
# House 3: 1,512 sq ft | L-Shaped Single Level | 2 Bed | 2 Bath | Home Office
# ---------------------------------------------------------------------------

def build_house3() -> _HeadlessCanvas:
    canvas = _HeadlessCanvas(north_angle=45.0)
    lvl1 = Level(id=canvas.new_id("level"), name="Level 1", elevation=0.0, height=108.0, floor_thickness=10.0)
    canvas.levels.append(lvl1)
    canvas.active_level_id = lvl1.id

    layer1 = Layer(id=canvas.new_id("layer"), name="Level 1 - Main Plan", level_id=lvl1.id)
    canvas.layers.append(layer1)
    canvas.active_layer_id = layer1.id
    lid = layer1.id

    # L-Shaped Exterior Perimeter:
    # Top wing: 48' x 20' (0..576 x 0..240) = 960 sq ft
    # South wing: 24' x 23' (0..288 x 240..516) = 552 sq ft -> Total = 1,512 sq ft
    w_n = _make_wall(canvas, (0.0, 0.0), (576.0, 0.0), 6.0, 108.0, lid, exterior=True, footer=True, left_finish="Drywall", right_finish="Stucco", left_baseboard=True, right_baseboard=False)
    w_e = _make_wall(canvas, (576.0, 0.0), (576.0, 240.0), 6.0, 108.0, lid, exterior=True, footer=True, left_finish="Drywall", right_finish="Stucco", left_baseboard=True, right_baseboard=False)
    w_in_s = _make_wall(canvas, (576.0, 240.0), (288.0, 240.0), 6.0, 108.0, lid, exterior=True, footer=True, left_finish="Drywall", right_finish="Stucco", left_baseboard=True, right_baseboard=False)
    w_in_e = _make_wall(canvas, (288.0, 240.0), (288.0, 516.0), 6.0, 108.0, lid, exterior=True, footer=True, left_finish="Drywall", right_finish="Stucco", left_baseboard=True, right_baseboard=False)
    w_s = _make_wall(canvas, (288.0, 516.0), (0.0, 516.0), 6.0, 108.0, lid, exterior=True, footer=True, left_finish="Drywall", right_finish="Stucco", left_baseboard=True, right_baseboard=False)
    w_w = _make_wall(canvas, (0.0, 516.0), (0.0, 0.0), 6.0, 108.0, lid, exterior=True, footer=True, left_finish="Drywall", right_finish="Stucco", left_baseboard=True, right_baseboard=False)
    canvas.wall_sets.append([w_n, w_e, w_in_s, w_in_e, w_s, w_w])

    # Interior partitions
    w_kd_s = _make_wall(canvas, (0.0, 144.0), (288.0, 144.0), 4.5, 108.0, lid)
    w_east_w = _make_wall(canvas, (288.0, 0.0), (288.0, 240.0), 4.5, 108.0, lid)
    w_off_s = _make_wall(canvas, (288.0, 120.0), (408.0, 120.0), 4.5, 108.0, lid)
    w_laun_n = _make_wall(canvas, (288.0, 168.0), (408.0, 168.0), 4.5, 108.0, lid)
    w_pbed_w = _make_wall(canvas, (408.0, 0.0), (408.0, 240.0), 4.5, 108.0, lid)
    w_pbed_s = _make_wall(canvas, (408.0, 168.0), (576.0, 168.0), 4.5, 108.0, lid)
    w_liv_s = _make_wall(canvas, (0.0, 312.0), (288.0, 312.0), 4.5, 108.0, lid)
    w_bed2_e = _make_wall(canvas, (168.0, 312.0), (168.0, 516.0), 4.5, 108.0, lid)
    w_bath2_n = _make_wall(canvas, (168.0, 360.0), (288.0, 360.0), 4.5, 108.0, lid)
    canvas.wall_sets.append([w_kd_s, w_east_w, w_off_s, w_laun_n, w_pbed_w, w_pbed_s, w_liv_s, w_bed2_e, w_bath2_n])

    # Rooms (all slab=True, 4" thick)
    _add_room(canvas, "Kitchen", [(0, 0), (168, 0), (168, 144), (0, 144)], 108.0, lid, "tile", "tile_18", "kitchen", label_pos=(104, 30))
    _add_room(canvas, "Dining", [(168, 0), (288, 0), (288, 144), (168, 144)], 108.0, lid, "hardwood", "wood_plank", "dining", label_pos=(228, 24))
    _add_room(canvas, "Great Room", [(0, 144), (288, 144), (288, 312), (0, 312)], 108.0, lid, "hardwood", "wood_plank", "living", label_pos=(144, 174))
    _add_room(canvas, "Home Office", [(288, 0), (408, 0), (408, 120), (288, 120)], 108.0, lid, "hardwood", "chevron", "office", label_pos=(348, 60))
    _add_room(canvas, "East Hall", [(288, 120), (408, 120), (408, 168), (288, 168)], 108.0, lid, "hardwood", "wood_plank", "hallway", label_pos=(348, 144))
    _add_room(canvas, "Laundry", [(288, 168), (408, 168), (408, 240), (288, 240)], 108.0, lid, "tile", "tile_12", "utility", label_pos=(348, 188))
    _add_room(canvas, "Primary Bedroom", [(408, 0), (576, 0), (576, 168), (408, 168)], 108.0, lid, "carpet", "carpet_stipple", "bedroom", label_pos=(466, 126))
    _add_room(canvas, "Primary Bath", [(408, 168), (576, 168), (576, 240), (408, 240)], 108.0, lid, "tile", "tile_offset_third", "bathroom", label_pos=(492, 204))
    _add_room(canvas, "South Hall", [(168, 312), (288, 312), (288, 360), (168, 360)], 108.0, lid, "hardwood", "wood_plank", "hallway", label_pos=(228, 336))
    _add_room(canvas, "Bedroom 2", [(0, 312), (168, 312), (168, 516), (0, 516)], 108.0, lid, "carpet", "carpet_weave", "bedroom", label_pos=(84, 344))
    _add_room(canvas, "Full Bath 2", [(168, 360), (288, 360), (288, 516), (168, 516)], 108.0, lid, "tile", "tile_hex", "bathroom", label_pos=(228, 438))

    # Doors
    _add_door(canvas, w_in_e, _ratio_for_point(w_in_e, 276.0, "y"), "single", 36.0, 80.0, lid, swing="left", orientation="inswing")
    _add_door(canvas, w_w, _ratio_for_point(w_w, 228.0, "y"), "sliding", 72.0, 80.0, lid)
    _add_door(canvas, w_east_w, _ratio_for_point(w_east_w, 144.0, "y"), "frame", 42.0, 80.0, lid)
    _add_door(canvas, w_off_s, 0.5, "double", 48.0, 80.0, lid, orientation="outswing")
    _add_door(canvas, w_laun_n, 0.5, "double bi-fold", 48.0, 80.0, lid, orientation="outswing")
    _add_door(canvas, w_pbed_w, _ratio_for_point(w_pbed_w, 144.0, "y"), "single", 32.0, 80.0, lid, swing="left", orientation="outswing")
    _add_door(canvas, w_pbed_s, _ratio_for_point(w_pbed_s, 444.0, "x"), "pocket", 30.0, 80.0, lid, swing="right")
    _add_door(canvas, w_liv_s, _ratio_for_point(w_liv_s, 228.0, "x"), "frame", 42.0, 80.0, lid)
    _add_door(canvas, w_bed2_e, _ratio_for_point(w_bed2_e, 336.0, "y"), "single", 32.0, 80.0, lid, swing="right", orientation="inswing")
    _add_door(canvas, w_bath2_n, 0.5, "single", 30.0, 80.0, lid, swing="left", orientation="inswing")

    # Windows (all 5 types)
    _add_window(canvas, w_n, _ratio_for_point(w_n, 57.0, "x"), "awning", 48.0, 24.0, lid)
    _add_window(canvas, w_n, _ratio_for_point(w_n, 228.0, "x"), "fixed", 48.0, 48.0, lid)
    _add_window(canvas, w_n, _ratio_for_point(w_n, 348.0, "x"), "casement", 48.0, 54.0, lid)
    _add_window(canvas, w_n, _ratio_for_point(w_n, 492.0, "x"), "double-hung", 60.0, 54.0, lid)
    _add_window(canvas, w_e, _ratio_for_point(w_e, 84.0, "y"), "sliding", 48.0, 48.0, lid)
    _add_window(canvas, w_e, _ratio_for_point(w_e, 183.0, "y"), "awning", 24.0, 24.0, lid)
    _add_window(canvas, w_in_e, _ratio_for_point(w_in_e, 438.0, "y"), "awning", 30.0, 24.0, lid)
    _add_window(canvas, w_s, _ratio_for_point(w_s, 84.0, "x"), "double-hung", 60.0, 54.0, lid)
    _add_window(canvas, w_w, _ratio_for_point(w_w, 414.0, "y"), "sliding", 48.0, 48.0, lid)

    # Kitchen Cabinetry & Appliances (0..168, 0..144)
    _add_fx(canvas, "corner_base_cabinet", 21.0, 21.0, 0.0, lid)
    _add_fx(canvas, "corner_upper_cabinet", 15.0, 15.0, 0.0, lid)
    _add_fx(canvas, "sink_base_cabinet", 57.0, 15.0, 0.0, lid, width=36.0)
    _add_fx(canvas, "dishwasher", 87.0, 15.0, 0.0, lid)
    _add_fx(canvas, "base_drawer_cabinet", 111.0, 15.0, 0.0, lid, width=24.0)
    _add_fx(canvas, "upper_cabinet", 111.0, 9.0, 0.0, lid, width=24.0)
    _add_fx(canvas, "tall_pantry", 135.0, 15.0, 0.0, lid, width=24.0)

    _add_fx(canvas, "base_cabinet", 15.0, 51.0, 270.0, lid, width=24.0)
    _add_fx(canvas, "upper_cabinet", 9.0, 51.0, 270.0, lid, width=24.0)
    _add_fx(canvas, "range_stove", 16.0, 78.0, 270.0, lid)
    _add_fx(canvas, "range_hood", 13.0, 78.0, 270.0, lid)
    _add_fx(canvas, "refrigerator", 18.0, 111.0, 270.0, lid)
    _add_fx(canvas, "island_cabinet", 99.0, 78.0, 0.0, lid, width=56.0, depth=28.0)

    # Dining Area (168..288, 0..144)
    _add_dining_set(canvas, 228.0, 78.0, vertical=True, layer_id=lid)

    # Great Room / Living (0..288, 144..312)
    _add_fx(canvas, "sofa", 144.0, 174.0, 0.0, lid)
    _add_fx(canvas, "end_table", 86.0, 168.0, 0.0, lid)
    _add_fx(canvas, "end_table", 202.0, 168.0, 0.0, lid)
    _add_fx(canvas, "coffee_table", 144.0, 222.0, 0.0, lid)
    _add_fx(canvas, "loveseat", 232.0, 228.0, 90.0, lid)
    _add_fx(canvas, "armchair", 68.0, 286.0, 225.0, lid)
    _add_fx(canvas, "tv_console", 132.0, 298.0, 180.0, lid)

    # Home Office (288..408, 0..120)
    _add_fx(canvas, "desk", 340.0, 32.0, 0.0, lid)
    _add_fx(canvas, "office_chair", 340.0, 60.0, 180.0, lid)
    _add_fx(canvas, "bookshelf", 296.5, 34.0, 270.0, lid)
    _add_fx(canvas, "bookshelf", 296.5, 76.0, 270.0, lid)
    _add_fx(canvas, "armchair", 388.0, 28.0, 90.0, lid)

    # Laundry / Mechanical (288..408, 168..240 -> 36"+ front clearance)
    _add_fx(canvas, "washer", 308.0, 221.5, 180.0, lid)
    _add_fx(canvas, "dryer", 338.0, 221.5, 180.0, lid)
    _add_fx(canvas, "water_heater", 368.0, 225.0, 180.0, lid)
    _add_fx(canvas, "furnace", 394.0, 222.0, 180.0, lid)

    # Primary Bedroom (408..576, 0..168)
    _add_fx(canvas, "bed_king", 533.0, 84.0, 90.0, lid)
    _add_fx(canvas, "nightstand", 564.0, 32.0, 90.0, lid)
    _add_fx(canvas, "nightstand", 564.0, 136.0, 90.0, lid)
    _add_fx(canvas, "dresser", 464.0, 13.0, 0.0, lid)
    _add_fx(canvas, "armchair", 436.0, 56.0, 225.0, lid)

    # Primary Bath (408..576, 168..240)
    _add_fx(canvas, "vanity_double", 460.0, 226.0, 180.0, lid)
    _add_fx(canvas, "toilet", 510.0, 222.0, 180.0, lid)
    _add_fx(canvas, "shower_corner", 554.0, 218.0, 180.0, lid)

    # Bedroom 2 (0..168, 312..516)
    _add_fx(canvas, "bed_queen", 84.0, 473.0, 180.0, lid)
    _add_fx(canvas, "nightstand", 38.0, 504.0, 180.0, lid)
    _add_fx(canvas, "nightstand", 130.0, 504.0, 180.0, lid)
    _add_fx(canvas, "dresser", 13.0, 404.0, 270.0, lid)
    _add_fx(canvas, "armchair", 136.0, 396.0, 90.0, lid)

    # Full Bath 2 (168..288, 360..516; tub drain flush against interior West wall w_bed2_e)
    _add_fx(canvas, "bathtub", 200.5, 497.5, 0.0, lid)
    _add_fx(canvas, "shower_square", 188.0, 380.0, 0.0, lid)
    _add_fx(canvas, "vanity_single", 274.0, 384.0, 90.0, lid)
    _add_fx(canvas, "toilet", 270.0, 434.0, 90.0, lid)

    # L-Shaped Intersecting Gable Roof (6/12, 18" overhang, standing seam metal)
    canvas.mark_walls_as_eave([w_n, w_in_s, w_in_e, w_w])
    canvas.mark_walls_as_gable([w_e, w_s])
    canvas.generate_roof_from_marked_walls(pitch_rise=6, pitch_run=12, overhang=18.0, material="standing_seam_metal")

    validate_demo_canvas(canvas, "House 3 (1,512 sq ft L-Shape)")
    return canvas


def main() -> None:
    out_dir = os.path.dirname(os.path.abspath(__file__))
    specs = [
        ("house1_gable_2bed_1_5bath_1200sqft.xml", build_house1),
        ("house2_two_story_3bed_2bath_garage_1800sqft.xml", build_house2),
        ("house3_l_shape_2bed_2bath_office_1500sqft.xml", build_house3),
    ]
    for filename, builder in specs:
        canvas = builder()
        path = os.path.join(out_dir, filename)
        project_io.save_project(canvas, 1920, 1080, path)

        living_sqft = sum(
            polygon_area(r.points) / 144.0
            for r in canvas.rooms
            if r.room_type != "garage"
        )
        furn_count = sum(1 for f in canvas.fixtures if f.category in FURNITURE_CATEGORIES)
        fix_count = len(canvas.fixtures) - furn_count
        wall_count = sum(len(ws) for ws in canvas.wall_sets)
        print(
            f"Generated {filename}:\n"
            f"  Levels={len(canvas.levels)}, LivingSqFt={living_sqft:.1f}, Rooms={len(canvas.rooms)}, "
            f"Walls={wall_count}, Doors={len(canvas.doors)}, Windows={len(canvas.windows)}, "
            f"Roofs={len(canvas.roofs)}, Stairs={len(canvas.stairs)}, "
            f"Cabinets/Plumbing/Appliances={fix_count}, Furniture={furn_count}"
        )
        for rf in canvas.roofs:
            print(
                f"    Roof {rf.identifier} ({rf.roof_type}): ridges={len(rf.ridge_lines)}, "
                f"hips={len(rf.hip_lines)}, valleys={len(rf.valley_lines)}, "
                f"rakes={len(rf.rake_lines)}, eaves={len(rf.eave_lines)}, "
                f"outline_pts={len(rf.outline_points)}, facets={len(rf.roof_planes)}"
            )


if __name__ == "__main__":
    main()
