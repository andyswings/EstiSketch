"""Headless Sweet Home 3D (``.sh3d``) importer and canvas state applicator.

Parses Sweet Home 3D ZIP archives (``Home.xml`` in centimeters and radians)
into EstiSketch components in model **inches** and **degrees**. Strictly free
of GTK and Cairo imports so it can be unit-tested headlessly.
"""

from __future__ import annotations

from collections.abc import Mapping
import math
from pathlib import Path, PurePosixPath
from typing import TypedDict
import xml.etree.ElementTree as ET
import zipfile

from .Canvas.project_reset import reset_canvas_content
from .Canvas.utils import generate_identifier
from .security_utils import (
    parse_xml_bytes_safe,
    read_zip_member_bounded,
    validate_zip_metadata,
)
from .components import (
    BackgroundImage,
    Dimension,
    Door,
    Fixture,
    Layer,
    Level,
    Polyline,
    Room,
    Stair,
    Text,
    Wall,
    Window,
)
from .fixtures_catalog import FIXTURE_CATALOG
from .geometry.room_holes import sync_stair_holes

CM_TO_IN = 1.0 / 2.54

_KEYWORD_TO_SYMBOL: tuple[tuple[tuple[str, ...], str], ...] = (
    (("toilet", "wc", "water closet"), "toilet"),
    (("bathtub", "bath tub", "tub"), "bathtub"),
    (("corner shower", "neo-angle shower"), "shower_corner"),
    (("shower",), "shower_square"),
    (("double vanity", "double sink vanity"), "vanity_double"),
    (("vanity",), "vanity_single"),
    (("double bowl", "double kitchen sink", "kitchen sink double"), "kitchen_sink_double"),
    (("kitchen sink",), "kitchen_sink_single"),
    (("utility sink", "laundry sink"), "utility_sink"),
    (("pedestal sink", "washbasin", "lavatory", "sink", "basin"), "pedestal_sink"),
    (("corner upper",), "corner_upper_cabinet"),
    (("corner cabinet", "corner base"), "corner_base_cabinet"),
    (("upper cabinet", "wall cabinet"), "upper_cabinet"),
    (("drawer cabinet", "drawer base"), "base_drawer_cabinet"),
    (("sink cabinet", "sink base"), "sink_base_cabinet"),
    (("island",), "island_cabinet"),
    (("pantry", "tall cabinet"), "tall_pantry"),
    (("cabinet",), "base_cabinet"),
    (("refrigerator", "fridge"), "refrigerator"),
    (("dishwasher",), "dishwasher"),
    (("range hood", "extractor", "hood"), "range_hood"),
    (("microwave",), "microwave"),
    (("wall oven",), "wall_oven"),
    (("cooktop", "hob"), "cooktop"),
    (("stove", "range", "oven", "cooker"), "range_stove"),
    (("washer", "washing machine"), "washer"),
    (("dryer",), "dryer"),
    (("thermostat", "nest", "ecobee"), "thermostat_wall"),
    (("mini split", "mini-split", "ductless", "wall ac"), "mini_split_indoor"),
    (("ceiling diffuser", "supply diffuser", "ceiling vent"), "hvac_supply_ceiling"),
    (("ceiling return", "return grille ceiling"), "hvac_return_ceiling"),
    (("return air", "return vent", "return grille", "cold air return"), "hvac_return_wall"),
    (("wall register", "wall vent", "wall supply"), "hvac_supply_wall"),
    (("floor register", "floor vent", "supply register", "supply vent", "hvac register"), "hvac_supply_floor"),
    (("water heater", "boiler"), "water_heater"),
    (("furnace", "air handler"), "furnace"),
    (("air conditioner", "condenser", "hvac"), "air_conditioner"),
    (("exhaust fan", "bath fan", "vent fan"), "exhaust_fan"),
    (("ceiling fan", "fan light"), "ceiling_fan"),
    (("pendant light", "pendant"), "pendant_light"),
    (("chandelier",), "chandelier"),
    (("exterior light", "porch light", "coach light", "outdoor light"), "exterior_wall_light"),
    (("smoke detector", "smoke alarm", "co detector"), "smoke_detector"),
    (("subpanel", "sub panel"), "electrical_subpanel"),
    (("electrical panel", "breaker panel", "service panel", "load center"), "electrical_panel"),
    (("gfci", "gfi outlet"), "outlet_gfci"),
    (("240v", "dryer outlet", "range outlet"), "outlet_240v"),
    (("weatherproof", "exterior outlet", "outdoor outlet"), "outlet_weatherproof"),
    (("quad outlet", "4-plex"), "outlet_quad"),
    (("floor outlet", "floor receptacle"), "outlet_floor"),
    (("outlet", "receptacle", "duplex", "wall socket"), "outlet_duplex"),
    (("dimmer",), "switch_dimmer"),
    (("3-way switch", "three-way switch"), "switch_3way"),
    (("light switch", "wall switch", "toggle switch"), "switch_single"),
    (("recessed light", "downlight", "can light"), "recessed_light"),
    (("sconce", "vanity light", "wall lamp"), "wall_sconce"),
    (("ceiling light", "ceiling lamp"), "ceiling_light"),
    (("king bed",), "bed_king"),
    (("queen bed", "double bed", "bed"), "bed_queen"),
    (("twin bed", "single bed", "bunk bed"), "bed_twin"),
    (("nightstand", "bedside"), "nightstand"),
    (("dresser", "wardrobe", "chest of drawers"), "dresser"),
    (("loveseat", "2-seat"), "loveseat"),
    (("sofa", "couch", "settee"), "sofa"),
    (("armchair", "lounge chair", "recliner"), "armchair"),
    (("coffee table",), "coffee_table"),
    (("end table", "side table"), "end_table"),
    (("tv", "console", "media"), "tv_console"),
    (("dining table", "kitchen table", "table"), "dining_table"),
    (("dining chair",), "dining_chair"),
    (("office chair", "swivel chair"), "office_chair"),
    (("desk",), "desk"),
    (("bookshelf", "bookcase", "shelf"), "bookshelf"),
    (("chair", "stool"), "dining_chair"),
)


