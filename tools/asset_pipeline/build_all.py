"""Build sculpted core `.glb` assets, `manifest.json` v2, `LICENSES.md`, and 3D thumbnails."""

from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path
import subprocess
import sys

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
SRC_DIR = REPO_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))
if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from EstiSketch import native_3d  # noqa: E402
from EstiSketch.scene_ir import (  # noqa: E402
    FixtureIR,
    LevelIR,
    SCENE_IR_SCHEMA_VERSION,
    SceneIR,
)
from catalog_specs import EXPANSION_SPECS, GLB_REL_PATHS  # noqa: E402

INCH_TO_M = 0.0254
ASSETS_ROOT = SRC_DIR / "EstiSketch" / "assets_3d"
THUMBS_DIR = ASSETS_ROOT / "thumbs"


def _parametric_symbol_2d(shape_hint: str) -> dict[str, object]:
    """Generate clean normalized `[-0.5, 0.5]` 2D plan polylines for parametric Rust items."""
    if shape_hint in ("circle", "ellipse"):
        n = 20
        outer = [
            [
                round(0.5 * math.cos(2.0 * math.pi * i / n), 4),
                round(0.5 * math.sin(2.0 * math.pi * i / n), 4),
            ]
            for i in range(n)
        ]
        creases = (
            [
                [
                    [round(0.32 * math.cos(2.0 * math.pi * i / n), 4), round(0.32 * math.sin(2.0 * math.pi * i / n), 4)],
                    [round(0.32 * math.cos(2.0 * math.pi * ((i + 1) % n) / n), 4), round(0.32 * math.sin(2.0 * math.pi * ((i + 1) % n) / n), 4)],
                ]
                for i in range(n)
            ]
            if shape_hint == "circle"
            else []
        )
        return {"mode": "polylines", "outer": outer, "creases": creases}

    if shape_hint == "l_desk":
        outer = [[-0.5, -0.5], [0.5, -0.5], [0.5, 0.5], [0.08, 0.5], [0.08, -0.02], [-0.5, -0.02]]
        creases = [[[0.08, -0.5], [0.08, -0.02]]]
        return {"mode": "polylines", "outer": outer, "creases": creases}

    if shape_hint == "fireplace":
        outer = [[-0.5, -0.5], [0.5, -0.5], [0.5, 0.5], [-0.5, 0.5]]
        creases = [
            [[-0.5, 0.15], [0.5, 0.15]],
            [[-0.28, -0.35], [0.28, -0.35]],
            [[-0.28, -0.35], [-0.28, 0.15]],
            [[0.28, -0.35], [0.28, 0.15]],
        ]
        return {"mode": "polylines", "outer": outer, "creases": creases}

    if shape_hint == "rug_rect":
        outer = [[-0.5, -0.5], [0.5, -0.5], [0.5, 0.5], [-0.5, 0.5]]
        creases = [
            [[-0.43, -0.43], [0.43, -0.43]],
            [[0.43, -0.43], [0.43, 0.43]],
            [[0.43, 0.43], [-0.43, 0.43]],
            [[-0.43, 0.43], [-0.43, -0.43]],
        ]
        return {"mode": "polylines", "outer": outer, "creases": creases}

    if shape_hint == "pool_table":
        outer = [[-0.5, -0.5], [0.5, -0.5], [0.5, 0.5], [-0.5, 0.5]]
        creases = [
            [[-0.40, -0.38], [0.40, -0.38]],
            [[0.40, -0.38], [0.40, 0.38]],
            [[0.40, 0.38], [-0.40, 0.38]],
            [[-0.40, 0.38], [-0.40, -0.38]],
        ]
        return {"mode": "polylines", "outer": outer, "creases": creases}

    outer = [[-0.5, -0.5], [0.5, -0.5], [0.5, 0.5], [-0.5, 0.5]]
    creases = [[[-0.46, 0.40], [0.46, 0.40]]]
    return {"mode": "polylines", "outer": outer, "creases": creases}


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        while chunk := fh.read(65536):
            h.update(chunk)
    return h.hexdigest()


