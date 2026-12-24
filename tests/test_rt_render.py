"""Headless visual regression suite for multi-bounce CPU path tracing (``estisketch_3d_rt``)."""

from __future__ import annotations

from pathlib import Path
import struct
import zipfile

import pytest

from EstiSketch import native_3d
from EstiSketch.scene_ir import SceneIR, build_scene_ir_from_xml

REPO_ROOT = Path(__file__).resolve().parent.parent
QA_PLANS_DIR = REPO_ROOT / "qa_test_plans"
DEMO_HOUSE_XML = REPO_ROOT / "tests" / "fixtures" / "house1_gable_2bed_1_5bath_1200sqft.xml"

QA_THUMBS = (
    "01_tiny_studio_cabin.esk",
    "16_two_story_open_to_below_foyer.esk",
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


def _mean_luma(rgba: bytes) -> float:
    pixels = max(1, len(rgba) // 4)
    total = 0.0
    for idx in range(0, len(rgba), 4):
        total += 0.2126 * rgba[idx] + 0.7152 * rgba[idx + 1] + 0.0722 * rgba[idx + 2]
    return total / pixels


def _distinct_rgb_count(rgba: bytes, step: int = 8) -> int:
    colors = {rgba[idx:idx + 3] for idx in range(0, len(rgba), 4 * step)}  # noqa: E203
    return len(colors)


@pytest.mark.skipif(
    not native_3d.is_native_3d_available(),
    reason="EstiSketch._native_3d extension is not compiled",
)
@pytest.mark.parametrize("esk_name", QA_THUMBS)
def test_rt_render_qa_plan_thumbnails(esk_name: str, tmp_path: Path) -> None:
    """Render reference path-traced thumbnails for key QA scenes and verify PNG & luminance."""
    esk_path = QA_PLANS_DIR / esk_name
    if not esk_path.is_file():
        pytest.skip(f"QA test plan not found: {esk_path}")

    scene = _load_scene_from_esk(esk_path, tmp_path)
    session = native_3d.create_native_session()
    session.load_scene(scene.to_json())
    session.set_camera_preset("iso")
    session.set_auto_hide_roofs(False)

    width, height = 160, 120
    rgba = session.render_raytrace_rgba(width, height, samples=8, max_bounces=4)
    assert len(rgba) == width * height * 4
    luma = _mean_luma(rgba)
    assert 15.0 < luma < 245.0
    assert _distinct_rgb_count(rgba) > 40

    out_png = tmp_path / f"{esk_path.stem}_rt.png"
    nbytes = native_3d.write_rgba_png(out_png, width, height, rgba)
    assert nbytes > 500
    png_bytes = out_png.read_bytes()
    assert png_bytes[:8] == b"\x89PNG\r\n\x1a\n"
    assert struct.unpack("!II", png_bytes[16:24]) == (width, height)


@pytest.mark.skipif(
    not native_3d.is_native_3d_available(),
    reason="EstiSketch._native_3d extension is not compiled",
)
def test_rt_render_demo_house_determinism_tonemap_and_exposure(tmp_path: Path) -> None:
    """Verify deterministic rendering, ACES/AgX/Reinhard tone mapping, and exposure control."""
    scene = build_scene_ir_from_xml(str(DEMO_HOUSE_XML))
    session = native_3d.create_native_session()
    session.load_scene(scene.to_json())
    session.set_camera_preset("iso")

    w, h = 128, 96
    aces_a = session.render_raytrace_rgba(w, h, samples=4, max_bounces=3, tone_mapper="aces")
    aces_b = session.render_raytrace_rgba(w, h, samples=4, max_bounces=3, tone_mapper="aces")
    assert aces_a == aces_b
    assert _distinct_rgb_count(aces_a) > 35

    agx_img = session.render_raytrace_rgba(w, h, samples=4, max_bounces=3, tone_mapper="agx")
    reinhard_img = session.render_raytrace_rgba(
        w, h, samples=4, max_bounces=3, tone_mapper="reinhard"
    )
    assert agx_img != aces_a
    assert reinhard_img != aces_a

    dark_img = session.render_raytrace_rgba(
        w, h, samples=4, max_bounces=3, exposure_ev=-1.5, tone_mapper="aces"
    )
    bright_img = session.render_raytrace_rgba(
        w, h, samples=4, max_bounces=3, exposure_ev=1.5, tone_mapper="aces"
    )
    assert _mean_luma(bright_img) > _mean_luma(dark_img) + 10.0

    out_png = tmp_path / "house1_rt.png"
    native_3d.write_rgba_png(out_png, w, h, aces_a)
    assert out_png.is_file()


@pytest.mark.skipif(
    not native_3d.is_native_3d_available(),
    reason="EstiSketch._native_3d extension is not compiled",
)
def test_rt_render_interior_gi_bounces_brighten_cabin(tmp_path: Path) -> None:
    """Verify multi-bounce GI (`max_bounces=4`) brightens an enclosed cabin interior vs 1 bounce."""
    esk_path = QA_PLANS_DIR / "01_tiny_studio_cabin.esk"
    if not esk_path.is_file():
        pytest.skip(f"QA test plan not found: {esk_path}")

    scene = _load_scene_from_esk(esk_path, tmp_path)
    session = native_3d.create_native_session()
    session.load_scene(scene.to_json())
    session.set_auto_hide_roofs(False)
    session.jump_to_room(0.0, 0.0, 0.0)

    w, h = 128, 96
    direct_only = session.render_raytrace_rgba(w, h, samples=8, max_bounces=1)
    multi_bounce = session.render_raytrace_rgba(w, h, samples=8, max_bounces=4)
    assert _mean_luma(multi_bounce) > _mean_luma(direct_only) + 2.0


@pytest.mark.skipif(
    not native_3d.is_native_3d_available(),
    reason="EstiSketch._native_3d extension is not compiled",
)
def test_rt_render_grass_ground_plane_and_toggle() -> None:
    """Verify RT ground plane renders green-dominant textured grass and respects toggle."""
    scene = build_scene_ir_from_xml(str(DEMO_HOUSE_XML))
    session = native_3d.create_native_session()
    session.load_scene(scene.to_json())
    session.set_camera_preset("iso")
    assert session.ground_plane_enabled() is True

    w, h = 128, 96
    with_ground = session.render_raytrace_rgba(w, h, samples=4, max_bounces=2)
    corner_greens = []
    for y in range(h - 14, h - 2):
        for x in range(4, 28):
            idx = (y * w + x) * 4
            corner_greens.append((with_ground[idx], with_ground[idx + 1], with_ground[idx + 2]))
    assert sum(1 for r, g, b in corner_greens if g > r and g > b) > len(corner_greens) * 0.8
    assert len(set(corner_greens)) > 10

    session.set_ground_plane_enabled(False)
    assert session.ground_plane_enabled() is False
    without_ground = session.render_raytrace_rgba(w, h, samples=4, max_bounces=2)
    assert with_ground != without_ground
