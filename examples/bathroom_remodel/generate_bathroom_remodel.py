"""Generate all 7 EstiSketch bathroom remodel example XML files using native objects.

Usage:
    python3 examples/bathroom_remodel/generate_bathroom_remodel.py

Outputs in ``examples/bathroom_remodel/``:
    00_existing_bathroom.xml
    01_option1_dry_window_open.xml
    02_option2_partitioned_spa_shower.xml
    03_option3_bcd_shower_linen_wall.xml
    04_option4_cd_vanity_bcd_shower.xml
    05_option5_de_vanity_bcd_shower.xml
    06_option6_bc_vanity_cde_shower.xml
"""

from __future__ import annotations

from dataclasses import dataclass
import math
import os
import sys
from types import SimpleNamespace
from typing import Callable

PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
SRC_ROOT = os.path.join(PROJECT_ROOT, "src")
if SRC_ROOT not in sys.path:
    sys.path.insert(0, SRC_ROOT)

from EstiSketch import project_io  # noqa: E402
from EstiSketch.Canvas.utils import generate_identifier  # noqa: E402
from EstiSketch.components import (  # noqa: E402
    Dimension,
    DimensionChain,
    Door,
    Fixture,
    Layer,
    LeaderCallout,
    Level,
    Polyline,
    Room,
    Text,
    Wall,
    Window,
)
from EstiSketch.config import DEFAULT_SETTINGS  # noqa: E402
from EstiSketch.fixtures_catalog import resolve_fixture_surface  # noqa: E402
from EstiSketch.geometry.design_checks import validate_project_layout_detailed  # noqa: E402

Point = tuple[float, float]
RgbColor = tuple[float, float, float]

_ROOM_POINTS: list[Point] = [
    (0.0, 0.0),
    (72.0, 0.0),
    (168.0, 0.0),
    (168.0, 108.0),
    (72.0, 108.0),
    (72.0, 66.0),
    (0.0, 66.0),
]

_NICHE_COLOR: RgbColor = (0.65, 0.25, 0.15)
_BENCH_COLOR: RgbColor = (0.30, 0.45, 0.55)
_DIM_COLOR: RgbColor = (0.2, 0.2, 0.2)
_LEADER_COLOR: RgbColor = (0.12, 0.12, 0.12)


@dataclass
class _LayerIds:
    """Layer identifier bundle for a single-level bathroom remodel project."""

    arch: str
    fixtures: str
    electrical: str
    annotations: str


class _HeadlessCanvas:
    """Minimal headless canvas exposing the attributes read by ``project_io.save_project``."""

    def __init__(self) -> None:
        self.config = SimpleNamespace(**DEFAULT_SETTINGS)
        self.levels: list[Level] = []
        self.layers: list[Layer] = []
        self.active_level_id: str = ""
        self.active_layer_id: str = ""
        self.wall_sets: list[list[Wall]] = []
        self.rooms: list[Room] = []
        self.floor_openings: list[object] = []
        self.fixtures: list[Fixture] = []
        self.custom_assets: list[object] = []
        self.doors: list[tuple[Wall, Door, float]] = []
        self.windows: list[tuple[Wall, Window, float]] = []
        self.texts: list[Text] = []
        self.dimensions: list[Dimension] = []
        self.dimension_chains: list[DimensionChain] = []
        self.leader_callouts: list[LeaderCallout] = []
        self.polyline_sets: list[list[Polyline]] = []
        self.circles: list[object] = []
        self.arcs: list[object] = []
        self.roofs: list[object] = []
        self.stairs: list[object] = []
        self.groups: list[object] = []
        self.blueprints: list[object] = []
        self.selected_items: list[object] = []
        self.existing_ids: list[str] = []
        self.cut_lower_ceiling_under_stairs: bool = False
        self.north_angle: float = 0.0
        self.ghost_level_id: str | None = None
        self.ghost_opacity: float = 0.25
        self.print_settings: object | None = None
        self.takeoff_state: dict[str, object] = {}
        self.plugin_extensions: dict[str, object] = {}

    def new_id(self, prefix: str) -> str:
        """Return a unique identifier prefixed with ``prefix``."""
        ident = generate_identifier(prefix, self.existing_ids)
        self.existing_ids.append(ident)
        return ident


def _make_wall(
    canvas: _HeadlessCanvas,
    start: Point,
    end: Point,
    width: float,
    height: float,
    layer_id: str,
    *,
    exterior: bool = False,
    left_finish: str = "Drywall",
    right_finish: str = "Drywall",
    left_baseboard: bool = True,
    right_baseboard: bool = True,
) -> Wall:
    """Create a ``Wall`` in inches with explicit finishes and baseboards."""
    wall = Wall(
        start=start,
        end=end,
        width=width,
        height=height,
        exterior_wall=exterior,
        identifier=canvas.new_id("wall"),
        layer_id=layer_id,
    )
    wall.interior_finish = "Drywall"
    wall.exterior_finish = "stucco" if exterior else "Drywall"
    wall.insulation_type = "fiberglass" if exterior else "none"
    wall.left_finish = left_finish
    wall.right_finish = right_finish
    wall.left_baseboard = left_baseboard
    wall.right_baseboard = right_baseboard
    return wall


def _add_door(
    canvas: _HeadlessCanvas,
    wall: Wall,
    ratio: float,
    door_type: str,
    width: float,
    height: float,
    swing: str,
    orientation: str,
    layer_id: str,
) -> Door:
    """Attach a ``Door`` to ``wall`` at ``ratio`` along its centerline."""
    door = Door(
        door_type=door_type,
        width=width,
        height=height,
        swing=swing,
        orientation=orientation,
        identifier=canvas.new_id("door"),
        layer_id=layer_id,
    )
    canvas.doors.append((wall, door, ratio))
    return door


def _add_window(
    canvas: _HeadlessCanvas,
    wall: Wall,
    ratio: float,
    window_type: str,
    width: float,
    height: float,
    layer_id: str,
) -> Window:
    """Attach a ``Window`` to ``wall`` at ``ratio`` along its centerline."""
    win = Window(
        width=width,
        height=height,
        window_type=window_type,
        identifier=canvas.new_id("window"),
        layer_id=layer_id,
    )
    canvas.windows.append((wall, win, ratio))
    return win


