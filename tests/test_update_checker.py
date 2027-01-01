"""Headless tests for release update checking, UI dialog, and installer upgrade patches."""

from __future__ import annotations

import base64
import json
import os
from pathlib import Path
import subprocess
import sys
import urllib.error
import urllib.request

import gi
import pytest

from EstiSketch import config, pro_license_migration, update_checker, version
from EstiSketch.settings_schema import normalize_settings

_ROOT_DIR = Path(__file__).resolve().parent.parent
_PATCHER_PATH = _ROOT_DIR / "packaging" / "patch_constructor_upgrade.py"
if str(_ROOT_DIR / "packaging") not in sys.path:
    sys.path.insert(0, str(_ROOT_DIR / "packaging"))

import patch_constructor_upgrade as pcu  # noqa: E402


class _FakeHttpResponse:
    def __init__(self, payload_bytes: bytes) -> None:
        self._payload = payload_bytes

    def read(self) -> bytes:
        return self._payload

    def __enter__(self) -> _FakeHttpResponse:
        return self

    def __exit__(self, *_args: object) -> None:
        return None


def test_version_parsing_and_comparison() -> None:
    """Version comparison handles v-prefixes, multi-digit components, and pre-releases."""
    assert update_checker.is_newer_version("1.0.4", "1.0.3") is True
    assert update_checker.is_newer_version("v1.0.10", "1.0.3") is True
    assert update_checker.is_newer_version("1.1.0", "1.0.9") is True
    assert update_checker.is_newer_version("2.0", "1.9.9") is True
    assert update_checker.is_newer_version("1.0.3", "1.0.3") is False
    assert update_checker.is_newer_version("v1.0.2", "1.0.3") is False
    assert update_checker.is_newer_version("1.0.4-beta", "1.0.4") is False
    assert update_checker.is_newer_version("1.0.4", "1.0.4-beta") is True
    assert update_checker.is_newer_version("not-a-version", "1.0.3") is False


def test_parse_github_release_payload_filters_and_sanitizes() -> None:
    """Drafts/prereleases are ignored by default and non-HTTPS URLs fall back cleanly."""
    assert (
        update_checker.parse_github_release_payload({"draft": True, "tag_name": "v2.0.0"})
        is None
    )
    assert (
        update_checker.parse_github_release_payload({"prerelease": True, "tag_name": "v2.0.0rc1"})
        is None
    )

    rel = update_checker.parse_github_release_payload(
        {
            "tag_name": "v1.1.0",
            "name": "EstiSketch 1.1.0",
            "html_url": "http://insecure.example.com/release",
            "body": "## Highlights\n- **Faster** 3D rendering\n- [Notes](https://estisketch.com)",
            "published_at": "2026-12-20T00:00:00Z",
        }
    )
    assert rel is not None
    assert rel.version == "1.1.0"
    assert rel.release_url == version.RELEASES_PAGE_URL
    assert rel.download_url == version.DOWNLOAD_PAGE_URL
    assert "Faster 3D rendering" in rel.summary


def test_check_for_update_mocked_and_offline(monkeypatch: pytest.MonkeyPatch) -> None:
    """check_for_update handles newer releases, current versions, errors, and disable flag."""
    payload_newer = json.dumps(
        {
            "tag_name": "v1.1.0",
            "name": "EstiSketch 1.1.0",
            "html_url": "https://github.com/andyswings/EstiSketch/releases/tag/1.1.0",
            "body": "Bug fixes and new fixtures.",
        }
    ).encode("utf-8")

    res_new = update_checker.check_for_update(
        "1.0.3",
        opener=lambda _req, _t: _FakeHttpResponse(payload_newer),
    )
    assert res_new.error is None
    assert res_new.update_available is True
    assert res_new.latest is not None
    assert res_new.latest.version == "1.1.0"
    assert update_checker.should_notify_update(res_new) is True
    assert update_checker.should_notify_update(res_new, skipped_version="1.1.0") is False
    assert update_checker.should_notify_update(res_new, skipped_version="1.0.4") is True

    res_same = update_checker.check_for_update(
        "1.1.0",
        opener=lambda _req, _t: _FakeHttpResponse(payload_newer),
    )
    assert res_same.update_available is False
    assert update_checker.should_notify_update(res_same) is False

    def _raise_offline(_req: urllib.request.Request, _t: float) -> object:
        raise urllib.error.URLError("offline")

    res_err = update_checker.check_for_update("1.0.3", opener=_raise_offline)
    assert res_err.update_available is False
    assert res_err.error is not None and "offline" in res_err.error

    monkeypatch.setenv("ESTISKETCH_DISABLE_UPDATE_CHECK", "1")
    res_disabled = update_checker.check_for_update("1.0.3")
    assert res_disabled.update_available is False
    assert res_disabled.error is None


