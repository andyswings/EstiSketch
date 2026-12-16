"""Sculptural headless Blender 5.3 mesh builders & glTF 2.0 `.glb` export utilities.

All builders follow EstiSketch's local coordinate convention (meters, Z-up):
- ``-Y`` faces forward into the room.
- ``+Y`` faces backward against the host wall.
- ``-X`` / ``+X`` are left / right.
- Final exported `.glb` is bottom-centered (`center_x == 0`, `center_y == 0`, `z_min == 0`).
"""

from __future__ import annotations

import math
from pathlib import Path
from typing import Iterable, Sequence

import bmesh
import bpy
from mathutils import Matrix, Vector


def reset_scene() -> None:
    """Clear all objects and orphan data-blocks in Blender before generating an asset."""
    bpy.ops.wm.read_factory_settings(use_empty=True)


def _link_obj(name: str, mesh: bpy.types.Mesh, mat: bpy.types.Material | None = None) -> bpy.types.Object:
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(obj)
    if mat is not None:
        if len(obj.data.materials) == 0:
            obj.data.materials.append(mat)
        else:
            obj.data.materials[0] = mat
    return obj


def _set_smooth(mesh: bpy.types.Mesh, smooth: bool = True) -> None:
    for poly in mesh.polygons:
        poly.use_smooth = smooth


def add_beveled_box(
    name: str,
    center: tuple[float, float, float],
    size: tuple[float, float, float],
    *,
    bevel: float = 0.014,
    segments: int = 3,
    mat: bpy.types.Material | None = None,
    smooth: bool = True,
) -> bpy.types.Object:
    """Create a cleanly chamfered/beveled box without sharp blocky corners."""
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    sx, sy, sz = (max(0.004, float(v)) for v in size)
    bmesh.ops.scale(bm, vec=(sx, sy, sz), verts=bm.verts)
    bev = min(float(bevel), 0.35 * min(sx, sy, sz))
    if bev > 0.0005 and segments >= 1:
        bmesh.ops.bevel(
            bm,
            geom=list(bm.edges),
            offset=bev,
            segments=segments,
            profile=0.5,
            affect="EDGES",
            clamp_overlap=True,
        )
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    _set_smooth(mesh, smooth)
    obj = _link_obj(name, mesh, mat)
    obj.location = center
    return obj


def add_cushion(
    name: str,
    center: tuple[float, float, float],
    size: tuple[float, float, float],
    *,
    crown: float = 0.025,
    bevel: float = 0.032,
    mat: bpy.types.Material | None = None,
    tilt_x_deg: float = 0.0,
) -> bpy.types.Object:
    """Create an organically crowned, pillowed cushion with smooth rounded silhouette."""
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    bmesh.ops.subdivide_edges(bm, edges=list(bm.edges), cuts=3, use_grid_fill=True)
    sx, sy, sz = (max(0.02, float(v)) for v in size)
    # Pillow puff: bulge top/sides smoothly using spherical blend before scaling
    for v in bm.verts:
        ax = abs(v.co.x) * 2.0
        ay = abs(v.co.y) * 2.0
        az = abs(v.co.z) * 2.0
        r2 = max(0.0, 1.0 - 0.55 * (ax * ax + ay * ay))
        puff = 1.0 + (crown / max(sz, 0.04)) * r2 * (1.0 - 0.25 * az)
        pinch = 1.0 - 0.08 * (ax * ay)
        v.co.x *= sx * pinch
        v.co.y *= sy * pinch
        v.co.z *= sz * puff
    # Extra bevel/round softening
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    _set_smooth(mesh, True)
    obj = _link_obj(name, mesh, mat)
    obj.location = center
    if abs(tilt_x_deg) > 1e-3:
        obj.rotation_euler = (math.radians(tilt_x_deg), 0.0, 0.0)
    # Apply subtle 1-level Catmull-Clark for organic softness without bloating poly count
    sub = obj.modifiers.new("Subsurf", "SUBSURF")
    sub.levels = 1
    sub.render_levels = 1
    return obj


