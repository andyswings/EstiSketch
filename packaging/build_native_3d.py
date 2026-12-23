"""Build and install the native Rust PyO3 extension ``EstiSketch._native_3d``.

Invokes ``cargo build --release -p estisketch_3d_py`` and copies the resulting
``abi3`` shared library into ``src/EstiSketch/`` as ``_native_3d.abi3.so`` on
POSIX (or ``_native_3d.pyd`` on Windows). Safe to run directly in local dev
environments and CI workflows without requiring ``maturin``.
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
RUST_MANIFEST = REPO_ROOT / "rust" / "Cargo.toml"
PACKAGE_DIR = REPO_ROOT / "src" / "EstiSketch"


def _candidate_artifacts(
    target_dir: Path,
    profile: str,
    cargo_target: str | None = None,
) -> tuple[list[Path], Path]:
    if sys.platform == "win32":
        names = ["_native_3d.dll", "lib_native_3d.dll"]
        dest_path = PACKAGE_DIR / "_native_3d.pyd"
    elif sys.platform == "darwin":
        names = ["lib_native_3d.dylib"]
        dest_path = PACKAGE_DIR / "_native_3d.abi3.so"
    else:
        names = ["lib_native_3d.so"]
        dest_path = PACKAGE_DIR / "_native_3d.abi3.so"

    profile_dirs: list[Path] = []
    if cargo_target:
        profile_dirs.append(target_dir / cargo_target / profile)
    profile_dirs.append(target_dir / profile)

    candidates: list[Path] = [
        profile_dir / name for profile_dir in profile_dirs for name in names
    ]
    for name in names:
        candidates.extend(sorted(target_dir.glob(f"*/{profile}/{name}")))
    return candidates, dest_path


def build_native_extension(debug: bool = False) -> Path:
    """Compile ``estisketch_3d_py`` and install the binary module into ``src/EstiSketch``."""
    profile = "debug" if debug else "release"
    cmd = ["cargo", "build", "--manifest-path", str(RUST_MANIFEST), "-p", "estisketch_3d_py"]
    if not debug:
        cmd.append("--release")

    env = os.environ.copy()
    env.setdefault("PYO3_PYTHON", sys.executable)
    env.setdefault("PYO3_USE_ABI3_FORWARD_COMPATIBILITY", "1")

    subprocess.run(cmd, cwd=str(REPO_ROOT), env=env, check=True)

    target_dir = Path(env.get("CARGO_TARGET_DIR", str(REPO_ROOT / "rust" / "target")))
    cargo_target = env.get("CARGO_BUILD_TARGET", "").strip() or None
    candidates, dest_path = _candidate_artifacts(
        target_dir,
        profile,
        cargo_target=cargo_target,
    )
    src_path = next((p for p in candidates if p.is_file()), None)
    if src_path is None:
        searched = ", ".join(str(p) for p in candidates)
        raise FileNotFoundError(f"Built _native_3d artifact not found (checked: {searched})")

    PACKAGE_DIR.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(
        prefix=f".{dest_path.name}.",
        suffix=".tmp",
        dir=str(dest_path.parent),
    )
    os.close(fd)
    tmp_path = Path(tmp_name)
    try:
        shutil.copy2(src_path, tmp_path)
        os.replace(tmp_path, dest_path)
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise
    return dest_path


def main(argv: list[str] | None = None) -> int:
    """CLI entry point for building and staging ``EstiSketch._native_3d``."""
    parser = argparse.ArgumentParser(description="Build EstiSketch Rust _native_3d extension")
    parser.add_argument(
        "--debug",
        action="store_true",
        help="Build with cargo debug profile instead of --release",
    )
    args = parser.parse_args(argv)
    out = build_native_extension(debug=bool(args.debug))
    print(f"Installed native 3D module -> {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
