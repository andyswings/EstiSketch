"""Headless unit and integration tests for wall cleanup, auto-heal & automatic joins."""

from __future__ import annotations

import json
import math
from types import SimpleNamespace

import cairo
import gi
import numpy as np
import pytest

from EstiSketch import _native_3d, config, native_3d
from EstiSketch.Canvas.canvas_area import CanvasArea
from EstiSketch.Canvas.wall_room_renderer import draw_walls
from EstiSketch.components import Door, Wall, Window
from EstiSketch.geometry.wall_cleanup import (
    WallCleanupOptions,
    analyze_wall_topology,
    cleanup_and_heal_walls,
)
from EstiSketch.geometry.wall_joins import (
    WallJoinSegment,
    collect_wall_corner_joins,
    wall_t_junction_polygon,
)
from EstiSketch.scene_ir import build_scene_ir_from_canvas
from EstiSketch.scene_ir.solvers import compute_level_wall_miters


def _canvas() -> CanvasArea:
    c = CanvasArea(SimpleNamespace(**config.DEFAULT_SETTINGS))
    c.zoom = 1.0
    c.offset_x = 0.0
    c.offset_y = 0.0
    return c


def _opening_world(wall: Wall, ratio: float) -> tuple[float, float]:
    return (
        wall.start[0] + ratio * (wall.end[0] - wall.start[0]),
        wall.start[1] + ratio * (wall.end[1] - wall.start[1]),
    )


def test_remove_degenerate_stubs_respects_openings_and_locks() -> None:
    """Short stubs are removed unless they host openings or are locked."""
    canvas = _canvas()
    layer_id = canvas.layers[0].id
    stub_free = Wall((0.0, 0.0), (0.2, 0.0), 4.5, 96.0, layer_id=layer_id)
    stub_door = Wall((20.0, 0.0), (20.2, 0.0), 4.5, 96.0, layer_id=layer_id)
    stub_locked = Wall((40.0, 0.0), (40.2, 0.0), 4.5, 96.0, layer_id=layer_id, locked=True)
    good = Wall((100.0, 0.0), (200.0, 0.0), 4.5, 96.0, layer_id=layer_id)

    canvas.wall_sets = [[stub_free, stub_door, stub_locked, good]]
    canvas.doors = [(stub_door, Door("single", 30.0, 80.0, "left", "inswing"), 0.5)]

    issues = analyze_wall_topology(canvas)
    deg_ids = {it.wall_ids[0] for it in issues if it.kind == "degenerate"}
    assert deg_ids == {stub_free.identifier, stub_locked.identifier}

    report = cleanup_and_heal_walls(canvas)
    assert report.degenerate_removed == 1
    assert report.skipped_locked == 1
    remaining = [w for ws in canvas.wall_sets for w in ws]
    assert stub_free not in remaining
    assert stub_door in remaining
    assert stub_locked in remaining
    assert good in remaining


def test_merge_overlapping_duplicate_and_contained_walls_preserves_openings() -> None:
    """Exact duplicates, partial overlaps, and contained reversed walls merge cleanly."""
    canvas = _canvas()
    layer_id = canvas.layers[0].id

    # Exact duplicate + partial overlap + reversed contained wall along y=0
    w_main = Wall((0.0, 0.0), (120.0, 0.0), 6.0, 96.0, layer_id=layer_id, exterior_wall=True)
    w_dup = Wall((0.0, 0.0), (120.0, 0.0), 6.0, 96.0, layer_id=layer_id, exterior_wall=True)
    w_ext = Wall((80.0, 0.0), (200.0, 0.0), 6.0, 96.0, layer_id=layer_id, exterior_wall=True)
    w_contained_rev = Wall(
        (70.0, 0.0), (30.0, 0.0), 6.0, 96.0, layer_id=layer_id, exterior_wall=True
    )

    door = Door("single", 36.0, 80.0, "left", "inswing")
    win = Window(30.0, 48.0, "double_hung")
    canvas.wall_sets = [[w_main, w_dup], [w_ext], [w_contained_rev]]
    canvas.doors = [(w_dup, door, 0.25)]  # world x = 30.0
    canvas.windows = [(w_contained_rev, win, 0.5)]  # world x = 50.0

    report = cleanup_and_heal_walls(canvas)
    assert report.overlaps_merged == 3
    all_walls = [w for ws in canvas.wall_sets for w in ws]
    assert len(all_walls) == 1
    surv = all_walls[0]
    assert min(surv.start[0], surv.end[0]) == pytest.approx(0.0)
    assert max(surv.start[0], surv.end[0]) == pytest.approx(200.0)

    dx, _ = _opening_world(canvas.doors[0][0], canvas.doors[0][2])
    wx, _ = _opening_world(canvas.windows[0][0], canvas.windows[0][2])
    assert canvas.doors[0][0] is surv and dx == pytest.approx(30.0)
    assert canvas.windows[0][0] is surv and wx == pytest.approx(50.0)


