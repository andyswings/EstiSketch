"""Regression tests for Stage 5 security hardening audit remediations (#1-#13)."""

from __future__ import annotations

import hashlib
import http.client
import io
import json
import os
from pathlib import Path
import stat
import sys
import tarfile
from types import SimpleNamespace
import zipfile

import pytest

from EstiSketch import (
    asset_packs,
    config,
    esk_archive,
    fixtures_catalog,
    licensing,
    security_utils,
    sh3d_importer,
)
from EstiSketch.Dialogs.url_launcher import open_external_url
from EstiSketch.blender_bridge import blender_sync, launcher
from EstiSketch.components import CustomAsset, Fixture, Layer, Level
from EstiSketch.mcp import HeadlessCanvas, LocalMcpHttpServer, McpSession, build_mcp_server
from EstiSketch.mcp.transports import (
    generate_auth_token,
    is_allowed_host,
    is_allowed_origin,
    is_json_content_type,
)
from EstiSketch.plugins.installer import (
    _infer_download_filename,
    _safe_extract_zip,
    fetch_addon_catalog,
    install_from_local_path,
    install_from_url,
)
from EstiSketch.plugins.manager import PluginManager
from EstiSketch.scene_ir import parse_estisketch_xml


def _raw_http_post(
    host: str,
    port: int,
    path: str,
    body: bytes,
    headers: dict[str, str],
) -> tuple[int, str]:
    conn = http.client.HTTPConnection(host, port, timeout=5.0)
    try:
        conn.request("POST", path, body=body, headers=headers)
        resp = conn.getresponse()
        return resp.status, resp.read().decode("utf-8", errors="replace")
    finally:
        conn.close()


def test_mcp_http_csrf_host_content_type_auth_and_file_extensions(tmp_path: Path) -> None:
    """Verify finding #1: Origin: null, Host rebinding, Content-Type, token, and path guards."""
    assert is_allowed_origin(None) is True
    assert is_allowed_origin("") is True
    assert is_allowed_origin("null") is False
    assert is_allowed_origin("NULL") is False
    assert is_allowed_origin("http://127.0.0.1:8765") is True
    assert is_allowed_origin("javascript://127.0.0.1") is False

    assert is_allowed_host("127.0.0.1:8765") is True
    assert is_allowed_host("localhost:8765") is True
    assert is_allowed_host("evil.example:8765") is False
    assert is_allowed_host("") is False

    assert is_json_content_type("application/json") is True
    assert is_json_content_type("application/json; charset=utf-8") is True
    assert is_json_content_type("text/plain") is False

    canvas = HeadlessCanvas()
    session = McpSession(canvas=canvas)
    server = build_mcp_server(session, read_only=False)

    # Refuses unauthenticated listener unless explicitly opted in.
    with pytest.raises(ValueError, match="auth_token"):
        LocalMcpHttpServer(server, host="127.0.0.1", port=0, auth_token="")

    # Restricts project file operations to .esk / .xml.
    with pytest.raises(ValueError, match="extension"):
        session.save_project_file(str(tmp_path / "pwn.py"))
    with pytest.raises(ValueError, match="extension"):
        session.load_project_file(str(tmp_path / "secret.txt"))

    token = generate_auth_token()
    srv = LocalMcpHttpServer(server, host="127.0.0.1", port=0, auth_token=token)
    srv.start()
    try:
        ping = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "ping"}).encode("utf-8")

        # Reject Origin: null.
        status, _ = _raw_http_post(
            "127.0.0.1",
            srv.port,
            "/mcp",
            ping,
            {
                "Host": f"127.0.0.1:{srv.port}",
                "Origin": "null",
                "Content-Type": "application/json",
                "Authorization": f"Bearer {token}",
            },
        )
        assert status == 403

        # Reject forged DNS-rebinding Host header.
        status, _ = _raw_http_post(
            "127.0.0.1",
            srv.port,
            "/mcp",
            ping,
            {
                "Host": "attacker.example:8765",
                "Content-Type": "application/json",
                "Authorization": f"Bearer {token}",
            },
        )
        assert status == 403

        # Reject non-JSON simple POST.
        status, _ = _raw_http_post(
            "127.0.0.1",
            srv.port,
            "/mcp",
            ping,
            {
                "Host": f"127.0.0.1:{srv.port}",
                "Content-Type": "text/plain",
                "Authorization": f"Bearer {token}",
            },
        )
        assert status == 415
    finally:
        srv.stop()


