import math
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

from .Canvas.utils import generate_identifier


@dataclass
class Level:
    """Represents a vertical building level (story)."""
    id: str = ""  # Unique identifier
    name: str = "Level 1"
    elevation: float = 0.0
    height: float = 96.0  # Default 8ft
    floor_thickness: float = 10.0  # Thickness of floor structure

    def __post_init__(self) -> None:
        if not self.id:
            self.id = generate_identifier("level")

    @property
    def identifier(self) -> str:
        """Alias for id so all objects expose .identifier consistently."""
        return self.id

    @identifier.setter
    def identifier(self, value: str) -> None:
        self.id = value


@dataclass
class Layer:
    """Represents a layer that objects can be assigned to."""
    id: str = ""  # Unique identifier (e.g., "layer-abc123...")
    name: str = "Layer 0"  # Display name
    visible: bool = True  # Whether objects on this layer are drawn
    locked: bool = False  # Whether objects on this layer can be selected/edited
    opacity: float = 1.0  # Layer opacity (0.0 to 1.0)
    # ID of the level this layer belongs to. Empty = Global.
    level_id: str = ""
    color: Optional[Tuple[float, float, float]] = None
    line_weight: str = "default"
    line_style: str = "solid"

    def __post_init__(self) -> None:
        if not self.id:
            self.id = generate_identifier("layer")

    @property
    def identifier(self) -> str:
        """Alias for id so all objects expose .identifier consistently."""
        return self.id

    @identifier.setter
    def identifier(self, value: str) -> None:
        self.id = value


def is_ground_floor_level(level_id: str, levels: Sequence[object]) -> bool:
    """Return True if ``level_id`` corresponds to the ground-floor level.

    Wall footers only belong on the ground/foundation story. For multi-story
    buildings the ground floor is the lowest-elevation level (clamped to
    ``>= 0.0`` inches so basement/sub-grade levels below elevation ``0.0`` do
    not prevent footers at ``0.0`` or lowest positive ground elevation). Global
    or unassigned levels (empty ``level_id`` or empty ``levels``) return
    ``True`` for single-level backwards compatibility.

    Args:
        level_id: Identifier of the target ``Level`` (or ``ParsedLevel``).
        levels: Sequence of project level objects exposing ``.id`` and
            ``.elevation`` (in inches).

    Returns:
        ``True`` if footers are permitted on this level, otherwise ``False``.
    """
    if not level_id or not levels:
        return True
    target = next((lv for lv in levels if getattr(lv, "id", "") == level_id), None)
    if target is None:
        return True
    min_elev = min(float(getattr(lv, "elevation", 0.0) or 0.0) for lv in levels)
    max_footer_elev = max(0.0, min_elev)
    target_elev = float(getattr(target, "elevation", 0.0) or 0.0)
    return target_elev <= max_footer_elev + 0.01


def is_layer_on_ground_floor(
    layer_id: str,
    layers: Sequence[object],
    levels: Sequence[object],
) -> bool:
    """Return True if ``layer_id`` is on the ground-floor level or global.

    Args:
        layer_id: Identifier of the layer owning an object.
        layers: Sequence of ``Layer`` objects exposing ``.id`` and ``.level_id``.
        levels: Sequence of ``Level`` objects exposing ``.id`` and ``.elevation``.

    Returns:
        ``True`` if the layer is global, missing, or bound to the ground floor.
    """
    if not layer_id or not layers or not levels:
        return True
    layer = next((ly for ly in layers if getattr(ly, "id", "") == layer_id), None)
    if layer is None:
        return True
    return is_ground_floor_level(str(getattr(layer, "level_id", "") or ""), levels)


WALL_FINISH_OPTIONS = [
    "Drywall",
    "Painted Drywall",
    "Plaster",
    "Tile",
    "T&G Wood",
    "Wainscoting",
    "Vinyl Siding",
    "Hardie Lap Siding",
    "Metal Siding",
    "T-111 Siding",
    "Stucco",
    "Brick",
    "Stone Veneer",
    "Exposed Concrete",
    "Bare Studs",
    "None",
]

EXTERIOR_WALL_FINISHES = {
    "Vinyl Siding",
    "Hardie Lap Siding",
    "Metal Siding",
    "T-111 Siding",
    "Stucco",
    "Brick",
    "Stone Veneer",
}

UNFINISHED_WALL_FINISHES: frozenset[str] = frozenset({
    "bare studs",
    "exposed studs",
    "unfinished",
    "none",
})


def is_unfinished_wall_finish(finish: str | None) -> bool:
    """Return True if ``finish`` represents an uncovered/bare-stud wall surface."""
    if finish is None:
        return False
    return str(finish).strip().lower() in UNFINISHED_WALL_FINISHES


BARN_DOOR_TYPES: frozenset[str] = frozenset({"barn swing", "double barn swing"})
DOOR_PANEL_MATERIALS: tuple[str, ...] = ("T-111", "Plywood")


def normalize_door_panel_material(value: str | None) -> str:
    """Normalize a barn swing door panel material to ``"T-111"`` or ``"Plywood"``."""
    raw = (value or "").strip().lower()
    if "ply" in raw:
        return "Plywood"
    return "T-111"


