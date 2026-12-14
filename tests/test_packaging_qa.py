"""Tests for end-to-end packaging consistency checks and sample discovery."""

from __future__ import annotations

import importlib.util
from pathlib import Path
import re
import shutil
import subprocess
import sys
import textwrap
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
    fake_appimage = dist_dir / "EstiSketch-1.0.0-x86_64.AppImage"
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
            return subprocess.CompletedProcess(cmd, 0, stdout="EstiSketch 1.0.0\n", stderr="")
        if "--appimage-extract" in cmd:
            sq = cwd / "squashfs-root"
            (sq / "assets_3d").mkdir(parents=True)
            (sq / "Resources").mkdir(parents=True)
            (sq / "examples" / "demo_houses").mkdir(parents=True)
            (sq / "_native_3d.abi3.so").write_bytes(b"so")
            (sq / "assets_3d" / "manifest.json").write_text("{}", encoding="utf-8")
            (sq / "RELEASE_NOTES.md").write_text("# Notes", encoding="utf-8")
            (sq / "Resources" / "welcome_banner.jpeg").write_bytes(b"jpg")
            (sq / "examples" / "demo_houses" / "plan.esk").write_bytes(b"esk")
            return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")
        raise AssertionError(f"Unexpected command: {cmd}")

    monkeypatch.setattr(qa, "_run_cmd", _fake_run_cmd)
    errors = qa.verify_appimage_artifact(
        Path("dist/EstiSketch-1.0.0-x86_64.AppImage"),
        "1.0.0",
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
    fake_bundle = dist_dir / "EstiSketch-1.0.0-x86_64.flatpak"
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
                cmd, 0, stdout="EstiSketch 1.0.0\n", stderr=""
            )
        if cmd[:2] == ["flatpak", "run"] and "--command=python3" in cmd:
            return subprocess.CompletedProcess(cmd, 0, stdout="FLATPAK_SMOKE_OK\n", stderr="")
        if cmd[:2] == ["flatpak", "uninstall"]:
            return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")
        raise AssertionError(f"Unexpected command: {cmd}")

    monkeypatch.setattr(qa, "_run_cmd", _fake_run_cmd)
    errors = qa.verify_flatpak_artifact(
        Path("dist/EstiSketch-1.0.0-x86_64.flatpak"),
        "1.0.0",
    )
    assert errors == []
    assert any(expected_abs in cmd and "build-import-bundle" in cmd for cmd in recorded_cmds)
    assert any(expected_abs in cmd and "install" in cmd for cmd in recorded_cmds)
    assert any("uninstall" in cmd for cmd in recorded_cmds)


