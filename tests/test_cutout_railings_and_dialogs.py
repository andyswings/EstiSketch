"""Tests for file chooser double-click, cutout guardrails, and 3D roof reload state."""

from __future__ import annotations

import math
import re
import sys
from pathlib import Path
from types import SimpleNamespace

import cairo
import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gio, GLib, Gtk  # noqa: E402
import pytest  # noqa: E402

from EstiSketch import config, native_3d  # noqa: E402
from EstiSketch.Canvas import canvas_area  # noqa: E402
from EstiSketch.Dialogs.file_dialogs import (  # noqa: E402
    find_activatable_file_views,
    open_file_dialog,
)
from EstiSketch.Dialogs.properties_dock import PropertiesDock  # noqa: E402
from EstiSketch.View3D import Viewport3DWidget  # noqa: E402
from EstiSketch.components import FloorOpening, Layer, Level, Room, Stair  # noqa: E402
from EstiSketch.roof_components import Roof  # noqa: E402
from EstiSketch.geometry.room_holes import sync_stair_holes  # noqa: E402
from EstiSketch.project_io import open_project, save_project  # noqa: E402
from EstiSketch.scene_ir import (  # noqa: E402
    build_scene_ir_from_canvas,
    compute_cutout_railing_segments,
    compute_stair_footprint_parts,
    compute_stair_top_exit_zone,
    parse_estisketch_xml,
)
from EstiSketch.scene_ir.parsed import ParsedStair, ParsedWall  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parent.parent


def _require_gtk_display() -> None:
    if not Gtk.init_check():
        pytest.skip("GTK4 display not available")


def _make_canvas():
    cfg = SimpleNamespace(**config.DEFAULT_SETTINGS)
    canvas = canvas_area.create_canvas_area(cfg)
    canvas.set_size_request(800, 600)
    return canvas


def _seg_len(seg: tuple[tuple[float, float], tuple[float, float]]) -> float:
    return math.hypot(seg[1][0] - seg[0][0], seg[1][1] - seg[0][1])