def _add_fixture(
    canvas: _HeadlessCanvas,
    symbol_type: str,
    x: float,
    y: float,
    rotation: float,
    layer_id: str,
    *,
    width: float | None = None,
    depth: float | None = None,
    height: float | None = None,
    has_countertop: bool | None = None,
    countertop_overhang: float | None = None,
    countertop_material: str = "quartz",
    has_backsplash: bool = True,
    custom_name: str = "",
) -> Fixture:
    """Create and append a native ``Fixture`` in inches."""
    fx = Fixture(
        symbol_type=symbol_type,
        x=x,
        y=y,
        width=width,
        depth=depth,
        height=height,
        rotation=rotation,
        has_countertop=has_countertop,
        countertop_overhang=countertop_overhang,
        countertop_material=countertop_material,
        has_backsplash=has_backsplash,
        custom_name=custom_name,
        identifier=canvas.new_id("fixture"),
        layer_id=layer_id,
    )
    canvas.fixtures.append(fx)
    return fx


def _add_text(
    canvas: _HeadlessCanvas,
    x: float,
    y: float,
    content: str,
    layer_id: str,
    *,
    width: float = 60.0,
    height: float = 16.0,
    font_size: float = 6.5,
    bold: bool = False,
) -> Text:
    """Create and append an annotation ``Text`` label in inches."""
    txt = Text(
        x=x,
        y=y,
        width=width,
        height=height,
        content=content,
        font_size=font_size,
        font_family="Sans",
        bold=bold,
        identifier=canvas.new_id("text"),
        layer_id=layer_id,
    )
    canvas.texts.append(txt)
    return txt


def _add_dim(
    canvas: _HeadlessCanvas,
    start: Point,
    end: Point,
    offset: float,
    layer_id: str,
    *,
    text_size: float = 8.0,
) -> Dimension:
    """Create and append a ``Dimension`` in inches."""
    dim = Dimension(
        start=start,
        end=end,
        offset=offset,
        text_size=text_size,
        show_arrows=True,
        line_style="solid",
        color=_DIM_COLOR,
        identifier=canvas.new_id("dimension"),
        layer_id=layer_id,
    )
    canvas.dimensions.append(dim)
    return dim


def _add_leader(
    canvas: _HeadlessCanvas,
    tip: Point,
    elbow: Point,
    shoulder: Point,
    text: str,
    layer_id: str,
    *,
    text_size: float = 7.0,
) -> LeaderCallout:
    """Create and append a ``LeaderCallout`` in inches."""
    callout = LeaderCallout(
        tip=tip,
        elbow=elbow,
        shoulder=shoulder,
        text=text,
        text_size=text_size,
        color=_LEADER_COLOR,
        box_border=False,
        arrow_type="arrow",
        line_style="solid",
        identifier=canvas.new_id("leader"),
        layer_id=layer_id,
    )
    canvas.leader_callouts.append(callout)
    return callout


def _add_polyline(
    canvas: _HeadlessCanvas,
    segments: list[tuple[Point, Point]],
    layer_id: str,
    *,
    style: str = "solid",
    color: RgbColor = (0.0, 0.0, 0.0),
) -> None:
    """Append a ``PolylineSet`` of segments to ``canvas``."""
    pset: list[Polyline] = []
    for p0, p1 in segments:
        pl = Polyline(
            start=p0,
            end=p1,
            identifier=canvas.new_id("polyline"),
            layer_id=layer_id,
            color=color,
        )
        pl.style = style
        pset.append(pl)
    canvas.polyline_sets.append(pset)


def _add_sconce(
    canvas: _HeadlessCanvas,
    center: Point,
    wall_axis: str,
    offset_dir: float,
    layer_id: str,
) -> Fixture:
    """Place a native ``wall_sconce`` fixture flush to the wall along ``wall_axis``."""
    cx, cy = center
    if wall_axis == "x":
        fx, fy = cx, cy + 2.0 * offset_dir
        rot = 0.0 if offset_dir >= 0.0 else 180.0
    else:
        fx, fy = cx + 2.0 * offset_dir, cy
        rot = 90.0 if offset_dir <= 0.0 else 270.0
    return _add_fixture(
        canvas,
        "wall_sconce",
        fx,
        fy,
        rot,
        layer_id,
        width=10.0,
        depth=6.0,
        height=8.0,
        custom_name="Vanity Wall Sconce",
    )


def _add_recessed_light(
    canvas: _HeadlessCanvas,
    center: Point,
    layer_id: str,
    *,
    wet_rated: bool = False,
) -> Fixture:
    """Place a native ``recessed_light`` or ``recessed_light_wet`` ceiling fixture."""
    sym = "recessed_light_wet" if wet_rated else "recessed_light"
    name = "Wet-Rated Shower Light" if wet_rated else "Recessed Ceiling Light"
    return _add_fixture(
        canvas,
        sym,
        center[0],
        center[1],
        0.0,
        layer_id,
        custom_name=name,
    )


def _add_exhaust_fan(canvas: _HeadlessCanvas, center: Point, layer_id: str) -> Fixture:
    """Place a native ``exhaust_fan`` ceiling fixture."""
    return _add_fixture(
        canvas,
        "exhaust_fan",
        center[0],
        center[1],
        0.0,
        layer_id,
        custom_name="High-CFM Exhaust Fan",
    )


def _add_niche_marker(
    canvas: _HeadlessCanvas,
    x0: float,
    y0: float,
    x1: float,
    y1: float,
    layer_id: str,
) -> None:
    """Draw a recessed shampoo-niche rectangle + diagonal on the annotations layer."""
    _add_polyline(
        canvas,
        [((x0, y0), (x1, y0)), ((x1, y0), (x1, y1)), ((x1, y1), (x0, y1)), ((x0, y1), (x0, y0))],
        layer_id,
        color=_NICHE_COLOR,
    )
    _add_polyline(
        canvas,
        [((x0, y0), (x1, y1))],
        layer_id,
        style="dashed",
        color=_NICHE_COLOR,
    )