def test_verify_appimage_checks_demo_houses_and_rejects_bathroom_remodel(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify AppImage QA requires examples/demo_houses and rejects bathroom_remodel."""
    qa = _load_qa_module()
    fake_appimage = tmp_path / "EstiSketch-1.0.0-x86_64.AppImage"
    fake_appimage.write_bytes(b"fake-appimage")
    include_demo = False
    include_bathroom = False

    def _fake_run_cmd(
        cmd: list[str],
        *,
        cwd: Path = qa.REPO_ROOT,
        env: dict[str, str] | None = None,
    ) -> subprocess.CompletedProcess[str]:
        if "--version" in cmd:
            return subprocess.CompletedProcess(cmd, 0, stdout="EstiSketch 1.0.0\n", stderr="")
        if "--appimage-extract" in cmd:
            sq = cwd / "squashfs-root"
            (sq / "assets_3d").mkdir(parents=True)
            (sq / "Resources").mkdir(parents=True)
            (sq / "_native_3d.abi3.so").write_bytes(b"so")
            (sq / "assets_3d" / "manifest.json").write_text("{}", encoding="utf-8")
            (sq / "RELEASE_NOTES.md").write_text("# Notes", encoding="utf-8")
            (sq / "Resources" / "welcome_banner.jpeg").write_bytes(b"jpg")
            if include_demo:
                (sq / "examples" / "demo_houses").mkdir(parents=True)
                (sq / "examples" / "demo_houses" / "plan.esk").write_bytes(b"esk")
            if include_bathroom:
                (sq / "examples" / "bathroom_remodel").mkdir(parents=True)
                (sq / "examples" / "bathroom_remodel" / "bath.esk").write_bytes(b"esk")
            return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")
        raise AssertionError(f"Unexpected command: {cmd}")

    monkeypatch.setattr(qa, "_run_cmd", _fake_run_cmd)

    missing_errors = qa.verify_appimage_artifact(fake_appimage, "1.0.0")
    assert any("demo_houses" in err for err in missing_errors)

    include_demo = True
    include_bathroom = True
    bathroom_errors = qa.verify_appimage_artifact(fake_appimage, "1.0.0")
    assert any("bathroom_remodel" in err for err in bathroom_errors)


def test_verify_flatpak_rejects_bathroom_remodel_listing(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify Flatpak QA rejects bundles containing examples/bathroom_remodel/."""
    qa = _load_qa_module()
    fake_bundle = tmp_path / "EstiSketch-1.0.0-x86_64.flatpak"
    fake_bundle.write_bytes(b"0" * 600_000)

    monkeypatch.setattr(
        shutil,
        "which",
        lambda name: f"/usr/bin/{name}" if name in ("ostree", "flatpak") else None,
    )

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
            "-00644 0 0 100 /files/share/estisketch/examples/bathroom_remodel/bath.esk",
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
        raise AssertionError(f"Unexpected command: {cmd}")

    monkeypatch.setattr(qa, "_run_cmd", _fake_run_cmd)
    errors = qa.verify_flatpak_artifact(fake_bundle, "1.0.0", run_smoke_test=False)
    assert any("bathroom_remodel" in err for err in errors)


def test_build_deb_copies_only_demo_houses(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify build_deb stages all demo_houses examples with 0644 mode and skips bathroom."""
    script_path = REPO_ROOT / "packaging" / "build_deb.py"
    spec = importlib.util.spec_from_file_location("build_deb", script_path)
    assert spec is not None and spec.loader is not None
    build_deb = importlib.util.module_from_spec(spec)
    sys.modules["build_deb"] = build_deb
    spec.loader.exec_module(build_deb)

    staged_dir = tmp_path / "build_deb"
    monkeypatch.setattr(build_deb, "BUILD_DIR", staged_dir)
    build_deb.create_structure()
    build_deb.copy_files()

    demo_src = REPO_ROOT / "examples" / "demo_houses"
    expected_names = sorted(
        p.name for p in demo_src.iterdir()
        if p.is_file() and p.suffix.lower() in (".esk", ".xml")
    )
    assert expected_names

    demo_dest = staged_dir / "usr" / "share" / "estisketch" / "examples" / "demo_houses"
    copied_files = sorted(p.name for p in demo_dest.iterdir() if p.is_file())
    assert copied_files == expected_names
    for copied in demo_dest.iterdir():
        assert (copied.stat().st_mode & 0o777) == 0o644

    bathroom_dest = staged_dir / "usr" / "share" / "estisketch" / "examples" / "bathroom_remodel"
    assert not bathroom_dest.exists()


def test_release_workflow_automation_config() -> None:
    """Verify release.yml supports automated main version-bump releases and manual dispatch."""
    workflow_path = REPO_ROOT / ".github" / "workflows" / "release.yml"
    text = workflow_path.read_text(encoding="utf-8")

    expected_tokens = (
        "src/EstiSketch/version.py",
        "publish_release",
        "needs.prepare.outputs.should_run == 'true'",
        "needs.prepare.outputs.should_release == 'true'",
        "tag_name: ${{ needs.prepare.outputs.tag }}",
        "target_commitish: ${{ github.sha }}",
        "release-assets/*.deb",
        "release-assets/*.AppImage",
        "release-assets/*.flatpak",
        "release-assets/*.snap",
        "release-assets/*.exe",
        "release-assets/SHA256SUMS.txt",
    )
    for token in expected_tokens:
        assert token in text

    try:
        import yaml
    except ImportError:
        return

    data = yaml.safe_load(text)
    assert isinstance(data, dict)

    # PyYAML 1.1 parses bare 'on:' as boolean True.
    on_cfg = data.get("on") or data.get(True)
    assert isinstance(on_cfg, dict)

    push_cfg = on_cfg["push"]
    assert "main" in push_cfg["branches"]
    assert "src/EstiSketch/version.py" in push_cfg["paths"]
    assert push_cfg["tags"]

    dispatch_inputs = on_cfg["workflow_dispatch"]["inputs"]
    assert dispatch_inputs["publish_release"]["default"] is True
    assert dispatch_inputs["draft"]["default"] is False
    assert dispatch_inputs["tag"]["default"] == ""

    jobs = data["jobs"]
    prepare_outputs = jobs["prepare"]["outputs"]
    for key in ("should_run", "should_release", "version", "tag", "prerelease", "draft"):
        assert key in prepare_outputs

    test_job = jobs["test"]
    assert test_job["needs"] == "prepare"
    assert test_job["if"] == "needs.prepare.outputs.should_run == 'true'"

    release_job = jobs["release"]
    assert release_job["needs"] == [
        "prepare",
        "build-deb",
        "build-appimage",
        "build-flatpak",
        "build-snap",
        "build-windows",
    ]
    assert release_job["if"] == "needs.prepare.outputs.should_release == 'true'"


def test_release_workflow_prepare_python_snippets() -> None:
    """Verify inline Python snippets in release.yml register qa_packaging in sys.modules."""
    workflow_path = REPO_ROOT / ".github" / "workflows" / "release.yml"
    text = workflow_path.read_text(encoding="utf-8")

    snippets = re.findall(r"/usr/bin/python3\s+-c\s+'(.*?)'", text, flags=re.DOTALL)
    assert len(snippets) == 2

    outputs: list[str] = []
    for snippet in snippets:
        code = textwrap.dedent(snippet)
        assert "sys.modules[" in code
        proc = subprocess.run(
            [sys.executable, "-c", code],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
        assert proc.returncode == 0, f"Snippet failed: {proc.stderr}"
        outputs.append(proc.stdout.strip())

    assert outputs[0] == _load_qa_module().read_version_py(REPO_ROOT)
    assert outputs[1] == ""
