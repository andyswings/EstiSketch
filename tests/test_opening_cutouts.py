"""Regression tests for 3D wall opening cutouts across overlapping/duplicate walls."""

from __future__ import annotations

import json
import math
from pathlib import Path
import struct
import tempfile
import zipfile

import EstiSketch._native_3d as native_3d
from EstiSketch.scene_ir import SceneIR, build_scene_ir_from_xml

REPO_ROOT = Path(__file__).resolve().parents[1]
COLONIAL_ESK = REPO_ROOT / "tests" / "fixtures" / "simple_two_story_colonial.esk"
HOUSE2_XML = REPO_ROOT.joinpath(
    "tests",
    "fixtures",
    "house2_two_story_3bed_2bath_garage_1800sqft.xml",
)


def _load_scene_from_esk(esk_path: Path) -> SceneIR:
    with zipfile.ZipFile(esk_path) as zf:
        xml_bytes = zf.read("project.xml")
    with tempfile.NamedTemporaryFile(suffix=".xml") as tf:
        tf.write(xml_bytes)
        tf.flush()
        return build_scene_ir_from_xml(tf.name)


def _ray_hits_triangle(
    orig: tuple[float, float, float],
    direction: tuple[float, float, float],
    v0: tuple[float, float, float],
    v1: tuple[float, float, float],
    v2: tuple[float, float, float],
) -> float | None:
    eps = 1e-6
    e1 = (v1[0] - v0[0], v1[1] - v0[1], v1[2] - v0[2])
    e2 = (v2[0] - v0[0], v2[1] - v0[1], v2[2] - v0[2])
    h = (
        direction[1] * e2[2] - direction[2] * e2[1],
        direction[2] * e2[0] - direction[0] * e2[2],
        direction[0] * e2[1] - direction[1] * e2[0],
    )
    a = e1[0] * h[0] + e1[1] * h[1] + e1[2] * h[2]
    if -eps < a < eps:
        return None
    f = 1.0 / a
    s = (orig[0] - v0[0], orig[1] - v0[1], orig[2] - v0[2])
    u = f * (s[0] * h[0] + s[1] * h[1] + s[2] * h[2])
    if u < 0.0 or u > 1.0:
        return None
    q = (
        s[1] * e1[2] - s[2] * e1[1],
        s[2] * e1[0] - s[0] * e1[2],
        s[0] * e1[1] - s[1] * e1[0],
    )
    v = f * (direction[0] * q[0] + direction[1] * q[1] + direction[2] * q[2])
    if v < 0.0 or u + v > 1.0:
        return None
    return f * (e2[0] * q[0] + e2[1] * q[1] + e2[2] * q[2])


def _load_glb_opaque_structural_meshes(
    glb_path: Path,
) -> list[tuple[str, list[tuple[tuple[float, float, float], ...]]]]:
    data = glb_path.read_bytes()
    jlen = struct.unpack_from("<I", data, 12)[0]
    gltf = json.loads(data[20:20 + jlen])
    bin_data = data[20 + jlen + 8:]
    meshes: list[tuple[str, list[tuple[tuple[float, float, float], ...]]]] = []
    for mesh in gltf.get("meshes", []):
        name = str(mesh.get("name", ""))
        if not name.startswith(("wall-", "gable", "rim:")):
            continue
        for prim in mesh.get("primitives", []):
            mat_idx = prim.get("material")
            mat = gltf["materials"][mat_idx] if mat_idx is not None else {}
            if mat.get("alphaMode", "OPAQUE") != "OPAQUE":
                continue
            pos_acc = gltf["accessors"][prim["attributes"]["POSITION"]]
            bv = gltf["bufferViews"][pos_acc["bufferView"]]
            off = bv.get("byteOffset", 0) + pos_acc.get("byteOffset", 0)
            verts: list[tuple[float, float, float]] = []
            for i in range(pos_acc["count"]):
                x, y, z = struct.unpack_from("<fff", bin_data, off + i * 12)
                verts.append((float(x), -float(z), float(y)))
            idx_acc = gltf["accessors"][prim["indices"]]
            ibv = gltf["bufferViews"][idx_acc["bufferView"]]
            ioff = ibv.get("byteOffset", 0) + idx_acc.get("byteOffset", 0)
            fmt = "<H" if idx_acc["componentType"] == 5123 else "<I"
            step = 2 if idx_acc["componentType"] == 5123 else 4
            inds = [
                struct.unpack_from(fmt, bin_data, ioff + i * step)[0]
                for i in range(idx_acc["count"])
            ]
            tris: list[tuple[tuple[float, float, float], ...]] = [
                (verts[inds[i]], verts[inds[i + 1]], verts[inds[i + 2]])
                for i in range(0, len(inds), 3)
            ]
            meshes.append((name, tris))
    return meshes


