"""Tests for Startup Welcome Panel content helpers, settings, menus, and GTK4 widget."""

from __future__ import annotations

from pathlib import Path

import cairo
import gi
import pytest

gi.require_version("GdkPixbuf", "2.0")
gi.require_version("Gtk", "4.0")
from gi.repository import GdkPixbuf, Gio, GLib, Gtk  # noqa: E402

from EstiSketch import config  # noqa: E402
from EstiSketch.Dialogs import help_dialog  # noqa: E402
from EstiSketch.Dialogs.splash_screen import get_splash_image_path  # noqa: E402
from EstiSketch.Dialogs.welcome_panel import WelcomePanel  # noqa: E402
from EstiSketch.file_menu import create_header_menus  # noqa: E402
from EstiSketch.plugins import (  # noqa: E402
    BrandingSpec,
    PluginContext,
    WelcomeTemplateSpec,
)
from EstiSketch.settings_schema import all_exposed_setting_keys  # noqa: E402
from EstiSketch.version import (  # noqa: E402
    VIDEO_TUTORIALS_URL,
    YOUTUBE_CHANNEL_URL,
    __version__,
)
from EstiSketch.welcome_content import (  # noqa: E402
    WelcomeTemplateItem,
    collect_welcome_templates,
    compute_welcome_panel_geometry,
    filter_existing_recent_files,
    load_release_info,
    resolve_branding,
    resolve_splash_image_path,
    resolve_welcome_banner_path,
)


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
            sub = link_iter.get_value()
            actions.extend(_extract_menu_actions(sub))
    return actions


def _write_sample_png(dest: Path) -> Path:
    surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, 48, 32)
    surf.write_to_png(str(dest))
    return dest


def test_welcome_setting_in_defaults_and_schema() -> None:
    """SHOW_WELCOME_PANEL defaults to True and is exposed in Settings UI schema."""
    assert config.DEFAULT_SETTINGS["SHOW_WELCOME_PANEL"] is True
    assert "SHOW_WELCOME_PANEL" in all_exposed_setting_keys()


def test_branding_and_splash_resolution(tmp_path: Path) -> None:
    """resolve_splash_image_path and resolve_branding honor overrides and fall back cleanly."""
    default_splash = resolve_splash_image_path()
    assert default_splash.is_file()
    assert default_splash == get_splash_image_path()

    missing_fallback = resolve_splash_image_path(tmp_path / "missing_splash.jpeg")
    assert missing_fallback == default_splash

    custom_splash = _write_sample_png(tmp_path / "pro_splash.png")
    custom_welcome = _write_sample_png(tmp_path / "welcome_pro.png")
    custom_icon = _write_sample_png(tmp_path / "pro_icon.png")
    pro_spec = BrandingSpec(
        app_title="EstiSketch Pro",
        splash_image_path=str(custom_splash),
        welcome_banner_path=str(custom_welcome),
        app_icon_path=str(custom_icon),
        app_icon_name="estisketch_pro",
        priority=100,
    )
    resolved_pro = resolve_branding(pro_spec)
    assert resolved_pro.app_title == "EstiSketch Pro"
    assert resolved_pro.splash_image_path == custom_splash
    assert resolved_pro.welcome_banner_path == custom_welcome
    assert resolved_pro.app_icon_path == custom_icon
    assert resolved_pro.app_icon_name == "estisketch_pro"

    fallback_banner = resolve_welcome_banner_path(
        welcome_override=tmp_path / "missing_welcome.png",
        splash_override=custom_splash,
    )
    assert fallback_banner == custom_splash

    default_banner = resolve_welcome_banner_path()
    assert default_banner.is_file()
    assert default_banner.name == "welcome_banner.jpeg"
    assert default_banner.stat().st_size < 500_000
    pb = GdkPixbuf.Pixbuf.new_from_file(str(default_banner))
    assert pb is not None and (pb.get_width() / max(1, pb.get_height())) > 2.0

    resolved_free = resolve_branding(None)
    assert resolved_free.app_title == "EstiSketch"
    assert resolved_free.splash_image_path == default_splash
    assert resolved_free.welcome_banner_path == default_banner
    assert resolved_free.app_icon_name == "estisketch"


