"""CLI helper to build and validate starter `.esk-pack` release archives."""

from __future__ import annotations

import argparse
from pathlib import Path
import sys

_REPO_ROOT = Path(__file__).resolve().parents[2]
_SRC_ROOT = _REPO_ROOT / "src"
if str(_SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(_SRC_ROOT))

from EstiSketch.asset_packs import build_esk_pack_zip, validate_esk_pack_zip  # noqa: E402


def package_directory_as_esk_pack(source_dir: Path, output_path: Path) -> Path:
    """Bundle a prepared pack folder containing ``pack.json``, ``manifest.json``, and ``LICENSES.md``."""
    import json

    pack_meta = json.loads((source_dir / "pack.json").read_text(encoding="utf-8"))
    manifest_dict = json.loads((source_dir / "manifest.json").read_text(encoding="utf-8"))
    licenses_md = (source_dir / "LICENSES.md").read_text(encoding="utf-8")
    asset_files: dict[str, bytes] = {}
    for file_path in sorted(source_dir.rglob("*")):
        if not file_path.is_file():
            continue
        rel = file_path.relative_to(source_dir).as_posix()
        if rel in ("pack.json", "manifest.json", "LICENSES.md"):
            continue
        asset_files[rel] = file_path.read_bytes()
    return build_esk_pack_zip(output_path, pack_meta, manifest_dict, asset_files, licenses_md)


def main(argv: list[str] | None = None) -> int:
    """Parse CLI arguments, package ``--source``, and verify the resulting `.esk-pack`."""
    parser = argparse.ArgumentParser(description="Build and validate an EstiSketch .esk-pack ZIP.")
    parser.add_argument("--source", required=True, type=Path, help="Pack source directory.")
    parser.add_argument("--output", required=True, type=Path, help="Output .esk-pack path.")
    args = parser.parse_args(argv)

    built = package_directory_as_esk_pack(args.source, args.output)
    check = validate_esk_pack_zip(built)
    if not check.valid or check.metadata is None:
        print("Validation failed:", "; ".join(check.errors), file=sys.stderr)
        return 1
    print(
        f"Built valid pack: {built} "
        f"({check.metadata.pack_id} v{check.metadata.version}, {check.metadata.asset_count} assets)"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
