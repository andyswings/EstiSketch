import base64
import json
from pathlib import Path
from typing import Callable
import warnings
import xml.etree.ElementTree as ET
from .Canvas.stroke_utils import normalize_line_style, normalize_line_weight
from .Canvas.utils import generate_identifier
from .security_utils import parse_xml_file_safe
from .components import (
    Arc,
    BackgroundImage,
    Beam,
    Circle,
    Column,
    ColumnConstraint,
    CustomAsset,
    Dimension,
    DimensionChain,
    Door,
    Fixture,
    FloorOpening,
    Layer,
    LeaderCallout,
    Level,
    ObjectGroup,
    ParametricConstraint,
    Polyline,
    Railing,
    Room,
    Stair,
    Text,
    Wall,
    Window,
    normalize_door_panel_material,
)
from . import esk_archive
from .geometry.skids import (
    normalize_foundation_type,
    normalize_skid_direction,
    normalize_skid_size,
)
from .geometry.ceilings import (
    normalize_ceiling_pattern,
    normalize_ceiling_type,
    normalize_vault_direction,
)
from .geometry.room_holes import sync_stair_holes
from .models.building_units import (
    DEFAULT_UNIT_COLORS,
    MAX_BUILDING_UNITS,
    BuildingUnit,
)
from .roof_components import Roof, RoofEdge, RoofLine
from .viewport_state import (
    apply_canvas_viewport,
    normalize_viewport,
    read_canvas_viewport,
    reset_canvas_viewport,
)


def _save_obj_meta(elem, obj):
    """Save common object metadata (visible, locked, custom_name, comment)."""
    if "visible" not in elem.attrib:
        elem.set("visible", str(bool(getattr(obj, "visible", True))))
    if "locked" not in elem.attrib:
        elem.set("locked", str(bool(getattr(obj, "locked", False))))
    custom_name = getattr(obj, "custom_name", "") or ""
    if custom_name:
        elem.set("custom_name", custom_name)
    comment = getattr(obj, "comment", "") or ""
    if comment:
        elem.set("comment", comment)
    override_path = getattr(obj, "custom_3d_override", "") or ""
    if override_path:
        elem.set("custom_3d_override", str(override_path))
    unit_id = getattr(obj, "unit_id", "") or ""
    if unit_id:
        elem.set("unit_id", str(unit_id))
    line_weight = str(getattr(obj, "line_weight", "") or "").strip()
    if line_weight and line_weight != "by_layer":
        elem.set("line_weight", line_weight)
    line_style = str(getattr(obj, "line_style", "") or "").strip()
    if line_style and line_style != "by_layer" and "line_style" not in elem.attrib:
        elem.set("line_style", line_style)


def _load_obj_meta(elem, obj):
    """Restore common object metadata (visible, locked, custom_name, comment)."""
    if "visible" in elem.attrib:
        obj.visible = elem.get("visible", "True") == "True"
    if "locked" in elem.attrib:
        obj.locked = elem.get("locked", "False") == "True"
    obj.custom_name = elem.get("custom_name", "") or ""
    obj.comment = elem.get("comment", "") or ""
    obj.custom_3d_override = elem.get("custom_3d_override", "") or ""
    obj.unit_id = elem.get("unit_id", "") or ""
    if "line_weight" in elem.attrib:
        obj.line_weight = normalize_line_weight(elem.get("line_weight", "by_layer"))
    if "line_style" in elem.attrib:
        obj.line_style = normalize_line_style(elem.get("line_style", "by_layer"))


def _rgb_to_hex(color) -> str:
    """Serialize an optional (r, g, b) float tuple in 0..1 to '#RRGGBB', or ''."""
    if not isinstance(color, (tuple, list)) or len(color) < 3:
        return ""
    r = max(0, min(255, round(float(color[0]) * 255.0)))
    g = max(0, min(255, round(float(color[1]) * 255.0)))
    b = max(0, min(255, round(float(color[2]) * 255.0)))
    return f"#{r:02x}{g:02x}{b:02x}"


def _hex_to_rgb(text: str):
    """Parse '#RRGGBB' into an (r, g, b) float tuple in 0..1, or None."""
    s = (text or "").strip().lstrip("#")
    if len(s) != 6:
        return None
    try:
        r = int(s[0:2], 16) / 255.0
        g = int(s[2:4], 16) / 255.0
        b = int(s[4:6], 16) / 255.0
        return (r, g, b)
    except ValueError:
        return None


def _format_silhouette_2d(points) -> str:
    return ";".join(f"{float(pt[0]):.4f},{float(pt[1]):.4f}" for pt in points)


def _parse_silhouette_2d(raw: str) -> list[tuple[float, float]]:
    pts: list[tuple[float, float]] = []
    for chunk in (raw or "").split(";"):
        chunk = chunk.strip()
        if not chunk or "," not in chunk:
            continue
        x_s, y_s = chunk.split(",", 1)
        try:
            pts.append((float(x_s), float(y_s)))
        except ValueError:
            continue
    return pts


