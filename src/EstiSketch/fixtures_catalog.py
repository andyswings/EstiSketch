"""Pure-Python catalog, snapping, surface resolution, and kitchen/vanity layout helpers.

Kept free of GTK/Cairo so geometry, snapping, packing, and takeoff helpers
can be unit-tested headlessly.
"""
import copy
import json
import math
from pathlib import Path
from typing import TYPE_CHECKING, Dict, List, Optional, Tuple
import warnings

if TYPE_CHECKING:
    from .components import Fixture

from .config import get_config_dir
from .geometry.arc_wall import arc_wall_project, arc_wall_tangent, is_curved_wall
from .geometry.design_checks import _sat_overlap
from .security_utils import ensure_path_within

COUNTERTOP_MATERIALS = [
    "quartz",
    "granite",
    "laminate",
    "butcher_block",
    "marble",
    "concrete",
    "solid_surface",
]

MOUNT_SURFACES = [
    "auto",
    "floor",
    "slab",
    "wall",
    "ceiling",
    "countertop",
]

SHOWER_PAN_TYPES: Tuple[Tuple[str, str], ...] = (
    ("foam_kit", "Foam Pan Kit"),
    ("mud_bed", "Mud Bed + PVC Liner"),
    ("acrylic_base", "Acrylic / Solid Base"),
)

SHOWER_WATERPROOFING_SYSTEMS: Tuple[Tuple[str, str], ...] = (
    ("sheet_membrane", "Sheet Membrane"),
    ("liquid_membrane", "Liquid Membrane"),
    ("foam_board", "Waterproof Foam Board"),
)

SHOWER_CURB_TYPES: Tuple[Tuple[str, str], ...] = (
    ("curbed", "Curbed"),
    ("curbless", "Curbless (Zero-Entry)"),
)

SHOWER_DRAIN_TYPES: Tuple[Tuple[str, str], ...] = (
    ("center", "Center Drain"),
    ("linear", "Linear Trench Drain"),
)

SHOWER_GLASS_ENCLOSURES: Tuple[Tuple[str, str], ...] = (
    ("frameless_hinged", "Frameless Hinged Door"),
    ("sliding_bypass", "Sliding Bypass"),
    ("fixed_panel", "Fixed Walk-In Panel"),
    ("none", "None / Open"),
)

SHOWER_WALL_TILE_TYPES: Tuple[Tuple[str, str], ...] = (
    ("porcelain", "Porcelain"),
    ("ceramic", "Ceramic"),
    ("natural_stone", "Natural Stone"),
    ("glass_mosaic", "Glass Mosaic"),
)

SHOWER_FLOOR_TILE_TYPES: Tuple[Tuple[str, str], ...] = (
    ("mosaic_porcelain", "Porcelain Mosaic"),
    ("pebble_stone", "Pebble / Natural Stone"),
    ("ceramic_mosaic", "Ceramic Mosaic"),
)

SHOWER_TILED_WALL_CHOICES: Tuple[Tuple[str, str], ...] = (
    ("3", "3-Wall Alcove"),
    ("2", "2-Wall Corner"),
    ("1", "1-Wall Walk-In"),
)

DEFAULT_SHOWER_SPECS: Dict[str, object] = {
    "tiled_walls": 3,
    "tile_height_in": 84.0,
    "tile_ceiling": False,
    "pan_type": "foam_kit",
    "waterproofing_system": "sheet_membrane",
    "curb_type": "curbed",
    "drain_type": "center",
    "glass_enclosure": "frameless_hinged",
    "niche_count": 1,
    "has_bench": False,
    "bench_width_in": 0.0,
    "wall_tile_type": "porcelain",
    "floor_tile_type": "mosaic_porcelain",
}

_VALID_PAN_TYPES = {k for k, _ in SHOWER_PAN_TYPES}
_VALID_WP_SYSTEMS = {k for k, _ in SHOWER_WATERPROOFING_SYSTEMS}
_VALID_CURB_TYPES = {k for k, _ in SHOWER_CURB_TYPES}
_VALID_DRAIN_TYPES = {k for k, _ in SHOWER_DRAIN_TYPES}
_VALID_GLASS_TYPES = {k for k, _ in SHOWER_GLASS_ENCLOSURES}
_VALID_WALL_TILES = {k for k, _ in SHOWER_WALL_TILE_TYPES}
_VALID_FLOOR_TILES = {k for k, _ in SHOWER_FLOOR_TILE_TYPES}


def normalize_shower_specs(raw: object) -> Dict[str, object]:
    """Validate and fill defaults for a ``custom_tile_shower`` specification dict.

    Dimensional fields are in **inches** (`tile_height_in` clamped to ``36..120``,
    ``bench_width_in >= 0`` where ``0.0`` means auto-span shower depth).
    """
    src = raw if isinstance(raw, dict) else {}

    def _choice(key: str, valid: set[str], default: str) -> str:
        val = str(src.get(key, default) or default).strip().lower()
        return val if val in valid else default

    def _int_clamped(key: str, lo: int, hi: int, default: int) -> int:
        val = src.get(key, default)
        if isinstance(val, bool):
            return default
        try:
            return max(lo, min(hi, int(val)))
        except (TypeError, ValueError):
            return default

    def _float_clamped(key: str, lo: float, hi: float, default: float) -> float:
        val = src.get(key, default)
        if isinstance(val, bool):
            return default
        try:
            f = float(val)
        except (TypeError, ValueError):
            return default
        return max(lo, min(hi, f))

    return {
        "tiled_walls": _int_clamped("tiled_walls", 1, 3, 3),
        "tile_height_in": _float_clamped("tile_height_in", 36.0, 120.0, 84.0),
        "tile_ceiling": bool(src.get("tile_ceiling", False)),
        "pan_type": _choice("pan_type", _VALID_PAN_TYPES, "foam_kit"),
        "waterproofing_system": _choice(
            "waterproofing_system", _VALID_WP_SYSTEMS, "sheet_membrane"
        ),
        "curb_type": _choice("curb_type", _VALID_CURB_TYPES, "curbed"),
        "drain_type": _choice("drain_type", _VALID_DRAIN_TYPES, "center"),
        "glass_enclosure": _choice("glass_enclosure", _VALID_GLASS_TYPES, "frameless_hinged"),
        "niche_count": _int_clamped("niche_count", 0, 4, 1),
        "has_bench": bool(src.get("has_bench", False)),
        "bench_width_in": _float_clamped("bench_width_in", 0.0, 120.0, 0.0),
        "wall_tile_type": _choice("wall_tile_type", _VALID_WALL_TILES, "porcelain"),
        "floor_tile_type": _choice("floor_tile_type", _VALID_FLOOR_TILES, "mosaic_porcelain"),
    }


FIXTURE_CATEGORIES = [
    ("kitchen_cabinet", "Kitchen Cabinets"),
    ("bathroom_vanity", "Bath Vanities"),
    ("bathroom_fixture", "Bath & Plumbing"),
    ("kitchen_appliance", "Kitchen Appliances"),
    ("laundry_appliance", "Laundry Appliances"),
    ("mechanical_utility", "HVAC & Mechanical"),
    ("lighting_ventilation", "Lighting & Ventilation"),
    ("electrical", "Electrical (Outlets, Switches & Panels)"),
    ("living_furniture", "Living Room Furniture"),
    ("bedroom_furniture", "Bedroom Furniture"),
    ("dining_furniture", "Dining Furniture"),
    ("office_furniture", "Office Furniture"),
    ("decor_plants", "Decor, Art & Plants"),
    ("outdoor_site", "Patio, Garage & Site"),
]

FURNITURE_CATEGORIES = {
    "living_furniture",
    "bedroom_furniture",
    "dining_furniture",
    "office_furniture",
    "decor_plants",
    "outdoor_site",
}

