#!/usr/bin/env python3
"""End-to-end EstiSketch packaging & release QA verification script.

Validates version metadata consistency, packaging manifests (Linux ``.deb``,
Linux PyInstaller/AppImage, and Windows Conda/Constructor ``.exe``), Rust
native 3D build & tests, Python tests/linting, and isolated package extraction
smoke tests without polluting user build artifacts when ``--cleanup`` is set.
"""

from __future__ import annotations

import argparse
import ast
from dataclasses import asdict, dataclass, field
import json
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.parse
import xml.etree.ElementTree as ET

REPO_ROOT = Path(__file__).resolve().parent.parent


@dataclass
class CheckResult:
    """Outcome record for one packaging or QA verification step."""

    name: str
    status: str  # "PASS", "FAIL", "SKIP"
    details: str = ""
    errors: list[str] = field(default_factory=list)


def read_version_py(repo_root: Path = REPO_ROOT) -> str:
    """Read ``__version__`` from ``src/EstiSketch/version.py``."""
    version_file = repo_root / "src" / "EstiSketch" / "version.py"
    text = version_file.read_text(encoding="utf-8")
    match = re.search(r"^__version__\s*=\s*(.+)$", text, re.MULTILINE)
    if not match:
        raise RuntimeError(f"Could not locate __version__ in {version_file}")
    return str(ast.literal_eval(match.group(1).strip()))


def read_github_repo_py(repo_root: Path = REPO_ROOT) -> str:
    """Read ``GITHUB_REPO`` from ``src/EstiSketch/version.py``."""
    version_file = repo_root / "src" / "EstiSketch" / "version.py"
    text = version_file.read_text(encoding="utf-8")
    match = re.search(r"^GITHUB_REPO\s*=\s*(.+)$", text, re.MULTILINE)
    if not match:
        raise RuntimeError(f"Could not locate GITHUB_REPO in {version_file}")
    return str(ast.literal_eval(match.group(1).strip()))


def expected_appimage_update_info(
    github_repo: str = "andyswings/EstiSketch",
    arch: str = "x86_64",
) -> str:
    """Return the expected ``gh-releases-zsync`` AppImage update info string."""
    owner, repo = github_repo.split("/", 1)
    return f"gh-releases-zsync|{owner}|{repo}|latest|EstiSketch-*-{arch}.AppImage.zsync"


def version_to_pep440(raw_version: str) -> str:
    """Convert SemVer-style tags (e.g. ``0.4.0-beta``) to PEP 440 (``0.4.0b0``)."""
    m = re.fullmatch(
        r"(\d+\.\d+\.\d+)(?:-(alpha|beta|rc)(\d*))?",
        raw_version.strip(),
    )
    if not m:
        return raw_version.strip()
    base, tag, num = m.groups()
    if not tag:
        return base
    tag_map = {"alpha": "a", "beta": "b", "rc": "rc"}
    return f"{base}{tag_map[tag]}{num or '0'}"


def version_to_debian(raw_version: str) -> str:
    """Convert SemVer pre-release tags to Debian tilde notation (``~beta``)."""
    return re.sub(r"-(alpha|beta|rc)", r"~\1", raw_version.strip())


def check_version_consistency(repo_root: Path = REPO_ROOT) -> list[str]:
    """Verify ``version.py``, ``conda-recipe``, ``construct.yaml``, and workflow match."""
    errors: list[str] = []
    raw_ver = read_version_py(repo_root)
    pep440_ver = version_to_pep440(raw_ver)

    meta_yaml = repo_root / "conda-recipe" / "meta.yaml"
    if not meta_yaml.is_file():
        errors.append(f"Missing conda recipe: {meta_yaml}")
    else:
        meta_text = meta_yaml.read_text(encoding="utf-8")
        m_meta = re.search(
            r'^\s*\{%\s*set\s+version\s*=\s*"([^"]+)"\s*%\}',
            meta_text,
            re.MULTILINE,
        )
        if not m_meta:
            errors.append("conda-recipe/meta.yaml is missing {% set version = ... %}")
        elif m_meta.group(1) != pep440_ver:
            errors.append(
                f"conda-recipe/meta.yaml version '{m_meta.group(1)}' != expected "
                f"PEP 440 '{pep440_ver}' (from version.py '{raw_ver}')"
            )

    construct_yaml = repo_root / "construct.yaml"
    if not construct_yaml.is_file():
        errors.append(f"Missing Constructor config: {construct_yaml}")
    else:
        ctor_text = construct_yaml.read_text(encoding="utf-8")
        m_ver = re.search(r"^version:\s*(.+)$", ctor_text, re.MULTILINE)
        if not m_ver:
            errors.append("construct.yaml is missing top-level 'version:'")
        elif m_ver.group(1).strip() != raw_ver:
            errors.append(
                f"construct.yaml version '{m_ver.group(1).strip()}' != '{raw_ver}'"
            )

        m_spec = re.search(r"^\s*-\s*estisketch\s+(\S+)", ctor_text, re.MULTILINE)
        if not m_spec:
            errors.append("construct.yaml is missing pinned '- estisketch <version>' spec")
        elif m_spec.group(1).strip() != pep440_ver:
            errors.append(
                f"construct.yaml estisketch spec '{m_spec.group(1).strip()}' != '{pep440_ver}'"
            )

    release_yml = repo_root / ".github" / "workflows" / "release.yml"
    if release_yml.is_file():
        rel_text = release_yml.read_text(encoding="utf-8")
        if 'grep -q "EstiSketch 0.4.0-beta"' in rel_text:
            errors.append(
                ".github/workflows/release.yml contains hardcoded 'EstiSketch 0.4.0-beta' grep"
            )

    metainfo_xml = (
        repo_root / "packaging" / "flatpak" / "io.github.andyswings.EstiSketch.metainfo.xml"
    )
    if not metainfo_xml.is_file():
        errors.append(f"Missing Flatpak metainfo XML: {metainfo_xml}")
    else:
        try:
            tree = ET.parse(metainfo_xml)
            release_elem = tree.getroot().find("./releases/release")
            if release_elem is None:
                errors.append(
                    "Flatpak metainfo XML is missing <releases><release .../></releases>"
                )
            else:
                meta_ver = (release_elem.attrib.get("version") or "").strip()
                if meta_ver != raw_ver:
                    errors.append(
                        f"Flatpak metainfo top release version '{meta_ver}' != '{raw_ver}'"
                    )
        except ET.ParseError as exc:
            errors.append(f"Invalid Flatpak metainfo XML ({metainfo_xml}): {exc}")

    snapcraft_yaml = repo_root / "snap" / "snapcraft.yaml"
    if snapcraft_yaml.is_file():
        snap_text = snapcraft_yaml.read_text(encoding="utf-8")
        m_snap = re.search(
            r'^version:\s*["\']?([^"\'\s]+)["\']?',
            snap_text,
            re.MULTILINE,
        )
        if not m_snap:
            errors.append("snap/snapcraft.yaml is missing top-level 'version:'")
        elif m_snap.group(1).strip() != raw_ver:
            errors.append(
                f"snap/snapcraft.yaml version '{m_snap.group(1).strip()}' != '{raw_ver}'"
            )

    return errors