def test_colonial_front_porch_openings_cut_overlapping_wall() -> None:
    """Porch knee/liner wall in colonial plan must receive cuts for all front openings."""
    ir = _load_scene_from_esk(COLONIAL_ESK)
    wall_by_id = {w.id: w for w in ir.walls}
    porch_wall = wall_by_id["wall-f08e4958-b537-4fb0-9e5c-c24e0c7df323"]
    cut_ids = {c.opening_id for c in porch_wall.segments[0].opening_cuts}
    expected = {
        "door-6c58f32a-3ff7-4a4f-ad74-845b4d493e67",
        "window-630672d9-433f-4be9-a243-7eda63e471cb",
        "window-a76bd5b2-f407-4170-b024-52db07183120",
        "window-18889d06-f23e-4a07-a297-cbe4a452028e",
        "window-69ef0818-d3c2-4206-9179-b81381009988",
    }
    assert expected.issubset(cut_ids)

    with tempfile.NamedTemporaryFile(suffix=".glb") as gf:
        native_3d.export_scene_glb(ir.to_json(), gf.name)
        meshes = _load_glb_opaque_structural_meshes(Path(gf.name))

    lvl_z = {lvl.id: lvl.elevation_m for lvl in ir.levels}
    for op in ir.openings:
        w = wall_by_id[op.host_wall_id]
        s = w.segments[op.host_seg_index]
        dx = s.end_m[0] - s.start_m[0]
        dy = s.end_m[1] - s.start_m[1]
        seg_len = math.hypot(dx, dy)
        ux, uy = dx / seg_len, dy / seg_len
        nx, ny = -uy, ux
        zb = lvl_z.get(w.level_id, 0.0)
        for u_frac, z_frac in ((0.25, 0.35), (0.75, 0.65)):
            su = op.x_local_m + op.width_m * u_frac
            sz = zb + op.z_local_m + op.height_m * z_frac
            cx = s.start_m[0] + ux * su + nx * (s.thickness_m * 0.5)
            cy = s.start_m[1] + uy * su + ny * (s.thickness_m * 0.5)
            orig = (cx - nx * 0.30, cy - ny * 0.30, sz)
            for name, tris in meshes:
                for v0, v1, v2 in tris:
                    t = _ray_hits_triangle(orig, (nx, ny, 0.0), v0, v1, v2)
                    assert t is None or not (0.0 <= t <= 0.60), (
                        f"Opening {op.id} blocked by {name}"
                    )


def test_house2_duplicate_wall_ids_disambiguated_and_door_cuts_both() -> None:
    """Duplicate wall IDs in legacy XML get unique WallIR IDs and both receive door cuts."""
    ir = build_scene_ir_from_xml(str(HOUSE2_XML))
    wall_ids = [w.id for w in ir.walls]
    assert len(wall_ids) == len(set(wall_ids))

    dup_walls = [
        w
        for w in ir.walls
        if w.id.startswith("wall-823bc11f-2dc5-4f35-93fc-9bba26ae9021")
    ]
    assert len(dup_walls) == 2
    for dw in dup_walls:
        cut_ids = {c.opening_id for c in dw.segments[0].opening_cuts}
        assert "door-1cbb9b7c-ee2d-4f7c-b559-415022819b4c" in cut_ids