def test_load_release_info_parses_notes_and_falls_back(tmp_path: Path) -> None:
    """load_release_info parses RELEASE_NOTES.md and falls back cleanly if missing."""
    info = load_release_info(version=__version__)
    assert info.version == __version__
    assert info.highlights
    assert info.notes_path is not None and info.notes_path.is_file()

    custom_notes = tmp_path / "RELEASE_NOTES.md"
    custom_notes.write_text(
        "# Release Notes\n\n"
        "## Version 9.9.9\n"
        "**Date:** 2026-12-10\n\n"
        "### Highlights\n"
        "- **Feature One:** Clean `fast` rendering.\n"
        "- **Feature Two:** Improved [Docs](https://example.com) support.\n",
        encoding="utf-8",
    )
    parsed = load_release_info(version="9.9.9", release_notes_path=custom_notes)
    assert parsed.release_date == "2026-12-10"
    assert parsed.highlights == (
        "Feature One: Clean fast rendering.",
        "Feature Two: Improved Docs support.",
    )

    fallback = load_release_info(
        version="1.0.0",
        release_notes_path=tmp_path / "missing_notes.md",
    )
    assert fallback.notes_path is None
    assert len(fallback.highlights) == 3


def test_filter_existing_recent_files_and_templates(tmp_path: Path) -> None:
    """Recent files filter missing/duplicate paths and templates merge plugin + sample items."""
    plan_a = tmp_path / "plan_a.esk"
    plan_b = tmp_path / "plan_b.xml"
    plan_a.write_text("a", encoding="utf-8")
    plan_b.write_text("b", encoding="utf-8")
    missing = tmp_path / "deleted.esk"

    recent = filter_existing_recent_files(
        [str(missing), str(plan_a), str(plan_a), str(plan_b)],
        max_items=4,
    )
    assert [item.name for item in recent] == ["plan_a.esk", "plan_b.xml"]
    assert [item.path for item in recent] == [str(plan_a), str(plan_b)]

    ctx = PluginContext()
    ctx.register_welcome_template(
        WelcomeTemplateSpec(
            template_id="pro.ranch",
            title="Pro Ranch Starter",
            category="Pro Templates",
            description="Pre-configured 3-bed ranch starter.",
            callback=lambda: None,
            badge="Pro",
            order=20,
        )
    )
    ctx.register_welcome_template(
        WelcomeTemplateSpec(
            template_id="pro.adu",
            title="Pro ADU",
            category="Pro Templates",
            description="Compact ADU starter.",
            callback=lambda: None,
            order=5,
        )
    )
    assert len(ctx.welcome_templates) == 2

    templates = collect_welcome_templates(plugin_templates=ctx.welcome_templates)
    assert templates[0].template_id == "pro.adu"
    assert templates[0].badge == "Plugin"
    assert templates[1].template_id == "pro.ranch"
    assert templates[1].badge == "Pro"
    assert any(item.source == "sample" for item in templates)


def test_app_menu_exposes_welcome_panel_action() -> None:
    """Hamburger application menu exposes app.welcome_panel under Help."""
    _require_gtk_display()

    menus = create_header_menus(Gtk.Application())
    popover = menus.app_button.get_popover()
    assert isinstance(popover, Gtk.PopoverMenu)
    actions = _extract_menu_actions(popover.get_menu_model())
    assert "app.welcome_panel" in actions
    assert "app.help" in actions
    assert "app.video_tutorials" in actions
    assert "app.about" in actions
    assert "app.exit" in actions