@dataclass(eq=False)
class Wall:
    def __init__(
            self,
            start,
            end,
            width,
            height,
            exterior_wall=False,
            identifier="",
            layer_id: str = "",
            is_curved=False,
            arc_center=None,
            arc_radius=None,
            visible=True,
            locked=False,
            height_at_end=None,
            custom_name: str = "",
            comment: str = ""):
        self.identifier = (
            identifier if identifier else generate_identifier("wall")
        )  # unique string identifier
        self.layer_id = layer_id  # layer this wall belongs to
        self.visible = visible
        self.locked = locked
        self.custom_name = custom_name
        self.comment = comment
        self.start = start  # tuple of (x, y)
        self.end = end      # tuple of (x, y)
        self.width = width  # integer (inches)
        self.height = height  # integer (inches) - start height
        self.height_at_end = (
            height_at_end if height_at_end is not None else height
        )  # integer (inches) - end height
        self.exterior_wall = exterior_wall  # boolean

        # Curved wall properties
        self.is_curved = is_curved  # True if this is a curved/arc wall
        self.arc_center = arc_center if is_curved else None  # (x, y) center of arc
        self.arc_radius = arc_radius if is_curved else None  # radius of arc in inches

        # Footer properties
        self.footer = False
        self.footer_left_offset = 6.0
        self.footer_right_offset = 6.0
        self.footer_depth = 8.0

        # Symbolic wall - only renders footer, wall itself not shown
        self.symbolic = False

        # Material properties
        self.material = "wood"
        self.interior_finish = "drywall"
        self.exterior_finish = "stucco"
        self.left_finish = "Drywall"
        self.right_finish = "Drywall"
        self.left_color = None
        self.right_color = None
        self.left_baseboard = False
        self.right_baseboard = False
        self.baseboard_profile = "colonial"
        self.left_crown = "none"
        self.right_crown = "none"
        self.left_chair_rail = "none"
        self.right_chair_rail = "none"
        self.trim_color = None
        self.left_tile_pattern = "none"
        self.right_tile_pattern = "none"
        self.left_tile_zone = "full"
        self.right_tile_zone = "full"
        self.left_tile_scale = 1.0
        self.right_tile_scale = 1.0
        self.left_tile_color = None
        self.right_tile_color = None

        # Construction details
        self.stud_spacing = 16
        self.insulation_type = "fiberglass"
        self.fire_rating = "1"

    @property
    def is_sloped(self) -> bool:
        """Returns True if the wall start and end heights differ."""
        return abs(self.height - self.height_at_end) > 0.01

    @property
    def min_height(self) -> float:
        """Returns the lower height of the wall ends."""
        return min(self.height, self.height_at_end)

    @property
    def max_height(self) -> float:
        """Returns the higher height of the wall ends."""
        return max(self.height, self.height_at_end)

    @property
    def avg_height(self) -> float:
        """Returns average height of the wall."""
        return (self.height + self.height_at_end) / 2.0


@dataclass(eq=False)
class Polyline:
    def __init__(
            self,
            start,
            end,
            identifier="",
            layer_id: str = "",
            color: tuple = (0.0, 0.0, 0.0),
            visible=True,
            locked=False,
            custom_name: str = "",
            comment: str = ""):
        self.identifier = (
            identifier if identifier else generate_identifier("polyline")
        )  # unique string identifier
        self.layer_id = layer_id  # layer this polyline belongs to
        self.visible = visible
        self.locked = locked
        self.custom_name = custom_name
        self.comment = comment
        self.start = start  # tuple of (x, y)
        self.end = end      # tuple of (x, y)
        self.style = "solid"  # or "dashed"
        self.color = color


@dataclass
class Hole:
    """A floor opening in a Room, derived from the object that created it.

    ``source_id`` links back to that object (e.g. ``"stair:<identifier>"``);
    ``points`` are regenerated from it and are not the source of truth.
    ``ceiling_only`` holes (lower-level ceiling under a stair) don't open the
    floor and only affect ceiling takeoff.
    """
    source_id: str = ""
    points: List[Tuple[float, float]] = field(default_factory=list)
    ceiling_only: bool = False
    identifier: str = ""

    def __post_init__(self) -> None:
        if not self.identifier:
            self.identifier = generate_identifier("hole")


FLOOR_OPENING_TYPES = [
    ("opening", "Floor Opening"),
    ("atrium", "Atrium"),
    ("lightwell", "Lightwell"),
    ("courtyard", "Courtyard"),
    ("elevator", "Elevator Shaft"),
    ("shaft", "Mechanical / Utility Shaft"),
    ("double_height", "Double-Height / Open to Below"),
]

FLOOR_OPENING_DEFAULT_LABELS = {
    "opening": "OPEN TO BELOW",
    "atrium": "ATRIUM",
    "lightwell": "LIGHTWELL",
    "courtyard": "COURTYARD",
    "elevator": "ELEVATOR",
    "shaft": "SHAFT",
    "double_height": "OPEN TO BELOW",
}


@dataclass(eq=False)
class FloorOpening:
    """Manual polygon floor/ceiling opening (atrium, shaft, elevator, stairwell, etc.)."""

    def __init__(
        self,
        points: List[Tuple[float, float]],
        opening_type: str = "opening",
        label: str = "",
        ceiling_only: bool = False,
        show_cross: bool = True,
        show_label: bool = True,
        has_railing: bool = False,
        rail_height: float = 36.0,
        identifier: str = "",
        layer_id: str = "",
        visible: bool = True,
        locked: bool = False,
        custom_name: str = "",
        comment: str = "",
    ):
        self.identifier = identifier if identifier else generate_identifier("opening")
        self.layer_id = layer_id
        self.visible = visible
        self.locked = locked
        self.custom_name = custom_name
        self.comment = comment
        self.points = [tuple(pt) for pt in points]
        self.opening_type = opening_type
        self.label = label
        self.ceiling_only = ceiling_only
        self.show_cross = show_cross
        self.show_label = show_label
        self.has_railing = bool(has_railing)
        self.rail_height = float(rail_height)

    @property
    def display_label(self) -> str:
        """Return explicit custom label or default architectural label for ``opening_type``."""
        text = (self.label or "").strip()
        if text:
            return text
        if self.ceiling_only and self.opening_type == "opening":
            return "CEILING OPENING"
        return FLOOR_OPENING_DEFAULT_LABELS.get(self.opening_type, "OPEN TO BELOW")


