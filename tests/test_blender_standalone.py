"""Tests for standalone Blender integration using EstiSketch's own 3D assets."""

from __future__ import annotations

import json
from pathlib import Path
import shutil
import subprocess
from types import SimpleNamespace
import zipfile

import pytest

from EstiSketch import config
from EstiSketch.Canvas.canvas_area import CanvasArea
from EstiSketch.blender_bridge import estisketch_to_blender as etb
from EstiSketch.blender_bridge.launcher import (
    export_standalone_blender_bundle,
    get_standalone_bridge_script_path,
    is_hb5_installed,
)
from EstiSketch.blender_bridge.live_delta import apply_live_delta
from EstiSketch.components import Fixture
from EstiSketch.native_3d import is_native_3d_available
from EstiSketch.project_io import open_project

REPO_ROOT = Path(__file__).resolve().parent.parent
HOUSE1 = REPO_ROOT / "tests" / "fixtures" / "house1_gable_2bed_1_5bath_1200sqft.xml"


def test_config_default_blender_asset_source() -> None:
    cfg = config.load_config()
    assert config.DEFAULT_SETTINGS["BLENDER_ASSET_SOURCE"] == "estisketch"
    assert cfg["BLENDER_ASSET_SOURCE"] in ("estisketch", "auto", "hb5")


def test_resolve_backend_choice_and_cli_parsing() -> None:
    assert etb.normalize_asset_source(None) == "estisketch"
    assert etb.normalize_asset_source("HB5") == "hb5"
    assert etb.normalize_asset_source("invalid") == "estisketch"

    assert etb.resolve_backend_choice("estisketch", True, True, True) == "estisketch"
    assert etb.resolve_backend_choice("auto", False, True, True) == "estisketch"
    assert etb.resolve_backend_choice("auto", True, True, True) == "hb5"
    assert etb.resolve_backend_choice("hb5", False, True, True) == "estisketch"
    assert etb.resolve_backend_choice("hb5", True, True, True) == "hb5"

    parsed = etb.parse_cli_args([
        "blender",
        "--python",
        "estisketch_to_blender.py",
        "--",
        "--glb",
        "/tmp/p.glb",
        "--manifest",
        "/tmp/m.json",
        "--sync-dir",
        "/tmp/sync",
        "--asset-source",
        "auto",
    ])
    assert parsed["glb"] == "/tmp/p.glb"
    assert parsed["manifest"] == "/tmp/m.json"
    assert parsed["sync_dir"] == "/tmp/sync"
    assert parsed["asset_source"] == "auto"
    assert Path(get_standalone_bridge_script_path()).is_file()
    assert isinstance(is_hb5_installed(), bool)


@pytest.mark.skipif(not is_native_3d_available(), reason="needs compiled _native_3d extension")
def test_export_standalone_blender_bundle(tmp_path: Path) -> None:
    canvas = CanvasArea(SimpleNamespace(**config.DEFAULT_SETTINGS))
    open_project(canvas, str(HOUSE1))

    glb_path, manifest_path = export_standalone_blender_bundle(canvas, str(tmp_path))
    assert Path(glb_path).is_file()
    assert Path(glb_path).stat().st_size > 1000
    assert Path(manifest_path).is_file()

    manifest = json.loads(Path(manifest_path).read_text(encoding="utf-8"))
    assert manifest["schema_version"] == 1
    assert len(manifest["levels"]) == 1
    entities = manifest["entities"]
    assert any(v["kind"] == "wall" for v in entities.values())
    assert any(v["kind"] == "fixture" for v in entities.values())
    assert any(v["kind"] == "roof" for v in entities.values())