def _build_base_shell(
    room_name: str,
    title: str,
    subtitle: str,
) -> tuple[_HeadlessCanvas, _LayerIds]:
    """Initialize level, 4 standard layers, perimeter walls, slab room, door, window, and dims."""
    canvas = _HeadlessCanvas()
    lvl = Level(
        id=canvas.new_id("level"),
        name="Level 1",
        elevation=0.0,
        height=96.0,
        floor_thickness=10.0,
    )
    canvas.levels.append(lvl)
    canvas.active_level_id = lvl.id

    arch_lid = canvas.new_id("layer")
    fix_lid = canvas.new_id("layer")
    elec_lid = canvas.new_id("layer")
    anno_lid = canvas.new_id("layer")
    canvas.layers.extend([
        Layer(id=arch_lid, name="Architecture", level_id=lvl.id),
        Layer(id=fix_lid, name="Fixtures & Millwork", level_id=lvl.id),
        Layer(id=elec_lid, name="Electrical & Ventilation", level_id=lvl.id),
        Layer(id=anno_lid, name="Annotations & Dimensions", level_id=lvl.id),
    ])
    canvas.active_layer_id = arch_lid
    lids = _LayerIds(arch=arch_lid, fixtures=fix_lid, electrical=elec_lid, annotations=anno_lid)

    # Perimeter walls (clockwise A->B->C->D->E->F->G->A, interior is left of travel).
    w_ab = _make_wall(
        canvas, (-2.25, -3.0), (72.0, -3.0), 6.0, 96.0, arch_lid,
        exterior=True, left_finish="Stucco", right_finish="Drywall",
        left_baseboard=False, right_baseboard=True,
    )
    w_bc = _make_wall(
        canvas, (72.0, -3.0), (170.25, -3.0), 6.0, 96.0, arch_lid,
        exterior=True, left_finish="Stucco", right_finish="Drywall",
        left_baseboard=False, right_baseboard=True,
    )
    w_cd = _make_wall(canvas, (170.25, -3.0), (170.25, 110.25), 4.5, 96.0, arch_lid)
    w_de = _make_wall(canvas, (170.25, 110.25), (69.75, 110.25), 4.5, 96.0, arch_lid)
    w_ef = _make_wall(canvas, (69.75, 110.25), (69.75, 68.25), 4.5, 96.0, arch_lid)
    w_fg = _make_wall(canvas, (69.75, 68.25), (-2.25, 68.25), 4.5, 96.0, arch_lid)
    w_ga = _make_wall(canvas, (-2.25, 68.25), (-2.25, -3.0), 4.5, 96.0, arch_lid)
    canvas.wall_sets.append([w_ab, w_bc, w_cd, w_de, w_ef, w_fg, w_ga])

    room = Room(
        points=list(_ROOM_POINTS),
        height=96.0,
        identifier=canvas.new_id("room"),
        layer_id=arch_lid,
    )
    room.floor_type = "tile"
    room.floor_pattern = "tile_12"
    room.wall_finish = "Drywall"
    room.room_type = "bathroom"
    room.name = room_name
    room.show_tag = False
    room.is_slab = True
    room.slab_thickness = 4.0
    room.slab_reinforcement = "wire_mesh"
    room.slab_edge_type = "thickened"
    canvas.rooms.append(room)

    _add_door(canvas, w_fg, 0.6354166666666666, "single", 36.0, 80.0, "right", "inswing", arch_lid)
    _add_window(canvas, w_bc, 0.6106870229007634, "fixed", 24.0, 24.0, arch_lid)

    # Shared title block, perimeter dimensions, North chain, and window callout.
    _add_text(canvas, 0.0, -48.0, title, anno_lid, width=180.0, height=18.0, font_size=11.0, bold=True)
    _add_text(canvas, 0.0, -36.0, subtitle, anno_lid, width=220.0, height=14.0, font_size=8.0)
    _add_leader(
        canvas,
        tip=(132.0, -6.0),
        elbow=(142.0, -16.0),
        shoulder=(152.0, -16.0),
        text='24"x24" Octagonal Window\n(Fixed, Exterior Wall BC)',
        layer_id=anno_lid,
    )
    _add_dim(canvas, (168.0, 0.0), (168.0, 108.0), -18.0, anno_lid)
    _add_dim(canvas, (72.0, 108.0), (168.0, 108.0), 18.0, anno_lid)
    _add_dim(canvas, (72.0, 66.0), (72.0, 108.0), 18.0, anno_lid)
    _add_dim(canvas, (0.0, 66.0), (72.0, 66.0), 18.0, anno_lid)
    _add_dim(canvas, (0.0, 0.0), (0.0, 66.0), 18.0, anno_lid)

    canvas.dimension_chains.append(
        DimensionChain(
            points=[(0.0, 0.0), (72.0, 0.0), (168.0, 0.0)],
            offset=-16.0,
            summary_dimension=True,
            summary_offset=12.0,
            text_size=8.0,
            show_arrows=True,
            arrow_style="architectural_tick",
            line_style="solid",
            color=_DIM_COLOR,
            witness_gap=4.0,
            witness_overhang=6.0,
            identifier=canvas.new_id("dim_chain"),
            layer_id=anno_lid,
        )
    )
    return canvas, lids


def _finalize_canvas(canvas: _HeadlessCanvas, label: str) -> None:
    """Resolve fixture slab elevations and enforce clean architectural validation."""
    for fx in canvas.fixtures:
        resolve_fixture_surface(fx, canvas.rooms)

    issues = validate_project_layout_detailed(canvas)
    is_wet_window = any(
        tag in label for tag in ("03_option3", "04_option4", "05_option5")
    )
    unexpected = [
        iss
        for iss in issues
        if not (is_wet_window and iss.category == "Window Obstruction")
    ]
    assert not unexpected, f"{label} layout issues: {[i.message for i in unexpected]}"


