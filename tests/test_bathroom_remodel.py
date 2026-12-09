"""Edit-friendly health tests for bundled bathroom remodel sample projects."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import cairo
import gi
import pytest

gi.require_version("Gdk", "4.0")
gi.require_version("Gtk", "4.0")

from EstiSketch.Canvas.canvas_area import CanvasArea  # noqa: E402
from EstiSketch.config import DEFAULT_SETTINGS  # noqa: E402
from EstiSketch.project_io import open_project  # noqa: E402
from EstiSketch.sample_projects import discover_sample_projects  # noqa: E402
from EstiSketch.scene_ir.builder import build_scene_ir_from_canvas  # noqa: E402

PROJECT_ROOT = Path(__file__).resolve().parent.parent
BATH_DIR = PROJECT_ROOT / "examples" / "bathroom_remodel"


def _discover_bathroom_paths() -> list[Path]:
    """Return discovered bathroom remodel `.esk`/`.xml` paths (preferring `.esk` per stem)."""
    samples = discover_sample_projects(PROJECT_ROOT / "examples")
    return [s.path for s in samples if s.path.parent == BATH_DIR]


BATH_PATHS = _discover_bathroom_paths()


def _make_canvas() -> CanvasArea:
    """Create a headless ``CanvasArea`` with default settings."""
    return CanvasArea(SimpleNamespace(**DEFAULT_SETTINGS))


def test_bathroom_remodel_present_and_generator_removed() -> None:
    """Ensure bundled examples exist and the generator script stays removed."""
    assert len(discover_sample_projects(PROJECT_ROOT / "examples")) >= 1
    assert not (BATH_DIR / "generate_bathroom_remodel.py").exists()


@pytest.mark.parametrize("sample_path", BATH_PATHS, ids=lambda p: p.name)
def test_bathroom_remodel_loads_renders_and_builds_scene(sample_path: Path) -> None:
    """Verify every bathroom sample loads cleanly, builds 3D SceneIR, and renders in Cairo."""
    assert sample_path.is_file()

    canvas = _make_canvas()
    open_project(canvas, str(sample_path))

    assert len(canvas.levels) >= 1
    total_walls = sum(len(ws) for ws in canvas.wall_sets)
    assert total_walls >= 4
    assert len(canvas.rooms) >= 1

    # Zero orphaned doors or windows
    assert all(wall is not None for wall, _d, _r in canvas.doors)
    assert all(wall is not None for wall, _w, _r in canvas.windows)

    # 3D SceneIR builds cleanly from the loaded canvas
    scene_ir = build_scene_ir_from_canvas(canvas)
    assert len(scene_ir.walls) > 0
    assert len(scene_ir.fixtures) == len(canvas.fixtures)

    # Headless Cairo rendering succeeds cleanly for both screen and printing passes
    surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, 800, 600)
    cr = cairo.Context(surf)
    canvas.zoom = 2.0
    canvas.draw_scene(cr, 800, 600, printing=False)
    canvas.draw_scene(cr, 800, 600, printing=True)
