"""Regression tests for Stage 5 smart guides and polar object snap tracking."""

from __future__ import annotations

import math
import os
import sys
from types import SimpleNamespace

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from EstiSketch import config  # noqa: E402
from EstiSketch.components import Wall  # noqa: E402
from EstiSketch.geometry.smart_guides import (  # noqa: E402
    MAX_TRACK_ANCHORS,
    POLAR_ANGLE_PRESETS,
    PolarTracker,
    compute_equal_spacing_snap,
    rotated_aabb,
)
from EstiSketch.settings_schema import SETTINGS_PAGES, normalize_settings  # noqa: E402
from EstiSketch.snapping_manager import SnappingManager  # noqa: E402
from EstiSketch.ui.command_registry import build_command_catalog  # noqa: E402


def _make_cfg(**overrides: object) -> SimpleNamespace:
    data = dict(config.DEFAULT_SETTINGS)
    data.update(overrides)
    return SimpleNamespace(**data)


def test_rotated_aabb_and_early_outs() -> None:
    assert rotated_aabb(10.0, 20.0, 0.0, 0.0, 45.0) == (10.0, 20.0, 10.0, 20.0)
    x0, y0, x1, y1 = rotated_aabb(100.0, 50.0, 20.0, 10.0, 90.0)
    assert x0 == pytest.approx(95.0)
    assert x1 == pytest.approx(105.0)
    assert y0 == pytest.approx(40.0)
    assert y1 == pytest.approx(60.0)

    # Fewer than two peers exits early without snapping.
    res = compute_equal_spacing_snap(50.0, 50.0, 12.0, 12.0, [(0.0, 44.0, 12.0, 56.0)])
    assert res.snapped is False
    assert res.guides == ()
    assert res.snapped_pos == (50.0, 50.0)


def test_compute_equal_spacing_between_and_repeat_x_y() -> None:
    # Two horizontal peers: A=[0..20], B=[80..100] -> midpoint x=50, gap=(60-20)/2=20
    peers_x = [(0.0, 0.0, 20.0, 20.0), (80.0, 0.0, 100.0, 20.0)]
    mid = compute_equal_spacing_snap(52.0, 10.0, 20.0, 20.0, peers_x, tolerance_in=4.0)
    assert mid.snapped is True
    assert mid.snapped_pos[0] == pytest.approx(50.0)
    assert mid.guides[0].axis == "x"
    assert mid.guides[0].gap_in == pytest.approx(20.0)
    assert mid.guides[0].label.startswith("= ")

    # Repeat right: gap between A and B is 60 -> next item center at 100 + 60 + 10 = 170
    rep_r = compute_equal_spacing_snap(168.0, 10.0, 20.0, 20.0, peers_x, tolerance_in=4.0)
    assert rep_r.snapped is True
    assert rep_r.snapped_pos[0] == pytest.approx(170.0)
    assert rep_r.guides[0].gap_in == pytest.approx(60.0)

    # Repeat left: next item center at 0 - 60 - 10 = -70
    rep_l = compute_equal_spacing_snap(-67.5, 10.0, 20.0, 20.0, peers_x, tolerance_in=4.0)
    assert rep_l.snapped is True
    assert rep_l.snapped_pos[0] == pytest.approx(-70.0)

    # Axis restriction blocks X snapping when locked to a vertical wall.
    blocked = compute_equal_spacing_snap(
        52.0, 10.0, 20.0, 20.0, peers_x, tolerance_in=4.0, allow_x=False, allow_y=True
    )
    assert blocked.snapped is False

    # Out-of-band peers are ignored.
    far_peers = [(0.0, 300.0, 20.0, 320.0), (80.0, 300.0, 100.0, 320.0)]
    far_res = compute_equal_spacing_snap(50.0, 10.0, 20.0, 20.0, far_peers, tolerance_in=4.0)
    assert far_res.snapped is False

    # Simultaneous X and Y equal-spacing snap for zero-width point/column style bounds.
    cross_peers = [
        (0.0, 100.0, 10.0, 110.0),
        (90.0, 100.0, 100.0, 110.0),
        (45.0, 50.0, 55.0, 60.0),
        (45.0, 150.0, 55.0, 160.0),
    ]
    both = compute_equal_spacing_snap(51.5, 103.5, 10.0, 10.0, cross_peers, tolerance_in=4.0)
    assert both.snapped is True
    assert both.snapped_pos == pytest.approx((50.0, 105.0))
    assert {g.axis for g in both.guides} == {"x", "y"}