def _read_properties(elem: ET.Element) -> dict[str, str]:
    """Extract ``<property name="..." value="..."/>`` pairs from an SH3D element."""
    props: dict[str, str] = {}
    for prop in elem.findall("property"):
        key = prop.get("name")
        val = prop.get("value")
        if key is not None and val is not None:
            props[key] = val
    return props


def _parse_sh3d_color(raw: str | None) -> tuple[float, float, float] | None:
    """Parse ``#AARRGGBB`` or ``#RRGGBB`` (or decimal ARGB) into RGB floats in ``0..1``."""
    if not raw:
        return None
    s = raw.strip()
    if s.startswith("#"):
        hex_part = s[1:]
        if len(hex_part) == 8:
            hex_part = hex_part[2:]
        if len(hex_part) == 6:
            try:
                r = int(hex_part[0:2], 16) / 255.0
                g = int(hex_part[2:4], 16) / 255.0
                b = int(hex_part[4:6], 16) / 255.0
                return (r, g, b)
            except ValueError:
                return None
    return None


def _safe_float(raw: str | None, default: float = 0.0) -> float:
    if raw is None:
        return default
    try:
        return float(raw)
    except (TypeError, ValueError):
        return default


def _safe_int(raw: str | None, default: int = 0) -> int:
    if raw is None:
        return default
    try:
        return int(round(float(raw)))
    except (TypeError, ValueError):
        return default


def _infer_fixture_symbol_type(
    name: str,
    catalog_id: str,
    props: dict[str, str],
) -> str:
    """Resolve the best matching ``FIXTURE_CATALOG`` key for an SH3D piece."""
    explicit = str(props.get("estisketch:symbolType", "") or "").strip()
    if explicit in FIXTURE_CATALOG:
        return explicit
    haystack = f"{name} {catalog_id}".lower()
    for keywords, symbol in _KEYWORD_TO_SYMBOL:
        if any(kw in haystack for kw in keywords):
            return symbol
    return "armchair"


def _swap_wall_direction(wall: Wall) -> None:
    """Reverse wall direction while swapping directional heights and side attributes."""
    wall.start, wall.end = wall.end, wall.start
    wall.height, wall.height_at_end = wall.height_at_end, wall.height
    wall.left_color, wall.right_color = wall.right_color, wall.left_color
    wall.left_finish, wall.right_finish = wall.right_finish, wall.left_finish
    wall.left_baseboard, wall.right_baseboard = wall.right_baseboard, wall.left_baseboard


def _group_walls_into_sets(wall_list: list[Wall], tolerance: float = 2.0) -> list[list[Wall]]:
    """Group walls (per layer) into connected chains with snapped corner endpoints."""
    if not wall_list:
        return []

    def _points_close(p1: tuple[float, float], p2: tuple[float, float]) -> bool:
        return math.hypot(p1[0] - p2[0], p1[1] - p2[1]) <= tolerance

    by_layer: dict[str, list[Wall]] = {}
    for wall in wall_list:
        by_layer.setdefault(str(getattr(wall, "layer_id", "") or ""), []).append(wall)

    grouped_sets: list[list[Wall]] = []
    for _layer_id, layer_walls in by_layer.items():
        remaining = list(layer_walls)
        while remaining:
            component = [remaining.pop(0)]
            changed = True
            while changed:
                changed = False
                head_pt = component[0].start
                for w in remaining:
                    if _points_close(w.end, head_pt):
                        w.end = head_pt
                        component.insert(0, w)
                        remaining.remove(w)
                        changed = True
                        break
                    if _points_close(w.start, head_pt):
                        _swap_wall_direction(w)
                        w.end = head_pt
                        component.insert(0, w)
                        remaining.remove(w)
                        changed = True
                        break

                if changed:
                    continue

                tail_pt = component[-1].end
                for w in remaining:
                    if _points_close(w.start, tail_pt):
                        w.start = tail_pt
                        component.append(w)
                        remaining.remove(w)
                        changed = True
                        break
                    if _points_close(w.end, tail_pt):
                        _swap_wall_direction(w)
                        w.start = tail_pt
                        component.append(w)
                        remaining.remove(w)
                        changed = True
                        break

            if len(component) > 1:
                head_pt = component[0].start
                tail_pt = component[-1].end
                if _points_close(head_pt, tail_pt):
                    component[-1].end = head_pt

            for idx in range(len(component) - 1):
                component[idx + 1].start = component[idx].end

            grouped_sets.append(component)

    return grouped_sets


