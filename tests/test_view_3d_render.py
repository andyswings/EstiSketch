"""Headless EGL/Mesa offscreen visual regression tests for the native 3D renderer."""

from __future__ import annotations

from pathlib import Path
import struct
import zipfile

import pytest

from EstiSketch import native_3d
from EstiSketch.scene_ir import (
    SceneIR,
    build_scene_ir,
    build_scene_ir_from_xml,
    parse_estisketch_xml,
)
from EstiSketch.scene_ir.parsed import (
    ParsedFixture,
    ParsedLevel,
    ParsedProject,
    ParsedRoom,
    ParsedWall,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
DEMO_DIR = REPO_ROOT / "tests" / "fixtures"
DEMO_HOUSES = (
    DEMO_DIR / "house1_gable_2bed_1_5bath_1200sqft.xml",
    DEMO_DIR / "house2_two_story_3bed_2bath_garage_1800sqft.xml",
    DEMO_DIR / "house3_l_shape_2bed_2bath_office_1500sqft.xml",
)


def _load_session(xml_path: Path) -> tuple[native_3d.NativeSceneSessionProtocol, SceneIR]:
    scene = build_scene_ir_from_xml(str(xml_path))
    session = native_3d.create_native_session()
    session.load_scene(scene.to_json())
    session.set_camera_preset("iso")
    return session, scene


def _render_or_skip(
    session: native_3d.NativeSceneSessionProtocol,
    width: int = 320,
    height: int = 240,
) -> bytes:
    try:
        return session.render_offscreen_rgba(width, height)
    except RuntimeError as exc:
        msg = str(exc)
        if any(tok in msg for tok in ("EGL", "libEGL", "surfaceless", "config", "context")):
            pytest.skip(f"Headless EGL driver unavailable in environment: {msg}")
        raise


def _mean_luma(rgba: bytes) -> float:
    total = 0.0
    pixels = len(rgba) // 4
    for idx in range(0, len(rgba), 4):
        total += 0.2126 * rgba[idx] + 0.7152 * rgba[idx + 1] + 0.0722 * rgba[idx + 2]
    return total / max(1, pixels)


def _pixel_diff_count(buf_a: bytes, buf_b: bytes, threshold: int = 8) -> int:
    diffs = 0
    for idx in range(0, len(buf_a), 4):
        dr = abs(buf_a[idx] - buf_b[idx])
        dg = abs(buf_a[idx + 1] - buf_b[idx + 1])
        db = abs(buf_a[idx + 2] - buf_b[idx + 2])
        if dr + dg + db > threshold:
            diffs += 1
    return diffs


@pytest.mark.skipif(
    not native_3d.is_native_3d_available(), reason="compiled _native_3d extension unavailable"
)
def test_offscreen_render_all_three_demo_houses(tmp_path: Path) -> None:
    """Every bundled demo house renders cleanly to valid RGBA & PNG images offscreen."""
    width, height = 320, 240
    for xml_path in DEMO_HOUSES:
        session, _scene = _load_session(xml_path)
        rgba = _render_or_skip(session, width, height)
        assert len(rgba) == width * height * 4

        # Ensure rich non-uniform shaded output (sky + horizon + illuminated building)
        sample_colors = {
            rgba[idx:idx + 3]  # noqa: E203
            for idx in range(0, len(rgba), 64 * 4)
        }
        assert len(sample_colors) > 25

        out_png = tmp_path / f"{xml_path.stem}.png"
        nbytes = native_3d.write_rgba_png(out_png, width, height, rgba)
        assert nbytes > 200
        png_bytes = out_png.read_bytes()
        assert png_bytes[:8] == b"\x89PNG\r\n\x1a\n"
        ihdr_w, ihdr_h = struct.unpack("!II", png_bytes[16:24])
        assert (ihdr_w, ihdr_h) == (width, height)


@pytest.mark.skipif(
    not native_3d.is_native_3d_available(), reason="compiled _native_3d extension unavailable"
)
def test_offscreen_styles_ssao_roof_hide_and_selection_highlight() -> None:
    """Verify SSAO darkening, all 4 render styles, auto-hide roofs, and selection highlight."""
    width, height = 240, 180
    session, scene = _load_session(DEMO_HOUSES[0])

    # 1. All 4 visual styles produce visibly distinct renders
    renders: dict[str, bytes] = {}
    for style in ("textured", "clay", "sketch", "xray"):
        session.set_render_style(style)
        renders[style] = _render_or_skip(session, width, height)
    for idx, s1 in enumerate(("textured", "clay", "sketch", "xray")):
        for s2 in ("textured", "clay", "sketch", "xray")[idx + 1:]:  # noqa: E203
            assert _pixel_diff_count(renders[s1], renders[s2]) > 500

    # 2. SSAO adds genuine crevice ambient occlusion in Clay mode (strictly lower mean luma)
    session.set_render_style("clay")
    session.set_ssao_enabled(True)
    assert session.ssao_enabled() is True
    with_ssao = _render_or_skip(session, width, height)

    session.set_ssao_enabled(False)
    assert session.ssao_enabled() is False
    without_ssao = _render_or_skip(session, width, height)
    assert _pixel_diff_count(with_ssao, without_ssao, threshold=4) > 200
    assert _mean_luma(with_ssao) < _mean_luma(without_ssao)

    # 3. Auto-hide roofs in Top view reveals interior floorplan
    session.set_ssao_enabled(True)
    session.set_render_style("textured")
    session.set_camera_preset("top")
    session.set_auto_hide_roofs(False)
    roof_shown = _render_or_skip(session, width, height)
    session.set_auto_hide_roofs(True)
    roof_hidden = _render_or_skip(session, width, height)
    assert _pixel_diff_count(roof_shown, roof_hidden) > 1000

    # 4. Selection highlight visibly changes pixels in 3D view
    session.set_camera_preset("iso")
    session.set_selected_entities([])
    unselected = _render_or_skip(session, width, height)
    # Select a camera-facing exterior wall visible below the Iso roofline.
    front_wall_id = scene.walls[2].id
    session.set_selected_entities([front_wall_id])
    selected = _render_or_skip(session, width, height)
    assert _pixel_diff_count(unselected, selected) > 150


@pytest.mark.skipif(
    not native_3d.is_native_3d_available(), reason="compiled _native_3d extension unavailable"
)
def test_offscreen_ground_plane_toggle_and_grass_appearance() -> None:
    """Verify ground_plane_enabled toggles GL rendering and shows varied green lawn."""
    width, height = 240, 180
    session, _scene = _load_session(DEMO_HOUSES[0])
    assert session.ground_plane_enabled() is True

    session.set_render_style("textured")
    with_ground = _render_or_skip(session, width, height)

    # Bottom corner pixels should show green-dominant varied grass lawn
    corner_greens: list[tuple[int, int, int]] = []
    for y in range(height - 20, height - 4):
        for x in range(4, 36):
            idx = (y * width + x) * 4
            r, g, b = with_ground[idx], with_ground[idx + 1], with_ground[idx + 2]
            corner_greens.append((r, g, b))
    green_dom = sum(1 for r, g, b in corner_greens if g > r and g > b)
    assert green_dom > len(corner_greens) * 0.8
    assert len(set(corner_greens)) > 15

    session.set_ground_plane_enabled(False)
    assert session.ground_plane_enabled() is False
    without_ground = _render_or_skip(session, width, height)
    assert _pixel_diff_count(with_ground, without_ground, threshold=10) > 1500

    session.set_render_style("clay")
    clay_no_ground = _render_or_skip(session, width, height)
    session.set_ground_plane_enabled(True)
    clay_with_ground = _render_or_skip(session, width, height)
    assert _pixel_diff_count(clay_no_ground, clay_with_ground, threshold=4) > 500


@pytest.mark.skipif(
    not native_3d.is_native_3d_available(), reason="compiled _native_3d extension unavailable"
)
def test_interior_lights_brighten_enclosed_room_and_walkthrough_ceilings(
    tmp_path: Path,
) -> None:
    """Interior ceiling lights illuminate GL walkthrough views and ceilings cover upper floors."""
    lvl = ParsedLevel(id="lvl_1", name="Level 1", elevation=0.0, height=96.0)
    walls = [
        ParsedWall("w0", 0, 0, (0.0, 0.0), (192.0, 0.0), 6.0, 96.0, 96.0, True, "lvl_1", "lay_1"),
        ParsedWall("w1", 0, 1, (192.0, 0.0), (192.0, 192.0), 6.0, 96.0, 96.0, True, "lvl_1", "lay_1"),
        ParsedWall("w2", 0, 2, (192.0, 192.0), (0.0, 192.0), 6.0, 96.0, 96.0, True, "lvl_1", "lay_1"),
        ParsedWall("w3", 0, 3, (0.0, 192.0), (0.0, 0.0), 6.0, 96.0, 96.0, True, "lvl_1", "lay_1"),
    ]
    room = ParsedRoom(
        identifier="rm_closed",
        name="Living",
        points=[(0.0, 0.0), (192.0, 0.0), (192.0, 192.0), (0.0, 192.0)],
        height=96.0,
        level_id="lvl_1",
        ceiling_type="flat",
    )
    light_fx = ParsedFixture(
        identifier="fx_ceil_light",
        symbol_type="ceiling_light",
        category="lighting_ventilation",
        level_id="lvl_1",
        layer_id="lay_1",
        x=96.0,
        y=96.0,
        width=16.0,
        depth=16.0,
        height=5.0,
        rotation=0.0,
        elevation=96.0,
        mount_surface="ceiling",
        has_countertop=False,
        countertop_overhang=0.0,
        countertop_thickness=0.0,
        countertop_material="quartz",
        has_backsplash=False,
        door_swing="",
    )

    proj_dark = ParsedProject(levels=[lvl], walls=walls, rooms=[room], fixtures=[])
    proj_lit = ParsedProject(levels=[lvl], walls=walls, rooms=[room], fixtures=[light_fx])

    def _render_walk_inside(proj: ParsedProject) -> bytes:
        ir = build_scene_ir(proj)
        sess = native_3d.create_native_session()
        sess.load_scene(ir.to_json())
        sess.set_camera_mode("walkthrough")
        sess.jump_to_room(0.0, 0.0, 0.0)
        sess.walk_move(-1.4, 0.0, 0.0)
        sess.orbit_drag(0.0, -35.0)
        return _render_or_skip(sess, 240, 180)

    rgba_dark = _render_walk_inside(proj_dark)
    rgba_lit = _render_walk_inside(proj_lit)
    assert _mean_luma(rgba_lit) > _mean_luma(rgba_dark) + 12.0

    # Also verify 2-story Kitchen walkthrough view shows white/neutral ceiling above (not brown wood).
    esk_path = (
        REPO_ROOT / "examples" / "demo_houses" / "2 Story 3 Bed 2 Bath with Garage.esk"
    )
    with zipfile.ZipFile(esk_path) as archive:
        xml_path = tmp_path / "project.xml"
        xml_path.write_bytes(archive.read("project.xml"))
    ir_2st = build_scene_ir(parse_estisketch_xml(str(xml_path)))
    sess_2st = native_3d.create_native_session()
    sess_2st.load_scene(ir_2st.to_json())
    sess_2st.set_dollhouse_level("level-445b03f3-47f7-413c-ad39-c8065d37cdc8")
    sess_2st.set_camera_mode("walkthrough")
    sess_2st.jump_to_room(-1.2, 1.6, 0.0)
    sess_2st.orbit_drag(0.0, -140.0)
    rgba_up = _render_or_skip(sess_2st, 240, 180)
    # Center ceiling pixels should be neutral drywall grey/white (R~G~B), not brown/tan flooring.
    cx, cy = 120, 90
    idx = (cy * 240 + cx) * 4
    r, g, b = rgba_up[idx], rgba_up[idx + 1], rgba_up[idx + 2]
    assert abs(int(r) - int(b)) < 25


@pytest.mark.skipif(
    not native_3d.is_native_3d_available(), reason="compiled _native_3d extension unavailable"
)
def test_software_render_demo_house_and_styles() -> None:
    """Pure-Rust CPU software renderer renders demo houses across styles and highlights."""
    width, height = 320, 240
    session, scene = _load_session(DEMO_HOUSES[0])

    tex_on = session.render_software_rgba(width, height, shadows=True)
    tex_off = session.render_software_rgba(width, height, shadows=False)
    assert len(tex_on) == width * height * 4
    assert len(tex_off) == width * height * 4
    sample_colors = {
        tex_on[idx:idx + 3]  # noqa: E203
        for idx in range(0, len(tex_on), 64 * 4)
    }
    assert len(sample_colors) > 25
    assert _pixel_diff_count(tex_on, tex_off) > 20

    session.set_render_style("clay")
    clay = session.render_software_rgba(width, height, shadows=True)
    session.set_render_style("sketch")
    sketch = session.render_software_rgba(width, height, shadows=True)
    session.set_render_style("xray")
    xray = session.render_software_rgba(width, height, shadows=True)
    assert _pixel_diff_count(tex_on, clay) > 500
    assert _pixel_diff_count(clay, sketch) > 1000
    assert _pixel_diff_count(tex_on, xray) > 200

    session.set_render_style("textured")
    assert scene.walls
    # Select all walls so exterior walls visible from the default iso angle are guaranteed covered.
    session.set_selected_entities([w.id for w in scene.walls])
    selected = session.render_software_rgba(width, height, shadows=True)
    assert _pixel_diff_count(tex_on, selected) > 100

    session.set_selected_entities([])
    session.set_camera_mode("walkthrough")
    session.jump_to_room(0.0, 0.0, 0.0)
    walk = session.render_software_rgba(width, height, shadows=False)
    assert len(walk) == width * height * 4