def build_00_existing() -> _HeadlessCanvas:
    """Build ``00_existing_bathroom.xml`` with the 32\"x42\" shower rotated properly into SE."""
    canvas, lids = _build_base_shell(
        room_name="Existing Bathroom",
        title="00 — Existing Bathroom (Baseline)",
        subtitle=(
            'Concrete Slab | 105 sq ft Interior | Partition FB, Corner Closet, '
            '60"x60" Jacuzzi & 32"x42" Shower'
        ),
    )

    # Interior partition FB, corner storage closet, and 32"x42" shower alcove north stub wall.
    w_fb = _make_wall(canvas, (72.0, -3.0), (72.0, 68.25), 4.5, 96.0, lids.arch)
    canvas.wall_sets.append([w_fb])
    _add_door(canvas, w_fb, 0.6877192982456141, "single", 36.0, 80.0, "left", "inswing", lids.arch)

    w_closet_s = _make_wall(canvas, (72.0, 26.0), (106.0, 26.0), 4.5, 96.0, lids.arch)
    w_closet_e = _make_wall(canvas, (106.0, 26.0), (106.0, -3.0), 4.5, 96.0, lids.arch)
    canvas.wall_sets.append([w_closet_s, w_closet_e])
    _add_door(canvas, w_closet_s, 0.5, "bi-fold", 24.0, 80.0, "left", "outswing", lids.arch)

    # 32" wide alcove (x=136..168) x 42" deep (y=66..108): north stub wall spans 136.0 -> 170.25.
    w_shower_n = _make_wall(
        canvas, (136.0, 63.0), (170.25, 63.0), 4.5, 96.0, lids.arch,
        left_finish="Tile", right_finish="Drywall",
        left_baseboard=False, right_baseboard=True,
    )
    canvas.wall_sets.append([w_shower_n])

    # Native fixtures on concrete slab (base_elevation resolved to 4.0").
    _add_fixture(
        canvas, "vanity_double", 34.875, 10.5, 0.0, lids.fixtures,
        width=69.75, depth=21.0, height=32.0,
        has_countertop=True, countertop_overhang=1.0,
        custom_name='70" x 22" Double Vanity',
    )
    _add_fixture(
        canvas, "bathtub", 138.125, 30.0, 180.0, lids.fixtures,
        width=59.75, depth=60.0, height=20.0,
        custom_name='60" x 60" Corner Jacuzzi',
    )
    _add_fixture(
        canvas, "shower_square", 152.0, 87.0, 90.0, lids.fixtures,
        width=42.0, depth=32.0, height=80.0,
        custom_name='32" x 42" Shower',
    )
    _add_fixture(
        canvas, "toilet", 86.0, 87.0, 270.0, lids.fixtures,
        width=18.0, depth=28.0, height=29.0,
        custom_name="Toilet",
    )

    # Annotations & labels.
    _add_text(canvas, 77.0, 8.0, 'Storage\nCloset\n(32"x24")', lids.annotations)
    _add_text(canvas, 12.0, 24.5, '72" x 22" Double Vanity', lids.annotations, font_size=7.0, bold=True)
    _add_text(canvas, 118.0, 24.0, '60" x 60"\nCorner Jacuzzi', lids.annotations, font_size=7.0, bold=True)
    _add_text(canvas, 138.0, 81.0, '32" x 42"\nShower', lids.annotations, font_size=6.5, bold=True)
    _add_text(canvas, 74.5, 97.5, "Toilet", lids.annotations)
    _add_text(canvas, 118.5, 68.0, "High-CFM\nExhaust Fan", lids.annotations)

    # Electrical & ventilation symbols.
    _add_sconce(canvas, (18.0, 1.0), "x", 1.0, lids.electrical)
    _add_sconce(canvas, (54.0, 1.0), "x", 1.0, lids.electrical)
    _add_recessed_light(canvas, (36.0, 42.0), lids.electrical)
    _add_recessed_light(canvas, (96.0, 54.0), lids.electrical)
    _add_recessed_light(canvas, (96.0, 87.0), lids.electrical)
    _add_recessed_light(canvas, (152.0, 87.0), lids.electrical, wet_rated=True)
    _add_exhaust_fan(canvas, (112.0, 72.0), lids.electrical)

    _finalize_canvas(canvas, "00_existing_bathroom")
    return canvas


def build_01_option1() -> _HeadlessCanvas:
    """Build ``01_option1_dry_window_open.xml`` with native vanity, tall linen, console, toilet, shower."""
    canvas, lids = _build_base_shell(
        room_name="Bathroom Remodel — Option 1",
        title="01 — Option 1: Dry Window & Open Plan",
        subtitle=(
            'Lowest Slab Work | Open Plan (FB/Closet/Jacuzzi Removed) | '
            '42"x60" Walk-In Shower | Window Stays Dry'
        ),
    )

    _add_fixture(
        canvas, "vanity_double", 36.0, 10.5, 0.0, lids.fixtures,
        width=72.0, depth=21.0, height=32.0,
        has_countertop=True, countertop_overhang=1.0,
        custom_name='72" x 22" Double Vanity',
    )
    _add_fixture(
        canvas, "tall_pantry", 87.0, 11.0, 0.0, lids.fixtures,
        width=30.0, depth=22.0, height=84.0,
        has_countertop=False,
        custom_name='30" x 22" Tall Linen',
    )
    _add_fixture(
        canvas, "base_drawer_cabinet", 137.0, 8.5, 0.0, lids.fixtures,
        width=54.0, depth=17.0, height=30.0,
        has_countertop=True, countertop_overhang=1.0,
        custom_name='54" x 18" Low Linen / Cosmetic Console',
    )
    _add_fixture(
        canvas, "shower_square", 147.0, 78.0, 90.0, lids.fixtures,
        width=60.0, depth=42.0, height=80.0,
        custom_name='42" x 60" Walk-In Shower',
    )
    _add_fixture(
        canvas, "toilet", 86.0, 87.0, 270.0, lids.fixtures,
        width=18.0, depth=28.0, height=29.0,
        custom_name='Toilet (26"+ clr)',
    )

    _add_text(canvas, 12.0, 24.5, '72" x 22" Double Vanity', lids.annotations, font_size=7.0, bold=True)
    _add_text(canvas, 74.5, 6.0, '30"x22"\nTall Linen', lids.annotations)
    _add_text(canvas, 112.0, 6.5, '54"x18" Low Linen / Cosmetic Console', lids.annotations)
    _add_text(
        canvas, 130.0, 68.0, '42" x 60"\nWalk-In Shower\n(Glass W/N)',
        lids.annotations, font_size=7.0, bold=True,
    )
    _add_text(canvas, 74.5, 97.5, 'Toilet (26"+ clr)', lids.annotations)
    _add_text(canvas, 108.5, 70.0, "High-CFM\nExhaust Fan", lids.annotations)
    _add_dim(canvas, (99.5, 98.0), (126.0, 98.0), 6.0, lids.annotations, text_size=7.0)
    _add_niche_marker(canvas, 165.5, 68.0, 168.0, 86.0, lids.annotations)
    _add_leader(
        canvas,
        tip=(166.5, 77.0),
        elbow=(184.0, 77.0),
        shoulder=(192.0, 77.0),
        text="Built-in Shampoo/Soap\nNiche (Wall CD)",
        layer_id=lids.annotations,
    )

    _add_sconce(canvas, (18.0, 1.0), "x", 1.0, lids.electrical)
    _add_sconce(canvas, (54.0, 1.0), "x", 1.0, lids.electrical)
    _add_recessed_light(canvas, (36.0, 44.0), lids.electrical)
    _add_recessed_light(canvas, (96.0, 42.0), lids.electrical)
    _add_recessed_light(canvas, (138.0, 32.0), lids.electrical)
    _add_recessed_light(canvas, (147.0, 66.0), lids.electrical, wet_rated=True)
    _add_recessed_light(canvas, (147.0, 92.0), lids.electrical, wet_rated=True)
    _add_exhaust_fan(canvas, (102.0, 74.0), lids.electrical)

    _finalize_canvas(canvas, "01_option1")
    return canvas