def _project_point_segment(
    pt: tuple[float, float],
    a: tuple[float, float],
    b: tuple[float, float],
) -> tuple[float, float]:
    (px, py), (ax, ay), (bx, by) = pt, a, b
    dx = bx - ax
    dy = by - ay
    denom = dx * dx + dy * dy
    if denom <= 1e-12:
        return (math.hypot(px - ax, py - ay), 0.0)
    t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / denom))
    proj_x = ax + t * dx
    proj_y = ay + t * dy
    return (math.hypot(px - proj_x, py - proj_y), t)


def _project_point_onto_wall(pt: tuple[float, float], wall: Wall) -> tuple[float, float]:
    if getattr(wall, "is_curved", False) and wall.arc_center and wall.arc_radius:
        cx, cy = wall.arc_center
        radius = float(wall.arc_radius)
        px, py = pt
        start_angle = math.atan2(wall.start[1] - cy, wall.start[0] - cx)
        end_angle = math.atan2(wall.end[1] - cy, wall.end[0] - cx)
        angle_diff = end_angle - start_angle
        while angle_diff > math.pi:
            angle_diff -= 2.0 * math.pi
        while angle_diff < -math.pi:
            angle_diff += 2.0 * math.pi

        pt_angle = math.atan2(py - cy, px - cx)
        rel_angle = pt_angle - start_angle
        while rel_angle > math.pi:
            rel_angle -= 2.0 * math.pi
        while rel_angle < -math.pi:
            rel_angle += 2.0 * math.pi

        t = max(0.0, min(1.0, rel_angle / angle_diff)) if abs(angle_diff) > 1e-6 else 0.0
        proj_ang = start_angle + t * angle_diff
        proj_x = cx + radius * math.cos(proj_ang)
        proj_y = cy + radius * math.sin(proj_ang)
        return (math.hypot(px - proj_x, py - proj_y), t)
    return _project_point_segment(pt, wall.start, wall.end)


def _parse_curved_wall_geometry(
    x_start: float,
    y_start: float,
    x_end: float,
    y_end: float,
    arc_extent_rad: float,
) -> tuple[bool, tuple[float, float] | None, float | None]:
    """Convert SH3D ``arcExtent`` (radians) into EstiSketch ``(is_curved, center, radius)``."""
    if abs(arc_extent_rad) <= 1e-4:
        return (False, None, None)
    dx = x_end - x_start
    dy = y_end - y_start
    chord = math.hypot(dx, dy)
    if chord <= 1e-4:
        return (False, None, None)
    sin_half = math.sin(arc_extent_rad / 2.0)
    if abs(sin_half) <= 1e-9:
        return (False, None, None)
    radius = abs((chord / 2.0) / sin_half)
    sagitta = (chord / 2.0) * math.tan(arc_extent_rad / 4.0)
    mid_x = (x_start + x_end) / 2.0
    mid_y = (y_start + y_end) / 2.0
    nx = -dy / chord
    ny = dx / chord
    bx = mid_x + sagitta * nx
    by = mid_y + sagitta * ny
    denom = 2.0 * (
        x_start * (y_end - by) + x_end * (by - y_start) + bx * (y_start - y_end)
    )
    if abs(denom) <= 1e-9:
        return (False, None, None)
    s2 = x_start**2 + y_start**2
    e2 = x_end**2 + y_end**2
    b2 = bx**2 + by**2
    cx = (s2 * (y_end - by) + e2 * (by - y_start) + b2 * (y_start - y_end)) / denom
    cy = (s2 * (bx - x_end) + e2 * (x_start - bx) + b2 * (x_end - x_start)) / denom
    return (True, (cx, cy), radius)