@dataclass(eq=False)
class Fixture:
    """Parametric architectural cabinet, vanity, plumbing fixture, appliance, or HVAC unit."""

    def __init__(
        self,
        symbol_type: str = "base_cabinet",
        x: float = 0.0,
        y: float = 0.0,
        width: Optional[float] = None,
        depth: Optional[float] = None,
        height: Optional[float] = None,
        rotation: float = 0.0,
        elevation: Optional[float] = None,
        mount_surface: Optional[str] = None,
        base_elevation: float = 0.0,
        has_countertop: Optional[bool] = None,
        countertop_overhang: Optional[float] = None,
        countertop_thickness: float = 1.5,
        countertop_material: str = "quartz",
        has_backsplash: bool = True,
        door_swing: str = "left",
        fill_color: Optional[Tuple[float, float, float]] = None,
        countertop_color: Optional[Tuple[float, float, float]] = None,
        category: str = "",
        identifier: str = "",
        layer_id: str = "",
        visible: bool = True,
        locked: bool = False,
        custom_name: str = "",
        comment: str = "",
        material_overrides: Optional[Dict[str, Dict[str, object]]] = None,
        custom_glb_path: str = "",
        shower_specs: Optional[Dict[str, object]] = None,
    ):
        from .fixtures_catalog import get_fixture_spec, normalize_shower_specs

        spec = get_fixture_spec(symbol_type)
        self.identifier = identifier if identifier else generate_identifier("fixture")
        self.layer_id = layer_id
        self.visible = visible
        self.locked = locked
        self.custom_name = custom_name
        self.comment = comment

        self.symbol_type = symbol_type
        self.category = category if category else spec["category"]
        self.x = float(x)
        self.y = float(y)
        self.width = float(width if width is not None else spec["width"])
        self.depth = float(depth if depth is not None else spec["depth"])
        self.height = float(height if height is not None else spec["height"])
        self.rotation = float(rotation) % 360.0
        self.elevation = float(elevation if elevation is not None else spec["elevation"])
        self.mount_surface = mount_surface if mount_surface else spec["mount_surface"]
        self.base_elevation = float(base_elevation)

        ct_default = bool(spec["has_countertop"])
        self.has_countertop = ct_default if has_countertop is None else has_countertop
        oh_default = float(spec["countertop_overhang"]) if self.has_countertop else 0.0
        self.countertop_overhang = float(
            countertop_overhang if countertop_overhang is not None else oh_default
        )
        self.countertop_thickness = float(countertop_thickness)
        self.countertop_material = countertop_material or "quartz"
        self.has_backsplash = has_backsplash
        self.door_swing = door_swing or "left"
        self.fill_color = fill_color
        self.countertop_color = countertop_color
        self.material_overrides: Dict[str, Dict[str, object]] = (
            dict(material_overrides) if isinstance(material_overrides, dict) else {}
        )
        self.custom_glb_path: str = str(custom_glb_path or "")
        if symbol_type == "custom_tile_shower" or (
            isinstance(shower_specs, dict) and shower_specs
        ):
            self.shower_specs: Dict[str, object] = normalize_shower_specs(shower_specs)
        else:
            self.shower_specs = {}

    @property
    def is_upper(self) -> bool:
        """Return True if this fixture is wall- or ceiling-hung above counter height."""
        from .fixtures_catalog import get_fixture_spec

        if bool(get_fixture_spec(self.symbol_type).get("is_upper", False)):
            return True
        if self.mount_surface == "ceiling":
            return True
        return self.elevation >= 42.0 and self.mount_surface == "wall"

    @property
    def total_top_elevation(self) -> float:
        """Return top elevation in inches above datum (floor/slab + elevation + height + countertop)."""
        ct = self.countertop_thickness if self.has_countertop else 0.0
        return self.base_elevation + self.elevation + self.height + ct

    def world_corners(self, include_overhang: bool = False) -> List[Tuple[float, float]]:
        """Return 4 world-coordinate bounding corners in inches."""
        import math

        hw = self.width / 2.0
        hd = self.depth / 2.0
        extra = (
            float(self.countertop_overhang)
            if (include_overhang and self.has_countertop and self.countertop_overhang > 0)
            else 0.0
        )
        local_pts = [(-hw, -hd), (hw, -hd), (hw, hd + extra), (-hw, hd + extra)]
        rad = math.radians(self.rotation)
        ca, sa = math.cos(rad), math.sin(rad)
        return [
            (self.x + lx * ca - ly * sa, self.y + lx * sa + ly * ca)
            for lx, ly in local_pts
        ]

    def point_inside(self, px: float, py: float, tolerance: float = 0.0) -> bool:
        """Return True if model point ``(px, py)`` falls inside this fixture's 2D footprint."""
        import math

        dx = px - self.x
        dy = py - self.y
        rad = math.radians(-self.rotation)
        ca, sa = math.cos(rad), math.sin(rad)
        lx = dx * ca - dy * sa
        ly = dx * sa + dy * ca

        hw = self.width / 2.0 + tolerance
        hd = self.depth / 2.0 + tolerance
        extra = float(self.countertop_overhang) if (self.has_countertop and self.countertop_overhang > 0) else 0.0
        if not (-hw <= lx <= hw and -hd <= ly <= hd + extra):
            return False
        if self.symbol_type in ("corner_base_cabinet", "corner_upper_cabinet"):
            arm = (12.0 if self.symbol_type == "corner_upper_cabinet" else 24.0) + tolerance
            return (lx <= -self.width / 2.0 + arm) or (ly <= -self.depth / 2.0 + arm)
        return True


CEILING_TYPES: Tuple[Tuple[str, str], ...] = (
    ("flat", "Flat (Standard)"),
    ("dropped", "Dropped / Suspended"),
    ("vaulted", "Vaulted (Pitched)"),
    ("tray", "Tray / Coffered"),
    ("cathedral", "Cathedral (Follow Roof)"),
    ("none", "None (Open / Porch)"),
)

VAULT_DIRECTIONS: Tuple[Tuple[str, str], ...] = (
    ("auto", "Auto (Longest Axis)"),
    ("x", "Ridge East–West (X)"),
    ("y", "Ridge North–South (Y)"),
    ("single_slope", "Single Slope"),
)


