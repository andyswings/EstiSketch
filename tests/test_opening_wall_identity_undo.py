"""Regression tests for door/window wall identity across undo/redo, 3D IR, and I/O."""

from __future__ import annotations

import copy
from pathlib import Path
from types import SimpleNamespace
import xml.etree.ElementTree as ET
import zipfile

from EstiSketch import esk_archive, project_io
from EstiSketch.Canvas.canvas_state import CanvasStateMixin
from EstiSketch.components import Door, Layer, Level, Wall, Window
from EstiSketch.scene_ir.parsed import parse_estisketch_canvas, parse_estisketch_xml


class _MockCanvas(CanvasStateMixin):
    """Minimal headless canvas inheriting ``CanvasStateMixin`` for undo/save tests."""

    def __init__(self) -> None:
        self.config = SimpleNamespace(ENABLE_UNDO_REDO_LIMIT=True, UNDO_REDO_LIMIT=50)
        self.undo_stack: list[dict[str, object]] = []
        self.redo_stack: list[dict[str, object]] = []
        self.levels = [Level(id="lvl_1", name="Level 1", elevation=0.0, height=96.0)]
        self.active_level_id = "lvl_1"
        self.layers = [Layer(id="lay_1", name="Main", level_id="lvl_1")]
        self.active_layer_id = "lay_1"
        self.layer_manager = SimpleNamespace(layers=self.layers, active_layer_id="lay_1")

        self.wall_sets: list[list[Wall]] = []
        self.walls: list[Wall] = []
        self.current_wall = None
        self.drawing_wall = False
        self.rooms = []
        self.current_room_points = []
        self.floor_openings = []
        self.current_opening_points = []
        self.current_opening_preview = None
        self.fixtures = []
        self.polylines = []
        self.polyline_sets = []
        self.doors: list[tuple[Wall | None, Door, float]] = []
        self.windows: list[tuple[Wall | None, Window, float]] = []
        self.texts = []
        self.dimensions = []
        self.circles = []
        self.arcs = []
        self.roofs = []
        self.stairs = []
        self.blueprints = []
        self.dimension_chains = []
        self.leader_callouts = []
        self.groups = []
        self.custom_assets = []
        self.overrides_3d: dict[str, dict[str, object]] = {}
        self.views_3d: dict[str, object] = {}
        self.blender_sync_state: dict[str, object] = {}
        self.north_angle = 0.0
        self.snap_type = "none"
        self.design_criteria = SimpleNamespace()

    def queue_draw(self) -> None:
        pass


def _build_four_wall_canvas() -> _MockCanvas:
    canvas = _MockCanvas()
    w0 = Wall((0.0, 0.0), (240.0, 0.0), 4.5, 96.0, identifier="wall-north", layer_id="lay_1")
    w1 = Wall((240.0, 0.0), (240.0, 180.0), 4.5, 96.0, identifier="wall-east", layer_id="lay_1")
    w2 = Wall((240.0, 180.0), (0.0, 180.0), 4.5, 96.0, identifier="wall-south", layer_id="lay_1")
    w3 = Wall((0.0, 180.0), (0.0, 0.0), 4.5, 96.0, identifier="wall-west", layer_id="lay_1")
    w_int = Wall((120.0, 0.0), (120.0, 180.0), 4.5, 96.0, identifier="wall-int", layer_id="lay_1")
    canvas.wall_sets = [[w0, w1, w2, w3], [w_int]]
    canvas.save_state()
    return canvas


def _assert_all_openings_live(canvas: _MockCanvas) -> None:
    live_ids = {id(w) for ws in canvas.wall_sets for w in ws}
    for wall, door, _ratio in canvas.doors:
        assert wall is not None, f"{door.identifier} lost its attached wall"
        assert id(wall) in live_ids, f"{door.identifier} holds a stale Wall clone"
    for wall, win, _ratio in canvas.windows:
        assert wall is not None, f"{win.identifier} lost its attached wall"
        assert id(wall) in live_ids, f"{win.identifier} holds a stale Wall clone"