def _classify_door_or_window(
    name_attr: str,
    props: dict[str, str],
) -> tuple[str, str]:
    """Return ``(element_kind, subtype)`` for an SH3D ``<doorOrWindow>``."""
    explicit_door = props.get("estisketch:doorType", "").strip()
    if explicit_door:
        return ("door", explicit_door)
    explicit_win = props.get("estisketch:windowType", "").strip()
    if explicit_win:
        return ("window", explicit_win)

    lower = name_attr.lower()
    if any(tok in lower for tok in ("window", "casement", "awning", "skylight")):
        if "fixed" in lower:
            return ("window", "fixed")
        if "double-hung" in lower or "double hung" in lower or "hung" in lower:
            return ("window", "double-hung")
        return ("window", "sliding")

    if any(tok in lower for tok in ("door", "gate", "entrance", "french", "garage")):
        if "double bi-fold" in lower or "double bifold" in lower:
            return ("door", "double bi-fold")
        if "bi-fold" in lower or "bifold" in lower or "folding" in lower:
            return ("door", "bi-fold")
        if "frame" in lower:
            return ("door", "frame")
        if "pocket" in lower:
            return ("door", "pocket")
        if "french" in lower or "double" in lower:
            return ("door", "double")
        if "sliding" in lower or "patio" in lower:
            return ("door", "sliding")
        if "garage" in lower:
            return ("door", "garage")
        return ("door", "single")

    return ("", "")


def _is_stair_furniture(elem: ET.Element, props: dict[str, str], name_attr: str) -> bool:
    if elem.get("staircaseCutOutShape"):
        return True
    if props.get("estisketch:stairType"):
        return True
    return "stair" in name_attr.lower()


def _safe_zip_member(rel_path: str) -> str | None:
    cleaned = rel_path.replace("\\", "/").strip()
    if not cleaned or cleaned.startswith("/"):
        return None
    posix = PurePosixPath(cleaned)
    if ".." in posix.parts:
        return None
    return str(posix)


class Sh3dImportResult(TypedDict):
    """Structured result returned by :func:`import_sh3d`."""

    levels: list[Level]
    layers: list[Layer]
    active_level_id: str
    active_layer_id: str
    wall_sets: list[list[Wall]]
    rooms: list[Room]
    doors: list[tuple[Wall, Door, float]]
    windows: list[tuple[Wall, Window, float]]
    fixtures: list[Fixture]
    stairs: list[Stair]
    dimensions: list[Dimension]
    texts: list[Text]
    polyline_sets: list[list[Polyline]]
    blueprints: list[BackgroundImage]
    north_angle: float
    identifiers: list[str]


