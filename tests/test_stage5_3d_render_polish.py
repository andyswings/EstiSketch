"""Tests for Stage 5 Photorealistic In-App 3D Rendering Polish."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gtk  # noqa: E402
import pytest  # noqa: E402

from EstiSketch import config, native_3d  # noqa: E402
from EstiSketch.Canvas import canvas_area  # noqa: E402
from EstiSketch.View3D import Viewport3DWidget  # noqa: E402
from EstiSketch.View3D.photo_render_dialog import (  # noqa: E402
    SUN_TIME_MAX_HOUR,
    SUN_TIME_MIN_HOUR,
    PhotoRenderDialog,
)
from EstiSketch.scene_ir import build_scene_ir_from_xml  # noqa: E402
from EstiSketch.settings_schema import SETTINGS_PAGES, normalize_settings  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parent.parent
DEMO_HOUSE_XML = REPO_ROOT / "tests" / "fixtures" / "house1_gable_2bed_1_5bath_1200sqft.xml"


def _require_gtk_display() -> None:
    if not Gtk.init_check():
        pytest.skip("GTK4 display not available")


def _make_canvas() -> object:
    cfg = SimpleNamespace(**config.DEFAULT_SETTINGS)
    return canvas_area.create_canvas_area(cfg)


@pytest.mark.skipif(
    not native_3d.is_native_3d_available(),
    reason="EstiSketch._native_3d extension is not compiled",
)
def test_native_session_render_polish_setters_and_software_render() -> None:
    """Verify new Rust FFI setters, validation, 2-point perspective, and dusk/dawn sky."""
    scene = build_scene_ir_from_xml(str(DEMO_HOUSE_XML))
    session = native_3d.create_native_session()
    session.load_scene(scene.to_json())
    session.set_camera_preset("iso")

    for quality in ("performance", "standard", "studio"):
        session.set_render_quality(quality)
    with pytest.raises(ValueError):
        session.set_render_quality("ultra_invalid")

    for mapper in ("aces", "agx", "reinhard"):
        session.set_tone_mapper(mapper)
    with pytest.raises(ValueError):
        session.set_tone_mapper("unknown_mapper")

    session.set_exposure_ev(0.0)
    session.set_crease_strength(0.10)
    session.set_interior_light_boost(1.5)

    # Software render with tilted pitch should differ when 2-point perspective is enabled.
    session.set_two_point_perspective(False)
    frame_standard = session.render_offscreen_rgba(96, 72)
    session.set_two_point_perspective(True)
    frame_two_point = session.render_offscreen_rgba(96, 72)
    assert len(frame_standard) == 96 * 72 * 4
    assert frame_standard != frame_two_point

    # Widened 05:00..22:00 solar hours produce distinct sky/lighting vs midday.
    session.set_two_point_perspective(False)
    session.set_time_of_day(13.5)
    frame_midday = session.render_offscreen_rgba(96, 72)
    session.set_time_of_day(5.0)
    frame_dawn = session.render_offscreen_rgba(96, 72)
    session.set_time_of_day(21.5)
    frame_night = session.render_offscreen_rgba(96, 72)
    assert frame_dawn != frame_midday
    assert frame_night != frame_midday


@pytest.mark.skipif(
    not native_3d.is_native_3d_available(),
    reason="EstiSketch._native_3d extension is not compiled",
)
def test_photo_render_post_process_dusk_and_pro_compat() -> None:
    """Verify RT new kwargs, live post-grading, and backwards-compatible Pro call."""
    scene = build_scene_ir_from_xml(str(DEMO_HOUSE_XML))
    session = native_3d.create_native_session()
    session.load_scene(scene.to_json())
    session.set_camera_preset("iso")

    w, h = 64, 48
    job = session.start_photo_render(
        w,
        h,
        samples=4,
        max_bounces=3,
        tile_size=16,
        exposure_ev=0.0,
        tone_mapper="aces",
        sun_time_of_day=20.5,
        seed=9,
        interior_light_boost=2.0,
        two_point_perspective=True,
    )
    progress = native_3d.parse_render_progress(job.wait_json())
    assert progress.is_done is True
    assert progress.error is None

    # Backwards-compatible 2-arg call matching EstiSketch Pro's Render Studio.
    base_rgba = job.copy_tonemapped_rgba(0.0, "aces")
    assert len(base_rgba) == w * h * 4

    # Live grading adjusts output without re-rendering.
    warm_rgba = job.copy_tonemapped_rgba(
        exposure_ev=0.0,
        tone_mapper="aces",
        bloom_strength=0.6,
        warmth=0.4,
        contrast=1.25,
    )
    cool_rgba = job.copy_tonemapped_rgba(
        exposure_ev=0.0,
        tone_mapper="aces",
        bloom_strength=0.0,
        warmth=-0.4,
        contrast=0.80,
    )
    assert warm_rgba != base_rgba
    assert cool_rgba != warm_rgba


def test_render_quality_default_and_settings_schema_normalization() -> None:
    """Verify RENDER_QUALITY_3D default, bounds normalization, and 6-page schema invariant."""
    assert config.DEFAULT_SETTINGS["RENDER_QUALITY_3D"] == "studio"
    assert len(SETTINGS_PAGES) == 6

    norm_valid = normalize_settings(
        {"RENDER_QUALITY_3D": "performance"},
        config.DEFAULT_SETTINGS,
    )
    assert norm_valid["RENDER_QUALITY_3D"] == "performance"

    norm_invalid = normalize_settings(
        {"RENDER_QUALITY_3D": "potato"},
        config.DEFAULT_SETTINGS,
    )
    assert norm_invalid["RENDER_QUALITY_3D"] == "studio"


def test_viewport_display_hud_controls_persistence_and_round_trip(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify Viewport3DWidget Display HUD polish controls, global save, and views.json state."""
    _require_gtk_display()
    cfg_file = tmp_path / "settings.json"
    monkeypatch.setattr(config, "CONFIG_FILE", str(cfg_file))

    canvas = _make_canvas()
    vp = Viewport3DWidget(canvas)

    # Sun scale spans 05:00..22:00.
    sun_adj = vp._sun_scale.get_adjustment()
    assert sun_adj.get_lower() == pytest.approx(5.0)
    assert sun_adj.get_upper() == pytest.approx(22.0)

    # Mutate all new Display HUD controls.
    vp.set_render_quality("standard", persist=True)
    assert vp.get_render_quality() == "standard"
    assert canvas.config.RENDER_QUALITY_3D == "standard"
    assert json.loads(cfg_file.read_text(encoding="utf-8"))["RENDER_QUALITY_3D"] == "standard"

    vp.set_exposure_ev(0.8)
    vp.set_tone_mapper("agx")
    vp.set_crease_strength(0.25)
    vp.set_two_point_perspective(True)
    vp.set_sun_time_hour(21.0)

    state = vp.get_view_state()
    assert state["exposure_ev"] == pytest.approx(0.8)
    assert state["tone_mapper"] == "agx"
    assert state["crease_strength"] == pytest.approx(0.25)
    assert state["two_point_perspective"] is True
    assert state["time_of_day"] == pytest.approx(21.0)

    # Round-trip into a fresh viewport.
    vp2 = Viewport3DWidget(_make_canvas())
    vp2.apply_view_state(state)
    assert vp2.get_exposure_ev() == pytest.approx(0.8)
    assert vp2.get_tone_mapper() == "agx"
    assert vp2.get_crease_strength() == pytest.approx(0.25)
    assert vp2.get_two_point_perspective() is True
    assert vp2.get_sun_time_hour() == pytest.approx(21.0)
    assert vp2._exposure_scale.get_value() == pytest.approx(0.8)
    assert vp2._crease_scale.get_value() == pytest.approx(25.0)
    assert vp2._two_point_btn.get_active() is True

    # Legacy views.json payload without new keys restores defaults safely.
    vp2.apply_view_state({"view_preset": "iso", "time_of_day": 14.0})
    assert vp2.get_exposure_ev() == pytest.approx(0.0)
    assert vp2.get_tone_mapper() == "aces"
    assert vp2.get_crease_strength() == pytest.approx(0.10)
    assert vp2.get_two_point_perspective() is False


