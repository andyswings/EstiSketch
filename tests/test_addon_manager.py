"""Tests for headless add-on installation, catalog parsing, lifecycle, and UI dialog."""

from __future__ import annotations

import io
import json
from pathlib import Path
from types import SimpleNamespace
import warnings
import zipfile

import gi
import pytest

gi.require_version("Gtk", "4.0")
from gi.repository import Gio, GLib, Gtk  # noqa: E402

from EstiSketch import config  # noqa: E402
from EstiSketch.Dialogs.addon_manager_dialog import AddonManagerDialog  # noqa: E402
from EstiSketch.file_menu import create_header_menus, refresh_header_menus  # noqa: E402
from EstiSketch.plugins import (  # noqa: E402
    MenuItemSpec,
    PluginContext,
    PluginManager,
    ToolbarButtonSpec,
)
from EstiSketch.toolbar import create_toolbar  # noqa: E402
from EstiSketch.plugins.installer import (  # noqa: E402
    check_bundle_platform_compatibility,
    check_host_version_compatibility,
    discover_installed_manifests,
    fetch_addon_catalog,
    inspect_addon_directory,
    install_from_local_path,
    install_from_url,
    uninstall_addon,
)
from EstiSketch.plugins.manager import (  # noqa: E402
    PluginLoadError,
    _resolve_error_install_path,
)


def _dummy_context(tmp_path: Path) -> PluginContext:
    return PluginContext(
        app=SimpleNamespace(),
        window=None,
        canvas=SimpleNamespace(),
        config=SimpleNamespace(),
    )


def _write_sample_pyproject_repo(repo_dir: Path, mod_name: str, plugin_id: str) -> None:
    (repo_dir / "src" / mod_name).mkdir(parents=True, exist_ok=True)
    (repo_dir / "pyproject.toml").write_text(
        f"""
[project]
name = "{plugin_id}"
version = "1.2.3"
description = "Sample entry-point addon"

[project.entry-points."estisketch.plugins"]
main_entry = "{mod_name}.plugin:create_plugin"
""".strip(),
        encoding="utf-8",
    )
    (repo_dir / "src" / mod_name / "__init__.py").write_text("", encoding="utf-8")
    (repo_dir / "src" / mod_name / "plugin.py").write_text(
        f"""
from EstiSketch.plugins import MenuItemSpec, PluginMetadata

class SampleAddon:
    metadata = PluginMetadata(
        plugin_id="{plugin_id}",
        name="Sample Addon",
        version="1.2.3",
        description="Sample entry-point addon",
    )
    def register(self, ctx):
        ctx.register_menu_item(
            MenuItemSpec(
                action_name="sample_action",
                label="Sample Action",
                callback=lambda *_a: None,
                section="plugins",
            )
        )

def create_plugin():
    return SampleAddon()
""".strip(),
        encoding="utf-8",
    )


def test_install_pyproject_folder_and_load_via_plugin_manager(tmp_path: Path) -> None:
    """Installing a local pyproject.toml repo copies cleanly and loads into PluginManager."""
    repo_dir = tmp_path / "src_repo"
    _write_sample_pyproject_repo(repo_dir, "sample_pkg_a", "sample.addon_a")
    plugins_dir = tmp_path / "user_plugins"

    res = install_from_local_path(repo_dir, plugins_dir=plugins_dir)
    assert res.success is True
    assert res.install_path is not None and res.install_path.is_dir()

    mgr = PluginManager()
    ctx = _dummy_context(tmp_path)
    loaded = mgr.load_all(ctx, plugins_dir=plugins_dir, include_entry_points=False)

    assert [m.plugin_id for m in loaded] == ["sample.addon_a"]
    assert len(ctx.menu_items) == 1
    assert ctx.menu_items[0].action_name == "sample_action"

    records = mgr.get_records()
    assert len(records) == 1
    assert records[0].enabled is True
    assert records[0].loaded is True
    assert records[0].source == "user"


def test_install_zip_with_wrapper_dir_and_disabled_filter(tmp_path: Path) -> None:
    """Installing a wrapped .zip repo works and respects disabled_plugins filtering."""
    repo_dir = tmp_path / "build_src"
    _write_sample_pyproject_repo(repo_dir, "sample_pkg_zip", "sample.addon_zip")

    zip_path = tmp_path / "addon-main.zip"
    with zipfile.ZipFile(zip_path, "w") as zf:
        for file_path in repo_dir.rglob("*"):
            if file_path.is_file():
                rel = file_path.relative_to(repo_dir)
                zf.write(file_path, arcname=str(Path("addon-main") / rel))

    plugins_dir = tmp_path / "plugins"
    res = install_from_local_path(zip_path, plugins_dir=plugins_dir)
    assert res.success is True
    assert len(discover_installed_manifests(plugins_dir=plugins_dir)) == 1

    mgr = PluginManager()
    ctx = _dummy_context(tmp_path)
    loaded = mgr.load_all(
        ctx,
        plugins_dir=plugins_dir,
        include_entry_points=False,
        disabled_plugins={"sample.addon_zip"},
    )
    assert loaded == []
    records = mgr.get_records()
    assert len(records) == 1
    assert records[0].plugin_id == "sample.addon_zip"
    assert records[0].enabled is False
    assert records[0].loaded is False