def test_open_file_dialog_double_click_opens_file_and_ignores_dir(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _require_gtk_display()
    monkeypatch.setattr(sys, "platform", "linux")

    sample_file = tmp_path / "sample.esk"
    sample_file.write_text("<project />", encoding="utf-8")
    subdir = tmp_path / "folder"
    subdir.mkdir()

    parent = Gtk.Window()
    try:
        file_filter = Gtk.FileFilter()
        file_filter.set_name("EstiSketch Projects")
        file_filter.add_pattern("*.esk")

        selected: list[str] = []
        dialog = open_file_dialog(
            parent,
            "Open Project",
            [file_filter],
            selected.append,
            default_filter=file_filter,
            initial_folder=tmp_path,
        )
        assert isinstance(dialog, Gtk.FileChooserDialog)

        views = find_activatable_file_views(dialog)
        assert any(isinstance(v, (Gtk.ColumnView, Gtk.GridView)) for v in views)
        file_view = views[0]

        # Directory activation must NOT invoke on_selected.
        monkeypatch.setattr(dialog, "get_file", lambda: Gio.File.new_for_path(str(subdir)))
        file_view.emit("activate", 0)
        assert selected == []

        # Regular file activation emits ACCEPT and invokes on_selected once.
        monkeypatch.setattr(dialog, "get_file", lambda: Gio.File.new_for_path(str(sample_file)))
        file_view.emit("activate", 0)
        assert selected == [str(sample_file)]
    finally:
        parent.destroy()
        ctx = GLib.MainContext.default()
        for _ in range(50):
            if not ctx.pending():
                break
            ctx.iteration(False)
        model = Gtk.Window.get_toplevels()
        for win in [model.get_item(i) for i in range(model.get_n_items())]:
            if isinstance(win, Gtk.MessageDialog):
                win.destroy()


def test_cutout_railing_segments_exclude_walls_and_stair_top_exit() -> None:
    walls = [
        ParsedWall(
            identifier="w_top",
            set_index=0,
            wall_index=0,
            start=(100.0, 120.0),
            end=(260.0, 120.0),
            width=4.5,
            height=96.0,
            height_at_end=96.0,
            exterior_wall=False,
            level_id="level_1",
            layer_id="layer_1",
        )
    ]
    opening_poly = [
        (120.0, 120.0),
        (240.0, 120.0),
        (240.0, 200.0),
        (120.0, 200.0),
    ]
    segs = compute_cutout_railing_segments(opening_poly, "level_1", walls, [])
    # Top edge is along w_top; only bottom, left, right edges remain.
    assert len(segs) == 3
    total_len = sum(_seg_len(s) for s in segs)
    assert math.isclose(total_len, 120.0 + 80.0 + 80.0, rel_tol=1e-4)

    for stair_type in ("straight", "l-shaped", "u-shaped", "spiral"):
        stair = ParsedStair(
            identifier=f"stair_{stair_type}",
            layer_id="layer_1",
            level_id="level_0",
            start_point=(120.0, 200.0),
            direction_angle=0.0,
            start_level_id="level_0",
            end_level_id="level_1",
            stair_type=stair_type,
            width=36.0,
            total_rise=106.0,
            riser_height=7.57,
            num_steps=14,
            tread_depth=11.0,
            total_run=143.0,
            nosing=1.0,
            has_left_rail=True,
            has_right_rail=True,
            rail_height=36.0,
            turn_direction="left",
            landing_depth=36.0,
            steps_before_landing=7,
            winder_count=0,
            opening_clearance=0.0,
            inner_radius=6.0,
            rotation_degrees=270.0,
            has_opening_railing=True,
        )
        zone_kind, zone_data = compute_stair_top_exit_zone(stair)
        expected_kind = "arc" if stair_type == "spiral" else "rect"
        assert zone_kind == expected_kind
        assert zone_data is not None

    # Straight stair ascending along +X from (0, 100) to (143, 100):
    # right edge x=143 is the arrival landing exit and must stay open.
    straight = ParsedStair(
        identifier="st_1",
        layer_id="layer_1",
        level_id="level_0",
        start_point=(0.0, 100.0),
        direction_angle=0.0,
        start_level_id="level_0",
        end_level_id="level_1",
        stair_type="straight",
        width=36.0,
        total_rise=106.0,
        riser_height=7.57,
        num_steps=14,
        tread_depth=11.0,
        total_run=143.0,
        nosing=1.0,
        has_left_rail=True,
        has_right_rail=True,
        rail_height=36.0,
        turn_direction="left",
        landing_depth=36.0,
        steps_before_landing=0,
        winder_count=0,
        opening_clearance=0.0,
        inner_radius=6.0,
        rotation_degrees=270.0,
        has_opening_railing=True,
    )
    stair_cutout = [
        (0.0, 82.0),
        (143.0, 82.0),
        (143.0, 118.0),
        (0.0, 118.0),
    ]
    stair_segs = compute_cutout_railing_segments(
        stair_cutout, "level_1", [], [straight]
    )
    assert len(stair_segs) == 3
    for a, b in stair_segs:
        # None of the kept segments should sit purely on the exit edge x == 143.
        on_exit = math.isclose(a[0], 143.0, abs_tol=1.0) and math.isclose(b[0], 143.0, abs_tol=1.0)
        assert not on_exit


def test_cutout_railings_xml_roundtrip_and_legacy_defaults(tmp_path: Path) -> None:
    _require_gtk_display()
    canvas = _make_canvas()
    fo = FloorOpening(
        [(100.0, 100.0), (180.0, 100.0), (180.0, 160.0), (100.0, 160.0)],
        layer_id=canvas.active_layer_id,
        has_railing=True,
        rail_height=42.0,
    )
    stair = Stair(
        start_point=(200.0, 120.0),
        layer_id=canvas.active_layer_id,
        has_opening_railing=True,
        rail_height=38.0,
    )
    canvas.floor_openings.append(fo)
    canvas.stairs.append(stair)

    out_xml = tmp_path / "cutout_railings.xml"
    save_project(canvas, 800, 600, str(out_xml))

    reloaded = _make_canvas()
    open_project(reloaded, str(out_xml))
    assert len(reloaded.floor_openings) == 1
    assert reloaded.floor_openings[0].has_railing is True
    assert math.isclose(reloaded.floor_openings[0].rail_height, 42.0, abs_tol=1e-4)
    assert len(reloaded.stairs) == 1
    assert reloaded.stairs[0].has_opening_railing is True

    # Legacy XML without has_railing / has_opening_railing defaults cleanly to False / 36.0.
    raw = out_xml.read_text(encoding="utf-8")
    legacy_raw = re.sub(
        r'\s+(?:has_railing|rail_height|has_opening_railing)="[^"]*"',
        "",
        raw,
    )
    legacy_xml = tmp_path / "legacy_cutout.xml"
    legacy_xml.write_text(legacy_raw, encoding="utf-8")

    parsed = parse_estisketch_xml(legacy_xml)
    assert len(parsed.floor_openings) == 1
    assert parsed.floor_openings[0].has_railing is False
    assert math.isclose(parsed.floor_openings[0].rail_height, 36.0, abs_tol=1e-4)
    assert len(parsed.stairs) == 1
    assert parsed.stairs[0].has_opening_railing is False


def test_cutout_railings_2d_draw_3d_scene_ir_and_widgets() -> None:
    _require_gtk_display()
    canvas = _make_canvas()
    lvl0 = canvas.levels[0]
    layer0 = canvas.active_layer_id
    lvl1 = Level(id="level_1", name="Level 2", elevation=106.0, height=96.0, floor_thickness=10.0)
    canvas.levels.append(lvl1)
    layer1 = Layer(id="layer_1", name="Level 2", level_id="level_1")
    canvas.layers.append(layer1)

    room0 = Room([(0.0, 0.0), (360.0, 0.0), (360.0, 300.0), (0.0, 300.0)], layer_id=layer0)
    room1 = Room([(0.0, 0.0), (360.0, 0.0), (360.0, 300.0), (0.0, 300.0)], layer_id="layer_1")
    canvas.rooms.extend([room0, room1])

    fo = FloorOpening(
        [(220.0, 60.0), (300.0, 60.0), (300.0, 140.0), (220.0, 140.0)],
        layer_id="layer_1",
        has_railing=True,
        rail_height=42.0,
    )
    stair = Stair(
        start_point=(40.0, 150.0),
        direction_angle=0.0,
        start_level_id=lvl0.id,
        end_level_id=lvl1.id,
        layer_id=layer0,
        has_opening_railing=True,
        rail_height=36.0,
    )
    canvas.floor_openings.append(fo)
    canvas.stairs.append(stair)
    sync_stair_holes(canvas)

    # 2D rendering should draw without error and preserve Cairo context state.
    surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, 400, 300)
    cr = cairo.Context(surface)
    canvas.active_layer_id = "layer_1"
    canvas.draw_scene(cr, 1.0, 2.0, printing=False)
    canvas.draw_scene(cr, 1.0, 2.0, printing=True)

    # Properties widgets toggle attributes cleanly.
    dock = PropertiesDock(canvas, canvas.config)
    dock.refresh_tabs([{"type": "floor_opening", "object": fo}])
    fo_widget = dock.floor_opening_page
    assert fo_widget.railing_check.get_active() is True
    assert math.isclose(fo_widget.rail_height_spin.get_value(), 42.0, abs_tol=1e-4)
    fo_widget.ceiling_only_check.set_active(True)
    assert fo_widget.railing_check.get_sensitive() is False
    fo_widget.ceiling_only_check.set_active(False)
    assert fo_widget.railing_check.get_sensitive() is True

    dock.refresh_tabs([{"type": "stair", "object": stair}])
    stair_widget = dock.stair_page
    assert stair_widget.check_opening_rail.get_active() is True
    stair_widget.check_opening_rail.set_active(False)
    assert stair.has_opening_railing is False
    stair_widget.check_opening_rail.set_active(True)
    assert stair.has_opening_railing is True

    # SceneIR + native Rust meshing emit Guardrail parts on Level 1 (4 from FO + 3 from stair).
    ir = build_scene_ir_from_canvas(canvas)
    upper_rooms = [r for r in ir.rooms if r.level_id == "level_1"]
    assert len(upper_rooms) == 1
    assert len(upper_rooms[0].guardrail_paths_m) == 7
    if native_3d.is_native_3d_available():
        stats = native_3d.scene_mesh_stats(ir.to_json())
        assert stats["triangle_count"] > 0


