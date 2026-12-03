"""Verification tests for the 20 progressive QA house plans (.esk + manual guides)."""

from __future__ import annotations

import math
from pathlib import Path
from types import SimpleNamespace

import cairo
import gi
import pytest

gi.require_version("Gdk", "4.0")
gi.require_version("Gtk", "4.0")

from EstiSketch.Canvas.canvas_area import CanvasArea  # noqa: E402
from EstiSketch.components import (  # noqa: E402
    is_ground_floor_level,
    is_layer_on_ground_floor,
)
from EstiSketch.config import DEFAULT_SETTINGS  # noqa: E402
from EstiSketch.esk_archive import is_esk_archive  # noqa: E402
from EstiSketch.geometry.arc_wall import arc_wall_point  # noqa: E402
from EstiSketch.geometry.design_checks import validate_project_layout_detailed  # noqa: E402
from EstiSketch.geometry.room_holes import (  # noqa: E402
    polygon_area,
    stair_footprint_parts,
)
from EstiSketch.project_io import open_project  # noqa: E402
from EstiSketch.scene_ir.builder import (  # noqa: E402
    INCH_TO_M,
    build_scene_ir_from_canvas,
    parse_estisketch_canvas,
)
from EstiSketch.scene_ir.solvers import (  # noqa: E402
    _pt_in_poly_2d,
    compute_plan_center,
    inches_to_blender_xy,
)

QA_DIR = Path(__file__).resolve().parent.parent / "qa_test_plans"

ESK_FILES = sorted(QA_DIR.glob("[0-9][0-9]_*.esk"))


def test_all_twenty_qa_plans_and_manual_guides_exist() -> None:
    """Ensure all 20 .esk archives, 20 manual guides, and README.md are present."""
    guides = sorted(QA_DIR.glob("[0-9][0-9]_*_manual_guide.md"))
    assert len(ESK_FILES) == 20
    assert len(guides) == 20
    assert (QA_DIR / "README.md").is_file()

    esk_stems = {p.stem for p in ESK_FILES}
    guide_stems = {p.stem.removesuffix("_manual_guide") for p in guides}
    assert esk_stems == guide_stems