# Standard AIA dimensions in model inches
FIXTURE_CATALOG: Dict[str, Dict] = {
    # ── Kitchen Cabinets ──
    "base_cabinet": {
        "label": "Base Cabinet",
        "category": "kitchen_cabinet",
        "width": 24.0,
        "depth": 24.0,
        "height": 34.5,
        "elevation": 0.0,
        "mount_surface": "auto",
        "has_countertop": True,
        "countertop_overhang": 1.5,
        "is_upper": False,
        "short_tag": "B",
    },
    "base_drawer_cabinet": {
        "label": "Drawer Base Cabinet",
        "category": "kitchen_cabinet",
        "width": 24.0,
        "depth": 24.0,
        "height": 34.5,
        "elevation": 0.0,
        "mount_surface": "auto",
        "has_countertop": True,
        "countertop_overhang": 1.5,
        "is_upper": False,
        "short_tag": "DB",
    },
    "sink_base_cabinet": {
        "label": "Sink Base Cabinet",
        "category": "kitchen_cabinet",
        "width": 36.0,
        "depth": 24.0,
        "height": 34.5,
        "elevation": 0.0,
        "mount_surface": "auto",
        "has_countertop": True,
        "countertop_overhang": 1.5,
        "is_upper": False,
        "short_tag": "SB",
    },
    "corner_base_cabinet": {
        "label": "Corner Base Cabinet",
        "category": "kitchen_cabinet",
        "width": 36.0,
        "depth": 36.0,
        "height": 34.5,
        "elevation": 0.0,
        "mount_surface": "auto",
        "has_countertop": True,
        "countertop_overhang": 1.5,
        "is_upper": False,
        "short_tag": "CB",
    },
    "upper_cabinet": {
        "label": "Upper Wall Cabinet",
        "category": "kitchen_cabinet",
        "width": 24.0,
        "depth": 12.0,
        "height": 30.0,
        "elevation": 54.0,
        "mount_surface": "wall",
        "has_countertop": False,
        "countertop_overhang": 0.0,
        "is_upper": True,
        "short_tag": "W",
    },
    "corner_upper_cabinet": {
        "label": "Corner Upper Cabinet",
        "category": "kitchen_cabinet",
        "width": 24.0,
        "depth": 24.0,
        "height": 30.0,
        "elevation": 54.0,
        "mount_surface": "wall",
        "has_countertop": False,
        "countertop_overhang": 0.0,
        "is_upper": True,
        "short_tag": "CW",
    },
    "tall_pantry": {
        "label": "Tall Pantry Cabinet",
        "category": "kitchen_cabinet",
        "width": 24.0,
        "depth": 24.0,
        "height": 84.0,
        "elevation": 0.0,
        "mount_surface": "auto",
        "has_countertop": False,
        "countertop_overhang": 0.0,
        "is_upper": False,
        "short_tag": "TP",
    },
    "island_cabinet": {
        "label": "Kitchen Island Base",
        "category": "kitchen_cabinet",
        "width": 72.0,
        "depth": 36.0,
        "height": 34.5,
        "elevation": 0.0,
        "mount_surface": "auto",
        "has_countertop": True,
        "countertop_overhang": 12.0,
        "is_upper": False,
        "short_tag": "ISL",
    },
    # ── Bath Vanities ──
    "vanity_single": {
        "label": "Single Bath Vanity",
        "category": "bathroom_vanity",
        "width": 36.0,
        "depth": 21.0,
        "height": 32.0,
        "elevation": 0.0,
        "mount_surface": "auto",
        "has_countertop": True,
        "countertop_overhang": 1.0,
        "is_upper": False,
        "short_tag": "VAN",
    },
    "vanity_double": {
        "label": "Double Bath Vanity",
        "category": "bathroom_vanity",
        "width": 60.0,
        "depth": 21.0,
        "height": 32.0,
        "elevation": 0.0,
        "mount_surface": "auto",
        "has_countertop": True,
        "countertop_overhang": 1.0,
        "is_upper": False,
        "short_tag": "2VAN",
    },
    # ── Bath & Plumbing ──
    "toilet": {
        "label": "Toilet (Water Closet)",
        "category": "bathroom_fixture",
        "width": 18.0,
        "depth": 28.0,
        "height": 29.0,
        "elevation": 0.0,
        "mount_surface": "auto",
        "has_countertop": False,
        "countertop_overhang": 0.0,
        "is_upper": False,
        "short_tag": "WC",
    },
    "bathtub": {
        "label": "Bathtub (60x30)",
        "category": "bathroom_fixture",
        "width": 60.0,
        "depth": 30.0,
        "height": 18.0,
        "elevation": 0.0,
        "mount_surface": "auto",
        "has_countertop": False,
        "countertop_overhang": 0.0,
        "is_upper": False,
        "short_tag": "TUB",
    },
    "shower_square": {
        "label": "Shower Enclosure (36x36)",
        "category": "bathroom_fixture",
        "width": 36.0,
        "depth": 36.0,
        "height": 80.0,
        "elevation": 0.0,
        "mount_surface": "auto",
        "has_countertop": False,
        "countertop_overhang": 0.0,
        "is_upper": False,
        "short_tag": "SHWR",
    },
    "shower_corner": {
        "label": "Corner Neo-Angle Shower",
        "category": "bathroom_fixture",
        "width": 38.0,
        "depth": 38.0,
        "height": 80.0,
        "elevation": 0.0,
        "mount_surface": "auto",
        "has_countertop": False,
        "countertop_overhang": 0.0,
        "is_upper": False,
        "short_tag": "SHWR",
    },
    "custom_tile_shower": {
        "label": "Custom Tile Shower",
        "category": "bathroom_fixture",
        "width": 60.0,
        "depth": 36.0,
        "height": 84.0,
        "elevation": 0.0,
        "mount_surface": "auto",
        "has_countertop": False,
        "countertop_overhang": 0.0,
        "is_upper": False,
        "short_tag": "TSHW",
        "tags": [
            "bathroom fixture",
            "custom tile shower",
            "walk-in shower",
            "tile",
            "kerdi",
            "shower pan",
        ],
        "recolor_slots": ["Body", "Trim", "Glass", "Hardware"],
    },
    "pedestal_sink": {
        "label": "Pedestal / Lavatory Sink",
        "category": "bathroom_fixture",
        "width": 22.0,
        "depth": 19.0,
        "height": 34.0,
        "elevation": 0.0,
        "mount_surface": "auto",
        "has_countertop": False,
        "countertop_overhang": 0.0,
        "is_upper": False,
        "short_tag": "LAV",
    },
    "kitchen_sink_single": {
        "label": "Kitchen Sink (Single Bowl)",
        "category": "bathroom_fixture",
        "width": 25.0,
        "depth": 22.0,
        "height": 9.0,
        "elevation": 34.5,
        "mount_surface": "countertop",
        "has_countertop": False,
        "countertop_overhang": 0.0,
        "is_upper": False,
        "short_tag": "KS1",
    },
    "kitchen_sink_double": {
        "label": "Kitchen Sink (Double Bowl)",
        "category": "bathroom_fixture",
        "width": 33.0,
        "depth": 22.0,
        "height": 9.0,
        "elevation": 34.5,
        "mount_surface": "countertop",
        "has_countertop": False,
        "countertop_overhang": 0.0,
        "is_upper": False,
        "short_tag": "KS2",
    },
    "utility_sink": {
        "label": "Laundry / Utility Sink",
        "category": "bathroom_fixture",
        "width": 24.0,
        "depth": 22.0,
        "height": 34.0,
        "elevation": 0.0,
        "mount_surface": "auto",
        "has_countertop": False,
        "countertop_overhang": 0.0,
        "is_upper": False,
        "short_tag": "US",
    },
    # ── Kitchen Appliances ──
    "refrigerator": {
        "label": "Refrigerator",
        "category": "kitchen_appliance",
        "width": 36.0,
        "depth": 30.0,
        "height": 70.0,
        "elevation": 0.0,
        "mount_surface": "auto",
        "has_countertop": False,
        "countertop_overhang": 0.0,
        "is_upper": False,
        "short_tag": "REF",
    },
    "range_stove": {
        "label": "Range / Stove (30\")",
        "category": "kitchen_appliance",
        "width": 30.0,
        "depth": 26.0,
        "height": 36.0,
        "elevation": 0.0,
        "mount_surface": "auto",
        "has_countertop": False,
        "countertop_overhang": 0.0,
        "is_upper": False,
        "short_tag": "RNG",
    },
    "cooktop": {
        "label": "Drop-In Cooktop",
        "category": "kitchen_appliance",
        "width": 30.0,
        "depth": 21.0,
        "height": 4.0,
        "elevation": 34.5,
        "mount_surface": "countertop",
        "has_countertop": False,
        "countertop_overhang": 0.0,
        "is_upper": False,
        "short_tag": "CT",
    },
    "wall_oven": {
        "label": "Built-In Wall Oven",
        "category": "kitchen_appliance",
        "width": 30.0,
        "depth": 24.0,
        "height": 50.0,
        "elevation": 24.0,
        "mount_surface": "wall",
        "has_countertop": False,
        "countertop_overhang": 0.0,
        "is_upper": False,
        "short_tag": "OVEN",
    },
    "dishwasher": {
        "label": "Dishwasher (24\")",
        "category": "kitchen_appliance",
        "width": 24.0,
        "depth": 24.0,
        "height": 34.0,
        "elevation": 0.0,
        "mount_surface": "auto",
        "has_countertop": True,
        "countertop_overhang": 1.5,
        "is_upper": False,
        "short_tag": "DW",
    },
    "range_hood": {
        "label": "Range Hood",
        "category": "kitchen_appliance",
        "width": 30.0,
        "depth": 20.0,
        "height": 18.0,
        "elevation": 64.0,
        "mount_surface": "wall",
        "has_countertop": False,
        "countertop_overhang": 0.0,
        "is_upper": True,
        "short_tag": "HOOD",
    },
    "microwave": {
        "label": "Over-Range Microwave",
        "category": "kitchen_appliance",
        "width": 24.0,
        "depth": 16.0,
        "height": 14.0,
        "elevation": 54.0,
        "mount_surface": "wall",
        "has_countertop": False,
        "countertop_overhang": 0.0,
        "is_upper": True,
        "short_tag": "MW",
    },
    # ── Laundry Appliances ──
    "washer": {
        "label": "Clothes Washer",
        "category": "laundry_appliance",
        "width": 27.0,
        "depth": 30.0,
        "height": 38.0,
        "elevation": 0.0,
        "mount_surface": "auto",
        "has_countertop": False,
        "countertop_overhang": 0.0,
        "is_upper": False,
        "short_tag": "W",
    },
    "dryer": {
        "label": "Clothes Dryer",
        "category": "laundry_appliance",
        "width": 27.0,
        "depth": 30.0,
        "height": 38.0,
        "elevation": 0.0,
        "mount_surface": "auto",
        "has_countertop": False,
        "countertop_overhang": 0.0,
        "is_upper": False,
        "short_tag": "D",
    },
    # ── HVAC & Mechanical ──
    "water_heater": {
        "label": "Water Heater",
        "category": "mechanical_utility",
        "width": 22.0,
        "depth": 22.0,
        "height": 60.0,
        "elevation": 0.0,
        "mount_surface": "auto",
        "has_countertop": False,
        "countertop_overhang": 0.0,
        "is_upper": False,
        "short_tag": "WH",
    },
    "furnace": {
        "label": "Furnace / Air Handler",
        "category": "mechanical_utility",
        "width": 24.0,
        "depth": 28.0,
        "height": 48.0,
        "elevation": 0.0,
        "mount_surface": "auto",
        "has_countertop": False,
        "countertop_overhang": 0.0,
        "is_upper": False,
        "short_tag": "FURN",
    },
    "air_conditioner": {
        "label": "A/C Condenser Unit",
        "category": "mechanical_utility",
        "width": 30.0,
        "depth": 30.0,
        "height": 34.0,
        "elevation": 0.0,
        "mount_surface": "auto",
        "has_countertop": False,
        "countertop_overhang": 0.0,
        "is_upper": False,
        "short_tag": "A/C",
    },
    "hvac_supply_floor": {
        "label": "Floor Supply Register (4×10)",
        "category": "mechanical_utility",
        "width": 10.0,
        "depth": 4.0,
        "height": 1.0,
        "elevation": 0.0,
        "mount_surface": "auto",
        "has_countertop": False,
        "countertop_overhang": 0.0,
        "is_upper": True,
        "short_tag": "SUP",
    },
    "hvac_supply_ceiling": {
        "label": "Ceiling Supply Diffuser (12×12)",
        "category": "mechanical_utility",
        "width": 12.0,
        "depth": 12.0,
        "height": 2.0,
        "elevation": 94.0,
        "mount_surface": "ceiling",
        "has_countertop": False,
        "countertop_overhang": 0.0,
        "is_upper": True,
        "short_tag": "DIFF",
    },
    "hvac_supply_wall": {
        "label": "Wall Supply Register",
        "category": "mechanical_utility",
        "width": 12.0,
        "depth": 4.0,
        "height": 6.0,
        "elevation": 80.0,
        "mount_surface": "wall",
        "has_countertop": False,
        "countertop_overhang": 0.0,
        "is_upper": True,
        "short_tag": "WSUP",
    },
    "hvac_return_wall": {
        "label": "Wall Return Air Grille (20×14)",
        "category": "mechanical_utility",
        "width": 20.0,
        "depth": 4.0,
        "height": 14.0,
        "elevation": 12.0,
        "mount_surface": "wall",
        "has_countertop": False,
        "countertop_overhang": 0.0,
        "is_upper": True,
        "short_tag": "RET",
    },
    "hvac_return_ceiling": {
        "label": "Ceiling Return Air Grille (20×20)",
        "category": "mechanical_utility",
        "width": 20.0,
        "depth": 20.0,
        "height": 2.0,
        "elevation": 94.0,
        "mount_surface": "ceiling",
        "has_countertop": False,
        "countertop_overhang": 0.0,
        "is_upper": True,
        "short_tag": "CRA",
    },
    "thermostat_wall": {
        "label": "Wall Thermostat",
        "category": "mechanical_utility",
        "width": 6.0,
        "depth": 6.0,
        "height": 4.5,
        "elevation": 60.0,
        "mount_surface": "wall",
        "has_countertop": False,
        "countertop_overhang": 0.0,
        "is_upper": True,
        "short_tag": "T",
    },
    "mini_split_indoor": {
        "label": "Mini-Split Indoor Wall Unit",
        "category": "mechanical_utility",
        "width": 34.0,
        "depth": 9.0,
        "height": 12.0,
        "elevation": 80.0,
        "mount_surface": "wall",
        "has_countertop": False,
        "countertop_overhang": 0.0,
        "is_upper": True,
        "short_tag": "MS",
    },
    # ── Lighting & Ventilation ──
    "recessed_light": {
        "label": "Recessed Ceiling Light",
        "category": "lighting_ventilation",
        "width": 6.0,
        "depth": 6.0,
        "height": 2.0,
        "elevation": 94.0,
        "mount_surface": "ceiling",
        "has_countertop": False,
        "countertop_overhang": 0.0,
        "is_upper": True,
        "short_tag": "LT",
    },
    "recessed_light_wet": {
        "label": "Wet-Rated Shower Light",
        "category": "lighting_ventilation",
        "width": 6.0,
        "depth": 6.0,
        "height": 2.0,
        "elevation": 94.0,
        "mount_surface": "ceiling",
        "has_countertop": False,
        "countertop_overhang": 0.0,
        "is_upper": True,
        "short_tag": "WLT",
    },
    "ceiling_light": {
        "label": "Flush-Mount Ceiling Light",
        "category": "lighting_ventilation",
        "width": 14.0,
        "depth": 14.0,
        "height": 4.5,
        "elevation": 91.5,
        "mount_surface": "ceiling",
        "has_countertop": False,
        "countertop_overhang": 0.0,
        "is_upper": True,
        "short_tag": "CL",
    },
    "wall_sconce": {
        "label": "Vanity Wall Sconce",
        "category": "lighting_ventilation",
        "width": 10.0,
        "depth": 6.0,
        "height": 8.0,
        "elevation": 68.0,
        "mount_surface": "wall",
        "has_countertop": False,
        "countertop_overhang": 0.0,
        "is_upper": True,
        "short_tag": "SC",
    },
    "exhaust_fan": {
        "label": "Ceiling Exhaust Fan",
        "category": "lighting_ventilation",
        "width": 10.0,
        "depth": 10.0,
        "height": 2.5,
        "elevation": 93.5,
        "mount_surface": "ceiling",
        "has_countertop": False,
        "countertop_overhang": 0.0,
        "is_upper": True,
        "short_tag": "EF",
    },
    "ceiling_fan": {
        "label": "Ceiling Fan w/ Light",
        "category": "lighting_ventilation",
        "width": 52.0,
        "depth": 52.0,
        "height": 14.0,
        "elevation": 82.0,
        "mount_surface": "ceiling",
        "has_countertop": False,
        "countertop_overhang": 0.0,
        "is_upper": True,
        "short_tag": "CF",
    },
    "pendant_light": {
        "label": "Pendant Light",
        "category": "lighting_ventilation",
        "width": 12.0,
        "depth": 12.0,
        "height": 18.0,
        "elevation": 78.0,
        "mount_surface": "ceiling",
        "has_countertop": False,
        "countertop_overhang": 0.0,
        "is_upper": True,
        "short_tag": "PL",
    },
    "chandelier": {
        "label": "Chandelier",
        "category": "lighting_ventilation",
        "width": 28.0,
        "depth": 28.0,
        "height": 24.0,
        "elevation": 72.0,
        "mount_surface": "ceiling",
        "has_countertop": False,
        "countertop_overhang": 0.0,
        "is_upper": True,
        "short_tag": "CH",
    },
    "exterior_wall_light": {
        "label": "Exterior Wall Lantern / Coach Light",
        "category": "lighting_ventilation",
        "width": 8.0,
        "depth": 8.0,
        "height": 14.0,
        "elevation": 72.0,
        "mount_surface": "wall",
        "has_countertop": False,
        "countertop_overhang": 0.0,
        "is_upper": True,
        "short_tag": "EXT",
    },
    "smoke_detector": {
        "label": "Smoke / CO Detector",
        "category": "lighting_ventilation",
        "width": 6.0,
        "depth": 6.0,
        "height": 2.0,
        "elevation": 94.0,
        "mount_surface": "ceiling",
        "has_countertop": False,
        "countertop_overhang": 0.0,
        "is_upper": True,
        "short_tag": "SD",
    },
    # ── Electrical (Outlets, Switches & Panels) ──
    "outlet_duplex": {
        "label": "Duplex Outlet (120V)",
        "category": "electrical",
        "width": 6.0,
        "depth": 6.0,
        "height": 4.5,
        "elevation": 16.0,
        "mount_surface": "wall",
        "has_countertop": False,
        "countertop_overhang": 0.0,
        "is_upper": True,
        "short_tag": "",
    },
    "outlet_gfci": {
        "label": "GFCI Outlet (Wet/Kitchen/Bath)",
        "category": "electrical",
        "width": 6.0,
        "depth": 6.0,
        "height": 4.5,
        "elevation": 42.0,
        "mount_surface": "wall",
        "has_countertop": False,
        "countertop_overhang": 0.0,
        "is_upper": True,
        "short_tag": "GFCI",
    },
    "outlet_quad": {
        "label": "Quad / 4-Plex Outlet",
        "category": "electrical",
        "width": 8.0,
        "depth": 6.0,
        "height": 4.5,
        "elevation": 16.0,
        "mount_surface": "wall",
        "has_countertop": False,
        "countertop_overhang": 0.0,
        "is_upper": True,
        "short_tag": "4",
    },
    "outlet_240v": {
        "label": "240V Appliance Outlet (Range/Dryer)",
        "category": "electrical",
        "width": 7.0,
        "depth": 6.0,
        "height": 4.5,
        "elevation": 16.0,
        "mount_surface": "wall",
        "has_countertop": False,
        "countertop_overhang": 0.0,
        "is_upper": True,
        "short_tag": "240V",
    },
    "outlet_weatherproof": {
        "label": "Weatherproof Exterior Outlet (WP)",
        "category": "electrical",
        "width": 6.0,
        "depth": 6.0,
        "height": 5.0,
        "elevation": 18.0,
        "mount_surface": "wall",
        "has_countertop": False,
        "countertop_overhang": 0.0,
        "is_upper": True,
        "short_tag": "WP",
    },
    "outlet_floor": {
        "label": "Floor Outlet",
        "category": "electrical",
        "width": 6.0,
        "depth": 6.0,
        "height": 1.0,
        "elevation": 0.0,
        "mount_surface": "auto",
        "has_countertop": False,
        "countertop_overhang": 0.0,
        "is_upper": True,
        "short_tag": "FL",
    },
    "switch_single": {
        "label": "Single-Pole Switch ($)",
        "category": "electrical",
        "width": 6.0,
        "depth": 6.0,
        "height": 4.5,
        "elevation": 48.0,
        "mount_surface": "wall",
        "has_countertop": False,
        "countertop_overhang": 0.0,
        "is_upper": True,
        "short_tag": "S",
    },
    "switch_3way": {
        "label": "3-Way Switch ($3)",
        "category": "electrical",
        "width": 6.0,
        "depth": 6.0,
        "height": 4.5,
        "elevation": 48.0,
        "mount_surface": "wall",
        "has_countertop": False,
        "countertop_overhang": 0.0,
        "is_upper": True,
        "short_tag": "S3",
    },
    "switch_dimmer": {
        "label": "Dimmer Switch ($D)",
        "category": "electrical",
        "width": 6.0,
        "depth": 6.0,
        "height": 4.5,
        "elevation": 48.0,
        "mount_surface": "wall",
        "has_countertop": False,
        "countertop_overhang": 0.0,
        "is_upper": True,
        "short_tag": "SD",
    },
    "electrical_panel": {
        "label": "Main Electrical Panel (200A)",
        "category": "electrical",
        "width": 16.0,
        "depth": 4.5,
        "height": 30.0,
        "elevation": 42.0,
        "mount_surface": "wall",
        "has_countertop": False,
        "countertop_overhang": 0.0,
        "is_upper": True,
        "short_tag": "PANEL",
    },
    "electrical_subpanel": {
        "label": "Electrical Subpanel (100A)",
        "category": "electrical",
        "width": 12.0,
        "depth": 4.0,
        "height": 20.0,
        "elevation": 48.0,
        "mount_surface": "wall",
        "has_countertop": False,
        "countertop_overhang": 0.0,
        "is_upper": True,
        "short_tag": "SUB",
    },
    # ── Living Room Furniture ──
    "sofa": {
        "label": "Sofa (3-Seat)",
        "category": "living_furniture",
        "width": 84.0,
        "depth": 36.0,
        "height": 34.0,
        "elevation": 0.0,
        "mount_surface": "auto",
        "has_countertop": False,
        "countertop_overhang": 0.0,
        "is_upper": False,
        "short_tag": "SOFA",
    },
    "loveseat": {
        "label": "Loveseat (2-Seat)",
        "category": "living_furniture",
        "width": 60.0,
        "depth": 36.0,
        "height": 34.0,
        "elevation": 0.0,
        "mount_surface": "auto",
        "has_countertop": False,
        "countertop_overhang": 0.0,
        "is_upper": False,
        "short_tag": "LOVE",
    },
    "armchair": {
        "label": "Armchair",
        "category": "living_furniture",
        "width": 34.0,
        "depth": 34.0,
        "height": 34.0,
        "elevation": 0.0,
        "mount_surface": "auto",
        "has_countertop": False,
        "countertop_overhang": 0.0,
        "is_upper": False,
        "short_tag": "CHR",
    },
    "coffee_table": {
        "label": "Coffee Table",
        "category": "living_furniture",
        "width": 48.0,
        "depth": 24.0,
        "height": 18.0,
        "elevation": 0.0,
        "mount_surface": "auto",
        "has_countertop": False,
        "countertop_overhang": 0.0,
        "is_upper": False,
        "short_tag": "CT",
    },
    "end_table": {
        "label": "End Table",
        "category": "living_furniture",
        "width": 22.0,
        "depth": 22.0,
        "height": 24.0,
        "elevation": 0.0,
        "mount_surface": "auto",
        "has_countertop": False,
        "countertop_overhang": 0.0,
        "is_upper": False,
        "short_tag": "ET",
    },
    "tv_console": {
        "label": "TV / Media Console",
        "category": "living_furniture",
        "width": 60.0,
        "depth": 18.0,
        "height": 24.0,
        "elevation": 0.0,
        "mount_surface": "auto",
        "has_countertop": False,
        "countertop_overhang": 0.0,
        "is_upper": False,
        "short_tag": "TV",
    },
    # ── Bedroom Furniture ──
    "bed_king": {
        "label": "King Bed",
        "category": "bedroom_furniture",
        "width": 76.0,
        "depth": 80.0,
        "height": 24.0,
        "elevation": 0.0,
        "mount_surface": "auto",
        "has_countertop": False,
        "countertop_overhang": 0.0,
        "is_upper": False,
        "short_tag": "KING",
    },
    "bed_queen": {
        "label": "Queen Bed",
        "category": "bedroom_furniture",
        "width": 60.0,
        "depth": 80.0,
        "height": 24.0,
        "elevation": 0.0,
        "mount_surface": "auto",
        "has_countertop": False,
        "countertop_overhang": 0.0,
        "is_upper": False,
        "short_tag": "QUEEN",
    },
    "bed_twin": {
        "label": "Twin Bed",
        "category": "bedroom_furniture",
        "width": 39.0,
        "depth": 75.0,
        "height": 24.0,
        "elevation": 0.0,
        "mount_surface": "auto",
        "has_countertop": False,
        "countertop_overhang": 0.0,
        "is_upper": False,
        "short_tag": "TWIN",
    },
    "nightstand": {
        "label": "Nightstand",
        "category": "bedroom_furniture",
        "width": 22.0,
        "depth": 18.0,
        "height": 24.0,
        "elevation": 0.0,
        "mount_surface": "auto",
        "has_countertop": False,
        "countertop_overhang": 0.0,
        "is_upper": False,
        "short_tag": "NS",
    },
    "dresser": {
        "label": "Dresser",
        "category": "bedroom_furniture",
        "width": 54.0,
        "depth": 20.0,
        "height": 34.0,
        "elevation": 0.0,
        "mount_surface": "auto",
        "has_countertop": False,
        "countertop_overhang": 0.0,
        "is_upper": False,
        "short_tag": "DRS",
    },
    # ── Dining Furniture ──
    "dining_table": {
        "label": "Dining Table (6-Seat)",
        "category": "dining_furniture",
        "width": 72.0,
        "depth": 36.0,
        "height": 30.0,
        "elevation": 0.0,
        "mount_surface": "auto",
        "has_countertop": False,
        "countertop_overhang": 0.0,
        "is_upper": False,
        "short_tag": "DIN",
    },
    "dining_chair": {
        "label": "Dining Chair",
        "category": "dining_furniture",
        "width": 18.0,
        "depth": 18.0,
        "height": 34.0,
        "elevation": 0.0,
        "mount_surface": "auto",
        "has_countertop": False,
        "countertop_overhang": 0.0,
        "is_upper": False,
        "short_tag": "DC",
    },
    # ── Office Furniture ──
    "desk": {
        "label": "Office Desk",
        "category": "office_furniture",
        "width": 60.0,
        "depth": 30.0,
        "height": 30.0,
        "elevation": 0.0,
        "mount_surface": "auto",
        "has_countertop": False,
        "countertop_overhang": 0.0,
        "is_upper": False,
        "short_tag": "DESK",
    },
    "office_chair": {
        "label": "Office Chair",
        "category": "office_furniture",
        "width": 24.0,
        "depth": 24.0,
        "height": 38.0,
        "elevation": 0.0,
        "mount_surface": "auto",
        "has_countertop": False,
        "countertop_overhang": 0.0,
        "is_upper": False,
        "short_tag": "OC",
    },
    "bookshelf": {
        "label": "Bookshelf",
        "category": "office_furniture",
        "width": 36.0,
        "depth": 12.0,
        "height": 72.0,
        "elevation": 0.0,
        "mount_surface": "auto",
        "has_countertop": False,
        "countertop_overhang": 0.0,
        "is_upper": False,
        "short_tag": "BKSH",
    },
}