def test_viewport_reset_for_new_project_preserves_roofs_across_multilevel_load() -> None:
    _require_gtk_display()
    canvas = _make_canvas()
    plan_two_story = REPO_ROOT / "qa_test_plans" / "13_simple_two_story_colonial.esk"
    plan_with_roof = (
        plan_two_story
        if plan_two_story.is_file()
        else REPO_ROOT / "tests" / "fixtures" / "simple_house.xml"
    )
    open_project(canvas, str(plan_with_roof))

    viewport = Viewport3DWidget(canvas)
    viewport.sync_from_canvas()
    first_ir = viewport._last_ir  # noqa: SLF001
    assert first_ir is not None

    if native_3d.is_native_3d_available():
        session = viewport._ensure_session()  # noqa: SLF001
        assert session is not None
        session.set_dollhouse_level("stale_level_from_old_project")
        # Select level 1 in HUD combo if present.
        if viewport._level_combo.get_model().get_n_items() > 1:  # noqa: SLF001
            viewport._level_combo.set_selected(1)  # noqa: SLF001

    # Load a second project with a roof and reset viewport for the new project.
    open_project(canvas, str(REPO_ROOT / "tests" / "fixtures" / "simple_house.xml"))
    if not canvas.roofs:
        canvas.roofs.append(
            Roof(
                outline_points=[(0.0, 0.0), (240.0, 0.0), (240.0, 180.0), (0.0, 180.0)],
                layer_id=canvas.active_layer_id,
            )
        )

    viewport.reset_for_new_project()
    assert viewport._last_ir is None  # noqa: SLF001
    assert viewport._pending_fit_camera is True  # noqa: SLF001
    assert viewport._level_combo.get_selected() == 0  # noqa: SLF001
    viewport.sync_from_canvas()

    new_ir = viewport._last_ir  # noqa: SLF001
    assert new_ir is not None
    assert len(new_ir.roofs) > 0
    assert any(len(r.facets) > 0 for r in new_ir.roofs)

    if native_3d.is_native_3d_available():
        session = viewport._ensure_session()  # noqa: SLF001
        assert session is not None
        assert viewport._level_combo.get_selected() == 0  # noqa: SLF001