@dataclass(eq=False)
class Room:
    def __init__(self,
                 points: List[Tuple[float,
                                    float]],
                 height: float = 96.0,
                 identifier="",
                 layer_id: str = "",
                 visible=True,
                 locked=False,
                 custom_name: str = "",
                 comment: str = ""):
        self.identifier = (
            identifier if identifier else generate_identifier("room")
        )  # unique string identifier
        self.layer_id = layer_id  # layer this room belongs to
        self.visible = visible
        self.locked = locked
        self.custom_name = custom_name
        self.comment = comment
        # List of (x, y) tuples defining the room vertices
        self.points = points
        self.height = height  # Room height in inches
        self.ceiling_type: str = "flat"  # flat, dropped, vaulted, tray, cathedral, none
        self.ceiling_drop: float = 12.0  # inches below room.height (dropped / tray border)
        self.vault_pitch: float = 4.0  # rise per 12" run (vaulted)
        self.vault_direction: str = "auto"  # auto, x, y, single_slope
        self.vault_flat_peak: float = 0.0  # flat center strip width in inches (vaulted)
        self.tray_border_width: float = 24.0  # perimeter soffit width in inches (tray)
        self.ceiling_pattern: str = "none"
        self.ceiling_pattern_rotation: float = 0.0
        self.ceiling_pattern_scale: float = 1.0
        self.ceiling_color: tuple[float, float, float] | None = None
        self.floor_type = "default"
        self.floor_pattern = "none"
        self.pattern_rotation = 0.0
        self.pattern_scale = 1.0
        self.wall_finish = "default"
        self.room_type = "undefined"
        self.name = ""
        self.room_number: str = ""
        self.show_tag: bool = True
        self.show_area: bool = True
        self.show_perimeter: bool = False
        # Derived floor openings (see Hole); regenerated from their sources
        self.holes: List[Hole] = []

        # Foundation properties (none | slab | skids)
        self.foundation_type: str = "none"
        self.slab_thickness = 4.0  # inches (typical 4" slab)
        self.slab_reinforcement = "wire_mesh"  # wire_mesh, rebar_grid, fiber
        self.slab_edge_type = "thickened"  # thickened, monolithic, floating
        self.skid_size: str = "4x6"  # nominal: 4x4, 4x6, 6x6
        self.skid_spacing: float = 48.0  # inches on-center
        self.skid_direction: str = "auto"  # auto, x, y

    @property
    def is_slab(self) -> bool:
        """Return True when the room uses a concrete slab foundation."""
        return self.foundation_type == "slab"

    @is_slab.setter
    def is_slab(self, value: bool) -> None:
        if bool(value):
            self.foundation_type = "slab"
        elif self.foundation_type == "slab":
            self.foundation_type = "none"


@dataclass(eq=False)
class Door:
    def __init__(
            self,
            door_type: str,
            width: float,
            height: float,
            swing: str,
            orientation: str,
            identifier="",
            layer_id: str = "",
            visible=True,
            locked=False,
            custom_name: str = "",
            comment: str = ""):
        self.identifier = (
            identifier if identifier else generate_identifier("door")
        )  # unique string identifier
        self.layer_id = layer_id  # layer this door belongs to
        self.visible = visible
        self.locked = locked
        self.custom_name = custom_name
        self.comment = comment
        self.door_type = door_type  # Type of door
        self.width = width  # Door width in inches
        self.height = height    # Door height in inches
        self.swing = swing  # Door swing direction (e.g., "left", "right")
        # Orientation of the door (e.g., "inswing", "outswing")
        self.orientation = orientation
        # (x, y) tuple for independent doors (not on a wall)
        self.floating_pos = None
        self.casing_profile = "standard"
        self.casing_color = None
        self.panel_material: str = "T-111"


@dataclass(eq=False)
class Window:
    def __init__(
            self,
            width: float,
            height: float,
            window_type: str,
            identifier="",
            layer_id: str = "",
            visible=True,
            locked=False,
            custom_name: str = "",
            comment: str = ""):
        self.identifier = (
            identifier if identifier else generate_identifier("window")
        )  # unique string identifier
        self.layer_id = layer_id  # layer this window belongs to
        self.visible = visible
        self.locked = locked
        self.custom_name = custom_name
        self.comment = comment
        self.width = width  # Window width in inches
        self.height = height  # Window height in inches
        self.window_type = window_type  # Type of window
        # (x, y) tuple for independent windows (not on a wall)
        self.floating_pos = None
        self.casing_profile = "standard"
        self.casing_color = None


@dataclass(eq=False)
class Text:
    x: float
    y: float
    content: str = "Text"
    width: float = 100.0
    height: float = 50.0
    identifier: str = ""
    layer_id: str = ""  # layer this text belongs to
    visible: bool = True
    locked: bool = False
    font_size: float = 12.0
    font_family: str = "Sans"
    bold: bool = False
    italic: bool = False
    underline: bool = False
    rotation: float = 0.0  # Rotation angle in degrees
    color: tuple = (0.0, 0.0, 0.0)  # RGB color
    style_id: str = ""
    custom_name: str = ""
    comment: str = ""

    def __post_init__(self) -> None:
        if not self.identifier:
            self.identifier = generate_identifier("text")


@dataclass(eq=False)
class Dimension:
    start: tuple  # (x, y) start point in inches
    end: tuple  # (x, y) end point in inches
    offset: float  # Perpendicular distance from measured line (in inches)
    identifier: str = ""
    layer_id: str = ""  # layer this dimension belongs to
    visible: bool = True
    locked: bool = False
    text_size: float = 12.0  # Font size for dimension text
    show_arrows: bool = True  # Whether to show extension arrows
    line_style: str = "solid"  # "solid" or "dashed"
    color: tuple = (0.0, 0.0, 0.0)  # RGB color
    dimension_type: str = "linear"  # "linear", "radial", or "diameter"
    associative: bool = True  # Auto-update when linked target moves or resizes
    target_type: str = ""  # "", "wall", "circle", or "arc"
    target_id: str = ""  # Linked object identifier
    target_side: int = 0  # Wall face side: 0=center, +1=left, -1=right
    radius: float = 0.0  # Effective radius in inches for radial/diameter dims
    custom_name: str = ""
    comment: str = ""

    def __post_init__(self) -> None:
        if not self.identifier:
            self.identifier = generate_identifier("dimension")


@dataclass(eq=False)
class Circle:
    center: tuple  # (x, y) in inches
    radius: float  # in inches
    identifier: str = ""
    layer_id: str = ""
    visible: bool = True
    locked: bool = False
    line_style: str = "solid"
    color: tuple = (0.0, 0.0, 0.0)
    custom_name: str = ""
    comment: str = ""

    def __post_init__(self) -> None:
        if not self.identifier:
            self.identifier = generate_identifier("circle")


@dataclass(eq=False)
class Arc:
    center: tuple  # (x, y) in inches
    radius: float  # in inches
    start_angle: float  # radians
    end_angle: float  # radians
    identifier: str = ""
    layer_id: str = ""
    visible: bool = True
    locked: bool = False
    line_style: str = "solid"
    color: tuple = (0.0, 0.0, 0.0)
    custom_name: str = ""
    comment: str = ""

    def __post_init__(self) -> None:
        if not self.identifier:
            self.identifier = generate_identifier("arc")


