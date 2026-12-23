"""Tests for headless bug report diagnostics, ZIP bundles, and view capture."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
import zipfile

import cairo

from EstiSketch import bug_report, bug_report_capture, esk_archive
from EstiSketch.components import Door, Layer, Level, Room, Text, Wall, Window


def _make_sample_canvas(tmp_path: Path | None = None) -> SimpleNamespace:
    level1 = Level(id="level_1", name="Main Floor", elevation=0.0, height=96.0)
    level2 = Level(id="level_2", name="Upper Floor", elevation=106.0, height=96.0)

    layer_walls = Layer(
        id="layer_walls",
        name="Walls & Structure",
        visible=True,
        locked=False,
        opacity=1.0,
        level_id="level_1",
    )
    layer_annot = Layer(
        id="layer_annot",
        name="Annotations",
        visible=False,
        locked=True,
        opacity=0.65,
        level_id="level_1",
    )
    layer_manager = SimpleNamespace(
        layers=[layer_walls, layer_annot],
        active_layer_id="layer_walls",
    )

    wall = Wall(start=(0.0, 0.0), end=(120.0, 0.0), width=4.5, height=96.0, layer_id="layer_walls")
    room = Room(points=[(0.0, 0.0), (120.0, 0.0), (120.0, 96.0), (0.0, 96.0)])
    room.layer_id = "layer_walls"
    door = Door("single", 36.0, 80.0, "left", "in", layer_id="layer_walls")
    window = Window(48.0, 48.0, "double_hung", layer_id="layer_walls")
    note = Text(x=10.0, y=20.0, content="Kitchen note", layer_id="layer_annot")

    cfg = SimpleNamespace(
        DEFAULT_UNITS="imperial",
        DEFAULT_FILE_FORMAT="esk",
        PIXELS_PER_INCH=2.0,
        SNAP_ENABLED=True,
        SHOW_GRID=True,
        SHOW_RULERS=True,
        RECENT_FILES=["/home/secret/personal_plan.esk"],
    )

    return SimpleNamespace(
        config=cfg,
        levels=[level1, level2],
        active_level_id="level_1",
        layer_manager=layer_manager,
        wall_sets=[[wall]],
        rooms=[room],
        floor_openings=[],
        doors=[(wall, door, 0.3)],
        windows=[(wall, window, 0.7)],
        fixtures=[],
        stairs=[],
        roofs=[],
        polylines=[],
        polyline_sets=[],
        circles=[],
        arcs=[],
        dimensions=[],
        dimension_chains=[],
        texts=[note],
        blueprints=[],
        groups=[],
        custom_assets=[],
        tool_mode="wall",
        zoom=1.5,
        offset_x=45.0,
        offset_y=-20.0,
        undo_stack=[1, 2, 3],
        redo_stack=[4],
        snap_type="endpoint",
        selected_items=[("wall", wall)],
        overrides_3d={},
        views_3d={},
        blender_sync_state={},
        north_angle=0.0,
        design_criteria=SimpleNamespace(),
    )


def test_collect_diagnostics_captures_levels_layers_and_counts() -> None:
    canvas = _make_sample_canvas()
    diag = bug_report.collect_diagnostics(
        canvas,
        view_mode="split",
        current_filepath="/home/user/Private/client_house.esk",
        window_size=(1440, 900),
    )

    app = diag["app"]
    assert isinstance(app, dict)
    assert app["view_mode"] == "split"
    assert app["current_file_name"] == "client_house.esk"
    assert app["has_saved_path"] is True
    assert app["window_size"] == [1440, 900]

    levels = diag["levels"]
    assert isinstance(levels, list) and len(levels) == 2
    assert levels[1]["name"] == "Upper Floor"

    layers = diag["layers"]
    assert isinstance(layers, list) and len(layers) == 2
    by_id = {layer["id"]: layer for layer in layers}
    assert by_id["layer_walls"]["object_count"] == 4  # wall + room + door + window
    assert by_id["layer_annot"]["visible"] is False
    assert by_id["layer_annot"]["locked"] is True
    assert by_id["layer_annot"]["object_count"] == 1

    counts = diag["object_counts"]
    assert counts["walls"] == 1
    assert counts["rooms"] == 1
    assert counts["doors"] == 1
    assert counts["windows"] == 1
    assert counts["texts"] == 1

    settings = diag["settings"]
    assert settings["DEFAULT_UNITS"] == "imperial"
    assert "RECENT_FILES" not in settings

    selection = diag["selection"]
    assert len(selection) == 1
    assert selection[0]["type"] == "wall"
    assert selection[0]["layer_id"] == "layer_walls"


def test_format_markdown_and_github_issue_url_truncation() -> None:
    canvas = _make_sample_canvas()
    diag = bug_report.collect_diagnostics(canvas, view_mode="2d")
    report = bug_report.BugReportInput(
        title="Wall corner snap drift",
        description="Line " + ("X" * 5000),
        steps_to_reproduce="1. Draw wall\n2. Move corner",
        include_screenshot=True,
        include_project=False,
    )
    md = bug_report.format_bug_report_markdown(report, diag)
    assert "# Bug Report: Wall corner snap drift" in md
    assert "Walls & Structure" in md
    assert "Annotations" in md

    url = bug_report.build_github_issue_url(report, diag, max_body_chars=600)
    assert url.startswith(bug_report.GITHUB_ISSUES_URL + "?")
    assert "Wall+corner+snap+drift" in url or "Wall%20corner%20snap%20drift" in url
    assert "truncated+for+URL+length" in url or "truncated%20for%20URL%20length" in url


def test_write_bug_report_bundle_with_screenshot_and_esk_roundtrip(tmp_path: Path) -> None:
    canvas = _make_sample_canvas(tmp_path)
    diag = bug_report.collect_diagnostics(canvas, view_mode="2d")

    class _DrawCanvas:
        def __init__(self, wrapped: SimpleNamespace) -> None:
            self._w = wrapped

        def on_draw(self, widget: object, cr: cairo.Context, width: int, height: int) -> None:
            cr.set_source_rgb(1.0, 1.0, 1.0)
            cr.paint()
            cr.set_source_rgb(0.1, 0.2, 0.3)
            cr.rectangle(20, 20, max(10, width - 40), max(10, height - 40))
            cr.stroke()

    png_bytes, warn = bug_report_capture.capture_current_view_png(
        _DrawCanvas(canvas),
        view_mode="2d",
        width=640,
        height=400,
    )
    assert warn is None
    assert png_bytes is not None
    assert png_bytes.startswith(b"\x89PNG\r\n\x1a\n")

    bundle_path = tmp_path / "my_report"
    report = bug_report.BugReportInput(
        title="Missing opening in export",
        description="Test description",
        steps_to_reproduce="1. Save\n2. Check bundle",
        include_screenshot=True,
        include_project=True,
    )
    written = bug_report.write_bug_report_bundle(
        bundle_path,
        report_input=report,
        diagnostics=diag,
        screenshot_png=png_bytes,
        canvas=canvas,
        window_size=(1280, 800),
    )
    assert written.suffix == ".zip"
    assert written.is_file()

    with zipfile.ZipFile(written, "r") as zf:
        names = set(zf.namelist())
        assert {"report.md", "diagnostics.json", "screenshot.png", "project.esk"} <= names
        parsed_diag = json.loads(zf.read("diagnostics.json").decode("utf-8"))
        assert parsed_diag["object_counts"]["walls"] == 1
        assert zf.read("screenshot.png").startswith(b"\x89PNG\r\n\x1a\n")

        extracted_esk = tmp_path / "extracted.esk"
        extracted_esk.write_bytes(zf.read("project.esk"))
        assert esk_archive.is_esk_archive(extracted_esk)


def test_capture_current_view_3d_and_split_fallback() -> None:
    class _Canvas2D:
        def on_draw(self, widget: object, cr: cairo.Context, width: int, height: int) -> None:
            cr.set_source_rgb(0.95, 0.95, 0.95)
            cr.paint()

    class _Good3D:
        def render_snapshot_rgba(self, width: int = 1280, height: int = 720) -> bytes:
            return bytes([120, 160, 210, 255] * (width * height))

    class _Broken3D:
        def render_snapshot_rgba(self, width: int = 1280, height: int = 720) -> bytes:
            raise RuntimeError("EGL offscreen context unavailable")

    png_3d, warn_3d = bug_report_capture.capture_current_view_png(
        _Canvas2D(),
        view_mode="3d",
        viewport_3d=_Good3D(),
        width=320,
        height=240,
    )
    assert warn_3d is None
    assert png_3d is not None and png_3d.startswith(b"\x89PNG\r\n\x1a\n")

    png_split, warn_split = bug_report_capture.capture_current_view_png(
        _Canvas2D(),
        view_mode="split",
        viewport_3d=_Good3D(),
        width=640,
        height=320,
    )
    assert warn_split is None
    assert png_split is not None and png_split.startswith(b"\x89PNG\r\n\x1a\n")

    png_fallback, warn_fallback = bug_report_capture.capture_current_view_png(
        _Canvas2D(),
        view_mode="split",
        viewport_3d=_Broken3D(),
        width=640,
        height=320,
    )
    assert png_fallback is not None and png_fallback.startswith(b"\x89PNG\r\n\x1a\n")
    assert warn_fallback is not None and "captured 2D view only" in warn_fallback