def check_packaging_manifests(repo_root: Path = REPO_ROOT) -> list[str]:
    """Audit packaging configs for native 3D, 3D assets, sample projects, and entrypoints."""
    errors: list[str] = []

    required_files = [
        "pyproject.toml",
        "packaging/build_native_3d.py",
        "packaging/build_deb.py",
        "packaging/build_flatpak.py",
        "packaging/flatpak/io.github.andyswings.EstiSketch.yml",
        "packaging/flatpak/io.github.andyswings.EstiSketch.desktop",
        "packaging/flatpak/io.github.andyswings.EstiSketch.metainfo.xml",
        "packaging/estisketch.spec",
        "packaging/estisketch.desktop",
        "packaging/build_pyinstaller_appimage.sh",
        "packaging/build_windows_installer.ps1",
        "packaging/build_macos_installer.sh",
        "packaging/build_macos_universal_pkg.py",
        "packaging/make_icns.py",
        "rust/Cargo.toml",
        "rust/crates/estisketch_3d_rt/Cargo.toml",
        "rust/crates/estisketch_3d_py/Cargo.toml",
        "src/EstiSketch/View3D/photo_render_dialog.py",
        "conda-recipe/meta.yaml",
        "conda-recipe/bld.bat",
        "conda-recipe/build.sh",
        "menu/estisketch-menu.json",
        "construct.yaml",
        "snap/snapcraft.yaml",
        "snap/gui/icon.png",
        "src/EstiSketch/assets_3d/manifest.json",
    ]
    for rel in required_files:
        if not (repo_root / rel).exists():
            errors.append(f"Missing required packaging file: {rel}")

    pyproject = (repo_root / "pyproject.toml").read_text(encoding="utf-8")
    for token in ("assets_3d/*.json", "assets_3d/*/*.glb", "_native_3d*.so", "_native_3d*.pyd"):
        if token not in pyproject:
            errors.append(f"pyproject.toml package-data is missing '{token}'")

    spec_text = (repo_root / "packaging" / "estisketch.spec").read_text(encoding="utf-8")
    for token in ("assets_3d", "_native_3d", "demo_houses", "openpyxl", "et_xmlfile"):
        if token not in spec_text:
            errors.append(f"packaging/estisketch.spec is missing '{token}' bundling")
    if "bathroom_remodel" in spec_text:
        errors.append("packaging/estisketch.spec must not bundle 'bathroom_remodel'")

    rust_ws = (repo_root / "rust" / "Cargo.toml").read_text(encoding="utf-8")
    if "crates/estisketch_3d_rt" not in rust_ws:
        errors.append("rust/Cargo.toml is missing 'crates/estisketch_3d_rt' workspace member")

    rt_cargo = (repo_root / "rust" / "crates" / "estisketch_3d_rt" / "Cargo.toml").read_text(
        encoding="utf-8"
    )
    rt_cargo_low = rt_cargo.lower()
    for forbidden in ("oidn", "openimagedenoise"):
        if forbidden in rt_cargo_low:
            errors.append(
                f"rust/crates/estisketch_3d_rt/Cargo.toml must not depend on '{forbidden}'"
            )

    py_cargo = (repo_root / "rust" / "crates" / "estisketch_3d_py" / "Cargo.toml").read_text(
        encoding="utf-8"
    )
    if "estisketch_3d_rt" not in py_cargo:
        errors.append(
            "rust/crates/estisketch_3d_py/Cargo.toml is missing 'estisketch_3d_rt' dependency"
        )

    appimage_sh = (
        repo_root / "packaging" / "build_pyinstaller_appimage.sh"
    ).read_text(encoding="utf-8")
    for token in (
        "build_native_3d.py",
        "XKB_CONFIG_ROOT",
        "xkeyboard-config-2",
        "usr/share/X11/xkb",
        "X-AppImage-Homepage=",
        "X-AppImage-Name=",
        "X-AppImage-Version=",
        "X-AppImage-Arch=",
        "X-AppImage-UpdateURL=",
        "gh-releases-zsync|",
        '-u "$UPDATE_INFO"',
        "OUTPUT_ZSYNC",
    ):
        if token not in appimage_sh:
            errors.append(
                f"packaging/build_pyinstaller_appimage.sh is missing '{token}'"
            )
    for forbidden in ("libopenimagedenoise", "oidn"):
        if forbidden in appimage_sh.lower():
            errors.append(
                f"packaging/build_pyinstaller_appimage.sh must not bundle '{forbidden}'"
            )

    deb_text = (repo_root / "packaging" / "build_deb.py").read_text(encoding="utf-8")
    for token in (
        "build_native_3d.py",
        "estisketch.desktop",
        "demo_houses",
        'APP_NAME = "estisketch"',
        "python3-openpyxl",
    ):
        if token not in deb_text:
            errors.append(f"packaging/build_deb.py is missing '{token}'")
    if "bathroom_remodel" in deb_text:
        errors.append("packaging/build_deb.py must not bundle 'bathroom_remodel'")
    for forbidden in ("openimagedenoise", "oidn"):
        if forbidden in deb_text.lower():
            errors.append(f"packaging/build_deb.py must not reference '{forbidden}'")

    ps1_text = (repo_root / "packaging" / "build_windows_installer.ps1").read_text(
        encoding="utf-8"
    )
    for token in (
        "rust",
        "crates",
        "conda-recipe",
        "RELEASE_NOTES.md",
        "demo_houses",
        "patch_constructor_upgrade.py",
    ):
        if token not in ps1_text:
            errors.append(f"packaging/build_windows_installer.ps1 is missing '{token}' staging")
    if "bathroom_remodel" in ps1_text:
        errors.append("packaging/build_windows_installer.ps1 must not stage 'bathroom_remodel'")
    for forbidden in ("openimagedenoise", "oidn"):
        if forbidden in ps1_text.lower():
            errors.append(
                f"packaging/build_windows_installer.ps1 must not bundle '{forbidden}'"
            )

    bld_bat = (repo_root / "conda-recipe" / "bld.bat").read_text(encoding="utf-8")
    for token in ("build_native_3d.py", "RELEASE_NOTES.md", "demo_houses"):
        if token not in bld_bat:
            errors.append(f"conda-recipe/bld.bat is missing '{token}'")
    if "bathroom_remodel" in bld_bat:
        errors.append("conda-recipe/bld.bat must not bundle 'bathroom_remodel'")

    mac_sh = (repo_root / "packaging" / "build_macos_installer.sh").read_text(encoding="utf-8")
    for token in (
        "rust",
        "crates",
        "conda-recipe",
        "RELEASE_NOTES.md",
        "demo_houses",
        "patch_constructor_upgrade.py",
    ):
        if token not in mac_sh:
            errors.append(f"packaging/build_macos_installer.sh is missing '{token}' staging")
    if "bathroom_remodel" in mac_sh:
        errors.append("packaging/build_macos_installer.sh must not stage 'bathroom_remodel'")

    build_sh = (repo_root / "conda-recipe" / "build.sh").read_text(encoding="utf-8")
    for token in ("build_native_3d.py", "make_icns.py", "RELEASE_NOTES.md", "demo_houses"):
        if token not in build_sh:
            errors.append(f"conda-recipe/build.sh is missing '{token}'")
    if "bathroom_remodel" in build_sh:
        errors.append("conda-recipe/build.sh must not bundle 'bathroom_remodel'")

    ctor_text = (repo_root / "construct.yaml").read_text(encoding="utf-8")
    for token in (
        "installer_type: pkg",
        "reverse_domain_identifier",
        "uninstall_name: EstiSketch",
        "openpyxl",
    ):
        if token not in ctor_text:
            errors.append(f"construct.yaml is missing key '{token}'")

    meta_text = (repo_root / "conda-recipe" / "meta.yaml").read_text(encoding="utf-8")
    if "- openpyxl" not in meta_text:
        errors.append("conda-recipe/meta.yaml is missing '- openpyxl'")

    menu_path = repo_root / "menu" / "estisketch-menu.json"
    if menu_path.is_file():
        try:
            menu_data = json.loads(menu_path.read_text(encoding="utf-8"))
            items = menu_data.get("menu_items") or []
            osx_cfg = items[0].get("platforms", {}).get("osx") if items else None
            if not isinstance(osx_cfg, dict) or "CFBundleIdentifier" not in osx_cfg:
                errors.append(
                    "menu/estisketch-menu.json is missing platforms.osx.CFBundleIdentifier"
                )
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            errors.append(f"Invalid menu/estisketch-menu.json: {exc}")

    desktop_text = (repo_root / "packaging" / "estisketch.desktop").read_text(encoding="utf-8")
    if "Exec=estisketch" not in desktop_text:
        errors.append("packaging/estisketch.desktop is missing 'Exec=estisketch'")
    if "X-AppImage-Version=" in desktop_text:
        errors.append(
            "packaging/estisketch.desktop must not hardcode 'X-AppImage-Version='"
        )

    flatpak_dir = repo_root / "packaging" / "flatpak"
    flatpak_manifest = flatpak_dir / "io.github.andyswings.EstiSketch.yml"
    if flatpak_manifest.is_file():
        fp_text = flatpak_manifest.read_text(encoding="utf-8")
        for token in (
            "io.github.andyswings.EstiSketch",
            "estisketch_3d_py",
            "RELEASE_NOTES.md",
            "share/estisketch/examples/demo_houses",
            "metainfo.xml",
            "numpy",
            "openpyxl",
        ):
            if token not in fp_text:
                errors.append(
                    f"packaging/flatpak/io.github.andyswings.EstiSketch.yml is missing '{token}'"
                )
        if "share/estisketch/examples/bathroom_remodel" in fp_text:
            errors.append(
                "packaging/flatpak/io.github.andyswings.EstiSketch.yml must not bundle "
                "'bathroom_remodel'"
            )

    flatpak_desktop = flatpak_dir / "io.github.andyswings.EstiSketch.desktop"
    if flatpak_desktop.is_file():
        fp_desk_text = flatpak_desktop.read_text(encoding="utf-8")
        for token in (
            "Exec=estisketch",
            "Icon=io.github.andyswings.EstiSketch",
            "StartupWMClass=io.github.andyswings.EstiSketch",
        ):
            if token not in fp_desk_text:
                errors.append(
                    "packaging/flatpak/io.github.andyswings.EstiSketch.desktop "
                    f"is missing '{token}'"
                )

    flatpak_metainfo = flatpak_dir / "io.github.andyswings.EstiSketch.metainfo.xml"
    if flatpak_metainfo.is_file() and shutil.which("appstreamcli") is not None:
        val_proc = _run_cmd(["appstreamcli", "validate", "--no-net", str(flatpak_metainfo)])
        if val_proc.returncode != 0:
            errors.append(
                "appstreamcli validate failed for Flatpak metainfo: "
                f"{val_proc.stderr.strip() or val_proc.stdout.strip()}"
            )

    snap_manifest = repo_root / "snap" / "snapcraft.yaml"
    if snap_manifest.is_file():
        snap_text = snap_manifest.read_text(encoding="utf-8")
        for token in (
            "base: core24",
            "extensions: [gnome]",
            "interface: dbus",
            "io.github.andyswings.EstiSketch",
            "opengl",
            "home",
            "removable-media",
            "rustup",
            "build_native_3d.py",
            "RELEASE_NOTES.md",
            "examples/demo_houses",
            "estisketch.desktop",
            "${SNAP}/meta/gui/icon.png",
            "openpyxl",
        ):
            if token not in snap_text:
                errors.append(f"snap/snapcraft.yaml is missing '{token}'")
        if "bathroom_remodel" in snap_text:
            errors.append("snap/snapcraft.yaml must not bundle 'bathroom_remodel'")

    return errors