def _save_thumb_png(path: Path, width: int, height: int, rgba: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        from PIL import Image  # type: ignore

        img = Image.frombytes("RGBA", (width, height), rgba)
        # Quantized RGBA/P keeps 128x128 thumbnails ultra compact (~4-9 KB each)
        q_img = img.convert("RGB").quantize(colors=128, method=Image.Quantize.FASTOCTREE)
        q_img.save(path, format="PNG", optimize=True)
        return
    except ImportError:
        pass
    native_3d.write_rgba_png(path, width, height, rgba)


def _load_builtin_74() -> dict[str, dict]:
    from EstiSketch import fixtures_catalog

    # Read pristine built-in definitions prior to manifest expansion
    return {
        k: dict(v)
        for k, v in getattr(fixtures_catalog, "_BASE_FIXTURE_CATALOG", fixtures_catalog.FIXTURE_CATALOG).items()
    }


def _default_recolor_for_builtin(sym: str, cat: str) -> list[str]:
    low = sym.lower()
    if any(k in low for k in ("toilet", "bathtub", "sink")):
        return ["Porcelain"]
    if any(k in low for k in ("refrigerator", "range", "cooktop", "oven", "dishwasher", "microwave")):
        return ["StainlessSteel"]
    if any(k in low for k in ("sofa", "loveseat", "armchair", "office_chair")):
        return ["Upholstery", "Cushion"]
    if "bed_" in low:
        return ["PrimaryWood", "Bedding"]
    if any(k in low for k in ("table", "desk", "dresser", "nightstand", "bookshelf", "tv_console", "dining_chair")):
        return ["PrimaryWood"]
    if "cabinet" in cat or "vanity" in cat:
        return ["Body"]
    return ["Body"]


def build_all(skip_blender: bool = False) -> None:
    """Execute Blender sculpt generators, inspect meshes, emit manifest v2 & render 3D thumbs."""
    if not native_3d.is_native_3d_available():
        raise RuntimeError(f"_native_3d unavailable: {native_3d.native_3d_load_error()}")

    if not skip_blender:
        gen_script = Path(__file__).resolve().parent / "run_blender_generators.py"
        subprocess.run(
            ["blender", "--background", "--python", str(gen_script)],
            check=True,
        )

    base_74 = _load_builtin_74()
    all_specs: dict[str, dict] = {}
    for sym, spec in base_74.items():
        all_specs[sym] = {**spec, "_is_builtin_74": True}
    for sym, spec in EXPANSION_SPECS.items():
        all_specs[sym] = {**spec, "_is_builtin_74": False}

    manifest_assets: dict[str, dict[str, object]] = {}
    license_lines: list[str] = [
        "# EstiSketch 3D Architectural Asset Pack — Provenance & Licensing",
        "",
        "All bundled models in `src/EstiSketch/assets_3d/` are released clean-room under **`CC0-1.0`**",
        "(Public Domain) for friction-free commercial and open-source distribution.",
        "",
        "- **Recolor Slots:** Material slots listed in `recolor_slots` within `manifest.json` inherit",
        "  custom colors & PBR presets from the Fixture Properties inspector and 3D Paint Brush.",
        "- **Generators:** Sculpted `.glb` meshes live under `<category>/<id>.glb`; parametric",
        "  cabinetry/millwork/rugs use native Rust `parametric_rust` builders.",
        "",
        "## Bundled Asset Ledger",
        "",
        "| Asset ID | Label | Category | Generator | Tris | Size (m) | License |",
        "| :--- | :--- | :--- | :--- | :---: | :--- | :--- |",
    ]

    for sym, spec in all_specs.items():
        w_m = round(float(spec["width"]) * INCH_TO_M, 4)
        d_m = round(float(spec["depth"]) * INCH_TO_M, 4)
        h_m = round(float(spec["height"]) * INCH_TO_M, 4)
        elev_in = float(spec.get("elevation", 0.0) or 0.0)
        cat = str(spec["category"])
        is_builtin_74 = bool(spec.get("_is_builtin_74", False))
        glb_rel = GLB_REL_PATHS.get(sym)

        if glb_rel is not None:
            glb_path = ASSETS_ROOT / glb_rel
            if not glb_path.is_file():
                raise FileNotFoundError(f"Expected generated GLB missing: {glb_path}")
            info = native_3d.inspect_3d_asset(glb_path)
            tri_count = int(info.triangle_count)
            # Keep nominal tabletop/cooktop height on range_stove so cabinet countertops align
            if sym == "range_stove":
                native_size = [w_m, d_m, h_m]
            else:
                native_size = [round(c, 4) for c in info.size_m]
            recolor = list(
                spec.get("recolor_slots") or _default_recolor_for_builtin(sym, cat)
            )
            if is_builtin_74:
                symbol_2d: dict[str, object] = {
                    "mode": "builtin_cairo",
                    "outer": [],
                    "creases": [],
                }
            else:
                symbol_2d = {
                    "mode": "polylines",
                    "outer": [[round(p[0], 4), round(p[1], 4)] for p in info.symbol_2d_outer],
                    "creases": [
                        [
                            [round(seg[0][0], 4), round(seg[0][1], 4)],
                            [round(seg[1][0], 4), round(seg[1][1], 4)],
                        ]
                        for seg in info.symbol_2d_creases
                    ],
                }
            generator = "glb"
            sha = _sha256_file(glb_path)
            source = "tools/asset_pipeline/generators/"
        else:
            generator = "parametric_rust"
            tri_count = 0
            native_size = [w_m, d_m, h_m]
            recolor = list(spec.get("recolor_slots") or _default_recolor_for_builtin(sym, cat))
            if is_builtin_74:
                symbol_2d = {"mode": "builtin_cairo", "outer": [], "creases": []}
            else:
                symbol_2d = _parametric_symbol_2d(str(spec.get("shape_2d", "rect")))
            sha = ""
            source = "rust/crates/estisketch_3d_core/"

        thumb_rel = f"thumbs/{sym}.png"
        entry: dict[str, object] = {
            "label": str(spec["label"]),
            "category": cat,
            "tags": list(spec.get("tags") or [cat.replace("_", " "), sym.replace("_", " ")]),
            "short_tag": str(spec.get("short_tag") or sym[:4].upper()),
            "generator": generator,
            "glb": glb_rel,
            "native_size_m": native_size,
            "default_size_in": [
                float(spec["width"]),
                float(spec["depth"]),
                float(spec["height"]),
            ],
            "has_countertop": bool(spec.get("has_countertop", False)),
            "countertop_overhang": float(spec.get("countertop_overhang", 0.0) or 0.0),
            "is_upper": bool(spec.get("is_upper", False)),
            "resizable_axes": ["width", "depth", "height"],
            "aspect_lock": bool(spec.get("aspect_lock", False)),
            "mount_surface": str(spec.get("mount_surface", "auto")),
            "default_elevation_in": elev_in,
            "wall_snap": "back_flush",
            "anchor": "bottom_center",
            "recolor_slots": recolor,
            "symbol_2d": symbol_2d,
            "thumbnail": thumb_rel,
            "tri_count": tri_count,
            "license": "CC0-1.0",
            "source": source,
            "author": "EstiSketch Project",
            "sha256": sha,
        }
        manifest_assets[sym] = entry
        sz_str = f"{native_size[0]:.2f}×{native_size[1]:.2f}×{native_size[2]:.2f}"
        license_lines.append(
            f"| `{sym}` | {entry['label']} | `{cat}` | `{generator}` | {tri_count} | {sz_str} | CC0-1.0 |"
        )

    manifest_doc = {"schema_version": 2, "assets": manifest_assets}
    (ASSETS_ROOT / "manifest.json").write_text(
        json.dumps(manifest_doc, indent=2), encoding="utf-8"
    )
    (ASSETS_ROOT / "LICENSES.md").write_text("\n".join(license_lines) + "\n", encoding="utf-8")

    # Render crisp 128x128 3D preview thumbnails via offscreen EGL
    session = native_3d.create_native_session()
    session.set_asset_root(str(ASSETS_ROOT))
    THUMBS_DIR.mkdir(parents=True, exist_ok=True)
    rendered = 0
    for sym, entry in manifest_assets.items():
        w_m, d_m, h_m = entry["native_size_m"]  # type: ignore[misc]
        raw_overhang = entry["countertop_overhang"]
        overhang_in = float(raw_overhang) if isinstance(raw_overhang, (int, float, str)) else 0.0
        fx = FixtureIR(
            id=f"thumb_{sym}",
            level_id="lvl_0",
            symbol_type=sym,
            category=str(entry["category"]),
            loc_m=(0.0, 0.0, 0.0),
            rot_z_rad=0.0,
            width_m=float(w_m),
            depth_m=float(d_m),
            height_m=float(h_m),
            has_countertop=bool(entry["has_countertop"]),
            countertop_overhang_m=overhang_in * INCH_TO_M,
            countertop_thickness_m=0.0381,
            countertop_material="quartz",
            has_backsplash=False,
        )
        sc = SceneIR(
            schema_version=SCENE_IR_SCHEMA_VERSION,
            levels=[
                LevelIR(
                    id="lvl_0",
                    name="Level 1",
                    elevation_m=0.0,
                    height_m=2.7432,
                    floor_thickness_m=0.254,
                )
            ],
            fixtures=[fx],
        )
        session.load_scene(sc.to_json())
        session.set_camera_preset("iso")
        session.fit_scene()
        session.set_auto_hide_roofs(False)
        rgba = session.render_offscreen_rgba(128, 128)
        _save_thumb_png(ASSETS_ROOT / str(entry["thumbnail"]), 128, 128, rgba)
        rendered += 1

    print(
        f"Built manifest v2 with {len(manifest_assets)} assets "
        f"({rendered} 128x128 thumbnails rendered)."
    )


if __name__ == "__main__":
    build_all()
