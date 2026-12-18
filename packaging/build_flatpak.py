#!/usr/bin/env python3
"""Build a self-contained single-file Flatpak bundle (``.flatpak``) for EstiSketch."""

from __future__ import annotations

import argparse
import ast
import os
from pathlib import Path
import re
import shutil
import subprocess

PROJECT_ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = PROJECT_ROOT / "src"
BUILD_DIR = PROJECT_ROOT / "build_flatpak"
DIST_DIR = PROJECT_ROOT / "dist"
FLATPAK_DIR = PROJECT_ROOT / "packaging" / "flatpak"
MANIFEST_PATH = FLATPAK_DIR / "io.github.andyswings.EstiSketch.yml"
METAINFO_PATH = FLATPAK_DIR / "io.github.andyswings.EstiSketch.metainfo.xml"

APP_ID = "io.github.andyswings.EstiSketch"
RUNTIME_VERSION = "50"
FREEDESKTOP_SDK_VERSION = "25.08"
FLATHUB_REPO_URL = "https://dl.flathub.org/repo/flathub.flatpakrepo"
FLATHUB_RUNTIME_REPO_URL = "https://flathub.org/repo/flathub.flatpakrepo"


def read_app_version() -> str:
    """Read ``__version__`` from ``src/EstiSketch/version.py`` without importing GTK."""
    version_file = SRC_DIR / "EstiSketch" / "version.py"
    text = version_file.read_text(encoding="utf-8")
    match = re.search(r"^__version__\s*=\s*(.+)$", text, re.MULTILINE)
    if not match:
        raise RuntimeError(f"Could not find __version__ in {version_file}")
    return str(ast.literal_eval(match.group(1).strip()))


def _require_tool(name: str) -> str:
    """Return the resolved executable path for ``name`` or raise ``RuntimeError``."""
    resolved = shutil.which(name)
    if not resolved:
        raise RuntimeError(
            f"Required tool '{name}' was not found on PATH. "
            "Install flatpak and flatpak-builder first."
        )
    return resolved


def _detect_flatpak_arch(explicit_arch: str | None = None) -> str:
    """Detect the target Flatpak architecture (for example ``x86_64`` or ``aarch64``)."""
    if explicit_arch and explicit_arch.strip():
        return explicit_arch.strip()
    try:
        res = subprocess.run(
            ["flatpak", "--default-arch"],
            capture_output=True,
            text=True,
            check=True,
        )
        arch = res.stdout.strip()
        if arch:
            return arch
    except (OSError, subprocess.SubprocessError):
        pass
    return "x86_64"


def _is_ref_installed(ref: str) -> bool:
    """Return ``True`` when a Flatpak runtime/extension ref is already installed."""
    for scope_flag in ("--user", "--system"):
        res = subprocess.run(
            ["flatpak", "info", scope_flag, ref],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        )
        if res.returncode == 0:
            return True
    return False


def ensure_flathub_and_runtimes(arch: str) -> None:
    """Ensure the Flathub user remote and required GNOME/Rust runtimes are installed."""
    subprocess.run(
        [
            "flatpak",
            "remote-add",
            "--if-not-exists",
            "--user",
            "flathub",
            FLATHUB_REPO_URL,
        ],
        check=True,
    )
    required_refs = [
        f"org.gnome.Platform/{arch}/{RUNTIME_VERSION}",
        f"org.gnome.Sdk/{arch}/{RUNTIME_VERSION}",
        f"org.freedesktop.Sdk.Extension.rust-stable/{arch}/{FREEDESKTOP_SDK_VERSION}",
    ]
    missing = [ref for ref in required_refs if not _is_ref_installed(ref)]
    if not missing:
        print("Required Flatpak runtimes are already installed.")
        return

    print("Installing missing Flatpak runtimes:", ", ".join(missing))
    subprocess.run(
        ["flatpak", "install", "-y", "--noninteractive", "--user", "flathub", *missing],
        check=True,
    )


def validate_metainfo() -> None:
    """Validate AppStream metainfo XML when ``appstreamcli`` is installed."""
    if not METAINFO_PATH.is_file():
        raise FileNotFoundError(f"Flatpak metainfo XML not found: {METAINFO_PATH}")
    if shutil.which("appstreamcli") is None:
        print("appstreamcli not found; skipping metainfo XML validation.")
        return
    print(f"Validating AppStream metainfo: {METAINFO_PATH}")
    subprocess.run(
        ["appstreamcli", "validate", "--no-net", str(METAINFO_PATH)],
        check=True,
    )


def vendor_python_wheels(vendor_dir: Path, arch: str) -> None:
    """Download binary Python wheel dependencies inside ``org.gnome.Sdk`` for offline builds."""
    if vendor_dir.exists():
        shutil.rmtree(vendor_dir)
    vendor_dir.mkdir(parents=True, exist_ok=True)

    sdk_ref = f"org.gnome.Sdk/{arch}/{RUNTIME_VERSION}"
    print(f"Downloading numpy, openpyxl wheels inside {sdk_ref} -> {vendor_dir}")
    subprocess.run(
        [
            "flatpak",
            "run",
            "--share=network",
            f"--filesystem={vendor_dir}",
            "--env=PIP_DISABLE_PIP_VERSION_CHECK=1",
            "--command=pip3",
            sdk_ref,
            "download",
            "--only-binary=:all:",
            "-d",
            str(vendor_dir),
            "numpy>=1.26,<3",
            "openpyxl>=3.1,<4",
        ],
        check=True,
    )
    wheels = list(vendor_dir.glob("*.whl"))
    if not wheels:
        raise RuntimeError(f"No .whl files were downloaded into {vendor_dir}")


