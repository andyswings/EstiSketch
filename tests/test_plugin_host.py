"""Tests for the EstiSketch Open-Core Plugin Host API and Pro separation."""

from __future__ import annotations

import ast
from pathlib import Path
from types import SimpleNamespace
import warnings

import gi
import pytest

gi.require_version("Gtk", "4.0")
from gi.repository import Gio, Gtk  # noqa: E402

from EstiSketch import config  # noqa: E402
from EstiSketch.Canvas.canvas_area import CanvasArea  # noqa: E402
from EstiSketch.Dialogs.settings_ui import create_settings_dialog  # noqa: E402
from EstiSketch.esk_archive import save_esk_project  # noqa: E402
from EstiSketch.file_menu import create_header_menus  # noqa: E402
from EstiSketch.measurement_utils import format_ft_in  # noqa: E402
from EstiSketch.plugins import (  # noqa: E402
    PLUGIN_API_VERSION,
    MenuItemSpec,
    PluginContext,
    PluginManager,
    PluginMetadata,
    ShortcutSpec,
    ToolbarButtonSpec,
)
from EstiSketch.project_io import open_project, save_project  # noqa: E402
from EstiSketch.settings_schema import SettingField, SettingGroup  # noqa: E402
from EstiSketch.toolbar import create_toolbar  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parent.parent


def _require_gtk_display() -> None:
    if not Gtk.init_check():
        pytest.skip("GTK4 display not available")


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


def test_free_codebase_has_no_pro_estimator_imports() -> None:
    """Ensure public Free ``src/EstiSketch`` contains no Material Estimator modules or imports."""
    src_pkg = REPO_ROOT / "src" / "EstiSketch"
    assert not (src_pkg / "Takeoff").exists()
    assert not (src_pkg / "TakeoffEngine").exists()
    for dialog_name in (
        "takeoff_dialog.py",
        "estimate_materials.py",
        "manage_materials.py",
        "estimate_cost.py",
    ):
        assert not (src_pkg / "Dialogs" / dialog_name).exists()

    forbidden_tokens = {
        "Takeoff",
        "TakeoffEngine",
        "takeoff_dialog",
        "estimate_materials",
        "manage_materials",
        "estimate_cost",
        "estisketch_pro",
    }
    for py_path in sorted(src_pkg.rglob("*.py")):
        tree = ast.parse(py_path.read_text(encoding="utf-8"), filename=str(py_path))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    parts = set(alias.name.split("."))
                    assert parts.isdisjoint(forbidden_tokens), (
                        f"Forbidden import '{alias.name}' in {py_path}"
                    )
            elif isinstance(node, ast.ImportFrom):
                mod = node.module or ""
                parts = set(mod.split("."))
                assert parts.isdisjoint(forbidden_tokens), (
                    f"Forbidden import from '{mod}' in {py_path}"
                )
                for alias in node.names:
                    assert alias.name not in forbidden_tokens, (
                        f"Forbidden imported symbol '{alias.name}' in {py_path}"
                    )


def test_format_ft_in() -> None:
    """Verify feet-and-inches formatting across whole, fractional, carry-over, and negative."""
    assert format_ft_in(72.0) == "6' 0\""
    assert format_ft_in(74.0) == "6' 2\""
    assert format_ft_in(36.5) == "3' 0.5\""
    assert format_ft_in(11.99) == "1' 0\""
    assert format_ft_in(-18.0) == "-1' 6\""