def test_undo_redo_preserves_opening_wall_identity_and_persistence(tmp_path: Path) -> None:
    canvas = _build_four_wall_canvas()

    # Draw 3 doors and 6 windows across walls, saving undo state after each placement.
    d1 = Door("single", 36.0, 80.0, "left", "in", identifier="door-1", layer_id="lay_1")
    canvas.doors.append((canvas.wall_sets[0][0], d1, 0.25))
    canvas.save_state()

    d2 = Door("single", 32.0, 80.0, "right", "in", identifier="door-2", layer_id="lay_1")
    canvas.doors.append((canvas.wall_sets[1][0], d2, 0.5))
    canvas.save_state()

    for idx, (si, wi, ratio) in enumerate(
        [(0, 0, 0.6), (0, 1, 0.3), (0, 1, 0.7), (0, 2, 0.25), (0, 2, 0.75)],
        start=1,
    ):
        win = Window(36.0, 48.0, "double_hung", identifier=f"win-{idx}", layer_id="lay_1")
        canvas.windows.append((canvas.wall_sets[si][wi], win, ratio))
        canvas.save_state()

    # Undo one step, redo it, undo an extra step and re-place (real manual edit workflow).
    canvas.undo()
    canvas.redo()
    canvas.undo()
    _assert_all_openings_live(canvas)

    win_5_new = Window(36.0, 48.0, "double_hung", identifier="win-5-new", layer_id="lay_1")
    canvas.windows.append((canvas.wall_sets[0][2], win_5_new, 0.75))
    canvas.save_state()

    win_6 = Window(48.0, 48.0, "picture", identifier="win-6", layer_id="lay_1")
    canvas.windows.append((canvas.wall_sets[0][3], win_6, 0.75))
    canvas.save_state()

    d3 = Door("single", 36.0, 80.0, "left", "out", identifier="door-3", layer_id="lay_1")
    canvas.doors.append((canvas.wall_sets[0][3], d3, 0.25))
    canvas.save_state()

    assert len(canvas.doors) == 3
    assert len(canvas.windows) == 6
    _assert_all_openings_live(canvas)

    # 3D SceneIR parse before save must include all 3 doors and 6 windows.
    parsed = parse_estisketch_canvas(canvas)
    assert parsed.skipped_openings == []
    assert len(parsed.doors) == 3
    assert len(parsed.windows) == 6

    # Save to .esk and inspect raw project.xml WallReference entries + reload.
    esk_path = tmp_path / "manual_house.esk"
    esk_archive.save_esk_project(canvas, 1280, 800, esk_path)
    with zipfile.ZipFile(esk_path, "r") as zf:
        xml_root = ET.fromstring(zf.read("project.xml"))
    for tag, expected_count in (("Door", 3), ("Window", 6)):
        elems = xml_root.findall(f".//{tag}")
        assert len(elems) == expected_count
        for el in elems:
            wref = el.find("WallReference")
            assert wref is not None
            assert int(wref.attrib["set_index"]) >= 0
            assert int(wref.attrib["wall_index"]) >= 0
            assert wref.attrib.get("wall_id", "").startswith("wall-")

    reloaded = _MockCanvas()
    esk_archive.open_esk_project(reloaded, esk_path)
    assert len(reloaded.doors) == 3
    assert len(reloaded.windows) == 6
    _assert_all_openings_live(reloaded)

    parsed_reloaded = parse_estisketch_canvas(reloaded)
    assert parsed_reloaded.skipped_openings == []
    assert len(parsed_reloaded.doors) == 3
    assert len(parsed_reloaded.windows) == 6

    # Legacy .xml round-trip must also preserve all openings cleanly.
    xml_path = tmp_path / "manual_house.xml"
    project_io.save_project(canvas, 1280, 800, str(xml_path))
    reloaded_xml = _MockCanvas()
    project_io.open_project(reloaded_xml, str(xml_path))
    assert len(reloaded_xml.doors) == 3
    assert len(reloaded_xml.windows) == 6
    _assert_all_openings_live(reloaded_xml)


def test_detached_opening_wall_clone_resolved_by_identifier(tmp_path: Path) -> None:
    canvas = _build_four_wall_canvas()
    live_wall = canvas.wall_sets[0][0]
    stale_clone = copy.deepcopy(live_wall)
    assert stale_clone is not live_wall
    assert stale_clone.identifier == live_wall.identifier

    door = Door("single", 36.0, 80.0, "left", "in", identifier="d-clone", layer_id="lay_1")
    win = Window(48.0, 48.0, "sliding", identifier="w-clone", layer_id="lay_1")
    canvas.doors.append((stale_clone, door, 0.3))
    canvas.windows.append((stale_clone, win, 0.7))

    # 3D parser resolves cloned wall via identifier fallback.
    parsed = parse_estisketch_canvas(canvas)
    assert parsed.skipped_openings == []
    assert len(parsed.doors) == 1
    assert len(parsed.windows) == 1
    assert parsed.doors[0].set_index == 0 and parsed.doors[0].wall_index == 0
    assert parsed.windows[0].set_index == 0 and parsed.windows[0].wall_index == 0

    # XML builder writes non-negative set_index/wall_index + wall_id via identifier fallback.
    root, _bp, _assets = project_io.build_project_xml_tree(canvas, 1024, 768)
    for tag in ("Door", "Window"):
        wref = root.find(f".//{tag}/WallReference")
        assert wref is not None
        assert wref.attrib["set_index"] == "0"
        assert wref.attrib["wall_index"] == "0"
        assert wref.attrib["wall_id"] == live_wall.identifier

    # Verify XML readers recover even when indices are -1 as long as wall_id matches.
    for wref in root.findall(".//WallReference"):
        wref.set("set_index", "-1")
        wref.set("wall_index", "-1")

    xml_file = tmp_path / "fallback_id.xml"
    ET.ElementTree(root).write(xml_file, encoding="utf-8", xml_declaration=True)

    parsed_xml = parse_estisketch_xml(str(xml_file))
    assert parsed_xml.skipped_openings == []
    assert len(parsed_xml.doors) == 1 and len(parsed_xml.windows) == 1

    reloaded = _MockCanvas()
    project_io.open_project(reloaded, str(xml_file))
    _assert_all_openings_live(reloaded)