def build_project_xml_tree(
    canvas,
    window_width: int,
    window_height: int,
    embed_blueprints_inline: bool = True,
) -> tuple[ET.Element, dict[str, bytes], dict[str, bytes]]:
    """Build the canonical EstiSketch XML tree plus binary blueprint & `.glb` asset payloads."""
    blueprint_files: dict[str, bytes] = {}
    asset_files: dict[str, bytes] = {}
    # Create the XML root with window dimensions.
    root = ET.Element(
        "Project",
        window_width=str(window_width),
        window_height=str(window_height))

    # Save Levels
    levels_elem = ET.SubElement(root, "Levels")
    for level in getattr(canvas, 'levels', []):
        level_elem = ET.SubElement(levels_elem, "Level")
        level_elem.set("id", level.id)
        level_elem.set("name", level.name)
        level_elem.set("elevation", str(level.elevation))
        level_elem.set("height", str(level.height))
        level_elem.set("floor_thickness", str(getattr(level, "floor_thickness", 10.0)))

    # Save multi-family building units (omitted entirely for single-family projects)
    building_units = list(getattr(canvas, "building_units", []) or [])
    if building_units:
        units_elem = ET.SubElement(root, "BuildingUnits")
        for unit in building_units:
            unit_elem = ET.SubElement(units_elem, "BuildingUnit")
            unit_elem.set("id", unit.id)
            unit_elem.set("name", unit.name)
            unit_elem.set("color", _rgb_to_hex(unit.color))
            if getattr(unit, "linked_source_id", ""):
                unit_elem.set("linked_source_id", str(unit.linked_source_id))
            if getattr(unit, "mirror_axis", ""):
                unit_elem.set("mirror_axis", str(unit.mirror_axis))
                unit_elem.set("mirror_coord", str(float(getattr(unit, "mirror_coord", 0.0))))
            if getattr(unit, "linked", False):
                unit_elem.set("linked", "True")

    if getattr(canvas, "show_unit_overlay", False):
        root.set("show_unit_overlay", "True")

    # Save active level ID
    active_level_id = getattr(canvas, 'active_level_id', '')
    root.set("active_level_id", active_level_id)
    root.set("cut_lower_ceiling_under_stairs",
             str(bool(getattr(canvas, 'cut_lower_ceiling_under_stairs', False))))
    root.set("north_angle", str(float(getattr(canvas, 'north_angle', 0.0))))
    if getattr(canvas, 'ghost_level_id', None):
        root.set("ghost_level_id", str(canvas.ghost_level_id))
    root.set("ghost_opacity", str(float(getattr(canvas, 'ghost_opacity', 0.25))))

    # Save layers
    layers_elem = ET.SubElement(root, "Layers")
    for layer in getattr(canvas, 'layers', []):
        layer_elem = ET.SubElement(layers_elem, "Layer")
        layer_elem.set("id", layer.id)
        layer_elem.set("name", layer.name)
        layer_elem.set("visible", str(layer.visible))
        layer_elem.set("locked", str(layer.locked))
        layer_elem.set("opacity", str(layer.opacity))
        layer_elem.set("level_id", getattr(layer, "level_id", ""))
        l_color_hex = _rgb_to_hex(getattr(layer, "color", None))
        if l_color_hex:
            layer_elem.set("color", l_color_hex)
        layer_elem.set(
            "line_weight",
            normalize_line_weight(getattr(layer, "line_weight", "default"), allow_by_layer=False),
        )
        layer_elem.set(
            "line_style",
            normalize_line_style(getattr(layer, "line_style", "solid"), allow_by_layer=False),
        )

    # Save active layer ID
    active_layer_id = getattr(canvas, 'active_layer_id', '')
    root.set("active_layer_id", active_layer_id)

    # Save 2D canvas viewport (zoom and pan offset in screen pixels)
    viewport = read_canvas_viewport(canvas)
    if viewport is not None:
        root.set("canvas_zoom", f"{viewport.zoom:.6f}")
        root.set("canvas_offset_x", f"{viewport.offset_x:.4f}")
        root.set("canvas_offset_y", f"{viewport.offset_y:.4f}")

    # Save wall sets (each wall in a wall set includes all construction
    # details)
    walls_elem = ET.SubElement(root, "WallSets")
    # Build mappings of wall objects (identity and identifier) to (set_index, wall_index).
    wall_mapping: dict[int, tuple[int, int]] = {}
    wall_id_mapping: dict[str, tuple[int, int]] = {}
    for set_index, wall_set in enumerate(canvas.wall_sets):
        ws_elem = ET.SubElement(walls_elem, "WallSet")
        for wall_index, wall in enumerate(wall_set):
            wall_mapping[id(wall)] = (set_index, wall_index)
            wall_id = getattr(wall, "identifier", "")
            if wall_id:
                wall_id_mapping[wall_id] = (set_index, wall_index)
            wall_elem = ET.SubElement(ws_elem, "Wall")
            wall_elem.set("identifier", getattr(wall, "identifier", ""))
            _save_obj_meta(wall_elem, wall)
            ET.SubElement(wall_elem, "Identifier").text = getattr(
                wall, "identifier", ""
            )
            # Save coordinates and dimensions.
            ET.SubElement(
                wall_elem, "Start", x=str(
                    wall.start[0]), y=str(
                    wall.start[1]))
            ET.SubElement(
                wall_elem, "End", x=str(
                    wall.end[0]), y=str(
                    wall.end[1]))
            ET.SubElement(wall_elem, "Width").text = str(wall.width)
            ET.SubElement(wall_elem, "Height").text = str(wall.height)
            ET.SubElement(wall_elem, "HeightAtEnd").text = str(getattr(wall, 'height_at_end', wall.height))
            ET.SubElement(
                wall_elem,
                "ExteriorWall").text = str(
                wall.exterior_wall)
            ET.SubElement(
                wall_elem,
                "LayerId").text = getattr(
                wall,
                'layer_id',
                '')
            # Save additional construction properties.
            ET.SubElement(wall_elem, "Material").text = wall.material
            ET.SubElement(
                wall_elem,
                "InteriorFinish").text = wall.interior_finish
            ET.SubElement(
                wall_elem,
                "ExteriorFinish").text = wall.exterior_finish
            ET.SubElement(
                wall_elem,
                "LeftFinish").text = getattr(wall, "left_finish", "Drywall")
            ET.SubElement(
                wall_elem,
                "RightFinish").text = getattr(wall, "right_finish", "Drywall")
            ET.SubElement(
                wall_elem,
                "LeftColor").text = _rgb_to_hex(getattr(wall, "left_color", None))
            ET.SubElement(
                wall_elem,
                "RightColor").text = _rgb_to_hex(getattr(wall, "right_color", None))
            ET.SubElement(
                wall_elem,
                "LeftBaseboard").text = str(bool(getattr(wall, "left_baseboard", False)))
            ET.SubElement(
                wall_elem,
                "RightBaseboard").text = str(bool(getattr(wall, "right_baseboard", False)))
            ET.SubElement(
                wall_elem,
                "BaseboardProfile").text = str(getattr(wall, "baseboard_profile", "colonial"))
            ET.SubElement(
                wall_elem,
                "LeftCrown").text = str(getattr(wall, "left_crown", "none"))
            ET.SubElement(
                wall_elem,
                "RightCrown").text = str(getattr(wall, "right_crown", "none"))
            ET.SubElement(
                wall_elem,
                "LeftChairRail").text = str(getattr(wall, "left_chair_rail", "none"))
            ET.SubElement(
                wall_elem,
                "RightChairRail").text = str(getattr(wall, "right_chair_rail", "none"))
            ET.SubElement(
                wall_elem,
                "TrimColor").text = _rgb_to_hex(getattr(wall, "trim_color", None))
            ET.SubElement(
                wall_elem,
                "LeftTilePattern").text = str(getattr(wall, "left_tile_pattern", "none"))
            ET.SubElement(
                wall_elem,
                "RightTilePattern").text = str(getattr(wall, "right_tile_pattern", "none"))
            ET.SubElement(
                wall_elem,
                "LeftTileZone").text = str(getattr(wall, "left_tile_zone", "full"))
            ET.SubElement(
                wall_elem,
                "RightTileZone").text = str(getattr(wall, "right_tile_zone", "full"))
            ET.SubElement(
                wall_elem,
                "LeftTileScale").text = str(float(getattr(wall, "left_tile_scale", 1.0)))
            ET.SubElement(
                wall_elem,
                "RightTileScale").text = str(float(getattr(wall, "right_tile_scale", 1.0)))
            ET.SubElement(
                wall_elem,
                "LeftTileColor").text = _rgb_to_hex(getattr(wall, "left_tile_color", None))
            ET.SubElement(
                wall_elem,
                "RightTileColor").text = _rgb_to_hex(getattr(wall, "right_tile_color", None))
            ET.SubElement(
                wall_elem,
                "StudSpacing").text = str(
                wall.stud_spacing)
            ET.SubElement(
                wall_elem,
                "InsulationType").text = wall.insulation_type
            ET.SubElement(wall_elem, "FireRating").text = wall.fire_rating

            # Save footer properties
            ET.SubElement(wall_elem, "Footer").text = str(wall.footer)
            ET.SubElement(wall_elem, "FooterLeftOffset").text = str(wall.footer_left_offset)
            ET.SubElement(wall_elem, "FooterRightOffset").text = str(wall.footer_right_offset)
            ET.SubElement(wall_elem, "FooterDepth").text = str(wall.footer_depth)
            ET.SubElement(wall_elem, "Symbolic").text = str(getattr(wall, 'symbolic', False))

            # Save curved wall geometry
            is_curved = bool(getattr(wall, 'is_curved', False))
            ET.SubElement(wall_elem, "IsCurved").text = str(is_curved)
            arc_center = getattr(wall, 'arc_center', None)
            arc_radius = getattr(wall, 'arc_radius', None)
            if is_curved and arc_center is not None:
                ET.SubElement(
                    wall_elem,
                    "ArcCenter",
                    x=str(arc_center[0]),
                    y=str(arc_center[1]),
                )
            if is_curved and arc_radius is not None:
                ET.SubElement(wall_elem, "ArcRadius").text = str(arc_radius)

    # Save rooms along with their vertex points and other properties.
    rooms_elem = ET.SubElement(root, "Rooms")
    for room in canvas.rooms:
        room_elem = ET.SubElement(rooms_elem, "Room")
        room_elem.set("identifier", getattr(room, "identifier", ""))
        _save_obj_meta(room_elem, room)
        ET.SubElement(room_elem, "Identifier").text = getattr(
            room, "identifier", ""
        )
        points_elem = ET.SubElement(room_elem, "Points")
        for pt in room.points:
            ET.SubElement(points_elem, "Point", x=str(pt[0]), y=str(pt[1]))
        ET.SubElement(room_elem, "Height").text = str(room.height)
        ET.SubElement(room_elem, "CeilingType").text = (
            getattr(room, "ceiling_type", "flat") or "flat"
        )
        ET.SubElement(room_elem, "CeilingDrop").text = str(
            float(getattr(room, "ceiling_drop", 12.0))
        )
        ET.SubElement(room_elem, "VaultPitch").text = str(
            float(getattr(room, "vault_pitch", 4.0))
        )
        ET.SubElement(room_elem, "VaultDirection").text = (
            getattr(room, "vault_direction", "auto") or "auto"
        )
        ET.SubElement(room_elem, "VaultFlatPeak").text = str(
            float(getattr(room, "vault_flat_peak", 0.0))
        )
        ET.SubElement(room_elem, "TrayBorderWidth").text = str(
            float(getattr(room, "tray_border_width", 24.0))
        )
        ET.SubElement(room_elem, "CeilingPattern").text = normalize_ceiling_pattern(
            getattr(room, "ceiling_pattern", "none")
        )
        ET.SubElement(room_elem, "CeilingPatternRotation").text = str(
            float(getattr(room, "ceiling_pattern_rotation", 0.0))
        )
        ET.SubElement(room_elem, "CeilingPatternScale").text = str(
            float(getattr(room, "ceiling_pattern_scale", 1.0))
        )
        ceil_color = getattr(room, "ceiling_color", None)
        if isinstance(ceil_color, (tuple, list)) and len(ceil_color) >= 3:
            ET.SubElement(room_elem, "CeilingColor").text = (
                f"{float(ceil_color[0])},{float(ceil_color[1])},{float(ceil_color[2])}"
            )
        ET.SubElement(room_elem, "FloorType").text = room.floor_type
        ET.SubElement(room_elem, "FloorPattern").text = getattr(room, "floor_pattern", "none")
        ET.SubElement(room_elem, "PatternRotation").text = str(float(getattr(room, "pattern_rotation", 0.0)))
        ET.SubElement(room_elem, "PatternScale").text = str(float(getattr(room, "pattern_scale", 1.0)))
        ET.SubElement(room_elem, "WallFinish").text = room.wall_finish
        ET.SubElement(room_elem, "RoomType").text = room.room_type
        ET.SubElement(room_elem, "Name").text = room.name
        ET.SubElement(room_elem, "RoomNumber").text = str(
            getattr(room, "room_number", "") or ""
        )
        ET.SubElement(room_elem, "ShowTag").text = str(
            bool(getattr(room, "show_tag", True))
        )
        ET.SubElement(room_elem, "ShowArea").text = str(
            bool(getattr(room, "show_area", True))
        )
        ET.SubElement(room_elem, "ShowPerimeter").text = str(
            bool(getattr(room, "show_perimeter", False))
        )
        ET.SubElement(
            room_elem,
            "LayerId").text = getattr(
            room,
            'layer_id',
            '')

        # Save foundation properties (slab / skids / none)
        ET.SubElement(room_elem, "IsSlab").text = str(getattr(room, 'is_slab', False))
        ET.SubElement(
            room_elem, "FoundationType"
        ).text = normalize_foundation_type(
            getattr(room, "foundation_type", None),
            is_slab=bool(getattr(room, "is_slab", False)),
        )
        ET.SubElement(room_elem, "SlabThickness").text = str(getattr(room, 'slab_thickness', 4.0))
        ET.SubElement(room_elem, "SlabReinforcement").text = getattr(room, 'slab_reinforcement', 'wire_mesh')
        ET.SubElement(room_elem, "SlabEdgeType").text = getattr(room, 'slab_edge_type', 'thickened')
        ET.SubElement(
            room_elem, "SkidSize"
        ).text = normalize_skid_size(getattr(room, "skid_size", "4x6"))
        ET.SubElement(
            room_elem, "SkidSpacing"
        ).text = str(float(getattr(room, "skid_spacing", 48.0) or 48.0))
        ET.SubElement(
            room_elem, "SkidDirection"
        ).text = normalize_skid_direction(getattr(room, "skid_direction", "auto"))

        # Save holes: only the link to the source object. Points are derived
        # and recomputed on load.
        holes_elem = ET.SubElement(room_elem, "Holes")
        for hole in getattr(room, 'holes', []):
            h_elem = ET.SubElement(holes_elem, "Hole")
            h_elem.set("source_id", hole.source_id)
            h_elem.set("ceiling_only", str(hole.ceiling_only))

    # Save manual FloorOpenings
    floor_openings_elem = ET.SubElement(root, "FloorOpenings")
    for fo in getattr(canvas, "floor_openings", []):
        fo_elem = ET.SubElement(floor_openings_elem, "FloorOpening")
        fo_elem.set("identifier", getattr(fo, "identifier", ""))
        _save_obj_meta(fo_elem, fo)
        fo_elem.set("opening_type", getattr(fo, "opening_type", "opening") or "opening")
        fo_elem.set("label", getattr(fo, "label", "") or "")
        fo_elem.set("ceiling_only", str(bool(getattr(fo, "ceiling_only", False))))
        fo_elem.set("show_cross", str(bool(getattr(fo, "show_cross", True))))
        fo_elem.set("show_label", str(bool(getattr(fo, "show_label", True))))
        fo_elem.set("has_railing", str(bool(getattr(fo, "has_railing", False))))
        fo_elem.set("rail_height", str(float(getattr(fo, "rail_height", 36.0) or 36.0)))
        fo_elem.set("layer_id", getattr(fo, "layer_id", "") or "")
        pts_elem = ET.SubElement(fo_elem, "Points")
        for pt in getattr(fo, "points", []):
            ET.SubElement(pts_elem, "Point", x=str(pt[0]), y=str(pt[1]))

    # Save Fixtures, Cabinetry & Appliances
    fixtures_elem = ET.SubElement(root, "Fixtures")
    for fx in getattr(canvas, "fixtures", []):
        fx_elem = ET.SubElement(fixtures_elem, "Fixture")
        fx_elem.set("identifier", getattr(fx, "identifier", ""))
        _save_obj_meta(fx_elem, fx)
        fx_elem.set("symbol_type", getattr(fx, "symbol_type", "base_cabinet"))
        fx_elem.set("category", getattr(fx, "category", ""))
        fx_elem.set("x", str(float(getattr(fx, "x", 0.0))))
        fx_elem.set("y", str(float(getattr(fx, "y", 0.0))))
        fx_elem.set("width", str(float(getattr(fx, "width", 24.0))))
        fx_elem.set("depth", str(float(getattr(fx, "depth", 24.0))))
        fx_elem.set("height", str(float(getattr(fx, "height", 34.5))))
        fx_elem.set("rotation", str(float(getattr(fx, "rotation", 0.0))))
        fx_elem.set("elevation", str(float(getattr(fx, "elevation", 0.0))))
        fx_elem.set("mount_surface", getattr(fx, "mount_surface", "auto"))
        fx_elem.set("base_elevation", str(float(getattr(fx, "base_elevation", 0.0))))
        fx_elem.set("has_countertop", str(bool(getattr(fx, "has_countertop", False))))
        fx_elem.set("countertop_overhang", str(float(getattr(fx, "countertop_overhang", 0.0))))
        fx_elem.set("countertop_thickness", str(float(getattr(fx, "countertop_thickness", 1.5))))
        fx_elem.set("countertop_material", getattr(fx, "countertop_material", "quartz"))
        fx_elem.set("has_backsplash", str(bool(getattr(fx, "has_backsplash", True))))
        fx_elem.set("door_swing", getattr(fx, "door_swing", "left"))
        fx_elem.set("layer_id", getattr(fx, "layer_id", "") or "")
        fill_hex = _rgb_to_hex(getattr(fx, "fill_color", None))
        if fill_hex:
            fx_elem.set("fill_color", fill_hex)
        ct_hex = _rgb_to_hex(getattr(fx, "countertop_color", None))
        if ct_hex:
            fx_elem.set("countertop_color", ct_hex)
        mat_ov = getattr(fx, "material_overrides", None)
        if isinstance(mat_ov, dict) and mat_ov:
            fx_elem.set("material_overrides_json", json.dumps(mat_ov, sort_keys=True))
        custom_glb = str(getattr(fx, "custom_glb_path", "") or "").strip()
        if custom_glb:
            fx_elem.set("custom_glb_path", custom_glb)
        raw_shower_specs = getattr(fx, "shower_specs", None)
        if getattr(fx, "symbol_type", "") == "custom_tile_shower" or (
            isinstance(raw_shower_specs, dict) and raw_shower_specs
        ):
            from .fixtures_catalog import normalize_shower_specs

            fx_elem.set(
                "shower_specs_json",
                json.dumps(normalize_shower_specs(raw_shower_specs), sort_keys=True),
            )

    # Save Columns / Posts & Symmetry Constraints
    columns_elem = ET.SubElement(root, "Columns")
    for col in getattr(canvas, "columns", []):
        col_elem = ET.SubElement(columns_elem, "Column")
        col_elem.set("identifier", getattr(col, "identifier", ""))
        _save_obj_meta(col_elem, col)
        col_elem.set("x", str(float(getattr(col, "x", 0.0))))
        col_elem.set("y", str(float(getattr(col, "y", 0.0))))
        col_elem.set("shape", getattr(col, "shape", "square"))
        col_elem.set("width", str(float(getattr(col, "width", 5.5))))
        col_elem.set("depth", str(float(getattr(col, "depth", 5.5))))
        col_elem.set("height", str(float(getattr(col, "height", 96.0))))
        col_elem.set("base_elevation", str(float(getattr(col, "base_elevation", 0.0))))
        col_elem.set("rotation", str(float(getattr(col, "rotation", 0.0))))
        col_elem.set("material", getattr(col, "material", "wood"))
        col_elem.set("has_base_trim", str(bool(getattr(col, "has_base_trim", False))))
        col_elem.set("has_capital", str(bool(getattr(col, "has_capital", False))))
        col_elem.set("fit_to_roof", str(bool(getattr(col, "fit_to_roof", True))))
        col_elem.set("layer_id", getattr(col, "layer_id", "") or "")
        col_hex = _rgb_to_hex(getattr(col, "color", None))
        if col_hex:
            col_elem.set("color", col_hex)

    constraints_elem = ET.SubElement(root, "ColumnConstraints")
    for cc in getattr(canvas, "column_constraints", []):
        cc_elem = ET.SubElement(constraints_elem, "ColumnConstraint")
        cc_elem.set("identifier", getattr(cc, "identifier", ""))
        cc_elem.set("constraint_type", getattr(cc, "constraint_type", "center_on_door"))
        cc_elem.set("anchor_id", getattr(cc, "anchor_id", ""))
        cc_elem.set("column_a_id", getattr(cc, "column_a_id", ""))
        cc_elem.set("column_b_id", getattr(cc, "column_b_id", ""))
        cc_elem.set("along_offset", str(float(getattr(cc, "along_offset", 24.0))))
        cc_elem.set("perp_offset", str(float(getattr(cc, "perp_offset", 0.0))))

    p_constraints_elem = ET.SubElement(root, "ParametricConstraints")
    for pc in getattr(canvas, "parametric_constraints", []):
        pc_elem = ET.SubElement(p_constraints_elem, "ParametricConstraint")
        pc_elem.set("identifier", str(getattr(pc, "identifier", "")))
        pc_elem.set("rule_type", str(getattr(pc, "rule_type", "align_x")))
        pc_elem.set("target_ids", ",".join(str(t) for t in getattr(pc, "target_ids", ())))
        pc_elem.set("value_in", str(float(getattr(pc, "value_in", 0.0))))
        pc_elem.set("label", str(getattr(pc, "label", "")))
        pc_elem.set("enabled", str(bool(getattr(pc, "enabled", True))))

    # Save Beams
    beams_elem = ET.SubElement(root, "Beams")
    for beam in getattr(canvas, "beams", []):
        b_elem = ET.SubElement(beams_elem, "Beam")
        b_elem.set("identifier", getattr(beam, "identifier", ""))
        _save_obj_meta(b_elem, beam)
        b_elem.set("start_x", str(float(beam.start[0])))
        b_elem.set("start_y", str(float(beam.start[1])))
        b_elem.set("end_x", str(float(beam.end[0])))
        b_elem.set("end_y", str(float(beam.end[1])))
        b_elem.set("width", str(float(getattr(beam, "width", 5.5))))
        b_elem.set("depth", str(float(getattr(beam, "depth", 11.25))))
        b_elem.set("elevation", str(float(getattr(beam, "elevation", 84.75))))
        b_elem.set("beam_type", getattr(beam, "beam_type", "load_bearing"))
        b_elem.set("material", getattr(beam, "material", "wood"))
        b_elem.set("profile", getattr(beam, "profile", "rectangular"))
        b_elem.set("cantilever_start", str(float(getattr(beam, "cantilever_start", 0.0))))
        b_elem.set("cantilever_end", str(float(getattr(beam, "cantilever_end", 0.0))))
        b_elem.set("show_label", str(bool(getattr(beam, "show_label", True))))
        b_elem.set("layer_id", getattr(beam, "layer_id", "") or "")
        beam_hex = _rgb_to_hex(getattr(beam, "color", None))
        if beam_hex:
            b_elem.set("color", beam_hex)

    # Save Railings / Guardrails
    railings_elem = ET.SubElement(root, "Railings")
    for rail in getattr(canvas, "railings", []):
        r_elem = ET.SubElement(railings_elem, "Railing")
        r_elem.set("identifier", getattr(rail, "identifier", ""))
        _save_obj_meta(r_elem, rail)
        r_elem.set("start_x", str(float(rail.start[0])))
        r_elem.set("start_y", str(float(rail.start[1])))
        r_elem.set("end_x", str(float(rail.end[0])))
        r_elem.set("end_y", str(float(rail.end[1])))
        r_elem.set("height", str(float(getattr(rail, "height", 36.0))))
        r_elem.set("elevation", str(float(getattr(rail, "elevation", 0.0))))
        r_elem.set("rail_width", str(float(getattr(rail, "rail_width", 3.5))))
        r_elem.set("post_size", str(float(getattr(rail, "post_size", 3.5))))
        r_elem.set("post_spacing", str(float(getattr(rail, "post_spacing", 72.0))))
        r_elem.set("baluster_spacing", str(float(getattr(rail, "baluster_spacing", 4.0))))
        r_elem.set("bottom_clearance", str(float(getattr(rail, "bottom_clearance", 3.5))))
        r_elem.set("style", getattr(rail, "style", "baluster"))
        r_elem.set("material", getattr(rail, "material", "wood"))
        r_elem.set(
            "include_start_post", str(bool(getattr(rail, "include_start_post", True)))
        )
        r_elem.set("include_end_post", str(bool(getattr(rail, "include_end_post", True))))
        r_elem.set("show_label", str(bool(getattr(rail, "show_label", False))))
        r_elem.set("layer_id", getattr(rail, "layer_id", "") or "")
        rail_hex = _rgb_to_hex(getattr(rail, "color", None))
        if rail_hex:
            r_elem.set("color", rail_hex)

    # Save doors. In addition to their properties and attachment ratio, also
    # save a wall reference.
    doors_elem = ET.SubElement(root, "Doors")
    for attached_wall, door, ratio in canvas.doors:
        door_elem = ET.SubElement(doors_elem, "Door")
        door_elem.set("identifier", getattr(door, "identifier", ""))
        _save_obj_meta(door_elem, door)
        ET.SubElement(door_elem, "Identifier").text = getattr(
            door, "identifier", ""
        )
        ET.SubElement(door_elem, "DoorType").text = door.door_type
        ET.SubElement(door_elem, "Width").text = str(door.width)
        ET.SubElement(door_elem, "Height").text = str(door.height)
        ET.SubElement(door_elem, "Swing").text = door.swing
        ET.SubElement(door_elem, "Orientation").text = door.orientation
        ET.SubElement(
            door_elem, "CasingProfile"
        ).text = str(getattr(door, "casing_profile", "standard") or "standard")
        ET.SubElement(
            door_elem, "CasingColor"
        ).text = _rgb_to_hex(getattr(door, "casing_color", None))
        ET.SubElement(
            door_elem, "PanelMaterial"
        ).text = normalize_door_panel_material(getattr(door, "panel_material", "T-111"))
        ET.SubElement(door_elem, "AttachedToWallRatio").text = str(ratio)
        ET.SubElement(
            door_elem,
            "LayerId").text = getattr(
            door,
            'layer_id',
            '')
        # Save the wall reference (fall back to identifier if wall object was cloned).
        wall_ref_elem = ET.SubElement(door_elem, "WallReference")
        ref = None
        if attached_wall is not None:
            ref = wall_mapping.get(id(attached_wall))
            attached_wid = getattr(attached_wall, "identifier", "")
            if ref is None and attached_wid:
                ref = wall_id_mapping.get(attached_wid)
            if attached_wid:
                wall_ref_elem.set("wall_id", attached_wid)
        if ref is not None:
            wall_ref_elem.set("set_index", str(ref[0]))
            wall_ref_elem.set("wall_index", str(ref[1]))
        else:
            wall_ref_elem.set("set_index", "-1")
            wall_ref_elem.set("wall_index", "-1")

    # Save windows in a similar fashion.
    windows_elem = ET.SubElement(root, "Windows")
    for attached_wall, window_obj, ratio in canvas.windows:
        win_elem = ET.SubElement(windows_elem, "Window")
        win_elem.set("identifier", getattr(window_obj, "identifier", ""))
        _save_obj_meta(win_elem, window_obj)
        ET.SubElement(win_elem, "Identifier").text = getattr(
            window_obj, "identifier", ""
        )
        ET.SubElement(win_elem, "Width").text = str(window_obj.width)
        ET.SubElement(win_elem, "Height").text = str(window_obj.height)
        ET.SubElement(win_elem, "WindowType").text = window_obj.window_type
        ET.SubElement(
            win_elem, "CasingProfile"
        ).text = str(getattr(window_obj, "casing_profile", "standard") or "standard")
        ET.SubElement(
            win_elem, "CasingColor"
        ).text = _rgb_to_hex(getattr(window_obj, "casing_color", None))
        ET.SubElement(win_elem, "AttachedToWallRatio").text = str(ratio)
        ET.SubElement(
            win_elem,
            "LayerId").text = getattr(
            window_obj,
            'layer_id',
            '')
        # Save the wall reference (fall back to identifier if wall object was cloned).
        wall_ref_elem = ET.SubElement(win_elem, "WallReference")
        ref = None
        if attached_wall is not None:
            ref = wall_mapping.get(id(attached_wall))
            attached_wid = getattr(attached_wall, "identifier", "")
            if ref is None and attached_wid:
                ref = wall_id_mapping.get(attached_wid)
            if attached_wid:
                wall_ref_elem.set("wall_id", attached_wid)
        if ref is not None:
            wall_ref_elem.set("set_index", str(ref[0]))
            wall_ref_elem.set("wall_index", str(ref[1]))
        else:
            wall_ref_elem.set("set_index", "-1")
            wall_ref_elem.set("wall_index", "-1")

    # Save texts
    texts_elem = ET.SubElement(root, "Texts")
    for text in canvas.texts:
        t_elem = ET.SubElement(texts_elem, "Text")
        t_elem.set("x", str(text.x))
        t_elem.set("y", str(text.y))
        t_elem.set("width", str(text.width))
        t_elem.set("height", str(text.height))
        t_elem.set("content", text.content)
        t_elem.set("font_size", str(text.font_size))
        t_elem.set("font_family", text.font_family)
        t_elem.set("bold", str(text.bold))
        t_elem.set("italic", str(text.italic))
        t_elem.set("underline", str(text.underline))
        t_elem.set("identifier", text.identifier)
        t_elem.set("layer_id", getattr(text, 'layer_id', ''))
        t_elem.set("rotation", str(getattr(text, 'rotation', 0.0)))
        t_elem.set("style_id", str(getattr(text, 'style_id', '') or ''))
        t_color = getattr(text, 'color', (0.0, 0.0, 0.0))
        t_elem.set("color_r", str(t_color[0]))
        t_elem.set("color_g", str(t_color[1]))
        t_elem.set("color_b", str(t_color[2]))
        _save_obj_meta(t_elem, text)

    # Save dimensions
    dimensions_elem = ET.SubElement(root, "Dimensions")
    for dimension in canvas.dimensions:
        d_elem = ET.SubElement(dimensions_elem, "Dimension")
        d_elem.set("start_x", str(dimension.start[0]))
        d_elem.set("start_y", str(dimension.start[1]))
        d_elem.set("end_x", str(dimension.end[0]))
        d_elem.set("end_y", str(dimension.end[1]))
        d_elem.set("offset", str(dimension.offset))
        d_elem.set("identifier", dimension.identifier)
        d_elem.set("layer_id", getattr(dimension, 'layer_id', ''))
        d_elem.set("text_size", str(dimension.text_size))
        d_elem.set("show_arrows", str(dimension.show_arrows))
        d_elem.set("line_style", dimension.line_style)
        color = getattr(dimension, 'color', (0.0, 0.0, 0.0))
        d_elem.set("color_r", str(color[0]))
        d_elem.set("color_g", str(color[1]))
        d_elem.set("color_b", str(color[2]))
        d_elem.set("dimension_type", str(getattr(dimension, 'dimension_type', 'linear') or 'linear'))
        d_elem.set("associative", str(bool(getattr(dimension, 'associative', False))))
        d_elem.set("target_type", str(getattr(dimension, 'target_type', '') or ''))
        d_elem.set("target_id", str(getattr(dimension, 'target_id', '') or ''))
        d_elem.set("target_side", str(int(getattr(dimension, 'target_side', 0) or 0)))
        d_elem.set("radius", str(float(getattr(dimension, 'radius', 0.0) or 0.0)))
        _save_obj_meta(d_elem, dimension)

    # Save Dimension Chains
    dim_chains_elem = ET.SubElement(root, "DimensionChains")
    for chain in getattr(canvas, 'dimension_chains', []):
        c_elem = ET.SubElement(dim_chains_elem, "DimensionChain")
        c_elem.set("identifier", chain.identifier)
        c_elem.set("offset", str(chain.offset))
        c_elem.set("summary_dimension", str(chain.summary_dimension))
        c_elem.set("summary_offset", str(chain.summary_offset))
        c_elem.set("layer_id", getattr(chain, 'layer_id', ''))
        c_elem.set("visible", str(chain.visible))
        c_elem.set("locked", str(chain.locked))
        c_elem.set("text_size", str(chain.text_size))
        c_elem.set("show_arrows", str(chain.show_arrows))
        c_elem.set("arrow_style", chain.arrow_style)
        c_elem.set("line_style", chain.line_style)
        color = getattr(chain, 'color', (0.0, 0.0, 0.0))
        c_elem.set("color_r", str(color[0]))
        c_elem.set("color_g", str(color[1]))
        c_elem.set("color_b", str(color[2]))
        c_elem.set("witness_gap", str(chain.witness_gap))
        c_elem.set("witness_overhang", str(chain.witness_overhang))
        _save_obj_meta(c_elem, chain)
        for pt in chain.points:
            p_elem = ET.SubElement(c_elem, "Point")
            p_elem.set("x", str(pt[0]))
            p_elem.set("y", str(pt[1]))

    # Save Leader Callouts
    leaders_elem = ET.SubElement(root, "LeaderCallouts")
    for callout in getattr(canvas, 'leader_callouts', []):
        l_elem = ET.SubElement(leaders_elem, "LeaderCallout")
        l_elem.set("identifier", callout.identifier)
        l_elem.set("tip_x", str(callout.tip[0]))
        l_elem.set("tip_y", str(callout.tip[1]))
        l_elem.set("elbow_x", str(callout.elbow[0]))
        l_elem.set("elbow_y", str(callout.elbow[1]))
        l_elem.set("shoulder_x", str(callout.shoulder[0]))
        l_elem.set("shoulder_y", str(callout.shoulder[1]))
        l_elem.set("text", callout.text)
        l_elem.set("layer_id", getattr(callout, 'layer_id', ''))
        l_elem.set("visible", str(callout.visible))
        l_elem.set("locked", str(callout.locked))
        l_elem.set("text_size", str(callout.text_size))
        color = getattr(callout, 'color', (0.0, 0.0, 0.0))
        l_elem.set("color_r", str(color[0]))
        l_elem.set("color_g", str(color[1]))
        l_elem.set("color_b", str(color[2]))
        l_elem.set("box_border", str(callout.box_border))
        l_elem.set("arrow_type", callout.arrow_type)
        l_elem.set("line_style", callout.line_style)
        _save_obj_meta(l_elem, callout)


    # Save Polylines
    # Canvas stores polylines as list-of-lists (sets of connected segments)
    # We will flatten this for XML or keep structure? Keeping structure is better
    # Structure: <PolylineSets><PolylineSet><Polyline .../><Polyline .../></PolylineSet></PolylineSets>
    polyline_sets_elem = ET.SubElement(root, "PolylineSets")
    for poly_set in canvas.polyline_sets:
        set_elem = ET.SubElement(polyline_sets_elem, "PolylineSet")
        for pl in poly_set:
            pl_elem = ET.SubElement(set_elem, "Polyline")
            pl_elem.set("start_x", str(pl.start[0]))
            pl_elem.set("start_y", str(pl.start[1]))
            pl_elem.set("end_x", str(pl.end[0]))
            pl_elem.set("end_y", str(pl.end[1]))
            pl_elem.set("identifier", pl.identifier)
            pl_elem.set("layer_id", getattr(pl, 'layer_id', ''))
            pl_elem.set("style", pl.style)
            color = getattr(pl, 'color', (0.0, 0.0, 0.0))
            pl_elem.set("color_r", str(color[0]))
            pl_elem.set("color_g", str(color[1]))
            pl_elem.set("color_b", str(color[2]))
            _save_obj_meta(pl_elem, pl)

    # Save Circles
    circles_elem = ET.SubElement(root, "Circles")
    for circle in getattr(canvas, 'circles', []):
        c_elem = ET.SubElement(circles_elem, "Circle")
        c_elem.set("center_x", str(circle.center[0]))
        c_elem.set("center_y", str(circle.center[1]))
        c_elem.set("radius", str(circle.radius))
        c_elem.set("identifier", circle.identifier)
        c_elem.set("layer_id", getattr(circle, 'layer_id', ''))
        c_elem.set("line_style", getattr(circle, 'line_style', 'solid'))
        color = getattr(circle, 'color', (0.0, 0.0, 0.0))
        c_elem.set("color_r", str(color[0]))
        c_elem.set("color_g", str(color[1]))
        c_elem.set("color_b", str(color[2]))
        _save_obj_meta(c_elem, circle)

    # Save Arcs
    arcs_elem = ET.SubElement(root, "Arcs")
    for arc in getattr(canvas, 'arcs', []):
        a_elem = ET.SubElement(arcs_elem, "Arc")
        a_elem.set("center_x", str(arc.center[0]))
        a_elem.set("center_y", str(arc.center[1]))
        a_elem.set("radius", str(arc.radius))
        a_elem.set("start_angle", str(arc.start_angle))
        a_elem.set("end_angle", str(arc.end_angle))
        a_elem.set("identifier", arc.identifier)
        a_elem.set("layer_id", getattr(arc, 'layer_id', ''))
        a_elem.set("line_style", getattr(arc, 'line_style', 'solid'))
        color = getattr(arc, 'color', (0.0, 0.0, 0.0))
        a_elem.set("color_r", str(color[0]))
        a_elem.set("color_g", str(color[1]))
        a_elem.set("color_b", str(color[2]))
        _save_obj_meta(a_elem, arc)

    # Save Roofs
    roofs_elem = ET.SubElement(root, "Roofs")
    for roof in getattr(canvas, 'roofs', []):
        r_elem = ET.SubElement(roofs_elem, "Roof")
        r_elem.set("identifier", roof.identifier)
        r_elem.set("layer_id", getattr(roof, 'layer_id', ''))
        r_elem.set("roof_type", roof.roof_type)
        r_elem.set("pitch_rise", str(roof.pitch_rise))
        r_elem.set("pitch_run", str(roof.pitch_run))
        r_elem.set("overhang", str(roof.overhang))
        r_elem.set("material", roof.material)
        if getattr(roof, "eave_height", None) is not None:
            r_elem.set("eave_height", str(roof.eave_height))
        if getattr(roof, "source_room_id", ""):
            r_elem.set("source_room_id", str(roof.source_room_id))
        if roof.roof_type == "shed" or int(getattr(roof, "shed_eave_edge_index", 0) or 0) != 0:
            r_elem.set(
                "shed_eave_edge_index",
                str(int(getattr(roof, "shed_eave_edge_index", 0) or 0)),
            )
        _save_obj_meta(r_elem, roof)
        
        # Save edges with overrides
        edges_elem = ET.SubElement(r_elem, "Edges")
        for edge in roof.edges:
            e_elem = ET.SubElement(edges_elem, "Edge")
            e_elem.set("wall_identifier", edge.wall_identifier)
            e_elem.set("edge_type", edge.edge_type)
            if getattr(edge, "pitch_rise", None) is not None:
                e_elem.set("pitch_rise", str(edge.pitch_rise))
            if getattr(edge, "overhang", None) is not None:
                e_elem.set("overhang", str(edge.overhang))

        # Save manual roof lines (sketched)
        manual_elem = ET.SubElement(r_elem, "ManualLines")
        for ml in getattr(roof, "manual_lines", []):
            l_elem = ET.SubElement(manual_elem, "RoofLine")
            l_elem.set("identifier", ml.identifier)
            l_elem.set("line_type", ml.line_type)
            l_elem.set("x1", str(ml.start[0]))
            l_elem.set("y1", str(ml.start[1]))
            l_elem.set("x2", str(ml.end[0]))
            l_elem.set("y2", str(ml.end[1]))
            if ml.pitch_rise is not None:
                l_elem.set("pitch_rise", str(ml.pitch_rise))
            if ml.overhang is not None:
                l_elem.set("overhang", str(ml.overhang))
            l_elem.set("is_auto", str(ml.is_auto_generated))
            if getattr(ml, "wall_identifier", ""):
                l_elem.set("wall_identifier", ml.wall_identifier)

        # Save solved topology lines
        solved_elem = ET.SubElement(r_elem, "SolvedLines")
        for sl in getattr(roof, "solved_lines", []):
            l_elem = ET.SubElement(solved_elem, "RoofLine")
            l_elem.set("identifier", sl.identifier)
            l_elem.set("line_type", sl.line_type)
            l_elem.set("x1", str(sl.start[0]))
            l_elem.set("y1", str(sl.start[1]))
            l_elem.set("x2", str(sl.end[0]))
            l_elem.set("y2", str(sl.end[1]))
            if sl.pitch_rise is not None:
                l_elem.set("pitch_rise", str(sl.pitch_rise))
            if sl.overhang is not None:
                l_elem.set("overhang", str(sl.overhang))
            l_elem.set("is_auto", str(sl.is_auto_generated))
            if getattr(sl, "wall_identifier", ""):
                l_elem.set("wall_identifier", sl.wall_identifier)

        # Save calculated geometry
        ridge_elem = ET.SubElement(r_elem, "RidgeLines")
        for (p1, p2) in roof.ridge_lines:
            line_elem = ET.SubElement(ridge_elem, "Line")
            line_elem.set("x1", str(p1[0]))
            line_elem.set("y1", str(p1[1]))
            line_elem.set("x2", str(p2[0]))
            line_elem.set("y2", str(p2[1]))

        hip_elem = ET.SubElement(r_elem, "HipLines")
        for (p1, p2) in roof.hip_lines:
            line_elem = ET.SubElement(hip_elem, "Line")
            line_elem.set("x1", str(p1[0]))
            line_elem.set("y1", str(p1[1]))
            line_elem.set("x2", str(p2[0]))
            line_elem.set("y2", str(p2[1]))

        valley_elem = ET.SubElement(r_elem, "ValleyLines")
        for (p1, p2) in roof.valley_lines:
            line_elem = ET.SubElement(valley_elem, "Line")
            line_elem.set("x1", str(p1[0]))
            line_elem.set("y1", str(p1[1]))
            line_elem.set("x2", str(p2[0]))
            line_elem.set("y2", str(p2[1]))

        rake_elem = ET.SubElement(r_elem, "RakeLines")
        for (p1, p2) in getattr(roof, "rake_lines", []):
            line_elem = ET.SubElement(rake_elem, "Line")
            line_elem.set("x1", str(p1[0]))
            line_elem.set("y1", str(p1[1]))
            line_elem.set("x2", str(p2[0]))
            line_elem.set("y2", str(p2[1]))

        eave_elem = ET.SubElement(r_elem, "EaveLines")
        for (p1, p2) in getattr(roof, "eave_lines", []):
            line_elem = ET.SubElement(eave_elem, "Line")
            line_elem.set("x1", str(p1[0]))
            line_elem.set("y1", str(p1[1]))
            line_elem.set("x2", str(p2[0]))
            line_elem.set("y2", str(p2[1]))

        tie_in_elem = ET.SubElement(r_elem, "TieInLines")
        for (p1, p2) in getattr(roof, "tie_in_lines", []):
            line_elem = ET.SubElement(tie_in_elem, "Line")
            line_elem.set("x1", str(p1[0]))
            line_elem.set("y1", str(p1[1]))
            line_elem.set("x2", str(p2[0]))
            line_elem.set("y2", str(p2[1]))

        outline_elem = ET.SubElement(r_elem, "Outline")
        for pt in roof.outline_points:
            pt_elem = ET.SubElement(outline_elem, "Point")
            pt_elem.set("x", str(pt[0]))
            pt_elem.set("y", str(pt[1]))

        footprint_pts = getattr(roof, "footprint_points", None)
        if footprint_pts:
            fp_elem = ET.SubElement(r_elem, "FootprintPoints")
            for pt in footprint_pts:
                pt_elem = ET.SubElement(fp_elem, "Point")
                pt_elem.set("x", str(pt[0]))
                pt_elem.set("y", str(pt[1]))

    # Save Stairs
    stairs_elem = ET.SubElement(root, "Stairs")
    for stair in getattr(canvas, 'stairs', []):
        s_elem = ET.SubElement(stairs_elem, "Stair")
        s_elem.set("identifier", stair.identifier)
        s_elem.set("layer_id", getattr(stair, 'layer_id', ''))
        
        # Placement
        s_elem.set("start_x", str(stair.start_point[0]))
        s_elem.set("start_y", str(stair.start_point[1]))
        s_elem.set("direction_angle", str(stair.direction_angle))
        
        # Level IDs
        s_elem.set("start_level_id", str(stair.start_level_id))
        s_elem.set("end_level_id", str(stair.end_level_id))
        
        # Type & Dimensions
        s_elem.set("stair_type", stair.stair_type)
        s_elem.set("width", str(stair.width))
        s_elem.set("total_rise", str(stair.total_rise))
        s_elem.set("riser_height", str(stair.riser_height))
        s_elem.set("num_steps", str(stair.num_steps))
        s_elem.set("tread_depth", str(stair.tread_depth))
        s_elem.set("total_run", str(stair.total_run))
        s_elem.set("nosing", str(stair.nosing))
        
        # Railings
        s_elem.set("has_left_rail", str(stair.has_left_rail))
        s_elem.set("has_right_rail", str(stair.has_right_rail))
        s_elem.set("has_opening_railing", str(bool(getattr(stair, "has_opening_railing", False))))
        s_elem.set("rail_height", str(stair.rail_height))
        
        # Visual
        s_elem.set("show_up_arrow", str(stair.show_up_arrow))
        s_elem.set("show_step_count", str(stair.show_step_count))

        # L/U/Spiral specifics (incl. winders)
        s_elem.set("turn_direction", str(getattr(stair, 'turn_direction', 'left')))
        s_elem.set("landing_depth", str(getattr(stair, 'landing_depth', 36.0)))
        s_elem.set("steps_before_landing", str(getattr(stair, 'steps_before_landing', 0)))
        s_elem.set("winder_count", str(getattr(stair, 'winder_count', 0)))
        s_elem.set("opening_clearance", str(getattr(stair, 'opening_clearance', 0.0)))
        s_elem.set("inner_radius", str(getattr(stair, 'inner_radius', 6.0)))
        s_elem.set("rotation_degrees", str(getattr(stair, 'rotation_degrees', 270.0)))
        _save_obj_meta(s_elem, stair)

    # Save ObjectGroups
    groups_elem = ET.SubElement(root, "Groups")
    for group in getattr(canvas, 'groups', []):
        g_elem = ET.SubElement(groups_elem, "Group")
        g_elem.set("identifier", group.identifier)
        g_elem.set("name", getattr(group, 'name', ''))
        g_elem.set("layer_id", getattr(group, 'layer_id', ''))
        _save_obj_meta(g_elem, group)
        for member_id in getattr(group, 'member_ids', []):
            m_elem = ET.SubElement(g_elem, "Member")
            m_elem.set("id", member_id)

    # Save Blueprint underlays (inline base64 for standalone .xml, raw files for .esk)
    blueprints_elem = ET.SubElement(root, "Blueprints")
    for bp in getattr(canvas, 'blueprints', []):
        b_elem = ET.SubElement(blueprints_elem, "Blueprint")
        b_elem.set("identifier", bp.identifier)
        b_elem.set("name", bp.name)
        b_elem.set("image_path", bp.image_path)
        b_elem.set("x", str(bp.x))
        b_elem.set("y", str(bp.y))
        b_elem.set("scale_x", str(bp.scale_x))
        b_elem.set("scale_y", str(bp.scale_y))
        b_elem.set("rotation", str(bp.rotation))
        b_elem.set("opacity", str(bp.opacity))
        b_elem.set("visible", str(bp.visible))
        b_elem.set("locked", str(bp.locked))
        b_elem.set("level_id", bp.level_id)
        img_bytes = getattr(bp, "image_data", b"") or b""
        if embed_blueprints_inline:
            data_elem = ET.SubElement(b_elem, "ImageData")
            data_elem.text = base64.b64encode(img_bytes).decode("ascii")
        elif img_bytes:
            arch_rel = esk_archive.blueprint_archive_relpath(
                bp.identifier, img_bytes, getattr(bp, "image_path", "")
            )
            b_elem.set("archive_path", arch_rel)
            blueprint_files[arch_rel] = bytes(img_bytes)

    # Save Custom 3D Assets (embedded .glb meshes with 2D silhouettes)
    custom_assets_elem = ET.SubElement(root, "CustomAssets")
    for ca in getattr(canvas, "custom_assets", []):
        ca_id = getattr(ca, "identifier", "") or ""
        glb_rel = getattr(ca, "glb_rel_path", "") or f"assets/{ca_id}.glb"
        ca_elem = ET.SubElement(custom_assets_elem, "CustomAsset")
        ca_elem.set("identifier", ca_id)
        ca_elem.set("name", str(getattr(ca, "name", "Custom 3D Asset") or ""))
        ca_elem.set("glb", glb_rel)
        ca_elem.set("x", str(float(getattr(ca, "x", 0.0))))
        ca_elem.set("y", str(float(getattr(ca, "y", 0.0))))
        ca_elem.set("z", str(float(getattr(ca, "z", 0.0))))
        ca_elem.set("rotation", str(float(getattr(ca, "rotation", 0.0))))
        scale = getattr(ca, "scale", (1.0, 1.0, 1.0))
        ca_elem.set("scale_x", str(float(scale[0])))
        ca_elem.set("scale_y", str(float(scale[1])))
        ca_elem.set("scale_z", str(float(scale[2])))
        ca_elem.set("level_id", str(getattr(ca, "level_id", "") or ""))
        ca_elem.set("layer_id", str(getattr(ca, "layer_id", "") or ""))
        ca_elem.set("silhouette_2d", _format_silhouette_2d(getattr(ca, "silhouette_2d", [])))
        _save_obj_meta(ca_elem, ca)

        raw_glb = getattr(ca, "glb_bytes", None)
        if isinstance(raw_glb, (bytes, bytearray)) and raw_glb:
            asset_files[glb_rel] = bytes(raw_glb)
        else:
            res_p = getattr(ca, "resolved_glb_path", "")
            if isinstance(res_p, str) and Path(res_p).is_file():
                asset_files[glb_rel] = Path(res_p).read_bytes()

    # Save TakeoffEngine project state (assumptions, overrides, custom items, reference)
    takeoff_state = getattr(canvas, "takeoff_state", None)
    if isinstance(takeoff_state, dict):
        ts_elem = ET.SubElement(root, "TakeoffState")
        ts_elem.text = json.dumps(takeoff_state, sort_keys=True)

    # Save print / PDF plot settings (page setup + title block)
    print_settings = getattr(canvas, "print_settings", None)
    if isinstance(print_settings, dict):
        ps_elem = ET.SubElement(root, "PrintSettings")
        ps_elem.text = json.dumps(print_settings, sort_keys=True)

    # Save 3D viewport state & saved camera views for standalone XML projects
    views_3d = getattr(canvas, "views_3d", None)
    if isinstance(views_3d, dict) and views_3d:
        v3d_elem = ET.SubElement(root, "Views3D")
        v3d_elem.text = json.dumps(views_3d, sort_keys=True)

    # Save opaque plugin XML/string extensions non-destructively
    plugin_xml_ext = getattr(canvas, "plugin_xml_extensions", None)
    if isinstance(plugin_xml_ext, dict) and plugin_xml_ext:
        pe_elem = ET.SubElement(root, "PluginExtensions")
        for plugin_id in sorted(plugin_xml_ext.keys()):
            payload = plugin_xml_ext[plugin_id]
            if plugin_id and payload is not None:
                ext_child = ET.SubElement(pe_elem, "Extension", {"id": str(plugin_id)})
                ext_child.text = str(payload)

    return (root, blueprint_files, asset_files)