def test_polar_tracker_single_ray_intersection_and_lru() -> None:
    tracker = PolarTracker()
    tracker.acquire_point((0.0, 0.0))
    tracker.acquire_point((0.0, 0.0))  # deduplicated
    assert len(tracker.anchors) == 1

    # Single 45-degree ray tracking off acquired anchor (0, 0)
    pt, kind, guide = tracker.track_point(
        98.5, 100.0, base_pt=None, increment_deg=45.0, tolerance_in=4.0
    )
    assert kind == "polar_track"
    assert guide is not None
    assert guide.kind == "polar"
    assert guide.angle_deg == pytest.approx(45.0)
    assert math.hypot(pt[0] - pt[1], 0.0) == pytest.approx(0.0, abs=1e-4)

    # Two-anchor intersection: (0, 0) along 0° and (100, 100) along 270° -> (100, 0)
    tracker.acquire_point((100.0, 100.0))
    ipt, ikind, iguide = tracker.track_point(
        101.0, 1.5, base_pt=None, increment_deg=45.0, tolerance_in=4.0
    )
    assert ikind == "polar_intersect"
    assert iguide is not None
    assert iguide.kind == "polar_intersect"
    assert ipt == pytest.approx((100.0, 0.0), abs=1e-3)
    assert iguide.secondary_anchor is not None

    # LRU cap
    for idx in range(5):
        tracker.acquire_point((idx * 20.0, 0.0))
    assert len(tracker.anchors) == MAX_TRACK_ANCHORS
    assert tracker.anchors[-1] == (80.0, 0.0)

    tracker.clear()
    assert tracker.anchors == ()


def test_snapping_manager_polar_acquisition_and_config_sync() -> None:
    cfg = _make_cfg(
        SNAP_ENABLED=True,
        SNAP_THRESHOLD=5.0,
        SNAP_TO_ANGLE_INCREMENT=30.0,
        ENABLE_SMART_GUIDES=True,
        ENABLE_POLAR_TRACKING=True,
    )
    sm = SnappingManager(
        snap_enabled=True,
        snap_threshold=5.0,
        config=cfg,
    )
    w1 = Wall((0.0, 0.0), (100.0, 0.0), width=5.5, height=96.0, identifier="w1")
    w2 = Wall((100.0, 100.0), (200.0, 100.0), width=5.5, height=96.0, identifier="w2")

    # Snap near endpoint acquires anchor (100, 0).
    pt1, st1 = sm.snap_point(101.0, 0.5, 101.0, 0.5, [w1, w2], [])
    assert st1 == "endpoint"
    assert pt1 == (100.0, 0.0)
    assert (100.0, 0.0) in sm.polar_tracker.anchors

    # Snap near second endpoint acquires (100, 100) then check 30° ray off (100, 0).
    rad30 = math.radians(30.0)
    tx = 100.0 + 80.0 * math.cos(rad30)
    ty = 0.0 + 80.0 * math.sin(rad30)
    pt_ray, kind_ray = sm.snap_to_polar_tracking(tx + 0.5, ty - 0.5, 0.0, 0.0)
    assert kind_ray == "polar_track"
    assert math.hypot(pt_ray[0] - tx, pt_ray[1] - ty) < 1.5

    # Disable toggles via config and sync.
    cfg.ENABLE_SMART_GUIDES = False
    cfg.ENABLE_POLAR_TRACKING = False
    sm.sync_from_config()
    assert sm.smart_guides_enabled is False
    assert sm.polar_tracking_enabled is False
    assert sm.snap_to_polar_tracking(tx, ty, 0.0, 0.0)[1] == "none"
    sg = sm.snap_smart_guides(
        50.0, 10.0, 20.0, 20.0, [(0.0, 0.0, 20.0, 20.0), (80.0, 0.0, 100.0, 20.0)]
    )
    assert sg.snapped is False
    assert sm.smart_guides == ()

    sm.clear_tracking()
    assert sm.polar_tracker.anchors == ()
    assert sm.polar_track_guide is None


