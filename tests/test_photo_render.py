"""Headless tests for foreground tiled PyRenderJob and PhotoRenderDialog helpers."""

from __future__ import annotations

from pathlib import Path

import pytest

from EstiSketch import native_3d
from EstiSketch.View3D.photo_render_dialog import (
    MAX_PREVIEW_HEIGHT,
    MAX_PREVIEW_WIDTH,
    RESOLUTION_PRESETS,
    SAMPLE_PRESETS,
    clamp_preview_resolution,
    format_render_status,
)
from EstiSketch.file_menu import build_file_menu_model
from EstiSketch.scene_ir import build_scene_ir_from_xml

REPO_ROOT = Path(__file__).resolve().parent.parent
DEMO_HOUSE_XML = REPO_ROOT / "tests" / "fixtures" / "house1_gable_2bed_1_5bath_1200sqft.xml"


def _collect_menu_actions(menu: object) -> set[str]:
    actions: set[str] = set()
    n_items = menu.get_n_items()  # type: ignore[attr-defined]
    for idx in range(n_items):
        act = menu.get_item_attribute_value(idx, "action", None)  # type: ignore[attr-defined]
        if act is not None:
            actions.add(act.get_string())
        for link_name in ("submenu", "section"):
            sub = menu.get_item_link(idx, link_name)  # type: ignore[attr-defined]
            if sub is not None:
                actions |= _collect_menu_actions(sub)
    return actions


@pytest.mark.skipif(
    not native_3d.is_native_3d_available(),
    reason="EstiSketch._native_3d extension is not compiled",
)
def test_start_photo_render_job_parity_tonemap_and_cancel() -> None:
    """Verify progressive PyRenderJob matches sync ray trace, re-tonemaps, and cancels."""
    scene = build_scene_ir_from_xml(str(DEMO_HOUSE_XML))
    session = native_3d.create_native_session()
    session.load_scene(scene.to_json())
    session.set_camera_preset("iso")

    w, h = 96, 72
    sync_rgba = session.render_raytrace_rgba(
        w,
        h,
        samples=8,
        max_bounces=4,
        exposure_ev=0.0,
        tone_mapper="aces",
        seed=17,
    )

    job = session.start_photo_render(
        w,
        h,
        samples=8,
        max_bounces=4,
        tile_size=24,
        exposure_ev=0.0,
        tone_mapper="aces",
        seed=17,
    )
    assert job.width() == w
    assert job.height() == h

    final_progress = native_3d.parse_render_progress(job.wait_json())
    assert final_progress.is_done is True
    assert final_progress.cancelled is False
    assert final_progress.completed_samples == 8
    assert final_progress.target_samples == 8
    assert final_progress.completed_tiles == final_progress.total_tiles
    assert final_progress.error is None

    job_rgba = job.copy_tonemapped_rgba()
    # Progressive pass batching [1, 1, 2, 4] vs sequential 0..8 f32 summation can differ by 1 LSB.
    assert len(job_rgba) == len(sync_rgba)
    byte_diffs = [abs(a - b) for a, b in zip(job_rgba, sync_rgba) if a != b]
    assert len(byte_diffs) <= 8
    assert max(byte_diffs, default=0) <= 1
    assert native_3d.parse_render_progress(job.poll_json()).dirty is False

    bright_rgba = job.copy_tonemapped_rgba(exposure_ev=2.0, tone_mapper="aces")
    dark_rgba = job.copy_tonemapped_rgba(exposure_ev=-2.0, tone_mapper="aces")
    agx_rgba = job.copy_tonemapped_rgba(exposure_ev=0.0, tone_mapper="agx")
    assert bright_rgba != dark_rgba
    assert agx_rgba != job_rgba

    # Cancellation stops a heavier job cleanly
    big_job = session.start_photo_render(320, 240, samples=64, max_bounces=4, tile_size=16)
    big_job.cancel()
    cancelled_progress = native_3d.parse_render_progress(big_job.wait_json())
    assert cancelled_progress.is_done is True
    assert cancelled_progress.cancelled is True or cancelled_progress.completed_samples == 64

    with pytest.raises(RuntimeError):
        session.start_photo_render(0, 120, samples=4)
    with pytest.raises(ValueError):
        session.start_photo_render(64, 64, samples=4, tone_mapper="unknown_curve")