def import_sh3d(sh3d_file_path: str, canvas_area: object = None) -> Sh3dImportResult:
    """Import a Sweet Home 3D (``.sh3d``) archive into EstiSketch components.

    Converts coordinates/dimensions from **centimeters** to **inches** and angles
    from **radians** to **degrees** where applicable. Returns a dictionary with
    ``levels``, ``layers``, ``active_level_id``, ``active_layer_id``,
    ``wall_sets``, ``rooms``, ``doors``, ``windows``, ``fixtures``, ``stairs``,
    ``dimensions``, ``texts``, ``polyline_sets``, ``blueprints``,
    ``north_angle``, and ``identifiers``.
    """
    src_path = Path(sh3d_file_path)
    if not src_path.is_file():
        raise FileNotFoundError(f"File {sh3d_file_path} does not exist.")

    with zipfile.ZipFile(src_path, "r") as zf:
        validate_zip_metadata(zf)
        running_total = [0]
        names = set(zf.namelist())
        if "Home.xml" not in names:
            raise FileNotFoundError("Home.xml not found in the sh3d archive.")
        root = parse_xml_bytes_safe(
            read_zip_member_bounded(zf, "Home.xml", running_total=running_total)
        )

        identifiers: list[str] = []

        def _unique_id(prefix: str, candidate: str) -> str:
            cand = (candidate or "").strip()
            if not cand or cand in identifiers:
                cand = generate_identifier(prefix, identifiers)
            identifiers.append(cand)
            return cand

        default_wall_h_in = _safe_float(root.get("wallHeight"), 243.84) * CM_TO_IN

        # 1. Levels & matching Layers
        levels: list[Level] = []
        layers: list[Layer] = []
        sh3d_level_to_layer: dict[str, str] = {}
        sh3d_level_to_level_id: dict[str, str] = {}

        level_elems = root.findall("level")
        if level_elems:
            for idx, lv_elem in enumerate(level_elems):
                raw_lv_id = (lv_elem.get("id") or "").strip()
                lv_id = _unique_id("level", raw_lv_id)
                lay_id = _unique_id("layer", "")
                lv_name = (lv_elem.get("name") or f"Level {idx + 1}").strip()
                elev_in = _safe_float(lv_elem.get("elevation"), 0.0) * CM_TO_IN
                h_in = _safe_float(lv_elem.get("height"), default_wall_h_in / CM_TO_IN) * CM_TO_IN
                ft_in = _safe_float(lv_elem.get("floorThickness"), 25.4) * CM_TO_IN

                levels.append(
                    Level(
                        id=lv_id,
                        name=lv_name,
                        elevation=elev_in,
                        height=h_in,
                        floor_thickness=ft_in,
                    )
                )
                layers.append(Layer(id=lay_id, name=lv_name, level_id=lv_id))
                if raw_lv_id:
                    sh3d_level_to_layer[raw_lv_id] = lay_id
                    sh3d_level_to_level_id[raw_lv_id] = lv_id
                sh3d_level_to_layer[lv_id] = lay_id
                sh3d_level_to_level_id[lv_id] = lv_id
        else:
            lv_id = _unique_id("level", "")
            lay_id = _unique_id("layer", "")
            levels.append(Level(id=lv_id, name="Level 1", elevation=0.0, height=default_wall_h_in))
            layers.append(Layer(id=lay_id, name="Layer 0", level_id=lv_id))

        default_level_id = levels[0].id
        default_layer_id = layers[0].id

        def _layer_for_elem(elem: ET.Element) -> str:
            raw_lv = (elem.get("level") or "").strip()
            return sh3d_level_to_layer.get(raw_lv, default_layer_id)

        def _level_for_elem(elem: ET.Element) -> str:
            raw_lv = (elem.get("level") or "").strip()
            return sh3d_level_to_level_id.get(raw_lv, default_level_id)

        # 2. Compass
        north_angle = 0.0
        compass_elem = root.find("compass")
        if compass_elem is not None:
            north_rad = _safe_float(compass_elem.get("northDirection"), 0.0)
            north_angle = math.degrees(north_rad) % 360.0

        # 3. Walls
        walls: list[Wall] = []
        for wall_elem in root.findall("wall"):
            if wall_elem.get("xStart") is None or wall_elem.get("xEnd") is None:
                continue
            x_start = _safe_float(wall_elem.get("xStart"), 0.0) * CM_TO_IN
            y_start = _safe_float(wall_elem.get("yStart"), 0.0) * CM_TO_IN
            x_end = _safe_float(wall_elem.get("xEnd"), 0.0) * CM_TO_IN
            y_end = _safe_float(wall_elem.get("yEnd"), 0.0) * CM_TO_IN
            h_start = _safe_float(
                wall_elem.get("height"), default_wall_h_in / CM_TO_IN
            ) * CM_TO_IN
            h_end_raw = wall_elem.get("heightAtEnd")
            h_end = _safe_float(h_end_raw) * CM_TO_IN if h_end_raw is not None else h_start
            thickness = _safe_float(wall_elem.get("thickness"), 13.97) * CM_TO_IN
            wall_id = _unique_id("wall", wall_elem.get("id", ""))
            layer_id = _layer_for_elem(wall_elem)

            arc_ext = _safe_float(wall_elem.get("arcExtent"), 0.0)
            is_curved, arc_center, arc_radius = _parse_curved_wall_geometry(
                x_start, y_start, x_end, y_end, arc_ext
            )

            props = _read_properties(wall_elem)
            is_ext = props.get("estisketch:exteriorWall", "").lower() == "true"
            wall = Wall(
                start=(x_start, y_start),
                end=(x_end, y_end),
                width=thickness,
                height=h_start,
                height_at_end=h_end,
                exterior_wall=is_ext,
                identifier=wall_id,
                layer_id=layer_id,
                is_curved=is_curved,
                arc_center=arc_center,
                arc_radius=arc_radius,
            )
            l_col = _parse_sh3d_color(wall_elem.get("leftSideColor"))
            r_col = _parse_sh3d_color(wall_elem.get("rightSideColor"))
            if l_col is not None:
                wall.left_color = l_col
            if r_col is not None:
                wall.right_color = r_col
            if wall_elem.find("leftSideBaseboard") is not None:
                wall.left_baseboard = True
            if wall_elem.find("rightSideBaseboard") is not None:
                wall.right_baseboard = True
            if props.get("estisketch:leftFinish"):
                wall.left_finish = props["estisketch:leftFinish"]
            if props.get("estisketch:rightFinish"):
                wall.right_finish = props["estisketch:rightFinish"]

            walls.append(wall)

        wall_sets = _group_walls_into_sets(walls, tolerance=2.0)

        # 4. Rooms
        rooms: list[Room] = []
        for room_elem in root.findall("room"):
            points: list[tuple[float, float]] = []
            for pt_elem in room_elem.findall("point"):
                px = _safe_float(pt_elem.get("x"), 0.0) * CM_TO_IN
                py = _safe_float(pt_elem.get("y"), 0.0) * CM_TO_IN
                points.append((px, py))
            if len(points) < 3:
                continue
            room_id = _unique_id("room", room_elem.get("id", ""))
            layer_id = _layer_for_elem(room_elem)
            props = _read_properties(room_elem)

            room = Room(
                points=points,
                height=default_wall_h_in,
                identifier=room_id,
                layer_id=layer_id,
            )
            room.name = (room_elem.get("name") or "").strip()
            room.show_tag = room_elem.get("nameVisible", "true").lower() != "false"
            room.show_area = room_elem.get("areaVisible", "true").lower() != "false"
            if props.get("estisketch:roomType"):
                room.room_type = props["estisketch:roomType"]
            if props.get("estisketch:roomNumber"):
                room.room_number = props["estisketch:roomNumber"]
            if props.get("estisketch:floorType"):
                room.floor_type = props["estisketch:floorType"]
            if props.get("estisketch:floorPattern"):
                room.floor_pattern = props["estisketch:floorPattern"]
            room.show_perimeter = props.get("estisketch:showPerimeter", "false").lower() == "true"
            room.is_slab = props.get("estisketch:isSlab", "false").lower() == "true"
            rooms.append(room)

        # 5. Doors & Windows
        doors: list[tuple[Wall, Door, float]] = []
        windows: list[tuple[Wall, Window, float]] = []
        for dw_elem in root.findall("doorOrWindow"):
            name_attr = dw_elem.get("name", "")
            props = _read_properties(dw_elem)
            kind, subtype = _classify_door_or_window(name_attr, props)
            if not kind:
                continue

            x = _safe_float(dw_elem.get("x"), 0.0) * CM_TO_IN
            y = _safe_float(dw_elem.get("y"), 0.0) * CM_TO_IN
            width = _safe_float(dw_elem.get("width"), 91.44) * CM_TO_IN
            height = _safe_float(dw_elem.get("height"), 203.2) * CM_TO_IN
            target_layer = _layer_for_elem(dw_elem)

            candidate_walls = [w for w in walls if w.layer_id == target_layer] or walls
            best_dist = float("inf")
            best_ratio = 0.5
            host_wall: Wall | None = None
            for wall in candidate_walls:
                dist, t = _project_point_onto_wall((x, y), wall)
                if dist < best_dist:
                    best_dist = dist
                    best_ratio = t
                    host_wall = wall

            if host_wall is None or best_dist > max(12.0, float(host_wall.width) + 6.0):
                continue

            if kind == "door":
                door_id = _unique_id("door", dw_elem.get("id", ""))
                swing = props.get("estisketch:swing") or (
                    "right" if dw_elem.get("modelMirrored", "false").lower() == "true" else "left"
                )
                orientation = props.get("estisketch:orientation") or "inswing"
                doors.append(
                    (
                        host_wall,
                        Door(
                            subtype,
                            width,
                            height,
                            swing,
                            orientation,
                            identifier=door_id,
                            layer_id=host_wall.layer_id,
                        ),
                        best_ratio,
                    )
                )
            else:
                win_id = _unique_id("window", dw_elem.get("id", ""))
                windows.append(
                    (
                        host_wall,
                        Window(
                            width,
                            height,
                            subtype,
                            identifier=win_id,
                            layer_id=host_wall.layer_id,
                        ),
                        best_ratio,
                    )
                )

        # 6. Fixtures / Furniture & Stairs (<pieceOfFurniture>)
        fixtures: list[Fixture] = []
        stairs: list[Stair] = []

        for pf_elem in root.findall("pieceOfFurniture"):
            name_attr = (pf_elem.get("name") or "").strip()
            props = _read_properties(pf_elem)
            layer_id = _layer_for_elem(pf_elem)
            level_id = _level_for_elem(pf_elem)
            x = _safe_float(pf_elem.get("x"), 0.0) * CM_TO_IN
            y = _safe_float(pf_elem.get("y"), 0.0) * CM_TO_IN
            width = _safe_float(pf_elem.get("width"), 60.96) * CM_TO_IN
            depth = _safe_float(pf_elem.get("depth"), 60.96) * CM_TO_IN
            height = _safe_float(pf_elem.get("height"), 87.63) * CM_TO_IN
            elev = _safe_float(pf_elem.get("elevation"), 0.0) * CM_TO_IN
            angle_rad = _safe_float(pf_elem.get("angle"), 0.0)

            if _is_stair_furniture(pf_elem, props, name_attr):
                stair_id = _unique_id("stair", pf_elem.get("id", ""))
                stair_type = props.get("estisketch:stairType") or "straight"
                stair_width = _safe_float(
                    props.get("estisketch:stairWidth"), min(width, depth)
                )
                total_run = _safe_float(
                    props.get("estisketch:totalRun"), max(width, depth)
                )
                num_steps = max(2, _safe_int(props.get("estisketch:numSteps"), 14))
                tread_depth = _safe_float(
                    props.get("estisketch:treadDepth"),
                    total_run / max(1, num_steps - 1),
                )
                if "estisketch:startX" in props and "estisketch:startY" in props:
                    sx = _safe_float(props["estisketch:startX"], x)
                    sy = _safe_float(props["estisketch:startY"], y)
                else:
                    sx = x - 0.5 * total_run * math.cos(angle_rad)
                    sy = y - 0.5 * total_run * math.sin(angle_rad)

                raw_end_lv = props.get("estisketch:endLevelId", "").strip()
                end_lv_id = sh3d_level_to_level_id.get(raw_end_lv, "")
                if not end_lv_id:
                    for pos, lv in enumerate(levels):
                        if lv.id == level_id and pos + 1 < len(levels):
                            end_lv_id = levels[pos + 1].id
                            break

                riser = height / max(1, num_steps)
                stairs.append(
                    Stair(
                        identifier=stair_id,
                        layer_id=layer_id,
                        start_point=(sx, sy),
                        direction_angle=angle_rad,
                        start_level_id=level_id,
                        end_level_id=end_lv_id,
                        stair_type=stair_type,
                        width=max(12.0, stair_width),
                        total_rise=max(12.0, height),
                        riser_height=riser,
                        num_steps=num_steps,
                        tread_depth=tread_depth,
                        total_run=max(12.0, total_run),
                        opening_clearance=_safe_float(
                            props.get("estisketch:openingClearance"), 0.0
                        ),
                        landing_depth=_safe_float(
                            props.get("estisketch:landingDepth"), max(24.0, stair_width)
                        ),
                        turn_direction=props.get("estisketch:turnDirection", "left") or "left",
                        custom_name=name_attr if name_attr != "Staircase" else "",
                    )
                )
                continue

            fx_id = _unique_id("fixture", pf_elem.get("id", ""))
            symbol = _infer_fixture_symbol_type(name_attr, pf_elem.get("catalogId", ""), props)
            mount_surface = props.get("estisketch:mountSurface") or "auto"
            custom_name = props.get("estisketch:customName") or (
                name_attr if name_attr != symbol.replace("_", " ").title() else ""
            )
            fixtures.append(
                Fixture(
                    symbol_type=symbol,
                    x=x,
                    y=y,
                    width=max(4.0, width),
                    depth=max(4.0, depth),
                    height=max(2.0, height),
                    rotation=math.degrees(angle_rad) % 360.0,
                    elevation=elev,
                    mount_surface=mount_surface,
                    identifier=fx_id,
                    layer_id=layer_id,
                    custom_name=custom_name,
                )
            )

        # 7. Dimensions
        dimensions: list[Dimension] = []
        for dim_elem in root.findall("dimensionLine"):
            dim_id = _unique_id("dimension", dim_elem.get("id", ""))
            p1 = (
                _safe_float(dim_elem.get("xStart"), 0.0) * CM_TO_IN,
                _safe_float(dim_elem.get("yStart"), 0.0) * CM_TO_IN,
            )
            p2 = (
                _safe_float(dim_elem.get("xEnd"), 0.0) * CM_TO_IN,
                _safe_float(dim_elem.get("yEnd"), 0.0) * CM_TO_IN,
            )
            offset_in = _safe_float(dim_elem.get("offset"), 45.72) * CM_TO_IN
            dimensions.append(
                Dimension(
                    start=p1,
                    end=p2,
                    offset=offset_in,
                    identifier=dim_id,
                    layer_id=_layer_for_elem(dim_elem),
                )
            )

        # 8. Text Labels
        texts: list[Text] = []
        for lbl_elem in root.findall("label"):
            text_node = lbl_elem.find("text")
            content = (
                text_node.text if text_node is not None and text_node.text is not None else ""
            ).strip()
            if not content:
                content = (lbl_elem.get("text") or "").strip()
            if not content:
                continue
            txt_id = _unique_id("text", lbl_elem.get("id", ""))
            tx = _safe_float(lbl_elem.get("x"), 0.0) * CM_TO_IN
            ty = _safe_float(lbl_elem.get("y"), 0.0) * CM_TO_IN
            rot_deg = math.degrees(_safe_float(lbl_elem.get("angle"), 0.0)) % 360.0
            style_node = lbl_elem.find("textStyle")
            font_sz = 12.0
            if style_node is not None:
                font_sz = max(6.0, _safe_float(style_node.get("fontSize"), 18.0) / 1.5)
            texts.append(
                Text(
                    x=tx,
                    y=ty,
                    content=content,
                    identifier=txt_id,
                    layer_id=_layer_for_elem(lbl_elem),
                    font_size=font_sz,
                    rotation=rot_deg,
                )
            )

        # 9. Polylines
        polyline_sets: list[list[Polyline]] = []
        for pl_elem in root.findall("polyline"):
            pts = [
                (
                    _safe_float(pt.get("x"), 0.0) * CM_TO_IN,
                    _safe_float(pt.get("y"), 0.0) * CM_TO_IN,
                )
                for pt in pl_elem.findall("point")
            ]
            if len(pts) < 2:
                continue
            if pl_elem.get("closedPath", "false").lower() == "true" and len(pts) >= 3:
                pts.append(pts[0])
            dash = (pl_elem.get("dashStyle") or "SOLID").upper()
            style_name = "dashed" if any(k in dash for k in ("DASH", "DOT")) else "solid"
            color = _parse_sh3d_color(pl_elem.get("color")) or (0.0, 0.0, 0.0)
            layer_id = _layer_for_elem(pl_elem)

            chain: list[Polyline] = []
            for idx in range(len(pts) - 1):
                seg_id = _unique_id("polyline", pl_elem.get("id", "") if idx == 0 else "")
                seg = Polyline(
                    start=pts[idx],
                    end=pts[idx + 1],
                    identifier=seg_id,
                    layer_id=layer_id,
                    color=color,
                )
                seg.style = style_name
                chain.append(seg)
            polyline_sets.append(chain)

        # 10. Background Blueprint Image
        blueprints: list[BackgroundImage] = []
        bg_elem = root.find("backgroundImage")
        if bg_elem is not None:
            member = _safe_zip_member(bg_elem.get("image", ""))
            if member and member in names:
                img_bytes = read_zip_member_bounded(zf, member, running_total=running_total)
                props = _read_properties(bg_elem)
                if "estisketch:scaleX" in props:
                    sx_scale = max(1e-6, _safe_float(props["estisketch:scaleX"], 1.0))
                    sy_scale = max(1e-6, _safe_float(props.get("estisketch:scaleY"), sx_scale))
                    bp_x = _safe_float(props.get("estisketch:x"), 0.0)
                    bp_y = _safe_float(props.get("estisketch:y"), 0.0)
                else:
                    dx_px = _safe_float(bg_elem.get("scaleDistanceXEnd"), 100.0) - _safe_float(
                        bg_elem.get("scaleDistanceXStart"), 0.0
                    )
                    dy_px = _safe_float(bg_elem.get("scaleDistanceYEnd"), 0.0) - _safe_float(
                        bg_elem.get("scaleDistanceYStart"), 0.0
                    )
                    px_dist = max(1e-6, math.hypot(dx_px, dy_px))
                    real_in = _safe_float(bg_elem.get("scaleDistance"), 254.0) * CM_TO_IN
                    sx_scale = max(1e-6, real_in / px_dist)
                    sy_scale = sx_scale
                    bp_x = -_safe_float(bg_elem.get("xOrigin"), 0.0) * sx_scale
                    bp_y = -_safe_float(bg_elem.get("yOrigin"), 0.0) * sy_scale

                raw_lv = props.get("estisketch:levelId", "").strip()
                bp_id = _unique_id("blueprint", "")
                blueprints.append(
                    BackgroundImage(
                        identifier=bp_id,
                        image_path=member,
                        x=bp_x,
                        y=bp_y,
                        scale_x=sx_scale,
                        scale_y=sy_scale,
                        rotation=_safe_float(props.get("estisketch:rotation"), 0.0),
                        opacity=max(
                            0.05, min(1.0, _safe_float(props.get("estisketch:opacity"), 0.5))
                        ),
                        visible=bg_elem.get("visible", "true").lower() != "false",
                        level_id=sh3d_level_to_level_id.get(raw_lv, default_level_id),
                        name=Path(member).name,
                        image_data=img_bytes,
                    )
                )

    return {
        "levels": levels,
        "layers": layers,
        "active_level_id": default_level_id,
        "active_layer_id": default_layer_id,
        "wall_sets": wall_sets,
        "rooms": rooms,
        "doors": doors,
        "windows": windows,
        "fixtures": fixtures,
        "stairs": stairs,
        "dimensions": dimensions,
        "texts": texts,
        "polyline_sets": polyline_sets,
        "blueprints": blueprints,
        "north_angle": north_angle,
        "identifiers": identifiers,
    }