def test_settings_schema_and_command_registry() -> None:
    assert config.DEFAULT_SETTINGS["ENABLE_SMART_GUIDES"] is True
    assert config.DEFAULT_SETTINGS["ENABLE_POLAR_TRACKING"] is True

    snap_page = next(p for p in SETTINGS_PAGES if p.page_id == "snapping")
    keys = {f.key for g in snap_page.groups for f in g.fields}
    assert "ENABLE_SMART_GUIDES" in keys
    assert "ENABLE_POLAR_TRACKING" in keys

    norm = normalize_settings(
        {"ENABLE_SMART_GUIDES": False, "ENABLE_POLAR_TRACKING": False},
        config.DEFAULT_SETTINGS,
    )
    assert norm["ENABLE_SMART_GUIDES"] is False
    assert norm["ENABLE_POLAR_TRACKING"] is False

    calls: list[tuple[str, object | None]] = []
    app = SimpleNamespace(
        view_mode="2d",
        config=_make_cfg(),
        canvas=SimpleNamespace(tool_mode="pointer", selected_items=[]),
        viewport_3d=None,
        toggle_snapping=lambda: calls.append(("snap", None)),
        toggle_smart_guides=lambda: calls.append(("smart", None)),
        toggle_polar_tracking=lambda: calls.append(("polar", None)),
        set_polar_angle_increment=lambda deg: calls.append(("angle", deg)),
    )
    catalog = {cmd.command_id: cmd for cmd in build_command_catalog(app)}
    assert "snap.toggle" in catalog
    assert "snap.toggle_smart_guides" in catalog
    assert "snap.toggle_polar_tracking" in catalog
    assert "snap.polar_angle.15" in catalog
    assert "snap.polar_angle.45" in catalog

    catalog["snap.toggle"].callback()
    catalog["snap.toggle_smart_guides"].callback()
    catalog["snap.toggle_polar_tracking"].callback()
    catalog["snap.polar_angle.15"].callback()
    assert calls == [
        ("snap", None),
        ("smart", None),
        ("polar", None),
        ("angle", 15.0),
    ]


def test_cairo_overlays_render_and_omit_when_printing() -> None:
    gi = pytest.importorskip("gi")
    gi.require_version("Gtk", "4.0")
    import cairo

    from EstiSketch.Canvas.canvas_draw import CanvasDrawMixin

    cfg = _make_cfg(ENABLE_SMART_GUIDES=True, ENABLE_POLAR_TRACKING=True)
    sm = SnappingManager(snap_enabled=True, snap_threshold=5.0, config=cfg)
    sm.polar_tracker.acquire_point((20.0, 20.0))
    _pt, _kind, guide = sm.polar_tracker.track_point(
        100.0, 100.0, None, increment_deg=45.0, tolerance_in=6.0
    )
    sm.polar_track_guide = guide
    sm.snap_smart_guides(
        50.0, 50.0, 20.0, 20.0, [(0.0, 40.0, 20.0, 60.0), (80.0, 40.0, 100.0, 60.0)]
    )

    class _DummyCanvas(CanvasDrawMixin):
        def __init__(self) -> None:
            self.zoom = 1.0
            self.snap_manager = sm

    dc = _DummyCanvas()

    surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, 320, 240)
    cr = cairo.Context(surface)
    cr.save()
    dc.draw_polar_tracking_guides(cr, 2.0, printing=False)
    dc.draw_smart_guides(cr, 2.0, printing=False)
    cr.restore()
    assert any(b != 0 for b in bytes(surface.get_data()))

    print_surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, 320, 240)
    pcr = cairo.Context(print_surface)
    dc.draw_polar_tracking_guides(pcr, 2.0, printing=True)
    dc.draw_smart_guides(pcr, 2.0, printing=True)
    assert all(b == 0 for b in bytes(print_surface.get_data()))


