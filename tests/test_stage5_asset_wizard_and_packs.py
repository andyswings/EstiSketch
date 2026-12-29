"""Headless and GTK4 tests for Stage 5 3D Asset Library Phases A4–A5."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
import zipfile

import pytest

from EstiSketch import config, native_3d
from EstiSketch.asset_packs import (
    CANONICAL_MATERIAL_SLOTS,
    build_esk_pack_zip,
    discover_installed_packs,
    install_esk_pack,
    set_pack_enabled,
    uninstall_esk_pack,
    validate_esk_pack_zip,
)
from EstiSketch.components import Fixture, Layer, Level
from EstiSketch.esk_archive import open_esk_project, save_esk_project
from EstiSketch.fixtures_catalog import (
    FIXTURE_CATALOG,
    import_user_fixture_asset,
    reload_fixture_catalog,
)
from EstiSketch.ui.command_registry import build_command_catalog


def _write_subdivided_obj(path: Path, grid_n: int = 12) -> Path:
    """Create a tilted subdivided Wavefront OBJ mesh with two material slots."""
    lines = ["mtllib sample.mtl", "o TestWave"]
    for iy in range(grid_n + 1):
        for ix in range(grid_n + 1):
            x = (ix / grid_n) - 0.5
            y = (iy / grid_n) * 0.6
            z = ((ix / grid_n) * 0.8) if iy % 2 == 0 else ((ix / grid_n) * 0.4)
            lines.append(f"v {x:.4f} {z:.4f} {y:.4f}")
    stride = grid_n + 1
    lines.append("usemtl OldWood")
    for iy in range(grid_n):
        for ix in range(grid_n):
            a = iy * stride + ix + 1
            b = a + 1
            c = a + stride
            d = c + 1
            if iy == grid_n // 2 and ix == 0:
                lines.append("usemtl OldTrim")
            lines.append(f"f {a} {b} {d}")
            lines.append(f"f {a} {d} {c}")
    mtl = (
        "newmtl OldWood\nKd 0.6 0.4 0.2\n"
        "newmtl OldTrim\nKd 0.2 0.2 0.2\n"
    )
    (path.parent / "sample.mtl").write_text(mtl, encoding="utf-8")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def _make_sample_glb(tmp_path: Path, name: str = "cube.glb") -> bytes:
    obj = _write_subdivided_obj(tmp_path / f"{name}.obj", grid_n=4)
    glb = tmp_path / name
    native_3d.import_3d_asset_to_glb(obj, glb)
    return glb.read_bytes()


def _make_minimal_canvas(tmp_path: Path) -> SimpleNamespace:
    return SimpleNamespace(
        wall_sets=[],
        walls=[],
        rooms=[],
        floor_openings=[],
        fixtures=[],
        columns=[],
        column_constraints=[],
        parametric_constraints=[],
        beams=[],
        railings=[],
        polylines=[],
        polyline_sets=[],
        doors=[],
        windows=[],
        texts=[],
        dimensions=[],
        dimension_chains=[],
        leader_callouts=[],
        circles=[],
        arcs=[],
        roofs=[],
        stairs=[],
        blueprints=[],
        groups=[],
        building_units=[],
        custom_assets=[],
        overrides_3d={},
        views_3d={},
        blender_sync_state={},
        takeoff_state={},
        plugin_extensions={},
        plugin_xml_extensions={},
        north_angle=0.0,
        layers=[Layer(id="layer_0", name="Layer 0")],
        active_layer_id="layer_0",
        levels=[Level(id="level_1", name="Level 1")],
        active_level_id="level_1",
        existing_ids=[],
        _esk_asset_cache_dir=str(tmp_path / "esk_cache"),
        config=config,
    )


@pytest.fixture(autouse=True)
def _restore_catalog():
    yield
    reload_fixture_catalog()


def test_rust_import_options_rotate_simplify_detail_and_slot_map(tmp_path: Path) -> None:
    if not native_3d.is_native_3d_available():
        pytest.skip("Native 3D extension unavailable")

    obj = _write_subdivided_obj(tmp_path / "wave.obj", grid_n=12)
    base = native_3d.inspect_3d_asset_with_options(obj, crease_detail=1.0)
    assert base.triangle_count == 288
    assert len(base.symbol_2d_creases) > 0

    no_crease = native_3d.inspect_3d_asset_with_options(obj, crease_detail=0.0)
    assert no_crease.symbol_2d_creases == []

    rot_only = native_3d.inspect_3d_asset_with_options(
        obj, rotate_x_deg=90.0, rotate_y_deg=0.0, rotate_z_deg=0.0
    )
    # 90° X rotation swaps depth (Y) and height (Z) exactly
    assert rot_only.size_m[1] == pytest.approx(base.size_m[2], abs=1e-3)
    assert rot_only.size_m[2] == pytest.approx(base.size_m[1], abs=1e-3)

    glb_out = tmp_path / "wave_opt.glb"
    opt_info = native_3d.import_3d_asset_with_options(
        obj,
        glb_out,
        rotate_x_deg=90.0,
        rotate_y_deg=0.0,
        rotate_z_deg=0.0,
        max_triangles=120,
        crease_detail=0.5,
        material_slot_map={"OldWood": "PrimaryWood", "OldTrim": "MatteBlack"},
    )
    assert glb_out.is_file()
    assert opt_info.triangle_count < base.triangle_count
    assert opt_info.triangle_count <= 120
    assert opt_info.size_m[1] == pytest.approx(base.size_m[2], abs=0.12)
    assert opt_info.size_m[2] == pytest.approx(base.size_m[1], abs=0.12)
    slot_names = {s.name for s in opt_info.material_slots}
    assert "PrimaryWood" in slot_names
    assert "MatteBlack" in slot_names
    assert len(CANONICAL_MATERIAL_SLOTS) == 17


def test_esk_pack_validation_rules(tmp_path: Path) -> None:
    if not native_3d.is_native_3d_available():
        pytest.skip("Native 3D extension unavailable")
    glb_bytes = _make_sample_glb(tmp_path)

    valid_pack = tmp_path / "modern_v1.esk-pack"
    build_esk_pack_zip(
        valid_pack,
        {
            "id": "modern_test",
            "name": "Modern Test Pack",
            "version": "1.0.0",
            "author": "EstiSketch QA",
            "license": "CC0-1.0",
        },
        {
            "schema_version": 2,
            "assets": {
                "pack_chair_test": {
                    "label": "Pack Chair",
                    "category": "living_furniture",
                    "generator": "glb",
                    "glb": "models/pack_chair.glb",
                    "license": "CC0-1.0",
                    "native_size_m": [0.6, 0.6, 0.8],
                    "symbol_2d": {"mode": "polylines", "outer": [], "creases": []},
                }
            },
        },
        {"models/pack_chair.glb": glb_bytes},
        "# Licenses\nAll assets CC0-1.0.",
    )
    res = validate_esk_pack_zip(valid_pack)
    assert res.valid is True
    assert res.metadata is not None
    assert res.metadata.pack_id == "modern_test"
    assert res.metadata.asset_count == 1

    # Path traversal rejected
    trav_zip = tmp_path / "trav.esk-pack"
    with zipfile.ZipFile(trav_zip, "w") as zf:
        zf.writestr("../evil.txt", "nope")
    assert validate_esk_pack_zip(trav_zip).valid is False

    # Missing LICENSES.md rejected
    no_lic = tmp_path / "nolic.esk-pack"
    with zipfile.ZipFile(no_lic, "w") as zf:
        zf.writestr("pack.json", '{"id":"a","name":"A","version":"1.0","license":"CC0-1.0"}')
        zf.writestr(
            "manifest.json",
            '{"schema_version":2,"assets":{"x":{"glb":"m.glb","license":"CC0-1.0"}}}',
        )
        zf.writestr("m.glb", glb_bytes)
    res_nolic = validate_esk_pack_zip(no_lic)
    assert res_nolic.valid is False
    assert any("LICENSES.md" in e for e in res_nolic.errors)

    # Prohibited license rejected (GPL, CC-BY-NC)
    bad_lic = tmp_path / "gpl.esk-pack"
    with zipfile.ZipFile(bad_lic, "w") as zf:
        zf.writestr("pack.json", '{"id":"a","name":"A","version":"1.0","license":"GPL-3.0"}')
        zf.writestr(
            "manifest.json",
            '{"schema_version":2,"assets":{"x":{"glb":"m.glb","license":"CC-BY-NC"}}}',
        )
        zf.writestr("LICENSES.md", "GPL")
        zf.writestr("m.glb", glb_bytes)
    res_gpl = validate_esk_pack_zip(bad_lic)
    assert res_gpl.valid is False
    assert any("license" in e.lower() for e in res_gpl.errors)

    # Missing referenced GLB rejected
    missing_glb = tmp_path / "missing_glb.esk-pack"
    with zipfile.ZipFile(missing_glb, "w") as zf:
        zf.writestr("pack.json", '{"id":"a","name":"A","version":"1.0","license":"CC0-1.0"}')
        zf.writestr(
            "manifest.json",
            '{"schema_version":2,"assets":{"x":{"glb":"models/none.glb","license":"CC0-1.0"}}}',
        )
        zf.writestr("LICENSES.md", "CC0-1.0")
    assert validate_esk_pack_zip(missing_glb).valid is False

    # Host version incompatibility rejected
    future_zip = tmp_path / "future.esk-pack"
    with zipfile.ZipFile(future_zip, "w") as zf:
        zf.writestr(
            "pack.json",
            '{"id":"a","name":"A","version":"1.0","license":"CC0-1.0",'
            '"min_estisketch_version":"99.0.0"}',
        )
        zf.writestr(
            "manifest.json",
            '{"schema_version":2,"assets":{"x":{"glb":"m.glb","license":"CC0-1.0"}}}',
        )
        zf.writestr("LICENSES.md", "CC0-1.0")
        zf.writestr("m.glb", glb_bytes)
    res_future = validate_esk_pack_zip(future_zip, current_host_version="0.5.0")
    assert res_future.valid is False
    assert any("99.0.0" in e for e in res_future.errors)


def test_pack_lifecycle_and_portable_esk_roundtrip(tmp_path: Path) -> None:
    if not native_3d.is_native_3d_available():
        pytest.skip("Native 3D extension unavailable")

    cfg_dir = tmp_path / "cfg"
    cfg_ns = SimpleNamespace(DISABLED_ASSET_PACKS=[])
    glb_bytes = _make_sample_glb(tmp_path, "shared.glb")

    pack_zip = tmp_path / "office.esk-pack"
    build_esk_pack_zip(
        pack_zip,
        {
            "id": "office_qa",
            "name": "Office QA Pack",
            "version": "1.2.0",
            "author": "EstiSketch",
            "license": "CC0-1.0",
        },
        {
            "schema_version": 2,
            "assets": {
                "qa_exec_desk": {
                    "label": "QA Executive Desk",
                    "category": "office_furniture",
                    "tags": ["desk", "exec"],
                    "short_tag": "DESK",
                    "generator": "glb",
                    "glb": "models/desk.glb",
                    "license": "CC0-1.0",
                    "native_size_m": [1.5, 0.8, 0.76],
                    "default_size_in": [60.0, 32.0, 30.0],
                    "aspect_lock": True,
                    "recolor_slots": ["PrimaryWood", "MatteBlack"],
                    "symbol_2d": {
                        "mode": "polylines",
                        "outer": [[-0.5, -0.5], [0.5, -0.5], [0.5, 0.5], [-0.5, 0.5]],
                        "creases": [[[-0.4, 0.0], [0.4, 0.0]]],
                    },
                }
            },
        },
        {"models/desk.glb": glb_bytes},
        "CC0-1.0",
    )

    installed = install_esk_pack(pack_zip, config_dir=cfg_dir, config_ns=cfg_ns)
    assert installed.pack_id == "office_qa"
    assert "qa_exec_desk" in FIXTURE_CATALOG
    assert FIXTURE_CATALOG["qa_exec_desk"]["source_type"] == "pack"

    # Also import a user fixture using the same GLB bytes (tests SHA-256 dedup)
    obj_path = _write_subdivided_obj(tmp_path / "user_stool.obj", grid_n=4)
    user_key = import_user_fixture_asset(
        obj_path,
        label="QA User Stool",
        category="living_furniture",
        rotate_x_deg=0.0,
        max_triangles=64,
        crease_detail=0.8,
        material_slot_map={"OldWood": "PrimaryWood"},
        config_dir=cfg_dir,
    )
    assert user_key in FIXTURE_CATALOG
    assert FIXTURE_CATALOG[user_key]["source_type"] == "user"

    # Disable then re-enable pack
    set_pack_enabled("office_qa", False, config_dir=cfg_dir, config_ns=cfg_ns)
    assert "qa_exec_desk" not in FIXTURE_CATALOG
    assert cfg_ns.DISABLED_ASSET_PACKS == ["office_qa"]
    assert discover_installed_packs(config_dir=cfg_dir)[0].enabled is False

    set_pack_enabled("office_qa", True, config_dir=cfg_dir, config_ns=cfg_ns)
    assert "qa_exec_desk" in FIXTURE_CATALOG
    assert cfg_ns.DISABLED_ASSET_PACKS == []

    # Save portable .esk referencing BOTH the pack fixture and user fixture
    c1 = _make_minimal_canvas(tmp_path / "save1")
    c1.fixtures.extend([
        Fixture(symbol_type="qa_exec_desk", x=20.0, y=20.0, width=60.0, depth=32.0),
        Fixture(symbol_type=user_key, x=100.0, y=20.0),
    ])
    esk_path = tmp_path / "portable.esk"
    save_esk_project(c1, 800, 600, esk_path)

    # Verify archive uses deduplicated custom_<sha>.glb with zero '..' traversal
    with zipfile.ZipFile(esk_path, "r") as zf:
        members = zf.namelist()
        assert "assets/user_fixtures/manifest.json" in members
        assert not any(".." in m for m in members)
        assert any(
            m.startswith("assets/user_fixtures/custom_") and m.endswith(".glb")
            for m in members
        )

    # Simulate clean profile: uninstall pack & reset catalog
    assert uninstall_esk_pack("office_qa", config_dir=cfg_dir, config_ns=cfg_ns) is True
    assert "qa_exec_desk" not in FIXTURE_CATALOG
    reload_fixture_catalog(config_dir=tmp_path / "empty_cfg")
    assert "qa_exec_desk" not in FIXTURE_CATALOG
    assert user_key not in FIXTURE_CATALOG

    # Open .esk on clean profile -> both fixtures & metadata restore identically
    c2 = _make_minimal_canvas(tmp_path / "open_clean")
    open_esk_project(c2, esk_path)
    assert "qa_exec_desk" in FIXTURE_CATALOG
    assert user_key in FIXTURE_CATALOG
    restored_desk = FIXTURE_CATALOG["qa_exec_desk"]
    assert restored_desk["source_type"] == "project"
    assert restored_desk["recolor_slots"] == ["PrimaryWood", "MatteBlack"]
    assert len(restored_desk["symbol_2d"]["outer"]) == 4

    # Re-saving preserves embedded project assets
    esk_resave = tmp_path / "portable_resave.esk"
    save_esk_project(c2, 800, 600, esk_resave)
    with zipfile.ZipFile(esk_resave, "r") as zf:
        assert "assets/user_fixtures/manifest.json" in zf.namelist()


def test_gtk_wizard_pack_manager_browser_addon_and_palette(tmp_path: Path) -> None:
    import gi

    gi.require_version("Gtk", "4.0")
    from gi.repository import Gtk
    from EstiSketch.Dialogs.addon_manager_dialog import AddonManagerDialog
    from EstiSketch.Dialogs.asset_import_dialog import AssetImportDialog
    from EstiSketch.Dialogs.asset_import_wizard import AssetImportWizard
    from EstiSketch.Dialogs.asset_pack_manager import AssetPackManagerDialog
    from EstiSketch.Dialogs.fixture_browser import FixtureBrowserDialog

    if not Gtk.is_initialized():
        pytest.skip("GTK4 display not available")

    assert AssetImportDialog is AssetImportWizard

    obj = _write_subdivided_obj(tmp_path / "wiz.obj", grid_n=6)
    wiz = AssetImportWizard(None, initial_path=str(obj))
    assert wiz.step_stack.get_visible_child_name() == "step_file"
    for idx, key in enumerate(("step_file", "step_orient", "step_symbol", "step_meta")):
        wiz.go_to_step(idx)
        assert wiz.step_stack.get_visible_child_name() == key
    wiz._rotate_axis("x")
    assert wiz._rot_x_deg == pytest.approx(90.0)
    wiz.crease_scale.set_value(0.0)
    assert wiz._current_crease_detail() == pytest.approx(0.0)
    wiz.close()

    cfg_dir = tmp_path / "ui_cfg"
    cfg_ns = SimpleNamespace(DISABLED_ASSET_PACKS=[])
    changed: list[int] = []
    mgr_dlg = AssetPackManagerDialog(
        None,
        config_dir=cfg_dir,
        config_ns=cfg_ns,
        on_packs_changed=lambda: changed.append(1),
    )
    glb_bytes = _make_sample_glb(tmp_path, "ui_pack.glb")
    pack_zip = tmp_path / "ui_pack.esk-pack"
    build_esk_pack_zip(
        pack_zip,
        {"id": "ui_qa", "name": "UI QA Pack", "version": "1.0.0", "license": "CC0-1.0"},
        {
            "schema_version": 2,
            "assets": {
                "ui_qa_item": {
                    "label": "UI QA Item",
                    "category": "living_furniture",
                    "generator": "glb",
                    "glb": "models/item.glb",
                    "license": "CC0-1.0",
                    "native_size_m": [0.5, 0.5, 0.5],
                    "symbol_2d": {"mode": "polylines", "outer": [], "creases": []},
                }
            },
        },
        {"models/item.glb": glb_bytes},
        "CC0-1.0",
    )
    assert mgr_dlg.panel.install_pack_from_path(pack_zip) is not None
    assert len(changed) == 1
    mgr_dlg.panel.toggle_pack("ui_qa", False)
    assert len(changed) == 2
    assert mgr_dlg.panel.remove_pack("ui_qa") is True
    assert len(changed) == 3
    mgr_dlg.close()

    browser = FixtureBrowserDialog(None, SimpleNamespace(config=config))
    assert browser.source_combo.set_active_id("pack") is True
    assert browser.packs_btn is not None
    browser.close()

    addon_dlg = AddonManagerDialog(
        None,
        None,
        SimpleNamespace(DISABLED_PLUGINS=[], DISABLED_ASSET_PACKS=[]),
        plugins_dir=tmp_path / "plugins",
        on_packs_changed=lambda: None,
    )
    assert addon_dlg._stack.get_child_by_name("asset_packs") is not None
    addon_dlg.close()

    app_stub = SimpleNamespace(
        canvas=SimpleNamespace(selected_items=[], parametric_constraints=[]),
        view_mode="2d",
        active_plugins=[],
        config=config,
    )
    cmd_ids = {c.command_id for c in build_command_catalog(app_stub)}
    assert "tools.asset_pack_manager" in cmd_ids
