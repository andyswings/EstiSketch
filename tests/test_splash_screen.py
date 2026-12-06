"""Tests for startup splash screen resources, configuration, and GTK widget."""

from __future__ import annotations

from pathlib import Path

import cairo
import gi
import pytest

gi.require_version("GdkPixbuf", "2.0")
gi.require_version("Gtk", "4.0")
from gi.repository import GdkPixbuf, Gtk  # noqa: E402

from EstiSketch import config  # noqa: E402
from EstiSketch.Dialogs.splash_screen import (  # noqa: E402
    SplashScreen,
    get_splash_image_path,
)
from EstiSketch.plugins import (  # noqa: E402
    BrandingSpec,
    PluginContext,
    discover_startup_branding,
)
from EstiSketch.settings_schema import all_exposed_setting_keys  # noqa: E402


def test_splash_image_optimized_and_relocated() -> None:
    """Bundled splash image lives in Resources/splash.jpeg and old giant file is gone."""
    splash_path = get_splash_image_path()
    assert splash_path.is_file()
    assert splash_path.name == "splash.jpeg"
    assert splash_path.parent.name == "Resources"
    assert splash_path.stat().st_size < 500_000

    old_path = Path(splash_path).resolve().parent.parent / "Icons" / "EstiSketch_Splash.jpeg"
    assert not old_path.exists()

    pixbuf = GdkPixbuf.Pixbuf.new_from_file(str(splash_path))
    assert pixbuf is not None
    assert pixbuf.get_width() <= 1024


def test_splash_setting_in_defaults_and_schema() -> None:
    """SHOW_SPLASH_SCREEN defaults to True and is exposed in Settings UI schema."""
    assert config.DEFAULT_SETTINGS["SHOW_SPLASH_SCREEN"] is True
    assert "SHOW_SPLASH_SCREEN" in all_exposed_setting_keys()


def test_splash_screen_widget_progress_updates() -> None:
    """SplashScreen updates progress/status cleanly when a GTK display is available."""
    initialized = Gtk.init_check()
    if not initialized:
        pytest.skip("No display available for GTK widget instantiation")

    splash = SplashScreen()
    try:
        assert splash.progress == 0.0
        splash.set_progress(0.45, "Loading add-ons and plugins...")
        assert math_close(splash.progress, 0.45)
        assert splash.status_text == "Loading add-ons and plugins..."

        splash.set_progress(-0.25, "Clamped low")
        assert splash.progress == 0.0
        splash.set_progress(1.5, "Ready")
        assert splash.progress == 1.0
    finally:
        splash.close()


def math_close(a: float, b: float) -> bool:
    return abs(a - b) < 1e-6


def _write_sample_png(dest: Path) -> Path:
    surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, 32, 32)
    surf.write_to_png(str(dest))
    return dest


def test_branding_spec_priority_resolution() -> None:
    """PluginContext.active_branding returns highest-priority registered BrandingSpec."""
    ctx = PluginContext()
    assert ctx.active_branding() is None

    ctx.register_branding(BrandingSpec(app_title="Basic Brand", priority=10))
    ctx.register_branding(BrandingSpec(app_title="EstiSketch Pro", priority=100))
    active = ctx.active_branding()
    assert active is not None
    assert active.app_title == "EstiSketch Pro"
    assert active.priority == 100


def test_discover_startup_branding_respects_disabled_plugins(tmp_path: Path) -> None:
    """discover_startup_branding loads plugin branding and reverts to None when disabled."""
    plugins_dir = tmp_path / "plugins"
    plugins_dir.mkdir()
    custom_splash = _write_sample_png(tmp_path / "pro_splash.png")
    custom_icon = _write_sample_png(tmp_path / "pro_icon.png")

    (plugins_dir / "mock_pro.py").write_text(
        "from EstiSketch.plugins import BrandingSpec, PluginMetadata\n"
        "class MockPro:\n"
        "    metadata = PluginMetadata(plugin_id='mock.pro', name='Mock Pro', version='1.0.0')\n"
        "    def get_branding(self):\n"
        "        return BrandingSpec(\n"
        "            app_title='EstiSketch Pro',\n"
        f"            splash_image_path={str(custom_splash)!r},\n"
        f"            app_icon_path={str(custom_icon)!r},\n"
        "            app_icon_name='mock_pro_icon',\n"
        "            priority=100,\n"
        "        )\n"
        "    def register(self, ctx):\n"
        "        pass\n"
        "def create_plugin():\n"
        "    return MockPro()\n",
        encoding="utf-8",
    )

    spec = discover_startup_branding(
        disabled_plugins=set(),
        user_plugins_dir=plugins_dir,
        include_entry_points=False,
        include_user_dir=True,
    )
    assert spec is not None
    assert spec.app_title == "EstiSketch Pro"
    assert spec.splash_image_path == str(custom_splash)
    assert spec.app_icon_name == "mock_pro_icon"

    reverted = discover_startup_branding(
        disabled_plugins={"mock.pro"},
        user_plugins_dir=plugins_dir,
        include_entry_points=False,
        include_user_dir=True,
    )
    assert reverted is None


def test_splash_screen_custom_branding_and_free_fallback(tmp_path: Path) -> None:
    """SplashScreen applies valid BrandingSpec assets and falls back cleanly to Free."""
    if not Gtk.init_check():
        pytest.skip("No display available for GTK widget instantiation")

    custom_splash = _write_sample_png(tmp_path / "splash_pro.png")
    custom_icon = _write_sample_png(tmp_path / "estisketch_pro.png")
    pro_branding = BrandingSpec(
        app_title="EstiSketch Pro",
        splash_image_path=str(custom_splash),
        app_icon_path=str(custom_icon),
        app_icon_name="estisketch_pro",
        priority=100,
    )

    pro_splash = SplashScreen(branding=pro_branding)
    try:
        assert pro_splash.app_title == "EstiSketch Pro"
        assert pro_splash.get_title() == "EstiSketch Pro"
        assert pro_splash.splash_image_path == custom_splash
        assert pro_splash.status_text == "Starting EstiSketch Pro..."
        assert pro_splash.get_icon_name() == "estisketch_pro"
    finally:
        pro_splash.close()

    # Missing override file falls back cleanly to bundled Free splash image.
    missing_splash = get_splash_image_path(tmp_path / "does_not_exist.png")
    assert missing_splash == get_splash_image_path()

    free_splash = SplashScreen(branding=None)
    try:
        assert free_splash.app_title == "EstiSketch"
        assert free_splash.splash_image_path == get_splash_image_path()
        assert free_splash.status_text == "Starting EstiSketch..."
    finally:
        free_splash.close()