def test_plugin_manager_entry_points_and_user_dir(tmp_path: Path, monkeypatch) -> None:
    """Discover entry points & user plugins while isolating broken or incompatible plugins."""
    unregistered: list[str] = []

    class _EpPlugin:
        metadata = PluginMetadata(
            plugin_id="test.ep_plugin",
            name="EP Plugin",
            version="0.1.0",
        )

        def register(self, ctx: PluginContext) -> None:
            ctx.register_shortcut(
                ShortcutSpec(key="k", ctrl=True, shift=True, callback=lambda: None)
            )
            ctx.register_settings_defaults({"EP_CUSTOM_FLAG": True})

        def unregister(self) -> None:
            unregistered.append("test.ep_plugin")

    fake_ep = SimpleNamespace(name="ep_plugin", load=lambda: _EpPlugin)
    monkeypatch.setattr(
        "EstiSketch.plugins.manager.importlib_metadata.entry_points",
        lambda group=None: [fake_ep] if group == "estisketch.plugins" else [],
    )

    plugins_dir = tmp_path / "plugins"
    plugins_dir.mkdir()

    (plugins_dir / "file_plugin.py").write_text(
        "from EstiSketch.plugins import PluginMetadata\n"
        "class FilePlugin:\n"
        "    metadata = PluginMetadata(plugin_id='test.file_plugin', name='File', version='1.0')\n"
        "    def register(self, ctx):\n"
        "        ctx.set_xml_extension('test.file_plugin', 'ok')\n"
        "def create_plugin():\n"
        "    return FilePlugin()\n",
        encoding="utf-8",
    )

    pkg_dir = plugins_dir / "pkg_plugin"
    pkg_dir.mkdir()
    (pkg_dir / "__init__.py").write_text(
        "from EstiSketch.plugins import PluginMetadata\n"
        "class PkgPlugin:\n"
        "    metadata = PluginMetadata(plugin_id='test.pkg_plugin', name='Pkg', version='1.0')\n"
        "    def register(self, ctx):\n"
        "        ctx.set_extension_bytes('test.pkg_plugin', 'data.bin', b'abc')\n"
        "PLUGIN = PkgPlugin()\n",
        encoding="utf-8",
    )

    (plugins_dir / "broken_plugin.py").write_text(
        "raise RuntimeError('boom on import')\n",
        encoding="utf-8",
    )

    (plugins_dir / "future_plugin.py").write_text(
        f"from EstiSketch.plugins import PluginMetadata\n"
        f"class FuturePlugin:\n"
        f"    metadata = PluginMetadata("
        f"plugin_id='test.future', name='Future', version='9.0', "
        f"api_version={PLUGIN_API_VERSION + 1})\n"
        f"    def register(self, ctx):\n"
        f"        pass\n"
        f"PLUGIN = FuturePlugin()\n",
        encoding="utf-8",
    )

    cfg = SimpleNamespace(EXISTING=1)
    canvas = SimpleNamespace(plugin_extensions={}, plugin_xml_extensions={})
    ctx = PluginContext(config=cfg, canvas=canvas)
    mgr = PluginManager()

    with warnings.catch_warnings(record=True):
        warnings.simplefilter("always")
        loaded = mgr.load_all(ctx, plugins_dir=plugins_dir)

    loaded_ids = {meta.plugin_id for meta in loaded}
    assert loaded_ids == {"test.ep_plugin", "test.file_plugin", "test.pkg_plugin"}
    assert getattr(cfg, "EP_CUSTOM_FLAG") is True
    assert len(ctx.shortcuts) == 1
    assert ctx.get_xml_extension("test.file_plugin") == "ok"
    assert ctx.get_extension_bytes("test.pkg_plugin", "data.bin") == b"abc"
    assert len(mgr.load_errors) == 2

    mgr.unload_all()
    assert unregistered == ["test.ep_plugin"]
    assert mgr.loaded_plugins == []


def test_xml_and_esk_preserve_takeoff_state_and_plugin_extensions(tmp_path: Path) -> None:
    """Free save/open round-trips preserve Pro TakeoffState and extension payloads."""
    canvas = CanvasArea(SimpleNamespace(**config.DEFAULT_SETTINGS))
    canvas.takeoff_state = {
        "assumptions": {"nails_per_square": 360.0},
        "overrides": {"roofing_nails": {"value": 5000.0, "old_computed": 4800.0}},
        "custom_items": [{"id": "c1", "description": "Ridge Vent", "qty": 4.0}],
        "reference": None,
    }
    canvas.plugin_xml_extensions = {
        "estisketch_pro.material_estimator": '{"markup": 0.15}',
    }
    canvas.plugin_extensions = {
        "estisketch_pro.material_estimator": {
            "pricing/rates.json": b'{"stud": 4.25}',
        }
    }

    xml_path = tmp_path / "plan.xml"
    save_project(canvas, 1024, 768, str(xml_path))
    reloaded_xml = CanvasArea(SimpleNamespace(**config.DEFAULT_SETTINGS))
    open_project(reloaded_xml, str(xml_path))
    assert reloaded_xml.takeoff_state == canvas.takeoff_state
    assert reloaded_xml.plugin_xml_extensions == canvas.plugin_xml_extensions

    esk_path = tmp_path / "plan.esk"
    save_project(canvas, 1024, 768, str(esk_path))
    reloaded_esk = CanvasArea(SimpleNamespace(**config.DEFAULT_SETTINGS))
    open_project(reloaded_esk, str(esk_path))
    assert reloaded_esk.takeoff_state == canvas.takeoff_state
    assert reloaded_esk.plugin_xml_extensions == canvas.plugin_xml_extensions
    assert reloaded_esk.plugin_extensions == canvas.plugin_extensions

    canvas.plugin_extensions = {"../evil": {"a.bin": b"bad"}}
    with pytest.raises(ValueError, match="Unsafe plugin extension id"):
        save_esk_project(canvas, 800, 600, tmp_path / "bad.esk")