@pytest.mark.parametrize("esk_path", ESK_FILES, ids=lambda p: p.stem)
def test_qa_plan_loads_validates_renders_and_builds_3d(esk_path: Path) -> None:
    """Load each QA .esk archive, validate layout checks, 3D SceneIR, Cairo draw & guide."""
    assert is_esk_archive(esk_path), f"Expected ZIP .esk archive: {esk_path}"

    canvas = CanvasArea(SimpleNamespace(**DEFAULT_SETTINGS))
    open_project(canvas, str(esk_path))

    total_walls = sum(len(ws) for ws in canvas.wall_sets) + len(canvas.walls)
    assert total_walls >= 4
    assert len(canvas.rooms) >= 1
    assert len(canvas.doors) >= 1
    assert len(canvas.windows) >= 2
    assert len(canvas.fixtures) >= 6
    assert len(canvas.roofs) >= 1
    assert all(wall is not None for wall, _d, _r in canvas.doors)
    assert all(wall is not None for wall, _w, _r in canvas.windows)

    issues = validate_project_layout_detailed(canvas)
    errors = [issue for issue in issues if issue.severity == "error"]
    assert errors == [], "\n".join(i.message for i in errors)

    scene = build_scene_ir_from_canvas(canvas)
    assert len(scene.walls) >= 4
    assert len(scene.rooms) >= 1
    assert len(scene.roofs) == len(canvas.roofs)

    wall_ir_by_id = {w.id: w for w in scene.walls}
    all_canvas_walls = [w for ws in canvas.wall_sets for w in ws]
    for wall in all_canvas_walls:
        if not getattr(wall, "is_curved", False):
            continue
        mid_2d = arc_wall_point(wall, 0.5)
        assert mid_2d is not None
        w_ir = wall_ir_by_id.get(wall.identifier)
        assert w_ir is not None and len(w_ir.segments) >= 2
        origin_m = w_ir.segments[0].start_m
        sample_m = [seg.start_m for seg in w_ir.segments]
        sample_m.append(w_ir.segments[-1].end_m)
        sample_m.extend(
            (
                (seg.start_m[0] + seg.end_m[0]) * 0.5,
                (seg.start_m[1] + seg.end_m[1]) * 0.5,
            )
            for seg in w_ir.segments
        )
        sample_2d = [
            (
                wall.start[0] + (pt_m[0] - origin_m[0]) / INCH_TO_M,
                wall.start[1] - (pt_m[1] - origin_m[1]) / INCH_TO_M,
            )
            for pt_m in sample_m
        ]
        min_dist = min(math.hypot(x - mid_2d[0], y - mid_2d[1]) for x, y in sample_2d)
        assert min_dist < 2.0, (
            f"{esk_path.name}: curved wall {wall.identifier} 3D midpoint off by {min_dist:.2f}\""
        )
    for c_roof, s_roof in zip(canvas.roofs, scene.roofs):
        assert len(s_roof.facets) >= 1
        if len(getattr(c_roof, "outline_points", [])) >= 3:
            outline_area = abs(polygon_area(c_roof.outline_points))
            facet_2d_area = sum(
                abs(polygon_area([(v[0] / INCH_TO_M, v[1] / INCH_TO_M) for v in f.vertices_m]))
                for f in s_roof.facets
            )
            max_ratio = 1.65 if len(getattr(c_roof, "edges", [])) == 1 else 1.05
            assert 0.95 <= (facet_2d_area / outline_area) <= max_ratio, (
                f"{esk_path.name}: roof 3D coverage {facet_2d_area / outline_area:.2f}x"
            )

    if esk_path.stem in ("11_bay_window_curved_sunroom", "18_split_wing_curved_gallery_villa"):
        assert len(scene.roofs) == 2
        parsed = parse_estisketch_canvas(canvas)
        cx_in, cy_in = compute_plan_center(parsed)
        for room in canvas.rooms:
            if "Curved" not in room.name:
                continue
            rcx = sum(p[0] for p in room.points) / len(room.points)
            rcy = sum(p[1] for p in room.points) / len(room.points)
            rmx, rmy = inches_to_blender_xy(rcx, rcy, cx_in, cy_in)
            covered = any(
                _pt_in_poly_2d(rmx, rmy, [(v[0], v[1]) for v in f.vertices_m])
                for s_roof in scene.roofs
                for f in s_roof.facets
            )
            assert covered, f"{esk_path.name}: {room.name} centroid has no 3D roof facet above it"

        if esk_path.stem == "11_bay_window_curved_sunroom":
            main_roof, sunroom_roof = scene.roofs[0], scene.roofs[1]
            assert len(sunroom_roof.facets) == 12
            main_peak_m = max(v[2] for f in main_roof.facets for v in f.vertices_m)
            sun_peak_m = max(v[2] for f in sunroom_roof.facets for v in f.vertices_m)
            assert sun_peak_m < main_peak_m

    if esk_path.stem == "12_cathedral_sloped_wall_chalet":
        vaulted = next(r for r in scene.rooms if r.name == "Vaulted Great Room")
        assert len(vaulted.ceiling_facets_m) == 2
        ceil_zs = [v[2] for poly in vaulted.ceiling_facets_m for v in poly]
        assert min(ceil_zs) == pytest.approx(96.0 * INCH_TO_M, abs=0.01)
        assert max(ceil_zs) == pytest.approx(246.0 * INCH_TO_M, abs=0.01)
        roof_peak_m = max(v[2] for sr in scene.roofs for f in sr.facets for v in f.vertices_m)
        sloped_walls = [
            w for w in all_canvas_walls if abs(w.height - w.height_at_end) > 1.0
        ]
        assert len(sloped_walls) == 6
        for sw in sloped_walls:
            wall_peak_m = max(sw.height, sw.height_at_end) * INCH_TO_M
            assert abs(wall_peak_m - roof_peak_m) < 0.02

    layer_to_lvl = {ly.id: ly.level_id for ly in canvas.layers}
    wall_lvl_by_id = {
        w.identifier: layer_to_lvl.get(getattr(w, "layer_id", ""), "")
        for w in all_canvas_walls
    }
    for wall in all_canvas_walls:
        if getattr(wall, "footer", False):
            assert is_layer_on_ground_floor(
                getattr(wall, "layer_id", ""), canvas.layers, canvas.levels
            ), f"{esk_path.name}: upper-level wall {wall.identifier} unexpectedly has footer=True"
    for footer_ir in scene.footers:
        assert is_ground_floor_level(footer_ir.level_id, canvas.levels), (
            f"{esk_path.name}: upper-level FooterIR {footer_ir.id} on level {footer_ir.level_id}"
        )
    for c_roof, s_roof in zip(canvas.roofs, scene.roofs):
        bound_lvls = {
            wall_lvl_by_id[e.wall_identifier]
            for e in getattr(c_roof, "edges", [])
            if getattr(e, "wall_identifier", "") in wall_lvl_by_id
        }
        if bound_lvls:
            assert s_roof.level_id in bound_lvls, (
                f"{esk_path.name}: roof {s_roof.id} level {s_roof.level_id} not in {bound_lvls}"
            )
            for infill in s_roof.gable_infills:
                assert infill.level_id in bound_lvls

    for stair in canvas.stairs:
        if getattr(stair, "stair_type", "straight") == "spiral":
            continue
        parts = stair_footprint_parts(stair)
        best_gap = 999.0
        for lvl_id in (stair.start_level_id, stair.end_level_id):
            lvl_walls = [
                w for w in all_canvas_walls if layer_to_lvl.get(w.layer_id, "") == lvl_id
            ]
            for part in parts:
                for i in range(len(part)):
                    a, b = part[i], part[(i + 1) % len(part)]
                    mx, my = (a[0] + b[0]) * 0.5, (a[1] + b[1]) * 0.5
                    for w in lvl_walls:
                        dx, dy = w.end[0] - w.start[0], w.end[1] - w.start[1]
                        l2 = dx * dx + dy * dy
                        t = 0.0 if l2 < 1e-9 else max(
                            0.0, min(1.0, ((mx - w.start[0]) * dx + (my - w.start[1]) * dy) / l2)
                        )
                        dist = math.hypot(mx - (w.start[0] + t * dx), my - (w.start[1] + t * dy))
                        gap = dist - float(getattr(w, "width", 6.0) or 6.0) * 0.5
                        if gap < best_gap:
                            best_gap = gap
        assert best_gap <= 6.0, (
            f"{esk_path.name}: stair {stair.identifier} not adjacent to a wall (gap={best_gap:.1f}\")"
        )

    surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, 800, 600)
    cr = cairo.Context(surf)
    canvas.zoom = 0.4
    canvas.draw_scene(cr, 800, 600, printing=False)
    canvas.draw_scene(cr, 800, 600, printing=True)

    guide_path = QA_DIR / f"{esk_path.stem}_manual_guide.md"
    assert guide_path.is_file()
    guide_text = guide_path.read_text(encoding="utf-8")
    assert "## Step-by-Step Manual Drawing Instructions" in guide_text
    assert "## Exact Reference Geometry Schedule" in guide_text
    assert "## Manual QA Bug-Hunt Checklist" in guide_text
