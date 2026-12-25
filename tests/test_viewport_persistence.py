"""Headless tests for per-project 2D canvas zoom and pan persistence."""

from __future__ import annotations

import json
import os
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock
import xml.etree.ElementTree as ET

import pytest

from EstiSketch.Canvas.utils import MAX_CANVAS_ZOOM, MIN_CANVAS_ZOOM
from EstiSketch.components import Layer, Level
from EstiSketch.project_io import open_project, save_project
from EstiSketch.viewport_state import (
    MAX_STORED_VIEWPORTS,
    CanvasViewport,
    get_viewport_state_path,
    load_project_viewport,
    normalize_viewport,
    resolve_project_viewport_on_open,
    save_project_viewport,
)


def _make_canvas(
    *,
    zoom: float = 1.0,
    offset_x: float = 80.0,
    offset_y: float = 80.0,
    default_zoom: float = 1.0,
    ruler_offset: float = 80.0,
) -> SimpleNamespace:
    level = Level(id="level-1", name="Level 1", elevation=0.0)
    layer = Layer(id="layer-1", name="Layer 0", level_id="level-1")
    return SimpleNamespace(
        wall_sets=[],
        walls=[],
        rooms=[],
        doors=[],
        windows=[],
        texts=[],
        dimensions=[],
        dimension_chains=[],
        leader_callouts=[],
        polyline_sets=[],
        polylines=[],
        circles=[],
        arcs=[],
        roofs=[],
        stairs=[],
        fixtures=[],
        columns=[],
        column_constraints=[],
        beams=[],
        railings=[],
        floor_openings=[],
        groups=[],
        building_units=[],
        blueprints=[],
        custom_assets=[],
        overrides_3d={},
        views_3d={},
        blender_sync_state={},
        plugin_extensions={},
        plugin_xml_extensions={},
        levels=[level],
        layers=[layer],
        active_level_id="level-1",
        active_layer_id="layer-1",
        existing_ids=["level-1", "layer-1"],
        zoom=zoom,
        offset_x=offset_x,
        offset_y=offset_y,
        ruler_offset=ruler_offset,
        config=SimpleNamespace(DEFAULT_ZOOM_LEVEL=default_zoom),
        north_angle=0.0,
        cut_lower_ceiling_under_stairs=False,
        ghost_level_id=None,
        ghost_opacity=0.25,
        show_unit_overlay=False,
        print_settings=None,
        takeoff_state={"assumptions": {}, "overrides": {}, "custom_items": [], "reference": None},
    )


def test_normalize_viewport_clamps_and_rejects_invalid() -> None:
    clamped_low = normalize_viewport(0.001, 10, -20)
    assert clamped_low == CanvasViewport(zoom=MIN_CANVAS_ZOOM, offset_x=10.0, offset_y=-20.0)

    clamped_high = normalize_viewport(999.0, 0.0, 5.5)
    assert clamped_high == CanvasViewport(zoom=MAX_CANVAS_ZOOM, offset_x=0.0, offset_y=5.5)

    for bad_zoom in (0.0, -1.0, float("nan"), float("inf"), True, False, MagicMock(), "2.0"):
        assert normalize_viewport(bad_zoom, 0.0, 0.0) is None

    for bad_off in (float("nan"), float("inf"), True, MagicMock(), None):
        assert normalize_viewport(1.0, bad_off, 0.0) is None
        assert normalize_viewport(1.0, 0.0, bad_off) is None


@pytest.mark.parametrize("ext", [".xml", ".esk"])
def test_save_and_open_project_roundtrip_viewport(tmp_path: Path, ext: str) -> None:
    src_canvas = _make_canvas(zoom=2.75, offset_x=-312.5, offset_y=144.25)
    project_path = tmp_path / f"bathroom_remodel{ext}"
    save_project(src_canvas, 1280, 800, str(project_path))

    dst_canvas = _make_canvas(zoom=1.0, offset_x=80.0, offset_y=80.0)
    open_project(dst_canvas, str(project_path))
    assert dst_canvas.zoom == pytest.approx(2.75)
    assert dst_canvas.offset_x == pytest.approx(-312.5)
    assert dst_canvas.offset_y == pytest.approx(144.25)
    assert dst_canvas._loaded_xml_viewport == CanvasViewport(
        zoom=2.75,
        offset_x=-312.5,
        offset_y=144.25,
    )


