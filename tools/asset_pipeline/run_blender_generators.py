"""Headless Blender entry script generating all sculpted `.glb` core assets."""

from __future__ import annotations

import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
GEN_DIR = HERE / "generators"
if str(GEN_DIR) not in sys.path:
    sys.path.insert(0, str(GEN_DIR))

import appliances  # noqa: E402
import bedroom_storage  # noqa: E402
import lighting_decor_site  # noqa: E402
import living_furniture  # noqa: E402
import plumbing  # noqa: E402


def main() -> None:
    repo_root = HERE.parent.parent
    assets_root = repo_root / "src" / "EstiSketch" / "assets_3d"
    generated: list[str] = []
    for mod in (
        plumbing,
        appliances,
        living_furniture,
        bedroom_storage,
        lighting_decor_site,
    ):
        generated.extend(mod.generate_all(assets_root))
    print(f"Generated {len(generated)} sculpted GLB assets into {assets_root}")


if __name__ == "__main__":
    main()