@dataclass(eq=False)
class Stair:
    """Represents a staircase spanning between levels or within a level."""

    # Standard object properties
    identifier: str = ""
    layer_id: str = ""
    visible: bool = True
    locked: bool = False

    # Placement
    start_point: Tuple[float, float] = (0.0, 0.0)  # (x, y) where stairs begin (bottom)
    direction_angle: float = 0.0  # radians, direction of ascent

    # Level spanning
    start_level_id: str = ""  # Level where stairs start (bottom)
    end_level_id: str = ""    # Level where stairs end (top)

    # Type
    stair_type: str = "straight"  # "straight", "L-shaped", "U-shaped", "spiral"
    width: float = 36.0  # inches

    # Vertical dimensions
    total_rise: float = 106.0  # inches (default for 8ft wall + 10in floor)
    riser_height: float = 7.57  # inches per step
    num_steps: int = 14

    # Horizontal dimensions
    tread_depth: float = 11.0  # inches
    total_run: float = 143.0  # inches (calculated: (num_steps-1) * tread_depth)
    nosing: float = 1.0  # inches

    # Extra clearance (inches) added around the floor opening this stair cuts
    opening_clearance: float = 0.0

    # Railings
    has_left_rail: bool = True
    has_right_rail: bool = True
    has_opening_railing: bool = False
    rail_height: float = 36.0  # inches

    # Visual
    show_up_arrow: bool = True
    show_step_count: bool = True

    # L-Shaped / U-Shaped Specifics (for future use)
    landing_depth: float = 36.0
    turn_direction: str = "left"  # "left", "right"
    steps_before_landing: int = 0  # 0 = auto-calculate (half)
    winder_count: int = 0  # L-shaped: 0 = flat landing, 2-5 = pie-shaped winder treads

    # Spiral Specifics (for future use)
    inner_radius: float = 6.0
    rotation_degrees: float = 270.0
    custom_name: str = ""
    comment: str = ""

    def __post_init__(self) -> None:
        if not self.identifier:
            self.identifier = generate_identifier("stair")


@dataclass(eq=False)
class BackgroundImage:
    """A raster blueprint/underlay image placed behind the drawing.

    The image is positioned by its top-left corner (``x``, ``y``) in model
    inches and scaled by ``scale_x``/``scale_y`` (inches per source pixel).
    The raw encoded file bytes are kept in ``image_data`` so projects stay
    portable; ``image_path`` is only informational.
    """
    identifier: str = ""
    image_path: str = ""
    x: float = 0.0          # Origin (top-left) in model inches
    y: float = 0.0
    scale_x: float = 1.0    # Inches per pixel
    scale_y: float = 1.0
    rotation: float = 0.0   # Degrees, rotated about the origin
    opacity: float = 0.5    # 0.0 to 1.0
    visible: bool = True
    locked: bool = True     # Locked from accidental drag
    level_id: str = ""      # Associated building level ("" = every level)
    name: str = ""
    image_data: bytes = b""  # Encoded image file contents (PNG/JPG/...)
    pixel_width: int = 0
    pixel_height: int = 0

    def __post_init__(self) -> None:
        if not self.identifier:
            self.identifier = generate_identifier("blueprint")


@dataclass(eq=False)
class DimensionChain:
    """Represents a continuous string of aligned dimensions sharing a common baseline.

    Attributes:
        points: Ordered list of (x, y) coordinates defining measurement points.
        offset: Perpendicular offset distance (inches) from baseline.
        summary_dimension: Whether to render an overall cumulative summary dimension.
        summary_offset: Extra perpendicular distance (inches) for the summary line.
        identifier: Unique string ID.
        layer_id: Layer ID this chain belongs to.
        visible: Whether chain is rendered.
        locked: Whether chain is locked from editing.
        text_size: Font size in points.
        show_arrows: Whether to render arrows or architectural tick marks.
        arrow_style: "architectural_tick" or "arrow".
        line_style: "solid" or "dashed".
        color: RGB tuple (0.0 to 1.0).
        witness_gap: Distance (inches) from measured point to witness line start.
        witness_overhang: Distance (inches) witness line extends past dimension line.
    """
    points: List[Tuple[float, float]] = field(default_factory=list)
    offset: float = 18.0
    summary_dimension: bool = True
    summary_offset: float = 16.0
    identifier: str = ""
    layer_id: str = ""
    visible: bool = True
    locked: bool = False
    text_size: float = 12.0
    show_arrows: bool = True
    arrow_style: str = "architectural_tick"
    line_style: str = "solid"
    color: Tuple[float, float, float] = (0.0, 0.0, 0.0)
    witness_gap: float = 4.0
    witness_overhang: float = 6.0
    custom_name: str = ""
    comment: str = ""

    def __post_init__(self) -> None:
        if not self.identifier:
            self.identifier = generate_identifier("dim_chain")

    @property
    def total_length(self) -> float:
        """Returns the total measured baseline length of the chain."""
        if len(self.points) < 2:
            return 0.0
        p0 = self.points[0]
        p1 = self.points[1]
        dx = p1[0] - p0[0]
        dy = p1[1] - p0[1]
        length = math.hypot(dx, dy)
        if length == 0:
            return 0.0
        ux, uy = dx / length, dy / length
        projections = [
            (p[0] - p0[0]) * ux + (p[1] - p0[1]) * uy for p in self.points
        ]
        return max(projections) - min(projections)

    def get_sorted_points(self) -> List[Tuple[float, float]]:
        """Returns the points sorted by their projection along the baseline."""
        if len(self.points) < 2:
            return list(self.points)
        p0 = self.points[0]
        p1 = self.points[1]
        dx = p1[0] - p0[0]
        dy = p1[1] - p0[1]
        length = math.hypot(dx, dy)
        if length == 0:
            return list(self.points)
        ux, uy = dx / length, dy / length
        indexed = []
        for p in self.points:
            t = (p[0] - p0[0]) * ux + (p[1] - p0[1]) * uy
            indexed.append((t, p))
        indexed.sort(key=lambda item: item[0])
        return [item[1] for item in indexed]

    def get_total_length(self) -> float:
        """Returns total length of the chain."""
        return self.total_length