def test_toolbar_file_menu_and_settings_free_vs_plugin_registration() -> None:
    """Free UI omits Pro buttons by default and renders plugin registrations cleanly."""
    _require_gtk_display()

    cfg = SimpleNamespace(**config.DEFAULT_SETTINGS)
    canvas = CanvasArea(cfg)

    _, free_buttons, _, _ = create_toolbar(cfg, {}, canvas)
    for pro_id in ("manage_materials", "estimate_materials", "estimate_cost"):
        assert pro_id not in free_buttons

    clicked: list[str] = []
    plugin_btn = ToolbarButtonSpec(
        button_id="custom_pro_btn",
        label="Pro Tool",
        tooltip="Run Pro Tool",
        callback=lambda _b: clicked.append("toolbar"),
        order=10,
    )
    _, ext_buttons, _, _ = create_toolbar(cfg, {}, canvas, plugin_buttons=[plugin_btn])
    assert "custom_pro_btn" in ext_buttons
    ext_buttons["custom_pro_btn"].emit("clicked")
    assert clicked == ["toolbar"]

    app = Gtk.Application()
    plugin_item = MenuItemSpec(
        action_name="pro_sample",
        label="Pro Sample...",
        callback=lambda *_a: clicked.append("menu"),
        section="tools",
        order=5,
    )
    menus = create_header_menus(app, plugin_items=[plugin_item])
    popover = menus.tools_button.get_popover()
    assert isinstance(popover, Gtk.PopoverMenu)
    actions = _extract_menu_actions(popover.get_menu_model())
    assert "app.pro_sample" in actions

    extra_group = SettingGroup(
        title="Plugin Group",
        fields=(
            SettingField(
                key="PLUGIN_CHOICE",
                label="Plugin choice",
                kind="choice",
                choices=(("a", "Option A"), ("b", "Option B")),
            ),
        ),
    )
    dlg = create_settings_dialog(
        None,
        cfg,
        canvas,
        extra_groups=[("plugins", extra_group)],
        extra_defaults={"PLUGIN_CHOICE": "b"},
    )
    try:
        dlg.response(Gtk.ResponseType.OK)
        assert getattr(cfg, "PLUGIN_CHOICE", None) == "b"
    finally:
        dlg.destroy()


def _extract_menu_structure(model: object) -> dict[str, list[str]]:
    """Return mapping of section/submenu title -> list of action strings."""
    grouped: dict[str, list[str]] = {}

    def _walk(menu: object, bucket: str) -> None:
        for i in range(menu.get_n_items()):
            lbl_val = menu.get_item_attribute_value(i, "label")
            label = lbl_val.get_string() if lbl_val is not None else ""
            act_val = menu.get_item_attribute_value(i, "action")
            if act_val is not None:
                grouped.setdefault(bucket, []).append(act_val.get_string())
            sec = menu.get_item_link(i, "section")
            if sec is not None:
                _walk(sec, label or bucket)
            sub = menu.get_item_link(i, "submenu")
            if sub is not None:
                _walk(sub, label or bucket)

    _walk(model, "root")
    return grouped