def test_photo_render_dialog_presets_and_helpers() -> None:
    """Verify preview resolution clamping, Free-tier presets, and status formatting."""
    assert clamp_preview_resolution(3840, 2160) == (MAX_PREVIEW_WIDTH, MAX_PREVIEW_HEIGHT)
    assert clamp_preview_resolution(16, 16) == (64, 64)
    assert clamp_preview_resolution(1024, 576) == (1024, 576)

    for _label, w, h in RESOLUTION_PRESETS:
        assert 64 <= w <= 1280
        assert 64 <= h <= 720
    sample_values = [spp for _label, spp in SAMPLE_PRESETS]
    assert 32 in sample_values
    assert 128 in sample_values

    running = native_3d.RenderProgress(
        width=1280,
        height=720,
        completed_samples=16,
        target_samples=32,
        completed_tiles=100,
        total_tiles=200,
        pass_index=4,
        total_passes=8,
        elapsed_ms=1450.0,
        is_done=False,
        cancelled=False,
        dirty=True,
        error=None,
    )
    assert "16/32 spp" in format_render_status(running)
    assert "50%" in format_render_status(running)

    done = native_3d.RenderProgress(
        width=1280,
        height=720,
        completed_samples=32,
        target_samples=32,
        completed_tiles=200,
        total_tiles=200,
        pass_index=8,
        total_passes=8,
        elapsed_ms=2500.0,
        is_done=True,
        cancelled=False,
        dirty=False,
        error=None,
    )
    assert "Completed" in format_render_status(done)
    assert "32/32 spp" in format_render_status(done)

    cancelled = native_3d.RenderProgress(
        width=1280,
        height=720,
        completed_samples=4,
        target_samples=32,
        completed_tiles=25,
        total_tiles=200,
        pass_index=2,
        total_passes=8,
        elapsed_ms=300.0,
        is_done=True,
        cancelled=True,
        dirty=False,
        error=None,
    )
    assert "Cancelled" in format_render_status(cancelled)


def test_file_menu_exposes_render_photo_alongside_blender() -> None:
    """Ensure ``File -> Export`` includes both Blender and native Render Image actions."""
    actions = _collect_menu_actions(build_file_menu_model())
    assert "app.open_in_blender" in actions
    assert "app.render_photo" in actions


@pytest.mark.skipif(
    not native_3d.is_native_3d_available(),
    reason="EstiSketch._native_3d extension is not compiled",
)
def test_photo_render_respects_max_threads_cap() -> None:
    """Verify gentle default thread reservation and explicit max_threads capping."""
    gentle_default, total_cores = native_3d.get_rt_thread_defaults()
    assert 1 <= gentle_default <= max(1, total_cores)
    if total_cores >= 5:
        assert gentle_default == total_cores - 2
    elif total_cores >= 3:
        assert gentle_default == total_cores - 1
    else:
        assert gentle_default == 1

    scene = build_scene_ir_from_xml(str(DEMO_HOUSE_XML))
    session = native_3d.create_native_session()
    session.load_scene(scene.to_json())
    session.set_camera_preset("iso")

    w, h = 64, 48
    sync_auto = session.render_raytrace_rgba(w, h, samples=4, seed=5, max_threads=None)
    sync_single = session.render_raytrace_rgba(w, h, samples=4, seed=5, max_threads=1)
    assert sync_single == sync_auto

    job_auto = session.start_photo_render(w, h, samples=4, tile_size=16, seed=5, max_threads=None)
    job_single = session.start_photo_render(w, h, samples=4, tile_size=16, seed=5, max_threads=1)

    assert job_auto.effective_threads() == gentle_default
    assert job_single.effective_threads() == 1
    assert native_3d.parse_render_progress(job_single.wait_json()).effective_threads == 1
    assert native_3d.parse_render_progress(job_auto.wait_json()).effective_threads == gentle_default


@pytest.mark.skipif(
    not native_3d.is_native_3d_available(),
    reason="EstiSketch._native_3d extension is not compiled",
)
def test_sun_angles_and_turbidity_override_for_rt_and_gl() -> None:
    """Verify compass sun-angle & turbidity overrides propagate cleanly into RT renders."""
    scene = build_scene_ir_from_xml(str(DEMO_HOUSE_XML))
    session = native_3d.create_native_session()
    session.load_scene(scene.to_json())
    session.set_camera_preset("iso")

    w, h = 64, 48
    morning_dir_before = session.active_sun_direction()
    session.set_sun_angles(262.0, 14.0)
    session.set_sky_turbidity(4.0)
    golden_dir = session.active_sun_direction()
    assert golden_dir != morning_dir_before

    with pytest.raises(ValueError):
        session.set_sun_angles(120.0, None)

    img_golden_session = session.render_raytrace_rgba(w, h, samples=4, seed=11)
    img_golden_explicit = session.render_raytrace_rgba(
        w,
        h,
        samples=4,
        seed=11,
        sun_azimuth_deg=262.0,
        sun_elevation_deg=14.0,
        sky_turbidity=4.0,
    )
    assert img_golden_session == img_golden_explicit

    img_noon_explicit = session.render_raytrace_rgba(
        w,
        h,
        samples=4,
        seed=11,
        sun_azimuth_deg=140.0,
        sun_elevation_deg=55.0,
        sky_turbidity=2.0,
    )
    assert img_golden_explicit != img_noon_explicit

    # Clearing via set_time_of_day reverts active_sun_direction back to time-of-day math.
    session.set_time_of_day(13.5)
    assert tuple(round(v, 4) for v in session.active_sun_direction()) == tuple(
        round(v, 4) for v in morning_dir_before
    )

    job = session.start_photo_render(
        w,
        h,
        samples=2,
        tile_size=16,
        seed=7,
        sun_azimuth_deg=285.0,
        sun_elevation_deg=4.0,
        sky_turbidity=4.2,
    )
    done = native_3d.parse_render_progress(job.wait_json())
    assert done.is_done is True
    assert done.error is None