def test_install_wheel_and_single_py_module(tmp_path: Path) -> None:
    """Installing a standard .whl bundle and a single .py plugin both load cleanly."""
    plugins_dir = tmp_path / "plugins"

    whl_path = tmp_path / "demo_whl-0.2.0-py3-none-any.whl"
    with zipfile.ZipFile(whl_path, "w") as zf:
        zf.writestr("demo_whl_pkg/__init__.py", "")
        zf.writestr(
            "demo_whl_pkg/plugin.py",
            "from EstiSketch.plugins import PluginMetadata\n"
            "class WhlPlugin:\n"
            "    metadata = PluginMetadata(plugin_id='sample.whl', name='Wheel Plugin', version='0.2.0')\n"
            "    def register(self, ctx):\n"
            "        ctx.register_settings_defaults({'WHL_OK': True})\n"
            "def create_plugin():\n"
            "    return WhlPlugin()\n",
        )
        zf.writestr(
            "demo_whl-0.2.0.dist-info/METADATA",
            "Name: demo-whl\nVersion: 0.2.0\nSummary: Wheel addon\n",
        )
        zf.writestr(
            "demo_whl-0.2.0.dist-info/entry_points.txt",
            "[estisketch.plugins]\ndemo_whl = demo_whl_pkg.plugin:create_plugin\n",
        )

    py_path = tmp_path / "single_mod.py"
    py_path.write_text(
        "from EstiSketch.plugins import PluginMetadata\n"
        "class SinglePlugin:\n"
        "    metadata = PluginMetadata(plugin_id='sample.single', name='Single', version='1.0.0')\n"
        "    def register(self, ctx): pass\n"
        "def create_plugin():\n"
        "    return SinglePlugin()\n",
        encoding="utf-8",
    )

    install_from_local_path(whl_path, plugins_dir=plugins_dir)
    install_from_local_path(py_path, plugins_dir=plugins_dir)

    mgr = PluginManager()
    ctx = _dummy_context(tmp_path)
    loaded = mgr.load_all(ctx, plugins_dir=plugins_dir, include_entry_points=False)
    ids = {m.plugin_id for m in loaded}
    assert ids == {"sample.whl", "sample.single"}
    assert ctx.settings_defaults["WHL_OK"] is True


def test_reject_zip_slip_and_invalid_addon_sources(tmp_path: Path) -> None:
    """Path traversal archives and non-plugin files are rejected cleanly."""
    plugins_dir = tmp_path / "plugins"

    evil_zip = tmp_path / "evil.zip"
    with zipfile.ZipFile(evil_zip, "w") as zf:
        zf.writestr("../escape.py", "print('bad')\n")
    with pytest.raises(ValueError, match="Unsafe archive path"):
        install_from_local_path(evil_zip, plugins_dir=plugins_dir)

    bad_dir = tmp_path / "not_a_plugin"
    bad_dir.mkdir()
    (bad_dir / "README.md").write_text("hello", encoding="utf-8")
    with pytest.raises(ValueError, match="not a valid EstiSketch add-on"):
        install_from_local_path(bad_dir, plugins_dir=plugins_dir)

    bad_py = tmp_path / "random_script.py"
    bad_py.write_text("x = 1\n", encoding="utf-8")
    with pytest.raises(ValueError, match="create_plugin"):
        install_from_local_path(bad_py, plugins_dir=plugins_dir)