LAYOUT_PRESETS = [
    ("one_wall", "One-Wall Kitchen"),
    ("galley", "Galley Kitchen"),
    ("l_shaped", "L-Shaped Kitchen"),
    ("u_shaped", "U-Shaped Kitchen"),
    ("g_shaped", "G-Shaped Kitchen"),
    ("peninsula", "Peninsula Kitchen"),
    ("island", "Island Kitchen"),
    ("vanity_single", "Single Bath Vanity"),
    ("vanity_double", "Double Bath Vanity"),
]


def get_fixture_spec(symbol_type: str) -> Dict:
    """Return catalog specification dict for ``symbol_type`` (falls back to ``base_cabinet``)."""
    return FIXTURE_CATALOG.get(symbol_type, FIXTURE_CATALOG["base_cabinet"])


_BASE_FIXTURE_CATALOG: Dict[str, Dict] = copy.deepcopy(FIXTURE_CATALOG)
_M_TO_IN = 1.0 / 0.0254


def load_manifest_into_catalog(
    manifest_path: str | Path,
    *,
    source_type: str = "bundled",
    pack_id: str = "",
) -> int:
    """Merge a v1/v2 ``manifest.json`` file into :data:`FIXTURE_CATALOG` cleanly."""
    mpath = Path(manifest_path)
    if not mpath.is_file():
        return 0
    try:
        doc = json.loads(mpath.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return 0
    if not isinstance(doc, dict):
        return 0
    assets_map = doc.get("assets") if doc.get("schema_version") == 2 else doc
    if not isinstance(assets_map, dict):
        return 0

    root_dir = mpath.parent
    loaded = 0
    for sym, entry in assets_map.items():
        if not isinstance(sym, str) or not isinstance(entry, dict):
            continue
        key = sym.strip().lower()
        if not key:
            continue
        existing = FIXTURE_CATALOG.get(key)
        native_m = entry.get("native_size_m") or [0.6, 0.6, 0.8]
        def_in = entry.get("default_size_in")
        if isinstance(def_in, (list, tuple)) and len(def_in) >= 3:
            w_in, d_in, h_in = float(def_in[0]), float(def_in[1]), float(def_in[2])
        else:
            w_in = float(native_m[0]) * _M_TO_IN
            d_in = float(native_m[1]) * _M_TO_IN
            h_in = float(native_m[2]) * _M_TO_IN

        glb_rel = entry.get("glb")
        glb_abs = ""
        if glb_rel:
            glb_raw = str(glb_rel).strip().replace("\\", "/")
            try:
                if Path(glb_raw).is_absolute():
                    raise ValueError(f"Absolute GLB path rejected: '{glb_raw}'")
                glb_abs = str(ensure_path_within(root_dir / glb_raw, root_dir))
            except ValueError as exc:
                warnings.warn(
                    f"Skipping unsafe fixture GLB path for '{key}': {exc}",
                    UserWarning,
                    stacklevel=2,
                )
        thumb_rel = str(entry.get("thumbnail") or "").strip().replace("\\", "/")
        thumb_abs = ""
        if thumb_rel:
            try:
                if Path(thumb_rel).is_absolute():
                    raise ValueError(f"Absolute thumbnail path rejected: '{thumb_rel}'")
                thumb_abs = str(ensure_path_within(root_dir / thumb_rel, root_dir))
            except ValueError as exc:
                warnings.warn(
                    f"Skipping unsafe fixture thumbnail path for '{key}': {exc}",
                    UserWarning,
                    stacklevel=2,
                )

        sym_2d = entry.get("symbol_2d")
        if not isinstance(sym_2d, dict):
            sym_2d = {"mode": "builtin_cairo" if existing else "polylines", "outer": [], "creases": []}

        if existing is not None and key in _BASE_FIXTURE_CATALOG:
            # Keep original 74 AIA geometry & builtin_cairo rendering intact, attach v2 metadata
            existing["tags"] = list(entry.get("tags") or existing.get("tags") or [])
            existing["recolor_slots"] = list(entry.get("recolor_slots") or [])
            existing["aspect_lock"] = bool(entry.get("aspect_lock", False))
            existing["native_size_m"] = [float(c) for c in native_m[:3]]
            existing["symbol_2d"] = sym_2d
            existing["thumbnail_path"] = thumb_abs
            existing["glb_abs_path"] = glb_abs
            existing["manifest_root_dir"] = str(root_dir.resolve())
            existing["source_type"] = source_type
            existing["tri_count"] = int(entry.get("tri_count", 0) or 0)
            existing["license"] = str(entry.get("license") or "CC0-1.0")
        else:
            cat = str(entry.get("category") or "living_furniture")
            mount = str(entry.get("mount_surface") or "auto")
            FIXTURE_CATALOG[key] = {
                "label": str(entry.get("label") or key.replace("_", " ").title()),
                "category": cat,
                "width": round(max(2.0, w_in), 2),
                "depth": round(max(2.0, d_in), 2),
                "height": round(max(0.5, h_in), 2),
                "elevation": float(entry.get("default_elevation_in", 0.0) or 0.0),
                "mount_surface": mount,
                "has_countertop": bool(entry.get("has_countertop", False)),
                "countertop_overhang": float(entry.get("countertop_overhang", 0.0) or 0.0),
                "is_upper": bool(entry.get("is_upper", mount in ("wall", "ceiling"))),
                "short_tag": str(entry.get("short_tag") or key[:4].upper()),
                "tags": list(entry.get("tags") or []),
                "recolor_slots": list(entry.get("recolor_slots") or []),
                "aspect_lock": bool(entry.get("aspect_lock", False)),
                "native_size_m": [float(c) for c in native_m[:3]],
                "symbol_2d": sym_2d,
                "thumbnail_path": thumb_abs,
                "glb_abs_path": glb_abs,
                "manifest_root_dir": str(root_dir.resolve()),
                "source_type": source_type,
                "tri_count": int(entry.get("tri_count", 0) or 0),
                "license": str(entry.get("license") or "User Import"),
                "source": str(entry.get("source") or ""),
                "pack_id": str(pack_id or entry.get("pack_id") or ""),
            }
        loaded += 1
    return loaded


def reload_fixture_catalog(config_dir: str | Path | None = None) -> int:
    """Reload bundled ``assets_3d/manifest.json``, enabled packs, and user imports."""
    from .asset_packs import enabled_pack_dirs

    FIXTURE_CATALOG.clear()
    FIXTURE_CATALOG.update(copy.deepcopy(_BASE_FIXTURE_CATALOG))
    bundled_manifest = Path(__file__).resolve().parent / "assets_3d" / "manifest.json"
    count = load_manifest_into_catalog(bundled_manifest, source_type="bundled")
    cfg = Path(config_dir) if config_dir is not None else Path(get_config_dir())
    for pack_dir in enabled_pack_dirs(config_dir=cfg):
        mfile = pack_dir / "manifest.json"
        if mfile.is_file():
            count += load_manifest_into_catalog(
                mfile, source_type="pack", pack_id=pack_dir.name
            )
    user_root = cfg / "assets_3d" / "user"
    if user_root.is_dir():
        for sub in sorted(user_root.iterdir()):
            mfile = sub / "manifest.json"
            if sub.is_dir() and mfile.is_file():
                count += load_manifest_into_catalog(mfile, source_type="user")
    return count


def import_user_fixture_asset(
    source_path: str | Path,
    *,
    label: str = "",
    category: str = "living_furniture",
    tags: Optional[List[str]] = None,
    mount_surface: str = "auto",
    elevation_in: float = 0.0,
    unit_scale: Optional[float] = None,
    z_up_input: bool = False,
    rotate_x_deg: float = 0.0,
    rotate_y_deg: float = 0.0,
    rotate_z_deg: float = 0.0,
    target_size_in: Optional[Tuple[float, float, float]] = None,
    aspect_lock: bool = True,
    max_triangles: Optional[int] = None,
    crease_detail: float = 1.0,
    material_slot_map: Optional[Dict[str, str]] = None,
    slot_presets: Optional[Dict[str, Dict[str, object]]] = None,
    config_dir: str | Path | None = None,
) -> str:
    """Normalize an `.obj`/`.glb`/`.gltf` model into a user catalog fixture and return its key."""
    import re
    from . import native_3d
    from .scene_ir import FixtureIR, LevelIR, SCENE_IR_SCHEMA_VERSION, SceneIR

    src = Path(source_path)
    if not src.is_file():
        raise FileNotFoundError(f"3D asset file not found: {src}")
    display = label.strip() or src.stem.replace("_", " ").replace("-", " ").title()
    slug = re.sub(r"[^a-z0-9_]+", "_", (label or src.stem).strip().lower()).strip("_")
    slug = slug or "custom_fixture"
    cfg = Path(config_dir) if config_dir is not None else Path(get_config_dir())
    user_root = cfg / "assets_3d" / "user"
    user_root.mkdir(parents=True, exist_ok=True)

    cand_id = f"user_{slug}"
    idx = 2
    while (user_root / cand_id).exists() or cand_id in _BASE_FIXTURE_CATALOG:
        cand_id = f"user_{slug}_{idx}"
        idx += 1

    asset_dir = user_root / cand_id
    asset_dir.mkdir(parents=True, exist_ok=True)
    glb_out = asset_dir / "model.glb"

    inch_to_m = 0.0254
    target_m = None
    if target_size_in is not None:
        target_m = (
            max(0.05, float(target_size_in[0]) * inch_to_m),
            max(0.05, float(target_size_in[1]) * inch_to_m),
            max(0.02, float(target_size_in[2]) * inch_to_m),
        )
    inspection = native_3d.import_3d_asset_with_options(
        src,
        glb_out,
        unit_scale=unit_scale,
        z_up_input=z_up_input,
        rotate_x_deg=rotate_x_deg,
        rotate_y_deg=rotate_y_deg,
        rotate_z_deg=rotate_z_deg,
        target_size_m=target_m,
        max_triangles=max_triangles,
        crease_detail=crease_detail,
        material_slot_map=material_slot_map,
    )

    thumb_rel = "thumb.png"
    thumb_path = asset_dir / thumb_rel
    try:
        sess = native_3d.create_native_session()
        sess.add_asset_root(str(asset_dir))
        w_m, d_m, h_m = inspection.size_m
        fx_ir = FixtureIR(
            id=f"prev_{cand_id}",
            level_id="lvl_0",
            symbol_type=cand_id,
            category=category,
            loc_m=(0.0, 0.0, 0.0),
            rot_z_rad=0.0,
            width_m=float(w_m),
            depth_m=float(d_m),
            height_m=float(h_m),
            has_countertop=False,
            countertop_overhang_m=0.0,
            countertop_thickness_m=0.038,
            countertop_material="quartz",
            has_backsplash=False,
            custom_glb_path=str(glb_out),
        )
        sc = SceneIR(
            schema_version=SCENE_IR_SCHEMA_VERSION,
            levels=[
                LevelIR(
                    id="lvl_0",
                    name="Level 1",
                    elevation_m=0.0,
                    height_m=2.74,
                    floor_thickness_m=0.254,
                )
            ],
            fixtures=[fx_ir],
        )
        sess.load_scene(sc.to_json())
        sess.set_camera_preset("iso")
        sess.fit_scene()
        rgba = sess.render_offscreen_rgba(128, 128)
        native_3d.write_rgba_png(thumb_path, 128, 128, rgba)
    except (OSError, RuntimeError, ValueError):
        pass

    slot_names = [s.name for s in inspection.material_slots]
    w_in = round(float(inspection.size_m[0]) / inch_to_m, 2)
    d_in = round(float(inspection.size_m[1]) / inch_to_m, 2)
    h_in = round(float(inspection.size_m[2]) / inch_to_m, 2)
    entry: dict[str, object] = {
        "label": display,
        "category": category,
        "tags": list(tags or [src.stem.lower(), "imported", "obj" if src.suffix.lower() == ".obj" else "glb"]),
        "short_tag": slug[:4].upper(),
        "generator": "glb",
        "glb": "model.glb",
        "native_size_m": [round(float(c), 4) for c in inspection.size_m],
        "default_size_in": [w_in, d_in, h_in],
        "aspect_lock": bool(aspect_lock),
        "mount_surface": mount_surface,
        "default_elevation_in": float(elevation_in),
        "recolor_slots": slot_names,
        "default_slot_presets": dict(slot_presets or {}),
        "symbol_2d": {
            "mode": "polylines",
            "outer": [[round(p[0], 4), round(p[1], 4)] for p in inspection.symbol_2d_outer],
            "creases": [
                [
                    [round(seg[0][0], 4), round(seg[0][1], 4)],
                    [round(seg[1][0], 4), round(seg[1][1], 4)],
                ]
                for seg in inspection.symbol_2d_creases
            ],
        },
        "thumbnail": thumb_rel if thumb_path.is_file() else "",
        "tri_count": int(inspection.triangle_count),
        "license": "User Import",
        "source": str(src.name),
    }
    manifest_file = asset_dir / "manifest.json"
    manifest_file.write_text(
        json.dumps({"schema_version": 2, "assets": {cand_id: entry}}, indent=2),
        encoding="utf-8",
    )
    load_manifest_into_catalog(manifest_file, source_type="user")
    return cand_id


reload_fixture_catalog()


def fixture_skips_wall_snap(symbol_type: str, mount_surface: str = "") -> bool:
    """Return True when ``symbol_type`` should float freely instead of snapping to walls.

    Ceiling-mounted fixtures and floor outlets / floor supply registers do not snap their
    back edge flush against walls during placement or dragging.
    """
    eff_mount = str(mount_surface or get_fixture_spec(symbol_type).get("mount_surface", ""))
    return eff_mount == "ceiling" or symbol_type in ("outlet_floor", "hvac_supply_floor")


def _point_in_poly(px: float, py: float, pts: List[Tuple[float, float]]) -> bool:
    if not pts or len(pts) < 3:
        return False
    inside = False
    n = len(pts)
    for i in range(n):
        x1, y1 = pts[i]
        x2, y2 = pts[(i + 1) % n]
        if ((y1 > py) != (y2 > py)) and (px < (x2 - x1) * (py - y1) / (y2 - y1 + 1e-18) + x1):
            inside = not inside
    return inside


def resolve_fixture_surface(fixture, rooms) -> Tuple[str, float]:
    """Resolve whether ``fixture`` rests on a concrete slab or standard floor and set ``base_elevation``."""
    mount = getattr(fixture, "mount_surface", "auto") or "auto"
    fx = float(getattr(fixture, "x", 0.0))
    fy = float(getattr(fixture, "y", 0.0))

    enclosing_room = None
    for room in rooms or []:
        if getattr(room, "visible", True) is False:
            continue
        if _point_in_poly(fx, fy, getattr(room, "points", [])):
            enclosing_room = room
            break

    slab_elev = 0.0
    if enclosing_room is not None and getattr(enclosing_room, "is_slab", False):
        slab_elev = float(getattr(enclosing_room, "slab_thickness", 4.0) or 4.0)

    if mount == "slab":
        elev = slab_elev if slab_elev > 0 else float(getattr(fixture, "base_elevation", 4.0) or 4.0)
        fixture.base_elevation = elev
        return ("slab", elev)
    if mount == "auto":
        if slab_elev > 0:
            fixture.base_elevation = slab_elev
            return ("slab", slab_elev)
        fixture.base_elevation = 0.0
        return ("floor", 0.0)
    if mount == "ceiling":
        fixture.base_elevation = slab_elev
        if enclosing_room is not None:
            room_h = float(getattr(enclosing_room, "height", 96.0) or 96.0)
            fx_h = float(getattr(fixture, "height", 2.0) or 2.0)
            fixture.elevation = max(0.0, room_h - fx_h)
        return ("ceiling", slab_elev)
    if mount in ("wall", "countertop"):
        fixture.base_elevation = slab_elev
        return (mount, slab_elev)
    fixture.base_elevation = 0.0
    return ("floor", 0.0)


def _collect_wall_candidates(
    x: float,
    y: float,
    depth: float,
    walls,
    snap_dist: float,
):
    """Collect nearby straight/curved wall face candidates sorted by snap score."""
    candidates = []
    for wall in walls or []:
        if getattr(wall, "symbolic", False):
            continue
        w_width = float(getattr(wall, "width", 0.0) or 0.0)
        if is_curved_wall(wall):
            ratio, dist_cl, closest = arc_wall_project(wall, (x, y))
            tx, ty = arc_wall_tangent(wall, ratio)
            seg_len = float(getattr(wall, "arc_radius", 100.0) or 100.0) * math.pi
        else:
            x1, y1 = wall.start
            x2, y2 = wall.end
            dx, dy = x2 - x1, y2 - y1
            len_sq = dx * dx + dy * dy
            if len_sq <= 1e-9:
                continue
            seg_len = math.sqrt(len_sq)
            tx, ty = dx / seg_len, dy / seg_len
            t = max(0.0, min(1.0, ((x - x1) * dx + (y - y1) * dy) / len_sq))
            closest = (x1 + t * dx, y1 + t * dy)
            dist_cl = math.hypot(x - closest[0], y - closest[1])

        face_edge_dist = abs(dist_cl - w_width / 2.0)
        face_center_dist = abs(dist_cl - (w_width / 2.0 + depth / 2.0))
        min_d = min(dist_cl, face_edge_dist, face_center_dist)
        if min_d > snap_dist:
            continue

        nx, ny = -ty, tx
        side_dot = (x - closest[0]) * nx + (y - closest[1]) * ny
        sign = 1.0 if side_dot >= 0.0 else -1.0
        out_nx, out_ny = sign * nx, sign * ny
        # Prefer real structural walls (w_width > 0) slightly over virtual room-edge fallbacks
        score = min_d + (0.5 if w_width <= 0.0 else 0.0)
        candidates.append((score, min_d, closest, (out_nx, out_ny), w_width, (tx, ty), wall))

    candidates.sort(key=lambda item: item[0])
    return candidates


def _intersect_inner_faces(c1, n1, w1: float, c2, n2, w2: float) -> Optional[Tuple[float, float]]:
    """Intersect inner-face offset lines of two nearly perpendicular walls."""
    det = n1[0] * n2[1] - n1[1] * n2[0]
    if abs(det) < 0.15:
        return None
    q1x, q1y = c1[0] + n1[0] * (w1 / 2.0), c1[1] + n1[1] * (w1 / 2.0)
    q2x, q2y = c2[0] + n2[0] * (w2 / 2.0), c2[1] + n2[1] * (w2 / 2.0)
    d1 = n1[0] * q1x + n1[1] * q1y
    d2 = n2[0] * q2x + n2[1] * q2y
    return ((d1 * n2[1] - n1[1] * d2) / det, (n1[0] * d2 - d1 * n2[0]) / det)


def _corner_axes_from_normals(n1, n2) -> Tuple[Tuple[float, float], Tuple[float, float], float]:
    """Order two inward perpendicular wall normals into right-handed (local_x, local_y, rot_deg)."""
    if n1[0] * n2[1] - n1[1] * n2[0] > 0.0:
        lx, ly = n1, n2
    else:
        lx, ly = n2, n1
    rot_deg = math.degrees(math.atan2(lx[1], lx[0])) % 360.0
    return lx, ly, rot_deg


def _angle_diff_deg(a: float, b: float) -> float:
    return abs(((a - b + 180.0) % 360.0) - 180.0)


# Max distance (inches, along the primary wall) between the cursor and a fixture's corner-flush
# position for the fixture to snap into an inside corner.
_CORNER_SNAP_TOLERANCE_IN = 8.0


def snap_fixture_to_walls(
    x: float,
    y: float,
    width: float,
    depth: float,
    walls,
    snap_dist: float = 24.0,
    current_rotation: float = 0.0,
    symbol_type: str = "",
) -> Tuple[float, float, float, Optional[object]]:
    """Snap fixture back edge flush against nearest wall(s) or inside corner and orient front into room."""
    is_corner = symbol_type in ("corner_base_cabinet", "corner_upper_cabinet")
    candidates = _collect_wall_candidates(x, y, depth, walls, snap_dist)
    if not candidates:
        return (x, y, float(current_rotation) % 360.0, None)

    _, _, c1, n1, w1, t1, wall1 = candidates[0]

    # Check if a second perpendicular wall forms an inside corner near (x, y). The cursor only
    # snaps into the corner when it is within ``_CORNER_SNAP_TOLERANCE_IN`` (measured along the
    # primary wall) of the fixture's corner-flush position, so cabinets can still be placed
    # freely along a wall near, but not touching, a corner.
    for _, _, c2, n2, w2, _t2, _wall2 in candidates[1:]:
        if abs(n1[0] * n2[0] + n1[1] * n2[1]) >= 0.15:
            continue
        p_corner = _intersect_inner_faces(c1, n1, w1, c2, n2, w2)
        if p_corner is None:
            continue
        if is_corner:
            lx, ly, rot_deg = _corner_axes_from_normals(n1, n2)
            sx = p_corner[0] + lx[0] * (width / 2.0) + ly[0] * (depth / 2.0)
            sy = p_corner[1] + lx[1] * (width / 2.0) + ly[1] * (depth / 2.0)
        else:
            # Regular cabinet: flush back against primary wall1 with side edge against wall2
            rot_deg = math.degrees(math.atan2(-n1[0], n1[1])) % 360.0
            sx = p_corner[0] + n1[0] * (depth / 2.0) + n2[0] * (width / 2.0)
            sy = p_corner[1] + n1[1] * (depth / 2.0) + n2[1] * (width / 2.0)
            along = (x - p_corner[0]) * n2[0] + (y - p_corner[1]) * n2[1]
            if along < 0.0:
                continue
        tangential_gap = abs((x - sx) * t1[0] + (y - sy) * t1[1])
        if tangential_gap > _CORNER_SNAP_TOLERANCE_IN:
            continue
        return (sx, sy, rot_deg, wall1)

    wall_rot = math.degrees(math.atan2(-n1[0], n1[1])) % 360.0
    if is_corner:
        # Two valid orientations put one wing's back edge flush against wall1
        alt_rot = (wall_rot + 90.0) % 360.0
        cur = float(current_rotation) % 360.0
        if _angle_diff_deg(alt_rot, cur) < _angle_diff_deg(wall_rot, cur):
            rot_deg = alt_rot
            offset = w1 / 2.0 + width / 2.0
        else:
            rot_deg = wall_rot
            offset = w1 / 2.0 + depth / 2.0
    else:
        rot_deg = wall_rot
        offset = w1 / 2.0 + depth / 2.0

    sx = c1[0] + n1[0] * offset
    sy = c1[1] + n1[1] * offset
    return (sx, sy, rot_deg, wall1)


def snap_point_to_wall_face(
    x: float,
    y: float,
    walls,
    snap_dist: float = 18.0,
) -> Tuple[float, float, Optional[Tuple[float, float]]]:
    """Project point ``(x, y)`` onto nearest wall inner face (or inside corner) and return inward normal."""
    candidates = _collect_wall_candidates(x, y, 0.0, walls, snap_dist)
    if not candidates:
        return (x, y, None)
    _, _, c1, n1, w1, _t1, _wall1 = candidates[0]
    for _, _, c2, n2, w2, _t2, _wall2 in candidates[1:]:
        if abs(n1[0] * n2[0] + n1[1] * n2[1]) >= 0.15:
            continue
        p_corner = _intersect_inner_faces(c1, n1, w1, c2, n2, w2)
        if p_corner is not None and math.hypot(p_corner[0] - x, p_corner[1] - y) <= snap_dist * 1.35:
            return (p_corner[0], p_corner[1], n1)
    fx = c1[0] + n1[0] * (w1 / 2.0)
    fy = c1[1] + n1[1] * (w1 / 2.0)
    return (fx, fy, n1)


def snap_layout_to_walls(
    layout_type: str,
    origin: Tuple[float, float],
    rotation_deg: float,
    walls,
    snap_dist: float = 24.0,
) -> Tuple[Tuple[float, float], float, bool]:
    """Snap a kitchen or vanity layout's anchor origin/orientation flush against a room corner or wall face."""
    ox, oy = float(origin[0]), float(origin[1])
    candidates = _collect_wall_candidates(ox, oy, 24.0, walls, snap_dist)
    if not candidates:
        return (origin, float(rotation_deg) % 360.0, False)

    _, _, c1, n1, w1, _t1, _wall1 = candidates[0]
    if layout_type in ("l_shaped", "u_shaped", "g_shaped", "peninsula"):
        for _, _, c2, n2, w2, _t2, _wall2 in candidates[1:]:
            if abs(n1[0] * n2[0] + n1[1] * n2[1]) >= 0.15:
                continue
            p_corner = _intersect_inner_faces(c1, n1, w1, c2, n2, w2)
            if p_corner is None:
                continue
            if math.hypot(p_corner[0] - ox, p_corner[1] - oy) <= 36.0 + snap_dist:
                _lx, _ly, rot_deg = _corner_axes_from_normals(n1, n2)
                return (p_corner, rot_deg, True)

    fx = c1[0] + n1[0] * (w1 / 2.0)
    fy = c1[1] + n1[1] * (w1 / 2.0)
    rot_deg = math.degrees(math.atan2(-n1[0], n1[1])) % 360.0
    return ((fx, fy), rot_deg, True)


def _fixture_body_corners(
    cx: float,
    cy: float,
    width: float,
    depth: float,
    rotation_deg: float,
) -> List[Tuple[float, float]]:
    """Return 4 world-coordinate box corners (inches, excluding countertop overhang)."""
    hw = width / 2.0
    hd = depth / 2.0
    rad = math.radians(rotation_deg)
    ca, sa = math.cos(rad), math.sin(rad)
    return [
        (cx + lx * ca - ly * sa, cy + lx * sa + ly * ca)
        for lx, ly in ((-hw, -hd), (hw, -hd), (hw, hd), (-hw, hd))
    ]


def _fixture_z_span(
    symbol_type: str,
    elevation: Optional[float],
    height: Optional[float],
) -> Tuple[float, float]:
    """Return ``(z_min, z_max)`` elevation span in inches relative to room floor."""
    spec = get_fixture_spec(symbol_type)
    z_min = float(spec["elevation"] if elevation is None else elevation)
    h = float(spec["height"] if height is None else height)
    return (z_min, z_min + max(0.0, h))


def _flush_align_offset(
    raw_offset: float,
    half_b: float,
    half_a: float,
    align_dist: float,
) -> Optional[float]:
    """Return best flush/center alignment offset within ``align_dist``, or None."""
    targets = (-half_b + half_a, half_b - half_a, 0.0)
    best_t = min(targets, key=lambda t: abs(raw_offset - t))
    if abs(raw_offset - best_t) <= align_dist:
        return best_t
    return None


def snap_fixture_to_fixtures(
    x: float,
    y: float,
    width: float,
    depth: float,
    rotation: float,
    fixtures,
    *,
    snap_dist: float = 10.0,
    align_dist: float = 6.0,
    wall_snapped: bool = False,
    allow_rotate: bool = True,
    symbol_type: str = "",
    elevation: Optional[float] = None,
    height: Optional[float] = None,
    exclude=None,
) -> Tuple[
    float,
    float,
    float,
    Optional[object],
    Optional[Tuple[Tuple[float, float], Tuple[float, float]]],
]:
    """Snap a fixture flush against an adjacent fixture's side, back, or front edge.

    All coordinates and dimensions are in **inches** and angles in **degrees**.
    When ``wall_snapped`` is True, the fixture keeps its wall-aligned orientation and
    depth offset and only slides tangentially along the wall to abut neighboring
    fixtures cleanly. When ``wall_snapped`` is False, both side-to-side and
    back-to-back/front-to-back abutments are considered with optional flush edge
    alignment. Candidates overlapping any same-height-band neighbor are rejected.

    Returns:
        ``(snapped_x, snapped_y, snapped_rotation_deg, hit_fixture, guide_segment)``.
    """
    rot_a = float(rotation) % 360.0
    if not fixtures or width <= 1e-6 or depth <= 1e-6:
        return (x, y, rot_a, None, None)

    excluded_ids = {id(obj) for obj in (exclude or ())}
    z_min_a, z_max_a = _fixture_z_span(symbol_type, elevation, height)

    z_neighbors = []
    for other in fixtures:
        if id(other) in excluded_ids:
            continue
        if getattr(other, "visible", True) is False:
            continue
        other_sym = str(getattr(other, "symbol_type", "") or "")
        z_min_b, z_max_b = _fixture_z_span(
            other_sym,
            getattr(other, "elevation", None),
            getattr(other, "height", None),
        )
        if z_min_a >= z_max_b - 1e-3 or z_min_b >= z_max_a - 1e-3:
            continue
        ow = float(getattr(other, "width", 0.0) or 0.0)
        od = float(getattr(other, "depth", 0.0) or 0.0)
        if ow <= 1e-6 or od <= 1e-6:
            continue
        ox = float(getattr(other, "x", 0.0))
        oy = float(getattr(other, "y", 0.0))
        orot = float(getattr(other, "rotation", 0.0) or 0.0) % 360.0
        opoly = _fixture_body_corners(ox, oy, ow, od, orot)
        z_neighbors.append((other, ox, oy, ow, od, orot, opoly))

    if not z_neighbors:
        return (x, y, rot_a, None, None)

    candidates = []
    if wall_snapped:
        rad_a = math.radians(rot_a)
        ux = (math.cos(rad_a), math.sin(rad_a))
        uy = (-math.sin(rad_a), math.cos(rad_a))
        cu_a = x * ux[0] + y * ux[1]
        cv_a = x * uy[0] + y * uy[1]
        hu_a, hv_a = width / 2.0, depth / 2.0

        for other, bx, by, bw, bd, rot_b, _opoly in z_neighbors:
            rel = (rot_a - rot_b) % 90.0
            if min(rel, 90.0 - rel) > 15.0:
                continue
            rad_b = math.radians(rot_b)
            bux = (math.cos(rad_b), math.sin(rad_b))
            buy = (-math.sin(rad_b), math.cos(rad_b))
            hu_b = abs(bux[0] * ux[0] + bux[1] * ux[1]) * (bw / 2.0)
            hu_b += abs(buy[0] * ux[0] + buy[1] * ux[1]) * (bd / 2.0)
            hv_b = abs(bux[0] * uy[0] + bux[1] * uy[1]) * (bw / 2.0)
            hv_b += abs(buy[0] * uy[0] + buy[1] * uy[1]) * (bd / 2.0)
            cu_b = bx * ux[0] + by * ux[1]
            cv_b = bx * uy[0] + by * uy[1]
            v_lo = max(cv_a - hv_a, cv_b - hv_b)
            v_hi = min(cv_a + hv_a, cv_b + hv_b)
            if v_hi - v_lo <= 1.0:
                continue
            for sign_u in (1.0, -1.0):
                target_du = sign_u * (hu_b + hu_a)
                delta_u = target_du - (cu_a - cu_b)
                gap = abs(delta_u)
                if gap <= snap_dist:
                    cand_x = x + delta_u * ux[0]
                    cand_y = y + delta_u * ux[1]
                    u_seam = cu_b + sign_u * hu_b
                    g0 = (u_seam * ux[0] + v_lo * uy[0], u_seam * ux[1] + v_lo * uy[1])
                    g1 = (u_seam * ux[0] + v_hi * uy[0], u_seam * ux[1] + v_hi * uy[1])
                    candidates.append((gap, gap, cand_x, cand_y, rot_a, other, (g0, g1)))
    else:
        for other, bx, by, bw, bd, rot_b, _opoly in z_neighbors:
            rel = (rot_a - rot_b) % 90.0
            orth_diff = min(rel, 90.0 - rel)
            if orth_diff > 10.0 and not allow_rotate:
                continue
            if allow_rotate:
                cand_rot = (rot_b + round((rot_a - rot_b) / 90.0) * 90.0) % 360.0
            else:
                cand_rot = rot_a

            rad_b = math.radians(rot_b)
            ux = (math.cos(rad_b), math.sin(rad_b))
            uy = (-math.sin(rad_b), math.cos(rad_b))
            hu_b, hv_b = bw / 2.0, bd / 2.0

            rad_ca = math.radians(cand_rot)
            aux = (math.cos(rad_ca), math.sin(rad_ca))
            auy = (-math.sin(rad_ca), math.cos(rad_ca))
            hu_a = abs(aux[0] * ux[0] + aux[1] * ux[1]) * (width / 2.0)
            hu_a += abs(auy[0] * ux[0] + auy[1] * ux[1]) * (depth / 2.0)
            hv_a = abs(aux[0] * uy[0] + aux[1] * uy[1]) * (width / 2.0)
            hv_a += abs(auy[0] * uy[0] + auy[1] * uy[1]) * (depth / 2.0)

            dx_ab, dy_ab = x - bx, y - by
            du = dx_ab * ux[0] + dy_ab * ux[1]
            dv = dx_ab * uy[0] + dy_ab * uy[1]

            # Side-to-side abutment along B's local X axis
            if abs(dv) <= hv_b + hv_a + align_dist:
                aligned_dv = _flush_align_offset(dv, hv_b, hv_a, align_dist)
                use_dv = aligned_dv if aligned_dv is not None else dv
                v_lo = max(use_dv - hv_a, -hv_b)
                v_hi = min(use_dv + hv_a, hv_b)
                if v_hi - v_lo > 1.0:
                    for sign_u in (1.0, -1.0):
                        target_du = sign_u * (hu_b + hu_a)
                        gap = abs(du - target_du)
                        if gap <= snap_dist:
                            cand_x = bx + target_du * ux[0] + use_dv * uy[0]
                            cand_y = by + target_du * ux[1] + use_dv * uy[1]
                            dist = math.hypot(cand_x - x, cand_y - y)
                            u_seam = sign_u * hu_b
                            g0 = (
                                bx + u_seam * ux[0] + v_lo * uy[0],
                                by + u_seam * ux[1] + v_lo * uy[1],
                            )
                            g1 = (
                                bx + u_seam * ux[0] + v_hi * uy[0],
                                by + u_seam * ux[1] + v_hi * uy[1],
                            )
                            candidates.append(
                                (dist, gap, cand_x, cand_y, cand_rot, other, (g0, g1))
                            )

            # Back/front abutment along B's local Y axis
            if abs(du) <= hu_b + hu_a + align_dist:
                aligned_du = _flush_align_offset(du, hu_b, hu_a, align_dist)
                use_du = aligned_du if aligned_du is not None else du
                u_lo = max(use_du - hu_a, -hu_b)
                u_hi = min(use_du + hu_a, hu_b)
                if u_hi - u_lo > 1.0:
                    for sign_v in (-1.0, 1.0):
                        target_dv = sign_v * (hv_b + hv_a)
                        gap = abs(dv - target_dv)
                        if gap <= snap_dist:
                            cand_x = bx + use_du * ux[0] + target_dv * uy[0]
                            cand_y = by + use_du * ux[1] + target_dv * uy[1]
                            dist = math.hypot(cand_x - x, cand_y - y)
                            v_seam = sign_v * hv_b
                            g0 = (
                                bx + u_lo * ux[0] + v_seam * uy[0],
                                by + u_lo * ux[1] + v_seam * uy[1],
                            )
                            g1 = (
                                bx + u_hi * ux[0] + v_seam * uy[0],
                                by + u_hi * ux[1] + v_seam * uy[1],
                            )
                            candidates.append(
                                (dist, gap, cand_x, cand_y, cand_rot, other, (g0, g1))
                            )

    candidates.sort(key=lambda item: (item[0], item[1]))
    for _dist, _gap, cand_x, cand_y, cand_rot, hit_other, seam in candidates:
        cand_poly = _fixture_body_corners(cand_x, cand_y, width, depth, cand_rot)
        overlaps = False
        for _o, _bx, _by, _bw, _bd, _brot, opoly in z_neighbors:
            ov = _sat_overlap(cand_poly, opoly)
            if ov is not None and ov[0] > 0.5:
                overlaps = True
                break
        if not overlaps:
            return (cand_x, cand_y, cand_rot, hit_other, seam)

    return (x, y, rot_a, None, None)


def _modular_widths(total_len: float, min_width: float = 6.0) -> List[float]:
    """Split ``total_len`` into standard cabinet widths (36, 30, 24, 18, 15, 12)."""
    widths: List[float] = []
    rem = float(total_len)
    if rem < min_width - 1e-6:
        return widths
    standards = (36.0, 30.0, 24.0, 18.0, 15.0, 12.0)
    while rem >= 12.0 - 1e-4:
        picked = None
        for sw in standards:
            if rem - sw >= -1e-4:
                leftover = rem - sw
                if leftover < 1e-4 or leftover >= min_width - 1e-4:
                    picked = sw
                    break
        if picked is None:
            break
        widths.append(picked)
        rem -= picked
    if rem >= min_width - 1e-4:
        widths.append(round(rem, 2))
    return widths


def _make_fixture(
    symbol_type: str,
    x: float,
    y: float,
    rotation: float = 0.0,
    width: Optional[float] = None,
    depth: Optional[float] = None,
    countertop_material: str = "quartz",
    layer_id: str = "",
    has_countertop: Optional[bool] = None,
    existing_ids: Optional[List[str]] = None,
):
    from .components import Fixture, generate_identifier

    spec = get_fixture_spec(symbol_type)
    ident = generate_identifier("fixture", existing_ids)
    if existing_ids is not None:
        existing_ids.append(ident)
    ct_flag = spec["has_countertop"] if has_countertop is None else has_countertop
    return Fixture(
        symbol_type=symbol_type,
        x=x,
        y=y,
        width=float(width if width is not None else spec["width"]),
        depth=float(depth if depth is not None else spec["depth"]),
        height=float(spec["height"]),
        rotation=float(rotation) % 360.0,
        elevation=float(spec["elevation"]),
        mount_surface=spec["mount_surface"],
        has_countertop=ct_flag,
        countertop_overhang=float(spec["countertop_overhang"]) if ct_flag else 0.0,
        countertop_material=countertop_material,
        identifier=ident,
        layer_id=layer_id,
    )


def pack_cabinet_run(
    start: Tuple[float, float],
    end: Tuple[float, float],
    include_uppers: bool = True,
    countertop_material: str = "quartz",
    layer_id: str = "",
    depth: float = 24.0,
    side: float = 1.0,
    existing_ids: Optional[List[str]] = None,
) -> List["Fixture"]:
    """Generate modular base (and optional upper) cabinets along a run line ``start -> end``."""
    dx = end[0] - start[0]
    dy = end[1] - start[1]
    run_len = math.hypot(dx, dy)
    if run_len < 6.0:
        return []
    ux, uy = dx / run_len, dy / run_len
    s_sign = 1.0 if side >= 0.0 else -1.0
    # Normal pointing toward front (+Y local)
    nx, ny = -uy * s_sign, ux * s_sign
    rot_deg = math.degrees(math.atan2(-nx, ny)) % 360.0

    widths = _modular_widths(run_len)
    out = []
    pos = 0.0
    for w in widths:
        cx_line = start[0] + ux * (pos + w / 2.0)
        cy_line = start[1] + uy * (pos + w / 2.0)
        bx = cx_line + nx * (depth / 2.0)
        by = cy_line + ny * (depth / 2.0)
        out.append(
            _make_fixture(
                "base_cabinet",
                bx,
                by,
                rotation=rot_deg,
                width=w,
                depth=depth,
                countertop_material=countertop_material,
                layer_id=layer_id,
                existing_ids=existing_ids,
            )
        )
        if include_uppers:
            upper_d = 12.0
            ux_pos = cx_line + nx * (upper_d / 2.0)
            uy_pos = cy_line + ny * (upper_d / 2.0)
            out.append(
                _make_fixture(
                    "upper_cabinet",
                    ux_pos,
                    uy_pos,
                    rotation=rot_deg,
                    width=w,
                    depth=upper_d,
                    countertop_material=countertop_material,
                    layer_id=layer_id,
                    existing_ids=existing_ids,
                )
            )
        pos += w
    return out


def _fill_run_slots(
    length: float,
    appliances: List[Tuple[str, float]],
    fill_type: str = "base_cabinet",
) -> List[Tuple[str, float]]:
    """Interleave requested appliances into a run of ``length`` and fill remaining space with modular cabinets."""
    total_app = sum(w for _, w in appliances)
    if total_app > length:
        appliances = []
        total_app = 0.0

    rem = max(0.0, length - total_app)
    if not appliances:
        return [(fill_type, w) for w in _modular_widths(length)]

    # Split remaining cabinet width evenly into slots around appliances
    slots_count = len(appliances) + 1
    per_slot = rem / slots_count
    result: List[Tuple[str, float]] = []
    acc_rem = rem
    for idx, (app_type, app_w) in enumerate(appliances):
        slot_target = round(per_slot, 1) if idx < len(appliances) else acc_rem
        slot_target = min(slot_target, acc_rem)
        for cw in _modular_widths(slot_target, min_width=9.0):
            result.append((fill_type, cw))
            acc_rem -= cw
        result.append((app_type, app_w))
    for cw in _modular_widths(acc_rem):
        result.append((fill_type, cw))
    return result


def generate_kitchen_or_vanity_layout(
    layout_type: str,
    origin: Tuple[float, float],
    rotation_deg: float = 0.0,
    run_a: float = 120.0,
    run_b: float = 108.0,
    include_uppers: bool = True,
    include_appliances: bool = True,
    countertop_material: str = "quartz",
    layer_id: str = "",
    existing_ids: Optional[List[str]] = None,
) -> List["Fixture"]:
    """Build an individually-editable kitchen or bath vanity layout anchored at ``origin``."""
    items_local: List[Tuple[str, float, float, float, Optional[float], Optional[float]]] = []
    base_d = 24.0
    upper_d = 12.0

    def add_straight_run(start_x: float, start_y: float, ux: float, uy: float, length: float, specs: List[Tuple[str, float]]):
        # ux, uy = unit tangent along run; outward front normal for +X run is (0, +1) -> ny = ux, nx = -uy
        nx, ny = -uy, ux
        r_deg = math.degrees(math.atan2(-nx, ny)) % 360.0
        pos = 0.0
        for sym, w in specs:
            if pos + w > length + 1e-4:
                break
            spec = get_fixture_spec(sym)
            d = float(spec["depth"])
            cx = start_x + ux * (pos + w / 2.0) + nx * (d / 2.0)
            cy = start_y + uy * (pos + w / 2.0) + ny * (d / 2.0)
            items_local.append((sym, cx, cy, r_deg, w, d))
            if include_uppers:
                if sym in ("base_cabinet", "base_drawer_cabinet", "sink_base_cabinet"):
                    items_local.append((
                        "upper_cabinet",
                        start_x + ux * (pos + w / 2.0) + nx * (upper_d / 2.0),
                        start_y + uy * (pos + w / 2.0) + ny * (upper_d / 2.0),
                        r_deg,
                        w,
                        upper_d,
                    ))
                elif sym == "range_stove":
                    items_local.append((
                        "range_hood",
                        start_x + ux * (pos + w / 2.0) + nx * (10.0),
                        start_y + uy * (pos + w / 2.0) + ny * (10.0),
                        r_deg,
                        w,
                        20.0,
                    ))
            pos += w

    run_a = max(36.0, float(run_a))
    run_b = max(36.0, float(run_b))

    if layout_type == "vanity_single":
        items_local.append(("vanity_single", 18.0, 10.5, 0.0, 36.0, 21.0))
    elif layout_type == "vanity_double":
        items_local.append(("vanity_double", 30.0, 10.5, 0.0, 60.0, 21.0))
    elif layout_type == "one_wall":
        apps = [("refrigerator", 36.0), ("sink_base_cabinet", 36.0), ("dishwasher", 24.0), ("range_stove", 30.0)] if include_appliances else []
        while apps and sum(w for _, w in apps) > run_a:
            apps.pop()
        specs = _fill_run_slots(run_a, apps)
        add_straight_run(0.0, 0.0, 1.0, 0.0, run_a, specs)
    elif layout_type == "galley":
        top_apps = [("sink_base_cabinet", 36.0), ("dishwasher", 24.0)] if include_appliances else []
        bot_apps = [("refrigerator", 36.0), ("range_stove", 30.0)] if include_appliances else []
        while top_apps and sum(w for _, w in top_apps) > run_a:
            top_apps.pop()
        while bot_apps and sum(w for _, w in bot_apps) > run_a:
            bot_apps.pop()
        aisle = 48.0
        add_straight_run(0.0, 0.0, 1.0, 0.0, run_a, _fill_run_slots(run_a, top_apps))
        # Bottom run faces -Y (run right-to-left from x=run_a to 0 at y = aisle + 2*base_d)
        add_straight_run(run_a, aisle + 2.0 * base_d, -1.0, 0.0, run_a, _fill_run_slots(run_a, bot_apps))
    elif layout_type in ("l_shaped", "peninsula"):
        # Corner base at (18, 18) back-left (0, 0)
        items_local.append(("corner_base_cabinet", 18.0, 18.0, 0.0, 36.0, 36.0))
        if include_uppers:
            items_local.append(("corner_upper_cabinet", 12.0, 12.0, 0.0, 24.0, 24.0))
        len_x = max(24.0, run_a - 36.0)
        pen_has_corner = (layout_type == "peninsula" and run_b >= 96.0)
        len_y = max(24.0, run_b - (72.0 if pen_has_corner else 36.0))
        apps_x = [("sink_base_cabinet", 36.0), ("dishwasher", 24.0)] if include_appliances and len_x >= 60.0 else []
        apps_y = (
            [("range_stove", 30.0), ("refrigerator", 36.0)]
            if include_appliances and len_y >= 66.0
            else ([("range_stove", 30.0)] if include_appliances and len_y >= 30.0 else [])
        )
        add_straight_run(36.0, 0.0, 1.0, 0.0, len_x, _fill_run_slots(len_x, apps_x))
        # Left leg running downward from y=36..36+len_y facing +X (rot=270: tangent=(0,-1), normal=(+1,0))
        add_straight_run(0.0, 36.0 + len_y, 0.0, -1.0, len_y, _fill_run_slots(len_y, apps_y))
        if layout_type == "peninsula":
            pen_len = max(48.0, min(72.0, run_a * 0.55))
            if pen_has_corner:
                items_local.append(("corner_base_cabinet", 18.0, run_b - 18.0, 270.0, 36.0, 36.0))
                items_local.append(("island_cabinet", 36.0 + pen_len / 2.0, run_b - 12.0, 0.0, pen_len, 24.0))
            else:
                items_local.append(("island_cabinet", 24.0 + pen_len / 2.0, run_b - 12.0, 0.0, pen_len, 24.0))
    elif layout_type in ("u_shaped", "g_shaped"):
        back_w = max(96.0, run_a)
        wing_d = max(72.0, run_b)
        items_local.append(("corner_base_cabinet", 18.0, 18.0, 0.0, 36.0, 36.0))
        items_local.append(("corner_base_cabinet", back_w - 18.0, 18.0, 90.0, 36.0, 36.0))
        if include_uppers:
            items_local.append(("corner_upper_cabinet", 12.0, 12.0, 0.0, 24.0, 24.0))
            items_local.append(("corner_upper_cabinet", back_w - 12.0, 12.0, 90.0, 24.0, 24.0))
        mid_len = max(24.0, back_w - 72.0)
        leg_len_l = max(24.0, wing_d - 36.0)
        g_has_corner = (layout_type == "g_shaped" and wing_d >= 96.0)
        leg_len_r = max(24.0, wing_d - (72.0 if g_has_corner else 36.0))
        back_apps = [("sink_base_cabinet", 36.0)] if include_appliances and mid_len >= 36.0 else []
        left_apps = [("range_stove", 30.0)] if include_appliances and leg_len_l >= 30.0 else []
        right_apps = [("refrigerator", 36.0)] if include_appliances and leg_len_r >= 36.0 else []
        add_straight_run(36.0, 0.0, 1.0, 0.0, mid_len, _fill_run_slots(mid_len, back_apps))
        add_straight_run(0.0, 36.0 + leg_len_l, 0.0, -1.0, leg_len_l, _fill_run_slots(leg_len_l, left_apps))
        add_straight_run(back_w, 36.0, 0.0, 1.0, leg_len_r, _fill_run_slots(leg_len_r, right_apps))
        if layout_type == "g_shaped":
            pen_len = max(36.0, min(54.0, back_w * 0.42))
            if g_has_corner:
                items_local.append(("corner_base_cabinet", back_w - 18.0, wing_d - 18.0, 180.0, 36.0, 36.0))
                items_local.append(("island_cabinet", back_w - 36.0 - pen_len / 2.0, wing_d - 12.0, 0.0, pen_len, 24.0))
            else:
                items_local.append(("island_cabinet", back_w - 24.0 - pen_len / 2.0, wing_d - 12.0, 0.0, pen_len, 24.0))
    elif layout_type == "island":
        apps = [("refrigerator", 36.0), ("sink_base_cabinet", 36.0), ("dishwasher", 24.0), ("range_stove", 30.0)] if include_appliances else []
        while apps and sum(w for _, w in apps) > run_a:
            apps.pop()
        add_straight_run(0.0, 0.0, 1.0, 0.0, run_a, _fill_run_slots(run_a, apps))
        isl_w = max(48.0, min(84.0, run_a * 0.65))
        items_local.append(("island_cabinet", run_a / 2.0, base_d + 42.0 + 18.0, 180.0, isl_w, 36.0))
    else:
        add_straight_run(0.0, 0.0, 1.0, 0.0, run_a, _fill_run_slots(run_a, []))

    # Transform all local coordinates around origin by rotation_deg
    rad = math.radians(rotation_deg)
    ca, sa = math.cos(rad), math.sin(rad)
    ox, oy = origin
    out = []
    for sym, lx, ly, lrot, lw, ld in items_local:
        wx = ox + lx * ca - ly * sa
        wy = oy + lx * sa + ly * ca
        wrot = (lrot + rotation_deg) % 360.0
        out.append(
            _make_fixture(
                sym,
                wx,
                wy,
                rotation=wrot,
                width=lw,
                depth=ld,
                countertop_material=countertop_material,
                layer_id=layer_id,
                existing_ids=existing_ids,
            )
        )
    return out
