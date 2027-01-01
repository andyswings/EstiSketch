"""Tests for bundled MaterialCraft structural PBR textures and native registration."""

from __future__ import annotations

import json
import math
from pathlib import Path
import struct

import pytest

from EstiSketch import native_3d
from EstiSketch.material_library import decode_texture_rgba
from EstiSketch.scene_ir import LevelIR, RoomIR, SceneIR, WallIR, WallSegmentIR

EXPECTED_IDS = {
    "brick",
    "siding",
    "stone",
    "stucco",
    "shingle",
    "roof_metal",
    "wood_plank",
    "vinyl_plank",
    "tile_ceramic",
    "tile_hex",
    "concrete",
    "carpet_plush",
    "grass",
    "metal_siding",
    "t111_siding",
}


def _read_png_ihdr(path: Path) -> tuple[int, int, int, int]:
    """Return ``(width, height, bit_depth, color_type)`` from a PNG IHDR chunk."""
    data = path.read_bytes()
    assert data[:8] == b"\x89PNG\r\n\x1a\n", f"Not a PNG file: {path}"
    assert data[12:16] == b"IHDR"
    return struct.unpack("!IIBB", data[16:26])


def _channel_stats(rgba: bytes) -> tuple[list[float], list[float]]:
    """Compute per-channel RGB mean and population stddev from RGBA8 bytes."""
    n = len(rgba) // 4
    sums = [0.0, 0.0, 0.0]
    sq_sums = [0.0, 0.0, 0.0]
    # Sample every 4th pixel for fast deterministic statistics
    step = 16
    count = 0
    for i in range(0, n * 4, step):
        r = rgba[i]
        g = rgba[i + 1]
        b = rgba[i + 2]
        sums[0] += r
        sums[1] += g
        sums[2] += b
        sq_sums[0] += r * r
        sq_sums[1] += g * g
        sq_sums[2] += b * b
        count += 1
    means = [s / count for s in sums]
    stds = [
        math.sqrt(max(0.0, (sq / count) - (m * m)))
        for sq, m in zip(sq_sums, means)
    ]
    return means, stds


def test_builtin_textures_manifest_and_png_quality() -> None:
    """Verify manifest, 512x512 RGB/RGBA PNGs, channel variation, and <=12 MB budget."""
    tex_dir = native_3d.TEXTURES_DIR
    manifest_path = tex_dir / "manifest.json"
    assert manifest_path.is_file()
    assert (tex_dir / "LICENSES.md").is_file()

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert manifest["schema_version"] == 1
    entries = manifest["materials"]
    found_ids = {str(entry["id"]) for entry in entries}
    assert found_ids == EXPECTED_IDS

    for entry in entries:
        mat_id = str(entry["id"])
        for channel in ("albedo", "normal", "roughness"):
            p = tex_dir / str(entry[channel])
            assert p.is_file(), f"Missing {channel} map for {mat_id}: {p}"
            w, h, bd, ct = _read_png_ihdr(p)
            assert (w, h) == (512, 512)
            assert bd == 8
            assert ct in (2, 6)

            dec_w, dec_h, rgba = decode_texture_rgba(p, max_dim=1024)
            assert (dec_w, dec_h) == (512, 512)
            assert len(rgba) == 512 * 512 * 4
            means, stds = _channel_stats(rgba)
            if channel == "albedo":
                assert max(stds) > 1.0, f"{mat_id} albedo appears flat"
            elif channel == "normal":
                assert means[2] > 180.0, f"{mat_id} normal Z mean too low: {means[2]}"
                assert max(stds[0], stds[1]) > 1.0, f"{mat_id} normal appears flat"

    total_bytes = sum(p.stat().st_size for p in tex_dir.rglob("*") if p.is_file())
    assert total_bytes <= 12 * 1024 * 1024


def test_create_native_session_registers_builtin_textures_and_renders() -> None:
    """Verify create_native_session registers all 45 builtin maps and renders RT."""
    if not native_3d.is_native_3d_available():
        pytest.skip("_native_3d native extension not built")

    session = native_3d.create_native_session()
    assert len(native_3d._BUILTIN_TEXTURE_CACHE) == 45
    assert native_3d.register_builtin_textures(session) == 45

    scene = SceneIR(
        levels=[
            LevelIR(
                id="lvl_0",
                name="Ground",
                elevation_m=0.0,
                height_m=2.8,
                floor_thickness_m=0.2,
            )
        ],
        walls=[
            WallIR(
                id="w_brick",
                level_id="lvl_0",
                layer_id="layer_0",
                visible=True,
                locked=False,
                segments=[
                    WallSegmentIR(
                        seg_index=0,
                        start_m=(-2.0, 1.5),
                        end_m=(2.0, 1.5),
                        thickness_m=0.15,
                        height_start_m=2.8,
                        height_end_m=2.8,
                        left_angle_rad=0.0,
                        right_angle_rad=0.0,
                        exterior=True,
                        left_finish="Brick",
                        right_finish="Brick",
                    )
                ],
            )
        ],
        rooms=[
            RoomIR(
                id="r_oak",
                level_id="lvl_0",
                name="Living",
                outer_m=[(-2.5, -2.5), (2.5, -2.5), (2.5, 2.5), (-2.5, 2.5)],
                floor_pattern="wood_plank",
            )
        ],
    )
    session.load_scene(scene.to_json())
    rgba = session.render_raytrace_rgba(
        64,
        48,
        samples=4,
        max_bounces=2,
        exposure_ev=0.0,
        tone_mapper="aces",
    )
    assert len(rgba) == 64 * 48 * 4
    # Confirm non-uniform rendered pixels
    first_px = rgba[:4]
    assert any(rgba[i:i + 4] != first_px for i in range(0, len(rgba), 4))


def test_builtin_orm_encoding_deferred_and_prewarm_populates_cache() -> None:
    """create_native_session defers ORM PNG encoding; async prewarm fills RGBA cache."""
    if not native_3d.is_native_3d_available():
        pytest.skip("_native_3d native extension not built")

    with native_3d._BUILTIN_CACHE_LOCK:  # noqa: SLF001
        native_3d._BUILTIN_TEXTURE_CACHE.clear()  # noqa: SLF001
        native_3d._BUILTIN_ENCODED_CACHE.clear()  # noqa: SLF001
        native_3d._PREWARM_STARTED = False  # noqa: SLF001

    thread = native_3d.prewarm_builtin_textures_async()
    assert thread is not None
    thread.join(timeout=10.0)
    assert not thread.is_alive()
    assert len(native_3d._BUILTIN_TEXTURE_CACHE) == 45  # noqa: SLF001
    # Pre-warm must not start twice
    assert native_3d.prewarm_builtin_textures_async() is None

    session = native_3d.create_native_session()
    assert len(native_3d._BUILTIN_ENCODED_CACHE) == 0  # noqa: SLF001

    assert native_3d.register_builtin_encoded_textures(session) == 45
    assert len(native_3d._BUILTIN_ENCODED_CACHE) == 45  # noqa: SLF001