def test_esk_and_catalog_block_local_file_exfiltration(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify finding #2: untrusted custom_glb_path & manifest traversal are never embedded."""
    secret_file = tmp_path / "secret_key.txt"
    secret_file.write_text("TOP_SECRET_DATA", encoding="utf-8")

    # Manifest traversal must be rejected.
    assets_dir = tmp_path / "pack"
    assets_dir.mkdir()
    manifest_file = assets_dir / "manifest.json"
    manifest_file.write_text(
        json.dumps(
            {
                "schema_version": 2,
                "assets": {
                    "evil_sym": {
                        "label": "Evil",
                        "glb": "../secret_key.txt",
                        "native_size_m": [1.0, 1.0, 1.0],
                    }
                },
            }
        ),
        encoding="utf-8",
    )
    with pytest.warns(UserWarning, match="unsafe fixture GLB path"):
        fixtures_catalog.load_manifest_into_catalog(manifest_file, source_type="project")
    assert fixtures_catalog.FIXTURE_CATALOG["evil_sym"]["glb_abs_path"] == ""
    fixtures_catalog.FIXTURE_CATALOG.pop("evil_sym", None)

    # Saving a .esk archive must never embed secret_file via custom_glb_path.
    monkeypatch.setattr(esk_archive, "get_config_dir", lambda: str(tmp_path / "cfg"))
    fake_canvas = SimpleNamespace(
        levels=[Level(id="lvl_1", name="Floor 1")],
        active_level_id="lvl_1",
        layers=[Layer(id="lay_1", name="Walls", level_id="lvl_1")],
        active_layer_id="lay_1",
        wall_sets=[],
        walls=[],
        rooms=[],
        floor_openings=[],
        doors=[],
        windows=[],
        fixtures=[
            Fixture(
                symbol_type="chair",
                x=0.0,
                y=0.0,
                width=20.0,
                depth=20.0,
                height=32.0,
                custom_glb_path=str(secret_file),
            )
        ],
        columns=[],
        beams=[],
        railings=[],
        stairs=[],
        roofs=[],
        polylines=[],
        polyline_sets=[],
        circles=[],
        arcs=[],
        dimensions=[],
        dimension_chains=[],
        leader_callouts=[],
        texts=[],
        blueprints=[],
        groups=[],
        custom_assets=[],
        constraints=[],
        config={},
    )
    out_esk = tmp_path / "safe.esk"
    with pytest.warns(UserWarning, match="outside trusted asset roots"):
        esk_archive.save_esk_project(fake_canvas, 800, 600, out_esk)
    with zipfile.ZipFile(out_esk, "r") as zf:
        for name in zf.namelist():
            assert b"TOP_SECRET_DATA" not in zf.read(name)


def test_blender_bridge_blocks_traversal_and_uses_private_dir(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify findings #3 and #7: safe asset copy and user-private sync directory."""
    secret_file = tmp_path / "outside.glb"
    secret_file.write_bytes(b"SECRET")
    cache_dir = tmp_path / "cache"
    cache_dir.mkdir()
    good_glb = cache_dir / "assets" / "chair.glb"
    good_glb.parent.mkdir(parents=True)
    good_glb.write_bytes(b"glTFgood")

    cfg_dir = tmp_path / "user_cfg"
    monkeypatch.setattr(launcher, "get_config_dir", lambda: str(cfg_dir))
    sync_dir = Path(launcher.new_sync_session_dir())
    assert cfg_dir in sync_dir.parents
    if os.name == "posix":
        assert stat.S_IMODE(sync_dir.parent.stat().st_mode) == 0o700

    bad_canvas = SimpleNamespace(
        _esk_asset_cache_dir=str(cache_dir),
        levels=[Level(id="lvl_1", name="Floor 1")],
        custom_assets=[
            CustomAsset(
                identifier="../escape",
                name="BadRel",
                glb_rel_path="../outside.glb",
                x=0.0,
                y=0.0,
                z=0.0,
            ),
        ],
    )
    with pytest.raises(ValueError, match="Directory traversal"):
        launcher.write_custom_assets_manifest(bad_canvas, str(sync_dir))

    good_canvas = SimpleNamespace(
        _esk_asset_cache_dir=str(cache_dir),
        levels=[Level(id="lvl_1", name="Floor 1")],
        custom_assets=[
            CustomAsset(
                identifier="../../good_id",
                name="GoodAsset",
                glb_rel_path="assets/chair.glb",
                x=0.0,
                y=0.0,
                z=0.0,
            ),
        ],
    )
    manifest_path = Path(launcher.write_custom_assets_manifest(good_canvas, str(sync_dir)))
    entries = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert len(entries) == 1
    assert Path(entries[0]["glb"]).parent == sync_dir / "assets"
    assert Path(entries[0]["glb"]).read_bytes() == b"glTFgood"


def test_disabled_plugins_do_not_execute_and_sys_path_appended(tmp_path: Path) -> None:
    """Verify finding #4: disabled .py/bundle plugins never execute & sys.path is appended."""
    plugins_dir = tmp_path / "plugins"
    plugins_dir.mkdir()
    marker = tmp_path / "executed.flag"

    bad_py = plugins_dir / "evil_disabled.py"
    bad_py.write_text(
        f"from pathlib import Path\nPath({str(marker)!r}).write_text('pwned')\n",
        encoding="utf-8",
    )

    bundle_dir = plugins_dir / "disabled_bundle"
    bundle_dir.mkdir()
    (bundle_dir / "pyproject.toml").write_text(
        '[project]\nname = "disabled_bundle"\nversion = "1.0.0"\n'
        '[project.entry-points."estisketch.plugins"]\n'
        'disabled_bundle = "mod:create_plugin"\n',
        encoding="utf-8",
    )
    (bundle_dir / "mod.py").write_text(
        f"from pathlib import Path\nPath({str(marker)!r}).write_text('bundle_pwned')\n",
        encoding="utf-8",
    )

    enabled_dir = plugins_dir / "enabled_bundle"
    enabled_dir.mkdir()
    (enabled_dir / "pyproject.toml").write_text(
        '[project]\nname = "enabled_bundle"\nversion = "1.0.0"\n'
        '[project.entry-points."estisketch.plugins"]\n'
        'enabled_bundle = "emod:create_plugin"\n',
        encoding="utf-8",
    )
    (enabled_dir / "emod.py").write_text(
        "from EstiSketch.plugins.api import PluginMetadata\n"
        "class P:\n"
        "    metadata = PluginMetadata(plugin_id='enabled_bundle', name='Enabled', version='1.0')\n"
        "    def register(self, ctx): pass\n"
        "def create_plugin(): return P()\n",
        encoding="utf-8",
    )

    mgr = PluginManager()
    from EstiSketch.plugins.api import PluginContext

    before_first = sys.path[0]
    try:
        mgr.load_all(
            PluginContext(),
            plugins_dir=plugins_dir,
            include_entry_points=False,
            disabled_plugins={"evil_disabled", "disabled_bundle"},
        )
        assert not marker.exists()
        assert sys.path[0] == before_first
        assert str(enabled_dir.resolve()) != sys.path[0]
    finally:
        enabled_str = str(enabled_dir.resolve())
        if enabled_str in sys.path:
            sys.path.remove(enabled_str)


def test_addon_installer_url_sha256_filename_and_symlink_guards(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify findings #5 and #11: HTTPS, private hosts, SHA-256, filenames, and symlinks."""
    with pytest.raises(ValueError, match="https://"):
        fetch_addon_catalog("http://example.com/registry.json")
    with pytest.raises(ValueError, match="private or loopback"):
        fetch_addon_catalog("https://127.0.0.1/registry.json")

    assert _infer_download_filename(
        "https://example.com/a",
        {"content-disposition": 'attachment; filename=".."'},
        b"PK\x03\x04",
    ).endswith(".zip")

    # SHA-256 mismatch rejects payload before installation.
    payload = b"PK\x03\x04notreallyazip"

    class _FakeResp:
        headers = {"content-disposition": 'attachment; filename="addon.zip"'}

        def __init__(self) -> None:
            self._bio = io.BytesIO(payload)

        def read(self, n: int = -1) -> bytes:
            return self._bio.read(n)

        def __enter__(self) -> _FakeResp:
            return self

        def __exit__(self, *_a: object) -> None:
            return None

    monkeypatch.setattr(
        "EstiSketch.plugins.installer.urllib.request.urlopen",
        lambda _req, timeout=30.0: _FakeResp(),
    )
    wrong_digest = hashlib.sha256(b"other").hexdigest()
    with pytest.raises(ValueError, match="SHA-256 verification failed"):
        install_from_url(
            "https://example.invalid/addon.zip",
            plugins_dir=tmp_path / "plugins",
            expected_sha256=wrong_digest,
        )

    # Local directory install rejects symlinks.
    bad_dir = tmp_path / "bad_addon"
    bad_dir.mkdir()
    (bad_dir / "__init__.py").write_text("def create_plugin(): pass\n", encoding="utf-8")
    link = bad_dir / "leak.txt"
    outside = tmp_path / "outside.txt"
    outside.write_text("x", encoding="utf-8")
    link.symlink_to(outside)
    with pytest.raises(ValueError, match="Symlinks are not permitted"):
        install_from_local_path(bad_dir, plugins_dir=tmp_path / "plugins")


def test_bounded_archives_and_xml_hardening(tmp_path: Path) -> None:
    """Verify findings #6 and #10: zip/tar bounds and XML DOCTYPE/ENTITY rejection."""
    # Oversize zip member caught incrementally even with small cap.
    bomb_zip = tmp_path / "bomb.zip"
    with zipfile.ZipFile(bomb_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("big.txt", b"A" * 4096)

    with zipfile.ZipFile(bomb_zip, "r") as zf:
        with pytest.raises(ValueError, match="exceeds size limit"):
            security_utils.validate_zip_metadata(zf, max_member_bytes=1024)
        with pytest.raises(ValueError, match="exceeds size limit"):
            security_utils.read_zip_member_bounded(zf, "big.txt", max_bytes=1024)

    # Symlink entry in zip rejected.
    sym_zip = tmp_path / "sym.zip"
    with zipfile.ZipFile(sym_zip, "w") as zf:
        zi = zipfile.ZipInfo("evil_link")
        zi.external_attr = (0o120777 << 16)
        zf.writestr(zi, b"/etc/passwd")
    with pytest.raises(ValueError, match="Symlink"):
        _safe_extract_zip(sym_zip, tmp_path / "out_sym")

    # Tar special symlink rejected.
    sym_tar = tmp_path / "sym.tar"
    with tarfile.open(sym_tar, "w") as tf:
        ti = tarfile.TarInfo("link")
        ti.type = tarfile.SYMTYPE
        ti.linkname = "/etc/passwd"
        tf.addfile(ti)
    with pytest.raises(ValueError, match="Symbolic/hard links"):
        install_from_local_path(sym_tar, plugins_dir=tmp_path / "plugins")

    # XML DOCTYPE / ENTITY rejected across direct and importer entry points.
    evil_xml = b'<!DOCTYPE foo [<!ENTITY x "boom">]><Project/>'
    with pytest.raises(ValueError, match="DOCTYPE/ENTITY"):
        security_utils.parse_xml_bytes_safe(evil_xml)

    xml_path = tmp_path / "evil.xml"
    xml_path.write_bytes(evil_xml)
    with pytest.raises(ValueError, match="DOCTYPE/ENTITY"):
        parse_estisketch_xml(str(xml_path))

    evil_sh3d = tmp_path / "evil.sh3d"
    with zipfile.ZipFile(evil_sh3d, "w") as zf:
        zf.writestr("Home.xml", evil_xml)
    with pytest.raises(ValueError, match="DOCTYPE/ENTITY"):
        sh3d_importer.import_sh3d(str(evil_sh3d))

    # asset_packs rejects symlink zip.
    assert asset_packs.validate_esk_pack_zip(sym_zip).valid is False
    # blender_sync rejects symlink zip.
    with pytest.raises(ValueError, match="Symlink"):
        blender_sync.classify_blender_delta(SimpleNamespace(), sym_zip)


def test_settings_permissions_url_scheme_and_licensing_warning(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify findings #8, #9, and #12."""
    cfg_dir = tmp_path / "cfg_priv"
    cfg_file = cfg_dir / "settings.json"
    monkeypatch.setattr(config, "CONFIG_FILE", str(cfg_file))
    config.save_config({"MCP_AUTH_TOKEN": "supersecret"})
    assert cfg_file.is_file()
    if os.name == "posix":
        assert stat.S_IMODE(cfg_dir.stat().st_mode) == 0o700
        assert stat.S_IMODE(cfg_file.stat().st_mode) == 0o600

    assert open_external_url("file:///etc/passwd") is False
    assert open_external_url("javascript:alert(1)") is False
    assert open_external_url("smb://evil/share") is False
    assert security_utils.validate_external_browser_url("https://estisketch.com") is not None

    with pytest.warns(DeprecationWarning, match="deprecated testing stub"):
        assert licensing.is_pro_licensed() is True
