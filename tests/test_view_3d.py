"""Tests for the GTK4 Viewport3DWidget, HUD controls, and .glb export integration."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import cairo  # noqa: E402
import gi

gi.require_version("Gdk", "4.0")
gi.require_version("Gtk", "4.0")
from gi.repository import Gdk, Gtk  # noqa: E402
import numpy as np  # noqa: E402
import pytest  # noqa: E402

from EstiSketch import config, native_3d  # noqa: E402
from EstiSketch.Canvas import canvas_area  # noqa: E402
from EstiSketch.View3D import Viewport3DWidget  # noqa: E402
from EstiSketch.project_io import open_project  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parent.parent
SIMPLE_HOUSE_XML = REPO_ROOT / "tests" / "fixtures" / "simple_house.xml"


def _require_gtk_display() -> None:
    if not Gtk.init_check():
        pytest.skip("GTK4 display not available")


def test_viewport_3d_widget_sync_and_controls(tmp_path: Path) -> None:
    _require_gtk_display()
    cfg = SimpleNamespace(**config.DEFAULT_SETTINGS)
    canvas = canvas_area.create_canvas_area(cfg)
    open_project(canvas, str(SIMPLE_HOUSE_XML))

    exported: list[str] = []
    widget = Viewport3DWidget(canvas, on_export_glb=lambda: exported.append("clicked"))
    widget.sync_from_canvas()

    if not native_3d.is_native_3d_available():
        assert widget._gl_error is not None  # noqa: SLF001
        return

    session = widget._ensure_session()  # noqa: SLF001
    assert session is not None
    assert session.entity_count() > 0

    session.set_camera_mode("walkthrough")
    session.walk_move(1.0, 0.2, 0.0)
    session.set_camera_mode("orbit")
    session.orbit_drag(15.0, -5.0)
    session.pan_drag(10.0, 10.0)
    session.zoom_scroll(1.0)
    session.set_camera_preset("top")
    session.set_render_style("clay")
    session.set_time_of_day(16.0)
    session.set_dollhouse_level(None)
    session.set_auto_hide_roofs(True)

    out_glb = tmp_path / "viewport_out.glb"
    written = widget.export_glb_to_path(str(out_glb))
    assert written > 20
    assert out_glb.is_file()


def test_viewport_3d_hud_panels_non_modal_and_dismiss_cleanly() -> None:
    """HUD dropdown controls use non-modal overlay panels that dismiss on outside clicks/Escape."""
    _require_gtk_display()
    cfg = SimpleNamespace(**config.DEFAULT_SETTINGS)
    canvas = canvas_area.create_canvas_area(cfg)
    widget = Viewport3DWidget(canvas, on_export_image=lambda: None)

    hud_buttons = (
        widget._brush_btn,  # noqa: SLF001
        widget._camera_btn,  # noqa: SLF001
        widget._floors_btn,  # noqa: SLF001
        widget._display_btn,  # noqa: SLF001
        widget._export_btn,  # noqa: SLF001
    )
    for btn in hud_buttons:
        assert not isinstance(btn, Gtk.MenuButton)
        assert isinstance(btn, Gtk.ToggleButton)
        assert not btn.get_active()

    assert widget._is_hud_panel_open() is False  # noqa: SLF001

    widget._camera_btn.set_active(True)  # noqa: SLF001
    assert widget._is_hud_panel_open() is True  # noqa: SLF001
    assert widget._hud_panel_stack.get_visible_child_name() == "camera"  # noqa: SLF001

    widget._display_btn.set_active(True)  # noqa: SLF001
    assert widget._camera_btn.get_active() is False  # noqa: SLF001
    assert widget._display_btn.get_active() is True  # noqa: SLF001
    assert widget._hud_panel_stack.get_visible_child_name() == "display"  # noqa: SLF001

    assert widget._dismiss_hud_panel_if_outside(widget._style_combo) is False  # noqa: SLF001
    assert widget._is_hud_panel_open() is True  # noqa: SLF001
    assert widget._dismiss_hud_panel_if_outside(widget._display_btn) is False  # noqa: SLF001
    assert widget._is_hud_panel_open() is True  # noqa: SLF001
    assert widget._dismiss_hud_panel_if_outside(widget._gl_area) is True  # noqa: SLF001
    assert widget._is_hud_panel_open() is False  # noqa: SLF001
    assert widget._display_btn.get_active() is False  # noqa: SLF001

    widget._floors_btn.set_active(True)  # noqa: SLF001
    assert widget._is_hud_panel_open() is True  # noqa: SLF001
    assert widget._on_key_pressed(  # noqa: SLF001
        None, Gdk.KEY_Escape, 0, Gdk.ModifierType(0)
    ) is True
    assert widget._is_hud_panel_open() is False  # noqa: SLF001
    assert widget._floors_btn.get_active() is False  # noqa: SLF001

    widget._export_btn.set_active(True)  # noqa: SLF001
    assert widget._is_hud_panel_open() is True  # noqa: SLF001
    widget._on_unmap(widget)  # noqa: SLF001
    assert widget._is_hud_panel_open() is False  # noqa: SLF001
    assert widget._export_btn.get_active() is False  # noqa: SLF001


def test_format_native_3d_unavailable_message_variants() -> None:
    """Fallback guidance adapts to source checkouts, packaged installs, and GLIBC errors."""
    src_msg, src_cmd = native_3d.format_native_3d_unavailable_message(
        "No module named 'EstiSketch._native_3d'",
        source_checkout=True,
    )
    assert src_cmd == "python3 packaging/build_native_3d.py"
    assert "cargo" in src_msg.lower()
    assert "2D drafting" in src_msg
    assert "No module named 'EstiSketch._native_3d'" in src_msg

    pkg_msg, pkg_cmd = native_3d.format_native_3d_unavailable_message(
        "cannot locate _native_3d",
        source_checkout=False,
    )
    assert pkg_cmd is None
    assert "build_native_3d.py" not in pkg_msg
    assert "reinstalling" in pkg_msg.lower()

    glibc_msg, glibc_cmd = native_3d.format_native_3d_unavailable_message(
        "/lib/x86_64-linux-gnu/libc.so.6: version `GLIBC_2.39' not found",
        source_checkout=False,
    )
    assert glibc_cmd is None
    assert "GLIBC" in glibc_msg
    assert "AppImage" in glibc_msg
    assert "build_native_3d.py" not in glibc_msg

    outdated_msg, outdated_cmd = native_3d.format_native_3d_unavailable_message(
        "Outdated _native_3d binary: NativeSceneSession is missing required methods "
        "(set_ground_plane_enabled). Rebuild the native 3D extension.",
        source_checkout=True,
    )
    assert outdated_cmd == "python3 packaging/build_native_3d.py"
    assert "out of date" in outdated_msg.lower()
    assert "rebuild" in outdated_msg.lower()
    assert "cargo" in outdated_msg.lower()
    assert "2D drafting" in outdated_msg


def test_validate_native_module_detects_missing_methods() -> None:
    """Native module validation flags missing session class or outdated session methods."""
    missing_cls_err = native_3d._validate_native_module(SimpleNamespace())  # noqa: SLF001
    assert missing_cls_err is not None
    assert "NativeSceneSession" in missing_cls_err

    incomplete_methods = {
        name: (lambda *_args, **_kwargs: None)
        for name in native_3d._REQUIRED_SESSION_METHODS  # noqa: SLF001
        if name != "set_ground_plane_enabled"
    }
    incomplete_session = type("DummySession", (), incomplete_methods)
    missing_method_err = native_3d._validate_native_module(  # noqa: SLF001
        SimpleNamespace(NativeSceneSession=incomplete_session)
    )
    assert missing_method_err is not None
    assert "Outdated _native_3d binary" in missing_method_err
    assert "set_ground_plane_enabled" in missing_method_err

    complete_methods = {
        name: (lambda *_args, **_kwargs: None)
        for name in native_3d._REQUIRED_SESSION_METHODS  # noqa: SLF001
    }
    complete_session = type("CompleteSession", (), complete_methods)
    assert (
        native_3d._validate_native_module(  # noqa: SLF001
            SimpleNamespace(NativeSceneSession=complete_session)
        )
        is None
    )


def test_viewport_fallback_banner_is_selectable_and_exposes_copy_buttons() -> None:
    """Fallback overlay labels are selectable and toggle the Copy Command button."""
    _require_gtk_display()
    cfg = SimpleNamespace(**config.DEFAULT_SETTINGS)
    canvas = canvas_area.create_canvas_area(cfg)
    widget = Viewport3DWidget(canvas)

    widget._show_fallback(  # noqa: SLF001
        "Build needed", command="python3 packaging/build_native_3d.py"
    )
    assert widget._fallback_box.get_visible() is True  # noqa: SLF001
    assert widget._fallback_label.get_selectable() is True  # noqa: SLF001
    assert widget._fallback_cmd_label.get_selectable() is True  # noqa: SLF001
    assert widget._fallback_cmd_label.get_visible() is True  # noqa: SLF001
    assert widget._fallback_copy_cmd_btn.get_visible() is True  # noqa: SLF001
    assert widget._fallback_copy_details_btn.get_visible() is True  # noqa: SLF001

    widget._show_fallback("Packaged failure", command=None)  # noqa: SLF001
    assert widget._fallback_cmd_label.get_visible() is False  # noqa: SLF001
    assert widget._fallback_copy_cmd_btn.get_visible() is False  # noqa: SLF001
    assert widget._fallback_copy_details_btn.get_visible() is True  # noqa: SLF001


def test_viewport_3d_activates_software_fallback_on_gl_error() -> None:
    """When OpenGL is unavailable, Viewport3DWidget switches cleanly to CPU software rendering."""
    _require_gtk_display()
    if not native_3d.is_native_3d_available():
        pytest.skip("compiled _native_3d extension unavailable")

    cfg = SimpleNamespace(**config.DEFAULT_SETTINGS)
    canvas = canvas_area.create_canvas_area(cfg)
    open_project(canvas, str(SIMPLE_HOUSE_XML))
    widget = Viewport3DWidget(canvas)

    reason = "gdk-gl-error-quark: No GL implementation is available (0)"
    assert widget._activate_software_fallback(reason) is True  # noqa: SLF001
    assert widget.is_software_mode is True
    assert widget._gl_error is None  # noqa: SLF001
    assert widget._fallback_box.get_visible() is False  # noqa: SLF001
    assert widget._sw_badge.get_visible() is True  # noqa: SLF001
    assert widget._surface_stack.get_visible_child_name() == "software"  # noqa: SLF001

    surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, 320, 240)
    cr = cairo.Context(surface)
    widget._on_sw_draw(widget._sw_area, cr, 320, 240)  # noqa: SLF001
    surface.flush()
    buf = np.frombuffer(surface.get_data(), dtype=np.uint8).reshape((240, 320, 4))
    unique_rgb = {tuple(buf[y, x, :3].tolist()) for y in range(0, 240, 8) for x in range(0, 320, 8)}
    assert len(unique_rgb) > 20


def test_viewport_3d_env_override_forces_software_mode(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """ESTISKETCH_3D_BACKEND=software forces the built-in CPU fallback immediately."""
    _require_gtk_display()
    if not native_3d.is_native_3d_available():
        pytest.skip("compiled _native_3d extension unavailable")

    monkeypatch.setenv("ESTISKETCH_3D_BACKEND", "software")
    cfg = SimpleNamespace(**config.DEFAULT_SETTINGS)
    canvas = canvas_area.create_canvas_area(cfg)
    widget = Viewport3DWidget(canvas)
    assert widget.is_software_mode is True
    assert widget._sw_badge.get_visible() is True  # noqa: SLF001
    assert widget._surface_stack.get_visible_child_name() == "software"  # noqa: SLF001


def test_viewport_3d_keeps_gl_realized_and_deduplicates_asset_roots(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Keeping Viewport3DWidget attached across toggles preserves GL; asset roots dedupe."""
    _require_gtk_display()
    if not native_3d.is_native_3d_available():
        pytest.skip("compiled _native_3d extension unavailable")

    from gi.repository import GLib

    cfg = SimpleNamespace(**config.DEFAULT_SETTINGS)
    canvas = canvas_area.create_canvas_area(cfg)
    open_project(canvas, str(SIMPLE_HOUSE_XML))
    widget = Viewport3DWidget(canvas)

    # Deduplicating user asset roots avoids repeated add_asset_root calls unless forced.
    esk_dir = tmp_path / "esk_fixtures"
    esk_dir.mkdir()
    canvas._esk_user_fixtures_dir = str(esk_dir)  # noqa: SLF001

    real_session = widget._ensure_session()  # noqa: SLF001
    assert real_session is not None
    calls: list[str] = []

    class _SessionProxy:
        def add_asset_root(self, root: str) -> int:
            calls.append(root)
            return real_session.add_asset_root(root)

        def __getattr__(self, name: str) -> object:
            return getattr(real_session, name)

    monkeypatch.setattr(widget, "_session", _SessionProxy())
    widget.register_user_asset_roots()
    assert calls == [str(esk_dir)]
    widget.register_user_asset_roots()
    assert calls == [str(esk_dir)]
    widget.register_user_asset_roots(force=True)
    assert calls.count(str(esk_dir)) == 2
    monkeypatch.setattr(widget, "_session", real_session)

    # Deferring ORM encoding in Viewport3DWidget until export_glb_to_path.
    with native_3d._BUILTIN_CACHE_LOCK:  # noqa: SLF001
        native_3d._BUILTIN_ENCODED_CACHE.clear()  # noqa: SLF001
    widget.sync_from_canvas()
    assert len(native_3d._BUILTIN_ENCODED_CACHE) == 0  # noqa: SLF001
    glb_out = tmp_path / "lazy_enc.glb"
    assert widget.export_glb_to_path(str(glb_out)) > 20
    assert len(native_3d._BUILTIN_ENCODED_CACHE) == 45  # noqa: SLF001

    # Gtk.Paned visibility toggling (2D -> 3D -> 2D -> 3D) never triggers unrealize.
    win = Gtk.Window()
    win.set_default_size(640, 480)
    paned = Gtk.Paned(orientation=Gtk.Orientation.HORIZONTAL)
    dummy_2d = Gtk.DrawingArea()
    paned.set_start_child(dummy_2d)
    paned.set_end_child(widget)
    widget.set_visible(False)
    win.set_child(paned)

    events: list[str] = []
    widget._gl_area.connect("realize", lambda _a: events.append("realize"))  # noqa: SLF001
    widget._gl_area.connect("unrealize", lambda _a: events.append("unrealize"))  # noqa: SLF001

    win.present()
    loop = GLib.MainLoop()
    step = [0]

    def _tick() -> bool:
        idx = step[0]
        step[0] += 1
        if idx == 0:
            dummy_2d.set_visible(False)
            widget.set_visible(True)
            widget.ensure_synced_for_display()
        elif idx == 1:
            widget.set_visible(False)
            dummy_2d.set_visible(True)
        elif idx == 2:
            dummy_2d.set_visible(False)
            widget.set_visible(True)
            widget.ensure_synced_for_display()
        else:
            win.close()
            loop.quit()
            return False
        return True

    GLib.timeout_add(40, _tick)
    loop.run()
    # At most one realize and no unrealize before window closes.
    assert events.count("realize") <= 1
    assert events.count("unrealize") <= 1
