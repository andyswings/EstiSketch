"""Tests for end-to-end packaging consistency checks and sample discovery."""

from __future__ import annotations

import importlib.util
from pathlib import Path
import shutil
import subprocess
import sys
from types import ModuleType

import pytest

from EstiSketch import sample_projects, welcome_content

REPO_ROOT = Path(__file__).resolve().parent.parent


def _load_qa_module() -> ModuleType:
    script_path = REPO_ROOT / "packaging" / "qa_packaging.py"
    spec = importlib.util.spec_from_file_location("qa_packaging", script_path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules["qa_packaging"] = mod
    spec.loader.exec_module(mod)
    return mod


def test_version_helpers_and_repo_consistency() -> None:
    qa = _load_qa_module()
    assert qa.version_to_pep440("0.4.0-beta") == "0.4.0b0"
    assert qa.version_to_pep440("1.0.0") == "1.0.0"
    assert qa.version_to_pep440("1.0.0-rc2") == "1.0.0rc2"
    assert qa.version_to_debian("0.4.0-beta") == "0.4.0~beta"
    assert qa.version_to_debian("1.0.0") == "1.0.0"

    assert qa.check_version_consistency(REPO_ROOT) == []


def test_packaging_manifests_complete() -> None:
    qa = _load_qa_module()
    assert qa.check_packaging_manifests(REPO_ROOT) == []


def test_find_examples_root_honors_sys_prefix(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_prefix = tmp_path / "conda_prefix"
    examples_dir = fake_prefix / "share" / "estisketch" / "examples" / "demo_houses"
    examples_dir.mkdir(parents=True)
    (examples_dir / "house1_gable_2bed_1_5bath_1200sqft.xml").write_text("<Project/>")

    monkeypatch.setattr(sys, "prefix", str(fake_prefix))
    # Verify sys.prefix lookup succeeds when repo-relative examples are absent.
    real_exists = Path.is_dir

    def _fake_is_dir(self: Path) -> bool:
        if self == Path(sample_projects.__file__).resolve().parents[2] / "examples":
            return False
        if self == Path(sample_projects.__file__).resolve().parent / "examples":
            return False
        return real_exists(self)

    monkeypatch.setattr(Path, "is_dir", _fake_is_dir)
    found = sample_projects.find_examples_root()
    assert found == fake_prefix / "share" / "estisketch" / "examples"


def test_verify_appimage_resolves_relative_path(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify relative AppImage paths resolve to absolute paths before cwd changes."""
    qa = _load_qa_module()
    dist_dir = tmp_path / "dist"
    dist_dir.mkdir(parents=True)
    fake_appimage = dist_dir / "EstiSketch-0.7.0-beta-x86_64.AppImage"
    fake_appimage.write_bytes(b"fake-appimage")
    expected_abs = str(fake_appimage.resolve())

    monkeypatch.chdir(tmp_path)
    recorded_cmds: list[list[str]] = []

    def _fake_run_cmd(
        cmd: list[str],
        *,
        cwd: Path = qa.REPO_ROOT,
        env: dict[str, str] | None = None,
    ) -> subprocess.CompletedProcess[str]:
        recorded_cmds.append(cmd)
        if "--version" in cmd:
            return subprocess.CompletedProcess(cmd, 0, stdout="EstiSketch 0.7.0-beta\n", stderr="")
        if "--appimage-extract" in cmd:
            sq = cwd / "squashfs-root"
            (sq / "assets_3d").mkdir(parents=True)
            (sq / "Resources").mkdir(parents=True)
            (sq / "_native_3d.abi3.so").write_bytes(b"so")
            (sq / "assets_3d" / "manifest.json").write_text("{}", encoding="utf-8")
            (sq / "RELEASE_NOTES.md").write_text("# Notes", encoding="utf-8")
            (sq / "Resources" / "welcome_banner.jpeg").write_bytes(b"jpg")
            return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")
        raise AssertionError(f"Unexpected command: {cmd}")

    monkeypatch.setattr(qa, "_run_cmd", _fake_run_cmd)
    errors = qa.verify_appimage_artifact(
        Path("dist/EstiSketch-0.7.0-beta-x86_64.AppImage"),
        "0.7.0-beta",
    )
    assert errors == []
    assert any(expected_abs in cmd and "--version" in cmd for cmd in recorded_cmds)
    assert any(expected_abs in cmd and "--appimage-extract" in cmd for cmd in recorded_cmds)


def test_flatpak_app_share_fallbacks(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify Flatpak /app/share/estisketch fallbacks resolve when repo & sys.prefix lack them."""
    fake_prefix = tmp_path / "flatpak_usr"
    monkeypatch.setattr(sys, "prefix", str(fake_prefix))

    app_examples = Path("/app/share/estisketch/examples")
    monkeypatch.setattr(
        Path,
        "is_dir",
        lambda self: self == app_examples,
    )
    assert sample_projects.find_examples_root() == app_examples

    app_notes = Path("/app/share/estisketch/RELEASE_NOTES.md")
    monkeypatch.setattr(
        Path,
        "is_file",
        lambda self: self == app_notes,
    )
    assert welcome_content.find_release_notes_path() == app_notes


def test_snap_share_fallbacks(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify Snap $SNAP/share/estisketch fallbacks resolve when repo & sys.prefix lack them."""
    fake_prefix = tmp_path / "empty_prefix"
    monkeypatch.setattr(sys, "prefix", str(fake_prefix))

    snap_root = tmp_path / "snap_root"
    snap_examples = snap_root / "share" / "estisketch" / "examples"
    snap_notes = snap_root / "share" / "estisketch" / "RELEASE_NOTES.md"
    monkeypatch.setenv("SNAP", str(snap_root))

    monkeypatch.setattr(
        Path,
        "is_dir",
        lambda self: self == snap_examples,
    )
    assert sample_projects.find_examples_root() == snap_examples

    monkeypatch.setattr(
        Path,
        "is_file",
        lambda self: self == snap_notes,
    )
    assert welcome_content.find_release_notes_path() == snap_notes


def test_verify_flatpak_artifact_mocked(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify verify_flatpak_artifact inspects OSTree contents and runs sandbox smoke checks."""
    qa = _load_qa_module()
    dist_dir = tmp_path / "dist"
    dist_dir.mkdir(parents=True)
    fake_bundle = dist_dir / "EstiSketch-0.7.0-beta-x86_64.flatpak"
    fake_bundle.write_bytes(b"0" * 600_000)
    expected_abs = str(fake_bundle.resolve())

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(
        shutil,
        "which",
        lambda name: f"/usr/bin/{name}" if name in ("ostree", "flatpak") else None,
    )

    recorded_cmds: list[list[str]] = []
    ostree_listing = "\n".join(
        [
            "-00755 0 0 100 /files/bin/estisketch",
            "-00644 0 0 100 /files/lib/python3.13/site-packages/EstiSketch/main.py",
            "-00755 0 0 100 /files/lib/python3.13/site-packages/EstiSketch/_native_3d.abi3.so",
            (
                "-00644 0 0 100 "
                "/files/lib/python3.13/site-packages/EstiSketch/assets_3d/manifest.json"
            ),
            "-00644 0 0 100 /files/lib/python3.13/site-packages/EstiSketch/assets_3d/bed/bed.glb",
            (
                "-00644 0 0 100 "
                "/files/lib/python3.13/site-packages/EstiSketch/Resources/welcome_banner.jpeg"
            ),
            "-00644 0 0 100 /files/lib/python3.13/site-packages/numpy/__init__.py",
            "-00644 0 0 100 /files/share/estisketch/RELEASE_NOTES.md",
            "-00644 0 0 100 /files/share/estisketch/examples/demo_houses/plan.esk",
            (
                "-00644 0 0 100 "
                "/files/share/applications/io.github.andyswings.EstiSketch.desktop"
            ),
            (
                "-00644 0 0 100 "
                "/files/share/metainfo/io.github.andyswings.EstiSketch.metainfo.xml"
            ),
            (
                "-00644 0 0 100 "
                "/files/share/icons/hicolor/128x128/apps/io.github.andyswings.EstiSketch.png"
            ),
            (
                "-00644 0 0 100 "
                "/files/share/icons/hicolor/256x256/apps/io.github.andyswings.EstiSketch.png"
            ),
            (
                "-00644 0 0 100 "
                "/files/share/icons/hicolor/512x512/apps/io.github.andyswings.EstiSketch.png"
            ),
        ]
    )

    def _fake_run_cmd(
        cmd: list[str],
        *,
        cwd: Path = qa.REPO_ROOT,
        env: dict[str, str] | None = None,
    ) -> subprocess.CompletedProcess[str]:
        recorded_cmds.append(cmd)
        if cmd[0] == "ostree" and "init" in cmd:
            return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")
        if cmd[:2] == ["flatpak", "build-import-bundle"]:
            return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")
        if cmd[0] == "ostree" and cmd[2] == "refs":
            return subprocess.CompletedProcess(
                cmd,
                0,
                stdout="app/io.github.andyswings.EstiSketch/x86_64/master\n",
                stderr="",
            )
        if cmd[0] == "ostree" and cmd[2] == "ls":
            return subprocess.CompletedProcess(cmd, 0, stdout=ostree_listing, stderr="")
        if cmd[:3] == ["flatpak", "info", "--user"] and "org.gnome.Platform//50" in cmd:
            return subprocess.CompletedProcess(cmd, 0, stdout="GNOME 50\n", stderr="")
        if cmd[:3] == ["flatpak", "info", "--user"]:
            return subprocess.CompletedProcess(cmd, 1, stdout="", stderr="not installed")
        if cmd[:2] == ["flatpak", "install"]:
            return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")
        if cmd[:2] == ["flatpak", "run"] and "--version" in cmd:
            return subprocess.CompletedProcess(
                cmd, 0, stdout="EstiSketch 0.7.0-beta\n", stderr=""
            )
        if cmd[:2] == ["flatpak", "run"] and "--command=python3" in cmd:
            return subprocess.CompletedProcess(cmd, 0, stdout="FLATPAK_SMOKE_OK\n", stderr="")
        if cmd[:2] == ["flatpak", "uninstall"]:
            return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")
        raise AssertionError(f"Unexpected command: {cmd}")

    monkeypatch.setattr(qa, "_run_cmd", _fake_run_cmd)
    errors = qa.verify_flatpak_artifact(
        Path("dist/EstiSketch-0.7.0-beta-x86_64.flatpak"),
        "0.7.0-beta",
    )
    assert errors == []
    assert any(expected_abs in cmd and "build-import-bundle" in cmd for cmd in recorded_cmds)
    assert any(expected_abs in cmd and "install" in cmd for cmd in recorded_cmds)
    assert any("uninstall" in cmd for cmd in recorded_cmds)