@dataclass(eq=False)
class LeaderCallout:
    """Represents an architectural annotation leader with arrowhead, elbow, landing, and text.

    Attributes:
        tip: (x, y) coordinate of the arrowhead tip (pointing to feature).
        elbow: (x, y) coordinate of the first bend.
        shoulder: (x, y) coordinate of the landing end (text attachment point).
        text: Multiline string annotation.
        identifier: Unique string ID.
        layer_id: Layer ID this callout belongs to.
        visible: Whether callout is visible.
        locked: Whether callout is locked.
        text_size: Font size in points.
        color: RGB tuple (0.0 to 1.0).
        box_border: Whether to draw a rectangular border around the text.
        arrow_type: "arrow", "dot", "slash", or "open_arrow".
        line_style: "solid" or "dashed".
    """
    tip: Tuple[float, float] = (0.0, 0.0)
    elbow: Tuple[float, float] = (0.0, 0.0)
    shoulder: Tuple[float, float] = (0.0, 0.0)
    text: str = "Note"
    identifier: str = ""
    layer_id: str = ""
    visible: bool = True
    locked: bool = False
    text_size: float = 12.0
    color: Tuple[float, float, float] = (0.0, 0.0, 0.0)
    box_border: bool = False
    arrow_type: str = "arrow"
    line_style: str = "solid"
    custom_name: str = ""
    comment: str = ""

    def __post_init__(self) -> None:
        if not self.identifier:
            self.identifier = generate_identifier("leader")


@dataclass(eq=False)
class ObjectGroup:
    """Represents a logical group of drawing objects manipulated as a unit."""
    identifier: str = ""
    name: str = ""
    custom_name: str = ""
    comment: str = ""
    member_ids: List[str] = field(default_factory=list)
    layer_id: str = ""
    visible: bool = True
    locked: bool = False

    def __post_init__(self) -> None:
        if not self.identifier:
            self.identifier = generate_identifier("group")


@dataclass(eq=False)
class CustomAsset:
    """Custom imported or Blender-sculpted 3D asset (`.glb`) with projected 2D silhouette.

    All coordinates and silhouette vertices are stored in **inches** (2D Y-down model
    space); Z is height in **inches** above level floor elevation, and ``rotation`` is in
    **degrees**.
    """

    name: str = "Custom 3D Asset"
    glb_rel_path: str = ""
    x: float = 0.0
    y: float = 0.0
    z: float = 0.0
    rotation: float = 0.0
    scale: Tuple[float, float, float] = (1.0, 1.0, 1.0)
    silhouette_2d: List[Tuple[float, float]] = field(default_factory=list)
    glb_bytes: Optional[bytes] = None
    level_id: str = ""
    identifier: str = ""
    layer_id: str = ""
    visible: bool = True
    locked: bool = False
    custom_name: str = ""
    comment: str = ""

    def __post_init__(self) -> None:
        if not self.identifier:
            self.identifier = generate_identifier("custom_asset")

    def world_silhouette(self) -> List[Tuple[float, float]]:
        """Return 2D footprint polygon transformed into world **inches**."""
        import math

        pts = self.silhouette_2d if len(self.silhouette_2d) >= 3 else [
            (-18.0, -18.0),
            (18.0, -18.0),
            (18.0, 18.0),
            (-18.0, 18.0),
        ]
        sx, sy = float(self.scale[0]), float(self.scale[1])
        rad = math.radians(float(self.rotation))
        ca, sa = math.cos(rad), math.sin(rad)
        out: List[Tuple[float, float]] = []
        for lx, ly in pts:
            px = float(lx) * sx
            py = float(ly) * sy
            out.append((self.x + px * ca - py * sa, self.y + px * sa + py * ca))
        return out


COLUMN_SHAPES: Tuple[str, ...] = ("square", "rectangular", "round")

COLUMN_MATERIALS: Tuple[Tuple[str, str], ...] = (
    ("wood", "Wood / Timber"),
    ("painted_wood", "Painted Wood"),
    ("cedar", "Cedar"),
    ("steel", "Steel"),
    ("concrete", "Concrete"),
    ("brick", "Brick"),
    ("stone", "Stone"),
)


@dataclass(eq=False)
class Column:
    """Architectural or structural column / post in 2D and 3D.

    All dimensional fields (`x`, `y`, `width`, `depth`, `height`,
    `base_elevation`) are in **inches**; `rotation` is in **degrees**
    counter-clockwise in 2D Y-down model space.
    """

    x: float = 0.0
    y: float = 0.0
    shape: str = "square"
    width: float = 5.5
    depth: float = 5.5
    height: float = 96.0
    base_elevation: float = 0.0
    rotation: float = 0.0
    material: str = "wood"
    color: Optional[Tuple[float, float, float]] = None
    has_base_trim: bool = False
    has_capital: bool = False
    fit_to_roof: bool = True
    identifier: str = ""
    layer_id: str = ""
    visible: bool = True
    locked: bool = False
    custom_name: str = ""
    comment: str = ""

    def __post_init__(self) -> None:
        if not self.identifier:
            self.identifier = generate_identifier("column")
        norm_shape = str(self.shape or "square").strip().lower()
        self.shape = norm_shape if norm_shape in COLUMN_SHAPES else "square"
        self.x = float(self.x)
        self.y = float(self.y)
        self.width = max(0.5, float(self.width))
        self.depth = (
            self.width
            if self.shape in ("square", "round")
            else max(0.5, float(self.depth))
        )
        self.height = max(0.5, float(self.height))
        self.base_elevation = float(self.base_elevation)
        self.rotation = float(self.rotation) % 360.0
        self.material = str(self.material or "wood").strip().lower() or "wood"
        self.has_base_trim = bool(self.has_base_trim)
        self.has_capital = bool(self.has_capital)
        self.fit_to_roof = bool(self.fit_to_roof)

    @property
    def effective_depth(self) -> float:
        """Return active Y-dimension in inches (equals ``width`` for square/round)."""
        if self.shape in ("square", "round"):
            return float(self.width)
        return float(self.depth)

    def world_corners(self) -> List[Tuple[float, float]]:
        """Return 4 world-coordinate bounding corners ``(x, y)`` in inches."""
        hw = float(self.width) / 2.0
        hd = self.effective_depth / 2.0
        rad = math.radians(float(self.rotation))
        ca, sa = math.cos(rad), math.sin(rad)
        local_pts = [(-hw, -hd), (hw, -hd), (hw, hd), (-hw, hd)]
        return [
            (self.x + lx * ca - ly * sa, self.y + lx * sa + ly * ca)
            for lx, ly in local_pts
        ]

    def point_inside(self, px: float, py: float, tolerance: float = 0.0) -> bool:
        """Return True if model point ``(px, py)`` falls inside this column's footprint."""
        dx = float(px) - float(self.x)
        dy = float(py) - float(self.y)
        if self.shape == "round":
            return math.hypot(dx, dy) <= float(self.width) / 2.0 + float(tolerance)
        rad = math.radians(-float(self.rotation))
        ca, sa = math.cos(rad), math.sin(rad)
        lx = dx * ca - dy * sa
        ly = dx * sa + dy * ca
        hw = float(self.width) / 2.0 + float(tolerance)
        hd = self.effective_depth / 2.0 + float(tolerance)
        return -hw <= lx <= hw and -hd <= ly <= hd


