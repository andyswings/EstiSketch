"""Tests for end-to-end packaging consistency checks and sample discovery."""

from __future__ import annotations

import importlib.util
import os
from pathlib import Path
import re
import shutil
import struct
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
    expected_upd = qa.expected_appimage_update_info(qa.read_github_repo_py(REPO_ROOT))
    fake_appimage.write_bytes(b"fake-appimage" + expected_upd.encode("utf-8"))
    fake_zsync = dist_dir / f"{fake_appimage.name}.zsync"
    fake_zsync.write_bytes(
        (
            "zsync: 0.6.2\n"
            f"Filename: {fake_appimage.name}\n"
            f"URL: {fake_appimage.name}\n"
            "\n"
            "binary-payload"
        ).encode("ascii")
    )
    expected_abs = str(fake_appimage.resolve())

    monkeypatch.setattr(qa.shutil, "which", lambda name: None)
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
            (sq / "AppRun").write_text(
                "#!/bin/bash\nexport FONTCONFIG_FILE=/etc/fonts/fonts.conf\n"
                "export FONTCONFIG_PATH=/etc/fonts\n"
                "export XKB_CONFIG_ROOT=/usr/share/X11/xkb\n",
                encoding="utf-8",
            )
            (sq / "usr" / "share" / "X11" / "xkb" / "rules").mkdir(parents=True)
            (sq / "usr" / "share" / "X11" / "xkb" / "rules" / "evdev").write_text(
                "", encoding="utf-8"
            )
            github_url = f"https://github.com/{qa.read_github_repo_py(REPO_ROOT)}"
            desktop_dir = sq / "usr" / "share" / "applications"
            desktop_dir.mkdir(parents=True)
            (desktop_dir / "estisketch.desktop").write_text(
                "[Desktop Entry]\n"
                "Name=EstiSketch\n"
                "Exec=estisketch\n"
                f"X-AppImage-Homepage={github_url}\n"
                "X-AppImage-Name=EstiSketch\n"
                "X-AppImage-Version=1.0.0\n"
                "X-AppImage-Arch=x86_64\n"
                f"X-AppImage-UpdateURL={github_url}\n",
                encoding="utf-8",
            )
            (sq / "estisketch.desktop").symlink_to("usr/share/applications/estisketch.desktop")
            (sq / "_internal").mkdir()
            for lib in ("libwayland-client.so.0", "libwayland-cursor.so.0", "libwayland-egl.so.1"):
                (sq / "_internal" / lib).write_bytes(b"so")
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
            "-00644 0 0 100 /files/lib/python3.13/site-packages/openpyxl/__init__.py",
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
            "-00644 0 0 100 /files/lib/python3.13/site-packages/openpyxl/__init__.py",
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
        "dist/*.AppImage.zsync",
        "release-assets/*.deb",
        "release-assets/*.AppImage",
        "release-assets/*.AppImage.zsync",
        "release-assets/*.flatpak",
        "release-assets/*.snap",
        "release-assets/*.exe",
        "release-assets/*.pkg",
        "release-assets/SHA256SUMS.txt",
        "macos-15",
        "macos-15-intel",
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
        "build-macos",
        "build-macos-universal",
        "verify-macos-universal-intel",
    ]
    assert release_job["if"] == "needs.prepare.outputs.should_release == 'true'"

    macos_job = jobs["build-macos"]
    assert macos_job["needs"] == "test"
    assert macos_job["defaults"]["run"]["shell"] == "bash -el {0}"
    macos_runners = [entry["os"] for entry in macos_job["strategy"]["matrix"]["include"]]
    assert macos_runners == ["macos-15", "macos-15-intel"]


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


def test_make_icns_generates_valid_container_and_validates_inputs(tmp_path: Path) -> None:
    """Verify make_icns.py packages repo PNG icons and rejects non-square or duplicate sizes."""
    script_path = REPO_ROOT / "packaging" / "make_icns.py"
    spec = importlib.util.spec_from_file_location("make_icns", script_path)
    assert spec is not None and spec.loader is not None
    make_icns = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = make_icns
    spec.loader.exec_module(make_icns)

    out_icns = tmp_path / "estisketch.icns"
    icon_512 = REPO_ROOT / "src" / "EstiSketch" / "Icons" / "estisketch.png"
    icon_128 = REPO_ROOT / "packaging" / "estisketch_128.png"
    make_icns.pngs_to_icns([icon_512, icon_128], out_icns)

    data = out_icns.read_bytes()
    assert data[:4] == b"icns"
    total_len = struct.unpack(">I", data[4:8])[0]
    assert total_len == len(data)
    assert b"ic09" in data
    assert b"ic07" in data

    with pytest.raises(ValueError, match="Duplicate"):
        make_icns.pngs_to_icns([icon_128, icon_128], tmp_path / "dup.icns")

    bad_png = tmp_path / "rect.png"
    ihdr_data = struct.pack(">IIBBBBB", 100, 128, 8, 6, 0, 0, 0)
    bad_png.write_bytes(
        b"".join(
            [
                b"\x89PNG\r\n\x1a\n",
                struct.pack(">I", len(ihdr_data)),
                b"IHDR",
                ihdr_data,
                b"\x00\x00\x00\x00",
            ]
        )
    )
    with pytest.raises(ValueError, match="square"):
        make_icns.pngs_to_icns([bad_png], tmp_path / "bad.icns")


