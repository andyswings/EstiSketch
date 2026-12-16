"""Headless verification tests for EstiSketch Stage 3 3D Asset Library v2."""

from __future__ import annotations

import json
from pathlib import Path
import struct
import subprocess
import sys

import cairo
import pytest

from EstiSketch import config, fixtures_catalog
from EstiSketch.Canvas.render_fixtures import draw_fixture_list
from EstiSketch.components import Fixture
from EstiSketch.settings_schema import normalize_settings

_ROOT_DIR = Path(__file__).resolve().parent.parent
_ASSETS_DIR = _ROOT_DIR / "src" / "EstiSketch" / "assets_3d"
_MANIFEST_PATH = _ASSETS_DIR / "manifest.json"


def _read_png_dimensions(png_path: Path) -> tuple[int, int]:
    raw = png_path.read_bytes()
    assert raw[:8] == b"\x89PNG\r\n\x1a\n"
    width, height = struct.unpack("!II", raw[16:24])
    return int(width), int(height)


def test_asset_manifest_v2_size_thumbnails_and_schema() -> None:
    """Manifest v2 lists >= 120 assets, valid 128x128 thumbnails, and total < 10 MB."""
    assert _MANIFEST_PATH.is_file()
    data = json.loads(_MANIFEST_PATH.read_text(encoding="utf-8"))
    assert data.get("schema_version") == 2
    assets = data.get("assets", {})
    assert isinstance(assets, dict)
    assert len(assets) >= 120

    total_bytes = 0
    for glb in _ASSETS_DIR.rglob("*.glb"):
        total_bytes += glb.stat().st_size
    for thumb in (_ASSETS_DIR / "thumbs").glob("*.png"):
        total_bytes += thumb.stat().st_size
    assert total_bytes < 10 * 1024 * 1024

    for key, entry in assets.items():
        assert isinstance(entry, dict), key
        thumb_rel = str(entry.get("thumbnail") or entry.get("thumbnail_path") or "")
        assert thumb_rel, f"{key} missing thumbnail"
        thumb_file = _ASSETS_DIR / thumb_rel
        assert thumb_file.is_file(), f"Missing thumbnail for {key}: {thumb_file}"
        assert _read_png_dimensions(thumb_file) == (128, 128)

        assert isinstance(entry.get("recolor_slots"), list), key
        assert entry.get("license"), key

        if (entry.get("generator") or entry.get("source")) == "glb":
            rel_glb = str(entry.get("glb") or entry.get("glb_path") or "")
            assert rel_glb, key
            assert (_ASSETS_DIR / rel_glb).is_file(), rel_glb

        sym_2d = entry.get("symbol_2d")
        assert isinstance(sym_2d, dict), key
        if sym_2d.get("mode") == "polylines":
            outer = sym_2d.get("outer", [])
            assert isinstance(outer, list) and len(outer) >= 3, key
            for pt in outer:
                assert len(pt) == 2, key
                x, y = pt
                assert -0.55 <= float(x) <= 0.55
                assert -0.55 <= float(y) <= 0.55


def test_validate_assets_script_passes() -> None:
    """Running ``tools/asset_pipeline/validate_assets.py`` exits cleanly with code 0."""
    script = _ROOT_DIR / "tools" / "asset_pipeline" / "validate_assets.py"
    env = {"PYTHONPATH": str(_ROOT_DIR / "src")}
    proc = subprocess.run(
        [sys.executable, str(script)],
        cwd=str(_ROOT_DIR),
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, f"STDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
    assert "Asset validation PASSED" in proc.stdout


def test_expansion_polyline_fixtures_render_on_screen_and_print() -> None:
    """New expansion symbols using ``polylines`` 2D geometry render without Cairo imbalance."""
    from types import SimpleNamespace
    from EstiSketch.Canvas.render_fixtures import draw_fixtures

    surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, 320, 320)
    cr = cairo.Context(surface)
    cr.scale(2.0, 2.0)

    expansion_syms = (
        "sectional_sofa_l",
        "potted_plant_tall",
        "patio_lounge_chair",
        "island_waterfall",
    )
    for sym in expansion_syms:
        assert sym in fixtures_catalog.FIXTURE_CATALOG

    fixtures = [
        Fixture(symbol_type="sectional_sofa_l", x=60.0, y=60.0),
        Fixture(symbol_type="potted_plant_tall", x=120.0, y=40.0),
        Fixture(symbol_type="patio_lounge_chair", x=40.0, y=120.0),
        Fixture(symbol_type="island_waterfall", x=110.0, y=110.0, rotation=90.0),
    ]
    mock_canvas = SimpleNamespace(
        fixtures=fixtures,
        selected_items=[{"type": "fixture", "object": fixtures[0]}],
        is_layer_visible=lambda _lid: True,
        layer_opacity=lambda _lid: 1.0,
        fixture_ghost_opacities={},
    )

    draw_fixtures(mock_canvas, cr, zoom_transform=2.0, printing=False)
    draw_fixtures(mock_canvas, cr, zoom_transform=2.0, printing=True)
    draw_fixture_list(cr, fixtures, zoom_transform=2.0)

    # Ensure Cairo save/restore stack stayed balanced (can still save/restore at top level).
    cr.save()
    cr.restore()

    data = bytes(surface.get_data())
    assert any(b != 0 for b in data)


def test_furniture_and_decor_categories_isolated_from_takeoff() -> None:
    """Decor, outdoor, and furniture categories stay classified as non-structural furnishings."""
    for cat in ("decor_plants", "outdoor_site", "living_furniture", "bedroom_furniture"):
        assert cat in fixtures_catalog.FURNITURE_CATEGORIES
        assert any(k == cat for k, _lbl in fixtures_catalog.FIXTURE_CATEGORIES)

    decor = Fixture(symbol_type="potted_plant_tall", x=10.0, y=10.0)
    outdoor = Fixture(symbol_type="bbq_grill", x=30.0, y=30.0)
    assert decor.category == "decor_plants"
    assert outdoor.category == "outdoor_site"
    assert decor.category in fixtures_catalog.FURNITURE_CATEGORIES
    assert outdoor.category in fixtures_catalog.FURNITURE_CATEGORIES


def test_favorites_and_recents_config_defaults_and_normalization() -> None:
    """DEFAULT_SETTINGS & normalize_settings preserve Favorites and Recents fixture lists."""
    assert "FAVORITE_FIXTURES" in config.DEFAULT_SETTINGS
    assert "RECENT_FIXTURES" in config.DEFAULT_SETTINGS
    sample = dict(config.DEFAULT_SETTINGS)
    sample["FAVORITE_FIXTURES"] = ["sectional_sofa_l", "toilet_one_piece"]
    sample["RECENT_FIXTURES"] = ["range_stove", "refrigerator_french_door"]
    normalized = normalize_settings(sample, config.DEFAULT_SETTINGS)
    assert normalized["FAVORITE_FIXTURES"] == ["sectional_sofa_l", "toilet_one_piece"]
    assert normalized["RECENT_FIXTURES"] == ["range_stove", "refrigerator_french_door"]