def test_contextual_header_menu_routing_and_section_grouping() -> None:
    """Plugin menu items route into File, File->Import, File->Export, Tools, Estimating, and Pro."""
    from EstiSketch.file_menu import build_file_menu_model, build_tools_menu_model
    from EstiSketch.plugins import VALID_MENU_SECTIONS

    for expected_sec in (
        "file_new",
        "file_import",
        "export",
        "tools",
        "estimating",
        "pro",
        "plugins",
    ):
        assert expected_sec in VALID_MENU_SECTIONS

    # Free build omits optional Estimating, EstiSketch Pro, and Plugins sections.
    free_tools = _extract_menu_structure(build_tools_menu_model())
    assert "Estimating" not in free_tools
    assert "EstiSketch Pro" not in free_tools
    assert "Plugins" not in free_tools

    noop = lambda *_a: None  # noqa: E731
    items = [
        MenuItemSpec("pro_gen", "Generate Floor Plan...", noop, section="file_new", order=5),
        MenuItemSpec("pro_dxf_in", "DXF Drawing (.dxf)...", noop, section="file_import", order=10),
        MenuItemSpec("pro_dxf_out", "DXF Drawing (.dxf)...", noop, section="export", order=10),
        MenuItemSpec("pro_tool", "Helper Tool...", noop, section="tools", order=10),
        MenuItemSpec("pro_takeoff", "Estimate Materials...", noop, section="estimating", order=10),
        MenuItemSpec("pro_license", "Pro License...", noop, section="pro", order=10),
        MenuItemSpec("ext_other", "Third-Party...", noop, section="plugins", order=10),
    ]

    file_groups = _extract_menu_structure(build_file_menu_model(plugin_items=items))
    assert "app.pro_gen" in file_groups["root"]
    assert "app.pro_dxf_in" in file_groups["Import"]
    assert "app.pro_dxf_out" in file_groups["Export"]

    tools_groups = _extract_menu_structure(build_tools_menu_model(plugin_items=items))
    assert "app.pro_tool" in tools_groups["root"]
    assert "app.pro_takeoff" in tools_groups["Estimating"]
    assert "app.pro_license" in tools_groups["EstiSketch Pro"]
    assert "app.ext_other" in tools_groups["Plugins"]


def test_toolbar_flyout_group_headers_and_featured_tooltip_hints() -> None:
    """All 5 toolbar flyouts include group headers and 'Click ▾ for more' tooltip hints."""
    _require_gtk_display()

    cfg = SimpleNamespace(**config.DEFAULT_SETTINGS)
    canvas = CanvasArea(cfg)
    _tb, tool_buttons, _extra, toolset_info = create_toolbar(cfg, {}, canvas)

    flyouts = toolset_info["flyout_groups"]
    expected_headers = {
        "structural": "Structural Elements",
        "interior": "Interior & Cabinets",
        "roof": "Roof Tools",
        "annotate": "Annotation Tools",
        "shapes": "2D Drafting & Shapes",
    }
    assert set(flyouts.keys()) == set(expected_headers.keys())

    for grp_id, expected_title in expected_headers.items():
        info = flyouts[grp_id]
        header_lbl = info["header_label"]
        assert isinstance(header_lbl, Gtk.Label)
        assert header_lbl.get_text() == expected_title
        popover = info["popover"]
        pop_box = popover.get_child()
        assert pop_box.get_first_child() is header_lbl
        assert isinstance(header_lbl.get_next_sibling(), Gtk.Separator)

        menu_tip = info["menu_button"].get_tooltip_text() or ""
        assert expected_title in menu_tip

    # Featured buttons mention tucked tools via 'Click ▾ for more:'.
    col_tip = tool_buttons["add_column"].get_tooltip_text() or ""
    assert "Click \u25be for more:" in col_tip
    assert "Beam" in col_tip
    assert "Railing" in col_tip

    fixture_tip = tool_buttons["add_fixture"].get_tooltip_text() or ""
    assert "Click \u25be for more:" in fixture_tip
    assert "Cabinet Run" in fixture_tip
    assert "Kitchen & Bath Layout" in fixture_tip

    roof_tip = tool_buttons["design_roof"].get_tooltip_text() or ""
    assert "Click \u25be for more:" in roof_tip
    assert "Draw Roof Polygon" in roof_tip

    dim_tip = tool_buttons["add_dimension"].get_tooltip_text() or ""
    assert "Click \u25be for more:" in dim_tip
    assert "Dimension Chain" in dim_tip
    assert "Leader Callout" in dim_tip


def test_plugin_context_render_handler_priority() -> None:
    """``PluginContext.active_render_handler()`` selects the highest-priority handler."""
    ctx = PluginContext()
    assert ctx.active_render_handler() is None

    def low_handler(*_args: object, **_kwargs: object) -> str:
        return "low"

    def high_handler(*_args: object, **_kwargs: object) -> str:
        return "high"

    ctx.register_render_handler(low_handler, priority=10)
    assert ctx.active_render_handler() is low_handler

    ctx.register_render_handler(high_handler, priority=100)
    assert ctx.active_render_handler() is high_handler