def test_welcome_panel_branding_actions_and_startup_toggle(tmp_path: Path) -> None:
    """WelcomePanel reflects add-on branding, triggers callbacks, and toggles startup pref."""
    _require_gtk_display()

    custom_splash = _write_sample_png(tmp_path / "splash_pro.png")
    custom_welcome = _write_sample_png(tmp_path / "welcome_pro.png")
    custom_icon = _write_sample_png(tmp_path / "estisketch_pro.png")
    recent_file = tmp_path / "cabin.esk"
    recent_file.write_text("esk", encoding="utf-8")

    events: list[tuple[str, object]] = []

    plugin_tpl = WelcomeTemplateSpec(
        template_id="pro.template",
        title="Custom Starter Template",
        category="Pro",
        description="Starter template from plugin.",
        callback=lambda: events.append(("plugin_tpl_direct", True)),
        badge="Pro",
        order=1,
    )

    pro_panel = WelcomePanel(
        branding=BrandingSpec(
            app_title="EstiSketch Pro",
            splash_image_path=str(custom_splash),
            welcome_banner_path=str(custom_welcome),
            app_icon_path=str(custom_icon),
            app_icon_name="estisketch_pro",
            priority=100,
        ),
        recent_files=[str(recent_file)],
        plugin_templates=[plugin_tpl],
        show_on_startup=True,
        on_new_plan=lambda: events.append(("new", True)),
        on_open_plan=lambda: events.append(("open", True)),
        on_open_recent=lambda p: events.append(("recent", p)),
        on_import_blueprint=lambda: events.append(("import_bp", True)),
        on_import_sh3d=lambda: events.append(("import_sh3d", True)),
        on_select_template=lambda item: events.append(("template", item)),
        on_video_tutorials=lambda: events.append(("tutorials", True)),
        on_help_center=lambda: events.append(("help", True)),
        on_about=lambda: events.append(("about", True)),
        on_visit_website=lambda: events.append(("website", True)),
        on_toggle_show_on_startup=lambda val: events.append(("toggle", val)),
    )
    try:
        assert pro_panel.app_title == "EstiSketch Pro"
        assert pro_panel.splash_image_path == custom_splash
        assert pro_panel.welcome_banner_path == custom_welcome
        assert pro_panel.get_icon_name() == "estisketch_pro"
        assert pro_panel.show_on_startup is True
        assert pro_panel.release_info.version == __version__
        assert len(pro_panel.recent_items) == 1

        pro_panel._startup_check.set_active(False)
        assert pro_panel.show_on_startup is False

        pro_panel._new_plan_btn.emit("clicked")
        pro_panel._open_plan_btn.emit("clicked")
        pro_panel._import_blueprint_btn.emit("clicked")
        pro_panel._import_sh3d_btn.emit("clicked")
        pro_panel._recent_buttons[0].emit("clicked")
        pro_panel._template_buttons[0].emit("clicked")
        pro_panel._video_tutorials_btn.emit("clicked")
        pro_panel._help_center_btn.emit("clicked")
        pro_panel._about_btn.emit("clicked")
        pro_panel._website_btn.emit("clicked")

        assert ("toggle", False) in events
        assert ("new", True) in events
        assert ("open", True) in events
        assert ("import_bp", True) in events
        assert ("import_sh3d", True) in events
        assert ("recent", str(recent_file)) in events
        assert ("tutorials", True) in events
        assert ("help", True) in events
        assert ("about", True) in events
        assert ("website", True) in events
        tpl_events = [val for kind, val in events if kind == "template"]
        assert len(tpl_events) == 1
        assert isinstance(tpl_events[0], WelcomeTemplateItem)
        assert tpl_events[0].template_id == "pro.template"
    finally:
        pro_panel.destroy()

    free_panel = WelcomePanel(branding=None, show_on_startup=False)
    try:
        assert free_panel.app_title == "EstiSketch"
        assert free_panel.splash_image_path == get_splash_image_path()
        assert free_panel.welcome_banner_path == resolve_welcome_banner_path()
        assert free_panel.show_on_startup is False
    finally:
        free_panel.destroy()


def test_help_dialog_supports_initial_tutorials_and_welcome_callback() -> None:
    """create_help_dialog supports initial_page='tutorials' and Welcome Panel button."""
    _require_gtk_display()

    opened: list[bool] = []
    win = help_dialog.create_help_dialog(
        None,
        initial_page="tutorials",
        on_welcome_panel=lambda: opened.append(True),
    )
    try:
        assert __version__ in (win.get_title() or "")
    finally:
        win.destroy()


def test_compute_welcome_panel_geometry_scales_for_screen_sizes() -> None:
    """compute_welcome_panel_geometry clamps dimensions and switches layout cleanly."""
    desktop = compute_welcome_panel_geometry(1920, 1080)
    assert desktop.width == 860
    assert desktop.height == 820
    assert desktop.hero_height == 290
    assert desktop.template_max_height == 220
    assert desktop.stacked is False
    assert desktop.left_column_width == 340

    laptop_768 = compute_welcome_panel_geometry(1366, 768)
    assert laptop_768.width == 860
    assert laptop_768.height == 691
    assert laptop_768.hero_height == 235
    assert laptop_768.template_max_height == 190
    assert laptop_768.stacked is False

    laptop_720 = compute_welcome_panel_geometry(1280, 720)
    assert laptop_720.width == 860
    assert laptop_720.height == 648
    assert laptop_720.hero_height == 185
    assert laptop_720.template_max_height == 190
    assert laptop_720.stacked is False

    compact = compute_welcome_panel_geometry(600, 500)
    assert compact.width == 540
    assert compact.height == 444
    assert compact.hero_height == 140
    assert compact.template_max_height == 155
    assert compact.stacked is True
    assert compact.left_column_width == -1


def test_welcome_panel_responsive_scrollable_on_small_screen() -> None:
    """WelcomePanel wraps body in a scrollable viewport and clamps size on small screens."""
    _require_gtk_display()

    panel = WelcomePanel(branding=None, available_size=(600, 500))
    try:
        default_w, default_h = panel.get_default_size()
        assert 320 <= default_w <= 600
        assert 320 <= default_h <= 500
        assert panel.get_resizable() is True
        assert panel.panel_geometry.stacked is True
        assert panel._body_box.get_orientation() == Gtk.Orientation.VERTICAL
        assert isinstance(panel._body_scroll, Gtk.ScrolledWindow)
        h_pol, v_pol = panel._body_scroll.get_policy()
        assert h_pol == Gtk.PolicyType.NEVER
        assert v_pol == Gtk.PolicyType.AUTOMATIC
        assert panel._body_scroll.get_propagate_natural_height() is False
    finally:
        panel.destroy()