def save_project(canvas, window_width, window_height, filepath, preview_png: bytes | None = None):
    """Save the project state to an `.esk` archive or legacy standalone `.xml` file."""
    if str(filepath).lower().endswith(".esk"):
        esk_archive.save_esk_project(
            canvas, window_width, window_height, filepath, preview_png=preview_png
        )
        return
    root, _bp, _assets = build_project_xml_tree(
        canvas, window_width, window_height, embed_blueprints_inline=True
    )
    tree = ET.ElementTree(root)
    tree.write(filepath, encoding="utf-8", xml_declaration=True)


def _get_elem_text(parent, tag, default=""):
    elem = parent.find(tag)
    if elem is not None and elem.text is not None:
        return elem.text
    return default


def _get_elem_float(parent, tag, default=0.0):
    val = _get_elem_text(parent, tag, None)
    if val is not None:
        try:
            return float(val)
        except (ValueError, TypeError):
            pass
    return default


def _get_elem_int(parent, tag, default=0):
    val = _get_elem_text(parent, tag, None)
    if val is not None:
        try:
            return int(val)
        except (ValueError, TypeError):
            pass
    return default


def _get_elem_bool(parent, tag, default=False):
    val = _get_elem_text(parent, tag, None)
    if val is not None:
        return val.lower() == "true"
    return default


