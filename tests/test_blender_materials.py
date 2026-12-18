"""Tests for procedural Blender material reconstruction from glTF extras."""

from __future__ import annotations

import json
from pathlib import Path
import shutil
import subprocess

import pytest

from EstiSketch.blender_bridge import blender_materials as bm

ALL_STYLES: tuple[str, ...] = (
    "solid",
    "wood",
    "tile",
    "brick",
    "siding",
    "stone",
    "shingle",
    "glass",
    "concrete",
    "herringbone",
    "chevron",
    "tile_offset_half",
    "tile_offset_third",
    "tile_hex",
    "tile_basketweave",
    "carpet_plush",
    "carpet_weave",
    "vinyl_plank",
    "grass",
    "wood_fine",
    "fabric_woven",
    "leather",
    "marble",
    "granite",
    "brushed_metal",
    "porcelain",
    "foliage",
)


def test_srgb_to_linear_reference_points() -> None:
    assert bm.srgb_to_linear(0.0) == pytest.approx(0.0, abs=1e-6)
    assert bm.srgb_to_linear(0.5) == pytest.approx(0.214041, abs=1e-4)
    assert bm.srgb_to_linear(1.0) == pytest.approx(1.0, abs=1e-6)
    assert bm.srgb_to_linear(-0.2) == pytest.approx(0.0, abs=1e-6)
    assert bm.srgb_to_linear(1.5) == pytest.approx(1.0, abs=1e-6)

    lin_rgb = bm.srgb_to_linear_rgb((0.0, 0.5, 1.0))
    assert lin_rgb[0] == pytest.approx(0.0, abs=1e-6)
    assert lin_rgb[1] == pytest.approx(0.214041, abs=1e-4)
    assert lin_rgb[2] == pytest.approx(1.0, abs=1e-6)


def test_classify_style_all_variants() -> None:
    expected = {
        "solid": "solid",
        "wood": "brick_like",
        "tile": "brick_like",
        "brick": "brick_like",
        "siding": "siding",
        "stone": "stone",
        "shingle": "brick_like",
        "glass": "glass",
        "concrete": "noise",
        "herringbone": "brick_like",
        "chevron": "brick_like",
        "tile_offset_half": "brick_like",
        "tile_offset_third": "brick_like",
        "tile_hex": "brick_like",
        "tile_basketweave": "brick_like",
        "carpet_plush": "noise",
        "carpet_weave": "brick_like",
        "vinyl_plank": "brick_like",
        "grass": "noise",
        "wood_fine": "brick_like",
        "fabric_woven": "brick_like",
        "leather": "noise",
        "marble": "marble",
        "granite": "noise",
        "brushed_metal": "brushed_metal",
        "porcelain": "noise",
        "foliage": "noise",
    }
    assert set(ALL_STYLES) == set(expected)
    for style, family in expected.items():
        assert bm.classify_style(style) == family
    assert bm.classify_style("unknown_custom_style") == "solid"
    assert bm.classify_style("") == "solid"


def test_copy_into_bundle(tmp_path: Path) -> None:
    dest = bm.copy_into_bundle(tmp_path)
    assert dest == tmp_path / "blender_materials.py"
    assert dest.is_file()
    assert dest.read_text(encoding="utf-8") == bm.bundled_module_path().read_text(
        encoding="utf-8"
    )


class _DummyMat(dict):  # type: ignore[type-arg]
    def __init__(self, initial: dict[str, object] | None = None) -> None:
        super().__init__(initial or {})
        self.node_tree: object | None = None


def test_upgrade_material_skips_missing_style_or_already_upgraded() -> None:
    assert bm.upgrade_material(_DummyMat()) is False
    assert bm.upgrade_material(_DummyMat({bm.STYLE_PROP: ""})) is False
    assert (
        bm.upgrade_material(
            _DummyMat({bm.STYLE_PROP: "brick", bm.UPGRADED_PROP: True})
        )
        is False
    )


_BLENDER_MATERIALS_PROBE = r"""
import json
import sys
sys.path.insert(0, {src!r})
import bpy
from EstiSketch.blender_bridge import blender_materials as bm

styles = {styles!r}
mats = []
for idx, style in enumerate(styles):
    mat = bpy.data.materials.new(name=f"TestMat_{{style}}")
    if getattr(mat, "node_tree", None) is None and hasattr(mat, "use_nodes"):
        mat.use_nodes = True
    bsdf = next(n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    bsdf.inputs["Base Color"].default_value = (0.35, 0.25, 0.18, 1.0)
    mat["estisketch_style"] = style
    mat["estisketch_pattern_scale"] = 1.0 + 0.1 * (idx % 3)
    mat["estisketch_pattern_rotation_deg"] = float((idx * 15) % 90)
    mats.append((style, mat))

upgraded_count = bm.upgrade_materials([m for _, m in mats])
assert upgraded_count == len(styles), f"Expected {{len(styles)}}, got {{upgraded_count}}"

results = {{}}
for style, mat in mats:
    assert bool(mat.get("estisketch_procedural")) is True, f"{{style}} not tagged upgraded"
    bsdf = next(n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    if style == "glass":
        tr_sock = bsdf.inputs.get("Transmission Weight") or bsdf.inputs.get("Transmission")
        assert tr_sock is not None and tr_sock.default_value >= 0.9
        assert bsdf.inputs["Alpha"].default_value == 1.0
    else:
        assert bsdf.inputs["Base Color"].is_linked, f"{{style}} Base Color is not linked"
    results[style] = {{
        "base_linked": bool(bsdf.inputs["Base Color"].is_linked),
        "normal_linked": bool(bsdf.inputs["Normal"].is_linked),
    }}

# Re-running must be idempotent and return 0
assert bm.upgrade_materials([m for _, m in mats]) == 0
print("BLENDER_MATS_OK:" + json.dumps({{"count": upgraded_count, "results": results}}))
"""


@pytest.mark.skipif(shutil.which("blender") is None, reason="needs Blender executable")
def test_upgrade_materials_all_styles_in_blender(tmp_path: Path) -> None:
    src_root = Path(__file__).resolve().parent.parent / "src"
    probe = tmp_path / "probe_mats.py"
    probe.write_text(
        _BLENDER_MATERIALS_PROBE.format(src=str(src_root), styles=list(ALL_STYLES)),
        encoding="utf-8",
    )
    proc = subprocess.run(
        [
            "blender",
            "-b",
            "--factory-startup",
            "--python-exit-code",
            "1",
            "--python",
            str(probe),
        ],
        capture_output=True,
        text=True,
        timeout=90,
        check=False,
    )
    assert proc.returncode == 0, proc.stdout[-1500:] + proc.stderr[-1500:]
    lines = [ln for ln in proc.stdout.splitlines() if ln.startswith("BLENDER_MATS_OK:")]
    assert lines, proc.stdout[-1500:]
    payload = json.loads(lines[0][len("BLENDER_MATS_OK:"):])
    assert payload["count"] == len(ALL_STYLES)