@dataclass(eq=False)
class ColumnConstraint:
    """Parametric symmetry constraint linking two columns to a door/window anchor.

    All offset distances (`along_offset`, `perp_offset`) are in **inches**.
    """

    constraint_type: str = "center_on_door"
    anchor_id: str = ""
    column_a_id: str = ""
    column_b_id: str = ""
    along_offset: float = 24.0
    perp_offset: float = 0.0
    identifier: str = ""

    def __post_init__(self) -> None:
        if not self.identifier:
            self.identifier = generate_identifier("col_constraint")


@dataclass(eq=False)
class ParametricConstraint:
    """General user-defined parametric rule linking two or more canvas objects.

    Dimensional values (``value_in``) are stored canonically in **inches**.
    """

    rule_type: str = "align_x"
    target_ids: list[str] = field(default_factory=list)
    value_in: float = 0.0
    label: str = ""
    enabled: bool = True
    identifier: str = ""

    def __post_init__(self) -> None:
        if not self.identifier:
            self.identifier = generate_identifier("constraint")


BEAM_TYPES: Tuple[Tuple[str, str], ...] = (
    ("load_bearing", "Load-Bearing"),
    ("decorative", "Decorative / Faux"),
    ("cantilever", "Cantilever"),
    ("header", "Header / Girder"),
    ("ridge", "Ridge Beam"),
)

BEAM_MATERIALS: Tuple[Tuple[str, str], ...] = (
    ("wood", "Timber / Wood"),
    ("lvl", "LVL / Engineered Wood"),
    ("glulam", "Glulam"),
    ("cedar", "Cedar"),
    ("painted_wood", "Painted Wood"),
    ("steel", "Steel I-Beam"),
    ("concrete", "Concrete"),
)

BEAM_PROFILES: Tuple[Tuple[str, str], ...] = (
    ("rectangular", "Rectangular"),
    ("i_beam", "I-Beam / Wide Flange"),
    ("box", "Box / Cased"),
)

_VALID_BEAM_TYPES = {key for key, _ in BEAM_TYPES}
_VALID_BEAM_PROFILES = {key for key, _ in BEAM_PROFILES}


@dataclass(eq=False)
class Beam:
    """Architectural or structural beam spanning two bearing points in 2D and 3D.

    All dimensional fields (`start`, `end`, `width`, `depth`, `elevation`,
    `cantilever_start`, `cantilever_end`) are in **inches** in Y-down 2D
    model coordinates and vertical elevation above the owning level floor.
    """

    start: Tuple[float, float] = (0.0, 0.0)
    end: Tuple[float, float] = (120.0, 0.0)
    width: float = 5.5
    depth: float = 11.25
    elevation: float = 84.75
    beam_type: str = "load_bearing"
    material: str = "wood"
    profile: str = "rectangular"
    cantilever_start: float = 0.0
    cantilever_end: float = 0.0
    color: Optional[Tuple[float, float, float]] = None
    show_label: bool = True
    identifier: str = ""
    layer_id: str = ""
    visible: bool = True
    locked: bool = False
    custom_name: str = ""
    comment: str = ""

    def __post_init__(self) -> None:
        if not self.identifier:
            self.identifier = generate_identifier("beam")
        self.start = (float(self.start[0]), float(self.start[1]))
        self.end = (float(self.end[0]), float(self.end[1]))
        self.width = max(1.0, float(self.width))
        self.depth = max(1.0, float(self.depth))
        self.elevation = float(self.elevation)
        norm_type = str(self.beam_type or "load_bearing").strip().lower()
        self.beam_type = norm_type if norm_type in _VALID_BEAM_TYPES else "load_bearing"
        self.material = str(self.material or "wood").strip().lower() or "wood"
        norm_profile = str(self.profile or "rectangular").strip().lower()
        self.profile = norm_profile if norm_profile in _VALID_BEAM_PROFILES else "rectangular"
        self.cantilever_start = max(0.0, float(self.cantilever_start))
        self.cantilever_end = max(0.0, float(self.cantilever_end))
        self.show_label = bool(self.show_label)

    @property
    def span_length(self) -> float:
        """Return distance between bearing ``start`` and ``end`` points in inches."""
        return math.hypot(self.end[0] - self.start[0], self.end[1] - self.start[1])

    @property
    def total_length(self) -> float:
        """Return total length including start and end cantilevers in inches."""
        return (
            self.span_length
            + max(0.0, float(self.cantilever_start))
            + max(0.0, float(self.cantilever_end))
        )

    @property
    def top_elevation(self) -> float:
        """Return top-of-beam elevation above level floor in inches."""
        return float(self.elevation) + float(self.depth)

    def effective_endpoints(self) -> Tuple[Tuple[float, float], Tuple[float, float]]:
        """Return ``(eff_start, eff_end)`` extended by cantilevers in inches."""
        dx = self.end[0] - self.start[0]
        dy = self.end[1] - self.start[1]
        span = math.hypot(dx, dy)
        if span <= 1e-6:
            return (self.start, self.end)
        ux = dx / span
        uy = dy / span
        cs = max(0.0, float(self.cantilever_start))
        ce = max(0.0, float(self.cantilever_end))
        eff_start = (self.start[0] - ux * cs, self.start[1] - uy * cs)
        eff_end = (self.end[0] + ux * ce, self.end[1] + uy * ce)
        return (eff_start, eff_end)

    def world_corners(self) -> List[Tuple[float, float]]:
        """Return 4 bounding corners ``(x, y)`` of the effective beam in inches."""
        eff_start, eff_end = self.effective_endpoints()
        dx = self.end[0] - self.start[0]
        dy = self.end[1] - self.start[1]
        span = math.hypot(dx, dy)
        if span <= 1e-6:
            ux, uy = 1.0, 0.0
        else:
            ux, uy = dx / span, dy / span
        nx, ny = -uy, ux
        hw = float(self.width) / 2.0
        return [
            (eff_start[0] + nx * hw, eff_start[1] + ny * hw),
            (eff_end[0] + nx * hw, eff_end[1] + ny * hw),
            (eff_end[0] - nx * hw, eff_end[1] - ny * hw),
            (eff_start[0] - nx * hw, eff_start[1] - ny * hw),
        ]

    def point_inside(self, px: float, py: float, tolerance: float = 0.0) -> bool:
        """Return True if model point ``(px, py)`` falls inside this beam's footprint."""
        dx = self.end[0] - self.start[0]
        dy = self.end[1] - self.start[1]
        span = math.hypot(dx, dy)
        if span <= 1e-6:
            return math.hypot(px - self.start[0], py - self.start[1]) <= (
                float(self.width) / 2.0 + float(tolerance)
            )
        ux, uy = dx / span, dy / span
        nx, ny = -uy, ux
        rx = float(px) - self.start[0]
        ry = float(py) - self.start[1]
        u = rx * ux + ry * uy
        v = rx * nx + ry * ny
        tol = float(tolerance)
        u_min = -max(0.0, float(self.cantilever_start)) - tol
        u_max = span + max(0.0, float(self.cantilever_end)) + tol
        hw = float(self.width) / 2.0 + tol
        return u_min <= u <= u_max and -hw <= v <= hw