def test_plugin_context_lighting_provider_and_viewport_sync() -> None:
    """Verify lighting provider priority, Display HUD visibility, access gating, and persistence."""
    from EstiSketch.plugins.api import LightingPresetSpec, LightingProviderSpec

    ctx = PluginContext()
    assert ctx.active_lighting_provider() is None

    low = LightingProviderSpec(
        provider_id="low",
        presets=(LightingPresetSpec("p1", "Low Preset", 10.0),),
        priority=10,
    )
    high = LightingProviderSpec(
        provider_id="high",
        presets=(
            LightingPresetSpec(
                "golden_hour",
                "Golden Hour",
                17.75,
                sun_azimuth_deg=262.0,
                sun_elevation_deg=14.0,
                exposure_ev=0.2,
                tone_mapper="agx",
                sky_turbidity=3.6,
            ),
        ),
        priority=100,
    )
    ctx.register_lighting_provider(low)
    ctx.register_lighting_provider(high)
    assert ctx.active_lighting_provider() is high

    _require_gtk_display()
    from EstiSketch.View3D.viewport import Viewport3DWidget

    cfg = SimpleNamespace(**config.DEFAULT_SETTINGS)
    canvas = CanvasArea(cfg)
    canvas.north_angle = 30.0
    vp = Viewport3DWidget(canvas)
    assert vp._lighting_preset_row.get_visible() is False

    allowed = [True]
    gated = LightingProviderSpec(
        provider_id="gated",
        presets=high.presets,
        check_access=lambda: allowed[0],
        priority=100,
    )
    vp.set_lighting_provider(gated)
    assert vp._lighting_preset_row.get_visible() is True

    observed: list[dict[str, object]] = []
    vp.set_on_lighting_changed(observed.append)

    assert vp.apply_lighting_preset("golden_hour", check_access=True) is True
    st = vp.get_lighting_state()
    assert st["lighting_preset_id"] == "golden_hour"
    assert st["sun_azimuth_deg"] == 262.0
    assert st["north_angle_deg"] == 30.0
    assert observed[-1]["lighting_preset_id"] == "golden_hour"

    # Round-trip view state persistence
    saved = vp.get_view_state()
    assert saved["lighting_preset_id"] == "golden_hour"
    assert saved["sun_azimuth_deg"] == 262.0
    vp.apply_lighting_preset("")
    assert vp.get_lighting_state()["lighting_preset_id"] == ""
    vp.apply_view_state(saved)
    assert vp.get_lighting_state()["lighting_preset_id"] == "golden_hour"
    assert vp.get_lighting_state()["sun_elevation_deg"] == 14.0

    # Access check blocks selection when denied
    allowed[0] = False
    assert vp.apply_lighting_preset("golden_hour", check_access=True) is False


def test_plugin_context_camera_bookmark_provider_and_hud() -> None:
    """Verify CameraBookmarkProviderSpec priority, HUD visibility, and save/jump/delete."""
    from EstiSketch.plugins.api import CameraBookmarkProviderSpec

    ctx = PluginContext()
    assert ctx.active_camera_bookmark_provider() is None

    store: list[dict[str, object]] = []
    batch_triggered: list[bool] = []
    allowed = [True]

    low = CameraBookmarkProviderSpec(
        provider_id="low",
        list_views=lambda _c: [],
        save_view=lambda _c, _n, p: p,
        delete_view=lambda _c, _i: False,
        priority=5,
    )
    high = CameraBookmarkProviderSpec(
        provider_id="high",
        list_views=lambda _c: list(store),
        save_view=lambda _c, name, payload: (
            entry := {**payload, "view_id": f"v{len(store) + 1}", "name": name or "View"},
            store.append(entry),
            entry,
        )[2],
        delete_view=lambda _c, vid: bool(
            [store.remove(x) for x in list(store) if x.get("view_id") == vid]
        ),
        check_access=lambda: allowed[0],
        on_render_all_views=lambda: batch_triggered.append(True),
        priority=100,
    )
    ctx.register_camera_bookmark_provider(low)
    ctx.register_camera_bookmark_provider(high)
    assert ctx.active_camera_bookmark_provider() is high

    _require_gtk_display()
    from EstiSketch.View3D.viewport import Viewport3DWidget

    cfg = SimpleNamespace(**config.DEFAULT_SETTINGS)
    canvas = CanvasArea(cfg)
    vp = Viewport3DWidget(canvas)
    assert vp._saved_views_box.get_visible() is True
    assert vp._render_all_views_btn.get_visible() is False

    vp.set_camera_bookmark_provider(high)
    assert vp._saved_views_box.get_visible() is True
    assert vp._render_all_views_btn.get_visible() is True
    assert vp._render_all_views_btn.get_sensitive() is False

    saved = vp.save_current_camera_bookmark("Hero Exterior", check_access=True)
    assert saved is not None
    assert saved["name"] == "Hero Exterior"
    assert vp._render_all_views_btn.get_sensitive() is True

    vp._on_render_all_bookmarks_clicked()
    assert batch_triggered == [True]

    assert vp.jump_to_camera_bookmark(str(saved["view_id"]), check_access=True) is True
    assert vp.delete_camera_bookmark(str(saved["view_id"]), check_access=True) is True
    assert vp._render_all_views_btn.get_sensitive() is False

    allowed[0] = False
    assert vp.save_current_camera_bookmark("Blocked", check_access=True) is None