def test_status_bar_snap_popover_sync_and_callbacks() -> None:
    gi = pytest.importorskip("gi")
    gi.require_version("Gtk", "4.0")
    from EstiSketch.main import EstimatorApp

    cfg = _make_cfg(
        SNAP_ENABLED=True,
        ENABLE_SMART_GUIDES=True,
        ENABLE_POLAR_TRACKING=True,
        SNAP_TO_ANGLE_INCREMENT=22.5,
    )
    events: list[str] = []
    sm = SnappingManager(snap_enabled=True, snap_threshold=4.0, config=cfg)
    app = EstimatorApp.__new__(EstimatorApp)
    app.config = cfg
    app.canvas = SimpleNamespace(
        snap_manager=sm,
        emit=lambda sig, *_a: events.append(sig),
        queue_draw=lambda: events.append("redraw"),
    )
    app._is_demo_active = lambda: True  # avoid writing user settings.json
    app.on_settings_clicked = lambda _b, initial_page_id=None: events.append(
        f"settings:{initial_page_id}"
    )

    app._build_snap_quick_popover()
    assert "22.5°" in app.snap_menu_btn.get_label()
    assert app.snap_smart_guides_check.get_active() is True
    assert app.snap_polar_check.get_active() is True

    app.snap_polar_angle_dropdown.set_selected(POLAR_ANGLE_PRESETS.index(30.0))
    assert cfg.SNAP_TO_ANGLE_INCREMENT == 30.0
    assert sm._last_angle_increment == 30.0
    assert "30°" in app.snap_menu_btn.get_label()

    app.toggle_smart_guides()
    assert cfg.ENABLE_SMART_GUIDES is False
    assert sm.smart_guides_enabled is False

    app.toggle_snapping()
    assert cfg.SNAP_ENABLED is False
    assert app.snap_menu_btn.get_label() == "Snap: Off"
    assert app.snap_smart_guides_check.get_sensitive() is False
    assert app.snap_polar_angle_dropdown.get_sensitive() is False

    app._on_snap_popover_open_settings(None)
    # Drain GLib idle callback scheduled after popover popdown.
    from gi.repository import GLib

    ctx = GLib.MainContext.default()
    while ctx.pending():
        ctx.iteration(False)
    assert "settings:snapping" in events


def test_settings_dialog_reopens_cleanly_after_response_destroy() -> None:
    gi = pytest.importorskip("gi")
    gi.require_version("Gtk", "4.0")
    from gi.repository import GLib, Gtk
    from EstiSketch.main import EstimatorApp

    cfg = _make_cfg()
    app = EstimatorApp.__new__(EstimatorApp)
    app.config = cfg
    app.plugin_context = None
    app.window = Gtk.Window(title="Main")
    app.recent_files = []
    app.canvas = SimpleNamespace(
        snap_manager=SnappingManager(snap_enabled=True, snap_threshold=4.0, config=cfg),
        emit=lambda *_a: None,
        queue_draw=lambda: None,
    )
    app._build_snap_quick_popover()

    try:
        app.on_settings_clicked(None, initial_page_id="snapping")
        first = app._settings_dialog
        assert isinstance(first, Gtk.Dialog)
        app.on_settings_response(first, Gtk.ResponseType.CANCEL)
        assert app._settings_dialog is None

        # Reopening via the snapping popover creates a brand new dialog.
        app._on_snap_popover_open_settings(None)
        ctx = GLib.MainContext.default()
        while ctx.pending():
            ctx.iteration(False)
        second = app._settings_dialog
        assert isinstance(second, Gtk.Dialog)
        assert second is not first
        app.on_settings_response(second, Gtk.ResponseType.CANCEL)
        assert app._settings_dialog is None
    finally:
        app.window.close()
