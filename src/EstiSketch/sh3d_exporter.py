"""Headless Sweet Home 3D (``.sh3d``) ZIP + ``Home.xml`` exporter.

Converts an EstiSketch ``CanvasArea`` (or compatible duck-typed object in
model **inches**) into a Sweet Home 3D archive containing ``Home.xml`` (in
**centimeters** and **radians**), lightweight Wavefront ``.obj`` placeholder
meshes, and embedded blueprint image payloads. Strictly free of GTK/Cairo.
"""

from __future__ import annotations

import math
from pathlib import Path
import xml.etree.ElementTree as ET
import zipfile

from .geometry.arc_wall import (
    arc_wall_params,
    arc_wall_point,
    arc_wall_tangent,
    is_curved_wall,
)

IN_TO_CM = 2.54
CM_TO_IN = 1.0 / IN_TO_CM

# Lightweight valid Wavefront .obj unit solids (centered in X/Z, base at Y=0..1)
_UNIT_BOX_OBJ = """# EstiSketch unit box placeholder for Sweet Home 3D
v -0.5 0.0 -0.5
v  0.5 0.0 -0.5
v  0.5 0.0  0.5
v -0.5 0.0  0.5
v -0.5 1.0 -0.5
v  0.5 1.0 -0.5
v  0.5 1.0  0.5
v -0.5 1.0  0.5
f 1 2 3 4
f 5 8 7 6
f 1 5 6 2
f 2 6 7 3
f 3 7 8 4
f 4 8 5 1
"""

_UNIT_DOOR_OBJ = """# EstiSketch unit door leaf placeholder for Sweet Home 3D
v -0.5 0.0 -0.1
v  0.5 0.0 -0.1
v  0.5 0.0  0.1
v -0.5 0.0  0.1
v -0.5 1.0 -0.1
v  0.5 1.0 -0.1
v  0.5 1.0  0.1
v -0.5 1.0  0.1
f 1 2 3 4
f 5 8 7 6
f 1 5 6 2
f 2 6 7 3
f 3 7 8 4
f 4 8 5 1
"""

_UNIT_WINDOW_OBJ = """# EstiSketch unit window placeholder for Sweet Home 3D
v -0.5 0.0 -0.15
v  0.5 0.0 -0.15
v  0.5 0.0  0.15
v -0.5 0.0  0.15
v -0.5 1.0 -0.15
v  0.5 1.0 -0.15
v  0.5 1.0  0.15
v -0.5 1.0  0.15
f 1 2 3 4
f 5 8 7 6
f 1 5 6 2
f 2 6 7 3
f 3 7 8 4
f 4 8 5 1
"""

_UNIT_STAIR_OBJ = """# EstiSketch unit stair placeholder for Sweet Home 3D
v -0.5 0.0 -0.5
v  0.5 0.0 -0.5
v  0.5 0.0  0.5
v -0.5 0.0  0.5
v -0.5 1.0 -0.5
v  0.5 1.0 -0.5
v  0.5 1.0  0.5
v -0.5 1.0  0.5
f 1 2 3 4
f 5 8 7 6
f 1 5 6 2
f 2 6 7 3
f 3 7 8 4
f 4 8 5 1
"""

_EMBEDDED_MODELS: dict[str, bytes] = {
    "models/unit_box.obj": _UNIT_BOX_OBJ.encode("utf-8"),
    "models/unit_door.obj": _UNIT_DOOR_OBJ.encode("utf-8"),
    "models/unit_window.obj": _UNIT_WINDOW_OBJ.encode("utf-8"),
    "models/unit_stair.obj": _UNIT_STAIR_OBJ.encode("utf-8"),
}

_DOOR_NAMES: dict[str, str] = {
    "single": "Door",
    "double": "Double French Door",
    "sliding": "Sliding Door",
    "pocket": "Pocket Door",
    "bi-fold": "Bi-Fold Door",
    "double bi-fold": "Double Bi-Fold Door",
    "frame": "Door Frame",
    "garage": "Garage Door",
}

_WINDOW_NAMES: dict[str, str] = {
    "sliding": "Sliding Window",
    "fixed": "Fixed Window",
    "double-hung": "Double-Hung Window",
}


def _fmt(val: float) -> str:
    return f"{float(val):.4f}"