_STANDALONE_PROBE = r'''
import json, math, os, sys
sys.path.insert(0, {src!r})
import bpy
from EstiSketch.blender_bridge import estisketch_to_blender as etb

manifest_doc = json.loads(open({manifest!r}, encoding="utf-8").read())
entities_meta = manifest_doc.get("entities", {{}})

stats = etb.build_standalone_in_blender(
    glb_path={glb!r},
    manifest_path={manifest!r},
    xml_path={xml!r},
    sync_dir={sync!r},
    asset_source={asset_source!r},
)
fx_objs = [o for o in bpy.data.objects if str(o.get("ESTISKETCH_ID", "")).startswith("fixture-")]
assert fx_objs, "Expected imported fixture objects with ESTISKETCH_ID"

rotated_checked = 0
for o in fx_objs:
    eid = str(o.get("ESTISKETCH_ID", ""))
    assert o.rotation_mode == "XYZ", f"{{o.name}} stayed in {{o.rotation_mode}}"
    exp_rot = float(entities_meta[eid]["rot_z_rad"])
    got_rot = float(o.matrix_world.to_euler("XYZ").z)
    # Compare shortest angular distance modulo 2*pi
    ang_err = abs(math.atan2(math.sin(got_rot - exp_rot), math.cos(got_rot - exp_rot)))
    assert ang_err < 1e-4, f"{{o.name}} rot mismatch: got={{got_rot}} exp={{exp_rot}}"
    if abs(math.sin(exp_rot)) > 0.1 or math.cos(exp_rot) < 0.0:
        rotated_checked += 1
assert rotated_checked >= 5, f"Expected >=5 rotated fixtures, saw {{rotated_checked}}"

# Ensure vertex world-space bounds after _recenter_movable_object still align with
# the raw glTF import mesh before recentering.
target_rot_fx = next(
    o for o in fx_objs
    if abs(math.sin(float(entities_meta[str(o["ESTISKETCH_ID"])]["rot_z_rad"]))) > 0.5
)
target_rot_id = str(target_rot_fx["ESTISKETCH_ID"])
world_pts = [target_rot_fx.matrix_world @ v.co for v in target_rot_fx.data.vertices]
rot_world_min = [min(p[i] for p in world_pts) for i in range(3)]
rot_world_max = [max(p[i] for p in world_pts) for i in range(3)]

target_fx = fx_objs[0]
target_id = target_fx["ESTISKETCH_ID"]
orig_x = float(target_fx.location.x)
target_fx.location.x = orig_x + 0.5

bpy.ops.mesh.primitive_cube_add(size=0.35, location=(1.2, -0.8, 0.175))
bpy.context.active_object.name = "UserAddedCube"
bpy.ops.wm.save_mainfile()

delta_path = os.path.join({sync!r}, "delta.esk-delta.zip")
upgraded_mats = [m.name for m in bpy.data.materials if m.get("estisketch_procedural")]
linked_base_mats = [
    m.name
    for m in bpy.data.materials
    if m.get("estisketch_procedural")
    and m.node_tree
    and any(
        n.type == "BSDF_PRINCIPLED" and n.inputs["Base Color"].is_linked
        for n in m.node_tree.nodes
    )
]
textured_mats = []
for m in bpy.data.materials:
    nt = getattr(m, "node_tree", None)
    if nt is None:
        continue
    bsdf = next((n for n in nt.nodes if n.type == "BSDF_PRINCIPLED"), None)
    if bsdf is None or not bsdf.inputs["Base Color"].links:
        continue
    src_node = bsdf.inputs["Base Color"].links[0].from_node
    if getattr(src_node, "type", "") == "TEX_IMAGE" and getattr(src_node, "image", None) is not None:
        textured_mats.append(m.name)
has_ground = bpy.data.objects.get("EstiSketch_Ground_ESTISKETCH_IGNORE") is not None
out = {{
    "stats": stats,
    "target_id": target_id,
    "target_rot_id": target_rot_id,
    "rot_world_min": rot_world_min,
    "rot_world_max": rot_world_max,
    "rotated_checked": rotated_checked,
    "delta_exists": os.path.isfile(delta_path),
    "fx_count": len(fx_objs),
    "upgraded_mats": upgraded_mats,
    "linked_base_mats": linked_base_mats,
    "textured_mats": textured_mats,
    "has_ground": has_ground,
}}
print("STANDALONE_PROBE_JSON" + json.dumps(out))
'''