RAILING_STYLES: Tuple[Tuple[str, str], ...] = (
    ("baluster", "Vertical Balusters"),
    ("cable", "Horizontal Cable"),
    ("glass", "Glass Panel"),
    ("horizontal_slat", "Horizontal Slats"),
    ("solid_half_wall", "Solid Half-Wall"),
)

RAILING_MATERIALS: Tuple[Tuple[str, str], ...] = (
    ("wood", "Wood"),
    ("cedar", "Cedar"),
    ("painted_wood", "Painted Wood"),
    ("metal", "Metal (Iron)"),
    ("aluminum", "Aluminum"),
    ("vinyl", "Vinyl / Composite"),
)

_VALID_RAILING_STYLES = {key for key, _ in RAILING_STYLES}


@dataclass(eq=False)
class Railing:
    """Standalone architectural guardrail/railing for decks, porches, and balconies.

    All dimensional fields (``start``, ``end``, ``height``, ``elevation``, ``rail_width``,
    ``post_size``, ``post_spacing``, ``baluster_spacing``, ``bottom_clearance``) are in
    **inches** in Y-down 2D model coordinates and vertical elevation above the owning
    level floor.
    """

    start: Tuple[float, float] = (0.0, 0.0)
    end: Tuple[float, float] = (120.0, 0.0)
    height: float = 36.0
    elevation: float = 0.0
    rail_width: float = 3.5
    post_size: float = 3.5
    post_spacing: float = 72.0
    baluster_spacing: float = 4.0
    bottom_clearance: float = 3.5
    style: str = "baluster"
    material: str = "wood"
    include_start_post: bool = True
    include_end_post: bool = True
    color: Optional[Tuple[float, float, float]] = None
    show_label: bool = False
    identifier: str = ""
    layer_id: str = ""
    visible: bool = True
    locked: bool = False
    custom_name: str = ""
    comment: str = ""
    unit_id: str = ""

    def __post_init__(self) -> None:
        if not self.identifier:
            self.identifier = generate_identifier("railing")
        self.start = (float(self.start[0]), float(self.start[1]))
        self.end = (float(self.end[0]), float(self.end[1]))
        self.height = max(12.0, min(84.0, float(self.height)))
        self.elevation = float(self.elevation)
        self.rail_width = max(1.5, float(self.rail_width))
        self.post_size = max(1.5, float(self.post_size))
        self.post_spacing = max(12.0, float(self.post_spacing))
        self.baluster_spacing = max(1.5, float(self.baluster_spacing))
        self.bottom_clearance = max(0.0, float(self.bottom_clearance))
        norm_style = str(self.style or "baluster").strip().lower()
        self.style = norm_style if norm_style in _VALID_RAILING_STYLES else "baluster"
        self.material = str(self.material or "wood").strip().lower() or "wood"
        self.include_start_post = bool(self.include_start_post)
        self.include_end_post = bool(self.include_end_post)
        self.show_label = bool(self.show_label)

    @property
    def length(self) -> float:
        """Return horizontal run length between ``start`` and ``end`` in inches."""
        return math.hypot(self.end[0] - self.start[0], self.end[1] - self.start[1])

    def world_corners(self) -> List[Tuple[float, float]]:
        """Return 4 bounding corners ``(x, y)`` of the railing footprint in inches."""
        dx = self.end[0] - self.start[0]
        dy = self.end[1] - self.start[1]
        span = math.hypot(dx, dy)
        if span <= 1e-6:
            ux, uy = 1.0, 0.0
        else:
            ux, uy = dx / span, dy / span
        nx, ny = -uy, ux
        hw = max(float(self.rail_width), float(self.post_size)) * 0.5
        return [
            (self.start[0] + nx * hw, self.start[1] + ny * hw),
            (self.end[0] + nx * hw, self.end[1] + ny * hw),
            (self.end[0] - nx * hw, self.end[1] - ny * hw),
            (self.start[0] - nx * hw, self.start[1] - ny * hw),
        ]

    def point_inside(self, px: float, py: float, tolerance: float = 0.0) -> bool:
        """Return True if model point ``(px, py)`` falls inside this railing's footprint."""
        dx = self.end[0] - self.start[0]
        dy = self.end[1] - self.start[1]
        span = math.hypot(dx, dy)
        hw = max(float(self.rail_width), float(self.post_size)) * 0.5 + float(tolerance)
        if span <= 1e-6:
            return math.hypot(px - self.start[0], py - self.start[1]) <= hw
        ux, uy = dx / span, dy / span
        nx, ny = -uy, ux
        rx = float(px) - self.start[0]
        ry = float(py) - self.start[1]
        u = rx * ux + ry * uy
        v = rx * nx + ry * ny
        tol = float(tolerance)
        return -tol <= u <= span + tol and -hw <= v <= hw