def build_02_option2() -> _HeadlessCanvas:
    """Build ``02_option2_partitioned_spa_shower.xml`` with partitioned spa shower & alcove toilet."""
    canvas, lids = _build_base_shell(
        room_name="Bathroom Remodel — Option 2",
        title="02 — Option 2: Partitioned Spa Shower",
        subtitle=(
            'Oversized 55"x54" Shower w/ Bench | 36" Toilet Privacy Alcove on DE | '
            '5" Tiled Plumbing/Niche Wall'
        ),
    )

    w_niche = _make_wall(
        canvas, (110.5, 110.25), (110.5, 54.0), 5.0, 96.0, lids.arch,
        left_finish="Drywall", right_finish="Tile",
        left_baseboard=True, right_baseboard=False,
    )
    canvas.wall_sets.append([w_niche])

    _add_fixture(
        canvas, "vanity_double", 36.0, 10.5, 0.0, lids.fixtures,
        width=72.0, depth=21.0, height=32.0,
        has_countertop=True, countertop_overhang=1.0,
        custom_name='72" x 22" Double Vanity',
    )
    _add_fixture(
        canvas, "tall_pantry", 84.0, 11.0, 0.0, lids.fixtures,
        width=24.0, depth=22.0, height=84.0,
        has_countertop=False,
        custom_name='24" x 22" Tall Linen',
    )
    _add_fixture(
        canvas, "base_drawer_cabinet", 138.0, 8.5, 0.0, lids.fixtures,
        width=60.0, depth=17.0, height=30.0,
        has_countertop=True, countertop_overhang=1.0,
        custom_name='60" x 18" Cosmetic / Linen Counter',
    )
    _add_fixture(
        canvas, "toilet", 90.0, 94.0, 180.0, lids.fixtures,
        width=18.0, depth=28.0, height=29.0,
        custom_name='Toilet (36" Alcove)',
    )
    _add_fixture(
        canvas, "shower_square", 140.5, 81.0, 180.0, lids.fixtures,
        width=55.0, depth=54.0, height=80.0,
        custom_name='55" x 54" Spa Shower w/ Bench',
    )

    _add_text(canvas, 12.0, 24.5, '72" x 22" Double Vanity', lids.annotations, font_size=7.0, bold=True)
    _add_text(canvas, 74.0, 6.0, '24"x22"\nLinen', lids.annotations)
    _add_text(canvas, 112.0, 6.5, '60"x18" Cosmetic / Linen Counter', lids.annotations)
    _add_text(canvas, 80.0, 75.5, 'Toilet\n(36" Alcove)', lids.annotations)
    _add_text(canvas, 122.0, 97.5, "Built-In Tiled Bench", lids.annotations)
    _add_text(canvas, 120.0, 68.0, '55" x 54"\nSpa Shower', lids.annotations, font_size=7.0, bold=True)
    _add_text(canvas, 108.5, 38.0, "High-CFM\nExhaust Fan", lids.annotations)

    _add_niche_marker(canvas, 111.5, 64.0, 113.5, 82.0, lids.annotations)
    _add_polyline(
        canvas,
        [((113.0, 93.0), (168.0, 93.0))],
        lids.annotations,
        style="dashed",
        color=_BENCH_COLOR,
    )
    _add_leader(
        canvas,
        tip=(111.5, 73.0),
        elbow=(92.0, 54.0),
        shoulder=(74.0, 54.0),
        text='5" Plumbing &\nNiche Wall',
        layer_id=lids.annotations,
    )

    _add_sconce(canvas, (18.0, 1.0), "x", 1.0, lids.electrical)
    _add_sconce(canvas, (54.0, 1.0), "x", 1.0, lids.electrical)
    _add_recessed_light(canvas, (36.0, 44.0), lids.electrical)
    _add_recessed_light(canvas, (90.0, 38.0), lids.electrical)
    _add_recessed_light(canvas, (140.0, 34.0), lids.electrical)
    _add_recessed_light(canvas, (90.0, 86.0), lids.electrical)
    _add_recessed_light(canvas, (130.0, 74.0), lids.electrical, wet_rated=True)
    _add_recessed_light(canvas, (154.0, 74.0), lids.electrical, wet_rated=True)
    _add_exhaust_fan(canvas, (102.0, 42.0), lids.electrical)

    _finalize_canvas(canvas, "02_option2")
    return canvas


