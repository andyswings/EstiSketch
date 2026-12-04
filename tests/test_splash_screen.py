"""Tests for startup splash screen resources, configuration, and GTK widget."""

from __future__ import annotations

from pathlib import Path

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