def _pump_events() -> None:
    ctx = GLib.MainContext.default()
    for _ in range(30):
        while ctx.pending():
            ctx.iteration(False)


def test_welcome_panel_hero_does_not_crush_body_allocation() -> None:
    """Hero Gtk.Picture overlay stays bounded so body_scroll receives full space."""
    _require_gtk_display()

    desktop_panel = WelcomePanel(branding=None, available_size=(1920, 1200))
    try:
        desktop_panel.present()
        _pump_events()
        assert desktop_panel.get_width() >= 800
        assert desktop_panel.get_height() >= 700
        assert desktop_panel._hero_overlay.get_height() <= (
            desktop_panel.panel_geometry.hero_height + 24
        )
        assert desktop_panel._body_scroll.get_height() >= 380
    finally:
        desktop_panel.destroy()

    compact_panel = WelcomePanel(branding=None, available_size=(600, 500))
    try:
        compact_panel.present()
        _pump_events()
        assert compact_panel.get_width() <= 600
        assert compact_panel.get_height() <= 500
        assert compact_panel._hero_overlay.get_height() <= (
            compact_panel.panel_geometry.hero_height + 24
        )
        assert compact_panel._body_scroll.get_height() >= 200
    finally:
        compact_panel.destroy()


def test_welcome_panel_clears_modal_and_transient_on_close_request() -> None:
    """WelcomePanel detaches modal state and transient_for on close-request."""
    _require_gtk_display()

    parent_win = Gtk.Window(title="Host")
    panel = WelcomePanel(parent=parent_win, branding=None, available_size=(1280, 800))
    try:
        assert panel.get_modal() is True
        assert panel.get_transient_for() is parent_win
        panel.emit("close-request")
        assert panel.get_modal() is False
        assert panel.get_transient_for() is None
    finally:
        panel.destroy()
        parent_win.destroy()


def test_youtube_tutorial_urls_configured_and_linked() -> None:
    """Published playlist and channel URLs are configured and linked on the website."""
    assert VIDEO_TUTORIALS_URL == "https://www.youtube.com/playlist?list=PLElp3jjt_wdc"
    assert YOUTUBE_CHANNEL_URL == "https://www.youtube.com/@estisketch"

    repo_root = Path(__file__).resolve().parent.parent
    for rel_path in ("site/index.html", "site/pro/index.html"):
        html = (repo_root / rel_path).read_text(encoding="utf-8")
        assert VIDEO_TUTORIALS_URL in html, f"Missing playlist URL in {rel_path}"
        assert YOUTUBE_CHANNEL_URL in html, f"Missing channel URL in {rel_path}"

    main_html = (repo_root / "site/index.html").read_text(encoding="utf-8")
    assert 'id="tutorials"' in main_html
    assert 'id="tutorial-player"' in main_html


def test_on_video_tutorials_clicked_opens_url_and_falls_back(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """on_video_tutorials_clicked opens external URL or falls back to Starter Tutorials."""
    from types import SimpleNamespace

    from EstiSketch import main as main_mod

    opened: list[str] = []
    help_calls: list[str | None] = []

    def _make_app(cfg_url: str) -> object:
        return SimpleNamespace(
            config=SimpleNamespace(VIDEO_TUTORIALS_URL=cfg_url),
            window=None,
            on_help_clicked=lambda _btn, initial_page=None: help_calls.append(initial_page),
        )

    # Configured default URL succeeds via open_external_url.
    monkeypatch.setattr(
        main_mod, "open_external_url", lambda url, _win: opened.append(url) or True
    )
    main_mod.EstimatorApp.on_video_tutorials_clicked(_make_app(""))
    assert opened == [VIDEO_TUTORIALS_URL]
    assert help_calls == []

    # When external launch fails, fall back to in-app Starter Tutorials.
    opened.clear()
    monkeypatch.setattr(
        main_mod, "open_external_url", lambda url, _win: opened.append(url) or False
    )
    main_mod.EstimatorApp.on_video_tutorials_clicked(_make_app(""))
    assert opened == [VIDEO_TUTORIALS_URL]
    assert help_calls == ["tutorials"]

    # When VIDEO_TUTORIALS_URL is empty, jump straight to in-app Starter Tutorials.
    opened.clear()
    help_calls.clear()
    monkeypatch.setattr(main_mod, "VIDEO_TUTORIALS_URL", "")
    main_mod.EstimatorApp.on_video_tutorials_clicked(_make_app(""))
    assert opened == []
    assert help_calls == ["tutorials"]