def _rgb_to_sh3d_argb(color: object) -> str | None:
    """Convert an RGB float tuple ``(r, g, b)`` in ``0..1`` to ``#FFRRGGBB``."""
    if not isinstance(color, (tuple, list)) or len(color) < 3:
        return None
    r = max(0, min(255, round(float(color[0]) * 255.0)))
    g = max(0, min(255, round(float(color[1]) * 255.0)))
    b = max(0, min(255, round(float(color[2]) * 255.0)))
    return f"#FF{r:02X}{g:02X}{b:02X}"


def _add_property(parent: ET.Element, name: str, value: str) -> None:
    prop = ET.SubElement(parent, "property")
    prop.set("name", name)
    prop.set("value", str(value))


def _guess_image_ext(image_data: bytes, orig_path: str = "") -> str:
    if image_data.startswith(b"\x89PNG\r\n\x1a\n"):
        return ".png"
    if image_data.startswith(b"\xff\xd8\xff"):
        return ".jpg"
    ext = Path(orig_path).suffix.lower() if orig_path else ""
    if ext in (".png", ".jpg", ".jpeg", ".gif", ".bmp"):
        return ext
    return ".png"


def _compute_stair_center_and_size(stair: object) -> tuple[float, float, float, float]:
    """Return ``(cx_in, cy_in, width_in, depth_in)`` in EstiSketch inches."""
    sx, sy = getattr(stair, "start_point", (0.0, 0.0))
    angle = float(getattr(stair, "direction_angle", 0.0) or 0.0)
    w = max(12.0, float(getattr(stair, "width", 36.0) or 36.0))
    run = max(12.0, float(getattr(stair, "total_run", 120.0) or 120.0))
    stair_type = str(getattr(stair, "stair_type", "straight") or "straight").lower()
    landing = max(w, float(getattr(stair, "landing_depth", w) or w))

    if stair_type == "l-shaped":
        half_run = run * 0.55
        cx_local = half_run * 0.5
        cy_local = 0.0
        fp_depth = half_run + landing
        fp_width = w
    elif stair_type == "u-shaped":
        half_run = run * 0.5
        cx_local = half_run * 0.5
        cy_local = 0.0
        fp_depth = half_run + landing
        fp_width = w * 2.0 + 6.0
    elif stair_type == "spiral":
        outer = max(w, float(getattr(stair, "inner_radius", 6.0) or 6.0) + w)
        return (float(sx), float(sy), outer * 2.0, outer * 2.0)
    else:
        cx_local = run * 0.5
        cy_local = 0.0
        fp_depth = run
        fp_width = w

    cx = float(sx) + cx_local * math.cos(angle) - cy_local * math.sin(angle)
    cy = float(sy) + cx_local * math.sin(angle) + cy_local * math.cos(angle)
    return (cx, cy, fp_width, fp_depth)