def build_03_option3() -> _HeadlessCanvas:
    """Build ``03_option3_bcd_shower_linen_wall.xml`` with BCD shower and east linen wall."""
    canvas, lids = _build_base_shell(
        room_name="Bathroom Remodel — Option 3",
        title="03 — Option 3: Showcase 5' BCD Shower & Linen Wall",
        subtitle=(
            'Continuous ABC Layout | 60"x44" BCD Shower w/ Window | 6" Wing Wall | '
            '54"x18" Floor-to-Ceiling Linen Wall'
        ),
    )

    w_wing = _make_wall(
        canvas, (105.0, -3.0), (105.0, 44.0), 6.0, 96.0, lids.arch,
        left_finish="Tile", right_finish="Drywall",
        left_baseboard=False, right_baseboard=True,
    )
    canvas.wall_sets.append([w_wing])

    _add_fixture(
        canvas, "vanity_double", 36.0, 10.5, 0.0, lids.fixtures,
        width=72.0, depth=21.0, height=32.0,
        has_countertop=True, countertop_overhang=1.0,
        custom_name='72" x 22" Double Vanity',
    )
    _add_fixture(
        canvas, "tall_pantry", 87.0, 11.0, 0.0, lids.fixtures,
        width=30.0, depth=22.0, height=84.0,
        has_countertop=False,
        custom_name='30" x 22" Tall Linen Tower',
    )
    _add_fixture(
        canvas, "shower_square", 138.0, 22.0, 0.0, lids.fixtures,
        width=60.0, depth=44.0, height=80.0,
        custom_name='60" x 44" Walk-In Shower',
    )
    _add_fixture(
        canvas, "tall_pantry", 159.0, 81.0, 90.0, lids.fixtures,
        width=54.0, depth=18.0, height=84.0,
        has_countertop=False,
        custom_name='54" x 18" Linen / Cosmetic / Hamper',
    )
    _add_fixture(
        canvas, "toilet", 86.0, 87.0, 270.0, lids.fixtures,
        width=18.0, depth=28.0, height=29.0,
        custom_name="Toilet",
    )

    _add_text(canvas, 12.0, 24.5, '72" x 22" Double Vanity', lids.annotations, font_size=7.0, bold=True)
    _add_text(canvas, 74.5, 5.0, '30"x22"\nTall Linen\nTower', lids.annotations)
    _add_text(
        canvas, 120.0, 16.0, '60" x 44"\nWalk-In Shower\n(Natural Light)',
        lids.annotations, font_size=7.0, bold=True,
    )
    _add_text(canvas, 151.5, 68.0, '54"x18"\nLinen /\nCosmetic /\nHamper', lids.annotations)
    _add_text(canvas, 74.5, 97.5, "Toilet", lids.annotations)
    _add_text(canvas, 128.5, 60.0, "High-CFM\nExhaust Fan", lids.annotations)

    _add_niche_marker(canvas, 106.5, 12.0, 108.5, 30.0, lids.annotations)
    _add_leader(
        canvas,
        tip=(105.0, 36.0),
        elbow=(92.0, 50.0),
        shoulder=(76.0, 50.0),
        text='6" Tiled Wing Wall\n(Valve & Niches)',
        layer_id=lids.annotations,
    )

    _add_sconce(canvas, (18.0, 1.0), "x", 1.0, lids.electrical)
    _add_sconce(canvas, (54.0, 1.0), "x", 1.0, lids.electrical)
    _add_recessed_light(canvas, (36.0, 44.0), lids.electrical)
    _add_recessed_light(canvas, (92.0, 62.0), lids.electrical)
    _add_recessed_light(canvas, (126.0, 86.0), lids.electrical)
    _add_recessed_light(canvas, (126.0, 22.0), lids.electrical, wet_rated=True)
    _add_recessed_light(canvas, (152.0, 22.0), lids.electrical, wet_rated=True)
    _add_exhaust_fan(canvas, (122.0, 64.0), lids.electrical)

    _finalize_canvas(canvas, "03_option3")
    return canvas


def build_04_option4() -> _HeadlessCanvas:
    """Build ``04_option4_cd_vanity_bcd_shower.xml`` with east wall vanity and BCD shower."""
    canvas, lids = _build_base_shell(
        room_name="Bathroom Remodel — Option 4",
        title="04 — Option 4: East Wall Vanity & Corner BCD Shower",
        subtitle=(
            '72"x18" AB Linen/Cosmetic Wall | 30"x22" BC Tower | '
            '60"x42" BCD Shower | 60"x22" CD Double Vanity'
        ),
    )

    w_wing = _make_wall(
        canvas, (105.0, -3.0), (105.0, 42.0), 6.0, 96.0, lids.arch,
        left_finish="Tile", right_finish="Drywall",
        left_baseboard=False, right_baseboard=True,
    )
    canvas.wall_sets.append([w_wing])

    _add_fixture(
        canvas, "base_drawer_cabinet", 36.0, 8.5, 0.0, lids.fixtures,
        width=72.0, depth=17.0, height=34.5,
        has_countertop=True, countertop_overhang=1.0,
        custom_name='72" x 18" Linen & Cosmetic Cabinet',
    )
    _add_fixture(
        canvas, "tall_pantry", 87.0, 11.0, 0.0, lids.fixtures,
        width=30.0, depth=22.0, height=84.0,
        has_countertop=False,
        custom_name='30" x 22" Tall Linen Tower',
    )
    _add_fixture(
        canvas, "shower_square", 138.0, 21.0, 0.0, lids.fixtures,
        width=60.0, depth=42.0, height=80.0,
        custom_name='60" x 42" Walk-In Shower',
    )
    _add_fixture(
        canvas, "vanity_double", 157.5, 78.0, 90.0, lids.fixtures,
        width=60.0, depth=21.0, height=32.0,
        has_countertop=True, countertop_overhang=1.0,
        custom_name='60" x 22" Double Vanity',
    )
    _add_fixture(
        canvas, "toilet", 86.0, 87.0, 270.0, lids.fixtures,
        width=18.0, depth=28.0, height=29.0,
        custom_name='Toilet (46"+ clr)',
    )

    _add_text(canvas, 4.0, 6.5, '72" x 18" Built-In Linen & Cosmetic Cabinet Wall', lids.annotations)
    _add_text(canvas, 74.5, 5.0, '30"x22"\nTall Linen\nTower', lids.annotations)
    _add_text(
        canvas, 120.0, 15.0, '60" x 42"\nWalk-In Shower\n(Glass Y=42")',
        lids.annotations, font_size=7.0, bold=True,
    )
    _add_text(
        canvas, 122.0, 72.0, '60" x 22"\nDouble Vanity',
        lids.annotations, font_size=6.5, bold=True,
    )
    _add_text(canvas, 74.5, 97.5, 'Toilet (46"+ clr)', lids.annotations)
    _add_text(canvas, 122.5, 58.0, "High-CFM\nExhaust Fan", lids.annotations)
    _add_dim(canvas, (99.5, 98.0), (146.0, 98.0), 6.0, lids.annotations, text_size=7.0)

    _add_niche_marker(canvas, 106.5, 11.0, 108.5, 29.0, lids.annotations)
    _add_leader(
        canvas,
        tip=(105.0, 34.0),
        elbow=(92.0, 48.0),
        shoulder=(76.0, 48.0),
        text='6" Tiled Wing Wall\n(Valve & Cubbies)',
        layer_id=lids.annotations,
    )

    _add_sconce(canvas, (167.0, 63.0), "y", -1.0, lids.electrical)
    _add_sconce(canvas, (167.0, 93.0), "y", -1.0, lids.electrical)
    _add_recessed_light(canvas, (36.0, 42.0), lids.electrical)
    _add_recessed_light(canvas, (94.0, 62.0), lids.electrical)
    _add_recessed_light(canvas, (122.0, 82.0), lids.electrical)
    _add_recessed_light(canvas, (126.0, 21.0), lids.electrical, wet_rated=True)
    _add_recessed_light(canvas, (152.0, 21.0), lids.electrical, wet_rated=True)
    _add_exhaust_fan(canvas, (116.0, 62.0), lids.electrical)

    _finalize_canvas(canvas, "04_option4")
    return canvas