def add_lathe(
    name: str,
    profile_rz: Sequence[tuple[float, float]],
    *,
    segments: int = 24,
    center: tuple[float, float, float] = (0.0, 0.0, 0.0),
    rx_scale: float = 1.0,
    ry_scale: float = 1.0,
    cap_bottom: bool = True,
    cap_top: bool = True,
    mat: bpy.types.Material | None = None,
    smooth: bool = True,
) -> bpy.types.Object:
    """Create a revolved mesh from ``(radius, z)`` profile rings (with optional oval X/Y scale)."""
    bm = bmesh.new()
    rings: list[list[bmesh.types.BMVert]] = []
    for r, z in profile_rz:
        rr = max(0.0005, float(r))
        ring_verts = []
        for i in range(segments):
            ang = i * (2.0 * math.pi / segments)
            vx = rr * rx_scale * math.cos(ang)
            vy = rr * ry_scale * math.sin(ang)
            ring_verts.append(bm.verts.new((vx, vy, float(z))))
        rings.append(ring_verts)

    for k in range(len(rings) - 1):
        r0 = rings[k]
        r1 = rings[k + 1]
        for i in range(segments):
            j = (i + 1) % segments
            bm.faces.new((r0[i], r0[j], r1[j], r1[i]))

    if cap_bottom and len(rings) >= 1 and profile_rz[0][0] > 1e-4:
        c_bot = bm.verts.new((0.0, 0.0, float(profile_rz[0][1])))
        for i in range(segments):
            j = (i + 1) % segments
            bm.faces.new((c_bot, rings[0][j], rings[0][i]))
    if cap_top and len(rings) >= 1 and profile_rz[-1][0] > 1e-4:
        c_top = bm.verts.new((0.0, 0.0, float(profile_rz[-1][1])))
        top_r = rings[-1]
        for i in range(segments):
            j = (i + 1) % segments
            bm.faces.new((c_top, top_r[i], top_r[j]))

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    _set_smooth(mesh, smooth)
    obj = _link_obj(name, mesh, mat)
    obj.location = center
    return obj


def add_curved_tube(
    name: str,
    points: Sequence[tuple[float, float, float]],
    *,
    radius: float = 0.014,
    bevel_res: int = 3,
    res_u: int = 8,
    mat: bpy.types.Material | None = None,
) -> bpy.types.Object:
    """Create a smooth swept cylindrical tube along 3D polyline ``points``."""
    curve = bpy.data.curves.new(name=name, type="CURVE")
    curve.dimensions = "3D"
    curve.resolution_u = res_u
    curve.bevel_depth = float(radius)
    curve.bevel_resolution = bevel_res
    curve.use_fill_caps = True

    spline = curve.splines.new("POLY")
    spline.points.add(len(points) - 1)
    for idx, pt in enumerate(points):
        spline.points[idx].co = (float(pt[0]), float(pt[1]), float(pt[2]), 1.0)
    # Use NURBS smoothness if >= 3 points so bends arc cleanly
    if len(points) >= 3:
        nurbs = curve.splines.new("NURBS")
        nurbs.points.add(len(points) - 1)
        for idx, pt in enumerate(points):
            nurbs.points[idx].co = (float(pt[0]), float(pt[1]), float(pt[2]), 1.0)
        nurbs.use_endpoint_u = True
        nurbs.order_u = min(4, len(points))
        curve.splines.remove(spline)

    obj = bpy.data.objects.new(name, curve)
    bpy.context.collection.objects.link(obj)
    if mat is not None:
        obj.data.materials.append(mat)
    # Convert curve to mesh so downstream bounds/decimation work directly
    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    bpy.ops.object.convert(target="MESH")
    mesh_obj = bpy.context.active_object
    _set_smooth(mesh_obj.data, True)
    return mesh_obj