def _get_attr_text(elem, attr, default=""):
    val = elem.get(attr)
    return val if val is not None else default


def _get_attr_int(elem, attr, default=0):
    val = elem.get(attr)
    if val is not None:
        try:
            return int(val)
        except (ValueError, TypeError):
            pass
    return default


def _get_attr_float(elem, attr, default=0.0):
    val = elem.get(attr)
    if val is not None:
        try:
            return float(val)
        except (ValueError, TypeError):
            pass
    return default


def open_project(canvas, filepath):
    """Load an `.esk` archive or legacy `.xml` project file into ``canvas``."""
    if esk_archive.is_esk_archive(filepath):
        return esk_archive.open_esk_project(canvas, filepath)
    root = parse_xml_file_safe(filepath)
    return load_project_xml_root(canvas, root)


def load_project_xml_root(
    canvas,
    root: ET.Element,
    archive_reader: Callable[[str], bytes | None] | None = None,
):
    """Populate ``canvas`` from a parsed ``Project`` XML element and optional archive reader."""
    # Reset 3D-only metadata defaults (restored later for .esk or left clean for legacy .xml)
    if hasattr(canvas, "custom_assets"):
        canvas.custom_assets.clear()
    else:
        canvas.custom_assets = []
    if archive_reader is None:
        canvas.overrides_3d = {}
        canvas.views_3d = {}
        canvas.blender_sync_state = {}

    # Retrieve window dimensions (with fallback defaults if missing or invalid).
    window_width = _get_attr_int(root, "window_width", 800)
    window_height = _get_attr_int(root, "window_height", 600)

    # Clear the current canvas state.
    canvas.wall_sets.clear()
    canvas.rooms.clear()
    canvas.doors.clear()
    canvas.windows.clear()
    canvas.texts.clear()
    canvas.dimensions.clear()
    if hasattr(canvas, 'dimension_chains'):
        canvas.dimension_chains.clear()
    if hasattr(canvas, 'leader_callouts'):
        canvas.leader_callouts.clear()
    if hasattr(canvas, 'layers'):
        canvas.layers.clear()
    if hasattr(canvas, 'levels'):
        canvas.levels.clear()

    # --- Restore Building Units (absent in older project files) ---
    canvas.building_units = []
    units_elem = root.find("BuildingUnits")
    if units_elem is not None:
        for unit_elem in units_elem.findall("BuildingUnit")[:MAX_BUILDING_UNITS]:
            canvas.building_units.append(BuildingUnit(
                name=_get_attr_text(unit_elem, "name", "Unit"),
                color=(
                    _hex_to_rgb(_get_attr_text(unit_elem, "color", ""))
                    or DEFAULT_UNIT_COLORS[0]
                ),
                id=_get_attr_text(unit_elem, "id", ""),
                linked_source_id=_get_attr_text(unit_elem, "linked_source_id", ""),
                mirror_axis=_get_attr_text(unit_elem, "mirror_axis", ""),
                mirror_coord=_get_attr_float(unit_elem, "mirror_coord", 0.0),
                linked=_get_attr_text(unit_elem, "linked", "False") == "True",
            ))
    if hasattr(canvas, "show_unit_overlay"):
        canvas.show_unit_overlay = (
            _get_attr_text(root, "show_unit_overlay", "False") == "True"
        )

    # --- Restore Levels ---
    levels_elem = root.find("Levels")
    if levels_elem is not None:
        for level_elem in levels_elem.findall("Level"):
            level = Level(
                id=_get_attr_text(level_elem, "id", ""),
                name=_get_attr_text(level_elem, "name", "Level"),
                elevation=_get_attr_float(level_elem, "elevation", 0.0),
                height=_get_attr_float(level_elem, "height", 96.0),
                floor_thickness=_get_attr_float(level_elem, "floor_thickness", 10.0),
            )
            if hasattr(canvas, 'levels'):
                canvas.levels.append(level)

    # Default level if none found
    if hasattr(canvas, 'levels') and not canvas.levels:
        canvas.levels.append(
            Level(id=generate_identifier("level"), name="Level 1")
        )

    # Restore active level ID
    active_level_id = _get_attr_text(root, "active_level_id", "")
    if hasattr(canvas, 'active_level_id'):
        levels = getattr(canvas, 'levels', None)
        valid_level_ids = (
            {getattr(lv, 'id', '') for lv in levels}
            if isinstance(levels, list)
            else set()
        )
        if active_level_id and (not valid_level_ids or active_level_id in valid_level_ids):
            canvas.active_level_id = active_level_id
        elif isinstance(levels, list) and levels:
            canvas.active_level_id = levels[0].id

    # --- Restore Layers ---
    layers_elem = root.find("Layers")
    if layers_elem is not None:
        for layer_elem in layers_elem.findall("Layer"):
            # Handle legacy files: assign to active level (first one) if level_id missing
            legacy_level_id = canvas.levels[0].id if (hasattr(canvas, 'levels') and canvas.levels) else ""

            layer = Layer(
                id=_get_attr_text(layer_elem, "id", ""),
                name=_get_attr_text(layer_elem, "name", "Layer"),
                visible=_get_attr_text(layer_elem, "visible", "True") == "True",
                locked=_get_attr_text(layer_elem, "locked", "False") == "True",
                opacity=_get_attr_float(layer_elem, "opacity", 1.0),
                level_id=_get_attr_text(layer_elem, "level_id", legacy_level_id),
                color=_hex_to_rgb(_get_attr_text(layer_elem, "color", "")),
                line_weight=normalize_line_weight(
                    _get_attr_text(layer_elem, "line_weight", "default"),
                    allow_by_layer=False,
                ),
                line_style=normalize_line_style(
                    _get_attr_text(layer_elem, "line_style", "solid"),
                    allow_by_layer=False,
                ),
            )
            if hasattr(canvas, 'layers'):
                canvas.layers.append(layer)

    # Restore active layer ID and ensure it is valid/visible on the active level
    if hasattr(canvas, "show_all_levels") and isinstance(
        getattr(canvas, "show_all_levels", None), bool
    ):
        canvas.show_all_levels = False
    active_layer_id = _get_attr_text(root, "active_layer_id", "")
    if hasattr(canvas, 'active_layer_id'):
        canvas.active_layer_id = active_layer_id
    has_ensure = callable(getattr(canvas, "_ensure_valid_active_layer", None))
    if has_ensure and isinstance(getattr(canvas, "layers", None), list):
        canvas._ensure_valid_active_layer()

    # --- Restore Wall Sets ---
    walls_elem = root.find("WallSets")
    if walls_elem is not None:
        for ws_elem in walls_elem.findall("WallSet"):
            wall_set = []
            for wall_elem in ws_elem.findall("Wall"):
                # Get start and end coordinates.
                start_elem = wall_elem.find("Start")
                end_elem = wall_elem.find("End")
                if start_elem is None or end_elem is None:
                    continue
                start = (
                    _get_attr_float(start_elem, "x", 0.0),
                    _get_attr_float(start_elem, "y", 0.0)
                )
                end = (
                    _get_attr_float(end_elem, "x", 0.0),
                    _get_attr_float(end_elem, "y", 0.0)
                )
                width = _get_elem_float(wall_elem, "Width", 4.5)
                height = _get_elem_float(wall_elem, "Height", 96.0)
                height_at_end = _get_elem_float(wall_elem, "HeightAtEnd", height)
                exterior_wall = _get_elem_bool(wall_elem, "ExteriorWall", False)
                wall_id = (
                    _get_attr_text(wall_elem, "identifier", "")
                    or _get_elem_text(wall_elem, "Identifier", "")
                )
                is_curved = _get_elem_bool(wall_elem, "IsCurved", False)
                arc_center = None
                arc_radius = None
                if is_curved:
                    ac_el = wall_elem.find("ArcCenter")
                    if ac_el is not None:
                        arc_center = (
                            _get_attr_float(ac_el, "x", 0.0),
                            _get_attr_float(ac_el, "y", 0.0),
                        )
                    arc_radius = _get_elem_float(wall_elem, "ArcRadius", 0.0) or None

                # Create a new Wall instance.
                wall = Wall(
                    start,
                    end,
                    width,
                    height,
                    exterior_wall,
                    identifier=wall_id,
                    is_curved=is_curved,
                    arc_center=arc_center,
                    arc_radius=arc_radius,
                    height_at_end=height_at_end,
                )
                wall.layer_id = _get_elem_text(wall_elem, "LayerId", "")
                wall.material = _get_elem_text(wall_elem, "Material", "2x4 Wood Stud")
                wall.interior_finish = _get_elem_text(wall_elem, "InteriorFinish", "1/2\" Drywall")
                wall.exterior_finish = _get_elem_text(wall_elem, "ExteriorFinish", "Vinyl Siding")
                wall.left_finish = _get_elem_text(wall_elem, "LeftFinish", "Drywall") or "Drywall"
                wall.right_finish = _get_elem_text(wall_elem, "RightFinish", "Drywall") or "Drywall"
                wall.left_color = _hex_to_rgb(_get_elem_text(wall_elem, "LeftColor", ""))
                wall.right_color = _hex_to_rgb(_get_elem_text(wall_elem, "RightColor", ""))
                wall.left_baseboard = _get_elem_bool(wall_elem, "LeftBaseboard", False)
                wall.right_baseboard = _get_elem_bool(wall_elem, "RightBaseboard", False)
                wall.baseboard_profile = _get_elem_text(
                    wall_elem, "BaseboardProfile", "colonial"
                ) or "colonial"
                wall.left_crown = _get_elem_text(wall_elem, "LeftCrown", "none") or "none"
                wall.right_crown = _get_elem_text(wall_elem, "RightCrown", "none") or "none"
                wall.left_chair_rail = _get_elem_text(
                    wall_elem, "LeftChairRail", "none"
                ) or "none"
                wall.right_chair_rail = _get_elem_text(
                    wall_elem, "RightChairRail", "none"
                ) or "none"
                wall.trim_color = _hex_to_rgb(_get_elem_text(wall_elem, "TrimColor", ""))
                wall.left_tile_pattern = _get_elem_text(
                    wall_elem, "LeftTilePattern", "none"
                ) or "none"
                wall.right_tile_pattern = _get_elem_text(
                    wall_elem, "RightTilePattern", "none"
                ) or "none"
                wall.left_tile_zone = _get_elem_text(wall_elem, "LeftTileZone", "full") or "full"
                wall.right_tile_zone = _get_elem_text(wall_elem, "RightTileZone", "full") or "full"
                wall.left_tile_scale = _get_elem_float(wall_elem, "LeftTileScale", 1.0)
                wall.right_tile_scale = _get_elem_float(wall_elem, "RightTileScale", 1.0)
                wall.left_tile_color = _hex_to_rgb(_get_elem_text(wall_elem, "LeftTileColor", ""))
                wall.right_tile_color = _hex_to_rgb(_get_elem_text(wall_elem, "RightTileColor", ""))
                wall.stud_spacing = _get_elem_int(wall_elem, "StudSpacing", 16)
                wall.insulation_type = _get_elem_text(wall_elem, "InsulationType", "Fiberglass Batt")
                wall.fire_rating = _get_elem_text(wall_elem, "FireRating", "None")

                # Restore footer properties (with defaults for legacy files)
                wall.footer = _get_elem_bool(wall_elem, "Footer", False)
                wall.footer_left_offset = _get_elem_float(wall_elem, "FooterLeftOffset", 6.0)
                wall.footer_right_offset = _get_elem_float(wall_elem, "FooterRightOffset", 6.0)
                wall.footer_depth = _get_elem_float(wall_elem, "FooterDepth", 8.0)
                wall.symbolic = _get_elem_bool(wall_elem, "Symbolic", False)
                _load_obj_meta(wall_elem, wall)

                wall_set.append(wall)
            canvas.wall_sets.append(wall_set)

    # --- Restore Rooms ---
    rooms_elem = root.find("Rooms")
    if rooms_elem is not None:
        for room_elem in rooms_elem.findall("Room"):
            points = []
            points_elem = room_elem.find("Points")
            if points_elem is not None:
                for pt_elem in points_elem.findall("Point"):
                    x = _get_attr_float(pt_elem, "x", 0.0)
                    y = _get_attr_float(pt_elem, "y", 0.0)
                    points.append((x, y))
            height = _get_elem_float(room_elem, "Height", 96.0)
            room_id = (
                _get_attr_text(room_elem, "identifier", "")
                or _get_elem_text(room_elem, "Identifier", "")
            )
            room = Room(points, height, identifier=room_id)
            room.ceiling_type = normalize_ceiling_type(_get_elem_text(room_elem, "CeilingType", "flat"))
            room.ceiling_drop = max(0.0, _get_elem_float(room_elem, "CeilingDrop", 12.0))
            room.vault_pitch = max(0.5, _get_elem_float(room_elem, "VaultPitch", 4.0))
            room.vault_direction = normalize_vault_direction(
                _get_elem_text(room_elem, "VaultDirection", "auto")
            )
            room.vault_flat_peak = max(0.0, _get_elem_float(room_elem, "VaultFlatPeak", 0.0))
            room.tray_border_width = max(1.0, _get_elem_float(room_elem, "TrayBorderWidth", 24.0))
            room.ceiling_pattern = normalize_ceiling_pattern(
                _get_elem_text(room_elem, "CeilingPattern", "none")
            )
            room.ceiling_pattern_rotation = (
                _get_elem_float(room_elem, "CeilingPatternRotation", 0.0) % 360.0
            )
            room.ceiling_pattern_scale = max(
                0.25, min(4.0, _get_elem_float(room_elem, "CeilingPatternScale", 1.0))
            )
            raw_ceil_col = _get_elem_text(room_elem, "CeilingColor", "").strip()
            room.ceiling_color = None
            if raw_ceil_col:
                parts = [p.strip() for p in raw_ceil_col.split(",")]
                if len(parts) >= 3:
                    try:
                        room.ceiling_color = (
                            max(0.0, min(1.0, float(parts[0]))),
                            max(0.0, min(1.0, float(parts[1]))),
                            max(0.0, min(1.0, float(parts[2]))),
                        )
                    except ValueError:
                        room.ceiling_color = None
            room.floor_type = _get_elem_text(room_elem, "FloorType", "Hardwood")
            room.floor_pattern = _get_elem_text(room_elem, "FloorPattern", "none") or "none"
            room.pattern_rotation = _get_elem_float(room_elem, "PatternRotation", 0.0) % 360.0
            room.pattern_scale = max(0.25, min(4.0, _get_elem_float(room_elem, "PatternScale", 1.0)))
            room.wall_finish = _get_elem_text(room_elem, "WallFinish", "Paint")
            room.room_type = _get_elem_text(room_elem, "RoomType", "Living Room")
            room.name = _get_elem_text(room_elem, "Name", "Room")
            room.room_number = _get_elem_text(room_elem, "RoomNumber", "")
            room.show_tag = _get_elem_bool(room_elem, "ShowTag", True)
            room.show_area = _get_elem_bool(room_elem, "ShowArea", True)
            room.show_perimeter = _get_elem_bool(room_elem, "ShowPerimeter", False)
            room.layer_id = _get_elem_text(room_elem, "LayerId", "")

            # Restore foundation properties (with defaults for legacy files)
            raw_is_slab = _get_elem_bool(room_elem, "IsSlab", False)
            raw_foundation_type = _get_elem_text(room_elem, "FoundationType", "")
            room.foundation_type = normalize_foundation_type(
                raw_foundation_type, is_slab=raw_is_slab
            )
            room.slab_thickness = _get_elem_float(room_elem, "SlabThickness", 4.0)
            room.slab_reinforcement = _get_elem_text(room_elem, "SlabReinforcement", "wire_mesh")
            room.slab_edge_type = _get_elem_text(room_elem, "SlabEdgeType", "thickened")
            room.skid_size = normalize_skid_size(
                _get_elem_text(room_elem, "SkidSize", "4x6")
            )
            room.skid_spacing = max(
                12.0, _get_elem_float(room_elem, "SkidSpacing", 48.0)
            )
            room.skid_direction = normalize_skid_direction(
                _get_elem_text(room_elem, "SkidDirection", "auto")
            )
            _load_obj_meta(room_elem, room)

            canvas.rooms.append(room)

    wall_by_id: dict[str, object] = {}
    for ws in canvas.wall_sets:
        for w in ws:
            wid = getattr(w, "identifier", "")
            if wid:
                wall_by_id[wid] = w

    def _resolve_wall_ref(opening_elem: ET.Element):
        wall_ref_elem = opening_elem.find("WallReference")
        if wall_ref_elem is None:
            return None
        set_index = _get_attr_int(wall_ref_elem, "set_index", -1)
        wall_index = _get_attr_int(wall_ref_elem, "wall_index", -1)
        if 0 <= set_index < len(canvas.wall_sets):
            wall_set = canvas.wall_sets[set_index]
            if 0 <= wall_index < len(wall_set):
                return wall_set[wall_index]
        wall_id = _get_attr_text(wall_ref_elem, "wall_id", "")
        if wall_id and wall_id in wall_by_id:
            return wall_by_id[wall_id]
        return None

    # --- Restore Doors ---
    doors_elem = root.find("Doors")
    if doors_elem is not None:
        for door_elem in doors_elem.findall("Door"):
            door_type = _get_elem_text(door_elem, "DoorType", "single")
            width = _get_elem_float(door_elem, "Width", 36.0)
            height = _get_elem_float(door_elem, "Height", 80.0)
            swing = _get_elem_text(door_elem, "Swing", "left")
            orientation = _get_elem_text(door_elem, "Orientation", "inswing")
            ratio = _get_elem_float(door_elem, "AttachedToWallRatio", 0.5)
            raw_door_id = _get_attr_text(door_elem, "identifier", "")
            door_id = raw_door_id or _get_elem_text(door_elem, "Identifier", "")

            door = Door(
                door_type,
                width,
                height,
                swing,
                orientation,
                identifier=door_id,
            )
            door.layer_id = _get_elem_text(door_elem, "LayerId", "")
            door.casing_profile = _get_elem_text(
                door_elem, "CasingProfile", "standard"
            ) or "standard"
            door.casing_color = _hex_to_rgb(_get_elem_text(door_elem, "CasingColor", ""))
            door.panel_material = normalize_door_panel_material(
                _get_elem_text(door_elem, "PanelMaterial", "T-111")
            )
            _load_obj_meta(door_elem, door)
            attached_wall = _resolve_wall_ref(door_elem)
            canvas.doors.append((attached_wall, door, ratio))

    # --- Restore Windows ---
    windows_elem = root.find("Windows")
    if windows_elem is not None:
        for win_elem in windows_elem.findall("Window"):
            win_width = _get_elem_float(win_elem, "Width", 36.0)
            win_height = _get_elem_float(win_elem, "Height", 48.0)
            window_type = _get_elem_text(win_elem, "WindowType", "sliding")
            ratio = _get_elem_float(win_elem, "AttachedToWallRatio", 0.5)
            raw_win_id = _get_attr_text(win_elem, "identifier", "")
            win_id = raw_win_id or _get_elem_text(win_elem, "Identifier", "")

            window_obj = Window(
                win_width, win_height, window_type, identifier=win_id
            )
            window_obj.layer_id = _get_elem_text(win_elem, "LayerId", "")
            window_obj.casing_profile = _get_elem_text(
                win_elem, "CasingProfile", "standard"
            ) or "standard"
            window_obj.casing_color = _hex_to_rgb(_get_elem_text(win_elem, "CasingColor", ""))
            _load_obj_meta(win_elem, window_obj)
            attached_wall = _resolve_wall_ref(win_elem)
            canvas.windows.append((attached_wall, window_obj, ratio))

    # --- Restore Texts ---
    texts_elem = root.find("Texts")
    if texts_elem is not None:
        for t_elem in texts_elem.findall("Text"):
            x = _get_attr_float(t_elem, "x", 0.0)
            y = _get_attr_float(t_elem, "y", 0.0)
            width = _get_attr_float(t_elem, "width", 100.0)
            height = _get_attr_float(t_elem, "height", 30.0)
            content = _get_attr_text(t_elem, "content", "Text")
            identifier = _get_attr_text(t_elem, "identifier", "")

            text_obj = Text(x, y, content, width, height, identifier)
            text_obj.font_size = _get_attr_float(t_elem, "font_size", 12.0)
            text_obj.font_family = _get_attr_text(t_elem, "font_family", "Sans")
            text_obj.bold = _get_attr_text(t_elem, "bold", "False") == "True"
            text_obj.italic = _get_attr_text(t_elem, "italic", "False") == "True"
            text_obj.underline = _get_attr_text(t_elem, "underline", "False") == "True"
            text_obj.rotation = _get_attr_float(t_elem, "rotation", 0.0)
            text_obj.layer_id = _get_attr_text(t_elem, "layer_id", "")
            text_obj.style_id = _get_attr_text(t_elem, "style_id", "")
            text_obj.color = (
                _get_attr_float(t_elem, "color_r", 0.0),
                _get_attr_float(t_elem, "color_g", 0.0),
                _get_attr_float(t_elem, "color_b", 0.0),
            )
            _load_obj_meta(t_elem, text_obj)

            canvas.texts.append(text_obj)

    # --- Restore Dimensions ---
    dimensions_elem = root.find("Dimensions")
    if dimensions_elem is not None:
        for d_elem in dimensions_elem.findall("Dimension"):
            start_x = _get_attr_float(d_elem, "start_x", 0.0)
            start_y = _get_attr_float(d_elem, "start_y", 0.0)
            end_x = _get_attr_float(d_elem, "end_x", 0.0)
            end_y = _get_attr_float(d_elem, "end_y", 0.0)
            offset = _get_attr_float(d_elem, "offset", 0.0)
            identifier = _get_attr_text(d_elem, "identifier", "")

            dimension_obj = Dimension(
                start=(start_x, start_y),
                end=(end_x, end_y),
                offset=offset,
                identifier=identifier
            )
            dimension_obj.text_size = _get_attr_float(d_elem, "text_size", 12.0)
            dimension_obj.show_arrows = _get_attr_text(d_elem, "show_arrows", "True") == "True"
            dimension_obj.line_style = _get_attr_text(d_elem, "line_style", "solid")
            color_r = _get_attr_float(d_elem, "color_r", 0.0)
            color_g = _get_attr_float(d_elem, "color_g", 0.0)
            color_b = _get_attr_float(d_elem, "color_b", 0.0)
            dimension_obj.color = (color_r, color_g, color_b)
            dimension_obj.layer_id = _get_attr_text(d_elem, "layer_id", "")
            dimension_obj.dimension_type = _get_attr_text(d_elem, "dimension_type", "linear")
            target_id = _get_attr_text(d_elem, "target_id", "")
            default_assoc = "True" if target_id else "False"
            dimension_obj.target_id = target_id
            dimension_obj.target_type = _get_attr_text(d_elem, "target_type", "")
            dimension_obj.target_side = int(_get_attr_float(d_elem, "target_side", 0.0))
            dimension_obj.radius = _get_attr_float(d_elem, "radius", 0.0)
            dimension_obj.associative = (
                _get_attr_text(d_elem, "associative", default_assoc) == "True"
            )
            _load_obj_meta(d_elem, dimension_obj)

            canvas.dimensions.append(dimension_obj)

    # --- Restore Dimension Chains ---
    if hasattr(canvas, 'dimension_chains'):
        dim_chains_elem = root.find("DimensionChains")
        if dim_chains_elem is not None:
            for c_elem in dim_chains_elem.findall("DimensionChain"):
                points = []
                for p_elem in c_elem.findall("Point"):
                    px = _get_attr_float(p_elem, "x", 0.0)
                    py = _get_attr_float(p_elem, "y", 0.0)
                    points.append((px, py))
                chain_obj = DimensionChain(
                    points=points,
                    offset=_get_attr_float(c_elem, "offset", 18.0),
                    summary_dimension=_get_attr_text(c_elem, "summary_dimension", "True") == "True",
                    summary_offset=_get_attr_float(c_elem, "summary_offset", 16.0),
                    identifier=_get_attr_text(c_elem, "identifier", ""),
                    layer_id=_get_attr_text(c_elem, "layer_id", ""),
                    visible=_get_attr_text(c_elem, "visible", "True") == "True",
                    locked=_get_attr_text(c_elem, "locked", "False") == "True",
                    text_size=_get_attr_float(c_elem, "text_size", 12.0),
                    show_arrows=_get_attr_text(c_elem, "show_arrows", "True") == "True",
                    arrow_style=_get_attr_text(c_elem, "arrow_style", "architectural_tick"),
                    line_style=_get_attr_text(c_elem, "line_style", "solid"),
                    witness_gap=_get_attr_float(c_elem, "witness_gap", 4.0),
                    witness_overhang=_get_attr_float(c_elem, "witness_overhang", 6.0),
                )
                cr_ = _get_attr_float(c_elem, "color_r", 0.0)
                cg_ = _get_attr_float(c_elem, "color_g", 0.0)
                cb_ = _get_attr_float(c_elem, "color_b", 0.0)
                chain_obj.color = (cr_, cg_, cb_)
                _load_obj_meta(c_elem, chain_obj)
                canvas.dimension_chains.append(chain_obj)

    # --- Restore Leader Callouts ---
    if hasattr(canvas, 'leader_callouts'):
        leaders_elem = root.find("LeaderCallouts")
        if leaders_elem is not None:
            for l_elem in leaders_elem.findall("LeaderCallout"):
                tip = (_get_attr_float(l_elem, "tip_x", 0.0), _get_attr_float(l_elem, "tip_y", 0.0))
                elbow = (_get_attr_float(l_elem, "elbow_x", 0.0), _get_attr_float(l_elem, "elbow_y", 0.0))
                shoulder = (_get_attr_float(l_elem, "shoulder_x", 0.0), _get_attr_float(l_elem, "shoulder_y", 0.0))
                callout_obj = LeaderCallout(
                    tip=tip,
                    elbow=elbow,
                    shoulder=shoulder,
                    text=_get_attr_text(l_elem, "text", "Note"),
                    identifier=_get_attr_text(l_elem, "identifier", ""),
                    layer_id=_get_attr_text(l_elem, "layer_id", ""),
                    visible=_get_attr_text(l_elem, "visible", "True") == "True",
                    locked=_get_attr_text(l_elem, "locked", "False") == "True",
                    text_size=_get_attr_float(l_elem, "text_size", 12.0),
                    box_border=_get_attr_text(l_elem, "box_border", "False") == "True",
                    arrow_type=_get_attr_text(l_elem, "arrow_type", "arrow"),
                    line_style=_get_attr_text(l_elem, "line_style", "solid"),
                )
                cr_ = _get_attr_float(l_elem, "color_r", 0.0)
                cg_ = _get_attr_float(l_elem, "color_g", 0.0)
                cb_ = _get_attr_float(l_elem, "color_b", 0.0)
                callout_obj.color = (cr_, cg_, cb_)
                _load_obj_meta(l_elem, callout_obj)
                canvas.leader_callouts.append(callout_obj)

    # --- Restore Polylines ---
    if hasattr(canvas, 'polyline_sets'):
        canvas.polyline_sets.clear()
        polyline_sets_elem = root.find("PolylineSets")
        if polyline_sets_elem is not None:
            for set_elem in polyline_sets_elem.findall("PolylineSet"):
                poly_set = []
                for pl_elem in set_elem.findall("Polyline"):
                    start = (_get_attr_float(pl_elem, "start_x", 0.0), _get_attr_float(pl_elem, "start_y", 0.0))
                    end = (_get_attr_float(pl_elem, "end_x", 0.0), _get_attr_float(pl_elem, "end_y", 0.0))
                    identifier = _get_attr_text(pl_elem, "identifier", "")

                    pl = Polyline(start, end, identifier)
                    pl.layer_id = _get_attr_text(pl_elem, "layer_id", "")
                    pl.style = _get_attr_text(pl_elem, "style", "solid")

                    color_r = _get_attr_float(pl_elem, "color_r", 0.0)
                    color_g = _get_attr_float(pl_elem, "color_g", 0.0)
                    color_b = _get_attr_float(pl_elem, "color_b", 0.0)
                    pl.color = (color_r, color_g, color_b)
                    _load_obj_meta(pl_elem, pl)

                    poly_set.append(pl)
                canvas.polyline_sets.append(poly_set)

    # --- Restore Circles ---
    if hasattr(canvas, 'circles'):
        canvas.circles.clear()
        circles_elem = root.find("Circles")
        if circles_elem is not None:
            for c_elem in circles_elem.findall("Circle"):
                center = (_get_attr_float(c_elem, "center_x", 0.0), _get_attr_float(c_elem, "center_y", 0.0))
                radius = _get_attr_float(c_elem, "radius", 0.0)
                identifier = _get_attr_text(c_elem, "identifier", "")

                c = Circle(center, radius, identifier)
                c.layer_id = _get_attr_text(c_elem, "layer_id", "")
                c.line_style = _get_attr_text(c_elem, "line_style", "solid")

                color_r = _get_attr_float(c_elem, "color_r", 0.0)
                color_g = _get_attr_float(c_elem, "color_g", 0.0)
                color_b = _get_attr_float(c_elem, "color_b", 0.0)
                c.color = (color_r, color_g, color_b)
                _load_obj_meta(c_elem, c)

                canvas.circles.append(c)

    # --- Restore Arcs ---
    if hasattr(canvas, 'arcs'):
        canvas.arcs.clear()
        arcs_elem = root.find("Arcs")
        if arcs_elem is not None:
            for a_elem in arcs_elem.findall("Arc"):
                center = (_get_attr_float(a_elem, "center_x", 0.0), _get_attr_float(a_elem, "center_y", 0.0))
                radius = _get_attr_float(a_elem, "radius", 0.0)
                start_angle = _get_attr_float(a_elem, "start_angle", 0.0)
                end_angle = _get_attr_float(a_elem, "end_angle", 0.0)
                identifier = _get_attr_text(a_elem, "identifier", "")

                a = Arc(center, radius, start_angle, end_angle, identifier)
                a.layer_id = _get_attr_text(a_elem, "layer_id", "")
                a.line_style = _get_attr_text(a_elem, "line_style", "solid")

                color_r = _get_attr_float(a_elem, "color_r", 0.0)
                color_g = _get_attr_float(a_elem, "color_g", 0.0)
                color_b = _get_attr_float(a_elem, "color_b", 0.0)
                a.color = (color_r, color_g, color_b)
                _load_obj_meta(a_elem, a)

                canvas.arcs.append(a)

    # --- Restore Roofs ---
    if hasattr(canvas, 'roofs'):
        canvas.roofs.clear()

    if hasattr(canvas, 'stairs'):
        canvas.stairs.clear()

    roofs_elem = root.find("Roofs")
    if roofs_elem is not None and hasattr(canvas, 'roofs'):
        for r_elem in roofs_elem.findall("Roof"):
            identifier = _get_attr_text(r_elem, "identifier", "")
            layer_id = _get_attr_text(r_elem, "layer_id", "")
            roof_type = _get_attr_text(r_elem, "roof_type", "gable")
            pitch_rise = _get_attr_float(r_elem, "pitch_rise", 6.0)
            pitch_run = _get_attr_float(r_elem, "pitch_run", 12.0)
            overhang = _get_attr_float(r_elem, "overhang", 12.0)
            material = _get_attr_text(r_elem, "material", "asphalt_shingle")
            eave_height = (
                _get_attr_float(r_elem, "eave_height", None)
                if "eave_height" in r_elem.attrib
                else None
            )
            source_room_id = _get_attr_text(r_elem, "source_room_id", "")
            shed_eave_edge_index = int(_get_attr_float(r_elem, "shed_eave_edge_index", 0.0))

            # Load edges with overrides
            edges = []
            edges_elem = r_elem.find("Edges")
            if edges_elem is not None:
                for e_elem in edges_elem.findall("Edge"):
                    e_pitch = _get_attr_float(e_elem, "pitch_rise", None) if "pitch_rise" in e_elem.attrib else None
                    e_overhang = _get_attr_float(e_elem, "overhang", None) if "overhang" in e_elem.attrib else None
                    edges.append(RoofEdge(
                        wall_identifier=_get_attr_text(e_elem, "wall_identifier", ""),
                        edge_type=_get_attr_text(e_elem, "edge_type", "eave"),
                        pitch_rise=e_pitch,
                        overhang=e_overhang
                    ))

            # Load manual roof lines (sketched)
            manual_lines = []
            manual_elem = r_elem.find("ManualLines")
            if manual_elem is not None:
                for l_elem in manual_elem.findall("RoofLine"):
                    p_rise = _get_attr_float(l_elem, "pitch_rise", 6.0) if "pitch_rise" in l_elem.attrib else None
                    oh = _get_attr_float(l_elem, "overhang", 12.0) if "overhang" in l_elem.attrib else None
                    manual_lines.append(RoofLine(
                        identifier=_get_attr_text(l_elem, "identifier", ""),
                        line_type=_get_attr_text(l_elem, "line_type", "ridge"),
                        start=(_get_attr_float(l_elem, "x1", 0.0), _get_attr_float(l_elem, "y1", 0.0)),
                        end=(_get_attr_float(l_elem, "x2", 0.0), _get_attr_float(l_elem, "y2", 0.0)),
                        pitch_rise=p_rise,
                        overhang=oh,
                        is_auto_generated=_get_attr_text(l_elem, "is_auto", "False") == "True",
                        wall_identifier=_get_attr_text(l_elem, "wall_identifier", ""),
                    ))

            # Load solved topology lines
            solved_lines = []
            solved_elem = r_elem.find("SolvedLines")
            if solved_elem is not None:
                for l_elem in solved_elem.findall("RoofLine"):
                    p_rise = _get_attr_float(l_elem, "pitch_rise", 6.0) if "pitch_rise" in l_elem.attrib else None
                    oh = _get_attr_float(l_elem, "overhang", 12.0) if "overhang" in l_elem.attrib else None
                    solved_lines.append(RoofLine(
                        identifier=_get_attr_text(l_elem, "identifier", ""),
                        line_type=_get_attr_text(l_elem, "line_type", "ridge"),
                        start=(_get_attr_float(l_elem, "x1", 0.0), _get_attr_float(l_elem, "y1", 0.0)),
                        end=(_get_attr_float(l_elem, "x2", 0.0), _get_attr_float(l_elem, "y2", 0.0)),
                        pitch_rise=p_rise,
                        overhang=oh,
                        is_auto_generated=_get_attr_text(l_elem, "is_auto", "False") == "True",
                        wall_identifier=_get_attr_text(l_elem, "wall_identifier", ""),
                    ))

            # Load geometry
            ridge_lines = []
            ridge_elem = r_elem.find("RidgeLines")
            if ridge_elem is not None:
                for line_elem in ridge_elem.findall("Line"):
                    p1 = (_get_attr_float(line_elem, "x1", 0.0), _get_attr_float(line_elem, "y1", 0.0))
                    p2 = (_get_attr_float(line_elem, "x2", 0.0), _get_attr_float(line_elem, "y2", 0.0))
                    ridge_lines.append((p1, p2))

            hip_lines = []
            hip_elem = r_elem.find("HipLines")
            if hip_elem is not None:
                for line_elem in hip_elem.findall("Line"):
                    p1 = (_get_attr_float(line_elem, "x1", 0.0), _get_attr_float(line_elem, "y1", 0.0))
                    p2 = (_get_attr_float(line_elem, "x2", 0.0), _get_attr_float(line_elem, "y2", 0.0))
                    hip_lines.append((p1, p2))

            valley_lines = []
            valley_elem = r_elem.find("ValleyLines")
            if valley_elem is not None:
                for line_elem in valley_elem.findall("Line"):
                    p1 = (_get_attr_float(line_elem, "x1", 0.0), _get_attr_float(line_elem, "y1", 0.0))
                    p2 = (_get_attr_float(line_elem, "x2", 0.0), _get_attr_float(line_elem, "y2", 0.0))
                    valley_lines.append((p1, p2))

            rake_lines = []
            rake_elem = r_elem.find("RakeLines")
            if rake_elem is not None:
                for line_elem in rake_elem.findall("Line"):
                    p1 = (_get_attr_float(line_elem, "x1", 0.0), _get_attr_float(line_elem, "y1", 0.0))
                    p2 = (_get_attr_float(line_elem, "x2", 0.0), _get_attr_float(line_elem, "y2", 0.0))
                    rake_lines.append((p1, p2))

            eave_lines = []
            eave_elem = r_elem.find("EaveLines")
            if eave_elem is not None:
                for line_elem in eave_elem.findall("Line"):
                    p1 = (_get_attr_float(line_elem, "x1", 0.0), _get_attr_float(line_elem, "y1", 0.0))
                    p2 = (_get_attr_float(line_elem, "x2", 0.0), _get_attr_float(line_elem, "y2", 0.0))
                    eave_lines.append((p1, p2))

            tie_in_lines = []
            tie_in_elem = r_elem.find("TieInLines")
            if tie_in_elem is not None:
                for line_elem in tie_in_elem.findall("Line"):
                    p1 = (_get_attr_float(line_elem, "x1", 0.0), _get_attr_float(line_elem, "y1", 0.0))
                    p2 = (_get_attr_float(line_elem, "x2", 0.0), _get_attr_float(line_elem, "y2", 0.0))
                    tie_in_lines.append((p1, p2))

            outline_points = []
            outline_elem = r_elem.find("Outline")
            if outline_elem is not None:
                for pt_elem in outline_elem.findall("Point"):
                    outline_points.append((_get_attr_float(pt_elem, "x", 0.0), _get_attr_float(pt_elem, "y", 0.0)))

            footprint_points: list[tuple[float, float]] = []
            fp_elem = r_elem.find("FootprintPoints")
            if fp_elem is not None:
                for pt_elem in fp_elem.findall("Point"):
                    footprint_points.append(
                        (_get_attr_float(pt_elem, "x", 0.0), _get_attr_float(pt_elem, "y", 0.0))
                    )

            roof = Roof(
                identifier=identifier,
                layer_id=layer_id,
                edges=edges,
                manual_lines=manual_lines,
                solved_lines=solved_lines,
                roof_type=roof_type,
                pitch_rise=pitch_rise,
                pitch_run=pitch_run,
                overhang=overhang,
                eave_height=eave_height,
                source_room_id=source_room_id,
                shed_eave_edge_index=shed_eave_edge_index,
                ridge_lines=ridge_lines,
                hip_lines=hip_lines,
                valley_lines=valley_lines,
                rake_lines=rake_lines,
                eave_lines=eave_lines,
                tie_in_lines=tie_in_lines,
                outline_points=outline_points,
                footprint_points=footprint_points,
                material=material
            )

            # Re-extract roof planes for takeoff if lines exist
            from .geometry.roof_topology import extract_3d_roof_planes, slope_multiplier
            from .geometry.shed_roof import polygon_signed_area
            if roof.roof_type == "shed" and len(outline_points) >= 3:
                area_2d_sqft = abs(polygon_signed_area(outline_points)) / 144.0
                run_val = pitch_run or 12.0
                roof.roof_planes = [{
                    "name": f"Shed Roof Slope (Pitch {pitch_rise:g}/{run_val:g})",
                    "pitch": pitch_rise,
                    "polygon_2d": list(outline_points),
                    "area_2d_sqft": area_2d_sqft,
                    "area_3d_sqft": area_2d_sqft * slope_multiplier(pitch_rise, run_val),
                }]
            else:
                lines_for_planes = solved_lines or manual_lines
                if lines_for_planes:
                    roof.roof_planes = extract_3d_roof_planes(lines_for_planes, pitch_rise)

            _load_obj_meta(r_elem, roof)
            canvas.roofs.append(roof)

    # --- Restore Stairs ---
    stairs_elem = root.find("Stairs")
    if stairs_elem is not None and hasattr(canvas, 'stairs'):
        for s_elem in stairs_elem.findall("Stair"):
            identifier = _get_attr_text(s_elem, "identifier", "")
            layer_id = _get_attr_text(s_elem, "layer_id", "")

            start_x = _get_attr_float(s_elem, "start_x", 0.0)
            start_y = _get_attr_float(s_elem, "start_y", 0.0)
            direction_angle = _get_attr_float(s_elem, "direction_angle", 0.0)

            stair = Stair(
                identifier=identifier,
                layer_id=layer_id,
                start_point=(start_x, start_y),
                direction_angle=direction_angle
            )

            stair.start_level_id = _get_attr_text(s_elem, "start_level_id", "")
            stair.end_level_id = _get_attr_text(s_elem, "end_level_id", "")

            stair.stair_type = _get_attr_text(s_elem, "stair_type", "straight")
            stair.width = _get_attr_float(s_elem, "width", 36.0)
            stair.total_rise = _get_attr_float(s_elem, "total_rise", 106.0)
            stair.riser_height = _get_attr_float(s_elem, "riser_height", 7.57)
            stair.num_steps = _get_attr_int(s_elem, "num_steps", 14)
            stair.tread_depth = _get_attr_float(s_elem, "tread_depth", 11.0)
            stair.total_run = _get_attr_float(s_elem, "total_run", 143.0)
            stair.nosing = _get_attr_float(s_elem, "nosing", 1.0)

            stair.has_left_rail = _get_attr_text(s_elem, "has_left_rail", "True") == "True"
            stair.has_right_rail = _get_attr_text(s_elem, "has_right_rail", "True") == "True"
            stair.has_opening_railing = (
                _get_attr_text(s_elem, "has_opening_railing", "False") == "True"
            )
            stair.rail_height = _get_attr_float(s_elem, "rail_height", 36.0)

            stair.show_up_arrow = _get_attr_text(s_elem, "show_up_arrow", "True") == "True"
            stair.show_step_count = _get_attr_text(s_elem, "show_step_count", "True") == "True"

            stair.turn_direction = _get_attr_text(s_elem, "turn_direction", "left")
            stair.landing_depth = _get_attr_float(s_elem, "landing_depth", 36.0)
            stair.steps_before_landing = _get_attr_int(s_elem, "steps_before_landing", 0)
            stair.winder_count = _get_attr_int(s_elem, "winder_count", 0)
            stair.opening_clearance = _get_attr_float(s_elem, "opening_clearance", 0.0)
            stair.inner_radius = _get_attr_float(s_elem, "inner_radius", 6.0)
            stair.rotation_degrees = _get_attr_float(s_elem, "rotation_degrees", 270.0)
            _load_obj_meta(s_elem, stair)

            canvas.stairs.append(stair)

    # --- Restore ObjectGroups ---
    if hasattr(canvas, 'groups'):
        canvas.groups.clear()
        groups_elem = root.find("Groups")
        if groups_elem is not None:
            for g_elem in groups_elem.findall("Group"):
                member_ids = [
                    m_elem.get("id", "")
                    for m_elem in g_elem.findall("Member")
                    if m_elem.get("id", "")
                ]
                grp = ObjectGroup(
                    identifier=_get_attr_text(g_elem, "identifier", ""),
                    name=_get_attr_text(g_elem, "name", ""),
                    layer_id=_get_attr_text(g_elem, "layer_id", ""),
                    member_ids=member_ids,
                )
                _load_obj_meta(g_elem, grp)
                canvas.groups.append(grp)

    # --- Restore Blueprints ---
    if hasattr(canvas, 'blueprints'):
        canvas.blueprints.clear()
        if hasattr(canvas, '_blueprint_surfaces'):
            canvas._blueprint_surfaces.clear()
        blueprints_elem = root.find("Blueprints")
        if blueprints_elem is not None:
            for b_elem in blueprints_elem.findall("Blueprint"):
                image_data = b""
                arch_path = _get_attr_text(b_elem, "archive_path", "")
                if arch_path and archive_reader is not None:
                    raw_bp = archive_reader(arch_path)
                    if raw_bp is not None:
                        image_data = raw_bp
                if not image_data:
                    data_elem = b_elem.find("ImageData")
                    try:
                        image_data = base64.b64decode(
                            (data_elem.text or "") if data_elem is not None else "")
                    except Exception:
                        image_data = b""
                bp = BackgroundImage(
                    identifier=_get_attr_text(b_elem, "identifier", ""),
                    name=_get_attr_text(b_elem, "name", ""),
                    image_path=_get_attr_text(b_elem, "image_path", ""),
                    x=_get_attr_float(b_elem, "x", 0.0),
                    y=_get_attr_float(b_elem, "y", 0.0),
                    scale_x=_get_attr_float(b_elem, "scale_x", 1.0),
                    scale_y=_get_attr_float(b_elem, "scale_y", 1.0),
                    rotation=_get_attr_float(b_elem, "rotation", 0.0),
                    opacity=_get_attr_float(b_elem, "opacity", 0.5),
                    visible=_get_attr_text(b_elem, "visible", "True") == "True",
                    locked=_get_attr_text(b_elem, "locked", "True") == "True",
                    level_id=_get_attr_text(b_elem, "level_id", ""),
                    image_data=image_data,
                )
                if hasattr(canvas, 'get_blueprint_surface'):
                    canvas.get_blueprint_surface(bp)  # decodes & sets pixel size
                canvas.blueprints.append(bp)

    # --- Restore Manual FloorOpenings ---
    if hasattr(canvas, "floor_openings"):
        canvas.floor_openings.clear()
    else:
        canvas.floor_openings = []
    fo_root = root.find("FloorOpenings")
    if fo_root is not None:
        for fo_elem in fo_root.findall("FloorOpening"):
            pts = []
            pts_elem = fo_elem.find("Points")
            if pts_elem is not None:
                for p_elem in pts_elem.findall("Point"):
                    pts.append((float(p_elem.get("x", 0.0)), float(p_elem.get("y", 0.0))))
            if len(pts) < 3:
                continue
            fo = FloorOpening(
                points=pts,
                opening_type=fo_elem.get("opening_type", "opening") or "opening",
                label=fo_elem.get("label", "") or "",
                ceiling_only=fo_elem.get("ceiling_only", "False") == "True",
                show_cross=fo_elem.get("show_cross", "True") == "True",
                show_label=fo_elem.get("show_label", "True") == "True",
                has_railing=fo_elem.get("has_railing", "False") == "True",
                rail_height=_get_attr_float(fo_elem, "rail_height", 36.0),
                identifier=fo_elem.get("identifier", ""),
                layer_id=fo_elem.get("layer_id", "") or "",
            )
            _load_obj_meta(fo_elem, fo)
            canvas.floor_openings.append(fo)

    # --- Restore Fixtures, Cabinetry & Appliances ---
    if hasattr(canvas, "fixtures"):
        canvas.fixtures.clear()
    else:
        canvas.fixtures = []
    fx_root = root.find("Fixtures")
    if fx_root is not None:
        for fx_elem in fx_root.findall("Fixture"):
            raw_mat_ov = fx_elem.get("material_overrides_json", "")
            parsed_mat_ov = {}
            if raw_mat_ov:
                try:
                    loaded_ov = json.loads(raw_mat_ov)
                    if isinstance(loaded_ov, dict):
                        parsed_mat_ov = {
                            str(k): dict(v)
                            for k, v in loaded_ov.items()
                            if isinstance(k, str) and isinstance(v, dict)
                        }
                except ValueError:
                    parsed_mat_ov = {}
            raw_shower_json = fx_elem.get("shower_specs_json", "")
            parsed_shower_specs = None
            if raw_shower_json:
                try:
                    loaded_ss = json.loads(raw_shower_json)
                    if isinstance(loaded_ss, dict):
                        parsed_shower_specs = loaded_ss
                except ValueError:
                    parsed_shower_specs = None
            fx = Fixture(
                symbol_type=fx_elem.get("symbol_type", "base_cabinet"),
                x=_get_attr_float(fx_elem, "x", 0.0),
                y=_get_attr_float(fx_elem, "y", 0.0),
                width=_get_attr_float(fx_elem, "width", 24.0),
                depth=_get_attr_float(fx_elem, "depth", 24.0),
                height=_get_attr_float(fx_elem, "height", 34.5),
                rotation=_get_attr_float(fx_elem, "rotation", 0.0),
                elevation=_get_attr_float(fx_elem, "elevation", 0.0),
                mount_surface=fx_elem.get("mount_surface", "auto"),
                base_elevation=_get_attr_float(fx_elem, "base_elevation", 0.0),
                has_countertop=fx_elem.get("has_countertop", "False") == "True",
                countertop_overhang=_get_attr_float(fx_elem, "countertop_overhang", 0.0),
                countertop_thickness=_get_attr_float(fx_elem, "countertop_thickness", 1.5),
                countertop_material=fx_elem.get("countertop_material", "quartz"),
                has_backsplash=fx_elem.get("has_backsplash", "True") == "True",
                door_swing=fx_elem.get("door_swing", "left"),
                fill_color=_hex_to_rgb(fx_elem.get("fill_color", "")),
                countertop_color=_hex_to_rgb(fx_elem.get("countertop_color", "")),
                category=fx_elem.get("category", ""),
                identifier=fx_elem.get("identifier", ""),
                layer_id=fx_elem.get("layer_id", "") or "",
                material_overrides=parsed_mat_ov,
                custom_glb_path=fx_elem.get("custom_glb_path", "") or "",
                shower_specs=parsed_shower_specs,
            )
            _load_obj_meta(fx_elem, fx)
            canvas.fixtures.append(fx)

    # --- Restore Columns / Posts & Symmetry Constraints ---
    if hasattr(canvas, "columns"):
        canvas.columns.clear()
    else:
        canvas.columns = []
    cols_root = root.find("Columns")
    if cols_root is not None:
        for col_elem in cols_root.findall("Column"):
            col = Column(
                x=_get_attr_float(col_elem, "x", 0.0),
                y=_get_attr_float(col_elem, "y", 0.0),
                shape=col_elem.get("shape", "square"),
                width=_get_attr_float(col_elem, "width", 5.5),
                depth=_get_attr_float(col_elem, "depth", 5.5),
                height=_get_attr_float(col_elem, "height", 96.0),
                base_elevation=_get_attr_float(col_elem, "base_elevation", 0.0),
                rotation=_get_attr_float(col_elem, "rotation", 0.0),
                material=col_elem.get("material", "wood"),
                color=_hex_to_rgb(col_elem.get("color", "")),
                has_base_trim=col_elem.get("has_base_trim", "False") == "True",
                has_capital=col_elem.get("has_capital", "False") == "True",
                fit_to_roof=col_elem.get("fit_to_roof", "True") == "True",
                identifier=col_elem.get("identifier", ""),
                layer_id=col_elem.get("layer_id", "") or "",
            )
            _load_obj_meta(col_elem, col)
            canvas.columns.append(col)

    if hasattr(canvas, "column_constraints"):
        canvas.column_constraints.clear()
    else:
        canvas.column_constraints = []
    cc_root = root.find("ColumnConstraints")
    if cc_root is not None:
        for cc_elem in cc_root.findall("ColumnConstraint"):
            cc = ColumnConstraint(
                constraint_type=cc_elem.get("constraint_type", "center_on_door"),
                anchor_id=cc_elem.get("anchor_id", ""),
                column_a_id=cc_elem.get("column_a_id", ""),
                column_b_id=cc_elem.get("column_b_id", ""),
                along_offset=_get_attr_float(cc_elem, "along_offset", 24.0),
                perp_offset=_get_attr_float(cc_elem, "perp_offset", 0.0),
                identifier=cc_elem.get("identifier", ""),
            )
            canvas.column_constraints.append(cc)

    if hasattr(canvas, "parametric_constraints"):
        canvas.parametric_constraints.clear()
    else:
        canvas.parametric_constraints = []
    pc_root = root.find("ParametricConstraints")
    if pc_root is not None:
        for pc_elem in pc_root.findall("ParametricConstraint"):
            raw_ids = pc_elem.get("target_ids", "")
            target_ids = [tok.strip() for tok in raw_ids.split(",") if tok.strip()]
            pc = ParametricConstraint(
                rule_type=pc_elem.get("rule_type", "align_x"),
                target_ids=target_ids,
                value_in=_get_attr_float(pc_elem, "value_in", 0.0),
                label=pc_elem.get("label", ""),
                enabled=pc_elem.get("enabled", "True") == "True",
                identifier=pc_elem.get("identifier", ""),
            )
            canvas.parametric_constraints.append(pc)

    # --- Restore Beams ---
    if hasattr(canvas, "beams"):
        canvas.beams.clear()
    else:
        canvas.beams = []
    beams_root = root.find("Beams")
    if beams_root is not None:
        for b_elem in beams_root.findall("Beam"):
            beam = Beam(
                start=(
                    _get_attr_float(b_elem, "start_x", 0.0),
                    _get_attr_float(b_elem, "start_y", 0.0),
                ),
                end=(
                    _get_attr_float(b_elem, "end_x", 120.0),
                    _get_attr_float(b_elem, "end_y", 0.0),
                ),
                width=_get_attr_float(b_elem, "width", 5.5),
                depth=_get_attr_float(b_elem, "depth", 11.25),
                elevation=_get_attr_float(b_elem, "elevation", 84.75),
                beam_type=b_elem.get("beam_type", "load_bearing"),
                material=b_elem.get("material", "wood"),
                profile=b_elem.get("profile", "rectangular"),
                cantilever_start=_get_attr_float(b_elem, "cantilever_start", 0.0),
                cantilever_end=_get_attr_float(b_elem, "cantilever_end", 0.0),
                color=_hex_to_rgb(b_elem.get("color", "")),
                show_label=b_elem.get("show_label", "True") == "True",
                identifier=b_elem.get("identifier", ""),
                layer_id=b_elem.get("layer_id", "") or "",
            )
            _load_obj_meta(b_elem, beam)
            canvas.beams.append(beam)

    # --- Restore Railings / Guardrails ---
    if hasattr(canvas, "railings"):
        canvas.railings.clear()
    else:
        canvas.railings = []
    railings_root = root.find("Railings")
    if railings_root is not None:
        for r_elem in railings_root.findall("Railing"):
            rail = Railing(
                start=(
                    _get_attr_float(r_elem, "start_x", 0.0),
                    _get_attr_float(r_elem, "start_y", 0.0),
                ),
                end=(
                    _get_attr_float(r_elem, "end_x", 120.0),
                    _get_attr_float(r_elem, "end_y", 0.0),
                ),
                height=_get_attr_float(r_elem, "height", 36.0),
                elevation=_get_attr_float(r_elem, "elevation", 0.0),
                rail_width=_get_attr_float(r_elem, "rail_width", 3.5),
                post_size=_get_attr_float(r_elem, "post_size", 3.5),
                post_spacing=_get_attr_float(r_elem, "post_spacing", 72.0),
                baluster_spacing=_get_attr_float(r_elem, "baluster_spacing", 4.0),
                bottom_clearance=_get_attr_float(r_elem, "bottom_clearance", 3.5),
                style=r_elem.get("style", "baluster"),
                material=r_elem.get("material", "wood"),
                include_start_post=r_elem.get("include_start_post", "True") == "True",
                include_end_post=r_elem.get("include_end_post", "True") == "True",
                color=_hex_to_rgb(r_elem.get("color", "")),
                show_label=r_elem.get("show_label", "False") == "True",
                identifier=r_elem.get("identifier", ""),
                layer_id=r_elem.get("layer_id", "") or "",
            )
            _load_obj_meta(r_elem, rail)
            canvas.railings.append(rail)

    # --- Restore Custom 3D Assets ---
    ca_root = root.find("CustomAssets")
    if ca_root is not None:
        for ca_elem in ca_root.findall("CustomAsset"):
            glb_rel = _get_attr_text(ca_elem, "glb", "")
            glb_bytes = None
            if glb_rel and archive_reader is not None:
                glb_bytes = archive_reader(glb_rel)
            ca = CustomAsset(
                identifier=_get_attr_text(ca_elem, "identifier", ""),
                name=_get_attr_text(ca_elem, "name", "Custom 3D Asset"),
                glb_rel_path=glb_rel,
                x=_get_attr_float(ca_elem, "x", 0.0),
                y=_get_attr_float(ca_elem, "y", 0.0),
                z=_get_attr_float(ca_elem, "z", 0.0),
                rotation=_get_attr_float(ca_elem, "rotation", 0.0),
                scale=(
                    _get_attr_float(ca_elem, "scale_x", 1.0),
                    _get_attr_float(ca_elem, "scale_y", 1.0),
                    _get_attr_float(ca_elem, "scale_z", 1.0),
                ),
                silhouette_2d=_parse_silhouette_2d(_get_attr_text(ca_elem, "silhouette_2d", "")),
                glb_bytes=glb_bytes,
                level_id=_get_attr_text(ca_elem, "level_id", ""),
                layer_id=_get_attr_text(ca_elem, "layer_id", ""),
            )
            _load_obj_meta(ca_elem, ca)
            canvas.custom_assets.append(ca)
    if canvas.custom_assets:
        esk_archive.materialize_project_assets(canvas)

    # Restore 3D viewport state & saved camera views from standalone XML when present
    v3d_elem = root.find("Views3D")
    if v3d_elem is not None and v3d_elem.text:
        try:
            loaded_v3d = json.loads(v3d_elem.text)
            if isinstance(loaded_v3d, dict):
                canvas.views_3d = loaded_v3d
        except (json.JSONDecodeError, ValueError, TypeError) as exc:
            warnings.warn(f"Could not parse <Views3D>: {exc}", UserWarning)

    # --- Restore Holes (derived) ---
    # Saved <Holes> only record the source link; geometry is recomputed from
    # the sources, so holes whose source no longer exists simply vanish.
    canvas.cut_lower_ceiling_under_stairs = (
        root.get("cut_lower_ceiling_under_stairs", "False") == "True")
    canvas.north_angle = _get_attr_float(root, "north_angle", 0.0) % 360.0
    canvas.ghost_level_id = root.get("ghost_level_id", "") or None
    canvas.ghost_opacity = max(0.05, min(0.80, _get_attr_float(root, "ghost_opacity", 0.25)))
    for room in canvas.rooms:
        room.holes = []
    sync_stair_holes(canvas)

    # Rebuild canvas.existing_ids from all loaded objects
    loaded_ids = []
    for level_obj in getattr(canvas, "levels", []):
        if getattr(level_obj, "id", ""):
            loaded_ids.append(level_obj.id)
    for layer_obj in getattr(canvas, "layers", []):
        if getattr(layer_obj, "id", ""):
            loaded_ids.append(layer_obj.id)
    for wall_set in getattr(canvas, "wall_sets", []):
        for wall_obj in wall_set:
            if getattr(wall_obj, "identifier", ""):
                loaded_ids.append(wall_obj.identifier)
    for room_obj in getattr(canvas, "rooms", []):
        if getattr(room_obj, "identifier", ""):
            loaded_ids.append(room_obj.identifier)
        for hole_obj in getattr(room_obj, "holes", []):
            if getattr(hole_obj, "identifier", ""):
                loaded_ids.append(hole_obj.identifier)
    for _, door_obj, _ in getattr(canvas, "doors", []):
        if getattr(door_obj, "identifier", ""):
            loaded_ids.append(door_obj.identifier)
    for _, win_obj, _ in getattr(canvas, "windows", []):
        if getattr(win_obj, "identifier", ""):
            loaded_ids.append(win_obj.identifier)
    for list_name in (
        "texts",
        "dimensions",
        "dimension_chains",
        "leader_callouts",
        "circles",
        "arcs",
        "stairs",
        "floor_openings",
        "fixtures",
        "columns",
        "column_constraints",
        "parametric_constraints",
        "beams",
        "custom_assets",
        "blueprints",
        "groups",
    ):
        for obj in getattr(canvas, list_name, []):
            if getattr(obj, "identifier", ""):
                loaded_ids.append(obj.identifier)
    for poly_set in getattr(canvas, "polyline_sets", []):
        for pl_obj in poly_set:
            if getattr(pl_obj, "identifier", ""):
                loaded_ids.append(pl_obj.identifier)
    for roof_obj in getattr(canvas, "roofs", []):
        if getattr(roof_obj, "identifier", ""):
            loaded_ids.append(roof_obj.identifier)
        for rl_obj in getattr(roof_obj, "manual_lines", []):
            if getattr(rl_obj, "identifier", ""):
                loaded_ids.append(rl_obj.identifier)
        for rl_obj in getattr(roof_obj, "solved_lines", []):
            if getattr(rl_obj, "identifier", ""):
                loaded_ids.append(rl_obj.identifier)
    canvas.existing_ids = loaded_ids

    # Restore TakeoffEngine project state (backwards-compatible with older XML files)
    default_ts = {
        "assumptions": {},
        "overrides": {},
        "custom_items": [],
        "reference": None,
    }
    ts_elem = root.find("TakeoffState")
    if ts_elem is not None and ts_elem.text:
        try:
            loaded_ts = json.loads(ts_elem.text)
            if isinstance(loaded_ts, dict):
                default_ts.update(loaded_ts)
        except (ValueError, TypeError):
            pass
    canvas.takeoff_state = default_ts

    # Load print / PDF plot settings
    canvas.print_settings = None
    ps_elem = root.find("PrintSettings")
    if ps_elem is not None and ps_elem.text:
        try:
            loaded_ps = json.loads(ps_elem.text)
            if isinstance(loaded_ps, dict):
                canvas.print_settings = loaded_ps
        except (ValueError, TypeError):
            pass

    # Restore opaque plugin XML/string extensions non-destructively
    restored_xml_ext: dict[str, str] = {}
    pe_elem = root.find("PluginExtensions")
    if pe_elem is not None:
        for ext_child in pe_elem.findall("Extension"):
            ext_id = ext_child.get("id", "").strip()
            if ext_id and ext_child.text is not None:
                restored_xml_ext[ext_id] = ext_child.text
    canvas.plugin_xml_extensions = restored_xml_ext

    # Restore 2D canvas viewport (backwards-compatible with legacy files)
    xml_vp = None
    if (
        "canvas_zoom" in root.attrib
        and "canvas_offset_x" in root.attrib
        and "canvas_offset_y" in root.attrib
    ):
        try:
            xml_vp = normalize_viewport(
                float(root.attrib["canvas_zoom"]),
                float(root.attrib["canvas_offset_x"]),
                float(root.attrib["canvas_offset_y"]),
            )
        except (ValueError, TypeError):
            xml_vp = None
    canvas._loaded_xml_viewport = xml_vp
    if xml_vp is not None:
        apply_canvas_viewport(canvas, xml_vp)
    else:
        reset_canvas_viewport(canvas)

    # Return the saved window size.
    return window_width, window_height