def build_05_option5() -> _HeadlessCanvas:
    """Build ``05_option5_de_vanity_bcd_shower.xml`` with south wall vanity and half-wall alcove."""
    canvas, lids = _build_base_shell(
        room_name="Bathroom Remodel — Option 5",
        title="05 — Option 5: South Wall Vanity & Corner BCD Shower",
        subtitle=(
            '72"x18" AB Linen Wall | 60"x44" BCD Shower | '
            '60"x22" DE Double Vanity | 31.5" Toilet Alcove w/ Half-Wall'
        ),
    )

    w_wing = _make_wall(
        canvas, (105.0, -3.0), (105.0, 44.0), 6.0, 96.0, lids.arch,
        left_finish="Tile", right_finish="Drywall",
        left_baseboard=False, right_baseboard=True,
    )
    canvas.wall_sets.append([w_wing])

    # Shift half-wall west 2.25" (center x=105.75) so east face is x=108.0 for the 60" vanity.
    w_half = _make_wall(canvas, (105.75, 110.25), (105.75, 86.0), 4.5, 42.0, lids.arch)
    canvas.wall_sets.append([w_half])

    _add_fixture(
        canvas, "base_drawer_cabinet", 36.0, 8.5, 0.0, lids.fixtures,
        width=72.0, depth=17.0, height=34.5,
        has_countertop=True, countertop_overhang=1.0,
        custom_name='72" x 18" Linen & Cosmetic Cabinet',
    )
    _add_fixture(
        canvas, "tall_pantry", 87.0, 11.0, 0.0, lids.fixtures,
        width=30.0, depth=22.0, height=84.0,
        has_countertop=False,
        custom_name='30" x 22" Tall Linen Tower',
    )
    _add_fixture(
        canvas, "shower_square", 138.0, 22.0, 0.0, lids.fixtures,
        width=60.0, depth=44.0, height=80.0,
        custom_name='60" x 44" Walk-In Shower',
    )
    _add_fixture(
        canvas, "vanity_double", 138.0, 97.5, 180.0, lids.fixtures,
        width=60.0, depth=21.0, height=32.0,
        has_countertop=True, countertop_overhang=1.0,
        custom_name='60" x 22" Double Vanity',
    )
    _add_fixture(
        canvas, "toilet", 87.75, 94.0, 180.0, lids.fixtures,
        width=18.0, depth=28.0, height=29.0,
        custom_name='Toilet (31.5" Alcove)',
    )

    _add_text(canvas, 4.0, 6.5, '72" x 18" Built-In Linen & Cosmetic Cabinet Wall', lids.annotations)
    _add_text(canvas, 74.5, 5.0, '30"x22"\nTall Linen\nTower', lids.annotations)
    _add_text(
        canvas, 120.0, 16.0, '60" x 44"\nWalk-In Shower\n(Glass Y=44")',
        lids.annotations, font_size=7.0, bold=True,
    )
    _add_text(canvas, 116.0, 76.5, '60" x 22" Double Vanity', lids.annotations, bold=True)
    _add_text(canvas, 78.0, 75.5, 'Toilet\n(31.5" Alcove)', lids.annotations)
    _add_text(canvas, 120.5, 58.0, "High-CFM\nExhaust Fan", lids.annotations)
    _add_dim(canvas, (158.0, 44.0), (158.0, 86.0), -6.0, lids.annotations, text_size=7.0)

    _add_niche_marker(canvas, 106.5, 12.0, 108.5, 30.0, lids.annotations)
    _add_leader(
        canvas,
        tip=(105.0, 36.0),
        elbow=(92.0, 50.0),
        shoulder=(76.0, 50.0),
        text='6" Tiled Wing Wall\n(Valve & Cubbies)',
        layer_id=lids.annotations,
    )
    _add_leader(
        canvas,
        tip=(105.75, 86.0),
        elbow=(96.0, 70.0),
        shoulder=(82.0, 70.0),
        text='Optional 42"\nPrivacy Half-Wall',
        layer_id=lids.annotations,
        text_size=6.5,
    )

    _add_sconce(canvas, (123.0, 107.0), "x", -1.0, lids.electrical)
    _add_sconce(canvas, (153.0, 107.0), "x", -1.0, lids.electrical)
    _add_recessed_light(canvas, (36.0, 42.0), lids.electrical)
    _add_recessed_light(canvas, (96.0, 56.0), lids.electrical)
    _add_recessed_light(canvas, (140.0, 64.0), lids.electrical)
    _add_recessed_light(canvas, (87.75, 86.0), lids.electrical)
    _add_recessed_light(canvas, (126.0, 22.0), lids.electrical, wet_rated=True)
    _add_recessed_light(canvas, (152.0, 22.0), lids.electrical, wet_rated=True)
    _add_exhaust_fan(canvas, (114.0, 62.0), lids.electrical)

    _finalize_canvas(canvas, "05_option5")
    return canvas