def add_tapered_leg(
    name: str,
    p_bot: tuple[float, float, float],
    p_top: tuple[float, float, float],
    *,
    r_bot: float = 0.015,
    r_top: float = 0.028,
    segments: int = 12,
    mat: bpy.types.Material | None = None,
) -> bpy.types.Object:
    """Create a tapered cylindrical or turned leg oriented from ``p_bot`` to ``p_top``."""
    v0 = Vector(p_bot)
    v1 = Vector(p_top)
    axis = v1 - v0
    length = max(0.01, axis.length)
    bm = bmesh.new()
    bmesh.ops.create_cone(
        bm,
        cap_ends=True,
        cap_tris=False,
        segments=segments,
        radius1=float(r_bot),
        radius2=float(r_top),
        depth=length,
    )
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    _set_smooth(mesh, True)
    obj = _link_obj(name, mesh, mat)
    obj.location = (v0 + v1) * 0.5
    if length > 1e-4:
        quat = Vector((0.0, 0.0, 1.0)).rotation_difference(axis.normalized())
        obj.rotation_euler = quat.to_euler()
    return obj


def add_dome(
    name: str,
    center: tuple[float, float, float],
    radii: tuple[float, float, float],
    *,
    u_segs: int = 18,
    v_segs: int = 10,
    mat: bpy.types.Material | None = None,
) -> bpy.types.Object:
    """Create an organic ellipsoid sphere/canopy."""
    bm = bmesh.new()
    bmesh.ops.create_uvsphere(bm, u_segments=u_segs, v_segments=v_segs, radius=1.0)
    bmesh.ops.scale(bm, vec=radii, verts=bm.verts)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    _set_smooth(mesh, True)
    obj = _link_obj(name, mesh, mat)
    obj.location = center
    return obj


def add_stadium_shell(
    name: str,
    outer_w: float,
    outer_d: float,
    height: float,
    *,
    wall_t: float = 0.045,
    floor_t: float = 0.055,
    rim_lip: float = 0.018,
    segments: int = 32,
    corner_ratio: float = 0.42,
    backrest_slope: float = 0.06,
    mat: bpy.types.Material | None = None,
) -> bpy.types.Object:
    """Create an oval/stadium contoured bathtub or deep sink shell with rolled rim & basin."""
    bm = bmesh.new()

    def _oval_xy(ang: float, hw: float, hd: float, exp: float = 2.6) -> tuple[float, float]:
        ca = math.cos(ang)
        sa = math.sin(ang)
        # Superellipse gives smooth architectural rounded-oval shape
        px = math.copysign(abs(ca) ** (2.0 / exp), ca) * hw
        py = math.copysign(abs(sa) ** (2.0 / exp), sa) * hd
        return px, py

    exp = 2.0 + (1.0 - max(0.05, min(0.95, corner_ratio))) * 3.0
    hw_out = outer_w * 0.5
    hd_out = outer_d * 0.5
    hw_in = max(0.04, hw_out - wall_t)
    hd_in = max(0.04, hd_out - wall_t)

    # Ring specs: (hw, hd, z, is_inner_slope)
    ring_defs = [
        (hw_out * 0.88, hd_out * 0.88, 0.0, False),
        (hw_out * 0.96, hd_out * 0.96, height * 0.45, False),
        (hw_out, hd_out, height - rim_lip, False),
        (hw_out + rim_lip * 0.35, hd_out + rim_lip * 0.35, height, False),
        (hw_in, hd_in, height, True),
        (hw_in * 0.84, hd_in * 0.82, floor_t, True),
    ]
    rings: list[list[bmesh.types.BMVert]] = []
    for k, (rw, rd, z, slope) in enumerate(ring_defs):
        rv = []
        for i in range(segments):
            ang = i * (2.0 * math.pi / segments)
            px, py = _oval_xy(ang, rw, rd, exp=exp)
            if slope and k == 5 and px > 0.0:
                px -= backrest_slope * (px / max(rw, 1e-4))
            rv.append(bm.verts.new((px, py, z)))
        rings.append(rv)

    for k in range(len(rings) - 1):
        r0 = rings[k]
        r1 = rings[k + 1]
        for i in range(segments):
            j = (i + 1) % segments
            bm.faces.new((r0[i], r0[j], r1[j], r1[i]))

    # Cap bottom exterior & inner basin floor
    c_bot = bm.verts.new((0.0, 0.0, 0.0))
    for i in range(segments):
        j = (i + 1) % segments
        bm.faces.new((c_bot, rings[0][j], rings[0][i]))

    c_floor = bm.verts.new((0.0, 0.0, floor_t))
    top_in = rings[-1]
    for i in range(segments):
        j = (i + 1) % segments
        bm.faces.new((c_floor, top_in[i], top_in[j]))

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    _set_smooth(mesh, True)
    return _link_obj(name, mesh, mat)