def test_settings_secret_group_action_and_mcp_ai_setup_hook() -> None:
    """Verify secret SettingField, SettingGroup action button, and McpProviderSpec AI hook."""
    from EstiSketch.Dialogs.mcp_dialog import show_mcp_dialog
    from EstiSketch.Dialogs.settings_ui import create_settings_dialog
    from EstiSketch.plugins.api import McpProviderSpec, PluginContext
    from EstiSketch.settings_schema import SettingField, SettingGroup

    triggered: list[str] = []
    group = SettingGroup(
        title="Local AI",
        description="Configure local or BYOK OpenAI-compatible models.",
        fields=(
            SettingField(
                key="TEST_AI_API_KEY",
                label="API Key",
                kind="string",
                is_secret=True,
            ),
        ),
        action_label="Open Wizard",
        action_callback=lambda: triggered.append("settings"),
    )
    assert group.fields[0].is_secret is True
    assert group.action_label == "Open Wizard"

    ctx = PluginContext()
    ctx.register_mcp_provider(
        McpProviderSpec(
            provider_id="test.ai",
            register_mcp=lambda _s, _sess: None,
            on_open_ai_setup=lambda: triggered.append("mcp"),
            priority=50,
        )
    )
    assert callable(ctx.mcp_providers[0].on_open_ai_setup)

    _require_gtk_display()
    from gi.repository import Gtk

    def _find_widgets(root: Gtk.Widget, cls: type) -> list[Gtk.Widget]:
        found: list[Gtk.Widget] = []
        if isinstance(root, cls):
            found.append(root)
        child = root.get_first_child()
        while child is not None:
            found.extend(_find_widgets(child, cls))
            child = child.get_next_sibling()
        return found

    cfg = SimpleNamespace(**config.DEFAULT_SETTINGS, TEST_AI_API_KEY="secret123")
    canvas = CanvasArea(cfg)
    dlg = create_settings_dialog(
        None,
        cfg,
        canvas,
        extra_groups=[("ai_local_models", group)],
    )
    try:
        entries = _find_widgets(dlg, Gtk.Entry)
        assert any(
            isinstance(e, Gtk.Entry) and e.get_text() == "secret123" and not e.get_visibility()
            for e in entries
        )
        cfg.TEST_AI_API_KEY = "rotated456"
        assert callable(getattr(dlg, "refresh_from_config", None))
        dlg.refresh_from_config()  # type: ignore[attr-defined]
        assert any(
            isinstance(e, Gtk.Entry) and e.get_text() == "rotated456"
            for e in _find_widgets(dlg, Gtk.Entry)
        )
        btns = _find_widgets(dlg, Gtk.Button)
        action_btn = next(
            b for b in btns if isinstance(b, Gtk.Button) and b.get_label() == "Open Wizard"
        )
        action_btn.emit("clicked")
        assert "settings" in triggered
    finally:
        dlg.destroy()

    fake_app = SimpleNamespace(
        config=cfg,
        plugin_context=ctx,
        _mcp_http_server=None,
        _mcp_dialog=None,
        current_filepath=None,
    )
    mcp_win = show_mcp_dialog(None, fake_app)
    try:
        btns = _find_widgets(mcp_win, Gtk.Button)
        wizard_btn = next(
            b for b in btns if isinstance(b, Gtk.Button) and b.get_label() == "Setup Local AI Wizard..."
        )
        wizard_btn.emit("clicked")
        assert "mcp" in triggered
    finally:
        mcp_win.close()