def test_open_legacy_xml_resets_canvas_to_default_viewport(tmp_path: Path) -> None:
    root = ET.Element("Project", window_width="1024", window_height="768")
    ET.SubElement(root, "WallSets")
    ET.SubElement(root, "Rooms")
    legacy_path = tmp_path / "legacy.xml"
    ET.ElementTree(root).write(legacy_path, encoding="utf-8", xml_declaration=True)

    canvas = _make_canvas(zoom=3.4, offset_x=-500.0, offset_y=210.0, default_zoom=1.25)
    open_project(canvas, str(legacy_path))
    assert canvas._loaded_xml_viewport is None
    assert canvas.zoom == pytest.approx(1.25)
    assert canvas.offset_x == pytest.approx(80.0)
    assert canvas.offset_y == pytest.approx(80.0)


def test_viewport_cache_persists_prunes_and_warns_on_corrupt_json(tmp_path: Path) -> None:
    cfg_dir = tmp_path / "config"
    for idx in range(MAX_STORED_VIEWPORTS + 5):
        save_project_viewport(
            tmp_path / f"plan_{idx}.esk",
            CanvasViewport(zoom=1.0 + idx * 0.01, offset_x=float(idx), offset_y=-float(idx)),
            config_dir=cfg_dir,
            saved_at=1000.0 + idx,
        )

    cache_path = get_viewport_state_path(cfg_dir)
    raw = json.loads(cache_path.read_text(encoding="utf-8"))
    assert len(raw) == MAX_STORED_VIEWPORTS
    assert load_project_viewport(tmp_path / "plan_0.esk", config_dir=cfg_dir) is None
    newest = load_project_viewport(
        tmp_path / f"plan_{MAX_STORED_VIEWPORTS + 4}.esk",
        config_dir=cfg_dir,
    )
    assert newest is not None
    assert newest[0].offset_x == pytest.approx(float(MAX_STORED_VIEWPORTS + 4))

    cache_path.write_text("{not valid json", encoding="utf-8")
    with pytest.warns(UserWarning, match="Could not read viewport state"):
        assert load_project_viewport(tmp_path / "plan_10.esk", config_dir=cfg_dir) is None


def test_resolve_project_viewport_on_open_precedence(tmp_path: Path) -> None:
    cfg_dir = tmp_path / "config"
    project_path = tmp_path / "bathroom.esk"
    project_path.write_bytes(b"placeholder")
    file_mtime = os.path.getmtime(project_path)

    xml_vp = CanvasViewport(zoom=1.5, offset_x=10.0, offset_y=20.0)
    local_vp = CanvasViewport(zoom=3.2, offset_x=-180.0, offset_y=95.0)

    # 1. No local cache -> use XML viewport.
    assert resolve_project_viewport_on_open(
        project_path,
        xml_viewport=xml_vp,
        config_dir=cfg_dir,
    ) == xml_vp

    # 2. Exit-without-saving local state newer than file mtime -> prefer local state.
    save_project_viewport(
        project_path,
        local_vp,
        config_dir=cfg_dir,
        saved_at=file_mtime + 10.0,
    )
    assert resolve_project_viewport_on_open(
        project_path,
        xml_viewport=xml_vp,
        config_dir=cfg_dir,
    ) == local_vp

    # 3. Legacy project without XML viewport -> restore local cache.
    assert resolve_project_viewport_on_open(
        project_path,
        xml_viewport=None,
        config_dir=cfg_dir,
    ) == local_vp

    # 4. Externally updated file (newer mtime than local saved_at) -> prefer XML viewport.
    save_project_viewport(
        project_path,
        local_vp,
        config_dir=cfg_dir,
        saved_at=file_mtime - 60.0,
    )
    assert resolve_project_viewport_on_open(
        project_path,
        xml_viewport=xml_vp,
        config_dir=cfg_dir,
    ) == xml_vp
