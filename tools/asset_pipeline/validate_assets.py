"""Contract & budget validation gate for `src/EstiSketch/assets_3d/` (Schema v2)."""

from __future__ import annotations

import json
from pathlib import Path
import sys

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
SRC_DIR = REPO_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from EstiSketch import native_3d  # noqa: E402

ASSETS_ROOT = SRC_DIR / "EstiSketch" / "assets_3d"
MAX_TOTAL_BYTES = 10 * 1024 * 1024  # 10 MB ceiling from docs/3d_asset_library_plan.md
MAX_TRIS_PER_GLB = 5000
ALLOWED_LICENSES = {"CC0-1.0", "MIT"}


def validate_assets(assets_root: Path = ASSETS_ROOT) -> list[str]:
    """Validate `manifest.json` v2, `.glb` meshes, 2D polylines, thumbnails, and size ceiling."""
    errors: list[str] = []
    manifest_path = assets_root / "manifest.json"
    if not manifest_path.is_file():
        return [f"Missing manifest: {manifest_path}"]

    try:
        doc = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return [f"Invalid JSON in {manifest_path}: {exc}"]

    if not isinstance(doc, dict) or doc.get("schema_version") != 2:
        errors.append("manifest.json must declare schema_version == 2")
        return errors

    assets = doc.get("assets")
    if not isinstance(assets, dict) or len(assets) < 120:
        errors.append(
            f"Expected >= 120 assets in manifest.json v2, found "
            f"{len(assets) if isinstance(assets, dict) else 0}"
        )
        return errors

    if not native_3d.is_native_3d_available():
        errors.append(f"_native_3d unavailable: {native_3d.native_3d_load_error()}")
        return errors

    licenses_path = assets_root / "LICENSES.md"
    if not licenses_path.is_file():
        errors.append("Missing LICENSES.md")

    for sym, entry in assets.items():
        if not isinstance(entry, dict):
            errors.append(f"{sym}: entry is not an object")
            continue

        lic = entry.get("license")
        if lic not in ALLOWED_LICENSES:
            errors.append(f"{sym}: prohibited or missing license {lic!r}")

        gen = entry.get("generator")
        glb_rel = entry.get("glb")
        native_sz = entry.get("native_size_m")
        if not isinstance(native_sz, list) or len(native_sz) != 3:
            errors.append(f"{sym}: invalid native_size_m {native_sz!r}")
            native_sz = [0.5, 0.5, 0.5]

        if gen == "glb":
            if not isinstance(glb_rel, str) or not glb_rel:
                errors.append(f"{sym}: generator='glb' requires non-empty glb path")
            else:
                glb_path = assets_root / glb_rel
                if not glb_path.is_file():
                    errors.append(f"{sym}: missing GLB file {glb_rel}")
                else:
                    try:
                        info = native_3d.inspect_3d_asset(glb_path)
                        if info.triangle_count > MAX_TRIS_PER_GLB or info.triangle_count <= 0:
                            errors.append(
                                f"{sym}: tri_count={info.triangle_count} outside 1..={MAX_TRIS_PER_GLB}"
                            )
                        tol = 0.015
                        for axis in range(2):
                            if abs(info.size_m[axis] - float(native_sz[axis])) > tol:
                                errors.append(
                                    f"{sym}: axis {axis} size mismatch {info.size_m[axis]:.3f} vs {native_sz[axis]}"
                                )
                        if sym != "range_stove" and abs(info.size_m[2] - float(native_sz[2])) > tol:
                            errors.append(
                                f"{sym}: height mismatch {info.size_m[2]:.3f} vs {native_sz[2]}"
                            )
                    except (OSError, RuntimeError, ValueError) as exc:
                        errors.append(f"{sym}: failed Rust inspection ({exc})")
        elif gen != "parametric_rust":
            errors.append(f"{sym}: unknown generator {gen!r}")

        sym_2d = entry.get("symbol_2d")
        if not isinstance(sym_2d, dict):
            errors.append(f"{sym}: missing symbol_2d dict")
        else:
            mode = sym_2d.get("mode")
            if mode == "polylines":
                outer = sym_2d.get("outer")
                if not isinstance(outer, list) or len(outer) < 3:
                    errors.append(f"{sym}: polylines mode requires >= 3 outer points")
                else:
                    for pt in outer:
                        if not isinstance(pt, list) or len(pt) < 2:
                            errors.append(f"{sym}: invalid symbol_2d outer point {pt!r}")
                            break
                        if abs(float(pt[0])) > 0.51 or abs(float(pt[1])) > 0.51:
                            errors.append(
                                f"{sym}: symbol_2d outer point out of [-0.5, 0.5]: {pt!r}"
                            )
                            break
            elif mode != "builtin_cairo":
                errors.append(f"{sym}: unknown symbol_2d.mode {mode!r}")

        thumb_rel = entry.get("thumbnail")
        if not isinstance(thumb_rel, str) or not (assets_root / thumb_rel).is_file():
            errors.append(f"{sym}: missing thumbnail {thumb_rel!r}")

    total_bytes = sum(p.stat().st_size for p in assets_root.rglob("*") if p.is_file())
    if total_bytes >= MAX_TOTAL_BYTES:
        errors.append(
            f"assets_3d payload too large: {total_bytes / (1024 * 1024):.2f} MB >= 10.00 MB"
        )

    return errors


def main() -> int:
    errors = validate_assets(ASSETS_ROOT)
    total_mb = sum(p.stat().st_size for p in ASSETS_ROOT.rglob("*") if p.is_file()) / (1024 * 1024)
    if errors:
        print(f"Asset validation FAILED ({len(errors)} errors, total={total_mb:.2f} MB):")
        for err in errors[:30]:
            print(f"  - {err}")
        return 1
    doc = json.loads((ASSETS_ROOT / "manifest.json").read_text(encoding="utf-8"))
    print(f"Asset validation PASSED: {len(doc['assets'])} assets, total={total_mb:.2f} MB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