def test_merge_contiguous_splits_and_respects_mismatched_attributes() -> None:
    """Contiguous collinear splits merge (even reversed) while mismatches stay separate."""
    canvas = _canvas()
    layer1 = canvas.layers[0].id
    layer2 = canvas.add_layer("Layer 2")

    a = Wall((0.0, 0.0), (100.0, 0.0), 6.0, 96.0, layer_id=layer1)
    # Reversed contiguous continuation along x=100..220
    b_rev = Wall((220.0, 0.0), (100.0, 0.0), 6.0, 96.0, layer_id=layer1)
    # Different thickness -> must NOT merge
    thick_diff = Wall((0.0, 100.0), (100.0, 100.0), 6.0, 96.0, layer_id=layer1)
    thick_diff2 = Wall((100.0, 100.0), (200.0, 100.0), 8.0, 96.0, layer_id=layer1)
    # Different finish -> must NOT merge
    fin1 = Wall((0.0, 200.0), (100.0, 200.0), 4.5, 96.0, layer_id=layer1)
    fin1.left_finish = "Siding"
    fin2 = Wall((100.0, 200.0), (200.0, 200.0), 4.5, 96.0, layer_id=layer1)
    fin2.left_finish = "Drywall"
    # Different layer -> must NOT merge
    lay1 = Wall((0.0, 300.0), (100.0, 300.0), 4.5, 96.0, layer_id=layer1)
    assert layer2 is not None
    lay2 = Wall((100.0, 300.0), (200.0, 300.0), 4.5, 96.0, layer_id=layer2)

    canvas.wall_sets = [[a], [b_rev], [thick_diff, thick_diff2], [fin1, fin2], [lay1], [lay2]]
    report = cleanup_and_heal_walls(canvas)
    assert report.contiguous_merged == 1
    assert len([w for ws in canvas.wall_sets for w in ws]) == 7


def test_auto_heal_endpoint_gaps_corner_intersection_and_locks() -> None:
    """Near-miss L-corner and collinear endpoint gaps heal while respecting locks & openings."""
    canvas = _canvas()
    layer_id = canvas.layers[0].id

    # Non-collinear near-miss L-corner: intersection is exactly (100.0, 100.0)
    w_h = Wall((0.0, 100.0), (99.1, 100.0), 6.0, 96.0, layer_id=layer_id)
    w_v = Wall((100.0, 101.2), (100.0, 200.0), 6.0, 96.0, layer_id=layer_id)

    # Collinear near-miss gap against a locked wall -> unlocked wall snaps to locked wall
    w_locked = Wall((0.0, 300.0), (100.0, 300.0), 4.5, 96.0, layer_id=layer_id, locked=True)
    w_unlocked = Wall((101.0, 300.0), (200.0, 300.0), 4.5, 96.0, layer_id=layer_id)

    win = Window(30.0, 48.0, "double_hung")
    canvas.wall_sets = [[w_h], [w_v], [w_locked], [w_unlocked]]
    canvas.windows = [(w_h, win, 0.5)]  # world x = 49.55

    report = cleanup_and_heal_walls(
        canvas,
        WallCleanupOptions(merge_contiguous=False),
    )
    assert report.endpoint_gaps_healed == 2
    assert w_h.end == pytest.approx((100.0, 100.0))
    assert w_v.start == pytest.approx((100.0, 100.0))
    assert w_locked.end == pytest.approx((100.0, 300.0))
    assert w_unlocked.start == pytest.approx((100.0, 300.0))

    wx, _ = _opening_world(w_h, canvas.windows[0][2])
    assert wx == pytest.approx(49.55, abs=0.05)