def test_u_shaped_13_step_cutout_railings_orthogonal_and_aligned() -> None:
    """Regression test for Issue #11: odd-step U-stair with default 6\" well produces orthogonal railings."""
    stair = ParsedStair(
        identifier="st_u13",
        layer_id="layer_1",
        level_id="level_0",
        start_point=(200.0, 200.0),
        direction_angle=-math.pi / 2.0,
        start_level_id="level_0",
        end_level_id="level_1",
        stair_type="u-shaped",
        width=36.0,
        total_rise=106.0,
        riser_height=106.0 / 13.0,
        num_steps=13,
        tread_depth=11.0,
        total_run=120.0,
        nosing=1.0,
        has_left_rail=True,
        has_right_rail=True,
        rail_height=36.0,
        turn_direction="left",
        landing_depth=36.0,
        steps_before_landing=0,  # defaults to 6 before / 7 after -> u_f2 < u_f1
        winder_count=0,
        opening_clearance=0.0,
        inner_radius=6.0,
        rotation_degrees=270.0,
        has_opening_railing=True,
    )
    parts = compute_stair_footprint_parts(stair)
    assert len(parts) == 1
    poly = parts[0]
    segs = compute_cutout_railing_segments(poly, "level_1", [], [stair])
    assert len(segs) >= 3
    for a, b in segs:
        dx = abs(b[0] - a[0])
        dy = abs(b[1] - a[1])
        assert dx < 1e-4 or dy < 1e-4, f"non-orthogonal railing segment: {a} -> {b}"

    # At direction_angle = -pi/2, local -v maps to -x, so left outer edge of Flight 2
    # is at x = start_x - (hw + well + width) = 200 - (18 + 6 + 36) = 140.0.
    min_x = min(min(a[0], b[0]) for a, b in segs)
    assert math.isclose(min_x, 140.0, abs_tol=1e-3)

    # Upper arrival landing edge (local u = rb - ra = 55 - 66 = -11 -> y = 200 + 11 = 211)
    # on Flight 2 (x in [140, 176]) must be unobstructed (no railing spanning across it).
    for a, b in segs:
        on_exit_y = math.isclose(a[1], 211.0, abs_tol=0.5) and math.isclose(b[1], 211.0, abs_tol=0.5)
        overlaps_f2 = max(a[0], b[0]) > 140.5 and min(a[0], b[0]) < 175.5
        assert not (on_exit_y and overlaps_f2), f"railing blocks U-stair exit: {a} -> {b}"