def test_update_settings_defaults_and_normalization() -> None:
    """CHECK_FOR_UPDATES and SKIPPED_UPDATE_VERSION survive schema normalization."""
    assert config.DEFAULT_SETTINGS["CHECK_FOR_UPDATES"] is True
    assert config.DEFAULT_SETTINGS["SKIPPED_UPDATE_VERSION"] == ""
    norm = normalize_settings(
        {"CHECK_FOR_UPDATES": False, "SKIPPED_UPDATE_VERSION": "1.2.0"},
        config.DEFAULT_SETTINGS,
    )
    assert norm["CHECK_FOR_UPDATES"] is False
    assert norm["SKIPPED_UPDATE_VERSION"] == "1.2.0"


def test_update_dialogs_gtk_smoke_and_skip_callback() -> None:
    """UpdateNotificationDialog & show_update_status_dialog construct and handle skip cleanly."""
    gi.require_version("Gtk", "4.0")
    from gi.repository import Gtk
    from EstiSketch.Dialogs.update_dialog import (
        UpdateNotificationDialog,
        show_update_status_dialog,
    )

    win = Gtk.Window()
    rel = update_checker.ReleaseInfo(
        version="1.1.0",
        tag_name="1.1.0",
        name="EstiSketch 1.1.0",
        release_url="https://github.com/andyswings/EstiSketch/releases/tag/1.1.0",
        download_url="https://estisketch.com/#download",
        published_at="2026-12-20T00:00:00Z",
        summary="New PBR materials and bug fixes.",
    )
    skipped: list[str] = []
    dlg = UpdateNotificationDialog(
        win,
        "1.0.3",
        rel,
        on_skip_version=lambda ver: skipped.append(ver),
    )
    assert "1.1.0" in (dlg.get_title() or "")
    dlg.skip_btn.emit("clicked")
    assert skipped == ["1.1.0"]

    status_ok = update_checker.UpdateCheckResult("1.0.3", None, False, None)
    status_dlg = show_update_status_dialog(win, status_ok)
    assert "Up to Date" in (status_dlg.get_title() or "")
    status_dlg.close()

    status_err = update_checker.UpdateCheckResult("1.0.3", None, False, "timed out")
    err_dlg = show_update_status_dialog(win, status_err)
    assert "Unavailable" in (err_dlg.get_title() or "")
    err_dlg.close()
    win.close()


def test_patch_nsis_template_supports_inplace_estisketch_upgrade() -> None:
    """Patched NSIS template permits EstiSketch replacement while blocking foreign folders."""
    sample_nsis = """
Function OnDirectoryLeave
    ${If} ${IsNonEmptyDirectory} "$InstDir"
        ${Print} "::error:: Directory '$INSTDIR' is not empty, please choose a different location."
        MessageBox MB_OK|MB_ICONEXCLAMATION \\
            "Directory '$INSTDIR' is not empty" /SD IDOK
        Abort
    ${EndIf}
FunctionEnd

Section "Install"
    ${If} ${Silent}
        call OnDirectoryLeave
    ${EndIf}

    !insertmacro FindWindowsBinaries

    SetOutPath "$INSTDIR"
SectionEnd
""".lstrip()

    patched = pcu.patch_nsis_template_text(sample_nsis)
    assert "Function EstiSketchUninstallPrevious" in patched
    assert "Function _es_preserve_same_major_license" in patched
    assert "Call _es_preserve_same_major_license" in patched
    assert "Call _es_uninstall_reg_hive" in patched
    assert '${FileExists} "$InstDir\\Scripts\\estisketch.exe"' in patched
    assert "Call EstiSketchUninstallPrevious" in patched
    assert "Directory '$INSTDIR' is not empty" in patched

    with pytest.raises(RuntimeError):
        pcu.patch_nsis_template_text("Section \"Install\"\nSectionEnd\n")