def _run_cmd(
    cmd: list[str],
    *,
    cwd: Path = REPO_ROOT,
    env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        cmd,
        cwd=str(cwd),
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


def _native_3d_rt_smoke_code(*, render_frame: bool = False) -> str:
    """Return a compact Python snippet verifying ``estisketch_3d_rt`` FFI bindings."""
    parts = [
        "from EstiSketch import _native_3d, native_3d;",
        "from EstiSketch.View3D import photo_render_dialog;",
        "assert native_3d.is_native_3d_available(), native_3d.native_3d_load_error();",
        "assert hasattr(_native_3d, 'PyRenderJob');",
        "info = _native_3d.rt_thread_info();",
        "assert isinstance(info, tuple) and len(info) == 2 and info[0] >= 1, info;",
        "assert hasattr(_native_3d.NativeSceneSession, 'render_raytrace_rgba');",
        "assert hasattr(_native_3d.NativeSceneSession, 'start_photo_render');",
    ]
    if render_frame:
        parts.extend(
            [
                "from EstiSketch.scene_ir.schema import SceneIR;",
                "sess = native_3d.create_native_session();",
                "sess.load_scene(SceneIR().to_json());",
                "rgba = sess.render_raytrace_rgba(16, 12, samples=1, max_bounces=1);",
                "assert len(rgba) == 16 * 12 * 4, len(rgba);",
            ]
        )
    parts.append("print('RT_SMOKE_OK')")
    return " ".join(parts)


def check_native_3d_rt_runtime(repo_root: Path = REPO_ROOT) -> list[str]:
    """Verify compiled ``estisketch_3d_rt`` bindings and execute a tiny headless render."""
    env = os.environ.copy()
    env["PYTHONPATH"] = str(repo_root / "src")
    env.setdefault("GDK_BACKEND", "x11")
    env.setdefault("GSK_RENDERER", "cairo")
    env.setdefault("GTK_A11Y", "none")
    proc = _run_cmd(
        [sys.executable, "-c", _native_3d_rt_smoke_code(render_frame=True)],
        cwd=repo_root,
        env=env,
    )
    if proc.returncode != 0 or "RT_SMOKE_OK" not in proc.stdout:
        detail = proc.stderr.strip() or proc.stdout.strip()
        return [f"estisketch_3d_rt runtime smoke check failed: {detail}"]
    return []


def verify_deb_artifact(deb_path: Path, expected_version: str) -> list[str]:
    """Inspect a built ``.deb`` archive, extract it cleanly, and smoke-test imports."""
    errors: list[str] = []
    deb_path = deb_path.resolve()
    if not deb_path.is_file():
        return [f"Debian archive not found: {deb_path}"]
    if shutil.which("dpkg-deb") is None:
        return ["dpkg-deb binary is not available on PATH"]

    expected_deb_ver = version_to_debian(expected_version)

    info = _run_cmd(["dpkg-deb", "--info", str(deb_path)])
    if info.returncode != 0:
        return [f"dpkg-deb --info failed: {info.stderr.strip()}"]
    if "Package: estisketch" not in info.stdout:
        errors.append("dpkg-deb --info missing 'Package: estisketch'")
    if f"Version: {expected_deb_ver}" not in info.stdout:
        errors.append(
            f"dpkg-deb --info missing 'Version: {expected_deb_ver}'\n{info.stdout.strip()}"
        )

    contents = _run_cmd(["dpkg-deb", "--contents", str(deb_path)])
    if contents.returncode != 0:
        return [f"dpkg-deb --contents failed: {contents.stderr.strip()}"]
    listing = contents.stdout
    required_patterns = (
        r"/usr/bin/estisketch$",
        r"/usr/share/applications/estisketch\.desktop$",
        r"/usr/share/icons/hicolor/128x128/apps/estisketch\.png$",
        r"/usr/lib/python3/dist-packages/EstiSketch/main\.py$",
        r"/usr/lib/python3/dist-packages/EstiSketch/_native_3d.*\.so$",
        r"/usr/lib/python3/dist-packages/EstiSketch/assets_3d/manifest\.json$",
        r"/usr/lib/python3/dist-packages/EstiSketch/assets_3d/.+\.glb$",
        r"/usr/share/estisketch/examples/demo_houses/.+\.(esk|xml)$",
    )
    for pattern in required_patterns:
        if not re.search(pattern, listing, re.MULTILINE):
            errors.append(f".deb contents missing expected entry matching '{pattern}'")
    if re.search(r"/usr/share/estisketch/examples/bathroom_remodel/", listing, re.MULTILINE):
        errors.append(".deb contents must not include examples/bathroom_remodel/")

    if errors:
        return errors

    with tempfile.TemporaryDirectory(prefix="estisketch_deb_qa_") as tmp:
        tmp_path = Path(tmp)
        ext = _run_cmd(["dpkg-deb", "-x", str(deb_path), str(tmp_path)])
        if ext.returncode != 0:
            return [f"dpkg-deb -x failed: {ext.stderr.strip()}"]

        dist_pkgs = tmp_path / "usr" / "lib" / "python3" / "dist-packages"
        deb_notes = tmp_path / "usr" / "share" / "estisketch" / "RELEASE_NOTES.md"
        if not deb_notes.is_file():
            errors.append(f"Extracted .deb is missing {deb_notes}")
        deb_banner = dist_pkgs / "EstiSketch" / "Resources" / "welcome_banner.jpeg"
        if not deb_banner.is_file():
            errors.append(f"Extracted .deb is missing {deb_banner}")
        deb_examples = tmp_path / "usr" / "share" / "estisketch" / "examples"
        deb_demo_dir = deb_examples / "demo_houses"
        if not deb_demo_dir.is_dir() or not any(
            p.suffix.lower() in (".esk", ".xml") for p in deb_demo_dir.iterdir()
        ):
            errors.append(f"Extracted .deb is missing demo_houses examples in {deb_demo_dir}")
        if (deb_examples / "bathroom_remodel").exists():
            errors.append(f"Extracted .deb must not include {deb_examples / 'bathroom_remodel'}")

        env = os.environ.copy()
        env["PYTHONPATH"] = str(dist_pkgs)
        env["GDK_BACKEND"] = "x11"
        env["GSK_RENDERER"] = "cairo"
        env["GTK_A11Y"] = "none"

        ver_proc = _run_cmd(
            [sys.executable, "-m", "EstiSketch.main", "--version"],
            cwd=tmp_path,
            env=env,
        )
        if ver_proc.returncode != 0:
            errors.append(
                f"Extracted --version failed ({ver_proc.returncode}): {ver_proc.stderr.strip()}"
            )
        elif f"EstiSketch {expected_version}" not in ver_proc.stdout:
            errors.append(
                f"Extracted --version output '{ver_proc.stdout.strip()}' "
                f"missing 'EstiSketch {expected_version}'"
            )

        smoke_code = (
            "from pathlib import Path; "
            "import EstiSketch; "
            "from EstiSketch import _native_3d, native_3d, sample_projects, "
            "bug_report, sh3d_exporter, sh3d_importer, esk_archive; "
            "from EstiSketch.geometry import room_summary; "
            "assert native_3d.is_native_3d_available(), native_3d.native_3d_load_error(); "
            "pkg_dir = Path(EstiSketch.__file__).resolve().parent; "
            f"assert str(pkg_dir).startswith({str(dist_pkgs)!r}), pkg_dir; "
            "assert (pkg_dir / 'assets_3d' / 'manifest.json').is_file(); "
            f"samples = sample_projects.discover_sample_projects({str(deb_examples)!r}); "
            "assert samples and all(s.sample_id.startswith('demo_houses/') for s in samples); "
            f"{_native_3d_rt_smoke_code(render_frame=True)}; "
            "print(f'SMOKE_OK version={EstiSketch.__version__} "
            "native_ver={native_3d.native_3d_version()}')"
        )
        smoke_proc = _run_cmd([sys.executable, "-c", smoke_code], cwd=tmp_path, env=env)
        if smoke_proc.returncode != 0:
            errors.append(
                f"Extracted .deb smoke import check failed:\n"
                f"{smoke_proc.stdout}\n{smoke_proc.stderr}"
            )

    return errors


REQUIRED_WAYLAND_LIBS = ("libwayland-client.so.0", "libwayland-cursor.so.0", "libwayland-egl.so.1")
FORBIDDEN_BUNDLED_LIB_PREFIXES = (
    "libGL.so", "libEGL.so", "libGLX.so", "libdrm.so", "libc.so", "libOpenImageDenoise",
)
MAX_GLIBC = (2, 35)  # Ubuntu 22.04 / Linux Mint 21.3 ceiling
_GLIBC_SYMVER_RE = re.compile(r"GLIBC_(\d+(?:\.\d+)+)")


def check_bundled_runtime_libs(sq_root: Path) -> list[str]:
    """Check Wayland libs are bundled and host-coupled GPU/C libs are not.

    Args:
        sq_root: Extracted AppImage root (``squashfs-root``).

    Returns:
        Human-readable error strings; empty when the bundle is correct.
    """
    errors: list[str] = []
    for soname in REQUIRED_WAYLAND_LIBS:
        found = [p for p in sq_root.rglob(soname) if p.parent.name == "_internal"]
        if not found:
            errors.append(f"AppImage _internal/ is missing {soname}")
        elif not any(p.resolve().is_file() for p in found):
            errors.append(f"AppImage {soname} is a broken symlink")
    for path in sq_root.rglob("*.so*"):
        if path.name.startswith(FORBIDDEN_BUNDLED_LIB_PREFIXES):
            errors.append(f"AppImage must not bundle host-coupled library {path.name}")
    return errors


def check_glibc_ceiling(
    sq_root: Path, max_glibc: tuple[int, ...] = MAX_GLIBC
) -> list[str]:
    """Report bundled ELF objects whose undefined symbols need GLIBC above ``max_glibc``.

    Uses ``objdump -T``; skipped silently (no error) when objdump is unavailable.
    """
    objdump = shutil.which("objdump")
    if objdump is None:
        return []
    errors: list[str] = []
    for path in sorted(sq_root.rglob("*.so*")):
        if path.is_symlink() or not path.is_file():
            continue
        proc = subprocess.run([objdump, "-T", str(path)], capture_output=True, text=True)
        if proc.returncode != 0:
            continue
        worst: tuple[int, ...] = ()
        for line in proc.stdout.splitlines():
            if "*UND*" not in line:
                continue
            for ver in _GLIBC_SYMVER_RE.findall(line):
                worst = max(worst, tuple(int(x) for x in ver.split(".")))
        if worst > max_glibc:
            needed = ".".join(map(str, worst))
            limit = ".".join(map(str, max_glibc))
            errors.append(f"{path.name} requires GLIBC_{needed} (> GLIBC_{limit})")
    return errors


def check_apprun_fontconfig(sq_root: Path) -> list[str]:
    """Check ``AppRun`` exists and exports ``FONTCONFIG_FILE`` and ``FONTCONFIG_PATH``."""
    apprun = sq_root / "AppRun"
    if not apprun.is_file():
        return ["Extracted AppImage is missing AppRun launcher"]
    text = apprun.read_text(encoding="utf-8", errors="replace")
    errors: list[str] = []
    if "FONTCONFIG_FILE" not in text:
        errors.append("AppImage AppRun must configure FONTCONFIG_FILE for conda fontconfig")
    if "FONTCONFIG_PATH" not in text:
        errors.append("AppImage AppRun must configure FONTCONFIG_PATH for conda fontconfig")
    return errors


def check_apprun_xkb(sq_root: Path) -> list[str]:
    """Check ``AppRun`` exports ``XKB_CONFIG_ROOT`` and bundles fallback XKB rules."""
    apprun = sq_root / "AppRun"
    if not apprun.is_file():
        return ["Extracted AppImage is missing AppRun launcher"]
    text = apprun.read_text(encoding="utf-8", errors="replace")
    errors: list[str] = []
    if "XKB_CONFIG_ROOT" not in text:
        errors.append("AppImage AppRun must configure XKB_CONFIG_ROOT for conda libxkbcommon")
    evdev = sq_root / "usr" / "share" / "X11" / "xkb" / "rules" / "evdev"
    if not (evdev.exists() and evdev.resolve().is_file()):
        errors.append(
            "Extracted AppImage is missing fallback XKB rules at usr/share/X11/xkb/rules/evdev"
        )
    return errors


def check_appimage_desktop_metadata(
    sq_root: Path,
    expected_version: str,
    *,
    github_repo: str = "andyswings/EstiSketch",
    arch: str = "x86_64",
) -> list[str]:
    """Verify bundled AppImage desktop files include dynamic ``X-AppImage-*`` metadata."""
    github_url = f"https://github.com/{github_repo}"
    expected_lines = (
        f"X-AppImage-Homepage={github_url}",
        "X-AppImage-Name=EstiSketch",
        f"X-AppImage-Version={expected_version}",
        f"X-AppImage-Arch={arch}",
        f"X-AppImage-UpdateURL={github_url}",
    )
    errors: list[str] = []
    for rel in (
        Path("estisketch.desktop"),
        Path("usr") / "share" / "applications" / "estisketch.desktop",
    ):
        desktop_path = sq_root / rel
        if not desktop_path.is_file():
            errors.append(f"Extracted AppImage is missing {rel.as_posix()}")
            continue
        lines = {
            line.strip()
            for line in desktop_path.read_text(encoding="utf-8", errors="replace").splitlines()
        }
        for entry in expected_lines:
            if entry not in lines:
                errors.append(
                    f"Extracted AppImage {rel.as_posix()} is missing '{entry}'"
                )
    return errors


def check_appimage_update_info(
    appimage_path: Path,
    *,
    github_repo: str = "andyswings/EstiSketch",
    arch: str = "x86_64",
) -> list[str]:
    """Verify the embedded AppImage ``.upd_info`` section matches the expected zsync string."""
    expected = expected_appimage_update_info(github_repo=github_repo, arch=arch)
    readelf = shutil.which("readelf")
    if readelf is not None:
        proc = subprocess.run(
            [readelf, "-p", ".upd_info", str(appimage_path)],
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode != 0:
            detail = proc.stderr.strip() or proc.stdout.strip()
            return [f"readelf -p .upd_info failed for {appimage_path.name}: {detail}"]
        if expected not in proc.stdout:
            return [
                f"AppImage .upd_info missing expected '{expected}' "
                f"(got: {proc.stdout.strip()!r})"
            ]
        return []

    try:
        with appimage_path.open("rb") as fh:
            header = fh.read(1024 * 1024)
    except OSError as exc:
        return [f"Could not read AppImage {appimage_path.name}: {exc}"]
    if expected.encode("utf-8") not in header:
        return [f"AppImage is missing embedded update info '{expected}'"]
    return []


def check_appimage_zsync(appimage_path: Path) -> list[str]:
    """Verify the companion ``.AppImage.zsync`` file exists with valid header fields."""
    zsync_path = appimage_path.parent / f"{appimage_path.name}.zsync"
    if not zsync_path.is_file():
        return [f"Missing companion zsync file: {zsync_path}"]
    try:
        data = zsync_path.read_bytes()
    except OSError as exc:
        return [f"Could not read companion zsync file {zsync_path.name}: {exc}"]
    if not data:
        return [f"Companion zsync file is empty: {zsync_path.name}"]

    header_bytes = data.split(b"\n\n", 1)[0]
    header_lines = header_bytes.decode("ascii", errors="replace").splitlines()
    errors: list[str] = []
    if not any(line.startswith("zsync: ") for line in header_lines):
        errors.append(f"Companion zsync {zsync_path.name} is missing 'zsync: ' header")
    expected_filename = f"Filename: {appimage_path.name}"
    if expected_filename not in header_lines:
        errors.append(
            f"Companion zsync {zsync_path.name} is missing '{expected_filename}'"
        )
    expected_url = f"URL: {appimage_path.name}"
    if expected_url not in header_lines:
        errors.append(f"Companion zsync {zsync_path.name} is missing '{expected_url}'")
    return errors


def verify_appimage_artifact(appimage_path: Path, expected_version: str) -> list[str]:
    """Validate a built Linux AppImage bundle (`--version` and internal payload)."""
    errors: list[str] = []
    appimage_path = appimage_path.resolve()
    if not appimage_path.is_file():
        return [f"AppImage not found: {appimage_path}"]

    github_repo = read_github_repo_py(REPO_ROOT)

    env = os.environ.copy()
    env["APPIMAGE_EXTRACT_AND_RUN"] = "1"
    env["GDK_BACKEND"] = "x11"
    env["GSK_RENDERER"] = "cairo"
    env["GTK_A11Y"] = "none"

    appimage_path.chmod(appimage_path.stat().st_mode | 0o111)
    cmd = [str(appimage_path), "--version"]
    if not env.get("DISPLAY") and shutil.which("xvfb-run"):
        cmd = ["xvfb-run", "-a", *cmd]

    ver_proc = _run_cmd(cmd, env=env)
    if ver_proc.returncode != 0:
        errors.append(
            f"AppImage --version exited {ver_proc.returncode}: "
            f"{ver_proc.stderr.strip() or ver_proc.stdout.strip()}"
        )
    elif f"EstiSketch {expected_version}" not in ver_proc.stdout:
        errors.append(
            f"AppImage --version output '{ver_proc.stdout.strip()}' "
            f"does not match 'EstiSketch {expected_version}'"
        )
    if "Fontconfig error" in (ver_proc.stderr or ""):
        errors.append(f"AppImage emitted Fontconfig error on stderr: {ver_proc.stderr.strip()}")
    if "xkbcommon: ERROR" in (ver_proc.stderr or ""):
        errors.append(f"AppImage emitted xkbcommon error on stderr: {ver_proc.stderr.strip()}")

    errors.extend(check_appimage_update_info(appimage_path, github_repo=github_repo))
    errors.extend(check_appimage_zsync(appimage_path))

    with tempfile.TemporaryDirectory(prefix="estisketch_appimage_qa_") as tmp:
        tmp_path = Path(tmp)
        ext = _run_cmd([str(appimage_path), "--appimage-extract"], cwd=tmp_path, env=env)
        if ext.returncode == 0:
            sq = tmp_path / "squashfs-root"
            if not any(sq.rglob("_native_3d*.so")):
                errors.append("Extracted AppImage is missing _native_3d*.so")
            if not any(sq.rglob("assets_3d/manifest.json")):
                errors.append("Extracted AppImage is missing assets_3d/manifest.json")
            if not any(sq.rglob("RELEASE_NOTES.md")):
                errors.append("Extracted AppImage is missing RELEASE_NOTES.md")
            if not any(sq.rglob("Resources/welcome_banner.jpeg")):
                errors.append("Extracted AppImage is missing Resources/welcome_banner.jpeg")
            if not any(
                next(sq.rglob(pat), None) is not None
                for pat in ("examples/demo_houses/*.esk", "examples/demo_houses/*.xml")
            ):
                errors.append("Extracted AppImage is missing examples/demo_houses samples")
            if any(sq.rglob("examples/bathroom_remodel/*")):
                errors.append("Extracted AppImage must not include examples/bathroom_remodel")
            errors.extend(check_bundled_runtime_libs(sq))
            errors.extend(check_glibc_ceiling(sq))
            errors.extend(check_apprun_fontconfig(sq))
            errors.extend(check_apprun_xkb(sq))
            errors.extend(
                check_appimage_desktop_metadata(
                    sq,
                    expected_version,
                    github_repo=github_repo,
                )
            )
        else:
            errors.append(f"AppImage --appimage-extract failed: {ext.stderr.strip()}")

    return errors


def verify_flatpak_artifact(
    bundle_path: Path,
    expected_version: str,
    *,
    run_smoke_test: bool = True,
) -> list[str]:
    """Validate a built ``.flatpak`` bundle via OSTree inspection and sandboxed smoke tests."""
    errors: list[str] = []
    bundle_path = bundle_path.resolve()
    if not bundle_path.is_file():
        return [f"Flatpak bundle not found: {bundle_path}"]
    if bundle_path.suffix.lower() != ".flatpak":
        errors.append(f"Expected .flatpak bundle extension, got '{bundle_path.suffix}'")
    size_bytes = bundle_path.stat().st_size
    if size_bytes < 500_000:
        errors.append(f"Flatpak bundle is unexpectedly small ({size_bytes} bytes)")

    app_id = "io.github.andyswings.EstiSketch"
    if shutil.which("ostree") is not None and shutil.which("flatpak") is not None:
        with tempfile.TemporaryDirectory(prefix="estisketch_flatpak_qa_") as tmp:
            repo_dir = Path(tmp) / "repo"
            repo_dir.mkdir(parents=True, exist_ok=True)
            init_proc = _run_cmd(
                ["ostree", f"--repo={repo_dir}", "init", "--mode=archive-z2"]
            )
            if init_proc.returncode != 0:
                errors.append(
                    f"ostree init failed: {init_proc.stderr.strip() or init_proc.stdout.strip()}"
                )
            else:
                imp_proc = _run_cmd(
                    [
                        "flatpak",
                        "build-import-bundle",
                        "--no-update-summary",
                        str(repo_dir),
                        str(bundle_path),
                    ]
                )
                if imp_proc.returncode != 0:
                    errors.append(
                        "flatpak build-import-bundle failed: "
                        f"{imp_proc.stderr.strip() or imp_proc.stdout.strip()}"
                    )
                else:
                    refs_proc = _run_cmd(["ostree", f"--repo={repo_dir}", "refs"])
                    refs = [r.strip() for r in refs_proc.stdout.splitlines() if r.strip()]
                    app_ref = next((r for r in refs if r.startswith(f"app/{app_id}/")), None)
                    if app_ref is None:
                        errors.append(
                            f"Flatpak bundle missing app ref '{app_id}' (found: {refs})"
                        )
                    else:
                        ls_proc = _run_cmd(
                            ["ostree", f"--repo={repo_dir}", "ls", "-R", app_ref]
                        )
                        if ls_proc.returncode != 0:
                            errors.append(
                                f"ostree ls failed: {ls_proc.stderr.strip()}"
                            )
                        else:
                            listing = ls_proc.stdout
                            required_patterns = (
                                r"/files/bin/estisketch$",
                                r"/files/lib/python3\.\d+/site-packages/EstiSketch/main\.py$",
                                (
                                    r"/files/lib/python3\.\d+/site-packages/"
                                    r"EstiSketch/_native_3d.*\.so$"
                                ),
                                (
                                    r"/files/lib/python3\.\d+/site-packages/"
                                    r"EstiSketch/assets_3d/manifest\.json$"
                                ),
                                (
                                    r"/files/lib/python3\.\d+/site-packages/"
                                    r"EstiSketch/assets_3d/.+\.glb$"
                                ),
                                (
                                    r"/files/lib/python3\.\d+/site-packages/"
                                    r"EstiSketch/Resources/welcome_banner\.jpeg$"
                                ),
                                r"/files/lib/python3\.\d+/site-packages/numpy/__init__\.py$",
                                r"/files/lib/python3\.\d+/site-packages/openpyxl/__init__\.py$",
                                r"/files/share/estisketch/RELEASE_NOTES\.md$",
                                r"/files/share/estisketch/examples/demo_houses/.+\.(esk|xml)$",
                                (
                                    r"/files/share/applications/"
                                    r"io\.github\.andyswings\.EstiSketch\.desktop$"
                                ),
                                (
                                    r"/files/share/metainfo/"
                                    r"io\.github\.andyswings\.EstiSketch\.metainfo\.xml$"
                                ),
                                (
                                    r"/files/share/icons/hicolor/128x128/apps/"
                                    r"io\.github\.andyswings\.EstiSketch\.png$"
                                ),
                                (
                                    r"/files/share/icons/hicolor/256x256/apps/"
                                    r"io\.github\.andyswings\.EstiSketch\.png$"
                                ),
                                (
                                    r"/files/share/icons/hicolor/512x512/apps/"
                                    r"io\.github\.andyswings\.EstiSketch\.png$"
                                ),
                            )
                            for pattern in required_patterns:
                                if not re.search(pattern, listing, re.MULTILINE):
                                    errors.append(
                                        "Flatpak bundle missing expected file matching "
                                        f"'{pattern}'"
                                    )
                            if re.search(
                                r"/files/share/estisketch/examples/bathroom_remodel/",
                                listing,
                                re.MULTILINE,
                            ):
                                errors.append(
                                    "Flatpak bundle must not include examples/bathroom_remodel/"
                                )

    if run_smoke_test and shutil.which("flatpak") is not None:
        runtime_ok = False
        for scope_flag in ("--user", "--system"):
            rt_proc = _run_cmd(["flatpak", "info", scope_flag, "org.gnome.Platform//50"])
            if rt_proc.returncode == 0:
                runtime_ok = True
                break
        if runtime_ok:
            was_installed = (
                _run_cmd(["flatpak", "info", "--user", app_id]).returncode == 0
            )
            inst_proc = _run_cmd(
                ["flatpak", "install", "--user", "--reinstall", "-y", str(bundle_path)]
            )
            if inst_proc.returncode != 0:
                errors.append(
                    "Flatpak user install failed: "
                    f"{inst_proc.stderr.strip() or inst_proc.stdout.strip()}"
                )
            else:
                try:
                    env = os.environ.copy()
                    xvfb = shutil.which("xvfb-run") if not env.get("DISPLAY") else None
                    ver_cmd = [
                        "flatpak",
                        "run",
                        "--env=GDK_BACKEND=x11",
                        "--env=GSK_RENDERER=cairo",
                        "--env=GTK_A11Y=none",
                        app_id,
                        "--version",
                    ]
                    if xvfb:
                        ver_cmd = [xvfb, "-a", *ver_cmd]
                    ver_proc = _run_cmd(ver_cmd, env=env)
                    if ver_proc.returncode != 0:
                        errors.append(
                            f"Flatpak --version failed ({ver_proc.returncode}): "
                            f"{ver_proc.stderr.strip() or ver_proc.stdout.strip()}"
                        )
                    elif f"EstiSketch {expected_version}" not in ver_proc.stdout:
                        errors.append(
                            f"Flatpak --version output '{ver_proc.stdout.strip()}' "
                            f"does not match 'EstiSketch {expected_version}'"
                        )

                    smoke_code = (
                        "from pathlib import Path; "
                        "import gi; gi.require_version('Gtk', '4.0'); "
                        "from gi.repository import Gtk; "
                        "import cairo, numpy, openpyxl; "
                        "import EstiSketch; "
                        "from EstiSketch import native_3d, sample_projects, welcome_content; "
                        "assert native_3d.is_native_3d_available(), "
                        "native_3d.native_3d_load_error(); "
                        "pkg = Path(EstiSketch.__file__).resolve().parent; "
                        "assert (pkg / 'assets_3d' / 'manifest.json').is_file(); "
                        "assert welcome_content.find_release_notes_path() is not None; "
                        "samples = sample_projects.discover_sample_projects(); "
                        "assert samples and all("
                        "s.sample_id.startswith('demo_houses/') for s in samples); "
                        f"{_native_3d_rt_smoke_code(render_frame=False)}; "
                        "print('FLATPAK_SMOKE_OK')"
                    )
                    smoke_cmd = [
                        "flatpak",
                        "run",
                        "--command=python3",
                        "--env=GDK_BACKEND=x11",
                        "--env=GSK_RENDERER=cairo",
                        "--env=GTK_A11Y=none",
                        app_id,
                        "-c",
                        smoke_code,
                    ]
                    if xvfb:
                        smoke_cmd = [xvfb, "-a", *smoke_cmd]
                    smoke_proc = _run_cmd(smoke_cmd, env=env)
                    if smoke_proc.returncode != 0 or "FLATPAK_SMOKE_OK" not in smoke_proc.stdout:
                        errors.append(
                            "Flatpak runtime smoke test failed:\n"
                            f"{smoke_proc.stdout}\n{smoke_proc.stderr}"
                        )
                finally:
                    if not was_installed:
                        _run_cmd(["flatpak", "uninstall", "--user", "-y", app_id])

    return errors


def verify_windows_installer(
    exe_path: Path,
    expected_version: str,
    *,
    run_silent_install: bool = False,
) -> list[str]:
    """Validate a built Windows Constructor ``.exe`` installer."""
    errors: list[str] = []
    exe_path = exe_path.resolve()
    if not exe_path.is_file():
        return [f"Windows installer not found: {exe_path}"]
    if exe_path.suffix.lower() != ".exe":
        errors.append(f"Expected .exe installer extension, got '{exe_path.suffix}'")
    size_bytes = exe_path.stat().st_size
    if size_bytes < 1_000_000:
        errors.append(f"Windows installer is unexpectedly small ({size_bytes} bytes)")

    if run_silent_install and sys.platform == "win32":
        with tempfile.TemporaryDirectory(prefix="estisketch_win_qa_") as tmp:
            install_dir = Path(tmp) / "EstiSketch"
            inst = _run_cmd([str(exe_path), "/S", f"/D={install_dir}"])
            if inst.returncode != 0:
                return [f"Windows silent install failed ({inst.returncode}): {inst.stderr}"]
            py_exe = install_dir / "python.exe"
            if not py_exe.is_file():
                return [f"Installed Python runtime missing at {py_exe}"]
            ver = _run_cmd([str(py_exe), "-m", "EstiSketch.main", "--version"])
            if ver.returncode != 0 or f"EstiSketch {expected_version}" not in ver.stdout:
                errors.append(
                    f"Installed Windows --version failed: rc={ver.returncode} out={ver.stdout!r}"
                )
            smoke = _run_cmd(
                [
                    str(py_exe),
                    "-c",
                    (
                        "from pathlib import Path; "
                        "from EstiSketch import native_3d, sample_projects; "
                        "assert native_3d.is_native_3d_available(), "
                        "native_3d.native_3d_load_error(); "
                        "p = Path(native_3d.__file__).parent / 'assets_3d' / 'manifest.json'; "
                        "assert p.is_file(); "
                        "samples = sample_projects.discover_sample_projects(); "
                        "assert samples and all("
                        "s.sample_id.startswith('demo_houses/') for s in samples); "
                        f"{_native_3d_rt_smoke_code(render_frame=False)}"
                    ),
                ]
            )
            if smoke.returncode != 0:
                errors.append(f"Installed Windows smoke test failed: {smoke.stderr.strip()}")
    return errors


def verify_macos_universal_distribution(expanded_dir: Path) -> list[str]:
    """Validate an expanded universal macOS Distribution `.pkg` directory."""
    errors: list[str] = []
    dist_path = expanded_dir / "Distribution"
    if not dist_path.is_file():
        return [f"Expanded universal .pkg is missing Distribution: {dist_path}"]

    try:
        root = ET.parse(dist_path).getroot()
    except ET.ParseError as exc:
        return [f"Invalid Distribution XML in {dist_path}: {exc}"]

    options_els = root.findall("options")
    if not options_els:
        errors.append("Universal Distribution is missing <options> element")
    elif len(options_els) > 1:
        errors.append(
            f"Universal Distribution must have exactly one <options> element "
            f"(found {len(options_els)}; duplicate tags can override hostArchitectures)"
        )

    arch_bearing_els = [el for el in options_els if "hostArchitectures" in el.attrib]
    if not arch_bearing_els:
        for required_arch in ("arm64", "x86_64"):
            errors.append(
                f"Universal Distribution <options hostArchitectures> is missing '{required_arch}'"
            )
    else:
        for el in arch_bearing_els:
            raw_archs = el.attrib.get("hostArchitectures", "")
            host_archs = {tok.strip() for tok in raw_archs.split(",") if tok.strip()}
            for required_arch in ("arm64", "x86_64"):
                if required_arch not in host_archs:
                    errors.append(
                        f"Universal Distribution <options hostArchitectures> "
                        f"is missing '{required_arch}'"
                    )

    scripts_text = "\n".join(el.text or "" for el in root.findall("script"))
    if "estisketch_is_arm64" not in scripts_text:
        errors.append("Universal Distribution <script> is missing 'estisketch_is_arm64'")

    choice_ids = {
        el.attrib.get("id", "").strip()
        for el in root.findall("choice")
        if el.attrib.get("id", "").strip()
    }
    outline_choices: list[str] = []
    outline_el = root.find("choices-outline")
    if outline_el is not None:
        outline_choices = [
            el.attrib.get("choice", "").strip()
            for el in outline_el.iter("line")
            if el.attrib.get("choice", "").strip()
        ]
    if not any(cid.endswith("__arm64") for cid in outline_choices):
        errors.append("Universal Distribution <choices-outline> is missing __arm64 choices")
    if not any(cid.endswith("__x86_64") for cid in outline_choices):
        errors.append("Universal Distribution <choices-outline> is missing __x86_64 choices")
    for cid in outline_choices:
        if cid not in choice_ids:
            errors.append(
                f"Universal Distribution <choices-outline> references missing choice '{cid}'"
            )

    arm64_targets: list[str] = []
    x86_64_targets: list[str] = []
    seen_pkg_ids: set[str] = set()
    arm64_pkg_ids: set[str] = set()
    x86_64_pkg_ids: set[str] = set()

    for ref_el in root.findall("pkg-ref"):
        raw_target = (ref_el.text or "").strip()
        if not raw_target.startswith("#"):
            continue
        target_name = urllib.parse.unquote(raw_target[1:])
        if target_name.startswith("./"):
            target_name = target_name[2:]
        ref_id = ref_el.attrib.get("id", "").strip()

        if target_name.startswith("arm64__") and target_name.endswith(".pkg"):
            arm64_targets.append(target_name)
        elif target_name.startswith("x86_64__") and target_name.endswith(".pkg"):
            x86_64_targets.append(target_name)

        comp_dir = expanded_dir / target_name
        if not comp_dir.is_dir():
            errors.append(f"Universal .pkg missing referenced component dir: {target_name}")
            continue
        pkg_info = comp_dir / "PackageInfo"
        if not pkg_info.is_file():
            errors.append(f"Component dir missing PackageInfo: {target_name}")
            continue
        try:
            comp_id = ET.parse(pkg_info).getroot().attrib.get("identifier", "").strip()
        except ET.ParseError as exc:
            errors.append(f"Invalid PackageInfo XML in {target_name}: {exc}")
            continue
        if comp_id != ref_id:
            errors.append(
                f"PackageInfo identifier '{comp_id}' in {target_name} "
                f"does not match <pkg-ref id='{ref_id}'>"
            )
        if comp_id in seen_pkg_ids:
            errors.append(f"Duplicate PackageInfo identifier across components: '{comp_id}'")
        seen_pkg_ids.add(comp_id)
        if comp_id.endswith(".arm64"):
            arm64_pkg_ids.add(comp_id)
        elif comp_id.endswith(".x86_64"):
            x86_64_pkg_ids.add(comp_id)

    if not arm64_targets:
        errors.append("Universal Distribution is missing arm64__*.pkg <pkg-ref> targets")
    if not x86_64_targets:
        errors.append("Universal Distribution is missing x86_64__*.pkg <pkg-ref> targets")
    if arm64_pkg_ids & x86_64_pkg_ids:
        errors.append("arm64 and x86_64 PackageInfo identifiers are not disjoint")

    return errors


def verify_macos_installer(
    pkg_path: Path,
    expected_version: str,
    *,
    run_install_test: bool = False,
) -> list[str]:
    """Validate a built macOS Constructor ``.pkg`` installer."""
    errors: list[str] = []
    pkg_path = pkg_path.resolve()
    if not pkg_path.is_file():
        return [f"macOS installer not found: {pkg_path}"]
    if pkg_path.suffix.lower() != ".pkg":
        errors.append(f"Expected .pkg installer extension, got '{pkg_path.suffix}'")
    size_bytes = pkg_path.stat().st_size
    if size_bytes < 1_000_000:
        errors.append(f"macOS installer is unexpectedly small ({size_bytes} bytes)")

    if shutil.which("pkgutil") is not None:
        with tempfile.TemporaryDirectory(prefix="estisketch_mac_qa_") as tmp:
            expanded_dir = Path(tmp) / "expanded"
            exp = _run_cmd(["pkgutil", "--expand", str(pkg_path), str(expanded_dir)])
            if exp.returncode != 0:
                errors.append(
                    f"pkgutil --expand failed ({exp.returncode}): "
                    f"{exp.stderr.strip() or exp.stdout.strip()}"
                )
            elif not (expanded_dir / "Distribution").is_file():
                errors.append("Expanded .pkg is missing Distribution metadata")
            elif "universal" in pkg_path.name.lower():
                errors.extend(verify_macos_universal_distribution(expanded_dir))

    if run_install_test and sys.platform == "darwin":
        inst = _run_cmd(
            ["installer", "-pkg", str(pkg_path), "-target", "CurrentUserHomeDirectory"]
        )
        if inst.returncode != 0:
            return [
                f"macOS installer failed ({inst.returncode}): "
                f"{inst.stderr.strip() or inst.stdout.strip()}"
            ]
        candidates = [
            Path.home() / "estisketch" / "bin" / "python",
            Path.home() / "EstiSketch" / "bin" / "python",
            Path.home() / "opt" / "estisketch" / "bin" / "python",
        ]
        py_bin = next((c for c in candidates if c.is_file()), None)
        if py_bin is None:
            checked = ", ".join(str(c) for c in candidates)
            return [f"Installed macOS Python runtime missing (checked: {checked})"]
        ver = _run_cmd([str(py_bin), "-m", "EstiSketch.main", "--version"])
        if ver.returncode != 0 or f"EstiSketch {expected_version}" not in ver.stdout:
            errors.append(
                f"Installed macOS --version failed: rc={ver.returncode} out={ver.stdout!r}"
            )
        expected_arch = platform.machine()
        smoke = _run_cmd(
            [
                str(py_bin),
                "-c",
                (
                    "import platform; "
                    "from pathlib import Path; "
                    "from EstiSketch import native_3d, sample_projects; "
                    f"assert platform.machine() == {expected_arch!r}, "
                    "f'Expected native arch "
                    f"{expected_arch}, got {{platform.machine()}}'; "
                    "assert native_3d.is_native_3d_available(), "
                    "native_3d.native_3d_load_error(); "
                    "p = Path(native_3d.__file__).parent / 'assets_3d' / 'manifest.json'; "
                    "assert p.is_file(); "
                    "samples = sample_projects.discover_sample_projects(); "
                    "assert samples and all("
                    "s.sample_id.startswith('demo_houses/') for s in samples); "
                    f"{_native_3d_rt_smoke_code(render_frame=False)}"
                ),
            ]
        )
        if smoke.returncode != 0:
            errors.append(f"Installed macOS smoke test failed: {smoke.stderr.strip()}")
    return errors


def run_preflight(
    repo_root: Path = REPO_ROOT,
    *,
    run_rust: bool = True,
    run_pytest: bool = True,
    run_flake8: bool = True,
    build_native: bool = True,
) -> list[CheckResult]:
    """Execute pre-packaging checks: versions, manifests, Rust, native build, flake8, pytest."""
    results: list[CheckResult] = []

    ver_errors = check_version_consistency(repo_root)
    results.append(
        CheckResult(
            name="version_consistency",
            status="PASS" if not ver_errors else "FAIL",
            details=f"version={read_version_py(repo_root)}",
            errors=ver_errors,
        )
    )

    manifest_errors = check_packaging_manifests(repo_root)
    results.append(
        CheckResult(
            name="packaging_manifests",
            status="PASS" if not manifest_errors else "FAIL",
            details="Audited pyproject, spec, deb, conda, constructor",
            errors=manifest_errors,
        )
    )

    rust_env = os.environ.copy()
    rust_env["PYO3_USE_ABI3_FORWARD_COMPATIBILITY"] = "1"
    rust_manifest = str(repo_root / "rust" / "Cargo.toml")

    if run_rust:
        if shutil.which("cargo") is None:
            results.append(CheckResult("rust_checks", "SKIP", "cargo not found on PATH"))
        else:
            rust_cmds = [
                ("rust_fmt", ["cargo", "fmt", "--manifest-path", rust_manifest, "--check"]),
                (
                    "rust_clippy",
                    [
                        "cargo",
                        "clippy",
                        "--manifest-path",
                        rust_manifest,
                        "--all-targets",
                        "--",
                        "-D",
                        "warnings",
                    ],
                ),
                ("rust_test", ["cargo", "test", "--manifest-path", rust_manifest]),
            ]
            for label, cmd in rust_cmds:
                proc = _run_cmd(cmd, cwd=repo_root, env=rust_env)
                results.append(
                    CheckResult(
                        name=label,
                        status="PASS" if proc.returncode == 0 else "FAIL",
                        details=" ".join(cmd),
                        errors=[] if proc.returncode == 0 else [proc.stderr.strip() or proc.stdout],
                    )
                )

    if build_native:
        if shutil.which("cargo") is None:
            results.append(CheckResult("build_native_3d", "SKIP", "cargo not found on PATH"))
        else:
            native_proc = _run_cmd(
                [sys.executable, str(repo_root / "packaging" / "build_native_3d.py")],
                cwd=repo_root,
                env=rust_env,
            )
            results.append(
                CheckResult(
                    name="build_native_3d",
                    status="PASS" if native_proc.returncode == 0 else "FAIL",
                    details=native_proc.stdout.strip(),
                    errors=[]
                    if native_proc.returncode == 0
                    else [native_proc.stderr.strip() or native_proc.stdout],
                )
            )
            if native_proc.returncode == 0:
                rt_errors = check_native_3d_rt_runtime(repo_root)
                results.append(
                    CheckResult(
                        name="native_3d_rt_smoke",
                        status="PASS" if not rt_errors else "FAIL",
                        details="estisketch_3d_rt bindings + 16x12 headless render",
                        errors=rt_errors,
                    )
                )

    if run_flake8:
        if shutil.which("flake8") is None:
            results.append(CheckResult("flake8", "SKIP", "flake8 not installed"))
        else:
            lint_proc = _run_cmd(
                [
                    "flake8",
                    "--max-line-length=100",
                    "packaging/qa_packaging.py",
                    "packaging/build_deb.py",
                    "packaging/build_flatpak.py",
                    "packaging/build_native_3d.py",
                    "packaging/build_macos_universal_pkg.py",
                    "packaging/patch_constructor_upgrade.py",
                    "packaging/make_icns.py",
                    "src/EstiSketch/bug_report.py",
                    "src/EstiSketch/bug_report_capture.py",
                    "src/EstiSketch/Dialogs/bug_report_dialog.py",
                    "src/EstiSketch/Dialogs/sample_projects_dialog.py",
                    "src/EstiSketch/Dialogs/update_dialog.py",
                    "src/EstiSketch/pro_license_migration.py",
                    "src/EstiSketch/sample_projects.py",
                    "src/EstiSketch/update_checker.py",
                    "src/EstiSketch/file_menu.py",
                ],
                cwd=repo_root,
            )
            results.append(
                CheckResult(
                    name="flake8",
                    status="PASS" if lint_proc.returncode == 0 else "FAIL",
                    details="packaging scripts & Stage 1 launch modules",
                    errors=[]
                    if lint_proc.returncode == 0
                    else [lint_proc.stdout.strip() or lint_proc.stderr.strip()],
                )
            )

    if run_pytest:
        test_env = os.environ.copy()
        test_env.setdefault("GDK_BACKEND", "x11")
        test_env.setdefault("GSK_RENDERER", "cairo")
        test_env.setdefault("GTK_A11Y", "none")
        py_proc = _run_cmd([sys.executable, "-m", "pytest", "-q"], cwd=repo_root, env=test_env)
        summary_line = (py_proc.stdout.strip().splitlines() or [""])[-1]
        results.append(
            CheckResult(
                name="pytest",
                status="PASS" if py_proc.returncode == 0 else "FAIL",
                details=summary_line,
                errors=[]
                if py_proc.returncode == 0
                else [py_proc.stdout.strip(), py_proc.stderr.strip()],
            )
        )

    return results


def _snapshot_dir(path: Path) -> set[Path]:
    if not path.is_dir():
        return set()
    return set(path.iterdir())


def _print_summary(results: list[CheckResult]) -> None:
    print("\n=== EstiSketch Packaging & QA Summary ===")
    for res in results:
        tag = f"[{res.status}]".ljust(7)
        line = f"{tag} {res.name}"
        if res.details:
            line = f"{line} — {res.details}"
        print(line)
        for err in res.errors:
            if err.strip():
                print(f"        ERROR: {err.strip()}")
    failed = sum(1 for r in results if r.status == "FAIL")
    skipped = sum(1 for r in results if r.status == "SKIP")
    passed = sum(1 for r in results if r.status == "PASS")
    print(f"Totals: {passed} passed, {skipped} skipped, {failed} failed")


def main(argv: list[str] | None = None) -> int:
    """CLI entry point for end-to-end EstiSketch packaging & release QA."""
    parser = argparse.ArgumentParser(
        description="End-to-end packaging & QA runner for EstiSketch."
    )
    parser.add_argument("--all", action="store_true", help="Run preflight + host OS builds.")
    parser.add_argument(
        "--preflight",
        action="store_true",
        help="Run version, manifest, Rust, and test QA.",
    )
    parser.add_argument("--deb", action="store_true", help="Build and verify Linux .deb package.")
    parser.add_argument(
        "--appimage", action="store_true", help="Build and verify Linux AppImage."
    )
    parser.add_argument(
        "--flatpak", action="store_true", help="Build and verify Linux Flatpak bundle."
    )
    parser.add_argument(
        "--windows", action="store_true", help="Build and verify Windows .exe installer."
    )
    parser.add_argument(
        "--macos", action="store_true", help="Build and verify macOS .pkg installer."
    )
    parser.add_argument(
        "--skip-build",
        action="store_true",
        help="Verify existing artifacts in dist/ instead of building them first.",
    )
    parser.add_argument("--verify-deb", type=Path, help="Verify a specific .deb file.")
    parser.add_argument("--verify-appimage", type=Path, help="Verify a specific .AppImage file.")
    parser.add_argument("--verify-flatpak", type=Path, help="Verify a specific .flatpak bundle.")
    parser.add_argument("--verify-windows", type=Path, help="Verify a specific Windows .exe file.")
    parser.add_argument("--verify-macos", type=Path, help="Verify a specific macOS .pkg file.")
    parser.add_argument(
        "--silent-install-windows",
        action="store_true",
        help="On Windows, run silent install & smoke-test the installed environment.",
    )
    parser.add_argument(
        "--install-test-macos",
        action="store_true",
        help="On macOS, install the .pkg into CurrentUserHomeDirectory and smoke-test it.",
    )
    parser.add_argument(
        "--cleanup",
        action="store_true",
        help="Remove temporary build directories and artifacts created during this run.",
    )
    parser.add_argument("--json-report", type=Path, help="Write structured JSON report to path.")
    args = parser.parse_args(argv)

    run_all = args.all
    if not any(
        [
            run_all,
            args.preflight,
            args.deb,
            args.appimage,
            args.flatpak,
            args.windows,
            args.macos,
            args.verify_deb,
            args.verify_appimage,
            args.verify_flatpak,
            args.verify_windows,
            args.verify_macos,
        ]
    ):
        parser.print_help()
        return 2

    expected_ver = read_version_py(REPO_ROOT)
    dist_dir = REPO_ROOT / "dist"
    pre_dist_files = _snapshot_dir(dist_dir)
    created_paths: list[Path] = []
    results: list[CheckResult] = []

    try:
        if run_all or args.preflight:
            results.extend(run_preflight(REPO_ROOT))

        if run_all or args.deb or args.verify_deb:
            if sys.platform != "linux" and not args.verify_deb:
                results.append(CheckResult("deb_qa", "SKIP", "Host OS is not Linux"))
            else:
                deb_target = args.verify_deb
                if deb_target is None:
                    if not args.skip_build:
                        build_proc = _run_cmd(
                            [sys.executable, str(REPO_ROOT / "packaging" / "build_deb.py")]
                        )
                        results.append(
                            CheckResult(
                                name="deb_build",
                                status="PASS" if build_proc.returncode == 0 else "FAIL",
                                details="packaging/build_deb.py",
                                errors=[]
                                if build_proc.returncode == 0
                                else [build_proc.stderr.strip() or build_proc.stdout],
                            )
                        )
                        created_paths.append(REPO_ROOT / "build_deb")
                    debs = sorted(dist_dir.glob("*.deb"))
                    deb_target = debs[-1] if debs else None

                if deb_target is None:
                    results.append(
                        CheckResult("deb_verify", "FAIL", "No .deb artifact found in dist/")
                    )
                else:
                    deb_errs = verify_deb_artifact(deb_target, expected_ver)
                    results.append(
                        CheckResult(
                            name="deb_verify",
                            status="PASS" if not deb_errs else "FAIL",
                            details=str(deb_target.name),
                            errors=deb_errs,
                        )
                    )

        if run_all or args.appimage or args.verify_appimage:
            if sys.platform != "linux" and not args.verify_appimage:
                results.append(CheckResult("appimage_qa", "SKIP", "Host OS is not Linux"))
            else:
                app_target = args.verify_appimage
                if app_target is None:
                    if not args.skip_build:
                        if shutil.which("pyinstaller") is None:
                            results.append(
                                CheckResult(
                                    "appimage_build",
                                    "SKIP",
                                    "pyinstaller not installed on host",
                                )
                            )
                        else:
                            app_proc = _run_cmd(
                                [
                                    "bash",
                                    str(
                                        REPO_ROOT / "packaging" / "build_pyinstaller_appimage.sh"
                                    ),
                                ]
                            )
                            results.append(
                                CheckResult(
                                    name="appimage_build",
                                    status="PASS" if app_proc.returncode == 0 else "FAIL",
                                    details="packaging/build_pyinstaller_appimage.sh",
                                    errors=[]
                                    if app_proc.returncode == 0
                                    else [app_proc.stderr.strip() or app_proc.stdout],
                                )
                            )
                            created_paths.append(REPO_ROOT / "build_pyinstaller")
                            created_paths.append(REPO_ROOT / "build")
                    appimages = sorted(dist_dir.glob("*.AppImage"))
                    app_target = appimages[-1] if appimages else None

                if app_target is not None:
                    app_errs = verify_appimage_artifact(app_target, expected_ver)
                    results.append(
                        CheckResult(
                            name="appimage_verify",
                            status="PASS" if not app_errs else "FAIL",
                            details=str(app_target.name),
                            errors=app_errs,
                        )
                    )
                elif not any(r.name == "appimage_build" and r.status == "SKIP" for r in results):
                    results.append(
                        CheckResult(
                            "appimage_verify",
                            "FAIL",
                            "No .AppImage artifact found in dist/",
                        )
                    )

        if run_all or args.flatpak or args.verify_flatpak:
            if sys.platform != "linux" and not args.verify_flatpak:
                results.append(CheckResult("flatpak_qa", "SKIP", "Host OS is not Linux"))
            else:
                fp_target = args.verify_flatpak
                if fp_target is None:
                    if not args.skip_build:
                        if any(shutil.which(t) is None for t in ("flatpak-builder", "flatpak")):
                            results.append(
                                CheckResult(
                                    "flatpak_build",
                                    "SKIP",
                                    "flatpak/flatpak-builder not installed on host",
                                )
                            )
                        else:
                            fp_proc = _run_cmd(
                                [sys.executable, str(REPO_ROOT / "packaging" / "build_flatpak.py")]
                            )
                            results.append(
                                CheckResult(
                                    name="flatpak_build",
                                    status="PASS" if fp_proc.returncode == 0 else "FAIL",
                                    details="packaging/build_flatpak.py",
                                    errors=[]
                                    if fp_proc.returncode == 0
                                    else [fp_proc.stderr.strip() or fp_proc.stdout],
                                )
                            )
                            created_paths.append(REPO_ROOT / "build_flatpak")
                    bundles = sorted(dist_dir.glob("*.flatpak"))
                    fp_target = bundles[-1] if bundles else None

                if fp_target is not None:
                    fp_errs = verify_flatpak_artifact(fp_target, expected_ver)
                    results.append(
                        CheckResult(
                            name="flatpak_verify",
                            status="PASS" if not fp_errs else "FAIL",
                            details=str(fp_target.name),
                            errors=fp_errs,
                        )
                    )
                elif not any(r.name == "flatpak_build" and r.status == "SKIP" for r in results):
                    results.append(
                        CheckResult(
                            "flatpak_verify",
                            "FAIL",
                            "No .flatpak bundle found in dist/",
                        )
                    )

        if run_all or args.windows or args.verify_windows:
            if sys.platform != "win32" and not args.verify_windows and not args.skip_build:
                results.append(CheckResult("windows_qa", "SKIP", "Host OS is not Windows"))
            else:
                win_target = args.verify_windows
                if win_target is None:
                    if not args.skip_build:
                        ps1 = REPO_ROOT / "packaging" / "build_windows_installer.ps1"
                        shell_bin = "pwsh" if shutil.which("pwsh") else "powershell"
                        win_proc = _run_cmd(
                            [shell_bin, "-ExecutionPolicy", "Bypass", "-File", str(ps1)]
                        )
                        results.append(
                            CheckResult(
                                name="windows_build",
                                status="PASS" if win_proc.returncode == 0 else "FAIL",
                                details="packaging/build_windows_installer.ps1",
                                errors=[]
                                if win_proc.returncode == 0
                                else [win_proc.stderr.strip() or win_proc.stdout],
                            )
                        )
                    exes = sorted(dist_dir.glob("*.exe"))
                    win_target = exes[-1] if exes else None

                if win_target is None:
                    results.append(
                        CheckResult("windows_verify", "FAIL", "No .exe installer found in dist/")
                    )
                else:
                    win_errs = verify_windows_installer(
                        win_target,
                        expected_ver,
                        run_silent_install=bool(args.silent_install_windows),
                    )
                    results.append(
                        CheckResult(
                            name="windows_verify",
                            status="PASS" if not win_errs else "FAIL",
                            details=str(win_target.name),
                            errors=win_errs,
                        )
                    )

        if run_all or args.macos or args.verify_macos:
            if sys.platform != "darwin" and not args.verify_macos and not args.skip_build:
                results.append(CheckResult("macos_qa", "SKIP", "Host OS is not macOS"))
            else:
                mac_target = args.verify_macos
                if mac_target is None:
                    if not args.skip_build:
                        mac_sh_path = REPO_ROOT / "packaging" / "build_macos_installer.sh"
                        mac_proc = _run_cmd(["bash", str(mac_sh_path)])
                        results.append(
                            CheckResult(
                                name="macos_build",
                                status="PASS" if mac_proc.returncode == 0 else "FAIL",
                                details="packaging/build_macos_installer.sh",
                                errors=[]
                                if mac_proc.returncode == 0
                                else [mac_proc.stderr.strip() or mac_proc.stdout],
                            )
                        )
                    pkgs = sorted(dist_dir.glob("*.pkg"))
                    mac_target = pkgs[-1] if pkgs else None

                if mac_target is None:
                    results.append(
                        CheckResult("macos_verify", "FAIL", "No .pkg installer found in dist/")
                    )
                else:
                    mac_errs = verify_macos_installer(
                        mac_target,
                        expected_ver,
                        run_install_test=bool(args.install_test_macos),
                    )
                    results.append(
                        CheckResult(
                            name="macos_verify",
                            status="PASS" if not mac_errs else "FAIL",
                            details=str(mac_target.name),
                            errors=mac_errs,
                        )
                    )
    finally:
        if args.cleanup:
            for item in created_paths:
                if item.is_dir():
                    shutil.rmtree(item, ignore_errors=True)
                elif item.is_file():
                    item.unlink(missing_ok=True)
            for new_dist_item in _snapshot_dir(dist_dir) - pre_dist_files:
                if new_dist_item.is_dir():
                    shutil.rmtree(new_dist_item, ignore_errors=True)
                else:
                    new_dist_item.unlink(missing_ok=True)
            if dist_dir.is_dir() and not any(dist_dir.iterdir()):
                dist_dir.rmdir()

    if args.json_report is not None:
        args.json_report.parent.mkdir(parents=True, exist_ok=True)
        args.json_report.write_text(
            json.dumps([asdict(r) for r in results], indent=2),
            encoding="utf-8",
        )

    _print_summary(results)
    return 1 if any(r.status == "FAIL" for r in results) else 0


if __name__ == "__main__":
    raise SystemExit(main())