def test_auto_heal_t_junction_gaps_preserves_connected_centerlines() -> None:
    """Short stem near host wall heals to host centerline; connected stems stay untouched."""
    canvas = _canvas()
    layer_id = canvas.layers[0].id

    host = Wall((0.0, 0.0), (200.0, 0.0), 6.0, 96.0, layer_id=layer_id)
    stem_short = Wall((80.0, 100.0), (80.0, 4.2), 4.5, 96.0, layer_id=layer_id)
    stem_clean = Wall((140.0, 100.0), (140.0, 0.0), 4.5, 96.0, layer_id=layer_id)
    door = Door("single", 32.0, 80.0, "left", "inswing")

    canvas.wall_sets = [[host], [stem_short], [stem_clean]]
    canvas.doors = [(stem_short, door, 0.5)]  # world y = 52.1

    issues = analyze_wall_topology(canvas)
    t_issues = [it for it in issues if it.kind == "t_junction_gap"]
    assert len(t_issues) == 1
    assert t_issues[0].wall_ids[0] == stem_short.identifier

    report = cleanup_and_heal_walls(canvas)
    assert report.t_junctions_healed == 1
    assert stem_short.end == pytest.approx((80.0, 0.0))
    assert stem_clean.end == pytest.approx((140.0, 0.0))
    _, dy = _opening_world(stem_short, canvas.doors[0][2])
    assert dy == pytest.approx(52.1, abs=0.05)


def test_2d_mixed_thickness_t_junction_oblique_and_3way_joins() -> None:
    """2D join solver handles mixed-thickness T-junctions without ears and oblique T/Y fills."""
    # 1. Mixed-thickness collinear through-wall + 4.5" stem must emit 0 protruding corner ears
    mixed_t = [
        WallJoinSegment(1, (0.0, 50.0), (50.0, 50.0), width=10.0, level_id="lvl1"),
        WallJoinSegment(2, (50.0, 50.0), (120.0, 50.0), width=6.0, level_id="lvl1"),
        WallJoinSegment(3, (50.0, 50.0), (50.0, 120.0), width=4.5, level_id="lvl1"),
    ]
    assert collect_wall_corner_joins(mixed_t) == []

    # 2. Oblique 45-degree T-junction emits an acute gap fill strictly bounded on stem side
    oblique_poly = wall_t_junction_polygon(
        (0.0, 0.0),
        (50.0, 50.0),
        6.0,
        (0.0, 50.0),
        (120.0, 50.0),
        6.0,
    )
    assert oblique_poly is not None
    assert all(pt[1] <= 50.0 + 1e-4 for pt in oblique_poly)

    # Render Cairo check on face-abutted 90-degree T-junction: fill connects stem to host centerline
    canvas = _canvas()
    layer_id = canvas.layers[0].id
    host = Wall((20.0, 60.0), (140.0, 60.0), 8.0, 96.0, layer_id=layer_id)
    face_stem = Wall((80.0, 64.0), (80.0, 120.0), 6.0, 96.0, layer_id=layer_id)
    canvas.wall_sets = [[host], [face_stem]]

    surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, 160, 160)
    cr = cairo.Context(surf)
    cr.set_source_rgb(1.0, 1.0, 1.0)
    cr.paint()
    draw_walls(canvas, cr)
    img = np.frombuffer(surf.get_data(), dtype=np.uint8).reshape((160, 160, 4))
    assert np.all(img[60, 80, :3] == 0)

    # 3. 3-way symmetric Y-junction uses cyclic adjacency (3 corners instead of criss-crossing)
    y_segs = [
        WallJoinSegment(10, (50.0, 50.0), (110.0, 50.0), width=6.0, level_id="lvl1"),
        WallJoinSegment(11, (50.0, 50.0), (20.0, 102.0), width=6.0, level_id="lvl1"),
        WallJoinSegment(12, (50.0, 50.0), (20.0, -2.0), width=6.0, level_id="lvl1"),
    ]
    assert len(collect_wall_corner_joins(y_segs)) == 3