def _make_sample_espro_key(*, major_version: int | None, license_id: str = "ESPRO-TEST") -> str:
    payload: dict[str, object] = {
        "license_id": license_id,
        "holder": "Test Architect",
        "tier": "pro",
        "issued_at": "2026-12-01",
    }
    if major_version is not None:
        payload["major_version"] = major_version
    raw_b64 = (
        base64.urlsafe_b64encode(json.dumps(payload).encode("utf-8"))
        .decode("ascii")
        .rstrip("=")
    )
    return f"ESPRO1.{raw_b64}.ZmFrZXNpZ25hdHVyZQ"


def test_pro_license_same_major_migration_and_cross_major_block(tmp_path: Path) -> None:
    """Pro license carries over on same-major upgrades and blocks cross-major transfer."""
    v1_key = _make_sample_espro_key(major_version=1, license_id="LIC-V1")
    unversioned_key = _make_sample_espro_key(major_version=None, license_id="LIC-PERP")

    meta_v1 = pro_license_migration.parse_espro_license_metadata(v1_key)
    assert meta_v1 is not None and meta_v1.major_version == 1
    assert pro_license_migration.parse_espro_license_metadata("INVALID.abc.def") is None
    assert (
        pro_license_migration.parse_espro_license_metadata(
            _make_sample_espro_key(major_version=True)  # type: ignore[arg-type]
        )
        is None
    )

    # 1. Legacy/alternate path migrates cleanly on same major (1.0.3 -> 1.1.0)
    home_a = tmp_path / "home_a"
    cfg_a = tmp_path / "cfg_a"
    target_a = tmp_path / "xdg_a" / "estisketch_pro" / "license.key"
    legacy_a = cfg_a / "license.key"
    legacy_a.parent.mkdir(parents=True, exist_ok=True)
    legacy_a.write_text(v1_key + "\n", encoding="utf-8")

    res_migrated = pro_license_migration.migrate_pro_license_for_version(
        "1.1.0",
        target_path=target_a,
        config_dir=cfg_a,
        home_dir=home_a,
    )
    assert res_migrated.status == "migrated"
    assert target_a.read_text(encoding="utf-8").strip() == v1_key
    backup_v1 = pro_license_migration.backup_pro_license_path(1, cfg_a)
    assert backup_v1.read_text(encoding="utf-8").strip() == v1_key
    assert (
        pro_license_migration.detect_active_pro_license_for_major(
            1, license_path=target_a, config_dir=cfg_a, home_dir=home_a
        )
        is not None
    )

    # 2. Same major with existing target returns already_present
    res_present = pro_license_migration.migrate_pro_license_for_version(
        "1.2.0",
        target_path=target_a,
        config_dir=cfg_a,
        home_dir=home_a,
    )
    assert res_present.status == "already_present"

    # 3. Cross-major upgrade (1.x license when launching 2.0.0) does NOT migrate into 2.0.0 target
    target_v2 = tmp_path / "xdg_v2" / "estisketch_pro" / "license.key"
    res_v2_blocked = pro_license_migration.migrate_pro_license_for_version(
        "2.0.0",
        target_path=target_v2,
        config_dir=cfg_a,
        home_dir=home_a,
    )
    assert res_v2_blocked.status == "skipped_major_mismatch"
    assert not target_v2.exists()

    # 4. Existing target containing v1 key on 2.0.0 launch reports mismatch without deleting it
    res_v2_existing = pro_license_migration.migrate_pro_license_for_version(
        "2.0.0",
        target_path=target_a,
        config_dir=cfg_a,
        home_dir=home_a,
    )
    assert res_v2_existing.status == "skipped_major_mismatch"
    assert (
        pro_license_migration.detect_active_pro_license_for_major(
            2, license_path=target_a, config_dir=cfg_a, home_dir=home_a
        )
        is None
    )

    # 5. Unversioned (None) Pro license migrates cleanly onto any major
    target_perp = tmp_path / "xdg_perp" / "estisketch_pro" / "license.key"
    cfg_perp = tmp_path / "cfg_perp"
    extra_dir = tmp_path / "extra_install"
    extra_dir.mkdir(parents=True)
    (extra_dir / "license.key").write_text(unversioned_key + "\n", encoding="utf-8")
    res_perp = pro_license_migration.migrate_pro_license_for_version(
        "2.0.0",
        target_path=target_perp,
        config_dir=cfg_perp,
        home_dir=tmp_path / "home_perp",
        extra_roots=[extra_dir],
    )
    assert res_perp.status == "migrated"
    assert target_perp.read_text(encoding="utf-8").strip() == unversioned_key


