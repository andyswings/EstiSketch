"""Headless unit and benchmark tests for shared Rust SAH BVH acceleration."""

from __future__ import annotations

import json
from pathlib import Path
import zipfile

import pytest

from EstiSketch import native_3d
from EstiSketch.scene_ir import SceneIR, build_scene_ir_from_xml

REPO_ROOT = Path(__file__).resolve().parent.parent
QA_PLANS_DIR = REPO_ROOT / "qa_test_plans"

BENCHMARK_PLANS = (
    "01_tiny_studio_cabin.esk",
    "16_two_story_open_to_below_foyer.esk",
    "20_executive_two_story_custom_estate.esk",
)


def _load_scene_from_esk(esk_path: Path, tmp_path: Path) -> SceneIR:
    """Extract ``project.xml`` from an ``.esk`` archive and build a :class:`SceneIR`."""
    extract_dir = tmp_path / esk_path.stem
    extract_dir.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(esk_path, "r") as zf:
        xml_bytes = zf.read("project.xml")
    xml_path = extract_dir / "project.xml"
    xml_path.write_bytes(xml_bytes)
    return build_scene_ir_from_xml(str(xml_path))


@pytest.mark.parametrize("esk_name", BENCHMARK_PLANS)
def test_bvh_build_trace_and_brute_force_parity(
    esk_name: str,
    tmp_path: Path,
) -> None:
    """Verify BVH build, traversal speed, and zero brute-force mismatches on QA plans."""
    if not native_3d.is_native_3d_available():
        pytest.skip("EstiSketch._native_3d extension is not compiled")

    esk_path = QA_PLANS_DIR / esk_name
    if not esk_path.is_file():
        pytest.skip(f"QA test plan not found: {esk_path}")

    scene = _load_scene_from_esk(esk_path, tmp_path)
    asset_root = native_3d.ASSETS_3D_DIR if native_3d.ASSETS_3D_DIR.is_dir() else None
    report = native_3d.benchmark_scene_bvh(
        scene,
        asset_root=asset_root,
        ray_count=4096,
        verify_rays=64,
    )

    assert int(report["part_count"]) > 0
    assert int(report["triangle_count"]) > 0
    assert int(report["tlas_node_count"]) > 0
    assert int(report["blas_node_count"]) > 0
    assert int(report["hit_count"]) > 0
    assert int(report["verified_rays"]) == 64
    assert int(report["brute_force_mismatches"]) == 0
    assert float(report["build_ms"]) < 10_000.0
    assert float(report["trace_ms"]) < 10_000.0


def test_bvh_picking_on_executive_estate(tmp_path: Path) -> None:
    """Verify BVH-backed ``NativeSceneSession`` picking with default and roof-hidden filters."""
    if not native_3d.is_native_3d_available():
        pytest.skip("EstiSketch._native_3d extension is not compiled")

    esk_path = QA_PLANS_DIR / "20_executive_two_story_custom_estate.esk"
    if not esk_path.is_file():
        pytest.skip(f"QA test plan not found: {esk_path}")

    scene = _load_scene_from_esk(esk_path, tmp_path)
    session = native_3d.create_native_session()
    session.load_scene(scene.to_json())

    session.set_auto_hide_roofs(False)
    raw_roof_hit = session.pick_ray((0.0, 0.0, 20.0), (0.0, 0.0, -1.0))
    assert raw_roof_hit is not None
    roof_hit = json.loads(raw_roof_hit)
    assert roof_hit["distance_m"] > 0.0
    assert roof_hit["entity_kind"] in {"roof", "wall", "room", "opening", "fixture"}

    session.set_auto_hide_roofs(True)
    raw_open_hit = session.pick_ray((0.0, 0.0, 20.0), (0.0, 0.0, -1.0))
    assert raw_open_hit is not None
    open_hit = json.loads(raw_open_hit)
    assert open_hit["distance_m"] >= roof_hit["distance_m"] - 1e-4