def test_3d_t_junction_bevel_and_native_meshing() -> None:
    """3D compute_level_wall_miters bevels oblique T-junctions cleanly and meshes in Rust."""
    # Split-vertex oblique 45-degree T-junction landing at (2.0, 0.0) on +X host
    entries = [
        ("H1", (0.0, 0.0), (2.0, 0.0), 0.15, True),
        ("H2", (2.0, 0.0), (4.0, 0.0), 0.15, True),
        ("STEM", (0.0, -2.0), (2.0, 0.0), 0.12, False),
    ]
    miters = compute_level_wall_miters(entries)
    assert miters["H1"] == (0.0, 0.0)
    assert miters["H2"] == (0.0, 0.0)
    # 45 deg +X/+Y stem meeting +X host needs right_angle = atan(-1) = -pi/4
    assert miters["STEM"][1] == pytest.approx(-math.pi / 4.0, abs=1e-4)

    # Mid-wall oblique T-junction also bevels identically
    mid_entries = [
        ("HOST", (0.0, 0.0), (4.0, 0.0), 0.15, True),
        ("STEM", (0.0, -2.0), (2.0, 0.0), 0.12, False),
    ]
    mid_miters = compute_level_wall_miters(mid_entries)
    assert mid_miters["STEM"][1] == pytest.approx(-math.pi / 4.0, abs=1e-4)

    if not native_3d.is_native_3d_available():
        return

    canvas = _canvas()
    layer_id = canvas.layers[0].id
    h_wall = Wall((0.0, 0.0), (160.0, 0.0), 6.0, 96.0, layer_id=layer_id, exterior_wall=True)
    stem = Wall((0.0, -80.0), (80.0, 0.0), 4.5, 96.0, layer_id=layer_id)
    canvas.wall_sets = [[h_wall, stem]]
    ir = build_scene_ir_from_canvas(canvas)
    eng = _native_3d.NativeSceneSession()
    summary = json.loads(eng.load_scene(ir.to_json()))
    assert summary["wall_count"] == 2
    stats = json.loads(eng.mesh_stats_json())
    assert stats["triangle_count"] >= 24


def test_wall_cleanup_dialog_and_undo_restoration() -> None:
    """WallCleanupDialog scans, cleans/heals walls, pushes undo, and restores on undo()."""
    gi.require_version("Gtk", "4.0")
    from gi.repository import Gtk
    from EstiSketch.Dialogs.wall_cleanup_dialog import WallCleanupDialog

    canvas = _canvas()
    layer_id = canvas.layers[0].id
    w1 = Wall((0.0, 0.0), (99.2, 0.0), 6.0, 96.0, layer_id=layer_id)
    w2 = Wall((100.0, 0.8), (100.0, 100.0), 6.0, 96.0, layer_id=layer_id)
    w_dup = Wall((100.0, 100.0), (0.0, 100.0), 6.0, 96.0, layer_id=layer_id)
    w_dup2 = Wall((100.0, 100.0), (0.0, 100.0), 6.0, 96.0, layer_id=layer_id)
    canvas.wall_sets = [[w1], [w2], [w_dup], [w_dup2]]

    win = Gtk.Window()
    dlg = WallCleanupDialog(win, canvas)
    assert len(dlg._issues) >= 2

    dlg.apply_cleanup()
    assert len([w for ws in canvas.wall_sets for w in ws]) == 3
    assert len(canvas.undo_stack) >= 2

    canvas.undo()
    assert len([w for ws in canvas.wall_sets for w in ws]) == 4
    dlg.close()
    win.destroy()