@pytest.mark.skipif(
    shutil.which("blender") is None or not is_native_3d_available(),
    reason="needs Blender and compiled _native_3d extension",
)
@pytest.mark.parametrize("asset_source", ["estisketch", "hb5"])
def test_blender_factory_startup_standalone_without_hb5_and_live_sync(
    tmp_path: Path, asset_source: str
) -> None:
    """Verify Blender builds with --factory-startup (no HB5) and Ctrl+S live syncs back."""
    canvas = CanvasArea(SimpleNamespace(**config.DEFAULT_SETTINGS))
    open_project(canvas, str(HOUSE1))

    sync_dir = tmp_path / f"sync_{asset_source}"
    sync_dir.mkdir()
    glb_path, manifest_path = export_standalone_blender_bundle(canvas, str(sync_dir))

    script = tmp_path / f"probe_{asset_source}.py"
    script.write_text(
        _STANDALONE_PROBE.format(
            src=str(REPO_ROOT / "src"),
            glb=glb_path,
            manifest=manifest_path,
            xml=str(HOUSE1),
            sync=str(sync_dir),
            asset_source=asset_source,
        ),
        encoding="utf-8",
    )

    proc = subprocess.run(
        ["blender", "-b", "--factory-startup", "--python", str(script)],
        capture_output=True,
        text=True,
        timeout=180,
        check=False,
    )
    lines = [ln for ln in proc.stdout.splitlines() if ln.startswith("STANDALONE_PROBE_JSON")]
    assert lines, proc.stdout[-2000:] + proc.stderr[-2000:]
    out = json.loads(lines[0][len("STANDALONE_PROBE_JSON"):])

    assert out["stats"]["backend"] == "estisketch"
    assert out["stats"]["hb5_fallback"] is (asset_source == "hb5")
    assert out["stats"]["entities"] >= 20
    assert out["stats"]["materials_upgraded"] >= 2
    assert len(out["upgraded_mats"]) >= 2
    assert len(out["textured_mats"]) >= 1
    assert out["has_ground"] is True
    assert out["fx_count"] >= 10
    assert out["rotated_checked"] >= 5
    assert out["delta_exists"] is True

    # Compare the rotated fixture's Blender world bounding box directly against
    # EstiSketch's rotated world footprint in meters so we prove vertices are rotated too.
    rot_fx = next(f for f in canvas.fixtures if f.identifier == out["target_rot_id"])
    manifest_data = json.loads(Path(manifest_path).read_text(encoding="utf-8"))
    cx_in, cy_in = manifest_data["plan_center_in"]
    inch_to_m = float(manifest_data["inch_to_m"])
    corners_m = [
        ((wx - cx_in) * inch_to_m, -(wy - cy_in) * inch_to_m)
        for wx, wy in rot_fx.world_corners(include_overhang=True)
    ]
    exp_min_x = min(c[0] for c in corners_m)
    exp_max_x = max(c[0] for c in corners_m)
    exp_min_y = min(c[1] for c in corners_m)
    exp_max_y = max(c[1] for c in corners_m)
    assert out["rot_world_min"][0] >= exp_min_x - 0.15
    assert out["rot_world_max"][0] <= exp_max_x + 0.15
    assert out["rot_world_min"][1] >= exp_min_y - 0.15
    assert out["rot_world_max"][1] <= exp_max_y + 0.15

    delta_zip = sync_dir / "delta.esk-delta.zip"
    with zipfile.ZipFile(delta_zip) as zf:
        manifest = json.loads(zf.read("delta_manifest.json"))
    by_name = {e["name"]: e for e in manifest["objects"]}
    assert "UserAddedCube" in by_name
    moved_entries = [e for e in manifest["objects"] if e["estisketch_id"] == out["target_id"]]
    assert len(moved_entries) == 1

    orig_fx = next(f for f in canvas.fixtures if f.identifier == out["target_id"])
    orig_x = orig_fx.x
    canvas.save_state()
    depth = len(canvas.undo_stack)
    result = apply_live_delta(canvas, delta_zip)
    assert result.applied == 2
    assert len(canvas.undo_stack) == depth + 1
    assert abs(orig_fx.x - orig_x) > 10.0
    assert len(canvas.custom_assets) == 1