def apply_sh3d_import_to_canvas(imported: Mapping[str, object], canvas: object) -> None:
    """Reset ``canvas`` and populate all imported SH3D levels, layers, and objects."""
    reset_canvas_content(canvas)

    levels = list(imported.get("levels", []) or [])  # type: ignore[arg-type]
    layers = list(imported.get("layers", []) or [])  # type: ignore[arg-type]
    if levels:
        setattr(canvas, "levels", levels)
        setattr(
            canvas,
            "active_level_id",
            str(imported.get("active_level_id") or levels[0].id),
        )
    if layers:
        setattr(canvas, "layers", layers)
        setattr(
            canvas,
            "active_layer_id",
            str(imported.get("active_layer_id") or layers[0].id),
        )

    for attr_name in (
        "wall_sets",
        "rooms",
        "doors",
        "windows",
        "fixtures",
        "stairs",
        "dimensions",
        "texts",
        "polyline_sets",
        "blueprints",
    ):
        items = list(imported.get(attr_name, []) or [])  # type: ignore[arg-type]
        target = getattr(canvas, attr_name, None)
        if isinstance(target, list):
            target.clear()
            target.extend(items)
        else:
            setattr(canvas, attr_name, items)

    setattr(canvas, "north_angle", float(imported.get("north_angle", 0.0) or 0.0))  # type: ignore[arg-type]
    ids = list(imported.get("identifiers", []) or [])  # type: ignore[arg-type]
    existing_ids = getattr(canvas, "existing_ids", None)
    if isinstance(existing_ids, list):
        existing_ids.clear()
        existing_ids.extend(ids)
    else:
        setattr(canvas, "existing_ids", ids)

    sync_stair_holes(canvas)
