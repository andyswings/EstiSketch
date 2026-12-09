import importlib
import json
import os
from types import SimpleNamespace

import pytest


def test_version_import():
    # Ensure the version module can be imported and has the expected attribute
    try:
        version = importlib.import_module("EstiSketch.version")
    except ImportError:
        pytest.fail("version module not found")
    assert hasattr(version, "__version__"), "__version__ attribute missing"
    assert version.__version__ == "1.0.0", "Version string mismatch"


def test_is_pro_licensed_stub():
    import EstiSketch
    from EstiSketch import licensing

    assert EstiSketch.is_pro_licensed() is True
    assert licensing.is_pro_licensed("TEST-KEY") is True


def test_main_import():
    # Import the main module to ensure it loads without syntax errors
    try:
        importlib.import_module("EstiSketch.main")
    except Exception as e:
        pytest.fail(f"Failed to import main: {e}")


def test_config_load_merges_defaults(tmp_path, monkeypatch):
    from EstiSketch import config

    cfg_file = tmp_path / "nested" / "settings.json"
    cfg_file.parent.mkdir(parents=True)
    cfg_file.write_text(json.dumps({"UNITS": "metric", "WINDOW_WIDTH": 1280}), encoding="utf-8")

    monkeypatch.setattr(config, "CONFIG_FILE", str(cfg_file))
    loaded = config.load_config()

    assert loaded["UNITS"] == "metric"
    assert loaded["WINDOW_WIDTH"] == 1280
    assert loaded["AUTO_SAVE_INTERVAL"] == config.DEFAULT_SETTINGS["AUTO_SAVE_INTERVAL"]


def test_config_save_creates_parent_dirs(tmp_path, monkeypatch):
    from EstiSketch import config

    cfg_file = tmp_path / "user_cfg" / "estisketch" / "settings.json"
    monkeypatch.setattr(config, "CONFIG_FILE", str(cfg_file))

    config.save_config({"UNITS": "metric", "DEBUG": True})

    assert cfg_file.exists()
    written = json.loads(cfg_file.read_text(encoding="utf-8"))
    assert written == {"UNITS": "metric", "DEBUG": True}


def test_app_save_settings_uses_user_config_not_package_dir(tmp_path, monkeypatch):
    from EstiSketch import config, main

    cfg_file = tmp_path / "estisketch" / "settings.json"
    monkeypatch.setattr(config, "CONFIG_FILE", str(cfg_file))

    pkg_settings = os.path.join(os.path.dirname(main.__file__), "settings.json")
    pkg_before = os.path.getmtime(pkg_settings) if os.path.exists(pkg_settings) else None

    fake_app = SimpleNamespace(
        config=SimpleNamespace(
            WINDOW_WIDTH=1440,
            WINDOW_HEIGHT=900,
            WINDOW_MAXIMIZED=True,
            SIDEBAR_WIDTH=340,
            LAYERS_PROPERTIES_SPLIT=250,
            SHOW_PROPERTIES_PANEL=False,
        )
    )

    main.EstimatorApp._save_settings(fake_app)

    assert cfg_file.exists()
    saved = json.loads(cfg_file.read_text(encoding="utf-8"))
    assert saved["WINDOW_WIDTH"] == 1440
    assert saved["WINDOW_MAXIMIZED"] is True
    assert saved["SIDEBAR_WIDTH"] == 340
    assert saved["SHOW_PROPERTIES_PANEL"] is False
    if pkg_before is not None:
        assert os.path.getmtime(pkg_settings) == pkg_before


def test_main_version_flag(capsys):
    from EstiSketch import main, version

    main.main(["--version"])
    captured = capsys.readouterr()
    assert f"EstiSketch {version.__version__}" in captured.out


def test_configure_windows_gtk_runtime(tmp_path, monkeypatch):
    import sys
    import EstiSketch

    lib_bin = tmp_path / "Library" / "bin"
    typelib_dir = tmp_path / "Library" / "lib" / "girepository-1.0"
    share_dir = tmp_path / "Library" / "share"
    for d in (lib_bin, typelib_dir, share_dir):
        d.mkdir(parents=True)

    added_dll_dirs = []

    def fake_add_dll_directory(path):
        added_dll_dirs.append(path)
        return object()

    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(sys, "prefix", str(tmp_path))
    monkeypatch.setattr(os, "add_dll_directory", fake_add_dll_directory, raising=False)
    monkeypatch.setenv("PATH", "/usr/bin")
    monkeypatch.setenv("GI_TYPELIB_PATH", "")
    monkeypatch.delenv("GI_TYPELIB_PATH")
    monkeypatch.setenv("XDG_DATA_DIRS", "")
    monkeypatch.delenv("XDG_DATA_DIRS")
    monkeypatch.setattr(EstiSketch, "_WINDOWS_DLL_DIR_HANDLES", [])

    EstiSketch._configure_windows_gtk_runtime()

    assert added_dll_dirs == [str(lib_bin)]
    assert len(EstiSketch._WINDOWS_DLL_DIR_HANDLES) == 1
    assert os.environ["PATH"].split(os.pathsep)[0] == str(lib_bin)
    assert os.environ["GI_TYPELIB_PATH"].split(os.pathsep)[0] == str(typelib_dir)
    assert os.environ["XDG_DATA_DIRS"].split(os.pathsep)[0] == str(share_dir)