_LIGHTS_PROBE = r'''
import json, sys
sys.path.insert(0, {src!r})
import bpy
from EstiSketch.blender_bridge import estisketch_to_blender as etb

stats = etb.build_standalone_in_blender(
    glb_path={glb!r},
    manifest_path={manifest!r},
    xml_path={xml!r},
    sync_dir="",
    asset_source="estisketch",
)
point_energies = [
    float(o.data.energy)
    for o in bpy.data.objects
    if getattr(o, "type", "") == "LIGHT" and getattr(o.data, "type", "") == "POINT"
]
emissive_strengths = []
for m in bpy.data.materials:
    nt = getattr(m, "node_tree", None)
    if nt is None:
        continue
    bsdf = next((n for n in nt.nodes if n.type == "BSDF_PRINCIPLED"), None)
    if bsdf is None:
        continue
    sock = bsdf.inputs.get("Emission Strength")
    if sock is not None and float(sock.default_value) > 1.0:
        emissive_strengths.append(float(sock.default_value))

print("LIGHTS_PROBE_JSON" + json.dumps({{
    "stats": stats,
    "point_energies": point_energies,
    "emissive_strengths": emissive_strengths,
}}))
'''


@pytest.mark.skipif(
    shutil.which("blender") is None or not is_native_3d_available(),
    reason="needs Blender and compiled _native_3d extension",
)
def test_blender_standalone_lights_and_emission(tmp_path: Path) -> None:
    """Verify interior punctual point lights and diffuser emission import into Blender."""
    canvas = CanvasArea(SimpleNamespace(**config.DEFAULT_SETTINGS))
    open_project(canvas, str(HOUSE1))
    room = canvas.rooms[0]
    cx_room = sum(pt[0] for pt in room.points) / len(room.points)
    cy_room = sum(pt[1] for pt in room.points) / len(room.points)
    canvas.fixtures.append(
        Fixture(
            symbol_type="recessed_light",
            x=cx_room,
            y=cy_room,
            layer_id=canvas.layers[0].id,
        )
    )

    sync_dir = tmp_path / "sync_lights"
    sync_dir.mkdir()
    glb_path, manifest_path = export_standalone_blender_bundle(canvas, str(sync_dir))

    script = tmp_path / "probe_lights.py"
    script.write_text(
        _LIGHTS_PROBE.format(
            src=str(REPO_ROOT / "src"),
            glb=glb_path,
            manifest=manifest_path,
            xml=str(HOUSE1),
        ),
        encoding="utf-8",
    )
    proc = subprocess.run(
        ["blender", "-b", "--factory-startup", "--python", str(script)],
        capture_output=True,
        text=True,
        timeout=180,
        check=False,
    )
    assert proc.returncode == 0, proc.stdout[-2000:] + proc.stderr[-2000:]
    lines = [ln for ln in proc.stdout.splitlines() if ln.startswith("LIGHTS_PROBE_JSON")]
    assert lines, proc.stdout[-2000:] + proc.stderr[-2000:]
    out = json.loads(lines[0][len("LIGHTS_PROBE_JSON"):])
    assert out["stats"]["lights"] >= 1
    assert any(e >= 20.0 for e in out["point_energies"]), out
    assert any(s > 1.0 for s in out["emissive_strengths"]), out