def test_verify_macos_installer_mocked(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify verify_macos_installer validates extension, size, and pkgutil expansion."""
    qa = _load_qa_module()

    wrong_ext = tmp_path / "EstiSketch-1.0.3.zip"
    wrong_ext.write_bytes(b"0" * 1_100_000)
    assert any(".pkg" in err for err in qa.verify_macos_installer(wrong_ext, "1.0.3"))

    too_small = tmp_path / "EstiSketch-1.0.3-MacOSX-arm64.pkg"
    too_small.write_bytes(b"tiny")
    assert any("small" in err for err in qa.verify_macos_installer(too_small, "1.0.3"))

    valid_pkg = tmp_path / "EstiSketch-1.0.3-MacOSX-arm64.pkg"
    valid_pkg.write_bytes(b"x" * 1_200_000)
    monkeypatch.setattr(
        shutil,
        "which",
        lambda name: "/usr/sbin/pkgutil" if name == "pkgutil" else None,
    )

    def _fake_run_cmd(
        cmd: list[str],
        *,
        cwd: Path = qa.REPO_ROOT,
        env: dict[str, str] | None = None,
    ) -> subprocess.CompletedProcess[str]:
        assert cmd[0] == "pkgutil"
        assert cmd[1] == "--expand"
        expanded = Path(cmd[3])
        expanded.mkdir(parents=True, exist_ok=True)
        (expanded / "Distribution").write_text("<installer-gui-script/>", encoding="utf-8")
        return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

    monkeypatch.setattr(qa, "_run_cmd", _fake_run_cmd)
    assert qa.verify_macos_installer(valid_pkg, "1.0.3") == []


def test_macos_config_dir_and_gtk_runtime(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify macOS config dir and Conda GTK runtime environment configuration."""
    import EstiSketch
    from EstiSketch import config as app_config

    monkeypatch.setattr(app_config.sys, "platform", "darwin")
    monkeypatch.delenv("XDG_CONFIG_HOME", raising=False)
    monkeypatch.setenv("HOME", str(tmp_path))
    assert app_config.get_config_dir() == os.path.join(
        str(tmp_path), "Library", "Application Support", "EstiSketch"
    )

    custom_xdg = str(tmp_path / "xdg")
    monkeypatch.setenv("XDG_CONFIG_HOME", custom_xdg)
    assert app_config.get_config_dir() == os.path.join(custom_xdg, "estisketch")

    fake_prefix = tmp_path / "conda_mac"
    typelibs = fake_prefix / "lib" / "girepository-1.0"
    schemas = fake_prefix / "share" / "glib-2.0" / "schemas"
    typelibs.mkdir(parents=True)
    schemas.mkdir(parents=True)

    monkeypatch.setattr(EstiSketch.sys, "platform", "darwin")
    monkeypatch.setattr(EstiSketch.sys, "prefix", str(fake_prefix))
    monkeypatch.delenv("GI_TYPELIB_PATH", raising=False)
    monkeypatch.delenv("XDG_DATA_DIRS", raising=False)
    monkeypatch.delenv("GSETTINGS_SCHEMA_DIR", raising=False)

    EstiSketch._configure_macos_gtk_runtime()
    assert os.environ["GI_TYPELIB_PATH"].split(os.pathsep)[0] == str(typelibs)
    assert os.environ["XDG_DATA_DIRS"].split(os.pathsep)[0] == str(fake_prefix / "share")
    assert os.environ["GSETTINGS_SCHEMA_DIR"] == str(schemas)


def test_open_file_dialog_uses_native_dialog_on_macos(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify macOS delegates open_file_dialog to Gtk.FileDialog native helper."""
    from EstiSketch.Dialogs import file_dialogs

    called: dict[str, object] = {}

    def _fake_native(
        parent: object,
        title: str,
        filters: list[object],
        on_selected: object,
        *,
        default_filter: object = None,
        initial_folder: str | None = None,
    ) -> str:
        called["title"] = title
        called["initial_folder"] = initial_folder
        return "native-dialog-sentinel"

    monkeypatch.setattr(file_dialogs.sys, "platform", "darwin")
    monkeypatch.setattr(file_dialogs, "_open_via_native_file_dialog", _fake_native)

    res = file_dialogs.open_file_dialog(None, "Open Plan", [], lambda _p: None)
    assert res == "native-dialog-sentinel"
    assert called["title"] == "Open Plan"


def test_check_bundled_runtime_libs(tmp_path: Path) -> None:
    """Wayland libs must be in _internal/; host-coupled GPU/C libs must be absent."""
    qa = _load_qa_module()
    internal = tmp_path / "usr" / "bin" / "estisketch" / "_internal"
    internal.mkdir(parents=True)
    missing = qa.check_bundled_runtime_libs(tmp_path)
    assert any("libwayland-client.so.0" in err for err in missing)

    (internal / "libwayland-client.so.0.24.0").write_bytes(b"so")
    (internal / "libwayland-client.so.0").symlink_to("libwayland-client.so.0.24.0")
    (internal / "libwayland-cursor.so.0").write_bytes(b"so")
    (internal / "libwayland-egl.so.1").write_bytes(b"so")
    assert qa.check_bundled_runtime_libs(tmp_path) == []

    (internal / "libEGL.so.1").write_bytes(b"so")
    assert any("libEGL.so.1" in err for err in qa.check_bundled_runtime_libs(tmp_path))
    (internal / "libOpenImageDenoise.so.2").write_bytes(b"so")
    assert any(
        "libOpenImageDenoise.so.2" in err for err in qa.check_bundled_runtime_libs(tmp_path)
    )


def test_check_glibc_ceiling(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Flag undefined symbols that need GLIBC newer than Ubuntu 22.04's 2.35."""
    qa = _load_qa_module()
    (tmp_path / "ok.so").write_bytes(b"so")
    (tmp_path / "bad.so.1").write_bytes(b"so")
    monkeypatch.setattr(qa.shutil, "which", lambda name: "/usr/bin/objdump")

    def _fake_run(cmd: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        ver = "GLIBC_2.43" if cmd[-1].endswith("bad.so.1") else "GLIBC_2.35"
        out = f"0000 g DF *UND* 0000 ({ver}) sym\n0000 g DF *UND* 0000 (GLIBC_2.9) old\n"
        return subprocess.CompletedProcess(cmd, 0, stdout=out, stderr="")

    monkeypatch.setattr(qa.subprocess, "run", _fake_run)
    errors = qa.check_glibc_ceiling(tmp_path)
    assert len(errors) == 1 and "bad.so.1" in errors[0] and "GLIBC_2.43" in errors[0]


def test_check_apprun_fontconfig_and_stderr_check(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """AppRun must configure Fontconfig and Fontconfig errors on stderr must fail QA."""
    qa = _load_qa_module()
    assert any("missing AppRun" in err for err in qa.check_apprun_fontconfig(tmp_path))

    apprun = tmp_path / "AppRun"
    apprun.write_text("#!/bin/bash\nexec estisketch\n", encoding="utf-8")
    missing_env = qa.check_apprun_fontconfig(tmp_path)
    assert any("FONTCONFIG_FILE" in err for err in missing_env)
    assert any("FONTCONFIG_PATH" in err for err in missing_env)

    apprun.write_text(
        "#!/bin/bash\nexport FONTCONFIG_FILE=/etc/fonts/fonts.conf\n"
        "export FONTCONFIG_PATH=/etc/fonts\n"
        "export XKB_CONFIG_ROOT=/usr/share/X11/xkb\n",
        encoding="utf-8",
    )
    assert qa.check_apprun_fontconfig(tmp_path) == []

    fake_appimage = tmp_path / "EstiSketch-1.0.3-x86_64.AppImage"
    fake_appimage.write_bytes(b"fake")

    def _fake_run_cmd(
        cmd: list[str],
        *,
        cwd: Path = qa.REPO_ROOT,
        env: dict[str, str] | None = None,
    ) -> subprocess.CompletedProcess[str]:
        if "--version" in cmd:
            return subprocess.CompletedProcess(
                cmd,
                0,
                stdout="EstiSketch 1.0.3\n",
                stderr="Fontconfig error: Cannot load default config file: File not found\n",
            )
        sq = cwd / "squashfs-root"
        (sq / "assets_3d").mkdir(parents=True)
        (sq / "Resources").mkdir(parents=True)
        (sq / "examples" / "demo_houses").mkdir(parents=True)
        (sq / "_native_3d.abi3.so").write_bytes(b"so")
        (sq / "assets_3d" / "manifest.json").write_text("{}", encoding="utf-8")
        (sq / "RELEASE_NOTES.md").write_text("# Notes", encoding="utf-8")
        (sq / "Resources" / "welcome_banner.jpeg").write_bytes(b"jpg")
        (sq / "examples" / "demo_houses" / "plan.esk").write_bytes(b"esk")
        (sq / "AppRun").write_text(apprun.read_text(encoding="utf-8"), encoding="utf-8")
        (sq / "usr" / "share" / "X11" / "xkb" / "rules").mkdir(parents=True)
        (sq / "usr" / "share" / "X11" / "xkb" / "rules" / "evdev").write_text(
            "", encoding="utf-8"
        )
        (sq / "_internal").mkdir()
        for lib in ("libwayland-client.so.0", "libwayland-cursor.so.0", "libwayland-egl.so.1"):
            (sq / "_internal" / lib).write_bytes(b"so")
        return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

    monkeypatch.setattr(qa, "_run_cmd", _fake_run_cmd)
    errors = qa.verify_appimage_artifact(fake_appimage, "1.0.3")
    assert any("Fontconfig error" in err for err in errors)


def test_check_apprun_xkb_and_stderr_check(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """AppRun must configure XKB_CONFIG_ROOT, bundle rules/evdev, and preserve overrides."""
    qa = _load_qa_module()
    empty_dir = tmp_path / "empty"
    empty_dir.mkdir()
    assert any("missing AppRun" in err for err in qa.check_apprun_xkb(empty_dir))

    sq_bad = tmp_path / "sq_bad"
    sq_bad.mkdir()
    (sq_bad / "AppRun").write_text("#!/bin/bash\nexec estisketch\n", encoding="utf-8")
    missing_xkb = qa.check_apprun_xkb(sq_bad)
    assert any("XKB_CONFIG_ROOT" in err for err in missing_xkb)
    assert any("usr/share/X11/xkb/rules/evdev" in err for err in missing_xkb)

    rules_dir = sq_bad / "usr" / "share" / "X11" / "xkb" / "rules"
    rules_dir.mkdir(parents=True)
    evdev_link = rules_dir / "evdev"
    evdev_link.symlink_to(tmp_path / "nonexistent_evdev")
    broken_xkb = qa.check_apprun_xkb(sq_bad)
    assert any("usr/share/X11/xkb/rules/evdev" in err for err in broken_xkb)

    evdev_link.unlink()
    evdev_link.write_text("", encoding="utf-8")
    (sq_bad / "AppRun").write_text(
        "#!/bin/bash\nexport FONTCONFIG_FILE=/etc/fonts/fonts.conf\n"
        "export FONTCONFIG_PATH=/etc/fonts\n"
        "export XKB_CONFIG_ROOT=/usr/share/X11/xkb\n",
        encoding="utf-8",
    )
    assert qa.check_apprun_xkb(sq_bad) == []

    fake_appimage = tmp_path / "EstiSketch-1.1.2-x86_64.AppImage"
    fake_appimage.write_bytes(b"fake")

    def _fake_run_cmd(
        cmd: list[str],
        *,
        cwd: Path = qa.REPO_ROOT,
        env: dict[str, str] | None = None,
    ) -> subprocess.CompletedProcess[str]:
        if "--version" in cmd:
            return subprocess.CompletedProcess(
                cmd,
                0,
                stdout="EstiSketch 1.1.2\n",
                stderr=(
                    "xkbcommon: ERROR: [XKB-632] Failed to add any default include path "
                    "(system path: /home/runner/miniconda3/envs/appimage/share/xkeyboard-config-2)\n"
                ),
            )
        sq = cwd / "squashfs-root"
        (sq / "assets_3d").mkdir(parents=True)
        (sq / "Resources").mkdir(parents=True)
        (sq / "examples" / "demo_houses").mkdir(parents=True)
        (sq / "_native_3d.abi3.so").write_bytes(b"so")
        (sq / "assets_3d" / "manifest.json").write_text("{}", encoding="utf-8")
        (sq / "RELEASE_NOTES.md").write_text("# Notes", encoding="utf-8")
        (sq / "Resources" / "welcome_banner.jpeg").write_bytes(b"jpg")
        (sq / "examples" / "demo_houses" / "plan.esk").write_bytes(b"esk")
        (sq / "AppRun").write_text((sq_bad / "AppRun").read_text(encoding="utf-8"), encoding="utf-8")
        (sq / "usr" / "share" / "X11" / "xkb" / "rules").mkdir(parents=True)
        (sq / "usr" / "share" / "X11" / "xkb" / "rules" / "evdev").write_text(
            "", encoding="utf-8"
        )
        (sq / "_internal").mkdir()
        for lib in ("libwayland-client.so.0", "libwayland-cursor.so.0", "libwayland-egl.so.1"):
            (sq / "_internal" / lib).write_bytes(b"so")
        return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

    monkeypatch.setattr(qa, "_run_cmd", _fake_run_cmd)
    errors = qa.verify_appimage_artifact(fake_appimage, "1.1.2")
    assert any("xkbcommon error" in err for err in errors)

    for rel_path in (
        "packaging/build_pyinstaller_appimage.sh",
        "packaging/AppRun",
        "packaging/AppRun.fat",
    ):
        text = (qa.REPO_ROOT / rel_path).read_text(encoding="utf-8")
        assert 'if [ -z "${XKB_CONFIG_ROOT:-}" ]; then' in text, (
            f"{rel_path} must preserve user-supplied XKB_CONFIG_ROOT"
        )
        assert "export XKB_CONFIG_ROOT=" in text, f"{rel_path} must export XKB_CONFIG_ROOT"

    # Extract and execute the generated AppRun heredoc from build_pyinstaller_appimage.sh
    build_sh = (qa.REPO_ROOT / "packaging" / "build_pyinstaller_appimage.sh").read_text(
        encoding="utf-8"
    )
    marker_start = 'cat > "$APPDIR/AppRun" << \'EOF\'\n'
    marker_end = "\nEOF\n"
    start_idx = build_sh.index(marker_start) + len(marker_start)
    end_idx = build_sh.index(marker_end, start_idx)
    apprun_body = build_sh[start_idx:end_idx] + "\n"

    appdir = tmp_path / "EstiSketch.AppDir"
    (appdir / "usr" / "share" / "X11" / "xkb" / "rules").mkdir(parents=True)
    (appdir / "usr" / "share" / "X11" / "xkb" / "rules" / "evdev").write_text(
        "", encoding="utf-8"
    )
    stub_dir = appdir / "usr" / "bin" / "estisketch"
    stub_dir.mkdir(parents=True)
    stub_exe = stub_dir / "estisketch"
    stub_exe.write_text(
        '#!/bin/bash\nprintf "XKB_CONFIG_ROOT=%s\\n" "${XKB_CONFIG_ROOT:-}"\n',
        encoding="utf-8",
    )
    stub_exe.chmod(0o755)
    generated_apprun = appdir / "AppRun"
    generated_apprun.write_text(apprun_body, encoding="utf-8")
    generated_apprun.chmod(0o755)

    env_override = os.environ.copy()
    env_override["XKB_CONFIG_ROOT"] = "/custom/xkb/path"
    res_override = subprocess.run(
        [str(generated_apprun)],
        env=env_override,
        capture_output=True,
        text=True,
        check=True,
    )
    assert res_override.stdout.strip() == "XKB_CONFIG_ROOT=/custom/xkb/path"

    env_unset = os.environ.copy()
    env_unset.pop("XKB_CONFIG_ROOT", None)
    res_unset = subprocess.run(
        [str(generated_apprun)],
        env=env_unset,
        capture_output=True,
        text=True,
        check=True,
    )
    out_line = res_unset.stdout.strip()
    assert out_line.startswith("XKB_CONFIG_ROOT=")
    resolved_xkb = out_line.split("=", 1)[1]
    assert resolved_xkb
    assert (Path(resolved_xkb) / "rules" / "evdev").is_file()


def test_linux_vm_gtk_renderer_fallback(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Select GSK_RENDERER=cairo on Linux VMs unless user already set GSK_RENDERER."""
    import EstiSketch

    monkeypatch.setattr(EstiSketch.sys, "platform", "linux")
    monkeypatch.delenv("GSK_RENDERER", raising=False)
    monkeypatch.delenv("LIBGL_ALWAYS_SOFTWARE", raising=False)

    # 1. VirtualBox DMI sets GSK_RENDERER=cairo
    dmi_vbox = tmp_path / "dmi_vbox"
    dmi_vbox.mkdir()
    (dmi_vbox / "product_name").write_text("VirtualBox\n", encoding="utf-8")
    pci_none = tmp_path / "pci_none"
    pci_none.mkdir()
    EstiSketch._configure_linux_gtk_runtime(dmi_dir=str(dmi_vbox), pci_dir=str(pci_none))
    assert os.environ.get("GSK_RENDERER") == "cairo"

    # 2. VMSVGA / VMware PCI vendor (0x15ad) sets GSK_RENDERER=cairo
    monkeypatch.delenv("GSK_RENDERER", raising=False)
    dmi_bare = tmp_path / "dmi_bare"
    dmi_bare.mkdir()
    (dmi_bare / "product_name").write_text("ThinkPad X1 Carbon\n", encoding="utf-8")
    pci_vm = tmp_path / "pci_vm"
    (pci_vm / "0000:00:02.0").mkdir(parents=True)
    (pci_vm / "0000:00:02.0" / "vendor").write_text("0x15ad\n", encoding="utf-8")
    EstiSketch._configure_linux_gtk_runtime(dmi_dir=str(dmi_bare), pci_dir=str(pci_vm))
    assert os.environ.get("GSK_RENDERER") == "cairo"

    # 3. Bare-metal host leaves GSK_RENDERER unset
    monkeypatch.delenv("GSK_RENDERER", raising=False)
    pci_intel = tmp_path / "pci_intel"
    (pci_intel / "0000:00:02.0").mkdir(parents=True)
    (pci_intel / "0000:00:02.0" / "vendor").write_text("0x8086\n", encoding="utf-8")
    EstiSketch._configure_linux_gtk_runtime(dmi_dir=str(dmi_bare), pci_dir=str(pci_intel))
    assert "GSK_RENDERER" not in os.environ

    # 4. Explicit user override is preserved even inside a VM
    monkeypatch.setenv("GSK_RENDERER", "gl")
    EstiSketch._configure_linux_gtk_runtime(dmi_dir=str(dmi_vbox), pci_dir=str(pci_vm))
    assert os.environ.get("GSK_RENDERER") == "gl"

    # 5. AppImage build script embeds the VM GSK_RENDERER=cairo check
    qa = _load_qa_module()
    script_text = (qa.REPO_ROOT / "packaging" / "build_pyinstaller_appimage.sh").read_text(
        encoding="utf-8"
    )
    assert "export GSK_RENDERER=cairo" in script_text


def test_openpyxl_bundled_across_packaging_manifests() -> None:
    """Verify openpyxl is declared across all installer manifests and CI workflows."""
    expected_tokens: dict[str, tuple[str, ...]] = {
        "construct.yaml": ("- openpyxl",),
        "pixi.toml": ('openpyxl = ">=3.1.0,<4"',),
        "packaging/estisketch.spec": ("collect_submodules('openpyxl')", "et_xmlfile"),
        "packaging/build_deb.py": ('"python3-openpyxl"',),
        "packaging/build_flatpak.py": ('"openpyxl>=3.1,<4"',),
        "packaging/flatpak/io.github.andyswings.EstiSketch.yml": ("numpy openpyxl",),
        "snap/snapcraft.yaml": ('"openpyxl>=3.1,<4"',),
        ".github/workflows/release.yml": ("python3-openpyxl", '"openpyxl>=3.1.0,<4"'),
    }
    for rel_path, tokens in expected_tokens.items():
        text = (REPO_ROOT / rel_path).read_text(encoding="utf-8")
        for token in tokens:
            assert token in text, f"{rel_path} is missing '{token}'"

    meta_text = (REPO_ROOT / "conda-recipe" / "meta.yaml").read_text(encoding="utf-8")
    assert meta_text.count("- openpyxl") >= 2, (
        "conda-recipe/meta.yaml must list openpyxl under both requirements.run and test.imports"
    )
    assert meta_text.find("run:") < meta_text.find("- openpyxl") < meta_text.find("test:")
    test_section = meta_text.split("test:", maxsplit=1)[1]
    assert "- openpyxl" in test_section, (
        "conda-recipe/meta.yaml must list openpyxl under test.imports"
    )


def test_check_appimage_desktop_metadata(tmp_path: Path) -> None:
    """AppImage desktop files must contain dynamic X-AppImage-* metadata keys."""
    qa = _load_qa_module()
    source_desktop = (REPO_ROOT / "packaging" / "estisketch.desktop").read_text(encoding="utf-8")
    assert "X-AppImage-" not in source_desktop

    sq_root = tmp_path / "squashfs-root"
    sq_root.mkdir()
    missing_errors = qa.check_appimage_desktop_metadata(sq_root, "1.2.3")
    assert any("estisketch.desktop" in err for err in missing_errors)
    assert any("usr/share/applications/estisketch.desktop" in err for err in missing_errors)

    desktop_dir = sq_root / "usr" / "share" / "applications"
    desktop_dir.mkdir(parents=True)
    desktop_file = desktop_dir / "estisketch.desktop"
    desktop_file.write_text(
        "[Desktop Entry]\n"
        "Name=EstiSketch\n"
        "X-AppImage-Homepage=https://github.com/andyswings/EstiSketch\n"
        "X-AppImage-Name=EstiSketch\n"
        "X-AppImage-Version=1.2.3\n"
        "X-AppImage-Arch=x86_64\n"
        "X-AppImage-UpdateURL=https://github.com/andyswings/EstiSketch\n",
        encoding="utf-8",
    )
    (sq_root / "estisketch.desktop").symlink_to("usr/share/applications/estisketch.desktop")
    assert qa.check_appimage_desktop_metadata(sq_root, "1.2.3") == []

    mismatch_errors = qa.check_appimage_desktop_metadata(sq_root, "1.2.4")
    assert any("X-AppImage-Version=1.2.4" in err for err in mismatch_errors)

    desktop_file.write_text(
        "[Desktop Entry]\nName=EstiSketch\nX-AppImage-Version=1.2.3\n",
        encoding="utf-8",
    )
    incomplete_errors = qa.check_appimage_desktop_metadata(sq_root, "1.2.3")
    assert any("X-AppImage-Homepage=" in err for err in incomplete_errors)
    assert any("X-AppImage-UpdateURL=" in err for err in incomplete_errors)


def test_check_appimage_update_info_and_zsync(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Validate .upd_info via readelf or fallback scan and companion .zsync headers."""
    qa = _load_qa_module()
    appimage = tmp_path / "EstiSketch-1.2.3-x86_64.AppImage"
    expected_upd = qa.expected_appimage_update_info("andyswings/EstiSketch", "x86_64")
    appimage.write_bytes(b"ELF-header" + expected_upd.encode("utf-8"))

    # 1. Valid .upd_info via readelf
    monkeypatch.setattr(
        qa.shutil,
        "which",
        lambda name: "/usr/bin/readelf" if name == "readelf" else None,
    )

    def _fake_readelf_ok(cmd: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(
            cmd,
            0,
            stdout=f"\nString dump of section '.upd_info':\n  [     0]  {expected_upd}\n",
            stderr="",
        )

    monkeypatch.setattr(qa.subprocess, "run", _fake_readelf_ok)
    assert qa.check_appimage_update_info(appimage) == []

    # 2. Mismatched .upd_info via readelf
    def _fake_readelf_bad(cmd: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(
            cmd,
            0,
            stdout="\nString dump of section '.upd_info':\n  [     0]  gh-releases-zsync|a|b|c\n",
            stderr="",
        )

    monkeypatch.setattr(qa.subprocess, "run", _fake_readelf_bad)
    assert any(".upd_info" in err for err in qa.check_appimage_update_info(appimage))

    # 3. Fallback byte scan when readelf is unavailable
    monkeypatch.setattr(qa.shutil, "which", lambda name: None)
    assert qa.check_appimage_update_info(appimage) == []
    appimage.write_bytes(b"ELF-header-without-update-info")
    assert any("missing embedded update info" in err for err in qa.check_appimage_update_info(
        appimage
    ))

    # 4. Companion .zsync validation
    assert any("Missing companion zsync" in err for err in qa.check_appimage_zsync(appimage))

    zsync_file = tmp_path / f"{appimage.name}.zsync"
    zsync_file.write_bytes(
        (
            "zsync: 0.6.2\n"
            f"Filename: {appimage.name}\n"
            f"URL: {appimage.name}\n"
            "\n"
            "binary-data"
        ).encode("ascii")
    )
    assert qa.check_appimage_zsync(appimage) == []

    zsync_file.write_bytes(
        (
            "zsync: 0.6.2\n"
            "Filename: WrongName.AppImage\n"
            "URL: WrongName.AppImage\n"
            "\n"
            "binary-data"
        ).encode("ascii")
    )
    zsync_errors = qa.check_appimage_zsync(appimage)
    assert any(f"Filename: {appimage.name}" in err for err in zsync_errors)
    assert any(f"URL: {appimage.name}" in err for err in zsync_errors)


def test_native_3d_rt_packaging_invariants() -> None:
    """Verify estisketch_3d_rt is wired cleanly without external denoiser libs."""
    rust_ws = (REPO_ROOT / "rust" / "Cargo.toml").read_text(encoding="utf-8")
    assert "crates/estisketch_3d_rt" in rust_ws

    rt_cargo = (REPO_ROOT / "rust" / "crates" / "estisketch_3d_rt" / "Cargo.toml").read_text(
        encoding="utf-8"
    )
    assert "oidn" not in rt_cargo.lower()
    assert "openimagedenoise" not in rt_cargo.lower()

    py_cargo = (REPO_ROOT / "rust" / "crates" / "estisketch_3d_py" / "Cargo.toml").read_text(
        encoding="utf-8"
    )
    assert "estisketch_3d_rt" in py_cargo

    for script_rel in (
        "packaging/build_pyinstaller_appimage.sh",
        "packaging/build_deb.py",
        "packaging/build_windows_installer.ps1",
    ):
        text = (REPO_ROOT / script_rel).read_text(encoding="utf-8").lower()
        assert "openimagedenoise" not in text, f"{script_rel} references OpenImageDenoise"
        assert "oidn" not in text, f"{script_rel} references OIDN"


def test_native_3d_rt_runtime_smoke() -> None:
    """Verify compiled estisketch_3d_rt bindings render a tiny headless frame."""
    from EstiSketch import native_3d

    if not native_3d.is_native_3d_available():
        pytest.skip("EstiSketch._native_3d extension is not compiled")

    qa = _load_qa_module()
    assert qa.check_native_3d_rt_runtime(REPO_ROOT) == []


def _make_synthetic_expanded_macos_pkg(
    root: Path,
    version: str = "1.3.0",
    *,
    arch: str = "arm64",
) -> Path:
    """Create a realistic expanded Conda Constructor `.pkg` tree for unit tests."""
    root.mkdir(parents=True, exist_ok=True)
    res_dir = root / "Resources"
    res_dir.mkdir(exist_ok=True)
    (res_dir / "welcome.html").write_text("<html><body>Welcome</body></html>", encoding="utf-8")

    for comp_name, ident in (
        ("prepare_installation.pkg", "io.github.andyswings.EstiSketch.prepare"),
        ("run_installation.pkg", "io.github.andyswings.EstiSketch.install"),
        ("shortcuts.pkg", "io.github.andyswings.EstiSketch.shortcuts"),
    ):
        comp_dir = root / comp_name
        comp_dir.mkdir(exist_ok=True)
        (comp_dir / "PackageInfo").write_text(
            f'<?xml version="1.0" encoding="utf-8"?>'
            f'<pkg-info identifier="{ident}" version="{version}"/>',
            encoding="utf-8",
        )

    dist_xml = f"""<?xml version="1.0" encoding="utf-8"?>
<installer-gui-script minSpecVersion="2">
    <title>EstiSketch {version}</title>
    <options customize="allow" customLocation="/" require-scripts="false"/>
    <welcome file="welcome.html"/>
    <choices-outline>
        <line choice="prepare_installation"/>
        <line choice="run_installation"/>
        <line choice="shortcuts"/>
    </choices-outline>
    <choice id="prepare_installation" visible="false">
        <pkg-ref id="io.github.andyswings.EstiSketch.prepare"/>
    </choice>
    <choice id="run_installation" visible="false">
        <pkg-ref id="io.github.andyswings.EstiSketch.install"/>
    </choice>
    <choice id="shortcuts" visible="true" start_selected="true"
            enabled="choices['run_installation'].selected">
        <pkg-ref id="io.github.andyswings.EstiSketch.shortcuts"/>
    </choice>
    <pkg-ref id="io.github.andyswings.EstiSketch.prepare"
             version="{version}">#prepare_installation.pkg</pkg-ref>
    <pkg-ref id="io.github.andyswings.EstiSketch.install"
             version="{version}">#run_installation.pkg</pkg-ref>
    <pkg-ref id="io.github.andyswings.EstiSketch.shortcuts"
             version="{version}">#shortcuts.pkg</pkg-ref>
    <options hostArchitectures="{arch}"/>
</installer-gui-script>
"""
    (root / "Distribution").write_text(dist_xml, encoding="utf-8")
    return root


def _load_universal_pkg_module() -> object:
    """Import packaging/build_macos_universal_pkg.py cleanly for testing."""
    mod_path = REPO_ROOT / "packaging" / "build_macos_universal_pkg.py"
    spec = importlib.util.spec_from_file_location("build_macos_universal_pkg", mod_path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


def test_merge_expanded_macos_pkgs_universal_distribution(tmp_path: Path) -> None:
    """Verify merging arm64 and x86_64 expanded pkgs produces a valid universal Distribution."""
    import xml.etree.ElementTree as ET

    qa = _load_qa_module()
    univ = _load_universal_pkg_module()

    arm64_dir = _make_synthetic_expanded_macos_pkg(tmp_path / "arm64", arch="arm64")
    x86_64_dir = _make_synthetic_expanded_macos_pkg(tmp_path / "x86_64", arch="x86_64")
    merged_dir = tmp_path / "merged"

    dist_path = univ.merge_expanded_macos_pkgs(arm64_dir, x86_64_dir, merged_dir)
    assert dist_path.is_file()
    assert qa.verify_macos_universal_distribution(merged_dir) == []
    assert (merged_dir / "Resources" / "welcome.html").is_file()

    root = ET.parse(dist_path).getroot()
    options_els = root.findall("options")
    assert len(options_els) == 1
    options_el = options_els[0]
    assert options_el.attrib["hostArchitectures"] == "arm64,x86_64"
    assert options_el.attrib["customize"] == "allow"
    assert options_el.attrib["customLocation"] == "/"

    scripts = "\n".join(el.text or "" for el in root.findall("script"))
    assert "estisketch_is_arm64" in scripts

    for arch in ("arm64", "x86_64"):
        for comp in ("prepare_installation.pkg", "run_installation.pkg", "shortcuts.pkg"):
            comp_dir = merged_dir / f"{arch}__{comp}"
            assert comp_dir.is_dir()
            ident = ET.parse(comp_dir / "PackageInfo").getroot().attrib["identifier"]
            assert ident.endswith(f".{arch}")

    choices = {el.attrib["id"]: el for el in root.findall("choice")}
    arm_guard = "estisketch_is_arm64()"
    x64_guard = "!estisketch_is_arm64()"

    # Mandatory hidden choices get both selected and start_selected guarded.
    assert choices["run_installation__arm64"].attrib["visible"] == "false"
    assert choices["run_installation__arm64"].attrib["selected"] == arm_guard
    assert choices["run_installation__arm64"].attrib["start_selected"] == arm_guard
    assert choices["run_installation__x86_64"].attrib["visible"] == "false"
    assert choices["run_installation__x86_64"].attrib["selected"] == x64_guard
    assert choices["run_installation__x86_64"].attrib["start_selected"] == x64_guard

    # Optional customizable choices keep start_selected guarded and rewrite choices['...'] refs.
    arm_sc = choices["shortcuts__arm64"]
    x64_sc = choices["shortcuts__x86_64"]
    assert arm_sc.attrib["visible"] == arm_guard
    assert "selected" not in arm_sc.attrib
    assert arm_sc.attrib["start_selected"] == arm_guard
    assert "choices['run_installation__arm64'].selected" in arm_sc.attrib["enabled"]
    assert arm_guard in arm_sc.attrib["enabled"]

    assert x64_sc.attrib["visible"] == x64_guard
    assert "selected" not in x64_sc.attrib
    assert x64_sc.attrib["start_selected"] == x64_guard
    assert "choices['run_installation__x86_64'].selected" in x64_sc.attrib["enabled"]
    assert x64_guard in x64_sc.attrib["enabled"]


def test_verify_macos_universal_distribution_catches_errors(tmp_path: Path) -> None:
    """Detect missing hostArchitectures, missing component dirs, and PackageInfo mismatches."""
    import xml.etree.ElementTree as ET

    qa = _load_qa_module()
    univ = _load_universal_pkg_module()

    arm64_dir = _make_synthetic_expanded_macos_pkg(tmp_path / "arm64", arch="arm64")
    x86_64_dir = _make_synthetic_expanded_macos_pkg(tmp_path / "x86_64", arch="x86_64")
    merged_dir = tmp_path / "merged"
    univ.merge_expanded_macos_pkgs(arm64_dir, x86_64_dir, merged_dir)

    # 1. Stray duplicate <options hostArchitectures="arm64"/> (matches Constructor quirk)
    dist_path = merged_dir / "Distribution"
    tree = ET.parse(dist_path)
    root = tree.getroot()
    stray_opts = ET.SubElement(root, "options", hostArchitectures="arm64")
    tree.write(dist_path, encoding="utf-8", xml_declaration=True)
    errs = qa.verify_macos_universal_distribution(merged_dir)
    assert any("exactly one <options>" in err for err in errs)
    assert any("x86_64" in err for err in errs)
    root.remove(stray_opts)

    # 2. Missing x86_64 in hostArchitectures
    options_el = root.find("options")
    assert options_el is not None
    options_el.attrib["hostArchitectures"] = "arm64"
    tree.write(dist_path, encoding="utf-8", xml_declaration=True)
    errs = qa.verify_macos_universal_distribution(merged_dir)
    assert any("x86_64" in err for err in errs)

    # Restore hostArchitectures and break PackageInfo identifier
    options_el.attrib["hostArchitectures"] = "arm64,x86_64"
    tree.write(dist_path, encoding="utf-8", xml_declaration=True)
    bad_info = merged_dir / "arm64__shortcuts.pkg" / "PackageInfo"
    info_tree = ET.parse(bad_info)
    info_tree.getroot().attrib["identifier"] = "io.github.andyswings.wrong"
    info_tree.write(bad_info, encoding="utf-8", xml_declaration=True)
    errs = qa.verify_macos_universal_distribution(merged_dir)
    assert any("does not match" in err for err in errs)

    # Delete a referenced component dir
    shutil.rmtree(merged_dir / "x86_64__run_installation.pkg")
    errs = qa.verify_macos_universal_distribution(merged_dir)
    assert any("missing referenced component dir" in err for err in errs)


def test_verify_macos_installer_runs_universal_checks(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """verify_macos_installer invokes universal Distribution checks when name has 'universal'."""
    import xml.etree.ElementTree as ET

    qa = _load_qa_module()
    univ = _load_universal_pkg_module()

    arm64_dir = _make_synthetic_expanded_macos_pkg(tmp_path / "arm64", arch="arm64")
    x86_64_dir = _make_synthetic_expanded_macos_pkg(tmp_path / "x86_64", arch="x86_64")
    good_merged = tmp_path / "good_merged"
    univ.merge_expanded_macos_pkgs(arm64_dir, x86_64_dir, good_merged)

    bad_merged = tmp_path / "bad_merged"
    shutil.copytree(good_merged, bad_merged)
    bad_dist = bad_merged / "Distribution"
    bad_tree = ET.parse(bad_dist)
    opts = bad_tree.getroot().find("options")
    assert opts is not None
    opts.attrib["hostArchitectures"] = "arm64"
    bad_tree.write(bad_dist, encoding="utf-8", xml_declaration=True)

    pkg_path = tmp_path / "EstiSketch-1.3.0-MacOSX-universal.pkg"
    pkg_path.write_bytes(b"x" * 1_200_000)

    monkeypatch.setattr(
        shutil,
        "which",
        lambda name: "/usr/sbin/pkgutil" if name == "pkgutil" else None,
    )

    source_dir = {"current": good_merged}

    def _fake_run_cmd(
        cmd: list[str],
        *,
        cwd: Path = qa.REPO_ROOT,
        env: dict[str, str] | None = None,
    ) -> subprocess.CompletedProcess[str]:
        assert cmd[0] == "pkgutil" and cmd[1] == "--expand"
        shutil.copytree(source_dir["current"], Path(cmd[3]), dirs_exist_ok=True)
        return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

    monkeypatch.setattr(qa, "_run_cmd", _fake_run_cmd)
    assert qa.verify_macos_installer(pkg_path, "1.3.0") == []

    source_dir["current"] = bad_merged
    errs = qa.verify_macos_installer(pkg_path, "1.3.0")
    assert any("x86_64" in err for err in errs)


def test_release_workflow_builds_universal_and_separate_macos_pkgs() -> None:
    """CI workflow must retain arm64/x86_64 .pkg jobs and add universal build + Intel verify."""
    wf_text = (REPO_ROOT / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")
    for token in (
        "build-macos:",
        "os: macos-15",
        "arch: arm64",
        "os: macos-15-intel",
        "arch: x86_64",
        "build-macos-universal:",
        "verify-macos-universal-intel:",
        "packaging/build_macos_universal_pkg.py",
        "macos-installer-universal",
        "--install-test-macos",
    ):
        assert token in wf_text, f"Missing '{token}' in .github/workflows/release.yml"

    release_section = wf_text.split("\n  release:\n", 1)[1]
    for needed in ("build-macos", "build-macos-universal", "verify-macos-universal-intel"):
        assert needed in release_section, f"release job needs missing '{needed}'"