@pytest.mark.skipif(
    not native_3d.is_native_3d_available(),
    reason="EstiSketch._native_3d extension is not compiled",
)
def test_camera_state_serialization_and_per_render_override() -> None:
    """Verify CameraState JSON round-trip and non-mutating per-render camera override."""
    scene = build_scene_ir_from_xml(str(DEMO_HOUSE_XML))
    session = native_3d.create_native_session()
    session.load_scene(scene.to_json())

    session.set_camera_preset("iso")
    iso_json = session.get_camera_state_json()
    session.set_camera_preset("back")
    back_json = session.get_camera_state_json()
    assert iso_json != back_json

    w, h = 64, 48
    img_back = session.render_raytrace_rgba(w, h, samples=2, seed=9)
    img_iso_override = session.render_raytrace_rgba(
        w,
        h,
        samples=2,
        seed=9,
        camera_state_json=iso_json,
    )
    assert img_iso_override != img_back
    # Override must not mutate active viewport camera.
    assert session.get_camera_state_json() == back_json

    session.set_camera_state_json(iso_json)
    assert session.get_camera_state_json() == iso_json

    with pytest.raises(ValueError):
        session.set_camera_state_json("{bad json")

    job = session.start_photo_render(
        w,
        h,
        samples=2,
        tile_size=16,
        seed=9,
        camera_state_json=back_json,
    )
    done = native_3d.parse_render_progress(job.wait_json())
    assert done.is_done is True
    assert session.get_camera_state_json() == iso_json

    hdr_b, alb_b, nrm_b = job.copy_hdr_and_aov_f32_bytes(clear_dirty=True)
    expected_len = w * h * 12
    assert len(hdr_b) == expected_len
    assert len(alb_b) == expected_len
    assert len(nrm_b) == expected_len
    import struct

    normals = list(struct.iter_unpack("<fff", nrm_b))
    assert any((nx * nx + ny * ny + nz * nz) > 0.5 for nx, ny, nz in normals)


def test_start_photo_render_async_cancel_and_status_pill_idempotency() -> None:
    """Verify async BVH start cancels cleanly and status pill caches unchanged state."""
    from types import SimpleNamespace
    from EstiSketch.main import EstimatorApp

    class _Counter:
        def __init__(self) -> None:
            self.calls: list[tuple[str, object]] = []

        def set_text(self, value: str) -> None:
            self.calls.append(("set_text", value))

        def set_tooltip_text(self, value: str) -> None:
            self.calls.append(("set_tooltip_text", value))

        def set_visible(self, value: bool) -> None:
            self.calls.append(("set_visible", value))

        def start(self) -> None:
            self.calls.append(("start", None))

        def stop(self) -> None:
            self.calls.append(("stop", None))

    pill = _Counter()
    lbl = _Counter()
    spinner = _Counter()
    cb1 = lambda: None  # noqa: E731
    cb2 = lambda: None  # noqa: E731
    fake_app = SimpleNamespace(
        status_task_pill=pill,
        _status_task_label=lbl,
        _status_task_spinner=spinner,
        _status_task_pill_cb=None,
    )
    EstimatorApp.set_status_task_pill(
        fake_app,  # type: ignore[arg-type]
        visible=True,
        label="Rendering 25%",
        tooltip="View 1",
        spinning=True,
        on_click=cb1,
    )
    assert fake_app._status_task_pill_cb is cb1
    initial_spinner_calls = list(spinner.calls)
    assert ("start", None) in initial_spinner_calls

    # Identical state must skip redundant widget/spinner mutations, while updating callback.
    EstimatorApp.set_status_task_pill(
        fake_app,  # type: ignore[arg-type]
        visible=True,
        label="Rendering 25%",
        tooltip="View 1",
        spinning=True,
        on_click=cb2,
    )
    assert fake_app._status_task_pill_cb is cb2
    assert spinner.calls == initial_spinner_calls

    if native_3d.is_native_3d_available() and DEMO_HOUSE_XML.is_file():
        scene = build_scene_ir_from_xml(str(DEMO_HOUSE_XML))
        session = native_3d.create_native_session()
        session.load_scene(scene.to_json())
        session.set_camera_preset("iso")
        job = session.start_photo_render(128, 96, samples=16, tile_size=16, seed=3)
        job.cancel()
        done = native_3d.parse_render_progress(job.wait_json())
        assert done.is_done is True
        assert done.cancelled is True