def test_photo_render_dialog_local_state_and_apply_to_viewport(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify PhotoRenderDialog reads viewport non-destructively and pushes on Apply."""
    _require_gtk_display()
    monkeypatch.setattr(config, "CONFIG_FILE", str(tmp_path / "settings.json"))

    vp = Viewport3DWidget(_make_canvas())
    vp.set_sun_time_hour(16.5)
    vp.set_exposure_ev(-0.4)
    vp.set_tone_mapper("reinhard")
    vp.set_two_point_perspective(False)

    dlg = PhotoRenderDialog(None, vp)
    try:
        assert dlg._sun_scale.get_adjustment().get_lower() == pytest.approx(SUN_TIME_MIN_HOUR)
        assert dlg._sun_scale.get_adjustment().get_upper() == pytest.approx(SUN_TIME_MAX_HOUR)
        assert dlg._selected_sun_time() == pytest.approx(16.5)
        assert dlg._selected_exposure_ev() == pytest.approx(-0.4)
        assert dlg._selected_tone_mapper() == "reinhard"
        assert dlg._selected_two_point_perspective() is False
        assert dlg._selected_interior_light_boost() == pytest.approx(1.0)
        assert dlg._selected_bloom_strength() == pytest.approx(0.20)
        assert dlg._selected_warmth() == pytest.approx(0.0)
        assert dlg._selected_contrast() == pytest.approx(1.0)

        # Local edits must not mutate the live viewport before Apply.
        dlg._sun_scale.set_value(20.5)
        dlg._ev_scale.set_value(1.2)
        dlg._mapper_combo.set_selected(1)  # AgX
        dlg._two_point_btn.set_active(True)
        dlg._lights_scale.set_value(220.0)
        dlg._bloom_scale.set_value(45.0)
        dlg._warmth_scale.set_value(18.0)
        dlg._contrast_scale.set_value(115.0)

        assert vp.get_sun_time_hour() == pytest.approx(16.5)
        assert vp.get_exposure_ev() == pytest.approx(-0.4)
        assert vp.get_tone_mapper() == "reinhard"
        assert vp.get_two_point_perspective() is False

        assert dlg._selected_interior_light_boost() == pytest.approx(2.2)
        assert dlg._selected_bloom_strength() == pytest.approx(0.45)
        assert dlg._selected_warmth() == pytest.approx(0.18)
        assert dlg._selected_contrast() == pytest.approx(1.15)

        # Apply pushes Sun Time, Exposure, Tone Map, and 2-Point back to viewport.
        dlg._apply_viewport_btn.emit("clicked")
        assert vp.get_sun_time_hour() == pytest.approx(20.5)
        assert vp.get_exposure_ev() == pytest.approx(1.2)
        assert vp.get_tone_mapper() == "agx"
        assert vp.get_two_point_perspective() is True
    finally:
        dlg.destroy()