def finalize_and_export_glb(
    objs: Iterable[bpy.types.Object],
    out_path: Path,
    *,
    target_size_m: tuple[float, float, float] | None = None,
    max_tris: int = 4200,
) -> int:
    """Apply modifiers, ground to bottom-center `(0, 0, 0)`, scale cleanly, and export `.glb`."""
    mesh_objs: list[bpy.types.Object] = [o for o in objs if o is not None and o.type == "MESH"]
    if not mesh_objs:
        raise ValueError(f"No mesh objects produced for {out_path.name}")

    bpy.ops.object.select_all(action="DESELECT")
    for obj in mesh_objs:
        obj.select_set(True)
        bpy.context.view_layer.objects.active = obj
        for mod in list(obj.modifiers):
            bpy.ops.object.modifier_apply(modifier=mod.name)

    if len(mesh_objs) > 1:
        bpy.context.view_layer.objects.active = mesh_objs[0]
        bpy.ops.object.join()
    merged = bpy.context.view_layer.objects.active

    # Clean topology + apply object transforms
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)

    # Compute world bounds directly from mesh vertices
    verts = merged.data.vertices
    min_x = min(v.co.x for v in verts)
    max_x = max(v.co.x for v in verts)
    min_y = min(v.co.y for v in verts)
    max_y = max(v.co.y for v in verts)
    min_z = min(v.co.z for v in verts)
    max_z = max(v.co.z for v in verts)

    cx = 0.5 * (min_x + max_x)
    cy = 0.5 * (min_y + max_y)
    cur_w = max(1e-4, max_x - min_x)
    cur_d = max(1e-4, max_y - min_y)
    cur_h = max(1e-4, max_z - min_z)

    sx, sy, sz = 1.0, 1.0, 1.0
    if target_size_m is not None:
        tw, td, th = target_size_m
        sx = float(tw) / cur_w
        sy = float(td) / cur_d
        sz = float(th) / cur_h

    for v in verts:
        v.co.x = (v.co.x - cx) * sx
        v.co.y = (v.co.y - cy) * sy
        v.co.z = (v.co.z - min_z) * sz

    merged.data.update()

    # Check triangle budget and decimate gently if needed
    merged.data.calc_loop_triangles()
    tri_count = len(merged.data.loop_triangles)
    if tri_count > max_tris:
        dec = merged.modifiers.new("Decimate", "DECIMATE")
        dec.ratio = max(0.25, float(max_tris) / float(tri_count))
        bpy.context.view_layer.objects.active = merged
        bpy.ops.object.modifier_apply(modifier=dec.name)
        merged.data.calc_loop_triangles()
        tri_count = len(merged.data.loop_triangles)

    # Recalculate consistent outward normals
    bm = bmesh.new()
    bm.from_mesh(merged.data)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(merged.data)
    bm.free()
    merged.data.update()

    out_path.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.object.select_all(action="DESELECT")
    merged.select_set(True)
    bpy.context.view_layer.objects.active = merged
    bpy.ops.export_scene.gltf(
        filepath=str(out_path),
        export_format="GLB",
        use_selection=True,
        export_extras=True,
        export_yup=True,
        export_apply=True,
        export_materials="EXPORT",
        export_image_format="NONE",
    )
    return tri_count