def build_sh3d_home_xml(canvas: object) -> tuple[ET.Element, dict[str, bytes]]:
    """Build a Sweet Home 3D ``<home>`` XML tree and embedded archive assets."""
    archive_files: dict[str, bytes] = {}
    used_models: set[str] = set()

    cfg = getattr(canvas, "config", None)
    default_wall_h_in = float(getattr(cfg, "DEFAULT_WALL_HEIGHT", 96.0) or 96.0)

    root = ET.Element("home")
    root.set("version", "7")
    root.set("name", "EstiSketch Export")
    root.set("wallHeight", _fmt(default_wall_h_in * IN_TO_CM))

    layers = list(getattr(canvas, "layers", []) or [])
    levels = list(getattr(canvas, "levels", []) or [])
    layer_to_level: dict[str, str] = {
        str(getattr(layer, "id", "")): str(getattr(layer, "level_id", "") or "")
        for layer in layers
    }
    valid_level_ids = {str(getattr(lv, "id", "")) for lv in levels if getattr(lv, "id", "")}
    default_level_id = str(getattr(levels[0], "id", "")) if levels else ""

    def _level_for_obj(obj: object) -> str:
        lay_id = str(getattr(obj, "layer_id", "") or "")
        lv_id = layer_to_level.get(lay_id, "")
        if lv_id and lv_id in valid_level_ids:
            return lv_id
        return default_level_id

    # 1. Levels
    for lv in levels:
        lv_id = str(getattr(lv, "id", ""))
        if not lv_id:
            continue
        lv_elem = ET.SubElement(root, "level")
        lv_elem.set("id", lv_id)
        lv_elem.set("name", str(getattr(lv, "name", "Level")))
        lv_elem.set("elevation", _fmt(float(getattr(lv, "elevation", 0.0) or 0.0) * IN_TO_CM))
        lv_elem.set(
            "floorThickness",
            _fmt(float(getattr(lv, "floor_thickness", 10.0) or 10.0) * IN_TO_CM),
        )
        lv_elem.set("height", _fmt(float(getattr(lv, "height", 96.0) or 96.0) * IN_TO_CM))

    # 2. Compass
    north_deg = float(getattr(canvas, "north_angle", 0.0) or 0.0)
    compass_elem = ET.SubElement(root, "compass")
    compass_elem.set("x", "0.0")
    compass_elem.set("y", "0.0")
    compass_elem.set("diameter", "120.0")
    compass_elem.set("northDirection", f"{math.radians(north_deg):.6f}")
    compass_elem.set("visible", "true")

    # 3. Background blueprint image (Sweet Home 3D supports one active backgroundImage per home)
    for idx, bp in enumerate(getattr(canvas, "blueprints", []) or []):
        raw_bytes = getattr(bp, "image_data", b"")
        if not isinstance(raw_bytes, (bytes, bytearray)) or not raw_bytes:
            continue
        ext = _guess_image_ext(bytes(raw_bytes), str(getattr(bp, "image_path", "") or ""))
        rel_img = f"images/blueprint_{idx}{ext}"
        archive_files[rel_img] = bytes(raw_bytes)
        scale_x = max(1e-6, float(getattr(bp, "scale_x", 1.0) or 1.0))
        scale_y = max(1e-6, float(getattr(bp, "scale_y", scale_x) or scale_x))
        bp_x = float(getattr(bp, "x", 0.0) or 0.0)
        bp_y = float(getattr(bp, "y", 0.0) or 0.0)

        bg_elem = ET.SubElement(root, "backgroundImage")
        bg_elem.set("image", rel_img)
        bg_elem.set("scaleDistance", _fmt(100.0 * scale_x * IN_TO_CM))
        bg_elem.set("scaleDistanceXStart", "0.0")
        bg_elem.set("scaleDistanceYStart", "0.0")
        bg_elem.set("scaleDistanceXEnd", "100.0")
        bg_elem.set("scaleDistanceYEnd", "0.0")
        bg_elem.set("xOrigin", _fmt(-bp_x / scale_x))
        bg_elem.set("yOrigin", _fmt(-bp_y / scale_y))
        bg_elem.set("visible", "true" if getattr(bp, "visible", True) else "false")
        _add_property(bg_elem, "estisketch:x", _fmt(bp_x))
        _add_property(bg_elem, "estisketch:y", _fmt(bp_y))
        _add_property(bg_elem, "estisketch:scaleX", f"{scale_x:.8f}")
        _add_property(bg_elem, "estisketch:scaleY", f"{scale_y:.8f}")
        _add_property(
            bg_elem, "estisketch:rotation", _fmt(float(getattr(bp, "rotation", 0.0) or 0.0))
        )
        _add_property(
            bg_elem, "estisketch:opacity", _fmt(float(getattr(bp, "opacity", 0.5) or 0.5))
        )
        _add_property(bg_elem, "estisketch:levelId", str(getattr(bp, "level_id", "") or ""))
        break

    # 4. Walls
    all_walls: list[object] = []
    for wall_set in getattr(canvas, "wall_sets", []) or []:
        for wall in wall_set:
            if getattr(wall, "symbolic", False):
                continue
            all_walls.append(wall)
            w_elem = ET.SubElement(root, "wall")
            w_elem.set("id", str(getattr(wall, "identifier", "") or ""))
            w_elem.set("xStart", _fmt(float(wall.start[0]) * IN_TO_CM))
            w_elem.set("yStart", _fmt(float(wall.start[1]) * IN_TO_CM))
            w_elem.set("xEnd", _fmt(float(wall.end[0]) * IN_TO_CM))
            w_elem.set("yEnd", _fmt(float(wall.end[1]) * IN_TO_CM))
            w_elem.set("thickness", _fmt(float(getattr(wall, "width", 5.5) or 5.5) * IN_TO_CM))
            h_start = float(getattr(wall, "height", default_wall_h_in) or default_wall_h_in)
            h_end = float(getattr(wall, "height_at_end", h_start) or h_start)
            w_elem.set("height", _fmt(h_start * IN_TO_CM))
            if abs(h_end - h_start) > 1e-4:
                w_elem.set("heightAtEnd", _fmt(h_end * IN_TO_CM))

            lv_id = _level_for_obj(wall)
            if lv_id:
                w_elem.set("level", lv_id)

            if is_curved_wall(wall):
                params = arc_wall_params(wall)
                if params is not None:
                    _cx, _cy, _r, _start_a, angle_diff = params
                    w_elem.set("arcExtent", f"{-angle_diff:.6f}")

            l_col = _rgb_to_sh3d_argb(getattr(wall, "left_color", None))
            r_col = _rgb_to_sh3d_argb(getattr(wall, "right_color", None))
            if l_col:
                w_elem.set("leftSideColor", l_col)
            if r_col:
                w_elem.set("rightSideColor", r_col)

            if bool(getattr(wall, "left_baseboard", False)):
                bb_l = ET.SubElement(w_elem, "leftSideBaseboard")
                bb_l.set("thickness", "1.5")
                bb_l.set("height", "10.0")
            if bool(getattr(wall, "right_baseboard", False)):
                bb_r = ET.SubElement(w_elem, "rightSideBaseboard")
                bb_r.set("thickness", "1.5")
                bb_r.set("height", "10.0")

            _add_property(
                w_elem,
                "estisketch:exteriorWall",
                "true" if bool(getattr(wall, "exterior_wall", False)) else "false",
            )
            _add_property(
                w_elem,
                "estisketch:leftFinish",
                str(getattr(wall, "left_finish", "Drywall") or "Drywall"),
            )
            _add_property(
                w_elem,
                "estisketch:rightFinish",
                str(getattr(wall, "right_finish", "Drywall") or "Drywall"),
            )

    # 5. Rooms
    for room in getattr(canvas, "rooms", []) or []:
        pts = list(getattr(room, "points", []) or [])
        if len(pts) < 3:
            continue
        r_elem = ET.SubElement(root, "room")
        r_elem.set("id", str(getattr(room, "identifier", "") or ""))
        room_name = str(getattr(room, "name", "") or getattr(room, "custom_name", "") or "")
        if room_name:
            r_elem.set("name", room_name)
        lv_id = _level_for_obj(room)
        if lv_id:
            r_elem.set("level", lv_id)
        r_elem.set("nameVisible", "true" if getattr(room, "show_tag", True) else "false")
        r_elem.set("areaVisible", "true" if getattr(room, "show_area", True) else "false")
        for px, py in pts:
            pt_elem = ET.SubElement(r_elem, "point")
            pt_elem.set("x", _fmt(float(px) * IN_TO_CM))
            pt_elem.set("y", _fmt(float(py) * IN_TO_CM))

        _add_property(
            r_elem,
            "estisketch:roomType",
            str(getattr(room, "room_type", "undefined") or "undefined"),
        )
        room_num = str(getattr(room, "room_number", "") or "").strip()
        if room_num:
            _add_property(r_elem, "estisketch:roomNumber", room_num)
        _add_property(
            r_elem, "estisketch:floorType", str(getattr(room, "floor_type", "default") or "default")
        )
        _add_property(
            r_elem, "estisketch:floorPattern", str(getattr(room, "floor_pattern", "none") or "none")
        )
        _add_property(
            r_elem,
            "estisketch:showPerimeter",
            "true" if bool(getattr(room, "show_perimeter", False)) else "false",
        )
        _add_property(
            r_elem,
            "estisketch:isSlab",
            "true" if bool(getattr(room, "is_slab", False)) else "false",
        )

    # 6. Doors & Windows
    def _opening_pose_on_wall(wall: object, ratio: float) -> tuple[float, float, float]:
        t = max(0.0, min(1.0, float(ratio)))
        if is_curved_wall(wall):
            px, py = arc_wall_point(wall, t)
            tx, ty = arc_wall_tangent(wall, t)
            return (px, py, math.atan2(ty, tx))
        x1, y1 = wall.start
        x2, y2 = wall.end
        px = float(x1) + t * (float(x2) - float(x1))
        py = float(y1) + t * (float(y2) - float(y1))
        return (px, py, math.atan2(float(y2) - float(y1), float(x2) - float(x1)))

    for host_wall, door, ratio in getattr(canvas, "doors", []) or []:
        px, py, angle = _opening_pose_on_wall(host_wall, ratio)
        door_type = str(getattr(door, "door_type", "single") or "single")
        dw_elem = ET.SubElement(root, "doorOrWindow")
        dw_elem.set("id", str(getattr(door, "identifier", "") or ""))
        dw_elem.set("name", _DOOR_NAMES.get(door_type, "Door"))
        dw_elem.set("x", _fmt(px * IN_TO_CM))
        dw_elem.set("y", _fmt(py * IN_TO_CM))
        dw_elem.set("width", _fmt(float(getattr(door, "width", 36.0) or 36.0) * IN_TO_CM))
        dw_elem.set(
            "depth",
            _fmt(max(4.0, float(getattr(host_wall, "width", 5.5) or 5.5)) * IN_TO_CM),
        )
        dw_elem.set("height", _fmt(float(getattr(door, "height", 80.0) or 80.0) * IN_TO_CM))
        dw_elem.set("elevation", "0.0")
        dw_elem.set("angle", f"{angle:.6f}")
        dw_elem.set("boundToWall", "true")
        dw_elem.set("cutOutShape", "M0,0 v1 h1 v-1 z")
        dw_elem.set("model", "models/unit_door.obj")
        used_models.add("models/unit_door.obj")
        if str(getattr(door, "swing", "left") or "left").lower() == "right":
            dw_elem.set("modelMirrored", "true")
        lv_id = _level_for_obj(door) or _level_for_obj(host_wall)
        if lv_id:
            dw_elem.set("level", lv_id)
        _add_property(dw_elem, "estisketch:doorType", door_type)
        _add_property(dw_elem, "estisketch:swing", str(getattr(door, "swing", "left") or "left"))
        _add_property(
            dw_elem,
            "estisketch:orientation",
            str(getattr(door, "orientation", "inswing") or "inswing"),
        )

    for host_wall, win, ratio in getattr(canvas, "windows", []) or []:
        px, py, angle = _opening_pose_on_wall(host_wall, ratio)
        win_type = str(getattr(win, "window_type", "sliding") or "sliding")
        dw_elem = ET.SubElement(root, "doorOrWindow")
        dw_elem.set("id", str(getattr(win, "identifier", "") or ""))
        dw_elem.set("name", _WINDOW_NAMES.get(win_type, "Window"))
        dw_elem.set("x", _fmt(px * IN_TO_CM))
        dw_elem.set("y", _fmt(py * IN_TO_CM))
        dw_elem.set("width", _fmt(float(getattr(win, "width", 48.0) or 48.0) * IN_TO_CM))
        dw_elem.set(
            "depth",
            _fmt(max(4.0, float(getattr(host_wall, "width", 5.5) or 5.5)) * IN_TO_CM),
        )
        dw_elem.set("height", _fmt(float(getattr(win, "height", 36.0) or 36.0) * IN_TO_CM))
        dw_elem.set("elevation", _fmt(36.0 * IN_TO_CM))
        dw_elem.set("angle", f"{angle:.6f}")
        dw_elem.set("boundToWall", "true")
        dw_elem.set("cutOutShape", "M0,0 v1 h1 v-1 z")
        dw_elem.set("model", "models/unit_window.obj")
        used_models.add("models/unit_window.obj")
        lv_id = _level_for_obj(win) or _level_for_obj(host_wall)
        if lv_id:
            dw_elem.set("level", lv_id)
        _add_property(dw_elem, "estisketch:windowType", win_type)

    # 7. Fixtures, Cabinetry & Furniture
    for fx in getattr(canvas, "fixtures", []) or []:
        sym = str(getattr(fx, "symbol_type", "base_cabinet") or "base_cabinet")
        disp = str(getattr(fx, "custom_name", "") or "").strip() or sym.replace("_", " ").title()
        fx_elem = ET.SubElement(root, "pieceOfFurniture")
        fx_elem.set("id", str(getattr(fx, "identifier", "") or ""))
        fx_elem.set("name", disp)
        fx_elem.set("x", _fmt(float(getattr(fx, "x", 0.0) or 0.0) * IN_TO_CM))
        fx_elem.set("y", _fmt(float(getattr(fx, "y", 0.0) or 0.0) * IN_TO_CM))
        fx_elem.set("width", _fmt(float(getattr(fx, "width", 24.0) or 24.0) * IN_TO_CM))
        fx_elem.set("depth", _fmt(float(getattr(fx, "depth", 24.0) or 24.0) * IN_TO_CM))
        fx_elem.set("height", _fmt(float(getattr(fx, "height", 34.5) or 34.5) * IN_TO_CM))
        fx_elem.set("elevation", _fmt(float(getattr(fx, "elevation", 0.0) or 0.0) * IN_TO_CM))
        fx_elem.set("angle", f"{math.radians(float(getattr(fx, 'rotation', 0.0) or 0.0)):.6f}")
        fx_elem.set("model", "models/unit_box.obj")
        used_models.add("models/unit_box.obj")
        lv_id = _level_for_obj(fx)
        if lv_id:
            fx_elem.set("level", lv_id)
        _add_property(fx_elem, "estisketch:symbolType", sym)
        mount = str(getattr(fx, "mount_surface", "auto") or "auto")
        _add_property(fx_elem, "estisketch:mountSurface", mount)
        if getattr(fx, "custom_name", ""):
            _add_property(fx_elem, "estisketch:customName", str(fx.custom_name))

    # 8. Stairs (stored as <pieceOfFurniture> with staircaseCutOutShape in SH3D)
    for stair in getattr(canvas, "stairs", []) or []:
        cx, cy, fp_w, fp_d = _compute_stair_center_and_size(stair)
        st_elem = ET.SubElement(root, "pieceOfFurniture")
        st_elem.set("id", str(getattr(stair, "identifier", "") or ""))
        st_name = str(getattr(stair, "custom_name", "") or "").strip() or "Staircase"
        st_elem.set("name", st_name)
        st_elem.set("x", _fmt(cx * IN_TO_CM))
        st_elem.set("y", _fmt(cy * IN_TO_CM))
        st_elem.set("width", _fmt(fp_w * IN_TO_CM))
        st_elem.set("depth", _fmt(fp_d * IN_TO_CM))
        st_elem.set("height", _fmt(float(getattr(stair, "total_rise", 106.0) or 106.0) * IN_TO_CM))
        st_elem.set("elevation", "0.0")
        st_elem.set("angle", f"{float(getattr(stair, 'direction_angle', 0.0) or 0.0):.6f}")
        st_elem.set("staircaseCutOutShape", "M0,0 v1 h1 v-1 z")
        st_elem.set("model", "models/unit_stair.obj")
        used_models.add("models/unit_stair.obj")
        lv_id = str(getattr(stair, "start_level_id", "") or "") or _level_for_obj(stair)
        if lv_id:
            st_elem.set("level", lv_id)

        sx, sy = getattr(stair, "start_point", (0.0, 0.0))
        _add_property(st_elem, "estisketch:stairType", str(getattr(stair, "stair_type", "straight")))
        _add_property(st_elem, "estisketch:numSteps", str(int(getattr(stair, "num_steps", 14) or 14)))
        _add_property(
            st_elem, "estisketch:treadDepth", _fmt(float(getattr(stair, "tread_depth", 11.0) or 11.0))
        )
        _add_property(
            st_elem, "estisketch:stairWidth", _fmt(float(getattr(stair, "width", 36.0) or 36.0))
        )
        _add_property(
            st_elem, "estisketch:totalRun", _fmt(float(getattr(stair, "total_run", 143.0) or 143.0))
        )
        _add_property(
            st_elem, "estisketch:turnDirection", str(getattr(stair, "turn_direction", "left") or "left")
        )
        _add_property(
            st_elem,
            "estisketch:landingDepth",
            _fmt(float(getattr(stair, "landing_depth", 36.0) or 36.0)),
        )
        _add_property(st_elem, "estisketch:startX", _fmt(float(sx)))
        _add_property(st_elem, "estisketch:startY", _fmt(float(sy)))
        _add_property(
            st_elem, "estisketch:endLevelId", str(getattr(stair, "end_level_id", "") or "")
        )
        _add_property(
            st_elem,
            "estisketch:openingClearance",
            _fmt(float(getattr(stair, "opening_clearance", 0.0) or 0.0)),
        )

    # 9. Dimensions & Dimension Chains
    def _emit_dimension(
        dim_id: str,
        p1: tuple[float, float],
        p2: tuple[float, float],
        offset_in: float,
        lv_id: str,
    ) -> None:
        d_elem = ET.SubElement(root, "dimensionLine")
        if dim_id:
            d_elem.set("id", dim_id)
        d_elem.set("xStart", _fmt(float(p1[0]) * IN_TO_CM))
        d_elem.set("yStart", _fmt(float(p1[1]) * IN_TO_CM))
        d_elem.set("xEnd", _fmt(float(p2[0]) * IN_TO_CM))
        d_elem.set("yEnd", _fmt(float(p2[1]) * IN_TO_CM))
        d_elem.set("offset", _fmt(float(offset_in) * IN_TO_CM))
        if lv_id:
            d_elem.set("level", lv_id)

    for dim in getattr(canvas, "dimensions", []) or []:
        _emit_dimension(
            str(getattr(dim, "identifier", "") or ""),
            tuple(dim.start),
            tuple(dim.end),
            float(getattr(dim, "offset", 18.0) or 18.0),
            _level_for_obj(dim),
        )

    for chain in getattr(canvas, "dimension_chains", []) or []:
        pts = chain.get_sorted_points() if hasattr(chain, "get_sorted_points") else list(chain.points)
        lv_id = _level_for_obj(chain)
        off = float(getattr(chain, "offset", 18.0) or 18.0)
        for seg_idx in range(len(pts) - 1):
            _emit_dimension("", pts[seg_idx], pts[seg_idx + 1], off, lv_id)

    # 10. Text Labels
    for txt in getattr(canvas, "texts", []) or []:
        t_elem = ET.SubElement(root, "label")
        t_elem.set("id", str(getattr(txt, "identifier", "") or ""))
        t_elem.set("x", _fmt(float(getattr(txt, "x", 0.0) or 0.0) * IN_TO_CM))
        t_elem.set("y", _fmt(float(getattr(txt, "y", 0.0) or 0.0) * IN_TO_CM))
        rot_deg = float(getattr(txt, "rotation", 0.0) or 0.0)
        if abs(rot_deg) > 1e-6:
            t_elem.set("angle", f"{math.radians(rot_deg):.6f}")
        lv_id = _level_for_obj(txt)
        if lv_id:
            t_elem.set("level", lv_id)
        text_node = ET.SubElement(t_elem, "text")
        text_node.text = str(getattr(txt, "content", "") or "")
        style_node = ET.SubElement(t_elem, "textStyle")
        font_sz_pt = float(getattr(txt, "font_size", 12.0) or 12.0)
        style_node.set("fontSize", _fmt(font_sz_pt * 1.5))

    # 11. Polylines
    for poly_set in getattr(canvas, "polyline_sets", []) or []:
        if not poly_set:
            continue
        first_pl = poly_set[0]
        pl_elem = ET.SubElement(root, "polyline")
        pl_elem.set("id", str(getattr(first_pl, "identifier", "") or ""))
        style = str(getattr(first_pl, "style", "solid") or "solid").lower()
        pl_elem.set("dashStyle", "DASH" if style == "dashed" else "SOLID")
        col_hex = _rgb_to_sh3d_argb(getattr(first_pl, "color", (0.0, 0.0, 0.0)))
        if col_hex:
            pl_elem.set("color", col_hex)
        lv_id = _level_for_obj(first_pl)
        if lv_id:
            pl_elem.set("level", lv_id)
        pts_chain: list[tuple[float, float]] = [tuple(first_pl.start)]
        for seg in poly_set:
            pts_chain.append(tuple(seg.end))
        for px, py in pts_chain:
            pt_elem = ET.SubElement(pl_elem, "point")
            pt_elem.set("x", _fmt(float(px) * IN_TO_CM))
            pt_elem.set("y", _fmt(float(py) * IN_TO_CM))

    for model_path in sorted(used_models):
        if model_path in _EMBEDDED_MODELS:
            archive_files[model_path] = _EMBEDDED_MODELS[model_path]

    return root, archive_files


def export_sh3d(canvas: object, filepath: str | Path) -> int:
    """Export ``canvas`` to a Sweet Home 3D ``.sh3d`` ZIP archive and return file size."""
    dest = Path(filepath)
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = dest.with_suffix(dest.suffix + ".tmp")

    root, archive_files = build_sh3d_home_xml(canvas)
    xml_bytes = ET.tostring(root, encoding="utf-8", xml_declaration=True)

    with zipfile.ZipFile(tmp_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("Home.xml", xml_bytes)
        for rel_path, payload in sorted(archive_files.items()):
            zf.writestr(rel_path, payload)

    tmp_path.replace(dest)
    return dest.stat().st_size
