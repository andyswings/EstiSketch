"""Tests for end-to-end packaging consistency checks and sample discovery."""

from __future__ import annotations

import importlib.util
from pathlib import Path
import subprocess
import sys
from types import ModuleType

import pytest

from EstiSketch import sample_projects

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