def test_update_guidance_pro_same_vs_new_major_messaging() -> None:
    """Update guidance explains Pro license carry-over on same major vs new major boundary."""
    assert update_checker.is_same_major_version("1.1.0", "1.0.3") is True
    assert update_checker.is_same_major_version("2.0.0", "1.0.3") is False

    same_txt = update_checker.upgrade_guidance_text(
        "windows",
        current_version="1.0.3",
        target_version="1.1.0",
        has_pro_license=True,
    )
    assert "carry over" in same_txt

    major_txt = update_checker.upgrade_guidance_text(
        "windows",
        current_version="1.0.3",
        target_version="2.0.0",
        has_pro_license=True,
    )
    assert "will not automatically transfer" in major_txt


def test_patch_macos_preinstall_replaces_estisketch_only(tmp_path: Path) -> None:
    """Patched macOS preinstall removes prior EstiSketch prefix and aborts on foreign dirs."""
    assert _PATCHER_PATH.is_file()
    raw_preinstall = """#!/bin/bash
set -euo pipefail
PREFIX="$2/estisketch"

if [[ -e "$PREFIX" ]]; then
    echo "CHOSEN_PATH_EXISTS: $PREFIX" >&2
    exit 1
fi
exit 0
"""
    patched = pcu.patch_macos_preinstall_text(raw_preinstall)
    assert 'conda-meta/estisketch-' in patched

    pkg_dir = tmp_path / "expanded_pkg"
    scripts_dir = pkg_dir / "estisketch.pkg" / "Scripts"
    scripts_dir.mkdir(parents=True)
    pre_file = scripts_dir / "preinstall"
    pre_file.write_text(raw_preinstall, encoding="utf-8")

    count = pcu.patch_macos_pkg_dir(pkg_dir)
    assert count == 1
    patched_on_disk = pre_file.read_text(encoding="utf-8")

    # Case A: Clean target (not present yet) -> succeeds
    clean_root = tmp_path / "clean_root"
    clean_root.mkdir()
    script_run = tmp_path / "run_pre.sh"
    script_run.write_text(patched_on_disk, encoding="utf-8")
    proc_clean = subprocess.run(
        ["bash", str(script_run), "pkg", str(clean_root)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc_clean.returncode == 0

    # Case B: Verified existing EstiSketch prefix -> removed & exits 0
    old_root = tmp_path / "old_root"
    es_prefix = old_root / "estisketch"
    (es_prefix / "conda-meta").mkdir(parents=True)
    (es_prefix / "conda-meta" / "estisketch-1.0.3-py_0.json").write_text("{}", encoding="utf-8")
    proc_upgrade = subprocess.run(
        ["bash", str(script_run), "pkg", str(old_root)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc_upgrade.returncode == 0, proc_upgrade.stderr
    assert not es_prefix.exists()

    # Case C: Non-EstiSketch directory at target -> aborted (exit 1) and preserved
    foreign_root = tmp_path / "foreign_root"
    foreign_prefix = foreign_root / "estisketch"
    foreign_prefix.mkdir(parents=True)
    keep_file = foreign_prefix / "important_user_data.txt"
    keep_file.write_text("do not delete", encoding="utf-8")
    proc_foreign = subprocess.run(
        ["bash", str(script_run), "pkg", str(foreign_root)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc_foreign.returncode == 1
    assert keep_file.is_file()

    # Case D: Patched with v1 major copies in-prefix Pro key when upgrading 1.0.3 -> 1.1.0
    v1_key = _make_sample_espro_key(major_version=1, license_id="PKG-V1")
    patched_v1 = pcu.patch_macos_preinstall_text(raw_preinstall, new_major_version=1)
    script_v1 = tmp_path / "run_pre_v1.sh"
    script_v1.write_text(patched_v1, encoding="utf-8")

    pkg_v1_root = tmp_path / "pkg_v1_root"
    es_v1 = pkg_v1_root / "estisketch"
    (es_v1 / "conda-meta").mkdir(parents=True)
    (es_v1 / "conda-meta" / "estisketch-1.0.3-py_0.json").write_text("{}", encoding="utf-8")
    (es_v1 / "estisketch_pro").mkdir()
    (es_v1 / "estisketch_pro" / "license.key").write_text(v1_key + "\n", encoding="utf-8")

    xdg_v1 = tmp_path / "xdg_pkg_v1"
    env_v1 = os.environ.copy()
    env_v1["XDG_CONFIG_HOME"] = str(xdg_v1)
    proc_v1_lic = subprocess.run(
        ["bash", str(script_v1), "pkg", str(pkg_v1_root)],
        env=env_v1,
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc_v1_lic.returncode == 0, proc_v1_lic.stderr
    assert (xdg_v1 / "estisketch_pro" / "license.key").read_text(encoding="utf-8").strip() == v1_key

    # Case E: Patched with v2 major does NOT migrate v1 in-prefix Pro key
    patched_v2 = pcu.patch_macos_preinstall_text(raw_preinstall, new_major_version=2)
    script_v2 = tmp_path / "run_pre_v2.sh"
    script_v2.write_text(patched_v2, encoding="utf-8")

    pkg_v2_root = tmp_path / "pkg_v2_root"
    es_old = pkg_v2_root / "estisketch"
    (es_old / "conda-meta").mkdir(parents=True)
    (es_old / "conda-meta" / "estisketch-1.0.3-py_0.json").write_text("{}", encoding="utf-8")
    (es_old / "estisketch_pro").mkdir()
    (es_old / "estisketch_pro" / "license.key").write_text(v1_key + "\n", encoding="utf-8")

    xdg_v2 = tmp_path / "xdg_pkg_v2"
    env_v2 = os.environ.copy()
    env_v2["XDG_CONFIG_HOME"] = str(xdg_v2)
    proc_v2_lic = subprocess.run(
        ["bash", str(script_v2), "pkg", str(pkg_v2_root)],
        env=env_v2,
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc_v2_lic.returncode == 0, proc_v2_lic.stderr
    assert not (xdg_v2 / "estisketch_pro" / "license.key").exists()


def test_present_child_window_promotes_above_active_modal() -> None:
    """Update and child dialogs promote above visible modal windows to avoid trapped grabs."""
    gi = pytest.importorskip("gi")
    gi.require_version("Gtk", "4.0")
    from gi.repository import Gtk
    from EstiSketch.Dialogs.update_dialog import show_update_status_dialog
    from EstiSketch.Dialogs.window_utils import (
        find_active_modal_window,
        present_child_window,
    )

    app = Gtk.Application(application_id="org.estisketch.test.update.modal")
    main_win = Gtk.Window(title="Main")
    settings_win = Gtk.Window(title="Settings", transient_for=main_win, modal=True)
    app.add_window(main_win)
    app.add_window(settings_win)
    settings_win.set_visible(True)

    try:
        assert find_active_modal_window(main_win) is settings_win
        child = Gtk.Window(title="Child")
        present_child_window(child, main_win)
        assert child.get_modal() is True
        assert child.get_transient_for() is settings_win
        child.close()

        status_ok = update_checker.UpdateCheckResult("1.0.3", None, False, None)
        status_dlg = show_update_status_dialog(main_win, status_ok)
        assert status_dlg.get_modal() is True
        assert status_dlg.get_transient_for() is settings_win
        status_dlg.emit("close-request")
        assert status_dlg.get_modal() is False
        assert status_dlg.get_transient_for() is None
        status_dlg.close()

        settings_win.set_visible(False)
        assert find_active_modal_window(main_win) is None
    finally:
        settings_win.close()
        main_win.close()