def test_catalog_fetch_url_install_and_uninstall_guards(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Remote catalog JSON fetch, URL .zip download install, and safe uninstall work."""
    repo_dir = tmp_path / "remote_repo"
    _write_sample_pyproject_repo(repo_dir, "remote_pkg", "sample.remote")
    zip_buf = io.BytesIO()
    with zipfile.ZipFile(zip_buf, "w") as zf:
        for file_path in repo_dir.rglob("*"):
            if file_path.is_file():
                zf.write(file_path, arcname=str(file_path.relative_to(repo_dir)))
    zip_bytes = zip_buf.getvalue()

    catalog_bytes = json.dumps({
        "addons": [
            {
                "id": "sample.remote",
                "name": "Remote Sample Add-on",
                "version": "2.0.0",
                "description": "Fetched from mocked HTTP registry.",
                "author": "EstiSketch",
                "download_url": "https://example.invalid/addons/remote.zip",
            }
        ]
    }).encode("utf-8")

    class _FakeResp:
        def __init__(self, payload: bytes, headers: dict[str, str] | None = None) -> None:
            self._stream = io.BytesIO(payload)
            self.headers = headers or {}

        def read(self, n: int = -1) -> bytes:
            return self._stream.read(n)

        def __enter__(self) -> _FakeResp:
            return self

        def __exit__(self, *_args: object) -> None:
            return None

    def _fake_urlopen(req, timeout=15.0):
        url = req.full_url if hasattr(req, "full_url") else str(req)
        if url.endswith("registry.json"):
            return _FakeResp(catalog_bytes)
        if url.endswith("remote.zip"):
            return _FakeResp(zip_bytes)
        raise AssertionError(f"Unexpected URL {url}")

    monkeypatch.setattr("EstiSketch.plugins.installer.urllib.request.urlopen", _fake_urlopen)

    with pytest.raises(ValueError, match="https://"):
        fetch_addon_catalog("file:///etc/passwd")
    with pytest.raises(ValueError, match="https://"):
        fetch_addon_catalog("http://example.invalid/registry.json")
    with pytest.raises(ValueError, match="https://"):
        install_from_url("file:///tmp/bad.zip", plugins_dir=tmp_path / "plugins")

    entries = fetch_addon_catalog("https://example.invalid/registry.json")
    assert len(entries) == 1
    assert entries[0].addon_id == "sample.remote"

    plugins_dir = tmp_path / "plugins"
    res = install_from_url(entries[0].download_url, plugins_dir=plugins_dir)
    assert res.success is True
    assert res.install_path is not None and res.install_path.exists()

    # Refuses uninstalling paths outside plugins_dir
    with pytest.raises(ValueError, match="must reside directly inside"):
        uninstall_addon(tmp_path, plugins_dir=plugins_dir)

    uninstall_addon(res.install_path, plugins_dir=plugins_dir)
    assert not res.install_path.exists()


def _extract_menu_actions(model: Gio.MenuModel) -> list[str]:
    actions: list[str] = []
    for idx in range(model.get_n_items()):
        action_var = model.get_item_attribute_value(idx, "action", None)
        if action_var is not None:
            actions.append(action_var.get_string())
        link_iter = model.iterate_item_links(idx)
        while link_iter.next():
            actions.extend(_extract_menu_actions(link_iter.get_value()))
    return actions


def test_file_menu_exposes_addon_manager_and_dialog_constructs(tmp_path: Path) -> None:
    """File menu exposes app.addon_manager and AddonManagerDialog opens cleanly."""
    assert "ADDON_REGISTRY_URL" in config.DEFAULT_SETTINGS
    assert "DISABLED_PLUGINS" in config.DEFAULT_SETTINGS

    if not Gtk.init_check():
        pytest.skip("GTK4 display not available")

    app = Gtk.Application(application_id="com.example.test_addon_mgr")
    menus = create_header_menus(app)
    app_actions = _extract_menu_actions(menus.app_button.get_popover().get_menu_model())
    assert "app.addon_manager" in app_actions
    assert "app.settings" in app_actions
    assert "app.help" in app_actions

    file_actions = _extract_menu_actions(menus.file_button.get_popover().get_menu_model())
    assert "app.import_blueprint" in file_actions
    assert "app.export_glb" in file_actions
    assert "app.open_in_blender" in file_actions
    assert "app.print" in file_actions
    assert "app.addon_manager" not in file_actions

    tools_actions = _extract_menu_actions(menus.tools_button.get_popover().get_menu_model())
    assert "app.layout_checks" in tools_actions
    assert "app.generate_floor_plan" not in tools_actions

    dlg = AddonManagerDialog(
        parent=None,
        plugin_manager=PluginManager(),
        config_ns=SimpleNamespace(
            ADDON_REGISTRY_URL=config.DEFAULT_ADDON_REGISTRY_URL,
            DISABLED_PLUGINS=[],
        ),
        plugins_dir=tmp_path / "plugins",
    )
    dlg.close()


def test_plugin_manager_reload_all_unloads_purges_and_reloads(tmp_path: Path) -> None:
    """reload_all invokes unregister(), respects disabled_plugins, and purges cached modules."""
    plugins_dir = tmp_path / "plugins"
    plugins_dir.mkdir()
    plugin_file = plugins_dir / "hot_mod.py"
    events: list[str] = []

    def _write_plugin(ver: str) -> None:
        plugin_file.write_text(
            "from EstiSketch.plugins import PluginMetadata\n"
            "class HotPlugin:\n"
            f"    metadata = PluginMetadata(plugin_id='sample.hot', name='Hot', version='{ver}')\n"
            "    def __init__(self):\n"
            "        self._log = None\n"
            "    def register(self, ctx):\n"
            "        self._log = ctx.canvas.log\n"
            f"        self._log.append('reg:{ver}')\n"
            "    def unregister(self):\n"
            "        if self._log is not None:\n"
            f"            self._log.append('unreg:{ver}')\n"
            "def create_plugin():\n"
            "    return HotPlugin()\n",
            encoding="utf-8",
        )

    _write_plugin("1.0.0")
    mgr = PluginManager()
    ctx1 = PluginContext(canvas=SimpleNamespace(log=events), config=SimpleNamespace())
    loaded1 = mgr.load_all(ctx1, plugins_dir=plugins_dir, include_entry_points=False)
    assert [(m.plugin_id, m.version) for m in loaded1] == [("sample.hot", "1.0.0")]
    assert events == ["reg:1.0.0"]

    # Disable and reload_all -> unregisters cleanly and loads nothing
    ctx2 = PluginContext(canvas=SimpleNamespace(log=events), config=SimpleNamespace())
    loaded2 = mgr.reload_all(
        ctx2,
        plugins_dir=plugins_dir,
        include_entry_points=False,
        disabled_plugins={"sample.hot"},
    )
    assert loaded2 == []
    assert events == ["reg:1.0.0", "unreg:1.0.0"]

    # Upgrade on disk, re-enable, and reload_all -> loads new 2.0.0 code cleanly
    _write_plugin("2.0.0")
    ctx3 = PluginContext(canvas=SimpleNamespace(log=events), config=SimpleNamespace())
    loaded3 = mgr.reload_all(
        ctx3,
        plugins_dir=plugins_dir,
        include_entry_points=False,
        disabled_plugins=set(),
    )
    assert [(m.plugin_id, m.version) for m in loaded3] == [("sample.hot", "2.0.0")]
    assert events == ["reg:1.0.0", "unreg:1.0.0", "reg:2.0.0"]


def test_live_menu_toolbar_and_dialog_hot_reload(tmp_path: Path, monkeypatch) -> None:
    """Menu popover, toolbar buttons, and AddonManagerDialog reload plugins in place."""
    if not Gtk.init_check():
        pytest.skip("GTK4 display not available")

    app = Gtk.Application(application_id="com.example.test_hot_reload_ui")
    menus = create_header_menus(app)
    initial_tools = _extract_menu_actions(menus.tools_button.get_popover().get_menu_model())
    assert "app.live_plug_act" not in initial_tools

    refresh_header_menus(
        menus,
        plugin_items=[
            MenuItemSpec(
                action_name="live_plug_act",
                label="Live Plug Action",
                callback=lambda *_a: None,
                section="plugins",
            ),
            MenuItemSpec(
                action_name="live_export_act",
                label="Live Export Action",
                callback=lambda *_a: None,
                section="export",
            ),
        ],
    )
    updated_tools = _extract_menu_actions(menus.tools_button.get_popover().get_menu_model())
    updated_file = _extract_menu_actions(menus.file_button.get_popover().get_menu_model())
    assert "app.live_plug_act" in updated_tools
    assert "app.live_export_act" in updated_file

    refresh_header_menus(menus, plugin_items=[])
    cleared_tools = _extract_menu_actions(menus.tools_button.get_popover().get_menu_model())
    cleared_file = _extract_menu_actions(menus.file_button.get_popover().get_menu_model())
    assert "app.live_plug_act" not in cleared_tools
    assert "app.live_export_act" not in cleared_file

    cfg_ns = SimpleNamespace(**config.DEFAULT_SETTINGS)
    canvas_stub = SimpleNamespace(snap_manager=SimpleNamespace(snap_enabled=True))
    _tb, tool_buttons, _extra, toolset_info = create_toolbar(cfg_ns, {}, canvas_stub)
    assert "live_plug_btn" not in tool_buttons

    toolset_info["refresh_plugin_buttons"]([
        ToolbarButtonSpec(
            button_id="live_plug_btn",
            label="LiveBtn",
            tooltip="Live plugin button",
            callback=lambda _b: None,
        )
    ])
    assert "live_plug_btn" in tool_buttons

    toolset_info["refresh_plugin_buttons"]([])
    assert "live_plug_btn" not in tool_buttons

    monkeypatch.setattr("EstiSketch.Dialogs.addon_manager_dialog.app_config.load_config", dict)
    monkeypatch.setattr(
        "EstiSketch.Dialogs.addon_manager_dialog.app_config.save_config",
        lambda _d: None,
    )
    reload_calls: list[str] = []
    website_calls: list[str] = []
    dlg = AddonManagerDialog(
        parent=None,
        plugin_manager=PluginManager(),
        config_ns=SimpleNamespace(
            ADDON_REGISTRY_URL=config.DEFAULT_ADDON_REGISTRY_URL,
            DISABLED_PLUGINS=[],
        ),
        plugins_dir=tmp_path / "plugins",
        on_plugins_changed=lambda: reload_calls.append("reloaded"),
        on_open_website=lambda: website_calls.append("opened"),
    )
    try:
        dlg._website_btn.emit("clicked")  # noqa: SLF001
        assert website_calls == ["opened"]
        dlg._on_toggle_addon("sample.hot", False)
        assert reload_calls == ["reloaded"]
        assert not dlg._banner.get_visible()
        assert "no restart required" in dlg._status_bar.get_text()
    finally:
        dlg.close()


def test_uninstall_addon_unlinks_symlink_preserving_target(tmp_path: Path) -> None:
    """uninstall_addon unlinks a symlink inside plugins_dir without deleting its target."""
    plugins_dir = tmp_path / "plugins"
    plugins_dir.mkdir()

    external_repo = tmp_path / "external_repo" / "src" / "demo_pkg"
    external_repo.mkdir(parents=True)
    marker = external_repo / "plugin.py"
    marker.write_text("# external plugin\n", encoding="utf-8")

    symlink_path = plugins_dir / "demo_pkg"
    symlink_path.symlink_to(external_repo, target_is_directory=True)

    uninstall_addon(symlink_path, plugins_dir=plugins_dir)
    assert not symlink_path.exists()
    assert not symlink_path.is_symlink()
    assert marker.is_file()

    outside_symlink = tmp_path / "outside_link"
    outside_symlink.symlink_to(external_repo, target_is_directory=True)
    with pytest.raises(ValueError, match="must reside directly inside"):
        uninstall_addon(outside_symlink, plugins_dir=plugins_dir)
    assert outside_symlink.is_symlink()


def test_addon_manager_non_modal_close_and_deferred_file_install(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """AddonManagerDialog stays non-modal, clears transient_for on close, and defers installs."""
    if not Gtk.init_check():
        pytest.skip("GTK4 display not available")

    parent_win = Gtk.Window(title="Host")
    dlg = AddonManagerDialog(
        parent=parent_win,
        plugin_manager=PluginManager(),
        config_ns=SimpleNamespace(
            ADDON_REGISTRY_URL=config.DEFAULT_ADDON_REGISTRY_URL,
            DISABLED_PLUGINS=[],
        ),
        plugins_dir=tmp_path / "plugins",
    )
    try:
        assert dlg.get_modal() is False
        assert dlg.get_transient_for() is parent_win

        installed_paths: list[Path] = []
        monkeypatch.setattr(
            dlg,
            "_install_local_and_refresh",
            lambda src: installed_paths.append(src),
        )

        class _FakeFile:
            def __init__(self, path: str) -> None:
                self._path = path

            def get_path(self) -> str:
                return self._path

        class _FakeDialog:
            def __init__(self, path: str) -> None:
                self._file = _FakeFile(path)

            def open_finish(self, _res: object) -> _FakeFile:
                return self._file

            def select_folder_finish(self, _res: object) -> _FakeFile:
                return self._file

        sample_zip = tmp_path / "pro_addon.zip"
        sample_folder = tmp_path / "pro_folder"
        dlg._on_file_selected(_FakeDialog(str(sample_zip)), None)  # type: ignore[arg-type]
        dlg._on_folder_selected(_FakeDialog(str(sample_folder)), None)  # type: ignore[arg-type]
        assert installed_paths == []

        ctx = GLib.MainContext.default()
        for _ in range(10):
            while ctx.pending():
                ctx.iteration(False)
        assert installed_paths == [sample_zip, sample_folder]

        dlg.emit("close-request")
        assert dlg.get_modal() is False
        assert dlg.get_transient_for() is None
    finally:
        dlg.destroy()
        parent_win.destroy()


def test_windows_error_path_resolution_and_manifest_metadata_preserved(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Windows drive-letter colons never drop plugin load errors or fall back to Pending."""
    win_dir = r"C:\Users\demo\AppData\Roaming\EstiSketch\plugins\estisketch-pro"
    existing = {win_dir}
    monkeypatch.setattr(Path, "exists", lambda self: str(self) in existing)

    err_plain = PluginLoadError(source=win_dir, error="boom")
    assert _resolve_error_install_path(err_plain) == Path(win_dir)

    err_suffixed = PluginLoadError(
        source=f"{win_dir}:estisketch_pro.material_estimator",
        error="boom",
    )
    assert _resolve_error_install_path(err_suffixed) == Path(win_dir)

    err_missing = PluginLoadError(source=r"C:\missing\path", error="boom")
    assert _resolve_error_install_path(err_missing) is None

    monkeypatch.undo()

    plugins_dir = tmp_path / "plugins"
    bundle_dir = plugins_dir / "estisketch-pro"
    (bundle_dir / "src").mkdir(parents=True)
    (bundle_dir / "addon_manifest.json").write_text(
        json.dumps(
            {
                "addon_id": "estisketch-pro",
                "name": "estisketch-pro",
                "version": "0.1.0",
                "description": "Commercial Material Estimator plugin for EstiSketch",
                "entry_points": {
                    "material_estimator": "missing_native_mod:create_plugin",
                },
                "python_paths": ["src"],
                "source": "user",
            }
        ),
        encoding="utf-8",
    )

    mgr = PluginManager()
    ctx = _dummy_context(tmp_path)
    with warnings.catch_warnings(record=True):
        warnings.simplefilter("always")
        loaded = mgr.load_all(ctx, plugins_dir=plugins_dir, include_entry_points=False)

    assert loaded == []
    records = mgr.get_records()
    assert len(records) == 1
    rec = records[0]
    assert rec.plugin_id == "estisketch-pro"
    assert rec.name == "estisketch-pro"
    assert rec.version == "0.1.0"
    assert rec.description == "Commercial Material Estimator plugin for EstiSketch"
    assert rec.loaded is False
    assert rec.error and "missing_native_mod" in rec.error

    if Gtk.init_check():
        dlg = AddonManagerDialog(
            parent=None,
            plugin_manager=mgr,
            config_ns=SimpleNamespace(
                ADDON_REGISTRY_URL=config.DEFAULT_ADDON_REGISTRY_URL,
                DISABLED_PLUGINS=[],
            ),
            plugins_dir=plugins_dir,
        )
        try:
            rows = dlg._collect_display_rows()  # noqa: SLF001
            assert len(rows) == 1
            assert rows[0].status_label == "Error"
            assert rows[0].error == rec.error
        finally:
            dlg.close()


def _write_sealed_native_bundle(
    bundle_dir: Path,
    *,
    include_linux: bool = False,
    include_windows: bool = False,
) -> None:
    src_dir = bundle_dir / "src"
    src_dir.mkdir(parents=True, exist_ok=True)
    (bundle_dir / "addon_manifest.json").write_text(
        json.dumps(
            {
                "addon_id": "estisketch-pro",
                "name": "estisketch-pro",
                "version": "0.1.0",
                "description": "Commercial Material Estimator plugin for EstiSketch",
                "entry_points": {
                    "material_estimator": "_native_pro:create_plugin",
                },
                "python_paths": ["src"],
                "source": "user",
            }
        ),
        encoding="utf-8",
    )
    if include_linux:
        (src_dir / "_native_pro.abi3.so").write_bytes(b"\x7fELF" + b"\x00" * 16)
    if include_windows:
        (src_dir / "_native_pro.pyd").write_bytes(b"MZ" + b"\x00" * 16)


def test_sealed_native_bundle_platform_compatibility_and_install_guard(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Native-only bundles validate OS compatibility during install and discovery."""
    linux_only = tmp_path / "linux_only"
    _write_sealed_native_bundle(linux_only, include_linux=True)
    linux_manifest = inspect_addon_directory(linux_only)

    assert check_bundle_platform_compatibility(linux_only, linux_manifest, platform="linux") is None
    win_err = check_bundle_platform_compatibility(linux_only, linux_manifest, platform="win32")
    assert win_err is not None
    assert "Linux" in win_err and "Windows" in win_err

    universal = tmp_path / "universal"
    _write_sealed_native_bundle(universal, include_linux=True, include_windows=True)
    univ_manifest = inspect_addon_directory(universal)
    assert check_bundle_platform_compatibility(universal, univ_manifest, platform="linux") is None
    assert check_bundle_platform_compatibility(universal, univ_manifest, platform="win32") is None
    mac_err = check_bundle_platform_compatibility(universal, univ_manifest, platform="darwin")
    assert mac_err is not None and "macOS" in mac_err

    linux_zip = tmp_path / "pro-linux.zip"
    with zipfile.ZipFile(linux_zip, "w") as zf:
        for file_path in linux_only.rglob("*"):
            if file_path.is_file():
                zf.write(file_path, arcname=str(file_path.relative_to(linux_only)))

    win_only = tmp_path / "win_only"
    _write_sealed_native_bundle(win_only, include_windows=True)
    win_zip = tmp_path / "pro-win.zip"
    with zipfile.ZipFile(win_zip, "w") as zf:
        for file_path in win_only.rglob("*"):
            if file_path.is_file():
                zf.write(file_path, arcname=str(file_path.relative_to(win_only)))

    plugins_dir = tmp_path / "plugins"
    monkeypatch.setattr("EstiSketch.plugins.installer.sys.platform", "win32")
    with pytest.raises(ValueError, match="Windows"):
        install_from_local_path(linux_zip, plugins_dir=plugins_dir)

    monkeypatch.setattr("EstiSketch.plugins.installer.sys.platform", "linux")
    with pytest.raises(ValueError, match="Linux"):
        install_from_local_path(win_zip, plugins_dir=plugins_dir)

    # An already-installed wrong-platform bundle surfaces a clear Error in PluginManager.
    preinstalled = plugins_dir / "estisketch-pro"
    _write_sealed_native_bundle(preinstalled, include_windows=True)
    mgr = PluginManager()
    ctx = _dummy_context(tmp_path)
    with warnings.catch_warnings(record=True):
        warnings.simplefilter("always")
        loaded = mgr.load_all(ctx, plugins_dir=plugins_dir, include_entry_points=False)
    assert loaded == []
    records = mgr.get_records()
    assert len(records) == 1
    assert records[0].loaded is False
    assert records[0].error is not None and "Windows" in records[0].error


def test_addon_manager_live_reload_surfaces_plugin_load_errors(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """_apply_live_reload displays PluginManager load errors instead of success text."""
    if not Gtk.init_check():
        pytest.skip("GTK4 display not available")

    monkeypatch.setattr("EstiSketch.Dialogs.addon_manager_dialog.app_config.load_config", dict)
    monkeypatch.setattr(
        "EstiSketch.Dialogs.addon_manager_dialog.app_config.save_config",
        lambda _d: None,
    )

    mgr = PluginManager()

    def _reload_with_error() -> None:
        mgr.load_errors.clear()
        mgr.load_errors.append(
            PluginLoadError(
                source=str(tmp_path / "plugins" / "broken"),
                error="Add-on 'estisketch-pro' only includes native binaries for Linux",
                install_path=tmp_path / "plugins" / "broken",
            )
        )

    dlg = AddonManagerDialog(
        parent=None,
        plugin_manager=mgr,
        config_ns=SimpleNamespace(
            ADDON_REGISTRY_URL=config.DEFAULT_ADDON_REGISTRY_URL,
            DISABLED_PLUGINS=[],
        ),
        plugins_dir=tmp_path / "plugins",
        on_plugins_changed=_reload_with_error,
    )
    try:
        dlg._apply_live_reload("Installed 'estisketch-pro'.")  # noqa: SLF001
        status_text = dlg._status_bar.get_text()  # noqa: SLF001
        assert "no restart required" not in status_text
        assert "Failed to load add-on:" in status_text
        assert "native binaries for Linux" in status_text
        assert dlg._status_bar.has_css_class("error")  # noqa: SLF001
    finally:
        dlg.close()


def test_check_host_version_compatibility() -> None:
    """Host version check returns normalized version only when host is strictly older."""
    assert check_host_version_compatibility("", host_version="1.2.0") is None
    assert check_host_version_compatibility("1.2.0", host_version="1.2.0") is None
    assert check_host_version_compatibility("v1.2.0", host_version="1.3.0") is None
    assert check_host_version_compatibility("v1.3.0", host_version="1.2.0") == "1.3.0"
    assert check_host_version_compatibility("2.0.0", host_version="1.9.9") == "2.0.0"
    assert check_host_version_compatibility("invalid", host_version="1.2.0") is None
    assert check_host_version_compatibility("9.9.0", host_version="") is None


def test_install_preserves_min_estisketch_version(tmp_path: Path) -> None:
    """inspect_addon_directory and install_from_local_path preserve min_estisketch_version."""
    repo_dir = tmp_path / "repo_min_host"
    _write_sample_pyproject_repo(repo_dir, "sample_min_host", "sample.min_host")
    pyproject = repo_dir / "pyproject.toml"
    extra = '\n\n[tool.estisketch]\nmin_estisketch_version = "9.9.0"\n'
    pyproject.write_text(pyproject.read_text(encoding="utf-8") + extra, encoding="utf-8")
    inspected = inspect_addon_directory(repo_dir)
    assert inspected.min_estisketch_version == "9.9.0"

    plugins_dir = tmp_path / "plugins"
    res = install_from_local_path(repo_dir, plugins_dir=plugins_dir)
    assert res.success is True
    assert res.install_path is not None

    manifest_data = json.loads(
        (res.install_path / "addon_manifest.json").read_text(encoding="utf-8")
    )
    assert manifest_data["min_estisketch_version"] == "9.9.0"
    assert inspect_addon_directory(res.install_path).min_estisketch_version == "9.9.0"


def test_plugin_manager_skips_import_when_host_too_old(tmp_path: Path) -> None:
    """PluginManager records Update Required without importing code or logging an error."""
    plugins_dir = tmp_path / "plugins"
    bundle_dir = plugins_dir / "future-addon"
    src_dir = bundle_dir / "src"
    src_dir.mkdir(parents=True)
    (bundle_dir / "addon_manifest.json").write_text(
        json.dumps({
            "addon_id": "future-addon",
            "name": "Future Add-on",
            "version": "2.0.0",
            "description": "Requires a newer EstiSketch",
            "entry_points": {"main": "future_addon_boom:create_plugin"},
            "python_paths": ["src"],
            "source": "user",
            "min_estisketch_version": "9.9.0",
        }),
        encoding="utf-8",
    )
    (src_dir / "future_addon_boom.py").write_text(
        'raise AssertionError("must not import")\n',
        encoding="utf-8",
    )

    mgr = PluginManager()
    ctx = _dummy_context(tmp_path)
    loaded = mgr.load_all(ctx, plugins_dir=plugins_dir, include_entry_points=False)

    assert loaded == []
    assert mgr.load_errors == []
    assert len(mgr.host_upgrade_required) == 1
    rec = mgr.host_upgrade_required[0]
    assert rec.plugin_id == "future-addon"
    assert rec.loaded is False
    assert rec.error is None
    assert rec.requires_host_version == "9.9.0"


def test_plugin_manager_gates_metadata_min_estisketch_version(tmp_path: Path) -> None:
    """Plugins declaring PluginMetadata.min_estisketch_version above host skip register()."""
    from EstiSketch.plugins.api import PluginMetadata

    called: list[str] = []

    class _FuturePlugin:
        metadata = PluginMetadata(
            plugin_id="test.future_meta",
            name="Future Meta Plugin",
            version="1.0.0",
            min_estisketch_version="9.9.0",
        )

        def register(self, _ctx: PluginContext) -> None:
            called.append("registered")

    mgr = PluginManager()
    ctx = _dummy_context(tmp_path)
    mgr.discover_entry_points = lambda *_a, **_kw: [("entry_point:future", _FuturePlugin())]  # type: ignore[method-assign]
    loaded = mgr.load_all(ctx, plugins_dir=tmp_path / "empty", include_user_dir=False)

    assert called == []
    assert loaded == []
    assert mgr.load_errors == []
    assert len(mgr.host_upgrade_required) == 1
    rec = mgr.host_upgrade_required[0]
    assert rec.plugin_id == "test.future_meta"
    assert rec.error is None
    assert rec.requires_host_version == "9.9.0"


def test_addon_manager_dialog_shows_update_required_not_error(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """AddonManagerDialog displays Update Required with calm non-error status text."""
    if not Gtk.init_check():
        pytest.skip("GTK4 display not available")

    monkeypatch.setattr("EstiSketch.Dialogs.addon_manager_dialog.app_config.load_config", dict)
    monkeypatch.setattr(
        "EstiSketch.Dialogs.addon_manager_dialog.app_config.save_config",
        lambda _d: None,
    )

    plugins_dir = tmp_path / "plugins"
    bundle_dir = plugins_dir / "future-addon"
    bundle_dir.mkdir(parents=True)
    (bundle_dir / "addon_manifest.json").write_text(
        json.dumps({
            "addon_id": "future-addon",
            "name": "Future Add-on",
            "version": "2.0.0",
            "description": "Requires a newer host",
            "entry_points": {"main": "future_addon_never:create_plugin"},
            "python_paths": ["src"],
            "source": "user",
            "min_estisketch_version": "9.9.0",
        }),
        encoding="utf-8",
    )

    mgr = PluginManager()
    ctx = _dummy_context(tmp_path)
    mgr.load_all(ctx, plugins_dir=plugins_dir, include_entry_points=False)

    dlg = AddonManagerDialog(
        parent=None,
        plugin_manager=mgr,
        config_ns=SimpleNamespace(
            ADDON_REGISTRY_URL=config.DEFAULT_ADDON_REGISTRY_URL,
            DISABLED_PLUGINS=[],
        ),
        plugins_dir=plugins_dir,
        on_plugins_changed=lambda: mgr.reload_all(
            ctx, plugins_dir=plugins_dir, include_entry_points=False
        ),
    )
    try:
        rows = dlg._collect_display_rows()  # noqa: SLF001
        assert len(rows) == 1
        assert rows[0].status_label == "Update Required"
        assert rows[0].error is None
        assert rows[0].requires_host_version == "9.9.0"

        dlg._apply_live_reload("Installed 'future-addon'.")  # noqa: SLF001
        status_text = dlg._status_bar.get_text()  # noqa: SLF001
        assert "Update EstiSketch to v9.9.0" in status_text
        assert "Future Add-on" in status_text
        assert not dlg._status_bar.has_css_class("error")  # noqa: SLF001
    finally:
        dlg.close()