def build_06_option6() -> _HeadlessCanvas:
    """Build ``06_option6_bc_vanity_cde_shower.xml`` with shifted BC vanity and CDE shower."""
    canvas, lids = _build_base_shell(
        room_name="Bathroom Remodel — Option 6",
        title="06 — Option 6: Shifted BC Vanity & Corner CDE Shower (Dry Window)",
        subtitle=(
            '66"x18" AB Linen Wall | 60"x22" BC Vanity (Off Sightline) | '
            '42"x60" CDE Shower | Dry Window'
        ),
    )

    _add_fixture(
        canvas, "base_drawer_cabinet", 33.0, 8.5, 0.0, lids.fixtures,
        width=66.0, depth=17.0, height=34.5,
        has_countertop=True, countertop_overhang=1.0,
        custom_name='66" x 18" Linen & Cosmetic Cabinet',
    )
    _add_fixture(
        canvas, "vanity_double", 96.0, 10.5, 0.0, lids.fixtures,
        width=60.0, depth=21.0, height=32.0,
        has_countertop=True, countertop_overhang=1.0,
        custom_name='60" x 22" Double Vanity (BC)',
    )
    _add_fixture(
        canvas, "base_cabinet", 162.5, 24.0, 90.0, lids.fixtures,
        width=36.0, depth=11.0, height=34.5,
        has_countertop=True, countertop_overhang=1.0,
        custom_name='36" x 12" Shallow Cabinet / Towel Warmer',
    )
    _add_fixture(
        canvas, "shower_square", 147.0, 78.0, 90.0, lids.fixtures,
        width=60.0, depth=42.0, height=80.0,
        custom_name='42" x 60" Walk-In Shower',
    )
    _add_fixture(
        canvas, "toilet", 86.0, 87.0, 270.0, lids.fixtures,
        width=18.0, depth=28.0, height=29.0,
        custom_name='Toilet (26"+ clr)',
    )

    _add_text(canvas, 4.0, 6.5, '66" x 18" Linen & Cosmetic Cabinet', lids.annotations)
    _add_text(
        canvas, 78.0, 24.5, '60" x 22" Double Vanity (BC)',
        lids.annotations, font_size=7.0, bold=True,
    )
    _add_text(
        canvas, 157.0, 12.0, '36"x12"\nShallow\nCabinet /\nTowel\nWarmer',
        lids.annotations,
    )
    _add_text(
        canvas, 130.0, 68.0, '42" x 60"\nWalk-In Shower\n(Glass W/N)',
        lids.annotations, font_size=7.0, bold=True,
    )
    _add_text(canvas, 74.5, 97.5, 'Toilet (26"+ clr)', lids.annotations)
    _add_text(canvas, 108.5, 70.0, "High-CFM\nExhaust Fan", lids.annotations)
    _add_dim(canvas, (99.5, 98.0), (126.0, 98.0), 6.0, lids.annotations, text_size=7.0)
    _add_dim(canvas, (86.0, 22.0), (86.0, 78.0), 6.0, lids.annotations, text_size=7.0)

    _add_niche_marker(canvas, 165.5, 68.0, 168.0, 86.0, lids.annotations)
    _add_leader(
        canvas,
        tip=(166.5, 77.0),
        elbow=(184.0, 77.0),
        shoulder=(192.0, 77.0),
        text="Built-in Shampoo/Soap\nNiche (Wall CD)",
        layer_id=lids.annotations,
    )

    _add_sconce(canvas, (81.0, 1.0), "x", 1.0, lids.electrical)
    _add_sconce(canvas, (111.0, 1.0), "x", 1.0, lids.electrical)
    _add_recessed_light(canvas, (36.0, 44.0), lids.electrical)
    _add_recessed_light(canvas, (96.0, 46.0), lids.electrical)
    _add_recessed_light(canvas, (138.0, 28.0), lids.electrical)
    _add_recessed_light(canvas, (147.0, 66.0), lids.electrical, wet_rated=True)
    _add_recessed_light(canvas, (147.0, 92.0), lids.electrical, wet_rated=True)
    _add_exhaust_fan(canvas, (102.0, 74.0), lids.electrical)

    _finalize_canvas(canvas, "06_option6")
    return canvas


def _fx_aabb(fx: Fixture) -> tuple[float, float, float, float]:
    """Return 2D axis-aligned bounding box ``(min_x, min_y, max_x, max_y)`` in inches."""
    pts = fx.world_corners(include_overhang=False)
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    return (min(xs), min(ys), max(xs), max(ys))


def main() -> None:
    """Regenerate all 7 bathroom remodel XML files and verify their native fixtures."""
    out_dir = os.path.dirname(os.path.abspath(__file__))
    specs: list[tuple[str, Callable[[], _HeadlessCanvas]]] = [
        ("00_existing_bathroom.xml", build_00_existing),
        ("01_option1_dry_window_open.xml", build_01_option1),
        ("02_option2_partitioned_spa_shower.xml", build_02_option2),
        ("03_option3_bcd_shower_linen_wall.xml", build_03_option3),
        ("04_option4_cd_vanity_bcd_shower.xml", build_04_option4),
        ("05_option5_de_vanity_bcd_shower.xml", build_05_option5),
        ("06_option6_bc_vanity_cde_shower.xml", build_06_option6),
    ]
    for filename, builder in specs:
        canvas = builder()
        # Verify fixtures in overlapping vertical Z bands do not overlap each other in XY.
        for i in range(len(canvas.fixtures)):
            a = canvas.fixtures[i]
            az0, az1 = float(a.elevation), float(a.elevation) + float(a.height)
            ax0, ay0, ax1, ay1 = _fx_aabb(a)
            for j in range(i + 1, len(canvas.fixtures)):
                b = canvas.fixtures[j]
                bz0, bz1 = float(b.elevation), float(b.elevation) + float(b.height)
                if min(az1, bz1) - max(az0, bz0) <= 0.5:
                    continue
                bx0, by0, bx1, by1 = _fx_aabb(b)
                ox = min(ax1, bx1) - max(ax0, bx0)
                oy = min(ay1, by1) - max(ay0, by0)
                assert ox <= 0.5 or oy <= 0.5, (
                    f"{filename}: overlap between {a.symbol_type} "
                    f"and {b.symbol_type}"
                )

        path = os.path.join(out_dir, filename)
        project_io.save_project(canvas, 1600, 1000, path)
        wall_count = sum(len(ws) for ws in canvas.wall_sets)
        syms = [fx.symbol_type for fx in canvas.fixtures]
        assert math.isclose(sum(fx.base_elevation for fx in canvas.fixtures), 4.0 * len(syms))
        print(
            f"Generated {filename}: walls={wall_count}, doors={len(canvas.doors)}, "
            f"windows={len(canvas.windows)}, fixtures={len(syms)} {syms}"
        )


if __name__ == "__main__":
    main()