def vendor_rust_crates(vendor_dir: Path, arch: str) -> None:
    """Vendor locked Cargo crates for offline ``estisketch_3d_py`` compilation."""
    if vendor_dir.exists():
        shutil.rmtree(vendor_dir)
    vendor_dir.mkdir(parents=True, exist_ok=True)

    cargo_manifest = PROJECT_ROOT / "rust" / "Cargo.toml"
    print(f"Vendoring Rust crates from {cargo_manifest} -> {vendor_dir}")
    if shutil.which("cargo") is not None:
        subprocess.run(
            [
                "cargo",
                "vendor",
                "--locked",
                "--manifest-path",
                str(cargo_manifest),
                str(vendor_dir),
            ],
            cwd=str(PROJECT_ROOT),
            stdout=subprocess.DEVNULL,
            check=True,
        )
    else:
        sdk_ref = f"org.gnome.Sdk/{arch}/{RUNTIME_VERSION}"
        subprocess.run(
            [
                "flatpak",
                "run",
                "--share=network",
                f"--filesystem={PROJECT_ROOT}",
                "--env=PATH=/usr/lib/sdk/rust-stable/bin:/usr/bin",
                "--command=cargo",
                sdk_ref,
                "vendor",
                "--locked",
                "--manifest-path",
                str(cargo_manifest),
                str(vendor_dir),
            ],
            stdout=subprocess.DEVNULL,
            check=True,
        )


def build_flatpak_bundle(
    *,
    arch: str | None = None,
    skip_runtime_install: bool = False,
    install_local: bool = False,
    output_path: Path | None = None,
) -> Path:
    """Build the EstiSketch Flatpak repo and export a single-file ``.flatpak`` bundle."""
    _require_tool("flatpak")
    _require_tool("flatpak-builder")
    validate_metainfo()

    target_arch = _detect_flatpak_arch(arch)
    if not skip_runtime_install:
        ensure_flathub_and_runtimes(target_arch)

    version = read_app_version()
    DIST_DIR.mkdir(parents=True, exist_ok=True)
    BUILD_DIR.mkdir(parents=True, exist_ok=True)

    wheels_dir = BUILD_DIR / "vendor_wheels"
    cargo_vendor_dir = BUILD_DIR / "cargo-vendor"
    state_dir = BUILD_DIR / "state"
    repo_dir = BUILD_DIR / "repo"
    fb_build_dir = BUILD_DIR / "build-dir"

    vendor_python_wheels(wheels_dir, target_arch)
    vendor_rust_crates(cargo_vendor_dir, target_arch)

    print(f"Building Flatpak with {MANIFEST_PATH} (arch={target_arch})...")
    subprocess.run(
        [
            "flatpak-builder",
            "--user",
            "--force-clean",
            "--disable-rofiles-fuse",
            f"--arch={target_arch}",
            f"--state-dir={state_dir}",
            f"--repo={repo_dir}",
            str(fb_build_dir),
            str(MANIFEST_PATH),
        ],
        cwd=str(PROJECT_ROOT),
        env=os.environ.copy(),
        check=True,
    )

    bundle_path = (
        output_path.resolve()
        if output_path is not None
        else DIST_DIR / f"EstiSketch-{version}-{target_arch}.flatpak"
    )
    bundle_path.parent.mkdir(parents=True, exist_ok=True)
    if bundle_path.exists():
        bundle_path.unlink()

    print(f"Exporting Flatpak bundle -> {bundle_path}")
    subprocess.run(
        [
            "flatpak",
            "build-bundle",
            f"--arch={target_arch}",
            f"--runtime-repo={FLATHUB_RUNTIME_REPO_URL}",
            str(repo_dir),
            str(bundle_path),
            APP_ID,
        ],
        cwd=str(PROJECT_ROOT),
        check=True,
    )

    if install_local:
        print(f"Installing {bundle_path} for current user...")
        subprocess.run(
            ["flatpak", "install", "--user", "--reinstall", "-y", str(bundle_path)],
            check=True,
        )

    print(f"Flatpak bundle created: {bundle_path}")
    return bundle_path


def main(argv: list[str] | None = None) -> int:
    """CLI entry point for building the EstiSketch Flatpak bundle."""
    parser = argparse.ArgumentParser(
        description="Build EstiSketch single-file Flatpak bundle."
    )
    parser.add_argument(
        "--arch",
        default=None,
        help="Target Flatpak architecture (default: host flatpak --default-arch).",
    )
    parser.add_argument(
        "--skip-runtime-install",
        action="store_true",
        help="Skip installing GNOME Platform/SDK and Rust extension runtimes.",
    )
    parser.add_argument(
        "--install",
        action="store_true",
        help="Install the built .flatpak bundle into the user Flatpak installation.",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=None,
        help="Optional explicit output path for the .flatpak bundle.",
    )
    args = parser.parse_args(argv)
    build_flatpak_bundle(
        arch=args.arch,
        skip_runtime_install=bool(args.skip_runtime_install),
        install_local=bool(args.install),
        output_path=args.output,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
